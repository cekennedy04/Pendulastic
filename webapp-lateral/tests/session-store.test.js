import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  makeTrialRecord, canCloseSession, markExported, PARAM_FIELDS,
  isExcluded, excludeTrial, includeTrial, activeTrials, trendEligible,
  isQuickTest, QUICK_TEST_PATIENT_ID,
} from '../src/session-store.js';

const params = Object.fromEntries(PARAM_FIELDS.map((k, i) => [k, i]));

test('a trial record carries exactly the 20 PtParams fields, no more', () => {
  const r = makeTrialRecord({ sessionId: 's1', side: 'left', params, trajectory: new ArrayBuffer(8), rawJsonl: 'x', algorithmVersion: '0.1.0' });
  assert.deepEqual(Object.keys(r.params).sort(), PARAM_FIELDS.slice().sort());
});

test('the composite score and zone are never stored', () => {
  const r = makeTrialRecord({ sessionId: 's1', side: 'left', params: { ...params, pt_score: 0.4, zone: 'impaired' }, trajectory: new ArrayBuffer(8), rawJsonl: 'x', algorithmVersion: '0.1.0' });
  // HEALTHY_REF is still being recalibrated; a persisted composite would let a
  // trend line silently compare scores from different scorers.
  assert.ok(!('pt_score' in r.params), 'pt_score must not be persisted');
  assert.ok(!('zone' in r.params), 'zone must not be persisted');
  assert.ok(!('pt_score' in r), 'pt_score must not be persisted at the record level either');
});

test('a session cannot close until it has been exported', () => {
  const s = { id: 's1', patient_id: 'p1', timestamp: 0, exported_at: null };
  assert.equal(canCloseSession(s), false);
  assert.equal(canCloseSession(markExported(s, 12345)), true);
});

test('markExported does not mutate the session it was given', () => {
  const s = { id: 's1', patient_id: 'p1', timestamp: 0, exported_at: null };
  markExported(s, 12345);
  assert.equal(s.exported_at, null, 'markExported must return a new record, not mutate');
});

test('exporting at epoch zero still counts as exported', () => {
  // Date.now() === 0 is a legitimate (if rare) instant. canCloseSession must
  // treat "exported_at is present" as the gate, not "exported_at is truthy" --
  // a truthiness check would make 0 indistinguishable from null and leave an
  // actually-exported session permanently un-closable.
  const s = { id: 's1', patient_id: 'p1', timestamp: 0, exported_at: null };
  assert.equal(canCloseSession(markExported(s, 0)), true);
});

test('a trial keeps its raw log, which is the archive of record', () => {
  const r = makeTrialRecord({ sessionId: 's1', side: 'left', params, trajectory: new ArrayBuffer(8), rawJsonl: 'line\n', algorithmVersion: '0.1.0' });
  assert.equal(r.raw_jsonl, 'line\n');
});


// -- unmeasured survives into the archive (2026-08-31) ---------------------
// The composite score is deliberately never persisted (it is derived at read
// time because HEALTHY_REF moves). `unmeasured` is different: it describes the
// MEASUREMENT, not the reference, so a trial where two parameters were never
// measurable must say so in the export rather than leaving a reader to infer
// it from first_trough_depth being 0.

test('a trial records which parameters were never measured', () => {
  const r = makeTrialRecord({
    sessionId: 's1', side: null, params, trajectory: new ArrayBuffer(8),
    rawJsonl: 'x', algorithmVersion: '0.1.0',
    unmeasured: ['r2n', 'phi_max_ratio'],
  });
  assert.deepEqual(r.unmeasured, ['r2n', 'phi_max_ratio']);
});

test('a fully measured trial records an empty list, not a missing key', () => {
  const r = makeTrialRecord({
    sessionId: 's1', side: null, params, trajectory: new ArrayBuffer(8),
    rawJsonl: 'x', algorithmVersion: '0.1.0',
  });
  assert.ok('unmeasured' in r, 'the key must always be present');
  assert.deepEqual(r.unmeasured, []);
});


// -- Which drift-correction convention produced the record (2026-08-31) ----

