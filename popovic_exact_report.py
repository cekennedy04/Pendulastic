"""
popovic_exact_report.py
=======================
Tables for the published PT score (popovic_pt_score.py) against the app's
current score, from the per-trial JSON popovic_exact_collect.py writes.

Reads no recordings. Writes a local Excel workbook (per-trial rows: keep it
out of the repository) and prints the aggregate tables.

Rules, all from the paper unless marked "ours":
  subject        one leg in one session (the paper tested one leg per person).
  subject value  the mean of that leg's trials (the paper: three trials).
  healthy value  the mean over control legs of those means, baseline sessions,
                 trials in excluded_trials.json left out (ours: which legs).
  control score  each control leg against healthy values derived WITHOUT that
                 person (ours: leave one person out, so no leg grades itself).
  gate           "all" scores every measured trial, as the paper does;
                 "gated" keeps only trials the app's current gates accept.

Usage:
    .venv/Scripts/python.exe popovic_exact_report.py --trials <dir>/trials.json \
        --xlsx <dir>/popovic_exact_pt_score.xlsx
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict

import numpy as np

import popovic_pt_score as pop

CURVES = ("shank_filled", "loader", "phone_stored", "phone_screen")
CURVE_LABELS = {
    "shank_filled": "OptiTrack shank, gaps filled",
    "loader": "OptiTrack knee angle (loader)",
    "phone_stored": "phone, stored (detrend on)",
    "phone_screen": "phone, on-screen (detrend off)",
}
GATES = ("all", "gated")


# ── selection ────────────────────────────────────────────────────────────────

def why_not_used(trial: dict, curve: str, gate: str) -> str:
    """'' when the trial's curve is used under `gate`, else the reason."""
    c = trial["curves"].get(curve)
    if c is None:
        return "no such curve"
    if c["status"] != "measured":
        return c["status"]
    if trial["excluded"]:
        return "in excluded_trials.json"
    if gate == "gated" and not c["gate_passes"]:
        return "refused by the app's gate: " + c["gate_reason"]
    return ""


def legs(trials: list, curve: str, gate: str) -> dict:
    """{leg_key: {"pid", "group", "baseline", "trials": [curve dicts]}}."""
    out = {}
    for t in trials:
        if why_not_used(t, curve, gate):
            continue
        leg = out.setdefault(t["leg_key"], {"pid": t["pid"], "group": t["group"],
                                            "baseline": t["baseline"], "trials": []})
        leg["trials"].append(t["curves"][curve])
    for leg in out.values():
        leg["mean"] = pop.mean_params(c["popovic"] for c in leg["trials"])
        leg["current_pt"] = float(np.mean([c["current_pt"] for c in leg["trials"]]))
    return out


def reference(leg_map: dict, without_pid=None):
    """Healthy values: mean over baseline control legs, optionally without one
    person. None if no leg is left."""
    means = [leg["mean"] for leg in leg_map.values()
             if leg["group"] == "control" and leg["baseline"] and leg["pid"] != without_pid]
    return pop.healthy_reference(means)


REFERENCE_CURVE = "shank_filled"


def scored(trials: list, curve: str, gate: str) -> dict:
    """Legs of `curve`, scored against healthy values from REFERENCE_CURVE.
    Too few control people have phone data, so phone curves never supply
    their own healthy values."""
    lm = legs(trials, curve, gate)
    return score_legs(lm, lm if curve == REFERENCE_CURVE or not curve.startswith("phone")
                      else legs(trials, REFERENCE_CURVE, gate))


def score_legs(leg_map: dict, ref_map: dict = None) -> dict:
    """Adds "popovic" (leg mean against the reference; controls against the
    leave-one-person-out reference), "terms" and "trial_scores" to each leg.
    Healthy values come from `ref_map` (default: `leg_map` itself)."""
    ref_map = leg_map if ref_map is None else ref_map
    full = reference(ref_map)
    for leg in leg_map.values():
        ref = reference(ref_map, leg["pid"]) if leg["group"] == "control" else full
        leg["ref_is_loo"] = leg["group"] == "control"
        if ref is None:
            leg["popovic"], leg["terms"], leg["trial_scores"] = None, None, []
            continue
        leg["popovic"] = pop.popovic_score(leg["mean"], ref)
        leg["terms"] = pop.popovic_terms(leg["mean"], ref)
        leg["trial_scores"] = [pop.popovic_score(c["popovic"], ref) for c in leg["trials"]]
    return leg_map


