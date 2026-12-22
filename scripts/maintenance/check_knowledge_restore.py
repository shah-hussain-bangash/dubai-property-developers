"""Rehearse SQLite knowledge recovery using disposable fictional data only.

This does not accept a live database or implement whole-application recovery.
Evaluation snapshots stay in their own tables and never become source material.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from core.exceptions.errors import NotFoundError
from knowledge.agent_data.catalogue import dataset_ids
from knowledge.assigned_sources import AssignedSources
from knowledge.evaluation.history import EvaluationRuns
from knowledge.evaluation.saved_sets import SavedQuestionSets, SavedSetInput
from knowledge.evaluation.supplied_sources import evaluate_sources

TABLES = (
    "agent_sources",
    "agent_source_reviews",
    "agent_question_sets",
    "agent_evaluation_runs",
)


def contents(path: Path) -> dict[str, list[Any]]:
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return {
            table: sorted(db.execute(f"SELECT * FROM {table}").fetchall())  # noqa: S608 -- fixed table names.
            for table in TABLES
        }


def snapshot(source: Path, destination: Path) -> None:
    """Copy one consistent SQLite snapshot, including committed WAL records."""
    destination.touch(exist_ok=False)
    with (
        closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src,
        closing(sqlite3.connect(destination)) as dest,
    ):
        src.backup(dest)
        assert dest.execute("PRAGMA integrity_check").fetchone() == ("ok",)


def rehearse(root: Path) -> dict[str, Any]:
    root = root.resolve()
    root.mkdir(mode=0o700, exist_ok=False)
    live, backup, restored = (
        root / name for name in ("live.sqlite3", "backup.sqlite3", "restored.sqlite3")
    )
    store = AssignedSources(str(live))
    sets, runs = SavedQuestionSets(live), EvaluationRuns(live)
    deadline = date.today() + timedelta(days=30)
    records = []
    with closing(sqlite3.connect(live)) as keeper:
        assert keeper.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        keeper.execute("PRAGMA wal_autocheckpoint=0")
        for tenant in ("fictional-a", "fictional-b"):
            for agent in dataset_ids():
                question = f"What is the {agent} sapphire marker?"
                answer = f"The {agent} sapphire marker is fictional {tenant}."
                # Each approved passage identifies its fictional owner. Repeated
                # withdrawn/expired passages below exercise reused content IDs.
                public = store.add(
                    tenant, agent, "Fictional approved", "pdf", [question + "\n" + answer]
                )
                store.review_source(
                    tenant, agent, public["id"], deadline, True, "fictional-reviewer"
                )
                withdrawn = store.add(
                    tenant,
                    agent,
                    "Fictional withdrawn",
                    "text",
                    ["Obsidian lantern registry. Fictional staff material."],
                )
                store.review_source(
                    tenant, agent, withdrawn["id"], deadline, True, "fictional-reviewer"
                )
                store.review_source(
                    tenant, agent, withdrawn["id"], deadline, False, "fictional-reviewer"
                )
                overdue = store.add(
                    tenant,
                    agent,
                    "Fictional overdue",
                    "markdown",
                    ["Amber telescope ledger. Fictional expired material."],
                    review_by=deadline,
                    customer_safe=True,
                )
                # Historical expiry is synthetic fixture setup, not an import bypass.
                with closing(sqlite3.connect(live)) as db, db:
                    db.execute(
                        "UPDATE agent_sources SET review_by=? WHERE tenant=? AND agent=? AND id=?",
                        (
                            (date.today() - timedelta(days=1)).isoformat(),
                            tenant,
                            agent,
                            overdue["id"],
                        ),
                    )
                removed = store.add(
                    tenant,
                    agent,
                    "Fictional removed",
                    "text",
                    ["Ivory compass index. Fictional deleted material."],
                )
                store.remove(tenant, agent, removed["id"])
                snapshots = []
                for audience in ("staff", "customer"):
                    body = SavedSetInput.model_validate(
                        {
                            "name": f"Fictional {audience} checks",
                            "checks": {
                                "agent_id": agent,
                                "audience": audience,
                                "cases": [
                                    {
                                        "id": "supported",
                                        "question": question,
                                        "expectation": "answer",
                                        "expected_excerpt": answer,
                                    },
                                    {
                                        "id": "evaluation-only",
                                        "question": "Violet zeppelin manifest",
                                        "expectation": "no_answer",
                                    },
                                ],
                            },
                        }
                    )
                    saved = sets.save(tenant, agent, body, "fictional-reviewer")
                    run = runs.record(store, tenant, agent, body, "fictional-reviewer")
                    assert run["failed"] == 0 and run["passed"] == 2
                    snapshots.append((saved, run))
                records.append(
                    (
                        tenant,
                        agent,
                        public,
                        withdrawn,
                        overdue,
                        removed,
                        question,
                        answer,
                        snapshots,
                    )
                )
        # Make the final committed write on this still-open connection, so the
        # rehearsal really exercises WAL content rather than a checkpointed file.
        first = records[0]
        keeper.execute(
            "UPDATE agent_sources SET title=title || ' WAL snapshot' "
            "WHERE tenant=? AND agent=? AND id=?",
            (first[0], first[1], first[2]["id"]),
        )
        keeper.commit()
        before = contents(live)
        wal = Path(str(live) + "-wal")
        assert wal.is_file() and wal.stat().st_size > 32
        snapshot(live, backup)
        assert contents(backup) == before
        # Prove recovery reads the backup, not the later live database.
        store.remove(first[0], first[1], first[2]["id"])
        assert contents(live) != before
        snapshot(backup, restored)
        assert contents(restored) == before

    recovered = AssignedSources(str(restored))
    recovered_sets, recovered_runs = SavedQuestionSets(restored), EvaluationRuns(restored)
    for tenant, agent, public, withdrawn, overdue, removed, question, answer, snapshots in records:
        for customer in (False, True):
            result = recovered.answer(tenant, agent, question, customer=customer)
            assert result["answered"] and answer in result["text"]
            assert any(s["source_id"] == public["id"] and s["page"] == 1 for s in result["sources"])
        assert recovered.answer(tenant, agent, "Obsidian lantern", customer=False)["answered"]
        assert not recovered.answer(tenant, agent, "Obsidian lantern", customer=True)["answered"]
        for query in ("Amber telescope", "Ivory compass", "Violet zeppelin manifest"):
            assert not recovered.answer(tenant, agent, query)["answered"]
        assert len(recovered.list_sources(tenant, agent)) == 3
        assert (
            recovered.read_source(tenant, agent, overdue["id"])["source"]["review_by"]
            < date.today().isoformat()
        )
        try:
            recovered.read_source(tenant, agent, removed["id"])
        except NotFoundError:
            pass
        else:
            raise AssertionError("Deleted source returned after restoration")
        history = recovered.review_history(tenant, agent, withdrawn["id"])["events"]
        assert len(history) == 2 and history[0]["customer_safe"] is False
        assert history[0]["previous_customer_safe"] is True
        for saved, run in snapshots:
            assert recovered_sets.read(tenant, agent, saved["id"]) == saved
            assert recovered_runs.read(tenant, agent, run["id"]) == run
            checks = SavedSetInput.model_validate(
                {"name": saved["name"], "checks": saved["checks"]}
            )
            assert evaluate_sources(recovered, tenant, agent, checks.checks)["failed"] == 0
        other_agent = next(a for a in dataset_ids() if a != agent)
        other_tenant = "fictional-b" if tenant == "fictional-a" else "fictional-a"
        for foreign_tenant, foreign_agent in ((other_tenant, agent), (tenant, other_agent)):
            try:
                recovered.read_source(foreign_tenant, foreign_agent, public["id"])
            except NotFoundError:
                pass
            else:
                raise AssertionError("Foreign source was visible")
            for saved, run in snapshots:
                for owner_store, record_id in (
                    (recovered_sets, saved["id"]),
                    (recovered_runs, run["id"]),
                ):
                    try:
                        owner_store.read(foreign_tenant, foreign_agent, record_id)
                    except NotFoundError:
                        pass
                    else:
                        raise AssertionError("Foreign evaluation data was visible")
    return {
        "environment": "disposable-local; fictional extracted-page fixtures, not PDF parser acceptance",
        "agents": len(dataset_ids()),
        "organizations": 2,
        "scopes_checked": len(records),
        "source_rows_restored": len(before["agent_sources"]),
        "review_events_restored": len(before["agent_source_reviews"]),
        "saved_question_sets_restored": len(before["agent_question_sets"]),
        "saved_evaluation_runs_restored": len(before["agent_evaluation_runs"]),
        "evaluation_checks_rerun_passed": len(records) * 4,
        "snapshot_from_uncheckpointed_wal": "passed",
        "sqlite_integrity": "passed",
        "all_four_tables_restored_exactly": "passed",
        "source_citations_and_pages": "passed",
        "withdrawn_customer_access_stays_blocked": "passed",
        "expired_and_deleted_sources_stay_unavailable": "passed",
        "review_history_preserved": "passed",
        "evaluation_data_not_retrieved_as_knowledge": "passed",
        "cross_agent_and_organization_refusals": "passed",
        "later_live_changes_excluded": "passed",
        "backup_sha256": hashlib.sha256(backup.read_bytes()).hexdigest(),
        "live_demo_modified": False,
        "external_actions": 0,
        "limits": [
            "Only knowledge SQLite recovery was checked, not full-system or hosted recovery.",
            "Restoration represents the backup cutoff. Later deletions or revocations are absent; reconcile these before using any restored database actively.",
            "No live database or interactive demo was read or replaced.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--temporary-parent", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(
        prefix="fictional-knowledge-restore-", dir=args.temporary_parent
    ) as temporary:
        report = rehearse(Path(temporary) / "fixture")
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("Fictional agent knowledge, permissions and separate evaluations restored successfully.")


if __name__ == "__main__":
    main()
