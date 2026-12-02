# tests/test_lateral_swing_components.py
"""The tip / twist / knee-travel split, on synthetic rotations and rows.
No participant data: nothing here reads Recordings or OptiTrack_Recordings."""
import math
import os
import sys

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import lateral_swing_components as sc

_AXIS = np.array([0.2, 0.9, -0.3]) / np.linalg.norm([0.2, 0.9, -0.3])
_LONG0 = np.cross(_AXIS, [1.0, 0.0, 0.0]) / np.linalg.norm(np.cross(_AXIS, [1.0, 0.0, 0.0]))
_FREQ = 0.9
_REST_DEG = 70.0


def _swing(n=900, seconds=9.0):
    """Flexion of a damped swing that starts at the release pose and settles."""
    t = np.linspace(0, seconds, n)
    return t, _REST_DEG * (1 - np.exp(-0.5 * t) * np.cos(2 * np.pi * _FREQ * t))


def _build(flex_deg, tip_deg=None, twist_deg=None):
    """Rotation vectors of a shank that flexes about _AXIS and, on top, tips
    sideways and twists about its own long axis by the given series."""
    n = len(flex_deg)
    tip = np.zeros(n) if tip_deg is None else np.asarray(tip_deg, float)
    twist = np.zeros(n) if twist_deg is None else np.asarray(twist_deg, float)
    r_flex = Rotation.from_rotvec(np.outer(np.radians(flex_deg), _AXIS))
    carried = r_flex.apply(_LONG0)
    side = np.cross(_AXIS, carried)
    perp = Rotation.from_rotvec(np.radians(tip)[:, None] * side
                                + np.radians(twist)[:, None] * carried)
    return (perp * r_flex).as_rotvec()


def _gravity():
    """Gravity in the release frame for a shank that hangs along it at rest."""
    return Rotation.from_rotvec(math.radians(_REST_DEG) * _AXIS).apply(_LONG0)


def _centroids(rv, radius=0.25, knee=(1.0, 2.0, 3.0), shift=None):
    c = np.asarray(knee) + Rotation.from_rotvec(rv).apply(radius * _LONG0)
    return c if shift is None else c + shift


def test_pure_hinge_has_no_tip_no_twist_and_a_still_knee():
    t, flex = _swing()
    rv = _build(flex)
    mask = np.ones(len(t), bool)
    out = sc.components(t, rv, mask, centroids=_centroids(rv))
    for k in ("tip_rms", "twist_rms", "tip_locked_rms", "twist_slow_rms", "knee_side_rms_mm"):
        assert out[k] == pytest.approx(0.0, abs=1e-6)
    assert out["radius_m"] == pytest.approx(0.25, rel=1e-6)
    assert out["period_s"] == pytest.approx(1 / _FREQ, rel=0.05)


def test_swing_twist_split_is_exact():
    t, flex = _swing()
    rv = _build(flex, tip_deg=4 * np.sin(t), twist_deg=6 * np.cos(2 * t))
    f, perp = sc.swing_twist(rv, _AXIS)
    assert np.degrees(f) == pytest.approx(flex, abs=1e-6)
    assert np.abs(perp @ _AXIS).max() < 1e-9
    back = Rotation.from_rotvec(perp) * Rotation.from_rotvec(np.outer(f, _AXIS))
    assert (back * Rotation.from_rotvec(rv).inv()).magnitude().max() < 1e-9


@pytest.mark.parametrize("source", ["positions", "gravity"])
def test_tip_and_twist_are_told_apart(source):
    t, flex = _swing()
    # The shank traces a narrow ellipse: the tip is a quarter cycle behind the
    # flexion swing and 5 % of its size.
    lag = 0.05 * _REST_DEG * np.exp(-0.5 * t) * np.sin(2 * np.pi * _FREQ * t)
    rv = _build(flex, tip_deg=lag, twist_deg=5.0 * (1 - np.exp(-3 * t)))
    mask = np.ones(len(t), bool)
    kw = {"centroids": _centroids(rv)} if source == "positions" else {"gravity": _gravity()}
    out = sc.components(t, rv, mask, **kw)
    # The tip is a swing-locked motion of 5 % of the flexion swing, with no offset.
    # (A tip exactly in step with flexion is a different swing axis, not a tip.)
    assert out["tip_locked_pct"] == pytest.approx(5.0, abs=0.9)     # the drop inflates the swing size
    assert out["tip_rest"] < 0.3
    assert out["tip_locked_rms"] > 0.8 * out["tip_rms"]
    # The twist is a 5 deg step that stays: an offset, not motion with the swing.
    assert out["twist_rest"] == pytest.approx(5.0, abs=0.3)
    assert out["twist_slow_rms"] == pytest.approx(5.0, abs=0.6)
    assert out["twist_locked_rms"] < 0.5


