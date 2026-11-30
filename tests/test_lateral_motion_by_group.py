# tests/test_lateral_motion_by_group.py
"""The lateral-motion-by-group report's own logic, on synthetic rows.
No participant data: nothing here reads Recordings or OptiTrack_Recordings."""
import math
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import lateral_motion_by_group as lm


def _row(pid, group, leg, trial, tilt, flex=30.0, condition="pre", excluded=False,
         flags="", prefix="opt"):
    return {"trial_key": f"{pid}_{leg}_{condition}_T{trial}", "pid": pid, "group": group,
            "leg": leg, "condition": condition, "leg_key": f"{pid}_{leg}_{condition}",
            "baseline": condition.startswith("pre"), "excluded": excluded,
            f"{prefix}_status": "ok", f"{prefix}_flags": flags,
            f"{prefix}_tilt_rms": tilt, f"{prefix}_tilt_peak": 2 * tilt,
            f"{prefix}_flex_rms": flex, f"{prefix}_ratio": tilt / flex}


# ── per-trial measures ───────────────────────────────────────────────────────

def test_swing_measures_are_rms_over_the_masked_samples_only():
    tilt = np.array([100.0] * 5 + [3.0, -3.0] * 10)
    flex = np.array([100.0] * 5 + [30.0, -30.0] * 10)
    mask = np.arange(25) >= 5
    m = lm.swing_measures(tilt, flex, mask)
    assert m["tilt_rms"] == pytest.approx(3.0) and m["flex_rms"] == pytest.approx(30.0)
    assert m["ratio"] == pytest.approx(0.1)
    assert m["n_samples"] == 20


def test_swing_measures_use_only_samples_where_both_curves_exist():
    tilt = np.array([2.0] * 20 + [np.nan] * 5 + [50.0] * 5)
    flex = np.array([20.0] * 20 + [20.0] * 5 + [np.nan] * 5)
    m = lm.swing_measures(tilt, flex, np.ones(30, bool))
    assert m["n_samples"] == 20
    assert m["tilt_rms"] == pytest.approx(2.0) and m["ratio"] == pytest.approx(0.1)


def test_ratio_is_scale_free_but_tilt_is_not():
    t = np.linspace(0, 4, 200)
    flex = 40 * np.cos(2 * np.pi * t)
    small = lm.swing_measures(0.1 * np.abs(flex), flex, np.ones(200, bool))
    big = lm.swing_measures(0.1 * np.abs(2 * flex), 2 * flex, np.ones(200, bool))
    assert big["tilt_rms"] == pytest.approx(2 * small["tilt_rms"])
    assert big["ratio"] == pytest.approx(small["ratio"]) == pytest.approx(0.1)


def test_a_swing_too_small_to_divide_by_has_no_ratio_but_keeps_its_tilt():
    flex = np.full(50, lm.MIN_FLEX_RMS_DEG / 2)
    m = lm.swing_measures(np.full(50, 1.0), flex, np.ones(50, bool))
    assert m["tilt_rms"] == pytest.approx(1.0) and math.isnan(m["ratio"])


def test_too_few_samples_gives_no_measure():
    m = lm.swing_measures(np.ones(5), np.ones(5), np.ones(5, bool))
    assert math.isnan(m["tilt_rms"]) and m["n_samples"] == 5


# ── aggregation ──────────────────────────────────────────────────────────────

def test_participant_value_is_median_of_leg_session_medians_not_of_trials():
    # Left leg: nine trials at 2. Right leg: one trial at 10. The trial median
    # is 2; the participant value is the middle of the two legs, 6.
    rows = [_row("1", "control", "left", i, 2.0) for i in range(9)]
    rows.append(_row("1", "control", "right", 0, 10.0))
    (p,) = lm.participant_values(rows, "opt_tilt_rms")
    assert p["value"] == pytest.approx(6.0)
    assert (p["n_trials"], p["n_leg_sessions"], p["n_legs"]) == (10, 2, 2)


def test_two_sessions_of_one_leg_are_two_leg_sessions_and_one_leg():
    rows = [_row("1", "MS", "left", 1, 4.0, condition="pre"),
            _row("1", "MS", "left", 1, 8.0, condition="post")]
    (p,) = lm.participant_values(rows, "opt_tilt_rms")
    assert (p["n_leg_sessions"], p["n_legs"]) == (2, 1) and p["value"] == pytest.approx(6.0)


