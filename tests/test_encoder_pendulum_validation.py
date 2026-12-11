"""encoder_pendulum_validation: the estimators on signals with a known answer, the
encoder adapter, the refusals, and the whole pipeline on synthetic fixture trials with
planted clock offset, gain, encoder offset and noise.

Synthetic only: nothing here reads a recording. The tolerances are stated next to each
assertion; they are how well the script recovers what was planted, not acceptance limits.
"""
import csv
import json
import math
import os

import numpy as np
import pytest

import encoder_pendulum_synth as S
import encoder_pendulum_validation as V


# ───────────────────────── estimators on known signals ─────────────────────────
def test_release_onset_agrees_between_a_fast_and_a_slow_clock():
    """The same ramp seen at 1 kHz and at 60 Hz (then on the 200 Hz grid): the two onsets
    agree within 3 ms, and each is within 15 ms of the true corner."""
    f, t_rel = 0.82, 6.0

    def rate(t):
        return np.where(t > t_rel, 3.0 * np.abs(np.sin(2 * np.pi * f * (t - t_rel))) * np.exp(-0.15 * (t - t_rel)), 0.0)

    grid = np.arange(0, 20, 1 / V.ALIGN_FS_HZ)
    fast = V._lowpass(rate(grid), V.ALIGN_FS_HZ, V.RATE_LOWPASS_HZ)
    t60 = np.arange(0, 20, 1 / 60.0)
    slow = V._lowpass(np.interp(grid, t60, rate(t60)), V.ALIGN_FS_HZ, V.RATE_LOWPASS_HZ)
    a, pk, hold = V.release_onset(grid, fast)
    b, _, _ = V.release_onset(grid, slow)
    assert abs(a - b) < 0.003
    assert abs(a - t_rel) < 0.015 and abs(b - t_rel) < 0.015
    assert hold < 0.01 and 2.5 < pk < 3.0


def test_release_is_not_a_brisk_lift_or_an_end_tap():
    """A lift faster than the swing it precedes, then a hold, the swing, and a tap at the
    end: the release is the swing's onset. `near` picks a named candidate instead."""
    grid = np.arange(0, 30, 1 / V.ALIGN_FS_HZ)
    lift = 2.5 * np.sin(np.pi * np.clip((grid - 2.0) / 0.4, 0, 1)) ** 2            # peaks above the swing
    swing = np.where(grid > 8.0, 1.75 * np.abs(np.sin(2 * np.pi * 0.82 * (grid - 8.0))) * np.exp(-0.15 * (grid - 8.0)), 0.0)
    tap = 0.3 * np.exp(-0.5 * ((grid - 27.0) / 0.02) ** 2)
    r = V._lowpass(lift + swing + tap, V.ALIGN_FS_HZ, V.RATE_LOWPASS_HZ)
    t0, pk, _ = V.release_onset(grid, r)
    assert abs(t0 - 8.0) < 0.02 and 1.5 < pk < 1.8
    assert abs(V.release_onset(grid, r, near=2.1)[0] - 2.0) < 0.1
    with pytest.raises(V.ValidationError, match="within 1 s"):
        V.release_onset(grid, r, near=20.0)


def test_xcorr_offset_finds_a_shift_and_a_flipped_polarity():
    fs = 200.0
    t = np.arange(0, 20, 1 / fs)
    sig = lambda tt: np.where(tt > 5, np.sin(2 * np.pi * 0.8 * (tt - 5)) * np.exp(-0.2 * (tt - 5)), 0.0)  # noqa: E731
    off, sign, q = V.xcorr_offset(-sig(t - 0.4375), sig(t), fs)     # a is b, 437.5 ms late, upside down
    assert abs(off - 0.4375) < 0.001
    assert sign == -1 and q > 0.99


def test_best_lag_recovers_a_planted_lag():
    t = np.arange(0, 12, 0.01)
    e = 30 * np.sin(2 * np.pi * 0.85 * t) * np.exp(-0.2 * t)
    p = 30 * np.sin(2 * np.pi * 0.85 * (t - 0.063)) * np.exp(-0.2 * (t - 0.063))   # phone 63 ms late
    lag, rm, pegged = V.best_lag(t, p, t[50:-50], e[50:-50])
    assert abs(lag - 0.063) < 0.001 and rm < 0.05 and not pegged


def test_a_lag_on_the_edge_of_the_search_is_pegged_not_a_lag():
    t = np.arange(0, 12, 0.01)
    e = 30 * np.sin(2 * np.pi * 0.85 * t) * np.exp(-0.2 * t)
    p = 30 * np.sin(2 * np.pi * 0.85 * (t - 0.40)) * np.exp(-0.2 * (t - 0.40))    # 400 ms: outside the 300 ms search
    lag, _, pegged = V.best_lag(t, p, t[50:-50], e[50:-50])
    assert pegged and abs(abs(lag) - V.LAG_SEARCH_S) < 1e-9


def test_the_footings_ema_is_read_as_the_discrete_filter_it_is():
    """At 0.82 Hz on the 10 ms grid: about 64 ms (the continuous formula says 69) and a 6% loss;
    checked against the filter itself run on a sinusoid."""
    gain, lag = V.ema_response(0.82)
    assert 0.062 < lag < 0.066 and 0.93 < gain < 0.95
    t = np.arange(0, 40, V.GRID_S)
    y = V.ema_like_app(np.sin(2 * np.pi * 0.82 * t))[2000:]
    assert abs(np.max(y) - gain) < 0.002
    lag_fit, _, _ = V.best_lag(t[2000:], y / gain, t[2100:-100], np.sin(2 * np.pi * 0.82 * t[2100:-100]))
    assert abs(lag_fit - lag) < 0.002


def test_agreement_reads_gain_and_bias():
    e = np.linspace(0, 80, 500)
    a = V.agreement(1.05 * e + 2.0, e)
    assert abs(a["gain"] - 1.05) < 1e-9
    assert abs(a["bias"] - (0.05 * 40 + 2.0)) < 1e-9
    assert a["loa_lo"] < a["bias"] < a["loa_hi"] and a["r"] > 0.999999


def test_ringdown_recovers_frequency_and_damping():
    f, zeta, rest = 0.85, 0.03, 38.0
    wn = 2 * np.pi * f / math.sqrt(1 - zeta ** 2)
    tk = np.arange(18) / f + 0.4
    sk = rest + 37.0 * np.exp(-zeta * wn * tk)
    rd = V.ringdown(tk, sk, rest, floor=1.0)
    assert abs(rd["f"] / f - 1) < 1e-6
    assert abs(rd["zeta"] / zeta - 1) < 1e-3
    assert abs(rd["tau"] * zeta * wn - 1) < 1e-3
    assert rd["n_swings"] == 18


def test_whole_period_mean_is_not_fooled_by_a_swing_in_progress():
    t = np.arange(0, 10, 0.01)
    x = 5.0 + 0.6 * np.sin(2 * np.pi * 0.8 * t + 1.0)
    assert abs(V.whole_period_mean(t, x, 9.99, 1 / 0.8) - 5.0) < 0.01
    assert abs(np.median(x[-100:]) - 5.0) > 0.1          # what a 1 s tail median would have said


# ───────────────────────── encoder adapter ─────────────────────────
def test_labview_reader_reads_the_bench_layout(tmp_path):
    deg = np.linspace(0, 40, 2000)
    p = S.write_encoder_bin(str(tmp_path / "pf1126_001.bin"), deg, n_channels=7)
    tr = V.read_encoder(p, "labview_bin", sample_rate_hz=1000.0, n_channels=7)
    assert isinstance(tr, V.EncoderTrace) and tr.fs_hz == 1000.0
    np.testing.assert_allclose(tr.angle_deg, deg)
    np.testing.assert_allclose(tr.t_s, np.arange(2000) / 1000.0)


def test_labview_reader_takes_counts_a_channel_count_a_sign_and_a_zero(tmp_path):
    counts = np.round(np.linspace(0, 40, 1500) * 8000 / 360.0)
    p = S.write_encoder_bin(str(tmp_path / "e.bin"), counts, n_channels=2)
    tr = V.read_encoder(p, "labview_bin", sample_rate_hz=500.0, n_channels=2, position_units="counts",
                        counts_per_rev=8000, sign=-1, zero_deg=1.0)
    np.testing.assert_allclose(tr.angle_deg, -counts * 360.0 / 8000 - 1.0)
    assert tr.fs_hz == 500.0 and abs(tr.t_s[1] - 0.002) < 1e-12
    with pytest.raises(V.ValidationError, match="counts_per_rev"):
        V.read_encoder(p, "labview_bin", sample_rate_hz=500.0, n_channels=2, position_units="counts")


def test_the_bin_reader_infers_nothing_and_takes_no_misspelt_option(tmp_path):
    """The file carries no sample rate and no channel count: both must be stated."""
    p = S.write_encoder_bin(str(tmp_path / "e.bin"), np.zeros(700))
    with pytest.raises(V.ValidationError, match="sample_rate_hz and n_channels"):
        V.read_encoder(p, "labview_bin", n_channels=7)
    with pytest.raises(V.ValidationError, match="sample_rate_hz and n_channels"):
        V.read_encoder(p, "labview_bin", sample_rate_hz=1000.0)
    with pytest.raises(V.ValidationError, match="not what the"):
        V.read_encoder(p, "labview_bin", sample_rate_hz=1000.0, n_channels=7, sample_rate=1000.0)


def test_unknown_formats_are_refused_not_guessed(tmp_path):
    p = S.write_encoder_bin(str(tmp_path / "e.bin"), np.zeros(500))
    with pytest.raises(V.ValidationError, match="unknown encoder format"):
        V.read_encoder(p, "csv")
    with pytest.raises(NotImplementedError, match="not known yet"):
        V.read_encoder(p, "daq_tbd")


def test_a_new_reader_can_be_registered(tmp_path, monkeypatch):
    monkeypatch.setitem(V.ENCODER_READERS, "two_col", lambda path, **o: V.EncoderTrace(
        t_s=np.arange(300) / 100.0, angle_deg=np.zeros(300), fs_hz=100.0, source=str(path)))
    assert V.read_encoder("nowhere", "two_col").fs_hz == 100.0


# ───────────────────────── synthetic trials ─────────────────────────
ENC = dict(sample_rate_hz=1000.0, n_channels=7)


def _trial(tmp, name, radius=0.30, analyse_radius="same", **kw):
    enc = kw.pop("encoder", None) or S.EncoderErrors()
    tr = S.synthesize(name=name, radius_m=radius, encoder=enc, **kw)
    phone = S.write(tr, str(tmp), str(tmp / f"{name}.bin"))
    r = radius if analyse_radius == "same" else analyse_radius
    return tr, phone, str(tmp / f"{name}.bin"), V.analyse_trial(phone, str(tmp / f"{name}.bin"), radius_m=r,
                                                                encoder_opts=ENC)


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    """40 deg release, nothing planted but the phone model's own bias, noise and jitter."""
    return _trial(tmp_path_factory.mktemp("base"), "base", release_deg=40.0, seed=3)


PLANTED = dict(clock_offset_s=0.437, gyro_scale=1.03, offset_deg=1.5, noise_deg=0.05)


@pytest.fixture(scope="module")
def planted(tmp_path_factory):
    """The same swing with a clock offset, a 3% gyro gain, an encoder zero error and noise."""
    enc = S.EncoderErrors(start_s=PLANTED["clock_offset_s"], offset_deg=PLANTED["offset_deg"],
                          noise_deg=PLANTED["noise_deg"])
    return _trial(tmp_path_factory.mktemp("planted"), "planted", release_deg=40.0, seed=3,
                  gyro_scale=PLANTED["gyro_scale"], encoder=enc)


def test_clock_offset_is_recovered_by_the_release_and_by_cross_correlation(base, planted):
    """Within 5 ms of the planted offset by each method, and of each other."""
    for (_, _, _, row), want in ((base, 0.0), (planted, PLANTED["clock_offset_s"])):
        assert abs(row["clock_offset_release_s"] - want) < 0.005
        assert abs(row["clock_offset_xcorr_s"] - want) < 0.005
        assert abs(row["clock_offset_diff_ms"]) < 5.0
        assert row["xcorr_quality"] > 0.99 and row["pass_sync"] is True
        # no clock-rate error was planted; one swing resolves it only to its standard error
        assert abs(row["clock_rate_ppm"]) < 3 * row["clock_rate_ppm_se"] + 20.0
        assert 10.0 < row["clock_rate_ppm_se"] < 120.0


def test_gyro_gain_is_recovered(base, planted):
    """Signal B reads the planted gyro scale within 0.01; the app's first excursion (pure
    gyro, the accelerometer is gated off) moves by the same 3% within 0.7%."""
    assert abs(base[3]["gain_gyro"] - 1.00) < 0.01
    assert abs(planted[3]["gain_gyro"] - PLANTED["gyro_scale"]) < 0.01
    ratio = lambda r: r["first_excursion_phone_deg"] / r["first_excursion_encoder_deg"]  # noqa: E731
    assert abs(ratio(planted[3]) / ratio(base[3]) - PLANTED["gyro_scale"]) < 0.007
    # The app's whole-swing gain moves the same way but by less: once the arm is slow the
    # fusion corrects towards the accelerometer, which knows nothing of the gyro's scale.
    assert 1.010 < planted[3]["gain_matched"] / base[3]["gain_matched"] < 1.035


def test_encoder_scale_error_is_seen_as_gain(tmp_path):
    """An encoder reading 2% low (a counts-per-revolution mistake) is a 1/0.98 gain."""
    row = _trial(tmp_path, "scale", release_deg=40.0, seed=5, encoder=S.EncoderErrors(scale=0.98))[3]
    assert abs(row["gain_gyro"] - 1 / 0.98) < 0.01


def test_encoder_offset_and_noise_are_recovered(base, planted):
    """The zero error within 0.1 deg (it does not reach the comparison, which works on
    differences); the noise within 25% of what was planted plus quantisation."""
    assert abs(base[3]["encoder_rest_deg"]) < 0.1
    assert abs(planted[3]["encoder_rest_deg"] - PLANTED["offset_deg"]) < 0.1
    q = 360.0 / 8000 / math.sqrt(12)
    assert base[3]["encoder_hold_noise_deg"] < 0.02
    assert abs(planted[3]["encoder_hold_noise_deg"] / math.hypot(PLANTED["noise_deg"], q) - 1) < 0.25
    assert abs(planted[3]["rmse_lagrm"] - base[3]["rmse_lagrm"]) < 0.3
    assert abs(planted[3]["release_from_rest_deg"] - 40.0) < 0.15


