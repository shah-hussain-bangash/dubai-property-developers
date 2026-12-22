"""Opt-in durable draft preparation. No dispatch, approvals or provider writes."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any

from agents.base.context import ExecutionContext
from agents.followup.schemas import FollowUpInput, FollowUpPlan
from core.exceptions.errors import ConfigurationError
from core.observability.logging import get_logger
from workflows.runtime import PlatformRuntime

logger = get_logger(__name__)


async def prepare_due(
    runtime: PlatformRuntime,
    tenant: str | None = None,
    *,
    actor: str = "scheduled-worker",
    now: datetime | None = None,
) -> dict[str, Any]:
    store = runtime.followup_tasks
    if store is None or runtime.assigned_sources is None:
        raise ConfigurationError(
            "Enable follow-up task storage and supplied agent knowledge first."
        )
    counts = {"claimed": 0, "prepared": 0, "needs_review": 0, "discarded": 0}
    for _ in range(25):
        claim = await asyncio.to_thread(store.claim, tenant, now or datetime.now(UTC))
        if claim is None:
            break
        counts["claimed"] += 1
        state = "needs_review"
        output: dict[str, Any] = {
            "plan": None,
            "error": "Agent preparation failed; staff review required.",
        }
        try:
            result = await runtime.agents.get("followup").run(
                FollowUpInput(tasks=[claim["task"]], now=now or datetime.now(UTC), dispatch=False),
                ExecutionContext.system(claim["tenant"]),
            )
            if result.ok and result.output is not None:
                plan = FollowUpPlan.model_validate(result.output, from_attributes=True)
                output = {"plan": plan.model_dump(mode="json"), "error": None}
                if plan.actions and not plan.escalations and not plan.skipped:
                    state = "prepared"
        except Exception:
            logger.error("Follow-up draft preparation failed", extra={"task_id": claim["id"]})
        saved = await asyncio.to_thread(
            store.finish, claim, output, state, actor, now or datetime.now(UTC)
        )
        counts[state if saved else "discarded"] += 1
    return {**counts, "sent": False}


async def run_scheduler(runtime: PlatformRuntime, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await prepare_due(runtime)
        except Exception:
            logger.error("Follow-up preparation scheduler tick failed")
        with suppress(TimeoutError):
            await asyncio.wait_for(
                stop.wait(), timeout=runtime.settings.followup_scan_interval_seconds
            )