def test_trials_without_a_finite_value_do_not_count():
    rows = [_row("1", "control", "left", 1, 5.0), _row("1", "control", "left", 2, float("nan")),
            _row("2", "control", "left", 1, float("nan"))]
    rows[1]["opt_tilt_rms"] = None
    parts = lm.participant_values(rows, "opt_tilt_rms")
    assert [(p["pid"], p["n_trials"]) for p in parts] == [("1", 1)]


def test_group_table_counts_people_legs_and_trials():
    rows = ([_row("1", "control", leg, i, 4.0) for leg in ("left", "right") for i in range(3)]
            + [_row("2", "control", "left", i, 8.0) for i in range(2)]
            + [_row("3", "stroke", "left", 0, 5.0)])
    table = lm.group_table(lm.participant_values(rows, "opt_tilt_rms"))
    c = table["control"]
    assert (c["n_participants"], c["n_legs"], c["n_leg_sessions"], c["n_trials"]) == (2, 3, 3, 8)
    assert c["median"] == pytest.approx(6.0) and (c["min"], c["max"]) == (4.0, 8.0)
    assert list(table) == ["control", "stroke"]          # report order, not alphabetical


# ── tests on participants ────────────────────────────────────────────────────

def test_cliffs_delta_ends_and_middle():
    assert lm.cliffs_delta([5, 6, 7], [1, 2, 3]) == 1.0
    assert lm.cliffs_delta([1, 2, 3], [5, 6, 7]) == -1.0
    assert lm.cliffs_delta([1, 2, 3], [1, 2, 3]) == 0.0
    assert lm.cliffs_delta([1, 4], [2, 3]) == 0.0
    assert math.isnan(lm.cliffs_delta([], [1.0]))


def test_cliffs_delta_matches_mann_whitney_u():
    a, b = [1.0, 4.0, 6.0, 9.0], [2.0, 3.0, 5.0]
    t = lm.pairwise_test(a, b)
    assert t["delta"] == pytest.approx(2 * t["U"] / (len(a) * len(b)) - 1)


def test_pairwise_test_reports_the_floor_these_sizes_can_reach():
    t = lm.pairwise_test([10, 11, 12, 13], [1, 2, 3])
    assert t["delta"] == 1.0 and t["min_p"] == pytest.approx(2 / 35)
    assert t["p"] == pytest.approx(t["min_p"])           # complete separation hits the floor
    assert t["p"] > 0.05                                 # and still cannot reach 0.05
    assert t["median_diff"] == pytest.approx(9.5)


def test_one_participant_in_a_group_is_described_not_tested():
    t = lm.pairwise_test([3.0], [1.0, 2.0, 2.5])
    assert t["p"] is None and t["delta"] == 1.0 and (t["n_a"], t["n_b"]) == (1, 3)


def test_detectable_shift_shrinks_with_more_people():
    assert lm.detectable_shift_sd(4, 9) > lm.detectable_shift_sd(9, 10) > lm.detectable_shift_sd(50, 50)
    assert lm.detectable_shift_sd(4, 9) > 1.5            # four against nine sees only huge effects


def test_the_unit_is_the_participant_not_the_trial():
    # Two people per group. One control has 200 high trials; counting trials
    # would make the groups look very different, counting people does not.
    rows = ([_row("c1", "control", "left", i, 20.0) for i in range(200)]
            + [_row("c2", "control", "left", 0, 5.0)]
            + [_row("s1", "stroke", "left", 0, 6.0), _row("s2", "stroke", "left", 0, 19.0)]
            + [_row("m1", "MS", "left", 0, 7.0), _row("m2", "MS", "left", 0, 18.0)])
    res = lm.analyse(rows, "opt")
    t = res["tests"]["tilt_rms"]
    assert t["n"] == {"control": 2, "stroke": 2, "MS": 2}
    pair = t["pairs"]["control vs stroke"]
    assert (pair["n_a"], pair["n_b"]) == (2, 2) and pair["delta"] == 0.0
    assert res["groups"]["tilt_rms"]["control"]["median"] == pytest.approx(12.5)
    assert res["groups"]["tilt_rms"]["control"]["n_trials"] == 201


