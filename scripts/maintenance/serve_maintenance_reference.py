"""Explicit disposable reference receiver, numeric loopback only; no app activation."""

import argparse
import os
from pathlib import Path
from uuid import UUID

import uvicorn
from pydantic import SecretStr

from apps.api.app.maintenance_reference import create_reference_receiver
from integrations.maintenance.reference_store import ReferenceMaintenanceStore


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--organization-id", type=UUID, required=True)
    parser.add_argument("--environment", choices=("test", "development"), required=True)
    parser.add_argument("--port", type=int, default=9087)
    parser.add_argument("--reuse-existing", action="store_true")
    args = parser.parse_args(argv)
    if not 1024 <= args.port <= 65535:
        parser.error("Choose an explicit unprivileged loopback port")
    encryption = os.environ.get("MAINTENANCE_REFERENCE_ENCRYPTION_KEY", "")
    signing = os.environ.get("MAINTENANCE_REFERENCE_SIGNING_KEY", "")
    if not encryption or len(signing) < 32:
        parser.error(
            "Set separate reference encryption and signing keys in the local environment first"
        )
    store = ReferenceMaintenanceStore(
        args.database.absolute(),
        encryption,
        environment=args.environment,
        reuse_existing=args.reuse_existing,
    )
    app = create_reference_receiver(
        store=store,
        secrets={args.organization_id: SecretStr(signing)},
        environment=args.environment,
    )
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
