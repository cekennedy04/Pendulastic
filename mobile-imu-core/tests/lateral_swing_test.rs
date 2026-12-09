//! The Pendulastic Lateral measure against its Python reference
//! (`pendulastic_lateral_score.py`), on synthetic raw logs
//! (`fixtures/gen_lateral_fixtures.py`).

#[path = "fixtures/golden_lateral.rs"]
mod golden;

use golden::*;
use mobile_imu_core::ahrs::{Quat, Vec3};
use mobile_imu_core::lateral_swing::{
    lateral_from_capture, lateral_swing_to_json, locked_rms, running_mean, swing_period,
    LateralSwing,
};
use mobile_imu_core::replay::{replay, replay_with_capture, RawSample, ReplayConfig, Sensor};
use mobile_imu_core::session::TrialSession;

fn xyz(flat: &[f64], i: usize) -> Vec3 {
    [flat[3 * i], flat[3 * i + 1], flat[3 * i + 2]]
}

fn log(t: &[f64], ts_ms: &[i64], accel: &[f64], gyro: &[f64]) -> Vec<RawSample> {
    assert_eq!(accel.len(), 3 * t.len());
    assert_eq!(gyro.len(), 3 * t.len());
    let mut out = Vec::with_capacity(2 * t.len());
    for i in 0..t.len() {
        out.push(RawSample { t: t[i], ts_ms: ts_ms[i], sensor: Sensor::Accel, v: xyz(accel, i) });
        out.push(RawSample { t: t[i], ts_ms: ts_ms[i], sensor: Sensor::Gyro, v: xyz(gyro, i) });
    }
    out
}

fn measure(samples: &[RawSample]) -> Option<LateralSwing> {
    let mut s = TrialSession::new(ReplayConfig::reference());
    for x in samples {
        s.push(*x);
    }
    s.lateral_swing()
}

/// |got - want| <= abs + rel * |want|.
fn close(tag: &str, got: f64, want: f64, rel: f64, abs: f64) {
    assert!(
        (got - want).abs() <= abs + rel * want.abs(),
        "{tag}: got {got}, want {want}"
    );
}

/// Every reported value against the reference. The window and the period
/// are exact up to float noise, the rest to 1e-9 relative (measured: 1e-14).
#[allow(clippy::too_many_arguments)]
fn check(
    tag: &str,
    got: Option<LateralSwing>,
    pct: f64,
    tip: f64,
    twist: f64,
    flex: f64,
    period: f64,
    share: f64,
    n: usize,
    w0: f64,
    w1: f64,
) {
    let g = got.unwrap_or_else(|| panic!("{tag}: not measured, the reference measured it"));
    close(&format!("{tag} locked_pct"), g.locked_pct, pct, 1e-9, 1e-10);
    close(&format!("{tag} tip_locked_rms"), g.tip_locked_rms, tip, 1e-9, 1e-10);
    close(&format!("{tag} twist_locked_rms"), g.twist_locked_rms, twist, 1e-9, 1e-10);
    close(&format!("{tag} flex_osc_rms"), g.flex_osc_rms, flex, 1e-9, 1e-9);
    close(&format!("{tag} period_s"), g.period_s, period, 1e-9, 0.0);
    close(&format!("{tag} axis_share"), g.axis_share, share, 1e-9, 1e-12);
    assert_eq!(g.n_samples, n, "{tag} n_samples");
    close(&format!("{tag} window_start_s"), g.window_start_s, w0, 0.0, 1e-9);
    close(&format!("{tag} window_end_s"), g.window_end_s, w1, 0.0, 1e-9);
}

#[test]
fn lat_planar_matches_the_reference() {
    let raw = log(LAT_PLANAR_T, LAT_PLANAR_TS_MS, LAT_PLANAR_ACCEL, LAT_PLANAR_GYRO);
    const { assert!(LAT_PLANAR_MEASURED) };
    check(
        "LAT_PLANAR",
        measure(&raw),
        LAT_PLANAR_LOCKED_PCT,
        LAT_PLANAR_TIP_LOCKED_RMS,
        LAT_PLANAR_TWIST_LOCKED_RMS,
        LAT_PLANAR_FLEX_OSC_RMS,
        LAT_PLANAR_PERIOD_S,
        LAT_PLANAR_AXIS_SHARE,
        LAT_PLANAR_N_SAMPLES,
        LAT_PLANAR_WINDOW_START_S,
        LAT_PLANAR_WINDOW_END_S,
    );
}