def test_ungrouped_participants_are_described_but_not_tested():
    rows = [_row(f"{g}{i}", g, "left", 0, 5.0 + i) for g in ("control", "stroke", "ungrouped")
            for i in range(3)]
    res = lm.analyse(rows, "opt")
    assert "ungrouped" in res["groups"]["tilt_rms"]
    assert res["tests"]["tilt_rms"]["kruskal"]["groups"] == 2
    assert set(res["tests"]["tilt_rms"]["n"]) == {"control", "stroke", "MS"}


# ── the swing-size confound ──────────────────────────────────────────────────

def _confounded_rows():
    """Tilt is exactly 0.2 x excursion for everyone; controls swing bigger."""
    rows = []
    for g, flexes in (("control", (50, 55, 60, 65)), ("stroke", (20, 25, 30)),
                      ("MS", (30, 35, 40, 45))):
        for i, flex in enumerate(flexes):
            rows.append(_row(f"{g}{i}", g, "left", 0, 0.2 * flex, flex=float(flex)))
    return rows


def test_a_difference_made_only_by_swing_size_goes_away_when_normalised():
    res = lm.analyse(_confounded_rows(), "opt")
    assert res["tests"]["tilt_rms"]["pairs"]["control vs stroke"]["delta"] == 1.0
    assert res["tests"]["ratio"]["pairs"]["control vs stroke"]["delta"] == 0.0
    assert res["tests"]["ratio"]["kruskal"] is None      # every value identical: nothing to test
    adj = res["adjusted"]
    assert adj["slope"]["estimate"] == pytest.approx(0.2)
    for offset in adj["offsets"].values():
        assert offset["estimate"] == pytest.approx(0.0, abs=1e-9)


def test_a_real_group_offset_survives_the_adjustment():
    rows = _confounded_rows()
    rng = np.random.default_rng(0)
    for r in rows:
        r["opt_tilt_rms"] += rng.normal(0, 0.05) + (3.0 if r["group"] == "stroke" else 0.0)
    adj = lm.analyse(rows, "opt")["adjusted"]
    stroke = adj["offsets"]["stroke"]
    assert stroke["estimate"] == pytest.approx(3.0, abs=0.3)
    assert stroke["lo"] > 0 and stroke["p"] < 0.01 and adj["group_p"] < 0.01
    assert adj["offsets"]["MS"]["lo"] < 0 < adj["offsets"]["MS"]["hi"]
    assert adj["n"] == 11 and adj["dof"] == 7


def test_adjustment_needs_two_participants_in_the_reference_group():
    rows = [r for r in _confounded_rows() if r["group"] != "control"]
    rows.append(_row("c0", "control", "left", 0, 10.0, flex=50.0))
    assert lm.analyse(rows, "opt")["adjusted"] is None


def test_leave_one_out_gives_the_range_of_p_over_single_removals():
    loo = lm.leave_one_out([1, 2, 3, 4], [10, 11, 12, 13])
    assert loo["n"] == 8 and loo["min"] == loo["max"] == pytest.approx(2 / 35)
    assert lm.leave_one_out([1, 2], [3, 4, 5]) is None


def test_rank_within_places_a_subset_in_its_own_group_only():
    parts = [{"pid": "a", "group": "control", "value": 3.0}, {"pid": "b", "group": "control", "value": 9.0},
             {"pid": "c", "group": "control", "value": 5.0}, {"pid": "d", "group": "MS", "value": 99.0}]
    assert lm.rank_within(parts, {"b"}, "control") == [(3, 3)]
    assert lm.rank_within(parts, {"d"}, "control") == []


# ── which trials count ───────────────────────────────────────────────────────

def test_registry_excluded_and_dropped_trials_stay_out_of_the_main_analysis():
    rows = [_row("1", "control", "left", 1, 5.0), _row("1", "control", "left", 2, 50.0, excluded=True),
            _row("1", "control", "left", 3, 70.0)]
    rows[2]["opt_status"] = "dropped: no swing found"
    res = lm.analyse(rows, "opt")
    assert res["n_trials"] == 1
    assert res["groups"]["tilt_rms"]["control"]["median"] == pytest.approx(5.0)
    assert lm.accounting(rows, "opt")["control"] == {
        "ok": 1, "in excluded_trials.json": 1, "dropped: no swing found": 1}


