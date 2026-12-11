import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';

const fixture = JSON.parse(readFileSync(new URL('./fixtures/swing.json', import.meta.url)));

// webapp-lateral/src/wasm/ is GENERATED and deliberately not committed (webapp-lateral/README.md
// explains why: the artifact embeds the building machine's registry path, its
// path separators, and a rustc version string, so it is not reproducible
// across machines). Checked explicitly, and before `../src/worker.js` is
// imported, because a static import of a missing module fails with an
// ERR_MODULE_NOT_FOUND stack that names a path and nothing else -- it does not
// tell a new contributor that there is a build step, or what it is called.
const wasmDir = new URL('../src/wasm/', import.meta.url);
const missing = ['mobile_imu_core.js', 'mobile_imu_core_bg.wasm']
  .filter((f) => !existsSync(new URL(f, wasmDir)));
if (missing.length > 0) {
  throw new Error(
    `webapp-lateral/src/wasm/ is missing: ${missing.join(', ')}.\n\n` +
      'These files are generated from mobile-imu-core and are not committed.\n' +
      'Build them before running the tests:\n\n' +
      '    npm run build:wasm\n\n' +
      '(run from webapp-lateral/; needs cargo, the wasm32-unknown-unknown target, and a\n' +
      'wasm-bindgen CLI matching mobile-imu-core/Cargo.lock -- the script checks\n' +
      'and tells you the exact install command.)',
  );
}

// Dynamic, so the check above runs first: static imports are hoisted and
// would otherwise throw before a single line of this file executed.
const { createSession, createWorkerHandler } = await import('../src/worker.js');

// `init()` in the generated `--target web` bindings fetches a URL by
// default, which does not exist under `node --test`. Passing the wasm bytes
// directly exercises the exact artifact that ships, without a second
// `--target nodejs` build (task-4 dispatch Correction 1).
const wasmSource = readFileSync(new URL('mobile_imu_core_bg.wasm', wasmDir));

test('a recorded swing scores through the same path as a live capture', async () => {
  const s = await createSession({ beta: 0.041, emaAlpha: 0.3, wasmSource });
  for (const batch of fixture.batches) s.pushBatch(Float64Array.from(batch));
  const result = s.finish();
  assert.ok(result, 'fixture must be scorable');

  // Tolerances mirror tests/test_web_export_contract.py's checks on the
  // identical simulated trial (A0_DEG=45, F_HZ=1.0, neutral=180-A0=135).
  // Deliberately tight enough to catch a wrong-unit regression: gyro fed in
  // deg/s instead of rad/s is off by a factor of ~57 and would blow every
  // one of these gates by more than an order of magnitude (or drive the
  // release detector into firing on the hold-phase static offsets, or
  // never at all) -- not read as a few-percent miss. Bounds were sized
  // against this exact fixture's own observed output (f=0.99999996,
  // a0_deg=44.35, neutral_deg=135.57), with headroom for legitimate
  // simulation/estimation noise, not widened to make the numbers fit.
  assert.ok(Math.abs(result.f - 1.0) <= 0.15,
    `f=${result.f} not within 0.15 Hz of the simulated 1.0 Hz`);

  // A0 is checked in two parts rather than as one bound against the simulated
  // 45, because a single bound conflates two independent error sources and
  // cannot say which one moved. Fusion and EMA cost peak before scoring runs,
  // so the angle series this fixture produces only CONTAINS a held amplitude
  // of ~43.84 deg. Splitting mirrors what pipeline_test.rs does for the Rust
  // E2E fixture, for the same reason.
  //
  // Part 1: what the SCORER does with the series it was given. Measured at
  // 1.11 deg below the held amplitude.
  const heldAmplitude = result.pre_release_deg - result.neutral_deg;
  assert.ok(Math.abs(result.a0_deg - heldAmplitude) <= 1.5,
    `a0_deg=${result.a0_deg} not within 1.5 deg of the ${heldAmplitude} deg the series actually holds`);

  // Part 2: what the FUSION chain costs before scoring sees it. Part 1 cannot
  // see this, because part 1 measures against the degraded series itself.
  // Measured at 1.16 deg.
  assert.ok(Math.abs(heldAmplitude - 45.0) <= 2.0,
    `held amplitude ${heldAmplitude} not within 2 deg of the simulated 45 deg after fusion + EMA`);

  assert.ok(Math.abs(result.neutral_deg - 135.0) <= 3.0,
    `neutral_deg=${result.neutral_deg} not within 3 deg of the expected 180-45=135`);
});

