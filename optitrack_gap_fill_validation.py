"""
optitrack_gap_fill_validation.py
================================
Does filling an OptiTrack gap of 0.1 to 0.5 s reflect the true motion?

Analysis only. Nothing here changes the scorer, the loader, HEALTHY_REF, the
Rust core or the app. The module imports the existing fill and scoring code
(control_pt_score_distribution) and reads the recordings in place.

Open question (STATUS.md, "Open decisions"): the control result under the 0.2
line depends on filling gaps of 0.25 to 0.5 s, and nobody has checked that
those fills recover the motion. The check needs a truth, so it is a punch-out
test:

  1. Donors: takes with at most DONOR_MAX_GAP_SHARE of their frames missing and
     no gap longer than DONOR_MAX_GAP_S. Their few short gaps are filled once;
     that curve is the truth.
  2. Punch a synthetic gap of GAP_LENGTHS_S seconds into the truth, at
     N_POSITIONS places across the swing (release to the scorer's last mark).
  3. Fill it (linear, which is what the analyses use; and a shape-preserving
     cubic, PCHIP, as a sensitivity), score the filled curve, and compare with
     the truth's own score: PT score, A0, the 0.2-line verdict and whether the
     scorer still accepts it.
  4. Gaps that contain a turning point are reported apart: a straight line
     across a peak cuts it off, so that is where a fill can bias the score.

A second block reports the real gaps: how many there are by length, how much of
each take a bounded fill would recover, and how many takes keep a gap inside
their swing at each limit.

Per-trial output is local only (--per-trial-csv); the repository is public.
The report gets aggregates and participant counts, never a folder name or a
trial key.

Usage:
    .venv/Scripts/python.exe optitrack_gap_fill_validation.py \
        --per-trial-csv <outside the repo>/gap_fill.csv \
        --report docs/reports/2026-12-02-optitrack-gap-fill-validation.md
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from typing import Iterable, Optional

import numpy as np

SUPERVISOR_LINE = 0.2
#: Synthetic gap lengths (seconds, hole width) and how many places per take.
GAP_LENGTHS_S = (0.1, 0.25, 0.5)
N_POSITIONS = 12
#: Donor rule: a take that is nearly whole to begin with.
DONOR_MAX_GAP_SHARE = 0.01
DONOR_MAX_GAP_S = 0.1
#: Bounded fill limits reported for the real gaps (seconds).
REAL_LIMITS_S = (0.05, 0.1, 0.25, 0.5)
FILLS = ("linear", "pchip")
BEGIN, END = "<!-- BEGIN GENERATED TABLES -->", "<!-- END GENERATED TABLES -->"


# ── pure functions (tested without participant data) ─────────────────────────

def punch_gap(t: np.ndarray, y: np.ndarray, start_s: float, length_s: float) -> np.ndarray:
    """y with every sample whose time is in [start_s, start_s + length_s) missing."""
    t, y = np.asarray(t, float), np.asarray(y, float)
    out = y.copy()
    out[(t >= start_s) & (t < start_s + length_s)] = np.nan
    return out


def fill_pchip(t: np.ndarray, y: np.ndarray) -> np.ndarray:
    """y with its interior non-finite samples filled by a shape-preserving cubic
    through the valid samples. Samples before the first or after the last valid
    one stay missing, as in control_pt_score_distribution.fill_gaps."""
    from scipy.interpolate import PchipInterpolator
    t, y = np.asarray(t, float), np.asarray(y, float)
    ok = np.isfinite(y)
    if ok.all() or ok.sum() < 2:
        return y.copy()
    out = y.copy()
    idx = np.flatnonzero(ok)
    inside = np.zeros(len(y), bool)
    inside[idx[0]:idx[-1] + 1] = True
    miss = inside & ~ok
    out[miss] = PchipInterpolator(t[ok], y[ok])(t[miss])
    return out


def positions(t_first: float, t_last: float, length_s: float, n: int) -> np.ndarray:
    """n gap start times spread evenly over [t_first, t_last - length_s]; empty if
    the span is shorter than the gap."""
    hi = t_last - length_s
    if hi <= t_first:
        return np.array([])
    return np.linspace(t_first, hi, n)


def turning_points(t: np.ndarray, y: np.ndarray, min_prominence_frac: float = 0.1) -> np.ndarray:
    """Times of local extrema of y whose prominence is at least
    `min_prominence_frac` of its range (non-finite samples ignored)."""
    from scipy.signal import find_peaks
    t, y = np.asarray(t, float), np.asarray(y, float)
    ok = np.isfinite(y)
    if ok.sum() < 5:
        return np.array([])
    tt, yy = t[ok], y[ok]
    prom = min_prominence_frac * float(np.ptp(yy))
    if prom <= 0:
        return np.array([])
    hi, _ = find_peaks(yy, prominence=prom)
    lo, _ = find_peaks(-yy, prominence=prom)
    return np.sort(tt[np.concatenate([hi, lo])])


def gap_has_turning_point(turns: np.ndarray, start_s: float, length_s: float) -> bool:
    return bool(np.any((turns >= start_s) & (turns < start_s + length_s)))


def curve_error_in_gap(t, truth, filled, start_s: float, length_s: float) -> dict:
    """Largest absolute error (degrees) of the filled curve inside the hole, and
    how far the filled curve's largest excursion from the truth's mean falls
    short of the truth's inside the hole (positive = the fill cuts the peak)."""
    t, truth, filled = (np.asarray(a, float) for a in (t, truth, filled))
    m = (t >= start_s) & (t < start_s + length_s) & np.isfinite(truth) & np.isfinite(filled)
    if not m.any():
        return {"max_abs_err_deg": None, "peak_deficit_deg": None}
    mid = float(np.nanmedian(truth))
    return {"max_abs_err_deg": float(np.max(np.abs(filled[m] - truth[m]))),
            "peak_deficit_deg": float(np.max(np.abs(truth[m] - mid)) - np.max(np.abs(filled[m] - mid)))}


