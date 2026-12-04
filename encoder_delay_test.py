"""Phone sensor delay against the pendulum fixture's encoder.

A page served by the fixture's board records the phone's motion sensor (time stamps on the
page's `performance` timeline) and, in the same page, exchanges time stamps with the board.
The exchanges put the phone's timeline on the board's clock; the delay is then the lag of the
phone's swing-axis rate behind the encoder's rate.

The error of the clock offset cannot exceed half the shortest round trip, so that half is
returned with every delay as its bound. Design:
docs/plans/2026-12-04-001-design-encoder-pendulum-fixture-hardware.md, section 6.

    python encoder_delay_test.py <phone.json> <encoder.csv> [--out DIR]
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from dataclasses import dataclass, field

import numpy as np
from scipy.signal import butter, filtfilt

MIN_EXCHANGES = 50
#: Share of exchanges, shortest round trip first, used for the offset.
BEST_FRACTION = 0.05
MIN_BEST = 10
#: Drift is fitted only when the chosen exchanges span at least this long.
MIN_DRIFT_SPAN_S = 10.0
MAX_LAG_MS = 300
LOWPASS_HZ = 6.0
GRID_HZ = 1000.0
#: `performance.now() - event.timeStamp` should be one constant; a wider band is flagged.
TIMELINE_SPREAD_LIMIT_MS = 5.0


class DelayTestError(RuntimeError):
    pass


@dataclass
class ClockFit:
    """board_ms = phone_ms + offset_ms + drift_ppm * 1e-6 * (phone_ms - t_ref_ms)"""
    offset_ms: float
    drift_ppm: float
    bound_ms: float
    n_used: int
    rtt_min_ms: float
    t_ref_ms: float = 0.0

    def to_board_ms(self, phone_ms):
        phone_ms = np.asarray(phone_ms, float)
        return phone_ms + self.offset_ms + self.drift_ppm * 1e-6 * (phone_ms - self.t_ref_ms)


@dataclass
class DelayResult:
    delay_ms: float          # positive: the phone's time stamps are late against the encoder
    bound_ms: float          # the clock offset cannot be wrong by more than this
    lag_ms: float            # phone timeline minus board clock, before the offset is applied
    clock: ClockFit
    swing_axis: int          # 0, 1, 2: which rotation-rate column carried the swing
    n_cycles: float
    flags: list = field(default_factory=list)


def clock_offset(exchanges) -> ClockFit:
    """`exchanges`: rows of [t_send_ms, board_rx_us, board_tx_us, t_recv_ms]."""
    x = np.asarray(exchanges, float)
    if x.ndim != 2 or x.shape[1] != 4 or len(x) < MIN_EXCHANGES:
        raise DelayTestError(f"{0 if x.ndim != 2 else len(x)} clock exchanges; at least {MIN_EXCHANGES} "
                             f"rows of [t_send_ms, board_rx_us, board_tx_us, t_recv_ms] are needed")
    send, rx, tx, recv = x.T
    rtt = (recv - send) - (tx - rx) / 1000.0
    ok = np.isfinite(rtt) & (rtt >= 0)
    if ok.sum() < MIN_EXCHANGES:
        raise DelayTestError(f"only {int(ok.sum())} clock exchanges have a valid round trip")
    send, rx, tx, recv, rtt = send[ok], rx[ok], tx[ok], recv[ok], rtt[ok]
    mid_phone = (send + recv) / 2.0
    offset = (rx + tx) / 2000.0 - mid_phone
    n = max(MIN_BEST, int(round(BEST_FRACTION * len(rtt))))
    best = np.argsort(rtt, kind="stable")[:n]
    t_ref = float(np.median(mid_phone[best]))
    drift = 0.0
    if np.ptp(mid_phone[best]) >= MIN_DRIFT_SPAN_S * 1000.0:
        drift = float(np.polyfit(mid_phone[best] - t_ref, offset[best], 1)[0])
    resid = offset[best] - drift * (mid_phone[best] - t_ref)
    return ClockFit(offset_ms=float(np.median(resid)), drift_ppm=drift * 1e6, bound_ms=float(rtt.min()) / 2.0,
                    n_used=int(n), rtt_min_ms=float(rtt.min()), t_ref_ms=t_ref)


def _lowpass(y, fs_hz):
    b, a = butter(2, LOWPASS_HZ / (fs_hz / 2.0))
    return filtfilt(b, a, y)


def delay_ms(phone: dict, encoder) -> DelayResult:
    """`phone`: the page's JSON for one swing. `encoder`: the `EncoderTrace` of the same
    recording from `encoder_esp32_csv.read_esp32_csv` (its `meta["t0_us"]` is board time)."""
    clock = clock_offset(phone.get("exchanges", []))
    m = np.asarray(phone.get("motion", []), float)
    if m.ndim != 2 or m.shape[1] < 7 or len(m) < 100:
        raise DelayTestError("the phone file has fewer than 100 motion samples")
    if "t0_us" not in encoder.meta:
        raise DelayTestError("the encoder trace carries no board time (meta['t0_us']); read it with esp32_csv")
    flags = []
    hme = np.asarray(phone.get("handler_minus_event_ms", []), float)
    if len(hme) and np.percentile(hme, 99) - np.percentile(hme, 1) > TIMELINE_SPREAD_LIMIT_MS:
        flags.append("timeline_spread")
    rates = m[:, 4:7]
    axis = int(np.argmax(rates.var(axis=0)))
    phone_board_ms = clock.to_board_ms(m[:, 0])
    enc_ms = encoder.meta["t0_us"] / 1000.0 + np.asarray(encoder.t_s, float) * 1000.0
    lo = max(phone_board_ms[0], enc_ms[0]) + MAX_LAG_MS
    hi = min(phone_board_ms[-1], enc_ms[-1]) - MAX_LAG_MS
    if hi - lo < 3000.0:
        raise DelayTestError("phone and encoder recordings overlap by less than 3 s on the board clock: "
                             "wrong encoder file for this phone file?")
    step = 1000.0 / GRID_HZ
    grid = np.arange(lo, hi, step)
    wide = np.arange(lo - MAX_LAG_MS, hi + MAX_LAG_MS, step)
    enc_angle = np.interp(wide, enc_ms, np.asarray(encoder.angle_deg, float))
    enc_rate = _lowpass(np.gradient(enc_angle, step / 1000.0), GRID_HZ)
    ph_rate = _lowpass(np.interp(wide, phone_board_ms, rates[:, axis]), GRID_HZ)
    k0 = int(round(MAX_LAG_MS / step))
    e = enc_rate[k0:k0 + len(grid)]
    e = e - e.mean()
    lags = np.arange(-k0, k0 + 1)
    corr = np.empty(len(lags))
    for i, k in enumerate(lags):
        p = ph_rate[k0 + k:k0 + k + len(grid)]
        p = p - p.mean()
        # Normalised per lag. A swing decays, so an un-normalised product is larger for the
        # earlier (bigger) part of the phone trace and pulls the peak early by several ms.
        corr[i] = np.dot(e, p) / (np.linalg.norm(p) or 1.0)
    corr = np.abs(corr)                      # either mounting polarity
    i = int(np.argmax(corr))
    if i in (0, len(lags) - 1):
        raise DelayTestError(f"no correlation peak within +/-{MAX_LAG_MS} ms: the files do not match, "
                             f"or the clock exchange is wrong")
    a, b, c = corr[i - 1], corr[i], corr[i + 1]
    delay = (lags[i] + 0.5 * (a - c) / (a - 2 * b + c)) * step
    mid = enc_angle[k0:k0 + len(grid)] - np.mean(enc_angle)
    n_cycles = float(np.sum(np.diff(np.signbit(mid).astype(int)) != 0)) / 2.0
    mid_phone_ms = float(np.median(m[:, 0]))
    raw_offset = float(clock.to_board_ms(mid_phone_ms) - mid_phone_ms)
    return DelayResult(delay_ms=float(delay), bound_ms=clock.bound_ms, lag_ms=float(delay - raw_offset),
                       clock=clock, swing_axis=axis, n_cycles=n_cycles, flags=flags)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("phone_json")
    ap.add_argument("encoder_csv")
    ap.add_argument("--out", help="folder for delay.csv (appended)")
    x = ap.parse_args(argv)
    from encoder_esp32_csv import read_esp32_csv
    with open(x.phone_json, encoding="utf-8") as f:
        phone = json.load(f)
    try:
        r = delay_ms(phone, read_esp32_csv(x.encoder_csv))
    except (DelayTestError, RuntimeError) as ex:
        print(f"REFUSED: {ex}")
        return 2
    row = {"phone_file": os.path.basename(x.phone_json), "encoder_file": os.path.basename(x.encoder_csv),
           "phone_model": phone.get("phone_model", ""), "delay_ms": round(r.delay_ms, 2),
           "bound_ms": round(r.bound_ms, 2), "rtt_min_ms": round(r.clock.rtt_min_ms, 2),
           "drift_ppm": round(r.clock.drift_ppm, 1), "exchanges_used": r.clock.n_used,
           "n_cycles": r.n_cycles, "swing_axis": r.swing_axis, "flags": ";".join(r.flags)}
    print(f"delay {row['delay_ms']:+.2f} ms, offset bound +/-{row['bound_ms']:.2f} ms "
          f"(shortest round trip {row['rtt_min_ms']:.2f} ms, {row['exchanges_used']} exchanges used)"
          + (f"  FLAGS: {row['flags']}" if row["flags"] else ""))
    if x.out:
        os.makedirs(x.out, exist_ok=True)
        path = os.path.join(x.out, "delay.csv")
        new = not os.path.exists(path)
        with open(path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(row))
            if new:
                w.writeheader()
            w.writerow(row)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
