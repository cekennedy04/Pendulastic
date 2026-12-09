import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildExportFiles, shareFiles, downloadViaAnchor } from '../src/export.js';
import { PARAM_FIELDS } from '../src/session-store.js';
import { MAS_FIELDS } from '../src/mas-store.js';

const params = Object.fromEntries(PARAM_FIELDS.map((k, i) => [k, i]));
const trial = (id, raw) => ({
  id, session_id: 's1', side: 'left', timestamp: 1, algorithm_version: '0.1.0',
  capture_quality: 'clean', release_idx: 3, release_override_idx: null,
  params, raw_jsonl: raw,
});

test('one jsonl file per trial plus one manifest', () => {
  const files = buildExportFiles({
    session: { id: 's1', patient_id: 'p1', timestamp: 1, exported_at: null },
    patient: { id: 'p1', clinic_patient_id: 'ANON-7', created_at: 1 },
    trials: [trial('t1', 'a\n'), trial('t2', 'b\n')],
  });
  const names = files.map((f) => f.name);
  assert.equal(files.filter((f) => f.name.endsWith('.jsonl')).length, 2);
  assert.equal(files.filter((f) => f.name.endsWith('.json')).length, 1);
  assert.ok(names.every((n) => n.includes('ANON-7')), `names should carry the participant id: ${names}`);
});

test('each trial file is the raw log verbatim, not re-serialised', () => {
  // The raw JSONL was produced by the Rust exporter against a contract pinned
  // in tests/test_web_export_contract.py. Re-encoding it here would put a
  // second, untested implementation of that contract in the path.
  const raw = '{"t":0.1,"role":"distal","sensor":"accel","v":[0,0,9.81],"phone_ts_ms":100}\n';
  const files = buildExportFiles({
    session: { id: 's1', patient_id: 'p1', timestamp: 1, exported_at: null },
    patient: { id: 'p1', clinic_patient_id: 'ANON-7', created_at: 1 },
    trials: [trial('t1', raw)],
  });
  assert.equal(files.find((f) => f.name.endsWith('.jsonl')).text, raw);
});

// ---- unscorable trials export too (2026-09-15) ---------------------------
// An SSR staircase (or any non-swing) is unscorable, but its raw accel+gyro is
// exactly the data the sensor-accuracy validation needs. It must ride out in
// the normal session bundle: raw log always, a manifest entry with null params
// rather than a zero-filled block that would misread as "scored healthy".
const unscoredTrial = (id, raw) => ({
  id, session_id: 's1', side: 'left', timestamp: 2, algorithm_version: '0.1.0',
  capture_quality: 'clean', release_idx: 0, release_override_idx: null,
  scorable: false, params: null, raw_jsonl: raw,
});

test('an unscorable trial exports its raw log plus a null-params manifest entry', () => {
  const files = buildExportFiles({
    session: { id: 's1', patient_id: 'p1', timestamp: 1, exported_at: null },
    patient: { id: 'p1', clinic_patient_id: 'ANON-7', created_at: 1 },
    trials: [unscoredTrial('u1', 'ssr\n')],
  });
  assert.equal(files.find((f) => f.name.endsWith('.jsonl')).text, 'ssr\n',
    'the raw log must always be included');
  const manifest = JSON.parse(files.find((f) => f.name.endsWith('manifest.json')).text);
  assert.equal(manifest.trials.length, 1);
  assert.equal(manifest.trials[0].params, null, 'params must be null, never zero-filled');
  assert.equal(manifest.trials[0].scorable, false);
});

test('a research recording carries research:true in its manifest entry', () => {
  const files = buildExportFiles({
    session: { id: 's1', patient_id: 'p1', timestamp: 1, exported_at: null },
    patient: { id: 'p1', clinic_patient_id: 'ANON-7', created_at: 1 },
    trials: [{ ...unscoredTrial('r1', 'raw\n'), research: true }],
  });
  const manifest = JSON.parse(files.find((f) => f.name.endsWith('manifest.json')).text);
  assert.equal(manifest.trials[0].research, true);
});

