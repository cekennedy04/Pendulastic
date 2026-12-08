# tests/test_popovic_pt_score.py
"""Equation (1) of Popovic-Maneski et al. 2018 (doi 10.1109/TNSRE.2017.2771466),
checked on numbers worked by hand and on synthetic pendulum curves. No
recordings are read."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pendulastic_pt_score as pts
import popovic_pt_score as pop

HEALTHY = {"R2n": 1.0, "N": 7.0, "phi_max_rad": 0.5, "omega_max_rad_s": 6.0,
           "omega_min_rad_s": -5.0, "f": 1.0, "area_pct": 10.0}


def test_healthy_subject_scores_zero():
    assert pop.popovic_score(HEALTHY, HEALTHY) == 0.0


def test_each_term_is_the_published_fraction():
    s = dict(HEALTHY, R2n=0.5, N=3.5, phi_max_rad=0.25, omega_max_rad_s=3.0,
             omega_min_rad_s=-2.5, f=0.5, area_pct=80.0)
    terms = pop.popovic_terms(s, HEALTHY)
    for k in pop.RELATIVE_KEYS:
        assert terms[k] == pytest.approx(0.5 / 7)
    # The area term is a difference of percentages over 7 * 100, not over the
    # healthy value: (80 - 10) / 700.
    assert terms["area_pct"] == pytest.approx(0.1)
    assert pop.popovic_score(s, HEALTHY) == pytest.approx(6 * 0.5 / 7 + 0.1)


def test_terms_are_two_sided():
    above = dict(HEALTHY, N=9.0, f=1.2)
    below = dict(HEALTHY, N=5.0, f=0.8)
    assert pop.popovic_score(above, HEALTHY) == pytest.approx(pop.popovic_score(below, HEALTHY))
    assert pop.popovic_score(above, HEALTHY) > 0


def test_negative_healthy_velocity_gives_a_positive_term():
    s = dict(HEALTHY, omega_min_rad_s=-2.5)
    assert pop.popovic_terms(s, HEALTHY)["omega_min_rad_s"] == pytest.approx(0.5 / 7)


def test_zero_healthy_value_is_an_error_not_a_silent_zero():
    with pytest.raises(ValueError):
        pop.popovic_terms(HEALTHY, dict(HEALTHY, f=0.0))


def test_subject_value_is_the_mean_of_its_trials_and_healthy_the_mean_of_subjects():
    a, b, c = dict(HEALTHY, N=6.0), dict(HEALTHY, N=7.0), dict(HEALTHY, N=8.0)
    assert pop.mean_params([a, b, c])["N"] == 7.0
    assert pop.healthy_reference([pop.mean_params([a, b]), pop.mean_params([c])])["N"] == 7.25
    assert pop.mean_params([]) is None


def _pendulum(a0=50.0, f=1.0, zeta=0.12, hold=1.0, swing=14.0, fs=100.0, offset=0.0):
    """Knee angle in degrees: held at extension, then a damped swing about
    `rest`. `offset` shifts the swing's centre away from the final rest for
    the first seconds, as a one-sided (spastic) swing does."""
    t = np.arange(0.0, hold + swing, 1.0 / fs)
    ts = np.clip(t - hold, 0.0, None)
    w = 2 * np.pi * f
    env = np.exp(-zeta * w * ts)
    rest = 90.0
    ang = rest + a0 * env * np.cos(w * ts) + offset * (env - env ** 6)
    return t, ang


def test_parameters_of_a_clean_damped_pendulum():
    t, ang = _pendulum()
    p = pop.popovic_params(pts.compute_pt_params(t, ang, detrend=False))
    assert p["f"] == pytest.approx(1.0, abs=0.05)
    # First return peak of a 50 deg, zeta 0.12 swing: 50 * exp(-2 pi 0.12).
    assert np.rad2deg(p["phi_max_rad"]) == pytest.approx(50 * np.exp(-2 * np.pi * 0.12), rel=0.08)
    # Peak speed about A0 * 2 pi f, fall positive, return negative and smaller.
    assert p["omega_max_rad_s"] == pytest.approx(np.deg2rad(50) * 2 * np.pi, rel=0.2)
    assert p["omega_min_rad_s"] < 0
    assert abs(p["omega_min_rad_s"]) < p["omega_max_rad_s"]
    # Maxima above 1 deg: 50 exp(-0.754 k) > 1 for k = 1..5. The scorer's
    # window closes under 5 % of A0 = 2.5 deg, which keeps k = 1..3.
    assert p["N_no_window"] == 5
    assert p["N"] == 3
    assert p["R2n"] > 1.0
    assert 0.0 <= p["area_pct"] <= 100.0


def test_one_sided_swing_raises_the_area_term_only_through_the_area():
    sym = pop.popovic_params(pts.compute_pt_params(*_pendulum(), detrend=False))
    one = pop.popovic_params(pts.compute_pt_params(*_pendulum(offset=25.0), detrend=False))
    assert one["area_pct"] > sym["area_pct"] + 10.0


def test_stiffer_swing_scores_higher_against_the_clean_one():
    healthy = pop.popovic_params(pts.compute_pt_params(*_pendulum(), detrend=False))
    stiff = pop.popovic_params(pts.compute_pt_params(*_pendulum(zeta=0.45), detrend=False))
    assert stiff["N"] < healthy["N"]
    assert pop.popovic_score(stiff, healthy) > 0.2
    assert pop.popovic_score(healthy, healthy) == 0.0


def test_a_first_minimum_above_neutral_gives_a1_below_a0():
    """A restrained leg: its first minimum stops about 7 deg ABOVE where it
    finally rests. A1 = start - first minimum, so R2n must fall below 0.625,
    which the app scorer's own R2n (trough distance added) can never do."""
    t = np.arange(0.0, 16.0, 0.01)
    ts = np.clip(t - 1.0, 0.0, None)
    swing = 25 + 25 * np.exp(-ts / 1.5) * np.cos(2 * np.pi * 1.0 * ts)
    creep = -25 * (1 - np.exp(-np.clip(ts - 6.0, 0, None) / 1.5))
    raw = pts.compute_pt_params(t, 90.0 + swing + creep, detrend=False)
    i = raw["first_trough_i"]
    assert i is not None and raw["phi"][i] > 0
    p = pop.popovic_params(raw)
    assert p["R2n"] == pytest.approx((raw["A0_deg"] - raw["phi"][i]) / (1.6 * raw["A0_deg"]))
    assert p["R2n"] < 0.625 < raw["R2n"]


def test_no_curve_gives_no_parameters():
    assert pop.popovic_params(None) is None
