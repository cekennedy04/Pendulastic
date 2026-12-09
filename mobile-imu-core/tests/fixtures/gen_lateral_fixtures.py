"""Golden fixtures for the Pendulastic Lateral port (`lateral_swing.rs`,
`lateral_score.rs`, `replay::replay_with_capture`).

Emits `golden_lateral.rs`: synthetic raw phone logs and what the Python
reference (`pendulastic_lateral_score.py`, which composes
`imu_calibration_tuner.replay_trial`, `imu_optitrack_validation` and
`lateral_swing_components`) computes from them, plus unit-level series for
the helpers and the eight-term score. No participant data.

Run from the repo root:
    python mobile-imu-core/tests/fixtures/gen_lateral_fixtures.py

Regenerate whenever the reference changes; the Rust tests then fail loudly.
"""
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)

from gen_fixtures import f64_const, f64_slice, rust_f64  # noqa: E402

import imu_calibration_config  # noqa: E402
import imu_calibration_tuner  # noqa: E402
import lateral_swing_components as lsc  # noqa: E402
import pendulastic_lateral_score as L  # noqa: E402

OUT = os.path.join(HERE, "golden_lateral.rs")

#: (tag, kwargs for synthetic_raw_log, doc)
CASES = [
    ("LAT_PLANAR", {}, "Planar swing about the phone's x axis: nothing in step."),
    ("LAT_TIP", {"tip_deg": 4.0}, "Sideways tip a quarter period out of step."),
    ("LAT_TWIST", {"twist_deg": 4.0}, "Twist a quarter period out of step."),
    ("LAT_BOTH", {"tip_deg": 6.0, "twist_deg": 2.0, "f_hz": 0.8, "tau_s": 1.5},
     "Tip and twist, slower and less damped swing."),
    ("LAT_MOUNTED", {"tip_deg": 3.0, "twist_deg": 3.0,
                     "mount_rotvec": (0.3, -0.5, 0.9)},
     "Phone turned on the leg: the swing axis is none of the phone's axes."),
    ("LAT_SMALL", {"a0_deg": 2.0}, "A swing too small to measure."),
]


def i64_slice(name, arr, doc=""):
    body = ", ".join(str(int(v)) for v in arr)
    d = f"/// {doc}\n" if doc else ""
    return f"{d}pub const {name}: &[i64] = &[{body}];\n\n"


def emit_log(tag, raw):
    acc = [s for s in raw if s["sensor"] == "accel"]
    gyr = [s for s in raw if s["sensor"] == "gyro"]
    assert [s["t"] for s in acc] == [s["t"] for s in gyr]
    out = f64_slice(f"{tag}_T", [s["t"] for s in acc])
    out += i64_slice(f"{tag}_TS_MS", [s["phone_ts_ms"] for s in acc])
    out += f64_slice(f"{tag}_ACCEL", [x for s in acc for x in s["v"]])
    out += f64_slice(f"{tag}_GYRO", [x for s in gyr for x in s["v"]])
    return out


def emit_result(tag, r):
    if r is None:
        return f"pub const {tag}_MEASURED: bool = false;\n\n"
    out = f"pub const {tag}_MEASURED: bool = true;\n\n"
    for k in ("locked_pct", "tip_locked_rms", "twist_locked_rms", "flex_osc_rms",
              "period_s", "axis_share", "window_start_s", "window_end_s"):
        out += f64_const(f"{tag}_{k.upper()}", r[k])
    out += f"pub const {tag}_N_SAMPLES: usize = {int(r['n_samples'])};\n\n"
    return out


