"""Real local FastAPI lifecycle with disposable storage and fictional tool effects."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from apps.api.app.dependencies.auth import get_principal
from apps.api.app.main import create_app
from core.exceptions.errors import ConfigurationError
from tests.unit.test_durable_actions import FictionalSend, principal, request
from workflows.runtime import build_runtime


@pytest.fixture
def durable_settings(settings, tmp_path: Path):
    return settings.model_copy(
        update={
            "action_store_path": str(tmp_path / "actions.sqlite3"),
            "action_store_encryption_key": SecretStr(
                base64.urlsafe_b64encode(os.urandom(32)).decode()
            ),
            "default_tenant_id": "fictional-a",
        }
    )


def application(settings, tool):
    runtime = build_runtime(settings)
    runtime.gateway.registry.register(tool)
    return create_app(settings, runtime)


def seed(app):
    return asyncio.run(app.state.runtime.approvals.create(request()))


def test_decision_and_status_survive_api_restart_without_reexecuting(durable_settings) -> None:
    first_tool = FictionalSend()
    app = application(durable_settings, first_tool)
    saved = seed(app)
    with TestClient(app) as client:
        pending = client.get("/api/v1/approvals/pending")
        assert pending.status_code == 200 and len(pending.json()) == 1
        decided = client.post(
            f"/api/v1/approvals/{saved.approval_id}/decision", json={"approve": True}
        )
        assert decided.status_code == 200
        assert decided.json()["execution"]["status"] == "executed"
    replacement_tool = FictionalSend()
    with TestClient(application(durable_settings, replacement_tool)) as client:
        tracked = client.get("/api/v1/approvals/tracked")
        assert tracked.status_code == 200
        assert tracked.headers["cache-control"] == "no-store, private"
        data = tracked.json()
        assert data["configured"] and data["mock_only"]
        assert len(data["items"]) == 1
        assert "payload_preview" not in data["items"][0]
        assert data["items"][0]["execution"]["state"] == "completed"
        assert "fictional-private-message" not in tracked.text
        detail = client.get(f"/api/v1/approvals/{saved.approval_id}")
        assert detail.status_code == 200 and detail.json()["execution"]["state"] == "completed"
        replay = client.post(f"/api/v1/approvals/{saved.approval_id}/execute")
        assert replay.status_code == 200 and replay.json()["status"] == "replayed"
        assert client.get("/api/v1/approvals/pending").json() == []
    assert first_tool.calls == 1 and replacement_tool.calls == 0


def test_failed_attempt_is_visible_after_restart_and_retry_is_blocked(durable_settings) -> None:
    tool = FictionalSend(TimeoutError("fictional timeout"))
    app = application(durable_settings, tool)
    saved = seed(app)
    with TestClient(app, raise_server_exceptions=False) as client:
        assert (
            client.post(
                f"/api/v1/approvals/{saved.approval_id}/decision", json={"approve": True}
            ).status_code
            == 500
        )
    replacement = FictionalSend()
    with TestClient(application(durable_settings, replacement)) as client:
        detail = client.get(f"/api/v1/approvals/{saved.approval_id}").json()
        assert detail["execution"]["state"] == "needs_review"
        assert detail["execution"]["error_code"] == "TimeoutError"
        assert client.post(f"/api/v1/approvals/{saved.approval_id}/execute").status_code == 409
    assert tool.calls == 1 and replacement.calls == 0


def test_cross_organization_requests_cannot_disclose_decide_or_execute(durable_settings) -> None:
    tool = FictionalSend()
    app = application(durable_settings, tool)
    saved = seed(app)
    app.dependency_overrides[get_principal] = lambda: principal("fictional-b")
    with TestClient(app) as client:
        assert client.get("/api/v1/approvals/tracked").json()["items"] == []
        assert client.get("/api/v1/approvals/pending").json() == []
        assert client.get(f"/api/v1/approvals/{saved.approval_id}").status_code == 404
        assert (
            client.post(
                f"/api/v1/approvals/{saved.approval_id}/decision", json={"approve": True}
            ).status_code
            == 404
        )
        assert client.post(f"/api/v1/approvals/{saved.approval_id}/execute").status_code == 404
    assert tool.calls == 0


@pytest.mark.parametrize(
    "path,method",
    [("tracked", "get"), ("pending", "get"), ("missing", "get"), ("missing/execute", "post")],
)
def test_viewers_cannot_access_approval_routes(durable_settings, path, method) -> None:
    with TestClient(application(durable_settings, FictionalSend())) as client:
        response = getattr(client, method)(
            f"/api/v1/approvals/{path}", headers={"X-Dev-Roles": "viewer"}
        )
        assert response.status_code == 403


def test_disabled_mode_reports_unconfigured_and_refuses_durable_execution(settings) -> None:
    with TestClient(application(settings, FictionalSend())) as client:
        data = client.get("/api/v1/approvals/tracked").json()
        assert data == {"configured": False, "mock_only": False, "items": [], "limit": 100}
        assert client.post("/api/v1/approvals/missing/execute").status_code == 503


def test_runtime_rejects_live_integrations_and_missing_key(durable_settings) -> None:
    for updates in ({"integrations_mode": "http"}, {"action_store_encryption_key": None}):
        with pytest.raises(ConfigurationError):
            build_runtime(durable_settings.model_copy(update=updates))


def test_blank_compose_default_leaves_storage_disabled(settings) -> None:
    configured = type(settings)(
        _env_file=None, action_store_path="", action_store_encryption_key=""
    )
    assert build_runtime(configured).action_store is None


def test_separate_process_api_restart_and_backup_rehearsal(durable_settings, tmp_path) -> None:
    app = application(durable_settings, FictionalSend())
    saved = seed(app)
    child = """