test('an ordinary trial reads research:false', () => {
  const files = buildExportFiles({
    session: { id: 's1', patient_id: 'p1', timestamp: 1, exported_at: null },
    patient: { id: 'p1', clinic_patient_id: 'ANON-7', created_at: 1 },
    trials: [trial('t1', 'a\n')],
  });
  const manifest = JSON.parse(files.find((f) => f.name.endsWith('manifest.json')).text);
  assert.equal(manifest.trials[0].research, false);
});

test('a scored trial reads as scorable and keeps its params block', () => {
  const files = buildExportFiles({
    session: { id: 's1', patient_id: 'p1', timestamp: 1, exported_at: null },
    patient: { id: 'p1', clinic_patient_id: 'ANON-7', created_at: 1 },
    trials: [trial('t1', 'a\n')],
  });
  const manifest = JSON.parse(files.find((f) => f.name.endsWith('manifest.json')).text);
  assert.equal(manifest.trials[0].scorable, true, 'a trial without the flag defaults to scorable');
  assert.equal(manifest.trials[0].params.f, params.f);
});

test('the manifest carries analysis_refusal and scoring_quality verbatim, null when absent', () => {
  // How a score was reached travels with it: a reader of the export must be
  // able to tell a corrected score from an uncorrected rescore, and a stored
  // live-convention score from one the analysis convention could not produce.
  const quality = {
    drift_correction: 'none', drift_slope_deg_s: 0,
    drift_correction_rejected: 'tail',
    quality_flags: ['a0_exceeds_curve_scored_uncorrected'],
  };
  const files = buildExportFiles({
    session: { id: 's1', patient_id: 'p1', timestamp: 1, exported_at: null },
    patient: { id: 'p1', clinic_patient_id: 'ANON-7', created_at: 1 },
    trials: [
      { ...trial('t1', 'a\n'), drift_correction: 'live',
        analysis_refusal: 'release_never_detected', scoring_quality: quality },
      trial('t2', 'b\n'),
    ],
  });
  const manifest = JSON.parse(files.find((f) => f.name.endsWith('manifest.json')).text);
  const [flagged, older] = manifest.trials;
  assert.equal(flagged.analysis_refusal, 'release_never_detected');
  assert.deepEqual(flagged.scoring_quality, quality);
  assert.ok('analysis_refusal' in older && 'scoring_quality' in older,
    'the fields are always present, so a reader can tell "not reported" from "missing"');
  assert.equal(older.analysis_refusal, null);
  assert.equal(older.scoring_quality, null, 'null means not reported, never "clean"');
});

test('the manifest carries params but no composite score', () => {
  const files = buildExportFiles({
    session: { id: 's1', patient_id: 'p1', timestamp: 1, exported_at: null },
    patient: { id: 'p1', clinic_patient_id: 'ANON-7', created_at: 1 },
    trials: [trial('t1', 'a\n')],
  });
  const manifest = JSON.parse(files.find((f) => f.name.endsWith('.json')).text);
  assert.deepEqual(Object.keys(manifest.trials[0].params).sort(), PARAM_FIELDS.slice().sort());
  assert.ok(!('pt_score' in manifest.trials[0]), 'composite must be derived at read time, never exported as fact');
  assert.equal(manifest.algorithm_version, '0.1.0');
});

test('an empty session produces no files rather than an empty archive', () => {
  const files = buildExportFiles({
    session: { id: 's1', patient_id: 'p1', timestamp: 1, exported_at: null },
    patient: { id: 'p1', clinic_patient_id: 'ANON-7', created_at: 1 },
    trials: [],
  });
  assert.equal(files.length, 0);
});

