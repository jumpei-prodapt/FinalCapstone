"""Run the web UI (ADR-151) on 127.0.0.1.

    uv run python -m web.serve --port 8700 --api-url http://127.0.0.1:8000

WEB_API_URL and WEB_TOKENS_FILE are read by web.main (make demo sets both). The access log is
off: the web process logs no request lines, bodies or tokens.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="web.serve", description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8700)
    parser.add_argument("--api-url", default=None, help="the API's URL (default WEB_API_URL)")
    parser.add_argument("--tokens-file", default=None, help="default WEB_TOKENS_FILE")
    args = parser.parse_args(argv)
    if args.api_url:
        os.environ["WEB_API_URL"] = args.api_url
    if args.tokens_file:
        os.environ["WEB_TOKENS_FILE"] = args.tokens_file

    import uvicorn

    from web.main import HOSTS, create_app

    uvicorn.run(
        create_app(allowed_hosts=sorted({*HOSTS, args.host})),
        host=args.host,
        port=args.port,
        access_log=False,
        log_level="warning",
        server_header=False,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
