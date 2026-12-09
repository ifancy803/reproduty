from __future__ import annotations

import base64
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


ROOT = Path(os.environ.get("VM_AGENT_ROOT", r"F:\QEMU\VM"))
COMMAND_FILE = ROOT / "agent-commands.txt"
RESULT_FILE = ROOT / "agent-results.log"
STATUS_FILE = ROOT / "agent-status.json"
MAX_BODY_BYTES = 1_048_576


def take_next_command() -> str:
    if not COMMAND_FILE.exists():
        return ""
    lines = COMMAND_FILE.read_text(encoding="utf-8").splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines:
        return ""
    command = lines.pop(0).strip()
    COMMAND_FILE.write_text(
        "\n".join(lines) + ("\n" if lines else ""),
        encoding="utf-8",
    )
    return command


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/next":
            self._send(200, take_next_command().encode("utf-8"))
            return
        if parsed.path == "/result":
            encoded = parse_qs(parsed.query).get("data", [""])[0]
            try:
                decoded = base64.b64decode(encoded).decode("utf-8", errors="replace")
            except Exception as exc:
                decoded = f"INVALID_RESULT: {exc}"
            with RESULT_FILE.open("a", encoding="utf-8") as handle:
                handle.write(decoded + "\n--- EOF ---\n")
            STATUS_FILE.write_text(
                json.dumps({"last_result": decoded}, ensure_ascii=False),
                encoding="utf-8",
            )
            self._send(200, b"ok")
            return
        if parsed.path == "/health":
            self._send(200, b"ok")
            return
        self._send(404, b"not found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send(400, b"invalid content length")
            return
        if length < 0 or length > MAX_BODY_BYTES:
            self._send(413, b"request body too large")
            return
        body = self.rfile.read(length)

        if parsed.path == "/result":
            decoded = body.decode("utf-8", errors="replace")
            with RESULT_FILE.open("a", encoding="utf-8") as handle:
                handle.write(decoded + "\n--- EOF ---\n")
            STATUS_FILE.write_text(
                json.dumps({"last_result": decoded}, ensure_ascii=False),
                encoding="utf-8",
            )
            self._send(200, b"ok")
            return

        if parsed.path == "/enqueue":
            command = body.decode("utf-8", errors="replace").strip()
            if not command or "\n" in command or "\r" in command:
                self._send(400, b"one single-line command required")
                return
            with COMMAND_FILE.open("a", encoding="utf-8") as handle:
                handle.write(command + "\n")
            self._send(200, b"queued")
            return

        self._send(404, b"not found")


if __name__ == "__main__":
    COMMAND_FILE.touch(exist_ok=True)
    port = int(os.environ.get("VM_AGENT_PORT", "8899"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"vm-agent-server listening on 127.0.0.1:{port}", flush=True)
    server.serve_forever()
