"""HTTP API and dashboard server command."""

from __future__ import annotations

import sys

from trade.infrastructure.config import AppConfig


def serve(args, config: AppConfig) -> int:
    import uvicorn

    from trade.interfaces.api.app import create_app

    host = args.host or config.server.host
    port = args.port or config.server.port
    app = create_app(
        config,
        start_collector=bool(args.collect),
        static_dir=args.static_dir or config.server.static_dir,
    )
    print(f"API: http://{host}:{port}/api/v1  |  Docs: http://{host}:{port}/docs", file=sys.stderr)
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level=config.logs.level.lower(),
        access_log=config.server.access_log,
    )
    return 0
