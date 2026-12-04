"""
optitrack_gap_fill.py
=====================
The one limit on how long an OptiTrack gap the phone-versus-OptiTrack analyses fill.

Analysis only. Nothing here touches the scorer, the loader, HEALTHY_REF, the Rust
core or the app.

A gap is the time between the valid samples either side of a run of dropped
frames. Gaps up to MAX_FILL_GAP_S are filled; a longer gap stays missing and the
samples in it are left out of whatever is being compared, never scored against a
straight line. 0.5 s was chosen on 2026-12-04 (owner: proceed with the recommendation)
from two tests. The punch-out test (docs/reports/2026-12-02-optitrack-gap-fill-validation.md,
#154) says a fill up to 0.25 s is the cleanest, and at 0.5 s costs a p90 |dPT| of 0.029 with
2 of 324 positions crossing the 0.2 line (max 0.64). The limit sweep on real paired takes
(docs/reports/2026-12-04-paired-validation-gap-limit.md) says phone and optics only agree
on the verdict at 0.5 s (kappa 0.91) and not at 0.25 s (0.76), because 77 of 281 takes
keep an in-swing gap above 0.25 s and 7 keep one above 0.5 s.

Two limits, because the two jobs differ. MAX_FILL_GAP_S (0.5 s) is for scoring
PT and the parameters from the optical curve (pt_disagreement_diag.py, the default
of the sweep in paired_validation_fill_limit.py): a gap inside the swing distorts
the score, and a straight line across it costs little. TRACKING_MAX_DIST_TO_FRAME_S
(0.05 s) is for imu_optitrack_validation._on_grid, which compares the phone's
waveform with the optical one sample by sample: scoring that against a straight
line across a long gap would measure the interpolation, not the phone, so the
tracking comparison only bridges to a frame 0.05 s away (about a 0.1 s gap). That
is exactly what main did before this change and it is deliberately not moved.
"""
from __future__ import annotations

import numpy as np

MAX_FILL_GAP_S = 0.5
TRACKING_MAX_DIST_TO_FRAME_S = 0.05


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
