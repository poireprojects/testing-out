"""Finds cats (and people and dogs, so we know when *not* to fire) with a pretrained YOLO model."""
from __future__ import annotations

from dataclasses import dataclass

from .config import DetectorConfig
from .zone import Box

WATCHED = {"cat", "person", "dog"}


@dataclass
class Detection:
    label: str
    confidence: float
    box: Box


class Detector:
    def __init__(self, cfg: DetectorConfig):
        from ultralytics import YOLO   # downloads the small model on first run

        self.cfg = cfg
        self.model = YOLO(cfg.model)

    def __call__(self, frame) -> list[Detection]:
        result = self.model(frame, verbose=False, conf=min(self.cfg.cat_confidence, self.cfg.person_confidence))[0]
        names = result.names
        out = []
        for box, cls, conf in zip(result.boxes.xyxy.tolist(), result.boxes.cls.tolist(), result.boxes.conf.tolist()):
            label = names[int(cls)]
            if label not in WATCHED:
                continue
            need = self.cfg.cat_confidence if label == "cat" else self.cfg.person_confidence
            if conf >= need:
                out.append(Detection(label, float(conf), tuple(box)))
        return out
