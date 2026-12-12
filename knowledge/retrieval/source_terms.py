"""Conservative English wording normalization for supplied-source matching only.

These rules select passages; they never rewrite a source or generate an answer.
The hashing embedder and its stored vectors retain their existing tokenizer.
"""

import re
import unicodedata

from knowledge.embeddings.base import tokenize_unicode

_FORMS = (
    "garden gardens",
    "visit visits",
    "payment payments",
    "plan plans",
    "installment installments instalment instalments",
    "deposit deposits",
    "viewing viewings",
    "booking bookings",
    "document documents",
    "fee fees",
    "bedroom bedrooms",
    "apartment apartments",
    "villa villas",
    "enquiry enquiries inquiry inquiries",
    "cancelled canceled",
    # Explicit grammatical forms only. Unknown query terms still count toward
    # the coverage threshold; no semantic synonyms or generated facts are added.
    "agency agencies",
    "agent agents",
    "investor investors",
    "project projects",
    "venture ventures",
    "owner owners",
    "client clients",
    "agreement agreements",
    "reservation reservations",
    "property properties",
    "category categories",
    "listing listings",
    "channel channels",
    "update updates",
    "newsletter newsletters",
    "calculator calculators",
    "budget budgets",
    "amount amounts",
    "partner partners",
    "opportunity opportunities",
    "route routes",
    "contact contacts",
    "subscriber subscribers",
    "describe describes described describing",
    "introduce introduces introduced introducing",
    "register registers registered registering",
    "receive receives received receiving",
)
_CANONICAL = {word: group.split()[0] for group in _FORMS for word in group.split()}
_QUESTION_PREFIXES = sorted(
    {
        tuple(tokenize_unicode(phrase))
        for phrase in (
            "Could you please tell me about",
            "Would you please tell me about",
            "Could you tell me about",
            "Would you tell me about",
            "Please tell me about",
            "Tell me about",
            "Could you please explain",
            "Would you please explain",
            "Could you explain",
            "Would you explain",
            "Please explain",
            "Explain",
            "Please",
        )
    },
    key=lambda words: (-len(words), words),
)


def passage_terms(text: str) -> set[str]:
    return {_CANONICAL.get(word, word) for word in tokenize_unicode(text)}


def question_terms(text: str) -> set[str]:
    words = tokenize_unicode(text)
    for prefix in _QUESTION_PREFIXES:
        if tuple(words[: len(prefix)]) == prefix:
            words = words[len(prefix) :]
            break
    # A leading interrogative must not help a different FAQ meet the match
    # threshold (e.g. "how ... delete a photograph" vs "how ... delete a client").
    if words and words[0] == "how":
        words = words[1:]
    return {_CANONICAL.get(word, word) for word in words}


def source_faq_questions(text: str) -> list[str]:
    """Read up to 12 explicit English FAQ headings with following source text.

    This is a browsing aid, not a question rewrite or relevance judgment. Join
    a few physical PDF lines but never combine two separate question headings.
    """
    starts = re.compile(
        r"^(what|which|who|why|when|where|how|can|could|does|do|is|are|will|would)\b", re.I
    )
    marks = ("?", "\uff1f", "\u061f")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    found: list[str] = []
    for index, line in enumerate(lines):
        if not starts.match(line):
            continue
        pieces = []
        for offset in range(index, min(index + 4, len(lines))):
            part = lines[offset]
            if offset != index and starts.match(part):
                break
            pieces.append(part)
            question = " ".join(pieces)
            if len(question) > 1000:
                break
            if part.endswith(marks):
                following = lines[offset + 1] if offset + 1 < len(lines) else ""
                if following and not following.endswith(marks) and not starts.match(following):
                    found.append(question)
                break
        if len(found) == 12:
            break
    return found


def has_exact_faq_answer(passage: str, question: str) -> bool:
    """Break lexical-score ties using an explicit question with following text.

    Keep interrogative words here: dropping them would make a navigation title
    equivalent to the actual FAQ question. Source text and citation chunks stay
    unchanged. This is a bounded layout heuristic, not semantic answer validation.
    """

    def words(value: str) -> list[str]:
        return re.findall(r"[^\W_]+", unicodedata.normalize("NFC", value.casefold()))

    expected = words(question)
    if not expected:
        return False
    lines = passage.splitlines()
    question_marks = ("?", "\uff1f", "\u061f")
    for index, line in enumerate(lines):
        if not line.rstrip().endswith(question_marks) or words(line) != expected:
            continue
        following = next((value.strip() for value in lines[index + 1 :] if value.strip()), "")
        if following and not following.endswith(question_marks):
            return True
    return False
