// Session export. These files are the archive of record -- IndexedDB is a
// cache that the platform may erase.
//
// One .jsonl per trial, byte-for-byte as the Rust exporter produced it, plus
// one .json manifest. No zip: navigator.share takes an array of files, and a
// loose .jsonl replays through the desktop pipeline directly, where an archive
// would have to be extracted first.

import { PARAM_FIELDS } from './session-store.js';
import { buildMasCsv } from './mas-csv.js';
import { MAS_FIELDS } from './mas-store.js';

function stamp(ms) {
  return new Date(ms).toISOString().replace(/[-:]/g, '').replace(/\..+/, '');
}

// clinic_patient_id is unconstrained free text -- db.js keys patients by a
// UUID and never validates the field, and there is no app.js form yet to add
// its own constraint. This module is the only place that turns it into a
// filename, and that filename reaches new File(...), an <a download>
// attribute, and an iOS share sheet, each of which treats "/", a leading
// ".", and non-ASCII differently. Collapse anything outside [A-Za-z0-9_-]
// into a single "_" so the result is safe everywhere, and never let it
// sanitise away to nothing -- an export must never end up with a nameless or
// empty-stemmed file.
function sanitizeForFilename(raw) {
  const cleaned = String(raw ?? '').replace(/[^A-Za-z0-9_-]+/g, '_');
  return cleaned || 'unknown-patient';
}

export function buildExportFiles({ session, patient, trials, masRecords = [] }) {
  if (!trials || trials.length === 0) return [];
  const patientPart = sanitizeForFilename(patient.clinic_patient_id);
  const base = `pendulastic-lateral-${patientPart}-${stamp(session.timestamp)}`;

  const files = trials.map((t, i) => ({
    name: `${base}-trial${i + 1}.jsonl`,
    type: 'application/x-ndjson',
    // Verbatim. Re-encoding would introduce a second implementation of a
    // contract whose every failure mode is silent.
    text: t.raw_jsonl,
  }));

  // Emitted only when there is at least one assessment. A header-only file
  // is not harmless: append_mas_score() would read it, find no rows, and the
  // clinician would have an empty artifact suggesting MAS was collected.
  if (masRecords.length > 0) {
    files.push({
      name: `${base}-mas.csv`,
      type: 'text/csv',
      text: buildMasCsv(masRecords),
    });
  }

  const manifest = {
    // v3 adds capture_protocol_version and settle_target_s to each trial.
    // Bumped rather than widened in place: a consumer must
    // not be handed a different shape under an unchanged version string.
    // v4 adds excluded_at / excluded_reason / quick_test to each trial.
    // Bumped rather than widened in place: a consumer must not be handed a
    // different shape under an unchanged version string.
    // v5 adds `scorable` to each trial and allows `params: null` for an
    // unscored recording (an SSR staircase or any non-swing kept for its raw
    // log). Consumers that read the raw JSONL (bench_rescore.py, ssr_extract.py)
    // are unaffected; a manifest reader must treat null params as "not scored".
    // v6 adds `research` to each trial: true for a deliberate raw research
    // recording from the gated bench recorder, false (or absent) otherwise.
    // v7 adds `score_formula_id` and `scoring_footing` to each trial (crate
    // 0.4.0 moved the app onto the reference footing). null = not recorded:
    // a trial scored before the fields existed, or a live trial stored before
    // PR #133, when the page dropped them whatever footing scored it.
    // v8 adds `axis_fit` to each trial: how the scored replay's flexion-axis
    // fit ended, with its flag codes. null = not reported (an older record or
    // wasm, or a fit that took no sample); the export does not tell those
    // apart, the stored record does (the key is absent for an older wasm).
    // v9 adds `published` to each trial: the seven parameters of the published
    // PT score (Popovic-Maneski 2018, eq. 1) plus N_no_window. null = not
    // recorded (an older record or wasm). The score itself is not exported:
    // it belongs to a leg (the mean of its trials) and to a reference that
    // can move.
    // Pendulastic Lateral's own schema. Its trials carry `lateral_swing`
    // beside the main app's v9 fields. A different name, not a v10: the
    // main app must refuse this file and this app must refuse the main
    // app's, so a session is never read by the app that did not record it.
    schema: 'pendulastic-lateral/session-export/v1',
    app: 'pendulastic-lateral',
    exported_at: new Date().toISOString(),
    // A session-level default; the trial-level value below is the one that
    // is actually true if the app updated mid-session.
    algorithm_version: trials[0].algorithm_version,
    // Session-level default, exactly as algorithm_version above: the
    // per-trial value below is the one that is true if the app updated
    // mid-session.
    capture_protocol_version: trials[0].capture_protocol_version ?? 1,
    patient: { clinic_patient_id: patient.clinic_patient_id },
    session: { id: session.id, timestamp: session.timestamp },
    trials: trials.map((t, i) => ({
      file: `${base}-trial${i + 1}.jsonl`,
      side: t.side,
      timestamp: t.timestamp,
      // Each trial record carries its own algorithm_version -- a session is
      // not guaranteed to complete under a single app version, so this must
      // not be assumed to match the session-level field above.
      algorithm_version: t.algorithm_version,
      // Which formula and replay footing scored this trial. Carried so an
      // importing device's trends keep the footings apart (owner decision Q2).
      score_formula_id: t.score_formula_id ?? null,
      scoring_footing: t.scoring_footing ?? null,
      capture_quality: t.capture_quality,
      // Absent means 1: a trial recorded before this field existed must keep
      // protocol 1 rather than being relabelled on its way out.
      capture_protocol_version: t.capture_protocol_version ?? 1,
      settle_target_s: t.settle_target_s ?? null,
      release_idx: t.release_idx,
      unmeasured: t.unmeasured || [],
      drift_correction: t.drift_correction || 'live',
      // Why a trial stored the live convention: the core's refusal code, or
      // 'not_available' (wasm predated the analysis convention). null when
      // the analysis pair was stored and on trials older than the field.
      analysis_refusal: t.analysis_refusal ?? null,
      // Drift correction used and quality flags; null = not reported.
      scoring_quality: t.scoring_quality ?? null,
      release_override_idx: t.release_override_idx,
      // The exclusion travels WITH the trial rather than removing it. A
      // reader that wants the clinician's own count filters on this; a
      // reader auditing what was captured still sees everything that was.
      excluded_at: t.excluded_at ?? null,
      excluded_reason: t.excluded_reason ?? null,
      quick_test: Boolean(t.quick_test),
      // null = not measured; never defaulted to zeros.
      lateral_motion: t.lateral_motion ?? null,
      // The axis fit's report and flag codes. null = not reported (an older
      // record or wasm, or the core had none); never "no flags".
      axis_fit: t.axis_fit ?? null,
      // False only for a recording the engine could not score. Absent means
      // scorable: a trial recorded before this field existed had params.
      scorable: t.scorable ?? true,
      // True only for a deliberate raw research recording. Absent means false.
      research: Boolean(t.research),
      // The 20 scalars only. The composite score and zone are derived at read
      // time against the current HEALTHY_REF, which is still being
      // recalibrated -- exporting one would freeze a moving reference. `null`
      // for an unscored recording: a reader must not coerce it to zeros, which
      // would read as "measured, and healthy".
      params: t.params == null ? null : Object.fromEntries(PARAM_FIELDS.map((k) => [k, t.params[k]])),
      published: t.published ?? null,
      // The eighth parameter and its parts (lateral_swing.rs). null = not
      // measured, or a record from a wasm without the export.
      lateral_swing: t.lateral_swing ?? null,
    })),
    // The same rows as the CSV, projected through MAS_FIELDS so the two are
    // generated from one source in one pass and cannot disagree.
    mas: masRecords.map((r) => Object.fromEntries(MAS_FIELDS.map((k) => [k, r[k] ?? '']))),
  };
  files.push({ name: `${base}-manifest.json`, type: 'application/json', text: JSON.stringify(manifest, null, 2) });
  return files;
}

