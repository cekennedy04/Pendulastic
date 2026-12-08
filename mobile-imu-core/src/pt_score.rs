//! Popović composite PT score, ported from
//! `pendulastic_pt_score.compute_pt_score_breakdown` /
//! `compute_pt_score` (committed version — see the module doc below for why
//! that distinction matters right now).
//!
//! Deliberately **not** wired into `params_json.rs` or `TrialSession::finish`.
//! `HEALTHY_REF` below has been recalibrated three times in one week (see the
//! commit history of `pendulastic_pt_score.py`) and validation task V0.4 will
//! move it again, so the composite must be derived at *read* time from the
//! already-computed [`PtParams`], not baked into the persisted params payload.
//!
//! **Provisional, not a verdict.** This instrument has not passed its
//! validation gate (trajectory RMSE 14.84° against a ≤10° target; LOPO AUC
//! 0.21, below chance). A caller presenting this score to a clinician must
//! keep that context attached — see `webapp/src/app.js`.
//!
//! Ported from the version of `pendulastic_pt_score.py` committed at the time
//! of this port (`git show HEAD:pendulastic_pt_score.py`), NOT the working
//! tree, which carries unrelated in-flight flex-axis-estimation changes. The
//! two functions ported here (`compute_pt_score_breakdown`, `compute_pt_score`)
//! and everything they depend on (`HEALTHY_REF`, `PT_HEALTHY_MAX`,
//! `PT_BORDERLINE_MAX`, `_PARAM_KEYS`, `compute_pt_params`) are byte-identical
//! between the working tree and `HEAD` as of this port — confirmed with `diff`
//! against `git show HEAD:` — so the golden fixtures `gen_fixtures.py` emits
//! (which necessarily import the working-tree module) are equivalent to
//! pinning against the committed logic.

use crate::params_json::fmt_f64;
use crate::scoring::PtParams;

/// `pendulastic_pt_score._N_PARAMS` — the 5 scored parameters.
///
/// Was 6, and 7 before that. `omega_max_n` left the canonical set on
/// 2026-11-16, on the real OptiTrack cohort (measured 2026-10-27): peak velocity does not scale with
/// the first excursion (Spearman +0.02 over 51 trials, ~350 deg/s flat), so
/// `omega_max_n` is ~350/A0 and RISES as tone shrinks A0 — a penalise-below
/// term charged the loosest legs most, at any reference value. It remains in
/// [`ALL_PT_KEYS`] for the selection path. Full note at
/// `pendulastic_pt_score._PARAM_KEYS`.
///
/// `omega_min_n` was dropped from the scored set on 2026-10-26: it is
/// `-omega_max_n` for any limb dropped from the extension extreme, because
/// `omega_max_n` is `max(|omega|)` while `omega_min_n` is `min(omega)` and the
/// fastest motion is the first fall. Measured on 53 emulator scenarios, 51
/// summed to exactly 0.0000. On a healthy passive limb the pair contributed
/// 0.0665 + 0.0653 of a 0.1417 total — 94% of the score, from one measurement
/// weighted twice. See `pendulastic_pt_score._PARAM_KEYS` for the full note.
/// The field is still computed and still reported; it is not summed.
pub const N_PARAMS: usize = 5;

/// `pendulastic_pt_score.SCORE_FORMULA_ID` — which scored set this is. Bump it
/// with any change to the summed parameters; see `PT_ZONES_CALIBRATED_FOR`.
pub const SCORE_FORMULA_ID: &str = "pt5trough-ref-2026-11-16";

/// `pendulastic_pt_score._DENOM_FLOOR`.
const DENOM_FLOOR: f64 = 0.1;

/// `pendulastic_pt_score.HEALTHY_REF`'s field set, so a caller can pass an
/// alternate reference (e.g. in tests) without touching the default.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct HealthyRef {
    pub r2n: f64,
    pub n: f64,
    pub phi_max_ratio: f64,
    pub omega_max_n: f64,
    pub omega_min_n: f64,
    pub f: f64,
    pub area_ratio: f64,
}

/// `pendulastic_pt_score.HEALTHY_REF` — control-cohort medians, last
/// re-derived 2026-11-16 (with the drift-correction bound). See that module's
/// own extensive provenance note; this is PROVISIONAL and expected to move
/// again. `tests/test_pt_zone_parity.py` pins every copy to the Python one.
pub const HEALTHY_REF: HealthyRef = HealthyRef {
    // LITERATURE-ANCHORED. Popovic-Maneski 2017 (the paper whose PT7 formula
    // this implements): "In healthy subjects, the parameter R2n > 1". A
    // boundary, not a mean, which reads correctly here because R2n is
    // penalised only when BELOW the reference.
    r2n: 1.0,
    // LITERATURE-ANCHORED: "values of N for healthy subjects range from 6 to
    // 7". Our own control cohort independently measured 6.5. This replaces
    // 3.5, which was never a control median -- it was the old 4-second
    // active-oscillation cap.
    n: 6.5,

    // DATA-DERIVED. No published value exists for any of these five: the
    // published quantity is either differently defined (phi-max is an angle
    // in rad, omega-max is unnormalised rad/s) or was introduced by
    // Popovic-Maneski with no healthy value given (f, area_ratio).
    // Re-derived 2026-11-16 by derive_healthy_ref.py with the drift-correction
    // bound in place (baseline_drift_slope / credible_drift_slope): medians of
    // 37 INTERPRETABLE baseline control trials, 11 legs, 7 people. The
    // 2026-10-27 set (39 trials, before the bound) is noted per entry. Every
    // control leg is assessed_by=ASSUMED -- no clinician examined a healthy leg.
    phi_max_ratio: 0.6264, // 0.6407 (2026-10-27); 0.6667 before
    // 6.4839 (2026-10-27); 9.5672 before. Largely 1/A0 in practice: peak
    // velocity is roughly fixed by the release height, so this falls steeply
    // as A0 rises (rho -0.88).
    omega_max_n: 6.6702,
    // NOW Popovic's omega-min: the SIGNED minimum angular velocity, peak
    // velocity in the return direction. Until 2026-09-09 this was
    // min(abs(omega))/A0, the near-zero speed at a turning point, so the
    // parameter sat at ~0.001 for every trial and contributed nothing.
    // Mirrors omega_max_n. -6.3624 (2026-10-27); -9.4152 before.
    omega_min_n: -6.4839,
    f: 0.9501, // 2026-11-16 with N from the first trough; 0.9511 before, 0.8839 before 2026-10-27
    // Least trustworthy entry: leave-one-person-out 0.151-0.204.
    // 0.1766 (2026-10-27); 0.0945 before.
    area_ratio: 0.1678,
};

/// `pendulastic_pt_score.PT_HEALTHY_MAX` — MAS-0 75th percentile (n=23 legs).
/// Below this, a score reads as healthy.
///
/// STALE as of 2026-10-26, like its Python twin: a percentile of cohort scores
/// computed under the 7-term sum that included `omega_min_n`. Not rescaled —
/// a single-factor fit to the old→new mapping leaves a 44.6% worst-case
/// residual concentrated at 0.12–0.14, i.e. at this very boundary, and errs
/// toward reading borderline limbs as healthy. Nothing renders a zone today
/// (`webapp/src/app.js`: `ZONE_CLASSIFICATION_CALIBRATED = false`). Re-derive
/// from the control cohort before switching that on.
pub const PT_HEALTHY_MAX: f64 = 0.1709;

/// Which scored set [`PT_HEALTHY_MAX`]/[`PT_BORDERLINE_MAX`] were calibrated
/// under. While this differs from [`SCORE_FORMULA_ID`] they are stale.
pub const PT_ZONES_CALIBRATED_FOR: &str = "pt7-2026-08-24";

/// `pendulastic_pt_score.PT_BORDERLINE_MAX` — midpoint between
/// `PT_HEALTHY_MAX` and the MAS>=1 median. Above this, a score reads as
/// impaired.
pub const PT_BORDERLINE_MAX: f64 = 0.3528;

/// Zone derived from [`PT_HEALTHY_MAX`]/[`PT_BORDERLINE_MAX`] — both
/// PROVISIONAL working thresholds, not a validated clinical cutoff (see
/// `pendulastic_pt_score.py`'s own note on the calibration cohort size).
///
/// `Unknown` covers a non-finite score (a degenerate trial can produce
/// non-finite `PtParams` fields — see [`fmt_f64`]'s doc — and no zone claim
/// can be made about a number that isn't one).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PtZone {
    Healthy,
    Borderline,
    Impaired,
    Unknown,
}

impl PtZone {
    pub fn as_str(self) -> &'static str {
        match self {
            PtZone::Healthy => "healthy",
            PtZone::Borderline => "borderline",
            PtZone::Impaired => "impaired",
            PtZone::Unknown => "unknown",
        }
    }
}

/// Classify a total score into a zone. Strict on both bounds — `score ==
/// PT_HEALTHY_MAX` and `score == PT_BORDERLINE_MAX` both read as borderline —
/// matching the reference's own "below this / above this" phrasing.
pub fn pt_zone(score: f64) -> PtZone {
    if !score.is_finite() {
        PtZone::Unknown
    } else if score < PT_HEALTHY_MAX {
        PtZone::Healthy
    } else if score > PT_BORDERLINE_MAX {
        PtZone::Impaired
    } else {
        PtZone::Borderline
    }
}

