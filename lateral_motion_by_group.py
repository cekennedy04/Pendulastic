"""
lateral_motion_by_group.py
==========================
Does the out-of-plane tilt of the pendulum swing differ between the
participant groups?

Analysis only. Nothing here changes the scorer, the loaders, the Rust core or
the app; the module imports them and reads the recordings in place.

WHAT IS MEASURED. The rotation of the shank plate (OptiTrack) or of the phone
from its pose at release, over the swing. One fixed axis is fitted to that
rotation over the swing window (the swing axis). Then:

  tilt        how far the rotation carries the swing axis away from itself.
              Zero for a pure hinge, whatever the hinge's direction and
              however far it swings. It includes any static offset between
              the release pose and the rest pose that is not about the swing
              axis, and any movement of the plate or phone on the leg.
  residual    the part of the rotation vector no fixed axis explains
              ("hinge residual").
  flexion     the rotation about the swing axis: the swing's own size.

The PRIMARY measure is tilt RMS about the window-fitted axis. The earlier
measure (imu_optitrack_validation.optical_lateral: the axis fitted on the
whole take from the first tracked frame, tilt measured from the release pose)
is kept as a secondary row. It reads a pure hinge as tilted whenever the
first tracked pose differs from the release pose about another axis.

Instruments:
  opt   the OptiTrack shank plate, for EVERY OptiTrack take, paired or not.
  imu   the phone's replayed orientation, for every phone trial that loads.

Aggregation is trial -> leg-session median -> participant median -> group.
Every test is on participant values: trials of one person are not
independent.

Groups come from each participant's metadata.json through participant_paths;
no folder name is spelled here. excluded_trials.json is read from beside this
code. A trial it lists stays out only when the listed reason bears on the
movement or the take; trials listed for a label or calibration reason are
used (see exclusion_class). The full-registry set is reported beside it.

Per-trial output and the figure go to Model_Analysis_Outputs/ (git-ignored).
The repository is public; the report gets aggregates only, and no statistic
for a cell of fewer than MIN_CELL participants.

Usage:
    .venv/Scripts/python.exe lateral_motion_by_group.py \
        --report docs/reports/2026-11-30-lateral-motion-by-group.md
    # rebuild the tables and figure from the saved per-trial table:
    .venv/Scripts/python.exe lateral_motion_by_group.py --from-csv \
        --report docs/reports/2026-11-30-lateral-motion-by-group.md
"""
from __future__ import annotations

import argparse
import csv
import datetime
import math
import os
import re
import sys
from collections import Counter
from typing import Callable, Iterable, Optional

import numpy as np
from scipy import stats as sstats

INSTRUMENTS = (("opt", "OptiTrack shank plate"), ("imu", "phone"))
#: (row suffix, label, decimals, instruments that have it)
MEASURES = (
    ("tilt_rms", "tilt RMS, window axis (deg) [primary]", 2, ("opt", "imu")),
    ("tilt_peak", "tilt 99th percentile, window axis (deg)", 1, ("opt", "imu")),
    ("resid_rms", "hinge residual RMS (deg)", 2, ("opt", "imu")),
    ("take_tilt_rms", "tilt RMS, whole-take axis (deg) [earlier measure]", 2, ("opt",)),
    ("ratio_rms", "tilt RMS / flexion RMS", 3, ("opt", "imu")),
    ("ratio_peak", "tilt RMS / peak flexion", 3, ("opt", "imu")),
)
#: Swing size and other things that differ between trials.
SWING = (("flex_rms", "flexion RMS (deg)", 1),
         ("flex_peak", "peak flexion from release (deg)", 1),
         ("window_s", "length of the swing window (s)", 1),
         ("coverage", "share of frames with the plate tracked", 2))
GROUP_ORDER = ("control", "stroke", "MS", "ungrouped")
#: Groups that enter the tests; "ungrouped" has no diagnosis to compare.
TEST_GROUPS = ("control", "stroke", "MS")
PAIRS = (("control", "stroke"), ("control", "MS"), ("stroke", "MS"))
#: A swing whose flexion is under this is too small to divide by.
MIN_FLEX_DEG = 3.0
#: lateral_summary's own floor on samples inside the swing window.
MIN_SAMPLES = 10
#: No statistic is reported, and no test run, for fewer participants than this.
MIN_CELL = 3
#: EXPLORATORY. The reviewer of the first version of this report saw that the
#: groups were recorded at different times and split the recordings here. The
#: boundary was chosen after looking at the data, so the split is shown beside
#: a fit on the continuous recording date, which needs no boundary.
PERIOD_BOUNDARY = "2026-08-01"
PERIODS = ("early", "late")
BEGIN, END = "<!-- BEGIN GENERATED TABLES -->", "<!-- END GENERATED TABLES -->"


# ── per-trial measures (pure) ────────────────────────────────────────────────

_NAN = float("nan")
_EMPTY = {"tilt_rms": _NAN, "tilt_peak": _NAN, "resid_rms": _NAN, "flex_rms": _NAN,
          "flex_peak": _NAN, "ratio_rms": _NAN, "ratio_peak": _NAN}


def rotation_measures(rotvecs: np.ndarray, mask: np.ndarray) -> dict:
    """Tilt, hinge residual and flexion of one swing.

    `rotvecs` is the (n, 3) rotation vector of the segment from its pose at
    release, radians, NaN where untracked; `mask` selects the swing. The swing
    axis is the one fixed axis that explains most of the rotation over the
    masked samples, so nothing outside the window, and no pose before the
    release, enters the measure. Also returns the axis ("axis", None if none
    could be fitted) and the tilt series ("series").
    """
    import imu_optitrack_validation as v

    rv = np.asarray(rotvecs, float)
    ok = np.asarray(mask, bool) & np.isfinite(rv).all(axis=1)
    out = dict(_EMPTY, n_samples=int(ok.sum()), axis=None, series=None)
    if ok.sum() < MIN_SAMPLES:
        return out
    try:
        axis, share = v.principal_axis(rv[ok])
    except ValueError:
        return out
    series = v.axis_tilt_deg(rv, axis)
    tilt = series[ok]
    along = rv[ok] @ axis
    flex = np.degrees(along)
    perp = np.degrees(np.linalg.norm(rv[ok] - np.outer(along, axis), axis=1))
    tilt_rms = float(np.sqrt(np.mean(tilt ** 2)))
    flex_rms = float(np.sqrt(np.mean(flex ** 2)))
    flex_peak = float(np.max(np.abs(flex)))
    out.update(
        tilt_rms=tilt_rms, tilt_peak=float(np.percentile(np.abs(tilt), 99.0)),
        resid_rms=float(np.sqrt(np.mean(perp ** 2))),
        flex_rms=flex_rms, flex_peak=flex_peak,
        ratio_rms=tilt_rms / flex_rms if flex_rms >= MIN_FLEX_DEG else _NAN,
        ratio_peak=tilt_rms / flex_peak if flex_peak >= MIN_FLEX_DEG else _NAN,
        axis_share=float(share), axis=axis, series=series)
    return out


