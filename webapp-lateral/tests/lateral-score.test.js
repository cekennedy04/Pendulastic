// Pendulastic Lateral: which trials make up a leg's eight-term score, how it
// is worded, and the score itself through the real wasm.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import {
  LATERAL_KEY, LATERAL_KEYS, LATERAL_LABELS, legLateralTrials, lateralPctOf, lateralView,
  lateralSwingNote, stateText, LATERAL_NOTE, NO_LATERAL_SCORE_TEXT,
} from '../src/lateral-score.js';
import { PUBLISHED_KEYS } from '../src/published-score.js';

const P = { R2n: 0.9, N: 4, phi_max_rad: 0.6, omega_max_rad_s: 5, omega_min_rad_s: -4, f: 0.9, area_pct: 20 };
const trial = (over = {}) => ({ side: 'left', excluded_at: null, scorable: true, research: false,
  timestamp: 1, published: { ...P }, lateral_swing: { locked_pct: 9.5 }, ...over });

test('the keys are the seven published, then lateral swing', () => {
  assert.deepEqual(LATERAL_KEYS, [...PUBLISHED_KEYS, 'lateral_locked_pct']);
  assert.equal(LATERAL_KEY, 'lateral_locked_pct');
  assert.equal(LATERAL_LABELS[LATERAL_KEY], 'Lateral swing (% of flexion swing)');
});

test('a lateral value is read only when it is a finite number', () => {
  assert.equal(lateralPctOf(trial()), 9.5);
  assert.equal(lateralPctOf(trial({ lateral_swing: null })), null);
  assert.equal(lateralPctOf(trial({ lateral_swing: undefined })), null);
  assert.equal(lateralPctOf(trial({ lateral_swing: { locked_pct: null } })), null);
  assert.equal(lateralPctOf(trial({ lateral_swing: { locked_pct: Infinity } })), null);
  assert.equal(lateralPctOf(trial({ lateral_swing: { locked_pct: 0 } })), 0, '0 is measured, not missing');
});

test('a leg takes its own side, in time order, and passes a missing lateral as null', () => {
  const list = legLateralTrials([
    trial({ timestamp: 3, lateral_swing: null }),
    trial({ timestamp: 1 }),
    trial({ side: 'right' }),
    trial({ excluded_at: 5 }),
    trial({ research: true }),
    trial({ scorable: false }),
    trial({ published: undefined }),
    trial({ timestamp: 2, refuse: true }),
  ], 'left', (t) => Boolean(t.refuse));
  assert.equal(list.length, 2);
  assert.equal(list[0].lateral_locked_pct, 9.5);
  assert.equal(list[1].lateral_locked_pct, null);
  assert.equal(list[0].R2n, 0.9);
});

test('states are worded with no invented band', () => {
  assert.equal(stateText('provisional', 2), 'provisional: 2 of 3 trials');
  assert.equal(stateText('no_band', 3), 'no control range yet for this score');
  assert.equal(stateText('invalid_input', 3), 'not available');
  assert.doesNotMatch(stateText('no_band', 4), /within|outside|normal|abnormal/);
});

test('the view has eight rows and says how many trials were left out', () => {
  const mean = { ...P, lateral_locked_pct: 12.25 };
  const healthy = { ...P, lateral_locked_pct: 8.1 };
  const terms = Object.fromEntries(LATERAL_KEYS.map((k) => [k, 0.01]));
  const v = lateralView({ n_trials: 3, n_trials_without_lateral: 1, score: 0.08, state: 'no_band',
    mean, terms, healthy });
  assert.equal(v.value, '0.080');
  assert.equal(v.trials, '3 trials');
  assert.equal(v.rows.length, 8);
  assert.deepEqual(v.rows.at(-1),
    { key: 'lateral_locked_pct', label: 'Lateral swing (% of flexion swing)', leg: '12.3', control: '8.1', term: '0.010' });
  assert.equal(v.without, '1 trial left out: lateral swing not measured');
  assert.equal(v.note, LATERAL_NOTE);
  assert.match(LATERAL_NOTE, /eighth term/);
  assert.match(LATERAL_NOTE, /8\.1 %/);
  assert.match(LATERAL_NOTE, /not been checked on the phone/);
  const none = lateralView({ n_trials: 1, n_trials_without_lateral: 0, score: 0.1, state: 'provisional',
    mean, terms, healthy });
  assert.equal(none.without, '');
});

