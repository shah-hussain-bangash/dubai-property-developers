"""Conservative presence checks for four easily confused English operations.

This is not semantic answer validation. A requested operation must occur in
source text beyond recognized question headings. Original quotes stay intact.
Differently worded policies may be refused; no synonyms are added to retrieval.
"""

from knowledge.embeddings.base import tokenize_unicode
from knowledge.retrieval.source_terms import source_faq_questions

_ACTION_FORMS = (
    frozenset(
        [
            "refund",
            "refunds",
            "refunded",
            "refunding",
            "refundable",
            "reimbursement",
            "reimbursements",
            "reimburse",
            "reimburses",
            "reimbursed",
            "reimbursing",
            "reimbursable",
        ]
    ),
    frozenset(
        [
            "cancel",
            "cancels",
            "cancelled",
            "canceled",
            "cancelling",
            "canceling",
            "cancellation",
            "cancellations",
        ]
    ),
    frozenset(["reschedule", "reschedules", "rescheduled", "rescheduling"]),
    frozenset(
        [
            "delete",
            "deletes",
            "deleted",
            "deleting",
            "deletion",
            "deletions",
            "erase",
            "erases",
            "erased",
            "erasing",
        ]
    ),
)


def has_requested_action_terms(question: str, passage: str) -> bool:
    requested = set(tokenize_unicode(question))
    groups = [forms for forms in _ACTION_FORMS if forms & requested]
    if not groups:
        return True
    text = " ".join(passage.split())
    # FAQ wording may name an operation even when the following text does not
    # explain it. Never use that question heading alone as action evidence.
    for heading in source_faq_questions(passage):
        text = text.replace(" ".join(heading.split()), " ")
    for line in passage.splitlines():
        if line.rstrip().endswith(("?", "\uff1f", "\u061f")):
            text = text.replace(" ".join(line.split()), " ")
    supplied = set(tokenize_unicode(text))
    return all(forms & supplied for forms in groups)
