# Pendulastic Lateral: a separate app with lateral swing as an eighth PT parameter (2026-12-09)

Supersedes no plan. It answers the supervisor's ask "lateral swing as a new PT parameter"
(`STATUS.md` 1.3 and 2.3). The main app, its scorer and its deployment are unchanged.

## Owner decisions (2026-12-09)

1. **A separate app.** It lives in its own folder, `webapp-lateral/`, on `main`. It deploys to its own
   Vercel project (`pendulastic-lateral`, so `https://pendulastic-lateral.vercel.app`), under
   its own name, storage and cache. It must never be confused with Pendulastic: on a phone
   the two install as two apps and keep their data apart.
2. **The measure:** motion in step with the swing (sideways tip and twist together), as a
   percentage of the flexion swing. This is `locked_pct` from `lateral_swing_components.py`
   (`docs/reports/2026-12-01-lateral-swing-components.md`, table C7), the measure that
   separated the groups best in `docs/reports/2026-12-02-lateral-pt-score-term.md`.
3. **The term is shaped like the paper's other relative terms**, two-sided, and every term is
   divided by 8:

   ```text
   PT8 = sum over the 7 published terms with 7 replaced by 8
       + |L - L_H| / (8 L_H)
   ```

   So PT8 = (7/8) PT7 + |L - L_H| / (8 L_H).

## What stays exactly as it is

- `webapp/` and the live app at `pendulastic-app.vercel.app`, in behaviour. The one
  change to `webapp/` is a restamped `src/build-id.js`: `BUILD_ID` hashes the Rust source,
  and the new Rust modules change that hash (CLAUDE.md). Nothing it runs or shows changes.
- `pendulastic_pt_score.py`, `pt_score.rs`, `PtScore.cs`, `popovic_pt_score.py`,
  `published_score.rs`: the scorers. The eight-term score is new code beside them, not a
  change to them. The three-language parity rule for the PT scorer therefore does not
  apply. The new score has its own Python reference and golden fixtures pinning Rust to it.
- `Session::lateral_motion` (`lateral_fraction`, the capture-quality note). The lateral
  app still shows it as a capture-quality note. It is a different quantity from the new
  parameter and is not scored.

## The healthy reference L_H

`L_H = 8.1 %`. This is the median over the 9 control participants of motion in step with the swing
as a % of the flexion swing, measured on the OptiTrack shank plate (report 2026-12-01, table C7, range
5.1 to 13.2 %). The other seven references come from the same source (OptiTrack controls,
`popovic_exact_report.py`), so all eight terms are on one footing.

Caveats the app must state, because the report does:

- The phone has fewer than three controls with this measure, so the reference is from
  OptiTrack and has never been checked on the phone. On patients the phone read about the
  same as OptiTrack for stroke (21.3 against 22.6 %) and higher for MS (19.8 against 15.9 %).
- The measure follows the recording date, and it was picked on the same people.
- For the median patient this one term is about as large as the other terms together.
- Research use only, as for the seven-term score.

These go in the note under the score, in `webapp-lateral/README.md` and in `STATUS.md`.

## Design

### 1. The measure in the Rust core: `mobile-imu-core/src/lateral_swing.rs`

This is a port of the phone path of `lateral_swing_components.measure_phone`:

1. Replay the trial at the reference footing (`replay::replay`, as `finish_with` does). Also
   keep, on the tick grid, the filter's quaternion per tick (held like the angle, NaN rows before
   the first sample), the zero pose `release_quat` and the gravity direction at the zero
   `g_zero`. This is `imu_calibration_tuner.replay_trial(capture=...)`. `replay` gains an
   optional capture output and its returned values do not change. A test pins that.
2. Window: `imu_optitrack_validation._swing_window(t, angle)`. The release time comes from the
   scorer's release detector on the Savitzky-Golay-smoothed angle (`workbench_engine._release_time`).
   The end is `workbench_engine._active_window_end`, ported as is.
3. Rotation vectors from the zero pose: `imu_rotvecs`, which is `q_zero^-1 * q`, in the phone's frame at zero.
4. `components(t, rv, mask, gravity=g_zero)` covers the swing axis from the rest pose (3x3 symmetric
   eigenvector), swing-twist split, long axis from gravity, tip and twist, swing period (an FFT
   peak in 0.4 to 2.5 Hz), running mean, regression on flexion, its square and its rate,
   and the RMS values.
