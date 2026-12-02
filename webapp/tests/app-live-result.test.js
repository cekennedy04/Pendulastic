// A live capture, end to end through app.js itself: the worker's whole
// `result` message -> capture.js's router -> app.js `onResult` -> the stored
// record, and then the screens that read that record back.
//
// The other tests reach app.js's pure helpers and stop at the
// `typeof document` guard, so `onResult` (which once rebuilt the event from
// three positional arguments and dropped the rest) was covered by nothing.
// Here app.js's browser half runs against a small stand-in page built from
// the real index.html ids, an in-memory IndexedDB, and a Worker stand-in that
// runs the REAL worker handler on the REAL wasm. Nothing in app.js is mocked.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { PARAM_FIELDS } from '../src/session-store.js';
import { installPage } from './app-page-harness.mjs';

const wasmDir = new URL('../src/wasm/', import.meta.url);
if (!existsSync(new URL('mobile_imu_core_bg.wasm', wasmDir))) {
  throw new Error('webapp/src/wasm/ is missing. Run `npm run build:wasm` from webapp/ first.');
}
const wasmSource = readFileSync(new URL('mobile_imu_core_bg.wasm', wasmDir));
const { createWorkerHandler } = await import('../src/worker.js');

// The stand-in page (elements, canvas text recorder, in-memory IndexedDB).
const { el, nav, until, openTrial, dbStores, storedTrials, define } = installPage();

// ---- a Worker stand-in running the real handler on the real wasm -------------

// 100 Hz samples in the 7-float wire layout for (n, [gx, gy, gz]) segments.
function gyroSegments(segs) {
  const flat = [];
  let i = 0;
  for (const [n, g] of segs) {
    for (let k = 0; k < n; k++, i++) flat.push(i * 10, 0, 0, 9.81, g[0], g[1], g[2]);
  }
  return Float64Array.from(flat);
}
// A hold, then a swing that dies, with a constant gyro bias from the release
// on: the drift the analysis convention removes and the live one does not, so
// the two conventions give different numbers. `peak` and `decay` make two
// different trials.
function swing({ peak, decay, bias }) {
  const segs = [[250, [0, 0, 0]]];
  for (let k = 0; k < 6; k++) segs.push([45, [peak * decay ** k * (k % 2 === 0 ? 1 : -1) + bias, 0, 0]]);
  segs.push([300, [bias, 0, 0]]);
  return gyroSegments(segs);
}

// Set by each capture below: the samples the trial "records", and whether the
// analysis pass is refused for it.
let nextTrial = null;
const results = [];
class FakeWorker {
  constructor() {
    this.handle = createWorkerHandler();
    this.trial = nextTrial;
    this.queue = Promise.resolve();
  }
  postMessage(m) {
    this.queue = this.queue.then(() => this.run(m));
  }
  async run(m) {
    const post = (msg) => {
      let out = msg;
      if (msg.type === 'result') {
        // The refusal is the one thing staged: the core's own message with
        // the analysis pair withheld under the core's own refusal code.
        if (this.trial.refuse) {
          out = { ...msg, paramsDetrended: null, ptScoreDetrended: null, trajectoryDetrended: null,
            scoringQualityDetrended: null, detrendedRefusal: this.trial.refuse };
        }
        // A wasm from before crate 0.5.1: analysis numbers, no analysis trajectory.
        if (this.trial.noAnalysisTrajectory) {
          out = { ...out, trajectoryDetrended: null };
        }
        results.push(out);
      }
      this.onmessage?.({ data: structuredClone(out) });
    };
    if (m.type === 'start') {
      await this.handle({ type: 'start', cfg: { ...m.cfg, wasmSource } }, post);
    } else if (m.type === 'finish') {
      // The samples arrive at the worker rather than as devicemotion events:
      // this test is about what happens to the result, not about batching.
      await this.handle({ type: 'batch', buf: this.trial.samples.buffer }, post);
      await this.handle(m, post);
    } else {
      await this.handle(m, post);
    }
  }
  terminate() {}
}
define('Worker', FakeWorker);

// ---- driving the page -------------------------------------------------------

