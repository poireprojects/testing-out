"""HTTP client for StarNet's local `/v1` API.

What StarNet actually supports (verified against the StarNet source at the public v0.15.4 and v0.15.5 tags,
`sidecar/openai-compat.js`, `sidecar/request-reservations.js`, `bin/starnet.js`, `src-tauri/src/main.rs`):

* The sidecar listens on 127.0.0.1 only. `npm start` uses port 8787; the DESKTOP app picks a free port on every
  launch, so the port has to be discovered (the same way StarNet's own `starnet` CLI does it: the workspace owner
  file names the sidecar's pid, the OS says which loopback port that pid listens on, and the app's startup.log is
  the fallback).
* `/v1/*` is OFF unless StarNet was started with the environment variable STARNET_API_KEY set to a secret of at
  least 16 characters. Requests carry it as `Authorization: Bearer <key>`. Without it every /v1 call answers 403
  `api_disabled`; a wrong key answers 401.
* `POST /v1/chat/completions` (stream:false) runs one real agent task (autonomous surface: the agent gets the
  keyless web_search / web_fetch tools without a consent prompt) and returns an OpenAI chat.completion plus a
  `starnet` status object and real token `usage`. No dollar cost is returned.
* `Idempotency-Key` reserves the work durably before dispatch. The same key + same body replays the saved answer,
  also after a StarNet restart; a reservation interrupted before its result answers 409 instead of running the
  task again. This is what keeps retries and restarts from paying twice.
* `response_format: {type: json_schema, json_schema: {schema}}` makes StarNet validate the final answer as JSON
  (one tool-less repair pass at most).
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlparse

import httpx

log = logging.getLogger(__name__)

DESKTOP_IDENTIFIER = "ai.skynet.harness"   # StarNet's Tauri app id (its data folder name)
DEFAULT_PORT = 8787                         # `npm start` (running StarNet from source)
MIN_KEY_LEN = 16                            # StarNet refuses /v1 with a shorter key


class StarNetError(Exception):
    """kind: offline | disabled | bad_key | config | conflict | interrupted | timeout | rejected | server |
    bad_response. `reached` says whether StarNet may have started (and billed) work for this request."""

    def __init__(self, kind: str, message: str, *, reached: bool = False, status: int = 0):
        super().__init__(message)
        self.kind = kind
        self.reached = reached
        self.status = status


@dataclass
class Endpoint:
    base_url: str
    source: str          # "setting" | "desktop app (port from the OS)" | "desktop app (startup.log)" | "default port"
    version: str = ""


@dataclass
class Completion:
    content: str
    status: str                      # StarNet's own word: completed | failed | limited | refused | ...
    prompt_tokens: int
    completion_tokens: int
    run_id: str
    raw: dict = field(default_factory=dict)
    error: str = ""


# ------------------------------------------------------------------------------------------------ discovery
def desktop_app_dir(env: Optional[dict] = None, platform: Optional[str] = None) -> Path:
    env = env if env is not None else os.environ
    platform = platform or sys.platform
    home = Path.home()
    if platform == "win32":
        return Path(env.get("APPDATA") or home / "AppData" / "Roaming") / DESKTOP_IDENTIFIER
    if platform == "darwin":
        return home / "Library" / "Application Support" / DESKTOP_IDENTIFIER
    return Path(env.get("XDG_DATA_HOME") or home / ".local" / "share") / DESKTOP_IDENTIFIER


_WIN_LISTEN = re.compile(r"^\s*TCP\s+(127\.0\.0\.1|\[::1\]|0\.0\.0\.0):(\d+)\s+\S+\s+LISTENING\s+(\d+)\s*$", re.I)
_UNIX_ADDR = re.compile(r"(?:127\.0\.0\.1|localhost|\[::1\]|\*):(\d+)$")
_STARTUP = re.compile(r"spawn_sidecar\s+pid=(\d+)\s+port=(\d+)\s+listening=(true|false)")


def parse_listening_port(text: str, pid: int, platform: str) -> int:
    """Port parsing as in StarNet's bin/lib/cli-core.js parseListeningPort (netstat -ano / lsof)."""
    want = str(pid)
    for line in (text or "").splitlines():
        if platform == "win32":
            m = _WIN_LISTEN.match(line)
            if m and m.group(3) == want:
                return int(m.group(2))
        else:
            cols = line.split()
            if len(cols) < 9 or cols[1] != want or "LISTEN" not in line:
                continue
            m = _UNIX_ADDR.search(cols[8])
            if m:
                return int(m.group(1))
    return 0


