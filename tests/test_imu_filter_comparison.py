"""One hub recording into the app's format, and the filters scored against the encoder."""
import json
import math
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import encoder_pendulum_synth as S  # noqa: E402
import encoder_pendulum_validation as V  # noqa: E402
import fixture_phone_export as X  # noqa: E402
import imu_filter_comparison as C  # noqa: E402
from encoder_esp32_csv import read_esp32_csv, write_esp32_csv  # noqa: E402
from neuromech import phone_trial as PT  # noqa: E402

PHONE_T0 = 50_000.0          # ms on the page's clock at the phone's first sample
BOARD_T0 = 9_000_000         # us on the board's clock at the encoder's first sample


def recording(folder, name="pf1211_001", phone=None, late_ms=0.0, flip=False, axes=None, board_rate=1.0, **kw):
    """A made-up swing saved the way the hub saves one. `late_ms`: the phone stamps that much late."""
    tr = S.synthesize(40.0, phone=phone or PT.Phone.ideal(), encoder=S.EncoderErrors(scale=-1.0 if flip else 1.0), **kw)
    start = tr.truth["clock_offset_s"]
    path = os.path.join(str(folder), name + ".csv")
    write_esp32_csv(path, np.round(BOARD_T0 + tr.enc_t * 1e6 * board_rate), np.round(tr.enc_deg * 2400 / 360),
                    counts_per_rev=2400, extra={"missed_samples": 0, "invalid_transitions": 0})
    R = np.eye(3) if axes is None else axes
    acc, rate = tr.accel @ R.T, np.degrees(tr.gyro @ R.T)
    ts = PHONE_T0 + tr.t_s * 1000.0 + late_ms
    motion = [[t, *a, *w, 0.0, 0.0, 0.0] for t, a, w in zip(ts.tolist(), acc.tolist(), rate.tolist())]
    ex = []
    for s in np.arange(tr.t_s[0], tr.t_s[-1], 0.05):              # 4 ms each way
        board = BOARD_T0 + (s + 0.004 - start) * 1e6 * board_rate
        ex.append([PHONE_T0 + s * 1000, board, board, PHONE_T0 + s * 1000 + 8])
    body = {"version": 3, "phone_model": "pretend", "encoder_file": name + ".csv", "motion": motion,
            "handler_minus_event_ms": [1.0] * len(motion), "exchanges": ex, "clock_step_ms": 1.0}
    phi = np.interp(tr.t_s, tr.t_true, tr.phi_true_deg)
    q = C.Rotation.from_rotvec(np.outer(np.radians(phi), [1.0, 0, 0]))     # device to a fixed frame
    body["orientation"] = [[t, *e] for t, e in zip(ts.tolist(), q.as_euler("ZXY", degrees=True).tolist())]
    jpath = os.path.join(str(folder), name + "_phone.json")
    with open(jpath, "w", encoding="utf-8") as fh:
        json.dump(body, fh)
    return jpath


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def scored(path):
    r = C.compare(*C.read_pair(path))
    return r, {x["filter"]: x for x in r["rows"]}


def test_export_is_what_the_app_would_have_saved(tmp_path):
    path = recording(tmp_path)
    phone, out = load(path), X.app_export_path(path)
    assert out.endswith("pf1211_001_app.jsonl")
    n, left_out = X.write_app_export(phone, out)
    recs = V.load_phone_export(out)                     # refuses wrong units, order or fields
    assert n == len(phone["motion"]) and left_out == 0 and len(recs) == 2 * n
    assert [r["sensor"] for r in recs[:2]] == ["accel", "gyro"]
    row = phone["motion"][400]
    assert recs[800]["v"] == pytest.approx(row[1:4])
    assert recs[801]["v"] == pytest.approx([math.radians(v) for v in row[4:7]])
    assert recs[800]["t"] == pytest.approx((row[0] - phone["motion"][0][0]) / 1000)


