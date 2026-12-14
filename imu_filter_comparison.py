"""Which filter makes the phone's angle follow the encoder best?

    python imu_filter_comparison.py data/fixture_sessions [--out filter_report] [--plots]

Runs every filter below on the SAME raw phone samples of each fixture recording (a
`pfMMDD_NNN_phone.json` with its `pfMMDD_NNN.csv`), and scores each against the encoder. Writes
filter_comparison.csv (every swing, every filter) and filter_comparison.md (the summary).

  app            the app's angle method, replayed on the reference analysis settings. Those fit the
                 swing axis on the whole recording, which the app running live cannot, so this is
                 the method at its best, not exactly what the phone shows during a test
  app_unsmoothed the same without the app's last step, the smoothing (EMA)
  gyro           the gyroscope alone, added up over time; its offset is taken from the hold
  gyro_two_ends  the same, with the drift straightened out between the hold and the rest at the
                 end, where gravity gives the true angle. Only possible after the recording
  accel          gravity's direction alone, low-passed: no drift, but a swing disturbs it
  complementary  gyro for fast changes, gravity for slow ones
  kalman         gyro and gravity, with the gyro's offset estimated as it goes; gravity counts for
                 less while the arm is accelerating
  phone_own      the phone's own orientation estimate, if it sent one

How a swing is scored. Angles are the rotation about the swing axis from the hold just before
release, for the encoder and for every filter except the app's, which take their own zero as
in use. The scored stretch is from the release until the encoder stays within 1 degree of rest.
Phone time is put on the board's clock by the recorded clock exchanges, NOT by matching the
curves, so a filter's delay counts against it. `rmse_deg` is the score; `rmse_nolag_deg` is what is
left once the filter's own delay is taken out, `gain` is 1 for a right-sized swing, and
`rest_err_deg` is the error once the arm is hanging still (drift). The phone sensor's own delay is in
every filter's lag; it is reported per swing as `sensor_delay_ms`.

Looking ahead. Every filter here, live or not, is given the swing axis fitted on the whole recording
and its sign (which way round the phone is mounted) from the encoder; a filter running live would
have to find both itself. That is the same for all, so it does not favour one, but every error here
is a little smaller than it would be live. A filter that needs the end of the recording
(gyro_two_ends) is shown but never named as the one to use.

What it cannot do. The settings here are fixed in advance and were not tuned; tuning them on the same
swings that score them would flatter the result. A rigid pendulum is not a leg: a filter that
wins here still has to be checked on people. The encoder steps are 0.15 deg.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import math
import os
import sys

import numpy as np
from scipy.signal import butter, lfilter, lfilter_zi
from scipy.spatial.transform import Rotation

import encoder_delay_test as D
import encoder_pendulum_validation as V
from fixture_phone_export import PhoneExportError, app_samples, motion_rows

ACCEL_LOWPASS_HZ = 6.0
COMPLEMENTARY_TAU_S = 1.0
KALMAN_GYRO_NOISE = 0.01          # rad/s
KALMAN_BIAS_WALK = 0.0005         # rad/s per root second
KALMAN_TILT_NOISE = 0.05          # rad, with the phone still ...
KALMAN_TILT_PER_MS2 = 0.5         # ... plus this much per m/s^2 that the acceleration is off gravity
HOLD_S = 1.0                      # the still stretch before release that sets zero
REST_S = 1.5                      # the still stretch at the end
SETTLED_DEG = 1.0
MIN_SWING_S = 3.0
MIN_SWINGS = 6                    # fewer than this and no filter is called better
GRID_S = 0.01


class ComparisonError(RuntimeError):
    pass


# ── the filters. Each: (t, acc, w, axis, hold, rest) -> angle in rad about `axis`, from any zero ──
def _rate(w, axis, hold):
    return (w - w[hold].mean(axis=0)) @ axis


def _integrate(t, rate):
    return np.r_[0.0, np.cumsum(0.5 * (rate[1:] + rate[:-1]) * np.diff(t))]


def _tilt(acc, axis, hold):
    """Rotation about `axis` since the hold, from the direction of gravity. The phone turns one way
    and gravity turns the other way in its frame."""
    across = acc - np.outer(acc @ axis, axis)
    ref = across[hold].mean(axis=0)
    if np.linalg.norm(ref) < 0.5 * np.linalg.norm(acc[hold].mean(axis=0)):
        raise ComparisonError("the swing axis is too close to vertical for gravity to show the angle")
    return -np.arctan2(np.cross(ref, across) @ axis, across @ ref)


def f_gyro(t, acc, w, axis, hold, rest):
    return _integrate(t, _rate(w, axis, hold))


def f_gyro_two_ends(t, acc, w, axis, hold, rest):
    th, tilt = _integrate(t, _rate(w, axis, hold)), _tilt(acc, axis, hold)
    off = [float(np.mean(tilt[k] - th[k])) for k in (hold, rest)]
    mid = [float(np.mean(t[k])) for k in (hold, rest)]
    return th + np.interp(t, mid, off)


def f_accel(t, acc, w, axis, hold, rest):
    fs = 1.0 / float(np.median(np.diff(t)))
    b, a = butter(2, min(ACCEL_LOWPASS_HZ / (fs / 2), 0.9))
    x = _tilt(acc, axis, hold)
    return lfilter(b, a, x, zi=lfilter_zi(b, a) * x[0])[0]         # one way, as a live filter runs


def f_complementary(t, acc, w, axis, hold, rest):
    r, tilt = _rate(w, axis, hold), _tilt(acc, axis, hold)
    out = np.empty(len(t))
    th = out[0] = tilt[0]
    for i in range(1, len(t)):
        dt = t[i] - t[i - 1]
        k = COMPLEMENTARY_TAU_S / (COMPLEMENTARY_TAU_S + dt)
        th = out[i] = k * (th + 0.5 * (r[i] + r[i - 1]) * dt) + (1 - k) * tilt[i]
    return out


def f_kalman(t, acc, w, axis, hold, rest):
    r, tilt = w @ axis, _tilt(acc, axis, hold)
    off_g = np.abs(np.linalg.norm(acc, axis=1) - np.linalg.norm(acc[hold].mean(axis=0)))
    x = np.array([tilt[0], 0.0])                                  # angle, gyro offset
    P = np.diag([KALMAN_TILT_NOISE ** 2, 0.05 ** 2])
    out = np.empty(len(t))
    out[0] = x[0]
    for i in range(1, len(t)):
        dt = t[i] - t[i - 1]
        F = np.array([[1.0, -dt], [0.0, 1.0]])
        x = np.array([x[0] + (0.5 * (r[i] + r[i - 1]) - x[1]) * dt, x[1]])
        P = F @ P @ F.T + np.diag([(KALMAN_GYRO_NOISE * dt) ** 2, KALMAN_BIAS_WALK ** 2 * dt])
        noise = (KALMAN_TILT_NOISE + KALMAN_TILT_PER_MS2 * off_g[i]) ** 2
        k = P[:, 0] / (P[0, 0] + noise)
        x = x + k * (tilt[i] - x[0])
        P = P - np.outer(k, P[0])
        out[i] = x[0]
    return out


FILTERS = {"gyro": f_gyro, "gyro_two_ends": f_gyro_two_ends, "accel": f_accel,
           "complementary": f_complementary, "kalman": f_kalman}
APP_VARIANTS = {"app": {}, "app_unsmoothed": {"ema_alpha": 1.0}}
ORDER = ("app", "app_unsmoothed", "gyro", "gyro_two_ends", "accel", "complementary", "kalman", "phone_own")
AFTERWARDS = ("gyro_two_ends",)                         # cannot run while the swing is being recorded


def app_angle(rows, changes):
    """(t from the first sample, degrees from the app's own zero) of the app's replay."""
    import imu_calibration_tuner as tuner
    from imu_calibration_config import REFERENCE_REPLAY_CONFIG
    cap: dict = {}
    t, knee = tuner.replay_trial(app_samples(rows), {**REFERENCE_REPLAY_CONFIG, **changes},
                                 tick_s=tuner.ANALYSIS_TICK_S, capture=cap)
    if len(t) == 0 or "q_zero" not in cap:
        raise ComparisonError("the app found no still hold before the release, so it has no angle for this swing")
    return np.asarray(t, float), 180.0 - np.asarray(knee, float)


def own_angle(phone, t0_ms, axis, hold_s):
    """(t, degrees) of the phone's own orientation, about the swing axis since the hold."""
    try:
        o = np.array([r[:4] for r in phone.get("orientation") or []], float)
    except (TypeError, ValueError) as ex:
        raise ComparisonError(f"the phone's orientation samples are not numbers ({ex})") from ex
    if o.ndim != 2 or len(o) < 100:
        raise ComparisonError("this recording has no orientation from the phone")
    o = o[np.isfinite(o).all(axis=1)]
    o = o[np.r_[True, np.diff(o[:, 0]) > 0]] if len(o) else o
    t = (o[:, 0] - t0_ms) / 1000.0
    hold = (t >= hold_s[0]) & (t <= hold_s[1])
    if len(o) < 100 or hold.sum() < 5:
        raise ComparisonError("the phone sent too little orientation to use")
    R = Rotation.from_euler("ZXY", o[:, 1:4], degrees=True)              # alpha, beta, gamma as browsers define them
    q = (R[hold].mean().inv() * R).as_quat()
    turn = np.degrees(2 * np.arctan2(q[:, :3] @ axis, q[:, 3]))
    return t, (turn + 180.0) % 360.0 - 180.0


def compare(phone: dict, encoder, name="") -> dict:
    """One swing. -> trial, sensor_delay_ms, clock_bound_ms, rows (one per filter), curves."""
    try:
        d = D.delay_ms(phone, encoder)                  # also: is this phone file really this swing?
        rows, left_out = motion_rows(phone)
    except (D.DelayTestError, PhoneExportError) as ex:
        raise ComparisonError(str(ex)) from ex
    t0 = rows[0, 0]
    t = (rows[:, 0] - t0) / 1000.0
    acc, w = rows[:, 1:4], np.radians(rows[:, 4:7])
    board_s = encoder.meta["t0_us"] / 1e6

    def on_encoder(t_phone):                            # phone seconds -> seconds in the encoder's file
        return np.asarray(d.clock.to_board_ms(np.asarray(t_phone, float) * 1000.0 + t0)) / 1000.0 - board_s

    tp = on_encoder(t)                                  # the phone samples, in encoder time
    te, enc = np.asarray(encoder.t_s, float), np.asarray(encoder.angle_deg, float)
    grid = np.arange(max(te[0], tp[0]), min(te[-1], tp[-1]), GRID_S)
    e = np.interp(grid, te, enc)
    e_rate = np.radians(np.gradient(V._lowpass(e, 1 / GRID_S, D.LOWPASS_HZ), GRID_S))
    try:
        release, _, _ = V.release_onset(grid, e_rate)
        axis, _ = V.principal_axis(w, float(np.median(np.diff(t))))
    except V.ValidationError as ex:
        raise ComparisonError(str(ex)) from ex
    held = (grid >= release - HOLD_S - 0.1) & (grid <= release - 0.1)
    if held.sum() < 50 or np.ptp(e[held]) > 2.0:
        raise ComparisonError("the arm was not held still for a second before the release")
    e = e - e[held].mean()
    resting = grid > grid[-1] - REST_S
    if np.ptp(e[resting]) > 2 * SETTLED_DEG:
        raise ComparisonError("the recording stopped before the arm came to rest: leave it running until it hangs still")
    settled = float(grid[np.flatnonzero(np.abs(e - np.median(e[resting])) > SETTLED_DEG)[-1]])
    if settled - release < MIN_SWING_S:
        raise ComparisonError(f"the swing lasted under {MIN_SWING_S:g} s")
    scored = (grid >= release) & (grid <= settled)
    hold = (tp >= release - HOLD_S - 0.1) & (tp <= release - 0.1)
    rest = tp > grid[-1] - REST_S
    if hold.sum() < 10 or rest.sum() < 10:
        raise ComparisonError("the phone sent too few samples in the hold or at the end")
    curves: dict = {"t": grid, "encoder": e, "scored": scored}

    def score(which, t_out, deg, rezero):
        ok = np.isfinite(deg)
        p = np.interp(grid, t_out[ok], deg[ok], left=np.nan, right=np.nan)
        if rezero:
            p = p - np.nanmean(p[held])
        have = np.isfinite(p) & scored
        if have.sum() < 0.9 * scored.sum():
            raise ComparisonError("it has no angle for part of the swing")
        if np.sum(p[have] * e[have]) < 0:                # which way round the phone is mounted
            p = -p
        g = V.agreement(p[scored], e[scored])
        lag, nolag, pegged = V.best_lag(grid, p, grid[scored], e[scored])
        curves[which] = p
        return {"rmse_deg": g["rmse"], "bias_deg": g["bias"], "gain": g["gain"],
                "lag_ms": float("nan") if pegged else lag * 1000.0, "rmse_nolag_deg": nolag,
                "rest_err_deg": float(np.nanmean((p - e)[resting]))}

    out = []
    for which in ORDER:
        row = {"trial": name, "filter": which}
        try:
            if which in APP_VARIANTS:
                # The app gives the size of the turn, not its direction; from the hold the arm only goes one way.
                ta, deg = app_angle(rows, APP_VARIANTS[which])
                row.update(score(which, on_encoder(ta), deg, rezero=False))
            elif which == "phone_own":
                to, deg = own_angle(phone, t0, axis, (t[hold][0], t[hold][-1]))
                row.update(score(which, on_encoder(to), deg, rezero=True))
            else:
                row.update(score(which, tp, np.degrees(FILTERS[which](t, acc, w, axis, hold, rest)), rezero=True))
        except ComparisonError as ex:
            row["why_not"] = str(ex)
        out.append(row)
    return {"trial": name, "sensor_delay_ms": d.delay_ms, "clock_bound_ms": d.bound_ms, "flags": d.flags,
            "samples_left_out": left_out, "swing_s": settled - release, "rows": out, "curves": curves}


def read_pair(phone_json):
    """(phone dict, encoder trace, trial name) of a hub recording."""
    from encoder_esp32_csv import read_esp32_csv
    base = phone_json[:-len("_phone.json")]
    try:
        with open(phone_json, encoding="utf-8") as fh:
            phone = json.load(fh)
        return phone, read_esp32_csv(base + ".csv"), os.path.basename(base)
    except (OSError, ValueError, V.ValidationError) as ex:
        raise ComparisonError(str(ex)) from ex


def summary(results, refused) -> str:
    names = [r["trial"] for r in results]
    by = {f: {x["trial"]: x for r in results for x in r["rows"] if x["filter"] == f and "rmse_deg" in x} for f in ORDER}

    def med(f, k, digits=2):
        v = [abs(x[k]) if k == "rest_err_deg" else x[k] for x in by[f].values() if math.isfinite(x[k])]
        return f"{np.median(v):.{digits}f}" if v else "-"

    lines = ["# Filters against the encoder", "", f"{len(names)} swing(s): {', '.join(names) or 'none'}", "",
             "Middle value (median) over the swings. Best first; a smaller error is better.", "",
             "| Filter | Error (deg) | Worst swing | Error without its delay | Delay (ms) | Gain | Error at rest (deg) | "
             "Better than the app in | Swings |",
             "|---|---|---|---|---|---|---|---|---|"]
    # A filter that failed on some swings is not ranked against ones that did them all.
    full = [f for f in ORDER if by[f] and len(by[f]) == len(names)]
    full.sort(key=lambda f: np.median([x["rmse_deg"] for x in by[f].values()]))
    for f in full + [f for f in ORDER if by[f] and f not in full]:
        both = [n for n in by[f] if n in by["app"]]
        wins = sum(by[f][n]["rmse_deg"] < by["app"][n]["rmse_deg"] for n in both)
        label = f + (" (after the recording only)" if f in AFTERWARDS else "") + ("" if f in full else " (NOT on every swing)")
        lines.append(f"| {label} | {med(f, 'rmse_deg')} | {max(x['rmse_deg'] for x in by[f].values()):.2f} | "
                     f"{med(f, 'rmse_nolag_deg')} | {med(f, 'lag_ms', 0)} | {med(f, 'gain')} | {med(f, 'rest_err_deg')} | "
                     f"{'-' if f == 'app' else f'{wins} of {len(both)}'} | {len(by[f])} of {len(names)} |")
    lines.append("")
    if not names:
        lines.append("No swing could be used.")
    elif len(names) < MIN_SWINGS:
        lines.append(f"**Too few swings to choose a filter** ({len(names)}; at least {MIN_SWINGS}, over different "
                     f"days and release angles). Read this as a check that the recordings work.")
    elif len(days := {n[2:6] for n in names if n[:2] == "pf" and n[2:6].isdigit()}) < 2:
        lines.append(f"**No filter is named:** all {len(names)} swings are from one day. Record more on another "
                     f"day, from both release angles, so a winner is not just that day's setup.")
    elif live := [f for f in full if f not in AFTERWARDS]:
        lines.append(f"Smallest error on these swings among filters that can run live: **{live[0]}**. Check it on "
                     f"swings that were not used here, and on people, before changing the app.")
    left = [f"- {n}: {why}" for n, why in refused]
    left += [f"- {x['trial']}, {x['filter']}: {x['why_not']}" for r in results for x in r["rows"] if "why_not" in x]
    lines += ["", "## Not counted", "", *(left or ["Nothing was left out."])]
    lines += ["", "## Each swing", "",
              "| Swing | Swing length (s) | Phone sensor delay (ms) | Clock uncertainty (ms) | Samples left out | Flags |",
              "|---|---|---|---|---|---|"]
    lines += [f"| {r['trial']} | {r['swing_s']:.1f} | {r['sensor_delay_ms']:.1f} | {r['clock_bound_ms']:.1f} | "
              f"{r['samples_left_out']} | {', '.join(r['flags']) or 'none'} |" for r in results]
    return "\n".join(lines) + "\n"


def plot(result, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    c, s = result["curves"], result["curves"]["scored"]
    fig, (a, b) = plt.subplots(2, 1, figsize=(10, 7), sharex=True)
    a.plot(c["t"][s], c["encoder"][s], "k", lw=2, label="encoder")
    for f in ORDER:
        if f in c:
            a.plot(c["t"][s], c[f][s], lw=1, label=f)
            b.plot(c["t"][s], (c[f] - c["encoder"])[s], lw=1, label=f)
    a.set_ylabel("angle from the hold (deg)")
    b.set_ylabel("error (deg)")
    b.set_xlabel("time (s)")
    a.set_title(result["trial"])
    a.legend(ncol=3, fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


FIELDS = ("trial", "filter", "rmse_deg", "rmse_nolag_deg", "bias_deg", "gain", "lag_ms", "rest_err_deg",
          "sensor_delay_ms", "clock_bound_ms", "why_not")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("where", nargs="+", help="the fixture_sessions folder, or pf..._phone.json files")
    ap.add_argument("--out", default="filter_report", help="folder for the report")
    ap.add_argument("--plots", action="store_true", help="also draw each swing")
    x = ap.parse_args(argv)
    files = sorted({f for w in x.where for f in (glob.glob(os.path.join(w, "*_phone.json")) if os.path.isdir(w) else [w])})
    files = [f for f in files if f.endswith("_phone.json")]
    if not files:
        print(f"STOPPED: no pf..._phone.json recordings in {', '.join(x.where)}")
        return 2
    os.makedirs(x.out, exist_ok=True)
    results, refused = [], []
    for f in files:
        try:
            results.append(compare(*read_pair(f)))
        except ComparisonError as ex:
            refused.append((os.path.basename(f)[:-len("_phone.json")], str(ex)))
    with open(os.path.join(x.out, "filter_comparison.csv"), "w", encoding="utf-8", newline="") as fh:
        table = csv.DictWriter(fh, FIELDS, extrasaction="ignore")
        table.writeheader()
        for r in results:
            for row in r["rows"]:
                table.writerow({**row, "sensor_delay_ms": r["sensor_delay_ms"], "clock_bound_ms": r["clock_bound_ms"]})
    text = summary(results, refused)
    with open(os.path.join(x.out, "filter_comparison.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    if x.plots:
        for r in results:
            plot(r, os.path.join(x.out, r["trial"] + "_filters.png"))
    print(text)
    print(f"report in {os.path.abspath(x.out)}")
    return 0 if results else 1


if __name__ == "__main__":
    sys.exit(main())
