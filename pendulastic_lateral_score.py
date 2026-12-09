"""
pendulastic_lateral_score.py
============================
Reference for the Pendulastic Lateral app (`webapp-lateral/`). It defines an eighth
PT parameter, lateral swing, and the eight-term score that uses it. Plan:
docs/plans/2026-12-09-001-plan-pendulastic-lateral-app.md.

This is a separate score. The seven-term published score (`popovic_pt_score.py`,
`mobile-imu-core/src/published_score.rs`) and the app's own scorer are unchanged.
The Rust port (`mobile-imu-core/src/lateral_swing.rs`, `lateral_score.rs`) is
pinned to this file by `mobile-imu-core/tests/fixtures/gen_lateral_fixtures.py`.

THE PARAMETER. Motion in step with the swing (sideways tip and twist together),
as a percentage of the flexion swing: `locked_pct` of
`lateral_swing_components.py`, phone path (`measure_phone`), as defined for
table C7 of docs/reports/2026-12-01-lateral-swing-components.md:

    locked_pct = 100 * hypot(tip_locked_rms, twist_locked_rms) / flex_osc_rms

It is not a number when the oscillating flexion is under 3 degrees RMS.

Steps, for one phone trial:

1. Replay the raw log at the reference footing
   (`imu_calibration_tuner.replay_trial` with `capture`): tick times, the swing
   angle, and the filter's orientation per tick, the zero pose and gravity at
   the zero.
2. The swing window: `imu_optitrack_validation._swing_window` on the angle
   (release by the scorer's detector, end of active oscillation by
   `workbench_engine._active_window_end`).
3. Rotation from the zero pose (`imu_optitrack_validation.imu_rotvecs`), split
   into flexion, tip and twist about the swing axis after the drop, and
   regression of tip and twist on the oscillating flexion
   (`lateral_swing_components.components`, long axis from gravity).

`measure_phone` first goes through `imu_optitrack_validation.imu_lateral`, which
also fits a principal axis it never passes on. Only its window is used, so this
reads the window directly. A trial where that extra fit would fail has fewer
than 8 orientation samples or no rotation at all, and `components` refuses both.

THE SCORE. Equation (1) of Popovic-Maneski et al. 2018 with one more term of
the same shape as its relative terms, and every term over 8 instead of 7:

    PT8 = sum_k |x_k - x_k,H| / (8 |x_k,H|)   (R2n, N, phi, wmax, wmin, f)
        + |area - area_H| / (8 * 100)
        + |L - L_H| / (8 L_H)                 (L = lateral swing, %)

The subject values are the mean over the leg's trials, as in the paper.

THE REFERENCE. The seven published values are the app's
(`published_score.rs::PUBLISHED_HEALTHY_REF`, OptiTrack controls). L_H = 8.1 %
is the median over the 9 controls on the OptiTrack shank plate (2026-12-01
report, table C7: range 5.1 to 13.2 %), on the same footing. It has not been
checked on the phone: fewer than three controls have phone recordings.
Research use only.
"""
from __future__ import annotations

import math
from typing import Iterable, Mapping, Optional

import numpy as np

FORMULA_ID = "popovic2018-eq1+lateral-locked-pct-v1"

PUBLISHED_KEYS = ("R2n", "N", "phi_max_rad", "omega_max_rad_s", "omega_min_rad_s", "f",
                  "area_pct")
LATERAL_KEY = "lateral_locked_pct"
KEYS = PUBLISHED_KEYS + (LATERAL_KEY,)
N_TERMS = 8

#: `published_score.rs::PUBLISHED_HEALTHY_REF` (tests check that the two agree),
#: plus the lateral reference.
HEALTHY_REF = {
    "R2n": 0.9285,
    "N": 5.0333,
    "phi_max_rad": 0.6486,
    "omega_max_rad_s": 5.2490,
    "omega_min_rad_s": -4.0946,
    "f": 0.9072,
    "area_pct": 22.8475,
    LATERAL_KEY: 8.1,
}

#: Fewer trials than this and the mean is not the paper's mean of three.
MIN_TRIALS_FOR_BAND = 3

#: `lateral_motion_by_group.MIN_FLEX_DEG`: under this much oscillating flexion
#: (RMS, deg) the share is not a number.
MIN_FLEX_DEG = 3.0


# ── the parameter ────────────────────────────────────────────────────────────

def lateral_from_capture(t: np.ndarray, angle: np.ndarray, quats: np.ndarray,
                         q_zero: np.ndarray, g_zero: Optional[np.ndarray]) -> Optional[dict]:
    """Lateral swing of one replayed trial, or None when it cannot be measured.

    `t`, `angle`, `quats` (n, 4; w, x, y, z as the AHRS writes them, NaN rows
    before the first sample), `q_zero`, `g_zero` are what
    `replay_trial(capture=...)` returns.
    """
    import imu_optitrack_validation as v
    import lateral_swing_components as lsc

    t = np.asarray(t, float)
    if g_zero is None:
        return None
    win = v._swing_window(t, np.asarray(angle, float))
    if win is None:
        return None
    rv = v.imu_rotvecs(np.asarray(quats, float), np.asarray(q_zero, float))
    mask = (t >= win[0]) & (t <= win[1])
    try:
        c = lsc.components(t, rv, mask, gravity=np.asarray(g_zero, float))
    except ValueError:
        return None
    tip, twist, flex = c["tip_locked_rms"], c["twist_locked_rms"], c["flex_osc_rms"]
    both = math.hypot(tip, twist)
    pct = 100.0 * both / flex if math.isfinite(flex) and flex >= MIN_FLEX_DEG else float("nan")
    return {
        "locked_pct": float(pct),
        "tip_locked_rms": float(tip),
        "twist_locked_rms": float(twist),
        "flex_osc_rms": float(flex),
        "period_s": float(c["period_s"]),
        "axis_share": float(c["axis_share"]),
        "n_samples": int(c["n_samples"]),
        "window_start_s": float(win[0]),
        "window_end_s": float(win[1]),
    }