# ── statistics ───────────────────────────────────────────────────────────────

def icc_1_1(groups: list) -> float:
    """One-way random ICC(1,1) over groups of repeated scores (unequal sizes
    allowed; k0 per Shrout & Fleiss). nan when it cannot be formed."""
    groups = [np.asarray(g, float) for g in groups if len(g) >= 2]
    n = len(groups)
    if n < 2:
        return float("nan")
    sizes = np.array([len(g) for g in groups], float)
    total = sizes.sum()
    grand = np.concatenate(groups).mean()
    msb = sum(s * (g.mean() - grand) ** 2 for s, g in zip(sizes, groups)) / (n - 1)
    msw = sum(((g - g.mean()) ** 2).sum() for g in groups) / (total - n)
    k0 = (total - (sizes ** 2).sum() / total) / (n - 1)
    den = msb + (k0 - 1) * msw
    return float((msb - msw) / den) if den > 0 else float("nan")


def within_sd(groups: list) -> float:
    groups = [np.asarray(g, float) for g in groups if len(g) >= 2]
    if not groups:
        return float("nan")
    ss = sum(((g - g.mean()) ** 2).sum() for g in groups)
    return float(np.sqrt(ss / sum(len(g) - 1 for g in groups)))


def auc(neg: list, pos: list) -> float:
    """P(score of a `pos` leg > score of a `neg` leg), ties half."""
    if not neg or not pos:
        return float("nan")
    neg, pos = np.asarray(neg, float), np.asarray(pos, float)
    gt = (pos[:, None] > neg[None, :]).sum() + 0.5 * (pos[:, None] == neg[None, :]).sum()
    return float(gt / (len(neg) * len(pos)))


def pct(values, q) -> float:
    return float(np.percentile(values, q)) if len(values) else float("nan")


# ── tables ───────────────────────────────────────────────────────────────────

def table_reference(trials):
    head = ["curve", "gate", "control legs", "people", "trials"] + list(pop.KEYS)
    rows = [head]
    for curve in CURVES:
        for gate in GATES:
            lm = legs(trials, curve, gate)
            ctl = {k: v for k, v in lm.items() if v["group"] == "control" and v["baseline"]}
            ref = reference(lm)
            if not ref:
                continue
            pids = sorted({v["pid"] for v in ctl.values()})
            rows.append([CURVE_LABELS[curve], gate, len(ctl), len(pids),
                         sum(len(v["trials"]) for v in ctl.values())] + [ref[k] for k in pop.KEYS])
            loo = [reference(lm, p) for p in pids]
            loo = [r for r in loo if r]
            if loo:
                rows.append(["", "leave-one-person-out range", "", "", ""]
                            + [f"{min(r[k] for r in loo):.3f} to {max(r[k] for r in loo):.3f}"
                               for k in pop.KEYS])
            sd = {k: float(np.std([v["mean"][k] for v in ctl.values()], ddof=1)) if len(ctl) > 1
                  else float("nan") for k in pop.KEYS}
            rows.append(["", "SD across control legs", "", "", ""] + [sd[k] for k in pop.KEYS])
    rows.append(["Popovic-Maneski 2018, Table II (n=6)", "mean", 6, 6, 18]
                + [pop.PUBLISHED_HEALTHY_GROUP[k][0] for k in pop.KEYS])
    rows.append(["", "SD", "", "", ""] + [pop.PUBLISHED_HEALTHY_GROUP[k][1] for k in pop.KEYS])
    return rows


