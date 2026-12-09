//! The pendulum-test score exactly as published, ported from
//! `popovic_pt_score.py` (repo root): equation (1) of Popovic-Maneski et al.,
//! IEEE Trans Neural Syst Rehabil Eng 2018;26(1):181-187,
//! <https://doi.org/10.1109/TNSRE.2017.2771466>.
//!
//! ```text
//! PT = |R2n - R2n_H| / (7 R2n_H) + |N - N_H| / (7 N_H) + |phi - phi_H| / (7 phi_H)
//!    + |wmax - wmax_H| / (7 wmax_H) + |wmin - wmin_H| / (7 wmin_H)
//!    + |f - f_H| / (7 f_H) + |area - area_H| / (7 * 100)
//! ```
//!
//! Each subject value is the MEAN OVER THAT SUBJECT'S TRIALS and each `_H`
//! value is the mean over the healthy group. Every term is two-sided. Six are
//! relative to the healthy value; the area term is a difference of two
//! percentages over 7 * 100. Nothing is refused: the paper scores every
//! subject.
//!
//! This module is separate from [`crate::pt_score`] (the app's own five-term
//! score) and shares nothing with it but the prepared curve: the parameters
//! come from [`PublishedParams`], which `scoring::compute_pt_params` measures
//! beside its own. See that struct for how each differs from the app's
//! parameter of the similar name.
//!
//! The crate has no dependencies, so the one entry point that reads JSON
//! ([`published_score_from_trials_json`]) carries a small reader for the
//! shape [`published_to_json`] writes rather than pulling a parser in.

use crate::params_json::fmt_f64;
pub use crate::scoring::PublishedParams;

/// `popovic_pt_score.FORMULA_ID`.
pub const FORMULA_ID: &str = "popovic2018-eq1";

/// `popovic_pt_score.KEYS`: the seven parameters of equation (1), in the
/// paper's order. These are the JSON keys and the term names.
pub const KEYS: [&str; 7] = [
    "R2n",
    "N",
    "phi_max_rad",
    "omega_max_rad_s",
    "omega_min_rad_s",
    "f",
    "area_pct",
];

/// JSON key of the unscored, unwindowed count that rides with a trial's
/// parameters (`popovic_params(...)["N_no_window"]`).
pub const N_NO_WINDOW_KEY: &str = "N_no_window";

/// `popovic_pt_score.N_TERMS`.
const N_TERMS: f64 = 7.0;

/// The healthy-group mean of each published parameter.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PublishedRef {
    pub r2n: f64,
    pub n: f64,
    pub phi_max_rad: f64,
    pub omega_max_rad_s: f64,
    pub omega_min_rad_s: f64,
    pub f: f64,
    pub area_pct: f64,
}

/// mean over 15 control legs (8 people, 54 gated trials), OptiTrack shank
/// curve, derived 2026-12-08 by popovic_exact_report.py; controls unexamined
pub const PUBLISHED_HEALTHY_REF: PublishedRef = PublishedRef {
    r2n: 0.9285,
    n: 5.0333,
    phi_max_rad: 0.6486,
    omega_max_rad_s: 5.2490,
    omega_min_rad_s: -4.0946,
    f: 0.9072,
    area_pct: 22.8475,
};

/// Fewer trials than this and the mean is not the paper's mean of three, so
/// no band is read off the score.
pub const MIN_TRIALS_FOR_BAND: usize = 3;

/// Scores at or below this are inside the range our own controls span.
pub const CONTROL_RANGE_MAX: f64 = 0.25;

