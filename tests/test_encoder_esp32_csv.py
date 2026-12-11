"""The fixture logger's CSV (format `esp32_csv`) read through the free-pendulum analysis."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from encoder_esp32_csv import read_esp32_csv, write_esp32_csv  # noqa: E402
from encoder_pendulum_validation import ValidationError, read_encoder  # noqa: E402

CPR = 8000


def swing(n=3000, t0_us=5_000_000, amp_deg=40.0, f_hz=0.9):
    t = t0_us + np.arange(n) * 1000
    c = np.round(CPR / 360 * amp_deg * np.cos(2 * np.pi * f_hz * (t - t[0]) / 1e6)).astype(int)
    return t, c


@pytest.mark.parametrize("f_hz", [0.9, 1.25])
def test_round_trip_gives_degrees_and_seconds(tmp_path, f_hz):
    t, c = swing(f_hz=f_hz)
    p = tmp_path / "pf1204_001.csv"
    write_esp32_csv(p, t, c, counts_per_rev=CPR)
    tr = read_encoder(p, "esp32_csv")
    assert tr.fs_hz == 1000 and tr.t_s[0] == 0
    assert abs(tr.angle_deg.max() - 40) < 0.05
    assert tr.meta["t0_us"] == 5_000_000
    assert tr.meta["format"] == "esp32_csv" and tr.meta["counts_per_rev"] == CPR


def test_zero_count_is_subtracted(tmp_path):
    t, c = swing()
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t, c + 123, counts_per_rev=CPR, zero_count=123)
    assert abs(read_esp32_csv(p).angle_deg.max() - 40) < 0.05


@pytest.mark.parametrize("opt, value", [("counts_per_rev", 2400), ("sample_rate_hz", 500)])
def test_option_disagreeing_with_header_is_refused(tmp_path, opt, value):
    t, c = swing()
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t, c, counts_per_rev=CPR)
    with pytest.raises(ValidationError, match=opt):
        read_encoder(p, "esp32_csv", **{opt: value})


def test_matching_options_are_accepted(tmp_path):
    t, c = swing()
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t, c, counts_per_rev=CPR)
    read_encoder(p, "esp32_csv", counts_per_rev=CPR, sample_rate_hz=1000)


def test_truncated_file_is_refused_unless_allowed(tmp_path):
    t, c = swing()
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t, c, counts_per_rev=CPR, truncated=True)
    with pytest.raises(ValidationError, match="truncated"):
        read_encoder(p, "esp32_csv")
    assert len(read_encoder(p, "esp32_csv", allow_truncated=True).t_s) == len(t)


def test_gap_longer_than_20_ms_is_refused(tmp_path):
    t, c = swing()
    keep = np.r_[0:1000, 1030:len(t)]
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t[keep], c[keep], counts_per_rev=CPR)
    with pytest.raises(ValidationError, match="gap"):
        read_encoder(p, "esp32_csv")


def test_short_gap_is_read_and_reported(tmp_path):
    t, c = swing()
    keep = np.r_[0:1000, 1004:len(t)]
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t[keep], c[keep], counts_per_rev=CPR)
    assert read_encoder(p, "esp32_csv").meta["max_dt_ms"] == pytest.approx(5.0)


def test_a_gap_over_5_ms_is_refused(tmp_path):
    """Samples are joined by straight lines. Across 6 ms at the top of a hard swing that is
    already a few hundredths of a degree; the old 20 ms limit allowed 0.3 degrees."""
    t, c = swing()
    keep = np.r_[0:1000, 1005:len(t)]
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t[keep], c[keep], counts_per_rev=CPR)
    with pytest.raises(ValidationError, match="gap of 6 ms"):
        read_encoder(p, "esp32_csv")


def test_board_health_travels_in_the_file(tmp_path):
    t, c = swing()
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t, c, counts_per_rev=CPR, extra={"missed_samples": 2, "invalid_transitions": 0})
    meta = read_esp32_csv(p).meta
    assert (meta["missed_samples"], meta["invalid_transitions"]) == (2, 0)
    write_esp32_csv(p, t, c, counts_per_rev=CPR)                       # a file from before the counters
    meta = read_esp32_csv(p).meta
    assert meta["missed_samples"] is None and meta["invalid_transitions"] is None
    write_esp32_csv(p, t, c, counts_per_rev=CPR, extra={"missed_samples": 0, "invalid_transitions": 0,
                                                         "damaged_lines": 1, "board_clock_ppm": -8200})
    meta = read_esp32_csv(p).meta
    assert (meta["damaged_lines"], meta["board_clock_ppm"]) == (1, -8200)
    assert meta["max_dt_ms"] < 1.01                                    # times are not rescaled by the clock rate


def test_a_board_that_did_not_report_its_counters_is_not_read_as_clean(tmp_path):
    from encoder_pendulum_validation import ValidationError
    t, c = swing()
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t, c, counts_per_rev=CPR, extra={"missed_samples": "unknown", "invalid_transitions": "unknown"})
    with pytest.raises(ValidationError, match="did not report its signal counters"):
        read_esp32_csv(p)
    meta = read_esp32_csv(p, allow_signal_errors=True).meta
    assert meta["invalid_transitions"] is None and meta["health_unknown"]


def test_signal_errors_refuse_the_file_unless_allowed(tmp_path):
    t, c = swing()
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t, c, counts_per_rev=CPR, extra={"missed_samples": 0, "invalid_transitions": 4})
    with pytest.raises(ValidationError, match="4 invalid encoder transition.*0.4 deg"):
        read_esp32_csv(p)
    assert read_esp32_csv(p, allow_signal_errors=True).meta["invalid_transitions"] == 4


def test_missing_header_key_is_refused(tmp_path):
    t, c = swing()
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t, c, counts_per_rev=CPR)
    text = "\n".join(ln for ln in p.read_text().splitlines() if not ln.startswith("# zero_count"))
    p.write_text(text + "\n")
    with pytest.raises(ValidationError, match="zero_count"):
        read_encoder(p, "esp32_csv")


def test_not_a_logger_file_is_refused(tmp_path):
    p = tmp_path / "a.csv"
    p.write_text("time_s,position_deg\n0,0\n")
    with pytest.raises(ValidationError, match="pendulastic-encoder"):
        read_encoder(p, "esp32_csv")


def test_reversed_sign_is_read(tmp_path):
    t, c = swing()
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t, -c, counts_per_rev=CPR)
    assert abs(read_encoder(p, "esp32_csv").angle_deg.min() + 40) < 0.05


def test_rest_drift_is_reported_not_refused(tmp_path):
    t, c = swing()
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t, c, counts_per_rev=CPR, rest_count_end=5)
    assert read_encoder(p, "esp32_csv").meta["rest_drift_counts"] == 5


def test_a_labview_option_is_refused_by_name(tmp_path):
    t, c = swing()
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t, c, counts_per_rev=CPR)
    with pytest.raises(ValidationError, match="n_channels"):
        read_encoder(p, "esp32_csv", n_channels=7)


@pytest.mark.skipif(not os.environ.get("PENDULUM_FIXTURE_SAMPLE"), reason="needs a file from the board")
def test_real_board_file_reads():
    tr = read_encoder(os.environ["PENDULUM_FIXTURE_SAMPLE"], "esp32_csv")
    assert tr.meta["max_dt_ms"] < 2.0


def test_same_swing_gives_the_same_tracking_as_the_labview_file(tmp_path):
    """The analysis must not care which file the encoder angle came from: one synthetic
    swing, written as the motor rig's .bin and as the logger's CSV at 8000 counts per turn."""
    import encoder_pendulum_synth as S
    import encoder_pendulum_validation as V

    tr = S.synthesize(name="e2e", release_deg=40.0)
    phone = S.write(tr, str(tmp_path), str(tmp_path / "e2e.bin"))
    counts = np.round(np.asarray(tr.enc_deg) * CPR / 360.0).astype(int)
    t_us = 7_000_000 + np.round(np.asarray(tr.enc_t) * 1e6).astype(np.int64)
    write_esp32_csv(tmp_path / "e2e.csv", t_us, counts, counts_per_rev=CPR)

    ref = V.analyse_trial(phone, str(tmp_path / "e2e.bin"), radius_m=0.30,
                          encoder_opts=dict(sample_rate_hz=1000.0, n_channels=7))
    got = V.analyse_trial(phone, str(tmp_path / "e2e.csv"), radius_m=0.30, encoder_format="esp32_csv",
                          encoder_opts=dict(sample_rate_hz=1000.0, counts_per_rev=CPR))
    assert got["encoder_format"] == "esp32_csv"
    num = [k for k in ref if isinstance(ref[k], float) and np.isfinite(ref[k]) and "rmse" in k]
    assert num, "the reference analysis reported no RMSE column"
    for k in num:
        # 0.045 deg quantisation: RMSE may move by a few hundredths of a degree, not more
        assert got[k] == pytest.approx(ref[k], abs=0.05), k


# ── found in independent review, 2026-12-04 ──
def _file(tmp_path, **kw):
    t, c = swing()
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t, c, counts_per_rev=CPR, **kw)
    return p


def test_header_rate_must_match_the_time_stamps(tmp_path):
    t, c = swing()
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t[0] + (t - t[0]) * 2, c, counts_per_rev=CPR)      # 500 Hz stamps, header says 1000
    with pytest.raises(ValidationError, match="sample_rate_hz"):
        read_esp32_csv(p)


def test_time_going_backwards_is_refused_by_the_reader_itself(tmp_path):
    t, c = swing()
    t = t.copy()
    t[1500:] -= 2_000_000                                                  # a clock wrap
    p = tmp_path / "a.csv"
    write_esp32_csv(p, t, c, counts_per_rev=CPR)
    with pytest.raises(ValidationError, match="backwards"):
        read_esp32_csv(p)


def test_byte_order_mark_and_blank_header_line_are_read(tmp_path):
    p = _file(tmp_path)
    lines = p.read_text().splitlines()
    p.write_bytes(b"\xef\xbb\xbf" + ("\r\n".join(lines[:3] + [""] + lines[3:]) + "\r\n").encode())
    assert abs(read_esp32_csv(p).angle_deg.max() - 40) < 0.05


def test_power_cut_partial_last_row_is_dropped_and_reported(tmp_path):
    p = _file(tmp_path)
    p.write_text(p.read_text() + "8000000,")
    tr = read_esp32_csv(p)
    assert tr.meta["partial_last_row"] is True and len(tr.t_s) == 3000


def test_bad_row_in_the_middle_is_refused_with_its_number(tmp_path):
    p = _file(tmp_path)
    lines = p.read_text().splitlines()
    lines[500] = lines[500] + ",7"
    p.write_text("\n".join(lines) + "\n")
    with pytest.raises(ValidationError, match="3 columns"):
        read_esp32_csv(p)


def test_truncated_false_is_not_truncated(tmp_path):
    p = _file(tmp_path)
    p.write_text(p.read_text().replace("# truncated=0", "# truncated=false"))
    assert read_esp32_csv(p).meta["truncated"] is False


def test_trial_command_line_reads_esp32_csv(tmp_path):
    import encoder_pendulum_synth as S
    import encoder_pendulum_validation as V

    tr = S.synthesize(name="cli", release_deg=40.0)
    phone = S.write(tr, str(tmp_path), str(tmp_path / "cli.bin"))
    counts = np.round(np.asarray(tr.enc_deg) * CPR / 360.0).astype(int)
    write_esp32_csv(tmp_path / "cli.csv", np.round(np.asarray(tr.enc_t) * 1e6).astype(np.int64), counts,
                    counts_per_rev=CPR)
    rc = V.main(["trial", "--phone", phone, "--encoder", str(tmp_path / "cli.csv"), "--encoder-format", "esp32_csv",
                 "--encoder-fs", "1000", "--radius-m", "0.30", "--out", str(tmp_path / "rep")])
    assert rc == 0 and (tmp_path / "rep" / "trial.csv").exists()
    assert "esp32_csv" in (tmp_path / "rep" / "trial.csv").read_text()
