"""Stepclock: times each step of a repeated job from video."""

__version__ = "0.1.0"

FPS = 15          # every video is read at a constant 15 frames a second
HZ = FPS / 2      # one row of features covers 2 frames, so 7.5 rows a second