# ── which registry exclusions bear on this question (pure) ───────────────────

#: class -> what the report calls it
EXCLUSION_LABELS = {
    "movement_or_take": "listed: the movement or the take itself (kept out)",
    "optical_only": "listed: no usable optical take (kept out of OptiTrack, used for the phone)",
    "label_only": "listed for a label or calibration reason only (used)",
}


_REASON_SHORT = {"movement_or_take": "the movement or the take itself",
                 "optical_only": "no usable optical take",
                 "label_only": "a label or calibration reason only"}


def exclusion_class(reason: Optional[str]) -> str:
    """Why excluded_trials.json lists a trial, as it bears on tilt.

    "" for a trial that is not listed. "label_only": the reason is about a
    clinical grade or a calibration group, not about the swing. "optical_only":
    the optical take is missing, cannot be loaded or lost the plate; the phone
    recording of the same trial is unaffected. Everything else, including any
    reason this does not recognise, is "movement_or_take" and stays out.
    """
    if not reason:
        return ""
    low = str(reason).lower()
    if "mas record" in low or "calibration group" in low:
        return "label_only"
    if any(s in low for s in ("errored out", "cannot be loaded", "no optical reference",
                              "outside camera coverage")):
        return "optical_only"
    return "movement_or_take"


def kept(row: dict, prefix: str, registry: str = "question") -> bool:
    """Whether a trial enters the analysis for one instrument. `registry` is
    "question" (the question-specific rule above), "full" (every listed trial
    stays out) or "none" (nothing is kept out)."""
    cls = row.get("excluded_class") or ""
    if registry == "none" or not cls:
        return True
    if registry == "full":
        return False
    return cls == "label_only" or (cls == "optical_only" and prefix == "imu")


def usable(row: dict, prefix: str) -> bool:
    return row.get(f"{prefix}_status") == "ok"


# ── recording date (pure) ────────────────────────────────────────────────────

def period_of(date: Optional[str], boundary: str = PERIOD_BOUNDARY) -> str:
    """"early" before the boundary date, "late" on or after it, "" if the
    trial has no date or one that is not an ISO date (it used to count as
    "late")."""
    try:
        day = datetime.date.fromisoformat(str(date)[:10])
    except (TypeError, ValueError):
        return ""
    return "early" if day < datetime.date.fromisoformat(boundary) else "late"


def day_number(date: Optional[str]) -> float:
    """Days since 2026-01-01, NaN without a date."""
    try:
        d = datetime.date.fromisoformat(str(date)[:10])
    except (TypeError, ValueError):
        return _NAN
    return float((d - datetime.date(2026, 1, 1)).days)


def with_dates(rows: list) -> list:
    """Copies of the rows carrying `period`, `day` and `late` (0/1)."""
    out = []
    for r in rows:
        p = period_of(r.get("date"))
        out.append(dict(r, period=p, day=day_number(r.get("date")),
                        late=_NAN if not p else float(p == "late")))
    return out


# ── aggregation (pure) ───────────────────────────────────────────────────────

def _finite(values: Iterable) -> np.ndarray:
    out = []
    for x in values:
        try:
            x = float(x)
        except (TypeError, ValueError):
            continue
        if math.isfinite(x):
            out.append(x)
    return np.asarray(out, float)


def participant_values(rows: list, key: str, how: str = "median") -> list:
    """One value per participant for `key`: the median over that person's
    leg-sessions of the leg-session's median over its trials (`how="mean"`:
    the plain mean over the person's trials, for shares). A trial with no
    finite value does not count; a participant with none is left out.

    Each entry: pid, group, value, n_trials, n_leg_sessions, n_legs.
    """
    people: dict = {}
    for r in rows:
        v = _finite([r.get(key)])
        if len(v) == 0 or not r.get("leg_key"):
            continue
        p = people.setdefault(r["pid"], {"group": r["group"], "sessions": {}, "legs": set()})
        p["sessions"].setdefault(r["leg_key"], []).append(float(v[0]))
        p["legs"].add(r.get("leg"))
    out = []
    for pid, p in people.items():
        if how == "mean":
            value = float(np.mean([x for v in p["sessions"].values() for x in v]))
        else:
            value = float(np.median([float(np.median(v)) for v in p["sessions"].values()]))
        out.append({"pid": pid, "group": p["group"], "value": value,
                    "n_trials": int(sum(len(v) for v in p["sessions"].values())),
                    "n_leg_sessions": len(p["sessions"]), "n_legs": len(p["legs"])})
    return out


def describe(values: Iterable) -> Optional[dict]:
    v = _finite(values)
    if len(v) == 0:
        return None
    q1, med, q3 = np.percentile(v, [25, 50, 75])
    return {"n": int(len(v)), "median": float(med), "q1": float(q1), "q3": float(q3),
            "min": float(v.min()), "max": float(v.max())}


def group_table(parts: list) -> dict:
    """{group: counts and the distribution of the participant values}. A group
    of fewer than MIN_CELL participants carries its counts and "suppressed":
    True, and no statistic."""
    out = {}
    for g in sorted({p["group"] for p in parts}, key=_group_rank):
        ps = [p for p in parts if p["group"] == g]
        cell = {"n_participants": len(ps),
                "n_legs": sum(p["n_legs"] for p in ps),
                "n_leg_sessions": sum(p["n_leg_sessions"] for p in ps),
                "n_trials": sum(p["n_trials"] for p in ps),
                "suppressed": len(ps) < MIN_CELL}
        if not cell["suppressed"]:
            cell.update(describe(p["value"] for p in ps))
        out[g] = cell
    return out


def _group_rank(g: str) -> int:
    return GROUP_ORDER.index(g) if g in GROUP_ORDER else len(GROUP_ORDER)


# ── tests (pure) ─────────────────────────────────────────────────────────────

def cliffs_delta(a: Iterable, b: Iterable) -> float:
    """P(a > b) - P(a < b) over all pairs: +1 when every a is above every b,
    0 when neither tends to be larger. Equal to the rank-biserial correlation
    of the Mann-Whitney test."""
    a, b = _finite(a), _finite(b)
    if len(a) == 0 or len(b) == 0:
        return _NAN
    diff = a[:, None] - b[None, :]
    return float((np.sum(diff > 0) - np.sum(diff < 0)) / diff.size)


def detectable_shift_sd(n1: int, n2: int, alpha: float = 0.05, power: float = 0.8) -> float:
    """The shift between two groups, in within-group SDs, that a two-sided
    Mann-Whitney test of these sizes finds with the given power (normal
    approximation, asymptotic efficiency 3/pi against the t test)."""
    if n1 < 1 or n2 < 1:
        return _NAN
    z = sstats.norm.ppf(1 - alpha / 2) + sstats.norm.ppf(power)
    return float(z * math.sqrt((1.0 / n1 + 1.0 / n2) / (3.0 / math.pi)))


