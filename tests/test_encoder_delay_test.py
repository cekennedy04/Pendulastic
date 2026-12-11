"""Phone delay against the fixture encoder, on synthetic swings with a known delay."""
import json
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import encoder_delay_test as D  # noqa: E402
from encoder_esp32_csv import read_esp32_csv, write_esp32_csv  # noqa: E402

CPR = 8000
OFFSET_MS = 1_234_567.0     # board clock minus phone clock
DELAY_MS = 23.0
SWING_HZ = 0.9              # the 390 mm arm; also run at 1.25, a shorter, faster pendulum


def angle(t_s):
    return 40.0 * np.exp(-t_s / 8.0) * np.cos(2 * np.pi * SWING_HZ * t_s)


@pytest.fixture(params=[0.9, 1.25])
def both_arms(request, monkeypatch):
    """Run the test at each arm's swing rate."""
    monkeypatch.setattr(sys.modules[__name__], "SWING_HZ", request.param)


def rate(t_s, h=1e-4):
    return (angle(t_s + h) - angle(t_s - h)) / (2 * h)


def make(tmp_path, *, seed=1, dur_s=60.0, delay_ms=DELAY_MS, drift_ppm=0.0, down_extra_ms=0.0,
         base_ms=1.5, jitter_ms=4.0, n_exch=None, hme_spread_ms=0.0, polarity=1.0, up_ms=None, down_ms=None,
         noise_dps=0.0, exch_from_s=0.0, exch_to_s=None, clock_error_ms=0.0, hold_s=2.0):
    """`up_ms` / `down_ms`: callables (rng, n) -> one-way times, replacing base + exponential jitter.
    `clock_error_ms`: added to the board stamps of the exchanges only (a wrong clock exchange)."""
    rng = np.random.default_rng(seed)
    swing_angle = angle                       # the module's swing, started after a still hold

    def held(t_s):
        t_s = np.asarray(t_s, float)
        return np.where(t_s < hold_s, swing_angle(0.0), swing_angle(np.maximum(t_s - hold_s, 0.0)))

    def held_rate(t_s, h=1e-4):
        return (held(np.asarray(t_s) + h) - held(np.asarray(t_s) - h)) / (2 * h)
    t0_board_ms = OFFSET_MS + 10_000.0

    def to_board(tp):
        return tp + OFFSET_MS + drift_ppm * 1e-6 * (tp - 10_000.0)

    enc_t = np.arange(0, dur_s, 1e-3)
    counts = np.round(held(enc_t) * CPR / 360.0).astype(int)
    t_us = np.round((t0_board_ms + enc_t * 1000.0) * 1000.0).astype(np.int64)
    enc_path = tmp_path / "pf1204_001.csv"
    write_esp32_csv(enc_path, t_us, counts, counts_per_rev=CPR)

    tp = 10_000.0 + np.arange(0, dur_s * 1000.0, 1000.0 / 60.0)
    seen_s = (to_board(tp) - delay_ms - t0_board_ms) / 1000.0      # what the sensor shows at stamp tp
    g = polarity * held_rate(seen_s) + noise_dps * rng.standard_normal(len(tp))
    motion = [[float(np.round(t)), 0, 0, 9.8, 0.3 * np.sin(i), float(v), 0.0] for i, (t, v) in enumerate(zip(tp, g))]

    n = int(dur_s * 50) if n_exch is None else n_exch
    exch_to_s = dur_s if exch_to_s is None else exch_to_s
    send = np.round(np.linspace(10_000.0 + exch_from_s * 1000.0, 10_000.0 + exch_to_s * 1000.0, n))
    up = base_ms + rng.exponential(jitter_ms, n) if up_ms is None else up_ms(rng, n)
    dn = base_ms + down_extra_ms + rng.exponential(jitter_ms, n) if down_ms is None else down_ms(rng, n)
    rx = (to_board(send + up) + clock_error_ms) * 1000.0
    tx = rx + 200.0
    recv = np.round(send + up + 0.2 + dn)
    phone = {"version": 1, "phone_model": "synthetic", "encoder_file": enc_path.name, "motion": motion,
             "handler_minus_event_ms": list(3.0 + hme_spread_ms * rng.random(len(motion))),
             "exchanges": np.c_[send, rx, tx, recv].tolist()}
    return phone, read_esp32_csv(enc_path), enc_path


