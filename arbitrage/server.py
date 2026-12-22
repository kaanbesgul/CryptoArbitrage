"""Local web server: serves web/ and keeps web/data/*.json fresh in the background."""
from __future__ import annotations

import functools
import logging
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from .scanner import WEB_DIR, Scanner

log = logging.getLogger(__name__)


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".json": "application/json"}

    def end_headers(self):
        # Data changes every scan; pages and scripts may change while you edit them.
        self.send_header("Cache-Control", "no-store" if self.path.startswith("/data/") else "no-cache")
        super().end_headers()

    def log_message(self, format, *args):
        log.debug("%s %s", self.address_string(), format % args)


def serve(scanner: Scanner, host: str = "127.0.0.1", port: int = 8000) -> None:
    stop = threading.Event()
    worker = threading.Thread(target=scanner.run_forever, args=(stop,), name="scanner", daemon=True)
    worker.start()
    handler = functools.partial(Handler, directory=str(WEB_DIR))
    with ThreadingHTTPServer((host, port), handler) as httpd:
        log.info("open http://%s:%d  (Ctrl+C to stop)", host if host != "0.0.0.0" else "127.0.0.1", port)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            scanner.close()
