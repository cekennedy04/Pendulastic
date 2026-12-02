"""
lateral_swing_components.py
===========================
What is the out-of-plane tilt of the pendulum swing made of?

Analysis only. Nothing here changes the scorer, the loaders, the Rust core or
the app. It follows docs/reports/2026-11-30-lateral-motion-by-group.md, whose
one number ("tilt") lumps together everything that is not rotation about the
swing axis.

WHAT IS SEPARATED. The rotation of the shank plate (OptiTrack) or the phone
from its pose at release is split exactly into a rotation about the swing
axis (flexion) followed by a rotation about an axis perpendicular to it. That
second rotation is resolved along two directions carried with the leg.

The swing axis here is the axis of the swings AFTER the drop, fitted to the
rotation from the rest pose. The earlier report fitted one axis to the whole
rotation since release; that fit is pulled toward any offset that comes on
during the drop and stays, which hides most of the offset.

The two directions:

  sideways tip   rotation about the front-to-back axis of the shank. It tips
                 the shank out of the swing plane, so the foot moves sideways.
                 This is the motion "lateral swing" names.
  twist          rotation about the shank's own long axis. The foot does not
                 move sideways. A plate or phone turning around the leg reads
                 here too.

Each of the two series is then split in time:

  slow part      its running mean over one swing period: where the leg has
                 settled relative to the release pose, and any drift. Not
                 synchronous with the swing.
  rest offset    the size of the series over the last fifth of the window:
                 the static difference between the release and rest poses.
  swing-locked   the part of what is left that follows the swing (regression
                 on the oscillating flexion, its square and its rate). This is
                 sideways MOTION during the swing: the shank tracing an
                 ellipse or a curve instead of a flat arc. Also given per
                 degree of flexion swing, which does not depend on the window
                 length. A tip exactly in step with flexion and proportional
                 to it cannot be seen at all: it IS a swing axis pointing
                 somewhere else, and the fitted axis takes it up.
  unexplained    the remainder: noise, wobble, anything not periodic.

OptiTrack also gives the sideways travel of the knee centre: the part of the
plate's position that rotation about a fixed knee does not explain, along the
swing axis. It is the leg as a whole (the thigh) shifting sideways. The phone
has no position and cannot give it.

WHAT IT RESTS ON. The long axis of the shank has to be known to tell tip
from twist. OptiTrack: the line from the fitted knee centre to the plate.
Phone: the shank is taken to hang along gravity over the last fifth of the
window. An error of d degrees in that direction mixes tip and twist by
sin(d); the tables give both series recomputed with the long axis turned by
LONG_AXIS_SENSITIVITY_DEG. Signs (left or right, inward or outward) are not
resolved: the metadata has no affected side and the axis sign is arbitrary,
so every number is a size.

Aggregation, exclusions, groups and the recording-date adjustment are those
of lateral_motion_by_group.py, imported from it.

Usage:
    .venv/Scripts/python.exe lateral_swing_components.py \
        --report docs/reports/2026-12-01-lateral-swing-components.md
    .venv/Scripts/python.exe lateral_swing_components.py --from-csv --report ...
"""
from __future__ import annotations

import argparse
import math
import os
import sys
from typing import Optional

import numpy as np
from scipy.spatial.transform import Rotation

import lateral_motion_by_group as lm

MIN_SAMPLES = 40
#: Share of the window, at its end, taken as "at rest".
REST_SHARE = 0.2
#: Band searched for the swing frequency, Hz.
SWING_BAND_HZ = (0.4, 2.5)
DEFAULT_PERIOD_S = 1.1
#: The long axis is turned by this much about the swing axis for the
#: sensitivity rows.
LONG_AXIS_SENSITIVITY_DEG = 20.0
#: Sideways tip from positions needs the plate this far from the knee centre.
MIN_RADIUS_M = 0.05
INSTRUMENTS = lm.INSTRUMENTS
#: (row suffix, label, decimals, instruments that have it)
MEASURES = (
    ("tip_rms", "sideways tip, total RMS (deg)", 2, ("opt", "imu")),
    ("twist_rms", "twist, total RMS (deg)", 2, ("opt", "imu")),
    ("tip_rest", "sideways tip, rest offset (deg)", 2, ("opt", "imu")),
    ("twist_rest", "twist, rest offset (deg)", 2, ("opt", "imu")),
    ("tip_slow_rms", "sideways tip, slow part RMS (deg)", 2, ("opt", "imu")),
    ("twist_slow_rms", "twist, slow part RMS (deg)", 2, ("opt", "imu")),
    ("tip_locked_rms", "sideways tip, swing-locked RMS (deg)", 2, ("opt", "imu")),
    ("twist_locked_rms", "twist, swing-locked RMS (deg)", 2, ("opt", "imu")),
    ("tip_locked_pct", "sideways tip, swing-locked, % of the flexion swing", 2, ("opt", "imu")),
    ("twist_locked_pct", "twist, swing-locked, % of the flexion swing", 2, ("opt", "imu")),
    ("tip_noise_rms", "sideways tip, unexplained RMS (deg)", 2, ("opt", "imu")),
    ("twist_noise_rms", "twist, unexplained RMS (deg)", 2, ("opt", "imu")),
    ("knee_side_rms_mm", "knee centre, sideways travel RMS (mm)", 1, ("opt",)),
    ("thigh_out_rms", "thigh bar, out-of-plane turn RMS (deg)", 2, ("opt",)),
    ("perp_rms", "all out-of-plane rotation, RMS (deg) [tip and twist together]", 2,
     ("opt", "imu")),
)
#: The measures the answer is read from.
HEADLINE = ("tip_rms", "twist_rms", "tip_rest", "twist_rest", "tip_locked_rms",
            "twist_locked_rms", "tip_locked_pct", "knee_side_rms_mm")