def test_the_accuracy_analysis_takes_the_export(tmp_path):
    path = recording(tmp_path)
    X.write_app_export(load(path), X.app_export_path(path))
    rc = V.main(["trial", "--phone", X.app_export_path(path), "--encoder", str(tmp_path / "pf1211_001.csv"),
                 "--encoder-format", "esp32_csv", "--encoder-fs", "1000", "--radius-m", "0.30", "--out", str(tmp_path / "r")])
    assert rc in (0, 1, None) and any((tmp_path / "r").iterdir())


def test_samples_with_missing_values_are_left_out_and_counted(tmp_path):
    phone = load(recording(tmp_path))
    phone["motion"][10][2] = None
    phone["motion"][20][5] = None
    phone["motion"][31][0] = phone["motion"][30][0]
    rows, left_out = X.motion_rows(phone)
    assert left_out == 3 and len(rows) == len(phone["motion"]) - 3
    for r in phone["motion"]:
        r[4] = None
    with pytest.raises(X.PhoneExportError, match="rotation rate"):
        X.motion_rows(phone)


def test_rows_without_the_new_columns_still_work(tmp_path):
    phone = load(recording(tmp_path))
    phone["motion"] = [r[:7] for r in phone["motion"]]
    assert X.motion_rows(phone)[0].shape[1] == 7


def test_a_perfect_phone_gives_the_encoders_angle(tmp_path):
    _, f = scored(recording(tmp_path, radius_m=0.0))
    for name in ("gyro", "gyro_two_ends", "kalman", "phone_own"):
        assert f[name]["rmse_deg"] < 1.0, (name, f[name])
        assert f[name]["gain"] == pytest.approx(1.0, abs=0.02), (name, f[name])


def test_neither_the_mounting_nor_the_encoders_direction_matters(tmp_path):
    turned = C.Rotation.from_euler("xyz", [20, 70, -110], degrees=True).as_matrix()
    _, f = scored(recording(tmp_path, radius_m=0.0, flip=True, axes=turned))
    for name in ("gyro", "gyro_two_ends", "kalman"):
        assert f[name]["rmse_deg"] < 1.0, (name, f[name])


def test_a_late_phone_shows_as_delay_and_is_not_hidden(tmp_path):
    r, f = scored(recording(tmp_path, radius_m=0.0, late_ms=40.0))
    assert r["sensor_delay_ms"] == pytest.approx(40, abs=6)
    assert f["gyro"]["lag_ms"] == pytest.approx(40, abs=6)
    assert f["gyro"]["rmse_deg"] > 3 * f["gyro"]["rmse_nolag_deg"]


def test_a_board_with_a_slow_clock_does_not_change_the_size_of_the_swing(tmp_path):
    _, f = scored(recording(tmp_path, radius_m=0.0, board_rate=0.985))
    assert f["gyro"]["gain"] == pytest.approx(1.0, abs=0.005)


def test_gyro_drift_is_seen_and_straightened(tmp_path):
    """The gyro's offset changes after the hold, as a warming sensor's does."""
    path = recording(tmp_path, radius_m=0.0)
    phone = load(path)
    t_rel = PHONE_T0 + S.synthesize(40.0, phone=PT.Phone.ideal(), radius_m=0.0).truth["release_t_phone_s"] * 1000
    for row in phone["motion"]:
        row[4] += 0.3 * (row[0] > t_rel)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(phone, fh)
    _, f = scored(path)
    assert abs(f["gyro"]["rest_err_deg"]) > 3
    assert abs(f["gyro_two_ends"]["rest_err_deg"]) < 0.5
    assert f["gyro_two_ends"]["rmse_deg"] < f["gyro"]["rmse_deg"]


def test_the_wrong_encoder_file_is_refused(tmp_path):
    phone = load(recording(tmp_path))
    phone["exchanges"] = [[a, b - 4e6, c - 4e6, d] for a, b, c, d in phone["exchanges"]]
    with pytest.raises(C.ComparisonError):
        C.compare(phone, read_esp32_csv(tmp_path / "pf1211_001.csv"))


def test_a_recording_cut_off_mid_swing_is_refused(tmp_path):
    phone, enc, _ = C.read_pair(recording(tmp_path))
    keep = np.asarray(enc.t_s) < 14.0
    enc.t_s, enc.angle_deg = np.asarray(enc.t_s)[keep], np.asarray(enc.angle_deg)[keep]
    with pytest.raises(C.ComparisonError, match="came to rest"):
        C.compare(phone, enc)


