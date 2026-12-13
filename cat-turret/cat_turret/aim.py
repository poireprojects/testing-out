"""Turning a pixel in the camera image into pan/tilt servo angles.

With the camera mounted right next to the nozzle and both looking down at the floor, the mapping from floor
pixel to servo angle is close to linear, so a least-squares fit of a plane through a handful of calibration
points (tools/calibrate.py) is accurate to a few centimetres across a normal carpet.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .zone import Box


def target_point(box: Box, body_point: float = 0.65) -> tuple[float, float]:
    """Aim at the cat's body, below its head: centre horizontally, body_point of the way down the box."""
    x1, y1, x2, y2 = box
    return ((x1 + x2) / 2.0, y1 + body_point * (y2 - y1))


def fit_plane(pixels: list[tuple[float, float]], values: list[float]) -> list[float]:
    """Least-squares fit of value = a*x + b*y + c. Needs at least 3 points that are not in a line."""
    if len(pixels) < 3:
        raise ValueError("need at least 3 calibration points")
    A = np.array([[x, y, 1.0] for x, y in pixels])
    if np.linalg.matrix_rank(A) < 3:
        raise ValueError("calibration points are all in a line: spread them around the carpet")
    coeffs, *_ = np.linalg.lstsq(A, np.array(values, dtype=float), rcond=None)
    return [float(c) for c in coeffs]


@dataclass
class Aimer:
    pan_coeffs: list[float]
    tilt_coeffs: list[float]
    pan_limits: tuple[float, float] = (10.0, 170.0)
    tilt_limits: tuple[float, float] = (20.0, 160.0)

    def angles(self, pixel: tuple[float, float]) -> tuple[float, float]:
        x, y = pixel
        a, b, c = self.pan_coeffs
        d, e, f = self.tilt_coeffs
        pan = float(np.clip(a * x + b * y + c, *self.pan_limits))
        tilt = float(np.clip(d * x + e * y + f, *self.tilt_limits))
        return pan, tilt

    @classmethod
    def from_points(cls, pixels, pans, tilts, **limits) -> "Aimer":
        return cls(fit_plane(pixels, pans), fit_plane(pixels, tilts), **limits)

    def error(self, pixels, pans, tilts) -> float:
        """Worst angle error (degrees) over the calibration points, to tell the user how good the fit is."""
        worst = 0.0
        for px, p, t in zip(pixels, pans, tilts):
            gp, gt = self.angles(px)
            worst = max(worst, abs(gp - p), abs(gt - t))
        return worst
