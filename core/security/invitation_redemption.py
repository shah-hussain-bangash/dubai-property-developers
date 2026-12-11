"""Reviewed server-only invitation/initial-identity composition contracts."""

import hashlib
from dataclasses import dataclass
from uuid import UUID

from core.security.identity_enrollment import ReviewedIdentityEnrollment
from core.security.membership_sessions import identity_text
from core.security.organization_membership import MembershipSnapshot, valid_id


@dataclass(frozen=True, slots=True)
class ReviewedInvitationRedemption:
    enrollment: ReviewedIdentityEnrollment
    invitation_id: UUID
    client_id: str

    def __post_init__(self) -> None:
        if (
            not isinstance(self.enrollment, ReviewedIdentityEnrollment)
            or self.enrollment.membership_version != 1
        ):
            raise ValueError("Reviewed initial identity and membership version one required")
        valid_id(self.invitation_id)
        identity_text(self.client_id)

    def fingerprint(self) -> str:
        return hashlib.sha256(
            (
                self.enrollment.fingerprint() + ":" + str(self.invitation_id) + ":" + self.client_id
            ).encode()
        ).hexdigest()


@dataclass(frozen=True, slots=True)
class RedeemedInvitationIdentity:
    membership: MembershipSnapshot
    identity_id: UUID
    review_id: UUID