def parse_startup_log(text: str) -> Optional[tuple[int, int]]:
    """The desktop shell writes `spawn_sidecar pid=<pid> port=<port> listening=true` at every start; last wins."""
    out = None
    for line in (text or "").splitlines():
        m = _STARTUP.search(line)
        if m:
            out = (int(m.group(1)), int(m.group(2)))
    return out


def _os_listening_port(pid: int) -> int:
    try:
        if sys.platform == "win32":
            out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=8,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
            return parse_listening_port(out, pid, "win32")
        out = subprocess.run(["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-a", "-p", str(pid)],
                             capture_output=True, text=True, timeout=8).stdout
        return parse_listening_port(out, pid, sys.platform)
    except Exception:
        return 0


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        try:
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True,
                                 timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
            return str(pid) in out
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def desktop_candidates(app_dir: Path, *, pid_alive: Callable[[int], bool] = _pid_alive,
                       listening_port: Callable[[int], int] = _os_listening_port) -> list[tuple[int, str]]:
    """Ports the StarNet desktop app's sidecar may be on, best first (read-only; nothing is written)."""
    out: list[tuple[int, str]] = []
    pid = 0
    try:
        claim = json.loads((app_dir / "workspaces" / ".starnet-workspace-owner.json").read_text(encoding="utf-8"))
        pid = int(claim.get("pid") or 0)
    except Exception:
        pid = 0
    if pid and pid_alive(pid):
        port = listening_port(pid)
        if port:
            out.append((port, "desktop app (port from the OS)"))
    try:
        text = (app_dir / "startup.log").read_text(encoding="utf-8", errors="replace")[-256 * 1024:]
        rec = parse_startup_log(text)
        if rec and rec[1] and all(p != rec[1] for p, _ in out) and (not pid or rec[0] == pid):
            out.append((rec[1], "desktop app (startup.log)"))
    except OSError:
        pass
    return out


