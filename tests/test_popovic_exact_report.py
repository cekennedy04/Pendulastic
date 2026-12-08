# tests/test_popovic_exact_report.py
"""The report's selection and statistics on made-up trials. No recordings."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import popovic_exact_report as rep
import popovic_pt_score as pop

BASE = {"R2n": 1.0, "N": 6.0, "phi_max_rad": 0.5, "omega_max_rad_s": 6.0,
        "omega_min_rad_s": -5.0, "f": 1.0, "area_pct": 10.0, "N_no_window": 6.0}


def _trial(pid, group, n, leg="left", excluded=False, gate=True, status="measured", **over):
    curve = {"status": status}
    if status == "measured":
        curve.update(gate_passes=gate, gate_reason="" if gate else "excursion", A0_deg=50.0,
                     duration_s=10.0, flags="", current_pt=0.1, popovic=dict(BASE, **over))
    return {"trial_key": f"{pid}_{leg}_pre_T{n}", "pid": pid, "group": group, "leg": leg,
            "condition": "pre", "leg_key": f"{pid}_{leg}_pre", "baseline": True,
            "excluded": excluded, "curves": {"shank_filled": curve}}


def test_excluded_unmeasured_and_refused_trials_are_named_not_dropped_silently():
    assert rep.why_not_used(_trial("1", "control", 1), "shank_filled", "gated") == ""
    assert "excluded" in rep.why_not_used(_trial("1", "control", 1, excluded=True), "shank_filled", "all")
    assert rep.why_not_used(_trial("1", "control", 1, status="no swing found"),
                            "shank_filled", "all") == "no swing found"
    refused = _trial("1", "control", 1, gate=False)
    assert rep.why_not_used(refused, "shank_filled", "all") == ""
    assert "gate" in rep.why_not_used(refused, "shank_filled", "gated")
    assert rep.why_not_used(refused, "loader", "all") == "no such curve"


def test_leg_value_is_the_mean_of_its_trials_and_healthy_the_mean_of_control_legs():
    trials = [_trial("1", "control", 1, N=6.0), _trial("1", "control", 2, N=8.0),
              _trial("2", "control", 1, N=5.0), _trial("9", "stroke", 1, N=2.0)]
    lm = rep.legs(trials, "shank_filled", "all")
    assert lm["1_left_pre"]["mean"]["N"] == 7.0
    assert rep.reference(lm)["N"] == 6.0            # (7 + 5) / 2, the patient is not in it
    assert rep.reference(lm, without_pid="1")["N"] == 5.0


def test_a_control_is_scored_without_itself_and_a_patient_against_all_controls():
    trials = [_trial("1", "control", 1, N=7.0), _trial("2", "control", 1, N=5.0),
              _trial("9", "stroke", 1, N=3.0)]
    lm = rep.score_legs(rep.legs(trials, "shank_filled", "all"))
    assert lm["1_left_pre"]["popovic"] == pytest.approx(abs(7 - 5) / (7 * 5))
    assert lm["9_left_pre"]["popovic"] == pytest.approx(abs(3 - 6) / (7 * 6))


def test_a_lone_control_has_no_reference_without_itself():
    lm = rep.score_legs(rep.legs([_trial("1", "control", 1)], "shank_filled", "all"))
    assert lm["1_left_pre"]["popovic"] is None


def test_statistics():
    assert rep.auc([0.1, 0.2], [0.3, 0.4]) == 1.0
    assert rep.auc([0.1, 0.4], [0.1, 0.4]) == 0.5
    assert rep.icc_1_1([[1.0, 1.0], [2.0, 2.0], [3.0, 3.0]]) == pytest.approx(1.0)
    assert rep.within_sd([[1.0, 3.0], [5.0, 7.0]]) == pytest.approx(2 ** 0.5)
    assert rep.icc_1_1([[1.0, 2.0]]) != rep.icc_1_1([[1.0, 2.0]])   # nan: one leg is not enough


def test_every_sheet_builds_on_a_small_corpus():
    trials = [_trial(str(p), "control", n, N=6.0 + p) for p in (1, 2, 3) for n in (1, 2)]
    trials += [_trial("9", "stroke", n, N=2.0, area_pct=60.0) for n in (1, 2)]
    sheets = rep.build(trials)
    assert set(sheets) >= {"README", "healthy_values", "leg_rows", "trial_rows", "band_candidates"}
    assert all(len(set(map(len, rows))) == 1 for name, rows in sheets.items() if name != "README")
    assert pop.CITATION_DOI in " ".join(map(str, sum(sheets["README"], [])))
