"""Finite, positive-width display settings shared by sliders and mouse input."""

from math import isfinite

WINDOW_WIDTH_RANGE = (1, 10000)
WINDOW_LEVEL_RANGE = (-5000, 5000)


def normalize_window_level(width, level) -> tuple[int, int]:
    width, level = float(width), float(level)
    if not isfinite(width) or not isfinite(level):
        raise ValueError("Window Width and Window Level must be finite")
    return (
        round(max(WINDOW_WIDTH_RANGE[0], min(width, WINDOW_WIDTH_RANGE[1]))),
        round(max(WINDOW_LEVEL_RANGE[0], min(level, WINDOW_LEVEL_RANGE[1]))),
    )