def main():
    parts = [
        "//! GENERATED FILE - do not edit by hand.\n",
        "//!\n",
        "//! Produced by `gen_lateral_fixtures.py` in this directory from the\n",
        "//! Python reference (`pendulastic_lateral_score.py`).\n",
        "#![allow(dead_code)]\n",
        # Literal sample values that happen to round to pi, tau or 1/sqrt(2)
        # are data, not misspelt constants.
        "#![allow(clippy::approx_constant)]\n\n",
    ]
    cfg = dict(imu_calibration_config.REFERENCE_REPLAY_CONFIG)
    for tag, kw, doc in CASES:
        raw = L.synthetic_raw_log(**kw)
        parts.append(f"// ---- {tag}: {doc} ----\n\n")
        parts.append(emit_log(tag, raw))
        parts.append(emit_result(tag, L.lateral_from_raw(raw)))

    # The capture itself on one case, every 7th tick, so a mismatch in the
    # measure can be told from a mismatch in the replay.
    raw = L.synthetic_raw_log(**CASES[4][1])
    cap = {}
    t, ang = imu_calibration_tuner.replay_trial(
        raw, cfg, tick_s=imu_calibration_tuner.ANALYSIS_TICK_S, capture=cap)
    idx = np.arange(0, len(t), 7)
    parts.append("// ---- the capture of LAT_MOUNTED ----\n\n")
    parts.append(f"pub const CAP_N_TICKS: usize = {len(t)};\n\n")
    parts.append(f"pub const CAP_IDX: &[usize] = &[{', '.join(str(int(i)) for i in idx)}];\n\n")
    parts.append(f64_slice("CAP_QUATS", np.asarray(cap["quats"])[idx].ravel()))
    parts.append(f64_slice("CAP_Q_ZERO", cap["q_zero"]))
    parts.append(f64_slice("CAP_G_ZERO", cap["g_zero"]))

    # Helpers on a jittered time base, a damped swing and an elliptical tip.
    rng_t = np.arange(600) * 0.01 + 0.002 * np.sin(np.arange(600) * 1.7)
    flex = 40.0 * (1 - np.exp(-0.6 * rng_t) * np.cos(2 * np.pi * 0.9 * rng_t))
    tip = 1.5 * np.exp(-0.6 * rng_t) * np.sin(2 * np.pi * 0.9 * rng_t) + 0.2 * rng_t
    period = lsc.swing_period(rng_t, flex)
    parts.append("// ---- helpers ----\n\n")
    parts.append(f64_slice("H_T", rng_t))
    parts.append(f64_slice("H_FLEX", flex))
    parts.append(f64_slice("H_TIP", tip))
    parts.append(f64_const("H_PERIOD", period))
    parts.append(f64_slice("H_RUNNING_MEAN", lsc.running_mean(rng_t, flex, period)))
    parts.append(f64_const("H_LOCKED_RMS", lsc.split_series(rng_t, tip, flex, period)["locked_rms"]))
    short = rng_t[:60]
    parts.append(f64_const("H_PERIOD_SHORT", lsc.swing_period(short, flex[:60])))

    # The eight-term score.
    subjects = [
        dict(L.HEALTHY_REF),
        {"R2n": 0.71, "N": 2.33, "phi_max_rad": 0.31, "omega_max_rad_s": 4.2,
         "omega_min_rad_s": -2.6, "f": 1.12, "area_pct": 41.5, L.LATERAL_KEY: 21.3},
        {"R2n": 1.05, "N": 6.0, "phi_max_rad": 0.9, "omega_max_rad_s": 6.1,
         "omega_min_rad_s": -5.0, "f": 0.85, "area_pct": 12.0, L.LATERAL_KEY: 3.2},
    ]
    parts.append("// ---- the eight-term score ----\n\n")
    for i, s in enumerate(subjects):
        parts.append(f64_slice(f"S{i}_PARAMS", [s[k] for k in L.KEYS]))
        terms = L.lateral_terms(s)
        parts.append(f64_slice(f"S{i}_TERMS", [terms[k] for k in L.KEYS]))
        parts.append(f64_const(f"S{i}_SCORE", L.lateral_score(s)))
    m = L.mean_params(subjects[1:])
    parts.append(f64_slice("MEAN12", [m[k] for k in L.KEYS]))
    parts.append(f64_const("MEAN12_SCORE", L.lateral_score(m)))
    parts.append(f64_slice("HEALTHY", [L.HEALTHY_REF[k] for k in L.KEYS]))

    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("".join(parts))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