def table_groups(trials):
    head = ["curve", "gate", "group", "legs", "people",
            "published score: median", "P25", "P75", "max",
            "current score: median", "P25", "P75", "max"]
    rows = [head]
    for curve in CURVES:
        for gate in GATES:
            lm = scored(trials, curve, gate)
            for group in ("control", "stroke", "MS", "ungrouped"):
                g = [v for v in lm.values() if v["group"] == group and v["popovic"] is not None]
                if not g:
                    continue
                ps = [v["popovic"] for v in g]
                cs = [v["current_pt"] for v in g]
                rows.append([CURVE_LABELS[curve], gate, group, len(g), len({v["pid"] for v in g}),
                             pct(ps, 50), pct(ps, 25), pct(ps, 75), max(ps),
                             pct(cs, 50), pct(cs, 25), pct(cs, 75), max(cs)])
    return rows


def table_separation(trials):
    head = ["curve", "gate", "control legs", "patient legs",
            "AUC published score", "AUC current score",
            "patient legs above every control (published)",
            "patient legs above every control (current)"]
    rows = [head]
    for curve in CURVES:
        for gate in GATES:
            lm = scored(trials, curve, gate)
            ctl = [v for v in lm.values() if v["group"] == "control" and v["popovic"] is not None]
            pat = [v for v in lm.values() if v["group"] in ("stroke", "MS") and v["popovic"] is not None]
            if not ctl or not pat:
                continue
            cp, pp_ = [v["popovic"] for v in ctl], [v["popovic"] for v in pat]
            cc, pc = [v["current_pt"] for v in ctl], [v["current_pt"] for v in pat]
            rows.append([CURVE_LABELS[curve], gate, len(ctl), len(pat), auc(cp, pp_), auc(cc, pc),
                         f"{sum(x > max(cp) for x in pp_)} of {len(pat)}",
                         f"{sum(x > max(cc) for x in pc)} of {len(pat)}"])
    return rows


def table_retest(trials):
    head = ["curve", "legs with 2+ trials", "trials",
            "published: ICC(1,1)", "published: within-leg SD", "published: SD / median",
            "current: ICC(1,1)", "current: within-leg SD", "current: SD / median"]
    rows = [head]
    for curve in CURVES:
        lm = scored(trials, curve, "gated")
        g = [v for v in lm.values() if v["popovic"] is not None and len(v["trials"]) >= 2]
        if len(g) < 2:
            continue
        pg = [v["trial_scores"] for v in g]
        cg = [[c["current_pt"] for c in v["trials"]] for v in g]
        pm = float(np.median(np.concatenate(pg)))
        cm = float(np.median(np.concatenate(cg)))
        rows.append([CURVE_LABELS[curve], len(g), sum(len(x) for x in pg),
                     icc_1_1(pg), within_sd(pg), within_sd(pg) / pm if pm else float("nan"),
                     icc_1_1(cg), within_sd(cg), within_sd(cg) / cm if cm else float("nan")])
    return rows


def table_gate(trials):
    """What the app's gate does to the published score's repeatability."""
    head = ["curve", "gate", "trials used", "legs with 2+ trials", "ICC(1,1)", "within-leg SD",
            "largest single-trial score"]
    rows = [head]
    for curve in CURVES:
        for gate in GATES:
            lm = scored(trials, curve, gate)
            g = [v["trial_scores"] for v in lm.values() if v["popovic"] is not None and len(v["trials"]) >= 2]
            if len(g) < 2:
                continue
            rows.append([CURVE_LABELS[curve], gate, sum(len(v["trials"]) for v in lm.values()), len(g),
                         icc_1_1(g), within_sd(g), float(max(np.concatenate(g)))])
    return rows


def table_phone_vs_optical(trials, phone="phone_stored", optical="shank_filled", gate="gated"):
    """Same trial, two instruments, scored against the OPTICAL healthy values
    (too few control people have phone data to derive phone ones)."""
    lm = legs(trials, optical, gate)
    ref = reference(lm)
    head = ["quantity", "paired trials", "mean phone - optical", "median phone - optical",
            "mean |difference|", "median |difference|", "optical SD across trials"]
    rows = [head]
    if not ref:
        return rows
    pairs = [(t["curves"][phone], t["curves"][optical]) for t in trials
             if not why_not_used(t, phone, gate) and not why_not_used(t, optical, gate)]
    if not pairs:
        return rows

    def add(name, a, b):
        a, b = np.asarray(a, float), np.asarray(b, float)
        sd = float(np.std(b, ddof=1)) if len(b) > 1 else float("nan")
        rows.append([name, len(a), float(np.mean(a - b)), float(np.median(a - b)),
                     float(np.mean(np.abs(a - b))), float(np.median(np.abs(a - b))), sd])

    for k in pop.KEYS:
        add(k, [p["popovic"][k] for p, _ in pairs], [o["popovic"][k] for _, o in pairs])
    add("published score (single trial)",
        [pop.popovic_score(p["popovic"], ref) for p, _ in pairs],
        [pop.popovic_score(o["popovic"], ref) for _, o in pairs])
    add("current score (single trial)",
        [p["current_pt"] for p, _ in pairs], [o["current_pt"] for _, o in pairs])
    return rows


