# tests/test_lateral_motion_by_group.py
"""The tilt-by-group report's own logic, on synthetic rotations and rows.
No participant data: nothing here reads Recordings or OptiTrack_Recordings."""
import math
import os
import sys

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import lateral_motion_by_group as lm


def _row(pid, group, leg, trial, tilt, flex=30.0, condition="pre", excluded_class="",
         flags="", prefix="opt", date="2026-06-10"):
    return {"trial_key": f"{pid}_{leg}_{condition}_T{trial}", "pid": pid, "group": group,
            "leg": leg, "condition": condition, "leg_key": f"{pid}_{leg}_{condition}",
            "baseline": condition.startswith("pre"), "excluded": bool(excluded_class),
            "excluded_class": excluded_class, "date": date,
            f"{prefix}_status": "ok", f"{prefix}_flags": flags,
            f"{prefix}_tilt_rms": tilt, f"{prefix}_tilt_peak": 2 * tilt,
            f"{prefix}_resid_rms": tilt / 2, f"{prefix}_take_tilt_rms": tilt + 1.0,
            f"{prefix}_flex_rms": flex, f"{prefix}_flex_peak": 1.5 * flex,
            f"{prefix}_ratio_rms": tilt / flex, f"{prefix}_ratio_peak": tilt / (1.5 * flex),
            f"{prefix}_window_s": 5.0, f"{prefix}_coverage": 0.9}


# ── the measurement path, on synthetic geometry ──────────────────────────────

_HINGE = np.array([0.2, 0.9, -0.3]) / np.linalg.norm([0.2, 0.9, -0.3])
_WOBBLE = np.cross(_HINGE, [1.0, 0.0, 0.0]) / np.linalg.norm(np.cross(_HINGE, [1.0, 0.0, 0.0]))


def _swing(n=600, amp_deg=60.0):
    """Flexion angle of a damped swing that starts at the release pose (0)."""
    t = np.linspace(0, 6, n)
    return t, np.radians(amp_deg) * (1 - np.exp(-0.6 * t) * np.cos(2 * np.pi * 0.9 * t))


def _from_release(orientations, release_index):
    """World-frame rotation vectors from the pose at `release_index`, the way
    plate_rotvecs builds them."""
    return (orientations * orientations[release_index].inv()).as_rotvec()


def test_a_pure_hinge_reads_no_tilt_however_far_it_swings():
    _t, theta = _swing()
    m = lm.rotation_measures(np.outer(theta, _HINGE), np.ones(len(theta), bool))
    assert m["tilt_rms"] < 1e-3 and m["tilt_peak"] < 1e-3 and m["resid_rms"] < 1e-3
    assert m["flex_rms"] == pytest.approx(np.degrees(np.sqrt(np.mean(theta ** 2))), rel=1e-6)
    assert m["flex_peak"] == pytest.approx(np.degrees(np.abs(theta).max()), rel=1e-6)
    assert abs(float(m["axis"] @ _HINGE)) == pytest.approx(1.0)


def test_a_first_pose_offset_does_not_create_tilt_on_the_primary_measure():
    # The take opens 25 deg off about a non-hinge axis, settles to the release
    # pose, then swings as a pure hinge.
    import imu_optitrack_validation as v

    _t, theta = _swing()
    lead = 40
    static = Rotation.from_euler("xyz", [10, -20, 30], degrees=True)
    swing = Rotation.from_rotvec(np.outer(theta, _HINGE)) * static
    offset = Rotation.from_rotvec(np.radians(25.0) * _WOBBLE)
    first = Rotation.from_quat(np.tile((offset * static).as_quat(), (lead, 1)))
    orientations = Rotation.from_quat(np.vstack([first.as_quat(), swing.as_quat()]))
    mask = np.arange(len(orientations)) >= lead
    rv = _from_release(orientations, lead)

    m = lm.rotation_measures(rv, mask)
    assert m["tilt_rms"] < 1e-3 and m["resid_rms"] < 1e-3

    # The earlier measure: axis fitted on the whole take from the first pose,
    # tilt measured from the release pose. The same pure hinge reads tilted.
    take_axis, _share = v.principal_axis(_from_release(orientations, 0))
    old = v.axis_tilt_deg(rv, take_axis)[mask]
    assert np.sqrt(np.mean(old ** 2)) > 1.0


