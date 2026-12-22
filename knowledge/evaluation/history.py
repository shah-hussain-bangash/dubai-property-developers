"""Private, explicitly saved evaluation results with bounded manual retention."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from core.exceptions.errors import ConflictError, DomainValidationError, NotFoundError
from knowledge.assigned_sources import AssignedSources
from knowledge.evaluation.saved_sets import SavedSetInput
from knowledge.evaluation.supplied_sources import evaluate_sources

MAX_SAVED_RUNS = 20


class EvaluationRuns:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute(
            "CREATE TABLE IF NOT EXISTS agent_evaluation_runs ("
            "tenant TEXT NOT NULL, agent TEXT NOT NULL, id TEXT NOT NULL, name TEXT NOT NULL, "
            "audience TEXT NOT NULL, created TEXT NOT NULL, created_by TEXT NOT NULL, "
            "evaluated INTEGER NOT NULL, passed INTEGER NOT NULL, failed INTEGER NOT NULL, "
            "checks_revision TEXT NOT NULL, source_revision TEXT NOT NULL, details TEXT NOT NULL, "
            "PRIMARY KEY(tenant,agent,id))"
        )
        return db

    def list_runs(self, tenant: str, agent: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT id,name,audience,created,created_by,evaluated,passed,failed,"
                    "checks_revision,source_revision FROM agent_evaluation_runs "
                    "WHERE tenant=? AND agent=? ORDER BY created DESC,id",
                    (tenant, agent),
                ).fetchall()
            ]

    def read(self, tenant: str, agent: str, run_id: str) -> dict[str, Any]:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT id,name,audience,created,created_by,evaluated,passed,failed,"
                "checks_revision,source_revision,details FROM agent_evaluation_runs "
                "WHERE tenant=? AND agent=? AND id=?",
                (tenant, agent, run_id),
            ).fetchone()
        if row is None:
            raise NotFoundError("Saved evaluation not found in this agent's workspace.")
        record = dict(row)
        details = json.loads(record.pop("details"))
        return {**record, **details}

    def record(
        self, store: AssignedSources, tenant: str, agent: str, body: SavedSetInput, actor: str
    ) -> dict[str, Any]:
        if body.checks.agent_id != agent:
            raise DomainValidationError("Choose questions saved for this agent.")
        captured = store.capture(tenant, agent)
        manifest = captured.manifest()
        report = evaluate_sources(captured, tenant, agent, body.checks)
        checks = body.checks.model_dump(mode="json")
        checks_revision = hashlib.sha256(
            json.dumps(checks, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        details = {"checks": checks, "report": report, "knowledge_snapshot": manifest}
        run_id = uuid4().hex
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            count = db.execute(
                "SELECT count(*) FROM agent_evaluation_runs WHERE tenant=? AND agent=?",
                (tenant, agent),
            ).fetchone()[0]
            if count >= MAX_SAVED_RUNS:
                raise ConflictError("Keep up to 20 saved runs per agent. Remove one first.")
            db.execute(
                "INSERT INTO agent_evaluation_runs "
                "(tenant,agent,id,name,audience,created,created_by,evaluated,passed,failed,"
                "checks_revision,source_revision,details) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    tenant,
                    agent,
                    run_id,
                    body.name,
                    body.checks.audience,
                    datetime.now(UTC).isoformat(),
                    actor,
                    report["evaluated"],
                    report["passed"],
                    report["failed"],
                    checks_revision,
                    manifest["revision"],
                    json.dumps(details, ensure_ascii=False),
                ),
            )
        return self.read(tenant, agent, run_id)

    def remove(self, tenant: str, agent: str, run_id: str) -> None:
        with closing(self._connect()) as db, db:
            result = db.execute(
                "DELETE FROM agent_evaluation_runs WHERE tenant=? AND agent=? AND id=?",
                (tenant, agent, run_id),
            )
            if result.rowcount != 1:
                raise NotFoundError("Saved evaluation not found in this agent's workspace.")
