"""Bound matching evidence to one explicit English FAQ section at a time.

The returned text is used only for matching. Stored pages and citation chunks
remain unchanged. Narrative material before the first FAQ remains eligible.
"""

import re
from dataclasses import dataclass

_START = re.compile(
    r"^(what|which|who|why|when|where|how|can|could|does|do|is|are|will|would)\b", re.I
)
_MARKS = ("?", "\uff1f", "\u061f")


@dataclass(frozen=True, slots=True)
class EvidenceSection:
    text: str
    answer_text: str
    question: str | None = None


def _heading_line(line: str) -> str:
    line = re.sub(r"^#{1,6}\s+", "", line.strip())
    return re.sub(r"^(?:Q|Question)\s*:\s*", "", line, flags=re.I)


def faq_evidence_sections(passage: str) -> list[EvidenceSection]:
    lines = passage.splitlines(keepends=True)
    headings: list[tuple[int, int, str]] = []
    consumed = -1
    for start, line in enumerate(lines):
        if start <= consumed or not _START.match(_heading_line(line)):
            continue
        parts = []
        for end in range(start, min(start + 4, len(lines))):
            value = _heading_line(lines[end]) if end == start else lines[end].strip()
            if end != start and _START.match(_heading_line(value)):
                break
            if value:
                parts.append(value)
            question = " ".join(parts)
            if len(question) > 1000:
                break
            if value.endswith(_MARKS):
                headings.append((start, end, question))
                consumed = end
                break
        else:
            # A raw citation chunk can end partway through the next question.
            # Do not attach that dangling heading to the previous FAQ's answer.
            if (
                start + 4 >= len(lines)
                and parts
                and not parts[-1].endswith((".", "!", "\u3002", "\uff01"))
                and not " ".join(parts).casefold().startswith("how to ")
            ):
                headings.append((start, len(lines) - 1, " ".join(parts)))
                consumed = len(lines) - 1
    if not headings:
        return [EvidenceSection(passage, passage)] if passage.strip() else []
    sections = []
    prefix = "".join(lines[: headings[0][0]])
    if prefix.strip():
        sections.append(EvidenceSection(prefix, prefix))
    for index, (start, end, question) in enumerate(headings):
        stop = headings[index + 1][0] if index + 1 < len(headings) else len(lines)
        answer = "".join(lines[end + 1 : stop])
        if answer.strip():
            sections.append(EvidenceSection("".join(lines[start:stop]), answer, question))
    return sections
