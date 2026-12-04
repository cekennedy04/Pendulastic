"""compare_validation_runs.py on synthetic summaries; no recordings."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import compare_validation_runs as c  # noqa: E402


def summ(n, held, rmse):
    return {"tracking": {"fit": {"n_trials": n, "n_trials_hold_seen": held, "rmse_median": rmse,
                                 "bias": -0.4, "loa_lo": -9.9, "loa_hi": 9.1, "gain_median": 1.0,
                                 "r_median": 0.99, "r_under_0p9": 2, "rmse_offset_removed_median": 2.5,
                                 "rmse_p90": 8.0}}}


def test_tracking_table_shows_both_runs_and_formats_numbers():
    md = c.tracking_table(summ(145, 132, 3.86), summ(146, 134, 3.7), "fit")
    assert "| trials with a shared hold | 132 | 134 |" in md
    assert "| median RMSE (deg) | 3.86 | 3.70 |" in md
    assert "| bias (deg) | -0.40 | -0.40 |" in md


def test_a_missing_run_value_prints_n_a_not_a_crash():
    md = c.tracking_table({"tracking": {"fit": None}}, summ(1, 1, 1.0), "fit")
    assert "| median RMSE (deg) | n/a | 1.00 |" in md


def row(key, ok=True, hold=True):
    return {"trial_key": key, "track_fit_status": "ok" if ok else "error",
            "track_fit_zero_on_hold": str(hold)}          # as read back from a CSV


def test_hold_changes_counts_gains_and_losses_on_the_same_trials():
    before = [row("a"), row("b", hold=False), row("c"), row("d", ok=False, hold=False)]
    after = [row("a"), row("b", hold=True), row("c", hold=False), row("d"), row("e")]
    h = c.hold_changes(before, after, "fit")
    assert h["same_trials"] == 4 and h["only_after"] == 1 and h["only_before"] == 0
    assert h["hold_gained"] == 2 and h["hold_lost"] == 1       # b, d gain; c loses
    assert h["aligned_gained"] == 1 and h["aligned_lost"] == 0   # d


def test_pt_table_is_empty_when_a_block_is_missing():
    assert c.pt_table({}, {}, "pt_fit", "x") == ""