def table_terms(trials, curve="shank_filled", gate="gated"):
    head = ["group", "legs"] + [f"term: {k}" for k in pop.KEYS] + ["score (mean of legs)"]
    rows = [head]
    lm = scored(trials, curve, gate)
    for group in ("control", "stroke", "MS", "ungrouped"):
        g = [v for v in lm.values() if v["group"] == group and v["terms"] is not None]
        if g:
            rows.append([group, len(g)] + [float(np.mean([v["terms"][k] for v in g])) for k in pop.KEYS]
                        + [float(np.mean([v["popovic"] for v in g]))])
    return rows


def table_bands(trials):
    """Control-only candidates for the app's bands. No clinical grade is used."""
    head = ["curve", "gate", "control legs", "median", "P75", "P90", "max",
            "mean + 2 SD", "patient legs above P90", "patient legs above max"]
    rows = [head]
    for curve in CURVES:
        for gate in GATES:
            lm = scored(trials, curve, gate)
            ctl = [v["popovic"] for v in lm.values() if v["group"] == "control" and v["popovic"] is not None]
            pat = [v["popovic"] for v in lm.values() if v["group"] in ("stroke", "MS") and v["popovic"] is not None]
            if len(ctl) < 3:
                continue
            rows.append([CURVE_LABELS[curve], gate, len(ctl), pct(ctl, 50), pct(ctl, 75), pct(ctl, 90),
                         max(ctl), float(np.mean(ctl) + 2 * np.std(ctl, ddof=1)),
                         f"{sum(x > pct(ctl, 90) for x in pat)} of {len(pat)}",
                         f"{sum(x > max(ctl) for x in pat)} of {len(pat)}"])
    return rows


def table_cut_uncertainty(trials, n_boot: int = 2000, seed: int = 0):
    """How far the control-derived cut moves when control PEOPLE are resampled."""
    head = ["curve", "control legs", "people", "statistic", "value", "bootstrap 2.5 %", "bootstrap 97.5 %"]
    rows = [head]
    rng = np.random.default_rng(seed)
    for curve in ("shank_filled", "loader"):
        lm = scored(trials, curve, "gated")
        by_pid = defaultdict(list)
        for v in lm.values():
            if v["group"] == "control" and v["popovic"] is not None:
                by_pid[v["pid"]].append(v["popovic"])
        pids = sorted(by_pid)
        if len(pids) < 3:
            continue
        stats = {"90th percentile": lambda x: pct(x, 90), "largest": max,
                 "mean + 2 SD": lambda x: float(np.mean(x) + 2 * np.std(x, ddof=1))}
        every = [s for p in pids for s in by_pid[p]]
        for name, fn in stats.items():
            boot = []
            for _ in range(n_boot):
                pick = [s for p in rng.choice(pids, len(pids)) for s in by_pid[p]]
                if len(pick) > 1:
                    boot.append(fn(pick))
            rows.append([CURVE_LABELS[curve], len(every), len(pids), name, fn(every),
                         pct(boot, 2.5), pct(boot, 97.5)])
    return rows


