"""AI bridge: lets AegisOps use the AI subscriptions signed in on this computer (Claude Code, Codex).

Why it exists:
    A subscription has no API key. Its sign-in belongs to the vendor's own command line tool on this computer,
    which the AegisOps containers cannot (and must not) read. This small local server runs that tool on request.
Safety:
    - Listens on 127.0.0.1 only and needs the token in data/ai-bridge/token (created on first start, mode 600).
    - The model only answers: its tools, plugins and settings are switched off, it starts in an empty folder, and
      the prompt (which holds log text, so it is untrusted) goes through stdin, never through a shell.
    - API keys are removed from the tool's environment, so a call can never be billed to a key by accident.
    - Sign-in is done by the vendor's own page; this program never sees a password or a sign-in token.
Run: make bridge
"""

import contextlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

PORT = int(os.environ.get("AEGISOPS_BRIDGE_PORT", "8120"))
TOKEN_FILE = Path(__file__).resolve().parents[1] / "data" / "ai-bridge" / "token"
MODEL = re.compile(r"^[a-z0-9][a-z0-9.\-]{0,60}$")
MAX_BODY = 1_000_000
TIMEOUT_S = 240
SLOTS = threading.Semaphore(2)  # at most two model processes at once
EXTRA_PATH = ["/opt/homebrew/bin", "/usr/local/bin", str(Path.home() / ".local/bin"), "/usr/bin", "/bin"]
# every Codex feature that could act instead of answer
CODEX_OFF = ["shell_tool", "unified_exec", "apps", "plugins", "browser_use", "browser_use_external", "in_app_browser"]
LOGIN = {"claude": ["claude", "auth", "login"], "codex": ["codex", "login"]}


class BridgeError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def environment() -> dict[str, str]:
    """Only what the tools need to find their own sign-in. No API keys, no AegisOps secrets."""
    keep = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "LANG", "TMPDIR") if k in os.environ}
    return {**keep, "PATH": os.pathsep.join(EXTRA_PATH)}


def find(engine: str) -> str | None:
    return shutil.which(engine, path=os.pathsep.join(EXTRA_PATH))


def run(
    cmd: list[str], stdin: str = "", cwd: str | None = None, timeout: float = 20
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603  fixed programs, no shell
        cmd, input=stdin, capture_output=True, text=True, timeout=timeout, cwd=cwd, env=environment(), check=False
    )


_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def status(engine: str, fresh: bool = False) -> dict[str, Any]:
    at, known = _cache.get(engine, (0.0, {}))
    if known and not fresh and time.monotonic() - at < 15:
        return known
    path = find(engine)
    out: dict[str, Any] = {"installed": path is not None, "signed_in": False, "plan": None}
    if path:
        with contextlib.suppress(subprocess.TimeoutExpired, ValueError):
            if engine == "claude":
                info = json.loads(run([path, "auth", "status"]).stdout or "{}")
                out["signed_in"] = bool(info.get("loggedIn"))
                out["plan"] = info.get("subscriptionType")  # the account's e-mail is not passed on
            else:
                out["signed_in"] = run([path, "login", "status"]).returncode == 0
    _cache[engine] = (time.monotonic(), out)
    return out


def connect(engine: str) -> None:
    """Opens the vendor's own sign-in page in the browser of this computer."""
    path = find(engine)
    if not path:
        raise BridgeError(404, f"{engine} is not installed on this computer")
    subprocess.Popen(  # noqa: S603
        [path, *LOGIN[engine][1:]], env=environment(), stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
    )  # fmt: skip
    _cache.pop(engine, None)


def strict(schema: Any) -> Any:
    """OpenAI's strict form of a JSON schema: closed objects with every property required, no defaults."""
    if isinstance(schema, list):
        return [strict(x) for x in schema]
    if not isinstance(schema, dict):
        return schema
    out = {k: strict(v) for k, v in schema.items() if k != "default"}
    if isinstance(schema.get("properties"), dict):
        out["properties"] = {k: strict(v) for k, v in schema["properties"].items()}
        out["required"], out["additionalProperties"] = list(schema["properties"]), False
    return out


def claude_command(path: str, model: str, system: str, schema: dict[str, Any]) -> list[str]:
    return [path, "-p", "--model", model, "--tools", "", "--strict-mcp-config", "--setting-sources", "",
            "--disable-slash-commands", "--no-session-persistence", "--output-format", "json",
            "--system-prompt", system, "--json-schema", json.dumps(schema)]  # fmt: skip