def test_frequency_and_damping_match_the_planted_pendulum(base):
    """Encoder side against the model (zeta 0.03, L_eq 0.37 m): zeta within 5%, L_eq
    within 3% (the swing is not small-angle); phone against encoder: f within 0.6%."""
    tr, _, _, row = base
    assert abs(row["zeta_encoder"] / tr.truth["zeta"] - 1) < 0.05
    assert abs(row["l_eq_small_angle_m"] / tr.truth["l_eq_m"] - 1) < 0.03
    assert abs(row["f_error_pct"]) < 0.6
    assert abs(row["n_swings_error"]) <= 1
    assert row["n_peaks"] >= 10


def test_a_faster_pendulum_is_measured_too(tmp_path):
    """A shorter, faster pendulum (about 1.25 Hz, L_eq 0.163 m): its frequency, damping and
    length come back, and the app's lag is still only its own smoothing."""
    tr, _, _, row = _trial(tmp_path, "short", release_deg=40.0, l_eq_m=0.163, zeta=0.03, seed=3)
    assert abs(row["zeta_encoder"] / tr.truth["zeta"] - 1) < 0.05
    assert abs(row["l_eq_small_angle_m"] / tr.truth["l_eq_m"] - 1) < 0.03
    assert abs(row["f_error_pct"]) < 0.6 and abs(row["n_swings_error"]) <= 1
    assert abs(row["lag_ms"] - row["ema_expected_lag_ms"]) < 15.0 and abs(row["lag_matched_ms"]) < 10.0


def test_the_app_angle_lags_by_its_own_smoothing_and_nothing_else(base):
    """The reference footing's EMA: about 63 ms at 0.82 Hz. Against the encoder through
    the same EMA nothing is left (within 10 ms). Removing the lag is what makes the
    comparison a tracking comparison: RMSE under 2 deg, against about 3 at the clock."""
    row = base[3]
    assert row["footing"] == "ref-100hz-ema0.5-flexrec"
    assert 45.0 < row["lag_ms"] < 80.0
    assert abs(row["lag_ms"] - row["ema_expected_lag_ms"]) < 15.0
    assert abs(row["lag_matched_ms"]) < 10.0
    assert abs(row["lag_gyro_ms"]) < 5.0                   # the raw gyro is not late at all
    assert row["rmse_lagrm"] < 2.0 < row["rmse_clock"]
    assert abs(row["lag_minus_expected_ms"]) <= V.PROVISIONAL_LAG_VS_FOOTING_MS and row["pass_lag"] is True
    assert row["rmse_matched"] < row["rmse_clock"]
    # The same EMA lowers the gain on a swing: this is the footing, on a near-perfect sensor.
    assert 0.92 < row["gain_lagrm"] < 0.96 and row["gain_clock"] < row["gain_lagrm"]
    assert 0.97 < row["gain_matched"] < 1.01
    assert row["app_zero_exact"] and 0.0 < row["zero_after_release_ms"] < 150.0
    assert 0.3 < row["zero_pose_fall_deg"] < 3.0


def test_angle_does_not_depend_on_radius_but_the_accelerometer_does(tmp_path):
    """Same swing, phone at 0.10 m and at 0.40 m. The gyro angle is the same (gain within
    0.005) and so is the app's first excursion (within 0.3 deg). The accelerometer terms
    scale with the radius, and the across-arm reading changes sign past L_eq = 0.37 m."""
    near = _trial(tmp_path, "r10", radius=0.10, release_deg=40.0, seed=7)[3]
    far = _trial(tmp_path, "r40", radius=0.40, release_deg=40.0, seed=7)[3]
    assert abs(near["gain_gyro"] - far["gain_gyro"]) < 0.005
    assert abs(near["first_excursion_phone_deg"] - far["first_excursion_phone_deg"]) < 0.3
    assert abs(far["centripetal_peak_m_s2"] / near["centripetal_peak_m_s2"] - 4.0) < 0.1
    assert abs(far["accel_dev_from_g_max_m_s2"] / near["accel_dev_from_g_max_m_s2"] - 4.0) < 0.4
    assert near["tangential_accel_fraction"] > 0.7 and far["tangential_accel_fraction"] < 0.0
    assert near["phone_radius_m"] == 0.10 and near["phone_radius_measured"] is True


def test_an_unmeasured_radius_is_recorded_as_a_placeholder(base):
    _, phone, enc, _ = base
    row = V.analyse_trial(phone, enc, radius_m=None, encoder_opts=ENC)
    assert row["phone_radius_m"] == V.PHONE_RADIUS_PLACEHOLDER_M
    assert row["phone_radius_measured"] is False and "radius_placeholder" in row["flags"]


def test_cross_correlation_alignment_gives_the_same_answer(base):
    _, phone, enc, row = base
    alt = V.analyse_trial(phone, enc, radius_m=0.30, align="xcorr", encoder_opts=ENC)
    assert alt["align"] == "xcorr" and abs(alt["rmse_lagrm"] - row["rmse_lagrm"]) < 0.05
    assert abs(alt["lag_ms"] - row["lag_ms"]) < 3.0


def test_an_end_tap_stays_outside_the_comparison(base, tmp_path):
    """Raw mode ends with a knuckle tap on the still arm. The window closes 3 s after the
    arm settles, so the tap changes nothing: same release (1 ms), same RMSE (0.02 deg)."""
    row = _trial(tmp_path, "tap", release_deg=40.0, seed=3, end_tap=True)[3]
    ref = base[3]
    assert abs(row["release_encoder_s"] - ref["release_encoder_s"]) < 0.001
    assert abs(row["clock_offset_release_s"] - ref["clock_offset_release_s"]) < 0.001
    assert abs(row["rmse_lagrm"] - ref["rmse_lagrm"]) < 0.02 and abs(row["window_s"] - ref["window_s"]) < 0.05
    assert row["settled"] and row["encoder_duration_s"] - (row["release_encoder_s"] + row["settle_after_release_s"]) > 6.0


def test_the_repos_own_synthesiser_runs_through_too(tmp_path):
    """neuromech.phone_trial's damped pendulum (shank held level, lever 0.25 m) with the
    planted angle as the encoder: clock offset within 5 ms, gyro gain within 0.01."""
    from neuromech import phone_trial as PT

    t, th = PT.pendulum()
    tr = PT.synthesize(t, th, name="pt", lift=False, hold_s=3.0, seed=2)
    phone = PT.write(tr, str(tmp_path))
    sw = np.interp(np.arange(0, t[-1], 1e-3), t, th)
    full = np.concatenate([np.zeros(3000), sw, np.full(7000, sw[-1])])
    start = 0.25                                           # the encoder log starts 250 ms late
    S.write_encoder_bin(str(tmp_path / "pt.bin"), full[int(start * 1000):])
    row = V.analyse_trial(phone, str(tmp_path / "pt.bin"), radius_m=0.25, encoder_opts=ENC)
    assert abs(row["clock_offset_release_s"] - start) < 0.005
    assert abs(row["clock_offset_xcorr_s"] - start) < 0.005
    assert abs(row["gain_gyro"] - 1.0) < 0.01
    assert row["rmse_lagrm"] < 2.0


# ───────────────────────── the footing, and refusals ─────────────────────────
def test_the_replay_is_called_with_the_reference_config_on_the_analysis_grid(base, monkeypatch):
    import imu_calibration_tuner as tuner
    from imu_calibration_config import DEFAULT_CONFIG, REFERENCE_REPLAY_CONFIG

    seen = {}
    real = tuner.replay_trial

    def spy(samples, params, tick_s=tuner.TICK_S, capture=None):
        seen.update(params=dict(params), tick_s=tick_s)
        return real(samples, params, tick_s=tick_s, capture=capture)

    monkeypatch.setattr(tuner, "replay_trial", spy)
    V.app_angle(V.load_phone_export(base[1]))
    assert seen["params"] == dict(REFERENCE_REPLAY_CONFIG) != dict(DEFAULT_CONFIG)
    assert seen["params"]["ema_alpha"] == 0.5 and seen["params"]["flex_axis_fit"] == "recording"
    assert seen["tick_s"] == tuner.ANALYSIS_TICK_S == V.GRID_S


def test_a_moved_reference_config_is_refused(base, monkeypatch):
    monkeypatch.setattr(V, "REFERENCE_REPLAY_CONFIG", dict(V.REFERENCE_REPLAY_CONFIG, ema_alpha=0.3))
    with pytest.raises(V.ValidationError, match="REFERENCE_REPLAY_CONFIG"):
        V.app_angle(V.load_phone_export(base[1]))


def test_a_recording_with_no_release_has_no_app_angle(tmp_path):
    """A phone lying still: the replay takes no zero pose, and nothing is substituted."""
    p = tmp_path / "still.jsonl"
    with open(p, "w", encoding="utf-8") as fh:
        for i in range(600):
            t = 1.0 + i / 60.0
            for sensor, v in (("accel", [0.0, -9.81, 0.0]), ("gyro", [0.001, 0.0, 0.0])):
                fh.write(json.dumps({"t": t, "role": "distal", "sensor": sensor, "v": v,
                                     "phone_ts_ms": int(round(t * 1000))}) + "\n")
    with pytest.raises(V.ValidationError, match="no zero pose"):
        V.app_angle(V.load_phone_export(str(p)))


def _rewrite(src, dst, change):
    with open(src, encoding="utf-8") as fh, open(dst, "w", encoding="utf-8") as out:
        for line in fh:
            rec = json.loads(line)
            change(rec)
            out.write(json.dumps(rec) + "\n")
    return str(dst)


def test_wrong_units_in_the_export_are_refused(base, tmp_path):
    src = base[1]

    def deg_s(r):
        if r["sensor"] == "gyro":
            r["v"] = [math.degrees(x) for x in r["v"]]

    def in_g(r):
        if r["sensor"] == "accel":
            r["v"] = [x / 9.81 for x in r["v"]]

    with pytest.raises(V.ValidationError, match="deg/s"):
        V.load_phone_export(_rewrite(src, tmp_path / "a.jsonl", deg_s))
    with pytest.raises(V.ValidationError, match="seconds"):
        V.load_phone_export(_rewrite(src, tmp_path / "b.jsonl", lambda r: r.update(t=r["t"] * 1000.0)))
    with pytest.raises(V.ValidationError, match="gravity"):
        V.load_phone_export(_rewrite(src, tmp_path / "c.jsonl", in_g))
    with pytest.raises(V.ValidationError, match="phone_ts_ms"):
        V.load_phone_export(_rewrite(src, tmp_path / "d.jsonl", lambda r: r.pop("phone_ts_ms")))


def test_limits_are_named_and_marked_provisional():
    names = [n for n in dir(V) if n.startswith("PROVISIONAL_")]
    assert len(names) >= 18
    listed = {k for k, _ in V.provisional_constants()}
    assert set(names) <= listed and listed == set(names) | set(V.GATING_THRESHOLD_NAMES)
    # which comparison a criterion is judged on is a named, provisional choice too
    assert V.PROVISIONAL_A3_GAIN_VARIANT == "matched" and V.PROVISIONAL_A1_A2_VARIANT == "lagrm"
    assert "PROPOSED" in V.LIMITS_STATUS and "pending supervisor confirmation" in V.LIMITS_STATUS
    assert V.PROVISIONAL_A1_RMSE_EACH_DEG == 5.0 and V.PROVISIONAL_A3_GAIN == (0.97, 1.03)


def test_judge_trial_applies_the_larger_of_three_degrees_and_five_percent():
    r = dict(rmse_lagrm=1.0, gain_matched=1.0, r_lagrm=0.999, first_excursion_encoder_deg=112.0, first_excursion_error_deg=-5.0,
             f_error_pct=0.5, tau_error_pct=3.0, n_swings_error=0.0, clock_offset_diff_ms=1.0)
    assert V.judge_trial(r)["pass_A4_excursion"] is True       # 5% of 112 is 5.6 deg
    r["first_excursion_encoder_deg"] = 40.0
    assert V.judge_trial(r)["pass_A4_excursion"] is False      # 3 deg applies
    r["tau_error_pct"] = float("nan")
    assert V.judge_trial(r)["pass_A1_A5"] is False               # one unassessable criterion does not hide the A4 fail
    r["first_excursion_encoder_deg"] = 112.0
    assert V.judge_trial(r)["pass_A1_A5"] is None                # not assessable is not a pass


# ───────────────────────── what a verdict rests on ─────────────────────────
def _altered_app(monkeypatch, change):
    """Run the real replay, then alter what it returned (a faulty app, planted exactly)."""
    real = V.app_angle

    def fake(samples):
        a = real(samples)
        change(a)
        return a

    monkeypatch.setattr(V, "app_angle", fake)


def _again(fx, **kw):
    return V.analyse_trial(fx[1], fx[2], radius_m=0.30, encoder_opts=ENC, **kw)


def test_an_app_reading_five_percent_high_fails_A3_and_an_unscaled_one_passes(base, monkeypatch):
    """A3 is judged on the gain against the EMA-matched encoder (a provisional choice,
    printed with the verdict). The app's output x1.00 passes; x1.05 fails. Against the
    unsmoothed encoder it is the other way round, which is why all three gains are reported."""
    good = base[3]
    assert good["pass_A3_gain"] is True and abs(good["gain_matched"] - 1.0) < 0.015
    assert "EMA-matched" in good["judged_on"]
    _altered_app(monkeypatch, lambda a: a.update(swing_deg=1.05 * a["swing_deg"]))
    high = _again(base)
    assert abs(high["gain_matched"] / good["gain_matched"] - 1.05) < 0.002
    assert high["pass_A3_gain"] is False and high["pass_A1_A5"] is False
    lo, hi = V.PROVISIONAL_A3_GAIN
    assert good["gain_lagrm"] < lo < high["gain_lagrm"] < hi
    assert abs(high["gain_gyro"] - good["gain_gyro"]) < 1e-9          # the sensor itself did not change


def test_a_constant_error_on_the_app_reaches_the_bias_of_every_comparison(base, monkeypatch):
    good = base[3]
    _altered_app(monkeypatch, lambda a: a.update(swing_deg=a["swing_deg"] + 3.0))
    off = _again(base)
    for tag in ("abs", "clock", "matched"):
        assert abs(off[f"bias_{tag}"] - good[f"bias_{tag}"] - 3.0) < 0.01
    assert abs(off["bias_rest_abs"] - good["bias_rest_abs"] - 3.0) < 0.01