#[test]
fn lat_tip_matches_the_reference() {
    let raw = log(LAT_TIP_T, LAT_TIP_TS_MS, LAT_TIP_ACCEL, LAT_TIP_GYRO);
    const { assert!(LAT_TIP_MEASURED) };
    check(
        "LAT_TIP",
        measure(&raw),
        LAT_TIP_LOCKED_PCT,
        LAT_TIP_TIP_LOCKED_RMS,
        LAT_TIP_TWIST_LOCKED_RMS,
        LAT_TIP_FLEX_OSC_RMS,
        LAT_TIP_PERIOD_S,
        LAT_TIP_AXIS_SHARE,
        LAT_TIP_N_SAMPLES,
        LAT_TIP_WINDOW_START_S,
        LAT_TIP_WINDOW_END_S,
    );
}

#[test]
fn lat_twist_matches_the_reference() {
    let raw = log(LAT_TWIST_T, LAT_TWIST_TS_MS, LAT_TWIST_ACCEL, LAT_TWIST_GYRO);
    const { assert!(LAT_TWIST_MEASURED) };
    check(
        "LAT_TWIST",
        measure(&raw),
        LAT_TWIST_LOCKED_PCT,
        LAT_TWIST_TIP_LOCKED_RMS,
        LAT_TWIST_TWIST_LOCKED_RMS,
        LAT_TWIST_FLEX_OSC_RMS,
        LAT_TWIST_PERIOD_S,
        LAT_TWIST_AXIS_SHARE,
        LAT_TWIST_N_SAMPLES,
        LAT_TWIST_WINDOW_START_S,
        LAT_TWIST_WINDOW_END_S,
    );
}

#[test]
fn lat_both_matches_the_reference() {
    let raw = log(LAT_BOTH_T, LAT_BOTH_TS_MS, LAT_BOTH_ACCEL, LAT_BOTH_GYRO);
    const { assert!(LAT_BOTH_MEASURED) };
    check(
        "LAT_BOTH",
        measure(&raw),
        LAT_BOTH_LOCKED_PCT,
        LAT_BOTH_TIP_LOCKED_RMS,
        LAT_BOTH_TWIST_LOCKED_RMS,
        LAT_BOTH_FLEX_OSC_RMS,
        LAT_BOTH_PERIOD_S,
        LAT_BOTH_AXIS_SHARE,
        LAT_BOTH_N_SAMPLES,
        LAT_BOTH_WINDOW_START_S,
        LAT_BOTH_WINDOW_END_S,
    );
}

#[test]
fn lat_mounted_matches_the_reference() {
    let raw = log(LAT_MOUNTED_T, LAT_MOUNTED_TS_MS, LAT_MOUNTED_ACCEL, LAT_MOUNTED_GYRO);
    const { assert!(LAT_MOUNTED_MEASURED) };
    check(
        "LAT_MOUNTED",
        measure(&raw),
        LAT_MOUNTED_LOCKED_PCT,
        LAT_MOUNTED_TIP_LOCKED_RMS,
        LAT_MOUNTED_TWIST_LOCKED_RMS,
        LAT_MOUNTED_FLEX_OSC_RMS,
        LAT_MOUNTED_PERIOD_S,
        LAT_MOUNTED_AXIS_SHARE,
        LAT_MOUNTED_N_SAMPLES,
        LAT_MOUNTED_WINDOW_START_S,
        LAT_MOUNTED_WINDOW_END_S,
    );
}

#[test]
fn a_swing_too_small_is_not_measured() {
    let raw = log(LAT_SMALL_T, LAT_SMALL_TS_MS, LAT_SMALL_ACCEL, LAT_SMALL_GYRO);
    const { assert!(!LAT_SMALL_MEASURED) };
    let got = measure(&raw);
    assert!(
        got.is_none_or(|g| !g.locked_pct.is_finite()),
        "the reference refuses this swing; got {got:?}"
    );
    // Not measured is the JSON literal null, never 0 ("measured, planar").
    if got.is_none() {
        assert_eq!(lateral_swing_to_json(got), "null");
    }
}

#[test]
fn the_capture_matches_replay_trial() {
    let raw = log(LAT_MOUNTED_T, LAT_MOUNTED_TS_MS, LAT_MOUNTED_ACCEL, LAT_MOUNTED_GYRO);
    let (r, c) = replay_with_capture(&raw, &ReplayConfig::reference()).unwrap();
    assert_eq!(c.t.len(), CAP_N_TICKS);
    assert_eq!(c.quats.len(), CAP_N_TICKS);
    assert_eq!(c.t, r.t);
    for (j, &i) in CAP_IDX.iter().enumerate() {
        for k in 0..4 {
            let want = CAP_QUATS[4 * j + k];
            let got = c.quats[i][k];
            if want.is_nan() {
                assert!(got.is_nan(), "tick {i} component {k}: got {got}, want NaN");
            } else {
                close(&format!("tick {i} component {k}"), got, want, 0.0, 1e-9);
            }
        }
    }
    for (got, want) in c.q_zero.iter().zip(CAP_Q_ZERO) {
        close("q_zero", *got, *want, 0.0, 1e-12);
    }
    let g = c.g_zero.expect("gravity at the zero");
    assert_eq!(CAP_G_ZERO.len(), 3);
    for (got, want) in g.iter().zip(CAP_G_ZERO) {
        close("g_zero", *got, *want, 0.0, 1e-12);
    }
}