def test_turning_the_long_axis_mixes_tip_into_twist():
    t, flex = _swing()
    rv = _build(flex, twist_deg=5.0 * (1 - np.exp(-3 * t)))
    mask = np.ones(len(t), bool)
    out = sc.components(t, rv, mask, gravity=_gravity(), long_turn_deg=20.0)
    assert out["tip_rest"] == pytest.approx(5.0 * math.sin(math.radians(20)), abs=0.2)
    assert out["twist_rest"] == pytest.approx(5.0 * math.cos(math.radians(20)), abs=0.2)


def test_sideways_travel_of_the_knee_is_reported_in_mm_and_is_not_rotation():
    t, flex = _swing()
    rv = _build(flex)
    slide = 0.004 * np.sin(2 * np.pi * 0.3 * t)                  # 4 mm peak, along the axis
    c = _centroids(rv, shift=slide[:, None] * _AXIS)
    out = sc.components(t, rv, np.ones(len(t), bool), centroids=c, ref_centroid=c[0])
    assert out["knee_side_rms_mm"] == pytest.approx(4.0 / math.sqrt(2), rel=0.15)
    assert out["tip_rms"] == pytest.approx(0.0, abs=1e-6)
    # The same positions in millimetres give the same answer.
    out_mm = sc.components(t, rv, np.ones(len(t), bool), centroids=c * 1000.0,
                           ref_centroid=c[0] * 1000.0)
    assert out_mm["knee_side_rms_mm"] == pytest.approx(out["knee_side_rms_mm"], rel=1e-6)
    assert out_mm["radius_m"] == pytest.approx(0.25, rel=1e-3)


def test_untracked_samples_and_short_swings():
    t, flex = _swing()
    rv = _build(flex, tip_deg=2.0 * (1 - np.exp(-3 * t)))
    gaps = rv.copy()
    gaps[100:160] = np.nan
    out = sc.components(t, gaps, np.ones(len(t), bool), gravity=_gravity())
    assert out["tip_rest"] == pytest.approx(2.0, abs=0.2)
    with pytest.raises(ValueError):
        sc.components(t, rv, t < 0.2, gravity=_gravity())
    with pytest.raises(ValueError):
        sc.components(t, rv, np.ones(len(t), bool))               # no long axis


def test_thigh_out_of_plane_reads_only_the_out_of_plane_turn():
    n = 200
    ang = np.radians(np.linspace(0, 6, n))                       # bar tips 6 deg toward the axis
    in_plane = np.cross(_AXIS, _LONG0)
    d = np.cos(ang)[:, None] * in_plane + np.sin(ang)[:, None] * _AXIS
    bar = np.stack([k * 0.05 * d for k in (-1.0, 0.0, 1.0)])     # (3 markers, n, 3)
    got = sc.thigh_out_of_plane(bar, _AXIS, np.ones(n, bool))
    assert got == pytest.approx(np.sqrt(np.mean(np.degrees(ang) ** 2)), rel=1e-3)
    spin = Rotation.from_rotvec(np.outer(np.linspace(0, 1, n), _AXIS)).apply(in_plane)
    bar2 = np.stack([k * 0.05 * spin for k in (-1.0, 0.0, 1.0)])
    assert sc.thigh_out_of_plane(bar2, _AXIS, np.ones(n, bool)) == pytest.approx(0.0, abs=1e-6)


# ── the tables, on synthetic rows ────────────────────────────────────────────