test('an all-calm log reports no release rather than throwing', async () => {
  const s = await createSession({ beta: 0.041, emaAlpha: 0.3, wasmSource });
  const calm = [];
  for (let i = 0; i < 600; i++) calm.push(i * 16.667, 0, 0, 9.81, 0.01, 0, 0);
  s.pushBatch(Float64Array.from(calm));
  assert.equal(s.finish(), undefined);
});

// A batch of `n` calm samples in the 7-float wire layout, as an ArrayBuffer --
// the exact shape capture.js transfers.
function calmBatchBuffer(n) {
  const flat = [];
  for (let i = 0; i < n; i++) flat.push(i * 16.667, 0, 0, 9.81, 0.01, 0, 0);
  return Float64Array.from(flat).buffer;
}

test('a batch posted while start is still initialising waits for it instead of erroring', async () => {
  const handle = createWorkerHandler();
  const posted = [];
  const post = (msg) => posted.push(msg);

  // This is the real cold-load sequence, and it must be reproduced without an
  // `await` between the two calls. capture.js posts `{type:'start'}` and then
  // starts its 50 ms flush interval immediately -- it does not, and cannot,
  // wait for the worker to fetch and instantiate the ~134 KB wasm module.
  // An earlier version of this test awaited each handle() call separately,
  // which serialised the handler inside the TEST and made the race invisible:
  // it passed against a handler that failed on every real first trial.
  const startP = handle(
    { type: 'start', cfg: { beta: 0.041, emaAlpha: 0.3, wasmSource } },
    post,
  );
  const batchP = handle({ type: 'batch', buf: calmBatchBuffer(120) }, post);
  await Promise.all([startP, batchP]);

  assert.deepEqual(
    posted.filter((m) => m.type === 'error'),
    [],
    'an in-flight start must not make the first batch look like a protocol violation',
  );
  assert.equal(posted.length, 2, 'one state for start, one for the batch');
  assert.equal(posted[0].type, 'state', 'start must still answer first');
  assert.equal(posted[1].type, 'state');
  // Not merely "no error": the samples have to have reached the session.
  // 120 calm samples at ~16.667 ms is ~2 s of hold, so the calm timer must
  // have advanced off zero -- a silently dropped batch would leave it at 0.
  assert.ok(
    posted[1].calm_s > 0,
    `batch was not actually ingested: calm_s stayed ${posted[1].calm_s}`,
  );
});

test('a batch arriving when no start was ever sent posts an error rather than staying silent', async () => {
  const handle = createWorkerHandler();
  const posted = [];
  // No `start` at all, ever -- distinct from the in-flight case above. This
  // one is a genuine protocol violation and must keep erroring.
  await handle({ type: 'batch', buf: [0, 0, 0, 0, 0, 0, 0] }, (msg) => posted.push(msg));

  assert.equal(posted.length, 1, 'exactly one message must be posted back');
  assert.equal(posted[0].type, 'error');
  assert.notEqual(posted[0].reason, 'unscorable',
    "'unscorable' is reserved for a legitimate finish() with no result");
  assert.ok(posted[0].reason && posted[0].reason.length > 0, 'reason must be a real message');
});

test('finish arriving when no start was ever sent posts an error rather than staying silent', async () => {
  const handle = createWorkerHandler();
  const posted = [];
  await handle({ type: 'finish' }, (msg) => posted.push(msg));

  assert.equal(posted.length, 1, 'exactly one message must be posted back');
  assert.equal(posted[0].type, 'error');
  assert.notEqual(posted[0].reason, 'unscorable');
});

