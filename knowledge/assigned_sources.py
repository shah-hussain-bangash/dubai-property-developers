"""Durable, tenant/agent-scoped supplied sources and extractive answers.

No model, demo corpus, external search or evaluation data is used to answer.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from core.exceptions.errors import (
    ConflictError,
    DomainValidationError,
    NotFoundError,
    PolicyViolationError,
)
from knowledge.ingestion.chunking import chunk_text
from knowledge.retrieval.action_intents import has_requested_action_terms
from knowledge.retrieval.faq_evidence import faq_evidence_sections
from knowledge.retrieval.source_terms import (
    has_exact_faq_answer,
    passage_terms,
    question_terms,
    source_faq_questions,
)
from schemas.conversations.models import Citation

MAX_SOURCE_CHARS = 200_000
MAX_AGENT_CHARS = 2_000_000
MAX_AGENT_SOURCES = 100
NO_ANSWER = "I could not find an answer in this agent's supplied sources. Add a relevant source or ask a more specific question."


def validate_source_title(title: str) -> str:
    title = title.strip()
    if not title or len(title) > 200 or re.search(r"[\x00-\x1f\x7f]", title):
        raise DomainValidationError("Enter a source title between 1 and 200 characters.")
    return title


def validate_import_review_date(review_by: date | None) -> None:
    if review_by and review_by < date.today():
        raise DomainValidationError("Choose a review date that is today or later.")


class AssignedSources:
    def __init__(self, path: str) -> None:
        self.path = Path(path)

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute(
            "CREATE TABLE IF NOT EXISTS agent_sources ("
            "tenant TEXT NOT NULL, agent TEXT NOT NULL, id TEXT NOT NULL, title TEXT NOT NULL, "
            "kind TEXT NOT NULL, uri TEXT, pages TEXT NOT NULL, chars INTEGER NOT NULL, "
            "created TEXT NOT NULL, review_by TEXT, customer_safe INTEGER NOT NULL, PRIMARY KEY(tenant, agent, id))"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS agent_source_reviews ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL UNIQUE, "
            "tenant TEXT NOT NULL, agent TEXT NOT NULL, source_id TEXT NOT NULL, "
            "reviewed_at TEXT NOT NULL, reviewed_by TEXT NOT NULL, "
            "previous_review_by TEXT, review_by TEXT NOT NULL, "
            "previous_customer_safe INTEGER NOT NULL, customer_safe INTEGER NOT NULL)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS source_reviews_scope "
            "ON agent_source_reviews(tenant,agent,source_id,id DESC)"
        )
        return db

    def list_sources(self, tenant: str, agent: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT id,title,kind,uri,chars,created,review_by,customer_safe FROM agent_sources "
                "WHERE tenant=? AND agent=? ORDER BY created DESC,id",
                (tenant, agent),
            ).fetchall()
        return [dict(row) for row in rows]

    def coverage(self, tenant: str, agents: list[str]) -> dict[str, Any]:
        """Count registered agents' sources without loading source content."""
        today = date.today()
        fields = ("total", "staff_eligible", "customer_eligible", "overdue", "due_soon", "undated")
        counts = {agent: dict.fromkeys(fields, 0) for agent in agents}
        if agents:
            with closing(self._connect()) as db:
                rows = db.execute(
                    "SELECT agent,review_by,customer_safe FROM agent_sources WHERE tenant=?",
                    (tenant,),
                ).fetchall()
            for row in rows:
                if row["agent"] not in counts:
                    continue
                item = counts[row["agent"]]
                item["total"] += 1
                deadline = date.fromisoformat(row["review_by"]) if row["review_by"] else None
                if deadline is None:
                    item["undated"] += 1
                if deadline is not None and deadline < today:
                    item["overdue"] += 1
                    continue
                item["staff_eligible"] += 1
                item["customer_eligible"] += int(bool(row["customer_safe"]))
                if deadline is not None and (deadline - today).days <= 7:
                    item["due_soon"] += 1
        return {
            "as_of": today.isoformat(),
            "window_days": 7,
            "agents": [{"agent_id": agent, **counts[agent]} for agent in agents],
            "summary": {field: sum(item[field] for item in counts.values()) for field in fields},
        }

    def review_queue(self, tenant: str, agent: str) -> dict[str, Any]:
        """Classify this owner's deadlines using the same calendar as retrieval."""
        today = date.today()
        summary = {"overdue": 0, "due_soon": 0, "current": 0, "undated": 0}
        items = []
        for source in self.list_sources(tenant, agent):
            deadline = date.fromisoformat(source["review_by"]) if source["review_by"] else None
            if deadline is None:
                status = "undated"
            elif deadline < today:
                status = "overdue"
            elif (deadline - today).days <= 7:
                status = "due_soon"
            else:
                status = "current"
            summary[status] += 1
            if status in {"overdue", "due_soon"}:
                items.append({**source, "review_status": status})
        items.sort(key=lambda item: (item["review_by"], item["id"]))
        return {"as_of": today.isoformat(), "window_days": 7, "summary": summary, "items": items}

    def read_source(self, tenant: str, agent: str, source_id: str) -> dict[str, Any]:
        """Return a saved text snapshot for staff review, including expired material."""
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT id,title,kind,uri,chars,created,review_by,customer_safe,pages "
                "FROM agent_sources WHERE tenant=? AND agent=? AND id=?",
                (tenant, agent, source_id),
            ).fetchone()
        if row is None:
            raise NotFoundError("Source not found in this agent's knowledge.")
        source = dict(row)
        pages = json.loads(source.pop("pages"))
        return {
            "source": source,
            "pages": [
                {"page": index if source["kind"] == "pdf" else None, "text": text}
                for index, text in enumerate(pages, 1)
            ],
        }

    def export_sources(self, tenant: str, agent: str) -> dict[str, Any]:
        """Portable saved-text copy; not an original-file or database backup."""
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT id,title,kind,uri,chars,created,review_by,customer_safe,pages "
                "FROM agent_sources WHERE tenant=? AND agent=? ORDER BY created DESC,id",
                (tenant, agent),
            ).fetchall()
        sources = []
        for row in rows:
            source = dict(row)
            pages = json.loads(source.pop("pages"))
            sources.append(
                {
                    "source": source,
                    "pages": [
                        {"page": index if source["kind"] == "pdf" else None, "text": text}
                        for index, text in enumerate(pages, 1)
                    ],
                }
            )
        return {
            "format": "agent-source-text-v1",
            "agent_id": agent,
            "exported_at": datetime.now(UTC).isoformat(),
            "sources": sources,
        }

    def review_source(
        self,
        tenant: str,
        agent: str,
        source_id: str,
        review_by: date,
        customer_safe: bool,
        reviewed_by: str,
    ) -> dict[str, Any]:
        """Apply an explicit staff review without replacing source content or ownership."""
        if review_by < date.today():
            raise DomainValidationError("Choose a review date that is today or later.")
        if (
            not reviewed_by.strip()
            or len(reviewed_by) > 500
            or re.search(r"[\x00-\x1f\x7f]", reviewed_by)
        ):
            raise DomainValidationError("A verified reviewer identity is required.")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute(
                "SELECT review_by,customer_safe FROM agent_sources "
                "WHERE tenant=? AND agent=? AND id=?",
                (tenant, agent, source_id),
            ).fetchone()
            if previous is None:
                raise NotFoundError("Source not found in this agent's knowledge.")
            result = db.execute(
                "UPDATE agent_sources SET review_by=?,customer_safe=? "
                "WHERE tenant=? AND agent=? AND id=?",
                (review_by.isoformat(), int(customer_safe), tenant, agent, source_id),
            )
            if result.rowcount != 1:
                raise NotFoundError("Source not found in this agent's knowledge.")
            db.execute(
                "INSERT INTO agent_source_reviews "
                "(event_id,tenant,agent,source_id,reviewed_at,reviewed_by,previous_review_by,"
                "review_by,previous_customer_safe,customer_safe) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    str(uuid4()),
                    tenant,
                    agent,
                    source_id,
                    datetime.now(UTC).isoformat(),
                    reviewed_by,
                    previous["review_by"],
                    review_by.isoformat(),
                    previous["customer_safe"],
                    int(customer_safe),
                ),
            )
            row = db.execute(
                "SELECT id,title,kind,uri,chars,created,review_by,customer_safe "
                "FROM agent_sources WHERE tenant=? AND agent=? AND id=?",
                (tenant, agent, source_id),
            ).fetchone()
            return dict(row)

    def review_history(
        self, tenant: str, agent: str, source_id: str, before_event: str | None = None
    ) -> dict[str, Any]:
        with closing(self._connect()) as db:
            db.execute("BEGIN")
            source = db.execute(
                "SELECT id FROM agent_sources WHERE tenant=? AND agent=? AND id=?",
                (tenant, agent, source_id),
            ).fetchone()
            if source is None:
                raise NotFoundError("Source not found in this agent's knowledge.")
            before_id = None
            if before_event is not None:
                cursor = db.execute(
                    "SELECT id FROM agent_source_reviews "
                    "WHERE tenant=? AND agent=? AND source_id=? AND event_id=?",
                    (tenant, agent, source_id, before_event),
                ).fetchone()
                if cursor is None:
                    raise NotFoundError("Review page not found in this source's history.")
                before_id = cursor["id"]
            rows = db.execute(
                "SELECT event_id,reviewed_at,reviewed_by,previous_review_by,review_by,"
                "previous_customer_safe,customer_safe FROM agent_source_reviews "
                "WHERE tenant=? AND agent=? AND source_id=? AND (? IS NULL OR id < ?) "
                "ORDER BY id DESC LIMIT 21",
                (tenant, agent, source_id, before_id, before_id),
            ).fetchall()
        events = [dict(row) for row in rows[:20]]
        for event in events:
            event["previous_customer_safe"] = bool(event["previous_customer_safe"])
            event["customer_safe"] = bool(event["customer_safe"])
        return {
            "events": events,
            "has_more": len(rows) > 20,
            "next_cursor": events[-1]["event_id"] if len(rows) > 20 else None,
        }

    def add(
        self,
        tenant: str,
        agent: str,
        title: str,
        kind: str,
        pages: list[str],
        uri: str | None = None,
        review_by: date | None = None,
        customer_safe: bool = False,
    ) -> dict[str, Any]:
        title = validate_source_title(title)
        pages = [page.strip() for page in pages]
        if kind not in {"pdf", "website", "text", "markdown"}:
            raise DomainValidationError("Unsupported knowledge source type.")
        size = sum(map(len, pages))
        if not size or not any(pages):
            raise DomainValidationError("No readable text was found. Scanned PDFs need OCR first.")
        if size > MAX_SOURCE_CHARS or len(pages) > 100:
            raise DomainValidationError(
                "A source can contain up to 200,000 characters and 100 pages."
            )
        validate_import_review_date(review_by)
        encoded = json.dumps(pages, ensure_ascii=False)
        source_id = hashlib.sha256(
            (kind + "\0" + (uri or "") + "\0" + encoded).encode()
        ).hexdigest()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT id FROM agent_sources WHERE tenant=? AND agent=? AND id=?",
                (tenant, agent, source_id),
            ).fetchone()
            if not existing:
                count, chars = db.execute(
                    "SELECT count(*),coalesce(sum(chars),0) FROM agent_sources WHERE tenant=? AND agent=?",
                    (tenant, agent),
                ).fetchone()
                if count >= MAX_AGENT_SOURCES or chars + size > MAX_AGENT_CHARS:
                    raise ConflictError(
                        "This agent's source capacity is full. Remove an older source first."
                    )
                db.execute(
                    "INSERT INTO agent_sources VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        tenant,
                        agent,
                        source_id,
                        title,
                        kind,
                        uri,
                        encoded,
                        size,
                        datetime.now(UTC).isoformat(),
                        review_by.isoformat() if review_by else None,
                        int(customer_safe),
                    ),
                )
            else:
                # Re-importing identical content must not silently remove its review deadline.
                db.execute(
                    "UPDATE agent_sources SET title=?,review_by=coalesce(?,review_by),customer_safe=? WHERE tenant=? AND agent=? AND id=?",
                    (
                        title,
                        review_by.isoformat() if review_by else None,
                        int(customer_safe),
                        tenant,
                        agent,
                        source_id,
                    ),
                )
            row = db.execute(
                "SELECT id,title,kind,uri,chars,created,review_by,customer_safe FROM agent_sources WHERE tenant=? AND agent=? AND id=?",
                (tenant, agent, source_id),
            ).fetchone()
            return dict(row)

    def remove(self, tenant: str, agent: str, source_id: str) -> None:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            result = db.execute(
                "DELETE FROM agent_sources WHERE tenant=? AND agent=? AND id=?",
                (tenant, agent, source_id),
            )
            if result.rowcount != 1:
                raise NotFoundError("Source not found in this agent's knowledge.")
            db.execute(
                "DELETE FROM agent_source_reviews WHERE tenant=? AND agent=? AND source_id=?",
                (tenant, agent, source_id),
            )

    def search(
        self, tenant: str, agent: str, question: str, *, customer: bool = False
    ) -> list[dict[str, Any]]:
        terms = question_terms(question)
        if not terms:
            return []
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT * FROM agent_sources WHERE tenant=? AND agent=? "
                "AND (review_by IS NULL OR review_by>=?) AND (?=0 OR customer_safe=1) ORDER BY id",
                (tenant, agent, date.today().isoformat(), int(customer)),
            ).fetchall()
        return self.rank_rows([dict(row) for row in rows], terms, question=question)

    def source_questions(
        self, tenant: str, agent: str, *, customer: bool = False
    ) -> list[dict[str, Any]]:
        """Browse explicit source questions under the same ownership/access rules.

        No evaluation set, model, network search or question rewriting is used.
        Round-robin sources so one long FAQ cannot hide another source's question.
        """
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT id,title,kind,pages FROM agent_sources WHERE tenant=? AND agent=? "
                "AND (review_by IS NULL OR review_by>=?) AND (?=0 OR customer_safe=1) ORDER BY id",
                (tenant, agent, date.today().isoformat(), int(customer)),
            ).fetchall()
        candidates: list[list[dict[str, Any]]] = []
        for row in rows:
            questions = []
            for page_number, page in enumerate(json.loads(row["pages"]), 1):
                for question in source_faq_questions(page):
                    questions.append(
                        {
                            "question": question,
                            "source_id": row["id"],
                            "title": row["title"],
                            "page": page_number if row["kind"] == "pdf" else None,
                        }
                    )
                    if len(questions) == 12:
                        break
                if len(questions) == 12:
                    break
            candidates.append(questions)
        selected = []
        seen = set()
        for index in range(12):
            for questions in candidates:
                if index >= len(questions):
                    continue
                item = questions[index]
                key = " ".join(item["question"].casefold().split())
                if key in seen:
                    continue
                seen.add(key)
                selected.append(item)
                if len(selected) == 12:
                    return selected
        return selected

    @staticmethod
    def rank_rows(
        rows: list[dict[str, Any]], terms: set[str], *, question: str = ""
    ) -> list[dict[str, Any]]:
        if not terms:
            return []
        ranked: list[tuple[bool, dict[str, Any]]] = []
        for row in rows:
            for page_number, page in enumerate(json.loads(row["pages"]), 1):
                for index, passage in enumerate(chunk_text(page, chunk_size=700, overlap=80)):
                    best: tuple[float, bool] | None = None
                    for section in faq_evidence_sections(passage):
                        if not has_requested_action_terms(question, section.answer_text):
                            continue
                        matched = len(terms & passage_terms(section.text))
                        score = matched / len(terms)
                        if matched < min(2, len(terms)) or score < 0.5:
                            continue
                        exact = bool(section.question) and has_exact_faq_answer(
                            f"{section.question}\n{section.answer_text}", question
                        )
                        candidate = (score, exact)
                        if best is None or candidate > best:
                            best = candidate
                    if best is None:
                        continue
                    ranked.append(
                        (
                            best[1],
                            {
                                "source_id": row["id"],
                                "title": row["title"],
                                "uri": row["uri"],
                                "page": page_number if row["kind"] == "pdf" else None,
                                "excerpt": passage,
                                "score": best[0],
                                "chunk": index,
                            },
                        )
                    )
        ranked.sort(
            key=lambda item: (
                -item[1]["score"],
                -item[0],
                item[1]["source_id"],
                item[1]["page"] or 0,
                item[1]["chunk"],
            )
        )
        selected: list[dict[str, Any]] = []
        for _, hit in ranked:
            if any(s["source_id"] == hit["source_id"] for s in selected):
                continue
            selected.append(hit)
            if len(selected) == 3:
                break
        return selected

    def capture(self, tenant: str, agent: str) -> CapturedSources:
        as_of = date.today().isoformat()
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT * FROM agent_sources WHERE tenant=? AND agent=? ORDER BY id",
                (tenant, agent),
            ).fetchall()
        return CapturedSources(self.path, tenant, agent, as_of, [dict(row) for row in rows])

    def answer(
        self, tenant: str, agent: str, question: str, *, customer: bool = False
    ) -> dict[str, Any]:
        sources = self.search(tenant, agent, question, customer=customer)
        return {
            "agent_id": agent,
            "answered": bool(sources),
            "supplied_sources_only": True,
            "method": "source-excerpts",
            "sent": False,
            "text": "\n\n".join(f"[{i + 1}] {s['excerpt']}" for i, s in enumerate(sources))
            or NO_ANSWER,
            "sources": [{**s, "label": str(i + 1)} for i, s in enumerate(sources)],
            **({"audience": "customer"} if customer else {}),
        }

    def tool_search(
        self, tenant: str, agent: str, question: str, customer: bool = True
    ) -> dict[str, Any]:
        sources = self.search(tenant, agent, question, customer=customer)
        return {
            "top_score": sources[0]["score"] if sources else 0.0,
            "has_stale": False,
            "citations": [
                {
                    "document_id": f"{tenant}:{s['source_id']}",
                    "title": s["title"],
                    "version": 1,
                    "chunk_id": f"{s['source_id']}:{s['page']}:{s['chunk']}",
                    "excerpt": s["excerpt"],
                }
                for s in sources
            ],
            "passages": [s["excerpt"] for s in sources],
        }

    def validate_message(
        self,
        tenant: str,
        agent: str | None,
        references: Any,
        body: str,
        subject: str | None = None,
    ) -> None:
        """Recheck the approved citation snapshot immediately before a provider call."""
        message = "Message sources changed or are unavailable. Prepare a new draft for review."
        if not agent or not isinstance(references, list) or not 1 <= len(references) <= 3:
            raise PolicyViolationError(message)
        try:
            citations = [Citation.model_validate(c) for c in references]
        except ValidationError:
            raise PolicyViolationError(message) from None
        seen: set[str] = set()
        with closing(self._connect()) as db:
            db.execute("BEGIN")
            for citation in citations:
                prefix = tenant + ":"
                source_id = citation.document_id.removeprefix(prefix)
                if (
                    not citation.document_id.startswith(prefix)
                    or not re.fullmatch(r"[a-f0-9]{64}", source_id)
                    or source_id in seen
                    or citation.version != 1
                ):
                    raise PolicyViolationError(message)
                seen.add(source_id)
                row = db.execute(
                    "SELECT * FROM agent_sources WHERE tenant=? AND agent=? AND id=? "
                    "AND customer_safe=1 AND (review_by IS NULL OR review_by>=?)",
                    (tenant, agent, source_id, date.today().isoformat()),
                ).fetchone()
                if row is None or citation.title != row["title"]:
                    raise PolicyViolationError(message)
                matches = any(
                    citation.excerpt == passage
                    and citation.chunk_id
                    == f"{source_id}:{page if row['kind'] == 'pdf' else None}:{index}"
                    for page, text in enumerate(json.loads(row["pages"]), 1)
                    for index, passage in enumerate(chunk_text(text, chunk_size=700, overlap=80))
                )
                if not matches:
                    raise PolicyViolationError(message)
        if body != "\n\n".join(c.excerpt for c in citations):
            raise PolicyViolationError(message)
        if subject is not None and subject != citations[0].title:
            raise PolicyViolationError(message)


