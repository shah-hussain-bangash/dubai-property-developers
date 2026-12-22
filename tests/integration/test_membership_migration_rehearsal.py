"""Upgrade/downgrade/re-upgrade in a unique disposable PostgreSQL schema."""

import importlib
import os
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.schema import CreateSchema, DropSchema

from core.config.settings import Settings
from database.base import Base
from database.models.organization_membership import OrganizationInvitation, OrganizationMembership
from database.sessions.engine import create_engine

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="PostgreSQL integration tests disabled"
    ),
]


async def test_additive_migration_preserves_legacy_records_and_replays_cleanly():
    settings = Settings()
    if not settings.is_dev_like:
        pytest.skip("Disposable development/test database required")
    engine = create_engine(settings)
    schema = "test_membership_migration_" + uuid4().hex
    migration = importlib.import_module(
        "database.migrations.versions.0011_organization_memberships"
    )
    metadata = sa.MetaData()
    orgs = sa.Table("organizations", metadata, sa.Column("id", sa.Uuid(), primary_key=True))
    users = sa.Table(
        "users",
        metadata,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.UniqueConstraint("organization_id", "id"),
    )
    org, user = uuid4(), uuid4()

    def apply(connection, operation):
        with Operations.context(
            MigrationContext.configure(connection, opts={"target_metadata": Base.metadata})
        ):
            operation()

    try:
        async with engine.begin() as connection:
            await connection.execute(CreateSchema(schema))
            await connection.execute(
                sa.text("SELECT pg_catalog.set_config('search_path', :schema, true)"),
                {"schema": schema},
            )
            await connection.run_sync(metadata.create_all)
            await connection.execute(orgs.insert().values(id=org))
            await connection.execute(users.insert().values(id=user, organization_id=org))
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            for table in (OrganizationMembership.__table__, OrganizationInvitation.__table__):
                checks = await connection.run_sync(
                    lambda bind, table_name=table.name: sa.inspect(bind).get_check_constraints(
                        table_name, schema=schema
                    )
                )
                assert {entry["name"] for entry in checks} == {
                    constraint.name
                    for constraint in table.constraints
                    if isinstance(constraint, sa.CheckConstraint)
                }
            assert (
                await connection.scalar(sa.text("SELECT count(*) FROM organization_memberships"))
                == 0
            )
            assert (
                await connection.scalar(sa.text("SELECT count(*) FROM organization_invitations"))
                == 0
            )
            assert await connection.scalar(sa.select(sa.func.count()).select_from(users)) == 1
            await connection.execute(
                sa.text(
                    "INSERT INTO organization_memberships (id, organization_id, user_id, role, status, version) VALUES (:id, :org, :user, 'owner', 'active', 1)"
                ),
                {"id": uuid4(), "org": org, "user": user},
            )
            await connection.run_sync(lambda bind: apply(bind, migration.downgrade))
            assert await connection.scalar(sa.select(sa.func.count()).select_from(users)) == 1
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            assert (
                await connection.scalar(sa.text("SELECT count(*) FROM organization_memberships"))
                == 0
            )
            assert await connection.scalar(sa.select(sa.func.count()).select_from(users)) == 1
    finally:
        try:
            async with engine.begin() as connection:
                await connection.execute(DropSchema(schema, cascade=True, if_exists=True))
        finally:
            await engine.dispose()