/// Per-parameter deviation contribution behind [`pt_score`]'s total —
/// mirrors `pendulastic_pt_score.compute_pt_score_breakdown`'s dict, field
/// for field (`R2n`->`r2n`, `N`->`n`; the other five match by name).
///
/// Penalty directions (impaired = deviated from healthy reference):
///   `n`, `r2n`, `phi_max_ratio`, `omega_max_n` → penalise only if BELOW
///   reference. `area_ratio` → penalise only if ABOVE reference. `f` →
///   bidirectional, skipped when uncomputable.
///
/// Neither velocity term has a field here. `pendulastic_pt_score.compute_pt_score_breakdown`
/// iterates `_PARAM_KEYS`, so its dict has five entries and no `omega_min_n`
/// or `omega_max_n` key at all — an extra field here would be a parity break, not a
/// convenience. The raw PARAMETER is untouched: `PtParams::omega_min_n` is
/// still measured and still emitted by `params_json`, which is where a
/// diagnostic belongs. A score breakdown holds contributions, and this one
/// contributes nothing. See [`N_PARAMS`].
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PtScoreBreakdown {
    pub r2n: f64,
    pub n: f64,
    pub phi_max_ratio: f64,
    pub f: f64,
    pub area_ratio: f64,
}

impl PtScoreBreakdown {
    /// Sum of the five SCORED contributions — `pendulastic_pt_score.compute_pt_score`
    /// is exactly `sum(compute_pt_score_breakdown(...).values())` over
    /// `_PARAM_KEYS`, so this sums in that same order (`R2n, N, phi_max_ratio,
    /// f, area_ratio`) rather than field-declaration order that
    /// happens to differ, to match the reference bit-for-bit.
    ///
    /// `omega_min_n` is deliberately absent: it duplicates `omega_max_n` (see
    /// [`N_PARAMS`]). Adding it back would silently restore the double weight,
    /// which `tests/test_pt_zone_parity.py` now checks for.
    pub fn total(&self) -> f64 {
        self.r2n + self.n + self.phi_max_ratio + self.f + self.area_ratio
    }

    /// `(key, contribution)` pairs ordered by DESCENDING contribution, so a
    /// caller (the clinical UI) can show the largest driver first without
    /// re-deriving the sort itself. Ties keep `_PARAM_KEYS` order (the array's
    /// construction order below), because `sort_by` is stable.
    pub fn ordered(&self) -> [(&'static str, f64); N_PARAMS] {
        let mut pairs = [
            ("r2n", self.r2n),
            ("n", self.n),
            ("phi_max_ratio", self.phi_max_ratio),
            ("f", self.f),
            ("area_ratio", self.area_ratio),
        ];
        // NaN can't be Ord; `partial_cmp` failing (only possible with a
        // non-finite contribution) falls back to "equal" so the stable sort
        // just leaves it where it was rather than panicking.
        pairs.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(std::cmp::Ordering::Equal));
        pairs
    }
}

/// One-directional penalty: `max(0, -(pij - phj)) / denom` — penalise only if
/// `pij` is below `phj`.
fn dev_below(pij: f64, phj: f64, denom: f64) -> f64 {
    (-(pij - phj)).max(0.0) / denom
}

/// One-directional penalty: `max(0, pij - phj) / denom` — penalise only if
/// `pij` is above `phj`.
fn dev_above(pij: f64, phj: f64, denom: f64) -> f64 {
    (pij - phj).max(0.0) / denom
}

/// `pendulastic_pt_score._PARAM_KEYS` — the canonical scored set, as key
/// names, in the order `PtScoreBreakdown::total` sums them.
///
/// One definition. It was previously spelled out again inside
/// `pt_score_selected_from_scalars`' canonicity check and a third time as
/// `CANONICAL_KEYS` in webapp/src/param-select.js, with nothing pinning them
/// together; tests/test_pt_zone_parity.py now compares all three.
pub const CANONICAL_PT_KEYS: [&str; N_PARAMS] = [
    "r2n",
    "n",
    "phi_max_ratio",
    "f",
    "area_ratio",
];

/// `pendulastic_pt_score.ALL_PT_KEYS` — every parameter the pipeline can
/// score, in publication order: the SELECTABLE superset, not the scored set.
///
/// Wider than [`ordered`](PtScoreBreakdown::ordered) on purpose. It still
/// contains `omega_min_n`, which left the canonical score on 2026-10-26 for
/// being algebraically `-omega_max_n` on any limb dropped from full
/// extension. The app offers all seven as toggles so each one's contribution
/// is visible; a selection that is not the canonical set yields a number that
/// is NOT comparable to a calibrated threshold.
pub const ALL_PT_KEYS: [&str; 7] = [
    "r2n",
    "n",
    "phi_max_ratio",
    "omega_max_n",
    "omega_min_n",
    "f",
    "area_ratio",
];

/// Whether `key` can be scored on this trial at all: it needs a non-zero
/// reference, and `f` additionally needs to have been estimated.
///
/// Mirrors `pendulastic_pt_score.compute_pt_score_breakdown`'s `_scorable`.
fn scorable(key: &str, params: &PtParams, healthy: &HealthyRef) -> bool {
    match key {
        "r2n" => healthy.r2n != 0.0,
        "n" => healthy.n != 0.0,
        "phi_max_ratio" => healthy.phi_max_ratio != 0.0,
        "omega_max_n" => healthy.omega_max_n != 0.0,
        "omega_min_n" => healthy.omega_min_n != 0.0,
        "area_ratio" => healthy.area_ratio != 0.0,
        // `> 0.0`, not `!= 0.0`: a negative reference frequency is not a
        // reference, and the bidirectional penalty would divide by its
        // absolute value and read as a deviation from a physical impossibility.
        "f" => healthy.f > 0.0 && !(params.f < 0.1 || params.n < 2.0),
        _ => false,
    }
}

/// One key's contribution, given the divisor the whole selection shares.
fn contribution(key: &str, params: &PtParams, healthy: &HealthyRef, n_scored: usize) -> f64 {
    if !scorable(key, params, healthy) {
        return 0.0;
    }
    let den = |phj: f64| n_scored as f64 * phj.abs().max(DENOM_FLOOR);
    match key {
        // penalise only if BELOW the healthy reference
        "r2n" => dev_below(params.r2n, healthy.r2n, den(healthy.r2n)),
        "n" => dev_below(params.n, healthy.n, den(healthy.n)),
        "phi_max_ratio" => {
            dev_below(params.phi_max_ratio, healthy.phi_max_ratio, den(healthy.phi_max_ratio))
        }
        "omega_max_n" => dev_below(params.omega_max_n, healthy.omega_max_n, den(healthy.omega_max_n)),
        // penalise only if ABOVE
        "area_ratio" => dev_above(params.area_ratio, healthy.area_ratio, den(healthy.area_ratio)),
        "omega_min_n" => dev_above(params.omega_min_n, healthy.omega_min_n, den(healthy.omega_min_n)),
        // bidirectional
        "f" => (params.f - healthy.f).abs() / den(healthy.f),
        _ => 0.0,
    }
}

/// `pendulastic_pt_score.compute_pt_score_breakdown(params, ref, keys)` — the
/// breakdown over an ARBITRARY selection of parameters, for the app's
/// per-parameter toggles.
///
/// The divisor follows the selection, which is why the rescale in
/// [`pt_score_breakdown`] had to land first: without it, deselecting a term
/// would leave a hole instead of redistributing it, and every toggle would
/// read as "less impaired" no matter which parameter was removed.
///
/// Unknown keys contribute nothing and are not counted in the divisor.
pub fn pt_score_breakdown_selected(
    params: &PtParams,
    healthy: &HealthyRef,
    selected: &[&str],
) -> Vec<(String, f64)> {
    let n_scored = selected
        .iter()
        .filter(|k| scorable(k, params, healthy))
        .count();
    let n_scored = if n_scored == 0 {
        selected.len().max(1)
    } else {
        n_scored
    };
    selected
        .iter()
        .map(|k| ((*k).to_string(), contribution(k, params, healthy, n_scored)))
        .collect()
}

/// Total over an arbitrary selection. See [`pt_score_breakdown_selected`].
pub fn pt_score_selected(params: &PtParams, healthy: &HealthyRef, selected: &[&str]) -> f64 {
    pt_score_breakdown_selected(params, healthy, selected)
        .iter()
        .map(|(_, v)| v)
        .sum()
}