// Saves one file through a download anchor -- the only fallback that works in
// Safari, where showSaveFilePicker does not exist.
//
// The three orderings below are load-bearing, not style. An anchor that is
// never inserted into the document is ignored outright by some browsers, and
// revoking the object URL in the same synchronous tick as the click can pull
// the blob out from under a download that has been queued but not yet
// started. Either failure is SILENT: `shareFiles` still returns 'downloaded',
// the caller's compare-and-swap passes, and the session is marked exported
// with nothing having left the device. These files are the archive of record
// -- IndexedDB is a cache the platform may erase -- so a download that
// no-ops is the worst single outcome on this path.
//
//   1. append BEFORE click   (an unattached anchor may be ignored)
//   2. remove AFTER click    (never leave nodes behind in the document)
//   3. revoke on a LATER TICK (never race the download the click started)
//
// `documentRef`/`urlRef` are injectable purely so the ordering above can be
// pinned by a test under `node --test`, which has no DOM.
// A file is { name, type } plus EITHER `text` (a string) or `blob` (binary,
// e.g. a rendered PNG). One accessor for both so the share and download paths
// cannot diverge -- a second sharing implementation is exactly the duplication
// that let an export silently no-op before.
function partsOf(file) {
  return [file.blob ?? file.text];
}

export function downloadViaAnchor(file, { documentRef, urlRef } = {}) {
  const doc = documentRef ?? globalThis.document;
  const urls = urlRef ?? globalThis.URL;
  const url = urls.createObjectURL(new Blob(partsOf(file), { type: file.type }));
  const a = doc.createElement('a');
  a.href = url;
  a.download = file.name;
  doc.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => urls.revokeObjectURL(url), 0);
}

export async function shareFiles(files, { navigatorRef = navigator, documentRef, urlRef } = {}) {
  // Safety-critical: task 6 gates session-close on export succeeding. A
  // no-op that returned 'downloaded' would let a session be marked exported
  // with no byte ever having left the device, defeating the durability
  // design. Throw rather than return a value a caller could mistake for
  // success -- do not depend on the call site's own `files.length === 0`
  // guard being remembered forever.
  if (!files || files.length === 0) {
    throw new Error('shareFiles called with no files to share');
  }
  const fileObjs = files.map((f) => new File(partsOf(f), f.name, { type: f.type }));
  if (navigatorRef.canShare && navigatorRef.canShare({ files: fileObjs })) {
    await navigatorRef.share({ files: fileObjs, title: 'Pendulastic Lateral session' });
    return 'shared';
  }
  // showSaveFilePicker does not exist in Safari; a download anchor is the
  // only fallback that works there. See downloadViaAnchor above for why its
  // append/click/remove/deferred-revoke ordering is safety-critical.
  for (const f of files) downloadViaAnchor(f, { documentRef, urlRef });
  return 'downloaded';
}