def test_a_known_out_of_plane_wobble_is_recovered():
    t, theta = _swing()
    phi = np.radians(5.0) * np.sin(2 * np.pi * 1.7 * t)       # 5 deg wobble about a second axis
    orientations = (Rotation.from_rotvec(np.outer(phi, _WOBBLE))
                    * Rotation.from_rotvec(np.outer(theta, _HINGE)))
    m = lm.rotation_measures(orientations.as_rotvec(), np.ones(len(t), bool))
    expected = 5.0 * np.sqrt(np.mean(np.sin(2 * np.pi * 1.7 * t) ** 2))
    assert m["tilt_rms"] == pytest.approx(expected, rel=0.05)
    assert m["tilt_peak"] == pytest.approx(5.0, rel=0.05)
    assert m["resid_rms"] > 0.5 * expected
    assert m["ratio_rms"] == pytest.approx(m["tilt_rms"] / m["flex_rms"])
    assert m["ratio_peak"] == pytest.approx(m["tilt_rms"] / m["flex_peak"])


def test_only_tracked_samples_inside_the_window_count():
    _t, theta = _swing()
    rv = np.outer(theta, _HINGE)
    rv[:50] = np.outer(np.full(50, 1.0), _WOBBLE)             # junk before the window
    rv[300:320] = np.nan                                      # a gap inside it
    m = lm.rotation_measures(rv, np.arange(len(theta)) >= 50)
    assert m["n_samples"] == len(theta) - 50 - 20 and m["tilt_rms"] < 1e-3


def test_too_few_samples_or_no_rotation_gives_no_measure():
    m = lm.rotation_measures(np.outer(np.linspace(0, 1, 5), _HINGE), np.ones(5, bool))
    assert math.isnan(m["tilt_rms"]) and m["axis"] is None
    m = lm.rotation_measures(np.zeros((50, 3)), np.ones(50, bool))
    assert math.isnan(m["tilt_rms"])


def test_a_swing_too_small_to_divide_by_has_no_ratio_but_keeps_its_tilt():
    theta = np.radians(lm.MIN_FLEX_DEG / 2) * np.sin(np.linspace(0, 20, 400))
    phi = np.radians(0.5) * np.cos(np.linspace(0, 31, 400))
    orientations = (Rotation.from_rotvec(np.outer(phi, _WOBBLE))
                    * Rotation.from_rotvec(np.outer(theta, _HINGE)))
    m = lm.rotation_measures(orientations.as_rotvec(), np.ones(400, bool))
    assert m["tilt_rms"] > 0.1 and math.isnan(m["ratio_rms"]) and math.isnan(m["ratio_peak"])


# ── which registry exclusions bear on tilt ───────────────────────────────────

@pytest.mark.parametrize("reason, cls", [
    (None, ""),
    ("clinical MAS record is internally inconsistent", "label_only"),
    ("too thin to anchor a calibration group", "label_only"),
    ("OptiTrack capture errored out for the pre session", "optical_only"),
    ("OptiTrack capture cannot be loaded; no optical reference", "optical_only"),
    ("the shank was outside camera coverage for the whole pre-release hold", "optical_only"),
    ("participant used own muscles to stop the leg", "movement_or_take"),
    ("files are byte-identical copies of the right ones", "movement_or_take"),
    ("dropped straight to rest with no oscillation at all", "movement_or_take"),
    ("some reason nobody has written yet", "movement_or_take"),
])
def test_exclusion_class(reason, cls):
    assert lm.exclusion_class(reason) == cls