def test_gain_rmse_and_bias_are_over_the_swing_with_hold_and_rest_apart(base):
    """The swing window is release to settled. Moving the zero instant by +/-20 ms moves
    the gain by under 0.015 (and would not change the A3 verdict)."""
    row = base[3]
    assert abs(row["swing_window_s"] - row["settle_after_release_s"]) < 1e-9
    assert abs(row["n_grid_swing"] - row["swing_window_s"] / V.GRID_S) <= 1
    assert row["window_s"] > row["swing_window_s"] + V.PRE_RELEASE_S
    for tag in ("abs", "clock", "lagrm", "matched"):
        for k in ("rmse", "bias", "gain", "r", "loa_lo", "loa_hi", "rmse_hold", "rmse_rest", "bias_hold", "bias_rest"):
            assert np.isfinite(row[f"{k}_{tag}"])
    assert row["gain_matched_zero_pm20ms_span"] < 0.015
    lo, hi = V.PROVISIONAL_A3_GAIN
    assert lo < row["gain_matched"] - row["gain_matched_zero_pm20ms_span"]
    assert row["gain_matched"] + row["gain_matched_zero_pm20ms_span"] < hi
    # the app's zero pose is late; only the absolute comparison carries it
    assert row["bias_abs"] < row["bias_clock"] - 0.5 and row["rmse_abs"] > row["rmse_lagrm"] + 1.0
    assert abs((row["bias_clock"] - row["bias_abs"]) - row["zero_pose_fall_deg"]) < 0.3
    assert row["pass_zero_fall"] is (row["zero_pose_fall_deg"] <= V.PROVISIONAL_ZERO_POSE_FALL_MAX_DEG)


_PASSING = dict(rmse_lagrm=1.0, gain_matched=1.0, r_lagrm=0.999, first_excursion_encoder_deg=60.0,
                first_excursion_error_deg=-1.0, f_error_pct=0.5, tau_error_pct=3.0, n_swings_error=0.0,
                clock_offset_diff_ms=1.0, lag_minus_expected_ms=2.0, zero_pose_fall_deg=0.5)


def test_every_quality_flag_stops_a_swing_being_passed():
    assert V.judge_trial(dict(_PASSING, flags="radius_placeholder"))["pass_A1_A5"] is True
    for flag in V.GATING_FLAGS:
        j = V.judge_trial(dict(_PASSING, flags=f"radius_placeholder;{flag}"))
        assert j["not_assessed_because"] == flag
        assert all(v is None for k, v in j.items() if k.startswith("pass_")), flag
        assert not V.is_assessed(dict(j))
        # one place decides what a gated swing is, and everything else reads it
        unresolved = flag in V.PHONE_MAY_BE_AT_FAULT_FLAGS
        assert V.swing_state(j) == ("unresolved" if unresolved else "not assessed"), flag
        assert V.is_unresolved(j) is unresolved
        assert j["swing_verdict"] == V.swing_cell(j)
        assert j["swing_verdict"].startswith("NOT ASSESSED") and ("UNRESOLVED" in j["swing_verdict"]) is unresolved
    for flag in ("hold_not_still", "phone_gap", "pairing_suspect", "not_settled", "zero_instant_approximate",
                 "zero_not_at_release", "lag_pegged", "clock_alignments_disagree"):
        assert flag in V.GATING_FLAGS
    for flag in ("zero_not_at_release", "lag_pegged", "clock_alignments_disagree", "pairing_suspect"):
        assert flag in V.PHONE_MAY_BE_AT_FAULT_FLAGS
    assert set(V.PHONE_MAY_BE_AT_FAULT_FLAGS) <= set(V.GATING_FLAGS)
    assert V.swing_state(dict(error="x")) == "not analysed" and V.swing_cell(dict(error="x")) == "not analysed"
    assert V.swing_state(V.judge_trial(dict(_PASSING, flags=""))) == "assessed"


def test_an_inexact_zero_instant_is_looked_for_near_the_release_only_and_is_not_assessed(base, monkeypatch):
    """No tick holds the zero quaternion, and the nearest one anywhere is 5 s before the
    release (in the lift): the instant used stays within half a second of the release, the
    swing is flagged and nothing is passed."""
    def lose_zero(a):
        k = int(np.argmin(np.abs(a["tick_t"] - (base[3]["release_phone_s"] - 5.0))))
        a["tick_dist"] = a["tick_dist"].copy()
        a["tick_dist"][k] = 0.0
        a["t_zero"] = None

    _altered_app(monkeypatch, lose_zero)
    row = _again(base)
    assert row["app_zero_exact"] is False and "zero_instant_approximate" in row["flags"]
    assert abs(row["zero_after_release_ms"]) <= 500.0
    assert row["pass_A1_A5"] is None and row["pass_A1_rmse"] is None
    assert np.isfinite(row["rmse_lagrm"])                              # reported all the same


def test_a_zero_pose_away_from_the_release_gates_the_swing_and_blames_nobody(base, monkeypatch):
    """The app zeroes 4 s before the release, in a hold where nothing moved. Whether that is
    the app, the phone in its clamp, a knock or the pairing is NOT decided here (attribution
    is deferred until bench data): one flag, not assessed, UNRESOLVED, no cause."""
    _altered_app(monkeypatch, lambda a: a.update(t_zero=a["t_zero"] - 4.0))
    row = _again(base)
    assert row["flags"].split(";") == ["zero_not_at_release"]
    assert row["zero_after_release_ms"] < -3500.0
    assert row["not_assessed_because"] == "zero_not_at_release"
    assert not V.is_assessed(row) and V.is_unresolved(row)
    assert all(v is None for k, v in row.items() if k.startswith("pass_"))
    assert row["swing_verdict"] == "NOT ASSESSED - UNRESOLVED (cause not determined)"
    assert not [k for k in row if "app_fault" in k or k.startswith(("encoder_peak_rate_at_zero", "phone_gyro_peak"))]
    assert np.isfinite(row["rmse_lagrm"]) and np.isfinite(row["zero_pose_fall_deg"])   # reported all the same
    # The window is NOT symmetric. On a delivered release the app zeroes after it (here about
    # 50 ms); a zero before the release was taken on something else. Each bound is a constant.
    late = base[3]["zero_after_release_ms"] / 1e3
    assert 0.020 < late < 0.120
    # (sixth review: 40 ms of tolerance before the release still judged a zero taken on a
    # blip 20 to 30 ms early. There is none now: 5 ms before is gated, at or after is judged.)
    for at, flagged in ((-0.450, True), (-0.100, True), (-0.050, True), (-0.030, True), (-0.005, True),
                        (0.002, False), (0.005, False), (0.400, False), (0.490, False), (0.510, True)):
        monkeypatch.undo()
        _altered_app(monkeypatch, lambda a, d=at - late: a.update(t_zero=a["t_zero"] + d))
        row = _again(base)
        assert abs(row["zero_after_release_ms"] - 1e3 * at) < 1.0
        assert ("zero_not_at_release" in row["flags"]) is flagged, at
    assert V.ZERO_BEFORE_RELEASE_MAX_S == 0.0 and V.ZERO_AFTER_RELEASE_MAX_S == 0.5
    assert not hasattr(V, "ZERO_WINDOW_S")


@pytest.mark.parametrize("release, before, n", [(40.0, 0.3, 1), (40.0, 0.4, 1), (60.0, 0.2, 2), (20.0, 0.1, 1),
                                                (40.0, 0.02, 1), (40.0, 0.03, 1), (60.0, 0.03, 1)])
def test_a_zero_taken_on_a_phone_only_blip_just_before_the_release_is_not_judged(tmp_path, release, before, n):
    """B1. The phone alone moves at 1.5 rad/s for one or two samples 0.1 to 0.4 s before the
    release (in its clamp). The app zeroes on it. Both clock alignments agree, so nothing
    else gates; with a window of +/-0.5 s the swing was JUDGED on a zero pose taken before
    the arm had fallen at all: Z* read a perfect 0.00 deg (a FAIL turned into a PASS), and a
    two-sample blip gave a plain A1-A5 FAIL caused by the clamp."""
    tr = S.synthesize(release, name="pre", seed=3, encoder=S.EncoderErrors(noise_deg=0.02, start_s=0.4),
                      gyro_blip_rad_s=1.5, gyro_blip_before_s=before, gyro_blip_n=n)
    phone = S.write(tr, str(tmp_path), str(tmp_path / "pre.bin"))
    for align in ("release", "xcorr"):
        row = V.analyse_trial(phone, str(tmp_path / "pre.bin"), radius_m=0.30, encoder_opts=ENC, align=align,
                              nominal_release_deg=release)
        assert abs(row["app_zero_phone_s"] - tr.truth["gyro_blip_t_phone_s"]) < 0.06      # the app did zero on it
        assert row["zero_after_release_ms"] < 0.0                         # before the phone's own release estimate
        assert row["zero_pose_fall_deg"] < 0.05                           # what Z* would have passed
        assert "zero_not_at_release" in row["not_assessed_because"], align
        assert V.is_unresolved(row) and row["pass_zero_fall"] is None and row["pass_A1_A5"] is None
        assert row["swing_verdict"] == "NOT ASSESSED - UNRESOLVED (cause not determined)"
        z = {v["criterion"]: v for v in V.verdicts([row])}["Z*"]           # and the session line is not a PASS
        assert "PASS" not in z["verdict"] and "UNRESOLVED" in z["verdict"]


def test_a_zero_pose_taken_on_a_brisk_lift_reads_the_same_as_any_other_zero_away_from_the_release(tmp_path, monkeypatch):
    """The arm is lifted at 2.5 rad/s (the run sheet says slowly) and the app zeroes on the
    lift. Same flag, same verdict as a zero in a still hold: no cause is attributed."""
    monkeypatch.setattr(S, "LIFT_PEAK_RAD_S", 2.5)
    tr = S.synthesize(40.0, name="brisk", seed=3)
    phone = S.write(tr, str(tmp_path), str(tmp_path / "brisk.bin"))
    _altered_app(monkeypatch, lambda a: a.update(t_zero=1.62))            # in the lift (1.5 to 2.0 s)
    row = V.analyse_trial(phone, str(tmp_path / "brisk.bin"), radius_m=0.30, encoder_opts=ENC)
    assert abs(row["release_phone_s"] - tr.truth["release_t_phone_s"]) < 0.05
    assert "zero_not_at_release" in row["flags"] and "zero_on_other_motion" not in row["flags"]
    assert row["pass_A1_A5"] is None and V.is_unresolved(row)
    assert V.swing_cell(row) == "NOT ASSESSED - UNRESOLVED (cause not determined)"


def test_a_lag_pegged_at_the_search_bound_is_not_a_lag_and_is_unresolved(session, base, monkeypatch):
    """An angle further from the gyro than the lag search: no lag is reported. It is not
    called an app fault (the pair or the clocks may be wrong instead): the swing is not
    assessed and UNRESOLVED, and the session's L* line says how many such swings there are."""
    _altered_app(monkeypatch, lambda a: a.update(t=a["t"] + 0.40))
    row = _again(base)
    assert "lag_pegged" in row["flags"] and np.isnan(row["lag_ms"])
    assert abs(row["lag_pegged_at_ms"] - 1e3 * V.LAG_SEARCH_S) < 1e-6
    assert "lag_pegged" in row["not_assessed_because"] and row["pass_lag"] is None and row["pass_A1_A5"] is None
    assert V.is_unresolved(row) and "UNRESOLVED" in row["swing_verdict"]
    rows = [dict(r) for r in session[2]]
    rows[2]["flags"] = "lag_pegged"
    rows[2].update(V.judge_trial(rows[2]))
    vs = {v["criterion"]: v for v in V.verdicts(rows)}
    assert vs["L*"]["verdict"].startswith("UNRESOLVED") and "5/6 swings assessed" in vs["L*"]["value"]
    assert "1 swing(s) where no lag within" in vs["L*"]["value"] and "not a lag" in vs["L*"]["value"]
    assert "cause is not determined" in vs["L*"]["verdict"]
    # a line that fails on the swings that WERE assessed still fails; the others are unresolved, never PASS
    before = {v["criterion"]: v["verdict"] for v in V.verdicts(session[2])}
    for c, v in vs.items():
        if before[c] == "PASS":
            assert v["verdict"].startswith("UNRESOLVED"), c
        elif before[c] == "FAIL" and c != "A7":
            assert v["verdict"] == "FAIL", c
    assert V.overall_verdict(V.verdicts(rows)).startswith("FAIL")
    assert "not a lag" not in {v["criterion"]: v for v in V.verdicts(session[2])}["L*"]["value"]


def test_a_lag_off_the_footings_is_failed(base, monkeypatch):
    """120 ms late on top of the EMA: inside the search, so it is a lag, and it is judged."""
    _altered_app(monkeypatch, lambda a: a.update(t=a["t"] + 0.12))
    row = _again(base)
    assert abs(row["lag_minus_expected_ms"] - 120.0 - base[3]["lag_minus_expected_ms"]) < 5.0
    assert row["pass_lag"] is False and "lag_pegged" not in row["flags"]


def test_the_swing_count_is_made_on_each_source(base, monkeypatch):
    """An app reading half the angle loses its small swings under the floor: it counts fewer
    than the encoder, and A5 fails on the count (the count is not the app scorer's N)."""
    assert abs(base[3]["n_swings_error"]) <= 1
    _altered_app(monkeypatch, lambda a: a.update(swing_deg=0.5 * a["swing_deg"]))
    row = _again(base)
    assert row["n_swings_phone"] <= row["n_swings_encoder"] - 2 and row["pass_A5_n"] is False


def test_a_swing_paired_with_another_swings_encoder_log_is_flagged(base, tmp_path):
    """The 40 deg phone export against a 20 deg encoder log. The cross-correlation is above
    0.9 (it does not discriminate); the release angle and the peak speed do."""
    other = _trial(tmp_path, "twenty", release_deg=20.0, seed=9)
    row = V.analyse_trial(base[1], other[2], radius_m=0.30, encoder_opts=ENC, nominal_release_deg=40.0)
    assert row["xcorr_quality"] > 0.9
    assert "release_angle_mismatch" in row["flags"] and "pairing_suspect" in row["flags"]
    assert row["pass_A1_A5"] is None
    # the phone's own accelerometer says it was held 40 deg from where it came to rest
    assert abs(row["phone_tilt_release_deg"] - 40.0) < 1.5 and row["phone_tilt_minus_encoder_deg"] > 15.0
    assert "UNRESOLVED" in V.swing_cell(row)
    assert "release_angle_mismatch" in _again(base, nominal_release_deg=20.0)["flags"]
    assert _again(base, nominal_release_deg=40.0)["flags"] == ""


# ───────────────────────── a session ─────────────────────────
@pytest.fixture(scope="module")
def session(tmp_path_factory):
    folder = str(tmp_path_factory.mktemp("sess") / "2026-11-26_S1_iphone")
    truths = S.write_session(folder, conditions=("W0", "W2", "W4"), angles=(20, 40))
    rows, sess = V.analyse_session(folder)
    return folder, truths, rows, sess


def test_session_pairs_by_the_rig_log_and_recovers_every_clock_offset(session):
    folder, truths, rows, sess = session
    assert [r["trial_id"] for r in rows] == list(truths)
    assert not any("error" in r for r in rows)
    for r in rows:
        assert abs(r["clock_offset_release_s"] - truths[r["trial_id"]]["clock_offset_s"]) < 0.005
        assert abs(r["release_from_rest_deg"] - r["release_nominal_deg"]) < 0.2
        assert abs(r["release_angle_minus_nominal_deg"]) < 0.2 and r["flags"] == ""
        assert r["platform"] == "iphone" and r["phone_radius_measured"] is True
    assert {r["added_mass_kg"] for r in rows} == {0.0, 3.0, 6.0}


