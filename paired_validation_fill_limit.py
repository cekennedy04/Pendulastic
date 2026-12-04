"""
paired_validation_fill_limit.py
===============================
The paired phone-against-OptiTrack validation, with the optical gap fill bounded.

Analysis only. Nothing here changes the scorer, the loader, HEALTHY_REF, the
Rust core or the app, and pt_disagreement_diag.py and imu_optitrack_validation.py
are not edited; this module imports the second and reads the recordings in place.

pt_disagreement_diag.py (2026-11-18) fills the optical shank curve without a
limit (its "v1b_gaps_filled" step), and imu_optitrack_validation.py bridges
0.05 s. #154 (2026-12-02) showed that filling a synthetic hole of up to 0.25 s
barely moves the score and that 0.5 s occasionally crosses the 0.2 line. This
module asks what the limit does to the agreement between phone and optics:

  for each paired, well-tracked trial (the diagnosis' own selection: lag found,
  tracking agreement ok, SD < 4 deg), score the phone curve once, and the
  optical shank curve with gaps up to LIMIT filled, for each limit in
  FILL_LIMITS_S; both curves cut to the time they share, each at its own rate.

Two phone curves are scored: the sensor rotation about its fitted axis
(`flex_fit`, the diagnosis' headline) and the app's angle (`flex`).

Reported per limit and phone curve: trials scored on both, PT verdict agreement
and kappa, PT-score ICC and median difference, A0 and area-ratio ICC, and how
many trials the optical curve cannot be scored on.

Per-trial output is local only (--per-trial-csv); the repository is public. The
report gets aggregates only.

Usage:
    .venv/Scripts/python.exe paired_validation_fill_limit.py \
        --per-trial-csv <outside the repo>/paired_fill_limit.csv \
        --report docs/reports/2026-12-02-paired-validation-fill-limit.md
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import warnings
from typing import Iterable, Optional

import numpy as np

warnings.filterwarnings("ignore")

#: None = no fill (as recorded); a number = gaps up to that many seconds filled;
#: "all" = every gap filled (pt_disagreement_diag's v1b).
FILL_LIMITS_S = (None, 0.05, 0.1, 0.25, 0.5, "all")
PHONE_CURVES = ("flex_fit", "flex")
PHONE_LABELS = {"flex_fit": "sensor rotation about its fitted axis", "flex": "the app's angle"}
KEYS = ("pt", "A0_deg", "area_ratio", "R2n", "f")
GOOD_TRACKING_SD_DEG = 4.0
BEGIN, END = "<!-- BEGIN GENERATED TABLES -->", "<!-- END GENERATED TABLES -->"


def limit_label(limit) -> str:
    return "none" if limit is None else ("all" if limit == "all" else f"{limit:g} s")


# ── pure functions (tested without participant data) ─────────────────────────

def fill_to_limit(t, y, limit):
    """y with its gaps filled up to `limit` seconds (None: not at all; "all":
    every gap)."""
    from control_pt_score_distribution import fill_gaps
    y = np.asarray(y, float)
    if limit is None:
        return y.copy()
    return fill_gaps(t, y, None if limit == "all" else float(limit))


def agreement(pairs: Iterable[tuple], keys: Iterable[str] = KEYS) -> dict:
    """Agreement of optical and phone results over trials scored on both.
    `pairs` holds (optical_result, phone_result), each a dict from `score` or
    None. Verdict agreement is over trials both curves can give a zone for."""
    import imu_optitrack_validation as v
    import reliability_stats as rs
    triples = [(*x, None)[:3] for x in pairs]          # (optical, phone, leg or None)
    pairs = [(o, p) for o, p, _ in triples]
    both = [(o, p) for o, p in pairs if o is not None and p is not None]
    out = {"n_pairs": len(pairs),
           "optical_unscorable": sum(1 for o, _ in pairs if o is None),
           "phone_unscorable": sum(1 for _, p in pairs if p is None)}
    # Per leg: the median PT score of the leg's trials that both curves score and
    # give a verdict for, optical against phone (the diagnosis' leg rule).
    legs: dict = {}
    for o, p, leg in triples:
        if leg is not None and o is not None and p is not None and o["interp"] and p["interp"]:
            legs.setdefault(leg, []).append((o["pt"], p["pt"]))
    out["n_legs"] = len(legs)
    if len(legs) >= 5:
        a = np.array([np.median([x for x, _ in v_]) for v_ in legs.values()])
        b = np.array([np.median([y for _, y in v_]) for v_ in legs.values()])
        out["icc_pt_leg"] = float(rs.icc_two_way(a, b)["icc"])
    else:
        out["icc_pt_leg"] = None
    verd = [(o["zone"], p["zone"]) for o, p in both if o["interp"] and p["interp"]]
    out["n_verdict"] = len(verd)
    out["verdict_agree"] = sum(a == b for a, b in verd)
    out["kappa"] = v.cohen_kappa([a for a, _ in verd], [b for _, b in verd]) if verd else None
    out["optical_not_interpretable"] = sum(1 for o, p in both if p["interp"] and not o["interp"])
    for k in keys:
        a = np.array([o.get(k, np.nan) for o, _ in both], float)
        b = np.array([p.get(k, np.nan) for _, p in both], float)
        ok = np.isfinite(a) & np.isfinite(b)
        out[f"n_{k}"] = int(ok.sum())
        if ok.sum() >= 5:
            out[f"icc_{k}"] = float(rs.icc_two_way(a[ok], b[ok])["icc"])
            out[f"opt_median_{k}"] = float(np.median(a[ok]))
            out[f"phone_median_{k}"] = float(np.median(b[ok]))
            out[f"median_diff_{k}"] = float(np.median(b[ok] - a[ok]))
        else:
            for pre in ("icc", "opt_median", "phone_median", "median_diff"):
                out[f"{pre}_{k}"] = None
    return out


def common_window(t_a, t_b) -> tuple:
    return max(t_a[0], t_b[0]), min(t_a[-1], t_b[-1])


# ── the corpus (reads recordings; not exercised by the tests) ────────────────

def score(t, flex):
    """One curve through compute_pt_params and mas_estimate (analysis
    convention, detrend=True); None when the scorer finds no swing."""
    import pendulastic_pt_score as pt
    t = np.asarray(t, float)
    ang = 180.0 - np.asarray(flex, float)
    try:
        p = pt.compute_pt_params(t, ang, detrend=True)
    except Exception:                                    # noqa: BLE001
        return None
    if not p:
        return None
    est = pt.mas_estimate(p)
    out = {k: float(p[k]) for k in ("A0_deg", "R2n", "area_ratio", "f") if k in p}
    out["pt"] = float(est["pt7"]) if est["pt7"] is not None else np.nan
    out["interp"] = bool(est["interpretable"])
    out["zone"] = est["zone"]
    return out


def paired_trials(limit: Optional[int] = None) -> list:
    """The diagnosis' own selection: each trial's optical curve (sign set to the
    phone's), its phone curves, and the time shift between them."""
    import batch_imu_vs_optitrack_rmse as batch
    import imu_optitrack_validation as v

    trials = [t for t in batch.discover_trials() if t.get("optitrack_path")]
    out, errors, skipped = [], 0, []

    def skip(tr, why):
        skipped.append({"pid": tr.get("participant") or tr.get("pid"),
                        "leg": v._leg_key(tr.get("trial_key")), "why_not_used": why})

    for tr in trials[:limit]:
        try:
            opt = v.optical_curves(tr["optitrack_path"])
            imu = v.imu_curves(tr)
            if "flex_fit" not in imu:
                skip(tr, "no fitted-axis phone curve")
                continue
            lag = v.find_lag(opt["t"], opt["shank_flex"], imu["t"], imu["flex_fit"])
            if lag["status"] != "ok":
                skip(tr, "no lag found between phone and optics")
                continue
            trk = v.tracking_agreement(opt["t"], opt["shank_flex"], imu["t"], imu["flex_fit"], lag)
            if trk["status"] != "ok":
                skip(tr, "tracking agreement failed")
                continue
            if not trk["sd"] < GOOD_TRACKING_SD_DEG:
                skip(tr, f"tracking SD at or above {GOOD_TRACKING_SD_DEG:g} deg")
                continue
            ot, of = opt["t"], opt["shank_flex"]
            it = imu["t"] + lag["lag_sec"]
            g = np.arange(max(ot[0], it[0]), min(ot[-1], it[-1]), 1 / 60.0)
            oi, ii = v._on_grid(g, ot, of), np.interp(g, it, imu["flex_fit"])
            m = np.isfinite(oi)
            if np.corrcoef(oi[m], ii[m])[0, 1] < 0:
                of = -of
            out.append({"pid": tr.get("participant") or tr.get("pid"),
                        "leg": v._leg_key(tr.get("trial_key")), "ot": ot, "of": of,
                        "it": it, "phone": {c: imu[c] for c in PHONE_CURVES if c in imu},
                        "gap_share": float(1 - np.isfinite(of).mean())})
        except Exception:                                # noqa: BLE001
            errors += 1
            skip(tr, "could not be read")
    return {"trials": out, "errors": errors, "n_candidates": len(trials), "skipped": skipped}


def sweep(data: dict) -> dict:
    """{(curve, limit): [(optical_result, phone_result), ...]} over the trials."""
    results = {(c, lim): [] for c in PHONE_CURVES for lim in FILL_LIMITS_S}
    rows = []
    for tr in data["trials"]:
        ot, of, it = tr["ot"], tr["of"], tr["it"]
        lo, hi = common_window(ot, it)
        mo = (ot >= lo) & (ot <= hi)
        mi = (it >= lo) & (it <= hi)
        phone = {c: score(it[mi], y[mi]) for c, y in tr["phone"].items()}
        for lim in FILL_LIMITS_S:
            opt = score(ot[mo], fill_to_limit(ot[mo], of[mo], lim))
            for c in PHONE_CURVES:
                if c in phone:
                    results[(c, lim)].append((opt, phone[c], tr["leg"]))
                    rows.append({"pid": tr["pid"], "curve": c, "limit": limit_label(lim),
                                 "gap_share": tr["gap_share"],
                                 "opt_pt": None if opt is None else opt["pt"],
                                 "phone_pt": None if phone[c] is None else phone[c]["pt"],
                                 "opt_zone": None if opt is None else opt["zone"],
                                 "phone_zone": None if phone[c] is None else phone[c]["zone"]})
    return {"results": results, "rows": rows}


# ── report ───────────────────────────────────────────────────────────────────

def _f(x, nd=2) -> str:
    return "n/a" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:.{nd}f}"


