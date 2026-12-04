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
    return {_CANONICAL.get(word, word) for word in words}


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
