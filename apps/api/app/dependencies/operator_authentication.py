"""Strict cookie transport for an injected trusted operator verifier; no login issuance."""

from collections.abc import Mapping
from uuid import UUID

from fastapi import Depends, HTTPException, Request

from core.security.account_contracts import Dependency
from core.security.oidc_verification import nonce_digest
from core.security.operator_authentication import OperatorAuthentication
from core.security.organization_setup import VerifiedSetupOperator


def operator_authentication_dependency(
    verifier: OperatorAuthentication,
    *,
    get_organization: Dependency,
    trusted_origins: Mapping[UUID, str],
) -> Dependency:
    """Organization selection comes from server routing, never a header/body/session claim."""
    origins = dict(trusted_origins)
    if (
        not origins
        or not callable(get_organization)
        or not callable(getattr(verifier, "verify", None))
    ):
        raise ValueError("Trusted routing, origins and operator verifier required")

    async def operator(
        request: Request, organization_id: UUID = Depends(get_organization)
    ) -> VerifiedSetupOperator:
        if (
            origins.get(organization_id) != f"{request.url.scheme}://{request.url.netloc}"
            or request.headers.getlist("authorization")
            or len(request.headers.getlist("cookie")) != 1
        ):
            raise HTTPException(401)
        name = "__Host-dpd_operator_" + organization_id.hex
        values = [
            part.strip().partition("=")[2]
            for header in request.headers.getlist("cookie")
            for part in header.split(";")
            if part.strip().partition("=")[0] == name
        ]
        if len(values) != 1:
            raise HTTPException(401)
        try:
            nonce_digest(values[0])
        except ValueError:
            raise HTTPException(401) from None
        result = await verifier.verify(values[0], organization_id=organization_id)
        if not isinstance(result, VerifiedSetupOperator):
            raise HTTPException(401)
        return result

    return operator
