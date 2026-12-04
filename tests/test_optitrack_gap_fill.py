"""The shared gap limit and its use in the paired validation; synthetic data only."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import optitrack_gap_fill as gf  # noqa: E402

T = np.arange(0, 6, 0.01)


def curve():
    y = 30 * np.cos(2 * np.pi * 0.8 * T)
    y[100:112] = np.nan        # 0.13 s between valid samples: filled
    y[300:360] = np.nan        # 0.61 s: left out
    return y


def test_the_limit_is_half_a_second():
    assert gf.MAX_FILL_GAP_S == 0.5


def test_short_gap_is_bridged_long_gap_is_left_missing():
    g = np.arange(0.5, 5.5, 1 / 60.0)
    out = gf.on_grid(g, T, curve())
    short = (g > 1.0) & (g < 1.13)
    long_ = (g > 2.99) & (g < 3.6)
    assert np.isfinite(out[short]).all()
    assert np.isnan(out[long_]).all()
    ok = ~(long_)
    assert np.isfinite(out[ok]).all()


def test_the_bridge_is_the_straight_line_between_the_valid_samples():
    y = curve()
    g = np.array([1.055])
    out = gf.on_grid(g, T, y)[0]
    expected = np.interp(1.055, [T[99], T[112]], [y[99], y[112]])
    assert out == np.float64(expected) or abs(out - expected) < 1e-9


def test_outside_the_span_of_valid_samples_is_missing():
    y = curve()
    y[:50] = np.nan
    out = gf.on_grid(np.array([0.1, 0.6]), T, y)
    assert np.isnan(out[0]) and np.isfinite(out[1])


def test_a_gap_just_over_the_limit_is_not_filled_and_one_at_the_limit_is():
    t = np.arange(0, 3, 0.01)
    y = np.sin(t)
    y[100:150] = np.nan                  # valid samples 0.51 s apart
    assert np.isnan(gf.on_grid(np.array([1.25]), t, y)).all()
    y2 = np.sin(t)
    y2[100:149] = np.nan                 # 0.5 s apart
    assert np.isfinite(gf.on_grid(np.array([1.25]), t, y2)).all()


def test_a_curve_with_no_valid_sample_gives_all_missing():
    assert np.isnan(gf.on_grid(np.arange(3.0), T, np.full(len(T), np.nan))).all()


def test_tracking_keeps_main_behaviour_and_its_own_limit():
    import imu_optitrack_validation as v
    assert gf.TRACKING_MAX_DIST_TO_FRAME_S == 0.05
    assert v.MAX_GAP_BRIDGE_S == gf.TRACKING_MAX_DIST_TO_FRAME_S
    assert gf.MAX_FILL_GAP_S == 0.5
    g = np.arange(0.5, 5.5, 1 / 60.0)
    out = v._on_grid(g, T, curve())
    # tracking bridges only to a frame 0.05 s away: the 0.13 s gap is partly
    # bridged at its edges, the 0.61 s gap is not, and a 0.4 s gap is not
    assert np.isnan(out[(g > 3.05) & (g < 3.55)]).all()
    assert np.isnan(v._on_grid(np.array([1.06]), T, curve())).all()
