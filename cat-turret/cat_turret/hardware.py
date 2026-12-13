"""Servos and pump. Hardware libraries are imported only when used, so everything else runs on any computer."""
from __future__ import annotations

import logging
import time

from .config import HardwareConfig

log = logging.getLogger(__name__)


class Turret:
    """Base / mock turret: remembers where it points and logs instead of moving anything."""

    def __init__(self) -> None:
        self.pan = 90.0
        self.tilt = 90.0
        self.squirts = 0

    def point(self, pan: float, tilt: float) -> None:
        self.pan, self.tilt = pan, tilt
        log.debug("point pan=%.1f tilt=%.1f", pan, tilt)

    def _pump(self, on: bool) -> None:
        log.info("[mock] pump %s", "ON" if on else "off")

    def squirt(self, seconds: float) -> None:
        seconds = max(0.05, min(seconds, 1.5))   # hard cap: never a long blast, whatever the config says
        self._pump(True)
        try:
            time.sleep(seconds)
        finally:
            self._pump(False)   # the pump goes off even if something interrupts the sleep
        self.squirts += 1

    def close(self) -> None:
        self._pump(False)


class PiTurret(Turret):
    def __init__(self, cfg: HardwareConfig):
        super().__init__()
        from gpiozero import DigitalOutputDevice

        self._pump_dev = DigitalOutputDevice(cfg.pump_pin, active_high=cfg.pump_active_high, initial_value=False)
        if cfg.servo_driver == "pca9685":
            from adafruit_servokit import ServoKit

            kit = ServoKit(channels=16)
            self._pan_servo, self._tilt_servo = kit.servo[cfg.pan_channel], kit.servo[cfg.tilt_channel]
            self._set = lambda servo, angle: setattr(servo, "angle", angle)
        elif cfg.servo_driver == "gpio":
            from gpiozero import AngularServo

            self._pan_servo = AngularServo(cfg.pan_channel, min_angle=0, max_angle=180)
            self._tilt_servo = AngularServo(cfg.tilt_channel, min_angle=0, max_angle=180)
            self._set = lambda servo, angle: setattr(servo, "angle", angle)
        else:
            raise ValueError(f"unknown servo_driver {cfg.servo_driver!r}")
        self.point(90, 90)

    def point(self, pan: float, tilt: float) -> None:
        super().point(pan, tilt)
        self._set(self._pan_servo, pan)
        self._set(self._tilt_servo, tilt)

    def _pump(self, on: bool) -> None:
        self._pump_dev.value = on

    def close(self) -> None:
        self._pump(False)
        self._pump_dev.close()


def make_turret(cfg: HardwareConfig) -> Turret:
    return Turret() if cfg.servo_driver == "mock" else PiTurret(cfg)