import json, sys
from contextlib import redirect_stdout
from fastapi.testclient import TestClient
from core.config.settings import Settings
from tests.unit.test_durable_actions import FictionalSend
from tests.unit.test_durable_action_routes import application
data=json.load(sys.stdin)
with redirect_stdout(sys.stderr):
    tool=FictionalSend()
    settings=Settings(_env_file=None, **data['settings'])
    with TestClient(application(settings, tool)) as client:
        prefix='/api/v1/approvals/'+data['id']
        response=client.post(prefix+'/decision',json={'approve':True}) if data['first'] else client.post(prefix+'/execute')
        assert response.status_code==200, response.status_code
        execution=response.json()['execution'] if data['first'] else response.json()
        tracked=client.get('/api/v1/approvals/tracked').json()
        assert tracked['items'][0]['execution']['state']=='completed'
print(json.dumps({'status':execution['status'],'result':execution['data'],'calls':tool.calls}))
"""
    values = {
        "environment": "test",
        "integrations_mode": "mock",
        "llm_provider": "mock",
        "readiness_checks_required": False,
        "default_tenant_id": "fictional-a",
        "log_level": "CRITICAL",
        "log_json": False,
        "action_store_path": durable_settings.action_store_path,
        "action_store_encryption_key": durable_settings.action_store_encryption_key.get_secret_value(),
    }

    def run(first):
        result = subprocess.run(  # noqa: S603 - fixed test program; fixture values use stdin
            [sys.executable, "-c", child],
            input=json.dumps({"settings": values, "first": first, "id": saved.approval_id}),
            text=True,
            capture_output=True,
            timeout=45,
            check=True,
        )
        assert values["action_store_encryption_key"] not in result.stdout + result.stderr
        return json.loads(result.stdout.splitlines()[-1])

    executed, replayed = run(True), run(False)
    assert executed["status"] == "executed" and executed["calls"] == 1
    assert replayed["status"] == "replayed" and replayed["calls"] == 0
    assert executed["result"] == replayed["result"]
    backup = tmp_path / "restored.sqlite3"
    with (
        closing(sqlite3.connect(values["action_store_path"])) as source,
        closing(sqlite3.connect(backup)) as target,
    ):
        source.backup(target)
    values["action_store_path"] = str(backup)
    restored = run(False)
    assert restored == replayed
