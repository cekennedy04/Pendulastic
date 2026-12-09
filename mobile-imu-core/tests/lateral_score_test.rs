//! The Pendulastic Lateral eight-term score against its Python reference
//! (`pendulastic_lateral_score.py`, via `fixtures/gen_lateral_fixtures.py`),
//! and its JSON contract.

#[path = "fixtures/golden_lateral.rs"]
mod golden;

use golden::*;
use mobile_imu_core::lateral_score::{
    healthy_ref, lateral_healthy_reference_json, lateral_score, lateral_score_from_trials_json,
    lateral_terms, mean_params, score_state, FORMULA_ID, KEYS, LATERAL_HEALTHY_REF_PCT,
};
use mobile_imu_core::published_score::{published_score, PublishedParams, PUBLISHED_HEALTHY_REF};

fn arr(s: &[f64]) -> [f64; 8] {
    s.try_into().unwrap()
}

fn close(tag: &str, got: f64, want: f64) {
    assert!((got - want).abs() <= 1e-12 * (1.0 + want.abs()), "{tag}: got {got}, want {want}");
}

#[test]
fn reference_is_the_published_one_plus_lateral() {
    assert_eq!(healthy_ref(), arr(HEALTHY));
    assert_eq!(LATERAL_HEALTHY_REF_PCT, 8.1);
    assert_eq!(KEYS[7], "lateral_locked_pct");
}

#[test]
fn terms_and_scores_match_the_reference() {
    let h = healthy_ref();
    for (i, (p, t, s)) in [
        (S0_PARAMS, S0_TERMS, S0_SCORE),
        (S1_PARAMS, S1_TERMS, S1_SCORE),
        (S2_PARAMS, S2_TERMS, S2_SCORE),
    ]
    .iter()
    .enumerate()
    {
        let got = lateral_terms(&arr(p), &h);
        for k in 0..8 {
            close(&format!("S{i} term {}", KEYS[k]), got[k], t[k]);
        }
        close(&format!("S{i} score"), lateral_score(&arr(p), &h), *s);
    }
    assert_eq!(S0_SCORE, 0.0);
}

#[test]
fn mean_matches_the_reference() {
    let m = mean_params(&[arr(S1_PARAMS), arr(S2_PARAMS)]).unwrap();
    for k in 0..8 {
        close(KEYS[k], m[k], MEAN12[k]);
    }
    close("mean score", lateral_score(&m, &healthy_ref()), MEAN12_SCORE);
    assert!(mean_params(&[]).is_none());
}

#[test]
fn seven_terms_are_seven_eighths_of_the_published_score() {
    let p = arr(S1_PARAMS);
    let pp = PublishedParams {
        r2n: p[0], n: p[1], phi_max_rad: p[2], omega_max_rad_s: p[3],
        omega_min_rad_s: p[4], f: p[5], area_pct: p[6], n_no_window: f64::NAN,
    };
    let mut at_ref = p;
    at_ref[7] = LATERAL_HEALTHY_REF_PCT;
    close(
        "7/8",
        lateral_score(&at_ref, &healthy_ref()),
        published_score(&pp, &PUBLISHED_HEALTHY_REF) * 7.0 / 8.0,
    );
}

#[test]
fn states() {
    assert_eq!(score_state(0.2, 2), "provisional");
    assert_eq!(score_state(0.2, 3), "no_band");
    assert_eq!(score_state(f64::NAN, 9), "unknown");
}

fn trial(p: &[f64], lateral: &str) -> String {
    format!(
        "{{\"R2n\":{},\"N\":{},\"phi_max_rad\":{},\"omega_max_rad_s\":{},\"omega_min_rad_s\":{},\
         \"f\":{},\"area_pct\":{},\"N_no_window\":3,\"lateral_locked_pct\":{lateral},\"note\":\"x\"}}",
        p[0], p[1], p[2], p[3], p[4], p[5], p[6]
    )
}

#[test]
fn json_scores_the_mean_and_counts_trials_without_lateral() {
    let a = trial(S1_PARAMS, &S1_PARAMS[7].to_string());
    let b = trial(S2_PARAMS, &S2_PARAMS[7].to_string());
    let c = trial(S2_PARAMS, "null");
    let d = trial(S2_PARAMS, "\"x\"");
    let j = lateral_score_from_trials_json(&format!("[{a},null,{b},{c},{d}]"));
    assert!(j.contains(&format!("\"formula\":\"{FORMULA_ID}\"")), "{j}");
    assert!(j.contains("\"n_trials\":2,"), "{j}");
    assert!(j.contains("\"n_trials_without_lateral\":2,"), "{j}");
    assert!(j.contains("\"state\":\"provisional\""), "{j}");
    let score: f64 = j.split("\"score\":").nth(1).unwrap().split(',').next().unwrap().parse().unwrap();
    close("json score", score, MEAN12_SCORE);
}

#[test]
fn json_three_trials_has_no_band() {
    let a = trial(S1_PARAMS, &S1_PARAMS[7].to_string());
    let j = lateral_score_from_trials_json(&format!("[{a},{a},{a}]"));
    assert!(j.contains("\"state\":\"no_band\""), "{j}");
    assert!(!j.contains("control_range"), "the eight-term score has no band: {j}");
}

#[test]
fn json_with_no_lateral_anywhere_scores_nothing() {
    let c = trial(S2_PARAMS, "null");
    let j = lateral_score_from_trials_json(&format!("[{c}]"));
    assert!(j.contains("\"n_trials\":0,"), "{j}");
    assert!(j.contains("\"n_trials_without_lateral\":1,"), "{j}");
    assert!(j.contains("\"score\":null"), "{j}");
    assert!(j.contains("\"state\":\"provisional\""), "{j}");
}

#[test]
fn json_refuses_a_trial_missing_a_published_parameter() {
    let j = lateral_score_from_trials_json("[{\"R2n\":1,\"lateral_locked_pct\":5}]");
    assert!(j.contains("\"state\":\"invalid_input\""), "{j}");
    assert!(j.contains("\"score\":null"), "{j}");
    assert!(j.contains("\"error\":\"trial 0: N is missing"), "{j}");
    for bad in ["", "{}", "[1]", "[{}", "[] x", "[{\"R2n\":\"a\\\"b\"}]"] {
        let j = lateral_score_from_trials_json(bad);
        assert!(j.contains("\"state\":\"invalid_input\""), "{bad}: {j}");
    }
}

#[test]
fn reference_json_has_eight_keys() {
    let j = lateral_healthy_reference_json();
    for k in KEYS {
        assert!(j.contains(&format!("\"{k}\":")), "{k}: {j}");
    }
    assert!(j.contains("\"lateral_locked_pct\":8.1"), "{j}");
    assert!(j.contains("\"min_trials_for_band\":3"), "{j}");
}
