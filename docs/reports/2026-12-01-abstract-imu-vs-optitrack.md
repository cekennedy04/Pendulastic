# Phone IMU against OptiTrack: numbers for the abstract (2026-12-01)

**Status:** analysis only. Nothing in the scorer, the Rust core or the web app changed.
No clinical claim: nothing here is compared with a MAS grade.

**Claim chosen by the owner (2026-12-01):** shank rotation is the primary result; the
knee angle is reported as a secondary result.

## Answer

**The phone tracks the shank's rotation to a median of 3.9 degrees with no gain error.
Against the knee angle the app reads about 7 degrees high, and the offset grows with how
far the thigh moves, which a phone on the shank does not measure. The data supports
"tracks shank rotation"; it does not support "measures the knee angle to within a few
degrees".**

| Comparison | Trials (hold seen) | Participants | RMSE median, deg (95 % CI) | Under 5 deg | Gain median (95 % CI) | r median | Bias, deg (limits of agreement) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Phone rotation vs shank rotation | 145 (132) | 13 | 3.86 (3.08 to 4.25) | 72 % | 1.00 (0.99 to 1.01) | 0.988 | -0.4 (-9.9 to +9.1) |
| App angle vs shank rotation | 145 (132) | 13 | 4.79 (4.40 to 5.84) | 52 % | 0.93 (0.91 to 0.94) | 0.994 | -3.4 (-15.7 to +8.8) |
| App angle vs knee angle | 143 (132) | 13 | 8.39 (6.87 to 9.47) | 26 % | 1.03 (1.00 to 1.05) | 0.991 | +7.0 (-11.8 to +25.8) |

- **Phone rotation** is the phone's orientation turned about its own fitted swing axis,
  with no smoothing. **App angle** is what the app reports, which is smoothed.
- **Shank rotation** is the OptiTrack shank plate's rotation about its swing axis. **Knee
  angle** is the shank relative to the thigh (the refit knee angle).
- Bias is phone minus OptiTrack. RMSE and bias are over the trials where both
  instruments saw a still hold before release; gain and r are over every aligned trial
  (145, 145 and 143).
- **Each row has its own 132 trials.** The knee row's set is not the shank rows' set; 131
  trials are in both.
- A trial is one release and its whole ring-down. Trials per participant run from 2 to
  25, and two participants supply 47 of the 132.
- Intervals are a percentile bootstrap over participants (5000 draws), not over trials.
  With 13 unequal participants they are approximate.
- **Every row is agreement after alignment, and the alignment favours agreement.** Each
  trial is shifted in time to its best fit; the two app rows get a further shift of up to
  0.15 s (median 0.065 s); the phone's swing axis is fitted on the trial itself.

What each row says:

- **Primary.** The sensor follows the shank: RMSE 3.86 deg, gain 1.00, bias -0.4 deg.
  Participant medians run from 2.6 to 5.7 deg.
  The mean bias's interval is -1.4 to +0.4 deg.
- **The app's own angle reads smaller.** It has a gain of 0.93 and a bias of -3.4 deg
  (interval -4.6 to -2.2) against the same shank rotation. The app angle differs from the
  sensor row in two ways, its swing axis and its smoothing, and this table cannot
  separate them. The smoothing report
  (`docs/reports/2026-11-25-smoothing-filter-cost-benefit.md`) puts the gain at 0.99 to
  1.00 without the filter.
- **Secondary.** Against the knee angle the shape still agrees (r 0.991; 2.4 deg once the
  offset is removed) but the level does not: +7.0 deg (interval +5.5 to +8.2), limits
  -11.8 to +25.8 deg. The bias is positive on 93 % of trials. Participant medians of RMSE
  run from 1.7 to 11.7 deg.
- **The knee offset goes with thigh motion.** The thigh moves a median of 13.9 deg during
  the swing. The knee row's per-trial bias rises with it (Spearman 0.56 over trials, 0.71
  between participant medians). The two shank rows' biases do not (0.11 and -0.09). This
  is a correlation: the knee angle also differs from shank rotation in how its axis is
  defined, and that is not separated here.

## What can go in the abstract

Supported:

