"""
lateral_pt_score_term.py
========================
Does the PT score tell controls from patients better with a lateral-motion
term added than without?

Analysis only. Nothing here changes the scorer, HEALTHY_REF, the Rust core or
the app. The score with the extra term exists only inside this module.

What is compared, per trial, on the OptiTrack shank curve:

  base      pendulastic_pt_score.compute_pt_score over a set of Popovic terms:
            the 5 the shipped score sums, and all 7 the pipeline can compute.
  +lateral  the same terms plus one more, built the way the scorer builds
            area_ratio (penalised only above the reference):
                max(0, L - L_ref) / L_ref
            and divided, like every other term, by the number of terms scored.

L is a lateral measure from lateral_swing_components' per-trial table (motion
in step with the swing, as a share of the flexion swing and in degrees).
L_ref is the median of the control participants' values. For a control it is
taken WITHOUT that participant, so nobody is scored against a reference they
helped set. The shipped HEALTHY_REF is used as it is for the other terms.

One value per participant (lateral_motion_by_group.participant_values), then
the area under the ROC curve for control against not-control, with a paired
bootstrap over participants for the difference. Also within the early
recording period alone, because the groups were recorded at different times
and the lateral measure follows the recording date.

Per-trial output is local only; the repository is public. The report gets
aggregates, and nothing for a group of fewer than MIN_CELL participants.

Usage:
    .venv/Scripts/python.exe lateral_pt_score_term.py \
        --report docs/reports/2026-12-02-lateral-pt-score-term.md
    # rebuild the tables from the saved per-trial table:
    .venv/Scripts/python.exe lateral_pt_score_term.py --from-csv --report ...
"""
from __future__ import annotations

import argparse
import csv
import math
import os
import sys
from typing import Callable, Optional, Sequence

import numpy as np

import lateral_motion_by_group as lm

CURVES = (("shank", "OptiTrack shank curve, as recorded"),
          ("shank_filled", "OptiTrack shank curve, dropped frames filled"))
#: (key, label)
LATERAL = (("locked_pct", "motion in step with the swing, % of the flexion swing"),
           ("locked_rms", "motion in step with the swing, RMS (deg)"))
PATIENTS = ("stroke", "MS")
#: Sensitivity: the lateral deviation limited to this, about the most one of
#: the scorer's own one-sided terms can reach.
CAP = 1.0
N_BOOT = 4000
SEED = 20261202
BEGIN, END = lm.BEGIN, lm.END
_NAN = float("nan")


# ── the score with one more term (pure) ──────────────────────────────────────

def term_sets(pt) -> tuple:
    return (("5", "the 5 scored terms", tuple(pt._PARAM_KEYS)),
            ("7", "all 7 Popovic terms", tuple(pt.ALL_PT_KEYS)))


def n_scored(params: dict, ref: dict, keys: Sequence[str]) -> int:
    """The divisor compute_pt_score_breakdown uses: the terms of `keys` this
    trial can score. Rebuilt from the scorer's rule; the tests check it against
    the scorer's own breakdown."""
    def ok(k):
        if ref.get(k, 0.0) == 0:
            return False
        if k == "f":
            return not (params.get(k, 0.0) < 0.1 or params.get("N", 0.0) < 2.0)
        return True
    return sum(1 for k in keys if ok(k)) or len(keys)


def lateral_deviation(value: float, ref: float, cap: Optional[float] = None) -> float:
    """One-sided, like area_ratio: nothing at or below the reference. The
    denominator has the scorer's floor of 0.1. `cap` limits the deviation."""
    dev = max(0.0, value - ref) / max(abs(ref), 0.1)
    return dev if cap is None else min(dev, cap)


