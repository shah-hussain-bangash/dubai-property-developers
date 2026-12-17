"""Fictional repair commands require exact IDs, readable bounded text and confirmation."""

from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from schemas.facilities.repairs import SubmitRepair, VerifyRepair


def submission():
    return dict(
        work_order_id=uuid4(),
        receipt_id=uuid4(),
        version=1,
        request_id=uuid4(),
        notes="Fictional notes · ملاحظات",
        evidence_note="Observed in local exercise",
        reference_only_confirmed=True,
    )


@pytest.mark.parametrize(
    "change",
    [
        {"work_order_id": UUID(int=0)},
        {"receipt_id": UUID(int=0)},
        {"request_id": UUID(int=0)},
        {"version": True},
        {"version": 0},
        {"version": "1"},
        {"reference_only_confirmed": False},
        {"reference_only_confirmed": "true"},
        {"notes": "  "},
        {"notes": "x" * 3001},
        {"notes": "bad\x00note"},
        {"evidence_note": ""},
        {"evidence_note": "x" * 1001},
        {"file_url": "https://example.com/private.jpg"},
    ],
)
def test_invalid_repair_submission_is_rejected(change):
    with pytest.raises(ValidationError):
        SubmitRepair(**{**submission(), **change})


@pytest.mark.parametrize(
    "change",
    [
        {"decision": "closed"},
        {"reason": " "},
        {"reason": "bad\x00"},
        {"submission_id": UUID(int=0)},
    ],
)
def test_invalid_repair_verdict_is_rejected(change):
    data = submission()
    for key in ("request_id", "notes", "evidence_note"):
        data.pop(key)
    with pytest.raises(ValidationError):
        VerifyRepair(
            **{
                **data,
                "submission_id": uuid4(),
                "decision": "verified",
                "reason": "Fictional supervised exercise",
                **change,
            }
        )


def test_valid_repair_commands_are_frozen_and_allow_arabic():
    item = SubmitRepair(**submission())
    assert "ملاحظات" in item.notes
    with pytest.raises(ValidationError):
        item.version = 2
