// Main-thread UI glue: wires the four-state capture state machine and the
// scored-result table onto startCapture's three callbacks. No DOM framework,
// no build step -- plain ES module loaded directly by the browser.
import { startCapture, requestMotionPermission, stopAndExportRaw } from './capture.js';
import { installState, installInstructions } from './install-gate.js';
import { openDb, put, getAll, getOne, STORES } from './db.js';
import {
  makeTrialRecord, makeSessionRecord, canCloseSession, markExported, PARAM_FIELDS,
  activeTrials, excludeTrial, includeTrial,
  makeQuickTestPatient, isQuickTest, QUICK_TEST_PATIENT_ID,
} from './session-store.js';
import { isResearchMode } from './research-mode.js';
import { createResearchView } from './views/research.js';
import { foldGyroBatch, capSeries } from './research-waveform.js';
import { buildExportFiles, shareFiles, downloadViaAnchor } from './export.js';
import { ALGORITHM_VERSION, BUILD_ID } from './build-id.js';
import { createRouter, VIEWS } from './router.js';
import { createHomeView } from './views/home.js';
import { createCaptureView } from './views/capture.js';
import { patientLabel, nextParticipantState, createSessionView, SETTING_KEYS, initialView, resolveActivePatient, buildInfoText } from './views/session.js';
import { createTrialsView } from './views/trials.js';
import { createMasView } from './views/mas.js';
import { createTrendsView, sessionSeries, masSeries } from './views/trends.js';
import { captureQualityOf, SETTLE_TARGET_S, progressOf, beepsDue, wholeSeconds , lateralNote, axisFitNote } from './capture-feedback.js';
import { metricRows, directionNote, formatNumber, formatDelta } from './metric-rows.js';
import { createAudioCues } from './audio-cues.js';
import { parseManifest, parseMasCsv, masIdentityKey, planImport, importSummary } from './trend-import.js';
import { renderFigure, figureName } from './trend-charts.js';
import { isPending, makeMasRecord } from './mas-store.js';
import { ALL_PT_KEYS, CANONICAL_KEYS, defaultSelection, selectionToCsv,
  toggleKey, selectionNotice, selectionRows } from './param-select.js';
// Pendulastic Lateral: the leg's score is the eight-term score (the seven
// published terms plus lateral swing), lateral-score.js.
import {
  legLateralTrials, lateralView, legText, NO_LATERAL_SCORE_TEXT, lateralSwingNote,
} from './lateral-score.js';
import { captureConventionNote, storedConventionNote } from './score-convention.js';

const el = (id) => document.getElementById(id);

// Participant identity and trial side are owned by views/session.js and
// persisted in the `settings` store, replacing the hardcoded
// FIXED_PATIENT_ID/FIXED_PATIENT_LABEL/TRIAL_SIDE that attributed every trial
// on every device to one synthetic participant and recorded no laterality.

// code 0..3 from onState, per capture.js's doc comment: 0 Moving, 1 Holding,
// 2 Ready, 3 Released. Both arrays are indexed by that same code, matching
// mobile-imu-core's HoldState (see progress.md conflict #5).
/// How long a limb may go without settling before the app prompts.
///
/// UI ONLY. It has no protocol meaning, changes no stored value, and must
/// never end a trial. A limb with sustained clonus never settles, and that is
/// a clinical finding rather than a fault -- which is exactly why there is no
/// maximum trial length. Thirty seconds is well past a normal trial and short
/// enough to catch a recording the operator has forgotten.
export const NO_SETTLE_ALERT_S = 30;

/// The prompt to show, or null for none. Pure, so the rule is tested without
/// a DOM or a timer.
///
/// A limb that IS settling is on its way to auto-stop, so it is never nagged
/// however long the trial has run.
export function noSettleAlert({ sinceReleaseS = 0, settleS = 0 } = {}) {
  if (settleS > 0) return null;
  if (sinceReleaseS < NO_SETTLE_ALERT_S) return null;
  return 'The leg is still moving. Tap Stop when you are ready to end the trial.';
}

// Indexed by state_code(). Both arrays MUST stay the same length as
// mobile-imu-core's HoldState -- a short array renders `undefined` into the
// guide rather than throwing, so nothing else would catch a mismatch.
export const STATES = ['MOVING\nhold still', 'HOLDING', 'READY\nrelease now', 'RELEASED\nlet it settle', 'SETTLED\ntrial complete'];
export const CLASSES = ['moving', 'holding', 'ready', 'fired', 'settled'];

// The result table renders PARAM_FIELDS (imported from session-store.js) in
// that module's order -- exactly the field names PtParams' JSON serialiser
// emits (mobile-imu-core's params_json.rs), so the table always shows all 20.
// Several are only meaningful read together, and no clinical prioritisation
// has been established for this app (task-6 dispatch, requirement 4).
//
// This used to be a hand-maintained `PARAM_ORDER` copy of that same list,
// pinned to nothing. session-store.js is already the single definition (it is
// what makeTrialRecord persists and what export.js writes into the manifest),
// and this module already imports from it, so a second copy could only ever
// drift -- silently dropping a new param from the on-screen table while the
// stored and exported records carried it.

// Pure reducer over the onResult/onError message stream for ONE trial --
// exported so the fault-latch behaviour below can be driven by plain
// objects under `node --test` with no DOM, the same split `worker.js` uses
// for `createWorkerHandler` and `capture.js` uses for `encodeSample`.
//
// Why a latch is needed at all: `onError`'s call to `session.stop()` posts
// a second `{type:'finish'}` to the worker. `WasmSession::finish` is
// idempotent, so that second `finish` succeeds and the worker replies with
// a real `result` or `'unscorable'` one tick later. Read literally, that
// reply would silently overwrite the fault just shown with what looks like
// a completed trial -- exactly the failure mode the "not validated" banner
// exists to prevent (fix-round-1 finding). `'unscorable'` is a legitimate
// clinical outcome, not a fault, so it must never itself set the latch --
// but once a genuine fault HAS latched, nothing after it for that trial
// (a real result or an 'unscorable' bounce alike) may display.
//
// `latched`: whether a genuine fault has already been shown this trial.
// `event`: `{type:'result', params}` or `{type:'error', reason}`.
// Returns `{latched, action}`, where `action` is `null` (ignore -- a fault
// already latched) or `{kind:'result'|'unscorable'|'fault', ...}` for the
// caller to render.
export function nextOutcome(latched, event) {
  if (latched) return { latched: true, action: null };
  if (event.type === 'result') {
    const action = { kind: 'result', params: event.params };
    // Only set when the caller actually passed one, so a test (or any
    // caller) that builds a bare `{type:'result', params}` event -- the
    // shape worker.js's `finish` message kept working -- gets back exactly
    // `{kind:'result', params}`, with no stray `trajectory: undefined` /
    // `ptScore: undefined` key.
    if ('trajectory' in event) action.trajectory = event.trajectory;
    if ('ptScore' in event) action.ptScore = event.ptScore;
    // The analysis-convention pair rides alongside, same only-when-present rule.
    if ('paramsDetrended' in event) action.paramsDetrended = event.paramsDetrended;
    if ('ptScoreDetrended' in event) action.ptScoreDetrended = event.ptScoreDetrended;
    if ('detrendedRefusal' in event) action.detrendedRefusal = event.detrendedRefusal;
    if ('scoringQuality' in event) action.scoringQuality = event.scoringQuality;
    if ('scoringQualityDetrended' in event) action.scoringQualityDetrended = event.scoringQualityDetrended;
    if ('lateralMotion' in event) action.lateralMotion = event.lateralMotion;
    if ('lateralSwing' in event) action.lateralSwing = event.lateralSwing;
    if ('axisFit' in event) action.axisFit = event.axisFit;
    if ('provenance' in event) action.provenance = event.provenance;
    return { latched: false, action };
  }
  if (event.reason === 'unscorable') {
    return { latched: false, action: { kind: 'unscorable' } };
  }
  return { latched: true, action: { kind: 'fault', reason: event.reason } };
}

// Pure: decides which session a fresh page load should continue recording
// into, given every session already on file for this patient. `sessions` is
// whatever `getAll(db, STORES.sessions, 'by_patient', patientId)` returns.
//
// An unexported session (`exported_at == null`) is still "open" -- a reload
// mid-session (tab crash, accidental refresh, iOS evicting a backgrounded
// tab) must resume it rather than starting a new one, or the trials already
// recorded into it become invisible to the export flow even though they are
// still sitting in IndexedDB under a session id nothing on screen references
// any more. Exported-and-closed sessions are filtered out on purpose: once a
// session's data has left the device, its slot is done, and closing it
// (task-6 dispatch) simply forgets it so the next trial starts a new one --
// see the close-session handler below, which relies on exactly this
// filtering to "close" a session without ever touching its stored record.
//
// DESIGN DECISION, not an implementation detail: this filter is the ENTIRE
// mechanism behind "Close session". Nothing is ever written to mark a
// session closed -- `exported_at` already means "safe to leave behind," and
// filtering on it does double duty as the close flag. The direct
// consequence: an exported-but-never-explicitly-closed session (the operator
// tapped Export but the tab was killed before they tapped Close) is
// INDISTINGUISHABLE, on the next load, from one that was properly closed --
// both are just "an exported session for this patient" and both get
// filtered out identically. `close-session`'s click handler is therefore a
// pure in-memory reset; it performs no IndexedDB write of its own. If a
// future unit needs a real closed/not-closed distinction (e.g. to list past
// sessions), this filter is not enough on its own and a dedicated
// `closed_at` field should be added instead of overloading `exported_at`.
//
// If more than one open session exists (should not happen through this UI,
// but a future participant picker or a manual DB edit could produce it), the
// most recently created one wins -- an operator mid-visit wants the session
// they were just working in, not an old abandoned one.
export function resumeOrCreateSession(sessions, patientId) {
  const open = (sessions || [])
    .filter((s) => s.patient_id === patientId && s.exported_at == null)
    .sort((a, b) => b.timestamp - a.timestamp)[0];
  return open || makeSessionRecord({ patientId });
}

// Pure: what the export-lock UI should show for a given session and how
// many trials it holds. Extracted from the DOM-binding `refreshExportLock`
// below so the decision itself -- not just the two-line el().disabled
// plumbing -- can be driven with plain objects under `node --test` (per
// task-6 dispatch's testing note: this project has repeatedly found
// untested browser-only decision logic to be where silent errors live).
//
// `trialCount` is folded in deliberately, beyond what `canCloseSession`
// alone considers: a brand-new session with zero trials is technically
// "not closable" by `canCloseSession` (its `exported_at` is null), but
// warning an operator who hasn't recorded anything yet that they have
// "unexported trials" is actively misleading. The warning should appear
// only once there is something on the session that could actually be lost.
export function sessionLockState(session, trialCount, storedCount = trialCount) {
  // `storedCount` is every trial on the session, excluded ones included;
  // `trialCount` counts only the active ones. They differ the moment a
  // clinician excludes something, and the difference matters: excluding
  // ALL of a session's trials used to drive trialCount to 0, which took
  // this early return and left Close Session disabled FOREVER -- the
  // session still held unexported data, `canCloseSession` still wanted
  // `exported_at`, and no amount of re-exporting could reach it. The gate
  // is 'is there anything here at all', which is the stored count.
  if (!session || !storedCount) return { closable: false, warningVisible: false };
  const closable = canCloseSession(session);
  return { closable, warningVisible: !closable };
}

// Pure: the FULL session-bar UI state, busy-lock included. `sessionLockState`
// above answers only "what does this session/trial-count imply"; this answers
// "what should the two buttons actually be right now", which additionally
// depends on whether any entry point is mid-mutation.
//
// Extracted from the DOM-binding `refreshExportLock` below because the busy
// branch is a wedge hazard, not just a nicety: `busyCount` is a reference
// count that three independent entry points increment and decrement, and a
// single missed decrement (see onResult's chain below, and capture.js's
// `neverStartedHandle`) leaves it permanently above zero -- at which point
// BOTH buttons are disabled forever with no recovery short of a page reload,
// and in particular the session can no longer be exported at all. The
// exported files are the archive of record, so "export is unreachable" is the
// most expensive UI state on this branch. Pinning it as a predicate is what
// lets a test state that property directly rather than infer it from
// el().disabled plumbing.
//
// A negative count is treated as busy rather than normalised to zero: it can
// only mean the increment/decrement pairing is broken, and erring toward
// "locked" surfaces the bug instead of silently unlocking on it.
// The unexported-trials warning is deliberately NOT gated on busy: it states a
// fact about the session ("it holds data that has never left the device"),
// which an in-flight mutation does not change -- an export is not finished
// until markExported runs. Blanking it while busy would make it flicker off
// and back on around every trial save.
export function exportLockState({ busyCount = 0, session = null, trialCount = 0, storedCount = trialCount } = {}) {
  const { closable, warningVisible } = sessionLockState(session, trialCount, storedCount);
  const busy = busyCount !== 0;
  return { exportDisabled: busy, closeDisabled: busy || !closable, warningVisible };
}

// Pure: which capture handle the app should keep for export and persistence,
// given the one it already holds and the one the live `session` slot holds at
// the moment a terminal outcome (result or fault) arrives.
//
// This is the whole of fix C1, stated as a rule. The bug it replaces:
// `onResult` did an UNCONDITIONAL `exportSession = session`. On the normal
// completion path -- Start, hold, release, tap Stop -- the Stop handler runs
// `session.stop(); session = null;` synchronously, and the worker's `result`
// reply arrives a task later. So by the time `onResult` ran, `session` was
// already `null`, `exportSession` was overwritten with `null`, and the
// `if (capture)` guard below never fired. Nothing was ever persisted: no
// trial reached IndexedDB, the trial count stayed at 0, "Export session"
// always said "Nothing to export yet", the raw-log Export button silently did
// nothing -- and worst, a session exported earlier kept its `exported_at`, so
// Close stayed ENABLED while a scored, unpersisted trial existed. Since Stop
// is the only completion path, that was every trial.
//
// The rule: a live handle replaces whatever is held; `null` never does. A
// terminal outcome cannot un-know the trial that just finished.
export function retainExportHandle(held, active) {
  return active || held;
}

// Pure: the other half of the export gate, alongside session-store.js's
// markExported. This is the single rule that makes the gate mean anything --
// without it, a clinician exports once, records five more trials, and closes
// the session believing all of it was archived, when only the first trial
// ever left the device. `persistTrial` below calls this on every trial save;
// it is pulled out on its own so that one-line invariant can be pinned by a
// test independent of IndexedDB, the worker, or any other DOM-bound state.
//
// Rejects a null/undefined session explicitly rather than spreading it: a
// review finding (fix round 1) traced a real data-loss path back to exactly
// this -- `{...null}` silently produces `{}`, which drops `id` and turns a
// programming error (calling this after `currentSession` was cleared out
// from under an in-flight persist) into a key-less IndexedDB put() that
// fails with a misleading error, rather than a loud, attributable one here.
export function invalidateExport(session) {
  if (!session) throw new Error('invalidateExport requires a session, got ' + String(session));
  return { ...session, exported_at: null };
}