async function capture(trial) {
  const before = storedTrials().length;
  nextTrial = trial;
  await el('start').fire('click');
  await el('stop').fire('click');
  await until(() => storedTrials().length === before + 1, 'the trial to be stored');
  return { result: results.at(-1), record: storedTrials().at(-1) };
}
const picked = (params) => Object.fromEntries(PARAM_FIELDS.map((k) => [k, params[k]]));

const warn = console.warn;
console.warn = () => {}; // no AudioContext here; the app says so once and carries on
await import('../src/app.js');
// A participant and a leg, so the trials count toward a trend (a capture with
// no participant is filed under QUICK-TEST, which trends leave out).
nav('session');
await until(() => el('participant-select').children.length > 0, 'the session view');
el('participant-new').value = 'P-TEST';
await el('participant-add').fire('click');
await el('side-select').fire('click', { target: { closest: () => ({ dataset: { side: 'left' } }) } });
nav('capture');
console.warn = warn;

let first = null;
let second = null;

test('a live result reaches the stored record whole, in the analysis convention', { timeout: 30000 }, async () => {
  first = await capture({ samples: swing({ peak: 3.0, decay: 0.85, bias: 0.01 }), refuse: null });
  const { result, record } = first;
  assert.ok(result.paramsDetrended, 'the synthetic swing must score under the analysis convention');

  assert.equal(record.drift_correction, 'analysis');
  assert.equal(record.analysis_refusal, null);
  assert.deepEqual(record.params, picked(result.paramsDetrended));
  assert.notDeepEqual(record.params, picked(result.params), 'the two conventions must differ on this swing');
  assert.deepEqual(record.unmeasured, result.ptScoreDetrended.unmeasured || []);
  assert.deepEqual(record.scoring_quality, result.scoringQualityDetrended);
  assert.deepEqual(record.lateral_motion, result.lateralMotion);
  assert.deepEqual(record.axis_fit, result.axisFit);
  assert.ok(result.provenance.scoringFooting, 'the wasm must name its footing');
  assert.equal(record.scoring_footing, result.provenance.scoringFooting);
  assert.equal(record.score_formula_id, result.provenance.scoreFormulaId);
  // The stored waveform is the analysis pass's: the same trace as the live
  // one, with the marks the stored numbers were computed from.
  assert.ok(result.trajectoryDetrended, 'the wasm must return the analysis trajectory (crate 0.5.1)');
  assert.deepEqual(record.trajectory, result.trajectoryDetrended);
  assert.equal(record.trajectory_convention, 'analysis');
  assert.deepEqual(result.trajectoryDetrended.t, result.trajectory.t);
  assert.deepEqual(result.trajectoryDetrended.angle_deg, result.trajectory.angle_deg);
  assert.notEqual(result.trajectoryDetrended.neutral_deg, result.trajectory.neutral_deg,
    'the two passes must mark this swing differently');
  assert.ok(record.raw_jsonl.length > 1000, 'the raw log is stored with the trial');
  assert.equal(record.side, 'left');
  assert.equal(record.quick_test, false);
});

// Option A: one trial, one set of numbers. The capture screen shows the pass
// the record holds, so the score here is the one Trials, a reopened trial,
// trends and the export will show for this trial.
test('the capture screen shows the stored (analysis) score and says so', () => {
  const { result } = first;
  assert.equal(el('pt-score').hidden, false);
  assert.equal(el('pt-score-value').textContent, result.ptScoreDetrended.score.toFixed(4));
  assert.notEqual(result.ptScoreDetrended.score.toFixed(4), result.ptScore.score.toFixed(4),
    'the two conventions must score this swing differently for the check to mean anything');
  assert.equal(el('pt-score-label').textContent, 'Score for this trial');
  assert.equal(el('convention-note').hidden, false);
  assert.equal(el('convention-note').textContent, 'Shown and saved: analysis (drift-corrected).');
});

