"""
compare_validation_runs.py
==========================
Two runs of imu_optitrack_validation.py side by side, on the same trials.

Analysis only. Reads the two runs' per-trial tables and aggregate summaries (both
written by imu_optitrack_validation.py, locally) and prints markdown tables:
tracking (sensor and app), how many trials gain or lose a shared hold, and the PT
agreement blocks. Aggregates only; no trial key leaves this module.

Usage:
    .venv/Scripts/python.exe compare_validation_runs.py \
        --before-csv before/val.csv --before-json before/val_summary.json \
        --after-csv after/val.csv --after-json after/val_summary.json
"""
from __future__ import annotations

import argparse
import csv
import json
from typing import Optional

TRACK_ROWS = (
    ("trials aligned", "n_trials", "{:d}"),
    ("trials with a shared hold", "n_trials_hold_seen", "{:d}"),
    ("median RMSE (deg)", "rmse_median", "{:.2f}"),
    ("90th percentile RMSE (deg)", "rmse_p90", "{:.2f}"),
    ("bias (deg)", "bias", "{:+.2f}"),
    ("limits of agreement, low (deg)", "loa_lo", "{:+.2f}"),
    ("limits of agreement, high (deg)", "loa_hi", "{:+.2f}"),
    ("median offset-removed RMSE (deg)", "rmse_offset_removed_median", "{:.2f}"),
    ("median gain", "gain_median", "{:.2f}"),
    ("median r", "r_median", "{:.3f}"),
    ("trials with r under 0.9", "r_under_0p9", "{:d}"),
)
TRACKS = {"fit": "sensor (rotation about its fitted axis)", "shank": "app angle"}
PARAMS = ("pt", "A0_deg", "R2n", "area_ratio", "phi_max_ratio", "f", "N")


def _fmt(fmt: str, x) -> str:
    if x is None:
        return "n/a"
    try:
        return fmt.format(int(x) if fmt.endswith("d}") else float(x))
    except (TypeError, ValueError):
        return "n/a"


def tracking_table(before: dict, after: dict, key: str) -> str:
    b, a = before["tracking"].get(key) or {}, after["tracking"].get(key) or {}
    lines = [f"### Tracking: {TRACKS[key]}", "", "| | before | after |", "|---|---|---|"]
    for label, k, fmt in TRACK_ROWS:
        lines.append(f"| {label} | {_fmt(fmt, b.get(k))} | {_fmt(fmt, a.get(k))} |")
    return "\n".join(lines) + "\n"


def hold_changes(rows_before: list, rows_after: list, key: str) -> dict:
    """How many trials gain or lose a shared hold, or an alignment, between two runs
    of the same trials (joined on trial_key, which is not reported)."""
    def index(rows):
        return {r["trial_key"]: r for r in rows if r.get("trial_key")}
    b, a = index(rows_before), index(rows_after)
    out = {"same_trials": len(set(b) & set(a)), "only_before": len(set(b) - set(a)),
           "only_after": len(set(a) - set(b)), "hold_gained": 0, "hold_lost": 0,
           "aligned_gained": 0, "aligned_lost": 0}
    truth = lambda v: v in (True, "True")       # noqa: E731  (CSV round trip)
    for k in set(b) & set(a):
        sb, sa = b[k].get(f"track_{key}_status") == "ok", a[k].get(f"track_{key}_status") == "ok"
        hb, ha = truth(b[k].get(f"track_{key}_zero_on_hold")), truth(a[k].get(f"track_{key}_zero_on_hold"))
        out["aligned_gained"] += int(sa and not sb)
        out["aligned_lost"] += int(sb and not sa)
        out["hold_gained"] += int(ha and not hb)
        out["hold_lost"] += int(hb and not ha)
    return out


def pt_table(before: dict, after: dict, block: str, label: str) -> str:
    """PT agreement (trial and leg ICC, verdict kappa) for one phone-against-optics block."""
    b, a = before.get(block, {}).get("shank"), after.get(block, {}).get("shank")
    if not b or not a:
        return ""
    lines = [f"### PT agreement: {label}", "",
             "| | before | after |", "|---|---|---|",
             f"| verdict agreement | {b['verdict']['zone_agree']} of {b['verdict']['n_zone']} | "
             f"{a['verdict']['zone_agree']} of {a['verdict']['n_zone']} |",
             f"| kappa | {_fmt('{:.2f}', b['verdict']['kappa'])} | {_fmt('{:.2f}', a['verdict']['kappa'])} |"]
    for scope in ("trial", "leg"):
        for k in PARAMS:
            x, y = b[scope].get(k), a[scope].get(k)
            if x is None and y is None:
                continue
            lines.append(f"| {k} ICC ({scope}) | {_fmt('{:.2f}', x and x['icc'])} (n {x['n'] if x else 'n/a'}) | "
                         f"{_fmt('{:.2f}', y and y['icc'])} (n {y['n'] if y else 'n/a'}) |")
    return "\n".join(lines) + "\n"


def load(csv_path: str, json_path: str) -> tuple:
    with open(csv_path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    with open(json_path, encoding="utf-8") as f:
        return rows, json.load(f)


def report(before_csv, before_json, after_csv, after_json) -> str:
    rb, sb = load(before_csv, before_json)
    ra, sa = load(after_csv, after_json)
    out = []
    for key in ("fit", "shank"):
        out.append(tracking_table(sb, sa, key))
        h = hold_changes(rb, ra, key)
        out.append(f"Same trials in both runs: {h['same_trials']} (only before {h['only_before']}, only after "
                   f"{h['only_after']}). Gain an alignment: {h['aligned_gained']}; lose one: {h['aligned_lost']}. "
                   f"Gain a shared hold: {h['hold_gained']}; lose one: {h['hold_lost']}.\n")
    out.append(pt_table(sb, sa, "pt_fit", "sensor rotation against shank rotation, as scored in this module (optical gaps not filled)"))
    out.append(pt_table(sb, sa, "pt", "app angle against shank rotation, as scored in this module (optical gaps not filled)"))
    return "\n".join(o for o in out if o)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    for name in ("before-csv", "before-json", "after-csv", "after-json"):
        ap.add_argument(f"--{name}", required=True)
    args = ap.parse_args(argv)
    print(report(args.before_csv, args.before_json, args.after_csv, args.after_json))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