test('a stored trial records which convention produced it', () => {
  const r = makeTrialRecord({
    sessionId: 's1', side: null, params, trajectory: new ArrayBuffer(8),
    rawJsonl: 'x', algorithmVersion: '0.1.0', driftCorrection: 'analysis',
  });
  assert.equal(r.drift_correction, 'analysis');
});

test('the convention defaults to live rather than claiming analysis', () => {
  // Defaulting the other way would assert agreement with the cohort reports
  // that was never computed.
  const r = makeTrialRecord({
    sessionId: 's1', side: null, params, trajectory: new ArrayBuffer(8),
    rawJsonl: 'x', algorithmVersion: '0.1.0',
  });
  assert.equal(r.drift_correction, 'live');
  assert.equal(r.analysis_refusal, null);
});

test('a live-convention fallback records why the analysis pair is missing', () => {
  // An unscorable analysis pass must be distinguishable from a stale cached
  // wasm that never offered the analysis convention.
  const refused = makeTrialRecord({
    sessionId: 's1', side: null, params, trajectory: new ArrayBuffer(8),
    rawJsonl: 'x', algorithmVersion: '0.3.0', driftCorrection: 'live',
    analysisRefusal: 'insufficient_samples',
  });
  assert.equal(refused.drift_correction, 'live');
  assert.equal(refused.analysis_refusal, 'insufficient_samples');
  const stale = makeTrialRecord({
    sessionId: 's1', side: null, params, trajectory: new ArrayBuffer(8),
    rawJsonl: 'x', algorithmVersion: '0.3.0', driftCorrection: 'live',
    analysisRefusal: 'not_available',
  });
  assert.notEqual(stale.analysis_refusal, refused.analysis_refusal);
});

test('a stored trial carries how its score was reached, and null when not reported', () => {
  const quality = {
    drift_correction: 'tail', drift_slope_deg_s: 1.37, drift_correction_rejected: null,
    quality_flags: ['large_drift_correction'],
  };
  const r = makeTrialRecord({
    sessionId: 's1', side: null, params, trajectory: new ArrayBuffer(8),
    rawJsonl: 'x', algorithmVersion: '0.3.0', driftCorrection: 'analysis',
    scoringQuality: quality,
  });
  assert.deepEqual(r.scoring_quality, quality);
  const old = makeTrialRecord({
    sessionId: 's1', side: null, params, trajectory: new ArrayBuffer(8),
    rawJsonl: 'x', algorithmVersion: '0.3.0',
  });
  assert.equal(old.scoring_quality, null, 'not reported is null, never an empty flag list');
});

// ---- capture protocol versioning ------------------------------------------
// Trials captured under the settle rule are not directly comparable with the
// earlier operator-terminated recordings: tail length is exactly what
// neutral_deg is computed from. Without this tag a future longitudinal
// analysis would silently mix the two cohorts.
test('a trial records the capture protocol it was captured under', () => {
  const r = makeTrialRecord({
    sessionId: 's', side: 'left', params: {}, trajectory: {},
    rawJsonl: '', algorithmVersion: 'x',
  });
  assert.equal(r.capture_protocol_version, 2);
  assert.equal(r.settle_target_s, 5.0);
});

// Everything recorded before this change is protocol 1 BY ABSENCE.
test('the protocol version is a number, not a string', () => {
  const r = makeTrialRecord({
    sessionId: 's', side: 'left', params: {}, trajectory: {},
    rawJsonl: '', algorithmVersion: 'x',
  });
  assert.equal(typeof r.capture_protocol_version, 'number');
});

// ---- unscorable trials are persisted, not discarded (2026-09-15) ---------
// The project's "measure everything, flag out-of-range, never exclude" rule
// applied at the most basic level: a recording the engine could not score
// (no usable swing -- e.g. an SSR staircase) must be KEPT with its raw log
// and marked not-scorable, not thrown away.

