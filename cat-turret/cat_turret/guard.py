"""The main loop: camera -> detections -> on carpet? -> aim -> squirt -> save a photo of it."""
from __future__ import annotations

import argparse
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .aim import Aimer, target_point
from .config import Config
from .detector import Detection
from .hardware import Turret, make_turret
from .safety import Decision, FireController
from .zone import on_carpet

log = logging.getLogger("cat_turret")


@dataclass
class StepResult:
    decision: Decision
    target: Detection | None = None
    angles: tuple[float, float] | None = None
    fired: bool = False


class Guard:
    """Camera-free core, so it can be tested with made-up detections."""

    def __init__(self, cfg: Config, turret: Turret):
        self.cfg = cfg
        self.turret = turret
        self.safety = FireController(cfg.safety)
        self.aimer = Aimer(cfg.aim.pan_coeffs, cfg.aim.tilt_coeffs,
                           tuple(cfg.aim.pan_limits), tuple(cfg.aim.tilt_limits))

    def step(self, detections: list[Detection], now: float, wall_clock: datetime | None = None) -> StepResult:
        cats = [d for d in detections if d.label == "cat" and on_carpet(d.box, self.cfg.carpet)]
        person = any(d.label == "person" for d in detections)
        dog = any(d.label == "dog" for d in detections)
        target = max(cats, key=lambda d: d.confidence) if cats else None

        result = StepResult(self.safety.update(now, target is not None, person, dog, wall_clock), target)
        if target is None:
            return result

        # Track the cat while it's on the carpet, so the nozzle is already there when the dwell time is up.
        result.angles = self.aimer.angles(target_point(target.box, self.cfg.aim.body_point))
        self.turret.point(*result.angles)

        if result.decision.fire:
            if self.cfg.safety.dry_run:
                log.info("DRY RUN: would squirt at pan=%.1f tilt=%.1f", *result.angles)
            else:
                time.sleep(self.cfg.aim.settle_seconds)
                self.turret.squirt(self.cfg.safety.squirt_seconds)
                log.info("squirt at pan=%.1f tilt=%.1f", *result.angles)
            self.safety.record_shot(now)
            result.fired = True
        return result


def _draw(frame, cfg: Config, detections: list[Detection], result: StepResult):
    import cv2
    import numpy as np

    out = frame.copy()
    if cfg.carpet:
        cv2.polylines(out, [np.array(cfg.carpet, dtype=np.int32)], True, (0, 200, 255), 2)
    for d in detections:
        color = (0, 0, 255) if d is result.target else (0, 255, 0) if d.label == "cat" else (255, 128, 0)
        x1, y1, x2, y2 = map(int, d.box)
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
        cv2.putText(out, f"{d.label} {d.confidence:.2f}", (x1, max(15, y1 - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)
    if result.target is not None:
        tx, ty = map(int, target_point(result.target.box, cfg.aim.body_point))
        cv2.drawMarker(out, (tx, ty), (0, 0, 255), cv2.MARKER_CROSS, 24, 2)
    cv2.putText(out, result.decision.reason, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    return out


def open_camera(cfg: Config):
    import cv2

    cap = cv2.VideoCapture(cfg.camera.index)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg.camera.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg.camera.height)
    if not cap.isOpened():
        raise SystemExit(f"could not open camera {cfg.camera.index}")
    return cap


def read_frame(cap, cfg: Config):
    import cv2

    ok, frame = cap.read()
    if not ok:
        return None
    return cv2.rotate(frame, cv2.ROTATE_180) if cfg.camera.flip else frame


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Guard the carpet.")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--show", action="store_true", help="show a live preview window")
    ap.add_argument("--live", action="store_true", help="actually squirt (overrides dry_run in the config)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    import cv2

    from .detector import Detector

    cfg = Config.load(args.config)
    if args.live:
        cfg.safety.dry_run = False
    if len(cfg.carpet) < 3:
        raise SystemExit("no carpet outline yet: run  python -m tools.draw_zone  first")
    if cfg.aim.pan_coeffs[:2] == [0.0, 0.0]:
        log.warning("turret is not calibrated yet (tools/calibrate.py): it will not aim at anything")

    log_dir = Path(cfg.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    detector = Detector(cfg.detector)
    turret = make_turret(cfg.hardware)
    guard = Guard(cfg, turret)
    cap = open_camera(cfg)
    log.info("guarding the carpet (%s)", "DRY RUN" if cfg.safety.dry_run else "LIVE")

    frame_no = 0
    detections: list[Detection] = []
    try:
        while True:
            frame = read_frame(cap, cfg)
            if frame is None:
                log.warning("camera read failed; retrying")
                time.sleep(0.5)
                continue
            frame_no += 1
            if frame_no % max(1, cfg.detector.every_nth_frame) == 0:
                detections = detector(frame)
            result = guard.step(detections, time.monotonic())
            if result.fired or args.show:
                annotated = _draw(frame, cfg, detections, result)
                if result.fired:
                    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                    cv2.imwrite(str(log_dir / f"{stamp}{'-dry' if cfg.safety.dry_run else ''}.jpg"), annotated)
                if args.show:
                    cv2.imshow("carpet guard", annotated)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
    except KeyboardInterrupt:
        pass
    finally:
        turret.close()
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
