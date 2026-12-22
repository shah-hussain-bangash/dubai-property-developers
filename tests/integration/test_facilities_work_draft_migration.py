"""Draft migration preserves old grants, adds no grants and refuses lossy rollback."""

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


async def test_work_draft_upgrade_and_guarded_rollback_preserve_grants_and_roles():
    settings = Settings()
    if not settings.is_dev_like:
        pytest.skip("Disposable development/test database required")
    engine = create_engine(settings)
    schema = "test_work_draft_" + uuid4().hex
    migration = importlib.import_module("database.migrations.versions.0020_facilities_work_drafts")
    meta = sa.MetaData()
    orgs = sa.Table("organizations", meta, sa.Column("id", sa.Uuid(), primary_key=True))
    users = sa.Table(
        "users",
        meta,
        sa.Column("organization_id", sa.Uuid(), primary_key=True),
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("role", sa.String()),
    )
    members = sa.Table(
        "organization_memberships",
        meta,
        sa.Column("organization_id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), primary_key=True),
    )
    reviews = sa.Table(
        "facilities_assessments",
        meta,
        sa.Column("organization_id", sa.Uuid(), primary_key=True),
        sa.Column("incident_id", sa.Uuid(), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
    )
    approvals = sa.Table("approval_requests", meta, sa.Column("id", sa.Uuid(), primary_key=True))
    grants = sa.Table(
        "facilities_grants",
        meta,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("permission", sa.String(), nullable=False),
        sa.CheckConstraint(
            "permission IN ('report','review')", name="ck_facilities_grants_permission"
        ),
    )
    org, user, incident, approval, old, work = [uuid4() for _ in range(6)]

    def apply(bind, fn):
        with Operations.context(MigrationContext.configure(bind)):
            fn()

    try:
        async with engine.begin() as connection:
            await connection.execute(CreateSchema(schema))
            await connection.execute(sa.text('SET LOCAL search_path TO "' + schema + '"'))
            await connection.run_sync(meta.create_all)
            await connection.execute(orgs.insert().values(id=org))
            await connection.execute(
                users.insert().values(organization_id=org, id=user, role="agent")
            )
            await connection.execute(members.insert().values(organization_id=org, user_id=user))
            await connection.execute(
                reviews.insert().values(organization_id=org, incident_id=incident, version=1)
            )
            await connection.execute(approvals.insert().values(id=approval))
            await connection.execute(grants.insert().values(id=old, permission="report"))
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            table = await connection.run_sync(
                lambda bind: sa.Table("facilities_work_orders", sa.MetaData(), autoload_with=bind)
            )
            assert await connection.scalar(sa.select(sa.func.count()).select_from(table)) == 0
            assert await connection.scalar(sa.select(sa.func.count()).select_from(grants)) == 1
            await connection.execute(grants.insert().values(id=work, permission="work"))
            good = {
                "id": uuid4(),
                "organization_id": org,
                "incident_id": incident,
                "incident_version": 1,
                "approval_id": approval,
                "assignee_id": user,
                "assignee_membership_version": 1,
                "work_grant_id": work,
                "work_grant_version": 1,
                "created_by": user,
                "request_id": uuid4(),
                "input_digest": "0" * 64,
                "status": "draft_requires_assignment_review",
            }
            for changes in (
                {"status": "dispatched"},
                {"incident_version": 2},
                {"assignee_id": uuid4()},
                {"work_grant_version": 0},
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
            await connection.execute(table.delete())
            with pytest.raises(
                DBAPIError, match="Facilities rollback requires reviewed data preservation"
            ):
                async with connection.begin_nested():
                    await connection.run_sync(lambda bind: apply(bind, migration.downgrade))
            await connection.execute(grants.delete().where(grants.c.id == work))
            await connection.run_sync(lambda bind: apply(bind, migration.downgrade))
            await connection.run_sync(lambda bind: apply(bind, migration.upgrade))
            assert (
                await connection.scalar(sa.select(grants.c.permission).where(grants.c.id == old))
                == "report"
            )
            assert (
                await connection.scalar(sa.select(users.c.role).where(users.c.id == user))
                == "agent"
            )
    finally:
        async with engine.begin() as connection:
            await connection.execute(DropSchema(schema, cascade=True, if_exists=True))
        await engine.dispose()
