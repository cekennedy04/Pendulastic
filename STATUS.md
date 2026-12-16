# Pendulastic status

**This is the single source of truth for what is being worked on.** Read it before
starting; update it in the same PR that changes a workstream's state. Dated notes in
`docs/reports/` are history, not status. Last full review: 2026-11-30.

## Order of work (supervisor, 2026-11-18)

1. **First goal: a tracking-validated app.** "Validated" means the app's angle is shown to
   track the limb. No MAS matching and no MAS claims for the phone.
2. **Validation steps, in order:** (a) encoder fixture, free pendulum; (b) leg phantom on
   the same encoder; (c) added weights; (d) comparison with OptiTrack on people.
3. **Supervisor's extra asks:** control data under PT 0.2; a trajectory at lambda 1.4 in
   the knee model; lateral swing as a new PT parameter; "parameter weights" (meaning not
   yet clarified); later, gait with two IMUs.
4. **Everything else sits behind the above**, including the neuromech emulator and rig,
   which was the top priority until 2026-11-18 (owner, 2026-11-10).

## Next

1. **The live app was redeployed from `main` on 2026-12-08** (owner approved), build
   `14247cbd3e7d` at `e985f60` (PR #161): it shows the PT score as published and no longer
   shows the five-term score. iPhones must close and reopen the app to pick it up; a phone
   still on the old build cannot import a new (v9) export. Previous deploy: 2026-11-30,
   build `71d103620fd7` at `bf8eb16`.
2. **Owner: supply the bench details for the first encoder session** (list under "Open
   decisions"). The analysis refuses or flags a session without them.
3. **Supervisor: confirm or change the acceptance limits** before session S1. As proposed
   they fail a perfect synthetic sensor on A5, A7 and Z*.
4. **Print the fixture parts and run the pilot checks**
   (`fixture_cad/PRINT_GUIDE.txt`, `docs/bench/ENCODER_PENDULUM_PILOT_RUN_SHEET.md`), then
   **pilot P0 and S1** on the free pendulum (`docs/bench/FREE_PENDULUM_ENCODER_RUN_SHEET.md`).
   Nothing has been printed, and no board or phone has run the fixture programs. No bench
   session with the encoder fixture is recorded in the repo yet. Owner still to supply: the
   C-clamp's opening and reach, the table's thickness, and a table with a square corner.
   The parts to print are version 13 (#174), which needs no drill.
5. **No further redeploy** without the owner's separate yes.
6. **Pendulastic Lateral (new app, 2026-12-09, owner request): PR #168, branch
   `claude/pendulastic-lateral-179691573112290`, merged 2026-12-11; no deploy is recorded
   here.** Lateral swing is an eighth
   PT parameter. It is a separate app in `webapp-lateral/` with its own Vercel project
   `pendulastic-lateral`. Pendulastic itself is unchanged.
   A first deploy needs the owner's separate yes. See 2.3.

## Quality bar (owner, 2026-11-11)

This is clinical-measurement software. A change to the scorer, the AHRS filter or rig
scoring lands alone, with: corpus before/after and every changed trial explained; the
Rust core run on real trials, not only read; parity checks across Python, Rust and C#;
an independent review by someone who did not write it; and a version bump when reported
scores move. "Not verified" is stated, never implied.

## Open decisions

### Owner

Validation:

- **Bench details for the first encoder session:** encoder model, counts per revolution,
  log rate, log format (and DAQ), and the measured phone radius on the arm. Checklist:
  `docs/bench/FREE_PENDULUM_ENCODER_ANALYSIS.md`, "What must be recorded at the bench".
- **Whether stored corpus trials are re-scored on the phone clock** (#137 recommends the
  phone clock for tick placement, as its own versioned loader change). If yes, whether
  `HEALTHY_REF` is re-derived.
- **The gyro-bias calibration** (#137): the phone clock also changes when the pre-release
  bias calibration fires. The corpus does not show that calibration to help on either
  clock. Keep, gate harder or remove; the shipped core has the same rule.
- **How a swing where the app takes no zero pose counts** in the encoder analysis. Today
  it is "not analysed" and counted on its own line.
- **Any further redeploy of the live app** after the one on 2026-12-08.
- **PR #128** (scorer period fallback): on hold since 2026-11-19, now conflicting with
  `main`. See "Open PRs".
- **Dropped OptiTrack frames distort the optical PT score**
  (`docs/reports/2026-11-18-pt-score-disagreement-diagnosis.md`). Options: fill short gaps
  in the analysis layer, make the scorer indifferent to them (Python, Rust and C# with
  parity), or use low-gap takes only. #135 fills gaps in its own analysis only; nothing
  is adopted in the loader or scorer. **Fill limits for the paired comparison (owner,
  2026-12-04: proceed with the recommendation):** two named limits in
  `optitrack_gap_fill.py` (`docs/reports/2026-12-04-paired-validation-gap-limit.md`). PT and
  parameters from the optical curve: `MAX_FILL_GAP_S` = 0.5 s. Waveform tracking: unchanged from
  main (a grid point is bridged only within 0.05 s of a tracked frame); the tracking figures do
  not move (sensor median RMSE 3.86 deg, bias -0.42, limits -9.95/+9.10, hold 132 of 145; app 4.79,
  -3.44), because scoring tracking against a line across a long gap measures the
  interpolation. Verdict kappa against the phone on the same 130 well-tracked trials: 0.61 as
  recorded, 0.76 at 0.25 s, 0.91 at 0.5 s, 0.92 with every gap filled. Cost: punch-out at 0.5 s
  gives p90 |dPT| 0.029 and 2 of 324 positions crossing the 0.2 line (max 0.64); 7 of 281 takes
  still keep an in-swing gap above 0.5 s.
- **`HEALTHY_REF` derivation no longer reproduces** (side finding of #135):
  `derive_healthy_ref.py` on `main` gives 55 trials from 8 participants and different
  medians. The shipped reference is 37 trials, 11 legs, 7 people, derived before the
  OptiTrack loader fix (#127). Nothing is changed.

Older, still open:

- **Purging `refs/pull/90` on GitHub**, which still holds commits with clinical fields.
  Both branches that carried them are deleted.
- **Whether to ship more re-centred rig files.** 31 more scenarios that are refused at
  1:1 would pass the guard re-centred (`library_recentred/INDEX.csv`); not shipped.
- **`MIN_HINGE_CONDITIONING`** (0.90 in `optitrack_knee_axis.py`, never derived): after
  the loader fix it marks only gross out-of-plane motion. Keep or move.
- **Rig library look-alikes:** keep or drop the three allowlisted sets in
  `scenarios.DUPLICATE_ALLOWED`; refit or drop `B-mixed` (renders the same swing as
  `A-P1p`).
- **New host for the web app.** The owner is leaving Vercel; `pendulastic.com` was not
  bought. The app is still at `pendulastic-app.vercel.app`.
- **Try the single-file USB build on one Android phone** (`docs/reference/offline-usb.md`).

### Supervisor

- **Acceptance limits A1 to A9**
  (`docs/plans/2026-11-18-001-plan-free-pendulum-encoder-weight-validation.md`, section 8).
  All are PROPOSED. On the clean synthetic session with a perfect sensor, A5, A7 and Z*
  fail (#134, #138).
- **Whether the gain limit (A3, 0.97 to 1.03) applies to the smoothed or the unsmoothed
  angle.** The app's EMA has a gain of 0.93 to 0.94 at 0.81 to 0.88 Hz, so the limit fails
  by construction on the smoothed angle at those frequencies (#136).
- **Whether error is absolute or lag-removed.** The analysis reports both.
- **The meaning of "parameter weights".**

### Open technical questions

- **Gain shortfall on damped 20 deg swings in the encoder analysis** (#138, synthetic).
  It is the size of a zero-instant offset of about 10 ms. Whether that is the app's zero
  pose or the analyser's reading of its instant is not determined. To be settled at the
  bench.
- **Frequency reads 3 to 6% high on two-cycle swings** in the same analysis. Unexplained.
- **Whether filling OptiTrack gaps of 0.25 to 0.5 s reflects the true motion.** The
  control result under 0.2 depends on it (see 2.1). Punch-out test on 27 nearly whole takes
  from 5 participants (`docs/reports/2026-12-02-optitrack-gap-fill-validation.md`): up to
  0.25 s the PT score moves by 0.006 or less on 90% of positions and crosses no line; at
  0.5 s by 0.029 or less on 90%, with 2 of 324 positions crossing 0.2. Few, clean donors.
  Paired IMU validation re-run at 0.5 s with the limit swept: see "Dropped OptiTrack frames" above.
  The loader and scorer stay unchanged.
- Both #138 questions are on the Python reference replay. Whether the shipped app does
  the same is not checked.

### Not started

- Parameter weights.

## 1. Tracking validation

### 1a. Encoder fixture, free pendulum — ANALYSIS MERGED, NO BENCH DATA

- **Plan and run sheet (#123):**
  `docs/plans/2026-11-18-001-plan-free-pendulum-encoder-weight-validation.md`,
  `docs/bench/FREE_PENDULUM_ENCODER_RUN_SHEET.md`. The app's own angle against an encoder
  on a gravity pendulum, phone off the axis, iPhone and Android. It supersedes the
  tilted-rig protocol and run sheet.
- **Analysis (#134, merged 2026-11-30):** `encoder_pendulum_validation.py`
  (`trial`, `session`, `synth`), `encoder_pendulum_synth.py`,
  `docs/bench/FREE_PENDULUM_ENCODER_ANALYSIS.md`. It tracks (app angle against encoder,
  per swing), pairs (which phone trial belongs to which encoder file) and gates (which
  swings can be judged). It does not attribute a fault to the app; that was removed until
  bench data exists.
- **Tested on synthetic data only.** No hardware was involved.
- **Phone angle:** the Python reference replay with `REFERENCE_REPLAY_CONFIG` (footing
  `ref-100hz-ema0.5-flexrec`). It is not the shipped wasm.
- **Verdicts:** one line per criterion (A1 to A5, A7, A9*, plus L* lag and Z* zero-pose
  fall, which are not in the plan). Overall per phone: FAIL > UNRESOLVED > INCOMPLETE >
  PASS. Exit codes say whether the analysis ran, not what it found; a FAIL exits 0.
- **All limits and gating thresholds are PROPOSED.** A perfect synthetic sensor fails A5,
  A7 and Z* on the clean session.
- **CI:** `tests/test_encoder_pendulum_validation.py` and
  `tests/test_encoder_pendulum_independent.py` run in the python job.
- **Fixture not built (owner, 2026-12-04).** Hardware design approved by the owner on
  2026-12-04: `docs/plans/2026-12-04-001-design-encoder-pendulum-fixture-hardware.md`
  (bought bearings and shaft, printed brackets, ESP32-S3 logger, optical encoder of 2000 lines
  or more, a separate delay test; no app change). Scope set that day: pendulum only, several
  iPhones, no Android. Encoder model still unknown. Nothing ordered or measured.
- **Pilot fixture, drawn and programmed, not built (2026-12-11).** A simpler pilot than the
  approved design, around the encoder on hand (Orange 3806-OPTI-600-AB-OC, 0.15 deg per
  count; the plan asks for 0.05 deg or better).
  - **Programs (#157 to #160, #162):** `encoder_esp32_csv.py` (reader),
    `encoder_delay_test.py`, `encoder_fixture_hub.py` (laptop hub and phone page),
    `fixture_firmware/encoder_logger` (board program 1.2.0, any Arduino-compatible board),
    `usb_kit/build_usb.py` (copy for another computer; `--replace` updates in place and
    keeps recordings). Run against a simulated encoder and a simulated board only.
  - **Printed parts, version 12 (#173, merged 2026-12-11; replaces version 11, #171, and
    version 9, #166; itself replaced by version 13 below):** in `fixture_cad/`, a plain bracket (170 x 78 x 126 mm) and an arm in
    two 240 mm pieces (`arm.stl` or `arm_M4.stl`, and `arm_lower.stl` with the phone block
    at its tip), joined by two pins and two cable ties: 390 mm from the shaft centre to the
    tip. The pin holes are drilled through both pieces together after tying. The bracket
    sits on a table corner, its lip against the front edge, held by one ordinary C-clamp
    over the side edge. There is no printed clamp. Version 11's one-piece 250 mm arm was
    dropped the same day (owner: the arm has to be long).
  - **Merged 2026-12-16:**
    - **#174, version 13 (current).** The two pins and the drilling are replaced by a printed V ridge
      on the upper arm and a matching groove in the lower piece, held by the same two cable
      ties (owner: no drill). Both arm pieces change; the bracket and the 390 mm length do
      not. Not printed: whether the groove, which prints face down, seats cleanly is unknown.
    - **#175, raw phone motion.** The hub page saves all of the phone's motion with each
      recording, also in the app's export format (`fixture_phone_export.py`), and
      `imu_filter_comparison.py` scores the app's method and seven others against the
      encoder. This is the browser's motion (about 60 samples a second; on an iPhone Apple's
      processed values), not the app's own recording. Run against simulated data only.
      An independent review on 2026-12-16 found nine ways a recording could be wrong or lost
      without warning; all nine were fixed before the merge. Left open from that review: the
      hub does not respond while it works out the delay after Stop; the address it prints can
      be wrong on the laptop's own hotspot; Start stays grey with no reason if the page's
      live connection fails; the run sheet's `--radius-m 0.30` example records a placeholder
      as measured. The page has never run on a real phone.
    - The owner's USB copy was rebuilt on 2026-12-16 from the reviewed #175 branch.
  - **Checked in CAD only:** `fixture_cad/fit_check.py` finds nothing overlapping and 1 mm of
    air round the swing. That 1 mm assumes a size for the metal disc on the encoder, which
    has not been measured.
  - **Estimates, from guessed weights:** about 0.9 swings a second and about 220 deg/s at
    the bottom from 40 deg. How many swings the arm gives is unknown.
  - **Open, from the independent review of version 12:** the coupling on the encoder has not
    been measured. If it holds the arm more than 6 mm off the plate, releases are from 20
    deg only (owner deferred this until she measures it). The table's front face must be
    clear where the arm swings. The bearing load is estimated at 80 to 90 % of the
    encoder's rating with the arm 6 mm off the plate.
  - **Limits:** phone only, no weights (the encoder's own bearing carries the arm); releases
    from 20 and 40 deg only; unclamped, the bracket can tip off the table once the arm and
    phone are on; a bracket that tilts and springs back during a swing is not caught by the
    resting-angle check.
  - **Run sheet:** `docs/bench/ENCODER_PENDULUM_PILOT_RUN_SHEET.md`.

### 1b. Leg phantom — ANALYSIS READY, NO BENCH DATA

- Plan section 5: a leg phantom on the same fixture and encoder.
- A leg phantom gives heavily damped swings. Before #138 the analysis mishandled them: a
  correct session at a damping ratio of 0.3 was refused as a wrong sample rate, and short
  swings read NOT ASSESSED or "not covered".
- **#138 (merged 2026-11-30)** fixes four defects (period check, coverage bound, short swings, a hard end
  tap). No limit value changes. A correct heavily damped session with a perfect sensor
  still fails A3, A5 f, A7 and Z* under the proposed limits. Synthetic, viscous damping
  only.

### 1c. Added weights — PLANNED, NOT STARTED

- The plan has five weights and three release angles on the free pendulum. Criterion A7
  asks for no dependence on weight; the analysis reports it as a slope of RMSE on added
  mass.
- No fixture data.

### 1d. OptiTrack comparison — MEASURED ON THE EXISTING CORPUS

- **Supported claim:** the phone's rotation agrees with OptiTrack shank-plate rotation.
  This is not a claim of knee-angle accuracy.
- **Numbers on `main`** (`docs/reports/2026-11-25-corpus-replay-clock.md`, section 4;
  receive clock): 159 paired trials from 13 participants, 132 where both instruments saw
  the hold. Sensor rotation against shank rotation: RMSE median 3.86 deg. Gain 1.00 and
  r 0.99 are from `docs/reports/2026-11-18-imu-vs-optitrack-validation.md`. App angle after
  the axis fix (#130): RMSE median 4.79 deg, gain 0.93.
- **Phone against OptiTrack, pooled (2026-12-01):** script
  `abstract_imu_optitrack.py` (its write-up is kept locally, outside the repository). Owner's choice: shank rotation primary, knee angle
  secondary. Sensor against shank rotation: RMSE median 3.86 deg (95 % CI 3.08 to 4.25,
  bootstrap over participants), gain 1.00, bias -0.4 deg. App angle against the refit knee
  angle: RMSE median 8.39 deg, bias +7.0 deg (limits -11.8 to +25.8), r 0.991; the thigh
  moves a median of 13.9 deg and the offset rises with it (Spearman 0.56). The knee-angle claim stays unsupported. 12 of the 13
  participants are patients. No abstract text is written beyond two supported sentences.
- **The 2026-11-18 report's app figures** (gain 0.85, RMSE 8.7 deg) are on the axis rule
  before #130. Its sensor figures stand.
- **Replay clock (#137):** corpus recordings are replayed on the desktop receive clock,
  where about 0.79 of in-swing ticks repeat the tick before. On the phone's own clock,
  same 131 trials: sensor RMSE 3.84 to 2.71 deg; app gain 0.931 to 0.935; app RMSE 4.84 to
  5.35 deg with no systematic per-trial change. Not adopted (owner decision above).
- **Smoothing (#136):** the app's EMA has a 72 ms time constant. It passes 0.91 of a 1 Hz
  swing and delays it 63 ms. Corpus gain against shank rotation is 0.93 with the filter and
  0.99 to 1.00 without. The report's corpus tables in sections 1 to 4 are on the receive
  clock. Its conclusion is conditional on the clock. It recommends no filter change.
- **PT score against optics:** the disagreement in the 2026-11-18 report is mostly
  dropped frames distorting the optical score (verdict kappa 0.63 to 0.92 once optical
  gaps are filled; `docs/reports/2026-11-18-pt-score-disagreement-diagnosis.md`).
- **Reference (owner, 2026-11-18):** shank-plate rotation for tracking, refit knee angle
  for the knee. Low-coverage takes stay in every figure, flagged, with a sensitivity row.
- **OptiTrack loader:** the hinge axis fix is merged (#127;
  `docs/reports/2026-11-18-optitrack-loader-fix.md`).
- **Stale:** every OptiTrack amplitude, polarity and PT score computed before the loader
  fix; every OptiTrack PT score from a curve with dropped frames; every phone-IMU number
  from before the seed fix (#98) or the axis fix (#130).
- **Known gaps:** the RMSE gate compares only the active swing window, so it is not a
  sufficient gate for filter changes. The `compare_pair` thresholds (#95) were set on the
  same 145 pairs. Four corpus trials have the optical and the phone curve both inverted.
- **Entry points:** `imu_optitrack_validation.py`, `batch_imu_vs_optitrack_rmse.py`,
  `rmse_pipeline_common.py`, `corpus_replay_clock.py`,
  `smoothing_filter_cost_benefit.py`, `abstract_imu_optitrack.py`.
- **Next step in the supervisor's order:** people with OptiTrack, phone data and the PTs'
  MAS assessments, after 1a to 1c.

## 2. Supervisor's extra asks

### 2.1 Control data under PT 0.2 — ANALYSED (#135), PARTLY HOLDS

- Report: `docs/reports/2026-11-25-control-pt-score-distribution.md`; script
  `control_pt_score_distribution.py`. Analysis only.
- **Phone:** one control participant is counted. 7 of 7 scored trials are under 0.2.
- **OptiTrack shank curve, 54 scored control trials:** under 0.2 on 36, 38, 39 and 51
  trials with gaps filled up to none, 0.1, 0.25 and 0.5 s. No control take has a gap
  longer than 0.5 s.
- **Against a matched reference** (the data-derived `HEALTHY_REF` entries re-derived on
  the same curve): 14 of 15 legs under 0.2 with gaps up to 0.5 s filled; 10 of 15 with
  shorter fills or none.
- 0.2 is not a scorer boundary. The zone edges are 0.1709 and 0.3528, and the app shows
  zones as not calibrated.
- 0.2 does not separate the groups on the phone; see the report.

### 2.2 Trajectory at lambda 1.4 — DONE IN SIMULATION (#124)

- `S-lam1.2` and `S-lam1.4` are in the scenario library (PT7 0.224 and 0.170, band 1), with
  a lambda mode in the Designer (`neuromech/designer/DeGroote.cs`).
- Lambda 1.4 passes the ±40° guard at 1:1 only re-centred. `python -m neuromech.rig_bundle`
  writes `library_recentred/` with `S-lam1`, `S-lam1.2` and `S-lam1.4` shifted to run
  about ±27°. In those files the rig's zero is not the passive rest.
- **Phone capture on the re-centred files starts during the 3 s hold after the lift**
  (owner, 2026-11-19; #129). The phone record then has no sync pulses and is aligned to
  the encoder by the release.
- Not played on the rig. Note: `docs/reports/2026-11-18-neuromech-lambda-1p4.md`.

### 2.3 Lateral swing as a PT parameter — ANALYSED BY GROUP (#141), INCONCLUSIVE

- Report: `docs/reports/2026-11-30-lateral-motion-by-group.md`; script
  `lateral_motion_by_group.py` (merged 2026-12-01). Analysis only; the scorer, the Rust
  core and the web app are unchanged, and lateral swing is not a score term.
- **OptiTrack, out-of-plane tilt RMS, participant medians:** control 2.6 deg (9
  participants), stroke 4.3 (4), MS 5.1 (9). Control against MS: shift -1.9 deg (95 %
  interval -2.8 to -0.1), p = 0.027. Controls read lower than MS on every variant tried;
  the p value depends on the definition (0.009 to 0.10).
- **Group is confounded with recording period.** Most controls were recorded before
  August, all stroke and most MS after. Adjusted for date, the MS offset falls from +1.5
  to +0.2 deg (-0.8 to +1.2). Within the one period with both groups (7 controls, 4 MS)
  the direction holds, p = 0.11.
- **Not testable:** stroke (4 participants, all recorded late); controls on the phone
  (fewer than three with phone recordings).
- **What would resolve it:** controls and patients recorded in the same sessions, with
  the same marker placement, operator and release.
- No group is labelled SCI in the metadata (Unaffected Control, Stroke, MS).
- The 2026-11-18 validation report found lateral motion measurable by both instruments,
  in moderate agreement, and unrelated to the PT score. It recommended keeping it as a
  reported quality signal, not a score term. Nothing in #141 changes that.
- **Taken apart (2026-12-01, `docs/reports/2026-12-01-lateral-swing-components.md`,
  `lateral_swing_components.py`).** About nine tenths of the out-of-plane rotation is an
  offset that comes on during the drop and stays; motion in step with the swing is 1 to
  2 deg. Measured against the axis of the swings after the drop the total is 7.0 / 12.9
  / 16.4 deg (control / stroke / MS), larger than the tilt above, and the phone and
  OptiTrack agree on it (15.3 against 15.8 deg on 158 shared trials). The offset follows
  the recording date. Two leads survive the date adjustment or the within-period
  comparison, uncorrected for 86 tests: twist in step with the swing, and sideways
  travel of the knee centre. No independent review yet. Not a score term.
- **Range in controls (same report, table C7; descriptive, one agent review).** Motion
  in step with the swing is 5 to 13 % of the flexion swing in the 9 controls; all 4
  stroke and 7 of 9 MS participants are above the highest control. In degrees (controls
  0.8 to 2.5) it is 3 of 4 and 4 of 9. Not a cut-off: not adjusted for recording date
  (every stroke participant was recorded late, most controls early), the patients'
  swings are smaller, the upper end is one control, and the measure was picked after
  looking at six. The phone has too few controls for a range.
- **Lateral term in the PT score, tried offline (`docs/reports/2026-12-02-lateral-pt-score-term.md`,
  `lateral_pt_score_term.py`; read by a second agent and Codex, no human review).** On
  the OptiTrack shank curve, 9 controls against 13 patients, the 5-term score has AUC
  0.74 to 0.76; with motion in step with the swing added as one more term, 0.87 to 0.92.
  The gain is 0.11 to 0.19 across two curves and two forms of the measure; its interval
  excludes zero on the curve as recorded and includes it once dropped frames are filled.
  The lateral measure alone does as well as the combined score. Not a reason to change
  the scorer: it follows the recording date, was picked on the same people, is partly
  swing size, and cannot be tested on the phone (fewer than 3 controls).
- The app's `lateral_motion` still measures against the axis rule from before #130.
- **Pendulastic Lateral, a separate app (owner request 2026-12-09; plan
  `docs/plans/2026-12-09-001-plan-pendulastic-lateral-app.md`; branch
  `claude/pendulastic-lateral-179691573112290`, PR #168, merged 2026-12-11, no deploy recorded here).**
  - Owner decisions:
    - It is its own folder `webapp-lateral/` and its own URL (Vercel project
      `pendulastic-lateral`), with its own storage, caches and export schema.
    - The eighth parameter is motion in step with the swing, as % of the flexion swing
      (`locked_pct`, the measure of table C7 above).
    - The term has the same form as the other seven: |L - 8.1| / (8 x 8.1), with every
      term over 8.
  - The control value 8.1 % is the OptiTrack control median (9 people). It is not
    checked on the phone.
  - The eight-term score has no control range, so the app shows it without a verdict.
  - Every caveat in the two bullets above still applies. This is the app the owner
    asked for, not a finding that the term is valid.
  - The code:
    - The measure is ported to Rust (`mobile-imu-core/src/lateral_swing.rs`).
    - The score is in Rust (`lateral_score.rs`).
    - The Python reference is `pendulastic_lateral_score.py`.
    - Golden fixtures pin Rust to Python at 1e-9.
  - Pendulastic's own score, screens and data are unchanged. The shared Rust core
    gained new functions only. The webapp `BUILD_ID` is restamped because the hash
    covers the Rust source.
  - CI has a `webapp-lateral` job.
  - A fix to Pendulastic does not reach this app by itself. Port it by hand
    (`webapp-lateral/README.md`).

### 2.4 Parameter weights — NOT STARTED, meaning not clarified

### 2.5 Gait with two IMUs — SEPARATE PRODUCT, ON BRANCH `gait-app`

- **Not part of Pendulastic (owner, 2026-12-01).** Gait with two phones is a separate
  product on the long-lived branch `gait-app`, which is not merged into `main`. Pendulastic
  stays solely the pendulum test.
- A draft plan is on that branch (`docs/plans/2026-12-01-001-plan-gait-two-phone-draft.md`):
  both shanks first, walking, healthy controls first. No code. Do not merge `gait-app` into
  `main` or delete it.

## 3. Live app — LIVE AT MAIN (2026-11-30), NOT VALIDATED

- **Deployed build:** `71d103620fd7`, algorithm `0.5.0+bf8eb16d2747.817e163e251a`, deployed from `main` at `bf8eb16`
  on 2026-11-30 with `npm run deploy`; the script verified the live site serves that build.
  The previous build was `522923b0ba75` (0.4.0). Merging to `main` is not a deploy.
- **New in the live build since 0.4.0:** the early-catch release fix (#126), the
  whole-swing flexion axis (#130, #132) and the live-result fix with convention labels
  (#133). None of it has been checked on a real phone.
- **Live-result fix (#133, merged 2026-11-30):** the page forwarded only `params`,
  `trajectory` and `ptScore` from the worker's result, so a live trial stored the live
  drift convention with footing, formula id, quality and `lateral_motion` null. The fix
  passes the whole message through. A new trial now stores analysis-convention numbers.
- **Option B is what the live build shows:** every screen names the convention it shows.
  The capture screen shows the live convention; Trials, a reopened trial, trends and export
  show the stored one. Trends key a series on leg, footing and `drift_correction`.
- **Option A was merged (PR #151, 2026-12-02) and then reverted; option B stands** (owner
  decision 2026-12-02: capture stays live, labelled). The option A branch
  `feat/webapp-one-convention` is kept. If it is revisited, the notes from #151 and its
  post-merge review still apply: on 163 corpus logs through the app's worker and wasm, PT
  score changed by more than 0.05 on 16, more than 0.1 on 9, more than 0.3 on 3; A0 by more
  than 2 deg on 83; the zone shown on 12. The review's open points were that the plotted
  curve is not drift-corrected (so A0 read off the plot can differ from the A0 shown), that
  the worker reports "unscorable" when the live pass refuses without trying the analysis
  pass, and that the Rust tests did not assert that the two passes' marks differ.
- **Trials stored before #133 are not migrated.** They hold live numbers with a null
  footing and are labelled "footing not recorded". Each carries its raw log.
- **Not verified for #133:** on a real phone; that the deployed build has the fault
  (inferred from the same code, not read from a live export); a refused analysis pass in
  the browser.
- **Offline (#104):** the install-once PWA is the primary route and the only one on iOS.
  `npm run build:usb` adds a single-file copy, not yet tried on a real phone.
- **Backlog:** eviction soak test; zone recalibration (blocked: only 2 legs with
  MAS ≥ 1); app bugs in `TODOS.md`.

## 4. Open PRs and branches

- **History rewritten on GitHub, 2026-12-09 (owner approved).** Every commit id changed.
  Removed from all history: the daily, hygiene and Monday reports, four draft reports, the
  literature notes, two per-trial result tables, the old one-off scripts and the two
  per-trial notes files; people's names were replaced with roles. **Never push or merge a local
  branch made before 2026-12-09:** start from `origin/main` and cherry-pick. Old commits
  stay reachable by id on GitHub until GitHub Support purges them (owner to send the
  request).
- **`excluded_trials.json` and `trial_quality_tags.json` are local only (#167).** They are
  ignored by git and found through `pt_report_common.registry_path`. Never commit them.
- **PR #173 (merged 2026-12-11): fixture version 12**, replacing version 11 (#171, merged the
  same day). See 1a.
- **PRs #174 (fixture version 13, no drill) and #175 (raw phone motion and filter
  comparison): merged 2026-12-16.** See 1a.
- **PR #168 (merged 2026-12-11): Pendulastic Lateral**, a separate app in `webapp-lateral/`
  with lateral swing as an eighth PT parameter. Branch
  `claude/pendulastic-lateral-179691573112290`. No deploy is recorded here; see 2.3 and "Next" item 6.
  The earlier branch `claude/serene-lovelace-myxh1d` holds the same work on the
  pre-rewrite history and can be deleted.

- **PR #161 (merged and deployed 2026-12-08): the PT score as published.**
  Owner asked for the app's score computed exactly as Popović-Maneski 2018, equation 1
  (<https://doi.org/10.1109/TNSRE.2017.2771466>), healthy values from our controls, signal
  handling untouched, gate kept. Python module `popovic_pt_score.py`, Rust
  `published_score.rs`, C# `PopovicScore`, all parity-checked; the web app shows it per leg from
  the mean of the session's trials (provisional under three, one control-range line at 0.25).
  The five-term score is off the screen (owner decision) but still computed: its gate decides
  which trials count. Corpus results, the reviewer's objections and the replay through the
  shipped core: `docs/reports/2026-12-08-published-pt-score-on-corpus.md`. Open: on the phone
  the five-term score is the more repeatable of the two (ICC 0.76-0.79 against 0.65-0.71);
  phone control recordings are needed before the 0.25 line means much; sessions stored before
  this build have no published score in Trends; the shipped scorer's R2n cannot go below 0.625
  (unchanged).

- **#128** `fix/scorer-period-fallback`: on hold, conflicting with `main`. The defect is
  real: the app reads PT7 1.23 for 0.39 on `A-P1p`, `B-mixed` and `M-tone_L4`, because a
  25 cm lever arm moves the settled angle 0.4 degrees and the first peak pass then finds
  fewer than three extrema. Same in Python and Rust. The corpus tables in the PR were made
  at EMA 0.3 and are withdrawn; on the reference footing the change moves 4 trials, one of
  them clearly away from its optical score. A guard finding (4 to 8 Hz clonus aliasing)
  is not fixed.
  **Second review, 2026-12-02 (fresh agent, read-only): do not merge.** At the app's 100 Hz
  a drop-and-hold curve with 3.75 Hz clonus goes from PT 1.79 to 0.43, because peak
  thinning hides the fast wobble from the 2 Hz limit. The branch is 82 commits behind and
  would set the core back to 0.4.1, and withdrawn corpus claims are still in its scorer
  comments. **Checked on real recordings the same day, current footing, Python scorer
  with and without the fallback:** it changes 2 of 194 phone curves on screen (one
  towards its optical score, one away), 4 of 194 stored (two towards, two away) and 3 of
  284 OptiTrack shank curves. So on recordings the defect is rare and the fallback is not
  shown to be more accurate. No rewrite is planned; the PR stays on hold. A rewrite would
  first need a guard that survives a frequency, amplitude and sample-rate sweep in all
  three languages and a corpus run where the changed trials move towards optical.
- **#150** `fix/lateral-review-nits`: `period_of()` no longer calls a malformed date
  "late", and `shares()` no longer writes into its caller's rows. No number changes.
  Merged 2026-12-02.
- **Branch cleanup 2026-11-30:** stale remote branches were deleted. `origin` now holds
  `main`, the two PR branches then open (#141 has since merged, 2026-12-01), four merged PR branches
  (`analysis/control-pt-score-distribution`, `analysis/smoothing-filter-cost-benefit`,
  `feat/encoder-pendulum-validation-pipeline`, `fix/live-result-passthrough`) and
  `claude/neuromech-recentred-fast-lift`, `deck-assets`, `feat/synthetic-trial-generator`,
  `wip/research-mode-2026-09-15`.
- **Branch cleanup 2026-12-02:** the four merged PR branches named above and nine more
  merged ones (the December analysis and status branches, `feat/lateral-motion-by-group`,
  `fix/encoder-validation-damped-swings`) were deleted. `origin` now holds `main`,
  `fix/scorer-period-fallback` (#128, on hold), `gait-app` (never to be merged into
  `main`), `claude/neuromech-recentred-fast-lift`, `deck-assets`,
  `feat/synthetic-trial-generator` and `wip/research-mode-2026-09-15`.
- Unmerged deleted branches are kept as local `archive/*` tags (see 5.5).

## 5. Reference

### 5.1 Scorer conventions

- **Implementations:** Python `pendulastic_pt_score.py` (reference); Rust
  `mobile-imu-core/src/` (`scoring.rs`, `pt_score.rs`; ships in the webapp); C#
  `neuromech/designer/PtScore.cs` (given-release, `detrend=False` path only; no release
  detector and no drift correction). `tests/test_pt_zone_parity.py` pins every
  `HEALTHY_REF` copy to Python.
- **Current identifiers:** `SCORE_FORMULA_ID` `pt5trough-ref-2026-11-16`; core 0.5.0;
  replay footing `ref-100hz-ema0.5-flexrec`.
- **Score:** five terms (`omega_max_n` shown, not scored); N counted from the first
  trough; a 2.0 s minimum scorable span in all three ports.
- **Drift and A0 bounds never refuse a trial** (owner, 2026-11-16). An out-of-bounds drift
  estimate is skipped; an A0 past the bound drops the correction and flags the score; a
  correction over 25% of the raw span is applied and flagged.
- **Flexion axis (#130):** fitted on every sample from the zero until the swing has died,
  not levelled. The fit closes after one second under 1 rad/s.
- **Known regressions of #130 against the old rule, synthetic only, none in the corpus:**
  brief motion at the zero then a hold over 2 s closes the fit on the brief motion; other
  motion before the quiet second reaches the axis; a dropout over 2 s inside the quiet
  does not count towards it. Flagged, not fixed (#132: `axis_fit_weak_then_motion`,
  `motion_after_swing_settled`, `axis_fit_spans_quiet`; thresholds set on this corpus
  only).
- **Still on the old axis rule:** the live trace, the desktop server, and every tool that
  replays with the local `imu_calibration_config.json` or a hard-coded config.
- **Do not** remove `abs()` from clinical swing-angle extraction. `61d5723` (signed swing
  angle) must stay out.
- **Release detector:** redesign deferred by the owner. The narrow early-catch fix is
  merged (#126). Known defects, pinned as strict-xfail tests in
  `neuromech/tests/test_phone_trial.py`: a brisk lift fires the detector; a steady 9
  degree sag through the hold is never caught.
- **Release timing:** a 10 ms release shift changes N on 34 of 162 scorable corpus trials
  (measured before #110 moved the count to the first trough). `area_ratio` has a
  separate, larger sensitivity.

### 5.2 Calling conventions

These are not interchangeable.

- **App on screen (capture):** `detrend=False`, the live convention.
- **App stored record:** `detrend=True` (`finish_detrended` in `wasm.rs`, `persistTrial`
  in `webapp/src/app.js`), the analysis convention.
- **`neuromech.build.score_angle`:** 100 Hz, release given, `detrend=False`.
- **`pt_report_common.score_trial`:** the `compute_pt_params` defaults (`detrend=True`,
  auto release).
- **Replay config:** corpus and evidence scripts name `REFERENCE_REPLAY_CONFIG` (EMA 0.5)
  or call `load_persisted_config()`, which raises when the file is missing.
  `imu_calibration_config.json` is gitignored, so a worktree or fresh clone has none;
  `load_config()` then falls back to `DEFAULT_CONFIG` (EMA 0.3) and says so on stderr
  (#131).
- **Replay clock:** corpus replay ticks on the desktop receive time; the web app and the
  synthetic phone tick on the phone's own clock (#137).
- **Rig path against app path** (simulation): rig scores must not be described as what the
  app would report. `session.py`'s gyro integration silently accepts an off-axis mount.

### 5.3 Deploy procedure

- `npm run deploy` in `webapp/` (`webapp/scripts/deploy.mjs`): refuses unless HEAD is
  exactly `origin/main`, runs the tests, uploads to Vercel project `pendulastic-app`, and
  checks the live `BUILD_ID`.
- After a deploy, iPhones must close and reopen the app (cache-first service worker).
- Do not build or deploy from any branch other than `main`.
- **No deploy without the owner's yes** (section 3).
- Pendulastic Lateral: `npm run deploy` in `webapp-lateral/`, the same script and
  checks, Vercel project `pendulastic-lateral`
  (https://pendulastic-lateral.vercel.app). Never deployed. Its first deploy creates
  the project.

### 5.4 Wasm build

- `webapp/src/wasm/` is generated and gitignored. Build it with `npm run build:wasm` in
  `webapp/` before webapp tests or app replays. It rewrites the tracked
  `webapp/src/build-id.js`.
- CI builds the wasm from source in the webapp job. The neuromech replay tests need a
  local wasm build and do not run in CI.

### 5.5 Archive tags

- Retired branches are kept as `archive/<branch>` tags. They are local only: `origin` has
  no `archive/*` tag. **Never push them**; the repo is public and some hold unredacted
  participant data.
- Reports that this file used to name by branch (`docs/seed-fix-corpus-check`,
  `docs/compare-pair-orientation-review`, `docs/release-detector-port-findings`,
  `docs/scorer-lineage-comparison`, `docs/oscillation-count-sensitivity`,
  `docs/chirp-tracking-limit-review`, `eval/rig-phone-angle-vs-app` and others) are now
  under those tags.
- The September bench lineage (`bench/retest-abs`, `bench/retest-diagnostics`,
  `fix/swing-angle-signed-abs-fold`, `feat/rust-abs-flex-projection`,
  `fix/optitrack-trial-quality`) is tagged too. Do not start new work on it. Rescued docs
  are in `docs/bench/` (#101).
- Stale webapp branches `integrate-webapp` and `feat/webapp-workbench-restyle` are tags
  only.

### 5.6 Other

- **Participant folders:** resolve through `participant_paths.py`; see `CLAUDE.md`.
- **Canonical bench number:** phone static accuracy 0.58° (the 0.92° in the Notion SOP is
  stale). Measured before the seed fix.
- **No `.gitattributes`:** a Windows checkout can write CRLF into files that are LF on
  `main`. Compare `git diff --stat` with `git diff --stat --ignore-cr-at-eol` before
  committing.
- **Disk:** drive C: had about 7 GB free on 2026-11-30. `mobile-imu-core/target` and
  `neuromech/out` in any worktree are safe to delete.
- Run `git worktree list` for the current worktrees.
- The nightly hygiene agent is retired (owner, 2026-11-16). `CLAUDE.md` still describes
  it as running.

## 6. Behind the validation work

### 6.1 Neuromech knee-spasticity emulator and rig

- **Goal:** a motor rig that plays back knee swings of known severity. Under the
  2026-11-18 order its results are framed as tracking, not MAS grades.
- **Entry points:** `python -m neuromech.build`; `neuromech/session.py` (plan, score,
  check-log); `python -m neuromech.dryrun`; `python -m neuromech.rig_bundle`; Pendulum
  Player in `neuromech/labview/player/`; `neuromech/phone_trial.py` and
  `webapp/scripts/replay-trial.mjs` (the app end to end without a phone;
  `neuromech/README.md` §8); plan
  `docs/plans/2026-10-26-001-plan-neuromech-emulator-unified.md`.
- **Current numbers (run 2026-11-30):** the build writes 66 knee scenarios and 15 elbow
  scenarios. Edge check: 0 flagged, 8 allowlisted. Duplicate check: 0 flagged, 3
  allowlisted. The simulated dry run delivers 9 of 9 runs in their intended band.
- **Everything here is simulation or code-tested.** No rig session result is recorded in
  the repo. A first motor use and an app-on-motor session were planned for 2026-11-18
  (`docs/bench/2026-11-18-app-on-motor-session.md`); this file has no record that they
  ran.
- **Do not report scores from a real rig session yet.** Tracking limits come from the
  plant identified from the session's chirp (#107) and are not verified on a real rig.
- **Playback guard (#117; `neuromech/README.md`, "Playback safety guard"):** both players
  share `labview/player/RigGuard.cs`. ±40° hard limit that the operator can only lower;
  load-time refusal including 600 °/s; a per-write backstop; one writer at a time; staged
  first-run checklist `neuromech/designer/RIG_CHECKLIST.txt`. The encoder watchdog reports
  OFF until an actual-position variable is picked.
- **Not covered by software:** closing the window, Ctrl+Break or a crash leaves the rig
  holding. There is no independent hardware cutoff.
- **At ±40°** 3 of 66 scenarios are playable at 1:1; `library_x0.70/` is a labelled 0.70×
  render. `R-chirp` is left out of the bundle (owner, 2026-11-17).
- **Standing rig decisions (owner, 2026-11-16, O1 to O5):** widen the arm range only with
  asymmetric limits and a margin at least the fault overshoot seen; horizontal Mode A for
  the gyro channel and the scorer against the encoder only (the app's angle reads near
  zero on a horizontal swing); no actuator purchase; clinicians are not used for grade
  calibration; identical replays with a fixed rest between drops.
- **Findings to check on a real rig:** bearing friction alone scores PT7 0.1144, 0.0056
  below the MAS 1 edge (`R-friction`). Band 2 is unreachable on the current scorer
  (`neuromech/README.md`).
- **Follow-ups:** the edge check does not stop `session.plan` from playing a flagged
  library; the duplicate check does not compare rendered traces; stale detection for
  `INTENT_MISMATCH_ACCEPTED`; `test_model_rt_ports::test_importing_profiles_does_not_build_them`
  is a wall-time test that flakes under load.
- **Elbow (#119 to #121, merged 2026-11-18):** elbow limb, literature gate and scenario
  group E on the same core (`neuromech/elbow_library.py`). No PT score, MAS or band.
  Elbow rig playback is deferred.
- **On the first real rig log, measure** `enc_hold_rms_deg`, `enc_idle_offset_deg`,
  `enc_hold_gain` and `enc_late_gain` on runs believed good.

### 6.2 Motor bench kit

- `docs/bench/2026-11-18-app-on-motor-session.md`, the rig-log template and
  `bench_session_report.py` (#109): phone gyro against the motor encoder. It grades the
  sensor channel and capture, not the app's angle or PT score.

### 6.3 Video / pose estimation, desktop apps, `web/`, `mobile/` — TO ARCHIVE

- Idle since August. Owner decision: archive. First pass merged (#103; see
  `archive/README.md`).
- **Frozen in place** (still imported): `workbench_engine.py`, `pendulastic_app.py`,
  `analysis_pipeline.py`, `batch_mediapipe.py`, `pendulastic_viewer.py`. Do not develop
  them, except `workbench_engine.compare_pair`, which the RMSE pipeline uses.
- **Root scripts with no importers, kept because they feed IMU or paper work:**
  `compute_metrics.py`, `evaluate_settled_tail_gyro_bias.py`,
  `evaluate_tuning_grid_methodology.py`, `evaluate_pt7_discrimination.py`,
  `model_vs_optitrack_eval.py`, `run_statistical_engine.py`, the `generate_*` figure
  scripts, and the Motive scripts `ExporterScript-CSV-fixed.py` and
  `ReconstructAndExportMarkers.py`.

### 6.4 Paper / thesis backlog

- Collect the outstanding MAS grades; resolve the two open MAS queries in
  `mas_scores.csv`.
- Re-derive IMU results on the current footing (seed fix and axis fix are merged; the
  replay clock is undecided).
- Name one canonical figure pipeline.
- Gate more Python tests in CI: 18 of the 83 files under `tests/` are in the CI list.

## Done

History is in `docs/reports/` and the PRs. One line each.

- **#98** AHRS gravity-seed fix (core 0.2.0). Changes every scored phone trial. The "23" and
  "24 verdict changes" quoted for it are one 2026-11-10 run counted two ways
  (`docs/reports/2026-12-02-seed-fix-verdict-count.md`); the reports behind them are
  local only.
- **#105** drift-correction bound and re-derived `HEALTHY_REF` (core 0.3.0); #94 closed.
- **#110** app on the Python reference footing (core 0.4.0); deployed 2026-11-17.
- **#116** bench-readiness web release; build `522923b0ba75` deployed 2026-11-17.
- **#95** `compare_pair` orientation rule. **#127** OptiTrack hinge axis fix.
- **#125** phone against OptiTrack on the human recordings (report 2026-11-18).
- **#126** early-catch release fix. **#131** replay-config fallback made loud.
- **#130, #132** whole-swing flexion axis and axis-fit flags (core 0.5.0), merged
  2026-11-24.
- **#96, #107, #112, #114, #115, #117** rig: release alignment, chirp tracking limit,
  preset refit, USB bundle, duplicate and intent checks, playback guard.
- **#124, #129** lambda 1.2 and 1.4, re-centred files and their capture procedure.
- **#119 to #121** elbow emulator. **#123** free-pendulum plan and run sheet.
- **#101, #103, #66** doc rescue, archive pass, repo cleanup.
- **#137** corpus replay clock (merged 2026-11-27). **#136, #134, #133, #135** smoothing
  cost and benefit, encoder analysis, live-result fix, control PT distribution (merged
  2026-11-30).
- **#157 to #160, #162** encoder fixture programs and the USB copy. **#166, #171, #173, #174** printed
  fixture parts, versions 9, 11, 12 and 13 (13 is current, merged 2026-12-16). **#175** raw
  phone motion and the filter comparison.
- **#165, #167** reports, drafts and per-trial files taken out of the repo (2026-12-09).
- Rejected: the onset release detector port (fixes 12 corpus trials, breaks 2).