5. `locked_pct = 100 * hypot(tip_locked_rms, twist_locked_rms) / flex_osc_rms`, `NaN`
   when `flex_osc_rms < 3 deg` (`lateral_swing_components.control_range`).

It returns a struct with `locked_pct`, `tip_locked_rms`, `twist_locked_rms`,
`flex_osc_rms`, `period_s`, `axis_share`, `n_samples` and the window. It returns `None`
when the swing cannot be measured, mirroring every `ValueError` the reference raises. It
never panics across wasm.

The numerics need a 3x3 symmetric eigensolver (Jacobi), a 3-column least squares (normal
equations solved by Gaussian elimination with column scaling, the same scaling as the
reference), and a real FFT magnitude at an arbitrary length. For the last, use a direct
DFT over the band bins only: about 200 bins by n samples, cheap at 100 Hz for 30 s. These are
small, so the crate keeps no dependencies.

### 2. The score in the Rust core: `mobile-imu-core/src/lateral_score.rs`

- `KEYS8`: the seven published keys plus `lateral_locked_pct`.
- `LATERAL_HEALTHY_REF_PCT = 8.1`, with its provenance comment.
- `lateral_terms`, `lateral_score`, `mean_lateral` and `lateral_score_from_trials_json` have the
  same JSON contract as `published_score_from_trials_json`, plus the eighth key. A trial
  without a finite lateral value is not scored on a partial reading. It is skipped as the
  seven-term path skips a `null` trial, and the reply counts skipped trials
  (`n_trials_without_lateral`) so the screen can say so.
