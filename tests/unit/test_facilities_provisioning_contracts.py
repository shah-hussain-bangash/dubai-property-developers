"""Bounded Facilities setup commands do not accept client-selected authority."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from schemas.facilities.provisioning import ChangeGrant, CreateLocation


@pytest.mark.parametrize(
    "changes",
    [
        {"id": "00000000-0000-0000-0000-000000000000"},
        {"code": " "},
        {"code": "x" * 81},
        {"code": "a\nb"},
        {"kind": "sales_property"},
        {"kind": "unit"},
        {"organization_id": str(uuid4())},
        {"parent_id": str(uuid4())},
    ],
)
def test_invalid_location_commands(changes):
    with pytest.raises(ValidationError):
        CreateLocation.model_validate(
            {"id": uuid4(), "kind": "building", "code": "Fictional tower", **changes}
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"active": "true"},
        {"version": True},
        {"membership_version": False},
        {"version": -1},
        {"membership_version": 0},
        {"permission": "owner"},
        {"user_id": "00000000-0000-0000-0000-000000000000"},
        {"role": "owner"},
    ],
)
def test_invalid_grant_commands(changes):
    with pytest.raises(ValidationError):
        ChangeGrant.model_validate(
            {
                "user_id": uuid4(),
                "location_id": uuid4(),
                "permission": "report",
                "active": True,
                "membership_version": 1,
                "version": 0,
                **changes,
            }
        )


def test_unicode_codes_and_parent_contract_are_retained():
    parent, child = uuid4(), uuid4()
    result = CreateLocation(id=child, kind="unit", code="  شقة 101  ", parent_id=parent)
    assert result.code == "شقة 101" and result.parent_id == parent
    with pytest.raises(ValidationError):
        CreateLocation(id=child, kind="asset", code="Fictional pipe", parent_id=child)
