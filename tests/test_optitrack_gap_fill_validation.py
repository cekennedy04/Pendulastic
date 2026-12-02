"""Tests for optitrack_gap_fill_validation.py on synthetic curves; no participant data."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import optitrack_gap_fill_validation as g  # noqa: E402
from control_pt_score_distribution import fill_gaps  # noqa: E402

T = np.arange(0, 10, 1 / 100.0)


def swing(f=1.0, decay=0.25, amp=40.0):
    return amp * np.exp(-decay * T) * np.cos(2 * np.pi * f * T)


def test_punch_gap_removes_only_the_window():
    y = swing()
    out = g.punch_gap(T, y, 2.0, 0.5)
    assert np.isnan(out[(T >= 2.0) & (T < 2.5)]).all()
    assert np.isfinite(out[(T < 2.0) | (T >= 2.5)]).all()
    assert np.isfinite(y).all()                       # the input is not touched


def test_pchip_fills_interior_and_leaves_edges():
    y = swing()
    y[:5] = np.nan
    y[300:350] = np.nan
    out = g.fill_pchip(T, y)
    assert np.isnan(out[:5]).all()
    assert np.isfinite(out[5:]).all()


def test_pchip_follows_a_smooth_curve_better_than_a_line():
    y = swing(f=1.0)
    holed = g.punch_gap(T, y, 3.9, 0.5)               # spans a turning point
    lin = fill_gaps(T, holed)
    pch = g.fill_pchip(T, holed)
    m = np.isnan(holed)
    assert np.abs(pch[m] - y[m]).max() < np.abs(lin[m] - y[m]).max()


def test_linear_fill_cuts_a_peak_inside_the_gap():
    y = swing(f=1.0, decay=0.0)
    holed = g.punch_gap(T, y, 0.4, 0.3)               # the first trough is at t = 0.5
    err = g.curve_error_in_gap(T, y, fill_gaps(T, holed), 0.4, 0.3)
    assert err["peak_deficit_deg"] > 1.0              # the straight line is shallower


def test_turning_points_are_found_where_the_swing_turns():
    tp = g.turning_points(T, swing(f=1.0, decay=0.0, amp=40.0))
    assert np.any(np.abs(tp - 0.5) < 0.02) and np.any(np.abs(tp - 1.0) < 0.02)
    assert g.gap_has_turning_point(tp, 0.45, 0.2)
    assert not g.gap_has_turning_point(tp, 0.6, 0.2)


def test_positions_stay_inside_the_swing_and_empty_when_it_is_too_short():
    p = g.positions(1.0, 5.0, 0.5, 5)
    assert p[0] == 1.0 and p[-1] == pytest.approx(4.5) and len(p) == 5
    assert len(g.positions(1.0, 1.3, 0.5, 5)) == 0


def test_compare_scores_reports_change_flip_and_lost_trial():
    a = {"status": "scored", "pt": 0.15, "A0": 50.0}
    b = {"status": "scored", "pt": 0.25, "A0": 47.0}
    c = g.compare_scores(a, b)
    assert c["d_pt"] == pytest.approx(0.10) and c["d_a0"] == pytest.approx(-3.0)
    assert c["line_flip"] is True and c["status_changed"] is False
    lost = g.compare_scores(a, {"status": "refused: too few cycles"})
    assert lost["status_changed"] is True and lost["d_pt"] is None


def test_summarize_counts_flips_and_lost_and_tolerance():
    rows = [
        {"d_pt": 0.0, "d_a0": 0.0, "line_flip": False, "status_changed": False},
        {"d_pt": 0.2, "d_a0": 4.0, "line_flip": True, "status_changed": False},
        {"d_pt": None, "d_a0": None, "line_flip": None, "status_changed": True},
    ]
    s = g.summarize(rows)
    assert s["n"] == 3 and s["n_scored_both"] == 2
    assert s["line_flips"] == 1 and s["status_changed"] == 1
    assert s["share_dpt_over_tol"] == pytest.approx(0.5)
    assert s["max_abs_dpt"] == pytest.approx(0.2)


def test_summarize_of_nothing_is_none_not_a_crash():
    s = g.summarize([])
    assert s["n"] == 0 and s["median_abs_dpt"] is None


def test_gaps_in_window_only_counts_overlapping_gaps():
    y = swing()
    y[100:130] = np.nan                               # 0.3 s gap near t = 1.0
    y[700:710] = np.nan                               # short gap near t = 7.0
    lens = g.gaps_in_window(T, y, 0.5, 2.0)
    assert len(lens) == 1 and lens[0] == pytest.approx(0.31, abs=0.02)
    assert g.gaps_in_window(T, y, 3.0, 5.0) == []


def test_gap_share_over_recovers_what_the_limit_allows():
    y = swing()
    y[100:105] = np.nan                               # 0.05 s
    y[300:340] = np.nan                               # 0.4 s
    s = g.gap_share_over(T, y, 0.1)
    assert s["missing"] == pytest.approx(45 / len(T))
    assert s["missing_after"] == pytest.approx(40 / len(T))


def test_run_take_end_to_end_on_a_synthetic_swing():
    flex = 180.0 - (120.0 + swing(f=1.0, decay=0.2, amp=40.0))   # the take's flexion curve
    res = g.run_take(T, 180.0 - (180.0 - flex))
    # whatever the scorer decides about a synthetic swing, run_take must not raise
    # and must say what it decided
    assert res["truth_status"] in {"scored", "unscored"} or res["truth_status"].startswith(("refused", "error"))
    for row in res["rows"]:
        assert row["fill"] in g.FILLS and row["gap_s"] in g.GAP_LENGTHS_S


def test_write_report_replaces_only_the_generated_block(tmp_path):
    p = tmp_path / "r.md"
    p.write_text(f"intro\n{g.BEGIN}\nold\n{g.END}\noutro\n", encoding="utf-8")
    g.write_report(str(p), "new")
    s = p.read_text(encoding="utf-8")
    assert "intro" in s and "outro" in s and "new" in s and "old" not in s
