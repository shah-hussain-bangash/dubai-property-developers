"""Fictional account checks inside the disposable portal journey, never a hosted URL."""

from __future__ import annotations

import secrets
from typing import Any


def verify_accounts(
    call: Any,
    client: Any,
    admin: Any,
    alpha: Any,
    beta: Any,
    visitor: Any,
    identity: str,
    password: str,
) -> dict[str, Any]:
    """Use only the parent rehearsal's accounts, clients and loopback server."""
    login = "/api/portal-auth/login"
    security = "/api/portal-auth/security"
    workspace = "/api/agent-portal/workspace"
    email = "fictional.alpha@example.test"
    replacement = secrets.token_urlsafe(30)

    def sign_in(who: Any, value: str, status: int = 200) -> Any:
        return call(
            who, "POST", login, {"email": email, "password": value, "portal": "agent"}, status
        )

    with client() as second, client() as stale:
        call(
            visitor,
            "POST",
            login,
            {"email": "fictional.admin@example.test", "password": password, "portal": "agent"},
            401,
        )
        call(
            visitor,
            "POST",
            login,
            {"email": email, "password": password, "portal": "admin"},
            401,
        )
        assert sign_in(second, password)["destination"] == "/agent-portal"
        sessions = call(alpha, "GET", security + "/sessions")
        assert len(sessions["sessions"]) == 2
        revoked = call(alpha, "POST", security + "/sessions", {"mode": "others"})
        assert revoked == {"revoked": 1, "signedOut": False}
        call(second, "GET", workspace, status=401)
        sign_in(second, password)
        stale.cookies.update(alpha.cookies)
        changed = call(
            alpha,
            "POST",
            security + "/password",
            {
                "currentPassword": password,
                "newPassword": replacement,
                "confirmation": replacement,
            },
        )
        assert changed == {"changed": True, "previousSessionsRevoked": 2}
        call(stale, "GET", workspace, status=401)
        call(second, "GET", workspace, status=401)
        call(beta, "GET", workspace)
        sign_in(second, password, 401)
        sign_in(second, replacement)
        cross_site = alpha.post(
            security + "/sessions",
            json={"mode": "all"},
            headers={"Origin": "https://other.example"},
        )
        assert cross_site.status_code == 403
        call(alpha, "GET", workspace)
        call(beta, "GET", security + "/members", status=403)
        access_path = security + f"/members/{identity}/access"
        body = {
            "currentPassword": password,
            "suspended": True,
            "version": 0,
            "reason": "Fictional local access review",
        }
        call(beta, "POST", access_path, body, 403)
        call(
            admin,
            "POST",
            access_path,
            {**body, "currentPassword": "Incorrect-fictional-password"},
            403,
        )
        call(alpha, "GET", workspace)
        suspended = call(admin, "POST", access_path, body)
        assert suspended == {"suspended": True, "accessVersion": 1, "revoked": 2}
        call(alpha, "GET", workspace, status=401)
        call(second, "GET", workspace, status=401)
        sign_in(second, replacement, 401)
        call(beta, "GET", workspace)
        call(admin, "POST", access_path, {**body, "suspended": False}, 409)
        restored = call(admin, "POST", access_path, {**body, "suspended": False, "version": 1})
        assert restored == {"suspended": False, "accessVersion": 2, "revoked": 0}
        call(alpha, "GET", workspace, status=401)
        call(second, "GET", workspace, status=401)
        sign_in(alpha, replacement)
        call(alpha, "GET", workspace)
        logged_out = call(alpha, "POST", security + "/sessions", {"mode": "all"})
        assert logged_out == {"revoked": 1, "signedOut": True}
        call(alpha, "GET", workspace, status=401)
        sign_in(alpha, replacement)

    mail = "/api/portal-auth/email"
    assert call(admin, "GET", mail + "/status")["configured"] is False
    disabled = call(visitor, "POST", mail + "/request-reset", {"email": email}, 503)
    assert "not configured" in disabled["error"]
    call(alpha, "POST", mail + "/request-verification", {}, 503)
    call(
        visitor,
        "POST",
        mail + "/reset",
        {"token": "x" * 43, "password": password, "confirmation": password},
        400,
    )
    call(alpha, "GET", workspace)
    return {
        "portal_identity_selection": "passed",
        "other_session_revocation": "passed",
        "password_change_and_old_session_invalidation": "passed",
        "cross_origin_mutation_refused": "passed",
        "member_admin_controls_refused": "passed",
        "admin_reauthentication_required": "passed",
        "suspension_blocks_existing_and_new_sessions": "passed",
        "stale_access_change_refused": "passed",
        "reactivation_does_not_restore_old_sessions": "passed",
        "other_operator_session_preserved": "passed",
        "logout_invalidates_session": "passed",
        "unconfigured_email_recovery": "503, no delivery claimed",
        "invalid_reset_token": "400, active account unchanged",
        "live_email_delivery_tested": False,
    }