# ------------------------------------------------------------------------------------------------ client
class StarNetClient:
    def __init__(self, address: str, api_key: str, *, timeout_s: float = 600.0,
                 transport: Optional[httpx.BaseTransport] = None, app_dir: Optional[Path] = None,
                 desktop_lookup: Optional[Callable[[Path], list[tuple[int, str]]]] = None):
        self.address = (address or "auto").strip()
        self.api_key = (api_key or "").strip()
        self.timeout_s = timeout_s
        self._transport = transport
        self._app_dir = app_dir
        self._desktop_lookup = desktop_lookup or desktop_candidates
        self._endpoint: Optional[Endpoint] = None

    def _http(self, timeout: float) -> httpx.Client:
        # trust_env=False: never route loopback traffic through a system proxy
        return httpx.Client(timeout=httpx.Timeout(timeout, connect=3.0), transport=self._transport, trust_env=False)

    # -------------------------------------------------------------- discovery
    def _health(self, base: str) -> Optional[str]:
        try:
            with self._http(4.0) as c:
                r = c.get(base + "/health")
            if r.status_code == 200 and (r.json() or {}).get("platform") == "starnet-agent":
                return str((r.json() or {}).get("version") or "")
        except Exception:
            return None
        return None

    def discover(self, refresh: bool = False) -> Endpoint:
        if self._endpoint is not None and not refresh:
            return self._endpoint
        tried: list[str] = []
        if self.address and self.address.lower() != "auto":
            base = self.address.rstrip("/")
            if not base.startswith("http"):
                base = "http://" + base
            host = urlparse(base).hostname or ""
            if host not in ("127.0.0.1", "localhost", "::1"):
                raise StarNetError("config", "StarNet's API only answers on this computer (127.0.0.1)")
            v = self._health(base)
            if v is None:
                raise StarNetError("offline", f"nothing answered as StarNet at {base}")
            self._endpoint = Endpoint(base, "setting", v)
            return self._endpoint
        app_dir = self._app_dir or desktop_app_dir()
        cands = list(self._desktop_lookup(app_dir)) + [(DEFAULT_PORT, "default port")]
        for port, source in cands:
            base = f"http://127.0.0.1:{port}"
            tried.append(f"{port} ({source})")
            v = self._health(base)
            if v is not None:
                self._endpoint = Endpoint(base, source, v)
                return self._endpoint
        raise StarNetError("offline", "StarNet isn't running (or isn't reachable): tried " + ", ".join(tried))

    # -------------------------------------------------------------- calls
    def _headers(self, extra: Optional[dict] = None) -> dict:
        h = {"Authorization": f"Bearer {self.api_key}", "Accept": "application/json"}
        if extra:
            h.update(extra)
        return h

    @staticmethod
    def _error_of(r: httpx.Response) -> StarNetError:
        try:
            err = (r.json() or {}).get("error") or {}
        except Exception:
            err = {}
        code = str(err.get("code") or "")
        msg = str(err.get("message") or r.text[:300] or f"HTTP {r.status_code}")
        if r.status_code == 403 and code == "api_disabled":
            return StarNetError("disabled", "StarNet's /v1 API is off: start StarNet with STARNET_API_KEY set "
                                            "(at least 16 characters)", status=403)
        if r.status_code == 403:
            return StarNetError("rejected", "StarNet refused the request: " + msg, status=403)
        if r.status_code == 401:
            return StarNetError("bad_key", "StarNet rejected the API key: the key saved in StockPilot must equal "
                                           "STARNET_API_KEY", status=401)
        if r.status_code == 409:
            kind = "interrupted" if code == "request_interrupted" else "conflict"
            return StarNetError(kind, msg, reached=True, status=409)
        if r.status_code == 503 and code in ("model_not_configured", "provider_not_configured"):
            return StarNetError("config", "StarNet has no usable model for this agent: " + msg, status=503)
        if r.status_code == 429:
            return StarNetError("rejected", "StarNet is busy (too many concurrent runs)", status=429)
        if r.status_code == 400:
            return StarNetError("rejected", "StarNet rejected the request: " + msg, status=400)
        return StarNetError("server", f"StarNet error {r.status_code}: {msg}", reached=r.status_code >= 500,
                            status=r.status_code)

    def check(self) -> dict:
        """Free: health + authenticated /v1/capabilities. No model call."""
        ep = self.discover(refresh=True)
        if len(self.api_key) < MIN_KEY_LEN:
            raise StarNetError("bad_key", "save StarNet's API key in StockPilot first (at least 16 characters)")
        try:
            with self._http(8.0) as c:
                r = c.get(ep.base_url + "/v1/capabilities", headers=self._headers())
        except httpx.HTTPError as exc:
            raise StarNetError("offline", f"StarNet stopped answering: {exc}") from exc
        if r.status_code != 200:
            raise self._error_of(r)
        caps = r.json() or {}
        if "chat_completions" not in (caps.get("endpoints") or {}):
            raise StarNetError("bad_response", "this StarNet version has no /v1/chat/completions")
        try:
            with self._http(8.0) as c:
                m = c.get(ep.base_url + "/v1/models", headers=self._headers())
            models = [d.get("id") for d in (m.json() or {}).get("data", [])] if m.status_code == 200 else []
        except Exception:
            models = []
        return {"baseUrl": ep.base_url, "source": ep.source, "version": caps.get("version") or ep.version,
                "agents": models}

    def complete(self, body: dict, idempotency_key: str, session_id: Optional[str] = None) -> Completion:
        """One research task. Safe to repeat with the same key and the same body: StarNet replays the saved answer
        instead of running (and billing) the task again.

        `session_id` (X-StarNet-Session-Id) makes StarNet run the task on one STABLE agent per session id
        ("api-<session id>"), which keeps its own transcript and memory between days. Different session ids are
        different agents and run concurrently."""
        if len(self.api_key) < MIN_KEY_LEN:
            raise StarNetError("bad_key", "no StarNet API key saved in StockPilot")
        ep = self.discover()
        payload = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
        try:
            extra = {"Content-Type": "application/json", "Idempotency-Key": idempotency_key}
            if session_id:
                extra["X-StarNet-Session-Id"] = session_id
            with self._http(self.timeout_s) as c:
                r = c.post(ep.base_url + "/v1/chat/completions", content=payload, headers=self._headers(extra))
        except httpx.ConnectError as exc:
            self._endpoint = None   # the app may have restarted on a new port
            raise StarNetError("offline", f"couldn't reach StarNet: {exc}") from exc
        except httpx.TimeoutException as exc:
            raise StarNetError("timeout", f"no answer within {self.timeout_s:.0f}s (StarNet keeps working on it)",
                               reached=True) from exc
        except httpx.HTTPError as exc:
            self._endpoint = None
            raise StarNetError("offline", f"connection to StarNet failed: {exc}", reached=True) from exc
        if r.status_code != 200:
            raise self._error_of(r)
        try:
            data = r.json()
            content = data["choices"][0]["message"]["content"] or ""
        except Exception as exc:
            raise StarNetError("bad_response", f"unexpected answer from StarNet: {r.text[:200]}", reached=True) from exc
        sn = data.get("starnet") or {}
        usage = data.get("usage") or {}
        return Completion(content=content, status=str(sn.get("status") or "completed"),
                          prompt_tokens=int(usage.get("prompt_tokens") or 0),
                          completion_tokens=int(usage.get("completion_tokens") or 0),
                          run_id=str(data.get("id") or ""), raw=data, error=str(sn.get("error") or ""))


def now_ms() -> float:
    return time.monotonic() * 1000
