"""Explicit file panel rendering, unchecked confirmation and matching CSP."""

import base64
import hashlib

import pytest

from apps.api.app.facilities_repair_workspace import SCRIPT, STYLE, repair_workspace_page


@pytest.mark.parametrize("flag", [None, 1, "true"])
def test_private_file_page_requires_actual_boolean(flag):
    with pytest.raises(ValueError):
        repair_workspace_page(evidence_enabled=flag)


@pytest.mark.parametrize("enabled", [False, True])
def test_private_file_panel_is_explicit_accessible_and_csp_bound(enabled):
    response = repair_workspace_page(evidence_enabled=enabled)
    html = response.body.decode()
    assert ('id="repair-file-input"' in html) is enabled
    assert "FILE_PANEL_VALUE" not in html
    for value in (SCRIPT, STYLE):
        assert (
            "'sha256-" + base64.b64encode(hashlib.sha256(value.encode()).digest()).decode() + "'"
            in response.headers["content-security-policy"]
        )
    if enabled:
        assert 'accept=".txt,text/plain"' in html
        assert 'id="repair-file-confirm" type="checkbox"' in html and " checked" not in html
        assert 'id="repair-file-status" role="status"' in html
        assert 'id="repair-file-text"' in html and 'dir="auto" tabindex="-1"' in html
        assert "File-aware supervisor verdicts are not connected yet" in html
        assert "No files or photos are uploaded here" not in html
