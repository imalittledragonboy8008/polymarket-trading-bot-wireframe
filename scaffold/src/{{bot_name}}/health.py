"""HTTP liveness endpoint.

Single endpoint: GET /health
  200 OK   if beacon.seconds_since_last_tick() < threshold_s
  503      otherwise

Designed for systemd/Docker/k8s probes. No metrics export in v0.1.
"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from {{bot_name}}.monitor.beacon import Beacon


def make_handler(beacon: Beacon, threshold_s: float) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path != "/health":
                self.send_response(404)
                self.end_headers()
                return
            stale = beacon.seconds_since_last_tick() > threshold_s
            status = 503 if stale else 200
            body = b'{"status":"stale"}' if stale else b'{"status":"ok"}'
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            # Silence default stderr access log.
            return

    return Handler


def serve_in_background(
    beacon: Beacon, port: int, threshold_s: float
) -> tuple[HTTPServer, threading.Thread]:
    server = HTTPServer(("0.0.0.0", port), make_handler(beacon, threshold_s))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread
