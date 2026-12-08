//! The published pendulum-test score (`published_score`, Popovic-Maneski 2018
//! eq. 1) against its Python reference `popovic_pt_score`, plus hand-worked
//! checks of the equation itself.
//!
//! Parity: for every scorable trial curve `gen_fixtures.py` emits, the seven
//! published parameters and `N_no_window` that `compute_pt_params` measures
//! must match `popovic_pt_score.popovic_params` on the same curve, and that
//! one trial's terms and score against `PUBLISHED_HEALTHY_REF` must match
//! `popovic_terms` / `popovic_score`. `TRIAL_STIFF` is excluded: the scorer
//! rejects it, so there is no curve to measure.

#[path = "fixtures/golden.rs"]
mod golden;

use mobile_imu_core::params_json::params_to_json;
use mobile_imu_core::published_score::{
    control_range_state, mean_published, published_healthy_reference_json, published_ref_to_json,
    published_score, published_score_from_trials_json, published_terms, published_to_json,
    PublishedParams, PublishedRef, CONTROL_RANGE_MAX, FORMULA_ID, KEYS, MIN_TRIALS_FOR_BAND,
    PUBLISHED_HEALTHY_REF,
};
use mobile_imu_core::scoring::compute_pt_params;

const TOL: f64 = 1e-9;

fn close(got: f64, want: f64, tol: f64, what: &str) {
    assert!(
        (got - want).abs() <= tol,
        "{what}: got {got}, want {want} (delta {:.3e})",
        (got - want).abs()
    );
}

// ---- parity with popovic_pt_score ---------------------------------------

/// The reference the goldens were scored against is written out twice, once
/// in `gen_fixtures.py` and once in `published_score.rs`. If they part, every
/// term golden below is a comparison against the wrong numbers.
#[test]
fn the_reference_in_the_crate_is_the_one_the_goldens_were_scored_against() {
    let h = PUBLISHED_HEALTHY_REF;
    assert_eq!(h.r2n, golden::PUBLISHED_HEALTHY_REF_R2N);
    assert_eq!(h.n, golden::PUBLISHED_HEALTHY_REF_N);
    assert_eq!(h.phi_max_rad, golden::PUBLISHED_HEALTHY_REF_PHI_MAX_RAD);
    assert_eq!(h.omega_max_rad_s, golden::PUBLISHED_HEALTHY_REF_OMEGA_MAX_RAD_S);
    assert_eq!(h.omega_min_rad_s, golden::PUBLISHED_HEALTHY_REF_OMEGA_MIN_RAD_S);
    assert_eq!(h.f, golden::PUBLISHED_HEALTHY_REF_F);
    assert_eq!(h.area_pct, golden::PUBLISHED_HEALTHY_REF_AREA_PCT);
}

fn check_trial(tag: &str, t: &[f64], ang: &[f64], want: PublishedParams, want_terms: [f64; 7], want_score: f64) {
    let p = compute_pt_params(t, ang, None, false)
        .unwrap_or_else(|| panic!("{tag}: expected a scorable trial"));
    let got = p.published;

    close(got.r2n, want.r2n, TOL, &format!("{tag} R2n"));
    // Counts are exact: a count that is off by one is off by one.
    assert_eq!(got.n, want.n, "{tag} N");
    assert_eq!(got.n_no_window, want.n_no_window, "{tag} N_no_window");
    close(got.phi_max_rad, want.phi_max_rad, TOL, &format!("{tag} phi_max_rad"));
    close(got.omega_max_rad_s, want.omega_max_rad_s, TOL, &format!("{tag} omega_max_rad_s"));
    close(got.omega_min_rad_s, want.omega_min_rad_s, TOL, &format!("{tag} omega_min_rad_s"));
    close(got.f, want.f, TOL, &format!("{tag} f"));
    close(got.area_pct, want.area_pct, TOL, &format!("{tag} area_pct"));

    let terms = published_terms(&got, &PUBLISHED_HEALTHY_REF);
    for (j, (key, value)) in terms.iter().enumerate() {
        assert_eq!(*key, KEYS[j], "{tag}: term order");
        close(*value, want_terms[j], TOL, &format!("{tag} term {key}"));
    }
    close(
        published_score(&got, &PUBLISHED_HEALTHY_REF),
        want_score,
        TOL,
        &format!("{tag} score"),
    );
}