def test_report_lists_what_was_left_out_and_will_not_choose_on_one_swing(tmp_path):
    path = recording(tmp_path, phone=PT.Phone())
    phone = load(path)
    del phone["orientation"]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(phone, fh)
    (tmp_path / "pf1211_002_phone.json").write_text("{}")
    assert C.main([str(tmp_path), "--out", str(tmp_path / "rep"), "--plots"]) == 0
    text = (tmp_path / "rep" / "filter_comparison.md").read_text(encoding="utf-8")
    assert "Too few swings" in text and "pf1211_002" in text and "no orientation from the phone" in text
    assert (tmp_path / "rep" / "pf1211_001_filters.png").stat().st_size > 5000
    assert C.main([str(tmp_path / "rep")]) == 2


def _res(n, spread=0.0, release_deg=40.0, phone="iPhone 15", **rm):
    """One swing's result as compare() gives it; `spread` is how far each score moves when the
    phone's timing is moved by its clock uncertainty."""
    return {"trial": n, "swing_s": 9, "sensor_delay_ms": 1, "clock_bound_ms": 1, "flags": [], "samples_left_out": 0,
            "release_deg": release_deg, "phone": phone, "largest_gap_ms": 17,
            "rows": [{"trial": n, "filter": k, "rmse_deg": v, "rmse_lo_deg": v - spread, "rmse_hi_deg": v + spread,
                      "rmse_offset_removed_deg": v, "rmse_nolag_deg": v, "lag_ms": 0.0, "gain": 1.0,
                      "rest_err_deg": 0.0} for k, v in rm.items()]}


def test_a_filter_missing_a_swing_is_not_ranked_first():
    rs = [_res(f"pf121{i % 2}_00{i}", app=3.0, gyro=2.0) for i in range(C.MIN_SWINGS - 1)]
    rs += [_res("pf1212_009", app=3.0, gyro=2.0, kalman=0.1)]
    text = C.summary(rs, [])
    assert "filters that can run live: **gyro**" in text and "kalman (NOT on every swing)" in text


def test_a_filter_that_needs_the_end_of_the_recording_is_never_named():
    rs = [_res(f"pf121{i % 2}_00{i}", app=3.0, gyro=2.0, gyro_two_ends=0.5) for i in range(C.MIN_SWINGS)]
    text = C.summary(rs, [])
    assert "gyro_two_ends (after the recording only)" in text       # shown, ranked first ...
    assert "can run live: **gyro**" in text                         # ... but not the one named


def test_no_filter_is_named_from_one_day():
    text = C.summary([_res(f"pf1211_00{i}", app=3.0, gyro=2.0) for i in range(C.MIN_SWINGS)], [])
    assert "No filter is named" in text and "**gyro**" not in text


def test_a_browser_hiccup_passes_and_a_locked_screen_does_not():
    import encoder_delay_test as D
    t = np.arange(0, 10_000, 1000 / 60)                              # 60 a second
    assert D.gap_problem(t) is None
    assert D.gap_problem(np.r_[t[:300], t[304:]]) is None             # four events missed: 83 ms
    assert D.gap_problem(np.r_[t[:300], t[310:]]) is None             # a 167 ms stall
    assert "stopped for 317 ms" in D.gap_problem(np.r_[t[:300], t[318:]])          # 18 events missed: 317 ms
    assert D.gap_problem(np.r_[t[:300], t[480:]])                     # three seconds locked


def test_a_pause_in_the_phones_motion_is_refused_not_bridged(tmp_path):
    path = recording(tmp_path)
    phone = load(path)
    cut = len(phone["motion"]) // 2                                  # the screen locked for half a second
    phone["motion"] = phone["motion"][:cut] + phone["motion"][cut + 50:]
    phone["handler_minus_event_ms"] = phone["handler_minus_event_ms"][:len(phone["motion"])]
    with pytest.raises(X.PhoneExportError, match="motion stopped"):
        X.motion_rows(phone)
    with pytest.raises(C.ComparisonError, match="motion stopped"):
        C.compare(phone, read_esp32_csv(tmp_path / "pf1211_001.csv"))


