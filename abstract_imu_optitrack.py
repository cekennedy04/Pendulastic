"""
abstract_imu_optitrack.py
=========================
The abstract's numbers and figure for the phone IMU against OptiTrack, from the
per-trial table imu_optitrack_validation.py writes. Nothing is re-measured
here: this script only aggregates that table.

Three comparisons, all over the swing after the best time alignment:

  sensor_vs_shank  the phone's rotation about its own fitted swing axis against
                   the shank plate's rotation about its swing axis. PRIMARY:
                   the same physical quantity on both instruments.
  app_vs_shank     the angle the app reports (smoothed) against the same
                   shank rotation.
  app_vs_knee      the angle the app reports against the refit knee angle
                   (shank relative to thigh). SECONDARY: a phone on the shank
                   cannot see the thigh, so this difference includes thigh
                   motion and is not a sensor error alone.

Trials are not independent (several per leg, several legs per participant), so
every interval is a percentile bootstrap over PARTICIPANTS: participants are
drawn with replacement and each brings all of its trials.

RMSE and bias need a common zero, so they are over the trials where both
instruments saw a still hold before release. Gain and r are over every aligned
trial. Limits of agreement are imu_optitrack_validation.pooled_tracking's
(repeated-measures form).

No clinical claim is made: nothing here compares anything with a MAS grade.
The per-trial table is local and git-ignored; this script prints and writes
aggregates only. The figure shows per-trial values with no identifier.

Usage:
    .venv\\Scripts\\python.exe abstract_imu_optitrack.py --csv <per-trial csv>
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from typing import Optional

import numpy as np
from scipy import stats as sstats

import imu_optitrack_validation as iov

# name -> (column prefix in the per-trial table, label)
COMPARISONS = {
    "sensor_vs_shank": ("fit", "Phone rotation vs shank rotation"),
    "app_vs_shank": ("shank", "App angle vs shank rotation"),
    "app_vs_knee": ("refit", "App angle vs knee angle"),
}
N_BOOT = 5000
SEED = 20261201
RMSE_MARKS_DEG = (5.0, 10.0)
# A bootstrap interval from fewer participants than this is not reported.
MIN_PARTICIPANTS = 5
# Panel B's axis. Trials beyond it are counted on the panel, not dropped from any number.
BIAS_AXIS_DEG = 30.0


def _to_float(v) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return float("nan")
    return x


def load_rows(path: str) -> list:
    """The per-trial table as dicts, numeric tracking columns as floats."""
    with open(path, newline="", encoding="utf-8") as f:
        raw = list(csv.DictReader(f))
    text = ("status", "lag_source", "orientation", "zero_on_hold", "error")
    rows = []
    for r in raw:
        row = dict(r)
        for k, v in r.items():
            if k.startswith("track_") and not k.endswith(text):
                row[k] = _to_float(v)
        row["thigh_span"] = _to_float(r.get("thigh_span"))
        rows.append(row)
    return rows


def _flagged(row: dict) -> bool:
    v = row.get("optical_flags")
    return isinstance(v, str) and v.strip() != ""


def _spearman(x, y) -> float:
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if np.ptp(x) == 0 or np.ptp(y) == 0:
        return float("nan")
    return float(sstats.spearmanr(x, y)[0])


def bias_against_thigh(held: list, prefix: str) -> Optional[dict]:
    """Rank correlation of the per-trial bias with the thigh's span, and the
    same between participant medians. Spearman, so one wild trial cannot set
    it. None with fewer than 5 trials."""
    pairs = [(r.get(f"track_{prefix}_bias", float("nan")), r.get("thigh_span", float("nan")),
              r["participant"]) for r in held]
    pairs = [p for p in pairs if np.isfinite(p[0]) and np.isfinite(p[1])]
    if len(pairs) < 5:
        return None
    b, t = np.asarray([p[0] for p in pairs]), np.asarray([p[1] for p in pairs])
    out = {"n_trials": len(pairs), "spearman_trials": _spearman(b, t)}
    pids = sorted({p[2] for p in pairs})
    if len(pids) >= MIN_PARTICIPANTS:
        mb = [np.median([p[0] for p in pairs if p[2] == q]) for q in pids]
        mt = [np.median([p[1] for p in pairs if p[2] == q]) for q in pids]
        out.update(n_participants=len(pids),
                   spearman_participant_medians=_spearman(mb, mt))
    return out


def _aligned(rows: list, prefix: str) -> list:
    return [r for r in rows if r.get(f"track_{prefix}_status") == "ok"]


def _held(rows: list, prefix: str) -> list:
    return [r for r in _aligned(rows, prefix)
            if str(r.get(f"track_{prefix}_zero_on_hold")) == "True"]


def _values(rows: list, key: str) -> np.ndarray:
    v = np.asarray([r.get(key, float("nan")) for r in rows], dtype=float)
    return v[np.isfinite(v)]


def cluster_bootstrap(rows: list, key: str, stat=np.median, n_boot: int = N_BOOT,
                      seed: int = SEED) -> Optional[tuple]:
    """95 % percentile interval for stat(key), resampling participants.

    None when there are fewer than MIN_PARTICIPANTS participants with a value.
    """
    by_pid = {}
    for r in rows:
        v = _to_float(r.get(key))
        if np.isfinite(v):
            by_pid.setdefault(r["participant"], []).append(v)
    groups = [np.asarray(v, dtype=float) for v in by_pid.values()]
    if len(groups) < MIN_PARTICIPANTS:
        return None
    rng = np.random.default_rng(seed)
    out = np.empty(n_boot)
    for i in range(n_boot):
        pick = rng.integers(0, len(groups), len(groups))
        out[i] = stat(np.concatenate([groups[j] for j in pick]))
    lo, hi = np.percentile(out, [2.5, 97.5])
    return float(lo), float(hi)


def comparison_summary(rows: list, prefix: str) -> dict:
    """Every aggregate the abstract may quote for one comparison."""
    aligned, held = _aligned(rows, prefix), _held(rows, prefix)
    key = lambda k: f"track_{prefix}_{k}"                 # noqa: E731
    rmse = _values(held, key("rmse"))
    out = {
        "n_trials_aligned": len(aligned),
        "n_trials_hold_seen": len(held),
        "n_participants": len({r["participant"] for r in aligned}),
        "n_participants_hold_seen": len({r["participant"] for r in held}),
    }
    if len(rmse) == 0:
        return out
    per_pid = {}
    for r in held:
        v = r.get(key("rmse"), float("nan"))
        if np.isfinite(v):
            per_pid.setdefault(r["participant"], []).append(v)
    pid_medians = np.asarray([np.median(v) for v in per_pid.values()])
    pooled = iov.pooled_tracking(rows, prefix) or {}
    bias = _values(held, key("bias"))
    thigh_held = _values(held, "thigh_span")
    out.update({
        # The hold-seen set is this comparison's own: the three sets overlap but are
        # not the same trials, so each carries its own counts.
        "n_trials_no_common_zero": len(aligned) - len(held),
        "n_trials_hold_seen_flagged": sum(_flagged(r) for r in held),
        "trials_per_participant_range": [min(len(v) for v in per_pid.values()),
                                         max(len(v) for v in per_pid.values())],
        "bias_share_positive": float(np.mean(bias > 0)) if len(bias) else None,
        "bias_median_deg": float(np.median(bias)) if len(bias) else None,
        "bias_mean_ci": cluster_bootstrap(held, key("bias"), stat=np.mean),
        "thigh_span_median_deg": float(np.median(thigh_held)) if len(thigh_held) else None,
        "bias_against_thigh": bias_against_thigh(held, prefix),
        "rmse_median_deg": float(np.median(rmse)),
        "rmse_median_ci": cluster_bootstrap(held, key("rmse")),
        "rmse_p90_deg": float(np.percentile(rmse, 90)),
        "rmse_share_under": {f"{m:g}": float(np.mean(rmse < m)) for m in RMSE_MARKS_DEG},
        "rmse_participant_median_of_medians_deg": float(np.median(pid_medians)),
        "rmse_participant_median_range_deg": [float(pid_medians.min()),
                                              float(pid_medians.max())],
        "rmse_offset_removed_median_deg": float(np.median(_values(aligned, key("sd")))),
        "gain_median": float(np.median(_values(aligned, key("gain")))),
        "gain_median_ci": cluster_bootstrap(aligned, key("gain")),
        "r_median": float(np.median(_values(aligned, key("r")))),
        "r_under_0p9": int(np.sum(_values(aligned, key("r")) < 0.9)),
        "bias_deg": pooled.get("bias"),
        "loa_deg": [pooled.get("loa_lo"), pooled.get("loa_hi")],
        "delay_sec_median": pooled.get("delay_sec_median"),
    })
    return out


def summarise(rows: list) -> dict:
    groups = sorted({r.get("group", "") for r in rows})
    thigh = _values(rows, "thigh_span")
    return {
        "n_paired_trials": len(rows),
        "n_participants": len({r["participant"] for r in rows}),
        "participants_by_group": {g: len({r["participant"] for r in rows
                                          if r.get("group") == g}) for g in groups},
        "trials_by_group": {g: sum(r.get("group") == g for r in rows) for g in groups},
        "thigh_span_median_deg": float(np.median(thigh)) if len(thigh) else None,
        "bootstrap": {"unit": "participant", "n_boot": N_BOOT, "seed": SEED},
        "comparisons": {name: comparison_summary(rows, prefix)
                        for name, (prefix, _) in COMPARISONS.items()},
    }


def _ci(v) -> str:
    return "n/a" if not v else f"{v[0]:.2f} to {v[1]:.2f}"


def markdown_table(summary: dict) -> str:
    lines = ["| Comparison | Trials (hold seen) | Participants | RMSE median, deg (95 % CI) "
             "| Under 5 deg | Gain median (95 % CI) | r median | Bias, deg (limits of agreement) |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, (_, label) in COMPARISONS.items():
        c = summary["comparisons"][name]
        if "rmse_median_deg" not in c or c.get("bias_deg") is None:
            lines.append(f"| {label} | {c['n_trials_aligned']} ({c['n_trials_hold_seen']}) "
                         f"| {c['n_participants']} "
                         "| n/a | n/a | n/a | n/a | n/a |")
            continue
        lines.append(
            f"| {label} | {c['n_trials_aligned']} ({c['n_trials_hold_seen']}) "
            f"| {c['n_participants']} "
            f"| {c['rmse_median_deg']:.2f} ({_ci(c['rmse_median_ci'])}) "
            f"| {100 * c['rmse_share_under']['5']:.0f} % "
            f"| {c['gain_median']:.2f} ({_ci(c['gain_median_ci'])}) "
            f"| {c['r_median']:.3f} "
            f"| {c['bias_deg']:+.1f} ({c['loa_deg'][0]:+.1f} to {c['loa_deg'][1]:+.1f}) |")
    return "\n".join(lines)


def figure(rows: list, path: str) -> None:
    """Per-trial RMSE (cumulative share) and per-trial bias, three comparisons."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    colours = {"sensor_vs_shank": "#1b6ca8", "app_vs_shank": "#e08a00",
               "app_vs_knee": "#7a7a7a"}
    fig, (ax_a, ax_b) = plt.subplots(1, 2, figsize=(10, 4.2))
    labels, biases = [], []
    for name, (prefix, label) in COMPARISONS.items():
        held = _held(rows, prefix)
        rmse = np.sort(_values(held, f"track_{prefix}_rmse"))
        if len(rmse) == 0:
            continue
        ax_a.step(rmse, np.arange(1, len(rmse) + 1) / len(rmse), where="post",
                  color=colours[name], lw=2, label=f"{label} (n = {len(rmse)})")
        labels.append(label.replace(" vs ", "\nvs "))
        biases.append(_values(held, f"track_{prefix}_bias"))
    ax_a.axvline(5.0, color="k", lw=0.8, ls=":")
    ax_a.set_xlim(0, 20)
    ax_a.set_ylim(0, 1)
    ax_a.set_xlabel("RMSE over the swing, per trial (deg)")
    ax_a.set_ylabel("Share of trials at or below")
    ax_a.legend(frameon=False, fontsize=8, loc="lower right")
    ax_a.set_title("A. Tracking error", loc="left", fontsize=10)
    if biases:
        ax_b.boxplot(biases, showfliers=True, widths=0.5)
        ax_b.set_xticks(range(1, len(labels) + 1))
        ax_b.set_xticklabels(labels, fontsize=8)
    ax_b.axhline(0.0, color="k", lw=0.8)
    ax_b.set_ylim(-BIAS_AXIS_DEG, BIAS_AXIS_DEG)
    outside = int(sum(np.sum(np.abs(v) > BIAS_AXIS_DEG) for v in biases))
    if outside:
        ax_b.text(0.98, 0.02, f"{outside} trial(s) beyond the axis", transform=ax_b.transAxes,
                  ha="right", va="bottom", fontsize=7)
    ax_b.set_ylabel("Mean difference, phone minus OptiTrack, per trial (deg)")
    ax_b.set_title("B. Bias", loc="left", fontsize=10)
    for ax in (ax_a, ax_b):
        ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", required=True,
                    help="per-trial table from imu_optitrack_validation.py (state which run)")
    ap.add_argument("--out-dir", default=None,
                    help="where the summary JSON and the figure go (default: beside the csv)")
    args = ap.parse_args()
    if not os.path.isfile(args.csv):
        raise SystemExit(f"per-trial table not found: {args.csv}")
    out_dir = args.out_dir or os.path.dirname(os.path.abspath(args.csv))
    os.makedirs(out_dir, exist_ok=True)
    rows = load_rows(args.csv)
    if not rows:
        raise SystemExit("the per-trial table has no rows")
    summary = summarise(rows)
    json_path = os.path.join(out_dir, "abstract_imu_optitrack_summary.json")
    fig_path = os.path.join(out_dir, "abstract_imu_optitrack_figure.png")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=1)
    figure(rows, fig_path)
    print(json.dumps(summary, indent=1))
    print()
    print(markdown_table(summary))
    print(f"\nSummary: {json_path}\nFigure:  {fig_path}")


if __name__ == "__main__":
    main()