def build_tables(data: dict, swept: dict) -> str:
    n = len(data["trials"])
    lines = ["## Trials", "",
             f"{data['n_candidates']} trials with an OptiTrack take; {n} are paired and well tracked "
             f"(lag found, tracking agreement ok, SD under {GOOD_TRACKING_SD_DEG:g} deg; the diagnosis' "
             f"own selection); {data['errors']} could not be read. Median share of optical frames "
             f"missing on them: {_f(float(np.median([t['gap_share'] for t in data['trials']])) if n else None, 2)}.", ""]
    for curve in PHONE_CURVES:
        lines += [f"## Phone curve: {PHONE_LABELS[curve]}", "",
                  "| optical fill limit | optical scorable | verdict agreement | kappa | optical not interpretable | PT ICC (trial) | PT ICC (leg) | PT optical median | PT phone median | A0 ICC | area ratio ICC |",
                  "|---|---|---|---|---|---|---|---|---|---|---|"]
        for lim in FILL_LIMITS_S:
            a = agreement(swept["results"][(curve, lim)])
            lines.append(
                f"| {limit_label(lim)} | {a['n_pairs'] - a['optical_unscorable']} of {a['n_pairs']} | "
                f"{a['verdict_agree']} of {a['n_verdict']} | {_f(a['kappa'])} | {a['optical_not_interpretable']} | "
                f"{_f(a['icc_pt'])} | {_f(a['icc_pt_leg'])} | {_f(a['opt_median_pt'], 3)} | {_f(a['phone_median_pt'], 3)} | "
                f"{_f(a['icc_A0_deg'])} | {_f(a['icc_area_ratio'])} |")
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
        f.write(body if body.endswith("\n") else body + "\n")


def write_per_trial(path: str, rows: list) -> None:
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=sorted({k for r in rows for k in r}))
        w.writeheader()
        w.writerows(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--report")
    ap.add_argument("--per-trial-csv", help="local only; the repository is public")
    ap.add_argument("--limit", type=int, help="only the first N trials (a smoke run)")
    args = ap.parse_args(argv)
    data = paired_trials(args.limit)
    swept = sweep(data)
    block = build_tables(data, swept)
    print(block)
    if args.report:
        write_report(args.report, block)
    if args.per_trial_csv:
        used = [dict(r, used=True, why_not_used="") for r in swept["rows"]]
        unused = [dict(r, used=False, curve="", limit="") for r in data.get("skipped", [])]
        write_per_trial(args.per_trial_csv, used + unused)
    return 0


if __name__ == "__main__":
    sys.exit(main())