def hl_shift(a: Iterable, b: Iterable) -> Optional[dict]:
    """Hodges-Lehmann shift of a against b (the median of all pairwise
    differences) with an approximate distribution-free 95 % interval."""
    a, b = _finite(a), _finite(b)
    if len(a) == 0 or len(b) == 0:
        return None
    d = np.sort((a[:, None] - b[None, :]).ravel())
    n = len(d)
    c = n / 2.0 - 1.959964 * math.sqrt(n * (len(a) + len(b) + 1) / 12.0)
    c = max(1, int(round(c)))
    return {"shift": float(np.median(d)), "lo": float(d[c - 1]), "hi": float(d[n - c])}


def pairwise_test(a: Iterable, b: Iterable) -> dict:
    """Two-sided Mann-Whitney on two sets of participant values, with Cliff's
    delta (a against b), the Hodges-Lehmann shift and its interval, the
    smallest p these sizes can produce at all, and the detectable shift.
    Nothing but the sizes is reported when either set is under MIN_CELL."""
    a, b = _finite(a), _finite(b)
    out = {"n_a": int(len(a)), "n_b": int(len(b)), "U": None, "p": None, "delta": None,
           "shift": None, "min_p": None,
           "detectable_sd": detectable_shift_sd(len(a), len(b))}
    if len(a) >= MIN_CELL and len(b) >= MIN_CELL:
        u, p = sstats.mannwhitneyu(a, b, alternative="two-sided")
        out.update(U=float(u), p=float(p), delta=cliffs_delta(a, b), shift=hl_shift(a, b),
                   min_p=min(1.0, 2.0 / math.comb(len(a) + len(b), len(a))))
    return out


def group_tests(parts: list) -> dict:
    """Kruskal-Wallis over TEST_GROUPS and the three pairwise comparisons, on
    participant values. A group under MIN_CELL participants is left out of
    Kruskal-Wallis and its pairs are not tested."""
    by = {g: [p["value"] for p in parts if p["group"] == g] for g in TEST_GROUPS}
    out = {"n": {g: len(v) for g, v in by.items()}, "kruskal": None, "pairs": {}}
    samples = [v for v in by.values() if len(v) >= MIN_CELL]
    if len(samples) >= 2 and len({x for s in samples for x in s}) > 1:
        h, p = sstats.kruskal(*samples)
        out["kruskal"] = {"groups": len(samples), "H": float(h), "p": float(p)}
    for a, b in PAIRS:
        out["pairs"][f"{a} vs {b}"] = pairwise_test(by[a], by[b])
    return out


def adjusted_comparison(parts_y: list, parts_x: list, reference: str = "control") -> Optional[dict]:
    """A measure against one covariate with group as a factor, on participants.

    Ordinary least squares, y = b0 + slope * x + one offset per non-reference
    group. Returns the slope, each group's offset from the reference AT AN
    EQUAL VALUE OF THE COVARIATE (with a 95 % interval and p), and the F test
    for the group factor as a whole. Groups under MIN_CELL are left out; None
    when the reference group is one of them or the fit is not possible.
    """
    x_of = {p["pid"]: p["value"] for p in parts_x}
    rows = [(p["value"], x_of[p["pid"]], p["group"]) for p in parts_y
            if p["pid"] in x_of and p["group"] in TEST_GROUPS]
    counts = Counter(g for _, _, g in rows)
    groups = [g for g in TEST_GROUPS if counts[g] >= MIN_CELL]
    if reference not in groups or len(groups) < 2:
        return None
    rows = [r for r in rows if r[2] in groups]
    others = [g for g in groups if g != reference]
    y = np.array([r[0] for r in rows])
    x = np.array([r[1] for r in rows])
    full = np.column_stack([np.ones(len(y)), x] + [[float(r[2] == g) for r in rows] for g in others])
    dof = len(y) - full.shape[1]
    if dof < 1 or np.ptp(x) == 0 or np.linalg.matrix_rank(full) < full.shape[1]:
        return None
    beta, *_ = np.linalg.lstsq(full, y, rcond=None)
    rss = float(np.sum((y - full @ beta) ** 2))
    cov = rss / dof * np.linalg.inv(full.T @ full)
    se = np.sqrt(np.diag(cov))
    tcrit = float(sstats.t.ppf(0.975, dof))

    def term(i):
        t = beta[i] / se[i] if se[i] > 0 else _NAN
        return {"estimate": float(beta[i]), "lo": float(beta[i] - tcrit * se[i]),
                "hi": float(beta[i] + tcrit * se[i]),
                "p": float(2 * sstats.t.sf(abs(t), dof)) if math.isfinite(t) else None}

    reduced = full[:, :2]
    b0, *_ = np.linalg.lstsq(reduced, y, rcond=None)
    rss0 = float(np.sum((y - reduced @ b0) ** 2))
    k = len(others)
    f = ((rss0 - rss) / k) / (rss / dof) if rss > 0 else float("inf")
    rho, p_rho = sstats.spearmanr(x, y)
    return {"n": int(len(y)), "dof": int(dof), "reference": reference,
            "n_by_group": {g: int(counts[g]) for g in groups},
            "slope": term(1),
            "offsets": {g: term(2 + i) for i, g in enumerate(others)},
            "group_F": float(f), "group_p": float(sstats.f.sf(f, k, dof)),
            "spearman_x_y": float(rho), "spearman_p": float(p_rho)}


def unadjusted_offsets(parts: list, reference: str = "control") -> dict:
    """Difference of group MEANS from the reference: what the offsets of
    adjusted_comparison are to be compared with."""
    by = {g: [p["value"] for p in parts if p["group"] == g] for g in TEST_GROUPS}
    if len(by[reference]) < MIN_CELL:
        return {}
    return {g: float(np.mean(v) - np.mean(by[reference])) for g, v in by.items()
            if g != reference and len(v) >= MIN_CELL}


def leave_one_out(a: Iterable, b: Iterable) -> Optional[dict]:
    """The range of the Mann-Whitney p when any one participant is removed
    from either group. None if a group would fall under MIN_CELL."""
    a, b = list(_finite(a)), list(_finite(b))
    if len(a) <= MIN_CELL or len(b) <= MIN_CELL:
        return None
    ps = [sstats.mannwhitneyu(a[:i] + a[i + 1:], b, alternative="two-sided")[1]
          for i in range(len(a))]
    ps += [sstats.mannwhitneyu(a, b[:i] + b[i + 1:], alternative="two-sided")[1]
           for i in range(len(b))]
    return {"min": float(min(ps)), "max": float(max(ps)), "n": len(ps)}


