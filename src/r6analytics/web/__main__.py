"""``python -m r6analytics.web`` - start the local analytics web app."""

from __future__ import annotations

import argparse
import sys
import threading
import webbrowser
from pathlib import Path

from ..config.loader import REPO_ROOT, load_config
from .server import AppState, make_server
from .store import Store

DEFAULT_PORT = 8766


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="r6a web", description="Local R6 replay analytics web app (127.0.0.1 only).")
    parser.add_argument("--host", default="127.0.0.1", help="bind address (default 127.0.0.1; do not expose this app to a network)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"TCP port (default {DEFAULT_PORT})")
    parser.add_argument("--data-dir", default=None, help="where the SQLite database lives (default: <out_dir>/web)")
    parser.add_argument("--config", default=None, help="config TOML (default config/default.toml)")
    parser.add_argument("--no-open", action="store_true", help="do not open the browser")
    parser.add_argument("--verbose", action="store_true", help="log every request")
    args = parser.parse_args(argv)

    config = load_config(args.config)
    out_dir = Path(config.paths.out_dir)
    if not out_dir.is_absolute():
        out_dir = REPO_ROOT / out_dir
    data_dir = Path(args.data_dir) if args.data_dir else out_dir / "web"
    data_dir.mkdir(parents=True, exist_ok=True)
    store = Store(data_dir / "r6a.sqlite")
    app = AppState(store, config, data_dir)
    try:
        server = make_server(app, args.host, args.port, verbose=args.verbose)
    except OSError as exc:
        print(f"error: cannot bind {args.host}:{args.port}: {exc}", file=sys.stderr)
        return 2
    url = f"http://{args.host}:{args.port}/"
    print(f"R6 Analytics web app: {url}")
    print(f"database: {store.path}")
    print("replay roots:", ", ".join(str(r) for r in app.configured_roots()) or "(none)")
    print("Ctrl+C stops the server.")
    if not args.no_open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping")
    finally:
        if app.job and app.job.is_alive():
            app.job.cancel()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
