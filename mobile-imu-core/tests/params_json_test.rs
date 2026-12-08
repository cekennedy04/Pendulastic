//! Pins the key set `params_json::params_to_json` emits. This is the guard
//! against the defect found in the task-3 brief: a hand-formatted JSON
//! string that silently dropped `spasticity_type` because nothing under
//! `cargo test` could reach the formatter to notice. Every one of
//! `PtParams`' 20 scalar fields must show up as a JSON key, and
//! `spasticity_type` must serialise to one of its three Rust variant names.

#[path = "fixtures/golden.rs"]
mod golden;

use mobile_imu_core::ahrs::Vec3;
use mobile_imu_core::flex_axis::LateralMotion;
use mobile_imu_core::params_json::{
    axis_fit_to_json, lateral_motion_to_json, params_to_json, scoring_quality_to_json,
};
use mobile_imu_core::replay::{replay, Method, RawSample, ReplayConfig, Sensor};
use mobile_imu_core::scoring::{
    compute_pt_params, DriftCorrection, PtParams, QualityFlag, SpasticityType,
};

/// Same raw-log reconstruction `pipeline_test.rs` uses: chronological
/// accel/mag/gyro samples rebuilt from `gen_fixtures.py`'s golden trial.
fn xyz(flat: &[f64], i: usize) -> Vec3 {
    [flat[3 * i], flat[3 * i + 1], flat[3 * i + 2]]
}

fn raw_log() -> Vec<RawSample> {
    let n = golden::E2E_RAW_T.len();
    let mut out = Vec::with_capacity(2 * n + n / golden::E2E_MAG_STRIDE + 1);
    let mut mag_i = 0usize;
    for i in 0..n {
        let (t, ts_ms) = (golden::E2E_RAW_T[i], golden::E2E_RAW_TS_MS[i]);
        out.push(RawSample { t, ts_ms, sensor: Sensor::Accel, v: xyz(golden::E2E_RAW_ACCEL, i) });
        if i % golden::E2E_MAG_STRIDE == 0 {
            out.push(RawSample { t, ts_ms, sensor: Sensor::Mag, v: xyz(golden::E2E_RAW_MAG, mag_i) });
            mag_i += 1;
        }
        out.push(RawSample { t, ts_ms, sensor: Sensor::Gyro, v: xyz(golden::E2E_RAW_GYRO, i) });
    }
    out
}

/// The complete `PtParams` scalar field set, per the task-3 brief.
const EXPECTED_KEYS: &[&str] = &[
    "r2n",
    "n",
    "phi_max_ratio",
    "omega_max_n",
    "omega_min_n",
    "f",
    "area_ratio",
    "omega_peak_deg_s",
    "a0_deg",
    "a1_deg",
    "first_trough_depth",
    "neutral_deg",
    "neutral_deg_raw",
    "pre_release_deg",
    "quality_warn",
    "phi_negated",
    "spasticity_type",
    "p_plus",
    "p_minus",
    "p_total",
];

#[test]
fn all_twenty_scalar_fields_are_present_as_keys() {
    let cfg = ReplayConfig {
        beta: golden::E2E_BETA,
        ema_alpha: golden::E2E_EMA_ALPHA,
        method: Method::Relative,
        use_mag: false,
        release_override: None,
        // The golden run's footing (50 ms, no flex), which these fixtures pin.
        tick_s: mobile_imu_core::resample::TICK_S,
        flex_axis_capture: false,
        flex_axis_fit: mobile_imu_core::replay::FlexAxisFit::Opening,
    };
    let r = replay(&raw_log(), &cfg).expect("release must be detected");
    let p = compute_pt_params(&r.t, &r.angle_deg, None, false).expect("trial must be scorable");

    let json = params_to_json(&p);

    assert_eq!(
        EXPECTED_KEYS.len(),
        20,
        "the expected-key list itself must list all 20 fields"
    );
    for key in EXPECTED_KEYS {
        let needle = format!("\"{key}\":");
        assert!(
            json.contains(&needle),
            "missing key {key:?} in JSON payload: {json}"
        );
    }
}

