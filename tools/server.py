#!/usr/bin/env python3
"""Local HTTP API and static dashboard server with 24-hour background scheduler."""

from __future__ import annotations

import argparse
import json
import mimetypes
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tools.env_loader import AppConfig, load_config
from tools.scrape_newsletters import Fetcher, run_scrape
from tools.storage import Storage


class ScraperrrContext:
    """Thread-safe shared coordinator for storage, scraping lock, and config."""

    def __init__(
        self,
        config: AppConfig,
        storage: Storage,
        fetcher: Fetcher | None = None,
    ) -> None:
        self.config = config
        self.storage = storage
        self.fetcher = fetcher
        self._scrape_lock = threading.Lock()

    def trigger_scrape(self) -> dict[str, Any]:
        """Serialize scrape runs and update local website persistence."""
        with self._scrape_lock:
            result = run_scrape(
                window_hours=self.config.window_hours,
                fetcher=self.fetcher,
                only_within_window=True,
                tmp_dir=self.config.tmp_dir,
            )
            return self.storage.ingest_scrape_result(
                result,
                window_hours=self.config.window_hours,
            )


def make_handler(ctx: ScraperrrContext) -> type[BaseHTTPRequestHandler]:
    """Bind a ScraperrrContext to a stateless request handler class."""

    class ScraperrrHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_static(self, rel_path: str) -> None:
            web_root = ctx.config.web_dir.resolve()
            clean_rel = rel_path.lstrip("/") or "index.html"
            candidate = (web_root / clean_rel).resolve()
            if not candidate.is_relative_to(web_root) or not candidate.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                return

            content_type, _ = mimetypes.guess_type(str(candidate))
            data = candidate.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _read_json_body(self) -> dict[str, Any]:
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError as exc:
                raise ValueError("Invalid Content-Length") from exc
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            if not raw:
                return {}
            parsed = json.loads(raw.decode("utf-8"))
            if not isinstance(parsed, dict):
                raise ValueError("JSON body must be an object")
            return parsed

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path == "/api/health":
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "last_run": ctx.storage.get_last_run()},
                )
                return
            if path == "/api/dashboard":
                payload = ctx.storage.get_dashboard_payload(window_hours=ctx.config.window_hours)
                self._send_json(HTTPStatus.OK, payload)
                return
            if path == "/":
                self._send_static("index.html")
                return
            self._send_static(path)

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path == "/api/scrape":
                try:
                    payload = ctx.trigger_scrape()
                except Exception as exc:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"Scrape failed: {exc}"})
                    return
                self._send_json(HTTPStatus.OK, payload)
                return

            if path.startswith("/api/articles/") and path.endswith("/save"):
                parts = path.strip("/").split("/")
                if len(parts) != 4:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid article path"})
                    return
                article_id = parts[2]
                try:
                    body = self._read_json_body()
                except (json.JSONDecodeError, ValueError):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON body"})
                    return

                saved_flag = body.get("saved") if "saved" in body else None
                updated = ctx.storage.toggle_save(article_id, saved=saved_flag)
                if updated is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Article not found"})
                    return
                self._send_json(HTTPStatus.OK, updated)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown endpoint"})

    return ScraperrrHandler


def start_scheduler_thread(
    ctx: ScraperrrContext,
    stop_event: threading.Event,
    poll_seconds: int = 60,
) -> threading.Thread:
    """Poll every poll_seconds and execute a scrape whenever the 24h cycle is due."""

    def _loop() -> None:
        while not stop_event.is_set():
            try:
                if ctx.storage.is_run_due():
                    ctx.trigger_scrape()
            except Exception:
                pass
            stop_event.wait(poll_seconds)

    thread = threading.Thread(target=_loop, name="scraperrr-24h-scheduler", daemon=True)
    thread.start()
    return thread


def create_server(
    config: AppConfig | None = None,
    db_path: Path | None = None,
    fetcher: Fetcher | None = None,
) -> tuple[ThreadingHTTPServer, ScraperrrContext]:
    """Instantiate configured HTTP server and context for CLI or test use."""
    cfg = config or load_config()
    storage = Storage(db_path or cfg.db_path)
    ctx = ScraperrrContext(cfg, storage, fetcher=fetcher)
    server = ThreadingHTTPServer((cfg.host, cfg.port), make_handler(ctx))
    return server, ctx


def main() -> int:
    """Start the local Glaido / Scraperrr dashboard server."""
    cfg = load_config()
    parser = argparse.ArgumentParser(description="Run Glaido / Scraperrr dashboard & 24h scraper server.")
    parser.add_argument("--host", default=cfg.host)
    parser.add_argument("--port", type=int, default=cfg.port)
    parser.add_argument("--no-scheduler", action="store_true", help="Disable automatic 24h background scraping")
    args = parser.parse_args()

    runtime_cfg = AppConfig(
        host=args.host,
        port=args.port,
        window_hours=cfg.window_hours,
        db_path=cfg.db_path,
        tmp_dir=cfg.tmp_dir,
        web_dir=cfg.web_dir,
    )
    server, ctx = create_server(runtime_cfg)
    stop_event = threading.Event()
    if not args.no_scheduler:
        start_scheduler_thread(ctx, stop_event, poll_seconds=60)

    print(f"Glaido Scraperrr running at http://{runtime_cfg.host}:{runtime_cfg.port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        server.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