def test_recovers_known_delay_with_symmetric_jitter(tmp_path, both_arms):
    phone, enc, _ = make(tmp_path)
    r = D.delay_ms(phone, enc)
    assert abs(r.delay_ms - DELAY_MS) < 1.0
    assert r.bound_ms <= 2.5
    assert r.swing_axis == 1 and r.flags == []
    assert r.n_cycles > 40


def test_zero_delay_reads_zero(tmp_path):
    phone, enc, _ = make(tmp_path, delay_ms=0.0)
    assert abs(D.delay_ms(phone, enc).delay_ms) < 1.0


def test_either_mounting_polarity(tmp_path, both_arms):
    phone, enc, _ = make(tmp_path, polarity=-1.0)
    assert abs(D.delay_ms(phone, enc).delay_ms - DELAY_MS) < 1.0


def test_bound_covers_the_error_with_asymmetric_path(tmp_path):
    phone, enc, _ = make(tmp_path, down_extra_ms=3.0)
    r = D.delay_ms(phone, enc)
    err = abs(r.delay_ms - DELAY_MS)
    assert err > 0.8, "a 3 ms one-way asymmetry must show as a bias (else the test proves nothing)"
    assert err <= r.bound_ms


def test_clock_drift_is_fitted(tmp_path, both_arms):
    phone, enc, _ = make(tmp_path, drift_ppm=80.0)
    r = D.delay_ms(phone, enc)
    assert abs(r.clock.drift_ppm - 80.0) < 10.0
    assert abs(r.delay_ms - DELAY_MS) < 1.0


def test_fewer_than_50_exchanges_is_refused(tmp_path):
    phone, enc, _ = make(tmp_path, n_exch=30)
    with pytest.raises(D.DelayTestError, match="50"):
        D.delay_ms(phone, enc)


def test_reports_bound_when_every_exchange_is_slow(tmp_path):
    phone, enc, _ = make(tmp_path, base_ms=20.0, jitter_ms=0.5)
    r = D.delay_ms(phone, enc)
    assert 19.5 <= r.bound_ms <= 21.5
    assert abs(r.delay_ms - DELAY_MS) <= r.bound_ms


def test_handler_minus_event_spread_over_5_ms_is_flagged(tmp_path):
    phone, enc, _ = make(tmp_path, hme_spread_ms=12.0)
    assert "timeline_spread" in D.delay_ms(phone, enc).flags


def test_wrong_encoder_file_is_refused(tmp_path):
    phone, enc, _ = make(tmp_path)
    enc.meta["t0_us"] += 500_000_000          # a recording from minutes later
    with pytest.raises(D.DelayTestError, match="overlap"):
        D.delay_ms(phone, enc)


def test_cli_writes_one_row(tmp_path, capsys):
    phone, _, enc_path = make(tmp_path)
    pj = tmp_path / "phone.json"
    pj.write_text(json.dumps(phone))
    assert D.main([str(pj), str(enc_path), "--out", str(tmp_path / "report")]) == 0
    assert "delay +2" in capsys.readouterr().out
    rows = (tmp_path / "report" / "delay.csv").read_text().strip().splitlines()
    assert len(rows) == 2 and rows[0].startswith("phone_file,")


def test_fast_decaying_swing_is_not_biased(tmp_path, monkeypatch, both_arms):
    """A swing that dies in a few cycles. An un-normalised cross-correlation reads such a
    swing several milliseconds early; this pins the normalisation."""
    monkeypatch.setattr(sys.modules[__name__], "angle",
                        lambda t: 40.0 * np.exp(-t / 2.0) * np.cos(2 * np.pi * SWING_HZ * t))
    phone, enc, _ = make(tmp_path, dur_s=12.0)
    assert abs(D.delay_ms(phone, enc).delay_ms - DELAY_MS) < 1.0


# ── found in independent review, 2026-12-04: the bound must hold, and bad input must be refused ──
def test_bound_holds_when_a_few_fast_replies_hide_among_slow_ones(tmp_path):
    """Uplink 1 ms; downlink 17 ms + jitter except 40 replies at 1 ms. Taking the median of
    the shortest round trips and quoting half the shortest was wrong by 7.9 ms against a
    quoted 1.0 ms."""
    def down(rng, n):
        d = 17.0 + rng.exponential(4.0, n)
        d[rng.choice(n, 40, replace=False)] = 1.0
        return d
    phone, enc, _ = make(tmp_path, up_ms=lambda rng, n: np.full(n, 1.0), down_ms=down)
    r = D.delay_ms(phone, enc)
    assert abs(r.delay_ms - DELAY_MS) <= r.bound_ms
    assert r.bound_ms < 3.0


