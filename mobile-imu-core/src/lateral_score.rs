//! The Pendulastic Lateral app's PT score. It is equation (1) of
//! Popovic-Maneski et al. 2018 ([`crate::published_score`]) with lateral swing
//! ([`crate::lateral_swing`]) as an eighth term of the same shape as the
//! paper's relative terms, and every term divided by 8. Ported from
//! `pendulastic_lateral_score.py`. Plan:
//! `docs/plans/2026-12-09-001-plan-pendulastic-lateral-app.md`.
//!
//! ```text
//! PT8 = sum_k |x_k - x_k,H| / (8 |x_k,H|)   (R2n, N, phi, wmax, wmin, f)
//!     + |area - area_H| / (8 * 100)
//!     + |L - L_H| / (8 L_H)                 (L = lateral swing, %)
//! ```
//!
//! So PT8 = (7/8) PT7 + |L - L_H| / (8 L_H).
//!
//! The seven-term score, its reference and its control band are untouched.
//! This module adds a score; it changes none.

use crate::params_json::fmt_f64;
use crate::published_score::{Reader, PUBLISHED_HEALTHY_REF};

/// `pendulastic_lateral_score.FORMULA_ID`.
pub const FORMULA_ID: &str = "popovic2018-eq1+lateral-locked-pct-v1";

/// The eighth key.
pub const LATERAL_KEY: &str = "lateral_locked_pct";

/// The seven published keys in the paper's order, then lateral swing.
pub const KEYS: [&str; 8] = [
    "R2n",
    "N",
    "phi_max_rad",
    "omega_max_rad_s",
    "omega_min_rad_s",
    "f",
    "area_pct",
    LATERAL_KEY,
];

/// `pendulastic_lateral_score.N_TERMS`.
const N_TERMS: f64 = 8.0;

/// Median over the 9 control participants of motion in step with the swing,
/// % of the flexion swing, OptiTrack shank plate
/// (docs/reports/2026-12-01-lateral-swing-components.md, table C7; range 5.1
/// to 13.2). The same source as [`PUBLISHED_HEALTHY_REF`]. It has not been
/// checked on the phone: fewer than three controls have phone recordings.
pub const LATERAL_HEALTHY_REF_PCT: f64 = 8.1;

/// Fewer trials than this and the mean is not the paper's mean of three.
pub const MIN_TRIALS_FOR_BAND: usize = 3;

/// The healthy reference, in [`KEYS`] order.
pub fn healthy_ref() -> [f64; 8] {
    let h = PUBLISHED_HEALTHY_REF;
    [
        h.r2n,
        h.n,
        h.phi_max_rad,
        h.omega_max_rad_s,
        h.omega_min_rad_s,
        h.f,
        h.area_pct,
        LATERAL_HEALTHY_REF_PCT,
    ]
}

/// `pendulastic_lateral_score.lateral_terms`, in [`KEYS`] order. A zero
/// healthy value gives a non-finite term (serialised `null`) rather than a
/// panic; the reference here has none.
pub fn lateral_terms(subject: &[f64; 8], healthy: &[f64; 8]) -> [f64; 8] {
    let mut out = [0.0; 8];
    for k in 0..8 {
        out[k] = if k == 6 {
            (subject[k] - healthy[k]).abs() / (N_TERMS * 100.0)
        } else {
            (subject[k] - healthy[k]).abs() / (N_TERMS * healthy[k].abs())
        };
    }
    out
}

/// `pendulastic_lateral_score.lateral_score`: the sum, in [`KEYS`] order.
pub fn lateral_score(subject: &[f64; 8], healthy: &[f64; 8]) -> f64 {
    lateral_terms(subject, healthy)
        .iter()
        .fold(0.0, |acc, v| acc + v)
}

/// The mean of each parameter over the trials. `None` for no trials.
pub fn mean_params(trials: &[[f64; 8]]) -> Option<[f64; 8]> {
    if trials.is_empty() {
        return None;
    }
    let n = trials.len() as f64;
    let mut out = [0.0; 8];
    for (k, o) in out.iter_mut().enumerate() {
        *o = trials.iter().map(|t| t[k]).sum::<f64>() / n;
    }
    Some(out)
}

/// `pendulastic_lateral_score.score_state`: `"provisional"` under
/// [`MIN_TRIALS_FOR_BAND`] trials, else `"no_band"`. The eight-term score has
/// no control range yet and none is invented. `"unknown"` for a non-number.
pub fn score_state(score: f64, n_trials: usize) -> &'static str {
    if !score.is_finite() {
        "unknown"
    } else if n_trials < MIN_TRIALS_FOR_BAND {
        "provisional"
    } else {
        "no_band"
    }
}