/// `popovic_pt_score.popovic_terms`: the seven terms of equation (1), in the
/// paper's order. Their sum is the score.
///
/// A zero healthy value makes its term undefined; the reference raises there.
/// This returns the non-finite quotient instead (it serialises as `null`), so
/// nothing can panic across the wasm boundary. [`PUBLISHED_HEALTHY_REF`] has
/// no zero entry.
pub fn published_terms(
    subject: &PublishedParams,
    healthy: &PublishedRef,
) -> [(&'static str, f64); 7] {
    let rel = |x: f64, h: f64| (x - h).abs() / (N_TERMS * h.abs());
    [
        (KEYS[0], rel(subject.r2n, healthy.r2n)),
        (KEYS[1], rel(subject.n, healthy.n)),
        (KEYS[2], rel(subject.phi_max_rad, healthy.phi_max_rad)),
        (KEYS[3], rel(subject.omega_max_rad_s, healthy.omega_max_rad_s)),
        (KEYS[4], rel(subject.omega_min_rad_s, healthy.omega_min_rad_s)),
        (KEYS[5], rel(subject.f, healthy.f)),
        (
            KEYS[6],
            (subject.area_pct - healthy.area_pct).abs() / (N_TERMS * 100.0),
        ),
    ]
}

/// `popovic_pt_score.popovic_score`: equation (1). `subject` is a mean over
/// trials (or one trial's parameters when only one exists).
pub fn published_score(subject: &PublishedParams, healthy: &PublishedRef) -> f64 {
    // Summed in the paper's order, as the reference does.
    published_terms(subject, healthy)
        .iter()
        .fold(0.0, |acc, (_, v)| acc + v)
}

/// `popovic_pt_score.mean_params`: the mean of each parameter over one
/// subject's trials. `None` for no trials. `n_no_window` is averaged too,
/// though nothing scores it.
pub fn mean_published(trials: &[PublishedParams]) -> Option<PublishedParams> {
    if trials.is_empty() {
        return None;
    }
    let k = trials.len() as f64;
    let mean = |get: fn(&PublishedParams) -> f64| trials.iter().map(get).sum::<f64>() / k;
    Some(PublishedParams {
        r2n: mean(|p| p.r2n),
        n: mean(|p| p.n),
        phi_max_rad: mean(|p| p.phi_max_rad),
        omega_max_rad_s: mean(|p| p.omega_max_rad_s),
        omega_min_rad_s: mean(|p| p.omega_min_rad_s),
        f: mean(|p| p.f),
        area_pct: mean(|p| p.area_pct),
        n_no_window: mean(|p| p.n_no_window),
    })
}

/// Where a score sits against our own controls: `"provisional"` with fewer
/// than [`MIN_TRIALS_FOR_BAND`] trials, else `"within_control_range"` at or
/// below [`CONTROL_RANGE_MAX`] and `"outside_control_range"` above it.
///
/// A score that is not a number is `"unknown"` whatever the trial count: it
/// is neither inside nor outside anything.
pub fn control_range_state(score: f64, n_trials: usize) -> &'static str {
    if !score.is_finite() {
        "unknown"
    } else if n_trials < MIN_TRIALS_FOR_BAND {
        "provisional"
    } else if score <= CONTROL_RANGE_MAX {
        "within_control_range"
    } else {
        "outside_control_range"
    }
}

/// One trial's seven parameters and the unscored `N_no_window`, keyed as the
/// reference's `popovic_params` dict is:
/// `{"R2n":..,"N":..,"phi_max_rad":..,"omega_max_rad_s":..,
/// "omega_min_rad_s":..,"f":..,"area_pct":..,"N_no_window":..}`.
/// A non-finite value serialises as `null`.
pub fn published_to_json(params: &PublishedParams) -> String {
    format!(
        "{{\"R2n\":{},\"N\":{},\"phi_max_rad\":{},\"omega_max_rad_s\":{},\
         \"omega_min_rad_s\":{},\"f\":{},\"area_pct\":{},\"N_no_window\":{}}}",
        fmt_f64(params.r2n),
        fmt_f64(params.n),
        fmt_f64(params.phi_max_rad),
        fmt_f64(params.omega_max_rad_s),
        fmt_f64(params.omega_min_rad_s),
        fmt_f64(params.f),
        fmt_f64(params.area_pct),
        fmt_f64(params.n_no_window),
    )
}

/// A reference as the bare seven-key object:
/// `{"R2n":..,"N":..,"phi_max_rad":..,"omega_max_rad_s":..,
/// "omega_min_rad_s":..,"f":..,"area_pct":..}`.
pub fn published_ref_to_json(h: &PublishedRef) -> String {
    format!(
        "{{\"R2n\":{},\"N\":{},\"phi_max_rad\":{},\"omega_max_rad_s\":{},\
         \"omega_min_rad_s\":{},\"f\":{},\"area_pct\":{}}}",
        fmt_f64(h.r2n),
        fmt_f64(h.n),
        fmt_f64(h.phi_max_rad),
        fmt_f64(h.omega_max_rad_s),
        fmt_f64(h.omega_min_rad_s),
        fmt_f64(h.f),
        fmt_f64(h.area_pct),
    )
}