- The control-range band of the seven-term score (0.25) does not carry over: it was read off
  the seven-term score in our controls. The eight-term score has no band yet, so `state` is
  `provisional` with fewer than 3 trials and `no_band` otherwise. The app says that rather
  than inventing a cut-off (the app's standing rule; see `capture-feedback.js`).
- The formula id is `popovic2018-eq1+lateral-locked-pct-v1`.

### 3. The Python reference: `pendulastic_lateral_score.py`

The measure is a thin composition of the existing analysis functions
(`imu_calibration_tuner.replay_trial(capture=...)`, `imu_optitrack_validation._swing_window`,
`imu_rotvecs`, `lateral_swing_components.components`). The score sits on top of
`popovic_pt_score`. Tests are in `tests/test_pendulastic_lateral_score.py`, which CI gates.

### 4. Golden fixtures: `mobile-imu-core/tests/fixtures/gen_lateral_fixtures.py` writes `golden_lateral.rs`

Synthetic raw logs, built as `_ref_log` builds them in `gen_fixtures.py`: a planar swing, a
swing with a tip in step with flexion, one with a twist in step, one with both, and one too
small to measure. Each goes through the Python reference to `locked_pct` and its parts. The
fixture also pins intermediate values (period, window, axis share, flex_osc_rms), so a
mismatch says where the two implementations part. Score fixtures cover the eight terms
and the JSON reply for valid, mixed and invalid input. The Rust tests are
`tests/lateral_swing_test.rs` and `tests/lateral_score_test.rs`. Tolerance is 1e-6 relative
on the measure (the AHRS path is already pinned tighter by the existing reference-footing
fixtures) and 1e-12 on the score.

### 5. wasm

`Session::lateral_swing()` is exported as `lateral_swing()` and returns JSON, with `null` when not
measurable. `lateral_score_from_trials(json)` and `lateral_healthy_reference()` are also
exported. The main app does not call any of them. It gains three unused exports, and that is
the only effect on it.

### 6. `webapp-lateral/`

This is a copy of `webapp/` at this commit, changed only where it must be:

| Area | Change |
|---|---|
| Identity | Title, manifest `name`/`short_name` "Pendulastic Lateral" / "PT Lateral", a header label on every screen, and the install gate wording. |
| Storage | IndexedDB name `pendulastic-lateral`. It is a separate origin when deployed, but the dev server serves both apps on one origin, so the name must differ too. |
| Cache | Service worker cache prefix `pendulastic-lateral-`. Its clean-up deletes only its own caches. |
| Worker | `lateralSwing` in the finish result. Feature-detected like every other optional export. |
| Record | Each trial stores `lateral_swing` (the measure and its parts, or `null` = not measured). |
| Score panel | 8 rows. The 8th is "Lateral swing (% of flexion swing)". The formula and reference are visible, and so are the note and the count of trials without a lateral value. |
| Export | `app: "pendulastic-lateral"`, a `format` string that the main app's import refuses (`pendulastic-lateral-export/1`), and `lateral_swing` per trial. A lateral export must never be readable as a main-app export, or the reverse. |
| Trends import | Accepts only its own format. |
| Deploy | `VERCEL_PROJECT = 'pendulastic-lateral'`, `LIVE_URL` to match. The same guards apply: a clean tree, HEAD = origin/main, a fresh build, the test suite, and a live `BUILD_ID` check. |
| Build id | Its own `src/build-id.js`, hashed over its own shell and the Rust source. |
| Tests | The whole copied suite passes, plus tests for every row above: a separate DB name, a separate cache prefix, the eight-term panel, export/import isolation, and the deploy project name. |

CI: a `webapp-lateral` job alongside `webapp`, with its own test floor. The Python job gates
`tests/test_pendulastic_lateral_score.py`.

### 7. What is not done here

- **Deploying.** `STATUS.md`: "No further redeploy without the owner's separate yes". A
  first deploy of a new project is a deploy. The plan leaves it one command away
  (`cd webapp-lateral && npm run deploy`, after merge) and asks.
- Deriving the reference again from phone controls. That needs controls recorded on the phone (more than 3),
  and is the first follow-up.
- Any change to the main app's lateral note or axis.

## Quality gates (all must pass before the PR is marked ready)

1. `cargo test` and `cargo clippy --all-targets -- -D warnings` in `mobile-imu-core`, and the
   wasm32 release build.
2. Python: the new test file, `tests/test_lateral_swing_components.py`,
   `tests/test_popovic_pt_score.py`, and the golden generator reproduces `golden_lateral.rs`
   byte for byte.
3. `webapp/`: full `npm test` after `build:wasm`, with its `build-id.js` restamped and checked
   by `sw-shell.test.js`.
4. `webapp-lateral/`: full `npm test`, `build:dist`, and `deploy:dry-run`.
5. A browser smoke test of `webapp-lateral` in headless Chromium. It loads, shows its own
   name, records a replayed synthetic trial through the real worker and wasm, and shows an
   eight-row score. It is also checked that `webapp` still shows seven rows.
6. An independent review of the diff (a fresh agent given the code, not this plan's
   conclusions). Its findings are fixed or answered.

## Verification (2026-12-09, rebuilt on the rewritten `main` as PR #168)

1. Rust: `cargo test` (Rust 1.99.0) gave 298 passed. Clippy with `-D warnings` is clean, and the wasm32 release build succeeds.
2. Python: the CI list passed, including the new test file. The golden fixtures were regenerated by the reviewer and are byte-identical.
3. `webapp/`: `npm test` gave 526 of 526, with `build-id.js` restamped.
4. `webapp-lateral/`: `npm test` gave 547 of 547, and `build:dist` builds 35 files. `deploy:dry-run` refuses on this branch, as it is meant to: it needs a clean tree and `HEAD` equal to `origin/main`, so it can only run after the merge.
5. Browser, headless Chromium:
   - The same synthetic swing was recorded three times through the real worker and wasm.
   - The Lateral app shows 8 rows and a score of 0.367, with the lateral term at 0.125.
   - Pendulastic shows 7 rows and a score of 0.277.
   - These agree: 0.277 x 7/8 + 0.125 = 0.367.
6. Independent review: nothing serious. Its three points were fixed:
   - The Lateral dev server now uses port 8901. On one port the two apps would share a service worker.
   - A throw from `lateral_swing` now reads as "not measured" and no longer loses the trial.
   - A zero median time step overflowed in a debug build. It now uses `saturating_add`, and a test reproduces the old panic.
   The reviewer also noted that Rust-Python parity is shown on synthetic logs only.