- "In 132 pendulum-test trials from 13 participants, after time alignment, the phone's
  rotation agreed with optical shank rotation with a median RMSE of 3.9 deg (95 % CI 3.1
  to 4.3) and a mean bias of -0.4 deg (limits of agreement -9.9 to +9.1 deg); the median
  gain over 145 trials was 1.00."
- "Against the optical knee angle, the app's angle followed the shape of the swing
  (median r = 0.99) but read a mean of 7.0 deg higher, an offset that increased with
  thigh motion, which the shank-mounted phone does not measure."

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
- **Flagged takes are included.** 19 of the shank rows' 132 hold-seen trials and 18 of
  the knee row's carry an optical quality flag. One has a knee curve that disagrees with
  the plate and a knee-angle bias of -74 deg; it is in every number, it widens the knee
  row's limits of agreement, and it is off the axis of the figure's bias panel.
- **Trials with no common zero** (the hold was not seen by both instruments) are in gain
  and r only: 13 in each shank row, 11 in the knee row. Two more trials are missing from
  the knee row alone (no swing found in the optical knee curve).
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
- `tests/test_abstract_imu_optitrack.py`: 7 tests on synthetic rows, in the CI python job.
- **Independent review (2026-12-01):** a reviewer who did not write the script recomputed
  every number in the table from the per-trial table with separate code; all matched. The
  review's corrections to wording, counts and the thigh statistic are in this version. It
  did not re-run the replay or check the figure.
- The per-trial table, the summary JSON and the figure are in `Model_Analysis_Outputs/`
  (git-ignored). The figure has no identifiers but is not committed.

## Draft abstract (for the owner to edit)

Written only from the numbers above. Items in [brackets] are not in the repository and
must be filled in by the owner. No clinical claim is made.

**Title.** Agreement between a smartphone inertial sensor and optical motion capture for
shank motion during the knee pendulum test

**Background.** The pendulum test describes how the lower leg swings after release. It is
usually measured with laboratory equipment. A phone strapped to the shank could make the
measurement portable, if its angle follows the limb.

**Methods.** [Thirteen] participants (8 with multiple sclerosis, 4 after stroke, 1
unaffected control) performed the pendulum test with a smartphone strapped to the shank
while an optical system ([OptiTrack model, frame rate]) tracked marker plates on the thigh
and shank. 159 trials were recorded on both systems. The phone's orientation was computed
from its gyroscope and accelerometer without a magnetometer. For each trial the phone's
rotation about its swing axis was compared, after time alignment, with (i) the optical
rotation of the shank and (ii) the optical knee angle (shank relative to thigh). Error was
summarised as the per-trial root-mean-square error (RMSE) over the swing, gain, and
Bland-Altman bias with limits of agreement for repeated measures. Confidence intervals
were bootstrapped over participants.

**Results.** 145 trials could be aligned, and 132 had a common zero on both systems.
Against optical shank rotation, the phone's rotation had a median RMSE of 3.9 deg (95 % CI
3.1 to 4.3), a median gain of 1.00 (0.99 to 1.01) and a mean bias of -0.4 deg (limits of
agreement -9.9 to +9.1); 72 % of trials were under 5 deg. The app's displayed angle, which
is smoothed, had a median RMSE of 4.8 deg and a gain of 0.93. Against the optical knee
angle, the displayed angle followed the shape of the swing (median r = 0.99) but read a
mean of 7.0 deg higher (limits of agreement -11.8 to +25.8), and this offset increased
with thigh motion (Spearman 0.56; median thigh excursion 13.9 deg).

**Conclusion.** A shank-mounted phone followed shank rotation during the pendulum test to
within about 4 deg with no gain error. It did not reproduce the knee angle, because the
thigh moved and a single phone on the shank does not measure it. Agreement was assessed
after time alignment, and almost all participants were patients; a comparison in
unaffected controls and a second sensor on the thigh are the next steps.

Notes for editing:

- "because the thigh moved" in the conclusion is an interpretation of a correlation. A
  safer wording is "consistent with thigh motion, which a single shank phone does not
  measure".
- Not in the repository, so not stated: phone model, strap position, optical system
  details, ethics approval, and participant age and sex.
- About 300 words without the title.

## Not done

- The sensor's unsmoothed rotation against the knee angle (only the app angle is compared
  with it).
- A session with controls and patients recorded together.
- The abstract's bracketed items, and any edit for a specific meeting's format or word limit.
