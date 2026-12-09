// Pendulastic Lateral: the PT score with lateral swing as an eighth parameter.
// Equation (1) of Popovic-Maneski et al. 2018 with one more term of the same
// shape and every term over 8 (mobile-imu-core/src/lateral_score.rs, pinned to
// pendulastic_lateral_score.py). Plan:
// docs/plans/2026-12-09-001-plan-pendulastic-lateral-app.md.
//
// The arithmetic lives in the Rust core. This file only decides WHICH stored
// trials belong to one leg's score and how the result is worded. Nothing here
// touches the DOM.

import {
  PUBLISHED_KEYS, PUBLISHED_LABELS, MIN_TRIALS_FOR_BAND, hasPublished, legText,
} from './published-score.js';

export { MIN_TRIALS_FOR_BAND, legText };

export const LATERAL_KEY = 'lateral_locked_pct';

export const LATERAL_KEYS = [...PUBLISHED_KEYS, LATERAL_KEY];

export const LATERAL_LABELS = {
  ...PUBLISHED_LABELS,
  [LATERAL_KEY]: 'Lateral swing (% of flexion swing)',
};

/// The trial's lateral swing, or null when it was not measured (no record,
/// a swing too small, or a trial stored before the measure existed). null is
/// "not measured", never 0 ("measured, and none").
export function lateralPctOf(trial) {
  const v = trial && trial.lateral_swing ? trial.lateral_swing.locked_pct : null;
  return typeof v === 'number' && Number.isFinite(v) ? v : null;
}

/// The per-trial objects that make up one leg's score, for
/// `lateral_score_from_trials`: same side, not excluded, scorable, not a
/// research recording, carrying the seven published parameters, and not
/// refused by the app's gate. A trial without a lateral value is passed with
/// `lateral_locked_pct: null`: the core leaves it out of the mean and counts
/// it, so the screen can say how many were left out.
export function legLateralTrials(trials, side, isRefused = () => false) {
  return (trials || [])
    .filter((t) => t && (t.side ?? null) === (side ?? null) && t.excluded_at == null
      && t.scorable !== false && !t.research && hasPublished(t) && !isRefused(t))
    .sort((a, b) => (a.timestamp ?? 0) - (b.timestamp ?? 0))
    .map((t) => ({ ...t.published, [LATERAL_KEY]: lateralPctOf(t) }));
}

/// How the core's `state` is worded. There is no control range for the
/// eight-term score yet, so a score from three or more trials is shown with
/// no verdict rather than with an invented cut-off.
export function stateText(state, nTrials) {
  if (state === 'no_band') return 'no control range yet for this score';
  if (state === 'provisional') {
    return `provisional: ${nTrials} of ${MIN_TRIALS_FOR_BAND} trials`;
  }
  return 'not available';
}

export const NO_LATERAL_SCORE_TEXT =
  'no score yet: no trial of this leg in this session has all eight parameters';

export const LATERAL_NOTE =
  'Popović-Maneski et al. 2018, equation 1, with lateral swing added as an eighth term '
  + 'of the same form; every term is divided by 8. From the mean of this leg’s trials in '
  + 'this session. Lateral swing is the sideways tip and twist that move in step with the '
  + 'swing, as a percentage of the flexion swing. Its control value (8.1 %) is the median of '
  + '9 control people measured by motion capture and has not been checked on the phone. '
  + 'The score rises with any difference from the control average, in either direction. '
  + 'Research use only.';

function fmt(x, digits) {
  return Number.isFinite(x) ? x.toFixed(digits) : '—';
}

function digitsFor(key) {
  return key === 'area_pct' || key === LATERAL_KEY ? 1 : 2;
}

/// What the panel shows for one leg, from `lateral_score_from_trials`'s
/// reply. null when there is nothing to show.
export function lateralView(result) {
  if (!result || !(result.n_trials > 0) || typeof result.score !== 'number'
      || !result.mean || !result.terms || !result.healthy) {
    return null;
  }
  const n = result.n_trials;
  const without = Number.isInteger(result.n_trials_without_lateral)
    ? result.n_trials_without_lateral : 0;
  return {
    value: fmt(result.score, 3),
    trials: `${n} trial${n === 1 ? '' : 's'}`,
    state: result.state,
    stateText: stateText(result.state, n),
    without: without > 0
      ? `${without} trial${without === 1 ? '' : 's'} left out: lateral swing not measured`
      : '',
    note: LATERAL_NOTE,
    rows: LATERAL_KEYS.map((k) => ({
      key: k,
      label: LATERAL_LABELS[k],
      leg: fmt(result.mean[k], digitsFor(k)),
      control: fmt(result.healthy[k], digitsFor(k)),
      term: fmt(result.terms[k], 3),
    })),
  };
}

/// The line under a trial's result: the measured lateral swing, or why there
/// is none. null when the trial carries no lateral field at all (the caller
/// hides the row).
export function lateralSwingNote(ls) {
  if (ls === undefined) return null;
  if (ls === null) {
    return 'Lateral swing: not measured (no swing window or too few samples).';
  }
  const v = ls.locked_pct;
  if (typeof v !== 'number' || !Number.isFinite(v)) {
    return 'Lateral swing: not measured (the swing is under 3° RMS).';
  }
  return `Lateral swing: ${v.toFixed(1)} % of the flexion swing (controls 8.1 %).`;
}
