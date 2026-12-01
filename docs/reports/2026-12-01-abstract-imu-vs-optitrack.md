# Phone IMU against OptiTrack: numbers for the abstract (2026-12-01)

**Status:** analysis only. Nothing in the scorer, the Rust core or the web app changed.
No clinical claim: nothing here is compared with a MAS grade.

**Claim chosen by the owner (2026-12-01):** shank rotation is the primary result; the
knee angle is reported as a secondary result.

## Answer

**The phone tracks the shank's rotation to a median of 3.9 degrees with no gain error.
Against the knee angle the app reads about 7 degrees high, because a phone on the shank
cannot see the thigh move. The data supports "tracks shank rotation"; it does not support
"measures the knee angle to within a few degrees".**

| Comparison | Trials (hold seen) | Participants | RMSE median, deg (95 % CI) | Under 5 deg | Gain median (95 % CI) | r median | Bias, deg (limits of agreement) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Phone rotation vs shank rotation | 145 (132) | 13 | 3.86 (3.08 to 4.25) | 72 % | 1.00 (0.99 to 1.01) | 0.988 | -0.4 (-9.9 to +9.1) |
| App angle vs shank rotation | 145 (132) | 13 | 4.79 (4.40 to 5.84) | 52 % | 0.93 (0.91 to 0.94) | 0.994 | -3.4 (-15.7 to +8.8) |
| App angle vs knee angle | 143 (132) | 13 | 8.39 (6.87 to 9.47) | 26 % | 1.03 (1.00 to 1.05) | 0.991 | +7.0 (-11.8 to +25.8) |

- **Phone rotation** is the phone's orientation turned about its own fitted swing axis,
  with no smoothing. **App angle** is what the app reports, which is smoothed.
- **Shank rotation** is the OptiTrack shank plate's rotation about its swing axis. **Knee
  angle** is the shank relative to the thigh (the refit knee angle).
- Bias is phone minus OptiTrack. RMSE and bias are over the 132 trials where both
  instruments saw a still hold before release; gain and r are over every aligned trial.
- Intervals are a bootstrap over participants (5000 draws), not over trials.

What each row says:

- **Primary.** The sensor follows the shank: RMSE 3.86 deg, gain 1.00, bias -0.4 deg.
  Participant medians run from 2.6 to 5.7 deg.
- **The app's smoothing costs amplitude.** The app angle has a gain of 0.93 and a bias of
  -3.4 deg against the same shank rotation. That is the app's filter
  (`docs/reports/2026-11-25-smoothing-filter-cost-benefit.md`), not the sensor.
- **Secondary.** Against the knee angle the shape still agrees (r 0.991; 2.4 deg once the
  offset is removed) but the level does not: +7.0 deg, limits -11.8 to +25.8 deg. The
  thigh moves a median of 13.5 deg during the swing, and the per-trial bias rises with it
  (r = 0.33). Participant medians run from 1.7 to 11.7 deg.

## What can go in the abstract

Supported:

- "Across 132 pendulum-test swings from 13 participants, the phone's rotation agreed with
  optical shank rotation with a median RMSE of 3.9 deg (95 % CI 3.1 to 4.3), a gain of
  1.00 and a mean bias of -0.4 deg (limits of agreement -9.9 to +9.1 deg)."
- "Against the optical knee angle, the phone followed the shape of the swing (median
  r = 0.99) but read a mean of 7.0 deg higher, consistent with thigh motion the
  shank-mounted phone does not measure."

Not supported:

- That the phone measures the knee angle accurately.
- Anything about controls: 12 of the 13 participants with phone and OptiTrack data are
  patients (8 MS, 4 stroke) and one is a control.
- That the two instruments were synchronised. Each trial is compared after the best time
  alignment, so every figure is agreement after alignment.

## Limits

- **Receive clock.** The phone recordings are replayed on the desktop receive clock, as
  on `main`. On the phone's own clock the sensor RMSE is lower and the app RMSE higher
  (`docs/reports/2026-11-25-corpus-replay-clock.md`); that change is not adopted.
- **Python reference replay**, footing `ref-100hz-ema0.5-flexrec`, not the shipped wasm.
- **Flagged takes are included.** 18 of the 132 hold-seen trials carry an optical quality
  flag. One has a knee curve that disagrees with the plate and a knee-angle bias of
  about -75 deg; it is in every number and off the axis of the figure's bias panel.
- **13 trials have no common zero** (the hold was not seen by both instruments) and are
  in gain and r only.
- **14 of the 159 paired trials are in no row.** In 9 the phone record never zeroed (no
  release motion found), in 4 a phone sensor file was unreadable, and 1 did not overlap
  the optical take over the swing.
- **Limits of agreement are wide** next to the RMSE because they include the spread of
  per-trial offsets.
- The same recordings were used to set the pairing thresholds (`compare_pair`, #95).

## Method

- `imu_optitrack_validation.py`, unchanged, re-run on `main` at `f03db5c` over all 159
  paired trials. It reproduces the figures in `STATUS.md` section 1d (3.86 and 4.79 deg,
  gain 0.93).
- `abstract_imu_optitrack.py` (new) aggregates that per-trial table: counts, medians,
  participant bootstrap intervals, the table above and a two-panel figure (cumulative
  share of trials by RMSE; per-trial bias). It measures nothing itself.
- `tests/test_abstract_imu_optitrack.py`: 5 tests on synthetic rows, in the CI python job.
- The per-trial table, the summary JSON and the figure are in `Model_Analysis_Outputs/`
  (git-ignored). The figure has no identifiers but is not committed.

## Not done

- The sensor's unsmoothed rotation against the knee angle (only the app angle is compared
  with it).
- A session with controls and patients recorded together.
- The abstract text itself beyond the two sentences above.