def base_and_extended(params: dict, keys: Sequence[str], lateral: float, lateral_ref: float,
                      pt=None, cap: Optional[float] = None) -> tuple:
    """(base score, score with the lateral term). The extended score is the
    base terms re-divided by one more term plus the lateral deviation over the
    same divisor. NaN for the extended score without a lateral value."""
    if pt is None:
        import pendulastic_pt_score as pt
    base = float(pt.compute_pt_score(params, pt.HEALTHY_REF, list(keys)))
    n = n_scored(params, pt.HEALTHY_REF, keys)
    if not (isinstance(lateral, (int, float)) and math.isfinite(lateral)
            and math.isfinite(lateral_ref)):
        return base, _NAN
    return base, (base * n + lateral_deviation(lateral, lateral_ref, cap)) / (n + 1)


def auc(pos: Sequence[float], neg: Sequence[float]) -> float:
    """P(a not-control value is above a control value), ties counted half."""
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    if len(pos) == 0 or len(neg) == 0:
        return _NAN
    d = pos[:, None] - neg[None, :]
    return float(((d > 0).sum() + 0.5 * (d == 0).sum()) / d.size)


def paired_auc(people: list, a: str, b: str, positive: Callable, n_boot: int = N_BOOT,
               seed: int = SEED) -> Optional[dict]:
    """AUC of fields `a` and `b` over the same participants (dicts with
    "group"), control as the negative class and `positive(group)` as the
    positive, and the difference b - a with a percentile interval from
    resampling participants within each class. None when a class is under
    MIN_CELL."""
    ps = [p for p in people if math.isfinite(p.get(a, _NAN)) and math.isfinite(p.get(b, _NAN))]
    neg = [p for p in ps if p["group"] == "control"]
    pos = [p for p in ps if p["group"] != "control" and positive(p["group"])]
    if len(neg) < lm.MIN_CELL or len(pos) < lm.MIN_CELL:
        return {"suppressed": True}
    def both(P, N):
        return (auc([p[a] for p in P], [p[a] for p in N]),
                auc([p[b] for p in P], [p[b] for p in N]))
    a0, b0 = both(pos, neg)
    rng = np.random.default_rng(seed)
    diffs, aa, bb = [], [], []
    for _ in range(n_boot):
        P = [pos[i] for i in rng.integers(0, len(pos), len(pos))]
        N = [neg[i] for i in rng.integers(0, len(neg), len(neg))]
        x, y = both(P, N)
        aa.append(x); bb.append(y); diffs.append(y - x)
    q = lambda v: tuple(float(z) for z in np.percentile(v, [2.5, 97.5]))
    return {"n_control": len(neg), "n_patient": len(pos), "suppressed": False,
            "auc_a": a0, "auc_b": b0, "ci_a": q(aa), "ci_b": q(bb),
            "diff": b0 - a0, "ci_diff": q(diffs)}


def leave_one_out_refs(parts: list) -> dict:
    """{pid: reference}: the median of the control participants' values, and
    for a control the median of the OTHER controls. Empty when fewer than
    MIN_CELL + 1 controls."""
    ctl = {p["pid"]: p["value"] for p in parts if p["group"] == "control"}
    if len(ctl) < lm.MIN_CELL + 1:
        return {}
    everyone = float(np.median(list(ctl.values())))
    return {p["pid"]: float(np.median([v for q, v in ctl.items() if q != p["pid"]]))
            if p["pid"] in ctl else everyone for p in parts}


def usable_trials(rows: list, curve: str, lateral_key: str, keys: Sequence[str],
                  extra: Optional[Callable] = None) -> list:
    """Copies of the set A trials with a scored `curve`, every parameter of
    `keys` finite (a missing one-sided parameter would otherwise score as
    healthy) and a lateral value."""
    rs = []
    for r in lm.select(rows, "opt", "question", extra):
        vals = [r.get(f"opt_{lateral_key}"), r.get(f"{curve}_N")] + [r.get(f"{curve}_{k}") for k in keys]
        if r.get(f"{curve}_status") == "scored" and all(
                isinstance(x, (int, float)) and math.isfinite(x) for x in vals):
            rs.append(dict(r))
    return rs


