"""New empty assessment table, scoped constraints and data-preserving rollback gate."""

import importlib
import os
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.schema import CreateSchema, DropSchema

from core.config.settings import Settings
from database.sessions.engine import create_engine

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Disposable PostgreSQL opt-in required"
    ),
]


async def test_assessment_migration_roundtrip_preserves_existing_rows_and_refuses_data_loss():
    settings = Settings()
    if not settings.is_dev_like:
        pytest.skip("Disposable development/test database required")
    engine = create_engine(settings)
    schema = "test_assessment_" + uuid4().hex
    migration = importlib.import_module("database.migrations.versions.0019_facilities_assessments")
    metadata = sa.MetaData()
    orgs = sa.Table("organizations", metadata, sa.Column("id", sa.Uuid(), primary_key=True))
    users = sa.Table(
        "users",
        metadata,
        sa.Column("organization_id", sa.Uuid(), primary_key=True),
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("role", sa.String(), nullable=False),
    )
    revisions = sa.Table(
        "facilities_incident_revisions",
        metadata,
        sa.Column("organization_id", sa.Uuid(), primary_key=True),
        sa.Column("incident_id", sa.Uuid(), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
    )
    org, user, incident = uuid4(), uuid4(), uuid4()

    def apply(bind, fn):
        with Operations.context(MigrationContext.configure(bind)):
            fn()

    try:
        async with engine.begin() as connection:
            await connection.execute(CreateSchema(schema))
            await connection.execute(sa.text('SET LOCAL search_path TO "' + schema + '"'))
            await connection.run_sync(metadata.create_all)
            await connection.execute(orgs.insert().values(id=org))
            await connection.execute(
                users.insert().values(organization_id=org, id=user, role="agent")
            )
            await connection.execute(
                revisions.insert().values(organization_id=org, incident_id=incident, version=1)
            )
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            table = await connection.run_sync(
                lambda bind: sa.Table("facilities_assessments", sa.MetaData(), autoload_with=bind)
            )
            assert await connection.scalar(sa.select(sa.func.count()).select_from(table)) == 0
            good = {
                "organization_id": org,
                "incident_id": incident,
                "version": 1,
                "actor_id": user,
                "findings": "Fictional findings",
                "proposed_action": "Fictional inspection",
                "urgency": "routine",
            }
            for changes in (
                {"version": 2},
                {"actor_id": uuid4()},
                {"findings": ""},
                {"urgency": "safe"},
            ):
                with pytest.raises(IntegrityError):
                    async with connection.begin_nested():
                        await connection.execute(table.insert().values(**{**good, **changes}))
            await connection.execute(table.insert().values(**good))
            with pytest.raises(
                DBAPIError, match="Facilities rollback requires reviewed data preservation"
            ):
                async with connection.begin_nested():
                    await connection.run_sync(lambda bind: apply(bind, migration.downgrade))
            assert await connection.scalar(sa.select(table.c.findings)) == good["findings"]
            await connection.execute(table.delete())
            await connection.run_sync(lambda bind: apply(bind, migration.downgrade))
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            assert (
                await connection.scalar(sa.select(users.c.role).where(users.c.id == user))
                == "agent"
            )
            assert await connection.scalar(sa.select(sa.func.count()).select_from(revisions)) == 1
    finally:
        async with engine.begin() as connection:
            await connection.execute(DropSchema(schema, cascade=True, if_exists=True))
        await engine.dispose()
