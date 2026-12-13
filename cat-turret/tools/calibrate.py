"""Teach the turret where it's pointing.

    python -m tools.calibrate [--config config.yaml]

Lay a few paper towels across the carpet (wet spots show up well on them). For each one:
  1. steer the nozzle with  a/d (pan)  w/s (tilt)  — capitals move 5 degrees instead of 1;
  2. press SPACE for a tiny test squirt;
  3. click on the wet spot in the image. That records one point.
Record 5 or more points spread over the whole carpet (corners plus middle), then press f to fit and save.
Other keys: u = undo last point, q = quit without saving.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2

from cat_turret.aim import Aimer
from cat_turret.config import Config
from cat_turret.guard import open_camera, read_frame
from cat_turret.hardware import make_turret

TEST_SQUIRT = 0.12   # seconds


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml")
    args = ap.parse_args()
    cfg = Config.load(args.config) if Path(args.config).exists() else Config()

    turret = make_turret(cfg.hardware)
    pan, tilt = 90.0, 90.0
    turret.point(pan, tilt)
    pixels: list[tuple[float, float]] = []
    pans: list[float] = []
    tilts: list[float] = []

    def on_click(event, x, y, *_):
        if event == cv2.EVENT_LBUTTONDOWN:
            pixels.append((float(x), float(y)))
            pans.append(turret.pan)
            tilts.append(turret.tilt)
            print(f"point {len(pixels)}: pixel=({x}, {y}) pan={turret.pan:.0f} tilt={turret.tilt:.0f}")

    cap = open_camera(cfg)
    cv2.namedWindow("calibrate")
    cv2.setMouseCallback("calibrate", on_click)
    steps = {ord("a"): (-1, 0), ord("d"): (1, 0), ord("w"): (0, -1), ord("s"): (0, 1),
             ord("A"): (-5, 0), ord("D"): (5, 0), ord("W"): (0, -5), ord("S"): (0, 5)}
    lo_p, hi_p = cfg.aim.pan_limits
    lo_t, hi_t = cfg.aim.tilt_limits
    try:
        while True:
            frame = read_frame(cap, cfg)
            if frame is None:
                continue
            for i, (x, y) in enumerate(pixels, 1):
                cv2.circle(frame, (int(x), int(y)), 6, (0, 0, 255), 2)
                cv2.putText(frame, str(i), (int(x) + 8, int(y) - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)
            cv2.putText(frame, f"pan {pan:.0f}  tilt {tilt:.0f}  points {len(pixels)}  "
                        "| wasd steer | space squirt | click spot | f fit | u undo | q quit",
                        (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2)
            cv2.imshow("calibrate", frame)
            key = cv2.waitKey(30) & 0xFF
            if key in steps:
                dp, dt = steps[key]
                pan = min(max(pan + dp, lo_p), hi_p)
                tilt = min(max(tilt + dt, lo_t), hi_t)
                turret.point(pan, tilt)
            elif key == ord(" "):
                turret.squirt(TEST_SQUIRT)
            elif key == ord("u") and pixels:
                pixels.pop(); pans.pop(); tilts.pop()
            elif key == ord("f"):
                try:
                    aimer = Aimer.from_points(pixels, pans, tilts)
                except ValueError as exc:
                    print(exc)
                    continue
                err = aimer.error(pixels, pans, tilts)
                cfg.aim.pan_coeffs, cfg.aim.tilt_coeffs = aimer.pan_coeffs, aimer.tilt_coeffs
                cfg.save(args.config)
                print(f"saved calibration from {len(pixels)} points; worst error {err:.1f} degrees")
                if err > 4:
                    print("that's a bit high: check for a mis-click (u to undo) or add more points")
                break
            elif key == ord("q"):
                break
    finally:
        turret.close()
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