// Pure: the compare-and-swap check behind marking a session exported (fix
// round 2). `exported` is the snapshot taken when buildExportFiles ran --
// `{sessionId, trialIds}`. `live` is a fresh snapshot taken again
// immediately before the decision to call markExported: `live.sessionId` is
// whatever the app's live currentSession.id is AT THAT LATER MOMENT, and
// `live.trialIds` is a fresh read of `exported.sessionId`'s own trials (not
// live.sessionId's -- see the export-session handler, which is careful to
// re-query by the id captured at export time, not whatever session happens
// to be current later).
//
// Why this exists at all: `shareFiles` hands control to the OS share sheet,
// which is user-paced -- it can stay open for seconds to minutes, not the
// couple of IndexedDB transactions round 1 dealt with. `onResult` is a
// sensor-driven callback, not a click, so a trial can land via `persistTrial`
// at any point during that whole window regardless of what the session-bar
// buttons show -- disabling buttons (round 1's fix) cannot prevent this,
// because nothing here is gated behind a button. Calling `markExported` on
// a stale snapshot would mark data that never actually left the device as
// safely archived -- worse than round 1's finding, which merely orphaned an
// already-saved trial: this one unlocks Close on a session whose only copy
// of new data is still sitting in storage the platform may evict.
//
// Both a changed trial set AND a swapped-out session fail the check, and
// either failure means the same thing to the caller: don't mark exported,
// tell the clinician to export again. Erring toward "export again" costs a
// few seconds; erring the other way costs a trial.
const ZONE_LABEL = {
  healthy: 'healthy range',
  borderline: 'borderline',
  impaired: 'impaired range',
  unknown: 'zone unknown',
};

// Zone classification is SUPPRESSED. The score and its breakdown are still
// shown -- they are the raw measurement and remain useful for judging capture
// quality -- but the healthy/borderline/impaired VERDICT is withheld, because
// a per-trial verdict is exactly what this instrument cannot currently support.
//
// The reason, stated carefully, because an earlier version of this comment got
// it wrong. It claimed the control cohort scored WORSE than the MS cohort
// (1.668 vs 0.626) and blamed three compromised control participants. That was
// true of the tree on 2026-08-28 and is NOT true now: commits 9abe37c
// (recovering trials Motive had exported in local rigid-body
// coordinates) and a658c3f (estimating drift from the settled tail) removed
// the inversion. Recomputed at this commit the controls score 0.155 against
// the MS cohort's 0.475 -- separated, and in the right direction. Anyone
// re-checking the old figure will not reproduce it; it has been superseded,
// not merely refined.
//
// Two reasons survive, and they are enough on their own:
//
// 1. HEALTHY_REF cannot be reproduced from its stated provenance. It is
//    annotated "control median n=4"; recomputing exactly
//    that gives area_ratio 0.1390 against the stated 0.0768 (81% off),
//    omega_min_n 31% off, N 14% off, phi_max_ratio 11% off -- only R2n and f
//    land within 5%. No script deriving it exists in any commit. So nobody can
//    say what population the bands actually encode.
//
// 2. Leave-one-participant-out AUC is 0.21 -- below chance (see
//    mobile-imu-core/src/pt_score.rs). Group medians separating does NOT
//    license classifying an individual trial, and a band is an individual
//    classification. This is the decisive one: it would hold even if the
//    reference were perfectly reproducible.
//
// A wrong band is worse than no band -- "impaired" reads as a finding, and a
// "(provisional)" suffix does not undo that.
//
// Re-enable by flipping this to true, once HEALTHY_REF has a reproducible
// derivation AND per-trial discrimination beats chance.
const ZONE_CLASSIFICATION_CALIBRATED = false;

const ZONE_UNCALIBRATED_LABEL = 'not classified';
// Shown beside the chip (and as its tooltip): a bare "NOT CLASSIFIED" reads as
// a failure in a demo, when it is a deliberate gate.
export const ZONE_UNCALIBRATED_NOTE = 'zones not yet calibrated';

// What the score header is called. A captured trial's header is the live
// pass's score; a reopened trial's is recomputed from the stored record, which
// is a different convention (score-convention.js), so it is not called a
// real-time estimate.
export const LIVE_SCORE_LABEL = 'Real-time estimate';
export const STORED_SCORE_LABEL = 'Stored record (score recomputed)';

// How long a tapped stored trial waits for the wasm before it is shown
// without a score. The load is a fetch, and a fetch can stall.
export const WASM_WAIT_MS = 4000;

// Plain-English names for the scored parameters, for the unmeasured notice.
// The raw keys are what the breakdown table shows; this is what a clinician
// reads in a sentence.
const PARAM_PLAIN_NAME = {
  r2n: 'first-swing return (R2n)',
  n: 'number of swings (N)',
  phi_max_ratio: 'second-swing size (phi_max_ratio)',
  omega_max_n: 'peak speed (omega_max_n)',
  omega_min_n: 'slowest speed (omega_min_n)',
  f: 'swing frequency (f)',
  area_ratio: 'swing symmetry (area_ratio)',
};

// What to say when some parameters were never measurable. `unmeasured` is the
// list mobile-imu-core puts on the ptScore payload (pt_score.rs's
// `unmeasured_params`), in _PARAM_KEYS order.
//
// This exists because the arithmetic is actively misleading without it. An
// unmeasured parameter sits at 0.0, and the score penalises `r2n`,
// `phi_max_ratio` and `n` for being BELOW the healthy
// reference -- so a value that is 0.0 because nothing could be computed
// contributes the largest penalty that parameter can produce, a full share of
// the scale each. The score therefore reads MORE impaired the less was
// measurable, which is backwards, and nothing on screen said so.
//
// Deliberately not phrased as a capture failure. A limb with high tone drops
// and does not swing back; that is the finding, not a mistake, and the trial
// is kept and scored. The trial worth retaking is the one where the leg never
// moved, and that never reaches here -- it is rejected in compute_pt_params.
// The scorer's refusal, from mobile-imu-core's refusal_reason() -- the
// excursion gate, or (since 2026-10-26) the oscillation gate, which catches a
// limb that drops and holds without swinging. The JSON key is still
// `excursion_reason` because that name is on the wire; this renderer shows
// whichever message came back. A port of
// pendulastic_pt_score.excursion_ok / oscillation_ok / mas_estimate. Distinct from
// unmeasuredNotice: that one QUALIFIES the number, this one says the swing
// cannot support reading a band off it at all -- too collapsed to be
// interpretable, or arithmetically impossible.
//
// Shown regardless of whether zone classification is enabled. The zone
// suppression is about the REFERENCE being unreproducible; this is about the
// MEASUREMENT, and it stays true whatever happens to HEALTHY_REF.
export function excursionNotice(reason) {
  if (typeof reason !== 'string' || reason.trim() === '') return null;
  return { text: refusalText(reason), impossible: /^Impossible excursion/.test(reason) };
}

// What the screen says about a refused trial. The core's own message is
// written around the five-term score, which is no longer displayed, and uses
// grading language the app must not show. The measured angle and the limit
// are read out of it; the rest is reworded. The full message still travels in
// the stored record and the export.
export function refusalText(reason) {
  const lead = "Left out of this leg's score: ";
  const moved = /moved (-?[\d.]+) deg/.exec(reason);
  const limit = /the ([\d.]+) deg (floor|ceiling)/.exec(reason);
  const deg = moved ? `${moved[1]}°` : 'an angle';
  if (/^Impossible excursion/.test(reason)) {
    return `${lead}the recorded release angle is ${deg}${limit ? `, above the ${limit[1]}° limit` : ''}. `
      + 'A knee cannot do that, so the tracking failed on this trial. Check the phone mounting and repeat.';
  }
  if (/^Insufficient excursion/.test(reason)) {
    return `${lead}the leg moved ${deg}${limit ? `, below the ${limit[1]}° the app needs` : ''}. `
      + 'Repeat the trial and check positioning, release and phone placement.';
  }
  if (/^No measurable oscillation/.test(reason)) {
    return `${lead}the leg moved ${deg} and stopped without swinging back, so there is no swing to measure. `
      + 'Record it as a drop and hold, and note the angle.';
  }
  return `${lead}the swing did not pass the app's checks.`;
}

// `nScored` is the score's own divisor (the ptScore payload's `n_scored`):
// each unmeasured term can cost at most 1/nScored of the scale. Read from the
// score rather than hard-coded, so a change to the canonical set (7 terms, then
// 6, then 5 on 2026-11-16) cannot leave this sentence quoting a stale share.
// Falls back to the canonical count when a payload predates the field.
const CANONICAL_TERM_COUNT = 5;

export function unmeasuredNotice(unmeasured, nScored) {
  if (!Array.isArray(unmeasured) || unmeasured.length === 0) return null;
  const divisor = Number.isInteger(nScored) && nScored > 0 ? nScored : CANONICAL_TERM_COUNT;
  const names = unmeasured.map((k) => PARAM_PLAIN_NAME[k] || k);
  const list = names.length === 1
    ? names[0]
    : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;
  const noReturn = unmeasured.includes('r2n') && unmeasured.includes('phi_max_ratio');
  return {
    count: unmeasured.length,
    text: `${list} could not be measured in this trial`
      + (noReturn ? ' — the leg did not swing back past neutral' : '')
      + `. ${unmeasured.length === 1 ? 'It counts' : 'They count'} as fully impaired`
      + ' in the score below, so the score overstates impairment by up to '
      + `${(Math.min(unmeasured.length / divisor, 1) * 100).toFixed(0)}% of the scale.`,
  };
}

// The zone decision, split out from rendering so it is testable without a DOM
// (same split as nextOutcome above). Returns what the badge should say and the
// class it carries -- never the raw zone while uncalibrated.
export function zoneDisplay(zone, calibrated = ZONE_CLASSIFICATION_CALIBRATED) {
  if (!calibrated) {
    return { text: ZONE_UNCALIBRATED_LABEL, className: 'zone-uncalibrated', note: ZONE_UNCALIBRATED_NOTE };
  }
  const key = typeof zone === 'string' && zone in ZONE_LABEL ? zone : 'unknown';
  return { text: ZONE_LABEL[key], className: `zone-${key}` };
}

export function canMarkExported(exported, live) {
  if (!exported || !live) return false;
  if (exported.sessionId !== live.sessionId) return false;
  if (exported.trialIds.length !== live.trialIds.length) return false;
  const a = [...exported.trialIds].sort();
  const b = [...live.trialIds].sort();
  if (!a.every((id, i) => id === b[i])) return false;
  // Same trials is not the same BUNDLE. Excluding one rewrites what the
  // manifest says about it, so a bundle built before the exclusion no
  // longer matches the device and must not be stamped as exported.
  const ea = [...(exported.excluded || [])].sort();
  const eb = [...(live.excluded || [])].sort();
  if (ea.length !== eb.length) return false;
  return ea.every((id, i) => id === eb[i]);
}

// Renders a single scored value. quality_warn/phi_negated are booleans,
// spasticity_type is a string, and any of the numeric fields may arrive as
// JSON null -- a non-finite f64 serialises to null rather than dropping the
// whole trial (mobile-imu-core's params_json.rs, Ruling H). None of those
// should be forced through toFixed.
function formatValue(v) {
  if (v === null || v === undefined) return '—';
  if (typeof v === 'number') return v.toFixed(4);
  return String(v);
}

