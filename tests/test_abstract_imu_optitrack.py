"""abstract_imu_optitrack: aggregation only, on synthetic per-trial rows."""
import csv

import numpy as np
import pytest

import abstract_imu_optitrack as ab


def _row(pid, prefix_vals, held=True, status="ok", group="MS"):
    row = {"participant": pid, "group": group, "thigh_span": 12.0, "optical_flags": ""}
    for prefix, (rmse, bias, gain, r) in prefix_vals.items():
        n = 100.0
        row.update({
            f"track_{prefix}_status": status, f"track_{prefix}_zero_on_hold": str(held),
            f"track_{prefix}_rmse": rmse if held else float("nan"),
            f"track_{prefix}_bias": bias if held else float("nan"),
            f"track_{prefix}_sd": 2.0, f"track_{prefix}_r": r, f"track_{prefix}_gain": gain,
            f"track_{prefix}_n": n, f"track_{prefix}_delay_sec": 0.0,
            f"track_{prefix}_span_ref": 90.0, f"track_{prefix}_lag_source": "compare_pair",
            f"track_{prefix}_sum_x": 10.0 * n, f"track_{prefix}_sum_y": 10.0 * n,
            f"track_{prefix}_sum_xx": 200.0 * n, f"track_{prefix}_sum_yy": 200.0 * n,
            f"track_{prefix}_sum_xy": 190.0 * n,
        })
    return row


def _rows(n_pid=6, per_pid=4):
    rows = []
    for p in range(n_pid):
        for k in range(per_pid):
            rows.append(_row(f"{p:03d}", {
                "fit": (2.0 + p + 0.1 * k, -0.5, 1.0, 0.99),
                "shank": (4.0 + p, -3.0, 0.93, 0.99),
                "refit": (8.0 + p, 7.0, 1.03, 0.99)}))
    return rows


def test_counts_medians_and_shares():
    rows = _rows()
    rows.append(_row("000", {"fit": (99.0, 0.0, 1.0, 0.99), "shank": (99.0, 0.0, 1.0, 0.99),
                             "refit": (99.0, 0.0, 1.0, 0.99)}, held=False))
    rows.append(_row("001", {"fit": (1.0, 0.0, 1.0, 0.99)}, status="error"))
    c = ab.comparison_summary(rows, "fit")
    assert c["n_trials_aligned"] == 25 and c["n_trials_hold_seen"] == 24
    assert c["n_participants"] == 6
    held = [2.0 + p + 0.1 * k for p in range(6) for k in range(4)]
    assert c["rmse_median_deg"] == pytest.approx(np.median(held))       # the unheld 99 is not in it
    assert c["rmse_share_under"]["5"] == pytest.approx(np.mean(np.asarray(held) < 5.0))
    assert c["rmse_participant_median_range_deg"] == pytest.approx([2.15, 7.15])
    lo, hi = c["rmse_median_ci"]
    assert lo <= c["rmse_median_deg"] <= hi
    assert c["bias_deg"] == pytest.approx(-0.5)


def test_bootstrap_resamples_participants_not_trials():
    # One participant with many identical trials must not narrow the interval to a point:
    # drawn by trial the median is almost always 1.0, drawn by participant it is not.
    rows = [_row("big", {"fit": (1.0, 0.0, 1.0, 0.99)}) for _ in range(200)]
    rows += [_row(f"p{i}", {"fit": (10.0, 0.0, 1.0, 0.99)}) for i in range(5)]
    lo, hi = ab.cluster_bootstrap(rows, "track_fit_rmse")
    assert lo == pytest.approx(1.0) and hi == pytest.approx(10.0)
    assert ab.cluster_bootstrap(rows, "track_fit_rmse") == (lo, hi)      # seeded


def test_no_interval_from_few_participants():
    rows = _rows(n_pid=ab.MIN_PARTICIPANTS - 1)
    c = ab.comparison_summary(rows, "fit")
    assert c["rmse_median_ci"] is None and "n/a" in ab.markdown_table(ab.summarise(rows))


def test_csv_round_trip_and_no_identifier_in_outputs(tmp_path):
    rows = _rows()
    path = tmp_path / "per_trial.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    loaded = ab.load_rows(str(path))
    # repr, not ==: a correlation of constant synthetic columns is NaN, and NaN != NaN.
    assert repr(ab.summarise(loaded)["comparisons"]) == repr(ab.summarise(rows)["comparisons"])
    text = ab.markdown_table(ab.summarise(loaded)) + repr(ab.summarise(loaded))
    assert not any(f"'{p:03d}'" in text for p in range(6))
    ab.figure(loaded, str(tmp_path / "fig.png"))
    assert (tmp_path / "fig.png").stat().st_size > 1000


def test_one_hold_seen_trial_is_reported_not_raised():
    # pooled_tracking gives no bias from fewer than two trials; the table must still print.
    rows = [_row("a", {"fit": (1.0, 0.0, 1.0, 0.99)})]
    assert "n/a" in ab.markdown_table(ab.summarise(rows))
    rows.append(_row("b", {"fit": (1.0, 0.0, 1.0, 0.99)}, held=False))
    assert "n/a" in ab.markdown_table(ab.summarise(rows))


def test_per_comparison_counts_flags_and_thigh_relation():
    rows = _rows()
    for i, r in enumerate(rows):
        r["thigh_span"] = 5.0 + i
        r["track_refit_bias"] = 0.5 * i                   # rises with the thigh
        r["track_fit_bias"] = 1.0 if i % 2 else -1.0      # does not
    rows[0]["optical_flags"] = "low_marker_coverage"
    rows[1]["track_refit_zero_on_hold"] = "False"         # held for fit, not for refit
    rows[2]["track_refit_bias"] = -500.0                  # one wild trial
    fit, refit = ab.comparison_summary(rows, "fit"), ab.comparison_summary(rows, "refit")
    assert (fit["n_trials_hold_seen"], refit["n_trials_hold_seen"]) == (24, 23)
    assert (fit["n_trials_no_common_zero"], refit["n_trials_no_common_zero"]) == (0, 1)
    assert fit["n_trials_hold_seen_flagged"] == 1 and fit["trials_per_participant_range"] == [4, 4]
    assert refit["bias_against_thigh"]["spearman_trials"] > 0.7   # the wild trial does not set it
    assert abs(fit["bias_against_thigh"]["spearman_trials"]) < 0.3
    assert refit["bias_share_positive"] == pytest.approx(21 / 23)
    lo, hi = fit["bias_mean_ci"]
    assert lo <= 0.0 <= hi


def test_empty_comparison_is_reported_not_raised():
    rows = [_row("a", {"fit": (1.0, 0.0, 1.0, 0.99)}, status="error")]
    c = ab.comparison_summary(rows, "fit")
    assert c["n_trials_aligned"] == 0 and "rmse_median_deg" not in c
    assert "n/a" in ab.markdown_table(ab.summarise(rows))
