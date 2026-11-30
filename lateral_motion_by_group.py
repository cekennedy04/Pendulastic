"""
lateral_motion_by_group.py
==========================
Is the lateral (out-of-plane) motion of the pendulum swing different between
the participant groups?

Analysis only. Nothing here changes the scorer, the loaders, the Rust core or
the app; the module imports them and reads the recordings in place.

Lateral motion is imu_optitrack_validation's definition, unchanged: how far
the swing axis itself is tilted by the segment's rotation, from the pose at
release, over the swing. Zero for a pure hinge. Two instruments:

  opt   the OptiTrack shank plate (optical_lateral), for EVERY OptiTrack take,
        phone-paired or not.
  imu   the phone's replayed orientation (imu_lateral), for every phone trial
        that loads, paired or not.

Swing size is a confound: a bigger swing gives more room for tilt. So each
trial also gets its own excursion, measured the same way as the tilt: the
rotation ABOUT the swing axis from the same pose, over the same samples, as
an RMS. The normalised measure is tilt RMS divided by that flexion RMS
(degrees out of plane per degree in plane).

Aggregation is trial -> leg-session median -> participant median -> group.
Every test is on participant values: trials of one person are not
independent.

Groups come from each participant's metadata.json through participant_paths;
no folder name is spelled here. Trials listed in excluded_trials.json are
measured too but kept out of the main tables.

Per-trial output and the figure go to Model_Analysis_Outputs/ (git-ignored).
The repository is public; the report gets aggregates only.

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
import math
import os
import sys
from collections import Counter
from typing import Callable, Iterable, Optional

import numpy as np
from scipy import stats as sstats

INSTRUMENTS = (("opt", "OptiTrack shank plate"), ("imu", "phone"))
#: (row suffix, label, unit, decimals)
MEASURES = (("tilt_rms", "tilt RMS", "deg", 1),
            ("tilt_peak", "tilt peak", "deg", 1),
            ("flex_rms", "swing excursion (flexion RMS)", "deg", 1),
            ("ratio", "tilt RMS / flexion RMS", "", 3))
#: The measures the group tests are run on. Excursion is described, not tested.
TESTED = ("tilt_rms", "tilt_peak", "ratio")
GROUP_ORDER = ("control", "stroke", "MS", "ungrouped")
#: Groups that enter the tests; "ungrouped" has no diagnosis to compare.
TEST_GROUPS = ("control", "stroke", "MS")
PAIRS = (("control", "stroke"), ("control", "MS"), ("stroke", "MS"))
#: A swing whose flexion RMS is under this is too small to divide by.
MIN_FLEX_RMS_DEG = 3.0
#: lateral_summary's own floor on samples inside the swing window.
MIN_SAMPLES = 10
BEGIN, END = "<!-- BEGIN GENERATED TABLES -->", "<!-- END GENERATED TABLES -->"


# ── per-trial measures (pure) ────────────────────────────────────────────────

def swing_measures(tilt: np.ndarray, flex: np.ndarray, mask: np.ndarray) -> dict:
    """Tilt and flexion of one swing over the samples where both exist.

    `tilt` is the out-of-plane angle and `flex` the rotation about the swing
    axis, both in degrees from the same pose; `mask` selects the swing. The
    ratio is tilt RMS over flexion RMS, NaN when the swing is smaller than
    MIN_FLEX_RMS_DEG.
    """
    tilt, flex = np.asarray(tilt, float), np.asarray(flex, float)
    ok = np.asarray(mask, bool) & np.isfinite(tilt) & np.isfinite(flex)
    nan = float("nan")
    if ok.sum() < MIN_SAMPLES:
        return {"tilt_rms": nan, "tilt_peak": nan, "flex_rms": nan, "flex_span": nan,
                "ratio": nan, "n_samples": int(ok.sum())}
    a, f = tilt[ok], flex[ok]
    tilt_rms = float(np.sqrt(np.mean(a ** 2)))
    flex_rms = float(np.sqrt(np.mean(f ** 2)))
    return {"tilt_rms": tilt_rms,
            "tilt_peak": float(np.percentile(np.abs(a), 99.0)),
            "flex_rms": flex_rms,
            "flex_span": float(np.percentile(f, 99.0) - np.percentile(f, 1.0)),
            "ratio": tilt_rms / flex_rms if flex_rms >= MIN_FLEX_RMS_DEG else nan,
            "n_samples": int(ok.sum())}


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


def participant_values(rows: list, key: str) -> list:
    """One value per participant for `key`: the median over that person's
    leg-sessions of the leg-session's median over its trials. A trial with no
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
        session_medians = [float(np.median(v)) for v in p["sessions"].values()]
        out.append({"pid": pid, "group": p["group"],
                    "value": float(np.median(session_medians)),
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
    """{group: counts and the distribution of the participant values}."""
    out = {}
    for g in sorted({p["group"] for p in parts}, key=_group_rank):
        ps = [p for p in parts if p["group"] == g]
        out[g] = {"n_participants": len(ps),
                  "n_legs": sum(p["n_legs"] for p in ps),
                  "n_leg_sessions": sum(p["n_leg_sessions"] for p in ps),
                  "n_trials": sum(p["n_trials"] for p in ps),
                  **describe(p["value"] for p in ps)}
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
        return float("nan")
    diff = a[:, None] - b[None, :]
    return float((np.sum(diff > 0) - np.sum(diff < 0)) / diff.size)


def detectable_shift_sd(n1: int, n2: int, alpha: float = 0.05, power: float = 0.8) -> float:
    """The shift between two groups, in within-group SDs, that a two-sided
    Mann-Whitney test of these sizes finds with the given power (normal
    approximation, asymptotic efficiency 3/pi against the t test)."""
    if n1 < 1 or n2 < 1:
        return float("nan")
    z = sstats.norm.ppf(1 - alpha / 2) + sstats.norm.ppf(power)
    return float(z * math.sqrt((1.0 / n1 + 1.0 / n2) / (3.0 / math.pi)))


def pairwise_test(a: Iterable, b: Iterable) -> dict:
    """Two-sided Mann-Whitney on two sets of participant values, with Cliff's
    delta (a against b), the difference of medians, the smallest p these
    group sizes can produce at all, and the detectable shift."""
    a, b = _finite(a), _finite(b)
    out = {"n_a": int(len(a)), "n_b": int(len(b)), "U": None, "p": None,
           "delta": cliffs_delta(a, b),
           "median_diff": float(np.median(a) - np.median(b)) if len(a) and len(b) else None,
           "min_p": None, "detectable_sd": detectable_shift_sd(len(a), len(b))}
    if len(a) >= 2 and len(b) >= 2:
        u, p = sstats.mannwhitneyu(a, b, alternative="two-sided")
        out.update(U=float(u), p=float(p),
                   min_p=min(1.0, 2.0 / math.comb(len(a) + len(b), len(a))))
    return out


def group_tests(parts: list) -> dict:
    """Kruskal-Wallis over TEST_GROUPS and the three pairwise comparisons, on
    participant values. A group with fewer than two participants is left out
    of Kruskal-Wallis and its pairs are reported untested."""
    by = {g: [p["value"] for p in parts if p["group"] == g] for g in TEST_GROUPS}
    out = {"n": {g: len(v) for g, v in by.items()}, "kruskal": None, "pairs": {}}
    samples = [v for v in by.values() if len(v) >= 2]
    if len(samples) >= 2 and len({x for s in samples for x in s}) > 1:
        h, p = sstats.kruskal(*samples)
        out["kruskal"] = {"groups": len(samples), "H": float(h), "p": float(p)}
    for a, b in PAIRS:
        out["pairs"][f"{a} vs {b}"] = pairwise_test(by[a], by[b])
    return out


def adjusted_comparison(parts_y: list, parts_x: list, reference: str = "control") -> Optional[dict]:
    """Tilt against swing excursion with group as a factor, on participants.

    Ordinary least squares, y = b0 + slope * x + one offset per non-reference
    group. Returns the slope, each group's offset from the reference AT EQUAL
    EXCURSION (with a 95 % interval and p), and the F test for the group
    factor as a whole. None when there are too few participants to fit it.
    """
    x_of = {p["pid"]: p["value"] for p in parts_x}
    rows = [(p["value"], x_of[p["pid"]], p["group"]) for p in parts_y
            if p["pid"] in x_of and p["group"] in TEST_GROUPS]
    counts = Counter(g for _, _, g in rows)
    groups = [g for g in TEST_GROUPS if counts[g] >= 2]
    if reference not in groups or len(groups) < 2:
        return None
    rows = [r for r in rows if r[2] in groups]
    others = [g for g in groups if g != reference]
    y = np.array([r[0] for r in rows])
    x = np.array([r[1] for r in rows])
    full = np.column_stack([np.ones(len(y)), x] + [[float(r[2] == g) for r in rows] for g in others])
    dof = len(y) - full.shape[1]
    if dof < 1 or np.ptp(x) == 0:
        return None
    beta, *_ = np.linalg.lstsq(full, y, rcond=None)
    rss = float(np.sum((y - full @ beta) ** 2))
    cov = rss / dof * np.linalg.inv(full.T @ full)
    se = np.sqrt(np.diag(cov))
    tcrit = float(sstats.t.ppf(0.975, dof))

    def term(i):
        t = beta[i] / se[i] if se[i] > 0 else float("nan")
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


#: Other things that differ between trials and could pass for a group effect.
COVARIATES = (("flex_span", "flexion range, 1st to 99th percentile (deg)", 1),
              ("window_s", "length of the swing window (s)", 1),
              ("coverage", "share of frames with the plate tracked", 2))


def leave_one_out(a: Iterable, b: Iterable) -> Optional[dict]:
    """The range of the Mann-Whitney p when any one participant is removed
    from either group. None if a group would fall under two."""
    a, b = list(_finite(a)), list(_finite(b))
    if len(a) < 3 or len(b) < 3:
        return None
    ps = [sstats.mannwhitneyu(a[:i] + a[i + 1:], b, alternative="two-sided")[1]
          for i in range(len(a))]
    ps += [sstats.mannwhitneyu(a, b[:i] + b[i + 1:], alternative="two-sided")[1]
           for i in range(len(b))]
    return {"min": float(min(ps)), "max": float(max(ps)), "n": len(ps)}


def rank_within(parts: list, pids: set, group: str) -> list:
    """Where the participants `pids` stand among `group`'s values, 1 = lowest;
    [(rank, group size), ...]. Used to see whether a subset is typical."""
    ordered = sorted((p for p in parts if p["group"] == group), key=lambda p: p["value"])
    return [(i + 1, len(ordered)) for i, p in enumerate(ordered) if p["pid"] in pids]


# ── which trials count (pure) ────────────────────────────────────────────────

def usable(row: dict, prefix: str) -> bool:
    return row.get(f"{prefix}_status") == "ok"


def main_set(rows: list) -> list:
    """Trials not in excluded_trials.json."""
    return [r for r in rows if not r.get("excluded")]


SENSITIVITY: tuple = (
    ("all usable trials (main analysis)", lambda r: not r.get("excluded")),
    ("baseline conditions only", lambda r: not r.get("excluded") and bool(r.get("baseline"))),
    ("no loader quality flag", lambda r: not r.get("excluded") and not r.get("opt_flags")),
    ("baseline and no quality flag",
     lambda r: not r.get("excluded") and bool(r.get("baseline")) and not r.get("opt_flags")),
    ("registry-excluded trials added back", lambda r: True),
)


def analyse(rows: list, prefix: str, keep: Optional[Callable] = None) -> dict:
    """Group tables, tests and the adjusted comparison for one instrument over
    the rows `keep` admits (default: not registry-excluded)."""
    keep = keep or (lambda r: not r.get("excluded"))
    rs = [r for r in rows if keep(r) and usable(r, prefix)]
    parts = {m: participant_values(rs, f"{prefix}_{m}") for m, *_ in MEASURES}
    return {"n_trials": len(rs),
            "groups": {m: group_table(parts[m]) for m in parts},
            "tests": {m: group_tests(parts[m]) for m in TESTED},
            "adjusted": adjusted_comparison(parts["tilt_rms"], parts["flex_rms"]),
            "participants": parts}


def accounting(rows: list, prefix: str) -> dict:
    """{group: Counter of how each trial ended on one instrument}. A trial in
    excluded_trials.json is counted as that, whatever else is true of it."""
    out: dict = {}
    for r in rows:
        status = r.get(f"{prefix}_status", "absent")
        if status == "absent":
            continue
        if r.get("excluded"):
            status = "in excluded_trials.json"
        out.setdefault(r["group"], Counter())[status] += 1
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


def measure_optical(path: str) -> dict:
    """Tilt and flexion of the shank plate over the swing, from the pose at
    release. optical_lateral supplies the tilt and the window, unchanged."""
    import imu_optitrack_validation as v

    opt = v.optical_curves(path)
    lat = v.optical_lateral(opt)
    t, win = opt["t"], lat["window"]
    rv = v.plate_rotvecs(opt["triangle"], ref_index=int(np.searchsorted(t, win[0])))
    out = swing_measures(lat["series"], np.degrees(rv @ opt["axis"]),
                         (t >= win[0]) & (t <= win[1]))
    # optical_lateral's own numbers, kept beside ours as a check on the reuse.
    out.update(lateral_rms=lat["rms"], lateral_peak=lat["peak"],
               flags="|".join(opt["flags"]), coverage=opt["coverage"],
               axis_share=opt["axis_share"], window_s=win[1] - win[0])
    return out


def measure_phone(components: dict) -> dict:
    """The same two quantities from the phone's replayed orientation, about
    the axis imu_lateral fits over the swing."""
    import imu_optitrack_validation as v

    imu = v.imu_curves(components)
    imu["t_ticks"] = imu["t"]
    lat = v.imu_lateral(imu)
    t, win = imu["t"], lat["window"]
    mask = (t >= win[0]) & (t <= win[1])
    rv = v.imu_rotvecs(imu["quats"], imu["q_zero"])
    axis, _share = v.principal_axis(rv[mask]) if mask.sum() >= 8 else v.principal_axis(rv)
    out = swing_measures(lat["series"], np.degrees(rv @ axis), mask)
    out.update(lateral_rms=lat["tilt_rms"], lateral_peak=lat["tilt_peak"],
               elev_rms=lat.get("elev_rms", float("nan")), axis_share=lat["axis_share"],
               window_s=win[1] - win[0])
    return out


def evaluate(row: dict) -> dict:
    """Measure whatever the trial has. Never raises."""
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


def cohort_meta() -> dict:
    """Aggregate facts about who is in the metadata: participants per group
    and per recorded diagnosis, and which optional fields exist."""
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
            "side_fields": side_fields,
            "sci_like": sorted(d for d in diagnoses
                               if "sci" in d.lower() or "spinal" in d.lower())}


# ── per-trial table ──────────────────────────────────────────────────────────

_BOOL_FIELDS = ("baseline", "excluded")
_TEXT_FIELDS = ("trial_key", "pid", "group", "leg", "condition", "leg_key",
                "opt_status", "imu_status", "opt_flags")


def write_per_trial(path: str, rows: list) -> None:
    skip = {"phone", "optitrack_path"}
    fields = list(_TEXT_FIELDS[:6]) + list(_BOOL_FIELDS) + sorted(
        {k for r in rows for k in r} - skip - set(_TEXT_FIELDS[:6]) - set(_BOOL_FIELDS))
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


def _groups_in(*tables) -> list:
    return sorted({g for t in tables for g in t}, key=_group_rank)


def build_tables(rows: list, meta: dict) -> str:
    L = [BEGIN, "", "*Generated by `lateral_motion_by_group.py`. Aggregates only.*", ""]
    res = {prefix: analyse(rows, prefix) for prefix, _ in INSTRUMENTS}

    L += ["### Groups in the metadata", "",
          "| Group | Participants with metadata |", "|---|---|"]
    L += [f"| {g} | {meta['groups'][g]} |" for g in _groups_in(meta["groups"])]
    L += ["", "Diagnosis as recorded: "
          + "; ".join(f"\"{d}\" {n}" for d, n in sorted(meta["diagnoses"].items())) + ".",
          f"Participant folders with no metadata file: {meta['no_metadata']}.",
          "A diagnosis naming spinal cord injury (SCI): "
          + (", ".join(meta["sci_like"]) if meta["sci_like"] else "none recorded") + ".",
          "A metadata field for the affected side: "
          + (", ".join(meta["side_fields"]) if meta["side_fields"] else "none recorded") + ".", ""]

    L += ["### Trial accounting", ""]
    for prefix, label in INSTRUMENTS:
        acc = accounting(rows, prefix)
        statuses = sorted({s for c in acc.values() for s in c}, key=lambda s: (s != "ok", s))
        groups = _groups_in(acc)
        L += [f"**{label}**", "", "| Outcome | " + " | ".join(groups) + " | all |",
              "|---|" + "---|" * (len(groups) + 1)]
        L += ["| recordings found | " + " | ".join(str(sum(acc[g].values())) for g in groups)
              + f" | {sum(sum(c.values()) for c in acc.values())} |"]
        for s in statuses:
            name = "used" if s == "ok" else s
            L += [f"| {name} | " + " | ".join(str(acc[g][s]) for g in groups)
                  + f" | {sum(c[s] for c in acc.values())} |"]
        n_small = sum(1 for r in main_set(rows) if usable(r, prefix)
                      and not math.isfinite(r.get(f"{prefix}_ratio", float("nan"))))
        L += ["", f"Used trials with a swing under {MIN_FLEX_RMS_DEG:g} deg flexion RMS, "
              f"left out of the normalised measure only: {n_small}.", ""]

    L += ["### By group (participant values)", "",
          "Each participant counts once: the median over their leg-sessions of the "
          "leg-session medians.", ""]
    for prefix, label in INSTRUMENTS:
        L += [f"**{label}**", "",
              "| Measure | Group | Participants | Legs | Leg-sessions | Trials | Median | IQR | Range |",
              "|---|---|---|---|---|---|---|---|---|"]
        for m, mlabel, unit, nd in MEASURES:
            table = res[prefix]["groups"][m]
            for g in _groups_in(table):
                d = table[g]
                L += [f"| {mlabel}{' (' + unit + ')' if unit else ''} | {g} | {d['n_participants']} "
                      f"| {d['n_legs']} | {d['n_leg_sessions']} | {d['n_trials']} | {_f(d['median'], nd)} "
                      f"| {_f(d['q1'], nd)} to {_f(d['q3'], nd)} | {_f(d['min'], nd)} to {_f(d['max'], nd)} |"]
        L += [""]

    L += ["### Tests (participant values)", "",
          "Kruskal-Wallis across control, stroke and MS; then two-sided Mann-Whitney for each "
          "pair. Delta is Cliff's delta for the first group against the second (+1: every "
          "participant of the first is above every participant of the second; 0: no tendency). "
          "\"Smallest p\" is the lowest p these two group sizes can give. \"Detectable\" is the "
          "shift, in within-group SDs, a test of this size finds 80 % of the time.", ""]
    n_tests = 0
    for prefix, label in INSTRUMENTS:
        L += [f"**{label}**", "",
              "| Measure | Comparison | n | Difference of medians | Delta | p | Smallest p | Detectable (SD) |",
              "|---|---|---|---|---|---|---|---|"]
        for m, mlabel, unit, nd in MEASURES:
            if m not in TESTED:
                continue
            t = res[prefix]["tests"][m]
            kw = t["kruskal"]
            n_tests += 1 if kw else 0
            L += [f"| {mlabel} | Kruskal-Wallis | " + " / ".join(str(t["n"][g]) for g in TEST_GROUPS)
                  + " | | | " + (f"{_p(kw['p'])} (H={_f(kw['H'], 2)}, {kw['groups']} groups)"
                                 if kw else "not testable") + " | | |"]
            for name, pr in t["pairs"].items():
                n_tests += 1 if pr["p"] is not None else 0
                L += [f"| {mlabel} | {name} | {pr['n_a']} vs {pr['n_b']} | {_f(pr['median_diff'], nd)} "
                      f"| {_f(pr['delta'], 2)} | {_p(pr['p']) if pr['p'] is not None else 'not testable'} "
                      f"| {_p(pr['min_p'])} | {_f(pr['detectable_sd'], 2)} |"]
        L += [""]
    L += [f"Tests run in these two tables: {n_tests}. No correction for multiple comparisons "
          "is applied; read each p with that count in mind.", ""]

    L += ["### Tilt against swing size, with group as a factor", "",
          "Least squares on participant values: tilt RMS = intercept + slope x flexion RMS + "
          "an offset per group. The offset is the group's tilt RMS minus the controls' at the "
          "same swing size.", "",
          "| Instrument | n (control / stroke / MS) | Spearman, tilt vs excursion | Slope (deg per deg) "
          "| Group | Offset from control (deg) | 95 % interval | p | Group factor p |",
          "|---|---|---|---|---|---|---|---|---|"]
    for prefix, label in INSTRUMENTS:
        a = res[prefix]["adjusted"]
        if a is None:
            L += [f"| {label} | too few participants per group to fit | | | | | | | |"]
            continue
        ns = " / ".join(str(a["n_by_group"].get(g, 0)) for g in TEST_GROUPS)
        for g, o in a["offsets"].items():
            L += [f"| {label} | {ns} | {_f(a['spearman_x_y'], 2)} (p {_p(a['spearman_p'])}) "
                  f"| {_f(a['slope']['estimate'], 3)} ({_f(a['slope']['lo'], 3)} to {_f(a['slope']['hi'], 3)}) "
                  f"| {g} | {_f(o['estimate'], 2)} | {_f(o['lo'], 2)} to {_f(o['hi'], 2)} | {_p(o['p'])} "
                  f"| {_p(a['group_p'])} (F={_f(a['group_F'], 2)}, {a['dof']} residual df) |"]
    L += [""]

    opt_rows = [r for r in main_set(rows) if usable(r, "opt")]
    tilt = participant_values(opt_rows, "opt_tilt_rms")
    present = [c for c in COVARIATES if any(f"opt_{c[0]}" in r for r in opt_rows)]
    if present:
        L += ["### Other differences between the groups (OptiTrack)", "",
              "Each row swaps flexion RMS for another per-trial quantity in the fit above.", "",
              "| Quantity | control | stroke | MS | Spearman with tilt RMS | Stroke offset (deg) "
              "| MS offset (deg) | Group factor p |", "|---|---|---|---|---|---|---|---|"]
        for key, clabel, nd in present:
            cov = participant_values(opt_rows, f"opt_{key}")
            table, a = group_table(cov), adjusted_comparison(tilt, cov)
            cells = [_f(table[g]["median"], nd) if g in table else "none" for g in TEST_GROUPS]
            if a is None:
                L += [f"| {clabel} | " + " | ".join(cells) + " | n/a | n/a | n/a | n/a |"]
                continue
            offs = [f"{_f(a['offsets'][g]['estimate'], 2)} ({_f(a['offsets'][g]['lo'], 2)} to "
                    f"{_f(a['offsets'][g]['hi'], 2)})" if g in a["offsets"] else "n/a"
                    for g in ("stroke", "MS")]
            L += [f"| {clabel} | " + " | ".join(cells) + f" | {_f(a['spearman_x_y'], 2)} "
                  f"(p {_p(a['spearman_p'])}) | " + " | ".join(offs) + f" | {_p(a['group_p'])} |"]
        L += [""]
    by = {g: [p["value"] for p in tilt if p["group"] == g] for g in TEST_GROUPS}
    for a_name, b_name in PAIRS:
        loo = leave_one_out(by[a_name], by[b_name])
        if loo:
            L += [f"- Leaving out any one participant, OptiTrack tilt RMS, {a_name} vs {b_name}: "
                  f"p from {_p(loo['min'])} to {_p(loo['max'])} ({loo['n']} removals)."]
    phone_controls = {r["pid"] for r in main_set(rows)
                      if usable(r, "imu") and r["group"] == "control"}
    ranks = rank_within(tilt, phone_controls, "control")
    if ranks:
        L += ["- Controls with phone data, ranked among all controls on OptiTrack tilt RMS "
              "(1 = lowest): " + ", ".join(f"{a} of {b}" for a, b in ranks) + "."]
    L += [""]

    L += ["### Sensitivity", "",
          "The same participant-level comparison on other sets of trials. Cells are "
          "median (participants). The quality flags are the optical loader's "
          "(`low_marker_coverage`, `knee_curve_disagrees_with_plate`); a phone trial with no "
          "OptiTrack take has no flag and stays in.", ""]
    for prefix, label in INSTRUMENTS:
        L += [f"**{label}**", "",
              "| Trials | Measure | Trials used | control | stroke | MS | Kruskal-Wallis p "
              "| Delta control vs stroke | Delta control vs MS | Delta stroke vs MS |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for name, keep in SENSITIVITY:
            s = res[prefix] if keep is SENSITIVITY[0][1] else analyse(rows, prefix, keep)
            for m, mlabel, unit, nd in MEASURES:
                if m not in ("tilt_rms", "ratio"):
                    continue
                table, t = s["groups"][m], s["tests"][m]
                cells = [f"{_f(table[g]['median'], nd)} ({table[g]['n_participants']})"
                         if g in table else "none" for g in TEST_GROUPS]
                L += [f"| {name} | {mlabel} | {s['n_trials']} | " + " | ".join(cells)
                      + f" | {_p(t['kruskal']['p']) if t['kruskal'] else 'not testable'} | "
                      + " | ".join(_f(t["pairs"][f"{a} vs {b}"]["delta"], 2) for a, b in PAIRS) + " |"]
        L += [""]
    L += ["Affected against unaffected leg: not run. The metadata does not record which leg "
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
    """Participant dots by group, raw tilt RMS and normalised, one row per
    instrument. A short bar marks each group's median."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    panels = (("tilt_rms", "Tilt RMS (deg)"), ("ratio", "Tilt RMS / flexion RMS"))
    fig, axes = plt.subplots(len(INSTRUMENTS), len(panels), figsize=(7.5, 6.5), squeeze=False)
    for i, (prefix, label) in enumerate(INSTRUMENTS):
        parts = analyse(rows, prefix)["participants"]
        for j, (m, ylabel) in enumerate(panels):
            ax = axes[i][j]
            groups = [g for g in GROUP_ORDER if any(p["group"] == g for p in parts[m])] \
                or list(TEST_GROUPS)
            for k, g in enumerate(groups):
                vals = sorted(p["value"] for p in parts[m] if p["group"] == g)
                # A fixed, small spread so equal values do not hide each other.
                xs = k + (np.arange(len(vals)) % 5 - 2) * 0.05 if vals else []
                ax.plot(xs, vals, "o", color="0.25", markersize=5, alpha=0.8, linestyle="none")
                if vals:
                    ax.hlines(np.median(vals), k - 0.25, k + 0.25, color="black", linewidth=2)
            ax.set_xticks(range(len(groups)))
            ax.set_xticklabels([f"{g}\n(n={sum(p['group'] == g for p in parts[m])})"
                                for g in groups])
            ax.set_xlim(-0.6, len(groups) - 0.4)
            ax.set_ylim(bottom=0)
            ax.set_ylabel(f"{ylabel}\n{label}", fontsize=9)
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
    fig.tight_layout()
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

        # Serial on purpose: the takes are large and the machine is small.
        rows, notes = cpd.discover()
        rows = rows[:a.limit] if a.limit else rows
        for n, row in enumerate(rows):
            evaluate(row)
            print(f"\r{n + 1}/{len(rows)}", end="", file=sys.stderr, flush=True)
        print(f"\ndiscovery notes: {notes}", file=sys.stderr)
        write_per_trial(a.per_trial_csv, rows)
        print(f"per-trial table (local): {a.per_trial_csv}")
    block = build_tables(rows, cohort_meta())
    if a.report:
        write_report(a.report, block)
    else:
        print(block)
    write_figure(a.figure, rows)
    print(f"figure (local): {a.figure}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