BEGIN, END = lm.BEGIN, lm.END
_NAN = float("nan")


# ── geometry (pure) ──────────────────────────────────────────────────────────

def _unit(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v, float)
    n = np.linalg.norm(v)
    if not np.isfinite(n) or n <= 0:
        raise ValueError("zero-length direction")
    return v / n


def _axis_from_rest(rotvecs: np.ndarray, rest: np.ndarray, use: np.ndarray):
    R = Rotation.from_rotvec(rotvecs)
    from_rest = (R[use] * R[rest].mean().inv()).as_rotvec()
    w, V = np.linalg.eigh(from_rest.T @ from_rest)
    total = float(w.sum())
    if not np.isfinite(total) or total <= 0:
        raise ValueError("No rotation: no swing axis.")
    return V[:, -1], float(w[-1] / total)


def swing_axis(t: np.ndarray, rotvecs: np.ndarray):
    """(axis, share): the axis the segment swings about once it has dropped.

    Fitted to its rotation FROM THE REST POSE (the mean pose over the last
    REST_SHARE of the window), over the samples after the first swing period
    when enough swing is left there, otherwise over the whole window.

    An axis fitted to the rotation since release is pulled toward any offset
    that comes on during the drop and stays (a segment that turns 5 deg about
    its long axis over a 70 deg fall moves the fit by about 4 deg), and the
    offset then all but disappears from the result. Seen from the rest pose,
    and without the drop, the offset is already in place in every sample.
    Rows must be finite.
    """
    if len(t) < 8:
        raise ValueError("Too few orientation samples for a swing axis.")
    rest = t >= t[-1] - REST_SHARE * (t[-1] - t[0])
    everything = np.ones(len(t), bool)
    axis, share = _axis_from_rest(rotvecs, rest, everything)
    flex = np.degrees(swing_twist(rotvecs, axis)[0])
    later = t >= t[0] + swing_period(t, flex)
    if later.sum() >= MIN_SAMPLES and np.ptp(flex[later]) >= 2 * lm.MIN_FLEX_DEG:
        return _axis_from_rest(rotvecs, rest, later)
    return axis, share


def swing_twist(rotvecs: np.ndarray, axis: np.ndarray):
    """Split each rotation exactly into (flexion about `axis`, then a rotation
    about an axis perpendicular to `axis`): R = R_perp * R_axis(flex).

    Returns (flex_rad (n,), perp_rotvec_rad (n, 3)). Rows must be finite.
    """
    a = _unit(axis)
    q = Rotation.from_rotvec(rotvecs).as_quat()                 # x, y, z, w
    along = q[:, :3] @ a
    flex = 2.0 * np.arctan2(along, q[:, 3])
    flex = (flex + np.pi) % (2 * np.pi) - np.pi
    r_axis = Rotation.from_rotvec(np.outer(flex, a))
    perp = (Rotation.from_rotvec(rotvecs) * r_axis.inv()).as_rotvec()
    return flex, perp


def tip_and_twist(rotvecs: np.ndarray, axis: np.ndarray, long0: np.ndarray):
    """(flex_deg, tip_deg, twist_deg) for finite rotation vectors.

    `long0` is the shank's long axis in the release pose, in the frame the
    rotation vectors are written in. Under pure flexion it is carried to
    R_axis(flex) long0; twist is the perpendicular rotation's component about
    that carried long axis, tip its component about the third direction.
    """
    a = _unit(axis)
    l0 = np.asarray(long0, float)
    l0 = _unit(l0 - (l0 @ a) * a)
    flex, perp = swing_twist(rotvecs, a)
    carried = Rotation.from_rotvec(np.outer(flex, a)).apply(l0)
    side = np.cross(a, carried)
    return (np.degrees(flex), np.degrees(np.einsum("ij,ij->i", perp, side)),
            np.degrees(np.einsum("ij,ij->i", perp, carried)))


def long_axis_from_gravity(flex_deg: np.ndarray, axis: np.ndarray, gravity: np.ndarray,
                           rest: np.ndarray) -> np.ndarray:
    """Long axis in the release pose, taking the shank to lie along gravity
    over the samples `rest` selects. `gravity` is in the frame of the rotation
    vectors (the release pose)."""
    a = _unit(axis)
    g = np.asarray(gravity, float)
    g = _unit(g - (g @ a) * a)
    f_rest = math.radians(float(np.median(flex_deg[rest])))
    # At rest the long axis sits where gravity was at release: undo the flexion.
    return Rotation.from_rotvec(-f_rest * a).apply(g)