/// `pendulastic_pt_score.compute_pt_score_breakdown(params, ref)`.
///
/// `phj <= 0.0` (a reference value of zero or less) yields a `0.0`
/// contribution for that key, matching the reference's `if phj <= 0: ...
/// continue`.
pub fn pt_score_breakdown(params: &PtParams, healthy: &HealthyRef) -> PtScoreBreakdown {
    // The divisor is the number of terms this trial can actually score, not
    // N_PARAMS. A term is STRUCTURALLY skipped when it has no reference to
    // deviate from (phj == 0) or when f could not be estimated; the rest then
    // share the full scale instead of the trial keeping a hole.
    //
    // Scoring a skipped term as 0.0 against a fixed N_PARAMS divisor made the
    // score fall as the limb worsened: f is dropped at `f < 0.1 || n < 2.0` --
    // the low-oscillation end -- so crossing that boundary DELETED a penalty
    // rather than redistributing it. On a sweep where f degrades with n,
    // n=2.0 scored 0.1878 and the worse n=1.5 scored 0.1282. Rescaling lifts
    // that to 0.1538. It does NOT make the score monotone: the f term's own
    // contribution still vanishes discontinuously, leaving ~18% of the
    // inversion. Mirrors `pendulastic_pt_score`'s `n_scored`.
    // Deliberately `scorable`, not a second copy of its condition. These were
    // two spellings of the same rule -- `healthy.f != 0.0` here against
    // `healthy.f <= 0.0` there -- which agree on HEALTHY_REF and diverge on a
    // negative reference f. The parity test only exercises HEALTHY_REF, so
    // nothing would have caught it.
    let f_scorable = scorable("f", params, healthy);
    let n_scored = [
        healthy.r2n != 0.0,
        healthy.n != 0.0,
        healthy.phi_max_ratio != 0.0,
        f_scorable,
        healthy.area_ratio != 0.0,
    ]
    .iter()
    .filter(|b| **b)
    .count();
    let n_scored = if n_scored == 0 { N_PARAMS } else { n_scored };
    let denom = |phj: f64| n_scored as f64 * phj.abs().max(DENOM_FLOOR);

    let r2n = if healthy.r2n == 0.0 { 0.0 } else { dev_below(params.r2n, healthy.r2n, denom(healthy.r2n)) };
    let n = if healthy.n == 0.0 { 0.0 } else { dev_below(params.n, healthy.n, denom(healthy.n)) };
    let phi_max_ratio = if healthy.phi_max_ratio == 0.0 {
        0.0
    } else {
        dev_below(params.phi_max_ratio, healthy.phi_max_ratio, denom(healthy.phi_max_ratio))
    };
    let area_ratio = if healthy.area_ratio == 0.0 {
        0.0
    } else {
        dev_above(params.area_ratio, healthy.area_ratio, denom(healthy.area_ratio))
    };
    // f: bidirectional, but skipped (0.0) when uncomputable — `pij < 0.1` (the
    // trial's own f, not the reference's) or `N < 2.0` — matching the
    // reference's `if pij < 0.1 or params.get("N", 0.0) < 2.0`. Folded into
    // one condition with the `phj <= 0` guard since both yield the same 0.0.
    let f = if !f_scorable {
        0.0
    } else {
        (params.f - healthy.f).abs() / denom(healthy.f)
    };

    PtScoreBreakdown { r2n, n, phi_max_ratio, f, area_ratio }
}

/// `pendulastic_pt_score.compute_pt_score(params, ref)` — the sum of
/// [`pt_score_breakdown`]'s contributions. Lower is healthier; unbounded
/// above; not a 0-1 scale.
pub fn pt_score(params: &PtParams, healthy: &HealthyRef) -> f64 {
    pt_score_breakdown(params, healthy).total()
}

/// JSON-safe rendering of the score/zone/breakdown for a single trial's
/// [`PtParams`], scored against [`HEALTHY_REF`]. `NaN`/`inf` are not legal
/// JSON tokens (RFC 8259) — same non-finite guard as
/// `params_json::params_to_json`, applied here independently since a
/// degenerate trial's `PtParams` fields (and therefore this score) can be
/// non-finite even though `compute_pt_params` itself has no finiteness gate.
///
/// `breakdown` is emitted as an array of `{"key":...,"value":...}` objects,
/// pre-sorted by descending contribution (`PtScoreBreakdown::ordered`), so the
/// caller can render it directly without re-deriving the sort in JS.
/// `pendulastic_pt_score._N_SIMPLE` — the 4 keys of the simplified score
/// (`_SIMPLE_KEYS`: R2n, N, phi_max_ratio, omega_max_n).
pub const N_SIMPLE: usize = 4;

/// `pendulastic_pt_score.compute_pt_score_simple` — the 4-parameter score.
///
/// This exists because `pendulastic_app.py:1799` displays THIS number, not the
/// seven-parameter one, so without it the phone and the capture app report
/// different scores for the same trial. It drops `area_ratio` (the reference
/// calls it unreliable for marker-based "duo" angles) and `f`, and every
/// remaining key is penalise-below-only — so unlike the full score there is no
/// bidirectional term and no uncomputable-`f` special case.
///
/// Worth knowing which two it drops: `area_ratio` saturates near 1.0 and `f`
/// goes unmeasurable on a limb that never swings back, so the simple score is
/// markedly less inflated than the full one on exactly those trials.
pub fn pt_score_simple(params: &PtParams, healthy: &HealthyRef) -> f64 {
    let denom = |phj: f64| N_SIMPLE as f64 * phj.abs().max(DENOM_FLOOR);
    let mut total = 0.0;
    for (pij, phj) in [
        (params.r2n, healthy.r2n),
        (params.n, healthy.n),
        (params.phi_max_ratio, healthy.phi_max_ratio),
        (params.omega_max_n, healthy.omega_max_n),
    ] {
        if phj <= 0.0 {
            continue;
        }
        total += dev_below(pij, phj, denom(phj));
    }
    total
}

/// `pendulastic_pt_score.MIN_INTERPRETABLE_A0_DEG` — the floor below which
/// PT7 stops meaning anything. Control excursion mean 46.6 deg, sd 11.1,
/// n=53; a swing that collapses takes every ratio-normalised parameter with
/// it. Low excursion also comes from poor positioning, an incomplete release,
/// guarding, pain, mechanical obstruction and sensor failure, so the refusal
/// is phrased about the MEASUREMENT, never about the patient.
///
/// Raised 25 -> 30 on 2026-10-27: the only MAS>=1 trials graded HEALTHY in the
/// corrected cohort were exactly the three with A0 27.2-28.4. See the
/// reference's comment block for the evidence and its cost.
pub const MIN_INTERPRETABLE_A0_DEG: f64 = 30.0;

/// `pendulastic_pt_score.MAX_INTERPRETABLE_A0_DEG` — the ceiling above which a
/// number is not a swing at all. A0 is the initial extension of an INTERIOR
/// knee angle, which lives in [0, 180], so 180 is already arithmetically
/// impossible; 120 sits below that and above the data (99th percentile of 218
/// scored optical trials is 89.8 deg, which is also the largest genuine
/// value). Not hypothetical: a seed-window bug produced A0 = 418.1 deg on P9
/// Left/Right trial_3 at 97.3% coverage and a MAS grade was printed off it. A
/// floor-only gate guards one failure direction out of two.
pub const MAX_INTERPRETABLE_A0_DEG: f64 = 120.0;

/// `pendulastic_pt_score.excursion_ok` — false when the swing is too small, or
/// too large, to interpret. A non-finite A0 is NOT ok: an unmeasurable trial
/// is not an interpretable one.
pub fn excursion_ok(params: &PtParams) -> bool {
    params.a0_deg.is_finite()
        && params.a0_deg >= MIN_INTERPRETABLE_A0_DEG
        && params.a0_deg <= MAX_INTERPRETABLE_A0_DEG
}

/// Why the excursion gate refused, or `None` when it did not. Text mirrors
/// `pendulastic_pt_score.INSUFFICIENT_EXCURSION` / `IMPOSSIBLE_EXCURSION` so
/// the phone and the desktop say the same thing about the same trial.
pub fn excursion_reason(params: &PtParams) -> Option<String> {
    if excursion_ok(params) {
        return None;
    }
    if params.a0_deg.is_finite() && params.a0_deg > MAX_INTERPRETABLE_A0_DEG {
        return Some(format!(
            "Impossible excursion: the leg moved {:.1} deg, above the {:.0} deg ceiling. \
             A0 is the initial extension of an interior knee angle, which cannot exceed \
             180 deg at all. A number this size means the reconstruction failed, not that \
             the leg swung far.",
            params.a0_deg, MAX_INTERPRETABLE_A0_DEG
        ));
    }
    Some(format!(
        "Insufficient excursion: the leg moved {:.1} deg, below the {:.0} deg floor for \
         interpreting PT7 (control mean 46.6, sd 11.1, n=53). PT7's parameters are ratios \
         normalised on the swing, so they stop tracking severity once the swing collapses -- \
         a stiff, high-tone leg and a poorly positioned trial both swing too little to grade. \
         Repeat the trial and check positioning, release and sensor placement; if a full lift \
         still swings this little, record the reduced excursion and assess tone clinically.",
        params.a0_deg, MIN_INTERPRETABLE_A0_DEG
    ))
}

/// `pendulastic_pt_score.oscillation_ok` — false when there is no first swing,
/// so the oscillation parameters are undefined rather than small.
///
/// A limb that falls and arrests returns `a1_deg = 0`, which forces `r2n`,
/// `n`, `f` and `phi_max_ratio` to exactly 0.0. Four of the six scored
/// parameters penalise only BELOW reference, so all four saturate together and
/// the trial scores ~1.85–2.14 — read as MAS 4 and marked interpretable, off
/// four zeros that mean "not measured" rather than "measured as nothing".
///
/// `a0_deg` is deliberately not consulted: that is [`excursion_ok`]'s job, and
/// a limb can have a perfectly good A0 and still never swing, which is exactly
/// the case this catches. A non-finite `a1_deg` is NOT ok, on the same
/// reasoning as [`excursion_ok`].
pub fn oscillation_ok(params: &PtParams) -> bool {
    params.a1_deg.is_finite() && params.a1_deg > 0.0
}

