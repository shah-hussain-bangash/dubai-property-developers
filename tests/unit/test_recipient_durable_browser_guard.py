"""Prevent the opt-in browser suite from touching ordinary development/primary storage."""

from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from tests.browser.test_recipient_durable_browser import check_environment


@pytest.mark.parametrize(
    "change",
    ["valid", "production", "remote", "database", "disposable", "integration", "missing_binary"],
)
def test_durable_browser_requires_explicit_disposable_loopback_configuration(
    monkeypatch, tmp_path, change
):
    executable = tmp_path / "fixture-chrome"
    executable.write_text("test guard only; never executed", encoding="utf-8")
    monkeypatch.setenv("RECIPIENT_BROWSER_EXECUTABLE", str(executable))
    monkeypatch.setenv("RUN_INTEGRATION_TESTS", "0" if change == "integration" else "1")
    monkeypatch.setenv("RECIPIENT_BROWSER_DISPOSABLE_DB", "0" if change == "disposable" else "1")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    host = "remote.example.com" if change == "remote" else "127.0.0.1"
    name = "customer_database" if change == "database" else "dpd_recipient_browser"
    settings = SimpleNamespace(
        is_dev_like=change != "production",
        database_url=SecretStr(f"postgresql+asyncpg://{host}:15432/{name}"),
    )
    monkeypatch.setattr("tests.browser.test_recipient_durable_browser.Settings", lambda: settings)
    if change == "missing_binary":
        monkeypatch.setenv("RECIPIENT_BROWSER_EXECUTABLE", str(tmp_path / "missing"))
    if change == "valid":
        assert check_environment() == executable.resolve()
    else:
        with pytest.raises((ValueError, FileNotFoundError)):
            check_environment()