test('a hostile clinic_patient_id cannot inject path separators, a leading dot, or non-ASCII into a filename', () => {
  // clinic_patient_id is unconstrained free text: db.js keys patients by a
  // UUID and never validates it, and there is no app.js form yet that could
  // add its own constraint. This is the one place that turns it into a
  // filename that reaches new File(...), an <a download> attribute, and an
  // iOS share sheet.
  const hostile = '.hidden/../é evil name';
  const files = buildExportFiles({
    session: { id: 's1', patient_id: 'p1', timestamp: 1, exported_at: null },
    patient: { id: 'p1', clinic_patient_id: hostile, created_at: 1 },
    trials: [trial('t1', 'a\n'), trial('t2', 'b\n')],
  });
  const names = files.map((f) => f.name);
  for (const n of names) {
    assert.match(n, /^[A-Za-z0-9_-]+\.(jsonl|json)$/, `unsafe filename: ${n}`);
  }
  assert.equal(new Set(names).size, names.length, 'names must stay unique per trial');
});

test('a clinic_patient_id that sanitises away to nothing still produces a stable, non-empty filename stem', () => {
  const files = buildExportFiles({
    session: { id: 's1', patient_id: 'p1', timestamp: 1, exported_at: null },
    patient: { id: 'p1', clinic_patient_id: '.../ é', created_at: 1 },
    trials: [trial('t1', 'a\n')],
  });
  const names = files.map((f) => f.name);
  for (const n of names) {
    assert.match(n, /^[A-Za-z0-9_-]+\.(jsonl|json)$/, `unsafe filename: ${n}`);
  }
});

test('the manifest records each trial\'s own algorithm_version, not just the first trial\'s', () => {
  const t1 = trial('t1', 'a\n');
  const t2 = { ...trial('t2', 'b\n'), algorithm_version: '0.2.0' };
  const files = buildExportFiles({
    session: { id: 's1', patient_id: 'p1', timestamp: 1, exported_at: null },
    patient: { id: 'p1', clinic_patient_id: 'ANON-7', created_at: 1 },
    trials: [t1, t2],
  });
  const manifest = JSON.parse(files.find((f) => f.name.endsWith('.json')).text);
  assert.equal(manifest.trials[0].algorithm_version, '0.1.0');
  assert.equal(manifest.trials[1].algorithm_version, '0.2.0');
});

test('shareFiles rejects on an empty file list rather than reporting a successful no-op', async () => {
  // Task 6 gates session-close on export succeeding. A no-op that returned
  // 'downloaded' would let a session be marked exported with no byte ever
  // having left the device -- this must fail loudly, not silently succeed.
  await assert.rejects(() => shareFiles([]));
  await assert.rejects(() => shareFiles(undefined));
});

// The download fallback is the only path on this branch that can lose an
// export SILENTLY. shareFiles returns 'downloaded' unconditionally once it
// takes this branch, the caller's compare-and-swap then passes, and the
// session is marked exported -- so if the anchor never actually downloads
// anything, a session is recorded as archived with nothing having left the
// device. Two mistakes cause exactly that, and both were present:
//
//   - the anchor was never inserted into the document (some browsers ignore
//     a click on a detached anchor outright)
//   - the object URL was revoked in the SAME synchronous tick as the click,
//     which can pull the blob out from under a download that has been queued
//     but not yet started -- in a loop over N files, N times over
//
// Neither raises an error. The ordering is therefore pinned here directly.

// A DOM stand-in that records the call order. Only what downloadViaAnchor
// touches is implemented; anything else it started using would throw rather
// than quietly no-op.
function fakeDom() {
  const calls = [];
  const anchors = [];
  const doc = {
    createElement(tag) {
      assert.equal(tag, 'a');
      const a = {
        href: null,
        download: null,
        click: () => calls.push(`click:${a.download}`),
        remove: () => calls.push(`remove:${a.download}`),
      };
      anchors.push(a);
      return a;
    },
    body: {
      appendChild(a) { calls.push(`append:${a.download}`); },
    },
  };
  const urlRef = {
    created: [],
    createObjectURL(blob) {
      const url = `blob:fake/${urlRef.created.length}`;
      urlRef.created.push(url);
      calls.push(`create:${url}`);
      return url;
    },
    revokeObjectURL(url) { calls.push(`revoke:${url}`); },
  };
  return { calls, anchors, doc, urlRef };
}

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