def lateral_from_raw(raw_samples: list) -> Optional[dict]:
    """Lateral swing of one raw phone log (the shape `replay_trial` takes),
    replayed at the reference footing. None when it cannot be measured."""
    import imu_calibration_config
    import imu_calibration_tuner

    capture: dict = {}
    t, angle = imu_calibration_tuner.replay_trial(
        raw_samples, dict(imu_calibration_config.REFERENCE_REPLAY_CONFIG),
        tick_s=imu_calibration_tuner.ANALYSIS_TICK_S, capture=capture)
    if len(t) == 0 or "quats" not in capture:
        return None
    return lateral_from_capture(t, angle, capture["quats"], capture["q_zero"],
                                capture.get("g_zero"))


# ── the score ────────────────────────────────────────────────────────────────

def mean_params(trials: Iterable[Mapping]) -> Optional[dict]:
    """The mean of each of the eight parameters over a leg's trials. A trial
    without all eight as finite numbers is left out, not scored in part."""
    keep = [t for t in trials if t and all(
        isinstance(t.get(k), (int, float)) and math.isfinite(float(t[k])) for k in KEYS)]
    if not keep:
        return None
    return {k: float(np.mean([float(t[k]) for t in keep])) for k in KEYS}


def lateral_terms(subject: Mapping, healthy: Mapping = HEALTHY_REF) -> dict:
    """The eight terms. Their sum is the score."""
    out = {}
    for k in KEYS:
        if k == "area_pct":
            out[k] = abs(float(subject[k]) - float(healthy[k])) / (N_TERMS * 100.0)
            continue
        h = float(healthy[k])
        if abs(h) < 1e-12:
            raise ValueError(f"healthy value of {k} is zero; the term is undefined")
        out[k] = abs(float(subject[k]) - h) / (N_TERMS * abs(h))
    return out


def lateral_score(subject: Mapping, healthy: Mapping = HEALTHY_REF) -> float:
    """PT8, summed in KEYS order (the Rust port sums in the same order)."""
    total = 0.0
    for v in lateral_terms(subject, healthy).values():
        total += v
    return float(total)


def score_state(score: float, n_trials: int) -> str:
    """"provisional" under three trials, else "no_band": there is no control
    range for the eight-term score yet, and none is invented."""
    if not math.isfinite(score):
        return "unknown"
    return "provisional" if n_trials < MIN_TRIALS_FOR_BAND else "no_band"


# ── synthetic logs (tests and golden fixtures; no participant data) ──────────

def synthetic_raw_log(tip_deg: float = 0.0, twist_deg: float = 0.0, a0_deg: float = 45.0,
                      f_hz: float = 1.0, tau_s: float = 1.2, total_s: float = 10.0,
                      hold_s: float = 2.0, fs: float = 100.0,
                      mount_rotvec=(0.0, 0.0, 0.0)) -> list:
    """A phone log of a damped swing about the phone's x axis, held still for
    `hold_s` first. On top of the flexion the phone tips (about y) and twists
    (about z) by `tip_deg` and `twist_deg` times the swing's envelope times
    sin(2 pi f t): a quarter period out of step with the flexion, so the shank
    traces an ellipse. (A tip exactly in step with the flexion is a tilted
    swing axis, which the measure takes up by design and cannot see.)

    Gyro is the body rate between consecutive orientations, accel is gravity
    in the body frame. `mount_rotvec` turns the phone on the leg (a constant
    rotation applied first), so the swing is about an axis that is not one of
    the phone's own. Deterministic."""
    from scipy.spatial.transform import Rotation
    from imu_calibration_tuner import ROLE_DISTAL

    a, w = math.radians(a0_deg), 2.0 * math.pi * f_hz
    n = int(round(total_s * fs))
    mount = Rotation.from_rotvec(np.asarray(mount_rotvec, float))
    rots = []
    for i in range(n):
        tt = i / fs - hold_s
        if tt < 0:
            theta, q = 0.0, 0.0
        else:
            env = math.exp(-tt / tau_s)
            theta = a * (1.0 - env * math.cos(w * tt))
            q = env * math.sin(w * tt)
        rots.append(Rotation.from_rotvec([theta, 0.0, 0.0])
                    * Rotation.from_rotvec([0.0, math.radians(tip_deg) * q,
                                            math.radians(twist_deg) * q])
                    * mount)
    raw = []
    for i in range(n):
        t = i / fs
        gyro = (np.zeros(3) if i == 0
                else (rots[i - 1].inv() * rots[i]).as_rotvec() * fs)
        accel = rots[i].inv().apply([0.0, 0.0, 1.0])
        ms = int(round(t * 1000.0))
        raw.append({"t": t, "role": ROLE_DISTAL, "sensor": "accel",
                    "v": [float(x) for x in accel], "phone_ts_ms": ms})
        raw.append({"t": t, "role": ROLE_DISTAL, "sensor": "gyro",
                    "v": [float(x) for x in gyro], "phone_ts_ms": ms})
    return raw
