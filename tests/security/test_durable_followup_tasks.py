"""Durable schedules prepare scoped drafts, without any outbound request."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from apps.api.app.main import create_app
from apps.worker.tasks.followup_scheduler import prepare_due, run_scheduler
from core.config.settings import AuthMode, Environment, Settings
from core.exceptions.errors import ConfigurationError, ConflictError, NotFoundError
from tests.security.test_assigned_source_api_isolation import FixtureVerifier, headers
from workflows.followup_tasks import LEASE_SECONDS, FollowUpScheduleInput, FollowUpTasks

ROOT = "/api/v1/followups"
NOW = datetime(2030, 1, 1, tzinfo=UTC)
TEXT = "Fictional scheduledmarker gardens allow two visits."


def payload(**patch):
    return {
        "lead_id": "fictional-lead",
        "contact_first_name": "Demo",
        "channel": "email",
        "email": "fictional@example.test",
        "due_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
        "knowledge_query": "scheduledmarker gardens",
        **patch,
    }


def validated(**patch):
    return FollowUpScheduleInput.model_validate_json(json.dumps(payload(**patch)))


@contextmanager
def workspace(path, *, knowledge=True, tasks=True):
    app = create_app(
        Settings(
            _env_file=None,
            environment=Environment.TEST,
            auth_mode=AuthMode.TOKEN,
            agent_knowledge_path=str(path / "sources.sqlite3") if knowledge else None,
            followup_task_path=str(path / "tasks.sqlite3") if tasks else None,
            rate_limit_per_minute=10000,
        )
    )
    app.state.token_verifier = FixtureVerifier()
    with TestClient(app) as client:
        yield client, app.state.runtime


def create(client, identity="a-manager", **patch):
    response = client.post(ROOT, headers=headers(identity), json=payload(**patch))
    assert response.status_code == 200, response.text
    assert response.json()["sent"] is False
    return response.json()["task"]


def test_local_api_restart_due_scope_cancel_and_prepare_without_delivery(tmp_path):
    with workspace(tmp_path) as (client, runtime):
        source = client.post(
            "/api/v1/knowledge/agents/followup/sources",
            headers=headers(),
            json={
                "kind": "text",
                "title": "Fictional follow-up policy",
                "text": TEXT,
                "customer_safe": True,
            },
        )
        assert source.status_code == 200
        due = create(client)
        future = create(client, due_at=(datetime.now(UTC) + timedelta(hours=1)).isoformat())
        cancelled = create(client)
        foreign = create(client, "b-manager")
        assert (
            client.post(ROOT + "/" + cancelled["id"] + "/cancel", headers=headers()).json()["task"][
                "state"
            ]
            == "cancelled"
        )
        for method, suffix in [("GET", ""), ("POST", "/cancel"), ("DELETE", "")]:
            assert (
                client.request(
                    method, ROOT + "/" + due["id"] + suffix, headers=headers("b-manager")
                ).status_code
                == 404
            )
        assert client.get(ROOT, headers=headers()).headers["cache-control"] == "no-store, private"
    with workspace(tmp_path) as (client, runtime):
        scan = client.post(ROOT + "/prepare-due", headers=headers())
        assert scan.status_code == 200 and scan.json() == {
            "claimed": 1,
            "prepared": 1,
            "needs_review": 0,
            "discarded": 0,
            "sent": False,
        }
        saved = client.get(ROOT + "/" + due["id"], headers=headers("a-viewer")).json()["task"]
        assert saved["state"] == "prepared" and saved["preparation_attempts"] == 1
        assert saved["prepared_by"] == "a-manager"
        action = saved["result"]["plan"]["actions"][0]
        assert action["draft_text"] == TEXT and action["requires_approval"] is True
        assert action["send_status"] is None and action["approval_id"] is None
        assert action["citations"][0]["document_id"].startswith("tenant-a:")
        assert (
            client.get(ROOT + "/" + future["id"], headers=headers()).json()["task"]["state"]
            == "scheduled"
        )
        assert (
            client.get(ROOT + "/" + foreign["id"], headers=headers("b-manager")).json()["task"][
                "state"
            ]
            == "scheduled"
        )
        assert client.post(ROOT + "/prepare-due", headers=headers()).json()["claimed"] == 0
        assert runtime.email_sender.outbox == [] and runtime.integrations.whatsapp.outbox == []
        assert client.get("/api/v1/approvals/pending", headers=headers()).json() == []
        assert (
            client.post(ROOT + "/" + due["id"] + "/cancel", headers=headers()).json()["task"][
                "result"
            ]
            is None
        )
        assert client.delete(ROOT + "/" + due["id"], headers=headers()).json() == {
            "removed": True,
            "sent": False,
        }
    with workspace(tmp_path) as (client, _):
        assert client.get(ROOT + "/" + due["id"], headers=headers()).status_code == 404
        assert "task" not in client.get(ROOT, headers=headers()).json()["tasks"][0]


@pytest.mark.parametrize(
    "patch",
    [
        {"due_at": "2030-01-01T10:00:00"},
        {"due_at": 1893456000},
        {"dispatch": True},
        {"tenant": "tenant-b"},
        {"created_by": "forged"},
        {"status": "prepared"},
        {"consent_whatsapp": "yes"},
        {"email": "invalid"},
        {"knowledge_query": " "},
        {"channel": "phone"},
        {"customer_replied_since": 1},
        {"channel": "whatsapp", "to_e164": "invalid"},
        {"channel": "whatsapp", "to_e164": None},
        {"email": None},
    ],
)
def test_invalid_schedules_are_not_persisted(tmp_path, patch):
    with workspace(tmp_path) as (client, _):
        assert client.post(ROOT, headers=headers(), json=payload(**patch)).status_code == 422
        assert client.get(ROOT, headers=headers()).json()["tasks"] == []


def test_auth_configuration_and_request_bounds(tmp_path):
    with workspace(tmp_path) as (client, _):
        for method, suffix in [
            ("GET", ""),
            ("POST", ""),
            ("GET", "/unknown"),
            ("DELETE", "/unknown"),
            ("POST", "/prepare-due"),
            ("POST", "/unknown/cancel"),
        ]:
            assert client.request(method, ROOT + suffix).status_code == 401
        for suffix in ["", "/prepare-due", "/unknown/cancel"]:
            assert (
                client.post(ROOT + suffix, headers=headers("a-viewer"), json=payload()).status_code
                == 403
            )
        assert client.delete(ROOT + "/unknown", headers=headers("a-viewer")).status_code == 403
        assert client.post(ROOT, headers=headers(), content=b"x" * 32769).status_code == 413
    with workspace(tmp_path / "no-tasks", tasks=False) as (client, _):
        assert client.get(ROOT, headers=headers()).status_code == 503
    with workspace(tmp_path / "no-knowledge", knowledge=False) as (client, _):
        assert client.post(ROOT + "/prepare-due", headers=headers()).status_code == 503


@pytest.mark.parametrize(
    "patch",
    [
        {"channel": "whatsapp", "to_e164": "+971500000001", "consent_whatsapp": False},
        {"customer_replied_since": True},
        {"channel": "whatsapp", "to_e164": "+971500000001", "consent_whatsapp": True},
        {"knowledge_query": "foreignonlymarker gardens"},
    ],
)
def test_consent_reply_window_and_missing_own_knowledge_require_review(tmp_path, patch):
    with workspace(tmp_path) as (client, runtime):
        client.post(
            "/api/v1/knowledge/agents/documents/sources",
            headers=headers(),
            json={
                "kind": "text",
                "title": "Foreign agent policy",
                "text": "Fictional foreignonlymarker gardens allow visits.",
                "customer_safe": True,
            },
        )
        task = create(client, **patch)
        response = client.post(ROOT + "/prepare-due", headers=headers())
        assert response.json()["needs_review"] == 1
        result = client.get(ROOT + "/" + task["id"], headers=headers()).json()["task"]["result"]
        assert result["plan"]["actions"] == []
        assert runtime.email_sender.outbox == [] and runtime.integrations.whatsapp.outbox == []


def test_claims_are_exclusive_and_expired_tokens_cannot_commit(tmp_path):
    store = FollowUpTasks(str(tmp_path / "tasks.sqlite3"))
    task = store.create("a", validated(due_at=NOW.isoformat()), "manager")
    with ThreadPoolExecutor(max_workers=8) as pool:
        claims = [
            row for row in pool.map(lambda _: store.claim("a", NOW), range(8)) if row is not None
        ]
    assert len(claims) == 1
    old = claims[0]
    later = NOW + timedelta(seconds=LEASE_SECONDS)
    assert not store.finish(old, {}, "prepared", "worker", later)
    new = store.claim("a", later)
    assert new["token"] != old["token"]
    assert not store.finish(old, {}, "prepared", "worker", later)
    assert store.finish(
        new, {"plan": None, "error": "Fictional result"}, "needs_review", "worker", later
    )
    assert store.read("a", task["id"])["preparation_attempts"] == 2
    with pytest.raises(ValueError):
        store.finish(new, {}, "sent", "worker", later)


@pytest.mark.parametrize("operation", ["cancel", "remove"])
def test_cancel_or_remove_fences_pending_preparation(tmp_path, operation):
    store = FollowUpTasks(str(tmp_path / "tasks.sqlite3"))
    task = store.create("a", validated(due_at=NOW.isoformat()), "manager")
    claim = store.claim("a", NOW)
    getattr(store, operation)("a", task["id"])
    assert not store.finish(claim, {"plan": "late"}, "prepared", "worker", NOW)
    assert store.claim("a", NOW) is None
    if operation == "remove":
        with pytest.raises(NotFoundError):
            store.remove("a", task["id"])
    else:
        assert store.cancel("a", task["id"])["state"] == "cancelled"


def test_interrupted_preparation_is_bounded_and_quota_is_atomic(tmp_path, monkeypatch):
    monkeypatch.setattr("workflows.followup_tasks.MAX_TASKS", 3)
    store = FollowUpTasks(str(tmp_path / "tasks.sqlite3"))

    def create_one(_):
        try:
            return store.create("a", validated(due_at=NOW.isoformat()), "manager")
        except ConflictError:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        tasks = [row for row in pool.map(create_one, range(8)) if row is not None]
    assert len(tasks) == 3
    # Isolate one crashed task and exhaust exactly three leases.
    for row in tasks[1:]:
        store.cancel("a", row["id"])
    for index in range(3):
        assert store.claim(None, NOW + timedelta(seconds=LEASE_SECONDS * index)) is not None
    assert store.claim(None, NOW + timedelta(seconds=LEASE_SECONDS * 3)) is None
    assert store.read("a", tasks[0]["id"])["state"] == "needs_review"
    with pytest.raises(NotFoundError):
        store.cancel("b", tasks[0]["id"])
    with pytest.raises(ValueError):
        store.claim(None, datetime(2030, 1, 1))


@pytest.mark.parametrize(
    "patch",
    [
        {},
        {"followup_task_path": "fictional.sqlite3"},
        {"agent_knowledge_path": "fictional.sqlite3"},
    ],
)
def test_enabled_scheduler_requires_both_stores(patch):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, followup_scheduler_enabled=True, **patch)


@pytest.mark.asyncio
async def test_background_loop_prepares_once_and_stops(tmp_path, monkeypatch):
    from workflows.runtime import build_runtime

    runtime = build_runtime(
        Settings(
            _env_file=None,
            environment=Environment.TEST,
            followup_task_path=str(tmp_path / "tasks.sqlite3"),
            agent_knowledge_path=str(tmp_path / "sources.sqlite3"),
        )
    )
    await runtime.initialize()
    stop = asyncio.Event()

    async def tick(_):
        stop.set()
        raise RuntimeError("Fictional tick failure")

    scanner = AsyncMock(side_effect=tick)
    monkeypatch.setattr("apps.worker.tasks.followup_scheduler.prepare_due", scanner)
    await run_scheduler(runtime, stop)
    scanner.assert_awaited_once()
    with pytest.raises(ConfigurationError):
        runtime.followup_tasks = None
        await prepare_due(runtime)
    await runtime.shutdown()


@pytest.mark.asyncio
async def test_agent_failure_is_retained_for_staff_review(tmp_path, monkeypatch):
    from workflows.runtime import build_runtime

    runtime = build_runtime(
        Settings(
            _env_file=None,
            environment=Environment.TEST,
            followup_task_path=str(tmp_path / "tasks.sqlite3"),
            agent_knowledge_path=str(tmp_path / "sources.sqlite3"),
        )
    )
    await runtime.initialize()
    task = runtime.followup_tasks.create("a", validated(due_at=NOW.isoformat()), "manager")
    monkeypatch.setattr(
        runtime.agents.get("followup"),
        "run",
        AsyncMock(side_effect=RuntimeError("fictional private detail")),
    )
    counts = await prepare_due(runtime, "a", now=NOW)
    assert counts["needs_review"] == 1 and counts["sent"] is False
    assert "private detail" not in json.dumps(runtime.followup_tasks.read("a", task["id"]))
    await runtime.shutdown()


@pytest.mark.asyncio
async def test_periodic_loop_prepares_a_durable_task_without_delivery(tmp_path, monkeypatch):
    from workflows.runtime import build_runtime

    runtime = build_runtime(
        Settings(
            _env_file=None,
            environment=Environment.TEST,
            followup_task_path=str(tmp_path / "tasks.sqlite3"),
            agent_knowledge_path=str(tmp_path / "sources.sqlite3"),
            followup_scheduler_enabled=True,
        )
    )
    await runtime.initialize()
    runtime.assigned_sources.add(
        "a", "followup", "Fictional periodic policy", "text", [TEXT], customer_safe=True
    )
    task = runtime.followup_tasks.create("a", validated(), "manager")
    stop = asyncio.Event()
    completed = asyncio.Event()

    async def observed_tick(*args, **kwargs):
        result = await prepare_due(*args, **kwargs)
        completed.set()
        return result

    monkeypatch.setattr("apps.worker.tasks.followup_scheduler.prepare_due", observed_tick)
    worker = asyncio.create_task(run_scheduler(runtime, stop))
    try:
        await asyncio.wait_for(completed.wait(), timeout=5)
        assert runtime.followup_tasks.read("a", task["id"])["state"] == "prepared"
        assert runtime.email_sender.outbox == [] and runtime.integrations.whatsapp.outbox == []
    finally:
        stop.set()
        await worker
        await runtime.shutdown()


@pytest.mark.asyncio
async def test_cancel_during_agent_preparation_discards_result(tmp_path, monkeypatch):
    from workflows.runtime import build_runtime

    runtime = build_runtime(
        Settings(
            _env_file=None,
            environment=Environment.TEST,
            followup_task_path=str(tmp_path / "tasks.sqlite3"),
            agent_knowledge_path=str(tmp_path / "sources.sqlite3"),
        )
    )
    await runtime.initialize()
    task = runtime.followup_tasks.create("a", validated(due_at=NOW.isoformat()), "manager")
    agent = runtime.agents.get("followup")
    original = agent.run

    async def cancel_first(*args, **kwargs):
        runtime.followup_tasks.cancel("a", task["id"])
        return await original(*args, **kwargs)

    monkeypatch.setattr(agent, "run", cancel_first)
    result = await prepare_due(runtime, "a", now=NOW)
    assert result["discarded"] == 1
    assert runtime.followup_tasks.read("a", task["id"])["result"] is None
    await runtime.shutdown()


@pytest.mark.asyncio
async def test_worker_starts_and_cleans_up_enabled_scheduler(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from apps.worker import main

    settings = Settings(
        _env_file=None,
        environment=Environment.TEST,
        followup_scheduler_enabled=True,
        followup_task_path=str(tmp_path / "tasks.sqlite3"),
        agent_knowledge_path=str(tmp_path / "sources.sqlite3"),
    )
    runtime = SimpleNamespace(initialize=AsyncMock(), shutdown=AsyncMock())
    redis = SimpleNamespace(aclose=AsyncMock())
    started = asyncio.Event()
    stopped = asyncio.Event()

    async def scheduler(_, stop):
        started.set()
        try:
            await stop.wait()
        finally:
            stopped.set()

    async def reserve(*args, **kwargs):
        await started.wait()
        raise asyncio.CancelledError()

    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(main, "configure_logging", lambda *args, **kwargs: None)
    monkeypatch.setattr(main, "build_runtime", lambda _: runtime)
    monkeypatch.setattr(main, "create_redis_client", lambda _: redis)
    monkeypatch.setattr(main, "run_scheduler", scheduler)
    monkeypatch.setattr(main, "reserve_job", reserve)
    monkeypatch.setattr(asyncio.get_running_loop(), "add_signal_handler", lambda *args: None)
    with pytest.raises(asyncio.CancelledError):
        await main.run_worker()
    assert stopped.is_set()
    runtime.initialize.assert_awaited_once()
    runtime.shutdown.assert_awaited_once()
    redis.aclose.assert_awaited_once()