def knee_centre(centroids: np.ndarray, rotvecs: np.ndarray, ref: np.ndarray):
    """Least-squares fixed point K of the plate's motion: c_i - K = R_i (ref - K).

    Returns (K, residuals (n, 3)). K is not determined along the swing axis
    of a pure hinge; the minimum-norm solution is taken, and only directions
    perpendicular to the axis are used from it.
    """
    R = Rotation.from_rotvec(rotvecs).as_matrix()
    A = (np.eye(3)[None] - R).reshape(-1, 3)
    b = (centroids - np.einsum("nij,j->ni", R, ref)).reshape(-1)
    K, *_ = np.linalg.lstsq(A, b, rcond=None)
    resid = centroids - K - np.einsum("nij,j->ni", R, ref - K)
    return K, resid


# ── splitting one series in time (pure) ──────────────────────────────────────

def swing_period(t: np.ndarray, flex: np.ndarray) -> float:
    """Period of the swing in seconds, from the largest spectral line of the
    detrended flexion inside SWING_BAND_HZ; DEFAULT_PERIOD_S if none."""
    span = float(t[-1] - t[0])
    if len(t) < MIN_SAMPLES or span <= 2.0 / SWING_BAND_HZ[1]:
        return DEFAULT_PERIOD_S
    dt = float(np.median(np.diff(t)))
    grid = np.arange(t[0], t[-1], dt)
    y = np.interp(grid, t, flex)
    y = y - np.polyval(np.polyfit(grid, y, 1), grid)
    n = max(len(y), int(round(40.0 / dt)))                       # 0.025 Hz bins or finer
    spec = np.abs(np.fft.rfft(y * np.hanning(len(y)), n=n))
    freq = np.fft.rfftfreq(n, dt)
    band = (freq >= SWING_BAND_HZ[0]) & (freq <= SWING_BAND_HZ[1])
    if not band.any() or spec[band].max() <= 0:
        return DEFAULT_PERIOD_S
    return float(1.0 / freq[band][np.argmax(spec[band])])


def running_mean(t: np.ndarray, y: np.ndarray, width_s: float) -> np.ndarray:
    """Mean of y over a window of `width_s` centred on each sample, on a
    uniform grid (gaps are bridged linearly), the window shrinking at the
    ends. A boxcar one period wide removes the swing and its harmonics."""
    dt = float(np.median(np.diff(t)))
    grid = np.arange(t[0], t[-1] + dt / 2, dt)
    g = np.interp(grid, t, y)
    half = max(1, int(round(width_s / dt / 2.0)))
    c = np.concatenate([[0.0], np.cumsum(g)])
    lo = np.clip(np.arange(len(g)) - half, 0, len(g))
    hi = np.clip(np.arange(len(g)) + half + 1, 0, len(g))
    return np.interp(t, grid, (c[hi] - c[lo]) / (hi - lo))


def _rms(y: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(y)))) if len(y) else _NAN


def split_series(t: np.ndarray, y: np.ndarray, flex: np.ndarray, period_s: float) -> dict:
    """Total, rest offset, slow part, swing-locked part and remainder of one
    out-of-plane series (degrees, zero at release)."""
    slow = running_mean(t, y, period_s)
    fast = y - slow
    f_osc = flex - running_mean(t, flex, period_s)
    rate = np.gradient(f_osc, t)
    X = np.column_stack([f_osc, f_osc ** 2 - np.mean(f_osc ** 2), rate])
    scale = np.sqrt(np.mean(X ** 2, axis=0))
    keep = scale > 1e-9
    locked = np.zeros_like(y)
    if keep.any():
        beta, *_ = np.linalg.lstsq(X[:, keep] / scale[keep], fast, rcond=None)
        locked = (X[:, keep] / scale[keep]) @ beta
    rest = t >= t[-1] - REST_SHARE * (t[-1] - t[0])
    swing = _rms(f_osc)
    return {"rms": _rms(y), "rest": abs(float(np.median(y[rest]))), "slow_rms": _rms(slow),
            "locked_rms": _rms(locked), "noise_rms": _rms(fast - locked),
            "locked_pct": 100.0 * _rms(locked) / swing if swing >= lm.MIN_FLEX_DEG else _NAN}