/// Why the oscillation gate refused, or `None` when it did not. Text mirrors
/// `pendulastic_pt_score.NO_OSCILLATION`.
pub fn oscillation_reason(params: &PtParams) -> Option<String> {
    if oscillation_ok(params) {
        return None;
    }
    Some(format!(
        "No measurable oscillation: the leg moved {:.1} deg and then stopped, with no \
         first swing to measure (A1 = 0, N = 0). Five of PT7's parameters are properties \
         OF the oscillation, so when there is none they are not small, they are undefined. \
         Scoring them as zero makes a limb that never swung look maximally spastic by \
         arithmetic rather than by measurement. A leg that drops and holds is a real and \
         severe clinical finding; it is just not a finding PT7 can grade. Record it as an \
         arrest and note the angle.",
        params.a0_deg
    ))
}

/// Why the trial cannot support a zone, or `None` when nothing refuses.
///
/// Mirrors the order `pendulastic_pt_score.mas_estimate` checks in: the
/// excursion gate first, because its messages are the more specific, then the
/// oscillation gate. A limb that both under-swings and never oscillates (the
/// emulator's `R-hold-90`) therefore reports the excursion, which is the
/// finding an operator can act on.
pub fn refusal_reason(params: &PtParams) -> Option<String> {
    excursion_reason(params).or_else(|| oscillation_reason(params))
}

/// Which of the six scored parameters are placeholders rather than
/// measurements, in `_PARAM_KEYS` order.
///
/// The distinction matters clinically. A limb with high tone legitimately
/// drops and never swings back: that is a real finding, the trial must still
/// score, and it must NOT be thrown away as a bad capture. But `r2n` and
/// `phi_max_ratio` both hang off the first negative trough, so with no trough
/// they are 0.0 by fallback, not by measurement -- and `dev_below` reads a
/// fallback 0.0 as maximal impairment, the largest penalty the parameter can
/// contribute. A reader has to be able to tell those apart.
///
/// A measured zero is NOT unmeasured: `phi_max_ratio` is legitimately 0.0 when
/// a trough exists but the oscillation died before a second peak, which is a
/// real observation about a heavily damped limb. Hence the test is on
/// `first_trough_depth`, never on the parameter's own value.
///
/// The trial that actually warrants a retake -- the leg never moved -- is
/// rejected upstream in `compute_pt_params`: `neutral` is the median of the
/// settled tail, so a motionless leg yields `a0 ~ 0` and fails the
/// `|a0_raw| < 3.0` guard before any of this runs.
pub fn unmeasured_params(params: &PtParams) -> Vec<&'static str> {
    let mut out = Vec::new();
    if params.first_trough_depth <= 0.0 {
        out.push("r2n");
        out.push("phi_max_ratio");
    }
    // Deliberately the same condition as `pt_score_breakdown`'s own `f` skip
    // below. Two copies of this rule drifting apart would mean the score
    // silently skips a parameter the UI still presents as measured.
    if params.f < 0.1 || params.n < 2.0 {
        out.push("f");
    }
    out
}

pub fn pt_score_to_json(params: &PtParams, healthy: &HealthyRef) -> String {
    let breakdown = pt_score_breakdown(params, healthy);
    let total = breakdown.total();
    let zone = pt_zone(total);

    let mut items = String::new();
    for (i, (key, value)) in breakdown.ordered().iter().enumerate() {
        if i > 0 {
            items.push(',');
        }
        items.push_str(&format!("{{\"key\":\"{key}\",\"value\":{}}}", fmt_f64(*value)));
    }

    let unmeasured = unmeasured_params(params)
        .iter()
        .map(|k| format!("\"{k}\""))
        .collect::<Vec<_>>()
        .join(",");

    // The score is always reported; the ZONE is withheld when EITHER gate
    // refuses -- the excursion gate, or (since 2026-10-26) the oscillation
    // gate. That split is deliberate and mirrors `mas_estimate`, which
    // returns `pt7` alongside `mas: None`: the number is still the arithmetic
    // that came out, but a band read off a collapsed or impossible swing is a
    // claim the measurement cannot support. `uninterpretable` is a distinct
    // zone string rather than `unknown`, which already means "the score itself
    // is not a number".
    // Precedence: `unknown` outranks `uninterpretable`. They answer different
    // questions -- "the score is not a number" versus "the score is a number
    // but the swing cannot support a band read off it" -- and the first is the
    // more fundamental failure, so a non-finite total keeps saying `unknown`
    // rather than being relabelled by the excursion gate.
    let refused = refusal_reason(params);
    let zone_str = if zone == PtZone::Unknown {
        zone.as_str()
    } else if refused.is_some() {
        "uninterpretable"
    } else {
        zone.as_str()
    };
    let reason_json = match &refused {
        // Escaped: the message interpolates a float and fixed prose, so it
        // cannot currently contain a quote or backslash -- but it is JSON now,
        // and a future edit to the wording must not be able to break the payload.
        Some(r) => format!("\"{}\"", r.replace('\\', "\\\\").replace('"', "\\\"")),
        None => "null".to_string(),
    };

    format!(
        "{{\"score\":{},\"score_simple\":{},\"zone\":\"{}\",\"breakdown\":[{}],\
         \"unmeasured\":[{}],\"n_scored\":{},\"excursion_reason\":{}}}",   // key name is wire-frozen
        fmt_f64(total),
        fmt_f64(pt_score_simple(params, healthy)),
        zone_str,
        items,
        unmeasured,
        // The per-term scale is no longer a fixed 1/N_PARAMS: it is
        // 1/n_scored, and n_scored falls to 5 when f cannot be estimated. Any
        // consumer colouring or thresholding a single term's contribution
        // needs this, and webapp/src/metric-rows.js was reading a hardcoded
        // 1/7 -- stale since omega_min_n left the set, and wrong per-trial
        // since the divisor started following the selection.
        ALL_PT_KEYS
            .iter()
            .filter(|k| CANONICAL_PT_KEYS.contains(*k) && scorable(k, params, healthy))
            .count(),
        reason_json,
    )
}

/// The composite score for a trial reconstructed from its STORED scalars.
///
/// Stored trials keep the scalar parameters but not the trajectory vectors,
/// so a full [`PtParams`] cannot be rebuilt from one. It does not need to be:
/// the whole scoring path reads only these TEN scalars and touches no vector
/// field --
///
///   [`pt_score_breakdown`] : r2n, n, phi_max_ratio, omega_max_n, f, area_ratio
///   [`unmeasured_params`]  : f, first_trough_depth, n
///   [`refusal_reason`]     : a0_deg, a1_deg
///
/// -- so the remaining fields are filled with values that cannot influence the
/// result, and `scalar_path_matches_the_full_params_path` pins that claim
/// against the full path rather than leaving it as a comment.
///
/// Arguments are NAMED rather than a positional slice on purpose: a
/// mis-ordered call must be a compile error, not a silently wrong score on
/// every historical trial.
#[allow(clippy::too_many_arguments)]
pub fn pt_score_from_scalars(
    r2n: f64,
    n: f64,
    phi_max_ratio: f64,
    omega_max_n: f64,
    omega_min_n: f64,
    f: f64,
    area_ratio: f64,
    first_trough_depth: f64,
    a0_deg: f64,
    // Added 2026-10-26 with the oscillation gate. It was previously filled
    // with 0.0 as an unread field; `refusal_reason` now reads it, and a
    // hard-coded 0.0 refused EVERY stored trial for having no first swing.
    // `scalar_path_matches_the_full_params_path` caught that, which is the
    // whole reason it exists.
    a1_deg: f64,
) -> String {
    let params = params_from_scalars(
        r2n, n, phi_max_ratio, omega_max_n, omega_min_n, f, area_ratio,
        first_trough_depth, a0_deg, a1_deg,
    );
    pt_score_to_json(&params, &HEALTHY_REF)
}

/// The `PtParams` a stored trial's scalars imply, shared by every scalar
/// entry point so a new one cannot drift from the canonical one.
///
/// The fields left at defaults are unread by the scoring path --- see
/// `pt_score_from_scalars`' note and
/// `trajectory_vectors_do_not_affect_the_score`.
#[allow(clippy::too_many_arguments)]
fn params_from_scalars(
    r2n: f64,
    n: f64,
    phi_max_ratio: f64,
    omega_max_n: f64,
    omega_min_n: f64,
    f: f64,
    area_ratio: f64,
    first_trough_depth: f64,
    a0_deg: f64,
    a1_deg: f64,
) -> PtParams {
    PtParams {
        r2n,
        n,
        phi_max_ratio,
        omega_max_n,
        omega_min_n,
        f,
        area_ratio,
        first_trough_depth,
        a0_deg,
        a1_deg,
        // Unread by every function the scoring path calls -- see this
        // function's doc comment, and `trajectory_vectors_do_not_affect_the_score`.
        omega_peak_deg_s: 0.0,
        neutral_deg: 0.0,
        neutral_deg_raw: 0.0,
        pre_release_deg: 0.0,
        quality_warn: false,
        phi_negated: false,
        spasticity_type: crate::scoring::SpasticityType::Balanced,
        p_plus: 0.0,
        p_minus: 0.0,
        p_total: 0.0,
        phi: Vec::new(),
        ang_r: Vec::new(),
        t_r: Vec::new(),
        omega_s: Vec::new(),
        pk_i: Vec::new(),
        tr_i: Vec::new(),
        drift_correction: crate::scoring::DriftCorrection::None,
        drift_slope_deg_s: 0.0,
        drift_correction_rejected: None,
        quality_flags: Vec::new(),
        // No curve to measure them on.
        published: crate::scoring::PublishedParams::NOT_COMPUTED,
    }
}