test('a refused analysis pass stores the live numbers and both screens say so', { timeout: 30000 }, async () => {
  second = await capture({ samples: swing({ peak: 2.0, decay: 0.7, bias: 0.02 }), refuse: 'insufficient_samples' });
  const { result, record } = second;
  assert.equal(record.drift_correction, 'live');
  assert.equal(record.analysis_refusal, 'insufficient_samples');
  assert.deepEqual(record.params, picked(result.params));
  assert.deepEqual(record.scoring_quality, result.scoringQuality);
  assert.equal(record.scoring_footing, result.provenance.scoringFooting);
  assert.deepEqual(record.trajectory, result.trajectory);
  assert.equal(record.trajectory_convention, 'live');
  assert.equal(el('pt-score-value').textContent, result.ptScore.score.toFixed(4));
  assert.equal(
    el('convention-note').textContent,
    'Shown and saved: live (no drift correction); the analysis pass was refused (too few samples). Not comparable with drift-corrected trials.',
  );
  assert.notEqual(second.result.ptScore.score.toFixed(4), first.result.ptScoreDetrended.score.toFixed(4),
    'the two trials must score differently for the header checks below to mean anything');
});

test('the Trials list names each row\'s convention', async () => {
  const rows = await openTrial(0);
  assert.match(rows[0][1], / · analysis \(drift-corrected\)$/);
  assert.match(rows[1][1], / · live \(no drift correction\), analysis refused$/);
});

test('a reopened trial shows its own score header, not the last capture\'s', async () => {
  await openTrial(0);
  assert.equal(el('pt-score-label').textContent, 'Stored record (score recomputed)');
  // The last capture on screen was the second trial. The header must now be
  // the FIRST trial's stored (analysis) score.
  assert.equal(el('pt-score').hidden, false);
  assert.equal(el('pt-score-value').textContent, first.result.ptScoreDetrended.score.toFixed(4));
  assert.notEqual(el('pt-score-value').textContent, second.result.ptScore.score.toFixed(4));
  assert.equal(el('convention-note').hidden, false);
  // The same number the capture screen showed for this trial.
  assert.equal(el('convention-note').textContent, 'Stored record: analysis (drift-corrected).');

  await openTrial(1);
  await until(() => el('pt-score-value').textContent === second.result.ptScore.score.toFixed(4),
    'the second stored trial to render');
  assert.equal(
    el('convention-note').textContent,
    'Stored record: live (no drift correction); the analysis pass was refused (too few samples).',
  );
});

// The export button exports the LAST CAPTURE's raw log (the live worker's).
// Left up over a reopened trial it would hand over another trial's log.
test('a reopened trial does not offer the last capture\'s raw-log export', async () => {
  // The last capture is still the newest thing recorded; its controls were up.
  await openTrial(0);
  assert.equal(el('export-actions').hidden, true, 'the last capture\'s export controls stayed up over an older trial');
});

// The capture-quality notes and the metric list sit inside the score panel.
// A stored trial the scorer cannot score (a non-finite parameter) has no
// composite, and hiding the panel for that took its "Check this trial" line
// and its out-of-plane note with it.
test('a reopened trial with no composite score keeps its capture-quality notes', async () => {
  const base = storedTrials()[0];
  const broken = { ...base, id: 'no-score', timestamp: base.timestamp - 500,
    params: { ...base.params, f: null },
    lateral_motion: { lateral_fraction: 0.18, lateral_peak_deg_s: 40 },
    axis_fit: { ...(base.axis_fit || {}), flags: ['motion_after_swing_settled'] } };
  dbStores.get('trials').rows.set(broken.id, broken);
  await openTrial(0); // sorted by time: the broken copy is first
  assert.equal(el('pt-score').hidden, false, 'the panel holding the notes was hidden');
  assert.equal(el('pt-score-value').textContent, 'not scorable');
  assert.equal(el('pt-score-label').textContent, 'Stored record (score recomputed)');
  assert.equal(el('axis-fit-note').hidden, false);
  assert.match(el('axis-fit-note').textContent, /^Check this trial: /);
  assert.equal(el('lateral-note').hidden, false);
  assert.match(el('lateral-note').textContent, /18% of the swing/);
  assert.equal(el('metric-list').hidden, false, 'the metric list is still shown');
  // No stale breakdown or zone from the last scored trial.
  assert.equal(el('pt-score-breakdown').innerHTML, '');
  assert.equal(el('pt-score-zone').hidden, true);
  dbStores.get('trials').rows.delete(broken.id);

  // And a scored trial opened after it gets its header back.
  await openTrial(0);
  assert.equal(el('pt-score-value').textContent, first.result.ptScoreDetrended.score.toFixed(4));
  assert.equal(el('pt-score-zone').hidden, false);
});

