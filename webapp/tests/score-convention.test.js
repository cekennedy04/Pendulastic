import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  LIVE_LABEL, ANALYSIS_LABEL, FOOTING_NOT_RECORDED,
  conventionOf, captureConventionNote, storedConventionNote, storedConventionTag,
  footingLabel, trendConventionCaptions,
} from '../src/score-convention.js';
import { trialSummary } from '../src/views/trials.js';
import { sessionSeries, footingOf } from '../src/views/trends.js';
import { seriesFor, chartSpecs } from '../src/trend-charts.js';

// One trial has two sets of numbers: the capture screen shows the live
// convention, the stored record holds the analysis one (PR #133, interim
// option B). Every screen that shows either says which it is showing.

const analysisTrial = {
  id: 'a', side: 'left', params: { n: 4, a0_deg: 60 },
  drift_correction: 'analysis', analysis_refusal: null, scoring_footing: 'ref-100hz-ema0.5-flexrec',
};
const refusedTrial = {
  id: 'r', side: 'left', params: { n: 4, a0_deg: 62 },
  drift_correction: 'live', analysis_refusal: 'insufficient_samples',
  scoring_footing: 'ref-100hz-ema0.5-flexrec',
};
// What the live app stored before the fix: live numbers, no footing.
const oldTrial = {
  id: 'o', side: 'left', params: { n: 4, a0_deg: 64 },
  drift_correction: 'live', analysis_refusal: 'not_available', scoring_footing: null,
};

test('the two conventions have fixed plain names', () => {
  assert.equal(LIVE_LABEL, 'live (no drift correction)');
  assert.equal(ANALYSIS_LABEL, 'analysis (drift-corrected)');
  assert.equal(FOOTING_NOT_RECORDED, 'footing not recorded');
});

test('a record without the field is live, as the export already reads it', () => {
  assert.equal(conventionOf(analysisTrial), 'analysis');
  assert.equal(conventionOf(refusedTrial), 'live');
  assert.equal(conventionOf({ params: {} }), 'live');
});

test('the capture screen names the one convention it shows and saves', () => {
  assert.equal(captureConventionNote({ analysisStored: true }), 'Shown and saved: analysis (drift-corrected).');
  // A wasm without the analysis trajectory: the numbers are analysis, the
  // waveform's marks are not.
  assert.equal(
    captureConventionNote({ analysisStored: true, analysisMarks: false }),
    'Shown and saved: analysis (drift-corrected). Waveform marks, neutral line and angle scale: live.',
  );
});

test('a record that holds the analysis trajectory makes no claim about live marks', () => {
  assert.equal(
    storedConventionNote({ ...analysisTrial, trajectory_convention: 'analysis' }),
    'Stored record: analysis (drift-corrected).',
  );
  // Stored by PR #133 before the field existed, or by a wasm before 0.5.1.
  for (const t of [analysisTrial, { ...analysisTrial, trajectory_convention: 'live' }]) {
    assert.match(storedConventionNote(t), /Waveform marks, neutral line and angle scale: live\.$/);
  }
});

test('the capture screen says so when the analysis pass was refused', () => {
  assert.equal(
    captureConventionNote({ analysisStored: false, refusal: 'insufficient_samples' }),
    'Shown and saved: live (no drift correction); the analysis pass was refused (too few samples). Not comparable with drift-corrected trials.',
  );
  assert.equal(
    captureConventionNote({ analysisStored: false, refusal: 'release_never_detected' }),
    'Shown and saved: live (no drift correction); the analysis pass was refused (no release found). Not comparable with drift-corrected trials.',
  );
  // A cached wasm from before the analysis convention: nothing was refused.
  assert.equal(
    captureConventionNote({ analysisStored: false, refusal: 'not_available' }),
    'Shown and saved: live (no drift correction); this build has no analysis pass. Not comparable with drift-corrected trials.',
  );
  // No analysis numbers and no reason given: say only that, not why.
  assert.equal(
    captureConventionNote({ analysisStored: false, refusal: null }),
    'Shown and saved: live (no drift correction); the analysis numbers are not available. Not comparable with drift-corrected trials.',
  );
  assert.equal(
    captureConventionNote({ analysisStored: false }),
    'Shown and saved: live (no drift correction); the analysis numbers are not available. Not comparable with drift-corrected trials.',
  );
  // An unknown code is shown as it came, never dropped.
  assert.match(captureConventionNote({ analysisStored: false, refusal: 'new_code' }), /refused \(new_code\)/);
});

test('a reopened trial names the convention its stored numbers are in', () => {
  assert.equal(
    storedConventionNote(analysisTrial),
    'Stored record: analysis (drift-corrected). Waveform marks, neutral line and angle scale: live.',
  );
  assert.equal(
    storedConventionNote(refusedTrial),
    'Stored record: live (no drift correction); the analysis pass was refused (too few samples).',
  );
  assert.equal(
    storedConventionNote(oldTrial),
    'Stored record: live (no drift correction); analysis numbers not stored.',
  );
  assert.equal(
    storedConventionNote({ params: { n: 1 } }),
    'Stored record: live (no drift correction).',
  );
});