/// Scalar-taking wrapper for [`pt_score_selected_from_scalars`], so the wasm
/// veneer stays logic-free and the `PtParams` construction stays shared.
#[allow(clippy::too_many_arguments)]
pub fn pt_score_selected_from_scalars_json(
    r2n: f64,
    n: f64,
    phi_max_ratio: f64,
    omega_max_n: f64,
    omega_min_n: f64,
    f: f64,
    area_ratio: f64,
    first_trough_depth: f64,
    a0_deg: f64,
    a1_deg: f64,
    keys_csv: &str,
) -> String {
    let params = params_from_scalars(
        r2n, n, phi_max_ratio, omega_max_n, omega_min_n, f, area_ratio,
        first_trough_depth, a0_deg, a1_deg,
    );
    pt_score_selected_from_scalars(&params, keys_csv)
}

/// The breakdown over a CALLER-CHOSEN selection of parameters, as JSON, for
/// the app's per-parameter toggles.
///
/// `keys_csv` is a comma-separated selection drawn from [`ALL_PT_KEYS`];
/// unknown names are reported in `"unknown"` and contribute nothing. The
/// response carries `"canonical": true` only when the selection is exactly
/// the scored set, which is the flag the UI uses to decide whether the number
/// may be presented as a verdict or only as an exploration.
///
/// `"unscorable"` names selected keys this trial cannot score at all --- a
/// zero reference, or an f that was never estimated. They are excluded from
/// the divisor rather than contributing zero, so the panel can say "not
/// measured" instead of showing a term that looks perfect.
pub fn pt_score_selected_from_scalars(
    params: &PtParams,
    keys_csv: &str,
) -> String {
    let requested: Vec<&str> = keys_csv
        .split(',')
        .map(str::trim)
        .filter(|k| !k.is_empty())
        .collect();
    let known: Vec<&str> = requested
        .iter()
        .copied()
        .filter(|k| ALL_PT_KEYS.contains(k))
        .collect();
    let unknown: Vec<&str> = requested
        .iter()
        .copied()
        .filter(|k| !ALL_PT_KEYS.contains(k))
        .collect();
    let unscorable: Vec<&str> = known
        .iter()
        .copied()
        .filter(|k| !scorable(k, params, &HEALTHY_REF))
        .collect();

    let breakdown = pt_score_breakdown_selected(params, &HEALTHY_REF, &known);
    let total: f64 = breakdown.iter().map(|(_, v)| v).sum();
    let n_scored = known.len() - unscorable.len();

    let canonical = known.len() == CANONICAL_PT_KEYS.len()
        && CANONICAL_PT_KEYS.iter().all(|k| known.contains(k));

    let items: Vec<String> = breakdown
        .iter()
        .map(|(k, v)| format!("{{\"key\":\"{k}\",\"value\":{}}}", fmt_f64(*v)))
        .collect();
    let quote = |v: &Vec<&str>| {
        v.iter()
            .map(|k| format!("\"{k}\""))
            .collect::<Vec<_>>()
            .join(",")
    };
    format!(
        "{{\"breakdown\":[{}],\"total\":{},\"n_scored\":{},\"canonical\":{},\
         \"unscorable\":[{}],\"unknown\":[{}],\"refusal\":{}}}",
        items.join(","),
        fmt_f64(total),
        n_scored,
        canonical,
        quote(&unscorable),
        quote(&unknown),
        match refusal_reason(params) {
            Some(r) => format!("\"{}\"", r.replace('"', "\\\"")),
            None => "null".to_string(),
        }
    )
}

// WITHDRAWN_REFS and healthy_ref_to_json sit below this module. Moving ~30
// lines of shipping code to satisfy an ordering lint is churn in a scoring
// file, so the ordering is declared intentional instead.
#[allow(clippy::items_after_test_module)]
#[cfg(test)]
mod tests {
    use super::*;

    fn params(overrides: impl FnOnce(&mut PtParams)) -> PtParams {
        // Derived FROM the reference, not a copy of its numbers. These were
        // duplicated literals and went stale the moment HEALTHY_REF was
        // recalibrated -- "a trial exactly at the reference" is a statement
        // about the reference, so it should be written as one.
        let mut p = PtParams {
            r2n: HEALTHY_REF.r2n,
            n: HEALTHY_REF.n,
            phi_max_ratio: HEALTHY_REF.phi_max_ratio,
            omega_max_n: HEALTHY_REF.omega_max_n,
            omega_min_n: HEALTHY_REF.omega_min_n,
            f: HEALTHY_REF.f,
            area_ratio: HEALTHY_REF.area_ratio,
            omega_peak_deg_s: 0.0,
            a0_deg: 0.0,
            a1_deg: 0.0,
            first_trough_depth: 0.0,
            neutral_deg: 0.0,
            neutral_deg_raw: 0.0,
            pre_release_deg: 0.0,
            quality_warn: false,
            phi_negated: false,
            spasticity_type: crate::scoring::SpasticityType::Balanced,
            p_plus: 0.0,
            p_minus: 0.0,
            p_total: 0.0,
            phi: Vec::new(),
            ang_r: Vec::new(),
            t_r: Vec::new(),
            omega_s: Vec::new(),
            pk_i: Vec::new(),
            tr_i: Vec::new(),
            drift_correction: crate::scoring::DriftCorrection::None,
            drift_slope_deg_s: 0.0,
            drift_correction_rejected: None,
            quality_flags: Vec::new(),
            published: crate::scoring::PublishedParams::NOT_COMPUTED,
        };
        overrides(&mut p);
        p
    }

    // ---- scoring a trial from its STORED scalars (trends view) ----------
    // Stored trials keep the scalar parameters but not the trajectory
    // vectors, so the trends view cannot rebuild a full PtParams. This pins
    // that it does not need to: the scalar path must produce byte-identical
    // JSON to the full path for the same trial, so the two can never drift
    // into scoring one trial two ways.
    #[test]
    fn scalar_path_matches_the_full_params_path() {
        let full = params(|p| {
            p.first_trough_depth = 7.4;
            p.a0_deg = 41.2;
            // Read by the oscillation gate since 2026-10-26, so it must be
            // carried through the scalar path, not treated as inert.
            p.a1_deg = 33.0;
            // Deliberately populated: these must not reach the score.
            p.omega_peak_deg_s = 210.0;
            p.neutral_deg = 2.1;
            p.p_total = 1.8;
            p.phi = vec![1.0, 2.0];
            p.t_r = vec![0.0, 0.1];
            p.pk_i = vec![1];
        });
        let from_scalars = pt_score_from_scalars(
            full.r2n, full.n, full.phi_max_ratio, full.omega_max_n,
            full.omega_min_n, full.f, full.area_ratio,
            full.first_trough_depth, full.a0_deg, full.a1_deg,
        );
        assert_eq!(pt_score_to_json(&full, &HEALTHY_REF), from_scalars);
    }

    // The vectors are provably unread by pt_score_breakdown,
    // unmeasured_params and excursion_reason. This pins that claim, so a
    // future change which starts reading one fails here rather than silently
    // mis-scoring every stored trial in the trends view.
    #[test]
    fn trajectory_vectors_do_not_affect_the_score() {
        let empty = params(|p| {
            p.a0_deg = 45.0;
            p.a1_deg = 70.0;
        });
        let filled = params(|p| {
            p.a0_deg = 45.0;
            p.a1_deg = 70.0;
            p.phi = vec![9.0; 50];
            p.ang_r = vec![9.0; 50];
            p.t_r = vec![9.0; 50];
            p.omega_s = vec![9.0; 50];
            p.pk_i = vec![7; 5];
            p.tr_i = vec![3; 5];
        });
        assert_eq!(
            pt_score_to_json(&empty, &HEALTHY_REF),
            pt_score_to_json(&filled, &HEALTHY_REF)
        );
    }

    // The excursion gate reads a0_deg, so the scalar path must carry it --
    // otherwise every stored trial would be scored as though its swing were
    // 0 degrees and the gate would refuse a band on every one of them.
    #[test]
    fn the_scalar_path_carries_a0_into_the_excursion_gate() {
        let good = pt_score_from_scalars(
            HEALTHY_REF.r2n, HEALTHY_REF.n, HEALTHY_REF.phi_max_ratio,
            HEALTHY_REF.omega_max_n, HEALTHY_REF.omega_min_n, HEALTHY_REF.f,
            HEALTHY_REF.area_ratio, 0.0, 45.0, 70.0,
        );
        let collapsed = pt_score_from_scalars(
            HEALTHY_REF.r2n, HEALTHY_REF.n, HEALTHY_REF.phi_max_ratio,
            HEALTHY_REF.omega_max_n, HEALTHY_REF.omega_min_n, HEALTHY_REF.f,
            HEALTHY_REF.area_ratio, 0.0, 5.0, 70.0,
        );
        assert_ne!(good, collapsed, "a0_deg must reach excursion_reason");
    }