def test_question_specific_rule_uses_label_exclusions_and_keeps_the_rest_out():
    rows = {c: _row("1", "MS", "left", 1, 5.0, excluded_class=c)
            for c in ("", "label_only", "optical_only", "movement_or_take")}
    assert [c for c, r in rows.items() if lm.kept(r, "opt")] == ["", "label_only"]
    assert [c for c, r in rows.items() if lm.kept(r, "imu")] == ["", "label_only", "optical_only"]
    assert [c for c, r in rows.items() if lm.kept(r, "opt", "full")] == [""]
    assert all(lm.kept(r, "opt", "none") for r in rows.values())


def test_accounting_separates_unmeasurable_from_registry_listed():
    rows = [_row("1", "control", "left", 1, 5.0),
            _row("1", "control", "left", 2, 5.0, excluded_class="label_only"),
            _row("1", "control", "left", 3, 5.0, excluded_class="movement_or_take"),
            _row("1", "control", "left", 4, 5.0, excluded_class="optical_only"),
            _row("1", "control", "left", 5, 5.0)]
    rows[3]["opt_status"] = "dropped: could not be loaded (GeometryError)"
    rows[4]["opt_status"] = "dropped: no swing found"
    acc = lm.accounting(rows, "opt")["control"]
    assert acc == {"used": 1,
                   "used, listed for a label or calibration reason only": 1,
                   "measured, kept out, listed: the movement or the take itself": 1,
                   "not measurable: could not be loaded (GeometryError)": 1,
                   "not measurable: no swing found": 1}


# ── aggregation ──────────────────────────────────────────────────────────────

def test_participant_value_is_median_of_leg_session_medians_not_of_trials():
    # Left leg: nine trials at 2. Right leg: one trial at 10. The trial median
    # is 2; the participant value is the middle of the two legs, 6.
    rows = [_row("1", "control", "left", i, 2.0) for i in range(9)]
    rows.append(_row("1", "control", "right", 0, 10.0))
    (p,) = lm.participant_values(rows, "opt_tilt_rms")
    assert p["value"] == pytest.approx(6.0)
    assert (p["n_trials"], p["n_leg_sessions"], p["n_legs"]) == (10, 2, 2)
    (p,) = lm.participant_values(rows, "opt_tilt_rms", "mean")
    assert p["value"] == pytest.approx(2.8)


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
            + [_row("3", "control", "left", 0, 6.0)]
            + [_row("4", "stroke", "left", 0, 5.0)])
    table = lm.group_table(lm.participant_values(rows, "opt_tilt_rms"))
    c = table["control"]
    assert (c["n_participants"], c["n_legs"], c["n_leg_sessions"], c["n_trials"]) == (3, 4, 4, 9)
    assert c["median"] == pytest.approx(6.0) and (c["min"], c["max"]) == (4.0, 8.0)
    assert list(table) == ["control", "stroke"]          # report order, not alphabetical


def test_a_cell_under_three_participants_carries_no_statistic():
    rows = [_row("1", "control", "left", 0, 5.0), _row("2", "control", "left", 0, 7.0)]
    cell = lm.group_table(lm.participant_values(rows, "opt_tilt_rms"))["control"]
    assert cell["suppressed"] and cell["n_participants"] == 2
    assert "median" not in cell and "min" not in cell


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


def test_hodges_lehmann_shift_and_its_interval():
    rng = np.random.default_rng(1)
    a, b = rng.normal(10, 1, 30), rng.normal(7, 1, 30)
    s = lm.hl_shift(a, b)
    assert s["shift"] == pytest.approx(3.0, abs=0.5) and s["lo"] < s["shift"] < s["hi"]
    assert s["lo"] > 2.0 and s["hi"] < 4.0
    tiny = lm.hl_shift([1, 2, 3], [1, 2, 3])
    assert tiny["shift"] == 0.0 and (tiny["lo"], tiny["hi"]) == (-2.0, 2.0)   # whole range


def test_a_group_under_three_is_counted_but_not_tested():
    t = lm.pairwise_test([3.0, 4.0], [1.0, 2.0, 2.5])
    assert (t["n_a"], t["n_b"]) == (2, 3)
    assert t["p"] is None and t["delta"] is None and t["shift"] is None


