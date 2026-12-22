"""Facilities boundaries do not treat a UI persona or sales role as permission."""

from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from core.exceptions.errors import AuthorizationError
from core.security.organization_membership import MembershipActor
from database.repositories.facilities_intake import FacilitiesIntake
from schemas.facilities.models import DetailsRequest, WaterLeakReport


@pytest.mark.parametrize(
    "change",
    [
        {"description": " "},
        {"description": "x" * 3001},
        {"description": "text\x00"},
        {"location_id": UUID(int=0)},
        {"reported_urgent": "yes"},
        {"reported_urgent": 1},
        {"organization_id": str(uuid4())},
        {"permission": "review"},
    ],
)
def test_untrusted_intake_cannot_supply_scope_roles_or_invalid_content(change):
    body = {"location_id": uuid4(), "description": "Fictional water near riser", **change}
    with pytest.raises(ValidationError):
        WaterLeakReport.model_validate(body)


def test_arabic_english_and_multiline_report_are_preserved():
    text = "تسرب مياه قرب الباب\nWater reported near the door."
    report = WaterLeakReport(location_id=uuid4(), description="  " + text + "  ")
    assert report.description == text
    assert report.reported_urgent is False
    with pytest.raises(ValidationError):
        report.__setattr__("reported_urgent", True)


@pytest.mark.parametrize("question", [" ", "x" * 1001, "text\x01"])
def test_detail_questions_are_bounded(question):
    with pytest.raises(ValidationError):
        DetailsRequest(question=question)


@pytest.mark.parametrize("environment", ["production", "staging", ""])
def test_foundation_requires_explicit_local_environment(environment):
    with pytest.raises(ValueError):
        FacilitiesIntake(Mock(), environment=environment, session_authority=AsyncMock())


async def test_ui_or_legacy_membership_actor_is_not_a_session_authority():
    factory = Mock()
    store = FacilitiesIntake(factory, environment="test", session_authority=AsyncMock())
    actor = MembershipActor(uuid4(), uuid4(), 1)
    with pytest.raises(AuthorizationError):
        await store.get(actor, uuid4())  # type: ignore[arg-type]
    factory.assert_not_called()


async def test_constructed_invalid_model_is_revalidated_before_storage():
    factory = Mock()
    store = FacilitiesIntake(factory, environment="test", session_authority=AsyncMock())
    report = WaterLeakReport.model_construct(
        location_id=uuid4(), description="", reported_urgent=True
    )
    with pytest.raises(ValidationError):
        await store.report(Mock(), uuid4(), report)
    factory.assert_not_called()