def table_release_height(trials, curve="shank_filled"):
    """Three terms are in absolute units, so the score moves with how far the
    leg fell (A0). Control trials, by third of A0."""
    head = ["A0 third", "control trials", "A0 range deg", "published score (median)",
            "current score (median)"]
    rows = [head]
    lm = scored(trials, curve, "gated")
    pts_ = [(c["A0_deg"], s, c["current_pt"]) for v in lm.values()
            if v["group"] == "control" and v["popovic"] is not None
            for c, s in zip(v["trials"], v["trial_scores"])]
    if len(pts_) < 6:
        return rows
    pts_.sort()
    for name, part in zip(("lowest", "middle", "highest"), np.array_split(np.array(pts_), 3)):
        rows.append([name, len(part), f"{part[0, 0]:.0f} to {part[-1, 0]:.0f}",
                     float(np.median(part[:, 1])), float(np.median(part[:, 2]))])
    return rows


def table_trial_count(trials):
    """One trial against the leg's all-trial score, and the bias of averaging
    scores instead of parameters."""
    head = ["curve", "legs with 3+ trials", "mean |single trial - leg score|",
            "90th percentile of that", "mean of trial scores minus score of mean parameters"]
    rows = [head]
    for curve in CURVES:
        lm = scored(trials, curve, "gated")
        g = [v for v in lm.values() if v["popovic"] is not None and len(v["trials"]) >= 3]
        if not g:
            continue
        d = np.concatenate([np.abs(np.array(v["trial_scores"]) - v["popovic"]) for v in g])
        bias = float(np.mean([np.mean(v["trial_scores"]) - v["popovic"] for v in g]))
        rows.append([CURVE_LABELS[curve], len(g), float(d.mean()), pct(d, 90), bias])
    return rows


def table_window(trials):
    head = ["curve", "group", "trials", "N in window (mean)", "N with no window (mean)",
            "trials where they differ"]
    rows = [head]
    for curve in CURVES:
        for group in ("control", "stroke", "MS"):
            cs = [t["curves"][curve]["popovic"] for t in trials
                  if t["group"] == group and not why_not_used(t, curve, "all")]
            if cs:
                rows.append([CURVE_LABELS[curve], group, len(cs),
                             float(np.mean([c["N"] for c in cs])),
                             float(np.mean([c["N_no_window"] for c in cs])),
                             sum(c["N"] != c["N_no_window"] for c in cs)])
    return rows


def table_legs(trials):
    head = ["curve", "gate", "leg (id_side_session)", "group", "baseline", "trials used",
            "healthy values from", "published score", "current score (mean of trials)"] \
        + [f"mean {k}" for k in pop.KEYS] + [f"term {k}" for k in pop.KEYS]
    rows = [head]
    for curve in CURVES:
        for gate in GATES:
            lm = scored(trials, curve, gate)
            for key in sorted(lm):
                v = lm[key]
                rows.append([CURVE_LABELS[curve], gate, key, v["group"], v["baseline"], len(v["trials"]),
                             "controls without this person" if v["ref_is_loo"] else "all controls",
                             v["popovic"], v["current_pt"]]
                            + [v["mean"][k] for k in pop.KEYS]
                            + [(v["terms"] or {}).get(k) for k in pop.KEYS])
    return rows


def table_trials(trials):
    head = ["trial", "group", "baseline", "curve", "used (all)", "why not (all)",
            "used (gated)", "why not (gated)", "A0 deg", "duration s", "flags",
            "current score"] + list(pop.KEYS) + ["N_no_window"]
    rows = [head]
    for t in sorted(trials, key=lambda r: r["trial_key"]):
        for curve in CURVES:
            c = t["curves"].get(curve)
            if c is None:
                continue
            wa, wg = why_not_used(t, curve, "all"), why_not_used(t, curve, "gated")
            p = c.get("popovic") or {}
            rows.append([t["trial_key"], t["group"], t["baseline"], CURVE_LABELS[curve],
                         "yes" if not wa else "no", wa, "yes" if not wg else "no", wg,
                         c.get("A0_deg"), c.get("duration_s"), c.get("flags", ""), c.get("current_pt")]
                        + [p.get(k) for k in pop.KEYS] + [p.get("N_no_window")])
    return rows