test('a new capture after a reopened trial is labelled live again', { timeout: 30000 }, async () => {
  nextTrial = { samples: swing({ peak: 3.0, decay: 0.85, bias: 0.01 }), refuse: null };
  await el('start').fire('click');
  assert.equal(el('convention-note').hidden, true, 'the reopened trial\'s line stayed up under a new trial');
  await el('stop').fire('click');
  await until(() => storedTrials().length === 3, 'the third trial to be stored');
  assert.equal(el('pt-score-label').textContent, 'Score for this trial');
  assert.equal(el('export-actions').hidden, false, 'a capture offers its own raw-log export');
  assert.equal(el('convention-note').textContent, 'Shown and saved: analysis (drift-corrected).');
});

// A cached wasm from before crate 0.5.1 returns analysis numbers and no
// analysis trajectory. The numbers are still the analysis pass's; the
// waveform keeps the live marks and both screens say so.
test('analysis numbers without an analysis trajectory keep the live marks, named', { timeout: 30000 }, async () => {
  const { result, record } = await capture({
    samples: swing({ peak: 3.0, decay: 0.85, bias: 0.01 }), refuse: null, noAnalysisTrajectory: true });
  assert.equal(record.drift_correction, 'analysis');
  assert.deepEqual(record.trajectory, result.trajectory);
  assert.equal(record.trajectory_convention, 'live');
  assert.equal(el('pt-score-value').textContent, result.ptScoreDetrended.score.toFixed(4));
  assert.equal(
    el('convention-note').textContent,
    'Shown and saved: analysis (drift-corrected). Waveform marks, neutral line and angle scale: live.',
  );
  dbStores.get('trials').rows.delete(record.id);
});

test('trends draw live and analysis as separate, named series', async () => {
  // A trial as the live app stored it before the fix: live numbers, no footing.
  const old = { ...storedTrials()[0], id: 'old-1', timestamp: 1, drift_correction: 'live',
    analysis_refusal: 'not_available', scoring_footing: null, score_formula_id: null };
  dbStores.get('trials').rows.set(old.id, old);

  nav('trends');
  await until(() => el('chart-a0').drawnText.some((s) => /analysis/.test(s)), 'the trend charts');
  const footing = first.result.provenance.scoringFooting;
  for (const id of ['chart-a0', 'chart-pt7']) {
    // Joined, because a caption wraps to the canvas width.
    const drawn = el(id).drawnText.join(' ');
    assert.ok(drawn.includes(`● analysis (drift-corrected) · footing ${footing}`), `${id}: ${drawn}`);
    assert.ok(drawn.includes(`■ live (no drift correction) · footing ${footing}`), `${id}: ${drawn}`);
    assert.ok(drawn.includes('■ live (no drift correction) · footing not recorded'), `${id}: ${drawn}`);
    assert.ok(drawn.includes('Lines join only points with the same convention and footing; "footing not recorded" points are not joined.'), `${id}: ${drawn}`);
    assert.ok(!/app-20hz/.test(drawn), 'a null footing was named as the old app footing');
  }
});

test('a live point between two analysis points is a square and does not cut their line', async () => {
  const { drawChart } = await import('../src/trend-charts.js');
  const calls = [];
  const ctx = new Proxy({ measureText: (s) => ({ width: String(s).length * 5 }) }, {
    get: (t, k) => (k in t ? t[k] : () => { calls.push(k); }),
    set: (t, k, v) => { t[k] = v; return true; },
  });
  drawChart(ctx, { width: 320, height: 200, kind: 'a0', captions: [], series: [{ leg: 'left', points: [
    { x: 1, y: 60, seg: 'f', conv: 'analysis' },
    { x: 2, y: 70, seg: 'f', conv: 'live' },
    { x: 3, y: 61, seg: 'f', conv: 'analysis' },
  ] }] });
  const count = (name) => calls.filter((k) => k === name).length;
  // Two segments for the axes, one joining the two analysis points, none to
  // or from the live point.
  assert.equal(count('lineTo'), 2 + 1);
  assert.equal(count('rect'), 1, 'the live point is drawn as a square');
  assert.equal(count('arc'), 2, 'the analysis points are drawn as discs');
});

