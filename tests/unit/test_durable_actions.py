"""Disposable encrypted approval/outcome stores; no external provider is contacted."""

from __future__ import annotations

import asyncio
import base64
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar

import pytest

from core.exceptions.errors import (
    AuthorizationError,
    ConfigurationError,
    ConflictError,
    DomainValidationError,
    NotFoundError,
)
from core.policies.actions import ActionCategory
from core.policies.approvals import ApprovalRequest, ApprovalStatus
from core.resilience.idempotency import make_idempotency_key
from core.security.rbac import Permission, Principal, Role
from database.repositories.sqlite_actions import ActionDatabase
from tools.base import BaseTool, ToolCallContext, ToolGateway, ToolRegistry, ToolSpec


@pytest.fixture
def database(tmp_path: Path) -> ActionDatabase:
    return ActionDatabase(str(tmp_path / "actions.sqlite3"), new_key())


def new_key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


def request(tenant: str = "fictional-a", **updates: Any) -> ApprovalRequest:
    payload = {"text": "fictional-private-message", "nested": {"values": ["original"]}}
    values = {
        "tenant_id": tenant,
        "tool_name": "fixture.send",
        "action_category": "outbound_message",
        "requested_by_agent": "email",
        "requested_by": "fictional-agent",
        "reason": "Fictional approval only",
        "payload": payload,
        "idempotency_key": make_idempotency_key("fixture.send", payload, tenant, agent_id="email"),
    }
    values.update(updates)
    return ApprovalRequest(**values)


def reopen(database: ActionDatabase) -> ActionDatabase:
    # Reuse the actual cipher only inside this fixture; no secret is written to disk.
    fresh = ActionDatabase(str(database.path), new_key())
    fresh._cipher = database._cipher
    return fresh


@pytest.mark.parametrize("key", ["", "not-base64!", base64.b64encode(b"short").decode()])
def test_invalid_encryption_keys_fail_without_creating_files(tmp_path: Path, key: str) -> None:
    path = tmp_path / "absent" / "actions.sqlite3"
    with pytest.raises(ConfigurationError):
        ActionDatabase(str(path), key)
    assert not path.exists()


async def test_pending_decision_and_rejection_survive_independent_instances(database) -> None:
    saved = await database.approvals.create(request())
    assert (
        await reopen(database).approvals.get(saved.approval_id)
    ).status == ApprovalStatus.PENDING
    await reopen(database).approvals.decide(
        saved.approval_id, approved=False, decided_by="fictional-manager", note="Declined"
    )
    rejected = await reopen(database).approvals.get(saved.approval_id)
    assert rejected.status == ApprovalStatus.REJECTED
    assert rejected.decided_by == "fictional-manager"
    assert rejected.decision_note == "Declined"
    assert rejected.decided_at is not None


async def test_payload_and_decision_note_are_encrypted_on_disk(database) -> None:
    saved = await database.approvals.create(request())
    await database.approvals.decide(
        saved.approval_id, approved=True, decided_by="manager", note="private-decision-note"
    )
    data = database.path.read_bytes()
    assert b"fictional-private-message" not in data
    assert b"private-decision-note" not in data
    assert b"original" not in data
    assert b"DPA1" in data


async def test_returns_and_inputs_are_detached(database) -> None:
    original = request()
    saved = await database.approvals.create(original)
    original.payload["nested"]["values"].append("changed-input")
    saved.payload["nested"]["values"].append("changed-result")
    loaded = await database.approvals.get(saved.approval_id)
    assert loaded.payload["nested"]["values"] == ["original"]


async def test_concurrent_duplicate_requests_share_one_approval(database) -> None:
    values = await asyncio.gather(*(reopen(database).approvals.create(request()) for _ in range(8)))
    assert len({item.approval_id for item in values}) == 1
    assert len(await database.approvals.list_pending("fictional-a")) == 1


