"""Opt-in encrypted approvals and fail-closed mock action outcomes.

Unfinished attempts are never leased away or retried automatically. This is not
an external exactly-once guarantee or an enabled live-provider integration.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4
from weakref import WeakValueDictionary

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core.exceptions.errors import (
    ConfigurationError,
    ConflictError,
    DomainValidationError,
    NotFoundError,
)
from core.policies.approvals import ApprovalRequest, ApprovalStatus, InMemoryApprovalStore
from core.resilience.idempotency import make_idempotency_key

MAX_ACTION_BYTES = 256_000
MAX_ACTION_RECORDS = 200


def canonical(value: Any) -> bytes:
    try:
        encoded = json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    except (TypeError, ValueError):
        raise DomainValidationError("Durable actions require JSON-compatible values.") from None
    if len(encoded) > MAX_ACTION_BYTES:
        raise DomainValidationError("The durable action exceeds the 256 KB limit.")
    return encoded


class ActionDatabase:
    def __init__(self, path: str, key: str) -> None:
        self.path = Path(path)
        try:
            raw = base64.b64decode(key, altchars=b"-_", validate=True)
            if len(raw) != 32:
                raise ValueError()
            self._cipher = AESGCM(raw)
        except (ValueError, TypeError):
            raise ConfigurationError(
                "ACTION_STORE_ENCRYPTION_KEY must encode 32 random bytes as base64."
            ) from None
        self.approvals = SqliteApprovalStore(self)
        self.executions = SqliteExecutionStore(self)

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        db = sqlite3.connect(self.path, timeout=5)
        try:
            self.path.chmod(0o600)
            db.row_factory = sqlite3.Row
            db.execute(
                "CREATE TABLE IF NOT EXISTS durable_approvals (seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT UNIQUE NOT NULL,tenant TEXT NOT NULL,action_key TEXT NOT NULL,status TEXT NOT NULL,data BLOB NOT NULL)"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS durable_approval_owner ON durable_approvals(tenant,seq)"
            )
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS durable_active_approval ON durable_approvals(action_key) WHERE status IN ('pending','approved')"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS durable_executions (action_key TEXT PRIMARY KEY,tenant TEXT NOT NULL,state TEXT NOT NULL,data BLOB NOT NULL)"
            )
            return db
        except BaseException:
            db.close()
            raise

    def encrypt(self, kind: str, tenant: str, identity: str, value: Any) -> bytes:
        nonce = os.urandom(12)
        return (
            b"DPA1"
            + nonce
            + self._cipher.encrypt(nonce, canonical(value), canonical([kind, tenant, identity]))
        )

    def decrypt(self, kind: str, tenant: str, identity: str, value: bytes) -> Any:
        try:
            if (
                not isinstance(value, bytes)
                or not value.startswith(b"DPA1")
                or not 32 <= len(value) <= MAX_ACTION_BYTES + 32
            ):
                raise ValueError()
            return json.loads(
                self._cipher.decrypt(value[4:16], value[16:], canonical([kind, tenant, identity]))
            )
        except (InvalidTag, ValueError, TypeError):
            raise ConfigurationError(
                "Stored action data could not be authenticated. Check the private key and database."
            ) from None


class SqliteApprovalStore:
    def __init__(self, database: ActionDatabase) -> None:
        self.db = database

    def _load(self, row: sqlite3.Row) -> ApprovalRequest:
        request = ApprovalRequest.model_validate(
            self.db.decrypt("approval", row["tenant"], row["id"], row["data"])
        )
        if (
            request.approval_id,
            request.tenant_id,
            request.idempotency_key,
            request.status.value,
        ) != (row["id"], row["tenant"], row["action_key"], row["status"]):
            raise ConfigurationError(
                "Stored approval metadata does not match its protected record."
            )
        return request

    def _write(self, db: sqlite3.Connection, request: ApprovalRequest) -> None:
        db.execute(
            "UPDATE durable_approvals SET status=?,data=? WHERE id=? AND tenant=?",
            (
                request.status.value,
                self.db.encrypt(
                    "approval",
                    request.tenant_id,
                    request.approval_id,
                    request.model_dump(mode="json"),
                ),
                request.approval_id,
                request.tenant_id,
            ),
        )

    def _current(self, db: sqlite3.Connection, row: sqlite3.Row) -> ApprovalRequest:
        request = self._load(row)
        previous = request.status
        InMemoryApprovalStore._expire_if_due(request)
        if request.status != previous:
            self._write(db, request)
        return request

    async def create(self, request: ApprovalRequest) -> ApprovalRequest:
        return await asyncio.to_thread(self._create, request.model_copy(deep=True))

    def _create(self, request: ApprovalRequest) -> ApprovalRequest:
        canonical(request.payload)
        if request.status != ApprovalStatus.PENDING:
            raise DomainValidationError(
                "New durable approvals must start pending a human decision."
            )
        expected = make_idempotency_key(
            request.tool_name,
            request.payload,
            request.tenant_id,
            agent_id=request.requested_by_agent,
        )
        if (
            request.idempotency_key != expected
            or request.created_at.utcoffset() is None
            or request.expires_at.utcoffset() is None
        ):
            raise DomainValidationError(
                "Use a current agent-scoped action identity and aware timestamps."
            )
        InMemoryApprovalStore._expire_if_due(request)
        with closing(self.db.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute(
                "SELECT 1 FROM durable_approvals WHERE id=?", (request.approval_id,)
            ).fetchone():
                raise ConflictError("Approval identifier already exists.")
            active = db.execute(
                "SELECT * FROM durable_approvals WHERE action_key=? AND status IN ('pending','approved')",
                (request.idempotency_key,),
            ).fetchone()
            if active is not None:
                existing = self._current(db, active)
                if existing.status in {ApprovalStatus.PENDING, ApprovalStatus.APPROVED}:
                    if (
                        existing.tenant_id,
                        existing.requested_by_agent,
                        existing.tool_name,
                        existing.payload,
                    ) != (
                        request.tenant_id,
                        request.requested_by_agent,
                        request.tool_name,
                        request.payload,
                    ):
                        raise ConflictError("The action identity belongs to a different request.")
                    return existing
            if (
                db.execute(
                    "SELECT count(*) FROM durable_approvals WHERE tenant=?", (request.tenant_id,)
                ).fetchone()[0]
                >= MAX_ACTION_RECORDS
            ):
                raise ConflictError(
                    "Durable approval storage is full; administrator retention review is required."
                )
            db.execute(
                "INSERT INTO durable_approvals(id,tenant,action_key,status,data) VALUES (?,?,?,?,?)",
                (
                    request.approval_id,
                    request.tenant_id,
                    request.idempotency_key,
                    request.status.value,
                    self.db.encrypt(
                        "approval",
                        request.tenant_id,
                        request.approval_id,
                        request.model_dump(mode="json"),
                    ),
                ),
            )
        return request

    async def get(self, approval_id: str) -> ApprovalRequest:
        return await asyncio.to_thread(self._get, approval_id)

    def _get(self, approval_id: str) -> ApprovalRequest:
        with closing(self.db.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM durable_approvals WHERE id=?", (approval_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("Approval not found.")
            return self._current(db, row)

    async def find_by_idempotency_key(self, key: str) -> ApprovalRequest | None:
        return await asyncio.to_thread(self._find, key)

    def _find(self, key: str) -> ApprovalRequest | None:
        with closing(self.db.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM durable_approvals WHERE action_key=? ORDER BY seq DESC LIMIT 1",
                (key,),
            ).fetchone()
            return self._current(db, row) if row is not None else None

    async def decide(
        self, approval_id: str, *, approved: bool, decided_by: str, note: str | None = None
    ) -> ApprovalRequest:
        return await asyncio.to_thread(self._decide, approval_id, approved, decided_by, note)

    def _decide(
        self, approval_id: str, approved: bool, actor: str, note: str | None
    ) -> ApprovalRequest:
        conflict = False
        with closing(self.db.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM durable_approvals WHERE id=?", (approval_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("Approval not found.")
            request = self._current(db, row)
            if request.status != ApprovalStatus.PENDING:
                conflict = True
            else:
                request.status = ApprovalStatus.APPROVED if approved else ApprovalStatus.REJECTED
                request.decided_by, request.decided_at, request.decision_note = (
                    actor,
                    datetime.now(UTC),
                    note,
                )
                self._write(db, request)
        if conflict:
            raise ConflictError(f"Approval is {request.status}; no new decision was recorded.")
        return request

    async def list_pending(self, tenant_id: str) -> list[ApprovalRequest]:
        return [
            row
            for row in await self.list_recent(tenant_id, pending=True)
            if row.status == ApprovalStatus.PENDING
        ]

    async def list_recent(self, tenant: str, *, pending: bool = False) -> list[ApprovalRequest]:
        return await asyncio.to_thread(self._list, tenant, pending)

    def _list(self, tenant: str, pending: bool) -> list[ApprovalRequest]:
        with closing(self.db.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if pending:
                rows = db.execute(
                    "SELECT * FROM durable_approvals WHERE tenant=? AND status='pending' ORDER BY seq DESC",
                    (tenant,),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM durable_approvals WHERE tenant=? ORDER BY seq DESC LIMIT 100",
                    (tenant,),
                ).fetchall()
            return [self._current(db, row) for row in rows]


class SqliteExecutionStore:
    def __init__(self, database: ActionDatabase) -> None:
        self.db = database
        self._locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

    def execution_lock(self, key: str) -> asyncio.Lock:
        return self._locks.setdefault(key, asyncio.Lock())

    def _load(self, row: sqlite3.Row) -> dict[str, Any]:
        record: dict[str, Any] = self.db.decrypt(
            "execution", row["tenant"], row["action_key"], row["data"]
        )
        if (record["tenant"], record["key"], record["state"]) != (
            row["tenant"],
            row["action_key"],
            row["state"],
        ):
            raise ConfigurationError(
                "Stored execution metadata does not match its protected record."
            )
        return record

    async def get(self, key: str) -> dict[str, Any] | None:
        record = await asyncio.to_thread(self._read, key)
        return record["result"] if record is not None and record["state"] == "completed" else None

    def _read(self, key: str) -> dict[str, Any] | None:
        with closing(self.db.connect()) as db:
            row = db.execute(
                "SELECT * FROM durable_executions WHERE action_key=?", (key,)
            ).fetchone()
            return self._load(row) if row is not None else None

    async def put(self, key: str, result: dict[str, Any], ttl_seconds: int) -> None:
        raise ConfigurationError(
            "Durable results require a claimed execution and confirmed completion."
        )

    async def claim(
        self, tenant: str, key: str, tool: str, agent: str | None, payload: dict[str, Any]
    ) -> str | None:
        return await asyncio.to_thread(self._claim, tenant, key, tool, agent, payload)

    def _claim(
        self, tenant: str, key: str, tool: str, agent: str | None, payload: dict[str, Any]
    ) -> str | None:
        fingerprint = hashlib.sha256(canonical([tenant, tool, agent, payload])).hexdigest()
        with closing(self.db.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT * FROM durable_executions WHERE action_key=?", (key,)
            ).fetchone()
            if existing is not None:
                record = self._load(existing)
                if (record["tenant"], record["tool"], record["agent"], record["fingerprint"]) != (
                    tenant,
                    tool,
                    agent,
                    fingerprint,
                ):
                    raise ConflictError("The execution identity does not match this request.")
                return None
            if (
                db.execute(
                    "SELECT count(*) FROM durable_executions WHERE tenant=?", (tenant,)
                ).fetchone()[0]
                >= MAX_ACTION_RECORDS
            ):
                raise ConflictError(
                    "Durable execution storage is full; administrator retention review is required."
                )
            token = uuid4().hex
            record = {
                "tenant": tenant,
                "key": key,
                "tool": tool,
                "agent": agent,
                "fingerprint": fingerprint,
                "owner": token,
                "state": "in_progress",
                "updated_at": datetime.now(UTC).isoformat(),
                "result": None,
                "error_code": None,
            }
            db.execute(
                "INSERT INTO durable_executions VALUES (?,?,?,?)",
                (key, tenant, record["state"], self.db.encrypt("execution", tenant, key, record)),
            )
            return token

    async def complete(self, key: str, owner: str, result: dict[str, Any]) -> None:
        await asyncio.to_thread(self._transition, key, owner, result, None)

    async def uncertain(self, key: str, owner: str, error_code: str) -> None:
        await asyncio.to_thread(self._transition, key, owner, None, error_code)

    def _transition(
        self, key: str, owner: str, result: dict[str, Any] | None, error_code: str | None
    ) -> None:
        with closing(self.db.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM durable_executions WHERE action_key=?", (key,)
            ).fetchone()
            if row is None:
                raise ConflictError("Execution claim is unavailable; review is required.")
            record = self._load(row)
            if record["owner"] != owner or record["state"] != "in_progress":
                raise ConflictError("Execution ownership changed; review is required.")
            record.update(
                state="completed" if error_code is None else "needs_review",
                result=result,
                error_code=error_code,
                updated_at=datetime.now(UTC).isoformat(),
            )
            db.execute(
                "UPDATE durable_executions SET state=?,data=? WHERE action_key=?",
                (record["state"], self.db.encrypt("execution", record["tenant"], key, record), key),
            )

    async def status(self, tenant: str, key: str) -> dict[str, Any]:
        record = await asyncio.to_thread(self._read, key)
        if record is None:
            return {"state": "not_started", "updated_at": None, "error_code": None}
        if record["tenant"] != tenant:
            raise NotFoundError("Execution not found in this organization.")
        return {field: record[field] for field in ("state", "updated_at", "error_code")}
