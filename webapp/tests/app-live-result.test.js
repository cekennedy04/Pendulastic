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

const wasmDir = new URL('../src/wasm/', import.meta.url);
if (!existsSync(new URL('mobile_imu_core_bg.wasm', wasmDir))) {
  throw new Error('webapp/src/wasm/ is missing. Run `npm run build:wasm` from webapp/ first.');
}
const wasmSource = readFileSync(new URL('mobile_imu_core_bg.wasm', wasmDir));
const { createWorkerHandler } = await import('../src/worker.js');

// ---- a stand-in page ---------------------------------------------------------

function context2d(node) {
  const own = {
    measureText: (s) => ({ width: String(s).length * 5 }),
    fillText: (s) => { node.drawnText.push(String(s)); },
    clearRect: () => { node.drawnText.length = 0; },
  };
  return new Proxy(own, {
    get: (t, k) => (k in t ? t[k] : () => {}),
    set: (t, k, v) => { t[k] = v; return true; },
  });
}

function makeEl(tag = 'div', id = null) {
  const listeners = {};
  let text = '';
  const node = {
    tagName: tag.toUpperCase(), id, hidden: false, innerHTML: '', className: '', value: '',
    disabled: false, open: false, style: {}, dataset: {}, children: [], drawnText: [],
    clientWidth: 320, clientHeight: 200, width: 0, height: 0,
    classList: { toggle() {}, add() {}, remove() {}, contains: () => false },
    addEventListener(type, fn) { (listeners[type] ??= []).push(fn); },
    removeEventListener() {},
    // Resolves when every listener's own promise has (an async click handler
    // is awaited to its end).
    fire(type, event = {}) {
      return Promise.all((listeners[type] || []).map((fn) => fn({ target: node, ...event })));
    },
    append(...kids) { node.children.push(...kids); },
    remove() {},
    setAttribute() {},
    getAttribute: () => null,
    querySelectorAll: () => [],
    querySelector: () => null,
    closest: () => null,
    focus() {},
    getBoundingClientRect: () => ({ width: 320, height: 200, left: 0, top: 0 }),
    getContext: () => context2d(node),
  };
  Object.defineProperty(node, 'textContent', {
    get: () => text,
    set: (v) => { text = String(v); node.children.length = 0; },
  });
  return node;
}

// Every element index.html gives an id, hidden exactly where the markup says.
const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
const byId = new Map();
for (const m of html.matchAll(/<([a-z0-9]+)\b([^>]*?)\bid="([^"]+)"([^>]*)>/g)) {
  const node = makeEl(m[1], m[3]);
  node.hidden = /\shidden\b/.test(`${m[2]} ${m[4]}`);
  byId.set(m[3], node);
}
const el = (id) => byId.get(id) ?? null;
const docListeners = {};

function define(name, value) {
  Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
}
define('document', {
  getElementById: el,
  createElement: (tag) => makeEl(tag),
  querySelectorAll: () => [],
  addEventListener(type, fn) { (docListeners[type] ??= []).push(fn); },
  documentElement: makeEl('html'),
});
define('window', {
  matchMedia: () => ({ matches: false, addEventListener() {} }),
  navigator: { userAgent: 'node-test', standalone: false },
  addEventListener() {},
  removeEventListener() {},
  scrollTo() {},
  devicePixelRatio: 1,
});
define('navigator', { userAgent: 'node-test' });
define('location', { search: '' });
define('localStorage', { getItem: () => null, setItem() {}, removeItem() {} });
define('getComputedStyle', () => ({ getPropertyValue: () => '' }));
define('DeviceMotionEvent', class {});
// capture.js's flush interval must never keep a failed run alive.
const realSetInterval = globalThis.setInterval;
globalThis.setInterval = (...args) => { const t = realSetInterval(...args); t.unref?.(); return t; };

// ---- an in-memory IndexedDB (only what db.js asks of one) -------------------

const dbStores = new Map();
function makeStore(keyPath) {
  const rows = new Map();
  const indexes = new Map();
  const request = (compute, tx) => {
    const req = {};
    queueMicrotask(() => {
      req.result = compute();
      req.onsuccess?.({ target: req });
      tx?.oncomplete?.();
    });
    return req;
  };
  const all = () => [...rows.values()].map((r) => structuredClone(r));
  return {
    rows,
    bind: (tx) => ({
      createIndex(name, kp) { indexes.set(name, kp); },
      // structuredClone, as a real put does: a record that cannot be cloned
      // must fail here too.
      put(record) { rows.set(record[keyPath], structuredClone(record)); return request(() => undefined, tx); },
      get: (key) => request(() => (rows.has(key) ? structuredClone(rows.get(key)) : undefined), tx),
      getAll: () => request(all, tx),
      index: (name) => ({
        getAll: (key) => request(() => all().filter((r) => key === undefined || r[indexes.get(name)] === key), tx),
      }),
    }),
  };
}
const fakeDb = {
  objectStoreNames: { contains: (n) => dbStores.has(n) },
  createObjectStore(name, { keyPath }) {
    dbStores.set(name, makeStore(keyPath));
    return dbStores.get(name).bind(null);
  },
  transaction(name) {
    const tx = {};
    tx.objectStore = (n) => dbStores.get(n ?? name).bind(tx);
    return tx;
  },
};
define('indexedDB', {
  open() {
    const req = {};
    queueMicrotask(() => {
      req.onupgradeneeded?.({
        oldVersion: 0,
        target: { result: fakeDb, transaction: { objectStore: (n) => dbStores.get(n).bind(null) } },
      });
      req.onsuccess?.({ target: { result: fakeDb } });
    });
    return req;
  },
});
const storedTrials = () => [...dbStores.get('trials').rows.values()].sort((a, b) => a.timestamp - b.timestamp);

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
          out = { ...msg, paramsDetrended: null, ptScoreDetrended: null,
            scoringQualityDetrended: null, detrendedRefusal: this.trial.refuse };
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

