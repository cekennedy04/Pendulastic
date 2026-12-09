# tests/test_pendulastic_lateral_score.py
"""The Pendulastic Lateral reference: the lateral-swing parameter on synthetic
phone logs and the eight-term score. No participant data."""
import math
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pendulastic_lateral_score as L

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _rust_published_ref():
    src = open(os.path.join(REPO, "mobile-imu-core", "src", "published_score.rs"),
               encoding="utf-8").read()
    block = src.split("pub const PUBLISHED_HEALTHY_REF: PublishedRef = PublishedRef {", 1)[1]
    block = block.split("};", 1)[0]
    return {k: float(v) for k, v in re.findall(r"(\w+):\s*(-?[0-9.]+)", block)}


def test_published_reference_matches_the_rust_core():
    rust = _rust_published_ref()
    names = {"r2n": "R2n", "n": "N", "phi_max_rad": "phi_max_rad",
             "omega_max_rad_s": "omega_max_rad_s", "omega_min_rad_s": "omega_min_rad_s",
             "f": "f", "area_pct": "area_pct"}
    assert len(rust) == 7
    for rk, pk in names.items():
        assert L.HEALTHY_REF[pk] == rust[rk], pk


def test_lateral_reference_matches_the_rust_core():
    src = open(os.path.join(REPO, "mobile-imu-core", "src", "lateral_score.rs"),
               encoding="utf-8").read()
    m = re.search(r"pub const LATERAL_HEALTHY_REF_PCT: f64 = ([0-9.]+);", src)
    assert m and float(m.group(1)) == L.HEALTHY_REF[L.LATERAL_KEY] == 8.1


def test_keys_are_the_seven_published_then_lateral():
    import popovic_pt_score
    assert L.PUBLISHED_KEYS == popovic_pt_score.KEYS
    assert L.KEYS[-1] == "lateral_locked_pct" and len(L.KEYS) == 8


def test_the_healthy_reference_scores_zero():
    assert L.lateral_score(L.HEALTHY_REF) == 0.0


def test_seven_terms_are_seven_eighths_of_the_published_terms():
    import popovic_pt_score
    subj = {"R2n": 0.7, "N": 2.0, "phi_max_rad": 0.3, "omega_max_rad_s": 4.0,
            "omega_min_rad_s": -2.5, "f": 1.1, "area_pct": 40.0,
            L.LATERAL_KEY: L.HEALTHY_REF[L.LATERAL_KEY]}
    seven = popovic_pt_score.popovic_score(subj, L.HEALTHY_REF)
    assert L.lateral_score(subj) == pytest.approx(seven * 7.0 / 8.0, rel=1e-12)


def test_lateral_term_is_two_sided_and_relative():
    base = dict(L.HEALTHY_REF)
    hi = dict(base, lateral_locked_pct=8.1 * 2)
    lo = dict(base, lateral_locked_pct=0.0)
    assert L.lateral_terms(hi)["lateral_locked_pct"] == pytest.approx(1.0 / 8.0)
    assert L.lateral_terms(lo)["lateral_locked_pct"] == pytest.approx(1.0 / 8.0)
    assert L.lateral_score(hi) == pytest.approx(0.125)


def test_mean_leaves_out_a_trial_without_all_eight():
    good = dict(L.HEALTHY_REF)
    no_lat = dict(L.HEALTHY_REF, lateral_locked_pct=float("nan"))
    missing = {k: v for k, v in L.HEALTHY_REF.items() if k != "R2n"}
    m = L.mean_params([good, no_lat, missing, None])
    assert m == pytest.approx(L.HEALTHY_REF)
    assert L.mean_params([no_lat]) is None


def test_state_has_no_band():
    assert L.score_state(0.1, 2) == "provisional"
    assert L.score_state(0.1, 3) == "no_band"
    assert L.score_state(float("nan"), 5) == "unknown"


def test_planar_swing_reads_zero():
    r = L.lateral_from_raw(L.synthetic_raw_log())
    assert r is not None
    assert r["locked_pct"] == pytest.approx(0.0, abs=1e-6)
    assert r["flex_osc_rms"] > 5.0


@pytest.mark.parametrize("tip,twist", [(3.0, 0.0), (0.0, 3.0), (6.0, 2.0)])
def test_elliptical_wobble_is_measured_and_grows(tip, twist):
    small = L.lateral_from_raw(L.synthetic_raw_log(tip_deg=tip, twist_deg=twist))
    big = L.lateral_from_raw(L.synthetic_raw_log(tip_deg=2 * tip, twist_deg=2 * twist))
    assert 1.0 < small["locked_pct"] < big["locked_pct"]


def test_too_small_a_swing_is_not_measured():
    r = L.lateral_from_raw(L.synthetic_raw_log(a0_deg=2.0))
    assert r is None or not math.isfinite(r["locked_pct"])


def test_a_log_that_never_moves_is_not_measured():
    assert L.lateral_from_raw(L.synthetic_raw_log(a0_deg=0.0)) is None