def test_session_report_matches_the_run_sheet_and_says_what_every_number_is(session, tmp_path):
    folder, truths, rows, sess = session
    md = V.write_report(rows, [sess], str(tmp_path / "report"))
    assert V.LIMITS_STATUS in md and "SYNTHETIC DATA" in md
    assert "| Seq | Trial ID | Condition | Release (deg) | Mode | Encoder file | App result | Stopped by |" in md
    for tid in truths:
        assert f"`{tid}`" in md
    for crit in ("| A1 |", "| A2 |", "| A3 |", "| A4 |", "| A5 |", "| A7 |", "| A9* |", "| L* |", "| Z* |"):
        assert crit in md
    assert "NOT EVALUATED" in md and "REFERENCE_REPLAY_CONFIG" in md
    assert "| W0 |" in md and "20 deg" in md and "40 deg" in md
    # every figure names its comparison; the three gains sit side by side
    for label in ("RMSE absolute", "RMSE clock-aligned", "RMSE lag-removed", "RMSE EMA-matched", "Gain raw gyro",
                  "Gain app vs unsmoothed encoder (lag-removed)", "Gain app vs EMA-matched encoder",
                  "| # | Criterion | Judged on |"):
        assert label in md
    assert "6/6 swings assessed" in md
    assert "wrong polarity" in md and "not observable" in md
    assert "does not prove the pairing" in md and "Counts agree" not in md
    assert "## Provisional constants awaiting the supervisor" in md
    for name, _ in V.provisional_constants():
        assert f"`{name}`" in md
    with open(tmp_path / "report" / "trials.csv", encoding="utf-8", newline="") as fh:
        table = list(csv.DictReader(fh))
    assert len(table) == len(rows) and table[0]["footing"] == V.REFERENCE_FOOTING
    assert table[0]["limits_status"] == V.LIMITS_STATUS and "EMA-matched" in table[0]["judged_on"]


def test_pooled_criteria_use_one_number_per_swing(session):
    rows = session[2]
    P = V.pooled(rows)
    assert P["n"] == P["n_total"] == 6 and "bias_pooled" in P and "mass_slope" in P
    assert P["loa_lo_bound"] < P["loa_lo"] < P["bias_pooled"] < P["loa_hi"] < P["loa_hi_bound"]
    # the clock rate is judged on the session's fit: tighter than any one swing's
    assert P["clock_ppm_n"] == 6 and P["clock_ppm_se"] < min(r["clock_rate_ppm_se"] for r in rows)
    assert abs(P["clock_ppm_mean"]) < 3 * P["clock_ppm_se"] + 20.0
    v = {x["criterion"]: x for x in V.verdicts(rows)}
    assert v["A1"]["verdict"] == "PASS" and v["A3"]["verdict"] == "PASS" and v["A9*"]["verdict"] == "PASS"
    assert v["L*"]["verdict"] == "PASS"
    assert "EMA-matched" in v["A3"]["judged_on"] and "lag removed" in v["A1"]["judged_on"]
    assert v["A6"]["verdict"].startswith("NOT EVALUATED") and v["A8"]["verdict"].startswith("NOT EVALUATED")
    assert V.verdicts(rows[:2])[1]["verdict"] == "NOT ASSESSABLE"      # A2 needs three swings


def _copy_session(src, dst):
    import shutil
    shutil.copytree(src, dst)
    return str(dst)