#[test]
fn spasticity_type_serialises_to_one_of_its_three_variant_names() {
    let cfg = ReplayConfig {
        beta: golden::E2E_BETA,
        ema_alpha: golden::E2E_EMA_ALPHA,
        method: Method::Relative,
        use_mag: false,
        release_override: None,
        // The golden run's footing (50 ms, no flex), which these fixtures pin.
        tick_s: mobile_imu_core::resample::TICK_S,
        flex_axis_capture: false,
        flex_axis_fit: mobile_imu_core::replay::FlexAxisFit::Opening,
    };
    let r = replay(&raw_log(), &cfg).expect("release must be detected");
    let p = compute_pt_params(&r.t, &r.angle_deg, None, false).expect("trial must be scorable");

    let json = params_to_json(&p);

    let has_flexion = json.contains("\"spasticity_type\":\"Flexion\"");
    let has_extension = json.contains("\"spasticity_type\":\"Extension\"");
    let has_balanced = json.contains("\"spasticity_type\":\"Balanced\"");

    assert_eq!(
        [has_flexion, has_extension, has_balanced].iter().filter(|b| **b).count(),
        1,
        "spasticity_type must serialise to exactly one of Flexion/Extension/Balanced: {json}"
    );
}

/// A `PtParams` with plausible-looking finite values everywhere, so a test
/// can override just the fields it cares about. `compute_pt_params` has no
/// finiteness gate of its own (that lives in `score_waveform`, which
/// `TrialSession::finish` never calls), so a non-finite scalar reaching the
/// serialiser is a real path, not a hypothetical one.
fn finite_params() -> PtParams {
    PtParams {
        r2n: 0.5,
        n: 2.0,
        phi_max_ratio: 0.3,
        omega_max_n: 1.1,
        omega_min_n: -0.2,
        f: 1.0,
        area_ratio: 0.1,
        omega_peak_deg_s: 120.0,
        a0_deg: 30.0,
        a1_deg: 20.0,
        first_trough_depth: 5.0,
        neutral_deg: 175.0,
        neutral_deg_raw: 174.0,
        pre_release_deg: 90.0,
        quality_warn: false,
        phi_negated: false,
        spasticity_type: SpasticityType::Balanced,
        p_plus: 10.0,
        p_minus: 9.0,
        p_total: 19.0,
        phi: Vec::new(),
        ang_r: Vec::new(),
        t_r: Vec::new(),
        omega_s: Vec::new(),
        pk_i: Vec::new(),
        tr_i: Vec::new(),
        drift_correction: mobile_imu_core::scoring::DriftCorrection::None,
        drift_slope_deg_s: 0.0,
        drift_correction_rejected: None,
        quality_flags: Vec::new(),
        published: mobile_imu_core::scoring::PublishedParams {
            r2n: 0.9,
            n: 5.0,
            phi_max_rad: 0.6,
            omega_max_rad_s: 5.0,
            omega_min_rad_s: -4.0,
            f: 1.0,
            area_pct: 20.0,
            n_no_window: 6.0,
        },
    }
}