    #[test]
    fn exact_healthy_reference_scores_zero() {
        let p = params(|_| {});
        let breakdown = pt_score_breakdown(&p, &HEALTHY_REF);
        assert_eq!(breakdown.total(), 0.0);
        assert_eq!(pt_zone(breakdown.total()), PtZone::Healthy);
    }

    #[test]
    fn below_reference_on_one_directional_key_is_penalised() {
        let p = params(|p| p.r2n = 0.0);
        let breakdown = pt_score_breakdown(&p, &HEALTHY_REF);
        assert!(breakdown.r2n > 0.0);
        assert_eq!(breakdown.n, 0.0);
    }

    #[test]
    fn above_reference_on_one_directional_key_is_not_penalised() {
        // r2n, n, phi_max_ratio, omega_max_n penalise only BELOW reference.
        let p = params(|p| p.r2n = 10.0);
        let breakdown = pt_score_breakdown(&p, &HEALTHY_REF);
        assert_eq!(breakdown.r2n, 0.0);
    }

    #[test]
    fn area_ratio_penalises_only_above_reference() {
        let above = params(|p| p.area_ratio = 1.0);
        let below = params(|p| p.area_ratio = 0.0);
        assert!(pt_score_breakdown(&above, &HEALTHY_REF).area_ratio > 0.0);
        assert_eq!(pt_score_breakdown(&below, &HEALTHY_REF).area_ratio, 0.0);
    }

    #[test]
    fn f_is_skipped_when_uncomputable() {
        let low_f = params(|p| {
            p.f = 0.05; // < 0.1
            p.n = 5.0;
        });
        assert_eq!(pt_score_breakdown(&low_f, &HEALTHY_REF).f, 0.0);

        let low_n = params(|p| {
            p.f = 2.0;
            p.n = 1.0; // < 2.0
        });
        assert_eq!(pt_score_breakdown(&low_n, &HEALTHY_REF).f, 0.0);
    }

    #[test]
    fn f_is_bidirectional_when_computable() {
        let above = params(|p| {
            p.f = 5.0;
            p.n = 5.0;
        });
        let below = params(|p| {
            p.f = 0.2;
            p.n = 5.0;
        });
        assert!(pt_score_breakdown(&above, &HEALTHY_REF).f > 0.0);
        assert!(pt_score_breakdown(&below, &HEALTHY_REF).f > 0.0);
    }

    #[test]
    fn zero_or_negative_reference_yields_zero_contribution() {
        let healthy = HealthyRef { r2n: 0.0, ..HEALTHY_REF };
        let p = params(|p| p.r2n = -100.0);
        assert_eq!(pt_score_breakdown(&p, &healthy).r2n, 0.0);
    }

    #[test]
    fn ordered_is_sorted_descending_by_contribution() {
        let p = params(|p| {
            p.r2n = 0.0;      // large penalty (below reference)
            p.area_ratio = 5.0; // large penalty (above reference)
            p.n = 3.5;        // no penalty
        });
        let ordered = pt_score_breakdown(&p, &HEALTHY_REF).ordered();
        for w in ordered.windows(2) {
            assert!(w[0].1 >= w[1].1, "not sorted descending: {ordered:?}");
        }
    }

    #[test]
    fn zone_thresholds() {
        assert_eq!(pt_zone(0.0), PtZone::Healthy);
        assert_eq!(pt_zone(PT_HEALTHY_MAX - 1e-9), PtZone::Healthy);
        assert_eq!(pt_zone(PT_HEALTHY_MAX), PtZone::Borderline);
        assert_eq!(pt_zone((PT_HEALTHY_MAX + PT_BORDERLINE_MAX) / 2.0), PtZone::Borderline);
        assert_eq!(pt_zone(PT_BORDERLINE_MAX), PtZone::Borderline);
        assert_eq!(pt_zone(PT_BORDERLINE_MAX + 1e-9), PtZone::Impaired);
        assert_eq!(pt_zone(f64::NAN), PtZone::Unknown);
    }

    #[test]
    fn nan_on_a_one_directional_key_matches_the_references_max_semantics() {
        // Both Python's `max(0.0, nan)` and Rust's `f64::max` return the
        // non-NaN argument, so a NaN `pij` on a one-directional key is a 0.0
        // contribution, not a propagated NaN. This is a faithfulness check,
        // not a guard: the two languages already agree here.
        let p = params(|p| p.r2n = f64::NAN);
        assert_eq!(pt_score_breakdown(&p, &HEALTHY_REF).r2n, 0.0);
    }

    #[test]
    fn non_finite_contribution_serialises_as_json_null_not_illegal_token() {
        // `f` is the one key whose fast-path check (`pij < 0.1`) is itself
        // false for NaN, so its NaN reaches `abs(delta)/denom` and actually
        // propagates -- a real degenerate-trial path, not a hypothetical one.
        let p = params(|p| {
            p.f = f64::NAN;
            p.n = 5.0; // clear the "uncomputable" fast path
            p.area_ratio = f64::INFINITY; // an above-only key can also blow up
        });
        let json = pt_score_to_json(&p, &HEALTHY_REF);
        assert!(!json.contains("NaN"), "{json}");
        assert!(!json.contains("inf"), "{json}");
        assert!(json.contains("\"key\":\"f\",\"value\":null"), "{json}");
        assert!(json.contains("\"key\":\"area_ratio\",\"value\":null"), "{json}");
        // Total also becomes non-finite, and must serialise as null and
        // report an "unknown" zone rather than a nonsensical claim.
        assert!(json.contains("\"score\":null"), "{json}");
        assert!(json.contains("\"zone\":\"unknown\""), "{json}");
    }

    #[test]
    fn score_is_sum_of_breakdown_in_param_keys_order() {
        let p = params(|p| {
            p.r2n = 0.5;
            p.area_ratio = 0.5;
        });
        let breakdown = pt_score_breakdown(&p, &HEALTHY_REF);
        let manual = breakdown.r2n + breakdown.n + breakdown.phi_max_ratio
            + breakdown.f + breakdown.area_ratio;
        assert_eq!(pt_score(&p, &HEALTHY_REF), manual);
    }

    // -- Which parameters were never measured (2026-08-31) -----------------
    // A limb with high tone legitimately drops and does not swing back. That
    // is a real measurement, not a failed capture, so it must still score --
    // but r2n and phi_max_ratio are then placeholders, not measurements, and
    // a reader has to be able to tell which. The trial the operator should
    // actually retake is the one where the leg never moved at all, and that
    // is already rejected upstream in compute_pt_params (neutral comes from
    // the settled tail, so a motionless leg gives a0 ~ 0 and fails the
    // |a0| < 3 deg guard).

    #[test]
    fn a_trial_with_a_return_swing_has_nothing_unmeasured() {
        let p = params(|p| {
            p.first_trough_depth = 39.0;
            p.f = 0.9;
            p.n = 3.5;
        });
        assert!(unmeasured_params(&p).is_empty());
    }

    #[test]
    fn no_return_swing_leaves_r2n_and_phi_max_ratio_unmeasured() {
        // The rigid-limb case: drop with no trough. r2n = a1/(1.6*a0) and
        // phi_max_ratio both hang off the first negative trough.
        let p = params(|p| {
            p.first_trough_depth = 0.0;
            p.r2n = 0.0;
            p.phi_max_ratio = 0.0;
            p.f = 0.9;
            p.n = 3.5;
        });
        let u = unmeasured_params(&p);
        assert!(u.contains(&"r2n"), "{u:?}");
        assert!(u.contains(&"phi_max_ratio"), "{u:?}");
    }

    #[test]
    fn frequency_is_unmeasured_below_two_cycles() {
        // Mirrors pt_score_breakdown's own skip rule, so the two cannot drift.
        let p = params(|p| {
            p.first_trough_depth = 39.0;
            p.f = 0.9;
            p.n = 1.5;
        });
        assert_eq!(unmeasured_params(&p), vec!["f"]);
    }

    #[test]
    fn frequency_is_unmeasured_when_it_rounds_to_nothing() {
        let p = params(|p| {
            p.first_trough_depth = 39.0;
            p.f = 0.0;
            p.n = 3.5;
        });
        assert_eq!(unmeasured_params(&p), vec!["f"]);
    }

    #[test]
    fn a_measured_zero_is_not_reported_as_unmeasured() {
        // phi_max_ratio can legitimately BE zero when a trough exists but the
        // oscillation died before a second peak. That is a measurement of a
        // heavily damped limb, not a missing value, and must not be flagged.
        let p = params(|p| {
            p.first_trough_depth = 35.9;
            p.phi_max_ratio = 0.0;
            p.f = 0.68;
            p.n = 2.5;
        });
        assert!(unmeasured_params(&p).is_empty());
    }

    #[test]
    fn the_json_payload_carries_what_was_unmeasured() {
        let p = params(|p| {
            p.first_trough_depth = 0.0;
            p.f = 0.0;
            p.n = 0.0;
        });
        let json = pt_score_to_json(&p, &HEALTHY_REF);
        assert!(json.contains("\"unmeasured\":[\"r2n\",\"phi_max_ratio\",\"f\"]"), "{json}");
    }

