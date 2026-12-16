"""Owned disposable receiver storage; does not use or publish application jobs."""

import math
import os
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

from core.exceptions.errors import ConfigurationError, ConflictError
from core.security.organization_membership import valid_id
from database.repositories.sqlite_actions import ActionDatabase
from integrations.maintenance.contracts import (
    ReferenceOrder,
    ReferenceReceipt,
    order_digest,
    validate_receipt,
)

APPLICATION_ID = 1146111046


class ReferenceMaintenanceStore:
    def __init__(
        self,
        path: Path,
        encryption_key: str,
        *,
        environment: str,
        reuse_existing: bool = False,
        clock: Callable[[], float] = time.time,
    ):
        if (
            environment not in {"test", "development"}
            or type(reuse_existing) is not bool
            or not callable(clock)
        ):
            raise ValueError("Explicit local reference configuration required")
        self.path = Path(path).absolute()
        if self.path.is_symlink() or self.path.parent.resolve() != self.path.parent:
            raise ValueError("Owned reference file without symlink parents required")
        if self.path.exists() != reuse_existing:
            raise ValueError("Choose a new receiver file or explicitly reopen its existing file")
        self._cipher = ActionDatabase(str(self.path), encryption_key)
        self._clock = clock
        self.now()
        if not self.path.parent.is_dir():
            raise ValueError("Existing owned fixture directory required")
        if not reuse_existing:
            handle = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.close(handle)
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=3)) as db:
            if reuse_existing:
                if (
                    db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID
                    or db.execute("PRAGMA user_version").fetchone()[0] != 1
                ):
                    raise ConfigurationError(
                        "Existing file is not a supported maintenance reference receiver"
                    )
            else:
                db.execute(f"PRAGMA application_id={APPLICATION_ID}")
                db.execute("PRAGMA user_version=1")
                db.execute(
                    "CREATE TABLE reference_orders (organization_id TEXT NOT NULL,source_reference TEXT NOT NULL,request_digest TEXT NOT NULL,receipt BLOB NOT NULL,PRIMARY KEY(organization_id,source_reference))"
                )
                db.execute(
                    "CREATE TABLE reference_nonces (organization_id TEXT NOT NULL,digest TEXT NOT NULL,expires_at REAL NOT NULL,PRIMARY KEY(organization_id,digest))"
                )
                db.execute(
                    "CREATE TABLE reference_metadata (id INTEGER PRIMARY KEY CHECK(id=1),value BLOB NOT NULL)"
                )
                metadata = {
                    "purpose": "maintenance-reference",
                    "version": 1,
                    "store_id": str(uuid4()),
                }
                db.execute(
                    "INSERT INTO reference_metadata VALUES(1,?)",
                    (
                        self._cipher.encrypt(
                            "maintenance-reference-metadata",
                            "maintenance-reference",
                            "store",
                            metadata,
                        ),
                    ),
                )
                db.commit()
            self._metadata = self._read_metadata(db)
        self.path.chmod(0o600)

    def _read_metadata(self, db: sqlite3.Connection) -> dict[str, object]:
        row = db.execute("SELECT value FROM reference_metadata WHERE id=1").fetchone()
        if row is None:
            raise ConfigurationError("Reference receiver key metadata unavailable")
        data = self._cipher.decrypt(
            "maintenance-reference-metadata", "maintenance-reference", "store", row[0]
        )
        if (
            not isinstance(data, dict)
            or set(data) != {"purpose", "version", "store_id"}
            or data["purpose"] != "maintenance-reference"
            or type(data["version"]) is not int
            or data["version"] != 1
        ):
            raise ConfigurationError("Reference receiver key metadata unavailable")
        identity = UUID(data["store_id"])
        valid_id(identity)
        if str(identity) != data["store_id"]:
            raise ConfigurationError("Reference receiver identity unavailable")
        return dict(data)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=3)
        try:
            if (
                db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID
                or db.execute("PRAGMA user_version").fetchone()[0] != 1
                or self._read_metadata(db) != self._metadata
            ):
                raise ConfigurationError("Reference receiver storage identity changed")
        except BaseException:
            db.close()
            raise
        return db

    def now(self) -> float:
        value = self._clock()
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not math.isfinite(value)
            or value < 0
        ):
            raise ValueError("Valid reference receiver clock required")
        return float(value)

    def _decode(self, org: UUID, ref: UUID, digest: str, ciphertext: bytes) -> ReferenceReceipt:
        value = self._cipher.decrypt(
            "maintenance-reference-receipt", str(org), str(ref), ciphertext
        )
        receipt = ReferenceReceipt.model_validate(value)
        if (
            receipt.organization_id != org
            or receipt.source_reference != ref
            or receipt.request_digest != digest
        ):
            raise ConfigurationError("Reference receiver record binding unavailable")
        return receipt

    def accept(self, order: ReferenceOrder) -> ReferenceReceipt:
        if not isinstance(order, ReferenceOrder):
            raise ValueError("Validated reference order required")
        order = ReferenceOrder.model_validate(order.model_dump())
        digest = order_digest(order)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute(
                    "SELECT request_digest,receipt FROM reference_orders WHERE organization_id=? AND source_reference=?",
                    (str(order.organization_id), str(order.source_reference)),
                ).fetchone()
                if row is not None:
                    if row[0] != digest:
                        raise ConflictError(
                            "Source reference already represents a different reference order"
                        )
                    receipt = self._decode(
                        order.organization_id, order.source_reference, row[0], row[1]
                    )
                    validate_receipt(order, receipt)
                    db.commit()
                    return receipt
                if db.execute("SELECT count(*) FROM reference_orders").fetchone()[0] >= 200:
                    raise ConfigurationError("Disposable receiver capacity reached")
                receipt = ReferenceReceipt(
                    mode="reference",
                    operational_dispatch=False,
                    organization_id=order.organization_id,
                    source_reference=order.source_reference,
                    work_order_id=order.work_order_id,
                    assignment_review_id=order.assignment_review_id,
                    draft_proof=order.draft_proof,
                    request_digest=digest,
                    external_order_id=uuid4(),
                    status="received_reference",
                    received_at=datetime.fromtimestamp(self.now(), UTC),
                )
                encrypted = self._cipher.encrypt(
                    "maintenance-reference-receipt",
                    str(order.organization_id),
                    str(order.source_reference),
                    receipt.model_dump(mode="json"),
                )
                db.execute(
                    "INSERT INTO reference_orders VALUES(?,?,?,?)",
                    (str(order.organization_id), str(order.source_reference), digest, encrypted),
                )
                db.commit()
                return receipt
            except BaseException:
                db.rollback()
                raise

    def lookup(self, org: UUID, ref: UUID) -> ReferenceReceipt | None:
        valid_id(org)
        valid_id(ref)
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT request_digest,receipt FROM reference_orders WHERE organization_id=? AND source_reference=?",
                (str(org), str(ref)),
            ).fetchone()
            return self._decode(org, ref, row[0], row[1]) if row else None

    def seen_before(self, org: UUID, nonce: str, ttl_seconds: int) -> bool:
        valid_id(org)
        if (
            not isinstance(nonce, str)
            or len(nonce) > 128
            or type(ttl_seconds) is not int
            or not 1 <= ttl_seconds <= 601
        ):
            raise ValueError("Bounded replay record required")
        digest = sha256(nonce.encode()).hexdigest()
        now = self.now()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("DELETE FROM reference_nonces WHERE expires_at<=?", (now,))
                if db.execute(
                    "SELECT 1 FROM reference_nonces WHERE organization_id=? AND digest=?",
                    (str(org), digest),
                ).fetchone():
                    db.commit()
                    return True
                if db.execute("SELECT count(*) FROM reference_nonces").fetchone()[0] >= 4096:
                    raise ConfigurationError("Disposable receiver replay capacity reached")
                db.execute(
                    "INSERT INTO reference_nonces VALUES(?,?,?)",
                    (str(org), digest, now + ttl_seconds),
                )
                db.commit()
                return False
            except BaseException:
                db.rollback()
                raise
