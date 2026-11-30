// A stand-in page for running app.js's browser half under `node --test`:
// every element index.html gives an id (hidden exactly where the markup says),
// a canvas context that records the text drawn into it, and an in-memory
// IndexedDB with only what db.js asks of one. Nothing in app.js is mocked.
//
// Not a test file (the name matches none of node's discovery patterns). Each
// test file that uses it runs in its own process, so the globals set here do
// not leak. Call installPage() BEFORE importing ../src/app.js.
import { readFileSync } from 'node:fs';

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

export function makeEl(tag = 'div', id = null) {
  const listeners = {};
  let text = '';
  const node = {
    tagName: tag.toUpperCase(), id, hidden: false, innerHTML: '', className: '', value: '',
    disabled: false, open: false, style: {}, dataset: {}, children: [], drawnText: [],
    clientWidth: 320, width: 0, height: 0,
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
    getBoundingClientRect: () => ({ width: 320, height: node.clientHeight, left: 0, top: 0 }),
    getContext: () => context2d(node),
  };
  Object.defineProperty(node, 'textContent', {
    get: () => text,
    set: (v) => { text = String(v); node.children.length = 0; },
  });
  // Layout height follows an inline style height, as a real box does; 200 is
  // the stylesheet's `.chart` height.
  Object.defineProperty(node, 'clientHeight', {
    get: () => (Number.parseFloat(node.style.height) || 200),
  });
  return node;
}

function define(name, value) {
  Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
}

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

// `seed` is {storeName: [records]} written once the schema exists, i.e. what a
// device already holds at page load.
export function installPage({ seed = {} } = {}) {
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  const byId = new Map();
  for (const m of html.matchAll(/<([a-z0-9]+)\b([^>]*?)\bid="([^"]+)"([^>]*)>/g)) {
    const node = makeEl(m[1], m[3]);
    node.hidden = /\shidden\b/.test(`${m[2]} ${m[4]}`);
    byId.set(m[3], node);
  }
  const el = (id) => byId.get(id) ?? null;
  const docListeners = {};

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

  const dbStores = new Map();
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
        for (const [name, records] of Object.entries(seed)) {
          const store = dbStores.get(name);
          for (const r of records) store.rows.set(r[name === 'settings' ? 'key' : 'id'], structuredClone(r));
        }
        req.onsuccess?.({ target: { result: fakeDb } });
      });
      return req;
    },
  });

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
  // Opens the Trials list and taps row `index`. Resolves when the tap's own
  // handler has (a reopened trial renders before it does). Returns each row's
  // [title, sub-line, ...] text.
  async function openTrial(index) {
    nav('trials');
    await until(() => el('trial-list').children.length > index, 'the Trials list');
    const rows = el('trial-list').children.map((wrap) => wrap.children[0]);
    const text = rows.map((row) => row.children[0].children.map((c) => c.textContent));
    await rows[index].fire('click');
    return text;
  }
  const storedTrials = () => [...dbStores.get('trials').rows.values()].sort((a, b) => a.timestamp - b.timestamp);

  return { el, nav, until, openTrial, dbStores, storedTrials, define };
}

// A participant with one open session, selected, as a returning device has.
export function seedParticipant() {
  return {
    patients: [{ id: 'p-1', clinic_patient_id: 'P-TEST', created_at: 1 }],
    sessions: [{ id: 's-1', patient_id: 'p-1', timestamp: 1000, exported_at: null }],
    settings: [{ key: 'active-patient', value: 'p-1' }, { key: 'trial-side', value: 'left' }],
  };
}

// A stored trial with every parameter the scorer needs, in the analysis
// convention, with an axis-fit flag so the "Check this trial" line shows.
export function storedTrial(overrides = {}) {
  return {
    id: 't-1', session_id: 's-1', side: 'left', timestamp: 2000, algorithm_version: 'test',
    score_formula_id: 'f', scoring_footing: 'ref-100hz-ema0.5-flexrec',
    drift_correction: 'analysis', analysis_refusal: null, scoring_quality: null,
    unmeasured: [], excluded_at: null, excluded_reason: null, quick_test: false,
    scorable: true, research: false,
    lateral_motion: { lateral_fraction: 0.18, lateral_peak_deg_s: 40 },
    axis_fit: { n_fit: 120, closed: true, late_n: 150, late_energy_ratio: 0.5, max_span_s: 0.2,
      flags: ['motion_after_swing_settled'] },
    params: {
      r2n: 1.4, n: 4, phi_max_ratio: 0.6, omega_max_n: 9, omega_min_n: -8, f: 1.0, area_ratio: 0.2,
      omega_peak_deg_s: 170, a0_deg: 55, a1_deg: 80, first_trough_depth: 60, neutral_deg: 110,
      neutral_deg_raw: 110, pre_release_deg: 180, quality_warn: false, phi_negated: false,
      spasticity_type: 'Flexion', p_plus: 20, p_minus: 20, p_total: 40,
    },
    trajectory: { t: [0, 0.1, 0.2], angle_deg: [180, 150, 120], release_idx: 0, peak_idx: [], trough_idx: [], neutral_deg: 110 },
    raw_jsonl: '{}\n',
    ...overrides,
  };
}