README = [
    ["Published PT score (Popovic-Maneski et al. 2018, equation 1) on the Pendulastic corpus"],
    [""],
    ["Question", "What does the app's score become if it is computed exactly as published, with healthy "
                 "values measured on our own controls, and how does it compare with the current score?"],
    ["Source", "Popovic-Maneski L, Aleksic A, Metani A, Bergeron V, Cobeljic R, Popovic DB. IEEE Trans Neural "
               "Syst Rehabil Eng 2018;26(1):181-187. https://doi.org/10.1109/TNSRE.2017.2771466 (PubMed)."],
    ["Formula", "PT = sum over R2n, N, phi_max, omega_max, omega_min, f of |subject - healthy| / (7 * healthy) "
                "+ |area% subject - area% healthy| / 700. Two-sided. Nothing refused."],
    ["Subject", "One leg in one session; its value is the mean of that leg's trials (the paper: three trials)."],
    ["Healthy", "Mean over control legs (baseline sessions) of the leg means. Controls are scored against "
                "healthy values derived without that person."],
    ["Signal handling", "Unchanged: release detection, drift correction, neutral angle, smoothing, oscillation "
                        "window and abs() are the scorer's own. Only what is measured on the curve changed."],
    ["Gate", "'all' = every measured trial, as the paper does. 'gated' = only trials the app's current gates "
             "accept (excursion 30-120 deg, 2 s minimum, an oscillation found)."],
    ["Curves", "OptiTrack shank with gaps filled; OptiTrack knee angle (loader); phone replay, stored and "
               "on-screen conventions. Phone legs are ALWAYS scored against the OptiTrack shank healthy "
               "values (one control person has phone data, too few to derive phone ones)."],
    ["R2n", "A1 is the start angle minus the first minimum, signed, as the paper words it. The app scorer's "
            "own R2n adds the trough's distance from neutral and cannot go below 0.625; it is not used here."],
    ["Cautions", "No score here is compared with a MAS grade. Group is confounded with recording period "
                 "(lateral tilt reads higher after 2026-08-01). Every control leg is assumed healthy, none was "
                 "examined. The paper's printed healthy scores (0.38-0.93) cannot be reproduced from its own "
                 "equation and Table II, so its '< 1' line is not used."],
    ["Privacy", "Per-trial and per-leg sheets carry numeric participant IDs. Keep this workbook local."],
    ["Scripts", "popovic_pt_score.py, popovic_exact_collect.py, popovic_exact_report.py (repository root)."],
]


def build(trials: list) -> dict:
    return {
        "README": README,
        "healthy_values": table_reference(trials),
        "groups": table_groups(trials),
        "separation": table_separation(trials),
        "test_retest": table_retest(trials),
        "gate_effect": table_gate(trials),
        "phone_vs_optical": table_phone_vs_optical(trials),
        "terms": table_terms(trials),
        "band_candidates": table_bands(trials),
        "cut_uncertainty": table_cut_uncertainty(trials),
        "release_height": table_release_height(trials),
        "trials_per_score": table_trial_count(trials),
        "N_window": table_window(trials),
        "leg_rows": table_legs(trials),
        "trial_rows": table_trials(trials),
    }


def _fmt(x) -> str:
    if isinstance(x, float):
        return "nan" if x != x else f"{x:.3f}"
    return "" if x is None else str(x)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--trials", required=True, nargs="+",
                    help="one or more JSON files from popovic_exact_collect.py (shards are merged)")
    ap.add_argument("--xlsx", help="local workbook; keep it out of the repository")
    a = ap.parse_args(argv)
    merged = {}
    for path in a.trials:
        with open(path, encoding="utf-8") as fh:
            for t in json.load(fh)["trials"]:
                merged[t["trial_key"]] = t
    sheets = build(list(merged.values()))
    for name, rows in sheets.items():
        if name in ("README", "leg_rows", "trial_rows"):
            continue
        print(f"\n## {name}")
        for r in rows:
            print(" | ".join(_fmt(x) for x in r))
    if a.xlsx:
        from openpyxl import Workbook
        from openpyxl.styles import Font
        wb = Workbook()
        wb.remove(wb.active)
        for name, rows in sheets.items():
            ws = wb.create_sheet(name)
            for r in rows:
                ws.append([None if (isinstance(x, float) and x != x) else x for x in r])
            if name != "README":
                for cell in ws[1]:
                    cell.font = Font(bold=True)
                ws.freeze_panes = "A2"
        wb.save(a.xlsx)
        print(f"\nworkbook: {a.xlsx}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