    #[test]
    fn a_clean_trial_reports_an_empty_unmeasured_list() {
        let p = params(|p| {
            p.first_trough_depth = 39.0;
            p.f = 0.9;
            p.n = 3.5;
        });
        assert!(pt_score_to_json(&p, &HEALTHY_REF).contains("\"unmeasured\":[]"));
    }


    // -- Excursion gate (ported from pendulastic_pt_score.excursion_ok) -----
    // Python added this after the Rust port and the phone never had it. It
    // refuses to interpret a swing that collapsed or one that is arithmetically
    // impossible. Both directions matter: the seed-window bug produced
    // A0 = 418.1 deg on P9 at 97.3% coverage and a MAS grade was printed off it.

    #[test]
    fn a_normal_swing_is_interpretable() {
        let p = params(|p| p.a0_deg = 46.6); // control mean
        assert!(excursion_ok(&p));
        assert!(excursion_reason(&p).is_none());
    }

    #[test]
    fn a_collapsed_swing_is_refused() {
        let p = params(|p| p.a0_deg = 9.0); // the real P9 case
        assert!(!excursion_ok(&p));
        let why = excursion_reason(&p).unwrap();
        assert!(why.contains("Insufficient excursion"), "{why}");
        assert!(why.contains("9.0"), "{why}");
    }

    #[test]
    fn an_impossible_swing_is_refused() {
        // A0 is the initial extension of an INTERIOR knee angle: it cannot
        // exceed 180 at all, so 418.1 means the reconstruction failed.
        let p = params(|p| p.a0_deg = 418.1);
        assert!(!excursion_ok(&p));
        let why = excursion_reason(&p).unwrap();
        assert!(why.contains("Impossible excursion"), "{why}");
    }

    #[test]
    fn the_gate_boundaries_match_the_python_reference() {
        assert_eq!(MIN_INTERPRETABLE_A0_DEG, 30.0);
        assert_eq!(MAX_INTERPRETABLE_A0_DEG, 120.0);
        assert!(excursion_ok(&params(|p| p.a0_deg = 30.0)), "floor is inclusive");
        assert!(excursion_ok(&params(|p| p.a0_deg = 120.0)), "ceiling is inclusive");
        assert!(!excursion_ok(&params(|p| p.a0_deg = 29.999)));
        assert!(!excursion_ok(&params(|p| p.a0_deg = 120.001)));
    }

    #[test]
    fn a_non_finite_excursion_is_not_interpretable() {
        assert!(!excursion_ok(&params(|p| p.a0_deg = f64::NAN)));
        assert!(!excursion_ok(&params(|p| p.a0_deg = f64::INFINITY)));
    }

    #[test]
    fn an_uninterpretable_trial_reports_no_zone_but_keeps_its_score() {
        // Mirrors mas_estimate: refuse the verdict, keep the number. Printing
        // a band off a 418 deg reconstruction is the failure being closed.
        let p = params(|p| {
            p.a0_deg = 418.1;
            p.first_trough_depth = 39.0;
        });
        let json = pt_score_to_json(&p, &HEALTHY_REF);
        assert!(json.contains("\"zone\":\"uninterpretable\""), "{json}");
        assert!(json.contains("\"score\":"), "the score is still reported: {json}");
        assert!(json.contains("Impossible excursion"), "{json}");
    }

    #[test]
    fn an_interpretable_trial_still_reports_its_zone() {
        let p = params(|p| {
            p.a0_deg = 46.6;
            p.a1_deg = 85.6;        // a real first swing: the oscillation gate reads this
            p.first_trough_depth = 39.0;
        });
        let json = pt_score_to_json(&p, &HEALTHY_REF);
        assert!(!json.contains("uninterpretable"), "{json}");
        assert!(json.contains("\"excursion_reason\":null"), "{json}");
    }


    #[test]
    fn a_non_finite_score_stays_unknown_even_when_the_excursion_is_refused() {
        // The two zones answer different questions: `unknown` = the score is
        // not a number, `uninterpretable` = it is a number the swing cannot
        // support. Both conditions hold here (a0_deg 0.0 fails the gate AND
        // the total is non-finite); `unknown` is the more fundamental claim
        // and must win, or a caller loses the fact that there is no number.
        let p = params(|p| {
            p.a0_deg = 0.0;
            p.f = f64::NAN;
            p.n = 5.0;
        });
        let json = pt_score_to_json(&p, &HEALTHY_REF);
        assert!(json.contains("\"zone\":\"unknown\""), "{json}");
        // The refusal is still reported -- withholding it would hide WHY the
        // trial is doubly unusable.
        assert!(json.contains("Insufficient excursion"), "{json}");
    }


    // -- Simple 4-parameter score (pendulastic_app's live view) -------------
    // pendulastic_app.py:1799 displays compute_pt_score_simple, not the full
    // seven-parameter score, so the phone and the capture app were reporting
    // different numbers for the same trial. The simple score deliberately drops
    // area_ratio and f -- which are precisely the two that saturate or go
    // unmeasurable on a rigid limb.

    #[test]
    fn the_simple_score_uses_four_parameters_not_seven() {
        assert_eq!(N_SIMPLE, 4);
    }

    #[test]
    fn a_reference_trial_scores_zero_on_both_scales() {
        let p = params(|_p| {}); // params() defaults ARE the healthy reference
        assert!(pt_score_simple(&p, &HEALTHY_REF).abs() < 1e-12);
        assert!(pt_score(&p, &HEALTHY_REF).abs() < 1e-12);
    }

    #[test]
    fn the_simple_score_ignores_area_ratio_and_f() {
        // Both are excluded by _SIMPLE_KEYS, so moving them must not move it.
        let base = pt_score_simple(&params(|_p| {}), &HEALTHY_REF);
        let moved = pt_score_simple(&params(|p| {
            p.area_ratio = 0.99;
            p.f = 0.0;
        }), &HEALTHY_REF);
        assert!((base - moved).abs() < 1e-12, "{base} vs {moved}");
        // ...while the full score DOES move on the same params.
        assert!(pt_score(&params(|p| { p.area_ratio = 0.99; p.f = 0.0; }), &HEALTHY_REF)
                > pt_score(&params(|_p| {}), &HEALTHY_REF));
    }

    #[test]
    fn the_simple_score_penalises_only_below_reference() {
        // All four simple keys are "penalise below" -- above-reference values
        // contribute nothing, matching the reference's one-directional loop.
        let above = pt_score_simple(&params(|p| {
            p.r2n = 99.0;
            p.n = 99.0;
            p.phi_max_ratio = 99.0;
            p.omega_max_n = 99.0;
        }), &HEALTHY_REF);
        assert!(above.abs() < 1e-12, "{above}");
    }

    #[test]
    fn a_rigid_limb_scores_lower_on_the_simple_scale_than_the_full_one() {
        // The divergence that matters in practice: dropping area_ratio (which
        // saturates near 1.0 with no return swing) roughly halves the number
        // the operator sees.
        let p = params(|p| {
            p.r2n = 0.0;
            p.n = 0.0;
            p.phi_max_ratio = 0.0;
            p.omega_max_n = 2.5;
            p.f = 0.0;
            p.area_ratio = 0.99;
            p.a0_deg = 57.7;
        });
        let full = pt_score(&p, &HEALTHY_REF);
        let simple = pt_score_simple(&p, &HEALTHY_REF);
        assert!(simple < full, "simple {simple} should be below full {full}");
    }

    #[test]
    fn the_json_payload_carries_both_scores() {
        let p = params(|p| p.a0_deg = 46.6);
        let json = pt_score_to_json(&p, &HEALTHY_REF);
        assert!(json.contains("\"score\":"), "{json}");
        assert!(json.contains("\"score_simple\":"), "{json}");
    }


    #[test]
    /// The selection path and the canonical path must not be two scorers.
    ///
    /// `pt_score_breakdown` has the six terms written out by hand; the
    /// selection path dispatches on a key string. If they ever disagree on the
    /// canonical set, one of them is wrong and the app would show a different
    /// number from the record. Checked per term, not just on the total, so an
    /// error that cancels between terms still fails.
    fn the_selection_path_reproduces_the_canonical_breakdown() {
        for (label, mutate) in [
            ("healthy-ish", (|p: &mut PtParams| {
                p.r2n = 1.0; p.n = 6.5; p.phi_max_ratio = 0.6667;
                p.omega_max_n = 9.5672; p.omega_min_n = -9.4152;
                p.f = 0.8839; p.area_ratio = 0.0945;
            }) as fn(&mut PtParams)),
            ("mid", |p: &mut PtParams| {
                p.r2n = 0.8; p.n = 4.0; p.phi_max_ratio = 0.4;
                p.omega_max_n = 6.0; p.omega_min_n = -5.0;
                p.f = 0.7; p.area_ratio = 0.2;
            }),
            ("f unscorable", |p: &mut PtParams| {
                p.r2n = 0.42; p.n = 1.5; p.phi_max_ratio = 0.11;
                p.omega_max_n = 2.5; p.omega_min_n = 0.004;
                p.f = 0.0; p.area_ratio = 0.94;
            }),
        ] {
            let p = params(mutate);
            let c = pt_score_breakdown(&p, &HEALTHY_REF);
            // The canonical set in `total()`'s own field order. NOT
            // `ordered()`, which sorts by magnitude for display -- summing in
            // that order differs from `total()` in the last bit, since f64
            // addition is not associative. That is a property of the display
            // helper, not a formula difference, and asserting through it would
            // have made this test fail for the wrong reason.
            let keys = CANONICAL_PT_KEYS;
            let selected = pt_score_breakdown_selected(&p, &HEALTHY_REF, &keys);
            let expect = [c.r2n, c.n, c.phi_max_ratio, c.f, c.area_ratio];
            for (i, (k, v)) in selected.iter().enumerate() {
                assert_eq!(*k, keys[i], "{label}: key order diverged");
                assert_eq!(
                    *v, expect[i],
                    "{label}: {k} canonical {:.17} vs selected {v:.17}", expect[i]
                );
            }
            assert_eq!(
                c.total(),
                pt_score_selected(&p, &HEALTHY_REF, &keys),
                "{label}: totals diverged"
            );
        }
    }