macro_rules! parity_test {
    ($name:ident, $tag:literal, $t:ident, $ang:ident, $pre:ident) => {
        #[test]
        fn $name() {
            let g = $pre();
            check_trial($tag, golden::$t, golden::$ang, g.0, g.1, g.2);
        }
    };
}

macro_rules! golden_of {
    ($fn_name:ident, $r2n:ident, $n:ident, $phi:ident, $wmax:ident, $wmin:ident, $f:ident,
     $area:ident, $nnw:ident, $t_r2n:ident, $t_n:ident, $t_phi:ident, $t_wmax:ident,
     $t_wmin:ident, $t_f:ident, $t_area:ident, $score:ident) => {
        fn $fn_name() -> (PublishedParams, [f64; 7], f64) {
            (
                PublishedParams {
                    r2n: golden::$r2n,
                    n: golden::$n,
                    phi_max_rad: golden::$phi,
                    omega_max_rad_s: golden::$wmax,
                    omega_min_rad_s: golden::$wmin,
                    f: golden::$f,
                    area_pct: golden::$area,
                    n_no_window: golden::$nnw,
                },
                [
                    golden::$t_r2n,
                    golden::$t_n,
                    golden::$t_phi,
                    golden::$t_wmax,
                    golden::$t_wmin,
                    golden::$t_f,
                    golden::$t_area,
                ],
                golden::$score,
            )
        }
    };
}

