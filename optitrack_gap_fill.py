"""
optitrack_gap_fill.py
=====================
The one limit on how long an OptiTrack gap the phone-versus-OptiTrack analyses fill.

Analysis only. Nothing here touches the scorer, the loader, HEALTHY_REF, the Rust
core or the app.

A gap is the time between the valid samples either side of a run of dropped
frames. Gaps up to MAX_FILL_GAP_S are filled; a longer gap stays missing and the
samples in it are left out of whatever is being compared, never scored against a
straight line. 0.25 s was chosen by the owner on 2026-12-02 after the punch-out
test in docs/reports/2026-12-02-optitrack-gap-fill-validation.md (#154): up to
0.25 s a fill moves the PT score by 0.006 or less at 90% of positions and crosses
no 0.2 line; at 0.5 s two of 324 positions do.

Used by imu_optitrack_validation.py (_on_grid) and pt_disagreement_diag.py. The
limit-sweep in paired_validation_fill_limit.py varies it on purpose and does not
use this value as its only setting.
"""
from __future__ import annotations

import numpy as np

MAX_FILL_GAP_S = 0.25


def on_grid(grid: np.ndarray, t: np.ndarray, y: np.ndarray,
            max_gap_s: float = MAX_FILL_GAP_S) -> np.ndarray:
    """y on `grid` by linear interpolation between valid samples; NaN where the
    valid samples either side of the grid point are more than `max_gap_s` apart
    (a gap too long to fill) and outside the span of the valid samples."""
    t, y = np.asarray(t, float), np.asarray(y, float)
    ok = np.isfinite(t) & np.isfinite(y)
    tf, yf = t[ok], y[ok]
    grid = np.asarray(grid, float)
    if len(tf) == 0:
        return np.full(len(grid), np.nan)
    out = np.interp(grid, tf, yf)
    right = np.clip(np.searchsorted(tf, grid), 0, len(tf) - 1)
    left = np.clip(right - 1, 0, len(tf) - 1)
    span = tf[right] - tf[left]
    on_a_sample = np.isclose(grid, tf[right]) | np.isclose(grid, tf[left])
    out[(span > max_gap_s + 1e-9) & ~on_a_sample] = np.nan
    out[(grid < tf[0] - 1e-9) | (grid > tf[-1] + 1e-9)] = np.nan
    return out