test('the download anchor is attached before it is clicked and removed after', async () => {
  const { calls, anchors, doc, urlRef } = fakeDom();
  downloadViaAnchor({ name: 'a.jsonl', type: 'application/x-ndjson', text: 'x\n' }, { documentRef: doc, urlRef });

  const append = calls.indexOf('append:a.jsonl');
  const click = calls.indexOf('click:a.jsonl');
  const remove = calls.indexOf('remove:a.jsonl');
  assert.ok(append !== -1, 'a detached anchor may be ignored outright -- it must be appended');
  assert.ok(append < click, 'the anchor must be in the document BEFORE the click');
  assert.ok(click < remove, 'the anchor must only be removed after the click');
  assert.equal(anchors[0].download, 'a.jsonl');
  assert.equal(anchors[0].href, urlRef.created[0]);
  await tick();
});

test('the object URL is revoked on a later tick, never in the same one as the click', async () => {
  const { calls, doc, urlRef } = fakeDom();
  downloadViaAnchor({ name: 'a.jsonl', type: 'application/x-ndjson', text: 'x\n' }, { documentRef: doc, urlRef });

  assert.ok(
    !calls.some((c) => c.startsWith('revoke:')),
    'revoking in the click\'s own tick can pull the blob out from under a queued download -- silently',
  );
  await tick();
  assert.deepEqual(calls.filter((c) => c.startsWith('revoke:')), [`revoke:${urlRef.created[0]}`]);
});

test('shareFiles downloads every file, each with its own anchor, when sharing is unavailable', async () => {
  // A trial that is downloaded but whose manifest is not (or vice versa) is
  // an incomplete archive that still reports 'downloaded'.
  const { calls, doc, urlRef } = fakeDom();
  const files = [
    { name: 't1.jsonl', type: 'application/x-ndjson', text: 'a\n' },
    { name: 't2.jsonl', type: 'application/x-ndjson', text: 'b\n' },
    { name: 'm.json', type: 'application/json', text: '{}' },
  ];
  const result = await shareFiles(files, { navigatorRef: {}, documentRef: doc, urlRef });

  assert.equal(result, 'downloaded');
  for (const f of files) {
    const append = calls.indexOf(`append:${f.name}`);
    const click = calls.indexOf(`click:${f.name}`);
    const remove = calls.indexOf(`remove:${f.name}`);
    assert.ok(append !== -1 && append < click && click < remove, `bad anchor lifecycle for ${f.name}: ${calls}`);
  }
  assert.equal(urlRef.created.length, 3, 'one object URL per file');
  await tick();
  assert.equal(calls.filter((c) => c.startsWith('revoke:')).length, 3, 'every object URL must eventually be revoked');
});

test('shareFiles prefers the share sheet and never touches the download path when it works', async () => {
  const { calls, doc, urlRef } = fakeDom();
  let shared = null;
  const navigatorRef = {
    canShare: () => true,
    share: async (payload) => { shared = payload; },
  };
  const result = await shareFiles(
    [{ name: 't1.jsonl', type: 'application/x-ndjson', text: 'a\n' }],
    { navigatorRef, documentRef: doc, urlRef },
  );
  assert.equal(result, 'shared');
  assert.equal(shared.files.length, 1);
  assert.deepEqual(calls, [], 'the anchor fallback must not run when the share sheet handled it');
});