def test_detectable_shift_shrinks_with_more_people():
    assert lm.detectable_shift_sd(4, 9) > lm.detectable_shift_sd(9, 10) > lm.detectable_shift_sd(50, 50)
    assert lm.detectable_shift_sd(4, 9) > 1.5            # four against nine sees only huge effects


def test_the_unit_is_the_participant_not_the_trial():
    # Three people per group. One control has 200 high trials; counting trials
    # would make the groups look very different, counting people does not.
    rows = ([_row("c1", "control", "left", i, 20.0) for i in range(200)]
            + [_row("c2", "control", "left", 0, 5.0), _row("c3", "control", "left", 0, 12.0)]
            + [_row("s1", "stroke", "left", 0, 6.0), _row("s2", "stroke", "left", 0, 19.0),
               _row("s3", "stroke", "left", 0, 12.5)]
            + [_row(f"m{i}", "MS", "left", 0, 7.0 + i) for i in range(3)])
    res = lm.analyse(rows, "opt")
    t = res["tests"]["tilt_rms"]
    assert t["n"] == {"control": 3, "stroke": 3, "MS": 3}
    pair = t["pairs"]["control vs stroke"]
    assert (pair["n_a"], pair["n_b"]) == (3, 3) and abs(pair["delta"]) < 0.2
    assert res["groups"]["tilt_rms"]["control"]["median"] == pytest.approx(12.0)
    assert res["groups"]["tilt_rms"]["control"]["n_trials"] == 202


def test_ungrouped_participants_are_described_but_not_tested():
    rows = [_row(f"{g}{i}", g, "left", 0, 5.0 + i) for g in ("control", "stroke", "ungrouped")
            for i in range(3)]
    res = lm.analyse(rows, "opt")
    assert "ungrouped" in res["groups"]["tilt_rms"]
    assert res["tests"]["tilt_rms"]["kruskal"]["groups"] == 2
    assert set(res["tests"]["tilt_rms"]["n"]) == {"control", "stroke", "MS"}


def test_leave_one_out_gives_the_range_of_p_over_single_removals():
    loo = lm.leave_one_out([1, 2, 3, 4], [10, 11, 12, 13])
    assert loo["n"] == 8 and loo["min"] == loo["max"] == pytest.approx(2 / 35)
    assert lm.leave_one_out([1, 2, 3], [3, 4, 5, 6]) is None


# ── covariates: swing size and recording period ──────────────────────────────

def _confounded_rows():
    """Tilt is exactly 0.2 x excursion for everyone; controls swing bigger."""
    rows = []
    for g, flexes in (("control", (50, 55, 60, 65)), ("stroke", (20, 25, 30)),
                      ("MS", (30, 35, 40, 45))):
        for i, flex in enumerate(flexes):
            rows.append(_row(f"{g}{i}", g, "left", 0, 0.2 * flex, flex=float(flex)))
    return rows


def _adjust(rows, key="opt_flex_rms", how="median"):
    rows = lm.with_dates(rows)
    return lm.adjusted_comparison(lm.participant_values(rows, "opt_tilt_rms"),
                                  lm.participant_values(rows, key, how))


def test_a_difference_made_only_by_swing_size_goes_away_when_normalised():
    rows = _confounded_rows()
    res = lm.analyse(rows, "opt")
    assert res["tests"]["tilt_rms"]["pairs"]["control vs stroke"]["delta"] == 1.0
    assert res["tests"]["ratio_rms"]["pairs"]["control vs stroke"]["delta"] == 0.0
    assert res["tests"]["ratio_rms"]["kruskal"] is None  # every value identical: nothing to test
    adj = _adjust(rows)
    assert adj["slope"]["estimate"] == pytest.approx(0.2)
    for offset in adj["offsets"].values():
        assert offset["estimate"] == pytest.approx(0.0, abs=1e-9)


