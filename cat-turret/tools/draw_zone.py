"""Draw the carpet outline on the camera image.

    python -m tools.draw_zone [--config config.yaml]

Click the carpet's corners in order. Keys: u = undo last point, c = clear, s = save and quit, q = quit without saving.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np

from cat_turret.config import Config
from cat_turret.guard import open_camera, read_frame


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml")
    args = ap.parse_args()
    cfg = Config.load(args.config) if Path(args.config).exists() else Config()
    points: list[list[float]] = [list(p) for p in cfg.carpet]

    def on_click(event, x, y, *_):
        if event == cv2.EVENT_LBUTTONDOWN:
            points.append([float(x), float(y)])

    cap = open_camera(cfg)
    cv2.namedWindow("draw carpet")
    cv2.setMouseCallback("draw carpet", on_click)
    try:
        while True:
            frame = read_frame(cap, cfg)
            if frame is None:
                continue
            if points:
                pts = np.array(points, dtype=np.int32)
                cv2.polylines(frame, [pts], len(points) >= 3, (0, 200, 255), 2)
                for p in pts:
                    cv2.circle(frame, tuple(int(v) for v in p), 5, (0, 200, 255), -1)
            cv2.putText(frame, "click corners | u undo | c clear | s save | q quit", (10, 24),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
            cv2.imshow("draw carpet", frame)
            key = cv2.waitKey(30) & 0xFF
            if key == ord("u") and points:
                points.pop()
            elif key == ord("c"):
                points.clear()
            elif key == ord("s"):
                if len(points) < 3:
                    print("need at least 3 corners")
                    continue
                cfg.carpet = points
                cfg.save(args.config)
                print(f"saved {len(points)} corners to {args.config}")
                break
            elif key == ord("q"):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