# ── analysis sets (pure) ─────────────────────────────────────────────────────

#: (name, registry rule, extra row filter)
SETS: tuple = (
    ("A. question-specific exclusions (primary)", "question", lambda r: True),
    ("B. every registry-listed trial kept out", "full", lambda r: True),
    ("A, baseline conditions only", "question", lambda r: bool(r.get("baseline"))),
    ("A, no loader quality flag", "question", lambda r: not r.get("opt_flags")),
    ("A, recorded before the period boundary", "question",
     lambda r: period_of(r.get("date")) == "early"),
    ("nothing kept out", "none", lambda r: True),
)


def select(rows: list, prefix: str, registry: str = "question",
           extra: Optional[Callable] = None) -> list:
    return [r for r in rows if usable(r, prefix) and kept(r, prefix, registry)
            and (extra is None or extra(r))]


def analyse(rows: list, prefix: str, registry: str = "question",
            extra: Optional[Callable] = None) -> dict:
    """Group tables and tests for one instrument on one set of trials."""
    rs = select(rows, prefix, registry, extra)
    keys = [m for m, _l, _nd, inst in MEASURES if prefix in inst]
    parts = {m: participant_values(rs, f"{prefix}_{m}") for m in keys}
    swing = {m: participant_values(rs, f"{prefix}_{m}") for m, *_ in SWING}
    return {"n_trials": len(rs), "rows": rs,
            "groups": {m: group_table(parts[m]) for m in parts},
            "tests": {m: group_tests(parts[m]) for m in parts},
            "swing_groups": {m: group_table(swing[m]) for m in swing},
            "swing_tests": {m: group_tests(swing[m]) for m in swing},
            "participants": parts, "swing": swing}


def accounting(rows: list, prefix: str) -> dict:
    """{group: Counter of outcomes} for one instrument. Whether a recording
    could be measured and whether the registry lists it are separate facts:
    a recording that could not be measured is counted as that, with its
    reason, whatever the registry says."""
    out: dict = {}
    for r in rows:
        status = r.get(f"{prefix}_status", "absent")
        if status == "absent":
            continue
        if status != "ok":
            outcome = "not measurable: " + status.replace("dropped: ", "")
        elif kept(r, prefix, "question"):
            outcome = ("used" if not r.get("excluded_class")
                       else "used, " + EXCLUSION_LABELS[r["excluded_class"]].split(" (")[0])
        else:
            outcome = "measured, kept out, " + EXCLUSION_LABELS[r["excluded_class"]].split(" (")[0]
        out.setdefault(r["group"], Counter())[outcome] += 1
    return out


def period_counts(rows: list) -> dict:
    """{group: {period: {"trials", "participants"}, "only": {period: n}}}:
    trials and participants per recording period, and how many participants
    were recorded in that period alone."""
    out: dict = {}
    for g in sorted({r["group"] for r in rows}, key=_group_rank):
        rs = [r for r in rows if r["group"] == g]
        per = {p: {"trials": sum(1 for r in rs if period_of(r.get("date")) == p),
                   "participants": len({r["pid"] for r in rs if period_of(r.get("date")) == p})}
               for p in PERIODS}
        seen = {}
        for r in rs:
            p = period_of(r.get("date"))
            if p:
                seen.setdefault(r["pid"], set()).add(p)
        per["only"] = {p: sum(1 for s in seen.values() if s == {p}) for p in PERIODS}
        per["undated"] = sum(1 for r in rs if not period_of(r.get("date")))
        out[g] = per
    return out


# ── the corpus (reads recordings; not exercised by the tests) ────────────────

def _drop_reason(exc: Exception) -> str:
    """Why a trial gave no measure, as a short class with no file name in it."""
    msg = str(exc).lower()
    if "no swing found" in msg:
        return "dropped: no swing found"
    if "never zeroed" in msg:
        return "dropped: phone never zeroed (no release found)"
    if "unreadable" in msg:
        return "dropped: unreadable phone file"
    return f"dropped: could not be loaded ({type(exc).__name__})"


_CAPTURE_RE = re.compile(r"Capture Start Time,(\d{4}-\d{2}-\d{2})")


def recording_date(row: dict) -> str:
    """ISO date of the recording: the OptiTrack take's own Capture Start Time
    where there is a take, otherwise the phone file's modification date."""
    path = row.get("optitrack_path")
    if path:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                m = _CAPTURE_RE.search(fh.readline())
            if m:
                return m.group(1)
        except OSError:
            pass
    phone = (row.get("phone") or {}).get("imu")
    try:
        return datetime.date.fromtimestamp(os.path.getmtime(phone or path)).isoformat()
    except (OSError, TypeError):
        return ""


def measure_optical(path: str) -> dict:
    """The shank plate over the swing, from the pose at release. The window
    is optical_lateral's; the primary measures use the axis fitted on that
    window, the take_* ones are optical_lateral's own (whole-take axis)."""
    import imu_optitrack_validation as v

    opt = v.optical_curves(path)
    lat = v.optical_lateral(opt)
    t, win = opt["t"], lat["window"]
    rv = v.plate_rotvecs(opt["triangle"], ref_index=int(np.searchsorted(t, win[0])))
    out = rotation_measures(rv, (t >= win[0]) & (t <= win[1]))
    axis = out.pop("axis")
    out.pop("series")
    out.update(take_tilt_rms=lat["rms"], take_tilt_peak=lat["peak"],
               flags="|".join(opt["flags"]), coverage=opt["coverage"],
               window_s=win[1] - win[0])
    if axis is not None:
        out["axis_gap_deg"] = float(np.degrees(np.arccos(
            min(1.0, abs(float(axis @ opt["axis"]) / float(np.linalg.norm(opt["axis"])))))))
    return out


def measure_phone(components: dict) -> dict:
    """The same quantities from the phone's replayed orientation. imu_lateral
    already fits its axis on the swing window; its tilt is kept beside ours
    as a check that the two agree."""
    import imu_optitrack_validation as v

    imu = v.imu_curves(components)
    imu["t_ticks"] = imu["t"]
    lat = v.imu_lateral(imu)
    t, win = imu["t"], lat["window"]
    rv = v.imu_rotvecs(imu["quats"], imu["q_zero"])
    out = rotation_measures(rv, (t >= win[0]) & (t <= win[1]))
    out.pop("axis")
    out.pop("series")
    out.update(lateral_rms=lat["tilt_rms"], elev_rms=lat.get("elev_rms", _NAN),
               window_s=win[1] - win[0])
    return out


