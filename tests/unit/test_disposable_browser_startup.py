"""Exercise browser startup timing and cleanup without starting a real browser."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from tests.browser import browser_runtime as runtime


@pytest.fixture
def startup(monkeypatch, tmp_path):
    clock = [0.0]
    process = Mock()
    process.poll.return_value = None
    monkeypatch.setattr(runtime.subprocess, "Popen", Mock(return_value=process))
    monkeypatch.setattr(runtime.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(runtime.time, "sleep", lambda delay: clock.__setitem__(0, clock[0] + delay))
    client = Mock()
    client.put.return_value.json.return_value = {"webSocketDebuggerUrl": "ws://127.0.0.1/test"}
    monkeypatch.setattr(runtime.httpx, "Client", MagicMock())
    runtime.httpx.Client.return_value.__enter__.return_value = client
    browser = Mock()
    monkeypatch.setattr(runtime, "CDP", Mock(return_value=browser))
    return SimpleNamespace(
        clock=clock, process=process, client=client, browser=browser, root=tmp_path
    )


def publish_port(monkeypatch, startup, *, after=0, content="43123\n/fixture", blocked_reads=0):
    original = Path.read_text
    attempts = [0]

    def read(path, *args, **kwargs):
        if path.name != "DevToolsActivePort":
            return original(path, *args, **kwargs)
        attempts[0] += 1
        if attempts[0] <= blocked_reads:
            raise PermissionError("Synthetic transient file lock")
        if startup.clock[0] < after:
            raise FileNotFoundError("Synthetic delayed startup")
        return content

    monkeypatch.setattr(Path, "read_text", read)


def test_slow_browser_startup_connects_once_after_original_ten_second_window(monkeypatch, startup):
    publish_port(monkeypatch, startup, after=12)
    with runtime._launch_chromium("fictional-browser", startup.root, startup.root) as browser:
        assert browser is startup.browser
        assert startup.clock[0] >= 12
    startup.client.put.assert_called_once_with("http://127.0.0.1:43123/json/new?about:blank")
    startup.browser.call.assert_any_call("Browser.close")
    startup.process.terminate.assert_called_once()
    startup.process.wait.assert_called_once_with(timeout=8)


def test_transient_port_file_lock_is_retried(monkeypatch, startup):
    publish_port(monkeypatch, startup, blocked_reads=3)
    with runtime._launch_chromium("fictional-browser", startup.root, startup.root):
        assert startup.clock[0] > 0
    startup.client.put.assert_called_once()


@pytest.mark.parametrize("content", ["", "not-a-port", "0", "65536"])
def test_invalid_or_missing_port_times_out_without_connecting(monkeypatch, startup, content):
    publish_port(monkeypatch, startup, content=content)
    with (
        pytest.raises(RuntimeError, match="port was not readable in time"),
        runtime._launch_chromium("fictional-browser", startup.root, startup.root),
    ):
        pytest.fail("An invalid port must not yield a browser")
    assert 29 <= startup.clock[0] <= 31
    startup.client.put.assert_not_called()
    startup.process.terminate.assert_called_once()
    startup.process.wait.assert_called_once_with(timeout=8)


def test_early_process_exit_fails_immediately(monkeypatch, startup):
    publish_port(monkeypatch, startup, after=12)
    startup.process.poll.return_value = 7
    with (
        pytest.raises(RuntimeError, match="exited during startup"),
        runtime._launch_chromium("fictional-browser", startup.root, startup.root),
    ):
        pytest.fail("Exited browser must not be yielded")
    assert startup.clock[0] == 0
    startup.client.put.assert_not_called()
    startup.process.terminate.assert_not_called()
    startup.process.wait.assert_called_once_with(timeout=8)