golden_of!(
    g_swing,
    TRIAL_SWING_PUBLISHED_R2N, TRIAL_SWING_PUBLISHED_N, TRIAL_SWING_PUBLISHED_PHI_MAX_RAD,
    TRIAL_SWING_PUBLISHED_OMEGA_MAX_RAD_S, TRIAL_SWING_PUBLISHED_OMEGA_MIN_RAD_S,
    TRIAL_SWING_PUBLISHED_F, TRIAL_SWING_PUBLISHED_AREA_PCT, TRIAL_SWING_PUBLISHED_N_NO_WINDOW,
    TRIAL_SWING_PUBLISHED_TERM_R2N, TRIAL_SWING_PUBLISHED_TERM_N,
    TRIAL_SWING_PUBLISHED_TERM_PHI_MAX_RAD, TRIAL_SWING_PUBLISHED_TERM_OMEGA_MAX_RAD_S,
    TRIAL_SWING_PUBLISHED_TERM_OMEGA_MIN_RAD_S, TRIAL_SWING_PUBLISHED_TERM_F,
    TRIAL_SWING_PUBLISHED_TERM_AREA_PCT, TRIAL_SWING_PUBLISHED_SCORE
);
golden_of!(
    g_single_drop,
    TRIAL_SINGLE_DROP_PUBLISHED_R2N, TRIAL_SINGLE_DROP_PUBLISHED_N,
    TRIAL_SINGLE_DROP_PUBLISHED_PHI_MAX_RAD, TRIAL_SINGLE_DROP_PUBLISHED_OMEGA_MAX_RAD_S,
    TRIAL_SINGLE_DROP_PUBLISHED_OMEGA_MIN_RAD_S, TRIAL_SINGLE_DROP_PUBLISHED_F,
    TRIAL_SINGLE_DROP_PUBLISHED_AREA_PCT, TRIAL_SINGLE_DROP_PUBLISHED_N_NO_WINDOW,
    TRIAL_SINGLE_DROP_PUBLISHED_TERM_R2N, TRIAL_SINGLE_DROP_PUBLISHED_TERM_N,
    TRIAL_SINGLE_DROP_PUBLISHED_TERM_PHI_MAX_RAD,
    TRIAL_SINGLE_DROP_PUBLISHED_TERM_OMEGA_MAX_RAD_S,
    TRIAL_SINGLE_DROP_PUBLISHED_TERM_OMEGA_MIN_RAD_S, TRIAL_SINGLE_DROP_PUBLISHED_TERM_F,
    TRIAL_SINGLE_DROP_PUBLISHED_TERM_AREA_PCT, TRIAL_SINGLE_DROP_PUBLISHED_SCORE
);
golden_of!(
    g_noisy_tail,
    TRIAL_NOISY_TAIL_PUBLISHED_R2N, TRIAL_NOISY_TAIL_PUBLISHED_N,
    TRIAL_NOISY_TAIL_PUBLISHED_PHI_MAX_RAD, TRIAL_NOISY_TAIL_PUBLISHED_OMEGA_MAX_RAD_S,
    TRIAL_NOISY_TAIL_PUBLISHED_OMEGA_MIN_RAD_S, TRIAL_NOISY_TAIL_PUBLISHED_F,
    TRIAL_NOISY_TAIL_PUBLISHED_AREA_PCT, TRIAL_NOISY_TAIL_PUBLISHED_N_NO_WINDOW,
    TRIAL_NOISY_TAIL_PUBLISHED_TERM_R2N, TRIAL_NOISY_TAIL_PUBLISHED_TERM_N,
    TRIAL_NOISY_TAIL_PUBLISHED_TERM_PHI_MAX_RAD,
    TRIAL_NOISY_TAIL_PUBLISHED_TERM_OMEGA_MAX_RAD_S,
    TRIAL_NOISY_TAIL_PUBLISHED_TERM_OMEGA_MIN_RAD_S, TRIAL_NOISY_TAIL_PUBLISHED_TERM_F,
    TRIAL_NOISY_TAIL_PUBLISHED_TERM_AREA_PCT, TRIAL_NOISY_TAIL_PUBLISHED_SCORE
);
golden_of!(
    g_low_amp,
    TRIAL_LOW_AMP_PUBLISHED_R2N, TRIAL_LOW_AMP_PUBLISHED_N, TRIAL_LOW_AMP_PUBLISHED_PHI_MAX_RAD,
    TRIAL_LOW_AMP_PUBLISHED_OMEGA_MAX_RAD_S, TRIAL_LOW_AMP_PUBLISHED_OMEGA_MIN_RAD_S,
    TRIAL_LOW_AMP_PUBLISHED_F, TRIAL_LOW_AMP_PUBLISHED_AREA_PCT,
    TRIAL_LOW_AMP_PUBLISHED_N_NO_WINDOW, TRIAL_LOW_AMP_PUBLISHED_TERM_R2N,
    TRIAL_LOW_AMP_PUBLISHED_TERM_N, TRIAL_LOW_AMP_PUBLISHED_TERM_PHI_MAX_RAD,
    TRIAL_LOW_AMP_PUBLISHED_TERM_OMEGA_MAX_RAD_S, TRIAL_LOW_AMP_PUBLISHED_TERM_OMEGA_MIN_RAD_S,
    TRIAL_LOW_AMP_PUBLISHED_TERM_F, TRIAL_LOW_AMP_PUBLISHED_TERM_AREA_PCT,
    TRIAL_LOW_AMP_PUBLISHED_SCORE
);
golden_of!(
    g_lift_hold,
    TRIAL_LIFT_HOLD_PUBLISHED_R2N, TRIAL_LIFT_HOLD_PUBLISHED_N,
    TRIAL_LIFT_HOLD_PUBLISHED_PHI_MAX_RAD, TRIAL_LIFT_HOLD_PUBLISHED_OMEGA_MAX_RAD_S,
    TRIAL_LIFT_HOLD_PUBLISHED_OMEGA_MIN_RAD_S, TRIAL_LIFT_HOLD_PUBLISHED_F,
    TRIAL_LIFT_HOLD_PUBLISHED_AREA_PCT, TRIAL_LIFT_HOLD_PUBLISHED_N_NO_WINDOW,
    TRIAL_LIFT_HOLD_PUBLISHED_TERM_R2N, TRIAL_LIFT_HOLD_PUBLISHED_TERM_N,
    TRIAL_LIFT_HOLD_PUBLISHED_TERM_PHI_MAX_RAD, TRIAL_LIFT_HOLD_PUBLISHED_TERM_OMEGA_MAX_RAD_S,
    TRIAL_LIFT_HOLD_PUBLISHED_TERM_OMEGA_MIN_RAD_S, TRIAL_LIFT_HOLD_PUBLISHED_TERM_F,
    TRIAL_LIFT_HOLD_PUBLISHED_TERM_AREA_PCT, TRIAL_LIFT_HOLD_PUBLISHED_SCORE
);
golden_of!(
    g_e2e,
    TRIAL_E2E_PUBLISHED_R2N, TRIAL_E2E_PUBLISHED_N, TRIAL_E2E_PUBLISHED_PHI_MAX_RAD,
    TRIAL_E2E_PUBLISHED_OMEGA_MAX_RAD_S, TRIAL_E2E_PUBLISHED_OMEGA_MIN_RAD_S,
    TRIAL_E2E_PUBLISHED_F, TRIAL_E2E_PUBLISHED_AREA_PCT, TRIAL_E2E_PUBLISHED_N_NO_WINDOW,
    TRIAL_E2E_PUBLISHED_TERM_R2N, TRIAL_E2E_PUBLISHED_TERM_N,
    TRIAL_E2E_PUBLISHED_TERM_PHI_MAX_RAD, TRIAL_E2E_PUBLISHED_TERM_OMEGA_MAX_RAD_S,
    TRIAL_E2E_PUBLISHED_TERM_OMEGA_MIN_RAD_S, TRIAL_E2E_PUBLISHED_TERM_F,
    TRIAL_E2E_PUBLISHED_TERM_AREA_PCT, TRIAL_E2E_PUBLISHED_SCORE
);