def evaluate(row: dict) -> dict:
    """Measure whatever the trial has. Never raises."""
    row["date"] = recording_date(row)
    for prefix, source, fn in (("opt", row.get("optitrack_path"), measure_optical),
                               ("imu", row.get("phone"), measure_phone)):
        if not source:
            row[f"{prefix}_status"] = "absent"
            continue
        try:
            res = fn(source)
        except Exception as exc:                        # noqa: BLE001
            row[f"{prefix}_status"] = _drop_reason(exc)
            continue
        for k, val in res.items():
            row[f"{prefix}_{k}"] = val
        row[f"{prefix}_status"] = ("ok" if math.isfinite(res["tilt_rms"])
                                   else "dropped: too few tracked samples in the swing")
    return row


def registry_info() -> dict:
    """Which excluded_trials.json was read, and whether the copy beside the
    recordings (if it is a different file) agrees with it."""
    import json

    import batch_imu_vs_optitrack_rmse as batch
    import pt_report_common as prc

    used = prc.load_excluded_trials()
    info = {"entries": len(used), "beside_code": os.path.dirname(os.path.abspath(
        prc.EXCLUDED_TRIALS_PATH)) == os.path.dirname(os.path.abspath(__file__)),
        "other_copy_entries": None, "other_copy_same": None,
        "classes": dict(Counter(exclusion_class(v) for v in used.values()))}
    other = os.path.join(batch.BASE_DIR, "excluded_trials.json")
    if os.path.exists(other) and not os.path.samefile(other, prc.EXCLUDED_TRIALS_PATH):
        try:
            with open(other, encoding="utf-8") as fh:
                data = json.load(fh)
            info.update(other_copy_entries=len(data), other_copy_same=set(data) == set(used))
        except (OSError, ValueError):
            pass
    return info


def cohort_meta() -> dict:
    """Aggregate facts about who is in the metadata: participants per group
    and per recorded diagnosis, which optional fields exist, and which
    exclusion registry was read."""
    import json

    import batch_imu_vs_optitrack_rmse as batch
    import imu_optitrack_validation as v
    import participant_paths

    groups, diagnoses, fields, no_meta = Counter(), Counter(), Counter(), 0
    for pid, _name, full in participant_paths.iter_participant_dirs(batch.REC_ROOT):
        try:
            with open(os.path.join(full, "metadata.json"), encoding="utf-8") as fh:
                meta = json.load(fh)
        except (OSError, ValueError):
            no_meta += 1
            continue
        groups[v.group_of(pid)] += 1
        diagnoses[str(meta.get("diagnosis") or "(none recorded)")] += 1
        fields.update(meta.keys())
    side_fields = sorted(k for k in fields
                         if any(s in k.lower() for s in ("affect", "paretic", "side", "dominan")))
    return {"groups": dict(groups), "diagnoses": dict(diagnoses), "no_metadata": no_meta,
            "side_fields": side_fields, "registry": registry_info(),
            "sci_like": sorted(d for d in diagnoses
                               if "sci" in d.lower() or "spinal" in d.lower())}


# ── per-trial table ──────────────────────────────────────────────────────────

_BOOL_FIELDS = ("baseline", "excluded")
_LEAD_FIELDS = ("trial_key", "pid", "group", "leg", "condition", "leg_key", "date",
                "excluded_class")
_TEXT_FIELDS = _LEAD_FIELDS + ("opt_status", "imu_status", "opt_flags")


def write_per_trial(path: str, rows: list) -> None:
    skip = {"phone", "optitrack_path"}
    fields = list(_LEAD_FIELDS) + list(_BOOL_FIELDS) + sorted(
        {k for r in rows for k in r} - skip - set(_LEAD_FIELDS) - set(_BOOL_FIELDS))
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def read_per_trial(path: str) -> list:
    rows = []
    with open(path, newline="", encoding="utf-8") as fh:
        for raw in csv.DictReader(fh):
            row = {}
            for k, val in raw.items():
                if k in _BOOL_FIELDS:
                    row[k] = val == "True"
                elif k in _TEXT_FIELDS:
                    row[k] = val
                elif val != "":
                    row[k] = float(val)
            rows.append(row)
    return rows


# ── report ───────────────────────────────────────────────────────────────────

def _f(x, nd=1) -> str:
    return "n/a" if x is None or not math.isfinite(x) else f"{x:.{nd}f}"


def _p(x) -> str:
    if x is None or not math.isfinite(x):
        return "n/a"
    return "<0.001" if x < 0.001 else f"{x:.3f}"


def _n(n: int) -> str:
    """A count of participants, never an exact 1 or 2."""
    return str(n) if n == 0 or n >= MIN_CELL else f"<{MIN_CELL}"


def _groups_in(*tables) -> list:
    return sorted({g for t in tables for g in t}, key=_group_rank)


def _cell(table: dict, g: str, nd: int) -> str:
    if g not in table:
        return "none"
    d = table[g]
    return f"n<{MIN_CELL}" if d["suppressed"] else f"{_f(d['median'], nd)} ({d['n_participants']})"


def _shift(pr: dict, nd: int) -> str:
    s = pr.get("shift")
    return "n/a" if not s else f"{_f(s['shift'], nd)} ({_f(s['lo'], nd)} to {_f(s['hi'], nd)})"


def _group_rows(label: str, table: dict, nd: int) -> list:
    out = []
    for g in _groups_in(table):
        d = table[g]
        if d["suppressed"]:
            out.append(f"| {label} | {g} | <{MIN_CELL} | | | | not shown (fewer than "
                       f"{MIN_CELL} participants) | | |")
            continue
        out.append(f"| {label} | {g} | {d['n_participants']} | {d['n_legs']} | {d['n_leg_sessions']} "
                   f"| {d['n_trials']} | {_f(d['median'], nd)} | {_f(d['q1'], nd)} to {_f(d['q3'], nd)} "
                   f"| {_f(d['min'], nd)} to {_f(d['max'], nd)} |")
    return out


def _test_rows(label: str, t: dict, nd: int) -> tuple:
    """(lines, number of tests actually run)."""
    kw, n = t["kruskal"], 0
    lines = [f"| {label} | Kruskal-Wallis | " + " / ".join(_n(t["n"][g]) for g in TEST_GROUPS)
             + " | | | " + (f"{_p(kw['p'])} (H={_f(kw['H'], 2)}, {kw['groups']} groups)"
                            if kw else "not testable") + " | | |"]
    n += 1 if kw else 0
    for name, pr in t["pairs"].items():
        if pr["p"] is None:
            lines.append(f"| {label} | {name} | {_n(pr['n_a'])} vs {_n(pr['n_b'])} | not tested "
                         f"(a group has fewer than {MIN_CELL}) | | | | |")
            continue
        n += 1
        lines.append(f"| {label} | {name} | {pr['n_a']} vs {pr['n_b']} | {_shift(pr, nd)} "
                     f"| {_f(pr['delta'], 2)} | {_p(pr['p'])} | {_p(pr['min_p'])} "
                     f"| {_f(pr['detectable_sd'], 2)} |")
    return lines, n


