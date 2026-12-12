"""Private evaluation snapshots, separate from all source retrieval tables."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from core.exceptions.errors import ConflictError, DomainValidationError, NotFoundError
from knowledge.evaluation.supplied_sources import EvaluationSet

MAX_SAVED_SETS = 20


class SavedSetInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)
    checks: EvaluationSet

    @field_validator("name")
    @classmethod
    def readable_name(cls, value: str) -> str:
        if re.search(r"[\x00-\x1f\x7f]", value):
            raise ValueError("Use a readable question-set name.")
        return value


class SavedQuestionSets:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute(
            "CREATE TABLE IF NOT EXISTS agent_question_sets ("
            "tenant TEXT NOT NULL, agent TEXT NOT NULL, id TEXT NOT NULL, "
            "name TEXT NOT NULL, audience TEXT NOT NULL, case_count INTEGER NOT NULL, "
            "created TEXT NOT NULL, created_by TEXT NOT NULL, checks TEXT NOT NULL, "
            "PRIMARY KEY(tenant,agent,id))"
        )
        return db

    def list_sets(self, tenant: str, agent: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT id,name,audience,case_count,created,created_by "
                    "FROM agent_question_sets WHERE tenant=? AND agent=? ORDER BY created DESC,id",
                    (tenant, agent),
                ).fetchall()
            ]

    def read(self, tenant: str, agent: str, set_id: str) -> dict[str, Any]:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT id,name,audience,case_count,created,created_by,checks "
                "FROM agent_question_sets WHERE tenant=? AND agent=? AND id=?",
                (tenant, agent, set_id),
            ).fetchone()
        if row is None:
            raise NotFoundError("Question set not found in this agent's workspace.")
        result = dict(row)
        result["checks"] = json.loads(result["checks"])
        return result

    def save(self, tenant: str, agent: str, body: SavedSetInput, actor: str) -> dict[str, Any]:
        if body.checks.agent_id != agent:
            raise DomainValidationError("Choose questions saved for this agent.")
        checks = body.checks.model_dump(mode="json")
        encoded = json.dumps(checks, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        # Exact normalized retries are one snapshot, scoped independently per owner.
        set_id = hashlib.sha256((body.name + "\0" + encoded).encode()).hexdigest()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT 1 FROM agent_question_sets WHERE tenant=? AND agent=? AND id=?",
                (tenant, agent, set_id),
            ).fetchone()
            if existing is None:
                count = db.execute(
                    "SELECT count(*) FROM agent_question_sets WHERE tenant=? AND agent=?",
                    (tenant, agent),
                ).fetchone()[0]
                if count >= MAX_SAVED_SETS:
                    raise ConflictError("Keep up to 20 question sets per agent. Remove one first.")
                db.execute(
                    "INSERT INTO agent_question_sets "
                    "(tenant,agent,id,name,audience,case_count,created,created_by,checks) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        tenant,
                        agent,
                        set_id,
                        body.name,
                        body.checks.audience,
                        len(body.checks.cases),
                        datetime.now(UTC).isoformat(),
                        actor,
                        encoded,
                    ),
                )
        return self.read(tenant, agent, set_id)

    def remove(self, tenant: str, agent: str, set_id: str) -> None:
        with closing(self._connect()) as db, db:
            result = db.execute(
                "DELETE FROM agent_question_sets WHERE tenant=? AND agent=? AND id=?",
                (tenant, agent, set_id),
            )
            if result.rowcount != 1:
                raise NotFoundError("Question set not found in this agent's workspace.")