// The analysis pass can throw its own correction away (the core's
// `drift_correction_rejected`) and score the curve without it. The record is
// still the analysis pass's, but "drift-corrected" would not be true of it.
test('an analysis record whose correction was rejected is not called drift-corrected', () => {
  const rejected = { ...analysisTrial,
    scoring_quality: { drift_correction: 'none', drift_correction_rejected: 'tail', quality_flags: [] } };
  const label = 'analysis (drift correction rejected, scored without it)';
  assert.equal(storedConventionTag(rejected), label);
  assert.equal(storedConventionNote(rejected), `Stored record: ${label}. Waveform marks, neutral line and angle scale: live.`);
  assert.equal(
    captureConventionNote({ analysisStored: true, scoringQuality: rejected.scoring_quality }),
    `Shown and saved: ${label}.`,
  );
  // Not rejected: the ordinary label.
  const kept = { ...analysisTrial,
    scoring_quality: { drift_correction: 'tail', drift_correction_rejected: null, quality_flags: [] } };
  assert.equal(storedConventionTag(kept), 'analysis (drift-corrected)');
});

test('an unscored recording has no numbers, so no convention line', () => {
  assert.equal(storedConventionNote({ scorable: false, params: null }), null);
  assert.equal(storedConventionTag({ scorable: false, params: null }), null);
});

test('each Trials row names the convention of the numbers on it', () => {
  assert.equal(storedConventionTag(analysisTrial), 'analysis (drift-corrected)');
  assert.equal(storedConventionTag(refusedTrial), 'live (no drift correction), analysis refused');
  assert.equal(storedConventionTag(oldTrial), 'live (no drift correction)');
  assert.match(trialSummary(analysisTrial, 0).meta, /A0 60\.0° · analysis \(drift-corrected\)$/);
  assert.match(trialSummary(refusedTrial, 0).meta, /live \(no drift correction\), analysis refused$/);
  assert.ok(!/drift/.test(trialSummary({ side: 'left', scorable: false, params: null }, 0).meta));
});

// ---- trends -----------------------------------------------------------------

test('a null footing is "not recorded", never assumed to be the old footing', () => {
  assert.equal(footingOf(oldTrial), null);
  assert.equal(footingLabel(null), 'footing not recorded');
  assert.equal(footingLabel(undefined), 'footing not recorded');
  assert.equal(footingLabel('ref-100hz-ema0.5-flexrec'), 'footing ref-100hz-ema0.5-flexrec');
});

test('live and analysis trials on one footing never share a trend point', () => {
  const s = sessionSeries(
    [{ id: 's1', timestamp: 1 }],
    { s1: [analysisTrial, { ...analysisTrial, id: 'a2', params: { n: 4, a0_deg: 61 } }, refusedTrial] },
    { scoreOf: () => 0.3 },
  );
  assert.equal(s.length, 2, 'the refused (live) trial was pooled with the analysis ones');
  assert.deepEqual(
    s.map((p) => [p.convention, p.footing, p.a0, p.n]).sort(),
    [['analysis', 'ref-100hz-ema0.5-flexrec', 60.5, 2], ['live', 'ref-100hz-ema0.5-flexrec', 62, 1]],
  );
});

test('the chart never joins a live point to an analysis point', () => {
  const [leg] = seriesFor([
    { leg: 'left', date: 1, a0: 60, footing: 'f', convention: 'analysis' },
    { leg: 'left', date: 1, a0: 62, footing: 'f', convention: 'live' },
    { leg: 'left', date: 2, a0: 61, footing: 'f', convention: 'analysis' },
  ], 'a0');
  assert.deepEqual(leg.points.map((p) => p.conv), ['analysis', 'live', 'analysis']);
  // The footing segment is unchanged; the convention is a second key.
  assert.deepEqual(leg.points.map((p) => p.seg), ['f', 'f', 'f']);
});

test('the trend charts name every convention and footing drawn, inside the image', () => {
  const points = [
    { leg: 'left', date: 1, a0: 64, pt7: 0.2, footing: null, convention: 'live' },
    { leg: 'left', date: 2, a0: 60, pt7: 0.3, footing: 'ref-100hz-ema0.5-flexrec', convention: 'analysis' },
  ];
  const caps = trendConventionCaptions(points);
  assert.deepEqual(caps, [
    '■ live (no drift correction) · footing not recorded',
    '● analysis (drift-corrected) · footing ref-100hz-ema0.5-flexrec',
    'Lines join only points with the same convention and footing; "footing not recorded" points are not joined.',
  ]);
  // With every footing recorded there is nothing to except.
  assert.deepEqual(trendConventionCaptions([
    { leg: 'left', date: 1, footing: 'f', convention: 'live' },
    { leg: 'left', date: 2, footing: 'f', convention: 'analysis' },
  ]).at(-1), 'Lines join only points with the same convention and footing.');
  // Alone, the unrecorded series still says its points are not joined.
  assert.deepEqual(trendConventionCaptions([{ leg: 'left', date: 1, footing: null, convention: 'live' }]), [
    '■ live (no drift correction) · footing not recorded',
    '"footing not recorded" points are not joined: their footing may differ.',
  ]);
  const specs = chartSpecs({ points, mas: [] });
  const captionsOf = (id) => specs.find(([cid]) => cid === id)[3];
  for (const c of caps) {
    assert.ok(captionsOf('chart-a0').includes(c), `A0 chart lacks "${c}"`);
    assert.ok(captionsOf('chart-pt7').includes(c), `PT7 chart lacks "${c}"`);
  }
  // The MAS chart is a clinician's grade, not a scored parameter.
  assert.deepEqual(captionsOf('chart-mas'), []);
});

test('one convention on one footing needs no "lines join" caption, and none with no points', () => {
  assert.deepEqual(
    trendConventionCaptions([{ leg: 'left', date: 1, footing: 'f', convention: 'analysis' }]),
    ['● analysis (drift-corrected) · footing f'],
  );
  assert.deepEqual(trendConventionCaptions([]), []);
});