test('finish posted while start is still initialising waits for it instead of erroring', async () => {
  const handle = createWorkerHandler();
  const posted = [];
  const post = (msg) => posted.push(msg);

  // Stop tapped immediately after Start, before the wasm has instantiated:
  // capture.js's stop() flushes and then posts `finish` with no regard for
  // whether `start` has completed. The trial has no usable swing, so
  // 'unscorable' is the correct answer -- what must NOT happen is a
  // "finish received before start" fault, which app.js would latch.
  const startP = handle(
    { type: 'start', cfg: { beta: 0.041, emaAlpha: 0.3, wasmSource } },
    post,
  );
  const batchP = handle({ type: 'batch', buf: calmBatchBuffer(600) }, post);
  const finishP = handle({ type: 'finish' }, post);
  await Promise.all([startP, batchP, finishP]);

  assert.equal(posted.length, 3);
  assert.equal(posted[0].type, 'state');
  assert.equal(posted[1].type, 'state');
  assert.equal(posted[2].type, 'error');
  assert.equal(posted[2].reason, 'unscorable',
    `an all-calm trial must finish as 'unscorable', not as a protocol fault (got ${posted[2].reason})`);
});

test('finish posts a trajectory alongside the existing {type:"result", params} shape', async () => {
  // Same fixture and drive path as the "recorded swing" test above, but
  // through createWorkerHandler's message protocol (not createSession
  // directly), so this exercises the exact `result` message capture.js/
  // app.js receive: `{type:'result', params, trajectory}`. Task-N dispatch:
  // the existing shape must keep working, with trajectory riding alongside.
  const handle = createWorkerHandler();
  const posted = [];
  const post = (msg) => posted.push(msg);

  await handle({ type: 'start', cfg: { beta: 0.041, emaAlpha: 0.3, wasmSource } }, post);
  for (const batch of fixture.batches) {
    await handle({ type: 'batch', buf: Float64Array.from(batch).buffer }, post);
  }
  await handle({ type: 'finish' }, post);

  const result = posted.find((m) => m.type === 'result');
  assert.ok(result, 'the fixture must still be scorable');
  assert.ok(result.params && typeof result.params === 'object',
    'the pre-existing params shape must still be present');

  const traj = result.trajectory;
  assert.ok(traj, 'a trajectory must ride alongside params');
  assert.ok(Array.isArray(traj.t) && traj.t.length > 0, 't must be the full non-empty tick series');
  assert.ok(Array.isArray(traj.angle_deg), 'angle_deg must be an array');
  assert.equal(traj.t.length, traj.angle_deg.length, 't and angle_deg must be the same length');
  // Tick 0 is NaN by contract (mobile-imu-core/src/resample.rs) -> JSON
  // null -> parses back as null, never as the illegal `NaN` token.
  assert.equal(traj.angle_deg[0], null, 'tick 0 must parse back as null, not NaN');
  assert.ok(traj.t.every((v) => typeof v === 'number'), 'every tick time must be finite');

  assert.equal(typeof traj.release_idx, 'number');
  assert.ok(traj.release_idx >= 0 && traj.release_idx < traj.t.length,
    'release_idx must index into the full tick series');
  assert.ok(Array.isArray(traj.peak_idx));
  assert.ok(Array.isArray(traj.trough_idx));
  for (const i of [...traj.peak_idx, ...traj.trough_idx]) {
    assert.ok(Number.isInteger(i) && i >= 0 && i < traj.t.length,
      `extremum index ${i} must index into the full tick series`);
    assert.ok(typeof traj.angle_deg[i] === 'number',
      `extremum index ${i} must land on a finite angle_deg tick`);
  }
  assert.equal(typeof traj.neutral_deg, 'number');
});

