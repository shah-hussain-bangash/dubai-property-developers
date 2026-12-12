"""A matching subject must not substitute one requested operation for another."""

import pytest

from knowledge.assigned_sources import AssignedSources

MISMATCHES = [
    ("The final payment is due on 14 March 2030.", "When is the final payment refunded?"),
    ("The final payment is due on 14 March 2030.", "Can the final payment be reimbursed?"),
    (
        "How do I book a viewing?\nSubmit a request through the portal.",
        "How do I cancel a viewing?",
    ),
    (
        "How do I book a viewing?\nSubmit a request through the portal.",
        "How do I reschedule a viewing?",
    ),
    (
        "How can I register a client?\nProvide their name and contact details.",
        "How can I delete a client?",
    ),
    (
        "How can I register a client?\nProvide their name and contact details.",
        "How can I erase a client?",
    ),
    (
        "How do I cancel a viewing?\nCancellation requires approval.",
        "How do I cancel and refund a viewing?",
    ),
    (
        "When is the final payment refunded?\nThe final payment is due on 14 March 2030.",
        "When is the final payment refunded?",
    ),
    (
        "Final payment refunded?\nThe final payment is due on 14 March 2030.",
        "When is the final payment refunded?",
    ),
]


@pytest.mark.parametrize("captured", [False, True])
@pytest.mark.parametrize("text,question", MISMATCHES)
def test_mismatched_operation_or_question_only_mention_abstains(tmp_path, text, question, captured):
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    store.add("tenant", "documents", "Fictional guide", "pdf", [text], customer_safe=True)
    reader = store.capture("tenant", "documents") if captured else store
    for customer in (False, True):
        answer = reader.answer("tenant", "documents", question, customer=customer)
        assert not answer["answered"] and not answer["sources"]


@pytest.mark.parametrize(
    "text,question",
    [
        ("Final payment refunds are unavailable.", "When is the final payment refunded?"),
        (
            "The final payment reimbursement policy requires review.",
            "Can the final payment be reimbursed?",
        ),
        (
            "How do I cancel a viewing?\nCancellation requires staff approval.",
            "How do I cancel a viewing?",
        ),
        (
            "How do I reschedule a viewing?\nRescheduling requires staff approval.",
            "How do I reschedule a viewing?",
        ),
        (
            "How can I delete a client?\nDeletion requires staff approval.",
            "How can I delete a client?",
        ),
        (
            "How do I cancel and refund a viewing?\nCancellation is reviewed; refunds are unavailable.",
            "How do I cancel and refund a viewing?",
        ),
        ("The final payment is due on 14 March 2030.", "When is the final payment due?"),
    ],
)
def test_explicit_action_policy_keeps_the_exact_source_quote(tmp_path, text, question):
    store = AssignedSources(str(tmp_path / "sources.sqlite3"))
    own = store.add("tenant", "documents", "Own guide", "pdf", [text])
    store.add("other", "documents", "Other tenant", "pdf", [text], customer_safe=True)
    store.add("tenant", "email", "Other agent", "pdf", [text], customer_safe=True)
    answer = store.answer("tenant", "documents", question)
    assert answer["answered"] and answer["text"] == "[1] " + text
    assert answer["sources"][0]["source_id"] == own["id"]
    assert answer["sources"][0]["page"] == 1
    assert not store.answer("tenant", "documents", question, customer=True)["answered"]
