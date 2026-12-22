"""Private durable follow-up schedules; claims prepare drafts and never send."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, model_validator

from agents.followup.schemas import FollowUpTask
from core.exceptions.errors import ConflictError, NotFoundError
from schemas.conversations.models import Channel

MAX_TASKS = 200
LEASE_SECONDS = 120
MAX_PREPARATIONS = 3


def utc_stamp(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Use a timezone-aware schedule.")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


class FollowUpScheduleInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    lead_id: str = Field(min_length=1, max_length=100)
    contact_first_name: str = Field(min_length=1, max_length=100)
    channel: Literal[Channel.EMAIL, Channel.WHATSAPP]
    due_at: AwareDatetime = Field(strict=True)
    knowledge_query: str = Field(min_length=3, max_length=1000)
    email: str | None = Field(default=None, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    to_e164: str | None = Field(default=None, pattern=r"^\+[1-9]\d{6,14}$")
    last_inbound_at: AwareDatetime | None = Field(default=None, strict=True)
    consent_whatsapp: StrictBool = False
    customer_replied_since: StrictBool = False

    @model_validator(mode="after")
    def contact_for_channel(self) -> FollowUpScheduleInput:
        if self.channel == Channel.EMAIL and not self.email:
            raise ValueError("Provide an email address.")
        if self.channel == Channel.WHATSAPP and not self.to_e164:
            raise ValueError("Provide a WhatsApp number.")
        return self


class FollowUpTasks:
    def __init__(self, path: str) -> None:
        self.path = Path(path)

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute(
            "CREATE TABLE IF NOT EXISTS followup_tasks ("
            "tenant TEXT NOT NULL,id TEXT NOT NULL,lead_id TEXT NOT NULL,channel TEXT NOT NULL,"
            "due_at TEXT NOT NULL,state TEXT NOT NULL,created TEXT NOT NULL,created_by TEXT NOT NULL,"
            "preparation_attempts INTEGER NOT NULL,claim_token TEXT,lease_until TEXT,result TEXT,"
            "prepared_by TEXT,prepared_at TEXT,task TEXT NOT NULL,PRIMARY KEY(tenant,id))"
        )
        db.execute("CREATE INDEX IF NOT EXISTS followup_due ON followup_tasks(state,due_at)")
        return db

    def create(self, tenant: str, body: FollowUpScheduleInput, actor: str) -> dict[str, Any]:
        task_id = uuid4().hex
        task = FollowUpTask(task_id=task_id, **body.model_dump())
        due = utc_stamp(body.due_at)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            count = db.execute(
                "SELECT count(*) FROM followup_tasks WHERE tenant=?", (tenant,)
            ).fetchone()[0]
            if count >= MAX_TASKS:
                raise ConflictError("Keep up to 200 follow-up tasks. Remove old records first.")
            db.execute(
                "INSERT INTO followup_tasks (tenant,id,lead_id,channel,due_at,state,created,created_by,"
                "preparation_attempts,task) VALUES (?,?,?,?,?,'scheduled',?,?,0,?)",
                (
                    tenant,
                    task_id,
                    body.lead_id,
                    body.channel.value,
                    due,
                    utc_stamp(datetime.now(UTC)),
                    actor,
                    task.model_dump_json(),
                ),
            )
        return self.read(tenant, task_id)

    def list_tasks(self, tenant: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT id,lead_id,channel,due_at,state,created,created_by,preparation_attempts,"
                    "prepared_by,prepared_at FROM followup_tasks WHERE tenant=? ORDER BY due_at,id",
                    (tenant,),
                ).fetchall()
            ]

    def read(self, tenant: str, task_id: str) -> dict[str, Any]:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT id,lead_id,channel,due_at,state,created,created_by,preparation_attempts,"
                "prepared_by,prepared_at,task,result FROM followup_tasks WHERE tenant=? AND id=?",
                (tenant, task_id),
            ).fetchone()
        if row is None:
            raise NotFoundError("Follow-up task not found in this organization.")
        record = dict(row)
        record["task"] = json.loads(record["task"])
        record["result"] = json.loads(record["result"]) if record["result"] else None
        return record

    def claim(self, tenant: str | None, now: datetime) -> dict[str, Any] | None:
        stamp = utc_stamp(now)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "UPDATE followup_tasks SET state='needs_review',claim_token=NULL,lease_until=NULL,"
                "result=?,prepared_at=?,prepared_by='scheduled-worker' "
                "WHERE (? IS NULL OR tenant=?) AND state='preparing' AND lease_until<=? "
                "AND preparation_attempts>=?",
                (
                    json.dumps(
                        {
                            "plan": None,
                            "error": "Preparation interrupted too many times; staff review required.",
                        }
                    ),
                    stamp,
                    tenant,
                    tenant,
                    stamp,
                    MAX_PREPARATIONS,
                ),
            )
            row = db.execute(
                "SELECT tenant,id,task FROM followup_tasks WHERE (? IS NULL OR tenant=?) "
                "AND due_at<=? AND (state='scheduled' OR (state='preparing' AND lease_until<=?)) "
                "AND preparation_attempts<? ORDER BY due_at,id LIMIT 1",
                (tenant, tenant, stamp, stamp, MAX_PREPARATIONS),
            ).fetchone()
            if row is None:
                return None
            token = uuid4().hex
            db.execute(
                "UPDATE followup_tasks SET state='preparing',claim_token=?,lease_until=?,"
                "preparation_attempts=preparation_attempts+1 WHERE tenant=? AND id=?",
                (
                    token,
                    utc_stamp(now + timedelta(seconds=LEASE_SECONDS)),
                    row["tenant"],
                    row["id"],
                ),
            )
            return {
                "tenant": row["tenant"],
                "id": row["id"],
                "token": token,
                "task": FollowUpTask.model_validate_json(row["task"]),
            }

    def finish(
        self, claim: dict[str, Any], result: dict[str, Any], state: str, actor: str, now: datetime
    ) -> bool:
        if state not in {"prepared", "needs_review"}:
            raise ValueError("Invalid preparation outcome.")
        stamp = utc_stamp(now)
        with closing(self._connect()) as db, db:
            return (
                db.execute(
                    "UPDATE followup_tasks SET state=?,result=?,prepared_by=?,prepared_at=?,"
                    "claim_token=NULL,lease_until=NULL WHERE tenant=? AND id=? AND state='preparing' "
                    "AND claim_token=? AND lease_until>?",
                    (
                        state,
                        json.dumps(result, ensure_ascii=False),
                        actor,
                        stamp,
                        claim["tenant"],
                        claim["id"],
                        claim["token"],
                        stamp,
                    ),
                ).rowcount
                == 1
            )

    def cancel(self, tenant: str, task_id: str) -> dict[str, Any]:
        with closing(self._connect()) as db, db:
            changed = db.execute(
                "UPDATE followup_tasks SET state='cancelled',claim_token=NULL,lease_until=NULL,"
                "result=NULL,prepared_by=NULL,prepared_at=NULL WHERE tenant=? AND id=?",
                (tenant, task_id),
            ).rowcount
            if not changed:
                raise NotFoundError("Follow-up task not found in this organization.")
        return self.read(tenant, task_id)

    def remove(self, tenant: str, task_id: str) -> None:
        with closing(self._connect()) as db, db:
            if (
                db.execute(
                    "DELETE FROM followup_tasks WHERE tenant=? AND id=?", (tenant, task_id)
                ).rowcount
                != 1
            ):
                raise NotFoundError("Follow-up task not found in this organization.")