parity_test!(swing_matches_popovic_pt_score, "TRIAL_SWING", TRIAL_SWING_T, TRIAL_SWING_ANG, g_swing);
parity_test!(
    single_drop_matches_popovic_pt_score,
    "TRIAL_SINGLE_DROP",
    TRIAL_SINGLE_DROP_T,
    TRIAL_SINGLE_DROP_ANG,
    g_single_drop
);
parity_test!(
    noisy_tail_matches_popovic_pt_score,
    "TRIAL_NOISY_TAIL",
    TRIAL_NOISY_TAIL_T,
    TRIAL_NOISY_TAIL_ANG,
    g_noisy_tail
);
parity_test!(low_amp_matches_popovic_pt_score, "TRIAL_LOW_AMP", TRIAL_LOW_AMP_T, TRIAL_LOW_AMP_ANG, g_low_amp);
parity_test!(
    lift_hold_matches_popovic_pt_score,
    "TRIAL_LIFT_HOLD",
    TRIAL_LIFT_HOLD_T,
    TRIAL_LIFT_HOLD_ANG,
    g_lift_hold
);
parity_test!(e2e_matches_popovic_pt_score, "TRIAL_E2E", TRIAL_E2E_T, TRIAL_E2E_ANG, g_e2e);

/// The fixtures must reach both branches of the port: a trial with a first
/// minimum and one without (A1 to the curve's lowest point, area from the
/// release). Otherwise the parity above pins half of it.
#[test]
fn the_fixtures_cover_both_the_trough_and_the_no_trough_branch() {
    let with = compute_pt_params(golden::TRIAL_SWING_T, golden::TRIAL_SWING_ANG, None, false).unwrap();
    assert!(with.first_trough_depth > 0.0, "TRIAL_SWING should have a first minimum");
    let without =
        compute_pt_params(golden::TRIAL_SINGLE_DROP_T, golden::TRIAL_SINGLE_DROP_ANG, None, false).unwrap();
    assert_eq!(without.first_trough_depth, 0.0, "TRIAL_SINGLE_DROP should have none");
    assert_eq!(without.published.n, 0.0);
    assert_eq!(without.published.phi_max_rad, 0.0);
}