test('finish posts a composite PT score alongside the existing result shape', async () => {
  // Same fixture/drive path as the trajectory test above -- this exercises
  // `finishPtScore` (mobile-imu-core's finish_pt_score(), via worker.js's
  // `session.finishPtScore`), which must ride alongside `params`/`trajectory`
  // without disturbing either (task-7 dispatch: the composite must never be
  // computed inside `finish()`'s own pinned 20-key payload).
  const handle = createWorkerHandler();
  const posted = [];
  const post = (msg) => posted.push(msg);

  await handle({ type: 'start', cfg: { beta: 0.041, emaAlpha: 0.3, wasmSource } }, post);
  for (const batch of fixture.batches) {
    await handle({ type: 'batch', buf: Float64Array.from(batch).buffer }, post);
  }
  await handle({ type: 'finish' }, post);

  const result = posted.find((m) => m.type === 'result');
  assert.ok(result, 'the fixture must still be scorable');
  assert.ok(result.params && typeof result.params === 'object',
    'the pre-existing params shape must still be present');

  const ptScore = result.ptScore;
  assert.ok(ptScore, 'a ptScore must ride alongside params');
  assert.equal(typeof ptScore.score, 'number');
  assert.ok(Number.isFinite(ptScore.score), 'the fixture is a well-formed trial, so the score must be finite');
  assert.ok(['healthy', 'borderline', 'impaired', 'unknown'].includes(ptScore.zone),
    `zone must be one of the four documented values, got ${ptScore.zone}`);
  // Driven by the keys the engine returns, not by a literal count. It was
  // `=== 7`, and that only held while the breakdown happened to carry every
  // published parameter. omega_min_n left the scored set on 2026-10-26 (it is
  // algebraically -omega_max_n for a limb dropped from full extension, so the
  // 7-term sum weighted one measurement twice), and this assertion then failed
  // -- but ONLY against a freshly built wasm. A stale webapp-lateral/src/wasm/ still
  // returned seven fields, so every run that did not rebuild passed, and the
  // first thing to see the failure would have been a deploy.
  // omega_max_n left too on 2026-11-16: on real legs it is ~350/A0 and
  // penalised the wrong direction (pendulastic_pt_score._PARAM_KEYS).
  const SCORED = ['r2n', 'n', 'phi_max_ratio', 'f', 'area_ratio'];
  assert.ok(Array.isArray(ptScore.breakdown), 'breakdown must be an array');
  assert.deepEqual(
    ptScore.breakdown.map((b) => b.key).sort(),
    [...SCORED].sort(),
    'breakdown must list exactly the scored parameters -- mobile-imu-core '
    + 'pt_score.rs N_PARAMS and pendulastic_pt_score._PARAM_KEYS are the '
    + 'source of truth, and tests/test_pt_zone_parity.py pins those to '
    + 'each other');
  for (const entry of ptScore.breakdown) {
    assert.equal(typeof entry.key, 'string');
    assert.equal(typeof entry.value, 'number');
  }
  // Ordered by descending contribution (Rust's PtScoreBreakdown::ordered).
  for (let i = 1; i < ptScore.breakdown.length; i++) {
    assert.ok(ptScore.breakdown[i - 1].value >= ptScore.breakdown[i].value,
      `breakdown must be sorted by descending contribution: ${JSON.stringify(ptScore.breakdown)}`);
  }
  // Sum of the breakdown must equal the reported total (same identity
  // pendulastic_pt_score.compute_pt_score itself relies on).
  const sum = ptScore.breakdown.reduce((acc, { value }) => acc + value, 0);
  assert.ok(Math.abs(sum - ptScore.score) < 1e-9,
    `breakdown must sum to the reported score: sum=${sum}, score=${ptScore.score}`);
});

test('finish reports why the analysis convention is missing, or null when it scored', async () => {
  // A stored record falls back to the live pair when detrend=true yields
  // nothing; detrendedRefusal is what tells a scorer refusal apart from an
  // older cached wasm. On this fixture both conventions score, so it is null.
  const handle = createWorkerHandler();
  const posted = [];
  const post = (msg) => posted.push(msg);
  await handle({ type: 'start', cfg: { beta: 0.041, emaAlpha: 0.3, wasmSource } }, post);
  for (const batch of fixture.batches) {
    await handle({ type: 'batch', buf: Float64Array.from(batch).buffer }, post);
  }
  await handle({ type: 'finish' }, post);
  const result = posted.find((m) => m.type === 'result');
  assert.ok(result, 'the fixture must still be scorable');
  assert.ok('detrendedRefusal' in result, 'the key is always posted');
  if (result.paramsDetrended) {
    assert.equal(result.detrendedRefusal, null);
  } else {
    assert.equal(typeof result.detrendedRefusal, 'string');
  }
  // How each convention's score was reached travels with the result.
  for (const q of [result.scoringQuality, result.scoringQualityDetrended]) {
    assert.ok(q && typeof q === 'object', 'scoring quality must be reported by this wasm');
    assert.ok(['tail', 'baseline', 'none'].includes(q.drift_correction));
    assert.ok(Array.isArray(q.quality_flags));
  }
  assert.equal(result.scoringQuality.drift_correction, 'none', 'the live convention never corrects');
});