class CapturedSources(AssignedSources):
    """Evaluation answers use one captured source view, never later database reads."""

    def __init__(
        self, path: Path, tenant: str, agent: str, as_of: str, rows: list[dict[str, Any]]
    ) -> None:
        super().__init__(str(path))
        self.tenant, self.agent, self.as_of, self.rows = tenant, agent, as_of, rows

    def search(
        self, tenant: str, agent: str, question: str, *, customer: bool = False
    ) -> list[dict[str, Any]]:
        if (tenant, agent) != (self.tenant, self.agent):
            raise PolicyViolationError("The captured knowledge belongs to another workspace.")
        eligible = [
            row
            for row in self.rows
            if (row["review_by"] is None or row["review_by"] >= self.as_of)
            and (not customer or row["customer_safe"] == 1)
        ]
        return self.rank_rows(eligible, question_terms(question), question=question)

    def manifest(self) -> dict[str, Any]:
        sources = [
            {
                key: row[key]
                for key in (
                    "id",
                    "title",
                    "kind",
                    "uri",
                    "chars",
                    "created",
                    "review_by",
                    "customer_safe",
                )
            }
            for row in self.rows
        ]
        view = {"as_of": self.as_of, "sources": sources}
        revision = hashlib.sha256(
            json.dumps(view, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return {**view, "revision": revision}