test('an unscorable trial is recorded with scorable:false, null params, and its raw log', () => {
  const r = makeTrialRecord({
    sessionId: 's1', side: 'left', params: null, trajectory: null,
    rawJsonl: 'raw-line\n', algorithmVersion: '0.1.0',
  });
  assert.equal(r.scorable, false);
  assert.equal(r.params, null, 'null params must be stored as null, not a zero-filled block');
  assert.equal(r.raw_jsonl, 'raw-line\n', 'the raw log is the whole reason to keep it');
});

test('a scored trial defaults to scorable:true', () => {
  const r = makeTrialRecord({
    sessionId: 's1', side: 'left', params, trajectory: {}, rawJsonl: 'x',
    algorithmVersion: '0.1.0',
  });
  assert.equal(r.scorable, true);
});

test('a research recording is flagged research:true; ordinary trials default false', () => {
  const rec = makeTrialRecord({
    sessionId: 's1', side: 'left', params: null, trajectory: null,
    rawJsonl: 'raw\n', algorithmVersion: '0.1.0', research: true,
  });
  assert.equal(rec.research, true);
  const ordinary = makeTrialRecord({
    sessionId: 's1', side: 'left', params, trajectory: {}, rawJsonl: 'x',
    algorithmVersion: '0.1.0',
  });
  assert.equal(ordinary.research, false, 'a normal trial is not a research recording');
});

// ---- exclusion (Unit B item 4) ------------------------------------------

const trial = (over = {}) => ({
  ...makeTrialRecord({
    sessionId: 's1', side: 'left', params, trajectory: {}, rawJsonl: 'x',
    algorithmVersion: '0.1.0',
  }),
  ...over,
});

test('a new trial is not excluded and is not a quick test', () => {
  const t = trial();
  assert.equal(t.excluded_at, null);
  assert.equal(t.excluded_reason, null);
  assert.equal(t.quick_test, false);
  assert.equal(isExcluded(t), false);
  assert.equal(isQuickTest(t), false);
});

test('excluding keeps every byte of the trial and only adds the mark', () => {
  const t = trial();
  const x = excludeTrial(t, 'leg slipped', 1234);
  // The whole point: this is not a delete. params, the raw log and the
  // trajectory all survive, because on a phone this is the only copy.
  assert.deepEqual(x.params, t.params);
  assert.equal(x.raw_jsonl, t.raw_jsonl);
  assert.equal(x.id, t.id);
  assert.equal(x.excluded_at, 1234);
  assert.equal(x.excluded_reason, 'leg slipped');
  assert.equal(isExcluded(x), true);
});

test('excluding does not mutate the trial it was given', () => {
  const t = trial();
  excludeTrial(t, 'oops', 1);
  assert.equal(t.excluded_at, null, 'the original record was mutated');
});

test('a missing reason is stored as an empty string, never undefined', () => {
  // undefined would vanish through JSON.stringify on export, turning "excluded
  // with no reason given" into "field absent", which reads as a v1 record.
  const x = excludeTrial(trial());
  assert.equal(x.excluded_reason, '');
  assert.equal('excluded_reason' in JSON.parse(JSON.stringify(x)), true);
});

test('un-excluding clears the mark and restores the count', () => {
  const back = includeTrial(excludeTrial(trial(), 'mistake', 7));
  assert.equal(isExcluded(back), false);
  assert.equal(back.excluded_at, null);
  assert.equal(activeTrials([back]).length, 1);
});

test('excluded trials stop counting but are still there', () => {
  const a = trial();
  const b = excludeTrial(trial(), 'noisy');
  const all = [a, b];
  assert.equal(activeTrials(all).length, 1, 'excluded trial still counted');
  assert.equal(all.length, 2, 'the trial was removed from the list');
});

test('activeTrials tolerates an empty or absent list', () => {
  assert.deepEqual(activeTrials([]), []);
  assert.deepEqual(activeTrials(undefined), []);
});

// ---- quick test (Unit B item 6) -----------------------------------------

test('a quick-test trial is flagged on the record, not just inferred', () => {
  const t = trial({ quick_test: true });
  assert.equal(isQuickTest(t), true);
});

