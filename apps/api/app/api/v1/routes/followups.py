"""Authenticated task schedules and preparation-only follow-up scans."""

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import ValidationError

from apps.api.app.dependencies.auth import require_permission
from apps.api.app.dependencies.runtime import get_runtime
from apps.worker.tasks.followup_scheduler import prepare_due
from core.exceptions.errors import DomainValidationError
from core.security.rbac import Permission, Principal
from workflows.followup_tasks import FollowUpScheduleInput, FollowUpTasks
from workflows.runtime import PlatformRuntime


def private_response(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store, private"


router = APIRouter(
    prefix="/followups", tags=["followups"], dependencies=[Depends(private_response)]
)


def task_store(runtime: PlatformRuntime) -> FollowUpTasks:
    if runtime.followup_tasks is None:
        raise HTTPException(503, "Follow-up task storage is not configured.")
    return runtime.followup_tasks


@router.get("")
async def list_tasks(
    runtime: PlatformRuntime = Depends(get_runtime),
    principal: Principal = Depends(require_permission(Permission.WORKFLOWS_READ)),
) -> dict[str, Any]:
    tasks = await asyncio.to_thread(task_store(runtime).list_tasks, principal.tenant_id)
    return {
        "tasks": tasks,
        "scheduler_configured": runtime.settings.followup_scheduler_enabled,
        "sent": False,
    }


@router.post("")
async def create_task(
    request: Request,
    runtime: PlatformRuntime = Depends(get_runtime),
    principal: Principal = Depends(require_permission(Permission.WORKFLOWS_EXECUTE)),
) -> dict[str, Any]:
    store = task_store(runtime)
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > 32768:
            raise HTTPException(413, "Follow-up requests must be smaller than 32 KB.")
    try:
        body = FollowUpScheduleInput.model_validate_json(bytes(data))
    except ValidationError:
        raise DomainValidationError(
            "Check the contact, timezone-aware due date and knowledge question."
        ) from None
    task = await asyncio.to_thread(store.create, principal.tenant_id, body, principal.subject)
    return {"task": task, "sent": False}


@router.post("/prepare-due")
async def prepare_tasks(
    runtime: PlatformRuntime = Depends(get_runtime),
    principal: Principal = Depends(require_permission(Permission.WORKFLOWS_EXECUTE)),
) -> dict[str, Any]:
    task_store(runtime)
    if runtime.assigned_sources is None:
        raise HTTPException(503, "Enable supplied agent knowledge before preparing follow-ups.")
    return await prepare_due(runtime, principal.tenant_id, actor=principal.subject)


@router.get("/{task_id}")
async def read_task(
    task_id: str,
    runtime: PlatformRuntime = Depends(get_runtime),
    principal: Principal = Depends(require_permission(Permission.WORKFLOWS_READ)),
) -> dict[str, Any]:
    task = await asyncio.to_thread(task_store(runtime).read, principal.tenant_id, task_id)
    return {"task": task, "sent": False}


@router.post("/{task_id}/cancel")
async def cancel_task(
    task_id: str,
    runtime: PlatformRuntime = Depends(get_runtime),
    principal: Principal = Depends(require_permission(Permission.WORKFLOWS_EXECUTE)),
) -> dict[str, Any]:
    task = await asyncio.to_thread(task_store(runtime).cancel, principal.tenant_id, task_id)
    return {"task": task, "sent": False}


@router.delete("/{task_id}")
async def remove_task(
    task_id: str,
    runtime: PlatformRuntime = Depends(get_runtime),
    principal: Principal = Depends(require_permission(Permission.WORKFLOWS_EXECUTE)),
) -> dict[str, bool]:
    await asyncio.to_thread(task_store(runtime).remove, principal.tenant_id, task_id)
    return {"removed": True, "sent": False}