// Everything below touches the DOM, so it is guarded to run only in a real
// browser: importing this module (e.g. from webapp-lateral/tests/app.test.js, to
// reach the pure `nextOutcome` above) must not throw under `node --test`,
// which has no `document`.
if (typeof document !== 'undefined') {
  // Warns -- never blocks -- when the app runs in a browser tab rather than
  // from the Home Screen icon, where Safari's 7-day eviction can erase
  // unexported trials. It used to hide Start until installed; recording is
  // now never gated (user decision, 2026-10-27). See install-gate.js's doc
  // comment for why both `matchMedia` and `navigator.standalone` are checked.
  const gateState = installState({
    matchMedia: window.matchMedia.bind(window),
    navigatorStandalone: window.navigator.standalone,
    userAgent: navigator.userAgent,
    hasServiceWorker: 'serviceWorker' in navigator,
  });
  if (gateState !== 'standalone') {
    el('install-how').textContent = gateState === 'unsupported-browser'
      ? 'This browser cannot run Pendulastic Lateral offline. Use Safari on iOS or Chrome on Android.'
      : installInstructions(navigator.userAgent);
    el('install-gate').hidden = false;
  }

  // ---- View routing -------------------------------------------------------
  const router = createRouter({
    onShow: (name) => {
      for (const v of VIEWS) {
        el(`view-${v}`).classList.toggle('active', v === name);
      }
      // A view switch scrolls to the top: the banner is sticky, but a page
      // scrolled halfway down the previous view otherwise opens the new one
      // mid-content.
      window.scrollTo(0, 0);
    },
  });

  router.register('home', createHomeView({ el }));

  // Spec 7.1: without this a tester cannot tell which build a phone is running.
  // Set once at startup rather than on view entry -- it never changes for the
  // life of the page, and a value that is absent when the session view is
  // first opened would be indistinguishable from a stale one.
  el('build-info').textContent = buildInfoText({
    buildId: BUILD_ID,
    algorithmVersion: ALGORITHM_VERSION,
  });

  // One delegated listener rather than a listener per control: Task 9's trial
  // rows and Task 10's form are rendered after this runs, and a per-element
  // binding would miss every one of them.
  document.addEventListener('click', (e) => {
    const nav = e.target.closest?.('[data-nav]');
    if (!nav) return;
    const result = router.navigate(nav.dataset.nav, navParams(nav.dataset.nav));
    const blocked = el('nav-blocked');
    if (result.kind === 'blocked') {
      blocked.textContent = result.reason;
      blocked.hidden = false;
    } else {
      blocked.hidden = true;
    }
  });

  // Assembled here rather than inside each view so a view module never needs
  // a reference to the session bookkeeping this file owns.
  function navParams(name) {
    if (name === 'home') {
      return {
        participantLabel: currentPatient?.clinic_patient_id ?? '',
        side: currentSide,
        trialCount: currentTrialCount,
      storedCount: currentStoredCount,
        storedCount: currentStoredCount,
        storedCount: currentStoredCount,
      };
    }
    return {};
  }

  // ---- Local persistence + export lock (task-6) --------------------------
  // A scored trial is worthless the moment it is forgotten, and IndexedDB is
  // a volatile cache the platform may erase -- see db.js's and
  // session-store.js's doc comments. Everything below makes each trial
  // durable to that cache immediately, and refuses to let a session close
  // until its data has actually left the device via export.js.
  let db = null;
  let currentSession = null;
  // Kept in memory alongside `currentSession` purely so `sessionLockState`
  // can tell "a fresh session with nothing recorded yet" apart from "a
  // session with unexported data" without an extra IndexedDB round trip on
  // every render (see that function's doc comment for why the distinction
  // matters).
  let currentTrialCount = 0;
  let currentStoredCount = 0;
  // Set by Task 8's session view; read here only to label the home tiles.
  let currentPatient = null;
  let currentSide = null;
  // Memoises the one-time-per-session init below so every call site
  // (persistTrial, the two session-bar buttons) can simply `await` it
  // instead of racing each other to create a duplicate session record.
  // Reset to null by the close-session handler so the NEXT await forces a
  // fresh resumeOrCreateSession() pass, which is also what makes "close"
  // work without ever mutating the closed session's own record.
  let sessionReadyPromise = null;
  // A reference count, not a boolean, over "something is currently deciding
  // to mutate session state" -- `onResult`, the export-session click handler,
  // and the close-session click handler each increment it before their own
  // first `await` and decrement it in a `finally`. (Close-session and
  // onResult increment as their very first synchronous statement;
  // export-session clears `session-status` first, which touches no session
  // state and cannot yield -- the property that matters is only that the
  // increment happens before anything that can yield, not that it is
  // literally line one.) Started life in fix round 1 as a boolean
  // scoped only to persistTrial's own two writes; fix round 3 widened both
  // what touches it and when, and made it a count rather than a flag --
  // see below for why a plain boolean is not enough once more than one
  // entry point can be "busy" at once.
  //
  // Round 1's placement -- setting a flag at the top of persistTrial, after
  // its first `await ensureSessionReady()` -- left a gap open at the actual
  // decision point: `onResult` chooses to persist a trial (starting the
  // `capture.exportJsonl().then(persistTrial)` chain) BEFORE persistTrial
  // itself ever runs a single line. In that gap, if the session was already
  // exported, Close still read as enabled; a tap there nulled
  // `currentSession` out from under the persist about to start, and
  // `persistTrial` crashed reading `.id` off `null` before ever calling
  // `makeTrialRecord` or `put()` -- the trial was gone, not merely orphaned
  // (worse than round 1's own finding, which at least left the trial
  // sitting in `STORES.trials`). Fixed by incrementing in `onResult` itself,
  // synchronously, before the `exportJsonl()` chain starts -- see that
  // decision point below.
  //
  // The same reasoning applies to export-session and close-session: each
  // one decides to mutate `currentSession` (export-session via
  // markExported+put, close-session by nulling it and re-initialising), so
  // each now increments this as its own first synchronous statement.
  //
  // Why a COUNT: `onResult` can fire -- a trial can land -- at any moment,
  // including while export-session or close-session is already mid-flight
  // (nothing here blocks starting a new trial while the share sheet from a
  // previous export is still open). A plain boolean shared by three
  // independent entry points breaks the instant two of them overlap:
  // whichever one finishes FIRST sets it back to `false` in its own
  // `finally`, re-enabling both buttons while the OTHER one is still
  // running -- reopening the exact button-reentrancy window this exists to
  // close, just one layer up. A count fixes that: the buttons only
  // re-enable once every in-flight entry point has decremented back to
  // zero. (persistTrial running concurrently with an in-flight export is
  // still safe on its own terms even before this -- round 2's
  // canMarkExported re-verifies live state and would simply ask for a
  // re-export -- but the button-reentrancy risk this section exists for is
  // independent of that and needed the count regardless.)
  let sessionBusyCount = 0;

  // Was: a hardcoded synthetic participant every device shared. Now the
  // active participant is whatever the session view last stored, resolved
  // through `settings` so it survives a reload and an app relaunch.
  // Thin plumbing: the rule itself lives in resolveActivePatient, where it is
  // tested against plain objects.
  async function ensurePatient() {
    return resolveActivePatient({
      activeSetting: await getOne(db, STORES.settings, SETTING_KEYS.activePatient),
      patients: await getAll(db, STORES.patients),
    });
  }

  async function initSession() {
    db ??= await openDb(indexedDB);
    currentPatient = await ensurePatient();
    const stored = await getOne(db, STORES.settings, SETTING_KEYS.side);
    currentSide = stored?.value ?? null;
    // No participant is a legitimate first-run state, not an error. Leaving
    // currentSession null keeps both session buttons disabled through
    // exportLockState's existing `session: null` branch -- no new lock
    // condition is introduced, so the export gate's reasoning is unchanged.
    if (!currentPatient) {
      currentSession = null;
      currentTrialCount = 0;
      refreshExportLock();
      return;
    }
    const sessions = await getAll(db, STORES.sessions, 'by_patient', currentPatient.id);
    currentSession = resumeOrCreateSession(sessions, currentPatient.id);
    await put(db, STORES.sessions, currentSession); // no-op if resumed and already stored; creates it otherwise
    const trials = await getAll(db, STORES.trials, 'by_session', currentSession.id);
    // Excluded trials do not count toward the export gate. They are
    // still stored and still export -- they just stop standing in for a
    // capture the clinician has said was no good.
    currentTrialCount = activeTrials(trials).length;
    currentStoredCount = trials.length;
    refreshExportLock();
  }

  function ensureSessionReady() {
    sessionReadyPromise ??= initSession();
    return sessionReadyPromise;
  }

  // Fired at load time rather than lazily on the first trial: initialising
  // early means a slow first IndexedDB open does not add latency to the
  // moment a trial finishes and needs to be saved, and a failure here (e.g.
  // IndexedDB unavailable) is surfaced immediately rather than silently at
  // the worst possible time.
  // Routing waits on session init because `currentPatient` is not known until
  // it resolves. `initialView` returning 'home' is a no-op -- the markup
  // already has #view-home active -- so the only observable effect is landing
  // on selection when nothing is set.
  ensureSessionReady()
    .then(() => {
      router.navigate(initialView({ patient: currentPatient }));
    })
    .catch((err) => {
      console.error('session init failed', err);
      el('session-status').textContent =
        `Could not open local storage: ${err instanceof Error ? err.message : String(err)}. Trials will not be saved.`;
    });

  // Pure plumbing over `exportLockState` -- the decision itself (including
  // "while ANY entry point is mid-mutation, both buttons are locked
  // regardless of what currentSession/currentTrialCount say") lives up there
  // where it can be tested without a DOM. See `sessionBusyCount`'s doc
  // comment above for the races the busy branch closes and why it is a count
  // rather than a flag.
  function refreshExportLock() {
    const { exportDisabled, closeDisabled, warningVisible } = exportLockState({
      busyCount: sessionBusyCount,
      session: currentSession,
      trialCount: currentTrialCount,
    });
    el('export-session').disabled = exportDisabled;
    el('close-session').disabled = closeDisabled;
    el('export-warning').hidden = !warningVisible;
  }

  // `trajectory` here is the plain object worker.js's `result` message
  // carries (the same one drawWaveform renders) -- see session-store.js's
  // updated doc comment on makeTrialRecord for its exact shape.
  // Does NOT touch sessionBusyCount itself (fix round 3): the caller
  // (onResult) increments once, synchronously, before the async chain that
  // leads here even starts, and decrements exactly once via a `.finally()`
  // on that WHOLE chain -- see onResult's doc comment below for why the
  // increment/decrement live entirely on the caller's side rather than
  // split between here and there. persistTrial is only ever invoked from
  // that one call site.
  async function persistTrial(params, trajectory, rawJsonl, ptScore,
                              paramsDetrended, ptScoreDetrended, lateralMotion,
                              detrendedRefusal, scoringQuality, scoringQualityDetrended,
                              provenance = null, axisFit = undefined, lateralSwing = undefined) {
    // The STORED record uses the analysis convention (detrend=true) so it
    // agrees with the cohort reports it will be compared against; the live
    // screen keeps the capture app's convention. Which one produced a stored
    // record is recorded rather than left to be inferred: the two disagree on
    // the MAS grade for 63 of 197 real trials, so a number without its
    // convention attached is not interpretable later. Falls back to the live
    // pair when the analysis pair is unavailable (an older cached wasm), and
    // says so in the same field rather than storing one convention under the
    // other's name.
    const useDetrended = paramsDetrended != null;
    const storedParams = useDetrended ? paramsDetrended : params;
    const storedScore = useDetrended ? ptScoreDetrended : ptScore;
    await ensureSessionReady();
    const record = makeTrialRecord({
      sessionId: currentSession.id,
      side: currentSide,
      // Marked on the trial itself rather than re-derived from the
      // participant row, because an exported bundle is read without it.
      quickTest: isQuickTest(currentPatient),
      // How much settled tail this trial actually has. neutral_deg is the
      // tail median and every angle is expressed relative to it, so this is
      // a property of the measurement, not of the workflow. Read from the
      // values endTrial captured, because `session` was nulled synchronously
      // before this result arrived.
      captureQuality: captureQualityOf({
        settleS: lastSettleS,
        settleTargetS: SETTLE_TARGET_S,
        endedManually: lastEndedManually,
      }),
      unmeasured: (storedScore && storedScore.unmeasured) || [],
      driftCorrection: useDetrended ? 'analysis' : 'live',
      // When the record fell back to the live pair, why: the core's code
      // (e.g. 'insufficient_samples'), or 'not_available' for a cached wasm
      // that predates the analysis convention. null when the analysis pair
      // was stored.
      analysisRefusal: useDetrended ? null : (detrendedRefusal ?? 'not_available'),
      // How the STORED params were reached: which drift correction, any
      // correction dropped, and the quality flags. null = not reported (an
      // older wasm), never "no flags".
      scoringQuality: (useDetrended ? scoringQualityDetrended : scoringQuality) ?? null,
      // null means NOT MEASURED and is stored as such -- see makeTrialRecord.
      lateralMotion: lateralMotion ?? null,
      // The eighth parameter (Pendulastic Lateral). null = not measured;
      // undefined (a wasm without the export) is stored as absent.
      lateralSwing,
      // The axis fit's report and flags; undefined (an older wasm) is stored
      // as absent, not as "no flags" -- see makeTrialRecord.
      axisFit,
      // Which formula and replay footing scored this trial, read from the
      // wasm (worker.js scoringProvenance). The trends view breaks a series
      // where the footing changes (crate 0.4.0, owner decision Q2).
      scoreFormulaId: provenance?.scoreFormulaId ?? null,
      scoringFooting: provenance?.scoringFooting ?? null,
      params: storedParams,
      trajectory,
      rawJsonl,
      // NOT BUILD_ID: that is the offline shell's cache key and now changes
      // whenever any CSS/JS file changes, which has nothing to do with the
      // maths that produced these params. ALGORITHM_VERSION tracks the wasm
      // alone and is resolvable back to a source revision -- see
      // scripts/build-wasm.mjs.
      algorithmVersion: ALGORITHM_VERSION,
    });
    await put(db, STORES.trials, record);
    currentTrialCount += 1;
    currentStoredCount += 1;
    // A newly recorded trial invalidates any earlier export: the session
    // now holds data that has never left the device. See invalidateExport's
    // doc comment above for why this one line is the whole point of the
    // gate.
    currentSession = invalidateExport(currentSession);
    await put(db, STORES.sessions, currentSession);
  }

  el('export-session').addEventListener('click', async () => {
    el('session-status').textContent = '';
    // Incremented synchronously, before the first await (fix round 3): this
    // handler decides to mutate `currentSession` (via markExported+put) the
    // instant it is invoked, same reasoning as onResult below. Without this,
    // Close could still read as enabled for the whole span this handler
    // runs -- including the user-paced `await shareFiles(files)` -- and a
    // tap there could null or swap `currentSession` out from under this
    // handler's later reads of it. Round 2's canMarkExported already
    // catches a trial-set or session-id mismatch by the time this handler
    // reaches its CAS check, but a `currentSession` that had gone all the
    // way to `null` by then (rather than just a different session) would
    // throw on `currentSession.id` before the check even runs. Locking both
    // buttons here prevents close-session's click from ever firing in the
    // first place while this is in flight. A single try/finally is enough
    // here (no nested async chain the way onResult has), so one increment
    // paired with one decrement in `finally` cannot double-count.
    sessionBusyCount++;
    refreshExportLock();
    try {
      await ensureSessionReady();
      const sessionIdAtExport = currentSession.id;
      const trials = await getAll(db, STORES.trials, 'by_session', sessionIdAtExport);
      const patients = await getAll(db, STORES.patients);
      const patient = patients.find((p) => p.id === currentSession.patient_id);
      const masRecords = currentPatient
        ? await getAll(db, STORES.mas, 'by_patient', currentPatient.id)
        : [];
      const files = buildExportFiles({ session: currentSession, patient, trials, masRecords });
      // Belt-and-suspenders with shareFiles' own guard (task-6 dispatch,
      // correction 3): a session with no trials must never reach the share
      // sheet, and must never be marked exported.
      if (files.length === 0) {
        el('session-status').textContent = 'Nothing to export yet -- record a trial first.';
        return;
      }
      // `excluded` rides along because the bundle's CONTENT depends on it:
      // an exclusion changes neither the session id nor the trial ids, so a
      // CAS on those alone happily stamped exported_at over a bundle built
      // BEFORE the exclusion -- reporting "exported" for a file on disk that
      // does not carry it. The Trials view is not busy-locked, so a
      // clinician can exclude while the share sheet is still open.
      const exportedSnapshot = {
        sessionId: sessionIdAtExport,
        trialIds: trials.map((t) => t.id),
        excluded: trials.filter((t) => t.excluded_at != null).map((t) => t.id),
      };

      await shareFiles(files); // user-paced -- the share sheet can stay open for a long time

      // Compare-and-swap (fix round 2): re-read as late as possible,
      // immediately before the decision, so the still-unavoidable final gap
      // (this read plus one put()) is as narrow as it can be made without an
      // atomic transaction spanning both. That gap is a KNOWN, ACCEPTED
      // residual: closing it fully needs a single IndexedDB transaction that
      // reads and conditionally writes atomically, which db.js does not
      // expose, and reopening that reviewed module is out of scope here
      // (fix round 2 dispatch). Left as documented, not silent.
      // See canMarkExported's doc comment for why this check exists at all.
      //
      // *** DO NOT INTRODUCE AN `await` BETWEEN THE RE-READ BELOW AND THE
      // *** `put()` THAT MARKS THE SESSION EXPORTED.
      //
      // That absence is the ENTIRE reason the residual gap is safe, and it is
      // invisible: once `getAll` resolves, everything from the CAS check to
      // the `put()` runs in a single microtask continuation, so no other
      // IndexedDB event -- in particular a persistTrial write landing from
      // the sensor-driven onResult path -- can be delivered in between. Add
      // one `await` anywhere in that span (a status render, a second lookup,
      // an analytics call) and a trial CAN land after the check passes but
      // before the write, marking a session exported whose newest trial never
      // left the device. That is the exact failure canMarkExported exists to
      // prevent, silently reopened, with no test that would catch it. If you
      // genuinely need to await something here, do it BEFORE the re-read.
      const trialsNow = await getAll(db, STORES.trials, 'by_session', sessionIdAtExport);
      const liveSnapshot = {
        sessionId: currentSession.id,
        trialIds: trialsNow.map((t) => t.id),
        excluded: trialsNow.filter((t) => t.excluded_at != null).map((t) => t.id),
      };
      if (!canMarkExported(exportedSnapshot, liveSnapshot)) {
        el('session-status').textContent =
          'A trial was recorded while exporting. This session has NOT been marked exported -- export again to include it.';
        return;
      }

      currentSession = markExported(currentSession);
      await put(db, STORES.sessions, currentSession);
      el('session-status').textContent = 'Session exported.';
    } catch (err) {
      el('session-status').textContent = `export failed: ${err instanceof Error ? err.message : String(err)}`;
    } finally {
      sessionBusyCount--;
      refreshExportLock();
    }
  });

  el('close-session').addEventListener('click', async () => {
    // Incremented synchronously, before the first await (fix round 3) -- same
    // reasoning as export-session above: this handler decides to null out
    // `currentSession` the instant it runs, and locking both buttons here
    // means neither a new export-session click nor a second close-session
    // click can start while this one -- including its own re-init at the
    // end -- is still in flight. Single try/finally, no nested async chain,
    // so one increment/one decrement cannot double-count here either.
    sessionBusyCount++;
    refreshExportLock();
    try {
      await ensureSessionReady();
      if (!canCloseSession(currentSession)) return; // the button is disabled for this case; guard it anyway
      // No IndexedDB write happens here, deliberately -- see
      // resumeOrCreateSession's doc comment above for why. The session
      // already carries the `exported_at` that makes it closable; "closing"
      // is just forgetting it locally and forcing the next
      // ensureSessionReady() to run resumeOrCreateSession() again, which
      // skips any session with a set `exported_at` and creates a fresh one.
      // This means an exported session that never had Close tapped on it is
      // indistinguishable from one that did -- accepted for this task,
      // called out explicitly rather than left implicit in the filter
      // predicate.
      currentSession = null;
      currentTrialCount = 0;
      sessionReadyPromise = null;
      // Written as an EXISTING row with a null value, not deleted: a deleted
      // row is indistinguishable from "never chosen", which on a
      // single-participant device would re-adopt the participant just closed
      // and the next launch would never prompt. See resolveActivePatient.
      //
      // The leg is cleared in BOTH places for the same reason the participant
      // is. Clearing only the in-memory copy would leave initSession restoring
      // the previous patient's leg from `settings` on the next launch, so a
      // freshly prompted participant would arrive with someone else's leg
      // already selected -- and the Start gate would happily pass.
      currentPatient = null;
      currentSide = null;
      await put(db, STORES.settings, { key: SETTING_KEYS.activePatient, value: null });
      await put(db, STORES.settings, { key: SETTING_KEYS.side, value: null });
      setResultVisible(false);
      el('waveform-wrap').hidden = true;
      el('pt-score').hidden = true;
      hideExportControls();
      el('session-status').textContent = 'Session closed.';
      await ensureSessionReady();
    } finally {
      sessionBusyCount--;
      refreshExportLock();
    }
  });

  let session = null;
  // Set once a genuine fault has been displayed for the CURRENT trial;
  // reset at the start of every new trial. See `nextOutcome` above.
  let faulted = false;
  // Kept so a viewport resize/orientation change can redraw the last
  // trajectory at the new canvas size instead of leaving a stretched bitmap
  // on screen until the next trial.
  let lastTrajectory = null;
  // Read by endTrial at the moment a trial finishes. Kept outside the session
  // handle because that handle is nulled synchronously on stop, before the
  // worker's result arrives -- the same trap the C1 comment describes.
  let latestSettleS = 0;
  let lastSettleS = 0;
  let lastEndedManually = true;
  // When the current trial entered Released, for the advisory alert only.
  // Cleared on every state that is not Released, so a second trial cannot
  // inherit the first one's clock.
  let releasedAt = null;
  // Completed seconds already beeped for the current hold or settle, so a
  // 50ms tick cannot re-fire one it has already played.
  let beepedSeconds = 0;
  // Previous state code, so hold and ready cues are EDGE-triggered. Without
  // it a 50ms tick would re-fire them for as long as the state persisted.
  let lastCode = -1;
  // Audio is additive: every cue has a visual counterpart, so a phone that
  // cannot play sound loses no information. Unlocked from the Start gesture
  // because iOS refuses to start an AudioContext outside one.
  const cues = createAudioCues();
  // The just-finished capture handle, kept alive for Export after `session`
  // itself is nulled below (onResult/onError null `session` unconditionally
  // -- that is what makes tapping Start immediately after a result safe).
  // `exportSession.exportJsonl()` still works after that: it is the same
  // object, its worker is never terminated, and `TrialSession::finish` takes
  // `&self`, so the wasm session's raw log survives scoring either way.
  let exportSession = null;

  // Raw-log export, KTD4: turns a captured trial into a laptop-replayable
  // file. This is the ONLY way an on-device trial can be diagnosed at all --
  // every prior analysis of the peak-at-release / missed-oscillation /
  // post-release-drift symptoms was done on simulated data because the real
  // capture could not leave the phone.
  function timestampedFilename() {
    const d = new Date();
    const p = (n) => String(n).padStart(2, '0');
    return `pendulastic-lateral-trial-${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}` +
      `-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}.jsonl`;
  }

  // The raw-log download uses export.js's `downloadViaAnchor` rather than a
  // local copy: this module had its own, correct except that it revoked the
  // object URL in the same synchronous tick as the click. Two
  // near-identical anchor helpers, one of them subtly wrong, is exactly how
  // the bug in export.js's copy survived -- there is now one.

  function showExportControls() {
    el('export-actions').hidden = false;
    // `showSaveFilePicker` does not exist in Safari; Web Share API Level 2
    // (`navigator.share({files})`) is the iOS mechanism, so it is the only
    // control offered unconditionally. `Send to laptop` only makes sense
    // when this very page was served by the dev server -- a production
    // deploy has no `/upload` endpoint to receive it.
    el('send-to-laptop').hidden = location.port !== '8900';
    el('export-status').textContent = '';
  }

  function hideExportControls() {
    el('export-actions').hidden = true;
    el('export-status').textContent = '';
  }

  el('export-btn').addEventListener('click', async () => {
    if (!exportSession) return;
    el('export-status').textContent = 'exporting…';
    try {
      const jsonl = await exportSession.exportJsonl();
      const filename = timestampedFilename();
      const blob = new Blob([jsonl], { type: 'application/x-ndjson' });

      let shared = false;
      if (typeof navigator.canShare === 'function') {
        const file = new File([blob], filename, { type: 'application/x-ndjson' });
        let shareable = false;
        try { shareable = navigator.canShare({ files: [file] }); } catch { shareable = false; }
        if (shareable) {
          try {
            await navigator.share({ files: [file] });
            shared = true;
          } catch (err) {
            // A user-cancelled share sheet is not a failure -- respect the
            // cancellation rather than surprising them with an immediate
            // download anyway. Any other share failure falls through to the
            // plain-anchor fallback below.
            if (err && err.name === 'AbortError') shared = true;
          }
        }
      }
      if (!shared) downloadViaAnchor({ text: jsonl, name: filename, type: 'application/x-ndjson' });
      el('export-status').textContent = `exported ${filename}`;
    } catch (err) {
      el('export-status').textContent = `export failed: ${err instanceof Error ? err.message : String(err)}`;
    }
  });

  el('send-to-laptop').addEventListener('click', async () => {
    if (!exportSession) return;
    el('export-status').textContent = 'sending…';
    try {
      const jsonl = await exportSession.exportJsonl();
      const filename = timestampedFilename();
      const res = await fetch(`/upload?filename=${encodeURIComponent(filename)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-ndjson' },
        body: jsonl,
      });
      if (!res.ok) throw new Error(`server returned ${res.status}`);
      el('export-status').textContent = `sent to laptop as ${filename}`;
    } catch (err) {
      el('export-status').textContent = `send failed: ${err instanceof Error ? err.message : String(err)}`;
    }
  });

  function resetToIdle() {
    el('start').hidden = false;
    el('stop').hidden = true;
    // The guidance belongs to the trial that just ended. Leaving a full bar
    // and a stale alert on screen would read as the state of the NEXT trial,
    // which has not started.
    el('guide-progress').hidden = true;
    el('guide-progress-label').hidden = true;
    el('guide-progress-fill').dataset.fraction = '0';
    el('guide-progress-fill').style.width = '0%';
    el('settle-alert').hidden = true;
    releasedAt = null;
  }

  // Draws `trajectory` (mobile-imu-core's finish_trajectory() payload, via
  // worker.js) onto the result canvas: the whole tick series -- pre-release
  // hold included -- angle (deg) against time (s), with the release point,
  // every accepted peak/trough, and the neutral line marked. This is the
  // waveform design spec §5 called for and the app never built: without it,
  // a scorer bug (e.g. finding a release but no return peak) is invisible --
  // the result screen showed 20 numbers and nothing an operator could check
  // them against.
  //
  // Plain canvas 2D, no charting library (binding constraint). Favours one
  // large, high-contrast plot over a dense one: this is read at arm's length
  // by someone who just performed the swing and wants to confirm the trace
  // matches it, not study it.
  // Extracted from onResult so the trials view can re-render a stored trial
  // through the SAME renderer the capture path uses. A second copy of this
  // table is exactly the kind of duplicate that drifts -- session-store.js's
  // PARAM_FIELDS note records what happened last time a param list was kept
  // in two places.
  // Capture quality, shown beside the params rather than among them: it
  // describes the RECORDING, not the limb. Hidden entirely when the trial
  // carries no lateral field at all (every trial recorded before this
  // existed), so old records do not sprout an empty row.
  // Item 8: measured value, the reference as a visible number, and the
  // signed distance. No colour and no in-range language -- see
  // reference-rows.js for why that is a deliberate refusal, not an omission.
  let healthyReference = null;

  // Fetched at most once per session. Requested from BOTH the live-result
  // path and the stored-trial path: opening Trials after a fresh load
  // never runs onResult, so gating the fetch on a capture left every
  // stored trial with no comparison at all. `pending` stops a null answer
  // (a wasm build without the export) from re-requesting on every trial.
  let referencePending = false;
  function ensureReference(then) {
    if (healthyReference !== null || referencePending) return;
    const capture = exportSession;
    if (!capture || typeof capture.requestReference !== 'function') return;
    referencePending = true;
    capture.requestReference()
      .then((ref) => { healthyReference = ref; then(); })
      .catch(() => {});
  }

  // One expandable row per metric: colour band for how far off it is, the
  // measurement, and on tap what the metric means, the reference and the
  // distance. Built with createElement rather than innerHTML -- these values
  // reach the DOM from a trial record.
  function renderMetricList(params, ptScore) {
    const host = el('metric-list');
    if (!host) return;
    // An unscored recording has no metrics to list. Hide the list rather than
    // letting metricRows read keys off null params.
    if (!params) { host.hidden = true; return; }
    ensureReference(() => renderMetricList(params, ptScore));
    const rows = metricRows(params, healthyReference, ptScore && ptScore.breakdown,
      ptScore && ptScore.n_scored);
    host.hidden = rows.length === 0;
    if (rows.length === 0) return;
    host.textContent = '';

    for (const r of rows) {
      const item = document.createElement('details');
      item.className = 'metric';

      const head = document.createElement('summary');
      head.className = 'metric-head';
      head.style.background = r.style.background;
      head.style.color = r.style.color;

      const name = document.createElement('span');
      name.className = 'metric-name';
      name.textContent = r.label;

      const value = document.createElement('span');
      value.className = 'metric-value';
      value.textContent = formatNumber(r.measured);

      // The words carry the same meaning as the colour, for glare and for
      // anyone who cannot separate red from green.
      const sev = document.createElement('span');
      sev.className = 'metric-sev';
      sev.textContent = r.style.label;

      head.append(name, value, sev);
      item.append(head);

      const body = document.createElement('div');
      body.className = 'metric-body';

      const what = document.createElement('p');
      what.className = 'metric-what';
      what.textContent = r.what;
      body.append(what);

      const dir = directionNote(r.key, r.reference);
      if (dir) {
        const d = document.createElement('p');
        d.className = 'metric-range';
        d.textContent = dir;
        body.append(d);
      }

      const dist = document.createElement('p');
      dist.className = 'metric-range';
      dist.textContent = `This trial: ${formatNumber(r.measured)} `
        + `(${formatDelta(r.delta)} from the reference).`;
      body.append(dist);

      item.append(body);
      host.append(item);
    }
  }
  function renderLateral(lateral, lateralSwing = undefined) {
    const node = el('lateral-note');
    if (node) {
      const text = lateralNote(lateral);
      node.hidden = text === null;
      node.textContent = text || '';
    }
    // The eighth parameter's value for this trial, beside the capture-quality
    // note it is not to be confused with.
    const swingNode = el('lateral-swing-note');
    if (swingNode) {
      const text = lateralSwingNote(lateralSwing);
      swingNode.hidden = text === null;
      swingNode.textContent = text || '';
    }
  }
  // The axis fit's flags, beside the out-of-plane note. Hidden when there is
  // no report or no flag; it never hides or changes a number.
  function renderAxisFit(axisFit) {
    const node = el('axis-fit-note');
    if (!node) return;
    const text = axisFitNote(axisFit);
    node.hidden = text === null;
    node.textContent = text || '';
  }
  // Which drift convention the numbers on screen are in: one line, set by
  // onResult (live) and by a reopened trial (its stored record). null hides it.
  function renderConvention(text) {
    const node = el('convention-note');
    if (!node) return;
    node.hidden = !text;
    node.textContent = text || '';
  }
  // The raw-parameter table lives inside a <details> that is closed by
  // default; both are shown and hidden together, and every new trial starts
  // with the disclosure closed again.
  function setResultVisible(visible) {
    // The two capture-quality notes sit outside #result. Hiding the result
    // clears them, or a flagged trial's "Check this trial" would stay on
    // screen under the next trial (independent review, 2026-11-20).
    if (!visible) {
      renderLateral(undefined);
      renderAxisFit(undefined);
      // Likewise the convention line: it names the numbers being hidden.
      renderConvention(null);
      // And the leg's score: it belongs to the session and leg on screen.
      hidePublished();
    }
    el('result').hidden = !visible;
    const details = el('result-details');
    if (details) {
      details.hidden = !visible;
      if (!visible) details.open = false;
    }
  }
  function renderResult(params) {
    setResultVisible(true);
    // An unscored recording carries null params (an SSR staircase or any
    // non-swing, kept for its raw log). Say so rather than rendering a table
    // of "undefined", and never coerce the missing values to zeros.
    if (!params) {
      el('result').innerHTML = '<tr><td colspan="2">not scorable — raw recording kept</td></tr>';
      return;
    }
    el('result').innerHTML = PARAM_FIELDS
      .map((k) => `<tr><td>${k}</td><td>${formatValue(params[k])}</td></tr>`)
      .join('');
  }

  function drawWaveform(trajectory) {
    const wrap = el('waveform-wrap');
    const canvas = el('waveform');
    if (!trajectory || !trajectory.t || trajectory.t.length === 0) {
      wrap.hidden = true;
      return;
    }
    lastTrajectory = trajectory;
    wrap.hidden = false;

    const { t, angle_deg: ang, release_idx, peak_idx, trough_idx, neutral_deg } = trajectory;

    // Size the backing bitmap to the element's CSS box at device pixel
    // density -- otherwise the plot is blurry on any real phone screen.
    const dpr = window.devicePixelRatio || 1;
    const cssW = canvas.clientWidth || 300;
    const cssH = canvas.clientHeight || 220;
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(cssH * dpr);
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cssW, cssH);

    const finiteAng = ang.filter((v) => typeof v === 'number' && Number.isFinite(v));
    if (finiteAng.length === 0) return;
    let yLo = Math.min(...finiteAng);
    let yHi = Math.max(...finiteAng);
    if (typeof neutral_deg === 'number') {
      yLo = Math.min(yLo, neutral_deg);
      yHi = Math.max(yHi, neutral_deg);
    }
    el('waveform-range').textContent =
      `angle range shown: ${yLo.toFixed(1)}° – ${yHi.toFixed(1)}°`;
    const pad = Math.max(2, (yHi - yLo) * 0.12) || 5;
    yLo -= pad;
    yHi += pad;

    const tLo = t[0];
    const tHi = t[t.length - 1];
    const padL = 46, padR = 12, padT = 10, padB = 26;
    const plotW = Math.max(1, cssW - padL - padR);
    const plotH = Math.max(1, cssH - padT - padB);
    const xOf = (tt) => padL + ((tt - tLo) / Math.max(1e-9, tHi - tLo)) * plotW;
    const yOf = (a) => padT + (1 - (a - yLo) / Math.max(1e-9, yHi - yLo)) * plotH;

    ctx.font = '11px -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif';
    // These duplicate app.css's palette by hand because a 2D canvas cannot
    // read CSS custom properties. The three chrome colors track --fg3/--fg/
    // --border; the three marker colors are the SAME hues as #guide's release/
    // ready/banner states on purpose, so a plotted trial reads consistently
    // with the state screen the operator just watched. Do not "harmonise"
    // the markers into the palette -- see app.css's state-color note.
    ctx.strokeStyle = '#64748B';
    ctx.lineWidth = 1;

    // Axes.
    ctx.beginPath();
    ctx.moveTo(padL, padT);
    ctx.lineTo(padL, padT + plotH);
    ctx.lineTo(padL + plotW, padT + plotH);
    ctx.stroke();

    // Y ticks: low/mid/high of the range actually covered.
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';
    for (const a of [yLo + pad, (yLo + yHi) / 2, yHi - pad]) {
      const y = yOf(a);
      ctx.strokeStyle = '#CBD5E1';
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(padL + plotW, y);
      ctx.stroke();
      ctx.fillStyle = '#64748B';
      ctx.fillText(`${a.toFixed(0)}°`, padL - 6, y);
    }
    // X ticks: whole seconds across the trial span.
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    const span = Math.max(1e-9, tHi - tLo);
    const step = Math.max(1, Math.ceil(span / 6));
    for (let s = 0; s <= tHi; s += step) {
      if (s < tLo) continue;
      const x = xOf(s);
      ctx.fillStyle = '#64748B';
      ctx.fillText(`${s}s`, x, padT + plotH + 4);
    }
    ctx.textAlign = 'left';
    ctx.textBaseline = 'alphabetic';
    ctx.fillStyle = '#64748B';
    ctx.fillText('deg', 4, padT + 10);

    // Neutral line.
    if (typeof neutral_deg === 'number' && Number.isFinite(neutral_deg)) {
      const y = yOf(neutral_deg);
      ctx.save();
      ctx.strokeStyle = '#64748B';
      ctx.setLineDash([5, 4]);
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(padL + plotW, y);
      ctx.stroke();
      ctx.restore();
    }

    // Release marker: a vertical dashed line, so it reads even where the
    // trace happens to cross the neutral line at the same instant.
    if (Number.isInteger(release_idx) && t[release_idx] !== undefined) {
      const x = xOf(t[release_idx]);
      ctx.save();
      ctx.strokeStyle = '#1d4ed8';
      ctx.setLineDash([3, 3]);
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(x, padT);
      ctx.lineTo(x, padT + plotH);
      ctx.stroke();
      ctx.restore();
    }

    // Angle trace. Breaks the line at every non-finite (null) sample --
    // tick 0 always, and any mid-trial sensor dropout -- rather than
    // interpolating through zero, which would draw a motion that never
    // happened.
    ctx.strokeStyle = '#0F172A';
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    let drawing = false;
    for (let i = 0; i < t.length; i++) {
      const a = ang[i];
      if (typeof a !== 'number' || !Number.isFinite(a)) {
        drawing = false;
        continue;
      }
      const x = xOf(t[i]);
      const y = yOf(a);
      if (!drawing) {
        ctx.moveTo(x, y);
        drawing = true;
      } else {
        ctx.lineTo(x, y);
      }
    }
    ctx.stroke();

    // Accepted peaks/troughs -- what the scorer actually counted, distinct
    // markers so they read as different even without color (upward triangle
    // vs. downward triangle).
    const marker = (idx, color, up) => {
      for (const i of idx || []) {
        const a = ang[i];
        if (typeof a !== 'number' || !Number.isFinite(a)) continue;
        const x = xOf(t[i]);
        const y = yOf(a);
        ctx.fillStyle = color;
        ctx.beginPath();
        if (up) {
          ctx.moveTo(x, y - 7);
          ctx.lineTo(x - 6, y + 5);
          ctx.lineTo(x + 6, y + 5);
        } else {
          ctx.moveTo(x, y + 7);
          ctx.lineTo(x - 6, y - 5);
          ctx.lineTo(x + 6, y - 5);
        }
        ctx.closePath();
        ctx.fill();
      }
    };
    marker(peak_idx, '#0f7a37', true);
    marker(trough_idx, '#7a0d0d', false);
  }

  // ---- Capture view lifecycle (task 7) ------------------------------------
  const captureView = createCaptureView({
    el,
    // NOT `session !== null`. The Start handler nulls `session` deliberately
    // BEFORE `await startCapture(...)` (see its comment), so across the whole
    // iOS permission-prompt window a capture is being started while `session`
    // is null -- that derivation would report "not capturing", let the router
    // navigate away, and leave startCapture to resolve and run headless on
    // another view. #stop is un-hidden synchronously before that await and
    // re-hidden by resetToIdle() and the Stop handler, so it brackets the
    // entire in-flight window with no new state to keep in sync.
    isCapturing: () => !el('stop').hidden,
    redraw: () => {
      if (!el('waveform-wrap').hidden && lastTrajectory) drawWaveform(lastTrajectory);
    },
  });
  router.register('capture', captureView);

  // ---- Research recorder (gated raw recorder) -----------------------------
  // A plain start/stop recorder for bench/SSR validation: no state machine, no
  // hold/rest/settle, no auto-stop, no scoring. It reuses the capture engine
  // for its raw log only, and files each recording under the built-in
  // QUICK-TEST participant as an unscored `research` trial (Piece 1's storage).
  // Gated behind ?research=1; when off, the home tile stays hidden, so nothing
  // here is reachable and the clinical flow is byte-for-byte unchanged.
  let researchHandle = null;
  let researchWaveState = { lastTMs: null, angleDeg: 0 };
  let researchSeries = [];
  let researchStartMs = 0;
  let researchSampleCount = 0;
  const RESEARCH_MAX_POINTS = 900;

  // Two autoscaled bands: integrated gyro-y angle (deg, display-only, drifts)
  // over the raw gyro-y rate (deg/s). The SAVED raw JSONL is the real data.
  function drawResearchTrace(series) {
    const canvas = el('research-canvas');
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    if (!rect.width) return;                       // in a display:none subtree
    const dpr = window.devicePixelRatio || 1;
    const w = Math.max(1, Math.round(rect.width * dpr));
    const h = Math.max(1, Math.round(rect.height * dpr));
    if (canvas.width !== w) canvas.width = w;
    if (canvas.height !== h) canvas.height = h;
    const ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, w, h);
    ctx.font = `${12 * dpr}px system-ui, sans-serif`;
    const band = (key, color, top, bottom, label) => {
      ctx.fillStyle = '#8894a0';
      ctx.fillText(label, 4 * dpr, top + 14 * dpr);
      if (series.length < 2) return;
      const vals = series.map((p) => p[key]);
      let lo = Math.min(...vals), hi = Math.max(...vals);
      if (hi - lo < 1e-6) { lo -= 1; hi += 1; }
      const pad = (hi - lo) * 0.12; lo -= pad; hi += pad;
      const span = hi - lo;
      ctx.strokeStyle = color; ctx.lineWidth = 2 * dpr; ctx.beginPath();
      series.forEach((p, i) => {
        const x = (i / (series.length - 1)) * w;
        const y = bottom - (bottom - top) * ((p[key] - lo) / span);
        i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
      });
      ctx.stroke();
      ctx.fillStyle = color;
      ctx.fillText(series[series.length - 1][key].toFixed(1), w - 56 * dpr, top + 14 * dpr);
    };
    const mid = h / 2;
    band('angleDeg', '#0d6a86', 0, mid, 'angle (deg)');
    band('rateDegS', '#c24a6a', mid, h, 'gyro-y (deg/s)');
  }

  function resetResearchTrace() {
    researchWaveState = { lastTMs: null, angleDeg: 0 };
    researchSeries = [];
    researchSampleCount = 0;
  }

  // A session for the built-in QUICK-TEST participant, created on first use --
  // kept entirely separate from the clinical currentSession/currentPatient so a
  // research recording never touches the clinical export gate.
  async function ensureResearchSession() {
    await ensureSessionReady();
    let qp = await getOne(db, STORES.patients, QUICK_TEST_PATIENT_ID);
    if (!qp) { qp = makeQuickTestPatient(); await put(db, STORES.patients, qp); }
    const sessions = await getAll(db, STORES.sessions, 'by_patient', QUICK_TEST_PATIENT_ID);
    const s = resumeOrCreateSession(sessions, QUICK_TEST_PATIENT_ID);
    await put(db, STORES.sessions, s);
    return s;
  }

  async function persistResearchRecording(rawJsonl) {
    const s = await ensureResearchSession();
    const record = makeTrialRecord({
      sessionId: s.id, side: currentSide, params: null, trajectory: null,
      rawJsonl, algorithmVersion: ALGORITHM_VERSION, research: true, quickTest: true,
    });
    await put(db, STORES.trials, record);
    await put(db, STORES.sessions, invalidateExport(s));
    return record;
  }

  async function refreshResearchCount() {
    try {
      const sessions = await getAll(db, STORES.sessions, 'by_patient', QUICK_TEST_PATIENT_ID);
      let n = 0;
      for (const s of sessions) n += (await getAll(db, STORES.trials, 'by_session', s.id)).length;
      el('research-count').textContent = n
        ? `${n} recording${n > 1 ? 's' : ''} saved under QUICK-TEST — export from Session`
        : '';
    } catch { /* best effort */ }
  }

  // True from the Start tap until startCapture settles (the iOS permission
  // prompt window), so the router refuses to navigate away mid-start.
  let researchStarting = false;
  // Bumped by every Start tap. A start that resolves after a newer Start has
  // begun (rapid Start -> Stop -> Start during the iOS prompt) sees a stale
  // token and closes its own capture instead of orphaning it.
  let researchGen = 0;

  function researchResetButtons() {
    el('research-stop').hidden = true;
    el('research-start').hidden = false;
  }

  async function researchStart() {
    // FIRST, synchronously, inside the tap: iOS only grants motion access
    // within the user gesture (see requestMotionPermission).
    const permission = requestMotionPermission();
    const gen = ++researchGen;
    resetResearchTrace();
    researchStartMs = Date.now();
    el('research-start').hidden = true;
    el('research-stop').hidden = false;
    el('research-status').textContent = 'starting…';
    researchStarting = true;
    // A start failure (no sensors, permission refused) arrives via onError
    // BEFORE startCapture resolves; after that, onError is a worker fault
    // mid-recording, which is shown but does not stop the recording -- Stop
    // still tries to save the raw log.
    let startFailure = null;
    let started = false;
    let handle = null;
    try {
      handle = await startCapture({
        permission,
        onState: () => {},
        onResult: () => {},
        onError: (reason) => {
          if (!started) { startFailure = reason; return; }
          if (gen !== researchGen) return;
          el('research-status').textContent = `ERROR while recording: ${reason}`;
        },
        onSamples: (buf) => {
          if (gen !== researchGen) return;
          const { state, points } = foldGyroBatch(buf, researchWaveState);
          researchWaveState = state;
          researchSampleCount += points.length;
          researchSeries = capSeries(researchSeries.concat(points), RESEARCH_MAX_POINTS);
          drawResearchTrace(researchSeries);
          el('research-timer').textContent = `${((Date.now() - researchStartMs) / 1000).toFixed(1)} s`;
        },
      });
    } catch (err) {
      startFailure = err instanceof Error ? err.message : String(err);
    } finally {
      if (gen === researchGen) researchStarting = false;
    }
    started = true;
    if (gen !== researchGen) {
      // Superseded by a newer Start, which owns the UI now.
      handle?.close?.();
      return;
    }
    if (startFailure !== null) {
      handle?.close?.();
      researchResetButtons();
      el('research-status').textContent = `NOT recording: ${startFailure}`;
      return;
    }
    if (el('research-stop').hidden) {
      // Stop was tapped while the permission prompt was up: nothing useful
      // was recorded, so release the capture instead of leaving it headless.
      handle.close?.();
      el('research-status').textContent = 'cancelled before recording began';
      return;
    }
    researchHandle = handle;
    el('research-status').textContent = 'recording…';
  }

  async function researchStop() {
    const handle = researchHandle;
    researchHandle = null;
    researchResetButtons();
    if (!handle) return;
    el('research-status').textContent = 'saving…';
    try {
      // Flush WITHOUT finish: this mode never scores, and a finish on a
      // still/unscorable log used to cost the recording (bench audit
      // 2026-11-17). See capture.js stopAndExportRaw / createReplyRouter.
      const raw = await stopAndExportRaw(handle);
      if (raw === null) {
        // Stop came before a single motion sample: nothing to keep, and an
        // empty recording would only be noise in the export.
        el('research-status').textContent = 'nothing recorded — no motion samples arrived; not saved';
        return;
      }
      await persistResearchRecording(raw);
      const durS = ((Date.now() - researchStartMs) / 1000).toFixed(1);
      el('research-status').textContent = `saved — ${researchSampleCount} samples, ${durS} s`;
      await refreshResearchCount();
    } catch (err) {
      el('research-status').textContent =
        `NOT saved: ${err instanceof Error ? err.message : String(err)}`;
    }
  }

  const researchView = createResearchView({
    el,
    isRecording: () => researchHandle != null || researchStarting,
    redraw: () => drawResearchTrace(researchSeries),
  });
  router.register('research', researchView);
  el('research-start')?.addEventListener('click', researchStart);
  el('research-stop')?.addEventListener('click', researchStop);
  if (isResearchMode()) {
    const tile = el('research-tile');
    if (tile) tile.hidden = false;
    refreshResearchCount();
  }

  // ---- Trends (unit B) ----------------------------------------------------
  router.register('trends', createTrendsView({
    el,
    context: () => ({
      patientId: currentPatient?.id ?? null,
      participantLabel: currentPatient?.clinic_patient_id ?? '',
    }),
    loadHistory: async () => {
      await ensureSessionReady();
      await ensureWasm();
      if (!currentPatient) return null;
      const sessions = await getAll(db, STORES.sessions, 'by_patient', currentPatient.id);
      // N+1 by design: trials carry no patient_id, and N is the number of
      // visits for one participant. The alternative was a second one-way
      // IndexedDB migration, which buys nothing an in-memory join does not.
      const trialsBySession = {};
      for (const s of sessions) {
        trialsBySession[s.id] = await getAll(db, STORES.trials, 'by_session', s.id);
      }
      const mas = await getAll(db, STORES.mas, 'by_patient', currentPatient.id);
      // Counted over sessions that actually CONTRIBUTED a point, not over
      // every session row. ensureSessionReady always has an open session for
      // the current participant, and an empty one would otherwise inflate the
      // count -- this line exists to tell the operator how much history backs
      // the chart, so overstating it is the one thing it must not do.
      const withTrials = sessions.filter((s) => (trialsBySession[s.id] || []).length > 0);
      return {
        points: sessionSeries(sessions, trialsBySession,
          { scoreOf: scoreStoredTrial, groupScoreOf: publishedGroupScore }),
        mas: masSeries(mas),
        deviceSessions: withTrials.filter((s) => !s.imported).length,
        importedSessions: withTrials.filter((s) => s.imported).length,
      };
    },
    importBundle: (files) => importBundleFiles(files),
    exportFigure: (which, history) => exportTrendFigure(which, history),
  }));

  // Renders one chart at print scale and hands it to the same share sheet the
  // trial export uses. Reports through #trend-import-status rather than
  // throwing: this runs from a button, and a rejected promise would leave the
  // operator with no idea whether a file was produced.
  async function exportTrendFigure(which, history) {
    const status = el('trend-import-status');
    if (!history) {
      status.textContent = 'Nothing to export yet.';
      return;
    }
    try {
      const blob = await renderFigure(history, which);
      if (!blob) throw new Error('the browser produced no image');
      await shareFiles([{
        name: figureName(currentPatient?.clinic_patient_id, which),
        type: 'image/png',
        blob,
      }]);
      status.textContent = `Exported the ${which.toUpperCase()} figure.`;
    } catch (err) {
      status.textContent = `Figure export failed: ${err instanceof Error ? err.message : String(err)}`;
    }
  }

  // Ingests a previously exported bundle: the -manifest.json, optionally with
  // its -mas.csv. Returns a human summary rather than throwing, because this
  // runs from a file input where an exception would leave the operator with a
  // spinner and no explanation.
  async function importBundleFiles(files) {
    await ensureSessionReady();
    if (!currentPatient) return 'Select a participant in Session before importing.';
    try {
      const texts = await Promise.all(files.map((f) => f.text()));
      const manifestText = texts.find((t) => t.trimStart().startsWith('{'));
      const csvText = texts.find((t) => t.startsWith('participant,'));
      if (!manifestText) {
        return 'No manifest found. Select the -manifest.json file (and optionally the -mas.csv alongside it).';
      }

      const bundle = parseManifest(manifestText);
      if (csvText) bundle.mas = parseMasCsv(csvText);

      // Refused rather than re-attributed. Silently filing another person's
      // trials under the selected participant is the one failure this import
      // path must never have -- it is unrecoverable once the ids are rewritten.
      const bundleId = bundle.patient && bundle.patient.clinic_patient_id;
      if (bundleId && bundleId !== currentPatient.clinic_patient_id) {
        return `That bundle is for ${bundleId}, but ${currentPatient.clinic_patient_id} is selected. Switch participant first.`;
      }

      const sessions = await getAll(db, STORES.sessions, 'by_patient', currentPatient.id);
      const trialIds = new Set();
      for (const s of sessions) {
        for (const t of await getAll(db, STORES.trials, 'by_session', s.id)) trialIds.add(t.id);
      }
      const masRows = await getAll(db, STORES.mas, 'by_patient', currentPatient.id);
      const plan = planImport(bundle, {
        trialIds,
        sessionIds: new Set(sessions.map((s) => s.id)),
        masIdentities: new Set(masRows.map(masIdentityKey)),
      });

      // `imported: true` is what lets the trends view say how much of a
      // history came from elsewhere. `exported_at` is carried across so an
      // imported session is never mistaken for unexported local work that
      // still needs saving.
      for (const s of plan.sessions) {
        await put(db, STORES.sessions, {
          ...s, patient_id: currentPatient.id, imported: true, exported_at: s.exported_at ?? Date.now(),
        });
      }
      for (const t of plan.trials) {
        await put(db, STORES.trials, { ...t, id: t.id ?? crypto.randomUUID(), session_id: bundle.session.id });
      }
      for (const r of plan.mas) {
        await put(db, STORES.mas, makeMasRecord({ patientId: currentPatient.id, form: r }));
      }
      return importSummary({ trials: plan.trials.length, mas: plan.mas.length, skipped: plan.skipped });
    } catch (err) {
      return `Import failed: ${err instanceof Error ? err.message : String(err)}`;
    }
  }

  // The main thread has never needed the wasm before -- capture runs it in a
  // worker. Scoring stored trials does need it here, so it is loaded LAZILY,
  // on first entry to the trends view, rather than at startup: the capture
  // path must not pay ~134 KB of fetch and compile for a view the operator
  // may never open. Follows worker.js's `init({ module_or_path })` form, not
  // the deprecated positional one.
  let wasmApi = null;
  let wasmReady = null;
  async function ensureWasm() {
    wasmReady ??= (async () => {
      const m = await import('./wasm/mobile_imu_core.js');
      await m.default({ module_or_path: undefined });
      wasmApi = m;
    })().catch((err) => {
      // A trends view with no composite is still useful -- MAS and A0 are
      // stored values and need no wasm -- so this degrades rather than throws.
      console.warn('wasm load failed; PT7 will be unavailable', err);
      wasmApi = null;
    });
    return wasmReady;
  }

  // Scores a STORED trial. The composite is deliberately never persisted --
  // HEALTHY_REF moves, so a stored score would go stale -- and it is
  // recomputed here through the wasm entry point added for exactly this,
  // never reimplemented in JS.
  //
  // Returns null rather than a number when any input the scoring path reads
  // is missing, so median() skips the trial instead of averaging a zero in.
  // The FULL composite for a stored trial, breakdown included. The metric
  // list needs the per-parameter contributions to colour its bands, and a
  // trial opened from the Trials view has no live session to score from --
  // without this every stored trial rendered as uniformly healthy.
  function ptScoreForStoredTrial(trial) {
    const p = (trial && trial.params) || {};
    // a1_deg joined this list 2026-10-26 with the oscillation gate: the
    // scorer now refuses a trial whose first swing has no amplitude, and a
    // stored trial that did not carry A1 would have been refused for having
    // none rather than for being one.
    const need = ['r2n', 'n', 'phi_max_ratio', 'omega_max_n', 'omega_min_n',
      'f', 'area_ratio', 'first_trough_depth', 'a0_deg', 'a1_deg'];
    if (!wasmApi || need.some((k) => !Number.isFinite(p[k]))) return null;
    try {
      return JSON.parse(wasmApi.pt_score_from_params(
        p.r2n, p.n, p.phi_max_ratio, p.omega_max_n, p.omega_min_n,
        p.f, p.area_ratio, p.first_trough_depth, p.a0_deg, p.a1_deg,
      ));
    } catch {
      return null;
    }
  }

  // ---- the eight-term score, for one leg in one session ------------------
  //
  // Equation (1) of Popovic-Maneski et al. 2018 plus lateral swing, on the
  // mean of the leg's trials (lateral-score.js). The function names below
  // keep the main app's "published" so the two files stay easy to compare. Read back from the stored trials rather than
  // from the live result, so the trial just recorded counts exactly once and
  // the number on screen is the one an export would reproduce. A trial the
  // app's gate refuses is left out, as it is from the earlier score.
  // A trial the app's gate refuses (or cannot judge) is left out of a leg's
  // published score.
  function refusedByGate(trial) {
    const s = ptScoreForStoredTrial(trial);
    return !s || s.excursion_reason != null;
  }

  // The published score of one group of stored trials (one leg in one
  // session), or null: no wasm, no qualifying trial, or trials recorded
  // before the published parameters were stored.
  function publishedGroupScore(group) {
    if (!wasmApi || typeof wasmApi.lateral_score_from_trials !== 'function') return null;
    if (!group || group.length === 0) return null;
    const list = legLateralTrials(group, group[0].side, refusedByGate);
    if (list.length === 0) return null;
    try {
      const r = JSON.parse(wasmApi.lateral_score_from_trials(JSON.stringify(list)));
      return Number.isFinite(r.score) ? r.score : null;
    } catch {
      return null;
    }
  }

  let publishedToken = 0;
  // What the panel is currently showing, so a change of leg or an exclusion
  // can redraw it. null while the panel is hidden.
  let publishedShown = null;
  function hidePublished() {
    publishedToken++;            // an in-flight render must not bring it back
    publishedShown = null;
    const wrap = el('published-score');
    if (wrap) wrap.hidden = true;
  }
  function refreshPublished() {
    if (publishedShown) void renderPublishedFor(publishedShown.sessionId, currentSide).catch(() => {});
  }
  async function renderPublishedFor(sessionId, side) {
    const wrap = el('published-score');
    if (!wrap) return;
    const token = ++publishedToken;
    let view = null;
    try {
      if (!wasmApi) {
        await Promise.race([ensureWasm(), new Promise((r) => setTimeout(r, WASM_WAIT_MS))]);
      }
      if (wasmApi && typeof wasmApi.lateral_score_from_trials === 'function' && sessionId) {
        const trials = await getAll(db, STORES.trials, 'by_session', sessionId);
        const list = legLateralTrials(trials, side, refusedByGate);
        if (list.length > 0) {
          view = lateralView(JSON.parse(wasmApi.lateral_score_from_trials(JSON.stringify(list))));
        }
      }
    } catch {
      view = null;
    }
    if (token !== publishedToken) return;   // a newer request owns the panel
    publishedShown = { sessionId, side };
    wrap.hidden = false;
    el('published-score-leg').textContent = legText(side);
    if (view === null) {
      // Never left showing the previous leg's or participant's numbers.
      el('published-score-value').textContent = '—';
      el('published-score-trials').textContent = '';
      const s = el('published-score-state');
      s.textContent = NO_LATERAL_SCORE_TEXT;
      s.className = 'published-unknown';
      el('published-score-terms').innerHTML = '';
      el('published-score-note').textContent = '';
      return;
    }
    el('published-score-value').textContent = view.value;
    el('published-score-trials').textContent = `(${view.trials})`;
    const stateEl = el('published-score-state');
    stateEl.textContent = view.without ? `${view.stateText}; ${view.without}` : view.stateText;
    stateEl.className = `published-${view.state}`;
    el('published-score-note').textContent = view.note;
    // Labels are constants of published-score.js and the cells are numbers it
    // formatted, so there is no free text here to escape.
    el('published-score-terms').innerHTML =
      '<tr><th></th><th>this leg</th><th>controls</th><th>adds</th></tr>'
      + view.rows.map((r) =>
        `<tr><td>${r.label}</td><td>${r.leg}</td><td>${r.control}</td><td>${r.term}</td></tr>`).join('');
  }

  // ---- per-parameter selection panel -------------------------------------
  //
  // Which parameters belong in the score is an open question (see
  // docs/reports/2026-10-27-dropping-f.md), and every argument about it so far
  // was made from aggregate numbers because nobody could see a single trial
  // rescored without a given parameter. This panel is that view.
  //
  // The selection is deliberately NOT persisted. It is an inspection tool, and
  // a remembered selection would silently change what the next trial's number
  // means -- the one failure mode this whole panel exists to prevent.
  let paramSelection = defaultSelection();
  // The params of whatever trial is on screen, so a toggle can rescore without
  // re-reading the store.
  let paramSelectParams = null;

  // The same stored parameters scored over `selection`. Returns the Rust reply
  // verbatim -- including `canonical`, which the UI must take from the scorer
  // rather than recompute, or the two could disagree about which set is the
  // scored one.
  function ptScoreForSelection(p, selection) {
    const need = ['r2n', 'n', 'phi_max_ratio', 'omega_max_n', 'omega_min_n',
      'f', 'area_ratio', 'first_trough_depth', 'a0_deg', 'a1_deg'];
    if (!wasmApi || !p || need.some((k) => !Number.isFinite(p[k]))) return null;
    if (typeof wasmApi.pt_score_from_params_selected !== 'function') return null;
    try {
      return JSON.parse(wasmApi.pt_score_from_params_selected(
        p.r2n, p.n, p.phi_max_ratio, p.omega_max_n, p.omega_min_n,
        p.f, p.area_ratio, p.first_trough_depth, p.a0_deg, p.a1_deg,
        selectionToCsv(selection),
      ));
    } catch {
      return null;
    }
  }

  // async because it needs the wasm module, which was previously loaded from
  // exactly one place (the trends view's loadHistory). On the capture path
  // wasmApi was still null when this ran, so the panel hid itself and only
  // appeared if the operator had happened to open Trends first.
  async function renderParamSelect() {
    const panel = el('param-select');
    if (!panel) return;
    // Hidden while the wasm loads: if the load stalls, the panel must not sit
    // there showing the previous trial's rows.
    if (!wasmApi) { panel.hidden = true; await ensureWasm(); }
    const reply = ptScoreForSelection(paramSelectParams, paramSelection);
    if (!reply) {
      // An older wasm build, or a trial without the full parameter set. Hide
      // rather than render an empty table that looks like "no contributions".
      panel.hidden = true;
      return;
    }
    panel.hidden = false;

    const rows = selectionRows({
      selection: paramSelection,
      breakdown: reply.breakdown,
      unscorable: reply.unscorable,
      total: reply.total,
    });
    el('param-select-rows').innerHTML = rows.map((r) => {
      const share = r.share === null ? '' : `${(100 * r.share).toFixed(0)}%`;
      const value = r.unmeasured
        ? 'not measured'
        : (r.value === null ? '' : formatValue(r.value));
      // The caveat is the reason someone would switch a parameter off, so it
      // belongs next to the switch. It was built and unit-tested but never
      // rendered.
      const caveat = r.caveat
        ? `<p class="param-caveat">${r.caveat}</p>`
        : '';
      return `<tr class="${r.selected ? '' : 'param-off'}">`
        + `<td><label><input type="checkbox" data-param-key="${r.key}"`
        + `${r.selected ? ' checked' : ''}> ${r.label}`
        + `${r.inCanonical ? '' : ' <em>(not scored)</em>'}</label>${caveat}</td>`
        + `<td>${value}</td><td>${share}</td></tr>`;
    }).join('');

    const notice = selectionNotice({
      canonical: reply.canonical,
      nScored: reply.n_scored,
      unscorable: reply.unscorable,
      zonesEnabled: ZONE_CLASSIFICATION_CALIBRATED,
    });
    const noticeEl = el('param-select-notice');
    noticeEl.hidden = notice === null;
    noticeEl.textContent = notice ? notice.text : '';
    noticeEl.className = notice && !notice.canonical ? 'param-exploratory' : '';

    // The selection's own total, shown even when it equals the headline score,
    // so the two numbers are never silently different. This was written to
    // `dataset.total` with no CSS reading it back, so the number the comment
    // claimed was always shown was never rendered at all.
    const totalEl = el('param-select-total');
    if (totalEl) {
      const t = reply.total;
      totalEl.textContent = typeof t === 'number' && Number.isFinite(t)
        ? `Total over this selection: ${t.toFixed(4)} (${reply.n_scored} of `
          + `${paramSelection.length} selected terms measurable)`
        // fmt_f64 emits JSON null for a non-finite total, so this is reachable.
        : 'Total over this selection: not computable';
    }
  }

  function setParamSelection(next) {
    paramSelection = next;
    renderParamSelect();
  }

  // Point the panel at a trial. Resets the selection, because the module's own
  // comment says a remembered selection would silently change what the next
  // trial's number means -- and nothing was resetting it, so a selection made
  // on one trial carried into every later one.
  function showParamSelectFor(params) {
    paramSelectParams = params;
    paramSelection = defaultSelection();
    renderParamSelect();
  }

  // Delegated, because the rows are re-rendered on every toggle -- a listener
  // bound to each checkbox would be lost the moment one was clicked.
  document.addEventListener('change', (e) => {
    const key = e.target && e.target.dataset && e.target.dataset.paramKey;
    if (!key) return;
    const next = toggleKey(paramSelection, key);
    if (next === paramSelection) {
      // toggleKey refused to empty the selection. Re-render so the checkbox
      // the user just cleared goes visibly back to checked rather than
      // leaving the DOM disagreeing with the state.
      renderParamSelect();
      return;
    }
    setParamSelection(next);
  });

  el('param-select-canonical')?.addEventListener('click', () => {
    setParamSelection(CANONICAL_KEYS.slice());
  });
  el('param-select-all')?.addEventListener('click', () => {
    setParamSelection(ALL_PT_KEYS.slice());
  });

  function scoreStoredTrial(trial) {
    const p = (trial && trial.params) || {};
    const need = ['r2n', 'n', 'phi_max_ratio', 'omega_max_n', 'omega_min_n',
      'f', 'area_ratio', 'first_trough_depth', 'a0_deg', 'a1_deg'];
    if (!wasmApi || need.some((k) => !Number.isFinite(p[k]))) return null;
    try {
      return JSON.parse(wasmApi.pt_score_from_params(
        p.r2n, p.n, p.phi_max_ratio, p.omega_max_n, p.omega_min_n,
        p.f, p.area_ratio, p.first_trough_depth, p.a0_deg, p.a1_deg,
      )).score;
    } catch {
      return null;
    }
  }

  // ---- MAS entry (task 10) ------------------------------------------------
  router.register('mas', createMasView({
    el,
    context: () => ({
      patientId: currentPatient?.id ?? null,
      participantLabel: currentPatient?.clinic_patient_id ?? '',
      side: currentSide,
    }),
    saveRecord: async (record) => {
      await ensureSessionReady();
      // Defensive, behind the view's own guard: an assessment with no
      // patient_id is an unanchored row, which is exactly what db.js's
      // backfill exists to make impossible. No caller may write one, and a
      // null session is a legitimate resting state since participant entry
      // landed -- invalidateExport would throw on it.
      if (!currentPatient || !currentSession) {
        throw new Error('Set a participant in Session before saving an assessment.');
      }
      await put(db, STORES.mas, record);
      // A new assessment is unexported session data, so it re-arms the close
      // lock exactly as a new trial does.
      currentSession = invalidateExport(currentSession);
      await put(db, STORES.sessions, currentSession);
      refreshExportLock();
    },
    loadRecords: async () => (currentPatient
      ? getAll(db, STORES.mas, 'by_patient', currentPatient.id)
      : []),
    loadDraft: async (key) => (await getOne(db, STORES.settings, key))?.value ?? null,
    saveDraft: (key, value) => put(db, STORES.settings, { key, value }),
    clearDraft: (key) => put(db, STORES.settings, { key, value: null }),
  }));

  // ---- Trial history (task 9) ---------------------------------------------
  router.register('trials', createTrialsView({
    el,
    loadTrials: async () => {
      await ensureSessionReady();
      if (!currentSession) return [];
      const trials = await getAll(db, STORES.trials, 'by_session', currentSession.id);
      return trials.sort((a, b) => a.timestamp - b.timestamp);
    },
    // Re-uses the capture view's own renderers rather than a second copy --
    // a divergent second waveform/score renderer is exactly the kind of
    // duplicate this codebase has been bitten by before.
    showTrial: async (t) => {
      // The stored trial's own score, recomputed from its stored params (the
      // composite is never persisted). The wasm is loaded for it here: a
      // reopened trial used to leave the score header untouched, so it kept
      // whatever the last capture had put there -- another trial's score, in
      // another convention -- above this trial's parameters.
      // The wait is bounded: ensureWasm already turns a FAILED load into "no
      // wasm", but a stalled one never settles, and the trial must still open.
      if (!wasmApi) {
        await Promise.race([ensureWasm(), new Promise((r) => setTimeout(r, WASM_WAIT_MS))]);
      }
      const stored = ptScoreForStoredTrial(t);
      lastTrajectory = t.trajectory;
      renderResult(t.params);
      // No composite (a non-finite stored parameter, an unscored recording, or
      // no wasm) keeps the panel up and says so in the header: the notes and
      // the metric list below live inside it.
      if (stored && typeof stored.score === 'number') renderPtScore(stored);
      else renderNoPtScore(!wasmApi && t.params ? 'score not available' : 'not scorable');
      el('pt-score-label').textContent = STORED_SCORE_LABEL;
      void renderPublishedFor(t.session_id, t.side).catch(() => {});
      // The export controls export the LAST CAPTURE's raw log (exportSession),
      // not this trial's. This trial's log leaves the device with the session
      // export.
      hideExportControls();
      renderConvention(storedConventionNote(t));
      renderLateral(t.lateral_motion, t.lateral_swing);
      renderAxisFit(t.axis_fit);
      renderMetricList(t.params, stored);
      // Without this the panel kept rendering whichever trial was last
      // captured, beside this trial's metric list and waveform.
      showParamSelectFor(t.params);
      drawWaveform(t.trajectory);
      router.navigate('capture');
    },
    // Excluding is a WRITE to a trial that may already have been exported, so
    // it invalidates the export the same way recording a new trial does --
    // the bundle on the clinician's disk no longer matches what is on the
    // device, and the gate has to notice that.
    setExcluded: async (t, excluded, reason) => {
      const updated = excluded ? excludeTrial(t, reason) : includeTrial(t);
      await put(db, STORES.trials, updated);
      refreshPublished();   // an excluded trial leaves the leg's score at once
      if (currentSession) {
        currentSession = invalidateExport(currentSession);
        await put(db, STORES.sessions, currentSession);
        const trials = await getAll(db, STORES.trials, 'by_session', currentSession.id);
        currentTrialCount = activeTrials(trials).length;
        currentStoredCount = trials.length;
        refreshExportLock();
      }
    },
  }));

  // ---- Session view: participant + side (task 8) --------------------------
  let participantError = null;

  router.register('session', createSessionView({
    el,
    context: () => ({ patient: currentPatient, side: currentSide, error: participantError }),
    listPatients: async () => {
      await ensureSessionReady();
      return { patients: await getAll(db, STORES.patients) };
    },
    addPatient: async (clinicId) => {
      const patient = { id: crypto.randomUUID(), clinic_patient_id: clinicId, created_at: Date.now() };
      await put(db, STORES.patients, patient);
      await applyParticipantAction({ type: 'select', patient });
    },
    selectPatient: (patient) => applyParticipantAction({ type: 'select', patient }),
    // Goes through the SAME reducer as every other participant change, so the
    // "cannot switch mid-session" rule applies to it too -- a quick test must
    // not be a side door out of a session that already has trials in it.
    startQuickTest: async () => {
      const patient = makeQuickTestPatient();
      await put(db, STORES.patients, patient);
      await applyParticipantAction({ type: 'select', patient });
    },
    selectSide: (side) => applyParticipantAction({ type: 'side', side }),
    countPending: async () => (currentPatient
      ? (await getAll(db, STORES.mas, 'by_patient', currentPatient.id)).filter(isPending).length
      : 0),
  }));

  // One funnel for both actions so the "cannot switch mid-session" rule lives
  // in the tested reducer rather than being re-decided at each call site.
  async function applyParticipantAction(action) {
    const next = nextParticipantState(
      { patient: currentPatient, side: currentSide, trialCount: currentTrialCount },
      action,
    );
    participantError = next.error ?? null;
    if (next.patient !== currentPatient) {
      currentPatient = next.patient;
      await put(db, STORES.settings, { key: SETTING_KEYS.activePatient, value: currentPatient.id });
      // A different participant means a different session; force the next
      // ensureSessionReady() to resolve one rather than reusing the old
      // patient's.
      sessionReadyPromise = null;
      await ensureSessionReady();
    }
    if (next.side !== currentSide) {
      currentSide = next.side;
      await put(db, STORES.settings, { key: SETTING_KEYS.side, value: currentSide });
      // The panel is one leg's score; never leave the other leg's under it.
      refreshPublished();
    }
  }

  // Was: an unconditional redraw gated only on #waveform-wrap.hidden. That
  // check does not see the VIEW's visibility, so once capture lived inside a
  // toggled section a resize on any other view redrew a canvas whose
  // getBoundingClientRect() is all zeros -- silently resizing it to 0x0.
  window.addEventListener('resize', () => { captureView.handleResize(); researchView.handleResize(); });

  // Human-readable zone label. Every label carries "(provisional)" -- this
  // instrument has not passed its validation gate (trajectory RMSE 14.84°
  // against a <=10° target; leave-one-participant-out AUC 0.21, below chance)
  // and the zone thresholds themselves are a working calibration on 29
  // participant-legs, not a validated clinical cutoff (see
  // mobile-imu-core/src/pt_score.rs). The word choice deliberately avoids
  // anything that reads as a diagnosis.

  // Renders the composite PT score panel: `ptScore` is
  // `{score, zone, breakdown}` from mobile-imu-core's finish_pt_score()
  // (worker.js's `finishPtScore`), or null/undefined when the trial produced
  // no score -- hide the whole panel rather than show a blank or zero, which
  // would misleadingly read as "scored healthy."
  //
  // `breakdown` arrives pre-sorted by descending contribution (Rust's
  // `PtScoreBreakdown::ordered`), so the largest driver is simply first --
  // no re-sorting here.
  function renderPtScore(ptScore) {
    const wrap = el('pt-score');
    if (!ptScore || typeof ptScore.score !== 'number') {
      wrap.hidden = true;
      return;
    }
    wrap.hidden = false;
    el('pt-score-value').textContent = ptScore.score.toFixed(4);
    const zoneEl = el('pt-score-zone');
    // renderNoPtScore hides these two.
    zoneEl.hidden = false;
    const breakdownLabel = el('pt-score-breakdown-label');
    if (breakdownLabel) breakdownLabel.hidden = false;
    const zone = typeof ptScore.zone === 'string' ? ptScore.zone : 'unknown';
    const badge = zoneDisplay(zone);
    zoneEl.textContent = badge.text;
    zoneEl.className = badge.className;
    zoneEl.title = badge.note ?? '';
    const zoneNote = el('pt-score-zone-note');
    if (zoneNote) {
      zoneNote.hidden = !badge.note;
      zoneNote.textContent = badge.note ?? '';
    }
    // The 4-parameter score, shown alongside the 7-parameter one because
    // pendulastic_app.py's live view displays THIS number -- without it the
    // phone and the desktop capture app report different figures for the same
    // trial and neither says so. It drops area_ratio and f, which are exactly
    // the two that saturate or go unmeasurable on a limb that never swings
    // back, so it runs markedly lower on those trials.
    el('pt-score-breakdown').innerHTML = (ptScore.breakdown || [])
      .map(({ key, value }) => `<tr><td>${key}</td><td>${formatValue(value)}</td></tr>`)
      .join('');

    // Shown ABOVE the score, not below it: the notice changes how the number
    // should be read, so it has to be seen before the number, not after.
    const refusal = excursionNotice(ptScore.excursion_reason);
    const refusalEl = el('pt-score-excursion');
    if (refusalEl) {
      refusalEl.hidden = refusal === null;
      refusalEl.textContent = refusal ? refusal.text : '';
      refusalEl.className = refusal && refusal.impossible ? 'excursion-impossible' : '';
    }
    const notice = unmeasuredNotice(ptScore.unmeasured, ptScore.n_scored);
    const noticeEl = el('pt-score-unmeasured');
    if (noticeEl) {
      noticeEl.hidden = notice === null;
      noticeEl.textContent = notice ? notice.text : '';
    }
  }

  // The score panel with no composite to show, for a reopened stored trial.
  // The panel stays up because the out-of-plane note, the "Check this trial"
  // line and the metric list are inside it; everything that belonged to a
  // score (zone, breakdown, the two notices) is cleared, so nothing from the
  // last scored trial is left under this one.
  function renderNoPtScore(text) {
    el('pt-score').hidden = false;
    el('pt-score-value').textContent = text;
    const zoneEl = el('pt-score-zone');
    zoneEl.hidden = true;
    zoneEl.textContent = '';
    const zoneNote = el('pt-score-zone-note');
    if (zoneNote) { zoneNote.hidden = true; zoneNote.textContent = ''; }
    el('pt-score-breakdown').innerHTML = '';
    const breakdownLabel = el('pt-score-breakdown-label');
    if (breakdownLabel) breakdownLabel.hidden = true;
    for (const id of ['pt-score-excursion', 'pt-score-unmeasured']) {
      const node = el(id);
      if (node) { node.hidden = true; node.textContent = ''; }
    }
  }

  function onState({ code, calm_s, drift_deg, settle_s = 0 }) {
    latestSettleS = settle_s;
    const g = el('guide');
    g.className = CLASSES[code];
    g.textContent = code === 1 ? `HOLDING ${calm_s.toFixed(1)}s` : STATES[code];
    // Drawn BEFORE the Settled early-return below, so a completed trial ends
    // on a full bar rather than frozen at whatever the last tick showed.
    // How much longer, which the state label alone cannot say.
    const prog = progressOf({ stateCode: code, calmS: calm_s, settleS: settle_s });
    const bar = el('guide-progress');
    const fill = el('guide-progress-fill');
    const plabel = el('guide-progress-label');
    bar.hidden = prog === null;
    plabel.hidden = prog === null;
    if (prog) {
      // A reset must READ as a reset. Animating a shrink would make a lost
      // hold look like a slow one, which is the opposite of the feedback the
      // operator needs, so the transition is suppressed when the bar falls.
      const prev = parseFloat(fill.dataset.fraction || '0');
      fill.style.transition = prog.fraction < prev ? 'none' : '';
      fill.dataset.fraction = String(prog.fraction);
      fill.style.width = `${(prog.fraction * 100).toFixed(1)}%`;
      plabel.textContent = prog.label;
    }

    // Audio. Purely additive: the progress bar above already carries the same
    // information, so a muted phone loses nothing.
    //
    // The hold and the settle need DIFFERENT cues, which the first version of
    // this got wrong. A per-second beep cannot fire during the hold at all:
    // calm_s tops out at 0.95 before the state becomes Ready, so
    // Math.floor(calm_s) is always 0 and no second is ever completed. The
    // hold is edge-signalled instead -- it is under a second long, so what the
    // operator needs is "it started counting" and "release now", not a count.
    if (code === 1 && lastCode !== 1) cues.tick();          // hold began or restarted
    if (code === 2 && lastCode !== 2) cues.ready();          // ready to release

    // Settling IS longer than a second, so it counts.
    if (code === 3) {
      for (let i = 0; i < beepsDue(beepedSeconds, settle_s); i += 1) cues.tick();
      beepedSeconds = wholeSeconds(settle_s);
    } else {
      beepedSeconds = 0;
    }
    lastCode = code;

    // The limb has been still for SETTLE_TARGET_S and the core has decided
    // the trial is done. Ending it here rather than in the worker keeps the
    // decision in one place (session.rs) and its DOM effects in another.
    if (code === 4) {
      releasedAt = null;
      beepedSeconds = 0;
      el('settle-alert').hidden = true;
      // Longer and lower than a tick, so completion is distinguishable
      // without counting -- the one cue the operator may act on while looking
      // at the patient rather than the screen.
      cues.complete();
      endTrial({ endedManually: false });
      return;
    }

    // Advisory prompt for a limb that will not settle. Timed in JS rather
    // than the core because it has no protocol meaning -- putting it in
    // session.rs would imply it were part of the measurement.
    if (code === 3) {
      releasedAt ??= Date.now();
      const alert = noSettleAlert({
        sinceReleaseS: (Date.now() - releasedAt) / 1000,
        settleS: settle_s,
      });
      el('settle-alert').textContent = alert ?? '';
      el('settle-alert').hidden = alert === null;
    } else {
      releasedAt = null;
      el('settle-alert').hidden = true;
    }
    // Both gates are surfaced separately: the corrective action for motion
    // and for drift differ, so "it failed" is not enough for the clinician
    // (task-6 dispatch, requirement 2).
    // No-break spaces keep each number with its unit; a narrow gate may wrap
    // only at the slash, never leave a lone "s" on its own line.
    el('calm').textContent = `${calm_s.toFixed(2)} s / 0.95 s`;
    el('drift').textContent = `${drift_deg.toFixed(2)}° / 5.00°`;
  }

  // `m` is the worker's whole `result` message (capture.js forwards it
  // unpicked). nextOutcome carries every field it knows onto the action;
  // rebuilding the event here from three positional arguments is how the
  // rest were once lost.
  function onResult(m) {
    const { latched, action } = nextOutcome(faulted, m);
    faulted = latched;
    const p = m.params;
    // RETAIN, never overwrite (fix C1). This was an unconditional
    // `exportSession = session`, and on the normal completion path -- the
    // only completion path -- `session` is ALREADY `null` by the time this
    // runs, because the Stop handler nulled it synchronously one task
    // earlier. That assignment therefore threw away the handle the Stop
    // handler had just captured, and nothing was ever persisted. See
    // `retainExportHandle` above for the full consequence list.
    exportSession = retainExportHandle(exportSession, session);
    // Nulled on every terminal outcome (result, error, and the Stop
    // handler below) so a fresh Start never reuses a finished session.
    session = null;
    if (!action) return; // a fault already latched this trial -- ignore the bounce
    el('guide').className = '';
    el('guide').textContent = 'scored';
    drawWaveform(action.trajectory);
    renderPtScore(action.ptScore);
    // Everything on this screen is the LIVE pass. The record persisted below
    // holds the analysis pass when there is one, so the line says both.
    el('pt-score-label').textContent = LIVE_SCORE_LABEL;
    showParamSelectFor(p);
    renderResult(p);
    renderConvention(captureConventionNote({
      analysisStored: action.paramsDetrended != null,
      refusal: action.detrendedRefusal,
      scoringQuality: action.scoringQualityDetrended,
    }));
    renderLateral(action.lateralMotion, action.lateralSwing);
    renderAxisFit(action.axisFit);
    renderMetricList(p, action.ptScore);
    showExportControls();
    resetToIdle();

    // Persist the scored trial (task-6): fire-and-forget from the render
    // path's point of view -- the operator must not wait on an IndexedDB
    // round trip to see their result -- but every failure is still surfaced
    // rather than swallowed, since a trial that silently fails to save is
    // exactly the durability gap this task closes. `capture` is pinned to a
    // local before any later trial's onResult can reassign `exportSession`.
    const capture = exportSession;
    if (capture) {
      // Incremented HERE, synchronously, the instant this decides a trial is
      // going to be persisted -- not inside persistTrial after its first
      // await (fix round 3; that placement, from fix round 1, left exactly
      // this gap open). onResult is sensor-driven, not a click, so it can
      // fire at any moment regardless of what the session-bar buttons show;
      // from this line until the chain below fully settles, both buttons
      // must read as busy, or a Close tap in this window can null
      // `currentSession` before persistTrial ever runs, crashing it on
      // `currentSession.id` before the trial is written anywhere at all.
      //
      // The decrement lives in a single `.finally()` on the WHOLE chain
      // (exportJsonl -> persistTrial), not split between persistTrial's own
      // finally and a `.catch()` here: persistTrial no longer touches the
      // count itself (see its doc comment) specifically so there is exactly
      // one increment and exactly one decrement per trial, however the
      // chain settles. Pairing an increment made here with a decrement that
      // might fire from either of two different places, depending on WHERE
      // the chain fails, is how a shared counter drifts.
      //
      // LEAK SAFETY (fix I1). Nothing between the `++` below and the
      // `.finally()` that pairs with it may be able to throw synchronously.
      // Before C1 was fixed this path was unreachable, so the hazard was
      // latent; it is not any more. Two things enforce it:
      //
      //  - `capture.exportJsonl()` is invoked INSIDE the chain, via
      //    `Promise.resolve().then(...)`, rather than being called directly
      //    to start it. A handle whose `exportJsonl` is missing or throws
      //    (capture.js's early-exit stubs, reachable by denying the motion
      //    permission) would otherwise throw a TypeError before `.finally()`
      //    was ever attached -- leaving the count permanently above zero,
      //    both session buttons wedged, and the session impossible to export
      //    at all short of a page reload. capture.js's `neverStartedHandle`
      //    fixes that at the source; this keeps it fixed for any future
      //    handle shape.
      //  - `refreshExportLock()` is called AFTER the chain is constructed,
      //    not before. The decrement is registered by then, so however that
      //    DOM call behaves the count still comes back down.
      sessionBusyCount++;
      Promise.resolve()
        .then(() => capture.exportJsonl())
        .then((rawJsonl) => persistTrial(p, action.trajectory, rawJsonl, action.ptScore,
                                         action.paramsDetrended, action.ptScoreDetrended, action.lateralMotion,
                                         action.detrendedRefusal, action.scoringQuality,
                                         action.scoringQualityDetrended, action.provenance, action.axisFit,
                                         action.lateralSwing))
        // Detached: a failure to draw the leg's score is not a failure to
        // save, and it must not hold the export lock.
        .then(() => { void renderPublishedFor(currentSession && currentSession.id, currentSide).catch(() => {}); })
        .catch((err) => {
          el('session-status').textContent =
            `trial was scored but NOT saved: ${err instanceof Error ? err.message : String(err)}`;
        })
        .finally(() => {
          sessionBusyCount--;
          refreshExportLock();
        });
      refreshExportLock();
    }
  }

  // The two onError cases read differently on purpose (task-6 dispatch,
  // requirement 3): 'unscorable' is an expected clinical outcome -- the
  // trial genuinely had no usable swing -- and should read as such, not as
  // a fault. Any other reason means something broke and is presented as an
  // error. Either way capture is no longer running: a fault can arrive
  // while the batch/flush loop is still live (e.g. the worker threw
  // mid-trial), so stop it rather than leaving devicemotion samples
  // flowing into a dead worker. `session` is nulled synchronously below,
  // before the `finish` this triggers can reply -- see `nextOutcome`'s doc
  // for why that reply must still be caught by the latch, not relied on
  // to arrive too late to matter.
  function onError(reason) {
    const { latched, action } = nextOutcome(faulted, { type: 'error', reason });
    faulted = latched;
    // Captured before `session.stop()`/nulling below, same reasoning as
    // onResult -- the raw log is most valuable to export precisely when the
    // trial did NOT score cleanly. Retained rather than assigned for the same
    // reason as onResult: a fault can arrive AFTER the Stop handler already
    // nulled `session`, and must not erase the handle Stop captured.
    exportSession = retainExportHandle(exportSession, session);
    session?.stop();
    session = null;
    if (!action) return; // a fault already latched this trial -- ignore the bounce
    const g = el('guide');
    if (action.kind === 'unscorable') {
      g.className = 'unscorable';
      g.textContent = 'NOT SCORABLE\nno usable swing -- kept for review';
      // Nothing was scored: the previous trial's quality notes must not sit
      // under this one.
      renderLateral(undefined);
      renderAxisFit(undefined);
      // Persist the unscored recording rather than dropping it (2026-09-15):
      // "measure everything, flag out-of-range, never exclude" at the most
      // basic level -- the raw accel+gyro is exactly what the SSR sensor
      // validation needs, and an unscorable trial used to vanish the instant
      // the next Start ran (which nulls exportSession). Only 'unscorable'
      // persists; a genuine 'fault' (the else branch) still must not.
      //
      // Mirrors onResult's chain and its busy-counter discipline EXACTLY (see
      // that function's doc comment): ONE synchronous sessionBusyCount++ the
      // instant we commit to persisting, the whole exportJsonl -> persistTrial
      // chain, and ONE decrement in a single .finally() with refreshExportLock
      // after. exportJsonl is invoked INSIDE the chain (never called to start
      // it before .finally() is attached) so a throwing handle cannot leak the
      // count. params/ptScore are null -- persistTrial and makeTrialRecord
      // store that as `scorable: false`, params null.
      const capture = exportSession;
      if (capture) {
        sessionBusyCount++;
        Promise.resolve()
          .then(() => capture.exportJsonl())
          .then((rawJsonl) => persistTrial(null, null, rawJsonl, null, null, null, null))
          .catch((err) => {
            el('session-status').textContent =
              `unscorable trial NOT saved: ${err instanceof Error ? err.message : String(err)}`;
          })
          .finally(() => {
            sessionBusyCount--;
            refreshExportLock();
          });
        refreshExportLock();
      }
    } else {
      g.className = 'fault';
      g.textContent = `ERROR\n${action.reason}`;
    }
    showExportControls();
    resetToIdle();
  }

  let clinicalStartGen = 0;
  el('start').addEventListener('click', async () => {
    // Synchronous, and before every `await` below: iOS only permits an
    // AudioContext to start inside a user gesture, and the first await ends
    // that window.
    cues.unlock();
    // Same rule, same reason, for motion access: the request is STARTED here,
    // before the IndexedDB awaits below, and its promise handed to
    // startCapture. Requesting it after those awaits (as startCapture used to)
    // runs outside the gesture, where iOS may refuse or throw.
    const permission = requestMotionPermission();
    // This tap's token. A rapid Start -> Stop -> Start while the iOS prompt
    // is up leaves two starts in flight; only the newest may touch the UI or
    // keep its capture, the older one closes its own handle on resolve.
    const gen = ++clinicalStartGen;
    const live = () => gen === clinicalStartGen;
    // Shown before the first await so a double tap cannot start two captures.
    el('start').hidden = true;
    el('stop').hidden = false;
    try {
      // Recording never waits on a participant or a leg. With no participant
      // set, the trial is filed as unassigned under the built-in QUICK-TEST
      // participant -- kept and exported, left out of per-person trends -- so
      // a trial always has somewhere to be saved. The leg stays optional and
      // is stored as "not set".
      if (!currentPatient) {
        await ensureSessionReady();
        const patient = (await getOne(db, STORES.patients, QUICK_TEST_PATIENT_ID)) ?? makeQuickTestPatient();
        await put(db, STORES.patients, patient);
        await applyParticipantAction({ type: 'select', patient });
      }
    } catch (err) {
      if (!live()) return;
      const g = el('guide');
      g.className = 'fault';
      g.textContent = `ERROR\ncould not prepare the session: ${err instanceof Error ? err.message : String(err)}`;
      resetToIdle();
      return;
    }
    if (!live() || el('stop').hidden) return; // superseded or stopped while preparing
    faulted = false; // fresh trial: the previous trial's latch must not carry over
    setResultVisible(false);
    el('waveform-wrap').hidden = true;
    el('pt-score').hidden = true;
    hideExportControls();
    exportSession = null; // the previous trial's export must not survive into a new one
    lastTrajectory = null;
    el('calm').textContent = '—';
    el('drift').textContent = '—';
    // Nulled BEFORE the await, not just reassigned after it: startCapture can
    // reject or hang at the iOS permission prompt, and leaving the PREVIOUS
    // trial's handle in `session` across that window means a Stop tap (or an
    // onError) would capture and act on a finished trial's session as though
    // it were the one just started.
    session = null;
    let handle;
    let adopted = false;
    try {
      // A refused permission is reported through onError (shown as ERROR,
      // UI reset to idle) and returns a never-started handle.
      // Until this capture is adopted as `session`, its callbacks are gated on
      // the token, so a superseded start (e.g. its own permission refusal)
      // can never drive the newer trial's screen. Once adopted they always
      // flow, exactly as before: a late result/unscorable for a trial the
      // operator just stopped must still be persisted even if Start was
      // tapped again in the meantime.
      const ok = () => adopted || live();
      handle = await startCapture({
        onState: (m) => { if (ok()) onState(m); },
        onResult: (...a) => { if (ok()) onResult(...a); },
        onError: (r) => { if (ok()) onError(r); },
        permission,
      });
    } catch (err) {
      if (live()) onError(err instanceof Error ? err.message : String(err));
      return;
    }
    if (!live() || el('stop').hidden) {
      // Stop (or an onError) ended this trial while startCapture was still
      // pending -- e.g. during the iOS prompt. Do not let the capture run on
      // headless with no Stop button.
      handle.close?.();
      return;
    }
    adopted = true;
    session = handle;
  });

  // Ends the trial. Called by the Stop button AND by the settle auto-stop --
  // ONE implementation, because two paths that both finish a trial would
  // drift, and this one carries the C1 ordering below.
  //
  // `endedManually` is recorded for the capture-quality classification: a
  // trial the operator ended and one that self-terminated are different
  // clinical artefacts even when the waveforms look alike.
  function endTrial({ endedManually }) {
    if (el('stop').hidden) return; // no trial in flight
    lastEndedManually = endedManually;
    lastSettleS = latestSettleS;
    // THE fix for C1, and the half that actually recovers the handle.
    //
    // This is the normal way a trial completes: it posts `finish` to the
    // worker, whose `result` reply arrives one task later and drives
    // onResult. But this nulls `session` SYNCHRONOUSLY, so onResult ran with
    // `session === null` and had nothing left to capture. Capturing here,
    // before the nulling, is what gives onResult a handle to retain -- and
    // `retainExportHandle` up there is what stops onResult's later `null`
    // from undoing it. Neither half works alone.
    exportSession = retainExportHandle(exportSession, session);
    session?.stop();
    session = null;
    el('stop').hidden = true;
    el('start').hidden = false;
  }

  el('stop').addEventListener('click', () => endTrial({ endedManually: true }));
}
