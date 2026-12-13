"""Settings, loaded from config.yaml. Every value has a safe default so a missing key never fires the pump."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml


@dataclass
class CameraConfig:
    index: int = 0              # /dev/video0, or the Pi camera through libcamera's V4L2 layer
    width: int = 1280
    height: int = 720
    flip: bool = False          # rotate 180 degrees if the camera is mounted upside down


@dataclass
class DetectorConfig:
    model: str = "yolov8n.pt"   # smallest YOLO model: fast enough on a Pi 5
    cat_confidence: float = 0.55
    person_confidence: float = 0.40   # low on purpose: when in doubt that it's a person, don't fire
    every_nth_frame: int = 1


@dataclass
class SafetyConfig:
    dry_run: bool = True              # start safe: log and save photos, never switch the pump on
    dwell_seconds: float = 0.8        # cat must stay on the carpet this long before a squirt
    cooldown_seconds: float = 20.0    # minimum gap between squirts
    max_shots_per_hour: int = 12
    squirt_seconds: float = 0.4       # pump on-time; keep it short
    hold_if_person: bool = True       # never fire while a person (or anything detected as one) is in view
    hold_if_dog: bool = True
    active_hours: list[int] | None = None   # e.g. [8, 23]: only arm between 08:00 and 23:00; None = always


@dataclass
class AimConfig:
    # Fitted by tools/calibrate.py: pan = a*x + b*y + c, tilt = d*x + e*y + f  (x, y = pixel)
    pan_coeffs: list[float] = field(default_factory=lambda: [0.0, 0.0, 90.0])
    tilt_coeffs: list[float] = field(default_factory=lambda: [0.0, 0.0, 90.0])
    body_point: float = 0.65    # aim this far down the cat's box (0 = top, 1 = bottom): body, not head
    pan_limits: list[float] = field(default_factory=lambda: [10.0, 170.0])
    tilt_limits: list[float] = field(default_factory=lambda: [20.0, 160.0])
    settle_seconds: float = 0.25   # let the servos arrive before the squirt


@dataclass
class HardwareConfig:
    servo_driver: str = "pca9685"   # "pca9685" (steady, recommended), "gpio" (direct pins), or "mock"
    pan_channel: int = 0            # PCA9685 channel, or BCM GPIO pin with servo_driver: gpio
    tilt_channel: int = 1
    pump_pin: int = 17              # BCM pin that drives the relay / MOSFET for the pump
    pump_active_high: bool = True


@dataclass
class Config:
    camera: CameraConfig = field(default_factory=CameraConfig)
    detector: DetectorConfig = field(default_factory=DetectorConfig)
    safety: SafetyConfig = field(default_factory=SafetyConfig)
    aim: AimConfig = field(default_factory=AimConfig)
    hardware: HardwareConfig = field(default_factory=HardwareConfig)
    # Carpet outline in camera pixels, drawn with tools/draw_zone.py
    carpet: list[list[float]] = field(default_factory=list)
    log_dir: str = "shots"

    @classmethod
    def load(cls, path: str | Path) -> "Config":
        raw = yaml.safe_load(Path(path).read_text()) or {}
        sections = {
            "camera": CameraConfig, "detector": DetectorConfig, "safety": SafetyConfig,
            "aim": AimConfig, "hardware": HardwareConfig,
        }
        kwargs = {}
        for name, klass in sections.items():
            values = raw.get(name) or {}
            unknown = set(values) - set(klass.__dataclass_fields__)
            if unknown:
                raise ValueError(f"unknown setting(s) in [{name}]: {', '.join(sorted(unknown))}")
            kwargs[name] = klass(**values)
        kwargs["carpet"] = raw.get("carpet") or []
        kwargs["log_dir"] = raw.get("log_dir", "shots")
        return cls(**kwargs)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(yaml.safe_dump(asdict(self), sort_keys=False))