def codex_command(path: str, model: str, folder: str) -> list[str]:
    off = [x for f in CODEX_OFF for x in ("--disable", f)]
    chosen = [] if model == "default" else ["--model", model]
    return [path, "exec", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check", "--sandbox", "read-only", *off,
            *chosen, "--output-schema", f"{folder}/schema.json", "--output-last-message", f"{folder}/answer.json", "-"]  # fmt: skip


def complete(body: dict[str, Any]) -> dict[str, Any]:
    engine, model = str(body.get("engine")), str(body.get("model"))
    system, prompt, schema = body.get("system"), body.get("prompt"), body.get("schema")
    if engine not in LOGIN or not MODEL.match(model):
        raise BridgeError(400, "Unknown engine or model")
    if not isinstance(system, str) or not isinstance(prompt, str) or not isinstance(schema, dict):
        raise BridgeError(400, "system, prompt and schema are required")
    path = find(engine)
    if not path:
        raise BridgeError(503, f"{engine} is not installed on this computer")
    if not status(engine)["signed_in"]:
        raise BridgeError(503, f"{engine} is not signed in")
    with SLOTS, tempfile.TemporaryDirectory(prefix="aegisops-ai-") as folder:
        try:
            if engine == "claude":
                done = run(claude_command(path, model, system, schema), prompt, folder, TIMEOUT_S)
                return claude_answer(done)
            Path(folder, "schema.json").write_text(json.dumps(strict(schema)))
            done = run(codex_command(path, model, folder), f"{system}\n\n{prompt}", folder, TIMEOUT_S)
            answer = Path(folder, "answer.json")
            if done.returncode or not answer.exists():
                raise BridgeError(502, f"Codex failed: {(done.stderr or done.stdout)[-300:].strip()}")
            return {"output": json.loads(answer.read_text()), "tokens_in": 0, "tokens_out": 0}
        except subprocess.TimeoutExpired:
            raise BridgeError(502, f"{engine} did not answer within {TIMEOUT_S} seconds") from None
        except json.JSONDecodeError:
            raise BridgeError(502, f"{engine} did not return JSON") from None


def claude_answer(done: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    data = json.loads(done.stdout)
    if data.get("is_error") or "structured_output" not in data:
        raise BridgeError(502, f"Claude failed: {str(data.get('result'))[:300]}")
    u = data.get("usage", {})
    cached = int(u.get("cache_creation_input_tokens", 0)) + int(u.get("cache_read_input_tokens", 0))
    return {"output": data["structured_output"], "tokens_in": int(u.get("input_tokens", 0)) + cached,
            "tokens_out": int(u.get("output_tokens", 0))}  # fmt: skip


def token() -> str:
    if not TOKEN_FILE.exists():
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(secrets.token_hex(32))
    return TOKEN_FILE.read_text().strip()


class Handler(BaseHTTPRequestHandler):
    secret = ""

    def _reply(self, code: int, body: dict[str, Any]) -> None:
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _handle(self, method: str) -> None:
        if not hmac.compare_digest(self.headers.get("authorization", "").encode(), f"Bearer {self.secret}".encode()):
            self._reply(401, {"error": "token required"})
            return
        try:
            if method == "GET" and self.path == "/status":
                self._reply(200, {e: status(e) for e in LOGIN})
                return
            size = int(self.headers.get("content-length", 0))
            if not 0 < size <= MAX_BODY:
                raise BridgeError(413, "Request too large or empty")
            body = json.loads(self.rfile.read(size))
            if method == "POST" and self.path == "/complete":
                self._reply(200, complete(body))
            elif method == "POST" and self.path == "/connect" and body.get("engine") in LOGIN:
                connect(body["engine"])
                self._reply(202, {"started": True})
            else:
                self._reply(404, {"error": "not found"})
        except BridgeError as exc:
            self._reply(exc.status, {"error": str(exc)})
        except (ValueError, AttributeError):
            self._reply(400, {"error": "invalid request"})

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")

    def log_message(self, format: str, *args: Any) -> None:
        print(f"{time.strftime('%H:%M:%S')} {format % args}", flush=True)  # method, path and status only


def main() -> None:
    Handler.secret = token()
    print(f"AI bridge on http://127.0.0.1:{PORT} (Ctrl+C to stop)", flush=True)
    with contextlib.suppress(KeyboardInterrupt):
        ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