/// The reference the published score is computed against, with the band
/// constants, so a screen can print them as visible numbers:
/// `{"formula":"popovic2018-eq1","reference":{..7 keys..},
/// "control_range_max":0.25,"min_trials_for_band":3}`.
pub fn published_healthy_reference_json() -> String {
    format!(
        "{{\"formula\":\"{}\",\"reference\":{},\"control_range_max\":{},\"min_trials_for_band\":{}}}",
        FORMULA_ID,
        published_ref_to_json(&PUBLISHED_HEALTHY_REF),
        fmt_f64(CONTROL_RANGE_MAX),
        MIN_TRIALS_FOR_BAND,
    )
}

fn terms_to_json(terms: &[(&'static str, f64); 7]) -> String {
    let items: Vec<String> = terms
        .iter()
        .map(|(k, v)| format!("\"{k}\":{}", fmt_f64(*v)))
        .collect();
    format!("{{{}}}", items.join(","))
}

/// The published score for one subject from that subject's trials.
///
/// `trials_json` is a JSON array of per-trial parameter objects in the shape
/// [`published_to_json`] writes. The parameters are averaged
/// ([`mean_published`]) and the mean is scored against
/// [`PUBLISHED_HEALTHY_REF`]:
///
/// ```text
/// {"formula":"popovic2018-eq1","n_trials":3,
///  "mean":{..7 keys + N_no_window..},"terms":{..7 keys..},
///  "score":0.12,"state":"within_control_range",
///  "healthy":{..7 keys..},"control_range_max":0.25}
/// ```
///
/// A `null` array element is skipped, as the reference skips an unscorable
/// trial. With no trials left, `mean`, `terms` and `score` are `null` and
/// `state` is `"provisional"`. `N_no_window` may be absent (it is not
/// scored); its mean is then `null`.
///
/// Input that cannot be averaged is never scored on a partial reading. It
/// returns the same keys with `mean`/`terms`/`score` `null`, `state`
/// `"invalid_input"` and an extra `"error"` string: the text is not a JSON
/// array of objects, or a trial lacks one of the seven parameters or carries
/// it as something other than a finite number.
pub fn published_score_from_trials_json(trials_json: &str) -> String {
    let healthy = published_ref_to_json(&PUBLISHED_HEALTHY_REF);
    let trials = match parse_trials(trials_json) {
        Ok(t) => t,
        Err(e) => {
            return format!(
                "{{\"formula\":\"{}\",\"n_trials\":0,\"mean\":null,\"terms\":null,\"score\":null,\
                 \"state\":\"invalid_input\",\"healthy\":{},\"control_range_max\":{},\"error\":\"{}\"}}",
                FORMULA_ID,
                healthy,
                fmt_f64(CONTROL_RANGE_MAX),
                e.replace('\\', "\\\\").replace('"', "\\\""),
            );
        }
    };
    let (mean_json, terms_json, score_json, state) = match mean_published(&trials) {
        Some(mean) => {
            let terms = published_terms(&mean, &PUBLISHED_HEALTHY_REF);
            let score = published_score(&mean, &PUBLISHED_HEALTHY_REF);
            (
                published_to_json(&mean),
                terms_to_json(&terms),
                fmt_f64(score),
                control_range_state(score, trials.len()),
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
        "{{\"formula\":\"{}\",\"n_trials\":{},\"mean\":{},\"terms\":{},\"score\":{},\
         \"state\":\"{}\",\"healthy\":{},\"control_range_max\":{}}}",
        FORMULA_ID,
        trials.len(),
        mean_json,
        terms_json,
        score_json,
        state,
        healthy,
        fmt_f64(CONTROL_RANGE_MAX),
    )
}

// ---- the JSON reader ----------------------------------------------------
// Reads exactly what this module needs: an array of objects whose values of
// interest are numbers. Other values (strings, nested arrays and objects,
// booleans) are well-formedness-checked and skipped, so a stored trial record
// carrying extra fields still reads.

pub(crate) struct Reader<'a> {
    pub(crate) s: &'a [u8],
    pub(crate) i: usize,
}

impl Reader<'_> {
    fn ws(&mut self) {
        while self.i < self.s.len() && matches!(self.s[self.i], b' ' | b'\t' | b'\n' | b'\r') {
            self.i += 1;
        }
    }

    pub(crate) fn peek(&mut self) -> Option<u8> {
        self.ws();
        self.s.get(self.i).copied()
    }

    pub(crate) fn eat(&mut self, c: u8) -> Result<(), String> {
        if self.peek() == Some(c) {
            self.i += 1;
            Ok(())
        } else {
            Err(format!("expected '{}' at byte {}", c as char, self.i))
        }
    }

    pub(crate) fn literal(&mut self, word: &str) -> Result<(), String> {
        if self.s[self.i..].starts_with(word.as_bytes()) {
            self.i += word.len();
            Ok(())
        } else {
            Err(format!("unexpected token at byte {}", self.i))
        }
    }

    /// A string's raw contents. Escapes are stepped over, not decoded: the
    /// only strings compared here are the plain-ASCII parameter keys.
    fn string(&mut self) -> Result<&str, String> {
        self.eat(b'"')?;
        let start = self.i;
        while self.i < self.s.len() {
            match self.s[self.i] {
                b'\\' => self.i += 2,
                b'"' => {
                    let out = std::str::from_utf8(&self.s[start..self.i])
                        .map_err(|_| "string is not UTF-8".to_string())?;
                    self.i += 1;
                    return Ok(out);
                }
                _ => self.i += 1,
            }
        }
        Err("unterminated string".to_string())
    }

    fn number(&mut self) -> Result<f64, String> {
        self.ws();
        let start = self.i;
        while self.i < self.s.len()
            && matches!(self.s[self.i], b'0'..=b'9' | b'+' | b'-' | b'.' | b'e' | b'E')
        {
            self.i += 1;
        }
        std::str::from_utf8(&self.s[start..self.i])
            .ok()
            .and_then(|t| t.parse::<f64>().ok())
            .ok_or_else(|| format!("bad number at byte {start}"))
    }

    /// Any value: `Some(x)` for a number, `None` for everything else.
    fn value(&mut self, depth: usize) -> Result<Option<f64>, String> {
        if depth > 32 {
            return Err("nested too deeply".to_string());
        }
        match self.peek() {
            Some(b'"') => self.string().map(|_| None),
            Some(b'n') => self.literal("null").map(|_| None),
            Some(b't') => self.literal("true").map(|_| None),
            Some(b'f') => self.literal("false").map(|_| None),
            Some(b'[') => {
                self.i += 1;
                if self.peek() == Some(b']') {
                    self.i += 1;
                    return Ok(None);
                }
                loop {
                    self.value(depth + 1)?;
                    if self.peek() == Some(b',') {
                        self.i += 1;
                    } else {
                        self.eat(b']')?;
                        return Ok(None);
                    }
                }
            }
            Some(b'{') => self.object(depth + 1, &mut |_, _| {}).map(|_| None),
            Some(_) => self.number().map(Some),
            None => Err("unexpected end of input".to_string()),
        }
    }

    /// An object, reporting each top-level `key: number` pair to `on_number`.
    pub(crate) fn object(
        &mut self,
        depth: usize,
        on_number: &mut dyn FnMut(&str, f64),
    ) -> Result<(), String> {
        self.eat(b'{')?;
        if self.peek() == Some(b'}') {
            self.i += 1;
            return Ok(());
        }
        loop {
            // Copied out so the key outlives the borrow the value read takes.
            let key = self.string()?.to_string();
            self.eat(b':')?;
            if let Some(x) = self.value(depth)? {
                on_number(&key, x);
            }
            if self.peek() == Some(b',') {
                self.i += 1;
            } else {
                return self.eat(b'}');
            }
        }
    }
}

fn parse_trials(text: &str) -> Result<Vec<PublishedParams>, String> {
    let mut r = Reader { s: text.as_bytes(), i: 0 };
    let mut out = Vec::new();
    r.eat(b'[')?;
    if r.peek() == Some(b']') {
        r.i += 1;
    } else {
        loop {
            match r.peek() {
                Some(b'n') => r.literal("null")?,
                Some(b'{') => {
                    // NaN marks "not seen"; a finite check below turns a
                    // missing or null scored parameter into an error.
                    let mut vals = [f64::NAN; 8];
                    r.object(0, &mut |k, x| {
                        if let Some(j) = KEYS.iter().position(|name| *name == k) {
                            vals[j] = x;
                        } else if k == N_NO_WINDOW_KEY {
                            vals[7] = x;
                        }
                    })?;
                    if let Some(j) = vals[..7].iter().position(|v| !v.is_finite()) {
                        return Err(format!(
                            "trial {}: {} is missing or not a finite number",
                            out.len(),
                            KEYS[j]
                        ));
                    }
                    out.push(PublishedParams {
                        r2n: vals[0],
                        n: vals[1],
                        phi_max_rad: vals[2],
                        omega_max_rad_s: vals[3],
                        omega_min_rad_s: vals[4],
                        f: vals[5],
                        area_pct: vals[6],
                        n_no_window: vals[7],
                    });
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
    Ok(out)
}