def _edit_log(folder, change):
    log = os.path.join(folder, "rig_log.csv")
    with open(log, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    cols = list(rows[0])
    cols, rows = change(cols, rows) or (cols, rows)
    with open(log, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def glob_one(folder, sub, pat):
    import glob
    (hit,) = glob.glob(os.path.join(folder, sub, pat))
    return hit


def test_a_count_mismatch_stops_the_session(session, tmp_path):
    folder = _copy_session(session[0], tmp_path / "s")
    _edit_log(folder, lambda cols, rows: (cols, rows[:-1]))
    with pytest.raises(V.ValidationError, match="COUNT MISMATCH: 5 rig-log rows without ERROR against 6"):
        V.analyse_session(folder)
    rows, sess = V.analyse_session(folder, allow_count_mismatch=True)
    assert "COUNT MISMATCH" in sess["pairing_note"]
    # the sixth phone trial has no rig-log row: it is in the table, not dropped
    assert len(rows) == 7 and "unpaired" in rows[5]["error"] and rows[5]["phone_file"].endswith(".jsonl")
    assert "unpaired" in rows[6]["error"] and rows[6]["encoder_file"].endswith("_006.bin")    # and so is its encoder file
    vs = {v["criterion"]: v for v in V.verdicts(rows)}
    assert not any(v["verdict"] == "PASS" for v in vs.values())
    assert not any(v["verdict"].startswith("FAIL") for v in vs.values())     # nor a FAIL: the pairing is unverified
    assert vs["A1"]["verdict"] == "INCOMPLETE (pairing unverified)"
    assert "5/7 swings assessed, 2 of them unpaired leftovers" in vs["A1"]["value"]
    md = V.summary_markdown(rows, [sess])
    assert "unpaired" in md and rows[5]["phone_file"] in md


def test_the_encoder_files_are_counted_and_a_reused_number_is_refused(session, tmp_path):
    import shutil
    extra = _copy_session(session[0], tmp_path / "extra")
    shutil.copy(glob_one(extra, "encoder", "*_001.bin"), os.path.join(extra, "encoder", "pf1126_009.bin"))
    with pytest.raises(V.ValidationError, match="6 rig-log rows name an encoder file against 7 encoder files"):
        V.analyse_session(extra)
    twice = _copy_session(session[0], tmp_path / "twice")
    shutil.copy(glob_one(twice, "encoder", "*_002.bin"), os.path.join(twice, "encoder", "retake_001.bin"))
    with pytest.raises(V.ValidationError, match="two files end in the number 1"):
        V.analyse_session(twice, allow_count_mismatch=True)

    def same_number(cols, rows):
        rows[1]["encoder_trial"] = rows[0]["encoder_trial"]

    _edit_log(extra, same_number)
    with pytest.raises(V.ValidationError, match="more than one row"):
        V.analyse_session(extra, allow_count_mismatch=True)


def test_a_pairing_shifted_by_one_with_equal_counts_is_flagged_and_passes_nothing(session, tmp_path):
    """Rows 1 and 2 (20 and 40 deg) name each other's encoder file. Every count agrees; the
    encoder's release angle does not match the log's, so both swings are not assessed and
    no criterion can print PASS."""
    folder = _copy_session(session[0], tmp_path / "s")

    def swap(cols, rows):
        rows[0]["encoder_trial"], rows[1]["encoder_trial"] = rows[1]["encoder_trial"], rows[0]["encoder_trial"]

    _edit_log(folder, swap)
    rows, sess = V.analyse_session(folder)
    assert "pairing_note" not in sess
    for r in rows[:2]:
        assert "release_angle_mismatch" in r["flags"] and r["pass_A1_A5"] is None
    assert all(r["flags"] == "" for r in rows[2:])
    vs = V.verdicts(rows)
    assert not any(v["verdict"] == "PASS" for v in vs)
    assert all("4/6 swings assessed" in v["value"] for v in vs if v["criterion"] in ("A1", "A3", "A4", "A5", "A9*"))
    assert "NOT ASSESSED" in V.summary_markdown(rows, [sess])


def test_a_swing_that_could_not_be_analysed_stops_every_criterion_passing(session, tmp_path):
    """An ERROR attempt in the log is dropped from the pairing; a swing whose encoder log
    cannot be read stays in the table as not analysed, and no criterion prints PASS."""
    folder = _copy_session(session[0], tmp_path / "s")

    def add_error(cols, rows):
        rows.append(dict(seq="7", trial_id="PF-S1-W4-A60-Q-07", encoder_trial="", condition="W4",
                         release_angle_deg="60", mode="quicktest", app_result="ERROR: no release", stopped_by="auto"))

    _edit_log(folder, add_error)
    with open(glob_one(folder, "encoder", "*_003.bin"), "r+b") as fh:
        fh.truncate(7 * 8 * 50)                                        # 50 samples: not a recording
    rows, sess = V.analyse_session(folder)
    assert len(rows) == 6 and len(sess["log"]) == 7 and len(sess["usable"]) == 6
    assert "too short" in rows[2]["error"] and rows[2]["trial_id"].endswith("-03")
    vs = {v["criterion"]: v for v in V.verdicts(rows)}
    assert vs["A1"]["verdict"] == "INCOMPLETE" and "5/6 swings assessed" in vs["A1"]["value"]
    assert not any(v["verdict"] == "PASS" for v in vs.values())
    md = V.summary_markdown(rows, [sess])
    assert "not analysed" in md and "1 marked ERROR" in md and "INCOMPLETE" in md


def test_a_rig_log_that_cannot_carry_the_pairing_is_refused(session, tmp_path):
    gone = _copy_session(session[0], tmp_path / "gone")
    os.remove(os.path.join(gone, "rig_log.csv"))
    with pytest.raises(V.ValidationError, match="no rig_log.csv"):
        V.analyse_session(gone)
    bare = _copy_session(session[0], tmp_path / "bare")
    _edit_log(bare, lambda cols, rows: ([c for c in cols if c != "app_result"], rows))
    with pytest.raises(V.ValidationError, match="app_result"):
        V.analyse_session(bare)


def test_session_json_must_say_what_the_encoder_is_and_takes_no_unknown_key(session, tmp_path):
    folder = _copy_session(session[0], tmp_path / "s")
    sj = os.path.join(folder, "session.json")
    with open(sj, encoding="utf-8") as fh:
        good = json.load(fh)

    def put(info):
        with open(sj, "w", encoding="utf-8") as fh:
            json.dump(info, fh)

    for key in ("sample_rate_hz", "n_channels"):
        put(dict(good, encoder={k: v for k, v in good["encoder"].items() if k != key}))
        with pytest.raises(V.ValidationError, match=f"encoder.{key}"):
            V.analyse_session(folder)
    put(dict(good, phone_radius=0.3))                                   # misspelt
    with pytest.raises(V.ValidationError, match="unknown key"):
        V.analyse_session(folder)
    put(dict(good, encoder=dict(good["encoder"], samplerate=1000.0)))   # misspelt reader option
    rows, _ = V.analyse_session(folder)
    assert all("not what the" in r["error"] for r in rows)
    # a radius with no statement that it was measured is the placeholder, and says so
    info = {k: v for k, v in good.items() if k != "phone_radius_measured"}
    info["encoder"] = dict(good["encoder"], model="")
    put(info)
    rows, sess = V.analyse_session(folder)
    assert "encoder.model" in sess["info"]["_to_fill"]
    assert all("radius_placeholder" in r["flags"] and r["phone_radius_measured"] is False for r in rows)
    assert all(r["phone_radius_m"] == V.PHONE_RADIUS_PLACEHOLDER_M for r in rows)
    assert "PLACEHOLDER, not recorded as measured" in V.summary_markdown(rows, [sess])


def test_the_session_template_is_one_the_loader_accepts(tmp_path):
    """Every key of docs/bench's session.json template is known, and it is refused only for
    what is still to fill (the sample rate), not for its shape."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "docs", "bench", "2026-11-18-free-pendulum-session-template.json"), encoding="utf-8") as fh:
        tpl = json.load(fh)
    assert set(tpl) <= V.SESSION_KEYS and set(tpl["phone"]) <= V.PHONE_KEYS
    (tmp_path / "session.json").write_text(json.dumps(tpl), encoding="utf-8")
    with pytest.raises(V.ValidationError, match="encoder.sample_rate_hz"):
        V.load_session(str(tmp_path))


# ───────────────────────── review findings: a PASS that should not be one ─────────────────────────
def _cut_phone(src, dst, t_end_s):
    """The export with every record later than t_end_s (from its first sample) removed."""
    with open(src, encoding="utf-8") as fh:
        recs = [json.loads(line) for line in fh if line.strip()]
    t0 = min(r["t"] for r in recs)
    with open(dst, "w", encoding="utf-8") as out:
        for r in recs:
            if r["t"] - t0 <= t_end_s:
                out.write(json.dumps(r) + "\n")
    return str(dst)


def test_a_phone_record_that_ends_mid_swing_is_not_passed(base, tmp_path):
    """40 deg, zeta 0.03, 60 Hz phone; the phone export stops 4 s after the release while
    the encoder runs on to rest. The arm was never seen to settle by BOTH records: the swing
    is flagged and not assessed (it used to be PASS with settled=True and no flag)."""
    tr, phone, enc, full = base
    assert full["settled"] is True and full["pass_A1_A5"] is True
    cut = _cut_phone(phone, tmp_path / "cut.jsonl", tr.truth["release_t_phone_s"] + 4.0)
    row = V.analyse_trial(cut, enc, radius_m=0.30, encoder_opts=ENC, nominal_release_deg=40.0)
    assert row["swing_window_s"] < 4.0 < row["settle_after_release_s"]
    assert row["settled"] is False
    assert "not_settled" in row["flags"] and "phone_ends_before_settled" in row["flags"]
    assert "phone_ends_before_settled" in row["not_assessed_because"]
    assert row["pass_A1_A5"] is None and row["pass_A1_rmse"] is None
    assert V.swing_cell(row).startswith("NOT ASSESSED")
    assert np.isfinite(row["rmse_lagrm"])                              # reported all the same


@pytest.mark.parametrize("scale", [0.78, 1.30])
def test_a_grossly_wrong_gyro_is_judged_and_failed_not_called_a_pairing_problem(tmp_path, scale):
    """A phone whose gyro reads 22% low or 30% high. Its peak speed is outside the pairing
    window, but its accelerometer says it was held at the encoder's release angle and the
    rates have one shape: the pair is right, the phone is wrong. A3 FAIL, not NOT ASSESSED."""
    row = _trial(tmp_path, "gross", release_deg=40.0, seed=3, gyro_scale=scale)[3]
    lo, hi = V.PAIRING_PEAK_RATE_RATIO
    assert not (lo <= row["peak_rate_gain"] <= hi) and row["xcorr_quality"] > 0.99
    assert abs(row["phone_tilt_release_deg"] - 40.0) < 1.5 and abs(row["phone_tilt_minus_encoder_deg"]) < 1.5
    assert "pairing_suspect" not in row["flags"] and "phone_rate_off" in row["flags"]
    assert row["not_assessed_because"] == "" and V.is_assessed(row)
    assert abs(row["gain_gyro"] - scale) < 0.01
    assert row["pass_A3_gain"] is False and row["pass_A1_A5"] is False
    assert V.swing_cell(row) == "FAIL"


def test_a_session_with_a_grossly_wrong_gyro_fails_A3(tmp_path):
    folder = str(tmp_path / "S1")
    S.write_session(folder, conditions=("W2",), angles=(20, 40, 60), gyro_scale=0.78)
    rows, sess = V.analyse_session(folder)
    assert all(V.is_assessed(r) and "phone_rate_off" in r["flags"] for r in rows)
    vs = {v["criterion"]: v for v in V.verdicts(rows)}
    assert vs["A3"]["verdict"] == "FAIL" and "3/3 swings assessed" in vs["A3"]["value"]


def test_a_wrong_rate_with_nothing_to_corroborate_the_pair_is_unresolved_and_says_so(session, base, monkeypatch):
    """When the peak speeds disagree and the phone's static tilt cannot vouch for the pair,
    a wrong pairing and a faulty phone cannot be told apart. The swing is not assessed, and
    the session says UNRESOLVED on every line it would have called INCOMPLETE."""
    monkeypatch.setattr(V, "PAIRING_PEAK_RATE_RATIO", (1.05, 1.25))    # the base swing is now "off"
    monkeypatch.setattr(V, "PAIRING_RELEASE_ANGLE_TOL_DEG", 0.0)       # and its tilt vouches for nothing
    row = _again(base)
    assert "pairing_suspect" in row["flags"] and row["pass_A1_A5"] is None
    assert "UNRESOLVED" in V.swing_cell(row)
    monkeypatch.undo()
    rows = [dict(r) for r in session[2]]
    rows[1]["flags"] = "pairing_suspect"
    rows[1].update(V.judge_trial(rows[1]))
    vs = {v["criterion"]: v for v in V.verdicts(rows)}
    assert vs["A1"]["verdict"].startswith("UNRESOLVED") and "INCOMPLETE" not in vs["A1"]["verdict"]
    assert "cause is not determined" in vs["A1"]["verdict"]
    assert not any(v["verdict"] == "PASS" for v in vs.values())
    md = V.summary_markdown(rows, [session[3]])
    assert "UNRESOLVED" in md and "the data cannot say" in md


def test_a_restless_hold_is_the_fixtures_only_when_the_encoder_saw_it(base, monkeypatch):
    """Phone gyro over the limit during a hold the encoder shows still (base: 0.006 against
    0.003 rad/s): a noisy gyro or a loose clamp, not a moving arm. Judged, with a flag.
    Both over the limit: the arm moved; not assessed."""
    monkeypatch.setattr(V, "HOLD_STILL_MAX_RAD_S", 0.0045)
    row = _again(base)
    assert row["hold_rms_encoder_rad_s"] < 0.0045 < row["hold_rms_phone_rad_s"]
    assert "phone_hold_not_still" in row["flags"] and "hold_not_still" not in row["flags"].split(";")
    assert row["not_assessed_because"] == "" and row["pass_A1_A5"] is True
    monkeypatch.setattr(V, "HOLD_STILL_MAX_RAD_S", 0.001)
    row = _again(base)
    assert "hold_not_still" in row["flags"].split(";") and row["pass_A1_A5"] is None


def test_nothing_in_the_report_blames_the_app(session, tmp_path):
    """The split: no APP* line, no app-fault column, flag or constant. What is left names a
    zero away from the release once and says its cause is not determined."""
    crit = [v["criterion"] for v in V.verdicts(session[2])]
    assert crit == ["A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "A9*", "L*", "Z*"]
    for gone in ("APP_FAULT_FLAGS", "APP_FAULT_STANDS_BESIDE", "COVERAGE_ONLY_FLAGS", "wideband_rate",
                 "zero_rule_min_counts_per_rev", "zero_rule_encoder_note", "APP_RELEASE_RATE_RAD_S",
                 "ZERO_REAL_DEPARTURE_FRAC", "ZERO_WIDEBAND_SPAN_S", "ZERO_NOISE_SIGMAS", "ZERO_LOOK_BEFORE_S",
                 "ZERO_LOOK_AFTER_S", "_app_fault_cell", "_verdict", "_verdict_a15"):
        assert not hasattr(V, gone), gone
    flags = V.GATING_FLAGS + V.PHONE_MAY_BE_AT_FAULT_FLAGS
    for gone in ("zero_misplaced_by_app", "zero_on_other_motion", "zero_on_phone_only_motion", "zero_encoder_cannot_tell"):
        assert gone not in flags
    assert not [k for r in session[2] for k in r if "app_fault" in k or k in ("pass_all", "pass_no_app_fault")]
    md = V.summary_markdown(session[2], [session[3]])
    for gone in ("App fault", "app_fault", "APP*", "zero_misplaced_by_app", "pass_all"):
        assert gone not in md, gone
    assert "No cause is attributed" in md and "`zero_not_at_release`" in md
    assert "removed until real bench data exists" in md
    V.write_csv(str(tmp_path / "t.csv"), session[2])
    with open(tmp_path / "t.csv", encoding="utf-8", newline="") as fh:
        got = list(csv.DictReader(fh))
    assert "swing_verdict" in got[0] and "pairing_verified" in got[0] and "pass_all" not in got[0]
    assert all(g["pairing_verified"] == "True" and g["swing_verdict"] in ("pass", "FAIL") for g in got)
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "docs", "bench", "FREE_PENDULUM_ENCODER_ANALYSIS.md"), encoding="utf-8") as fh:
        doc = fh.read()
    assert "## Deferred until bench data" in doc and "1.0 rad/s" in doc
    for gone in ("zero_misplaced_by_app", "APP*", "zero_rule", "ZERO_WIDEBAND_SPAN_S"):
        assert gone not in doc.split("## Deferred until bench data")[0], gone


def test_one_failing_swing_fails_the_criterion_whatever_else_is_unassessable(session):
    """`allof`: a None beside a False used to give NOT ASSESSABLE."""
    rows = [dict(r) for r in session[2]]
    assert {v["criterion"]: v for v in V.verdicts(rows)}["A1"]["verdict"] == "PASS"
    rows[0]["pass_A1_rmse"] = False
    rows[1]["pass_A1_rmse"] = None
    assert {v["criterion"]: v for v in V.verdicts(rows)}["A1"]["verdict"] == "FAIL"
    rows[0]["pass_A1_rmse"] = True
    assert {v["criterion"]: v for v in V.verdicts(rows)}["A1"]["verdict"] == "NOT ASSESSABLE"
    rows = [dict(r) for r in session[2]]
    rows[3]["pass_A5_tau"], rows[4]["pass_A5_f"] = None, False
    assert {v["criterion"]: v for v in V.verdicts(rows)}["A5"]["verdict"] == "FAIL"


def test_the_thresholds_that_decide_whether_a_swing_is_judged_are_listed_as_proposed(session):
    consts = dict(V.provisional_constants())
    for name in ("HOLD_STILL_MAX_RAD_S", "PAIRING_MIN_XCORR", "PAIRING_PEAK_RATE_RATIO",
                 "PAIRING_RELEASE_ANGLE_TOL_DEG", "ZERO_BEFORE_RELEASE_MAX_S", "ZERO_AFTER_RELEASE_MAX_S",
                 "SETTLED_RATE_RAD_S", "SETTLED_FOR_S",
                 "LAG_SEARCH_S", "RELEASE_CANDIDATE_FRAC", "RELEASE_STILL_S", "RELEASE_TRAVEL_S",
                 "RELEASE_NEAR_TOL_S", "TAIL_AFTER_SETTLE_S", "MIN_SWING_COVERED_S",
                 "ENCODER_PERIOD_RATIO_OK", "ENCODER_ANGLE_RATIO_OK"):
        assert name in V.GATING_THRESHOLD_NAMES and consts[name] == getattr(V, name)
    md = V.summary_markdown(session[2], [session[3]])
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "docs", "bench", "FREE_PENDULUM_ENCODER_ANALYSIS.md"), encoding="utf-8") as fh:
        doc = fh.read()
    for name in V.GATING_THRESHOLD_NAMES:
        (line,) = [ln for ln in md.splitlines() if ln.startswith(f"| `{name}` |")]
        assert "PROPOSED" in line and "gating" in line
        assert f"`{name}`" in doc
    assert "gating threshold" in doc and "PROPOSED" in doc


def test_allowing_a_count_mismatch_never_prints_pass(session, tmp_path):
    """A stray encoder file, counts allowed to differ: every rig-log row still pairs, but the
    stray file is in the table and no criterion prints PASS."""
    import shutil
    extra = _copy_session(session[0], tmp_path / "extra")
    shutil.copy(glob_one(extra, "encoder", "*_001.bin"), os.path.join(extra, "encoder", "pf1126_009.bin"))
    rows, sess = V.analyse_session(extra, allow_count_mismatch=True)
    assert len(rows) == 7 and "pf1126_009.bin" in rows[6]["encoder_file"] and "unpaired" in rows[6]["error"]
    vs = V.verdicts(rows)
    assert not any(v["verdict"] == "PASS" for v in vs)
    assert {v["criterion"]: v for v in vs}["A1"]["verdict"] == "INCOMPLETE"
    # even when nothing is left over to show as a row, an allowed mismatch is not a PASS
    clean = [dict(r, pairing_count_mismatch=True) for r in session[2]]
    assert {v["criterion"]: v for v in V.verdicts(clean)}["A1"]["verdict"] == "INCOMPLETE"


def test_a_row_with_no_release_angle_anywhere_says_the_check_was_not_made(session, tmp_path):
    folder = _copy_session(session[0], tmp_path / "s")

    def blank(cols, rows):
        rows[1]["release_angle_deg"], rows[1]["trial_id"] = "", "second swing"

    _edit_log(folder, blank)
    rows, _ = V.analyse_session(folder)
    assert "release_angle_not_checked" in rows[1]["flags"]
    assert "release_angle_not_checked" in rows[1]["not_assessed_because"] and rows[1]["pass_A1_A5"] is None
    assert all("release_angle_not_checked" not in r["flags"] for r in rows[:1] + rows[2:])
    # blank, but the trial ID carries it: read from the ID, checked as before
    again = _copy_session(session[0], tmp_path / "t")
    _edit_log(again, lambda cols, rows: rows[1].update(release_angle_deg=""))
    rows, _ = V.analyse_session(again)
    assert rows[1]["flags"] == "" and rows[1]["release_nominal_deg"] == 40.0


def test_a_release_angle_that_is_not_a_number_is_refused(session, tmp_path, capsys):
    folder = _copy_session(session[0], tmp_path / "s")
    _edit_log(folder, lambda cols, rows: rows[2].update(release_angle_deg="forty"))
    with pytest.raises(V.ValidationError, match="release_angle_deg 'forty'"):
        V.load_session(folder)
    assert V.main(["session", folder]) == 2
    err = capsys.readouterr().err
    assert "REFUSED" in err and "release_angle_deg" in err and "Traceback" not in err


def _edit_manifest(folder, change):
    path = glob_one(folder, "phone", "*manifest*.json")
    with open(path, encoding="utf-8") as fh:
        man = json.load(fh)
    change(man)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(man, fh)


def test_a_manifest_without_timestamps_is_paired_in_manifest_order_and_says_so(session, tmp_path, capsys):
    """One trial with no timestamp used to sort to the front and shift the pairing. Now the
    manifest's own order is used for all, every swing carries a flag and the report says it."""
    folder = _copy_session(session[0], tmp_path / "s")
    _edit_manifest(folder, lambda man: man["trials"][3].pop("timestamp"))
    rows, sess = V.analyse_session(folder)
    assert "manifest order" in sess["order_note"] and "1 of 6" in sess["order_note"]
    assert "WARNING" in capsys.readouterr().err
    assert [r["trial_id"] for r in rows] == list(session[1])
    for r in rows:
        assert "manifest_order_unverified" in r["flags"] and "release_angle_mismatch" not in r["flags"]
        assert abs(r["clock_offset_release_s"] - session[1][r["trial_id"]]["clock_offset_s"]) < 0.005
    assert sess["order_note"] in V.summary_markdown(rows, [sess])
    assert "order_note" not in session[3]
    # an order nothing verifies is treated as an allowed count mismatch is: never a PASS
    assert all(r["pairing_order_unverified"] for r in rows)
    vs = {v["criterion"]: v for v in V.verdicts(rows)}
    assert not any(v["verdict"] == "PASS" for v in vs.values())
    assert vs["A1"]["verdict"].startswith("INCOMPLETE") and "6/6 swings assessed" in vs["A1"]["value"]


def test_a_wrong_channel_count_is_refused_with_its_reason(base, tmp_path, capsys):
    _, phone, enc, _ = base
    size = os.path.getsize(enc)
    ragged = next(n for n in (6, 8, 5, 9) if size % (n * 8))          # not a whole number of samples
    args = ["trial", "--phone", phone, "--encoder", enc, "--encoder-fs", "1000", "--out", str(tmp_path / "r")]
    assert V.main(args + ["--encoder-channels", str(ragged)]) == 2
    err = capsys.readouterr().err
    assert "REFUSED" in err and "n_channels" in err and "Traceback" not in err
    # one channel always divides: every channel is then read as position, which no arm can do
    assert V.main(args + ["--encoder-channels", "1"]) == 2
    err = capsys.readouterr().err
    assert "REFUSED" in err and "n_channels" in err and "not continuous" in err
    assert V.main(args + ["--encoder-channels", "7"]) == 0


def test_a_non_finite_phone_sample_is_refused_with_its_reason(base, tmp_path, capsys):
    _, phone, enc, _ = base
    seen = {"n": 0}

    def one_nan(r):
        if r["sensor"] == "gyro":
            seen["n"] += 1
            if seen["n"] == 500:
                r["v"] = [float("nan"), r["v"][1], r["v"][2]]

    bad = _rewrite(phone, tmp_path / "nan.jsonl", one_nan)
    with pytest.raises(V.ValidationError, match="non-finite gyro sample"):
        V.load_phone_export(bad)
    assert V.main(["trial", "--phone", bad, "--encoder", enc, "--encoder-fs", "1000", "--encoder-channels", "7",
                   "--out", str(tmp_path / "r")]) == 2
    err = capsys.readouterr().err
    assert "REFUSED" in err and "non-finite gyro sample" in err and "Traceback" not in err
    (tmp_path / "junk.jsonl").write_text('{"t": 1.0, "role": "distal"\n', encoding="utf-8")
    with pytest.raises(V.ValidationError, match="not JSON"):
        V.load_phone_export(str(tmp_path / "junk.jsonl"))


# ───────────────────────── second review ─────────────────────────
def _knocked(tmp, name, **kw):
    tr = S.synthesize(40.0, name=name, seed=3, knock_deg=1.5, knock_s=0.025, **kw)
    phone = S.write(tr, str(tmp), str(tmp / f"{name}.bin"))
    return tr, V.analyse_trial(phone, str(tmp / f"{name}.bin"), radius_m=0.30, encoder_opts=ENC)


@pytest.mark.parametrize("back", [True, False])
def test_a_knock_in_the_hold_gates_the_swing_without_saying_whose_fault(tmp_path, back):
    """2.5 s into the hold the arm is knocked 1.5 deg in 25 ms (and back, or not), then held
    5 s and released. The app zeroes on the knock. One flag, not assessed, UNRESOLVED."""
    tr, row = _knocked(tmp_path, "knock", knock_back=back)
    assert abs(row["app_zero_phone_s"] - tr.truth["knock_t_phone_s"]) < 0.06      # the app did zero on it
    assert row["zero_after_release_ms"] < -4500.0
    assert "zero_not_at_release" in row["not_assessed_because"] and row["pass_A1_A5"] is None
    assert V.swing_cell(row).startswith("NOT ASSESSED") and "UNRESOLVED" in V.swing_cell(row)


def test_a_session_without_manifest_timestamps_is_never_a_pass(session, tmp_path):
    """No trial has a timestamp. The manifest's order is used, which nothing verifies: every
    line that would have read PASS reads INCOMPLETE, and so does the session."""
    folder = _copy_session(session[0], tmp_path / "s")
    _edit_manifest(folder, lambda man: [t.pop("timestamp") for t in man["trials"]])
    S_ = V.load_session(folder)
    assert S_["pairing_by"].startswith("manifest order") and "6 of 6" in S_["order_note"]
    rows = [dict(r, pairing_order_unverified=True) for r in session[2]]      # the same swings, order unverified
    before = {v["criterion"]: v["verdict"] for v in V.verdicts(session[2])}
    after = {v["criterion"]: v["verdict"] for v in V.verdicts(rows)}
    assert "PASS" in before.values() and "PASS" not in after.values()
    assert all(after[c].startswith("INCOMPLETE") and "pairing unverified" in after[c]
               for c, v in before.items() if v == "PASS")
    # ... and a line that would have read FAIL is not a FAIL either (third review, F1)
    assert "FAIL" in before.values() and not any(v.startswith("FAIL") for v in after.values())
    assert all(after[c].startswith("UNRESOLVED") and "pairing unverified" in after[c]
               for c, v in before.items() if v == "FAIL")
    assert all(after[c] == v for c, v in before.items() if v.startswith("NOT EVALUATED"))
    assert not V.overall_verdict(V.verdicts(rows)).startswith(("PASS", "FAIL"))


def test_an_explicit_pairing_does_not_need_the_manifest_order(session, tmp_path):
    """Pairing stated, not inferred: the manifest carries each trial's `trial_id`, or the rig
    log names each row's export in a `phone_file` column. Timestamps are then not needed, the
    manifest order does not matter, nothing is flagged, and the report says how it paired."""
    ids = list(session[1])
    by_id = _copy_session(session[0], tmp_path / "by_id")

    def ids_no_stamps_reversed(man):
        for t, tid in zip(man["trials"], ids):
            t.pop("timestamp")
            t["trial_id"] = tid
        man["trials"].reverse()

    _edit_manifest(by_id, ids_no_stamps_reversed)
    S1 = V.load_session(by_id)
    assert S1["pairing_by"].startswith("trial_id") and "order_note" not in S1
    assert [os.path.basename(p["_path"]) for p in S1["phones"]] == [os.path.basename(p["_path"]) for p in session[3]["phones"]]

    by_file = _copy_session(session[0], tmp_path / "by_file")
    files = [os.path.basename(p["_path"]) for p in session[3]["phones"]]
    _edit_manifest(by_file, lambda man: ([t.pop("timestamp") for t in man["trials"]], man["trials"].reverse()))

    def name_files(cols, rows):
        for r, f in zip(rows, files):
            r["phone_file"] = f
        return cols + ["phone_file"], rows

    _edit_log(by_file, name_files)
    rows, S2 = V.analyse_session(by_file)
    assert S2["pairing_by"].startswith("phone_file") and "order_note" not in S2
    assert [r["trial_id"] for r in rows] == ids and [r["phone_file"] for r in rows] == files
    for r in rows:
        assert r["flags"] == "" and not r.get("pairing_order_unverified")
        assert abs(r["clock_offset_release_s"] - session[1][r["trial_id"]]["clock_offset_s"]) < 0.005
    assert {v["criterion"]: v for v in V.verdicts(rows)}["A1"]["verdict"] == "PASS"
    assert "Paired by: phone_file" in V.summary_markdown(rows, [S2])
    assert "Paired by: manifest timestamp" in V.summary_markdown(session[2], [session[3]])
    # a name the manifest does not have is refused, not guessed at
    _edit_log(by_file, lambda cols, rows: rows[0].update(phone_file="nothing.jsonl"))
    with pytest.raises(V.ValidationError, match="phone_file"):
        V.load_session(by_file)


def test_the_overall_verdict_is_the_worst_line():
    def lines(*vs):
        return [dict(criterion=f"X{i}", verdict=v) for i, v in enumerate(vs)]

    un = "UNRESOLVED (1 swing(s) set aside ...)"
    assert V.overall_verdict(lines("PASS", "PASS", "NOT EVALUATED (no PT score)")).startswith("PASS")
    assert "NOT EVALUATED" in V.overall_verdict(lines("PASS", "NOT EVALUATED (no PT score)"))
    assert V.overall_verdict(lines("PASS", "INCOMPLETE")).startswith("INCOMPLETE")
    assert V.overall_verdict(lines("PASS", "NOT ASSESSABLE")).startswith("INCOMPLETE")
    assert V.overall_verdict(lines("INCOMPLETE", un, "PASS")).startswith("UNRESOLVED")
    assert V.overall_verdict(lines("NOT ASSESSABLE - UNRESOLVED: 1 swing(s)", "PASS")).startswith("UNRESOLVED")
    assert V.overall_verdict(lines("INCOMPLETE", un, "FAIL", "PASS")).startswith("FAIL")
    assert "X2" in V.overall_verdict(lines("INCOMPLETE", un, "FAIL", "PASS"))


def test_the_report_and_stdout_carry_one_overall_line_and_a_fail_still_exits_0(session, tmp_path, capsys):
    """Exit codes say whether the analysis ran (0, 1, 2), not what it found: the limits are
    PROPOSED, and the synthetic session itself fails Z* and A5. The verdict is the OVERALL line."""
    folder, _, rows, sess = session
    overall = V.overall_verdict(V.verdicts(rows))
    assert overall.startswith("FAIL") and "Z*" in overall
    md = V.summary_markdown(rows, [sess])
    assert f"**Overall, iphone: {overall}**" in md
    assert "| A1-A5 | Flags |" in md and "`swing_verdict`" in md
    assert "unflagged FAIL" in md                                        # the same-angle wrong pair, said plainly
    assert V.main(["session", folder, "--out", str(tmp_path / "rep")]) == 0
    out = capsys.readouterr().out
    assert f"OVERALL (iphone): {overall}" in out.splitlines()[-1] or f"OVERALL (iphone): {overall}" in out
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "docs", "bench", "FREE_PENDULUM_ENCODER_ANALYSIS.md"), encoding="utf-8") as fh:
        doc = fh.read()
    assert "unflagged FAIL" in doc and "exit 0" in doc.replace("exits 0", "exit 0")