test('points with no recorded footing are drawn but never joined', async () => {
  const { drawChart } = await import('../src/trend-charts.js');
  const calls = [];
  const ctx = new Proxy({ measureText: (s) => ({ width: String(s).length * 5 }) }, {
    get: (t, k) => (k in t ? t[k] : () => { calls.push(k); }),
    set: (t, k, v) => { t[k] = v; return true; },
  });
  drawChart(ctx, { width: 320, height: 200, kind: 'a0', captions: [], series: [{ leg: 'left', points: [
    { x: 1, y: 60, seg: null, conv: 'live' },
    { x: 2, y: 61, seg: null, conv: 'live' },
  ] }] });
  const count = (name) => calls.filter((k) => k === name).length;
  assert.equal(count('lineTo'), 2, 'only the two axis segments: the footing may differ between these points');
  assert.equal(count('rect'), 2);
});

// The captions used to come out of a fixed 200 px canvas, so three series
// left the PT7 plot about 50 px and more could take it to nothing.
test('the trend canvases grow by their captions, so the plot keeps its height', async () => {
  const { chartLayout, CHART_BASE_HEIGHT } = await import('../src/trend-charts.js');
  nav('home');
  nav('trends');
  await until(() => el('chart-a0').drawnText.some((s) => /analysis/.test(s)), 'the trend charts');
  const ctx = el('chart-a0').getContext('2d');
  for (const id of ['chart-a0', 'chart-pt7']) {
    const canvas = el(id);
    assert.ok(canvas.clientHeight > CHART_BASE_HEIGHT, `${id} did not grow: ${canvas.clientHeight}`);
  }
  assert.ok(el('chart-pt7').clientHeight > el('chart-a0').clientHeight, 'PT7 carries two more captions');
  assert.equal(el('chart-mas').clientHeight, CHART_BASE_HEIGHT, 'no captions, no growth');
  // Rendering again must not grow it again.
  const before = el('chart-pt7').clientHeight;
  nav('home');
  nav('trends');
  await until(() => el('chart-a0').drawnText.some((s) => /analysis/.test(s)), 'the trend charts again');
  assert.equal(el('chart-pt7').clientHeight, before);

  // The layout itself: the plot is the same height whatever the captions.
  const none = chartLayout(ctx, { width: 320, captions: [] });
  const many = chartLayout(ctx, { width: 320, captions: Array.from({ length: 12 }, (_, i) => `caption ${i} `.repeat(8)) });
  assert.equal(none.height, CHART_BASE_HEIGHT);
  assert.equal(many.plotH, none.plotH);
  assert.equal(many.height, CHART_BASE_HEIGHT + many.capH);
});

test('a chart handed too little height still has a positive plot', async () => {
  const { drawChart } = await import('../src/trend-charts.js');
  const ys = [];
  const ctx = new Proxy({ measureText: (s) => ({ width: String(s).length * 5 }),
    arc: (x, y) => { ys.push(y); }, moveTo() {}, lineTo() {} }, {
    get: (t, k) => (k in t ? t[k] : () => {}),
    set: (t, k, v) => { t[k] = v; return true; },
  });
  drawChart(ctx, { width: 320, height: 60, kind: 'a0',
    captions: Array.from({ length: 10 }, (_, i) => `caption ${i}`),
    series: [{ leg: 'left', points: [{ x: 1, y: 10 }, { x: 2, y: 20 }] }] });
  assert.equal(ys.length, 2);
  assert.ok(ys.every((y) => Number.isFinite(y) && y >= 0), `points off the canvas: ${ys}`);
  assert.ok(ys[0] > ys[1], 'the larger value is still drawn higher');
});