test('a quick test is recognised from the participant id alone', () => {
  // An exported bundle is read without the patient row beside it, so either
  // signal on its own has to be enough.
  assert.equal(isQuickTest({ patient_id: QUICK_TEST_PATIENT_ID }), true);
  assert.equal(isQuickTest({ patient_id: 'REAL-01' }), false);
});

test('quick tests never reach a trend, even when not excluded', () => {
  const real = trial();
  const quick = trial({ quick_test: true });
  assert.equal(activeTrials([real, quick]).length, 2, 'a quick test still counts in-session');
  assert.equal(trendEligible([real, quick]).length, 1, 'a quick test leaked into a trend');
});

test('unscored and research recordings are kept but never reach a trend', () => {
  const real = trial();
  const unscored = trial({ params: null, scorable: false });
  const research = trial({ research: true });
  assert.equal(activeTrials([real, unscored, research]).length, 3, 'kept in-session, never dropped');
  assert.equal(trendEligible([real, unscored, research]).length, 1, 'an unscored or research trial would inflate n');
});

test('un-excluding a quick test does not make it trend-eligible', () => {
  // The two filters are deliberately not the same rule: exclusion is
  // reversible, "was never recorded against a real participant" is not.
  const quick = includeTrial(excludeTrial(trial({ quick_test: true }), 'x'));
  assert.equal(isExcluded(quick), false);
  assert.equal(trendEligible([quick]).length, 0);
});

test('isQuickTest and isExcluded are safe on junk input', () => {
  for (const junk of [null, undefined, {}]) {
    assert.equal(isQuickTest(junk), false);
    assert.equal(isExcluded(junk), false);
  }
});

test('a trial record names the formula and footing that scored it, null when not reported', () => {
  const r = makeTrialRecord({ sessionId: 's1', side: 'left', params, trajectory: null, rawJsonl: 'x', algorithmVersion: '0.4.0',
    scoreFormulaId: 'pt5trough-ref-2026-11-16', scoringFooting: 'ref-100hz-ema0.5-flex' });
  assert.equal(r.score_formula_id, 'pt5trough-ref-2026-11-16');
  assert.equal(r.scoring_footing, 'ref-100hz-ema0.5-flex');
  const old = makeTrialRecord({ sessionId: 's1', side: 'left', params, trajectory: null, rawJsonl: 'x', algorithmVersion: '0.3.0' });
  assert.equal(old.score_formula_id, null);
  assert.equal(old.scoring_footing, null);
});

test('a stored trial carries the axis fit report, and the key is absent when not reported', () => {
  const fit = { n_fit: 7, closed: true, late_n: 129, late_energy_ratio: 36.6, max_span_s: 0.01,
    flags: ['axis_fit_weak_then_motion', 'motion_after_swing_settled'] };
  const base = { sessionId: 's1', side: null, params, trajectory: new ArrayBuffer(8),
    rawJsonl: 'x', algorithmVersion: '0.5.0' };
  assert.deepEqual(makeTrialRecord({ ...base, axisFit: fit }).axis_fit, fit);
  // The core had no report (the fit took no sample): stored as null.
  const none = makeTrialRecord({ ...base, axisFit: null });
  assert.ok('axis_fit' in none);
  assert.equal(none.axis_fit, null);
  // A wasm without the export: absent, never an empty flag list.
  assert.equal('axis_fit' in makeTrialRecord(base), false);
});

// ---- Pendulastic Lateral --------------------------------------------------
test('the lateral swing is stored as given, null as not measured, absent for an older wasm', () => {
  const base = { sessionId: 's1', side: 'left', params, trajectory: null, rawJsonl: 'x', algorithmVersion: '0.1.0' };
  const ls = { locked_pct: 9.25, tip_locked_rms: 0.5 };
  assert.deepEqual(makeTrialRecord({ ...base, lateralSwing: ls }).lateral_swing, ls);
  const none = makeTrialRecord({ ...base, lateralSwing: null });
  assert.ok('lateral_swing' in none);
  assert.equal(none.lateral_swing, null, 'not measured is null, never 0');
  assert.ok(!('lateral_swing' in makeTrialRecord(base)), 'a wasm without the export leaves the key absent');
});