def test_a_session_json_or_manifest_that_is_not_json_is_refused(session, tmp_path, capsys):
    folder = _copy_session(session[0], tmp_path / "s")
    sj = os.path.join(folder, "session.json")
    good = open(sj, encoding="utf-8").read()
    for bad in (good[:-20], "[1, 2]", good.replace('"phone": {', '"phone": [{', 1).replace('"n/a"},', '"n/a"}],', 1)):
        with open(sj, "w", encoding="utf-8") as fh:
            fh.write(bad)
        assert V.main(["session", folder]) == 2
        err = capsys.readouterr().err
        assert "REFUSED" in err and "session.json" in err and "Traceback" not in err
    with open(sj, "w", encoding="utf-8") as fh:
        fh.write(good)
    with open(glob_one(folder, "phone", "*manifest*.json"), "w", encoding="utf-8") as fh:
        fh.write('{"trials": [')
    assert V.main(["session", folder]) == 2
    err = capsys.readouterr().err
    assert "REFUSED" in err and "manifest" in err


# ───────────────────────── third review ─────────────────────────
def _no_pass_no_fail(lines):
    return not any(v["verdict"].startswith(("PASS", "FAIL")) for v in lines)


def test_an_unverified_pairing_neither_passes_nor_fails(session, tmp_path):
    """F1. No timestamps and two manifest entries listed the other way round (W0 and W2 at
    40 deg): the swings are paired with each other's encoder files and A3/A5 'fail'. Nothing
    verified that pairing, so nothing read off it is a FAIL any more than it is a PASS: the
    lines and the overall verdict say UNRESOLVED or INCOMPLETE, and the overall line says why."""
    folder = _copy_session(session[0], tmp_path / "s")

    def no_stamps_two_swapped(man):
        for t in man["trials"]:
            t.pop("timestamp")
        man["trials"][1], man["trials"][3] = man["trials"][3], man["trials"][1]

    _edit_manifest(folder, no_stamps_two_swapped)
    rows, sess = V.analyse_session(folder)
    assert all(r.get("pairing_unverified") for r in rows)
    lines = V.verdicts(rows)
    assert _no_pass_no_fail(lines)
    overall = V.overall_verdict(lines)
    assert overall.startswith("UNRESOLVED") and "pairing unverified" in overall
    md = V.summary_markdown(rows, [sess])
    assert f"**Overall, iphone: {overall}**" in md
    # the swing's own cells do not read as a bare pass or FAIL either
    assert all("pairing unverified" in V.swing_cell(r) and r["swing_verdict"] == V.swing_cell(r) for r in rows)
    # ... nor does trials.csv: the qualified cell and an explicit column travel with the bare pass_* values
    assert all(r["pairing_verified"] is False and "not a verdict" in r["swing_verdict"] for r in rows)
    V.write_csv(str(tmp_path / "t.csv"), rows)
    with open(tmp_path / "t.csv", encoding="utf-8", newline="") as fh:
        got = list(csv.DictReader(fh))
    assert all(g["pairing_verified"] == "False" and "pairing unverified" in g["swing_verdict"] for g in got)
    assert "pass_all" not in got[0]
    # the same session, correctly ordered but still unverified: its Z* and A5 failures are not FAILs
    same = [dict(r, pairing_order_unverified=True) for r in session[2]]
    assert V.overall_verdict(V.verdicts(session[2])).startswith("FAIL")
    assert _no_pass_no_fail(V.verdicts(same))
    assert "pairing unverified" in V.overall_verdict(V.verdicts(same))
    # ... and one that would have passed everything reads INCOMPLETE, with the reason
    clean = [dict(r, pass_zero_fall=True, pass_A5_tau=True, pass_A5_n=True, pass_A5_f=True, pass_A1_A5=True,
                  pairing_order_unverified=True) for r in session[2]]
    o = V.overall_verdict(V.verdicts(clean))
    assert o.startswith("INCOMPLETE") and "pairing unverified" in o
    # ... and one where EVERY swing is gated still says why nothing can be read off it
    gated = [dict(r, flags="not_settled", pairing_order_unverified=True) for r in session[2]]
    for r in gated:
        r.update(V.judge_trial(r))
    lines = V.verdicts(gated)
    assert all("pairing unverified" in v["verdict"] for v in lines if not v["verdict"].startswith("NOT EVALUATED"))
    assert "pairing unverified" in V.overall_verdict(lines) and _no_pass_no_fail(lines)
    gated[0]["flags"] = "zero_not_at_release"
    gated[0].update(V.judge_trial(gated[0]))
    o = V.overall_verdict(V.verdicts(gated))
    assert o.startswith("UNRESOLVED") and "pairing unverified" in o


def test_a_count_mismatch_between_log_and_phone_trials_neither_passes_nor_fails(session, tmp_path):
    """F1. One exported phone trial missing, counts allowed to differ: where the lists
    diverge is not known, so every pairing is unverified."""
    folder = _copy_session(session[0], tmp_path / "s")
    _edit_manifest(folder, lambda man: man["trials"].pop(2))
    rows, sess = V.analyse_session(folder, allow_count_mismatch=True)
    paired = [r for r in rows if "error" not in r]
    assert len(paired) == 5 and all(r.get("pairing_unverified") for r in paired)
    lines = V.verdicts(rows)
    assert _no_pass_no_fail(lines)
    assert "pairing unverified" in V.overall_verdict(lines)


def _made(tmp, name, change_encoder=None, **kw):
    """A 40 deg trial with the reviewer's encoder (0.02 deg noise), optionally with the
    encoder log altered before it is written."""
    tr = S.synthesize(40.0, name=name, encoder=S.EncoderErrors(noise_deg=0.02), **kw)
    if change_encoder:
        tr.enc_deg = change_encoder(tr, tr.enc_deg.copy())
    phone = S.write(tr, str(tmp), str(tmp / f"{name}.bin"))
    return tr, phone, str(tmp / f"{name}.bin"), V.analyse_trial(phone, str(tmp / f"{name}.bin"), radius_m=0.30,
                                                                encoder_opts=ENC)


def test_a_zero_on_motion_only_the_phone_saw_reads_as_any_zero_away_from_the_release(tmp_path):
    """The phone alone moves (loose in its clamp) or its gyro glitches for one sample, 3 s
    before the release, and the app zeroes on it. Not assessed, UNRESOLVED, no cause."""
    tr, _, _, blip = _made(tmp_path, "blip", gyro_blip_rad_s=1.5, gyro_blip_n=1)
    assert abs(blip["app_zero_phone_s"] - tr.truth["gyro_blip_t_phone_s"]) < 0.06
    assert "zero_not_at_release" in blip["not_assessed_because"]
    assert V.is_unresolved(blip) and "UNRESOLVED" in V.swing_cell(blip)


# ───────────────────────── fourth review: the split, and what is kept ─────────────────────────
@pytest.mark.parametrize("release, peak, n", [(40.0, 1.5, 3), (20.0, 1.0, 3)])
def test_clock_alignments_that_disagree_gate_the_swing(tmp_path, release, peak, n):
    """H2. The phone alone moves for 2 or 3 samples 0.3 s before the release (in its clamp).
    That pre-empts the phone's release candidate, which needs 0.5 s of stillness, and the
    release alignment lands a third of a second early while cross-correlation is right. The
    offset is then NOT KNOWN: the swing used to read `lag_pegged` or a plain A1-A5 FAIL with
    a gain of 0.01. It is gated and UNRESOLVED, on either --align."""
    tr = S.synthesize(release, name="blip", seed=3, encoder=S.EncoderErrors(noise_deg=0.02, start_s=0.4),
                      gyro_blip_rad_s=peak, gyro_blip_before_s=0.3, gyro_blip_n=n)
    phone = S.write(tr, str(tmp_path), str(tmp_path / "blip.bin"))
    for align in ("release", "xcorr"):
        row = V.analyse_trial(phone, str(tmp_path / "blip.bin"), radius_m=0.30, encoder_opts=ENC, align=align,
                              nominal_release_deg=release)
        assert abs(row["clock_offset_diff_ms"]) > 250.0 > 1e3 * V.PROVISIONAL_SYNC_DISAGREE_S
        assert abs(row["clock_offset_xcorr_s"] - 0.4) < 0.01               # cross-correlation had it right
        assert "clock_alignments_disagree" in row["not_assessed_because"], align
        assert V.is_unresolved(row) and row["pass_A1_A5"] is None and row["pass_A3_gain"] is None
        assert row["swing_verdict"] == "NOT ASSESSED - UNRESOLVED (cause not determined)"
        # F4: the "peak speed" was read at a release that was mis-found; nothing is said of the phone
        assert "phone_rate_off" not in row["flags"], align
    assert abs(row["gain_matched"] - 0.987) < 0.01                         # the swing itself was fine (xcorr)