def test_sensitivity_filters_cut_on_baseline_and_flags():
    rows = [_row("1", "MS", "left", 1, 5.0), _row("1", "MS", "left", 1, 9.0, condition="post"),
            _row("1", "MS", "right", 1, 7.0, flags="low_marker_coverage"),
            _row("1", "MS", "right", 2, 11.0, excluded=True)]
    kept = {name: [r["opt_tilt_rms"] for r in rows if keep(r)] for name, keep in lm.SENSITIVITY}
    assert kept["all usable trials (main analysis)"] == [5.0, 9.0, 7.0]
    assert kept["baseline conditions only"] == [5.0, 7.0]
    assert kept["no loader quality flag"] == [5.0, 9.0]
    assert kept["baseline and no quality flag"] == [5.0]
    assert kept["registry-excluded trials added back"] == [5.0, 9.0, 7.0, 11.0]


def test_instruments_are_analysed_apart():
    rows = [_row("1", "control", "left", 1, 5.0), _row("2", "control", "left", 1, 9.0, prefix="imu")]
    assert lm.analyse(rows, "opt")["n_trials"] == 1
    assert lm.analyse(rows, "imu")["groups"]["tilt_rms"]["control"]["median"] == pytest.approx(9.0)


# ── report and per-trial table ───────────────────────────────────────────────

_META = {"groups": {"control": 4, "stroke": 3, "MS": 4}, "no_metadata": 0, "side_fields": [],
         "diagnoses": {"Unaffected Control": 4, "Stroke": 3, "MS": 4}, "sci_like": []}


def test_report_block_has_aggregates_and_no_participant_ids():
    rows = _confounded_rows()
    for r in rows:
        r["pid"] = "ZZ" + r["pid"]
        r["leg_key"] = "ZZ" + r["leg_key"]
        r["trial_key"] = "ZZ" + r["trial_key"]
    block = lm.build_tables(rows, _META)
    assert block.startswith(lm.BEGIN) and block.endswith(lm.END)
    assert "ZZ" not in block
    assert "none recorded" in block                      # no SCI diagnosis, no side field
    assert "not run. The metadata does not record which leg is affected" in block
    assert "| tilt RMS (deg) | control | 4 | 4 | 4 | 4 | 11.5 |" in block


def test_report_block_is_replaced_in_place(tmp_path):
    path = tmp_path / "r.md"
    path.write_text(f"lead\n\n{lm.BEGIN}\nold\n{lm.END}\n\ntail\n", encoding="utf-8")
    lm.write_report(str(path), f"{lm.BEGIN}\nnew\n{lm.END}")
    text = path.read_text(encoding="utf-8")
    assert text == f"lead\n\n{lm.BEGIN}\nnew\n{lm.END}\n\ntail\n"
    path.write_text(f"lead\n{lm.BEGIN}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        lm.write_report(str(path), "x")


def test_per_trial_table_round_trips_without_paths(tmp_path):
    rows = _confounded_rows()
    rows[0].update(optitrack_path="C:/secret/a.csv", phone={"imu": "C:/secret/b.csv"},
                   excluded=True)
    rows[1]["opt_ratio"] = float("nan")
    path = str(tmp_path / "t.csv")
    lm.write_per_trial(path, rows)
    assert "secret" not in open(path, encoding="utf-8").read()
    back = lm.read_per_trial(path)
    assert back[0]["excluded"] is True and back[1]["excluded"] is False
    assert back[0]["pid"] == rows[0]["pid"] and back[2]["baseline"] is True
    a, b = lm.analyse(rows, "opt"), lm.analyse(back, "opt")
    assert a["groups"]["tilt_rms"] == b["groups"]["tilt_rms"]


def test_figure_is_written(tmp_path):
    path = str(tmp_path / "f.png")
    lm.write_figure(path, _confounded_rows())
    assert os.path.getsize(path) > 1000