def test_a_real_group_offset_survives_the_adjustment():
    rows = _confounded_rows()
    rng = np.random.default_rng(0)
    for r in rows:
        r["opt_tilt_rms"] += rng.normal(0, 0.05) + (3.0 if r["group"] == "stroke" else 0.0)
    adj = _adjust(rows)
    stroke = adj["offsets"]["stroke"]
    assert stroke["estimate"] == pytest.approx(3.0, abs=0.3)
    assert stroke["lo"] > 0 and stroke["p"] < 0.01 and adj["group_p"] < 0.01
    assert adj["offsets"]["MS"]["lo"] < 0 < adj["offsets"]["MS"]["hi"]
    assert adj["n"] == 11 and adj["dof"] == 7


def test_adjustment_leaves_out_groups_under_three_and_needs_the_reference():
    rows = [r for r in _confounded_rows() if r["pid"] not in ("stroke2",)]
    adj = _adjust(rows)
    assert set(adj["offsets"]) == {"MS"} and adj["n"] == 8
    rows = [r for r in _confounded_rows() if r["pid"] not in ("control2", "control3")]
    assert _adjust(rows) is None


def test_period_and_day_come_from_the_date():
    assert lm.period_of("2026-07-31") == "early" and lm.period_of("2026-08-01") == "late"
    assert lm.period_of("") == "" and lm.period_of(None) == ""
    assert lm.period_of("not a date") == "" and lm.period_of("2026-13-45") == ""
    assert lm.period_of("2026-08-01T10:30:00") == "late"
    assert lm.day_number("2026-01-11") == 10.0 and math.isnan(lm.day_number("not a date"))
    (r,) = lm.with_dates([_row("1", "MS", "left", 1, 5.0, date="2026-09-02")])
    assert (r["period"], r["late"]) == ("late", 1.0) and r["day"] == 244.0


def _period_rows():
    """Tilt depends on WHEN a participant was recorded (early 3, late 6), not
    on the group. Controls are mostly early, MS mostly late."""
    plan = (("control", ("e", "e", "e", "e", "l")), ("MS", ("e", "l", "l", "l", "l")))
    rows, rng = [], np.random.default_rng(3)
    for g, whens in plan:
        for i, w in enumerate(whens):
            date = "2026-06-15" if w == "e" else "2026-09-01"
            rows.append(_row(f"{g}{i}", g, "left", 0, (3.0 if w == "e" else 6.0) + rng.normal(0, 0.1),
                             date=date))
    return rows


def test_a_group_difference_made_by_recording_period_goes_away_when_adjusted():
    rows = _period_rows()
    parts = lm.participant_values(rows, "opt_tilt_rms")
    assert lm.unadjusted_offsets(parts)["MS"] == pytest.approx(1.8, abs=0.3)
    for key, how in (("late", "mean"), ("day", "median")):
        adj = _adjust(rows, key, how)
        ms = adj["offsets"]["MS"]
        assert abs(ms["estimate"]) < 0.3 and ms["lo"] < 0 < ms["hi"]
    assert _adjust(rows, "late", "mean")["slope"]["estimate"] == pytest.approx(3.0, abs=0.3)


def test_period_counts_say_who_was_recorded_when():
    rows = _period_rows() + [_row("MS0", "MS", "right", 0, 6.0, date="2026-09-01")]
    pc = lm.period_counts(rows)
    assert pc["control"]["early"] == {"trials": 4, "participants": 4}
    assert pc["control"]["only"] == {"early": 4, "late": 1}
    assert pc["MS"]["late"] == {"trials": 5, "participants": 5}
    assert pc["MS"]["only"] == {"early": 0, "late": 4}       # MS0 is in both


# ── analysis sets ────────────────────────────────────────────────────────────

