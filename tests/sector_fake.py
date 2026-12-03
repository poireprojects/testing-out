"""A stand-in for StarNet's /v1 API for the sector desk tests: one scripted agent per X-StarNet-Session-Id.

Reproduces what the desk relies on (StarNet v0.15.5 sidecar/openai-compat.js + request-reservations.js): bearer auth,
a session header selecting a stable per-session agent, Idempotency-Key replay of the saved answer (a resend while
the first run is still going waits for it instead of starting a second run), 409 for an interrupted reservation.
It runs NO agent: answers are scripted by the test. SIMULATED — not a StarNet round trip."""
from __future__ import annotations

import json
import threading
from typing import Callable, Optional, Union

import httpx

KEY = "test-key-0123456789abcdef"
Answer = Union[dict, Callable[[dict], dict]]


class SectorStarNet:
    def __init__(self, key: str = KEY):
        self.key = key
        self.answers: dict[str, Answer] = {}          # session id -> answer object (or fn(body) -> answer)
        self.gates: dict[str, threading.Event] = {}   # session id -> released before answering
        self.barrier: Optional[threading.Barrier] = None
        self.barrier_sessions: set[str] = set()
        self.offline = False
        self.interrupted: set[str] = set()            # session ids whose reservation is reported interrupted
        self.runs = 0                                 # agent runs started (= what would be billed)
        self.runs_by_session: dict[str, int] = {}
        self.saved: dict[str, dict] = {}
        self.inflight: dict[str, threading.Event] = {}
        self.active = 0
        self.max_active = 0
        self.requests: list[tuple[str, str, dict]] = []   # (session id, idempotency key, body)
        self.lock = threading.Lock()

    def handler(self, request: httpx.Request) -> httpx.Response:
        if self.offline:
            raise httpx.ConnectError("connection refused", request=request)
        path = request.url.path
        if path == "/health":
            return httpx.Response(200, json={"status": "ok", "platform": "starnet-agent", "version": "0.15.5"})
        if request.headers.get("authorization") != f"Bearer {self.key}":
            return httpx.Response(401, json={"error": {"message": "Invalid API key", "code": "invalid_api_key"}})
        if path != "/v1/chat/completions":
            return httpx.Response(404)
        body = json.loads(request.content)
        sid = request.headers.get("x-starnet-session-id", "")
        key = request.headers.get("idempotency-key", "")
        with self.lock:
            self.requests.append((sid, key, body))
            if sid in self.interrupted:
                return httpx.Response(409, json={"error": {"message": "interrupted", "code": "request_interrupted"}})
            if key in self.saved:
                return httpx.Response(200, json=self.saved[key])
            waiting = self.inflight.get(key)
            if waiting is None:
                self.inflight[key] = threading.Event()
                self.runs += 1
                self.runs_by_session[sid] = self.runs_by_session.get(sid, 0) + 1
                self.active += 1
                self.max_active = max(self.max_active, self.active)
        if waiting is not None:                       # same key while the first run is going: wait for its answer
            waiting.wait(30)
            return httpx.Response(200, json=self.saved[key])
        try:
            if self.barrier is not None and sid in self.barrier_sessions:
                self.barrier.wait(10)                 # raises BrokenBarrierError unless all arrive together
            gate = self.gates.get(sid)
            if gate is not None:
                gate.wait(30)
            ans = self.answers.get(sid, {})
            if callable(ans):
                ans = ans(body)
            resp = {"id": f"chatcmpl-{self.runs}", "object": "chat.completion", "created": 0, "model": body.get("model"),
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": json.dumps(ans)},
                                 "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 2000, "completion_tokens": 300, "total_tokens": 2300},
                    "starnet": {"status": "completed", "completed": True, "error": None}}
            with self.lock:
                self.saved[key] = resp
            return httpx.Response(200, json=resp)
        finally:
            with self.lock:
                self.active -= 1
                ev = self.inflight.pop(key, None)
            if ev is not None:
                ev.set()

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)

    def user_text(self, session_id: str) -> str:
        for sid, _k, body in self.requests:
            if sid == session_id:
                return [m for m in body["messages"] if m["role"] == "user"][-1]["content"]
        return ""