def test_bound_holds_with_few_exchanges_and_always_slow_replies(tmp_path):
    phone, enc, _ = make(tmp_path, n_exch=60, up_ms=lambda rng, n: np.full(n, 1.0),
                         down_ms=lambda rng, n: 17.0 + rng.exponential(4.0, n))
    r = D.delay_ms(phone, enc)
    assert abs(r.delay_ms - DELAY_MS) > 5.0, "the bias must be real for this test to mean anything"
    assert abs(r.delay_ms - DELAY_MS) <= r.bound_ms


@pytest.mark.parametrize("seed", range(6))
def test_bound_holds_with_uneven_jitter_and_drift(tmp_path, seed):
    phone, enc, _ = make(tmp_path, seed=seed, drift_ppm=-60.0, up_ms=lambda rng, n: 1.0 + rng.exponential(2.0, n),
                         down_ms=lambda rng, n: 2.5 + rng.exponential(8.0, n))
    r = D.delay_ms(phone, enc)
    assert abs(r.delay_ms - DELAY_MS) <= r.bound_ms


def test_bound_widens_when_exchanges_cover_only_the_start(tmp_path):
    whole = D.delay_ms(*make(tmp_path, drift_ppm=80.0)[:2])
    phone, enc, _ = make(tmp_path, drift_ppm=80.0, exch_to_s=6.0, n_exch=300)
    part = D.delay_ms(phone, enc)
    assert part.bound_ms > 2 * whole.bound_ms
    assert abs(part.delay_ms - DELAY_MS) <= part.bound_ms + 1.0     # + the lag estimate's own error


def test_inconsistent_exchanges_are_refused(tmp_path):
    phone, enc, _ = make(tmp_path)
    x = np.asarray(phone["exchanges"])
    x[len(x) // 2:, 1:3] += 50_000.0            # the board clock jumps 50 ms half way
    phone["exchanges"] = x.tolist()
    with pytest.raises(D.DelayTestError, match="steady clock"):
        D.delay_ms(phone, enc)


@pytest.mark.parametrize("wrong_ms", [290.0, 400.0, 5000.0, -400.0])
def test_a_wrong_clock_is_refused_not_answered(tmp_path, wrong_ms):
    phone, enc, _ = make(tmp_path, clock_error_ms=wrong_ms)
    with pytest.raises(D.DelayTestError):
        D.delay_ms(phone, enc)


def test_noise_instead_of_a_swing_is_refused(tmp_path):
    phone, enc, _ = make(tmp_path)
    rng = np.random.default_rng(0)
    for row in phone["motion"]:
        row[5] = float(rng.standard_normal() * 30.0)
    with pytest.raises(D.DelayTestError, match="does not follow"):
        D.delay_ms(phone, enc)


def test_small_swing_in_heavy_noise_is_refused(tmp_path, monkeypatch, both_arms):
    monkeypatch.setattr(sys.modules[__name__], "angle",
                        lambda t: 3.0 * np.exp(-t / 8.0) * np.cos(2 * np.pi * SWING_HZ * t))
    phone, enc, _ = make(tmp_path, noise_dps=20.0)
    with pytest.raises(D.DelayTestError, match="does not follow"):
        D.delay_ms(phone, enc)


def test_ordinary_gyro_noise_costs_under_a_millisecond(tmp_path, both_arms):
    phone, enc, _ = make(tmp_path, noise_dps=2.0)
    assert abs(D.delay_ms(phone, enc).delay_ms - DELAY_MS) < 1.0


def test_fast_swing_with_two_equal_peaks_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "angle",
                        lambda t: 20.0 * np.exp(-t / 8.0) * np.cos(2 * np.pi * 2.5 * t))
    phone, enc, _ = make(tmp_path)
    with pytest.raises(D.DelayTestError, match="almost equally"):
        D.delay_ms(phone, enc)


def test_polarity_and_correlation_are_reported(tmp_path):
    a = D.delay_ms(*make(tmp_path)[:2])
    b = D.delay_ms(*make(tmp_path, polarity=-1.0)[:2])
    assert (a.polarity, b.polarity) == (1, -1) and a.corr > 0.99


def test_cli_refuses_the_wrong_encoder_file_by_name(tmp_path, capsys):
    phone, _, enc_path = make(tmp_path)
    phone["encoder_file"] = "pf1204_009.csv"
    pj = tmp_path / "phone.json"
    pj.write_text(json.dumps(phone))
    assert D.main([str(pj), str(enc_path)]) == 2
    assert "pf1204_009.csv" in capsys.readouterr().out


