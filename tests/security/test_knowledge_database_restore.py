"""Recovery preserves sources and separate evaluation/review records."""

import json
import subprocess
import sys

import pytest

from scripts.maintenance.check_knowledge_restore import rehearse


def test_all_agent_knowledge_and_evaluations_restore_without_access_changes(tmp_path):
    result = rehearse(tmp_path / "fictional-recovery")
    assert result["agents"] == 13 and result["scopes_checked"] == 26
    assert result["source_rows_restored"] == 78
    assert result["saved_question_sets_restored"] == 52
    assert result["saved_evaluation_runs_restored"] == 52
    assert result["evaluation_checks_rerun_passed"] == 104
    assert result["live_demo_modified"] is False and result["external_actions"] == 0


def test_rehearsal_refuses_an_existing_directory_without_changing_it(tmp_path):
    sentinel = tmp_path / "preserve.txt"
    sentinel.write_text("Existing work stays intact.")
    with pytest.raises(FileExistsError):
        rehearse(tmp_path)
    assert sentinel.read_text() == "Existing work stays intact."
    assert sorted(p.name for p in tmp_path.iterdir()) == ["preserve.txt"]


def test_rehearsal_command_cleans_up_sqlite_files_before_reporting_success(tmp_path):
    report = tmp_path / "evidence.json"
    result = subprocess.run(  # noqa: S603 -- fixed local module; fixture paths are argv, no shell.
        [
            sys.executable,
            "-m",
            "scripts.maintenance.check_knowledge_restore",
            "--temporary-parent",
            str(tmp_path),
            "--output",
            str(report),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(report.read_text())["scopes_checked"] == 26
    assert sorted(p.name for p in tmp_path.iterdir()) == ["evidence.json"]
