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


def angle(t_s):
    return 40.0 * np.exp(-t_s / 8.0) * np.cos(2 * np.pi * 0.9 * t_s)


def rate(t_s, h=1e-4):
    return (angle(t_s + h) - angle(t_s - h)) / (2 * h)


def make(tmp_path, *, seed=1, dur_s=60.0, delay_ms=DELAY_MS, drift_ppm=0.0, down_extra_ms=0.0,
         base_ms=1.5, jitter_ms=4.0, n_exch=None, hme_spread_ms=0.0, polarity=1.0):
    """Swing starts at board time T0. Phone time tp and board time tb: tb = tp + OFFSET + drift."""
    rng = np.random.default_rng(seed)
    t0_board_ms = OFFSET_MS + 10_000.0

    def to_board(tp):
        return tp + OFFSET_MS + drift_ppm * 1e-6 * (tp - 10_000.0)

    enc_t = np.arange(0, dur_s, 1e-3)
    counts = np.round(angle(enc_t) * CPR / 360.0).astype(int)
    t_us = np.round((t0_board_ms + enc_t * 1000.0) * 1000.0).astype(np.int64)
    enc_path = tmp_path / "pf1204_001.csv"
    write_esp32_csv(enc_path, t_us, counts, counts_per_rev=CPR)

    tp = 10_000.0 + np.arange(0, dur_s * 1000.0, 1000.0 / 60.0)
    seen_s = (to_board(tp) - delay_ms - t0_board_ms) / 1000.0      # what the sensor shows at stamp tp
    g = polarity * rate(seen_s)
    motion = [[float(np.round(t)), 0, 0, 9.8, 0.3 * np.sin(i), float(v), 0.0] for i, (t, v) in enumerate(zip(tp, g))]

    n = int(dur_s * 50) if n_exch is None else n_exch
    send = np.round(np.linspace(10_000.0, 10_000.0 + dur_s * 1000.0, n))
    up = base_ms + rng.exponential(jitter_ms, n)
    dn = base_ms + down_extra_ms + rng.exponential(jitter_ms, n)
    rx = to_board(send + up) * 1000.0
    tx = rx + 200.0
    recv = np.round(send + up + 0.2 + dn)
    phone = {"version": 1, "phone_model": "synthetic", "encoder_file": enc_path.name, "motion": motion,
             "handler_minus_event_ms": list(3.0 + hme_spread_ms * rng.random(200)),
             "exchanges": np.c_[send, rx, tx, recv].tolist()}
    return phone, read_esp32_csv(enc_path), enc_path


def test_recovers_known_delay_with_symmetric_jitter(tmp_path):
    phone, enc, _ = make(tmp_path)
    r = D.delay_ms(phone, enc)
    assert abs(r.delay_ms - DELAY_MS) < 1.0
    assert r.bound_ms <= 2.5
    assert r.swing_axis == 1 and r.flags == []
    assert r.n_cycles > 40


def test_zero_delay_reads_zero(tmp_path):
    phone, enc, _ = make(tmp_path, delay_ms=0.0)
    assert abs(D.delay_ms(phone, enc).delay_ms) < 1.0


def test_either_mounting_polarity(tmp_path):
    phone, enc, _ = make(tmp_path, polarity=-1.0)
    assert abs(D.delay_ms(phone, enc).delay_ms - DELAY_MS) < 1.0


def test_bound_covers_the_error_with_asymmetric_path(tmp_path):
    phone, enc, _ = make(tmp_path, down_extra_ms=3.0)
    r = D.delay_ms(phone, enc)
    err = abs(r.delay_ms - DELAY_MS)
    assert err > 0.8, "a 3 ms one-way asymmetry must show as a bias (else the test proves nothing)"
    assert err <= r.bound_ms + 1.0


def test_clock_drift_is_fitted(tmp_path):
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


def test_fast_decaying_swing_is_not_biased(tmp_path, monkeypatch):
    """A swing that dies in a few cycles. An un-normalised cross-correlation reads such a
    swing several milliseconds early; this pins the normalisation."""
    monkeypatch.setattr(sys.modules[__name__], "angle",
                        lambda t: 40.0 * np.exp(-t / 2.0) * np.cos(2 * np.pi * 0.9 * t))
    phone, enc, _ = make(tmp_path, dur_s=12.0)
    assert abs(D.delay_ms(phone, enc).delay_ms - DELAY_MS) < 1.0