def _adjusted_rows(label: str, a: Optional[dict], raw: dict, nd: int = 2) -> list:
    if a is None:
        return [f"| {label} | not fitted (too few participants, or the covariate does not vary) "
                "| | | | | | |"]
    ns = " / ".join(_n(a["n_by_group"].get(g, 0)) for g in TEST_GROUPS)
    return [f"| {label} | {ns} | {_f(a['spearman_x_y'], 2)} (p {_p(a['spearman_p'])}) | {g} "
            f"| {_f(raw.get(g), nd)} | {_f(o['estimate'], nd)} ({_f(o['lo'], nd)} to {_f(o['hi'], nd)}) "
            f"| {_p(o['p'])} | {_p(a['group_p'])} |" for g, o in a["offsets"].items()]


def build_tables(rows: list, meta: dict) -> str:
    rows = with_dates(rows)
    L = [BEGIN, "", "*Generated by `lateral_motion_by_group.py`. Aggregates only. No statistic "
         f"is shown for fewer than {MIN_CELL} participants.*", ""]
    res = {prefix: analyse(rows, prefix) for prefix, _ in INSTRUMENTS}
    n_tests = 0

    # ── who and what ──
    L += ["### G1. Groups in the metadata", "",
          "| Group | Participants with metadata |", "|---|---|"]
    L += [f"| {g} | {meta['groups'][g]} |" for g in _groups_in(meta["groups"])]
    L += ["", "Diagnosis as recorded: "
          + "; ".join(f"\"{d}\" {n}" for d, n in sorted(meta["diagnoses"].items())) + ".",
          f"Participant folders with no metadata file: {meta['no_metadata']}.",
          "A diagnosis naming spinal cord injury (SCI): "
          + (", ".join(meta["sci_like"]) if meta["sci_like"] else "none recorded") + ".",
          "A metadata field for the affected side: "
          + (", ".join(meta["side_fields"]) if meta["side_fields"] else "none recorded") + ".", ""]

    reg = meta.get("registry") or {}
    L += ["### G2. Trial accounting", ""]
    if reg:
        L += [f"`excluded_trials.json`: {reg['entries']} entries, read from "
              + ("beside this code" if reg["beside_code"] else "a location other than this code")
              + ". By reason: "
              + "; ".join(f"{_REASON_SHORT[c]} {n}"
                          for c, n in sorted(reg["classes"].items()) if c) + "."]
        if reg["other_copy_entries"] is not None:
            L += [f"The copy beside the recordings has {reg['other_copy_entries']} entries and "
                  + ("lists the same trials." if reg["other_copy_same"] else
                     "does NOT list the same trials; it was not used.")]
        L += [""]
    for prefix, label in INSTRUMENTS:
        acc = accounting(rows, prefix)
        outcomes = sorted({s for c in acc.values() for s in c},
                          key=lambda s: (not s.startswith("used"), s))
        groups = _groups_in(acc)
        L += [f"**{label}** (trials)", "", "| Outcome | " + " | ".join(groups) + " | all |",
              "|---|" + "---|" * (len(groups) + 1)]
        L += ["| recordings found | " + " | ".join(str(sum(acc[g].values())) for g in groups)
              + f" | {sum(sum(c.values()) for c in acc.values())} |"]
        for s in outcomes:
            L += [f"| {s} | " + " | ".join(str(acc[g][s]) for g in groups)
                  + f" | {sum(c[s] for c in acc.values())} |"]
        listed_unmeasurable = sum(1 for r in rows if r.get(f"{prefix}_status", "absent")
                                  not in ("ok", "absent") and r.get("excluded_class"))
        L += ["", f"Of the recordings that could not be measured, {listed_unmeasurable} are also "
              "listed in the registry.", ""]

    # ── main tables ──
    L += ["### G3. By group (participant values, set A)", "",
          "Each participant counts once: the median over their leg-sessions of the "
          "leg-session medians.", ""]
    for prefix, label in INSTRUMENTS:
        L += [f"**{label}**", "",
              "| Measure | Group | Participants | Legs | Leg-sessions | Trials | Median | IQR | Range |",
              "|---|---|---|---|---|---|---|---|---|"]
        for m, mlabel, nd, inst in MEASURES:
            if prefix in inst:
                L += _group_rows(mlabel, res[prefix]["groups"][m], nd)
        L += [""]

    L += ["### G4. Tests (participant values, set A)", "",
          "Kruskal-Wallis across the groups with enough participants; then two-sided "
          "Mann-Whitney for each pair. Shift is the Hodges-Lehmann shift of the first group "
          "against the second with an approximate 95 % interval. Delta is Cliff's delta (+1: "
          "every participant of the first is above every participant of the second; 0: no "
          "tendency). \"Smallest p\" is the lowest p these two group sizes can give. "
          "\"Detectable\" is the shift, in within-group SDs, a test of this size finds 80 % of "
          "the time.", ""]
    for prefix, label in INSTRUMENTS:
        L += [f"**{label}**", "",
              "| Measure | Comparison | n | Shift (95 % interval) | Delta | p | Smallest p | Detectable (SD) |",
              "|---|---|---|---|---|---|---|---|"]
        for m, mlabel, nd, inst in MEASURES:
            if prefix in inst:
                lines, n = _test_rows(mlabel.split(" [")[0], res[prefix]["tests"][m], nd)
                L += lines
                n_tests += n
        L += [""]

    # ── swing size ──
    L += ["### G5. Swing size and other differences between the groups (OptiTrack, set A)", "",
          "| Quantity | control | stroke | MS | CV across participants | Kruskal-Wallis p "
          "| control vs stroke p | control vs MS p | Spearman with tilt RMS |",
          "|---|---|---|---|---|---|---|---|---|"]
    tilt = res["opt"]["participants"]["tilt_rms"]
    tilt_of = {p["pid"]: p["value"] for p in tilt}
    for m, mlabel, nd in SWING:
        parts, t = res["opt"]["swing"][m], res["opt"]["swing_tests"][m]
        vals = np.array([p["value"] for p in parts])
        cv = float(np.std(vals, ddof=1) / np.mean(vals)) if len(vals) > 2 and np.mean(vals) else _NAN
        pair = [p for p in parts if p["pid"] in tilt_of]
        rho = sstats.spearmanr([p["value"] for p in pair], [tilt_of[p["pid"]] for p in pair]) \
            if len(pair) >= 5 else (_NAN, _NAN)
        n_tests += (1 if t["kruskal"] else 0) + sum(
            1 for k in ("control vs stroke", "control vs MS") if t["pairs"][k]["p"] is not None)
        L += [f"| {mlabel} | " + " | ".join(_cell(res["opt"]["swing_groups"][m], g, nd)
                                            for g in TEST_GROUPS)
              + f" | {_f(cv, 2)} | {_p(t['kruskal']['p']) if t['kruskal'] else 'n/a'} "
              f"| {_p(t['pairs']['control vs stroke']['p'])} | {_p(t['pairs']['control vs MS']['p'])} "
              f"| {_f(rho[0], 2)} (p {_p(rho[1])}) |"]
    L += ["", "Cells are median (participants).", ""]

    # ── recording period ──
    opt_rows = res["opt"]["rows"]
    pc = period_counts(opt_rows)
    L += ["### G6. When the recordings were made (OptiTrack, set A)", "",
          f"EXPLORATORY. \"Early\" is before {PERIOD_BOUNDARY}, \"late\" on or after it. The "
          "boundary was chosen after looking at the data. The date is the take's own Capture "
          "Start Time.", "",
          "| Group | Trials early | Trials late | Participants early | Participants late "
          "| Recorded early only | Recorded late only |", "|---|---|---|---|---|---|---|"]
    for g in _groups_in(pc):
        d = pc[g]
        L += [f"| {g} | {d['early']['trials'] if d['early']['participants'] >= MIN_CELL or not d['early']['participants'] else 'not shown'} "
              f"| {d['late']['trials'] if d['late']['participants'] >= MIN_CELL or not d['late']['participants'] else 'not shown'} "
              f"| {_n(d['early']['participants'])} | {_n(d['late']['participants'])} "
              f"| {_n(d['only']['early'])} | {_n(d['only']['late'])} |"]
    undated = sum(d["undated"] for d in pc.values())
    L += ["", f"Trials with no date: {undated}.", ""]

    L += ["**Within one period** (participant values from that period's trials only)", "",
          "| Period | Measure | control | stroke | MS | control vs MS: shift (95 % interval) "
          "| Delta | p | Smallest p |", "|---|---|---|---|---|---|---|---|---|"]
    for period in PERIODS:
        prs = [r for r in opt_rows if r["period"] == period]
        for m, mlabel, nd, inst in MEASURES:
            if m not in ("tilt_rms", "resid_rms", "take_tilt_rms"):
                continue
            parts = participant_values(prs, f"opt_{m}")
            table, t = group_table(parts), group_tests(parts)
            pr = t["pairs"]["control vs MS"]
            n_tests += 1 if pr["p"] is not None else 0
            L += [f"| {period} | {mlabel.split(' [')[0]} | "
                  + " | ".join(_cell(table, g, nd) for g in TEST_GROUPS)
                  + (f" | {_shift(pr, nd)} | {_f(pr['delta'], 2)} | {_p(pr['p'])} | {_p(pr['min_p'])} |"
                     if pr["p"] is not None else " | not tested | | | |")]
    L += [""]

    ms = {p: participant_values([r for r in opt_rows if r["group"] == "MS" and r["period"] == p],
                                "opt_tilt_rms") for p in PERIODS}
    if all(len(ms[p]) >= MIN_CELL for p in PERIODS):
        both = len({x["pid"] for x in ms["early"]} & {x["pid"] for x in ms["late"]})
        pr = pairwise_test([x["value"] for x in ms["early"]], [x["value"] for x in ms["late"]])
        n_tests += 1
        L += [f"Within MS alone, tilt RMS early against late (participant-period values, "
              f"{pr['n_a']} against {pr['n_b']}; {_n(both) if both else 0} participants are in both, "
              f"so the two sets are not fully independent): medians "
              f"{_f(float(np.median([x['value'] for x in ms['early']])), 2)} against "
              f"{_f(float(np.median([x['value'] for x in ms['late']])), 2)} deg, shift "
              f"{_shift(pr, 2)}, delta {_f(pr['delta'], 2)}, p {_p(pr['p'])}.", ""]

    L += ["**Group offsets from control, before and after adjusting** (least squares on "
          "participant values: measure = intercept + slope x covariate + an offset per group)", "",
          "| Measure and covariate | n (control / stroke / MS) | Spearman, covariate vs measure "
          "| Group | Unadjusted offset | Adjusted offset (95 % interval) | p | Group factor p |",
          "|---|---|---|---|---|---|---|---|"]
    covariates = (("share of the participant's trials recorded late", "late", "mean"),
                  ("median recording date (days)", "day", "median"),
                  ("flexion RMS", "opt_flex_rms", "median"),
                  ("peak flexion", "opt_flex_peak", "median"),
                  ("swing window length", "opt_window_s", "median"),
                  ("plate tracking coverage", "opt_coverage", "median"))
    for m in ("tilt_rms", "resid_rms"):
        y = res["opt"]["participants"][m]
        raw = unadjusted_offsets(y)
        name = "tilt RMS" if m == "tilt_rms" else "hinge residual"
        for clabel, key, how in covariates:
            L += _adjusted_rows(f"{name} ~ {clabel}",
                                adjusted_comparison(y, participant_values(opt_rows, key, how)), raw)
    L += [""]
    by = {g: [p["value"] for p in tilt if p["group"] == g] for g in TEST_GROUPS}
    for a_name, b_name in PAIRS:
        loo = leave_one_out(by[a_name], by[b_name])
        if loo:
            L += [f"- Leaving out any one participant, OptiTrack tilt RMS, {a_name} vs {b_name}: "
                  f"p from {_p(loo['min'])} to {_p(loo['max'])} ({loo['n']} removals)."]
    L += [""]

    # ── sensitivity ──
    L += ["### G7. Other sets of trials", "",
          "The same participant-level comparison on other sets of trials. Cells are median "
          "(participants). The quality flags are the optical loader's (`low_marker_coverage`, "
          "`knee_curve_disagrees_with_plate`); a phone trial with no OptiTrack take has no flag "
          "and stays in. Under the repository's rule a baseline condition is `pre*` or "
          "`default`.", ""]
    for prefix, label in INSTRUMENTS:
        L += [f"**{label}**", "",
              "| Trials | Measure | Trials used | control | stroke | MS | Kruskal-Wallis p "
              "| control vs MS: shift (95 % interval) | Delta | p | Delta control vs stroke "
              "| Delta stroke vs MS |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for name, registry, extra in SETS:
            s = analyse(rows, prefix, registry, extra)
            for m, mlabel, nd, inst in MEASURES:
                if m not in ("tilt_rms", "resid_rms", "take_tilt_rms") or prefix not in inst:
                    continue
                table, t = s["groups"][m], s["tests"][m]
                cm = t["pairs"]["control vs MS"]
                L += [f"| {name} | {mlabel.split(' [')[0]} | {s['n_trials']} | "
                      + " | ".join(_cell(table, g, nd) for g in TEST_GROUPS)
                      + f" | {_p(t['kruskal']['p']) if t['kruskal'] else 'not testable'} "
                      f"| {_shift(cm, nd)} | {_f(cm['delta'], 2)} | {_p(cm['p'])} "
                      f"| {_f(t['pairs']['control vs stroke']['delta'], 2)} "
                      f"| {_f(t['pairs']['stroke vs MS']['delta'], 2)} |"]
        L += [""]
    gap = _finite(r.get("opt_axis_gap_deg") for r in opt_rows)
    if len(gap):
        diff = participant_values(
            [dict(r, d=r["opt_take_tilt_rms"] - r["opt_tilt_rms"]) for r in opt_rows
             if "opt_take_tilt_rms" in r], "d")
        L += ["Whole-take axis against window axis (OptiTrack, set A): the two axes are "
              f"{_f(float(np.median(gap)), 1)} deg apart at the median trial. Whole-take tilt RMS "
              "minus window-axis tilt RMS, participant medians by group: "
              + "; ".join(f"{g} {_cell(group_table(diff), g, 2)}" for g in TEST_GROUPS) + ".", ""]
    L += [f"Tests run in G4 to G6: {n_tests}, and the same again for each row of G7. No "
          "correction for multiple comparisons is applied; read each p with that in mind.", "",
          "Affected against unaffected leg: not run. The metadata does not record which leg "
          "is affected." if not meta["side_fields"] else
          "The metadata has a side field (" + ", ".join(meta["side_fields"]) + "); an "
          "affected/unaffected split is not implemented here.", "", END]
    return "\n".join(L)


def write_report(path: str, block: str) -> None:
    """Replace the generated block of the report, keeping the prose around it
    (control_pt_score_distribution's rule: a report with one marker but not
    the other is refused and left untouched)."""
    text = ""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    if (BEGIN in text) != (END in text) or text.find(END) < text.find(BEGIN):
        raise ValueError(f"{os.path.basename(path)}: expected one '{BEGIN}' followed by one "
                         f"'{END}'; nothing written")
    if BEGIN in text and END in text:
        text = text[:text.index(BEGIN)] + block + text[text.index(END) + len(END):]
    else:
        text = (text.rstrip("\n") + "\n\n" if text else "") + block + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


# ── figure ───────────────────────────────────────────────────────────────────

def write_figure(path: str, rows: list) -> None:
    """Participant dots by group, set A. Filled: all of the participant's
    trials are from the early period; open: all late; grey: both. A short bar
    marks each group's median. Groups under MIN_CELL are not drawn."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    rows = with_dates(rows)
    panels = (("opt", "tilt_rms", "Tilt RMS, window axis (deg)\nOptiTrack shank plate"),
              ("opt", "resid_rms", "Hinge residual RMS (deg)\nOptiTrack shank plate"),
              ("opt", "ratio_peak", "Tilt RMS / peak flexion\nOptiTrack shank plate"),
              ("imu", "tilt_rms", "Tilt RMS, window axis (deg)\nphone"))
    styles = {"early": dict(markerfacecolor="0.2", markeredgecolor="0.2"),
              "late": dict(markerfacecolor="white", markeredgecolor="0.2"),
              "both": dict(markerfacecolor="0.65", markeredgecolor="0.2")}
    fig, axes = plt.subplots(2, 2, figsize=(7.5, 6.8))
    for ax, (prefix, m, ylabel) in zip(axes.ravel(), panels):
        res = analyse(rows, prefix)
        parts = res["participants"][m]
        late = {p["pid"]: p["value"] for p in participant_values(res["rows"], "late", "mean")}
        groups = list(TEST_GROUPS)
        labels = []
        for k, g in enumerate(groups):
            ps = sorted((p for p in parts if p["group"] == g), key=lambda p: p["value"])
            if len(ps) < MIN_CELL:
                labels.append(f"{g}\n(n<{MIN_CELL}, not shown)" if ps else f"{g}\n(none)")
                continue
            labels.append(f"{g}\n(n={len(ps)})")
            for i, p in enumerate(ps):
                share = late.get(p["pid"])
                kind = "both" if share is None or 0 < share < 1 else ("late" if share == 1 else "early")
                ax.plot(k + (i % 5 - 2) * 0.06, p["value"], "o", markersize=6, **styles[kind])
            ax.hlines(np.median([p["value"] for p in ps]), k - 0.28, k + 0.28,
                      color="black", linewidth=2)
        ax.set_xticks(range(len(groups)))
        ax.set_xticklabels(labels)
        ax.set_xlim(-0.6, len(groups) - 0.4)
        ax.set_ylim(bottom=0)
        ax.set_ylabel(ylabel, fontsize=9)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
    handles = [Line2D([], [], marker="o", linestyle="none", markersize=6, **styles[k])
               for k in ("early", "late", "both")]
    fig.legend(handles, [f"recorded before {PERIOD_BOUNDARY}", "recorded after", "both"],
               loc="lower center", ncol=3, frameon=False, fontsize=8)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)


# ── main ─────────────────────────────────────────────────────────────────────

def main(argv=None) -> int:
    import batch_imu_vs_optitrack_rmse as batch

    out_dir = os.path.join(batch.BASE_DIR, "Model_Analysis_Outputs", "lateral_by_group")
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", help="markdown report whose generated block is rewritten")
    ap.add_argument("--per-trial-csv",
                    default=os.path.join(out_dir, "lateral_motion_by_group_trials.csv"),
                    help="local per-trial table; keep it out of the repository")
    ap.add_argument("--figure", default=os.path.join(out_dir, "lateral_motion_by_group.png"))
    ap.add_argument("--from-csv", action="store_true",
                    help="rebuild the tables and figure from --per-trial-csv, measuring nothing")
    ap.add_argument("--limit", type=int, default=None, help="measure only the first N trials")
    a = ap.parse_args(argv)

    if a.from_csv:
        rows = read_per_trial(a.per_trial_csv)
    else:
        import control_pt_score_distribution as cpd
        import pt_report_common as prc

        # Serial on purpose: the takes are large and the machine is small.
        rows, notes = cpd.discover()
        registry = prc.load_excluded_trials()
        rows = rows[:a.limit] if a.limit else rows
        for n, row in enumerate(rows):
            row["excluded_class"] = exclusion_class(registry.get(row["trial_key"]))
            evaluate(row)
            print(f"\r{n + 1}/{len(rows)}", end="", file=sys.stderr, flush=True)
        print(f"\ndiscovery notes: {notes}", file=sys.stderr)
        write_per_trial(a.per_trial_csv, rows)
        print(f"per-trial table (local): {a.per_trial_csv}")
    meta = cohort_meta()
    reg = meta["registry"]
    if reg["other_copy_same"] is False:
        print(f"WARNING: excluded_trials.json beside the recordings ({reg['other_copy_entries']} "
              f"entries) differs from the one beside this code ({reg['entries']}); the one "
              "beside the code was used.", file=sys.stderr)
    block = build_tables(rows, meta)
    if a.report:
        write_report(a.report, block)
    else:
        print(block)
    write_figure(a.figure, rows)
    print(f"figure (local): {a.figure}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