def test_sets_cut_on_registry_baseline_flags_and_period():
    rows = [_row("1", "MS", "left", 1, 5.0),
            _row("1", "MS", "left", 1, 9.0, condition="post", date="2026-09-01"),
            _row("1", "MS", "right", 1, 7.0, flags="low_marker_coverage"),
            _row("1", "MS", "right", 2, 11.0, excluded_class="label_only"),
            _row("1", "MS", "right", 3, 13.0, excluded_class="movement_or_take")]
    got = {name: [r["opt_tilt_rms"] for r in lm.select(rows, "opt", registry, extra)]
           for name, registry, extra in lm.SETS}
    assert got["A. question-specific exclusions (primary)"] == [5.0, 9.0, 7.0, 11.0]
    assert got["B. every registry-listed trial kept out"] == [5.0, 9.0, 7.0]
    assert got["A, baseline conditions only"] == [5.0, 7.0, 11.0]
    assert got["A, no loader quality flag"] == [5.0, 9.0, 11.0]
    assert got["A, recorded before the period boundary"] == [5.0, 7.0, 11.0]
    assert got["nothing kept out"] == [5.0, 9.0, 7.0, 11.0, 13.0]


def test_unmeasured_trials_and_other_instruments_stay_out():
    rows = [_row("1", "control", "left", 1, 5.0), _row("1", "control", "left", 3, 70.0),
            _row("2", "control", "left", 1, 9.0, prefix="imu")]
    rows[1]["opt_status"] = "dropped: no swing found"
    assert lm.analyse(rows, "opt")["n_trials"] == 1
    assert lm.analyse(rows, "imu")["n_trials"] == 1


# ── report and per-trial table ───────────────────────────────────────────────

_META = {"groups": {"control": 4, "stroke": 3, "MS": 4}, "no_metadata": 0, "side_fields": [],
         "diagnoses": {"Unaffected Control": 4, "Stroke": 3, "MS": 4}, "sci_like": [],
         "registry": {"entries": 45, "beside_code": True, "other_copy_entries": 38,
                      "other_copy_same": False,
                      "classes": {"label_only": 13, "optical_only": 21, "movement_or_take": 11}}}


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
    assert "| tilt RMS, window axis (deg) [primary] | control | 4 | 4 | 4 | 4 | 11.50 |" in block
    assert "45 entries, read from beside this code" in block
    assert "does NOT list the same trials" in block


def test_report_never_shows_a_statistic_or_an_exact_count_for_one_or_two_people():
    rows = _confounded_rows() + [_row("solo", "control", "left", 0, 77.77, prefix="imu"),
                                 _row("duo", "control", "left", 0, 88.88, prefix="imu")]
    rows += [_row(f"p{i}", "MS", "left", 0, 5.0 + i, prefix="imu") for i in range(3)]
    block = lm.build_tables(rows, _META)
    phone = block.split("**phone**")
    for value in ("77.7", "88.8", "83.3", "155.5", "177.7"):   # the two people, their median, peaks
        assert value not in block
    g3_phone = phone[2].split("###")[0]
    control_lines = [ln for ln in g3_phone.splitlines() if "| control |" in ln]
    assert control_lines and all("| control | <3 | | | |" in ln for ln in control_lines)
    assert "<3 vs 3 | not tested" in block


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
                   excluded=True, excluded_class="label_only")
    rows[1]["opt_ratio_rms"] = float("nan")
    path = str(tmp_path / "t.csv")
    lm.write_per_trial(path, rows)
    assert "secret" not in open(path, encoding="utf-8").read()
    back = lm.read_per_trial(path)
    assert back[0]["excluded"] is True and back[1]["excluded"] is False
    assert back[0]["excluded_class"] == "label_only" and back[1]["excluded_class"] == ""
    assert back[0]["pid"] == rows[0]["pid"] and back[2]["baseline"] is True
    assert back[0]["date"] == "2026-06-10"
    a, b = lm.analyse(rows, "opt"), lm.analyse(back, "opt")
    assert a["groups"]["tilt_rms"] == b["groups"]["tilt_rms"]


def test_figure_is_written(tmp_path):
    path = str(tmp_path / "f.png")
    lm.write_figure(path, _period_rows() + _confounded_rows())
    assert os.path.getsize(path) > 1000