fn keyed_json(v: &[f64; 8]) -> String {
    let items: Vec<String> = KEYS
        .iter()
        .zip(v)
        .map(|(k, x)| format!("\"{k}\":{}", fmt_f64(*x)))
        .collect();
    format!("{{{}}}", items.join(","))
}

/// The reference, for a screen to print as visible numbers:
/// `{"formula":..,"reference":{..8 keys..},"min_trials_for_band":3}`.
pub fn lateral_healthy_reference_json() -> String {
    format!(
        "{{\"formula\":\"{}\",\"reference\":{},\"min_trials_for_band\":{}}}",
        FORMULA_ID,
        keyed_json(&healthy_ref()),
        MIN_TRIALS_FOR_BAND
    )
}

/// The eight-term score for one leg from its trials.
///
/// `trials_json` is a JSON array of per-trial objects, each carrying the seven
/// published parameters (as `finish` emits them under `published`) and
/// `lateral_locked_pct`. Reply:
///
/// ```text
/// {"formula":..,"n_trials":3,"n_trials_without_lateral":1,
///  "mean":{..8 keys..},"terms":{..8 keys..},"score":0.21,"state":"no_band",
///  "healthy":{..8 keys..}}
/// ```
///
/// - A `null` element is skipped, as the seven-term path skips it.
/// - A trial whose lateral value is missing, `null` or not finite is left
///   out of the mean and counted in `n_trials_without_lateral`. It is never
///   scored on seven of the eight terms.
/// - A trial missing one of the seven published parameters, or text that is
///   not an array of objects, is invalid input, as in the seven-term path:
///   `mean`/`terms`/`score` are `null`, `state` is `"invalid_input"`, and an
///   `"error"` string is added.
/// - With no scorable trial left, `mean`/`terms`/`score` are `null` and
///   `state` is `"provisional"`.
pub fn lateral_score_from_trials_json(trials_json: &str) -> String {
    let healthy = healthy_ref();
    let healthy_json = keyed_json(&healthy);
    let (trials, without) = match parse_trials(trials_json) {
        Ok(x) => x,
        Err(e) => {
            return format!(
                "{{\"formula\":\"{}\",\"n_trials\":0,\"n_trials_without_lateral\":0,\"mean\":null,\
                 \"terms\":null,\"score\":null,\"state\":\"invalid_input\",\"healthy\":{},\"error\":\"{}\"}}",
                FORMULA_ID,
                healthy_json,
                e.replace('\\', "\\\\").replace('"', "\\\""),
            );
        }
    };
    let (mean_json, terms_json, score_json, state) = match mean_params(&trials) {
        Some(mean) => {
            let score = lateral_score(&mean, &healthy);
            (
                keyed_json(&mean),
                keyed_json(&lateral_terms(&mean, &healthy)),
                fmt_f64(score),
                score_state(score, trials.len()),
            )
        }
        None => (
            "null".to_string(),
            "null".to_string(),
            "null".to_string(),
            "provisional",
        ),
    };
    format!(
        "{{\"formula\":\"{}\",\"n_trials\":{},\"n_trials_without_lateral\":{},\"mean\":{},\
         \"terms\":{},\"score\":{},\"state\":\"{}\",\"healthy\":{}}}",
        FORMULA_ID,
        trials.len(),
        without,
        mean_json,
        terms_json,
        score_json,
        state,
        healthy_json,
    )
}

/// (trials with all eight, count of trials without a lateral value).
fn parse_trials(text: &str) -> Result<(Vec<[f64; 8]>, usize), String> {
    let mut r = Reader { s: text.as_bytes(), i: 0 };
    let mut out = Vec::new();
    let mut without = 0usize;
    let mut seen = 0usize;
    r.eat(b'[')?;
    if r.peek() == Some(b']') {
        r.i += 1;
    } else {
        loop {
            match r.peek() {
                Some(b'n') => r.literal("null")?,
                Some(b'{') => {
                    let mut vals = [f64::NAN; 8];
                    r.object(0, &mut |k, x| {
                        if let Some(j) = KEYS.iter().position(|name| *name == k) {
                            vals[j] = x;
                        }
                    })?;
                    if let Some(j) = vals[..7].iter().position(|v| !v.is_finite()) {
                        return Err(format!(
                            "trial {}: {} is missing or not a finite number",
                            seen, KEYS[j]
                        ));
                    }
                    seen += 1;
                    if vals[7].is_finite() {
                        out.push(vals);
                    } else {
                        without += 1;
                    }
                }
                _ => return Err(format!("expected a trial object at byte {}", r.i)),
            }
            if r.peek() == Some(b',') {
                r.i += 1;
            } else {
                r.eat(b']')?;
                break;
            }
        }
    }
    if r.peek().is_some() {
        return Err(format!("unexpected content after the array at byte {}", r.i));
    }
    Ok((out, without))
}