def components(t: np.ndarray, rotvecs: np.ndarray, mask: np.ndarray, *,
               gravity: Optional[np.ndarray] = None,
               centroids: Optional[np.ndarray] = None,
               ref_centroid: Optional[np.ndarray] = None,
               long_turn_deg: float = 0.0) -> dict:
    """Every component of one swing. `rotvecs` (n, 3) radians from the release
    pose, NaN where untracked; `mask` selects the swing. The long axis comes
    from `centroids` (the plate's position, same rows) when given, otherwise
    from `gravity` (in the release frame). `long_turn_deg` turns it about the
    swing axis, for the sensitivity rows. Raises ValueError when the swing
    cannot be measured."""
    rv = np.asarray(rotvecs, float)
    ok = np.asarray(mask, bool) & np.isfinite(rv).all(axis=1)
    if centroids is not None:
        ok &= np.isfinite(centroids).all(axis=1)
    if ok.sum() < MIN_SAMPLES:
        raise ValueError("too few tracked samples in the swing")
    tt, r = np.asarray(t, float)[ok], rv[ok]
    axis, share = swing_axis(tt, r)
    flex_rad, perp = swing_twist(r, axis)
    flex = np.degrees(flex_rad)
    rest = tt >= tt[-1] - REST_SHARE * (tt[-1] - tt[0])
    out = {"n_samples": int(ok.sum()), "axis_share": float(share),
           "perp_rms": _rms(np.degrees(np.linalg.norm(perp, axis=1)))}
    if centroids is not None:
        c = np.asarray(centroids, float)[ok]
        # The plate's position in the pose the rotation vectors are measured
        # from; without it, the tracked sample that has turned least stands in.
        ref = (np.asarray(ref_centroid, float) if ref_centroid is not None
               else c[int(np.argmin(np.linalg.norm(r, axis=1)))])
        K, resid = knee_centre(c, r, ref)
        arm = (ref - K) - ((ref - K) @ axis) * axis
        radius = float(np.linalg.norm(arm))
        metres = radius < 5.0                                    # Motive exports m or mm
        if radius < (MIN_RADIUS_M if metres else MIN_RADIUS_M * 1000.0):
            raise ValueError("no knee centre: the plate does not turn about a fixed point")
        long0 = arm
        side = resid @ axis
        out.update(radius_m=radius if metres else radius / 1000.0,
                   knee_side_rms_mm=_rms(side - np.mean(side)) * (1000.0 if metres else 1.0),
                   knee_fit_rms_mm=_rms(np.linalg.norm(resid, axis=1))
                   * (1000.0 if metres else 1.0))
    elif gravity is not None:
        long0 = long_axis_from_gravity(flex, axis, gravity, rest)
    else:
        raise ValueError("no long axis: neither positions nor gravity")
    if long_turn_deg:
        long0 = Rotation.from_rotvec(math.radians(long_turn_deg) * _unit(axis)).apply(long0)
    flex, tip, twist = tip_and_twist(r, axis, long0)
    period = swing_period(tt, flex)
    out["period_s"] = period
    out["flex_osc_rms"] = _rms(flex - running_mean(tt, flex, period))
    for name, series in (("tip", tip), ("twist", twist)):
        for k, val in split_series(tt, series, flex, period).items():
            out[f"{name}_{k}"] = val
    return out


def thigh_out_of_plane(bar: np.ndarray, axis: np.ndarray, mask: np.ndarray) -> float:
    """RMS change, over the swing, of the angle between the thigh bar's line
    and the swing plane (degrees, from its first masked sample). The bar is a
    line, so its own twist is not seen."""
    import optitrack_knee_axis as knee_axis

    d = knee_axis.segment_line_direction(bar)
    ok = np.asarray(mask, bool) & np.isfinite(d).all(axis=1)
    if ok.sum() < MIN_SAMPLES:
        return _NAN
    elev = np.degrees(np.arcsin(np.clip(d[ok] @ _unit(axis), -1.0, 1.0)))
    return _rms(elev - elev[0])


# ── the corpus (reads recordings; not exercised by the tests) ────────────────

def measure_optical(path: str) -> dict:
    import imu_optitrack_validation as v
    import optitrack_knee_axis as knee_axis
    import optitrack_loader_compare as lc

    opt = v.optical_curves(path)
    win = v.optical_lateral(opt)["window"]
    t, tri = opt["t"], opt["triangle"]
    rv = v.plate_rotvecs(tri, ref_index=int(np.searchsorted(t, win[0])))
    mask = (t >= win[0]) & (t <= win[1])
    cen = np.mean(tri, axis=0)                                   # (n, 3), NaN where untracked
    zero = np.where(np.isfinite(rv).all(axis=1) & (np.linalg.norm(rv, axis=1) < 1e-9))[0]
    ref = cen[zero[0]] if len(zero) and np.isfinite(cen[zero[0]]).all() else None
    out = components(t, rv, mask, centroids=cen, ref_centroid=ref)
    turned = components(t, rv, mask, centroids=cen, ref_centroid=ref,
                        long_turn_deg=LONG_AXIS_SENSITIVITY_DEG)
    out.update(tip_rms_turned=turned["tip_rms"], twist_rms_turned=turned["twist_rms"],
               flags="|".join(opt["flags"]), coverage=opt["coverage"],
               window_s=win[1] - win[0])
    try:
        _t, shank, thigh, _fps = lc.clusters_from_csv(path)
        _tri, bar, _which = knee_axis.classify_clusters(shank, thigh)
        fin = mask & np.isfinite(rv).all(axis=1)
        axis, _share = swing_axis(t[fin], rv[fin])
        out["thigh_out_rms"] = thigh_out_of_plane(bar, axis, mask)
    except Exception:                                            # noqa: BLE001
        out["thigh_out_rms"] = _NAN
    return out