async def test_concurrent_decisions_record_only_one_winner(database) -> None:
    saved = await database.approvals.create(request())
    outcomes = await asyncio.gather(
        *(
            reopen(database).approvals.decide(
                saved.approval_id, approved=decision, decided_by=str(decision)
            )
            for decision in (True, False)
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(value, ApprovalRequest) for value in outcomes) == 1
    assert sum(isinstance(value, ConflictError) for value in outcomes) == 1


async def test_expiry_is_persisted_and_allows_a_new_request(database) -> None:
    old = await database.approvals.create(
        request(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    assert old.status == ApprovalStatus.EXPIRED
    with pytest.raises(ConflictError):
        await database.approvals.decide(old.approval_id, approved=True, decided_by="manager")
    fresh = await database.approvals.create(request())
    assert fresh.approval_id != old.approval_id
    assert [item.approval_id for item in await database.approvals.list_pending("fictional-a")] == [
        fresh.approval_id
    ]


@pytest.mark.parametrize(
    "field,value",
    [
        ("status", ApprovalStatus.APPROVED),
        ("idempotency_key", "forged-key"),
        ("created_at", datetime(2026, 1, 1)),
    ],
)
async def test_untrusted_new_approval_metadata_is_rejected(database, field, value) -> None:
    with pytest.raises(DomainValidationError):
        await database.approvals.create(request(**{field: value}))
    assert await database.approvals.list_pending("fictional-a") == []


async def test_approval_listing_is_organization_scoped(database) -> None:
    await database.approvals.create(request())
    foreign = await database.approvals.create(request("fictional-b"))
    assert [item.approval_id for item in await database.approvals.list_recent("fictional-b")] == [
        foreign.approval_id
    ]
    assert await database.approvals.list_recent("unknown") == []
    with pytest.raises(NotFoundError):
        await database.approvals.get("missing")


@pytest.mark.parametrize("tamper", ["ciphertext", "tenant", "status"])
async def test_tampering_fails_closed(database, tamper) -> None:
    saved = await database.approvals.create(request())
    with closing(sqlite3.connect(database.path)) as db, db:
        if tamper == "ciphertext":
            db.execute("UPDATE durable_approvals SET data=?", (b"DPA1" + b"x" * 40,))
        elif tamper == "tenant":
            db.execute("UPDATE durable_approvals SET tenant='foreign'")
        else:
            db.execute("UPDATE durable_approvals SET status='approved'")
    with pytest.raises(ConfigurationError):
        await database.approvals.get(saved.approval_id)


async def test_wrong_key_cannot_read_existing_approvals(database) -> None:
    saved = await database.approvals.create(request())
    foreign = ActionDatabase(str(database.path), new_key())
    with pytest.raises(ConfigurationError):
        await foreign.approvals.get(saved.approval_id)


async def test_claim_is_atomic_across_independent_connections(database) -> None:
    claims = await asyncio.gather(
        *(
            reopen(database).executions.claim("fictional-a", "key", "fixture.send", "email", {})
            for _ in range(8)
        )
    )
    assert sum(value is not None for value in claims) == 1
    with pytest.raises(ConflictError):
        await database.executions.claim("fictional-b", "key", "fixture.send", "email", {})


async def test_unfinished_claim_never_retries_after_reopen(database) -> None:
    owner = await database.executions.claim("fictional-a", "key", "fixture.send", "email", {})
    assert owner
    fresh = reopen(database)
    assert await fresh.executions.claim("fictional-a", "key", "fixture.send", "email", {}) is None
    assert (await fresh.executions.status("fictional-a", "key"))["state"] == "in_progress"
    assert await fresh.executions.get("key") is None


async def test_completion_requires_owner_and_cannot_be_overwritten(database) -> None:
    owner = await database.executions.claim("fictional-a", "key", "fixture.send", "email", {})
    with pytest.raises(ConflictError):
        await database.executions.complete("key", "foreign-owner", {"sent": True})
    await database.executions.complete("key", owner, {"fixture": "private-result-value"})
    assert await reopen(database).executions.get("key") == {"fixture": "private-result-value"}
    assert b"private-result-value" not in database.path.read_bytes()
    with pytest.raises(ConflictError):
        await database.executions.uncertain("key", owner, "late-error")
    with pytest.raises(NotFoundError):
        await database.executions.status("fictional-b", "key")


async def test_uncertain_outcome_blocks_retry_and_cannot_be_cached(database) -> None:
    owner = await database.executions.claim("fictional-a", "key", "fixture.send", "email", {})
    await database.executions.uncertain("key", owner, "TimeoutError")
    fresh = reopen(database)
    assert await fresh.executions.claim("fictional-a", "key", "fixture.send", "email", {}) is None
    assert await fresh.executions.get("key") is None
    assert (await fresh.executions.status("fictional-a", "key"))["state"] == "needs_review"
    with pytest.raises(ConfigurationError):
        await fresh.executions.put("key", {"sent": True}, 100)


class FictionalSend(BaseTool):
    spec: ClassVar[ToolSpec] = ToolSpec(
        name="fixture.send",
        description="Fictional send",
        category=ActionCategory.OUTBOUND_MESSAGE,
        permission=Permission.MESSAGES_SEND,
    )

    def __init__(self, failure: BaseException | None = None) -> None:
        self.calls = 0
        self.failure = failure

    async def execute(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls += 1
        await asyncio.sleep(0)
        if self.failure:
            raise self.failure
        return {"fictional_id": "mock-only-1"}


def gateway(database, tool):
    registry = ToolRegistry()
    registry.register(tool)
    return ToolGateway(
        registry,
        approvals=database.approvals,
        idempotency=database.executions,
        execution_tracker=database.executions,
    )


def principal(tenant="fictional-a", role=Role.SALES_MANAGER):
    return Principal(subject="fictional-manager", tenant_id=tenant, roles=frozenset({role}))


async def test_gateway_restart_replays_completed_result_without_second_execution(database) -> None:
    saved = await database.approvals.create(request())
    await database.approvals.decide(saved.approval_id, approved=True, decided_by="manager")
    first_tool, second_tool = FictionalSend(), FictionalSend()
    first = await gateway(database, first_tool).execute_approved(saved.approval_id, principal())
    second = await gateway(reopen(database), second_tool).execute_approved(
        saved.approval_id, principal()
    )
    assert first.status == "executed" and second.status == "replayed"
    assert first.data == second.data
    assert first_tool.calls == 1 and second_tool.calls == 0


async def test_gateway_concurrent_process_stores_do_not_execute_twice(database) -> None:
    saved = await database.approvals.create(request())
    await database.approvals.decide(saved.approval_id, approved=True, decided_by="manager")
    tools = [FictionalSend(), FictionalSend()]
    outcomes = await asyncio.gather(
        *(
            gateway(reopen(database), tool).execute_approved(saved.approval_id, principal())
            for tool in tools
        ),
        return_exceptions=True,
    )
    assert sum(tool.calls for tool in tools) == 1
    assert any(
        not isinstance(outcome, BaseException) and outcome.status == "executed"
        for outcome in outcomes
    )
    assert all(
        not isinstance(outcome, BaseException) or isinstance(outcome, ConflictError)
        for outcome in outcomes
    )


@pytest.mark.parametrize("failure", [TimeoutError("fictional timeout"), asyncio.CancelledError()])
async def test_gateway_error_or_cancellation_cannot_be_retried(database, failure) -> None:
    saved = await database.approvals.create(request())
    await database.approvals.decide(saved.approval_id, approved=True, decided_by="manager")
    failed = FictionalSend(failure)
    with pytest.raises(type(failure)):
        await gateway(database, failed).execute_approved(saved.approval_id, principal())
    replacement = FictionalSend()
    with pytest.raises(ConflictError):
        await gateway(reopen(database), replacement).execute_approved(
            saved.approval_id, principal()
        )
    assert failed.calls == 1 and replacement.calls == 0
    assert (await database.executions.status("fictional-a", saved.idempotency_key))[
        "state"
    ] == "needs_review"


async def test_replay_still_checks_current_tenant_and_permissions(database) -> None:
    saved = await database.approvals.create(request())
    await database.approvals.decide(saved.approval_id, approved=True, decided_by="manager")
    instance = gateway(database, FictionalSend())
    await instance.execute_approved(saved.approval_id, principal())
    for caller in (principal("fictional-b"), principal(role=Role.VIEWER)):
        with pytest.raises(AuthorizationError):
            await instance.execute_approved(saved.approval_id, caller)


async def test_agent_request_cannot_bypass_human_approval(database) -> None:
    tool = FictionalSend()
    instance = gateway(database, tool)
    ctx = ToolCallContext(
        principal=principal(role=Role.SYSTEM),
        tenant_id="fictional-a",
        correlation_id="fixture",
        agent_id="email",
        allowed_tools=frozenset({"fixture.send"}),
    )
    result = await instance.invoke(ctx, "fixture.send", request().payload)
    assert result.status == "pending_approval"
    assert tool.calls == 0
    with pytest.raises(ConflictError):
        await instance.execute_approved(result.approval_id, principal())


async def test_storage_limits_refuse_new_work_without_deleting_history(
    database, monkeypatch
) -> None:
    monkeypatch.setattr("database.repositories.sqlite_actions.MAX_ACTION_RECORDS", 1)
    saved = await database.approvals.create(request())
    await database.approvals.decide(saved.approval_id, approved=False, decided_by="manager")
    with pytest.raises(ConflictError, match="retention"):
        await database.approvals.create(request())
    assert (await database.approvals.get(saved.approval_id)).status == ApprovalStatus.REJECTED
    await database.executions.claim("fictional-a", "first", "fixture.send", "email", {})
    with pytest.raises(ConflictError, match="retention"):
        await database.executions.claim("fictional-a", "second", "fixture.send", "email", {})


@pytest.mark.parametrize(
    "payload", [{"bad": float("nan")}, {"bad": object()}, {"big": "x" * 256_001}]
)
async def test_invalid_or_oversized_payload_never_creates_an_approval(database, payload) -> None:
    with pytest.raises(DomainValidationError):
        await database.approvals.create(request(payload=payload))
    assert await database.approvals.list_recent("fictional-a") == []


@pytest.mark.parametrize("field,value", [("tenant", "foreign"), ("state", "completed")])
async def test_execution_metadata_tampering_cannot_create_success(database, field, value) -> None:
    await database.executions.claim("fictional-a", "key", "fixture.send", "email", {})
    with closing(sqlite3.connect(database.path)) as db, db:
        if field == "tenant":
            db.execute("UPDATE durable_executions SET tenant=?", (value,))
        else:
            db.execute("UPDATE durable_executions SET state=?", (value,))
    with pytest.raises(ConfigurationError):
        await database.executions.get("key")


async def test_sqlite_backup_restores_pending_approval_and_completed_outcome(
    database, tmp_path
) -> None:
    saved = await database.approvals.create(request())
    await database.executions.claim("fictional-a", "other", "fixture.send", "email", {})
    owner = await database.executions.claim("fictional-a", "completed", "fixture.send", "email", {})
    await database.executions.complete("completed", owner, {"fictional_id": "mock-only"})
    snapshot = tmp_path / "backup.sqlite3"
    with closing(database.connect()) as source, closing(sqlite3.connect(snapshot)) as target:
        source.backup(target)
    restored = reopen(database)
    restored.path = snapshot
    assert (await restored.approvals.get(saved.approval_id)).status == ApprovalStatus.PENDING
    assert await restored.executions.get("completed") == {"fictional_id": "mock-only"}
    assert (await restored.executions.status("fictional-a", "other"))["state"] == "in_progress"
    assert (
        await restored.executions.claim("fictional-a", "other", "fixture.send", "email", {}) is None
    )