// ---- the equation, by hand ----------------------------------------------

fn healthy_subject() -> PublishedParams {
    let h = PUBLISHED_HEALTHY_REF;
    PublishedParams {
        r2n: h.r2n,
        n: h.n,
        phi_max_rad: h.phi_max_rad,
        omega_max_rad_s: h.omega_max_rad_s,
        omega_min_rad_s: h.omega_min_rad_s,
        f: h.f,
        area_pct: h.area_pct,
        n_no_window: h.n,
    }
}

type Field = fn(&mut PublishedParams) -> &mut f64;

/// The six relative parameters, in the paper's order, with their healthy value.
fn relative_fields() -> [(&'static str, Field, f64); 6] {
    let h = PUBLISHED_HEALTHY_REF;
    [
        ("R2n", |p| &mut p.r2n, h.r2n),
        ("N", |p| &mut p.n, h.n),
        ("phi_max_rad", |p| &mut p.phi_max_rad, h.phi_max_rad),
        ("omega_max_rad_s", |p| &mut p.omega_max_rad_s, h.omega_max_rad_s),
        ("omega_min_rad_s", |p| &mut p.omega_min_rad_s, h.omega_min_rad_s),
        ("f", |p| &mut p.f, h.f),
    ]
}

#[test]
fn the_constants_are_the_ones_the_brief_fixed() {
    assert_eq!(FORMULA_ID, "popovic2018-eq1");
    assert_eq!(MIN_TRIALS_FOR_BAND, 3);
    assert_eq!(CONTROL_RANGE_MAX, 0.25);
    assert_eq!(
        PUBLISHED_HEALTHY_REF,
        PublishedRef {
            r2n: 0.9285,
            n: 5.0333,
            phi_max_rad: 0.6486,
            omega_max_rad_s: 5.2490,
            omega_min_rad_s: -4.0946,
            f: 0.9072,
            area_pct: 22.8475,
        }
    );
    assert_eq!(
        KEYS,
        ["R2n", "N", "phi_max_rad", "omega_max_rad_s", "omega_min_rad_s", "f", "area_pct"]
    );
}

#[test]
fn a_subject_at_the_healthy_means_scores_zero() {
    let s = healthy_subject();
    for (key, value) in published_terms(&s, &PUBLISHED_HEALTHY_REF) {
        assert_eq!(value, 0.0, "{key}");
    }
    assert_eq!(published_score(&s, &PUBLISHED_HEALTHY_REF), 0.0);
}

#[test]
fn halving_one_relative_parameter_costs_half_of_one_seventh() {
    for (j, (key, field, h)) in relative_fields().into_iter().enumerate() {
        let mut s = healthy_subject();
        *field(&mut s) = 0.5 * h;
        let terms = published_terms(&s, &PUBLISHED_HEALTHY_REF);
        assert_eq!(terms[j].0, key);
        close(terms[j].1, 0.5 / 7.0, 1e-12, key);
        for (k, (other, v)) in terms.iter().enumerate() {
            if k != j {
                assert_eq!(*v, 0.0, "{key} moved {other}");
            }
        }
        close(published_score(&s, &PUBLISHED_HEALTHY_REF), 0.5 / 7.0, 1e-12, key);
    }
}

#[test]
fn the_area_term_is_a_difference_of_percentages_over_seven_hundred() {
    let healthy = PublishedRef { area_pct: 10.0, ..PUBLISHED_HEALTHY_REF };
    let mut s = healthy_subject();
    s.area_pct = 80.0;
    let terms = published_terms(&s, &healthy);
    assert_eq!(terms[6].0, "area_pct");
    close(terms[6].1, 0.1, 1e-12, "area term (80 - 10) / 700");
    close(published_score(&s, &healthy), 0.1, 1e-12, "score");
}

#[test]
fn every_term_is_two_sided() {
    for (j, (key, field, h)) in relative_fields().into_iter().enumerate() {
        let (mut above, mut below) = (healthy_subject(), healthy_subject());
        *field(&mut above) = 1.3 * h;
        *field(&mut below) = 0.7 * h;
        let a = published_terms(&above, &PUBLISHED_HEALTHY_REF)[j].1;
        let b = published_terms(&below, &PUBLISHED_HEALTHY_REF)[j].1;
        close(a, 0.3 / 7.0, 1e-12, key);
        close(b, 0.3 / 7.0, 1e-12, key);
    }
    let (mut above, mut below) = (healthy_subject(), healthy_subject());
    above.area_pct = PUBLISHED_HEALTHY_REF.area_pct + 14.0;
    below.area_pct = PUBLISHED_HEALTHY_REF.area_pct - 14.0;
    close(published_terms(&above, &PUBLISHED_HEALTHY_REF)[6].1, 0.02, 1e-12, "area above");
    close(published_terms(&below, &PUBLISHED_HEALTHY_REF)[6].1, 0.02, 1e-12, "area below");
}

/// The healthy omega_min is negative. Dividing by it unsigned would make the
/// term negative and let it cancel the others.
#[test]
fn a_negative_healthy_value_still_gives_a_positive_term() {
    let mut s = healthy_subject();
    s.omega_min_rad_s = 0.0;
    let term = published_terms(&s, &PUBLISHED_HEALTHY_REF)[4];
    assert_eq!(term.0, "omega_min_rad_s");
    close(term.1, 1.0 / 7.0, 1e-12, "omega_min at zero");
}

/// `[R2n, N, phi_max_rad, omega_max_rad_s, omega_min_rad_s, f, area_pct,
/// N_no_window]`.
fn trial(v: [f64; 8]) -> PublishedParams {
    PublishedParams {
        r2n: v[0],
        n: v[1],
        phi_max_rad: v[2],
        omega_max_rad_s: v[3],
        omega_min_rad_s: v[4],
        f: v[5],
        area_pct: v[6],
        n_no_window: v[7],
    }
}

#[test]
fn the_subject_value_is_the_mean_of_each_parameter_over_the_trials() {
    assert_eq!(mean_published(&[]), None);
    let trials = [
        trial([0.8, 4.0, 0.5, 5.0, -4.0, 0.9, 10.0, 5.0]),
        trial([1.0, 5.0, 0.6, 6.0, -5.0, 1.0, 20.0, 6.0]),
        trial([1.2, 9.0, 0.7, 7.0, -3.0, 1.1, 60.0, 10.0]),
    ];
    let m = mean_published(&trials).unwrap();
    close(m.r2n, 1.0, 1e-12, "r2n");
    close(m.n, 6.0, 1e-12, "n");
    close(m.phi_max_rad, 0.6, 1e-12, "phi");
    close(m.omega_max_rad_s, 6.0, 1e-12, "wmax");
    close(m.omega_min_rad_s, -4.0, 1e-12, "wmin");
    close(m.f, 1.0, 1e-12, "f");
    close(m.area_pct, 30.0, 1e-12, "area");
    close(m.n_no_window, 7.0, 1e-12, "n_no_window");
    assert_eq!(mean_published(&trials[..1]), Some(trials[0]));
}

/// The score of the mean is not the mean of the scores: two trials either
/// side of healthy average to healthy. Scoring per trial and averaging would
/// be a different instrument from the paper's.
#[test]
fn the_score_is_taken_on_the_mean_not_averaged_over_trials() {
    let h = PUBLISHED_HEALTHY_REF;
    let (mut lo, mut hi) = (healthy_subject(), healthy_subject());
    lo.n = h.n - 2.0;
    hi.n = h.n + 2.0;
    let m = mean_published(&[lo, hi]).unwrap();
    close(published_score(&m, &h), 0.0, 1e-12, "score of the mean");
    assert!(published_score(&lo, &h) > 0.05);
}

#[test]
fn the_band_needs_three_trials_and_closes_at_a_quarter() {
    assert_eq!(control_range_state(0.0, 2), "provisional");
    assert_eq!(control_range_state(0.9, 2), "provisional");
    assert_eq!(control_range_state(0.1, 0), "provisional");
    assert_eq!(control_range_state(0.25, 3), "within_control_range");
    assert_eq!(control_range_state(0.2501, 3), "outside_control_range");
    assert_eq!(control_range_state(0.0, 7), "within_control_range");
    // Not a number is neither side of the line, whatever the trial count.
    assert_eq!(control_range_state(f64::NAN, 3), "unknown");
    assert_eq!(control_range_state(f64::INFINITY, 1), "unknown");
}

// ---- JSON ---------------------------------------------------------------

#[test]
fn one_trial_serialises_under_the_reference_keys() {
    let j = published_to_json(&trial([0.5, 2.0, 0.25, 4.5, -3.5, 1.0, 12.5, 3.0]));
    assert_eq!(
        j,
        r#"{"R2n":0.5,"N":2,"phi_max_rad":0.25,"omega_max_rad_s":4.5,"omega_min_rad_s":-3.5,"f":1,"area_pct":12.5,"N_no_window":3}"#
    );
    let nulls = published_to_json(&PublishedParams::NOT_COMPUTED);
    assert!(!nulls.contains("NaN"), "{nulls}");
    assert!(nulls.contains("\"R2n\":null") && nulls.contains("\"N_no_window\":null"), "{nulls}");
}

#[test]
fn the_reference_serialises_as_visible_numbers() {
    let bare = r#"{"R2n":0.9285,"N":5.0333,"phi_max_rad":0.6486,"omega_max_rad_s":5.249,"omega_min_rad_s":-4.0946,"f":0.9072,"area_pct":22.8475}"#;
    assert_eq!(published_ref_to_json(&PUBLISHED_HEALTHY_REF), bare);
    assert_eq!(
        published_healthy_reference_json(),
        format!(
            r#"{{"formula":"popovic2018-eq1","reference":{bare},"control_range_max":0.25,"min_trials_for_band":3}}"#
        )
    );
}

#[test]
fn a_trial_payload_carries_its_published_parameters() {
    let p = compute_pt_params(golden::TRIAL_SWING_T, golden::TRIAL_SWING_ANG, None, false).unwrap();
    let json = params_to_json(&p);
    let nested = format!("\"published\":{}}}", published_to_json(&p.published));
    assert!(json.ends_with(&nested), "{json}");
}

#[test]
fn three_healthy_trials_score_zero_and_sit_within_the_control_range() {
    let one = published_to_json(&healthy_subject());
    let out = published_score_from_trials_json(&format!("[{one},{one},{one}]"));
    let bare = published_ref_to_json(&PUBLISHED_HEALTHY_REF);
    assert_eq!(
        out,
        format!(
            concat!(
                r#"{{"formula":"popovic2018-eq1","n_trials":3,"mean":{one},"#,
                r#""terms":{{"R2n":0,"N":0,"phi_max_rad":0,"omega_max_rad_s":0,"omega_min_rad_s":0,"f":0,"area_pct":0}},"#,
                r#""score":0,"state":"within_control_range","healthy":{bare},"control_range_max":0.25}}"#
            ),
            one = one,
            bare = bare
        )
    );
}

/// What `published_to_json` writes for a scored trial, `published_score_
/// from_trials_json` reads back to the same score the structs give.
#[test]
fn the_json_path_agrees_with_the_struct_path_on_real_trials() {
    let trials: Vec<PublishedParams> = [
        (golden::TRIAL_SWING_T, golden::TRIAL_SWING_ANG),
        (golden::TRIAL_LOW_AMP_T, golden::TRIAL_LOW_AMP_ANG),
        (golden::TRIAL_E2E_T, golden::TRIAL_E2E_ANG),
    ]
    .iter()
    .map(|(t, a)| compute_pt_params(t, a, None, false).unwrap().published)
    .collect();
    let body: Vec<String> = trials.iter().map(published_to_json).collect();
    let out = published_score_from_trials_json(&format!("[{}]", body.join(",")));

    let mean = mean_published(&trials).unwrap();
    let score = published_score(&mean, &PUBLISHED_HEALTHY_REF);
    assert!(out.contains("\"n_trials\":3"), "{out}");
    assert!(out.contains(&format!("\"mean\":{}", published_to_json(&mean))), "{out}");
    assert!(out.contains(&format!("\"score\":{score},")), "{out}");
    assert!(
        out.contains(&format!("\"state\":\"{}\"", control_range_state(score, 3))),
        "{out}"
    );
}

#[test]
fn fewer_than_three_trials_is_provisional_and_none_scores_nothing() {
    let mut far = healthy_subject();
    far.n = 0.0;
    let one = published_to_json(&far);
    let two = published_score_from_trials_json(&format!("[{one}, {one}]"));
    assert!(two.contains("\"n_trials\":2") && two.contains("\"state\":\"provisional\""), "{two}");
    let three = published_score_from_trials_json(&format!("[{one},{one},{one}]"));
    assert!(three.contains("\"state\":\"within_control_range\""), "{three}"); // 1/7 < 0.25

    for empty in ["[]", " [ ] ", "[null]"] {
        let out = published_score_from_trials_json(empty);
        assert!(
            out.contains(r#""n_trials":0,"mean":null,"terms":null,"score":null,"state":"provisional""#),
            "{empty} -> {out}"
        );
    }
}

#[test]
fn the_reader_takes_whitespace_extra_fields_exponents_and_skips_null_trials() {
    let text = r#"
      [ null,
        { "id": "a\"b", "tags": [1, {"N": 99}], "nested": {"N": 99}, "ok": true,
          "R2n": 9.285e-1, "N": 5.0333, "phi_max_rad": 0.6486,
          "omega_max_rad_s": 5.2490, "omega_min_rad_s": -4.0946,
          "f": 0.9072, "area_pct": 22.8475 } ]"#;
    let out = published_score_from_trials_json(text);
    assert!(out.contains("\"n_trials\":1"), "{out}");
    assert!(out.contains("\"score\":0,"), "{out}");
    // N_no_window was absent: reported as null, not invented.
    assert!(out.contains("\"N_no_window\":null"), "{out}");
}

#[test]
fn input_that_cannot_be_averaged_is_refused_not_scored_on_what_was_readable() {
    let good = published_to_json(&healthy_subject());
    let missing = r#"{"R2n":1,"N":5,"phi_max_rad":0.6,"omega_max_rad_s":5,"omega_min_rad_s":-4,"f":0.9}"#;
    let null_n = good.replacen("\"N\":5.0333", "\"N\":null", 1);
    assert!(null_n.contains("\"N\":null"));
    for bad in [
        "",
        "{}",
        "[1]",
        "[{]",
        &format!("[{good}"),
        &format!("[{good}] x"),
        &format!("[{good},{missing}]"),
        &format!("[{null_n}]"),
    ] {
        let out = published_score_from_trials_json(bad);
        assert!(
            out.contains(r#""score":null,"state":"invalid_input""#) && out.contains("\"error\":\""),
            "{bad:?} -> {out}"
        );
    }
    let out = published_score_from_trials_json(&format!("[{good},{missing}]"));
    assert!(out.contains("trial 1: area_pct is missing"), "{out}");
}
