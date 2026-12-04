"""Tests for paired_validation_fill_limit.py on synthetic inputs; no participant data."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import paired_validation_fill_limit as p  # noqa: E402

T = np.arange(0, 5, 0.01)


def with_gaps():
    y = 30 * np.cos(2 * np.pi * T)
    y[100:105] = np.nan      # 0.06 s between valid samples
    y[200:230] = np.nan      # 0.31 s
    return y


def test_limit_none_leaves_the_curve_and_all_fills_everything():
    y = with_gaps()
    assert np.isnan(p.fill_to_limit(T, y, None)).sum() == 35
    assert np.isfinite(p.fill_to_limit(T, y, "all")).all()


def test_a_limit_fills_only_gaps_up_to_it():
    y = with_gaps()
    assert np.isnan(p.fill_to_limit(T, y, 0.1)).sum() == 30       # the short gap filled
    assert np.isnan(p.fill_to_limit(T, y, 0.05)).sum() == 35      # 0.06 s is over 0.05
    assert np.isfinite(p.fill_to_limit(T, y, 0.5)).all()


def test_the_input_is_not_modified():
    y = with_gaps()
    before = y.copy()
    p.fill_to_limit(T, y, 0.5)
    assert np.array_equal(np.isnan(y), np.isnan(before))


def test_limit_labels():
    assert [p.limit_label(x) for x in (None, 0.25, "all")] == ["none", "0.25 s", "all"]


def result(pt, zone, interp=True, a0=50.0):
    return {"pt": pt, "zone": zone, "interp": interp, "A0_deg": a0, "R2n": 0.5,
            "area_ratio": 0.1, "f": 1.0}


def test_agreement_counts_verdicts_scorable_and_not_interpretable():
    pairs = [(result(0.1, "healthy"), result(0.12, "healthy")),
             (result(0.2, "borderline"), result(0.1, "healthy")),
             (result(0.4, "impaired"), result(0.5, "impaired")),
             (result(0.1, "healthy"), result(0.11, "healthy")),
             (result(0.1, None, interp=False), result(0.1, "healthy")),
             (None, result(0.1, "healthy"))]
    a = p.agreement(pairs)
    assert a["n_pairs"] == 6 and a["optical_unscorable"] == 1
    assert a["n_verdict"] == 4 and a["verdict_agree"] == 3
    assert a["optical_not_interpretable"] == 1
    assert a["kappa"] is not None and a["kappa"] < 1.0


def test_agreement_on_nothing_does_not_crash():
    a = p.agreement([])
    assert a["n_pairs"] == 0 and a["kappa"] is None and a["icc_pt"] is None


def test_icc_is_reported_only_with_enough_trials():
    pairs = [(result(0.1 * i, "healthy"), result(0.1 * i + 0.01, "healthy")) for i in range(1, 9)]
    a = p.agreement(pairs)
    assert a["icc_pt"] > 0.9 and a["median_diff_pt"] == pytest.approx(0.01)
    assert p.agreement(pairs[:3])["icc_pt"] is None


def test_common_window_is_the_overlap():
    assert p.common_window(np.array([0.0, 10.0]), np.array([2.0, 12.0])) == (2.0, 10.0)


def test_build_tables_renders_every_limit_for_both_phone_curves():
    pairs = [(result(0.1, "healthy"), result(0.12, "healthy"))] * 6
    swept = {"results": {(c, lim): pairs for c in p.PHONE_CURVES for lim in p.FILL_LIMITS_S}}
    data = {"n_candidates": 6, "errors": 0, "trials": [{"gap_share": 0.27}] * 6}
    md = p.build_tables(data, swept)
    for lim in p.FILL_LIMITS_S:
        assert f"| {p.limit_label(lim)} |" in md
    assert md.count("## Phone curve") == 2
