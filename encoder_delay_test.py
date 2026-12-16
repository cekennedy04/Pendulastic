"""Phone sensor delay against the pendulum fixture's encoder.

A page served by the fixture's board records the phone's motion sensor (time stamps on the
page's `performance` timeline) and, in the same page, exchanges time stamps with the board.
The exchanges put the phone's timeline on the board's clock; the delay is then the lag of the
phone's swing-axis rate behind the encoder's rate.

The bound that comes with every delay. A request cannot reach the board before the phone sent
it, and a reply cannot reach the phone before the board sent it. So each exchange confines the
clock offset to an interval, however uneven the two directions are. Every exchange must hold at
once for one steady clock (an offset and a constant rate difference), which leaves a small
range of possible offsets: its middle is the estimate and its half-width is `bound_ms`. The
bound assumes only that, plus `ROUNDING_MS` for the browser rounding its clock. It is not a
statistical interval and it does not shrink by averaging.

Design: docs/plans/2026-12-04-001-design-encoder-pendulum-fixture-hardware.md, section 6.

    python encoder_delay_test.py <phone.json> <encoder.csv> [--out DIR]
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import linprog
from scipy.signal import butter, filtfilt

MIN_EXCHANGES = 50
#: Browsers round `performance.now()` (Safari to 1 ms). Each phone stamp may be off by this much.
#: The page measures its own clock's step and sends it; the larger of the two is used.
ROUNDING_MS = 1.0
#: Above this the page clock is too coarse to be worth a figure (some privacy modes round to 100 ms).
MAX_CLOCK_STEP_MS = 20.0
#: Motion samples slower than this cannot follow a swing through the 6 Hz filter.
MAX_MOTION_INTERVAL_MS = 60.0
SLOW_MOTION_INTERVAL_MS = 25.0
#: A pause in the phone's motion longer than this many usual intervals (and than MIN_GAP_MS) means
#: the events stopped: the screen locked, or the page went to the background. Nothing can say what
#: the arm did then, so such a recording is refused rather than bridged.
#: The floor is well above a browser's own hiccups (two or three missed events, a ~70 ms stall)
#: and well below a screen lock, which lasts seconds. Review 2026-12-14.
GAP_FACTOR = 3.0
MIN_GAP_MS = 250.0
#: `performance.now() - event.timeStamp` is how long an event waited before the page saw it:
#: a few ms, never negative. Later than OTHER_TIMELINE_MS, or earlier than the clock's rounding
#: allows, means the browser stamps motion events on some other clock; the time the page
#: received each event is used instead (and the figure is flagged as a different quantity).
#: Between EVENT_LAG_FLAG_MS and that, the stamp may carry a constant offset that would pass
#: straight into the delay, so the figure is flagged.
OTHER_TIMELINE_MS = 100.0
EVENT_LAG_FLAG_MS = 5.0
#: The two clocks' rates are taken to differ by less than this. A phone's clock is good to a
#: few tens of ppm; a board without a crystal (Uno R3, Mega: ceramic resonator; Nano Every,
#: Uno R4: internal oscillator) can be 0.5 to 2 % off, so the limit is 3 %.
MAX_DRIFT_PPM = 30000.0
#: Above this the board is not crystal-timed; the delay still holds, the file's times are flagged.
BOARD_CLOCK_FLAG_PPM = 1000.0
#: Lags searched, phone behind encoder. A real delay is not negative; the margin below zero
#: is for the clock bound. Peaks of a swing repeat every half period, so the window is short.
LAG_MIN_MS, LAG_MAX_MS = -50, 250
#: The phone's rate must follow the encoder's at least this well, or no delay is given.
MIN_CORR = 0.9
#: A second peak this close in height to the best one makes the answer ambiguous.
AMBIGUOUS_RATIO = 0.9
#: A swing repeats, so a clock wrong by a whole number of half periods correlates as well as
#: the right one. The start of motion does not repeat: after the delay is applied the phone and
#: the encoder must start moving within this of each other.
ONSET_TOL_MS = 150.0
ONSET_LEVEL = 0.2            # fraction of the peak rate that counts as "moving"
LOWPASS_HZ = 6.0
GRID_HZ = 1000.0
#: `performance.now() - event.timeStamp` should be one constant; a wider band is flagged.
TIMELINE_SPREAD_LIMIT_MS = 5.0


def motion_gap(t_ms) -> tuple[float, float]:
    """(the longest pause between motion samples, ms; where it starts, ms from the first sample)."""
    d = np.diff(np.asarray(t_ms, float))
    if len(d) == 0:
        return 0.0, 0.0
    i = int(np.argmax(d))
    return float(d[i]), float(t_ms[i] - t_ms[0])


def gap_problem(t_ms) -> str | None:
    """Why these motion times cannot be used as one unbroken recording, or None."""
    d = np.diff(np.asarray(t_ms, float))
    if len(d) < 2:
        return None
    gap, at = motion_gap(t_ms)
    if gap > max(GAP_FACTOR * float(np.median(d)), MIN_GAP_MS):
        return (f"the phone's motion stopped for {gap:.0f} ms, {at / 1000:.1f} s into the recording (the "
                f"screen locked, or the page went to the background). Keep the hub page in front and the "
                f"phone unlocked, and record again")
    return None


def hidden_problem(phone: dict) -> str | None:
    """Why a phone recording whose page says it was hidden cannot be used, or None. A hidden page's
    motion may stop and restart on a clock that went on, which a gap in its stamps does not always show."""
    try:
        n = int(phone.get("times_page_hidden") or 0)
    except (TypeError, ValueError):
        n = 0
    if n:
        return (f"the hub page was hidden {n} time(s) during the recording (another app, or the screen "
                f"locked), so the phone's motion may be missing a stretch. Keep the page in front and the "
                f"phone unlocked, and record again")
    return None


class DelayTestError(RuntimeError):
    pass


@dataclass
class ClockFit:
    """board_ms = phone_ms + offset_ms + drift_ppm * 1e-6 * (phone_ms - t_ref_ms)"""
    offset_ms: float
    drift_ppm: float
    bound_ms: float          # the offset cannot be wrong by more than this anywhere in the span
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
    polarity: int            # +1 or -1: phone rate against encoder rate. One mounting, one sign.
    corr: float              # normalised correlation at the chosen lag
    n_cycles: float
    flags: list = field(default_factory=list)


def clock_offset(exchanges, span_ms=None, rounding_ms=ROUNDING_MS) -> ClockFit:
    """`exchanges`: rows of [t_send_ms, board_rx_us, board_tx_us, t_recv_ms], phone stamps on
    the page's timeline. `span_ms`: the phone-time span (start, end) over which the offset is
    needed; default, the span of the exchanges. `rounding_ms`: how far the page's clock may
    round a stamp. See the module docstring for the bound."""
    x = np.asarray(exchanges, float)
    if x.ndim != 2 or x.shape[1] != 4 or len(x) < MIN_EXCHANGES:
        raise DelayTestError(f"{0 if x.ndim != 2 else len(x)} clock exchanges; at least {MIN_EXCHANGES} "
                             f"rows of [t_send_ms, board_rx_us, board_tx_us, t_recv_ms] are needed")
    x = x[np.all(np.isfinite(x), axis=1)]
    send, rx, tx, recv = x[:, 0], x[:, 1] / 1000.0, x[:, 2] / 1000.0, x[:, 3]
    ok = (recv >= send) & (tx >= rx)
    send, rx, tx, recv = send[ok], rx[ok], tx[ok], recv[ok]
    if len(send) < MIN_EXCHANGES:
        raise DelayTestError(f"only {len(send)} clock exchanges are usable (reply before request, or not a number)")
    rtt = (recv - send) - (tx - rx)
    a, b = (float(send.min()), float(recv.max())) if span_ms is None else (float(span_ms[0]), float(span_ms[1]))
    t_ref = 0.5 * (a + b)
    base = float(np.median((rx + tx) / 2.0 - (send + recv) / 2.0))     # keep the numbers small
    # offset(t) = base + o + s * (t - t_ref).  Request: offset(send) <= rx - send (+ rounding).
    # Reply: offset(recv) >= tx - recv (- rounding).
    A = np.r_[np.c_[np.ones(len(send)), send - t_ref], np.c_[-np.ones(len(recv)), -(recv - t_ref)]]
    ub = np.r_[rx - send - base + rounding_ms, -(tx - recv - base - rounding_ms)]
    lim = [(None, None), (-MAX_DRIFT_PPM * 1e-6, MAX_DRIFT_PPM * 1e-6)]
    ends = []
    for t in (a, b):
        c = np.array([1.0, t - t_ref])
        lo = linprog(c, A_ub=A, b_ub=ub, bounds=lim, method="highs")
        hi = linprog(-c, A_ub=A, b_ub=ub, bounds=lim, method="highs")
        if lo.status != 0 or hi.status != 0:
            raise DelayTestError(f"the clock exchanges do not fit one steady clock (no offset, and no rate within "
                                 f"{MAX_DRIFT_PPM / 1e4:g} % of the phone's, satisfies them all): the board "
                                 f"restarted, the page reloaded, a stamp is corrupt, or the board's clock is "
                                 f"further off than that")
        ends.append((float(lo.fun), float(-hi.fun)))
    # If the rate limit itself is what holds the answer in, the bound is not the data's.
    for sign in (1.0, -1.0):
        r = linprog([0.0, -sign], A_ub=A, b_ub=ub, bounds=lim, method="highs")
        if r.status != 0 or sign * r.x[1] >= MAX_DRIFT_PPM * 1e-6 * (1 - 1e-6):
            raise DelayTestError(f"the clock exchanges allow the two clocks' rates to differ by "
                                 f"{MAX_DRIFT_PPM / 1e4:g} % or more: the board's clock is too far off, or the "
                                 f"exchanges are too few or too close together to pin the rate down")
    mid_a, mid_b = (0.5 * sum(e) for e in ends)
    slope = (mid_b - mid_a) / (b - a) if b > a else 0.0
    return ClockFit(offset_ms=base + 0.5 * (mid_a + mid_b), drift_ppm=slope * 1e6,
                    bound_ms=max(0.5 * (e[1] - e[0]) for e in ends), n_used=int(len(send)),
                    rtt_min_ms=float(rtt.min()), t_ref_ms=t_ref)


def _lowpass(y, fs_hz):
    b, a = butter(2, LOWPASS_HZ / (fs_hz / 2.0))
    return filtfilt(b, a, y)


def delay_ms(phone: dict, encoder) -> DelayResult:
    """`phone`: the page's JSON for one swing. `encoder`: the `EncoderTrace` of the same
    recording from `encoder_esp32_csv.read_esp32_csv` (its `meta["t0_us"]` is board time)."""
    m = np.asarray(phone.get("motion", []), float)
    if m.ndim != 2 or m.shape[1] < 7 or len(m) < 100:
        raise DelayTestError("the phone file has fewer than 100 motion samples")
    hidden = hidden_problem(phone)
    if hidden:
        raise DelayTestError(hidden)
    flags = []
    hme = np.asarray(phone.get("handler_minus_event_ms", []), float)
    try:
        step_ms = float(phone.get("clock_step_ms") or 0.0)
    except (TypeError, ValueError):
        step_ms = 0.0
    if not step_ms > 0 and int(phone.get("version") or 1) >= 2:
        raise DelayTestError("the page could not see this browser's clock move while it measured it (a "
                             "privacy setting is rounding it to a large step). Use the phone's standard "
                             "browser with default settings")
    if step_ms > MAX_CLOCK_STEP_MS:
        raise DelayTestError(f"this browser's clock moves in steps of {step_ms:.0f} ms (limit "
                             f"{MAX_CLOCK_STEP_MS:g} ms): a privacy setting is rounding it. Use the phone's "
                             f"standard browser with default settings")
    rounding_ms = max(ROUNDING_MS, step_ms)
    lag = float(np.median(hme)) if len(hme) == len(m) and len(m) and np.isfinite(hme).all() else None
    if lag is not None and (lag > OTHER_TIMELINE_MS or lag < -rounding_ms):
        # This browser stamps motion events on a clock that is not the page's. The page's own
        # reading at the moment each event arrived is on the right clock; it is a little later.
        m = m.copy()
        m[:, 0] = m[:, 0] + hme
        hme = np.zeros(len(m))
        flags.append("event_time_not_page_clock")
    elif lag is not None and lag > EVENT_LAG_FLAG_MS:
        flags.append("event_stamp_offset")        # the delay may be understated by up to `lag`
    elif lag is None:
        flags.append("event_stamp_unchecked")     # the page did not say how late each event reached it
    if phone.get("events_without_stamp") and "event_time_not_page_clock" not in flags:
        flags.append("event_time_not_page_clock")  # the browser gave no stamp: the page used arrival times
    keep = np.isfinite(m[:, 0]) & np.isfinite(m[:, 4:7]).all(axis=1)
    if keep.sum() < 100:
        raise DelayTestError("this phone sent no rotation rate (it has no gyroscope, or the browser withholds "
                             "it): the delay cannot be measured with this page")
    m, hme = m[keep], (hme[keep] if len(hme) == len(keep) else hme)
    if np.any(np.diff(m[:, 0]) < 0):
        raise DelayTestError("the phone's motion time stamps go backwards")
    interval = float(np.median(np.diff(m[:, 0])))
    if interval > MAX_MOTION_INTERVAL_MS:
        raise DelayTestError(f"the phone sent motion only every {interval:.0f} ms (limit "
                             f"{MAX_MOTION_INTERVAL_MS:g} ms): too slow to follow the swing. Low-power mode?")
    if interval > SLOW_MOTION_INTERVAL_MS:
        flags.append("slow_motion_rate")
    gap = gap_problem(m[:, 0])
    if gap:
        raise DelayTestError(gap)
    if "t0_us" not in encoder.meta:
        raise DelayTestError("the encoder trace carries no board time (meta['t0_us']); read it with esp32_csv")
    if step_ms > ROUNDING_MS:
        flags.append("coarse_clock")
    clock = clock_offset(phone.get("exchanges", []), span_ms=(m[0, 0], m[-1, 0]), rounding_ms=rounding_ms)
    # The fitted rate is only known to about twice the bound over the span; flag what is clear of that.
    rate_slack_ppm = 2e6 * clock.bound_ms / max(m[-1, 0] - m[0, 0], 1.0)
    if abs(clock.drift_ppm) - rate_slack_ppm > BOARD_CLOCK_FLAG_PPM:
        flags.append("board_clock_off")
    if len(hme) and np.percentile(hme, 99) - np.percentile(hme, 1) > TIMELINE_SPREAD_LIMIT_MS:
        flags.append("timeline_spread")
    if encoder.meta.get("missed_samples"):
        flags.append("encoder_missed_samples")
    if encoder.meta.get("invalid_transitions"):
        flags.append("encoder_signal_errors")
    if encoder.meta.get("health_unknown"):
        flags.append("encoder_health_unknown")
    rates = m[:, 4:7]
    axis = int(np.argmax(rates.var(axis=0)))
    phone_board_ms = clock.to_board_ms(m[:, 0])
    enc_ms = encoder.meta["t0_us"] / 1000.0 + np.asarray(encoder.t_s, float) * 1000.0
    pad = max(-LAG_MIN_MS, LAG_MAX_MS)
    lo = max(phone_board_ms[0], enc_ms[0]) + pad
    hi = min(phone_board_ms[-1], enc_ms[-1]) - pad
    if hi - lo < 3000.0:
        raise DelayTestError("phone and encoder recordings overlap by less than 3 s on the board clock: "
                             "wrong encoder file for this phone file?")
    step = 1000.0 / GRID_HZ
    grid = np.arange(lo, hi, step)
    wide = np.arange(lo - pad, hi + pad, step)
    enc_angle = np.interp(wide, enc_ms, np.asarray(encoder.angle_deg, float))
    enc_rate = _lowpass(np.gradient(enc_angle, step / 1000.0), GRID_HZ)
    ph_rate = _lowpass(np.interp(wide, phone_board_ms, rates[:, axis]), GRID_HZ)
    k0 = int(round(pad / step))
    e = enc_rate[k0:k0 + len(grid)]
    e = e - e.mean()
    e_norm = np.linalg.norm(e)
    if e_norm == 0:
        raise DelayTestError("the encoder did not move in this recording")
    lags = np.arange(int(round(LAG_MIN_MS / step)), int(round(LAG_MAX_MS / step)) + 1)
    signed = np.empty(len(lags))
    for i, k in enumerate(lags):
        p = ph_rate[k0 + k:k0 + k + len(grid)]
        p = p - p.mean()
        # Normalised per lag. A swing decays, so an un-normalised product is larger for the
        # earlier (bigger) part of the phone trace and pulls the peak early by several ms.
        signed[i] = np.dot(e, p) / ((np.linalg.norm(p) or 1.0) * e_norm)
    corr = np.abs(signed)                    # either mounting polarity
    i = int(np.argmax(corr))
    if corr[i] < MIN_CORR:
        raise DelayTestError(f"the phone's rate does not follow the encoder's (best correlation {corr[i]:.2f}, "
                             f"needs {MIN_CORR}): wrong file pair, a swing too small for the noise, or a wrong clock")
    if i in (0, len(lags) - 1):
        raise DelayTestError(f"no correlation peak between {LAG_MIN_MS} and {LAG_MAX_MS} ms: the files do not "
                             f"match, or the clock exchange is wrong")
    peaks = np.flatnonzero((corr[1:-1] >= corr[:-2]) & (corr[1:-1] > corr[2:])) + 1
    rivals = [int(lags[j] * step) for j in peaks if abs(lags[j] - lags[i]) * step > 30 and corr[j] >= AMBIGUOUS_RATIO * corr[i]]
    if rivals:
        raise DelayTestError(f"two lags fit almost equally well ({lags[i] * step:.0f} ms and {rivals[0]} ms): the "
                             f"swing is too fast for the {LAG_MAX_MS - LAG_MIN_MS} ms search window to tell them apart")
    a, b, c = corr[i - 1], corr[i], corr[i + 1]
    delay = (lags[i] + 0.5 * (a - c) / (a - 2 * b + c)) * step
    # The release: where each trace first reaches a fifth of its peak rate.
    on_e = int(np.argmax(np.abs(enc_rate) >= ONSET_LEVEL * np.abs(enc_rate).max()))
    on_p = int(np.argmax(np.abs(ph_rate) >= ONSET_LEVEL * np.abs(ph_rate).max()))
    if min(on_e, on_p) <= k0:
        flags.append("release_not_recorded")      # already moving at the start: the check cannot be made
    elif abs((on_p - on_e) * step - delay) > ONSET_TOL_MS:
        raise DelayTestError(f"the phone starts moving {(on_p - on_e) * step - delay:+.0f} ms from the encoder after "
                             f"the delay is applied (limit {ONSET_TOL_MS:g} ms): the clock exchange and the "
                             f"encoder file are not on the same clock, or the files are not one recording")
    # Swings are counted about where the arm comes to rest, not the mean: a hold at the release
    # angle before the swing moves the mean off the rest position.
    seg = enc_angle[k0:k0 + len(grid)]
    mid = seg - np.median(seg[-max(1, len(seg) // 5):])
    n_cycles = float(np.sum(np.diff(np.signbit(mid).astype(int)) != 0)) / 2.0
    if delay + clock.bound_ms < 0:
        flags.append("negative_delay")            # a sensor cannot report a swing before it happens
    mid_phone_ms = float(np.median(m[:, 0]))
    raw_offset = float(clock.to_board_ms(mid_phone_ms) - mid_phone_ms)
    return DelayResult(delay_ms=float(delay), bound_ms=clock.bound_ms, lag_ms=float(delay - raw_offset),
                       clock=clock, swing_axis=axis, polarity=int(np.sign(signed[i])), corr=float(corr[i]),
                       n_cycles=n_cycles, flags=flags)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("phone_json")
    ap.add_argument("encoder_csv")
    ap.add_argument("--out", help="folder for delay.csv (appended)")
    x = ap.parse_args(argv)
    from encoder_esp32_csv import read_esp32_csv
    with open(x.phone_json, encoding="utf-8") as f:
        phone = json.load(f)
    named = phone.get("encoder_file")
    try:
        if named and os.path.basename(named) != os.path.basename(x.encoder_csv):
            raise DelayTestError(f"the phone file was recorded with {named}, not {os.path.basename(x.encoder_csv)}")
        r = delay_ms(phone, read_esp32_csv(x.encoder_csv, allow_signal_errors=True))
    except (DelayTestError, RuntimeError) as ex:
        print(f"REFUSED: {ex}")
        return 2
    row = {"phone_file": os.path.basename(x.phone_json), "encoder_file": os.path.basename(x.encoder_csv),
           "phone_model": phone.get("phone_model", ""), "delay_ms": round(r.delay_ms, 2),
           "bound_ms": round(r.bound_ms, 2), "rtt_min_ms": round(r.clock.rtt_min_ms, 2),
           "drift_ppm": round(r.clock.drift_ppm, 1), "exchanges_used": r.clock.n_used,
           "n_cycles": r.n_cycles, "swing_axis": r.swing_axis, "polarity": r.polarity,
           "corr": round(r.corr, 4), "flags": ";".join(r.flags)}
    print(f"delay {row['delay_ms']:+.2f} ms, offset bound +/-{row['bound_ms']:.2f} ms "
          f"(shortest round trip {row['rtt_min_ms']:.2f} ms, {row['exchanges_used']} exchanges, "
          f"polarity {row['polarity']:+d}, correlation {row['corr']:.3f})"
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
