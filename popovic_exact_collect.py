"""
popovic_exact_collect.py
========================
Per-trial parameters for the published PT score (popovic_pt_score.py) and for
the app's current score, on every trial's phone and OptiTrack curves.

Analysis only: reads recordings in place, writes one local JSON (per-trial,
so it stays OUT of the repository). popovic_exact_report.py turns that JSON
into the tables and the workbook.

Curves, as in control_pt_score_distribution.py:
  phone_screen   app angle replayed from raw phone samples, detrend off
  phone_stored   the same, detrend on
  shank_filled   OptiTrack shank plate about its swing axis, gaps interpolated
  loader         OptiTrack knee angle from pendulastic_pt_score.load_optitrack

Usage:
    .venv/Scripts/python.exe popovic_exact_collect.py --out <local dir>/trials.json
    # about 40 s a trial; --shard k/n with one --out each runs n side by side
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

import control_pt_score_distribution as cpd
import pendulastic_pt_score as pts
import popovic_pt_score as pop

CURVES = ("phone_screen", "phone_stored", "shank_filled", "loader")


def measure(t, angle, detrend: bool) -> dict:
    """Everything both scores need from one curve, as plain numbers."""
    try:
        p = pts.compute_pt_params(np.asarray(t, float), np.asarray(angle, float), detrend=detrend)
    except Exception as exc:                                    # noqa: BLE001
        return {"status": f"error: scorer raised {type(exc).__name__}"}
    if not p:
        return {"status": "no swing found"}
    est = pts.mas_estimate(p)
    return {
        "status": "measured",
        "gate_passes": bool(est["interpretable"]),
        "gate_reason": "" if est["interpretable"] else str(est["reason"])[:60],
        "A0_deg": float(p["A0_deg"]),
        "duration_s": float(p["t_r"][-1] - p["t_r"][0]),
        "flags": "|".join(p.get("quality_flags") or []),
        "current_pt": float(pts.compute_pt_score(p)),
        "current_params": {k: float(p[k]) for k in pts.ALL_PT_KEYS},
        "popovic": pop.popovic_params(p),
    }


def collect(row: dict) -> dict:
    import imu_optitrack_validation as v
    out = {k: row[k] for k in ("trial_key", "pid", "group", "leg", "condition", "leg_key",
                               "baseline", "excluded")}
    out["curves"] = {}
    if row.get("phone"):
        try:
            ph = cpd.replay_phone(row["phone"])
            out["curves"]["phone_screen"] = measure(ph["t"], ph["angle"], detrend=False)
            out["curves"]["phone_stored"] = measure(ph["t"], ph["angle"], detrend=True)
        except Exception as exc:                                # noqa: BLE001
            why = str(exc) if isinstance(exc, cpd.PhoneTrialUnusable) else type(exc).__name__
            for c in ("phone_screen", "phone_stored"):
                out["curves"][c] = {"status": f"error: replay, {why}"}
    if row.get("optitrack_path"):
        try:
            opt = v.optical_curves(row["optitrack_path"])
            flex = opt["shank_flex"]
            out["curves"]["shank_filled"] = measure(opt["t"], 180.0 - cpd.fill_gaps(opt["t"], flex),
                                                    detrend=True)
        except Exception as exc:                                # noqa: BLE001
            out["curves"]["shank_filled"] = {"status": f"error: curve {type(exc).__name__}"}
        try:
            t, ang = pts.load_optitrack(row["optitrack_path"])
            out["curves"]["loader"] = measure(t, ang, detrend=True)
        except Exception as exc:                                # noqa: BLE001
            out["curves"]["loader"] = {"status": f"error: curve {type(exc).__name__}"}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, help="local JSON; keep it out of the repository")
    ap.add_argument("--shard", default="0/1",
                    help="k/n: take every n-th trial starting at k, to run n processes side by side "
                         "(each with its own --out)")
    a = ap.parse_args(argv)
    k, n_shards = (int(x) for x in a.shard.split("/"))
    done = {}
    if os.path.exists(a.out):
        with open(a.out, encoding="utf-8") as fh:
            done = {r["trial_key"]: r for r in json.load(fh)["trials"]}
    rows, notes = cpd.discover()
    rows = sorted(rows, key=lambda r: r["trial_key"])[k::n_shards]
    for n, row in enumerate(rows):
        if row["trial_key"] not in done:
            done[row["trial_key"]] = collect(row)
            if n % 10 == 0:
                _save(a.out, done, notes)
        print(f"{n + 1}/{len(rows)}", file=sys.stderr, flush=True)
    _save(a.out, done, notes)
    return 0


def _save(path, done, notes):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"formula": pop.FORMULA_ID, "current_formula": pts.SCORE_FORMULA_ID,
                   "notes": notes, "trials": list(done.values())}, fh)
    os.replace(tmp, path)


if __name__ == "__main__":
    sys.exit(main())
