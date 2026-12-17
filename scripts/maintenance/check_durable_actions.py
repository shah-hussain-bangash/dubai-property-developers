"""Network-free, fictional action-store smoke check for disposable CI volumes."""

from __future__ import annotations

import argparse
import asyncio
import os
import stat
import sys
from typing import Any, ClassVar

from core.config.settings import Settings
from core.policies.actions import ActionCategory
from core.policies.approvals import ApprovalRequest, ApprovalStatus
from core.resilience.idempotency import make_idempotency_key
from core.security.rbac import Permission, Principal, Role
from tools.base import BaseTool, ToolGateway, ToolRegistry, ToolSpec
from workflows.runtime import build_runtime

PAYLOAD = {"text": "private-fictional-action-fixture"}
TENANT = "fictional-action-org"
AGENT = "email"


class FixtureTool(BaseTool):
    spec: ClassVar[ToolSpec] = ToolSpec(
        name="fixture.send",
        description="Network-free fixture",
        category=ActionCategory.OUTBOUND_MESSAGE,
        permission=Permission.MESSAGES_SEND,
    )

    def __init__(self) -> None:
        self.calls = 0

    async def execute(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls += 1
        return {"fixture": "private-fictional-result"}


async def check(mode: str, path: str) -> None:
    runtime = build_runtime(
        Settings(
            _env_file=None,
            environment="test",
            integrations_mode="mock",
            llm_provider="mock",
            action_store_path=path,
            action_store_encryption_key=os.environ["ACTION_STORE_ENCRYPTION_KEY"],
        )
    )
    store = runtime.action_store
    assert store is not None
    tool = FixtureTool()
    registry = ToolRegistry()
    registry.register(tool)
    gateway = ToolGateway(
        registry,
        approvals=store.approvals,
        idempotency=store.executions,
        execution_tracker=store.executions,
    )
    key = make_idempotency_key("fixture.send", PAYLOAD, TENANT, agent_id=AGENT)
    if mode == "write":
        request = await store.approvals.create(
            ApprovalRequest(
                approval_id="fictional-persistent-approval",
                tenant_id=TENANT,
                requested_by="fixture-agent",
                requested_by_agent=AGENT,
                tool_name="fixture.send",
                action_category="outbound_message",
                reason="Fictional persistence check",
                payload=PAYLOAD,
                idempotency_key=key,
            )
        )
        await store.approvals.decide(
            request.approval_id, approved=True, decided_by="fixture-manager"
        )
        assert await store.executions.claim(TENANT, "unfinished-fixture", "fixture.send", AGENT, {})
    else:
        request = await store.approvals.get("fictional-persistent-approval")
        assert request.status == ApprovalStatus.APPROVED
        assert request.decided_by == "fixture-manager"
        assert request.payload == PAYLOAD
        assert (await store.executions.status(TENANT, "unfinished-fixture"))[
            "state"
        ] == "in_progress"
        assert (
            await store.executions.claim(TENANT, "unfinished-fixture", "fixture.send", AGENT, {})
            is None
        )
        assert await store.approvals.list_recent("foreign-org") == []
    result = await gateway.execute_approved(
        request.approval_id,
        Principal(
            subject="fixture-manager", tenant_id=TENANT, roles=frozenset({Role.SALES_MANAGER})
        ),
    )
    assert result.status == ("executed" if mode == "write" else "replayed")
    assert tool.calls == (1 if mode == "write" else 0)
    assert result.data == {"fixture": "private-fictional-result"}
    assert (await store.executions.status(TENANT, key))["state"] == "completed"
    content = store.path.read_bytes()
    assert b"private-fictional-action-fixture" not in content
    assert b"private-fictional-result" not in content
    if sys.platform != "win32":
        assert os.getuid() != 0
        assert stat.S_IMODE(store.path.stat().st_mode) == 0o600
        assert stat.S_IMODE(store.path.parent.stat().st_mode) == 0o700


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("write", "read"))
    parser.add_argument("--path", default="/app/agent-actions/actions.sqlite3")
    args = parser.parse_args()
    asyncio.run(check(args.mode, args.path))
    print(f"Fictional encrypted action persistence check passed ({args.mode}).")


if __name__ == "__main__":
    main()