#[test]
fn capturing_changes_nothing_replay_returns() {
    let raw = log(LAT_BOTH_T, LAT_BOTH_TS_MS, LAT_BOTH_ACCEL, LAT_BOTH_GYRO);
    let cfg = ReplayConfig::reference();
    let plain = replay(&raw, &cfg).unwrap();
    let (with, _) = replay_with_capture(&raw, &cfg).unwrap();
    assert_eq!(plain.t, with.t);
    assert_eq!(plain.release_quat, with.release_quat);
    assert_eq!(plain.release_idx, with.release_idx);
    assert_eq!(plain.flex_axis, with.flex_axis);
    assert_eq!(plain.angle_deg.len(), with.angle_deg.len());
    for (a, b) in plain.angle_deg.iter().zip(&with.angle_deg) {
        assert!(a == b || (a.is_nan() && b.is_nan()));
    }
}

#[test]
fn helpers_match_numpy() {
    close("swing_period", swing_period(H_T, H_FLEX), H_PERIOD, 1e-12, 0.0);
    close("short swing_period", swing_period(&H_T[..60], &H_FLEX[..60]), H_PERIOD_SHORT, 0.0, 0.0);
    let rm = running_mean(H_T, H_FLEX, H_PERIOD);
    assert_eq!(rm.len(), H_RUNNING_MEAN.len());
    for (i, (g, w)) in rm.iter().zip(H_RUNNING_MEAN).enumerate() {
        close(&format!("running_mean[{i}]"), *g, *w, 1e-12, 1e-10);
    }
    close("locked_rms", locked_rms(H_T, H_TIP, H_FLEX, H_PERIOD), H_LOCKED_RMS, 1e-8, 1e-12);
}

#[test]
fn json_names_every_field_and_writes_null_for_a_non_number() {
    let l = LateralSwing {
        locked_pct: f64::NAN,
        tip_locked_rms: 0.5,
        twist_locked_rms: 0.25,
        flex_osc_rms: 2.0,
        period_s: 1.0,
        axis_share: 0.99,
        n_samples: 400,
        window_start_s: 2.0,
        window_end_s: 6.0,
    };
    let j = lateral_swing_to_json(Some(l));
    assert!(j.starts_with("{\"locked_pct\":null,"), "{j}");
    for k in [
        "tip_locked_rms", "twist_locked_rms", "flex_osc_rms", "period_s", "axis_share",
        "n_samples", "window_start_s", "window_end_s",
    ] {
        assert!(j.contains(&format!("\"{k}\":")), "{k} missing from {j}");
    }
}

#[test]
fn garbage_does_not_panic() {
    let mut s = TrialSession::new(ReplayConfig::reference());
    assert!(s.lateral_swing().is_none());
    for i in 0..200 {
        let t = i as f64 * 0.01;
        let v = if i % 3 == 0 { [f64::NAN, 1.0, f64::INFINITY] } else { [0.0, 0.0, 0.0] };
        s.push(RawSample { t, ts_ms: (t * 1000.0) as i64, sensor: Sensor::Accel, v });
        s.push(RawSample { t, ts_ms: (t * 1000.0) as i64, sensor: Sensor::Gyro, v });
    }
    let _ = s.lateral_swing();
}

#[test]
fn repeated_timestamps_do_not_overflow() {
    // A median time step of 0 makes the sample rate infinite. The window end
    // used to add i64::MAX to an index, which panics in a debug build.
    let n = 1500;
    let t: Vec<f64> = (0..n).map(|i| (i / 3) as f64 * 0.01).collect();
    let angle: Vec<f64> = t
        .iter()
        .map(|&s| {
            if s < 2.0 {
                0.0
            } else {
                45.0 * (-(s - 2.0) / 1.2).exp() * (std::f64::consts::TAU * (s - 2.0)).cos() - 45.0
            }
        })
        .collect();
    let quats: Vec<Quat> = angle
        .iter()
        .map(|a| {
            let h = a.to_radians() / 2.0;
            [h.cos(), h.sin(), 0.0, 0.0]
        })
        .collect();
    let _ = lateral_from_capture(&t, &angle, &quats, [1.0, 0.0, 0.0, 0.0], Some([0.0, 0.0, 1.0]));
}