def measure_phone(parts: dict) -> dict:
    import imu_optitrack_validation as v

    imu = v.imu_curves(parts)
    imu["t_ticks"] = imu["t"]
    win = v.imu_lateral(imu)["window"]
    t = imu["t"]
    if imu.get("g_zero") is None:
        raise ValueError("no gravity at the zero pose")
    rv = v.imu_rotvecs(imu["quats"], imu["q_zero"])
    mask = (t >= win[0]) & (t <= win[1])
    out = components(t, rv, mask, gravity=imu["g_zero"])
    turned = components(t, rv, mask, gravity=imu["g_zero"],
                        long_turn_deg=LONG_AXIS_SENSITIVITY_DEG)
    out.update(tip_rms_turned=turned["tip_rms"], twist_rms_turned=turned["twist_rms"],
               window_s=win[1] - win[0])
    return out


def evaluate(row: dict) -> dict:
    """Measure whatever the trial has. Never raises."""
    row["date"] = lm.recording_date(row)
    for prefix, source, fn in (("opt", row.get("optitrack_path"), measure_optical),
                               ("imu", row.get("phone"), measure_phone)):
        if not source:
            row[f"{prefix}_status"] = "absent"
            continue
        try:
            res = fn(source)
        except Exception as exc:                                 # noqa: BLE001
            row[f"{prefix}_status"] = lm._drop_reason(exc)
            continue
        for k, val in res.items():
            row[f"{prefix}_{k}"] = val
        row[f"{prefix}_status"] = "ok"
    return row


# ── report ───────────────────────────────────────────────────────────────────

def _f(x, nd=2) -> str:
    return "n/a" if x is None or not math.isfinite(float(x)) else f"{float(x):.{nd}f}"


def _p(x) -> str:
    return "n/a" if x is None else ("<0.001" if x < 0.001 else f"{x:.3f}")


def _cell(table: dict, g: str, nd: int) -> str:
    c = table.get(g)
    if not c:
        return "none"
    if c["suppressed"]:
        return f"n<{lm.MIN_CELL}"
    return f"{_f(c['median'], nd)} ({c['n_participants']})"


def measure_rows(rows: list, prefix: str, registry: str = "question", extra=None) -> list:
    """One dict per measure: group table, tests and the date-adjusted offsets,
    all on participant values."""
    rs = lm.with_dates(lm.select(rows, prefix, registry, extra))
    days = lm.participant_values(rs, "day")
    out = []
    for key, label, nd, inst in MEASURES:
        if prefix not in inst:
            continue
        parts = lm.participant_values(rs, f"{prefix}_{key}")
        out.append({"key": key, "label": label, "nd": nd, "n_trials": sum(
            p["n_trials"] for p in parts), "groups": lm.group_table(parts),
            "tests": lm.group_tests(parts), "raw": lm.unadjusted_offsets(parts),
            "adjusted": lm.adjusted_comparison(parts, days)})
    return out


def shares(rows: list, prefix: str) -> Optional[dict]:
    """Median over participants of each part's share of the total mean square,
    tip and twist together, for the set-A trials of one instrument. Works on
    copies; the caller's rows are left as they were."""
    rs = [dict(r) for r in lm.select(rows, prefix)]
    out = {}
    for name in ("tip", "twist"):
        for part in ("slow", "locked", "noise"):
            for r in rs:
                tot = r.get(f"{prefix}_tip_rms", _NAN) ** 2 + r.get(f"{prefix}_twist_rms", _NAN) ** 2
                val = r.get(f"{prefix}_{name}_{part}_rms", _NAN)
                r[f"_share_{name}_{part}"] = val ** 2 / tot if tot and math.isfinite(tot) else _NAN
            parts = lm.participant_values(rs, f"_share_{name}_{part}")
            if len(parts) < lm.MIN_CELL:
                return None
            out[f"{name}_{part}"] = float(np.median([p["value"] for p in parts]))
            out["n"] = len(parts)
    return out


#: Measures compared between the two instruments on trials both recorded.
PAIRED = ("perp_rms", "tip_rms", "twist_rms", "tip_locked_rms", "twist_locked_rms")