// ---- MAS export (task 11) -------------------------------------------------
const masSession = { id: 's-1', timestamp: Date.UTC(2026, 7, 31, 12, 0, 0) };
const masPatient = { clinic_patient_id: 'P-014' };
const masTrials = [{
  raw_jsonl: '{}\n', side: 'left', timestamp: 1, algorithm_version: '0.1.0',
  capture_quality: 'clean', release_idx: 0, unmeasured: [],
  release_override_idx: null, params: {},
}];
const masRecords = [{
  participant: 'P-014', leg: 'left', condition: 'rest', diagnosis: '',
  mas_grade: '1+', assessed_by: 'CK', assessed_date: '2026-08-31',
  stronger_leg: '', notes: 'settled, no catch', mas_flexion: '2', mas_extension: '',
}];

// The schema string is asserted by 'the manifest schema is v9' further down;
// this one moved with the bump rather than being duplicated at two versions.

test('a mas csv is emitted beside the trials', () => {
  const files = buildExportFiles({ session: masSession, patient: masPatient, trials: masTrials, masRecords });
  const csv = files.find((f) => f.name.endsWith('-mas.csv'));
  assert.ok(csv, 'expected a -mas.csv file');
  assert.equal(csv.type, 'text/csv');
  assert.equal(csv.text.split('\r\n')[0], MAS_FIELDS.join(','));
});

test('the csv and the manifest block agree row for row', () => {
  const files = buildExportFiles({ session: masSession, patient: masPatient, trials: masTrials, masRecords });
  const manifest = JSON.parse(files.find((f) => f.name.endsWith('-manifest.json')).text);
  const csvRows = files.find((f) => f.name.endsWith('-mas.csv')).text
    .trim().split('\r\n').slice(1);
  assert.equal(manifest.mas.length, csvRows.length);
  assert.equal(manifest.mas[0].mas_grade, '1+');
});

// No MAS entered is the common case for a capture-only session; it must not
// produce a header-only file the desktop would append nothing from.
test('no mas records means no mas csv at all', () => {
  const files = buildExportFiles({ session: masSession, patient: masPatient, trials: masTrials, masRecords: [] });
  assert.equal(files.find((f) => f.name.endsWith('-mas.csv')), undefined);
});

test('an omitted masRecords argument behaves like an empty one', () => {
  const files = buildExportFiles({ session: masSession, patient: masPatient, trials: masTrials });
  assert.equal(files.find((f) => f.name.endsWith('-mas.csv')), undefined);
  const manifest = JSON.parse(files.find((f) => f.name.endsWith('-manifest.json')).text);
  assert.deepEqual(manifest.mas, []);
});

test('the mas csv shares the trial files stem', () => {
  const files = buildExportFiles({ session: masSession, patient: masPatient, trials: masTrials, masRecords });
  const csv = files.find((f) => f.name.endsWith('-mas.csv'));
  assert.ok(csv.name.startsWith('pendulastic-lateral-P-014-'));
});

test('a notes field with a comma does not shift the csv columns', () => {
  const files = buildExportFiles({
    session: masSession, patient: masPatient, trials: masTrials,
    masRecords: [{ ...masRecords[0], notes: 'catch, then release' }],
  });
  const row = files.find((f) => f.name.endsWith('-mas.csv')).text.trim().split('\r\n')[1];
  assert.ok(row.includes('"catch, then release"'));
});

// ---- binary payloads (trend figures) --------------------------------------
// A file may carry `blob` instead of `text`. One accessor serves both paths,
// so the PNG export reuses the share/download implementation that the trial
// export already depends on rather than growing a second one.
test('a blob-backed file reaches the share sheet', async () => {
  const shared = [];
  const blob = new Blob([new Uint8Array([137, 80, 78, 71])], { type: 'image/png' });
  const res = await shareFiles(
    [{ name: 'trend-mas.png', type: 'image/png', blob }],
    {
      navigatorRef: {
        canShare: () => true,
        share: async ({ files }) => { shared.push(...files); },
      },
    },
  );
  assert.equal(res, 'shared');
  assert.equal(shared.length, 1);
  assert.equal(shared[0].name, 'trend-mas.png');
  assert.equal(shared[0].type, 'image/png');
  assert.ok(shared[0].size > 0, 'the blob must carry its bytes, not become an empty file');
});