def _row(pid, group, trial, tip, twist, date, prefix="opt"):
    row = {"trial_key": f"{pid}_left_pre_T{trial}", "pid": pid, "group": group, "leg": "left",
           "condition": "pre", "leg_key": f"{pid}_left_pre", "baseline": True,
           "excluded": False, "excluded_class": "", "date": date, f"{prefix}_status": "ok",
           f"{prefix}_flags": ""}
    for key, *_ in sc.MEASURES:
        row[f"{prefix}_{key}"] = 1.0
    row.update({f"{prefix}_tip_rms": tip, f"{prefix}_twist_rms": twist,
                f"{prefix}_tip_rms_turned": tip + 0.5, f"{prefix}_twist_rms_turned": twist - 0.5,
                f"{prefix}_tip_slow_rms": tip * 0.8, f"{prefix}_tip_locked_rms": tip * 0.5,
                f"{prefix}_tip_noise_rms": tip * 0.3, f"{prefix}_twist_slow_rms": twist * 0.9,
                f"{prefix}_twist_locked_rms": twist * 0.3, f"{prefix}_twist_noise_rms": twist * 0.3})
    return row


def _rows():
    rows = []
    for i in range(4):
        for k in range(2):
            rows.append(_row(f"c{i}", "control", k, 1.0 + 0.1 * i, 2.0 + 0.1 * i, f"2026-06-{10 + i}"))
            rows.append(_row(f"m{i}", "MS", k, 1.05 + 0.1 * i, 4.0 + 0.1 * i, f"2026-06-{12 + i}"))
            rows.append(_row(f"s{i}", "stroke", k, 1.1 + 0.1 * i, 3.0 + 0.1 * i, f"2026-06-{11 + i}"))
    return rows


def test_measure_rows_put_the_difference_where_it_is():
    by = {m["key"]: m for m in sc.measure_rows(_rows(), "opt")}
    twist, tip = by["twist_rms"], by["tip_rms"]
    assert twist["groups"]["MS"]["median"] == pytest.approx(4.15)
    assert twist["tests"]["pairs"]["control vs MS"]["delta"] == pytest.approx(-1.0)
    assert abs(tip["tests"]["pairs"]["control vs MS"]["delta"]) < 0.5
    assert twist["adjusted"]["offsets"]["MS"]["estimate"] == pytest.approx(2.0, abs=0.2)
    assert "knee_side_rms_mm" not in {m["key"] for m in sc.measure_rows(_rows(), "imu")}


def test_small_cells_are_not_shown_and_the_tables_build():
    rows = [r for r in _rows() if not (r["group"] == "stroke" and r["pid"] in ("s2", "s3"))]
    block = sc.build_tables(rows)
    assert "n<3" in block and "### C1." in block and "### C6." in block
    stroke_cells = [ln for ln in block.splitlines() if ln.startswith("| twist, total RMS")]
    assert stroke_cells and "n<3" in stroke_cells[0]
    rows = _rows()
    before = [dict(r) for r in rows]
    s = sc.shares(rows, "opt")
    assert rows == before                                    # the caller's rows are not altered
    assert s["n"] == 12 and 0 < s["tip_slow"] < 1
    assert sc.shares(_rows(), "imu") is None


def test_report_block_is_replaced_between_the_markers(tmp_path):
    p = tmp_path / "r.md"
    p.write_text(f"head\n{sc.BEGIN}\nold\n{sc.END}\ntail\n", encoding="utf-8")
    sc.write_report(str(p), "new")
    text = p.read_text(encoding="utf-8")
    assert "old" not in text and "new" in text and text.startswith("head") and "tail" in text
    q = tmp_path / "bare.md"
    q.write_text("no markers", encoding="utf-8")
    with pytest.raises(SystemExit):
        sc.write_report(str(q), "x")


def test_paired_agreement_uses_only_trials_both_instruments_measured():
    rows = _rows()
    for i, r in enumerate(rows):
        r.update({k.replace("opt_", "imu_"): v for k, v in r.items() if k.startswith("opt_")})
        r["imu_twist_rms"] = r["opt_twist_rms"] * 2.0
    rows[0]["imu_status"] = "dropped: unreadable phone file"
    by = {a["key"]: a for a in sc.paired_agreement(rows)}
    assert by["twist_rms"]["n_trials"] == len(rows) - 1 and by["twist_rms"]["n_participants"] == 12
    assert by["twist_rms"]["spearman"] == pytest.approx(1.0)
    assert by["twist_rms"]["imu_median"] == pytest.approx(2 * by["twist_rms"]["opt_median"])
    assert "spearman" not in sc.paired_agreement(rows[:4])[0]      # two participants