def people_table(rows: list, curve: str, lateral_key: str, keys: Sequence[str],
                 extra: Optional[Callable] = None, pt=None, cap: Optional[float] = None) -> list:
    """One dict per participant: group, base, extended, lateral, on
    usable_trials; the same trials feed the base and the extended score."""
    rs = usable_trials(rows, curve, lateral_key, keys, extra)
    refs = leave_one_out_refs(lm.participant_values(rs, f"opt_{lateral_key}"))
    if not refs:
        return []
    for r in rs:
        params = {k: r[f"{curve}_{k}"] for k in keys}
        params["N"] = r[f"{curve}_N"]
        r["_base"], r["_ext"] = base_and_extended(params, keys, r[f"opt_{lateral_key}"],
                                                  refs[r["pid"]], pt, cap)
    out = {}
    for field, name in (("_base", "base"), ("_ext", "extended"), (f"opt_{lateral_key}", "lateral")):
        for p in lm.participant_values(rs, field):
            out.setdefault(p["pid"], {"pid": p["pid"], "group": p["group"],
                                      "n_trials": p["n_trials"]})[name] = p["value"]
    return list(out.values())


def add_lateral_columns(rows: list) -> None:
    """opt_locked_rms and opt_locked_pct on each row, as table C7 of the
    components report builds them."""
    for r in rows:
        tip, twist = r.get("opt_tip_locked_rms", _NAN), r.get("opt_twist_locked_rms", _NAN)
        flex = r.get("opt_flex_osc_rms", _NAN)
        ok = all(isinstance(v, (int, float)) and math.isfinite(v) for v in (tip, twist))
        both = math.hypot(tip, twist) if ok else _NAN
        r["opt_locked_rms"] = both
        r["opt_locked_pct"] = (100.0 * both / flex if isinstance(flex, (int, float))
                               and math.isfinite(flex) and flex >= lm.MIN_FLEX_DEG else _NAN)


def term_sizes(rows: list, curve: str, lateral_key: str, keys: Sequence[str], pt=None) -> dict:
    """{group: n, median lateral deviation, median sum of the existing
    deviations}, both before the division by the number of terms."""
    if pt is None:
        import pendulastic_pt_score as pt
    rs = usable_trials(rows, curve, lateral_key, keys)
    refs = leave_one_out_refs(lm.participant_values(rs, f"opt_{lateral_key}"))
    if not refs:
        return {}
    for r in rs:
        params = {k: r[f"{curve}_{k}"] for k in keys}
        params["N"] = r[f"{curve}_N"]
        r["_lat"] = lateral_deviation(r[f"opt_{lateral_key}"], refs[r["pid"]])
        r["_old"] = (pt.compute_pt_score(params, pt.HEALTHY_REF, list(keys))
                     * n_scored(params, pt.HEALTHY_REF, keys))
    lat = lm.group_table(lm.participant_values(rs, "_lat"))
    old = lm.group_table(lm.participant_values(rs, "_old"))
    return {g: {"n": lat[g]["n_participants"], "lateral": lat[g].get("median", _NAN),
                "existing": old.get(g, {}).get("median", _NAN)} for g in lat}


# ── tables ───────────────────────────────────────────────────────────────────

def _f(x, nd=2) -> str:
    return "n/a" if x is None or not math.isfinite(x) else f"{x:.{nd}f}"


def _ci(c) -> str:
    return f"({_f(c[0])} to {_f(c[1])})"


COMPARISONS = (("all patients", lambda g: g in PATIENTS, None),
               ("stroke", lambda g: g == "stroke", None),
               ("MS", lambda g: g == "MS", None),
               ("MS, early period only", lambda g: g == "MS",
                lambda r: lm.period_of(r.get("date")) == "early"))