def test_the_clock_alignment_gate_is_the_sync_limit_and_reaches_the_A9_line(session, base, monkeypatch):
    assert "clock_alignments_disagree" not in base[3]["flags"]
    assert abs(base[3]["clock_offset_diff_ms"]) < 1e3 * V.PROVISIONAL_SYNC_DISAGREE_S == 20.0
    monkeypatch.setattr(V, "PROVISIONAL_SYNC_DISAGREE_S", 1e-7)            # the same swing, a limit it cannot meet
    assert "clock_alignments_disagree" in _again(base)["not_assessed_because"]
    monkeypatch.undo()
    # the value itself: 17 ms apart is judged, 24 ms apart is gated (a gate at 50 ms passed every
    # test once, and one at 30 ms passed the pins at 12 and 35 ms)
    real = V.xcorr_offset
    for apart_s, gated in ((0.017, False), (-0.017, False), (0.024, True), (-0.024, True)):
        monkeypatch.setattr(V, "xcorr_offset", lambda a, b, fs, d=apart_s: (real(a, b, fs)[0] + d,) + real(a, b, fs)[1:])
        row = _again(base)
        assert abs(abs(row["clock_offset_diff_ms"]) - 1e3 * abs(apart_s)) < 2.0
        assert ("clock_alignments_disagree" in row["not_assessed_because"]) is gated, apart_s
        monkeypatch.undo()
    rows = [dict(r) for r in session[2]]
    rows[4].update(flags="clock_alignments_disagree", clock_offset_diff_ms=-343.0)
    rows[4].update(V.judge_trial(rows[4]))
    a9 = {v["criterion"]: v for v in V.verdicts(rows)}["A9*"]
    assert a9["verdict"].startswith("UNRESOLVED") and "5/6 swings assessed" in a9["value"]
    assert "1 swing(s) set aside because the two alignments disagree" in a9["value"] and "by up to 343 ms" in a9["value"]
    assert "set aside because" not in {v["criterion"]: v for v in V.verdicts(session[2])}["A9*"]["value"]


def test_a_sharp_end_tap_does_not_stop_the_swing_axis_being_found(tmp_path):
    """M2. The run sheet ends a raw-mode trial with a knuckle tap. One sample at 4 rad/s on
    a 20 deg swing (peak about 1.7 rad/s) used to leave fewer than 5 samples above half the
    record's MAXIMUM, and the swing errored with 'never rotates fast enough'."""
    t = np.arange(0, 20, 1 / 60.0)
    swing = np.outer(1.7 * np.exp(-t / 6) * np.sin(2 * np.pi * 0.8 * t), [1.0, 0.0, 0.0])
    tapped = swing.copy()
    tapped[-90] += [0.0, 4.0, 0.0]
    for g, tol in ((swing, 1e-9), (tapped, 1e-3)):                        # the one tapped sample is still "fast"
        axis, off = V.principal_axis(g)
        assert abs(abs(axis[0]) - 1.0) < tol and off < 150 * tol
    with pytest.raises(V.ValidationError, match="never rotates fast enough"):
        V.principal_axis(0.01 * swing)                                     # a record with no swing is still refused

    def tap(tr):
        i = int(np.searchsorted(tr.t_s, tr.t_s[-1] - 2.0))
        u = tr.gyro[int(np.argmax(np.linalg.norm(tr.gyro, axis=1)))]
        tr.gyro[i:i + 1] += 4.0 * u / np.linalg.norm(u)

    rows = []
    for name, change in (("plain", None), ("tapped", tap)):
        tr = S.synthesize(20.0, name=name, seed=3, encoder=S.EncoderErrors(noise_deg=0.02))
        if change:
            change(tr)
        phone = S.write(tr, str(tmp_path), str(tmp_path / f"{name}.bin"))
        rows.append(V.analyse_trial(phone, str(tmp_path / f"{name}.bin"), radius_m=0.30, encoder_opts=ENC,
                                    nominal_release_deg=20.0))
    plain, tapped = rows
    assert tapped["flags"] == plain["flags"] == ""
    assert abs(tapped["gain_matched"] - plain["gain_matched"]) < 0.002
    assert abs(tapped["gain_gyro"] - plain["gain_gyro"]) < 0.002


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    """Two swings (W2 at 20 and 40 deg): enough for what a session must refuse."""
    folder = str(tmp_path_factory.mktemp("small") / "2026-11-26_S1_iphone")
    S.write_session(folder, conditions=("W2",), angles=(20, 40))
    return folder


def _edit_session_json(folder, change):
    sj = os.path.join(folder, "session.json")
    with open(sj, encoding="utf-8") as fh:
        info = json.load(fh)
    change(info)
    with open(sj, "w", encoding="utf-8") as fh:
        json.dump(info, fh)


@pytest.mark.parametrize("field, value", [("sample_rate_hz", "1000 Hz"), ("sample_rate_hz", "1000"),
                                          ("sample_rate_hz", 0), ("sample_rate_hz", True),
                                          ("n_channels", "7"), ("n_channels", 6.5), ("counts_per_rev", "8000")])
def test_a_session_json_number_that_is_not_a_number_is_refused_by_name(small, tmp_path, capsys, field, value):
    """M4. `sample_rate_hz: "1000 Hz"` used to reach the reader, and every swing read 'not
    analysed' with a message about n_channels. Refused, exit 2, naming the field."""
    folder = _copy_session(small, tmp_path / "s")
    _edit_session_json(folder, lambda j: j["encoder"].update({field: value}))
    assert V.main(["session", folder]) == 2
    err = capsys.readouterr().err
    assert "REFUSED" in err and f"`encoder.{field}`" in err and "Traceback" not in err
    assert field == "n_channels" or "n_channels" not in err


@pytest.mark.parametrize("change, names", [
    (dict(sample_rate_hz=500.0), "encoder.sample_rate_hz"),            # the file is 1 kHz
    (dict(sample_rate_hz=2000.0), "encoder.sample_rate_hz"),
    (dict(position_units="counts", counts_per_rev=8000), "encoder.position_units")])   # the file is in degrees
def test_a_session_json_that_misdescribes_the_encoder_is_refused_not_read_as_the_apps(small, tmp_path, capsys, change, names):
    """M4. A wrong sample rate or wrong units in session.json shows on every swing alike
    (period ratio 2, angle ratio 0.045). It used to read as a session of UNRESOLVED swings
    with app faults suspected. Refused, naming the field; nothing is reported."""
    folder = _copy_session(small, tmp_path / "s")
    _edit_session_json(folder, lambda j: j["encoder"].update(change))
    assert V.main(["session", folder, "--out", str(tmp_path / "rep")]) == 2
    out, err = capsys.readouterr()
    assert "REFUSED" in err and f"`{names}`" in err and "on every analysed swing" in err
    assert "OVERALL" not in out and not os.path.exists(tmp_path / "rep" / "summary.md")


def test_the_encoder_description_check_needs_every_swing_to_agree(session):
    """One swing alone, or swings on both sides: left to the flags. A swing that cannot say
    (no measurable period) is skipped, and the others still have to be two and agree."""
    rows = [dict(r) for r in session[2]]
    V.refuse_if_encoder_misdescribed(rows, "x")                            # a clean session is not refused
    assert all(abs(r["period_ratio_encoder_to_phone"] - 1.0) < 0.01 for r in rows)
    lo, hi = V.ENCODER_PERIOD_RATIO_OK
    two = lambda **kw: [dict(rows[0], **kw), dict(rows[1], **kw)]          # noqa: E731
    with pytest.raises(V.ValidationError, match="sample_rate_hz"):
        V.refuse_if_encoder_misdescribed(two(period_ratio_encoder_to_phone=2.0), "x")
    with pytest.raises(V.ValidationError, match="sample_rate_hz"):
        V.refuse_if_encoder_misdescribed(two(period_ratio_encoder_to_phone=lo - 0.01), "x")
    V.refuse_if_encoder_misdescribed(two(period_ratio_encoder_to_phone=hi - 0.01), "x")
    V.refuse_if_encoder_misdescribed(two(period_ratio_encoder_to_phone=2.0)[:1], "x")
    V.refuse_if_encoder_misdescribed([dict(rows[0], period_ratio_encoder_to_phone=2.0),
                                      dict(rows[1], period_ratio_encoder_to_phone=0.5)], "x")
    V.refuse_if_encoder_misdescribed([dict(rows[0], period_ratio_encoder_to_phone=2.0),
                                      dict(rows[1], period_ratio_encoder_to_phone=float("nan"))], "x")
    V.refuse_if_encoder_misdescribed([dict(rows[0], period_ratio_encoder_to_phone=2.0), dict(error="x")] , "x")
    # a swing that cannot say is SKIPPED, it does not veto: two that agree are still a refusal (PR #138 review, B3:
    # one heavily damped swing with no period used to switch the refusal off for the whole session)
    with pytest.raises(V.ValidationError, match="sample_rate_hz"):
        V.refuse_if_encoder_misdescribed(two(period_ratio_encoder_to_phone=2.0)
                                         + [dict(rows[2], period_ratio_encoder_to_phone=float("nan"))], "x")
    # the bands themselves, at each edge
    assert V.ENCODER_PERIOD_RATIO_OK == (0.80, 1.25) and V.ENCODER_ANGLE_RATIO_OK == (0.40, 2.50)
    for ratio, refused in ((0.79, True), (0.81, False), (1.24, False), (1.26, True)):
        try:
            V.refuse_if_encoder_misdescribed(two(period_ratio_encoder_to_phone=ratio), "x")
            assert not refused, ratio
        except V.ValidationError as ex:
            assert refused and "sample_rate_hz" in str(ex), ratio
    for ratio, refused in ((0.39, True), (0.41, False), (2.49, False), (2.51, True)):
        try:
            V.refuse_if_encoder_misdescribed([dict(r, release_from_rest_deg=ratio * r["release_nominal_deg"]) for r in rows], "x")
            assert not refused, ratio
        except V.ValidationError as ex:
            assert refused and "position_units" in str(ex), ratio
    with pytest.raises(V.ValidationError, match="position_units"):
        V.refuse_if_encoder_misdescribed([dict(r, release_from_rest_deg=0.045 * r["release_nominal_deg"]) for r in rows], "x")
    # a pairing shifted between 20 and 40 deg gives 0.5 and 2: both sides, and inside the band besides
    V.refuse_if_encoder_misdescribed([dict(r, release_from_rest_deg=60.0 - r["release_nominal_deg"]) for r in rows], "x")
    V.refuse_if_encoder_misdescribed([dict(r, release_nominal_deg=None) for r in rows], "x")


def test_a_swing_the_app_took_no_zero_on_is_counted_on_its_own_line(small, tmp_path, capsys):
    """M1. The phone alone moves at 0.7 rad/s shortly before the release: the replay never
    sees a still hold before a 1 rad/s departure and takes no zero. The swing is 'not
    analysed' as before (how it should count is an open owner decision), and it is counted
    and printed on its own line so that it cannot pass for a file that would not read."""
    from neuromech import phone_trial as PT
    folder = _copy_session(small, tmp_path / "s")
    tr = S.synthesize(40.0, name="synthetic-S1-trial2", phone=PT.Phone(fs_hz=60.0), l_eq_m=0.37, zeta=0.03,
                      encoder=S.EncoderErrors(noise_deg=0.02, start_s=0.5), seed=5, gyro_blip_rad_s=0.7,
                      gyro_blip_before_s=0.6)
    S.write(tr, os.path.join(folder, "phone"), glob_one(folder, "encoder", "*_002.bin"))
    assert V.main(["session", folder, "--out", str(tmp_path / "rep")]) == 1
    out = capsys.readouterr().out
    line = "1 swing(s): app took no zero pose (PF-S1-W2-A40-Q-02)"
    assert sum(ln.startswith(line) for ln in out.splitlines()) == 1 and f"**{line}.**" in out
    assert "open owner decision" in out
    rows, _ = V.analyse_session(folder)
    assert rows[1]["no_zero_pose"] is True and rows[1]["error"].startswith("NoZeroPose")
    assert "no_zero_pose" not in rows[0] and V.no_zero_line(rows[:1]) is None
    # only THAT error is "no zero pose": a file that would not read is not counted on this line
    for exc, marked in ((V.ValidationError("the encoder file would not read"), False), (V.NoZeroPose("x"), True),
                        (ValueError("x"), False)):
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(V, "analyse_trial", lambda *a, _e=exc, **k: (_ for _ in ()).throw(_e))
            failed, _ = V.analyse_session(folder)
        assert all("error" in r and (r.get("no_zero_pose") is True) is marked for r in failed)
        assert (V.no_zero_line(failed) is not None) is marked
    assert not any(v["verdict"] == "PASS" for v in V.verdicts(rows))
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "docs", "bench", "FREE_PENDULUM_ENCODER_ANALYSIS.md"), encoding="utf-8") as fh:
        doc = fh.read()
    assert "app took no zero pose" in doc and "open owner decision" in doc