def test_control_range_counts_patients_above_the_controls():
    rows = _rows()
    for r in rows:                       # locked tip 0.5 * tip, locked twist 0.3 * twist
        r["opt_flex_osc_rms"] = 10.0
    by = {m["key"]: m for m in sc.control_range(rows, "opt")}
    both = by["locked_rms"]
    assert both["groups"]["control"]["min"] == pytest.approx(math.hypot(0.5, 0.6))
    assert by["locked_pct"]["groups"]["control"]["min"] == pytest.approx(10 * math.hypot(0.5, 0.6))
    # MS twist is 2 deg above control on every participant; stroke 1 deg
    assert both["above"]["MS"] == {"max": 4, "second": 4, "n": 4}
    assert both["above"]["stroke"] == {"max": 4, "second": 4, "n": 4}
    # the tip alone overlaps: only the top MS participants pass the highest control
    tip = by["tip_locked_rms"]["above"]["MS"]
    assert tip == {"max": 1, "second": 2, "n": 4}
    assert "control" not in {g for g, a in both["above"].items() if a}


def test_control_range_shows_nothing_for_small_cells():
    rows = [r for r in _rows() if not (r["group"] == "control" and r["pid"] in ("c2", "c3"))]
    for r in rows:
        r["opt_flex_osc_rms"] = 10.0
    m = {x["key"]: x for x in sc.control_range(rows, "opt")}["locked_rms"]
    assert m["groups"]["control"]["suppressed"] and m["above"]["MS"] is None
    block = sc.build_tables(rows)
    assert "### C7." in block and "not shown" in block
    assert sc.control_range(_rows(), "imu") == []


def _range_rows():
    rows = _rows()
    for r in rows:
        r["opt_flex_osc_rms"] = 10.0
    return rows


def test_control_range_ties_small_patient_groups_and_tiny_swings():
    rows = _range_rows()
    top = max(r["opt_twist_locked_rms"] for r in rows if r["group"] == "control")
    for r in rows:
        if r["pid"] == "m0":             # level with the highest control: not above it
            r["opt_twist_locked_rms"] = top
        if r["pid"] == "m3":             # too small a swing to take a percentage of
            r["opt_flex_osc_rms"] = 0.5
    rows = [r for r in rows if r["pid"] not in ("s2", "s3")]
    before = [dict(r) for r in rows]
    by = {m["key"]: m for m in sc.control_range(rows, "opt")}
    assert rows == before                                   # the caller's rows are untouched
    assert by["twist_locked_rms"]["above"]["MS"] == {"max": 3, "second": 4, "n": 4}
    assert by["locked_pct"]["groups"]["MS"]["n_participants"] == 3
    assert by["locked_rms"]["groups"]["MS"]["n_participants"] == 4
    assert by["locked_rms"]["above"]["stroke"] is None      # two stroke participants
    L: list = []
    sc._range_table(L, rows, "opt")
    line = [ln for ln in L if ln.startswith("| twist, swing-locked RMS")]
    assert line[0].split(" | ")[2] == "n<3" and line[0].split(" | ")[4] == "not shown"


def test_control_range_hides_a_subset_cell_that_could_be_subtracted():
    rows = _range_rows()
    early = lambda r: r["pid"] != "c3"                      # leaves out one control
    m = {x["key"]: x for x in sc.control_range(rows, "opt", early)}["locked_rms"]
    assert m["groups"]["control"]["hidden"] and not m["groups"]["MS"]["hidden"]
    assert m["above"]["MS"]["n"] == 4                       # the counts stay
    L: list = []
    sc._range_table(L, rows, "opt", early)
    cells = L[2].split(" | ")
    assert cells[1] == "not shown (3)" and " to " in cells[3]
    L = []
    sc._range_table(L, rows, "opt", lambda r: r["group"] != "stroke")
    assert L[2].split(" | ")[2] == "none" and L[2].split(" | ")[4] == "none"
    assert not any(c["hidden"] for x in sc.control_range(rows, "opt") for c in x["groups"].values())
