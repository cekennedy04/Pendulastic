// Names for the two drift conventions, and the one line each screen shows.
//
// A live trial is scored twice (worker.js): the LIVE convention (no drift
// correction) and the ANALYSIS convention (drift-corrected). Every screen
// shows ONE of them for a trial, the same one: the analysis convention when
// that pass scored, otherwise the live one (option A; `displayedResult` in
// app.js makes the choice once, for the capture screen and the record). The
// line still names it, because trials stored on the live convention exist:
// every trial from before PR #133, and any the analysis pass refuses.
//
// Pure: no DOM, no wasm. Changes no number.

export const LIVE_LABEL = 'live (no drift correction)';
export const ANALYSIS_LABEL = 'analysis (drift-corrected)';
// The analysis pass ran but threw its own correction away (the core's
// `drift_correction_rejected`): the stored numbers are the analysis pass's,
// scored without the correction.
export const ANALYSIS_REJECTED_LABEL = 'analysis (drift correction rejected, scored without it)';
export const FOOTING_NOT_RECORDED = 'footing not recorded';
// Beside analysis numbers whose waveform is still the live pass's.
export const LIVE_MARKS_NOTE = 'Waveform marks, neutral line and angle scale: live.';

// A record without the field predates it and holds live numbers; export.js
// reads it the same way.
export function conventionOf(trial) {
  return trial && trial.drift_correction === 'analysis' ? 'analysis' : 'live';
}

function analysisLabel(scoringQuality) {
  return scoringQuality && scoringQuality.drift_correction_rejected
    ? ANALYSIS_REJECTED_LABEL : ANALYSIS_LABEL;
}

// The core's refusal codes in plain words. An unknown code is shown as it
// came rather than dropped.
const REFUSAL_WORDS = {
  insufficient_samples: 'too few samples',
  release_never_detected: 'no release found',
};
function refusalWords(code) {
  return REFUSAL_WORDS[code] || String(code);
}

// The capture screen, after a trial scores. `analysisStored` is whether the
// analysis pair arrived (so the saved record holds it); `refusal` is the
// worker's `detrendedRefusal` when it did not; `scoringQuality` is the
// analysis pass's own report.
//
// One convention is shown and saved. `analysisMarks` is whether the waveform's
// marks are the analysis pass's too (false on a wasm without the analysis
// trajectory, crate before 0.5.1).
export function captureConventionNote({
  analysisStored, refusal = null, scoringQuality = null, analysisMarks = true,
} = {}) {
  if (analysisStored) {
    const marks = analysisMarks ? '' : ` ${LIVE_MARKS_NOTE}`;
    return `Shown and saved: ${analysisLabel(scoringQuality)}.${marks}`;
  }
  // 'not_available' is the worker's own code for a wasm without the analysis
  // exports. No code at all is not a reason, so none is claimed.
  let why = 'the analysis numbers are not available';
  if (refusal === 'not_available') why = 'this build has no analysis pass';
  else if (refusal != null) why = `the analysis pass was refused (${refusalWords(refusal)})`;
  return `Shown and saved: ${LIVE_LABEL}; ${why}. Not comparable with drift-corrected trials.`;
}

// A stored trial reopened from the Trials list. null for a recording with no
// numbers to name a convention for.
export function storedConventionNote(trial) {
  if (!trial || trial.params == null) return null;
  if (conventionOf(trial) === 'analysis') {
    // A record from before the analysis trajectory (crate 0.5.1) holds the
    // live pass's trajectory beside analysis numbers, and says so.
    if (trial.trajectory_convention === 'analysis') return `Stored record: ${analysisLabel(trial.scoring_quality)}.`;
    return `Stored record: ${analysisLabel(trial.scoring_quality)}. ${LIVE_MARKS_NOTE}`;
  }
  const refusal = trial.analysis_refusal;
  if (refusal == null) return `Stored record: ${LIVE_LABEL}.`;
  // 'not_available' is also what every live trial stored before PR #133
  // carries, when an analysis pass ran and its numbers were dropped on the
  // way to the record. So it says what the record lacks, not why.
  if (refusal === 'not_available') return `Stored record: ${LIVE_LABEL}; analysis numbers not stored.`;
  return `Stored record: ${LIVE_LABEL}; the analysis pass was refused (${refusalWords(refusal)}).`;
}

// The short form for one row of the Trials list.
export function storedConventionTag(trial) {
  if (!trial || trial.params == null) return null;
  if (conventionOf(trial) === 'analysis') return analysisLabel(trial.scoring_quality);
  const refusal = trial.analysis_refusal;
  return refusal != null && refusal !== 'not_available'
    ? `${LIVE_LABEL}, analysis refused` : LIVE_LABEL;
}

// A record with no footing was scored before the field was stored. Which
// footing that was is not known from the record, so it is not guessed.
export function footingLabel(footing) {
  return footing ? `footing ${footing}` : FOOTING_NOT_RECORDED;
}

// Marker per convention on the trend charts: a square for live, a disc for
// analysis. trend-charts.js draws the same shapes.
export const CONVENTION_MARK = { live: '■', analysis: '●' };

// Caption lines for the A0 and PT7 trend charts: one per (convention,
// footing) drawn, in first-seen order. Drawn INTO the canvas, so an exported
// figure carries them.
export function trendConventionCaptions(points) {
  const seen = new Map();
  for (const p of points || []) {
    const convention = p.convention === 'analysis' ? 'analysis' : 'live';
    const key = JSON.stringify([convention, p.footing ?? null]);
    if (!seen.has(key)) {
      const name = convention === 'analysis' ? ANALYSIS_LABEL : LIVE_LABEL;
      seen.set(key, `${CONVENTION_MARK[convention]} ${name} · ${footingLabel(p.footing)}`);
    }
  }
  const lines = [...seen.values()];
  // Points with no recorded footing may not share one, so the chart does not
  // join them (trend-charts.js) and the caption does not say it does.
  const unrecorded = (points || []).some((p) => !p.footing);
  if (lines.length > 1) {
    lines.push(unrecorded
      ? 'Lines join only points with the same convention and footing; "footing not recorded" points are not joined.'
      : 'Lines join only points with the same convention and footing.');
  } else if (unrecorded) {
    lines.push('"footing not recorded" points are not joined: their footing may differ.');
  }
  return lines;
}