test('a malformed start cfg resolves to a real protocol message, not silence', async () => {
  const handle = createWorkerHandler();
  const posted = [];
  // No beta/emaAlpha at all -- WasmSession's constructor receives undefined
  // for both, which wasm-bindgen coerces to NaN for an f64 parameter.
  await handle({ type: 'start', cfg: { wasmSource } }, (msg) => posted.push(msg));

  assert.equal(posted.length, 1, 'exactly one message must be posted back');
  // Pinned to the one thing that actually happens rather than "state OR
  // error": the previous either/or form accepted both outcomes, so it could
  // not fail and told the reader nothing. What the wasm boundary does today
  // is construct the session with NaN gains and report an ordinary opening
  // state; if that ever becomes a throw (or a hang), this must say so.
  assert.equal(posted[0].type, 'state',
    'undefined gains are currently coerced to NaN and accepted; a change here needs a decision, not a silent pass');
  assert.equal(posted[0].code, 0, 'a fresh session opens in Moving');
});

test('the wasm names the formula and footing it scores with, for the stored record', async () => {
  const { scoringProvenance } = await import('../src/worker.js');
  await createSession({ beta: 0.041, emaAlpha: 0.5, wasmSource });
  assert.deepEqual(scoringProvenance(), {
    scoreFormulaId: 'pt5trough-ref-2026-11-16',
    scoringFooting: 'ref-100hz-ema0.5-flexrec',
  });
  // A wasm that predates the exports reads as not reported, never guessed.
  assert.deepEqual(scoringProvenance({}), { scoreFormulaId: null, scoringFooting: null });
});

test('a provenance export that throws reads as not reported, never as a lost result', async () => {
  const { scoringProvenance } = await import('../src/worker.js');
  const boom = () => { throw new Error('stale wasm'); };
  assert.deepEqual(scoringProvenance({ score_formula_id: boom, scoring_footing: boom }),
    { scoreFormulaId: null, scoringFooting: null });
});

// The research raw recorder's sequence: batches, then export, and NO finish.
// A still log cannot score, and must still export (bench audit 2026-11-17).
test('batch then export with no finish returns the raw log of a still recording', async () => {
  const handle = createWorkerHandler();
  const posted = [];
  const post = (msg) => posted.push(msg);
  await handle({ type: 'start', cfg: { beta: 0.041, emaAlpha: 0.5, wasmSource } }, post);
  await handle({ type: 'batch', buf: calmBatchBuffer(200) }, post);
  await handle({ type: 'export' }, post);

  assert.deepEqual(posted.filter((m) => m.type === 'error'), []);
  const out = posted.find((m) => m.type === 'exportResult');
  assert.ok(out, 'export must answer with exportResult');
  assert.ok(out.jsonl.trim().split('\n').length >= 200, 'every sample must be in the log');
});

// Errors name the request that failed, so capture.js can route each one to
// its own consumer instead of to whichever promise happens to be waiting.
test('every error reply names the request it answers', async () => {
  const handle = createWorkerHandler();
  const posted = [];
  const post = (msg) => posted.push(msg);
  await handle({ type: 'export' }, post); // before start: a protocol error
  await handle({ type: 'start', cfg: { beta: 0.041, emaAlpha: 0.5, wasmSource } }, post);
  await handle({ type: 'batch', buf: calmBatchBuffer(50) }, post);
  await handle({ type: 'finish' }, post); // still log: unscorable
  const errors = posted.filter((m) => m.type === 'error');
  assert.equal(errors.length, 2);
  assert.equal(errors[0].request, 'export');
  assert.deepEqual(errors[1], { type: 'error', reason: 'unscorable', request: 'finish' });
});
// ---- the flexion-axis fit's report and flags (flags only) -------------------

// 100 Hz samples in the 7-float wire layout for (n, [gx, gy, gz]) segments.
function gyroSegments(segs) {
  const flat = [];
  let i = 0;
  for (const [n, g] of segs) {
    for (let k = 0; k < n; k++, i++) flat.push(i * 10, 0, 0, 9.81, g[0], g[1], g[2]);
  }
  return Float64Array.from(flat);
}