def build_tables(rows: list, pt=None, n_boot: int = N_BOOT) -> str:
    if pt is None:
        import pendulastic_pt_score as pt
    add_lateral_columns(rows)
    L = ["", "*Generated by `lateral_pt_score_term.py`. Aggregates only. Nothing is shown "
         f"for a class of fewer than {lm.MIN_CELL} participants. AUC is the chance that a "
         "patient scores above a control: 0.5 is a coin toss, 1.0 is perfect. Intervals are "
         f"95 % from {n_boot} resamples of the participants. They are too narrow: the lateral "
         "reference is not estimated again in each resample, and choosing the measure is not "
         "in them. An interval cannot pass 1.00, so 1.00 (1.00 to 1.00) with 4 patients means "
         "no overlap in this sample and nothing more, and a difference whose upper score is "
         "1.00 cannot go below zero.*", ""]
    for curve, cname in CURVES:
        for lat, lname in LATERAL:
            L += [f"### {cname}; lateral term: {lname}", "",
                  "| Terms | Control against | Controls | Patients | AUC without | AUC with "
                  "| With minus without | Lateral measure alone | With minus lateral alone |",
                  "|---|---|---|---|---|---|---|---|---|"]
            for sid, sname, keys in term_sets(pt):
                for cmp_name, positive, extra in COMPARISONS:
                    people = people_table(rows, curve, lat, keys, extra, pt)
                    res = (paired_auc(people, "base", "extended", positive, n_boot)
                           if people else None)
                    if not res or res["suppressed"]:
                        L.append(f"| {sname} | {cmp_name} | a class has n<{lm.MIN_CELL} | | | | | | |")
                        continue
                    alone = paired_auc(people, "lateral", "extended", positive, n_boot)
                    L.append(f"| {sname} | {cmp_name} | {res['n_control']} | {res['n_patient']} | "
                             f"{_f(res['auc_a'])} {_ci(res['ci_a'])} | "
                             f"{_f(res['auc_b'])} {_ci(res['ci_b'])} | "
                             f"{res['diff']:+.2f} {_ci(res['ci_diff'])} | "
                             f"{_f(alone['auc_a'])} {_ci(alone['ci_a'])} | "
                             f"{alone['diff']:+.2f} {_ci(alone['ci_diff'])} |")
            L.append("")
    L += [f"### Sensitivity: the lateral deviation limited to {CAP:g}", "",
          "Without a limit the lateral term can outweigh the other terms together. Control "
          "against all patients.", "",
          "| Curve | Lateral term | Terms | AUC without | AUC with, limited | With minus without |",
          "|---|---|---|---|---|---|"]
    for curve, cname in CURVES:
        for lat, lname in LATERAL:
            for sid, sname, keys in term_sets(pt):
                people = people_table(rows, curve, lat, keys, None, pt, CAP)
                res = (paired_auc(people, "base", "extended", COMPARISONS[0][1], n_boot)
                       if people else None)
                if res and not res["suppressed"]:
                    L.append(f"| {cname} | {lname} | {sname} | {_f(res['auc_a'])} | "
                             f"{_f(res['auc_b'])} {_ci(res['ci_b'])} | "
                             f"{res['diff']:+.2f} {_ci(res['ci_diff'])} |")
    L += ["", "### How large the lateral term is beside the others", "",
          "Median over participants of the deviations before they are divided by the number "
          "of terms; 5 scored terms, curve as recorded.", "",
          "| Lateral term | Group | Participants | Lateral deviation | Sum of the 5 existing deviations |",
          "|---|---|---|---|---|"]
    for lat, lname in LATERAL:
        for g, cell in term_sizes(rows, CURVES[0][0], lat, term_sets(pt)[0][2], pt).items():
            L.append(f"| {lname} | {g} | "
                     + (f"n<{lm.MIN_CELL} | | |" if cell["n"] < lm.MIN_CELL else
                        f"{cell['n']} | {_f(cell['lateral'])} | {_f(cell['existing'])} |"))
    L += ["", "### Trials behind the tables", "",
          "| Curve | Trials in set A with a lateral value | of them scored and used |",
          "|---|---|---|"]
    setA = [r for r in lm.select(rows, "opt", "question")
            if math.isfinite(r.get("opt_locked_pct", _NAN))]
    for curve, cname in CURVES:
        L.append(f"| {cname} | {len(setA)} | "
                 f"{len(usable_trials(rows, curve, 'locked_pct', term_sets(pt)[1][2]))} |")
    L.append("")
    return "\n".join(L)


