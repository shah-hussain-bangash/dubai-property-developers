"""Read-only startup acceptance against disposable CI PostgreSQL and Redis."""

import os

import pytest

from core.config.settings import Settings
from workflows.runtime import build_runtime

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="Integration tests disabled"
    ),
]


@pytest.mark.parametrize("environment", ["staging", "production"])
async def test_release_runtime_starts_with_real_required_dependencies(environment):
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        environment=environment,
        auth_mode="token",
        enable_dev_routes=False,
        secret_key="synthetic-release-startup-test-only",
        cors_allowed_origins=["https://portal.example"],
        lead_store_backend="postgres",
        workflow_store_backend="postgres",
        readiness_checks_required=True,
    )
    runtime = build_runtime(settings)
    try:
        await runtime.initialize()
        assert runtime._initialized is True
        assert runtime.assigned_sources is None
        # No fictional production corpus is loaded as part of this startup.
    finally:
        await runtime.shutdown()
