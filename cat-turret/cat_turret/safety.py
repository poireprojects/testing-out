"""Decides whether to squirt. Every rule here exists so the turret stays a mild deterrent:
short squirts, a long gap between them, an hourly cap, and never while a person or dog is in view."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime

from .config import SafetyConfig


@dataclass
class Decision:
    fire: bool
    reason: str


class FireController:
    def __init__(self, cfg: SafetyConfig):
        self.cfg = cfg
        self._on_carpet_since: float | None = None
        self._last_shot: float | None = None
        self._shots: deque[float] = deque()

    def update(self, now: float, cat_on_carpet: bool, person_seen: bool = False, dog_seen: bool = False,
               wall_clock: datetime | None = None) -> Decision:
        """Call once per processed frame. `now` is a monotonic time in seconds."""
        if not cat_on_carpet:
            self._on_carpet_since = None
            return Decision(False, "no cat on carpet")
        if self._on_carpet_since is None:
            self._on_carpet_since = now

        if self.cfg.hold_if_person and person_seen:
            return Decision(False, "person in view")
        if self.cfg.hold_if_dog and dog_seen:
            return Decision(False, "dog in view")
        if self.cfg.active_hours:
            start, end = self.cfg.active_hours
            hour = (wall_clock or datetime.now()).hour
            armed = start <= hour < end if start <= end else (hour >= start or hour < end)
            if not armed:
                return Decision(False, "outside active hours")
        if now - self._on_carpet_since < self.cfg.dwell_seconds:
            return Decision(False, "waiting: cat only just stepped on")
        if self._last_shot is not None and now - self._last_shot < self.cfg.cooldown_seconds:
            return Decision(False, "cooling down")
        while self._shots and now - self._shots[0] >= 3600:
            self._shots.popleft()
        if len(self._shots) >= self.cfg.max_shots_per_hour:
            return Decision(False, "hourly limit reached")
        return Decision(True, "cat on carpet")

    def record_shot(self, now: float) -> None:
        self._last_shot = now
        self._shots.append(now)
        self._on_carpet_since = None   # a cat that stays put must dwell again before the next squirt