def test_a_rig_log_in_the_wrong_encoding_or_delimiter_or_cut_short_is_refused_by_name(small, tmp_path, capsys):
    """LOW. UTF-16 ('Unicode Text') used to be read as cp1252 with a warning and refused as
    'column(s) missing'; so was a semicolon-delimited log. A row that stops before
    app_result was accepted, its blank app_result read as a swing."""
    with open(os.path.join(small, "rig_log.csv"), encoding="utf-8") as fh:
        text = fh.read()
    lines = text.strip().splitlines()
    lines[2] = ",".join(lines[2].split(",")[:3])                           # seq, trial_id, encoder_trial
    for name, raw, want in (("u16tab", text.replace(",", "\t").encode("utf-16"), "UTF-16"),
                            ("u16", text.encode("utf-16"), "UTF-16"),
                            ("u16le", text.encode("utf-16-le"), "UTF-16"),
                            ("semi", text.replace(",", ";").encode("utf-8"), "semicolons"),
                            ("tabs", text.replace(",", "\t").encode("utf-8"), "tabs"),
                            # decimal commas: every such row has "more fields than the header"
                            ("semi_dec", text.replace(",", ";").replace("SYNTHETIC", "40,5 deg; 1,2 kg").encode("utf-8"),
                             "semicolons"),
                            ("tabs_dec", text.replace(",", "\t").replace("SYNTHETIC", "40,5 deg").encode("utf-8"), "tabs"),
                            ("short", ("\n".join(lines) + "\n").encode("utf-8"), "line 3 stops before")):
        folder = _copy_session(small, tmp_path / name)
        with open(os.path.join(folder, "rig_log.csv"), "wb") as fh:
            fh.write(raw)
        assert V.main(["session", folder]) == 2, name
        err = capsys.readouterr().err
        assert "REFUSED" in err and want in err and "Traceback" not in err, name
        assert "cp1252" not in err and "column(s) missing" not in err and "more fields" not in err, name
    # a short row that only lacks trailing optional columns (notes) is still read
    lines = text.strip().splitlines()
    lines[2] = ",".join(lines[2].split(",")[:-1])
    folder = _copy_session(small, tmp_path / "nonotes")
    with open(os.path.join(folder, "rig_log.csv"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    assert len(V.load_session(folder)["usable"]) == 2


#: FOR THIS TEST ONLY. Not proposals, not decisions: two limits loosened far enough for a
#: clean synthetic session to pass, to show the pipeline CAN print PASS end to end. The
#: PROPOSED values (1 swing, 1 deg) are untouched, and on them the same session FAILS.
RELAXED_FOR_THE_PASS_PATH_TEST_ONLY = {"PROVISIONAL_A5_N": 3.0, "PROVISIONAL_ZERO_POSE_FALL_MAX_DEG": 5.0}


def test_the_pipeline_can_print_an_overall_pass_end_to_end(session, tmp_path, capsys, monkeypatch):
    """No row dict is patched: session folder in, summary and OVERALL line out."""
    folder = _copy_session(session[0], tmp_path / "s")
    for name, value in RELAXED_FOR_THE_PASS_PATH_TEST_ONLY.items():
        assert getattr(V, name) < value
        monkeypatch.setattr(V, name, value)
    assert V.main(["session", folder, "--out", str(tmp_path / "rep")]) == 0
    out = capsys.readouterr().out
    want = "PASS (every evaluated line, against PROPOSED limits); A6, A8 NOT EVALUATED"
    assert f"OVERALL (iphone): {want}" in out and f"**Overall, iphone: {want}**" in out
    with open(tmp_path / "rep" / "summary.md", encoding="utf-8") as fh:
        md = fh.read()
    import re
    lines = [ln for ln in md.splitlines() if re.match(r"\| (A\d\*?|L\*|Z\*) \| ", ln)]
    assert len(lines) == 11
    assert sum("**PASS**" in ln for ln in lines) == 9 and sum("NOT EVALUATED" in ln for ln in lines) == 2
    assert all("6/6 swings assessed" in ln for ln in lines if "**PASS**" in ln)
    with open(tmp_path / "rep" / "trials.csv", encoding="utf-8", newline="") as fh:
        assert [r["swing_verdict"] for r in csv.DictReader(fh)] == ["pass"] * 6
    monkeypatch.undo()
    assert V.PROVISIONAL_A5_N == 1.0 and V.PROVISIONAL_ZERO_POSE_FALL_MAX_DEG == 1.0
    assert V.main(["session", folder, "--out", str(tmp_path / "rep2")]) == 0
    assert "OVERALL (iphone): FAIL (A5, A7, Z*)" in capsys.readouterr().out


def test_the_report_and_the_doc_say_the_proposed_limits_fail_a_perfect_synthetic_sensor(session):
    md = V.summary_markdown(session[2], [session[3]])
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "docs", "bench", "FREE_PENDULUM_ENCODER_ANALYSIS.md"), encoding="utf-8") as fh:
        doc = fh.read()
    for text in (md, doc):
        assert "24 of 24" in text and "FAIL (A5, A7, Z*)" in text and "open supervisor decision" in text
    assert "0.986" in md and "0.986" in doc                                # M5: the thin margin under the scale note
    assert "up to 2 fewer" not in doc and "3 fewer" in doc


def test_a_malformed_rig_log_is_refused_or_read_and_never_a_traceback(session, tmp_path, capsys):
    """F5. Saved from Excel as ANSI with a degree sign in the notes: read as cp1252, and said
    so. An unquoted comma in the notes gives a row more fields than the header: refused."""
    ansi = _copy_session(session[0], tmp_path / "ansi")
    log = os.path.join(ansi, "rig_log.csv")
    with open(log, "rb") as fh:
        raw = fh.read()
    with open(log, "wb") as fh:
        fh.write(raw.replace(b"SYNTHETIC", b"40\xb0 ok", 1))
    S_ = V.load_session(ansi)
    assert "cp1252" in S_["log_note"] and S_["log"][0]["notes"] == "40° ok"
    assert "cp1252" in capsys.readouterr().err
    assert "cp1252" in V.summary_markdown(session[2], [dict(session[3], log_note=S_["log_note"])])
    comma = _copy_session(session[0], tmp_path / "comma")
    log = os.path.join(comma, "rig_log.csv")
    with open(log, encoding="utf-8") as fh:
        text = fh.read()
    with open(log, "w", encoding="utf-8") as fh:
        fh.write(text.replace("SYNTHETIC", "bumped, redo", 1))
    with pytest.raises(V.ValidationError, match="more fields than the header"):
        V.load_session(comma)
    assert V.main(["session", comma]) == 2
    err = capsys.readouterr().err
    assert "REFUSED" in err and "rig_log.csv" in err and "Traceback" not in err


@pytest.mark.parametrize("case", ["all_zero", "all_nan", "one_nan", "duplicate"])
def test_timestamps_that_cannot_order_the_session_do_not_verify_it(session, tmp_path, case):
    """F6. A timestamp being a number is not an order: all zero, NaN, or two trials sharing
    one. The session is paired in manifest order, unverified, exactly as with none at all."""
    folder = _copy_session(session[0], tmp_path / "s")

    def change(man):
        tr = man["trials"]
        if case == "all_zero":
            for t in tr:
                t["timestamp"] = 0
            tr.reverse()
        elif case == "all_nan":
            for t in tr:
                t["timestamp"] = float("nan")
            tr.reverse()
        elif case == "one_nan":
            tr[2]["timestamp"] = float("nan")
        else:
            tr[1]["timestamp"] = tr[0]["timestamp"]
            tr[0], tr[1] = tr[1], tr[0]

    _edit_manifest(folder, change)
    S_ = V.load_session(folder)
    assert "order_note" in S_ and S_["pairing_by"].startswith("manifest order")
    assert "UNVERIFIED" in S_["pairing_by"]


def test_a_stated_pairing_is_whole_and_consistent_or_refused(session, tmp_path):
    """F6. A trial_id on some manifest trials and not others, a phone_file on some rows and
    not others, one export named twice, and a phone_file column that contradicts the
    manifest's trial_ids: each is refused, not resolved by guessing."""
    ids = list(session[1])
    files = [os.path.basename(p["_path"]) for p in session[3]["phones"]]

    def all_ids(man):
        for t, tid in zip(man["trials"], ids):
            t["trial_id"] = tid

    def name_files(cols, rows):
        for r, f in zip(rows, files):
            r["phone_file"] = f
        return cols + ["phone_file"], rows

    part = _copy_session(session[0], tmp_path / "part")
    _edit_manifest(part, lambda man: (all_ids(man), man["trials"][5].pop("trial_id")))
    with pytest.raises(V.ValidationError, match="trial_id.*some"):
        V.load_session(part)

    some = _copy_session(session[0], tmp_path / "some")
    _edit_log(some, name_files)
    _edit_log(some, lambda cols, rows: rows[1].update(phone_file=""))
    with pytest.raises(V.ValidationError, match="filled on some rows"):
        V.load_session(some)

    twice = _copy_session(session[0], tmp_path / "twice")
    _edit_log(twice, name_files)
    _edit_log(twice, lambda cols, rows: rows[1].update(phone_file=files[0]))
    with pytest.raises(V.ValidationError, match="not one-to-one"):
        V.load_session(twice)

    both = _copy_session(session[0], tmp_path / "both")
    _edit_log(both, name_files)
    _edit_manifest(both, all_ids)
    assert V.load_session(both)["pairing_by"].startswith("phone_file")          # they agree: fine, and said
    assert "trial_id" in V.load_session(both)["pairing_by"]

    def swapped_ids(man):
        all_ids(man)
        man["trials"][0]["trial_id"], man["trials"][2]["trial_id"] = ids[2], ids[0]

    _edit_manifest(both, swapped_ids)
    with pytest.raises(V.ValidationError, match="contradict"):
        V.load_session(both)


def test_a_consistent_encoder_scale_error_is_noted_beside_the_fail(tmp_path):
    """F7. An encoder scaled x1.05 (a wrong counts-per-revolution) reads as an A3 FAIL on
    every swing. The phone's static tilt, which owes nothing to the encoder, is 5% smaller
    than the encoder's release angle at every angle: the report notes it. It gates nothing."""
    folder = str(tmp_path / "scaled")
    S.write_session(folder, conditions=("W2",), angles=(20, 40, 60), encoder_errors=S.EncoderErrors(noise_deg=0.02, scale=1.05))
    rows, sess = V.analyse_session(folder)
    assert all(r["pass_A3_gain"] is False and r["flags"] == "" for r in rows)
    note = V.encoder_scale_note(rows)
    assert note and "5" in note and "encoder" in note
    assert note in V.summary_markdown(rows, [sess])


def test_no_encoder_scale_note_on_a_session_without_one(session):
    assert V.encoder_scale_note(session[2]) is None


def test_the_swing_column_says_what_it_does_not_cover(session):
    """Every swing can read 'pass' under an overall FAIL on Z*: the column says so."""
    md = V.summary_markdown(session[2], [session[3]])
    assert "| Swings counted, phone / encoder | A1-A5 | Flags |" in md
    assert "Z*, L* and A9* are not part of it" in md
    table = [ln for ln in md.splitlines() if ln.startswith("| ") and "`PF-" in ln and ln.count("|") > 30]
    head = [ln for ln in md.splitlines() if ln.startswith("| Seq |")][0]
    assert len(table) == 6 and all(ln.count("|") == head.count("|") == 33 for ln in table)
    err = dict(session[2][0], error="ValidationError: x", flags="error")
    md = V.summary_markdown([err], [session[3]])
    (bad,) = [ln for ln in md.splitlines() if "not analysed: ValidationError" in ln]
    assert bad.count("|") == 33


# ───────────────────────── fifth review ─────────────────────────
def test_a_swing_with_no_A1_A5_verdict_is_not_assessed_for_a_stated_reason_and_is_not_counted(session):
    """F2. Nothing failed and one part of A1 to A5 has no number (the decay, at a damping
    ratio of 0.2). The swing read NOT ASSESSED with no flag and no reason, and still counted
    among the assessed. It gets a gating flag like any other, and one state."""
    j = V.judge_trial(dict(_PASSING, tau_error_pct=float("nan"), flags="radius_placeholder"))
    assert j["flags"] == "radius_placeholder;a1_a5_not_computable"
    assert j["not_assessed_because"] == "a1_a5_not_computable" and j["a1_a5_not_computed"] == "A5_tau"
    assert all(v is None for k, v in j.items() if k.startswith("pass_"))
    assert V.swing_state(j) == "not assessed" and j["swing_verdict"] == "NOT ASSESSED"
    assert "a1_a5_not_computable" in V.GATING_FLAGS and "a1_a5_not_computable" not in V.PHONE_MAY_BE_AT_FAULT_FLAGS
    # judged again (as a session does), it stays what it was
    again = V.judge_trial(dict(_PASSING, tau_error_pct=float("nan"), flags=j["flags"]))
    assert again["not_assessed_because"] == "a1_a5_not_computable" and "flags" not in again
    # a failed part still fails the swing, and a complete one is untouched
    k = V.judge_trial(dict(_PASSING, tau_error_pct=float("nan"), rmse_lagrm=99.0, flags=""))
    assert k["pass_A1_A5"] is False and "flags" not in k
    assert V.swing_state(k) == "assessed" and k["not_assessed_because"] == ""
    assert "flags" not in V.judge_trial(dict(_PASSING, flags="")) and "a1_a5_not_computed" not in k
    # in a session: the count says 5 of 6, on every line, and the table gives the reason
    rows = [dict(r) for r in session[2]]
    rows[3]["tau_error_pct"] = float("nan")
    rows[3].update(V.judge_trial(rows[3]))
    lines = V.verdicts(rows)
    assert all("5/6 swings assessed" in v["value"] for v in lines if not v["verdict"].startswith("NOT EVALUATED"))
    assert not any(v["verdict"] == "PASS" for v in lines)
    md = V.summary_markdown(rows, [session[3]])
    (cell,) = [ln for ln in md.splitlines() if rows[3]["trial_id"] in ln and ln.count("|") > 30]
    assert "| NOT ASSESSED | a1_a5_not_computable |" in cell
    # a row built by hand with no verdict and no reason is not "assessed" either
    bare = dict(session[2][0], pass_A1_A5=None)
    assert V.swing_state(bare) == "not assessed" and not V.is_assessed(bare) and V.swing_cell(bare) == "NOT ASSESSED"
    assert "5/6 swings assessed" in V.verdicts([bare] + [dict(r) for r in session[2][1:]])[0]["value"]


def _tables(md):
    """Every Markdown table of a report: lists of rows, each a list of cells (escaped pipes are not cell ends)."""
    import re
    tables, cur = [], []
    for ln in md.splitlines() + [""]:
        if ln.startswith("|"):
            cur.append(re.split(r"(?<!\\)\|", ln.strip())[1:-1])
        elif cur:
            tables.append(cur)
            cur = []
    return tables


def test_every_table_row_of_the_summary_has_its_headers_number_of_cells(session):
    """F5. `max |0.5| ms` in the A9* value cell split it in three, and the renderer dropped
    the cells that no longer fitted: the verdict. No literal pipe in a cell, anywhere."""
    rows = [dict(r) for r in session[2]]
    rows[4].update(flags="clock_alignments_disagree", clock_offset_diff_ms=-343.0, notes="a | b", app_result="x|y")
    rows[4].update(V.judge_trial(rows[4]))
    rows.append(dict(session[2][0], error="ValidationError: no file | at all", flags="error", trial_id="PF-S1-W0-A20-Q-99"))
    for md in (V.summary_markdown(session[2], [session[3]]), V.summary_markdown(rows, [session[3]])):
        tables = _tables(md)
        assert len(tables) >= 8
        for t in tables:
            assert len({len(r) for r in t}) == 1, t[0][:3]
        (crit,) = [t for t in tables if t[0][:2] == [" # ", " Criterion "]]
        a9 = [r for r in crit if r[0].strip() == "A9*"][0]
        assert len(a9) == 6 and a9[-1].strip().startswith("**") and "|" not in "".join(a9).replace("\\|", "")
    assert V._cell("a|b\nc") == "a\\|b c"