def _days(**kw):
    """MIN_SWINGS swings spread over two days."""
    return [_res(f"pf121{i % 2}_00{i}", **kw) for i in range(C.MIN_SWINGS)]


def test_no_filter_is_named_when_the_clock_uncertainty_could_swap_the_first_two():
    """Review 2026-12-16 (A): a few ms of timing error moves the scores by ~0.05 deg per ms."""
    text = C.summary(_days(spread=0.3, app=3.0, gyro=0.5, kalman=0.9), [])
    assert "gyro and kalman swap places" in text and "**gyro**" not in text
    text = C.summary(_days(spread=0.1, app=3.0, gyro=0.5, kalman=0.9), [])
    assert "can run live: **gyro**" in text


def test_no_filter_is_named_when_it_wins_on_too_few_swings():
    rs = [_res(f"pf121{i % 2}_00{i}", app=3.0, gyro=g, kalman=1.0)
          for i, g in enumerate([0.1, 0.1, 0.1, 1.2, 1.2, 1.2])]          # median 0.65, but wins only 3 of 6
    text = C.summary(rs, [])
    assert "beats kalman on only 3 of 6" in text and "**gyro**" not in text


def test_no_filter_is_named_across_phone_models_or_without_each_release_angle():
    rs = _days(app=3.0, gyro=0.5, kalman=0.9)
    rs[0]["phone"] = "Pixel 8"
    assert "2 phone models" in C.summary(rs, [])
    rs = _days(app=3.0, gyro=0.5, kalman=0.9)
    rs[0]["release_deg"] = 20.0                                          # a single swing from 20 deg
    assert "too few swings from release angle(s) 20 deg (1)" in C.summary(rs, [])


def test_five_swings_on_one_day_and_one_on_another_name_no_filter():
    rs = [_res(f"pf1211_00{i}", app=3.0, gyro=0.5, kalman=0.9) for i in range(C.MIN_SWINGS - 1)]
    rs += [_res("pf1212_001", app=3.0, gyro=0.5, kalman=0.9)]
    assert "at least 2 swings on each of two days" in C.summary(rs, [])


def test_the_report_puts_the_app_rows_on_the_same_footing():
    text = C.summary(_days(app=3.0, gyro=0.5, kalman=0.9), [])
    assert "Error with its offset removed" in text and "compare them on 'Error with its offset removed'" in text


def test_swings_flagged_not_comparable_are_not_scored(tmp_path, monkeypatch):
    import encoder_delay_test as D
    path = recording(tmp_path)
    real = D.delay_ms

    def flagged(*a, **k):
        r = real(*a, **k)
        r.flags.append("negative_delay")
        return r
    monkeypatch.setattr(D, "delay_ms", flagged)
    with pytest.raises(C.ComparisonError, match="not comparable"):
        C.compare(load(path), read_esp32_csv(tmp_path / "pf1211_001.csv"))


def test_a_short_pause_inside_the_swing_is_not_scored(tmp_path):
    """Review 2026-12-16 (4): 12 events missed near the fastest point moved gyro 0.5 -> 4.0 deg
    while every stall check passed."""
    path = recording(tmp_path)
    phone = load(path)
    i = int(np.argmax([abs(m[4]) for m in phone["motion"]]))           # the fastest point of the swing
    phone["motion"] = phone["motion"][:i] + phone["motion"][i + 12:]
    phone["handler_minus_event_ms"] = phone["handler_minus_event_ms"][:len(phone["motion"])]
    with pytest.raises(C.ComparisonError, match="paused for"):
        C.compare(phone, read_esp32_csv(tmp_path / "pf1211_001.csv"))
    phone = load(path)                                                   # four missed (84 ms) is harmless
    phone["motion"] = phone["motion"][:i] + phone["motion"][i + 4:]
    phone["handler_minus_event_ms"] = phone["handler_minus_event_ms"][:len(phone["motion"])]
    C.compare(phone, read_esp32_csv(tmp_path / "pf1211_001.csv"))