    #[test]
    /// The JSON the app reads must flag a non-canonical selection, and must
    /// distinguish "not measured" from "measured as perfect".
    fn the_selection_json_flags_canonicity_and_unscorable_terms() {
        // f unscorable on this trial: f = 0.0 and n = 1.5.
        let p = params(|p| {
            p.r2n = 0.42; p.n = 1.5; p.phi_max_ratio = 0.11;
            p.omega_max_n = 2.5; p.omega_min_n = 0.004; p.f = 0.0; p.area_ratio = 0.94;
        });

        let canon = pt_score_selected_from_scalars(
            &p, "r2n,n,phi_max_ratio,f,area_ratio");
        assert!(canon.contains("\"canonical\":true"), "{canon}");
        // f is selected but cannot be scored, so it is named and left out of
        // the divisor rather than silently contributing a flattering zero.
        assert!(canon.contains("\"unscorable\":[\"f\"]"), "{canon}");
        assert!(canon.contains("\"n_scored\":4"), "{canon}");

        // Order must not decide canonicity -- the UI emits toggle order.
        let shuffled = pt_score_selected_from_scalars(
            &p, "area_ratio,f,phi_max_ratio,n,r2n");
        assert!(shuffled.contains("\"canonical\":true"), "{shuffled}");

        // Adding omega_max_n back is NOT canonical: it left the scored set on
        // 2026-11-16 and is selectable for inspection only.
        let with_omega = pt_score_selected_from_scalars(
            &p, "r2n,n,phi_max_ratio,omega_max_n,f,area_ratio");
        assert!(with_omega.contains("\"canonical\":false"), "{with_omega}");

        // All seven is NOT canonical: omega_min_n is not in the scored set.
        let all7 = pt_score_selected_from_scalars(&p, &ALL_PT_KEYS.join(","));
        assert!(all7.contains("\"canonical\":false"), "{all7}");

        // A subset is not canonical either, and unknown names are reported.
        let odd = pt_score_selected_from_scalars(&p, "n,area_ratio,not_a_param");
        assert!(odd.contains("\"canonical\":false"), "{odd}");
        assert!(odd.contains("\"unknown\":[\"not_a_param\"]"), "{odd}");
    }

    #[test]
    /// Deselecting a term must REDISTRIBUTE its share, not leave a hole.
    ///
    /// This is the property that makes a toggle honest. If the divisor stayed
    /// fixed, removing any parameter would always lower the score, so every
    /// toggle would read as "less impaired" regardless of what it removed and
    /// the panel would teach the opposite of the truth.
    fn deselecting_a_term_redistributes_rather_than_leaving_a_hole() {
        let p = params(|p| {
            p.r2n = 0.8; p.n = 4.0; p.phi_max_ratio = 0.4;
            p.omega_max_n = 6.0; p.omega_min_n = -5.0; p.f = 0.7; p.area_ratio = 0.2;
        });
        let six = ["r2n", "n", "phi_max_ratio", "omega_max_n", "f", "area_ratio"];
        let five = ["r2n", "n", "phi_max_ratio", "omega_max_n", "area_ratio"];
        let b6 = pt_score_breakdown_selected(&p, &HEALTHY_REF, &six);
        let b5 = pt_score_breakdown_selected(&p, &HEALTHY_REF, &five);
        // Every surviving term grows by exactly 6/5.
        for (k, v5) in &b5 {
            let v6 = b6.iter().find(|(kk, _)| kk == k).map(|(_, v)| *v).unwrap();
            let expected = v6 * 6.0 / 5.0;
            assert!(
                (v5 - expected).abs() < 1e-15,
                "{k}: dropping f gave {v5:.17}, expected {expected:.17}"
            );
        }
        // And a single-term selection carries the whole scale.
        let one = pt_score_breakdown_selected(&p, &HEALTHY_REF, &["n"]);
        let n6 = b6.iter().find(|(k, _)| k == "n").map(|(_, v)| *v).unwrap();
        assert!((one[0].1 - n6 * 6.0).abs() < 1e-15, "n alone should be 6x its 1/6 share");
    }

    #[test]
    // The golden values carry every digit the reference prints, and the
    // assertion formats the measured value at the same 17 digits so a mismatch
    // is legible. Trimming the literals to f64's representable width, as
    // clippy asks, would make the expected and printed forms differ.
    #[allow(clippy::excessive_precision)]
    fn both_scores_match_the_python_reference_bit_for_bit() {
        // Values produced by pendulastic_pt_score.compute_pt_score_simple /
        // compute_pt_score on this exact params dict, printed at 17 significant
        // digits. A structural test would pass on a port that got the formula
        // subtly wrong; this one cannot.
        let p = params(|p| {
            p.r2n = 0.42;
            p.n = 1.5;
            p.phi_max_ratio = 0.11;
            p.omega_max_n = 2.5;
            p.omega_min_n = 0.004;
            p.f = 0.0;
            p.area_ratio = 0.94;
        });
        let simple = pt_score_simple(&p, &HEALTHY_REF);
        let full = pt_score(&p, &HEALTHY_REF);
        // simple was 0.697_993_284_813_920_31 against the 2026-10-27 HEALTHY_REF.
        assert!((simple - 0.699_705_693_206_296_5_f64).abs() < 1e-15, "simple={simple:.17}");
        // History of `full` on this fixture, all against the then-current
        // HEALTHY_REF: 1.768_336_341_387_656_72 under the 7-term sum, then
        // 1.896_321_590_796_999_47 under the 6-term sum (dropping omega_min_n
        // also dropped the /7 in every other denominator, and area_ratio sat
        // far above the then-reference, 0.94 vs 0.0945), then
        // 2.275_585_908_956_399_45 under the divisor rescale: f = 0.0 and
        // n = 1.5, so f is unscorable and only FIVE terms carry the scale.
        //
        // Then 1.422_947_289_232_789_7 once HEALTHY_REF was re-derived from
        // the corrected control cohort (2026-10-27): area_ratio's reference
        // rose 0.0945 -> 0.1766, so its term fell 1.691 -> 0.865. Then
        // 1.480_145_961_001_270_8 once it was re-derived with the
        // drift-correction bound (2026-11-16): area_ratio's reference fell
        // 0.1766 -> 0.1678, so its term rose.
        //
        // Now higher, because omega_max_n left the canonical set (2026-11-16):
        // with f unscorable only FOUR terms carry the scale, and area_ratio's
        // share widens again, /5 -> /4. f's reference moving 0.9511 -> 0.9501
        // (N from the first trough) leaves it alone: f is unscorable here.
        assert!((full - 1.693_882_790_072_013_7_f64).abs() < 1e-15, "full={full:.17}");
    }

}

/// Parameters whose `HEALTHY_REF` entry is not defensible as a reference and
/// must not be shown as one. The measured VALUE is still displayed; only the
/// comparison is withheld.
///
/// EMPTY as of the 2026-09-09 recalibration. `n` was the sole entry, withheld
/// because its 3.5 was the old 4-second oscillation cap rather than any
/// measurement of control legs. It is now the best-supported value in the
/// whole reference: Popovic-Maneski 2017 publishes healthy N as 6 to 7, and
/// our own 46-trial control cohort independently measured 6.5.
///
/// Kept rather than deleted because the mechanism is still needed -- five of
/// the seven entries have no published counterpart at all, and if any is later
/// judged indefensible this is where it goes.
pub const WITHDRAWN_REFS: &[&str] = &[];

/// `HEALTHY_REF` as JSON, with the withdrawn entries named so a display can
/// show the measured value without inventing a comparison for it.
pub fn healthy_ref_to_json(h: &HealthyRef) -> String {
    let withdrawn = WITHDRAWN_REFS
        .iter()
        .map(|k| format!("\"{k}\""))
        .collect::<Vec<_>>()
        .join(",");
    format!(
        concat!(
            "{{\"reference\":{{\"r2n\":{},\"n\":{},\"phi_max_ratio\":{},",
            "\"omega_max_n\":{},\"omega_min_n\":{},\"f\":{},\"area_ratio\":{}}},",
            "\"withdrawn\":[{}]}}"
        ),
        fmt_f64(h.r2n),
        fmt_f64(h.n),
        fmt_f64(h.phi_max_ratio),
        fmt_f64(h.omega_max_n),
        fmt_f64(h.omega_min_n),
        fmt_f64(h.f),
        fmt_f64(h.area_ratio),
        withdrawn
    )
}