def compare_scores(truth: dict, filled: dict, line: float = SUPERVISOR_LINE) -> dict:
    """What a fill did to a trial's score. Both arguments are
    control_pt_score_distribution.score_angle results."""
    out = {"truth_status": truth["status"], "filled_status": filled["status"],
           "status_changed": (truth["status"] == "scored") != (filled["status"] == "scored"),
           "d_pt": None, "d_a0": None, "line_flip": None}
    if truth["status"] == "scored" and filled["status"] == "scored":
        out["d_pt"] = filled["pt"] - truth["pt"]
        out["d_a0"] = filled["A0"] - truth["A0"]
        out["line_flip"] = (filled["pt"] < line) != (truth["pt"] < line)
    return out


def summarize(rows: Iterable[dict], tolerance_pt: float = 0.05) -> dict:
    """Aggregates over punched-gap rows (each from compare_scores plus length,
    fill and has_turning_point)."""
    rows = list(rows)
    both = [r for r in rows if r["d_pt"] is not None]
    d = np.abs([r["d_pt"] for r in both]) if both else np.array([])
    a = np.abs([r["d_a0"] for r in both]) if both else np.array([])
    flips = [r for r in both if r["line_flip"]]
    return {
        "n": len(rows), "n_scored_both": len(both),
        "status_changed": sum(1 for r in rows if r["status_changed"]),
        "median_abs_dpt": float(np.median(d)) if len(d) else None,
        "p90_abs_dpt": float(np.percentile(d, 90)) if len(d) else None,
        "max_abs_dpt": float(d.max()) if len(d) else None,
        "share_dpt_over_tol": float((d > tolerance_pt).mean()) if len(d) else None,
        "median_abs_da0": float(np.median(a)) if len(a) else None,
        "p90_abs_da0": float(np.percentile(a, 90)) if len(a) else None,
        "line_flips": len(flips),
        "median_peak_deficit": _median([r.get("peak_deficit_deg") for r in rows]),
    }


def _median(xs) -> Optional[float]:
    v = [x for x in xs if x is not None and np.isfinite(x)]
    return float(np.median(v)) if v else None


def gap_share_over(t: np.ndarray, y: np.ndarray, limit_s: float) -> dict:
    """For one take: the share of its samples missing, and the share still
    missing after a fill bounded at `limit_s`."""
    from control_pt_score_distribution import fill_gaps
    y = np.asarray(y, float)
    return {"missing": float(1.0 - np.isfinite(y).mean()),
            "missing_after": float(1.0 - np.isfinite(fill_gaps(t, y, limit_s)).mean())}