// A hold, a swing about x that dies, then (optionally) handling about y.
function swingThenHandling(handling) {
  const segs = [[250, [0, 0, 0]]];
  for (let k = 0; k < 6; k++) segs.push([45, [3.0 * 0.85 ** k * (k % 2 === 0 ? 1 : -1), 0, 0]]);
  segs.push([150, [0, 0, 0]]);
  if (handling) segs.push([150, [0, 3.0, 0]]);
  segs.push([150, [0, 0, 0]]);
  return gyroSegments(segs);
}

test('finish posts the axis fit report, with no flags on a clean swing', async () => {
  const handle = createWorkerHandler();
  const posted = [];
  const post = (msg) => posted.push(msg);
  await handle({ type: 'start', cfg: { beta: 0.041, emaAlpha: 0.3, wasmSource } }, post);
  await handle({ type: 'batch', buf: swingThenHandling(false).buffer }, post);
  await handle({ type: 'finish' }, post);
  const result = posted.find((m) => m.type === 'result');
  assert.ok(result, 'the synthetic swing must be scorable');
  assert.deepEqual(Object.keys(result.axisFit).sort(),
    ['closed', 'flags', 'late_energy_ratio', 'late_n', 'max_span_s', 'n_fit']);
  assert.equal(result.axisFit.n_fit, 270);
  assert.equal(result.axisFit.closed, true);
  assert.deepEqual(result.axisFit.flags, []);
});

test('handling after the swing settled is flagged, and the fit is still the swing', async () => {
  const clean = await createSession({ beta: 0.041, emaAlpha: 0.3, wasmSource });
  clean.pushBatch(swingThenHandling(false));
  const handled = await createSession({ beta: 0.041, emaAlpha: 0.3, wasmSource });
  handled.pushBatch(swingThenHandling(true));
  const fit = handled.axisFit();
  assert.deepEqual(fit.flags, ['motion_after_swing_settled']);
  assert.equal(fit.late_n, 150);
  assert.equal(fit.n_fit, clean.axisFit().n_fit, 'the handling is outside the fit');
  assert.ok(handled.finish(), 'a flagged trial still scores: the flag never refuses one');
});

// ---- Pendulastic Lateral --------------------------------------------------
test('finish posts the lateral swing, the eighth PT parameter', async () => {
  const handle = createWorkerHandler();
  const posted = [];
  const post = (msg) => posted.push(msg);
  await handle({ type: 'start', cfg: { beta: 0.041, emaAlpha: 0.3, wasmSource } }, post);
  for (const batch of fixture.batches) await handle({ type: 'batch', buf: Float64Array.from(batch).buffer }, post);
  await handle({ type: 'finish' }, post);
  const result = posted.find((m) => m.type === 'result');
  assert.ok(result, 'fixture must be scorable');
  assert.deepEqual(Object.keys(result.lateralSwing).sort(), [
    'axis_share', 'flex_osc_rms', 'locked_pct', 'n_samples', 'period_s', 'tip_locked_rms',
    'twist_locked_rms', 'window_end_s', 'window_start_s']);
  // The fixture is a clean swing in one plane: almost nothing in step.
  assert.ok(result.lateralSwing.locked_pct >= 0 && result.lateralSwing.locked_pct < 2,
    `locked_pct=${result.lateralSwing.locked_pct} on a planar synthetic swing`);
  assert.ok(Math.abs(result.lateralSwing.period_s - 1.0) < 0.1, 'the swing period is the simulated 1 Hz');
});

test('a lateral swing that throws reads as not measured and keeps the trial', async () => {
  const { WasmSession } = await import('../src/wasm/mobile_imu_core.js');
  const original = WasmSession.prototype.lateral_swing;
  WasmSession.prototype.lateral_swing = () => { throw new Error('boom'); };
  try {
    const handle = createWorkerHandler();
    const posted = [];
    const post = (msg) => posted.push(msg);
    await handle({ type: 'start', cfg: { beta: 0.041, emaAlpha: 0.3, wasmSource } }, post);
    for (const batch of fixture.batches) await handle({ type: 'batch', buf: Float64Array.from(batch).buffer }, post);
    await handle({ type: 'finish' }, post);
    const result = posted.find((m) => m.type === 'result');
    assert.ok(result, 'the trial still scores');
    assert.equal(result.lateralSwing, null);
    assert.ok(result.params, 'the other results are kept');
  } finally {
    WasmSession.prototype.lateral_swing = original;
  }
});