test('nothing to show is null, never a row of zeros', () => {
  assert.equal(lateralView(null), null);
  assert.equal(lateralView({ n_trials: 0, score: null, state: 'provisional', mean: null }), null);
  assert.equal(lateralView({ n_trials: 2, score: null, state: 'invalid_input' }), null);
  assert.match(NO_LATERAL_SCORE_TEXT, /all eight parameters/);
});

test('the per-trial note tells measured, too small and not measured apart', () => {
  assert.equal(lateralSwingNote(undefined), null);
  assert.match(lateralSwingNote(null), /not measured \(no swing window/);
  assert.match(lateralSwingNote({ locked_pct: null }), /under 3° RMS/);
  assert.equal(lateralSwingNote({ locked_pct: 7.44 }),
    'Lateral swing: 7.4 % of the flexion swing (controls 8.1 %).');
});

// ---- through the real wasm -------------------------------------------------

const wasmDir = new URL('../src/wasm/', import.meta.url);
if (!existsSync(new URL('mobile_imu_core_bg.wasm', wasmDir))) {
  throw new Error('webapp-lateral/src/wasm/ is missing -- run `npm run build:wasm` first (see worker.test.js).');
}
const wasm = await import('../src/wasm/mobile_imu_core.js');
wasm.initSync({ module: readFileSync(new URL('mobile_imu_core_bg.wasm', wasmDir)) });

test('the wasm scores the leg the way lateral-score.js lists it', () => {
  const list = legLateralTrials([trial({ timestamp: 1 }), trial({ timestamp: 2, lateral_swing: { locked_pct: 8.1 } }),
    trial({ timestamp: 3, lateral_swing: null })], 'left');
  const r = JSON.parse(wasm.lateral_score_from_trials(JSON.stringify(list)));
  assert.equal(r.formula, 'popovic2018-eq1+lateral-locked-pct-v1');
  assert.equal(r.n_trials, 2);
  assert.equal(r.n_trials_without_lateral, 1);
  assert.equal(r.state, 'provisional');
  assert.equal(r.mean.lateral_locked_pct, (9.5 + 8.1) / 2);
  assert.ok(Math.abs(r.terms.lateral_locked_pct - Math.abs(8.8 - 8.1) / (8 * 8.1)) < 1e-12);
  const sum = LATERAL_KEYS.reduce((a, k) => a + r.terms[k], 0);
  assert.ok(Math.abs(sum - r.score) < 1e-12);
  const v = lateralView(r);
  assert.equal(v.rows.length, 8);
});

test('the wasm reference is the published one plus 8.1 %', () => {
  const ref = JSON.parse(wasm.lateral_healthy_reference());
  const pub = JSON.parse(wasm.published_healthy_reference());
  for (const k of PUBLISHED_KEYS) assert.equal(ref.reference[k], pub.reference[k], k);
  assert.equal(ref.reference.lateral_locked_pct, 8.1);
  assert.equal(wasm.lateral_formula_id(), ref.formula);
});

test('at the control lateral value the score is seven eighths of the published one', () => {
  const t = { ...P, lateral_locked_pct: 8.1 };
  const r8 = JSON.parse(wasm.lateral_score_from_trials(JSON.stringify([t])));
  const r7 = JSON.parse(wasm.published_score_from_trials(JSON.stringify([P])));
  assert.ok(Math.abs(r8.score - r7.score * 7 / 8) < 1e-12);
});
