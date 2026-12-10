"""Staging/production must not accept volatile lead or workflow history."""

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from apps.api.app.main import create_app
from core.config.settings import AuthMode, Environment, Settings
from core.exceptions.errors import ConfigurationError
from workflows.runtime import build_runtime


def release_settings(**changes: object) -> Settings:
    values = {
        "_env_file": None,
        "environment": Environment.PRODUCTION,
        "auth_mode": AuthMode.TOKEN,
        "enable_dev_routes": False,
        "secret_key": "synthetic-release-configuration-only",
        "cors_allowed_origins": ["https://portal.example"],
        "lead_store_backend": "postgres",
        "workflow_store_backend": "postgres",
        "readiness_checks_required": True,
    }
    values.update(changes)
    return Settings(**values)  # type: ignore[arg-type]


@pytest.mark.parametrize("environment", [Environment.STAGING, Environment.PRODUCTION])
@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        ("lead_store_backend", "memory", "LEAD_STORE_BACKEND"),
        ("workflow_store_backend", "memory", "WORKFLOW_STORE_BACKEND"),
        ("readiness_checks_required", False, "READINESS_CHECKS_REQUIRED"),
    ],
)
def test_release_rejects_volatile_or_unchecked_storage(environment, field, value, expected):
    settings = release_settings(environment=environment, **{field: value})
    assert any(expected in problem for problem in settings.validate_for_runtime())


def test_worker_composition_rejects_unsafe_settings_before_building_integrations():
    settings = release_settings(lead_store_backend="memory")
    with patch("workflows.runtime.build_integrations") as integrations:
        with pytest.raises(ConfigurationError, match="LEAD_STORE_BACKEND"):
            build_runtime(settings)
        integrations.assert_not_called()


def test_api_refuses_a_development_runtime_injected_into_release_settings():
    local = build_runtime(Settings(_env_file=None, environment=Environment.TEST))  # type: ignore[call-arg]
    with pytest.raises(ConfigurationError, match="does not match"):
        create_app(release_settings(), runtime=local)


@pytest.mark.parametrize("environment", [Environment.DEVELOPMENT, Environment.TEST])
def test_local_profiles_keep_explicit_memory_backends(environment):
    settings = Settings(_env_file=None, environment=environment)  # type: ignore[call-arg]
    assert settings.validate_for_runtime() == []


@pytest.fixture
async def runtime():
    value = build_runtime(release_settings(readiness_probe_timeout_seconds=0.01))
    try:
        yield value
    finally:
        await value.shutdown()


@pytest.mark.asyncio
@pytest.mark.parametrize("dependency", ["PostgreSQL", "Redis"])
@pytest.mark.parametrize("failure", ["false", "exception", "timeout"])
async def test_dependency_failure_refuses_initialization_without_leaking_details(
    runtime, dependency, failure
):
    database, redis = AsyncMock(return_value=True), AsyncMock(return_value=True)
    probe = database if dependency == "PostgreSQL" else redis
    if failure == "false":
        probe.return_value = False
    elif failure == "exception":
        probe.side_effect = RuntimeError("synthetic private connection details")
    else:

        async def stalled(*args):
            await asyncio.sleep(60)

        probe.side_effect = stalled
    with (
        patch("workflows.runtime.ping_database", database),
        patch("workflows.runtime.ping_redis", redis),
    ):
        with pytest.raises(ConfigurationError, match=f"Required {dependency}") as error:
            await runtime.initialize()
        assert "private connection details" not in str(error.value)
        assert runtime._initialized is False
        if dependency == "PostgreSQL":
            redis.assert_not_called()


@pytest.mark.asyncio
async def test_success_requires_both_probes_and_failure_can_be_retried(runtime):
    database = AsyncMock(side_effect=[False, True])
    redis = AsyncMock(return_value=True)
    with (
        patch("workflows.runtime.ping_database", database),
        patch("workflows.runtime.ping_redis", redis),
    ):
        with pytest.raises(ConfigurationError):
            await runtime.initialize()
        await runtime.initialize()
        assert runtime._initialized is True
        await runtime.initialize()
        assert database.await_count == 2
        redis.assert_awaited_once()


@pytest.mark.asyncio
async def test_cancellation_is_not_converted_to_dependency_success(runtime):
    with (
        patch("workflows.runtime.ping_database", AsyncMock(side_effect=asyncio.CancelledError)),
        pytest.raises(asyncio.CancelledError),
    ):
        await runtime.initialize()
    assert runtime._initialized is False


@pytest.mark.asyncio
async def test_missing_engine_is_not_silently_substituted(runtime):
    engine = runtime._db_engine
    runtime._db_engine = None
    try:
        with pytest.raises(ConfigurationError, match="not configured"):
            await runtime.initialize()
    finally:
        runtime._db_engine = engine


@pytest.mark.asyncio
async def test_local_demo_initialization_does_not_probe_release_dependencies():
    value = build_runtime(Settings(_env_file=None, environment=Environment.TEST))  # type: ignore[call-arg]
    try:
        with (
            patch("workflows.runtime.ping_database", AsyncMock()) as database,
            patch("workflows.runtime.ping_redis", AsyncMock()) as redis,
        ):
            await value.initialize()
            database.assert_not_called()
            redis.assert_not_called()
    finally:
        await value.shutdown()
