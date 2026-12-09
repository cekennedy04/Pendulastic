// The PT score as published: equation (1) of Popovic-Maneski et al., IEEE
// Trans Neural Syst Rehabil Eng 2018;26(1):181-187,
// https://doi.org/10.1109/TNSRE.2017.2771466.
//
// The arithmetic lives in mobile-imu-core (published_score.rs, pinned to
// popovic_pt_score.py by golden fixtures). This file only decides WHICH stored
// trials belong to one leg's score and how the result is worded. Nothing here
// touches the DOM.
//
// The paper scores a subject from the mean of three trials, so the score is a
// property of a leg in a session, not of one trial: fewer than three trials is
// shown as provisional and carries no control-range statement.

export const MIN_TRIALS_FOR_BAND = 3;

export const PUBLISHED_KEYS = [
  'R2n', 'N', 'phi_max_rad', 'omega_max_rad_s', 'omega_min_rad_s', 'f', 'area_pct',
];

export const PUBLISHED_LABELS = {
  R2n: 'Relaxation index R2n',
  N: 'Swings N',
  phi_max_rad: 'First return peak (rad)',
  omega_max_rad_s: 'Peak flexion velocity (rad/s)',
  omega_min_rad_s: 'Peak extension velocity (rad/s)',
  f: 'Swing frequency (Hz)',
  area_pct: 'Area asymmetry (%)',
};

/// True when a stored trial carries all seven published parameters as finite
/// numbers. A trial recorded before the published score existed has none.
export function hasPublished(trial) {
  const p = trial && trial.published;
  return Boolean(p) && PUBLISHED_KEYS.every((k) => Number.isFinite(p[k]));
}

/// The published parameters of the trials that make up one leg's score:
/// same side, not excluded, scorable, not a research recording, carrying the
/// published parameters, and not refused by the app's gate (`isRefused`).
export function legPublishedTrials(trials, side, isRefused = () => false) {
  return (trials || [])
    .filter((t) => t && (t.side ?? null) === (side ?? null) && t.excluded_at == null
      && t.scorable !== false && !t.research && hasPublished(t) && !isRefused(t))
    .sort((a, b) => (a.timestamp ?? 0) - (b.timestamp ?? 0))
    .map((t) => t.published);
}

/// How the state from mobile-imu-core's `control_range_state` is worded. The
/// score is two-sided, so "outside" is never worded as "worse".
export function stateText(state, nTrials) {
  if (state === 'within_control_range') return 'within the control range';
  if (state === 'outside_control_range') return 'outside the control range';
  if (state === 'provisional') {
    return `provisional: ${nTrials} of ${MIN_TRIALS_FOR_BAND} trials`;
  }
  return 'not available';
}

export const NO_PUBLISHED_TEXT =
  'no score yet: no trial of this leg in this session passed the app’s checks';

/// How the panel names the leg it is scoring.
export function legText(side) {
  if (side === 'left') return 'left leg';
  if (side === 'right') return 'right leg';
  return 'leg not set';
}

export const PUBLISHED_NOTE =
  'Popović-Maneski et al. 2018, equation 1, from the mean of this leg’s trials in this '
  + 'session. Compared with 8 control people measured by motion capture, none examined by a '
  + 'clinician. The score rises with any difference from the control average, in either '
  + 'direction. Research use only.';

function fmt(x, digits) {
  return Number.isFinite(x) ? x.toFixed(digits) : '—';
}

/// What the panel shows for one leg, from `published_score_from_trials`'s
/// reply. null when there is nothing to show (no qualifying trial, or a wasm
/// that predates the published score).
export function publishedView(result) {
  if (!result || !(result.n_trials > 0) || typeof result.score !== 'number'
      || !result.mean || !result.terms || !result.healthy) {
    return null;
  }
  const n = result.n_trials;
  return {
    value: fmt(result.score, 3),
    trials: `${n} trial${n === 1 ? '' : 's'}`,
    state: result.state,
    stateText: stateText(result.state, n),
    note: PUBLISHED_NOTE,
    rows: PUBLISHED_KEYS.map((k) => ({
      key: k,
      label: PUBLISHED_LABELS[k],
      leg: fmt(result.mean[k], k === 'area_pct' ? 1 : 2),
      control: fmt(result.healthy[k], k === 'area_pct' ? 1 : 2),
      term: fmt(result.terms[k], 3),
    })),
  };
}