# ── the corpus (reads recordings; not exercised by the tests) ────────────────

def score_trials(rows: list, limit: Optional[int] = None) -> list:
    """{trial_key, <curve>_status, <curve>_<param>} for every trial with a take."""
    import control_pt_score_distribution as cpd
    import imu_optitrack_validation as v
    import pendulastic_pt_score as pt

    out = []
    todo = [r for r in rows if r.get("optitrack_path")][:limit]
    for n, row in enumerate(todo):
        rec = {"trial_key": row["trial_key"]}
        try:
            opt = v.optical_curves(row["optitrack_path"])
            flex = opt["shank_flex"]
            for curve, y in (("shank", flex), ("shank_filled", cpd.fill_gaps(opt["t"], flex))):
                res = cpd.score_angle(opt["t"], 180.0 - y)
                rec[f"{curve}_status"] = res["status"]
                for k in pt.ALL_PT_KEYS:
                    rec[f"{curve}_{k}"] = (res.get("params") or {}).get(k, "")
        except Exception as exc:                        # noqa: BLE001
            rec["shank_status"] = rec["shank_filled_status"] = f"error: curve {type(exc).__name__}"
        out.append(rec)
        print(f"\r{n + 1}/{len(todo)}", end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)
    return out


def write_scores(path: str, recs: list) -> None:
    fields = sorted({k for r in recs for k in r}, key=lambda k: (k != "trial_key", k))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(recs)


def read_scores(path: str) -> dict:
    out = {}
    with open(path, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            rec = {}
            for k, val in r.items():
                if k == "trial_key" or k.endswith("_status"):
                    rec[k] = val
                else:
                    try:
                        rec[k] = float(val)
                    except (TypeError, ValueError):
                        rec[k] = _NAN
            out[r["trial_key"]] = rec
    return out


def join(lateral_rows: list, scores: dict) -> list:
    return [{**r, **scores.get(r["trial_key"], {})} for r in lateral_rows]


def main(argv=None) -> int:
    import batch_imu_vs_optitrack_rmse as batch
    import lateral_swing_components as sc

    out_dir = os.path.join(batch.BASE_DIR, "Model_Analysis_Outputs", "lateral_by_group")
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", help="markdown report whose generated block is rewritten")
    ap.add_argument("--lateral-csv",
                    default=os.path.join(out_dir, "lateral_swing_components_trials.csv"),
                    help="per-trial table written by lateral_swing_components.py (local)")
    ap.add_argument("--scores-csv", default=os.path.join(out_dir, "lateral_pt_score_term_trials.csv"),
                    help="local per-trial PT parameters; keep it out of the repository")
    ap.add_argument("--from-csv", action="store_true", help="score nothing, rebuild from --scores-csv")
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args(argv)

    if not a.from_csv:
        import control_pt_score_distribution as cpd
        rows, notes = cpd.discover()
        write_scores(a.scores_csv, score_trials(rows, a.limit))
        print(f"discovery notes: {notes}\nper-trial scores (local): {a.scores_csv}", file=sys.stderr)
    block = build_tables(join(lm.read_per_trial(a.lateral_csv), read_scores(a.scores_csv)))
    if a.report:
        sc.write_report(a.report, block)
    else:
        print(block)
    return 0


if __name__ == "__main__":
    sys.exit(main())