async function until(cond, what) {
  for (let i = 0; i < 400; i++) {
    if (cond()) return;
    await new Promise((r) => setTimeout(r, 5));
  }
  throw new Error(`timed out waiting for ${what}`);
}
function nav(view) {
  for (const fn of docListeners.click || []) fn({ target: { closest: () => ({ dataset: { nav: view } }) } });
}
async function capture(trial) {
  const before = storedTrials().length;
  nextTrial = trial;
  await el('start').fire('click');
  await el('stop').fire('click');
  await until(() => storedTrials().length === before + 1, 'the trial to be stored');
  return { result: results.at(-1), record: storedTrials().at(-1) };
}
async function openTrial(index) {
  nav('trials');
  await until(() => el('trial-list').children.length > index, 'the Trials list');
  const rows = el('trial-list').children.map((wrap) => wrap.children[0]);
  const text = rows.map((row) => row.children[0].children.map((c) => c.textContent));
  await rows[index].fire('click');
  return text;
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
  assert.deepEqual(record.trajectory, result.trajectory);
  assert.ok(record.raw_jsonl.length > 1000, 'the raw log is stored with the trial');
  assert.equal(record.side, 'left');
  assert.equal(record.quick_test, false);
});

test('the capture screen shows the live score and says so', () => {
  const { result } = first;
  assert.equal(el('pt-score').hidden, false);
  assert.equal(el('pt-score-value').textContent, result.ptScore.score.toFixed(4));
  assert.equal(el('pt-score-label').textContent, 'Real-time estimate');
  assert.equal(el('convention-note').hidden, false);
  assert.equal(
    el('convention-note').textContent,
    'Shown here: live (no drift correction). Saved record: analysis (drift-corrected), so its numbers can differ.',
  );
});

test('a refused analysis pass stores the live numbers and both screens say so', { timeout: 30000 }, async () => {
  second = await capture({ samples: swing({ peak: 2.0, decay: 0.7, bias: 0.02 }), refuse: 'insufficient_samples' });
  const { result, record } = second;
  assert.equal(record.drift_correction, 'live');
  assert.equal(record.analysis_refusal, 'insufficient_samples');
  assert.deepEqual(record.params, picked(result.params));
  assert.deepEqual(record.scoring_quality, result.scoringQuality);
  assert.equal(record.scoring_footing, result.provenance.scoringFooting);
  assert.equal(
    el('convention-note').textContent,
    'Shown here: live (no drift correction). Saved record: the same live numbers; the analysis pass was refused (too few samples).',
  );
  assert.notEqual(second.result.ptScore.score.toFixed(4), first.result.ptScore.score.toFixed(4),
    'the two trials must score differently for the header checks below to mean anything');
});

test('the Trials list names each row\'s convention', async () => {
  const rows = await openTrial(0);
  assert.match(rows[0][1], / · analysis \(drift-corrected\)$/);
  assert.match(rows[1][1], / · live \(no drift correction\), analysis refused$/);
});

test('a reopened trial shows its own score header, not the last capture\'s', async () => {
  await openTrial(0);
  await until(() => el('pt-score-label').textContent === 'Stored record', 'the stored trial to render');
  // The last capture on screen was the second trial. The header must now be
  // the FIRST trial's stored (analysis) score.
  assert.equal(el('pt-score').hidden, false);
  assert.equal(el('pt-score-value').textContent, first.result.ptScoreDetrended.score.toFixed(4));
  assert.notEqual(el('pt-score-value').textContent, second.result.ptScore.score.toFixed(4));
  assert.equal(el('convention-note').hidden, false);
  assert.equal(
    el('convention-note').textContent,
    'Stored record: analysis (drift-corrected). Waveform marks and neutral line: live.',
  );

  await openTrial(1);
  await until(() => el('pt-score-value').textContent === second.result.ptScore.score.toFixed(4),
    'the second stored trial to render');
  assert.equal(
    el('convention-note').textContent,
    'Stored record: live (no drift correction); the analysis pass was refused (too few samples).',
  );
});

test('a new capture after a reopened trial is labelled live again', { timeout: 30000 }, async () => {
  nextTrial = { samples: swing({ peak: 3.0, decay: 0.85, bias: 0.01 }), refuse: null };
  await el('start').fire('click');
  assert.equal(el('convention-note').hidden, true, 'the reopened trial\'s line stayed up under a new trial');
  await el('stop').fire('click');
  await until(() => storedTrials().length === 3, 'the third trial to be stored');
  assert.equal(el('pt-score-label').textContent, 'Real-time estimate');
  assert.match(el('convention-note').textContent, /^Shown here: live \(no drift correction\)\./);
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
    assert.ok(drawn.includes('Lines join only points with the same convention and footing.'), `${id}: ${drawn}`);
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