def gaps_in_window(t: np.ndarray, y: np.ndarray, t0: float, t1: float) -> list:
    """Lengths (seconds, between the valid samples either side) of the gaps that
    overlap [t0, t1]."""
    t, y = np.asarray(t, float), np.asarray(y, float)
    idx = np.flatnonzero(np.isfinite(y))
    return [float(t[b] - t[a]) for a, b in zip(idx[:-1], idx[1:])
            if b - a > 1 and t[b] > t0 and t[a] < t1]


# ── the corpus (reads recordings; not exercised by the tests) ────────────────

def swing_window(t, angle) -> Optional[tuple]:
    """(first, last) time of the scorer's swing marks on this curve, or None."""
    import pendulastic_pt_score as pt
    try:
        p = pt.compute_pt_params(np.asarray(t, float), np.asarray(angle, float), detrend=True)
    except Exception:                                    # noqa: BLE001
        return None
    if not p or "t_r" not in p or len(p["t_r"]) < 2:
        return None
    return float(p["t_r"][0]), float(p["t_r"][-1])


def run_take(t, flex, rng_label: str = "") -> dict:
    """Every punch-out comparison for one donor take, plus its own real gaps."""
    from control_pt_score_distribution import fill_gaps, gap_lengths, score_angle
    truth = fill_gaps(t, flex, DONOR_MAX_GAP_S)
    ang_truth = 180.0 - truth
    base = score_angle(t, ang_truth)
    out = {"rows": [], "truth_status": base["status"]}
    if base["status"] != "scored":
        return out
    win = swing_window(t, ang_truth)
    if win is None:
        return out
    turns = turning_points(t, truth)
    for length in GAP_LENGTHS_S:
        for start in positions(win[0], win[1], length, N_POSITIONS):
            holed = punch_gap(t, truth, start, length)
            for name in FILLS:
                filled = fill_gaps(t, holed) if name == "linear" else fill_pchip(t, holed)
                cmp_ = compare_scores(base, score_angle(t, 180.0 - filled))
                cmp_.update(curve_error_in_gap(t, truth, filled, start, length))
                cmp_.update({"gap_s": length, "fill": name, "start_s": float(start),
                             "turning_point": gap_has_turning_point(turns, start, length)})
                out["rows"].append(cmp_)
    return out


def corpus() -> dict:
    """Walk the OptiTrack takes: donors for the punch-out test, and the real
    gap statistics for every take."""
    import control_pt_score_distribution as c
    import imu_optitrack_validation as v

    rows, notes = c.discover()
    takes = [r for r in rows if r.get("optitrack_path")]
    punched, real = [], []
    n_curve_errors = 0
    for r in takes:
        try:
            opt = v.optical_curves(r["optitrack_path"])
        except Exception:                                # noqa: BLE001
            n_curve_errors += 1
            continue
        t, flex = opt["t"], opt["shank_flex"]
        gl = c.gap_lengths(t, flex)
        entry = {"pid": r["pid"], "group": r["group"], "excluded": r["excluded"],
                 "missing": float(1 - np.isfinite(flex).mean()),
                 "longest_gap_s": max(gl, default=0.0), "gaps": gl, "donor": False}
        filled_all = c.fill_gaps(t, flex)
        win = swing_window(t, 180.0 - filled_all)
        entry["window"] = win
        entry["gaps_in_window"] = gaps_in_window(t, flex, *win) if win else None
        entry["unfilled_after"] = {lim: float(1 - np.isfinite(c.fill_gaps(t, flex, lim)).mean())
                                   for lim in REAL_LIMITS_S}
        if (entry["missing"] <= DONOR_MAX_GAP_SHARE and entry["longest_gap_s"] <= DONOR_MAX_GAP_S
                and not r["excluded"]):
            entry["donor"] = True
            res = run_take(t, flex)
            entry["truth_status"] = res["truth_status"]
            for row in res["rows"]:
                row.update({"pid": r["pid"], "group": r["group"]})
                punched.append(row)
        real.append(entry)
    return {"punched": punched, "real": real, "notes": notes, "n_takes": len(takes),
            "n_curve_errors": n_curve_errors}


# ── report ───────────────────────────────────────────────────────────────────

def _f(x, nd=3) -> str:
    return "n/a" if x is None else f"{x:.{nd}f}"


