"""Serve the API on http://localhost:3001 without AWS; saved rules and widgets last until it stops.

    python -m backend.functions.api.local
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

from .app import App
from .handler import respond
from .store import MemoryStore

KEY = "local"
app = App(MemoryStore(), KEY)


class Handler(BaseHTTPRequestHandler):
    def _serve(self) -> None:
        url = urlsplit(self.path)
        length = int(self.headers.get("content-length") or 0)
        answer = respond(app, {
            "rawPath": url.path,
            "queryStringParameters": dict(parse_qsl(url.query)),
            "headers": {name.lower(): value for name, value in self.headers.items()},
            "requestContext": {"http": {"method": self.command}},
            "body": self.rfile.read(length).decode("utf-8", "replace") if length else None,
        })
        self._send(answer["statusCode"], answer["headers"], answer.get("body", "").encode())

    do_GET = do_POST = do_PUT = do_DELETE = _serve

    def do_OPTIONS(self) -> None:   # in AWS, API Gateway answers the preflight
        self._send(204, {"access-control-allow-methods": "GET,POST,PUT,DELETE",
                         "access-control-allow-headers": "content-type,x-claudios-key"}, b"")

    def _send(self, status: int, headers: dict[str, str], body: bytes) -> None:
        self.send_response(status)
        for name, value in {**headers, "access-control-allow-origin": "*"}.items():
            self.send_header(name, value)
        if status != 204:
            self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print(f"http://localhost:3001 (x-claudios-key: {KEY})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 3001), Handler).serve_forever()