test('a blob-backed file falls back to the download anchor with its bytes', () => {
  const blob = new Blob([new Uint8Array([1, 2, 3, 4, 5])], { type: 'image/png' });
  let captured = null;
  const urlRef = { createObjectURL: (b) => { captured = b; return 'blob:x'; }, revokeObjectURL: () => {} };
  const anchor = { click: () => {}, remove: () => {} };
  const documentRef = { createElement: () => anchor, body: { appendChild: () => {} } };
  downloadViaAnchor({ name: 'f.png', type: 'image/png', blob }, { documentRef, urlRef });
  assert.ok(captured, 'an object URL must be created');
  assert.equal(captured.size, 5, 'the anchor must carry the blob bytes, not stringify it');
});

// Regression: a text-backed file must still work exactly as before.
test('a text-backed file is unaffected by the blob support', () => {
  let captured = null;
  const urlRef = { createObjectURL: (b) => { captured = b; return 'blob:x'; }, revokeObjectURL: () => {} };
  const anchor = { click: () => {}, remove: () => {} };
  const documentRef = { createElement: () => anchor, body: { appendChild: () => {} } };
  downloadViaAnchor({ name: 'f.csv', type: 'text/csv', text: 'a,b\r\n' }, { documentRef, urlRef });
  assert.equal(captured.size, 5);
});

// ---- capture protocol in the manifest -------------------------------------
// Adding fields to the trial entries changes the manifest SHAPE, and the v2
// spec's own rule was that a consumer must not be handed a different shape
// under an unchanged version string.
test('the manifest schema is Pendulastic Lateral v1', () => {
  const files = buildExportFiles({ session: masSession, patient: masPatient, trials: masTrials });
  const m = JSON.parse(files.find((f) => f.name.endsWith('-manifest.json')).text);
  assert.equal(m.schema, 'pendulastic-lateral/session-export/v1');
  assert.equal(m.app, 'pendulastic-lateral');
});

// The shared masTrials fixture is deliberately legacy-shaped, to exercise the
// `?? 1` passthrough; these two need a trial that actually carries the fields.
const protocolTrials = [{ ...masTrials[0], capture_protocol_version: 2, settle_target_s: 5.0 }];

test('each manifest trial carries its capture protocol and settle target', () => {
  const files = buildExportFiles({ session: masSession, patient: masPatient, trials: protocolTrials });
  const m = JSON.parse(files.find((f) => f.name.endsWith('-manifest.json')).text);
  assert.equal(m.trials[0].capture_protocol_version, 2);
  assert.equal(m.trials[0].settle_target_s, 5.0);
});

// A session-level default beside algorithm_version, which already works this
// way: the per-trial value is the one that is true if the app updated
// mid-session.
test('the manifest carries a session-level protocol default', () => {
  const files = buildExportFiles({ session: masSession, patient: masPatient, trials: protocolTrials });
  const m = JSON.parse(files.find((f) => f.name.endsWith('-manifest.json')).text);
  assert.equal(m.capture_protocol_version, 2);
});

// A trial exported from a device that predates the field must not be
// relabelled as protocol 2 on its way out.
test('a legacy trial keeps protocol 1 rather than being relabelled', () => {
  const legacy = [{ ...masTrials[0] }];
  delete legacy[0].capture_protocol_version;
  const files = buildExportFiles({ session: masSession, patient: masPatient, trials: legacy });
  const m = JSON.parse(files.find((f) => f.name.endsWith('-manifest.json')).text);
  assert.equal(m.trials[0].capture_protocol_version, 1);
});

