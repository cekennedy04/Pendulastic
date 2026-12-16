"""The fixture hub's phone recording (`pfMMDD_NNN_phone.json`) in the app's raw export format.

    python fixture_phone_export.py data/fixture_sessions/pf1211_001_phone.json [...]

writes `pf1211_001_app.jsonl` beside each: the file `encoder_pendulum_validation.py trial --phone`
takes, so one recording on the hub page gives the encoder, the delay and the app's angle. The hub
does this itself after every recording.

The numbers are the browser's own, the same two sensors by the same mapping as the app
(webapp/src/capture.js): acceleration including gravity as given, rotation rate beta, gamma, alpha
to x, y, z in rad/s. Nothing is filtered or interpolated. The clock is the page's, from the first
sample; a sample with a missing value is left out, and the count of those is returned. A recording
whose motion stops for a while (screen locked, page in the background) is refused, not bridged.
`phone_ts_ms` is rounded to whole ms, as the app writes it; `t` keeps the full stamp. The
`_phone.json` keeps everything else the browser gave (acceleration without gravity, orientation).
"""
from __future__ import annotations

import json
import math
import os
import sys

import numpy as np

from encoder_delay_test import OTHER_TIMELINE_MS, ROUNDING_MS, gap_problem, hidden_problem

MIN_SAMPLES = 100


class PhoneExportError(RuntimeError):
    pass


def motion_rows(phone: dict) -> tuple[np.ndarray, int]:
    """(the usable rows [t_ms, ax, ay, az, rate x, y, z in deg/s], how many were left out).

    Times are on the page's clock. A browser that stamps motion events on another clock is put
    on it by the time each event reached the page, the same rule as `encoder_delay_test.delay_ms`."""
    try:
        m = np.array([list(r[:7]) for r in phone.get("motion", [])], float)
    except (TypeError, ValueError, IndexError) as ex:
        raise PhoneExportError(f"the phone file's motion samples are not numbers ({ex})") from ex
    if m.ndim != 2 or m.shape[1] != 7 or len(m) < MIN_SAMPLES:
        raise PhoneExportError(f"the phone file has fewer than {MIN_SAMPLES} motion samples")
    hidden = hidden_problem(phone)
    if hidden:
        raise PhoneExportError(hidden)
    late = np.asarray(phone.get("handler_minus_event_ms", []), float)
    if len(late) == len(m) and np.isfinite(late).all():
        step = max(ROUNDING_MS, float(phone.get("clock_step_ms") or 0.0))
        if np.median(late) > OTHER_TIMELINE_MS or np.median(late) < -step:
            m[:, 0] += late
    keep = np.isfinite(m).all(axis=1)
    left_out, m = int((~keep).sum()), m[keep]
    if len(m) < MIN_SAMPLES:
        raise PhoneExportError("this phone sent no rotation rate or no acceleration (it has no gyroscope, or "
                               "the browser withholds it)")
    if np.any(np.diff(m[:, 0]) < 0):
        raise PhoneExportError("the phone's motion time stamps go backwards")
    again = np.r_[False, np.diff(m[:, 0]) == 0]            # two events on one stamp: keep the first
    m, left_out = m[~again], left_out + int(again.sum())
    gap = gap_problem(m[:, 0])
    if gap:
        raise PhoneExportError(gap)
    return m, left_out


def app_samples(rows: np.ndarray) -> list[dict]:
    """The rows as the app's records: acceleration then gyro at each instant (the replay needs that order)."""
    out = []
    t0 = rows[0, 0]
    for r in rows:
        t, ms = (r[0] - t0) / 1000.0, int(round(r[0]))
        out.append({"t": t, "role": "distal", "sensor": "accel", "v": [float(x) for x in r[1:4]], "phone_ts_ms": ms})
        out.append({"t": t, "role": "distal", "sensor": "gyro", "v": [math.radians(x) for x in r[4:7]],
                    "phone_ts_ms": ms})
    return out


def app_export_path(phone_json: str) -> str:
    base = phone_json[:-len("_phone.json")] if phone_json.endswith("_phone.json") else os.path.splitext(phone_json)[0]
    return base + "_app.jsonl"


def write_app_export(phone: dict, path: str) -> tuple[int, int]:
    """Write `path`. Returns (motion samples written, samples left out)."""
    rows, left_out = motion_rows(phone)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for rec in app_samples(rows):
            fh.write(json.dumps(rec) + "\n")
    return len(rows), left_out


def main(argv=None) -> int:
    paths = sys.argv[1:] if argv is None else argv
    if not paths or paths[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if paths else 2
    bad = 0
    for p in paths:
        try:
            with open(p, encoding="utf-8") as fh:
                phone = json.load(fh)
            n, left_out = write_app_export(phone, app_export_path(p))
            print(f"wrote {app_export_path(p)}: {n} samples" + (f", {left_out} left out" if left_out else ""))
        except (PhoneExportError, OSError, ValueError) as ex:
            print(f"STOPPED: {p}: {ex}")
            bad = 1
    return bad


if __name__ == "__main__":
    sys.exit(main())