def build_tables(data: dict) -> str:
    punched, real = data["punched"], data["real"]
    donors = [e for e in real if e["donor"]]
    donors_scored = [e for e in donors if e.get("truth_status") == "scored"]
    lines = ["## Donors", "",
             f"{data['n_takes']} OptiTrack takes read ({data['n_curve_errors']} unreadable). "
             f"{len(donors)} are donors (at most {DONOR_MAX_GAP_SHARE:.0%} of frames missing, no gap longer than "
             f"{DONOR_MAX_GAP_S} s, not excluded); {len(donors_scored)} of them score on the current scorer "
             f"and carry the punch-out test, from {len({e['pid'] for e in donors_scored})} participants.", "",
             "## Punch-out test", "",
             f"{N_POSITIONS} gap positions per take and gap length, spread across the swing. "
             f"|dPT| is the filled curve's PT score against the truth's own; the tolerance is 0.05. "
             f"`line flips` counts trials that cross the {SUPERVISOR_LINE} line because of the fill, "
             f"`lost` counts trials the scorer stops accepting.", ""]
    for with_turn in (None, True, False):
        label = {None: "all positions", True: "gap contains a turning point",
                 False: "gap contains no turning point"}[with_turn]
        lines += [f"### {label}", "",
                  "| gap (s) | fill | n | median abs dPT | p90 | max | share > 0.05 | median abs dA0 (deg) | p90 | line flips | lost | median peak cut (deg) |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for length in GAP_LENGTHS_S:
            for name in FILLS:
                sub = [r for r in punched if r["gap_s"] == length and r["fill"] == name
                       and (with_turn is None or r["turning_point"] == with_turn)]
                s = summarize(sub)
                lines.append(f"| {length:g} | {name} | {s['n']} | {_f(s['median_abs_dpt'])} | {_f(s['p90_abs_dpt'])} | "
                             f"{_f(s['max_abs_dpt'])} | {_f(s['share_dpt_over_tol'], 2)} | {_f(s['median_abs_da0'], 1)} | "
                             f"{_f(s['p90_abs_da0'], 1)} | {s['line_flips']} | {s['status_changed']} | "
                             f"{_f(s['median_peak_deficit'], 1)} |")
        lines.append("")
    # real gaps
    all_gaps = np.array([g for e in real for g in e["gaps"]])
    lines += ["## Real gaps", "",
              f"{len(real)} takes, {len(all_gaps)} gaps. Share of gaps no longer than each limit, and how much "
              f"of the take a fill bounded at that limit recovers (median over takes, as share of frames).", "",
              "| limit (s) | gaps filled | median share of frames still missing | takes with a gap in the swing longer than the limit |",
              "|---|---|---|---|"]
    in_window = [e for e in real if e["gaps_in_window"] is not None]
    for lim in REAL_LIMITS_S:
        share = float((all_gaps <= lim + 1e-9).mean()) if len(all_gaps) else None
        still = float(np.median([e["unfilled_after"][lim] for e in real])) if real else None
        longer = sum(1 for e in in_window if any(g > lim + 1e-9 for g in e["gaps_in_window"]))
        lines.append(f"| {lim:g} | {_f(share, 4)} | {_f(still, 3)} | {longer} of {len(in_window)} |")
    lines.append(f"| unlimited | 1.0000 | {_f(float(np.median([e['missing'] for e in real])) if real else None, 3)} (as recorded) | 0 of {len(in_window)} |")
    lines.append("")
    return "\n".join(lines)


def write_report(path: str, block: str) -> None:
    body = f"{BEGIN}\n{block}\n{END}"
    if os.path.exists(path):
        s = open(path, encoding="utf-8").read()
        if BEGIN in s and END in s:
            head, rest = s.split(BEGIN, 1)
            _, tail = rest.split(END, 1)
            body = head + body + tail
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(body)
            return
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(body + "\n")


def write_per_trial(path: str, rows: list) -> None:
    if not rows:
        return
    keys = sorted({k for r in rows for k in r})
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--report", help="markdown file to write the generated tables into")
    ap.add_argument("--per-trial-csv", help="local only; the repository is public")
    args = ap.parse_args(argv)
    data = corpus()
    block = build_tables(data)
    print(block)
    if args.report:
        write_report(args.report, block)
    if args.per_trial_csv:
        write_per_trial(args.per_trial_csv, data["punched"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
