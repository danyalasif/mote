import logging
import socket
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from mote.page import build_page

logger = logging.getLogger('mote')


class MoteServer(ThreadingHTTPServer):
    daemon_threads = True


def make_server(host: str, port: int, db, poll_seconds: int, purifier) -> MoteServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlparse(self.path).path
            if path == '/favicon.ico':
                self._send(204, b'', 'text/plain')
                return
            if path != '/':
                self._send(404, b'Not found', 'text/plain; charset=utf-8')
                return
            try:
                html = build_page(
                    db,
                    now=int(time.time()),
                    poll_seconds=poll_seconds,
                    heartbeat_warning=purifier.heartbeat_warning,
                )
                payload = html.encode('utf-8')
            except Exception:
                logger.exception('Could not render the page')
                self._send(500, b'Mote could not render the page.', 'text/plain; charset=utf-8')
                return
            self._send(200, payload, 'text/html; charset=utf-8')

        def _send(self, status: int, payload: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(payload)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            if payload:
                self.wfile.write(payload)

        def log_message(self, fmt, *args):
            logger.info('%s %s', self.address_string(), fmt % args)

    return MoteServer((host, port), Handler)


def local_ip() -> str | None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(('192.0.2.1', 9))
        return sock.getsockname()[0]
    except OSError:
        return None
    finally:
        sock.close()