def test_recording_that_starts_mid_swing_is_flagged(tmp_path):
    phone, enc, _ = make(tmp_path, hold_s=0.0)
    r = D.delay_ms(phone, enc)
    assert "release_not_recorded" in r.flags and abs(r.delay_ms - DELAY_MS) < 1.0


# ---------------------------------------------------------------- any phone, any browser

def test_a_coarse_browser_clock_widens_the_bound_and_is_flagged(tmp_path):
    phone, enc, _ = make(tmp_path)
    fine = D.delay_ms(phone, enc)
    phone["clock_step_ms"] = 4.0
    coarse = D.delay_ms(phone, enc)
    assert "coarse_clock" in coarse.flags and "coarse_clock" not in fine.flags
    assert coarse.bound_ms > fine.bound_ms + 2.0 and abs(coarse.delay_ms - DELAY_MS) < coarse.bound_ms


def test_a_clock_rounded_to_100_ms_is_refused(tmp_path):
    phone, enc, _ = make(tmp_path)
    phone["clock_step_ms"] = 100.0
    with pytest.raises(D.DelayTestError, match="steps of 100 ms"):
        D.delay_ms(phone, enc)


def test_a_phone_without_rotation_rate_is_refused_in_plain_words(tmp_path):
    phone, enc, _ = make(tmp_path)
    phone["motion"] = [[r[0], r[1], r[2], r[3], None, None, None] for r in phone["motion"]]
    with pytest.raises(D.DelayTestError, match="no rotation rate"):
        D.delay_ms(phone, enc)


def test_a_few_empty_rotation_samples_are_dropped(tmp_path):
    phone, enc, _ = make(tmp_path)
    for k in range(0, 200, 7):
        phone["motion"][k][4:7] = [None, None, None]
    assert abs(D.delay_ms(phone, enc).delay_ms - DELAY_MS) < 1.5


def test_event_stamps_on_another_clock_fall_back_to_arrival_time(tmp_path):
    """Some browsers stamp motion events with the time of day, not the page's clock. The page
    also notes when each event reached it; that is used, and the result says so."""
    phone, enc, _ = make(tmp_path)
    epoch = 1.8e12
    arrival_lag = 3.0
    phone["handler_minus_event_ms"] = [arrival_lag - epoch] * len(phone["motion"])
    phone["motion"] = [[r[0] + epoch] + r[1:] for r in phone["motion"]]
    r = D.delay_ms(phone, enc)
    assert "event_time_not_page_clock" in r.flags
    assert abs(r.delay_ms - (DELAY_MS + arrival_lag)) < 1.5      # arrival is later than the sensor's own stamp


def test_slow_motion_samples_are_flagged_and_very_slow_ones_refused(tmp_path):
    phone, enc, _ = make(tmp_path)
    phone["motion"] = phone["motion"][::2]                        # 30 a second
    assert "slow_motion_rate" in D.delay_ms(phone, enc).flags
    phone["motion"] = phone["motion"][::3]                        # 10 a second
    with pytest.raises(D.DelayTestError, match="only every 100 ms"):
        D.delay_ms(phone, enc)


def test_board_health_is_carried_into_the_flags(tmp_path):
    phone, enc, _ = make(tmp_path)
    enc.meta["missed_samples"], enc.meta["invalid_transitions"] = 2, 1
    flags = D.delay_ms(phone, enc).flags
    assert "encoder_missed_samples" in flags and "encoder_signal_errors" in flags


# ---------------------------------------------------------------- review 2: boards without a crystal, odd stamps

@pytest.mark.parametrize("ppm", [3000.0, -5000.0, 10000.0, -20000.0])
def test_a_board_clock_far_off_still_gives_a_true_bound(tmp_path, ppm):
    """An Uno R3 or Mega runs on a ceramic resonator (about 0.5 % off), a Nano Every or Uno R4
    on an internal oscillator (1 to 2 %). The delay must come out right, and be flagged."""
    phone, enc, _ = make(tmp_path, drift_ppm=ppm)
    r = D.delay_ms(phone, enc)
    assert abs(r.clock.drift_ppm - ppm) < 30.0
    assert abs(r.delay_ms - DELAY_MS) <= max(1.0, r.bound_ms) and r.bound_ms <= 3.0
    assert "board_clock_off" in r.flags


def test_a_crystal_board_is_not_flagged(tmp_path):
    assert "board_clock_off" not in D.delay_ms(*make(tmp_path, drift_ppm=80.0)[:2]).flags


