"""Rank existing staff FAQ choices locally. Never generate an answer or question."""

import json
import math
import os
import subprocess
import threading
from datetime import date
from pathlib import Path
from typing import Any

from core.config.settings import Settings
from core.exceptions.errors import DomainValidationError, NotFoundError
from knowledge.assigned_sources import AssignedSources
from knowledge.retrieval.faq_evidence import faq_evidence_sections

_MODEL_SLOT = threading.BoundedSemaphore(1)
_UNAVAILABLE = "Question suggestions are unavailable. Use Browse source questions instead."


def suggestions_available(settings: Settings) -> bool:
    return bool(
        settings.is_dev_like
        and settings.local_faq_suggestions_python
        and settings.local_faq_suggestions_model_path
    )


def _scores(
    settings: Settings, question: str, questions: list[str], contexts: list[str] | None = None
) -> list[float]:
    python = Path(settings.local_faq_suggestions_python or "")
    model = Path(settings.local_faq_suggestions_model_path or "")
    if not python.is_absolute() or not python.is_file() or not model.is_absolute():
        raise DomainValidationError(_UNAVAILABLE)
    if not (model / "tokenizer.json").is_file() or not (model / "model.onnx").is_file():
        raise DomainValidationError(_UNAVAILABLE)
    if not _MODEL_SLOT.acquire(blocking=False):
        raise DomainValidationError(
            "Question suggestions are busy. Use Browse source questions or try again."
        )
    try:
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper() in {"SYSTEMROOT", "SYSTEMDRIVE", "PATH", "TEMP", "TMP"}
        }
        env.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1")
        result = subprocess.run(  # noqa: S603 -- operator-configured interpreter, fixed local script; no shell.
            [
                str(python),
                "-I",
                str(Path(__file__).with_name("question_similarity_worker.py")),
                str(model),
            ],
            input=json.dumps(
                {"question": question, "questions": questions, "contexts": contexts or questions}
            ),
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=15,
            check=True,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if len(result.stdout) > 4000:
            raise ValueError("Oversized result")
        values = json.loads(result.stdout)
        if not isinstance(values, list) or len(values) != len(questions):
            raise ValueError("Invalid score count")
        if any(
            type(v) not in (float, int) or not math.isfinite(v) or not 0 <= v <= 1 for v in values
        ):
            raise ValueError("Invalid scores")
        return [float(v) for v in values]
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        raise DomainValidationError(_UNAVAILABLE) from None
    finally:
        _MODEL_SLOT.release()


def suggest_source_questions(
    store: AssignedSources, tenant: str, agent: str, question: str, settings: Settings
) -> list[dict[str, Any]]:
    if not suggestions_available(settings):
        raise DomainValidationError(_UNAVAILABLE)
    candidates = store.source_questions(tenant, agent)
    eligible = []
    questions = []
    contexts = []
    for item in candidates:
        try:
            saved = store.read_source(tenant, agent, item["source_id"])
        except NotFoundError:
            continue
        review = saved["source"]["review_by"]
        if review and review < date.today().isoformat():
            continue
        page = next(p["text"] for p in saved["pages"] if p["page"] == item["page"])
        normalized = " ".join(item["question"].casefold().split())
        section = next(
            (
                s
                for s in faq_evidence_sections(page)
                if s.question and " ".join(s.question.casefold().split()) == normalized
            ),
            None,
        )
        if section is None:
            continue
        eligible.append(item)
        # Rank by the question and its own source passage, never neighboring FAQ
        # answers. Evaluation answer keys are never read by this application.
        source_question = section.question or item["question"]
        questions.append(source_question)
        contexts.append((source_question + "\n" + section.answer_text.strip())[:1600])
    if not eligible:
        return []
    scores = _scores(settings, question, questions, contexts)
    # A source may be removed or expire while the local model is running.
    current = store.source_questions(tenant, agent)
    ranked = sorted(zip(scores, eligible, strict=True), key=lambda pair: -pair[0])
    return [item for _, item in ranked if item in current]