def paired_agreement(rows: list) -> list:
    """Phone against OptiTrack on the set-A trials both measured: per measure,
    the number of trials and participants, both medians, and the Spearman
    correlation over trials. Trials of one person are not independent, so the
    correlation carries no p."""
    from scipy import stats as sstats

    both = [r for r in rows if all(lm.usable(r, p) and lm.kept(r, p) for p in ("opt", "imu"))]
    out = []
    for key in PAIRED:
        pairs = [(r.get(f"opt_{key}", _NAN), r.get(f"imu_{key}", _NAN), r["pid"]) for r in both]
        pairs = [p for p in pairs if math.isfinite(p[0]) and math.isfinite(p[1])]
        row = {"key": key, "n_trials": len(pairs), "n_participants": len({p[2] for p in pairs})}
        if row["n_participants"] >= lm.MIN_CELL and len(pairs) >= 8:
            a, b = np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs])
            rho = sstats.spearmanr(a, b)[0] if np.ptp(a) > 0 and np.ptp(b) > 0 else _NAN
            row.update(opt_median=float(np.median(a)), imu_median=float(np.median(b)),
                       spearman=float(rho))
        out.append(row)
    return out


#: Measures the control range is read on. `locked_*` are tip and twist in step with
#: the swing taken together (root sum of squares), in degrees and as a percentage of
#: the oscillating flexion; the split between the two is soft, their sum is not.
RANGE_MEASURES = (
    ("locked_pct", "motion in step with the swing, tip and twist together, % of the flexion swing", 1),
    ("locked_rms", "motion in step with the swing, tip and twist together, RMS (deg)", 2),
    ("tip_locked_rms", "sideways tip, swing-locked RMS (deg)", 2),
    ("twist_locked_rms", "twist, swing-locked RMS (deg)", 2),
    ("perp_rms", "all out-of-plane rotation, RMS (deg)", 1),
    ("knee_side_rms_mm", "knee centre, sideways travel RMS (mm)", 1),
)


def control_range(rows: list, prefix: str, extra=None) -> list:
    """Per RANGE_MEASURES entry, the spread of the participant values in each group
    and how many participants of each patient group lie above the highest control,
    and above the second highest (what the count would be without that one control).
    DESCRIPTIVE: no test, and the control maximum is one person's value, so it is not
    a cut-off. Groups under MIN_CELL are suppressed; with too few controls there is
    nothing to compare against and the counts are None.

    With `extra` (a subset of the trials) a group's cell is also marked "hidden" when
    the participants the subset leaves out number 1 to MIN_CELL - 1: its range set
    beside the all-data range would give those few people's values away. The counts
    stay, they give no value. The rows passed in are not changed."""
    rs = [dict(r) for r in lm.select(rows, prefix, "question", extra)]
    full = None if extra is None else {m["key"]: m["groups"] for m in control_range(rows, prefix)}
    for r in rs:
        tip, twist = r.get(f"{prefix}_tip_locked_rms", _NAN), r.get(f"{prefix}_twist_locked_rms", _NAN)
        flex = r.get(f"{prefix}_flex_osc_rms", _NAN)
        both = math.hypot(tip, twist) if all(isinstance(v, (int, float)) for v in (tip, twist)) else _NAN
        r[f"{prefix}_locked_rms"] = both
        r[f"{prefix}_locked_pct"] = (100.0 * both / flex if isinstance(flex, (int, float))
                                     and math.isfinite(flex) and flex >= lm.MIN_FLEX_DEG else _NAN)
    out = []
    for key, label, nd in RANGE_MEASURES:
        parts = lm.participant_values(rs, f"{prefix}_{key}")
        if not parts:
            continue
        groups = lm.group_table(parts)
        ctl = sorted(p["value"] for p in parts if p["group"] == "control")
        above = {}
        for g, cell in groups.items():
            if g == "control" or cell["suppressed"] or len(ctl) < lm.MIN_CELL:
                above[g] = None
                continue
            vals = [p["value"] for p in parts if p["group"] == g]
            above[g] = {"max": sum(v > ctl[-1] for v in vals),
                        "second": sum(v > ctl[-2] for v in vals), "n": len(vals)}
        for g, cell in groups.items():
            left_out = (full or {}).get(key, {}).get(g, {}).get("n_participants", 0)                 - cell["n_participants"]
            cell["hidden"] = 0 < left_out < lm.MIN_CELL
        out.append({"key": key, "label": label, "nd": nd, "groups": groups, "above": above})
    return out


def _range_table(L: list, rows: list, prefix: str, extra=None) -> None:
    L += ["| Measure | control: min to max, median (n) | stroke | MS | stroke above the highest "
          "control (second highest) | MS above the highest control (second highest) |",
          "|---|---|---|---|---|---|"]

    def cell(c, nd):
        if not c:
            return "none"
        if c["suppressed"]:
            return f"n<{lm.MIN_CELL}"
        if c["hidden"]:
            return f"not shown ({c['n_participants']})"
        return (f"{_f(c['min'], nd)} to {_f(c['max'], nd)}, {_f(c['median'], nd)} "
                f"({c['n_participants']})")

    def count(m, g):
        a = m["above"].get(g)
        if g not in m["groups"]:
            return "none"
        return "not shown" if not a else f"{a['max']} of {a['n']} ({a['second']})"

    for m in control_range(rows, prefix, extra):
        L.append(f"| {m['label']} | " + " | ".join(cell(m["groups"].get(g), m["nd"]) for g in
                                                    ("control", "stroke", "MS"))
                 + f" | {count(m, 'stroke')} | {count(m, 'MS')} |")