def test_a_clock_rate_past_the_limit_is_refused_not_bounded(tmp_path):
    phone, enc, _ = make(tmp_path, drift_ppm=45000.0)
    with pytest.raises(D.DelayTestError, match="3 %"):
        D.delay_ms(phone, enc)


def test_too_few_exchanges_to_pin_the_rate_is_refused(tmp_path, monkeypatch):
    """If the rate limit is what holds the answer in, the bound would be the limit's, not the data's."""
    monkeypatch.setattr(D, "MAX_DRIFT_PPM", 100.0)
    phone, enc, _ = make(tmp_path, exch_to_s=2.0, n_exch=60, jitter_ms=8.0)
    with pytest.raises(D.DelayTestError, match="pin the rate down"):
        D.clock_offset(phone["exchanges"])


def test_a_page_that_could_not_measure_its_clock_is_refused(tmp_path):
    phone, enc, _ = make(tmp_path)
    phone["version"] = 2
    for missing in (None, 0):
        phone["clock_step_ms"] = missing
        with pytest.raises(D.DelayTestError, match="could not see this browser's clock move"):
            D.delay_ms(phone, enc)
    del phone["clock_step_ms"]
    with pytest.raises(D.DelayTestError, match="could not see"):
        D.delay_ms(phone, enc)
    phone["clock_step_ms"] = 1.0
    assert abs(D.delay_ms(phone, enc).delay_ms - DELAY_MS) < 1.0


def test_a_constant_event_stamp_offset_is_flagged(tmp_path):
    """If events are stamped 30 ms early on the page's clock the delay reads 30 ms short. The
    page cannot tell that from a slow page, so the figure is flagged, not corrected."""
    phone, enc, _ = make(tmp_path)
    n = len(phone["motion"])
    phone["handler_minus_event_ms"] = [3.0] * n
    assert D.delay_ms(phone, enc).flags == []
    phone["handler_minus_event_ms"] = [33.0] * n
    assert "event_stamp_offset" in D.delay_ms(phone, enc).flags


@pytest.mark.parametrize("lag", [-40.0, 400.0])
def test_event_stamps_a_little_off_the_page_clock_fall_back_to_arrival(tmp_path, lag):
    """An event cannot reach the page before it happened, nor wait 0.4 s in an idle page: the
    stamps are on a clock shifted from the page's, and the arrival times are used instead."""
    phone, enc, _ = make(tmp_path)
    phone["motion"] = [[r[0] - lag] + r[1:] for r in phone["motion"]]
    phone["handler_minus_event_ms"] = [lag] * len(phone["motion"])
    r = D.delay_ms(phone, enc)
    assert "event_time_not_page_clock" in r.flags and abs(r.delay_ms - DELAY_MS) < 1.5


def test_a_delay_below_zero_beyond_the_bound_is_flagged(tmp_path):
    phone, enc, _ = make(tmp_path, delay_ms=-15.0)
    r = D.delay_ms(phone, enc)
    assert "negative_delay" in r.flags and r.delay_ms + r.bound_ms < 0
    assert "negative_delay" not in D.delay_ms(*make(tmp_path, delay_ms=0.0)[:2]).flags


def test_unknown_board_health_is_flagged(tmp_path):
    phone, _, path = make(tmp_path)
    t = path.read_text().replace("t_us,count", "# missed_samples=unknown\n# invalid_transitions=unknown\nt_us,count", 1)
    path.write_text(t, newline="\n")
    assert "encoder_health_unknown" in D.delay_ms(phone, read_esp32_csv(path, allow_signal_errors=True)).flags


def test_an_unstamped_or_unchecked_event_stream_says_so(tmp_path):
    phone, enc, _ = make(tmp_path)
    phone["events_without_stamp"] = 12
    assert "event_time_not_page_clock" in D.delay_ms(phone, enc).flags
    phone["events_without_stamp"] = 0
    phone["handler_minus_event_ms"] = phone["handler_minus_event_ms"][:200]
    assert D.delay_ms(phone, enc).flags == ["event_stamp_unchecked"]


def test_a_short_recording_on_a_crystal_board_is_not_called_off(tmp_path):
    """Over 8 s the fitted rate is loose by hundreds of ppm; that is not a board clock fault."""
    phone, enc, _ = make(tmp_path, dur_s=8.0, drift_ppm=40.0, jitter_ms=6.0, n_exch=120)
    assert "board_clock_off" not in D.delay_ms(phone, enc).flags