/// `Display` for `f64` prints `NaN`/`inf`/`-inf`, none of which are legal
/// JSON tokens (RFC 8259) — `JSON.parse` on the browser side would throw and
/// the whole result would be lost. Scatters NaN/inf/-inf across several
/// different fields (not just one) and checks the formatter neutralises all
/// of them to `null` while leaving the finite siblings, and the full key
/// set, untouched.
#[test]
fn non_finite_fields_serialise_as_json_null_not_as_illegal_tokens() {
    let mut p = finite_params();
    p.r2n = f64::NAN;
    p.omega_max_n = f64::INFINITY;
    p.omega_min_n = f64::NEG_INFINITY;
    p.f = f64::NAN;
    p.p_total = f64::INFINITY;

    let json = params_to_json(&p);

    // No illegal JSON token anywhere in the payload.
    assert!(!json.contains("NaN"), "output must not contain NaN: {json}");
    assert!(!json.contains("inf"), "output must not contain inf/-inf: {json}");

    // Each non-finite field serialised as `null`.
    for key in ["r2n", "omega_max_n", "omega_min_n", "f", "p_total"] {
        let needle = format!("\"{key}\":null");
        assert!(json.contains(&needle), "expected {key} to serialise as null: {json}");
    }

    // Finite siblings in the same struct are unaffected.
    assert!(json.contains("\"n\":2"), "finite field n must still be a number: {json}");
    assert!(json.contains("\"a0_deg\":30"), "finite field a0_deg must still be a number: {json}");
    assert!(
        json.contains("\"area_ratio\":0.1"),
        "finite field area_ratio must still be a number: {json}"
    );

    // All 20 keys are still present even with several fields nulled out.
    for key in EXPECTED_KEYS {
        let needle = format!("\"{key}\":");
        assert!(json.contains(&needle), "missing key {key:?} with non-finite fields present: {json}");
    }
}

#[test]
fn not_measured_lateral_motion_serialises_as_null_not_zeros() {
    // A consumer reading {"lateral_fraction":0.0} would take "measured, and
    // perfectly planar" from a trial that could not be assessed at all. The
    // two must not share a wire representation.
    assert_eq!(lateral_motion_to_json(None), "null");
}

#[test]
fn lateral_motion_serialises_both_fields() {
    let j = lateral_motion_to_json(Some(LateralMotion {
        fraction: 0.25,
        peak_deg_s: 42.5,
    }));
    assert_eq!(j, "{\"lateral_fraction\":0.25,\"lateral_peak_deg_s\":42.5}");
}

#[test]
fn scoring_quality_says_which_correction_and_which_flags() {
    let plain = finite_params();
    assert_eq!(
        scoring_quality_to_json(&plain),
        "{\"drift_correction\":\"none\",\"drift_slope_deg_s\":0,\"drift_correction_rejected\":null,\"quality_flags\":[]}"
    );
    let mut p = finite_params();
    p.drift_correction = DriftCorrection::None;
    p.drift_correction_rejected = Some(DriftCorrection::Tail);
    p.quality_flags = vec![
        QualityFlag::LargeDriftCorrection,
        QualityFlag::A0ExceedsCurveScoredUncorrected,
    ];
    assert_eq!(
        scoring_quality_to_json(&p),
        "{\"drift_correction\":\"none\",\"drift_slope_deg_s\":0,\"drift_correction_rejected\":\"tail\",\"quality_flags\":[\"large_drift_correction\",\"a0_exceeds_curve_scored_uncorrected\"]}"
    );
}

#[test]
fn the_axis_fit_report_serialises_with_its_flags_and_none_as_null() {
    use mobile_imu_core::flex_axis::AxisFitReport;
    assert_eq!(axis_fit_to_json(None), "null");
    let quiet = AxisFitReport { n_fit: 129, closed: true, late_n: 0, late_energy_ratio: 0.0, max_span_s: 0.26 };
    assert_eq!(
        axis_fit_to_json(Some(quiet)),
        r#"{"n_fit":129,"closed":true,"late_n":0,"late_energy_ratio":0,"max_span_s":0.26,"flags":[]}"#
    );
    let bad = AxisFitReport { n_fit: 7, closed: true, late_n: 129, late_energy_ratio: 36.5, max_span_s: 0.01 };
    assert_eq!(
        axis_fit_to_json(Some(bad)),
        r#"{"n_fit":7,"closed":true,"late_n":129,"late_energy_ratio":36.5,"max_span_s":0.01,"flags":["axis_fit_weak_then_motion","motion_after_swing_settled"]}"#
    );
}