test('an excluded trial still exports, carrying its exclusion', () => {
  // The whole point of exclude-not-delete: the bundle a clinician hands to
  // analysis must contain what was captured, and separately say which of it
  // the clinician disowned. Dropping the trial here would make the exclusion
  // indistinguishable from a capture that never happened.
  const kept = trial('t1', 'a\n');
  const dropped = { ...trial('t2', 'b\n'), excluded_at: 999, excluded_reason: 'leg slipped' };
  const files = buildExportFiles({
    session: { id: 's1', timestamp: 1 },
    patient: { clinic_patient_id: 'ANON-7' },
    trials: [kept, dropped],
  });
  assert.equal(files.filter((f) => f.name.endsWith('.jsonl')).length, 2, 'the excluded trial lost its raw log');
  const m = JSON.parse(files.find((f) => f.name.endsWith('.json')).text);
  assert.equal(m.trials.length, 2);
  assert.equal(m.trials[0].excluded_at, null);
  assert.equal(m.trials[1].excluded_at, 999);
  assert.equal(m.trials[1].excluded_reason, 'leg slipped');
});

test('a trial recorded before exclusion existed exports as not-excluded', () => {
  // Absent must read as "never excluded", not as undefined dropped by
  // JSON.stringify, which a consumer cannot tell from a missing field.
  const files = buildExportFiles({
    session: { id: 's1', timestamp: 1 },
    patient: { clinic_patient_id: 'ANON-7' },
    trials: [trial('t1', 'a\n')],
  });
  const m = JSON.parse(files.find((f) => f.name.endsWith('.json')).text);
  assert.equal('excluded_at' in m.trials[0], true);
  assert.equal(m.trials[0].excluded_at, null);
  assert.equal(m.trials[0].quick_test, false);
});

// Owner decision Q2: an imported session must keep the footings apart exactly
// as a recorded one does, so the manifest carries what scored each trial.
test('footing provenance survives export and import, and trends keep the footings apart', async () => {
  const { parseManifest } = await import('../src/trend-import.js');
  const { sessionSeries } = await import('../src/views/trends.js');
  const trials = [
    { ...masTrials[0], side: 'left', score_formula_id: null, scoring_footing: null },
    { ...masTrials[0], side: 'left', score_formula_id: 'pt5trough-ref-2026-11-16', scoring_footing: 'ref-100hz-ema0.5-flex' },
  ];
  const files = buildExportFiles({ session: masSession, patient: masPatient, trials });
  const m = parseManifest(files.find((f) => f.name.endsWith('-manifest.json')).text);
  assert.deepEqual(m.trials.map((t) => t.scoring_footing), [null, 'ref-100hz-ema0.5-flex']);
  assert.deepEqual(m.trials.map((t) => t.score_formula_id), [null, 'pt5trough-ref-2026-11-16']);
  const s = sessionSeries([{ id: 's', timestamp: 1 }], { s: m.trials }, { scoreOf: () => 0.2 });
  assert.equal(s.length, 2);
});

test('the manifest carries the axis fit report verbatim, null when not reported', () => {
  const fit = { n_fit: 131, closed: true, late_n: 383, late_energy_ratio: 11.8, max_span_s: 0.3,
    flags: ['motion_after_swing_settled'] };
  const files = buildExportFiles({
    session: { id: 's1', patient_id: 'p1', timestamp: 1, exported_at: null },
    patient: { id: 'p1', clinic_patient_id: 'ANON-7', created_at: 1 },
    trials: [{ ...trial('t1', 'a\n'), axis_fit: fit }, trial('t2', 'b\n')],
  });
  const manifest = JSON.parse(files.find((f) => f.name.endsWith('manifest.json')).text);
  const [flagged, older] = manifest.trials;
  assert.deepEqual(flagged.axis_fit, fit);
  assert.ok('axis_fit' in older);
  assert.equal(older.axis_fit, null, 'null means not reported, never "no flags"');
});