def build_tables(rows: list) -> str:
    L = ["", "*Generated by `lateral_swing_components.py`. Aggregates only. No statistic is "
         f"shown for fewer than {lm.MIN_CELL} participants. Every number is a size: signs "
         "(left or right, inward or outward) are not resolved.*", ""]
    L += ["### C1. What the out-of-plane rotation is made of", "",
          "Share of the out-of-plane mean square (sideways tip and twist together), median "
          "over participants, set A. The slow and swing-locked parts and the remainder do "
          "not add to exactly 100 %: they are not fitted to be orthogonal.", "",
          "| Instrument | Participants | Tip, slow | Tip, swing-locked | Tip, unexplained | "
          "Twist, slow | Twist, swing-locked | Twist, unexplained |", "|---|---|---|---|---|---|---|---|"]
    for prefix, name in INSTRUMENTS:
        s = shares(rows, prefix)
        if s is None:
            L.append(f"| {name} | n<{lm.MIN_CELL} | | | | | | |")
            continue
        L.append(f"| {name} | {s['n']} | " + " | ".join(
            f"{100 * s[k]:.0f} %" for k in ("tip_slow", "tip_locked", "tip_noise", "twist_slow",
                                           "twist_locked", "twist_noise")) + " |")
    L += ["", "### C2. By group (participant values, set A)", "",
          "Cells are median (participants). Shift is the Hodges-Lehmann shift of control "
          "against MS with an approximate 95 % interval; delta is Cliff's delta. The last "
          "two columns are each group's offset from control after a straight-line "
          "adjustment for the participant's median recording date (95 % interval).", ""]
    for prefix, name in INSTRUMENTS:
        L += [f"**{name}**", "",
              "| Measure | control | stroke | MS | Kruskal-Wallis p | control vs MS: shift | "
              "Delta | p | Delta stroke vs MS | Spearman with date | MS offset, date-adjusted | "
              "stroke offset, date-adjusted |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for m in measure_rows(rows, prefix):
            nd, t = m["nd"], m["tests"]
            cm, sm = t["pairs"]["control vs MS"], t["pairs"]["stroke vs MS"]
            sh = cm["shift"]
            adj = m["adjusted"]

            def off(g):
                if not adj or g not in adj["offsets"]:
                    return "n/a"
                o = adj["offsets"][g]
                return f"{_f(o['estimate'], nd)} ({_f(o['lo'], nd)} to {_f(o['hi'], nd)})"
            L.append(
                f"| {m['label']} | " + " | ".join(_cell(m["groups"], g, nd) for g in lm.TEST_GROUPS)
                + f" | {_p(t['kruskal']['p']) if t['kruskal'] else 'n/a'} | "
                + (f"{_f(sh['shift'], nd)} ({_f(sh['lo'], nd)} to {_f(sh['hi'], nd)})" if sh else "n/a")
                + f" | {_f(cm['delta'])} | {_p(cm['p'])} | {_f(sm['delta'])} | "
                + (f"{_f(adj['spearman_x_y'])} (p {_p(adj['spearman_p'])})" if adj else "n/a")
                + f" | {off('MS')} | {off('stroke')} |")
        L.append("")
    L += ["### C3. The same, within the one period that has controls and MS (OptiTrack)", "",
          f"EXPLORATORY: trials recorded before {lm.PERIOD_BOUNDARY}, a boundary chosen after "
          "looking at the data.", "",
          "| Measure | control | MS | shift (95 % interval) | Delta | p |", "|---|---|---|---|---|---|"]
    early = measure_rows(rows, "opt", extra=lambda r: lm.period_of(r.get("date")) == "early")
    for m in early:
        if m["key"] not in HEADLINE:
            continue
        cm = m["tests"]["pairs"]["control vs MS"]
        sh = cm["shift"]
        L.append(f"| {m['label']} | {_cell(m['groups'], 'control', m['nd'])} | "
                 f"{_cell(m['groups'], 'MS', m['nd'])} | "
                 + (f"{_f(sh['shift'], m['nd'])} ({_f(sh['lo'], m['nd'])} to {_f(sh['hi'], m['nd'])})"
                    if sh else "not tested") + f" | {_f(cm['delta'])} | {_p(cm['p'])} |")
    L += ["", "### C4. How much the tip and twist split depends on the long axis", "",
          f"The long axis turned by {LONG_AXIS_SENSITIVITY_DEG:.0f} deg about the swing axis. "
          "Median over participants of the trial values, set A, all groups together.", "",
          "| Instrument | Participants | Tip RMS | Tip RMS, axis turned | Twist RMS | "
          "Twist RMS, axis turned |", "|---|---|---|---|---|---|"]
    for prefix, name in INSTRUMENTS:
        rs = lm.select(rows, prefix)
        vals = [lm.participant_values(rs, f"{prefix}_{k}") for k in
                ("tip_rms", "tip_rms_turned", "twist_rms", "twist_rms_turned")]
        if min(len(v) for v in vals) < lm.MIN_CELL:
            L.append(f"| {name} | n<{lm.MIN_CELL} | | | | |")
            continue
        L.append(f"| {name} | {len(vals[0])} | " + " | ".join(
            _f(np.median([p["value"] for p in v])) for v in vals) + " |")
    labels = {k: lab for k, lab, *_ in MEASURES}
    L += ["", "### C5. Phone against OptiTrack on the same trials", "",
          "Set A trials that both instruments measured. Trials of one person are not "
          "independent, so the correlation is descriptive.", "",
          "| Measure | Trials | Participants | OptiTrack median | Phone median | "
          "Spearman over trials |", "|---|---|---|---|---|---|"]
    for a in paired_agreement(rows):
        if "spearman" not in a:
            L.append(f"| {labels[a['key']]} | {a['n_trials']} | n<{lm.MIN_CELL} | | | |")
            continue
        L.append(f"| {labels[a['key']]} | {a['n_trials']} | {a['n_participants']} | "
                 f"{_f(a['opt_median'])} | {_f(a['imu_median'])} | {_f(a['spearman'])} |")
    L += ["", "### C6. Trials", "", "| Instrument | Outcome | Trials |", "|---|---|---|"]
    for prefix, name in INSTRUMENTS:
        counts: dict = {}
        for r in rows:
            s = r.get(f"{prefix}_status", "absent")
            if s == "ok":
                s = "used" if lm.kept(r, prefix) else "measured, kept out by the registry"
            counts[s] = counts.get(s, 0) + 1
        for s in sorted(counts, key=lambda k: (k != "used", k)):
            if s != "absent":
                L.append(f"| {name} | {s} | {counts[s]} |")
    L += ["", "### C7. The range seen in controls, and where the patients fall", "",
          "Participant values, set A. Descriptive: no test. The highest control is one "
          "person, so the count in brackets is what it would be against the second highest "
          "control. Patients swing less far, which raises every percentage of the flexion "
          "swing. The groups were recorded at different times (C2, Spearman with date), and "
          "nothing here is adjusted for that."]
    for prefix, name in INSTRUMENTS:
        L += ["", f"**{name}**", ""]
        _range_table(L, rows, prefix)
    L += ["", "**OptiTrack shank plate, recorded before the period boundary only**", "",
          f"A group's range is not shown where the recordings left out belong to fewer than "
          f"{lm.MIN_CELL} of its participants: set beside the table above it would give their "
          "values away. The counts are against the controls recorded in this period.", ""]
    _range_table(L, rows, "opt", lambda r: lm.period_of(r.get("date")) == "early")
    n_tests = sum((m["tests"]["kruskal"] is not None)
                  + sum(p["p"] is not None for p in m["tests"]["pairs"].values())
                  for prefix, _ in INSTRUMENTS for m in measure_rows(rows, prefix))
    L += ["", f"Tests in C2: {n_tests}, and more in C3. No correction for multiple "
          "comparisons is applied; read each p with that in mind.", ""]
    return "\n".join(L)


def write_report(path: str, block: str) -> None:
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if BEGIN not in text or END not in text:
        raise SystemExit(f"{path} has no {BEGIN} / {END} markers")
    head, rest = text.split(BEGIN, 1)
    tail = rest.split(END, 1)[1]
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(head + BEGIN + "\n" + block + "\n" + END + tail)


def main(argv=None) -> int:
    import batch_imu_vs_optitrack_rmse as batch

    out_dir = os.path.join(batch.BASE_DIR, "Model_Analysis_Outputs", "lateral_by_group")
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", help="markdown report whose generated block is rewritten")
    ap.add_argument("--per-trial-csv",
                    default=os.path.join(out_dir, "lateral_swing_components_trials.csv"),
                    help="local per-trial table; keep it out of the repository")
    ap.add_argument("--from-csv", action="store_true",
                    help="rebuild the tables from --per-trial-csv, measuring nothing")
    ap.add_argument("--limit", type=int, default=None, help="measure only the first N trials")
    a = ap.parse_args(argv)

    if a.from_csv:
        rows = lm.read_per_trial(a.per_trial_csv)
    else:
        import control_pt_score_distribution as cpd
        import pt_report_common as prc

        # Serial on purpose: the takes are large and the machine is small.
        rows, notes = cpd.discover()
        registry = prc.load_excluded_trials()
        rows = rows[:a.limit] if a.limit else rows
        for n, row in enumerate(rows):
            row["excluded_class"] = lm.exclusion_class(registry.get(row["trial_key"]))
            evaluate(row)
            print(f"\r{n + 1}/{len(rows)}", end="", file=sys.stderr, flush=True)
        print(f"\ndiscovery notes: {notes}", file=sys.stderr)
        lm.write_per_trial(a.per_trial_csv, rows)
        print(f"per-trial table (local): {a.per_trial_csv}")
    block = build_tables(rows)
    if a.report:
        write_report(a.report, block)
    else:
        print(block)
    return 0


if __name__ == "__main__":
    sys.exit(main())
