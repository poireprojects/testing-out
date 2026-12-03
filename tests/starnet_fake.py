"""A stand-in for StarNet's local /v1 API, reproducing the behaviour StockPilot relies on (from StarNet's
sidecar/openai-compat.js + request-reservations.js at v0.15.4): bearer auth, 403 api_disabled without a key,
Idempotency-Key replay of the saved answer, 409 for an interrupted reservation, and a validated JSON answer.
It runs NO agent: every answer is scripted by the test. SIMULATED — not a StarNet round trip."""
from __future__ import annotations

import json
import threading
from typing import Callable, Optional

import httpx

KEY = "test-key-0123456789abcdef"


class FakeStarNet:
    def __init__(self, key: Optional[str] = KEY):
        self.key = key
        self.answers: dict[str, dict] = {}         # symbol -> answer object
        self.default = {"verdict": "UNKNOWN", "reason": "nothing recent found", "source_url": None,
                        "source_title": None, "source_published_at": None}
        self.runs = 0                              # how many agent runs were "started" (= what would be billed)
        self.saved: dict[str, dict] = {}           # idempotency key -> saved response
        self.interrupted: set[str] = set()
        self.timeout_once: set[str] = set()        # symbols whose first call "times out" after the run started
        self.before_answer: Optional[Callable[[str], None]] = None
        self.bodies: list[dict] = []
        self.lock = threading.Lock()

    def _symbol(self, body: dict) -> str:
        user = [m for m in body["messages"] if m["role"] == "user"][-1]["content"]
        return user.split("\n")[0].replace("Ticker:", "").strip()

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/health":
            return httpx.Response(200, json={"status": "ok", "platform": "starnet-agent", "version": "0.15.4"})
        if not path.startswith("/v1"):
            return httpx.Response(404)
        if not self.key:
            return httpx.Response(403, json={"error": {"message": "The StarNet /v1 API is disabled.", "code": "api_disabled",
                                                       "type": "invalid_request_error", "param": None}})
        if request.headers.get("authorization") != f"Bearer {self.key}":
            return httpx.Response(401, json={"error": {"message": "Invalid API key", "code": "invalid_api_key"}})
        if path == "/v1/capabilities":
            return httpx.Response(200, json={"object": "starnet.capabilities", "version": "0.15.4",
                                             "endpoints": {"chat_completions": "/v1/chat/completions"}})
        if path == "/v1/models":
            return httpx.Response(200, json={"object": "list", "data": [{"id": "starnet-agent"}]})
        if path != "/v1/chat/completions":
            return httpx.Response(404)
        body = json.loads(request.content)
        key = request.headers.get("idempotency-key", "")
        sym = self._symbol(body)
        with self.lock:
            self.bodies.append(body)
            if key in self.interrupted:
                return httpx.Response(409, json={"error": {"message": "reservation interrupted", "code": "request_interrupted"}})
            if key in self.saved:                      # replay: no new run, no new charge
                return httpx.Response(200, json=self.saved[key])
            self.runs += 1
            if sym in self.timeout_once:
                self.timeout_once.discard(sym)
                resp = self._response(sym)
                self.saved[key] = resp             # the run finishes in StarNet; the waiter timed out
                raise httpx.ReadTimeout("timed out", request=request)
        if self.before_answer:
            self.before_answer(sym)
        resp = self._response(sym)
        with self.lock:
            self.saved[key] = resp
        return httpx.Response(200, json=resp)

    def _response(self, sym: str) -> dict:
        ans = self.answers.get(sym, self.default)
        return {"id": f"chatcmpl-{self.runs}", "object": "chat.completion", "created": 0, "model": "starnet-agent",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": json.dumps(ans)},
                             "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1200, "completion_tokens": 150, "total_tokens": 1350},
                "starnet": {"status": "completed", "completed": True, "error": None}}

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)
