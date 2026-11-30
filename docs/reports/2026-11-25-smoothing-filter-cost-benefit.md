# What the app's smoothing filter costs and what it buys (2026-11-25)

Dated note. Analysis only: no filter, scorer, core or app code is changed, and the scoring
footing (`ref-100hz-ema0.5-flexrec`) is untouched. Aggregate results only; nothing here
names a trial or a participant, and nothing is a clinical claim.

Code: `smoothing_filter_cost_benefit.py` (tests in
`tests/test_smoothing_filter_cost_benefit.py`, which need no participant data). It reads
the recordings in place and writes nothing to the repository.

## Summary

> **Every corpus table in sections 1 to 4 is on the desktop receive clock, pending a
> reviewed phone-clock rerun.** The stored phone recordings were replayed on the time the
> desktop received each sample. On that clock the samples arrive in bursts: about 0.79 of
> in-swing ticks repeat the tick before, against 0.006 on the phone's own clock
> (`docs/reports/2026-11-25-corpus-replay-clock.md`, PR #137). Which clock the corpus is
> replayed and scored on has not been decided. Section 5a gives this script's tables on
> the phone clock for comparison. That replay is a sensitivity, not a reviewed footing.

**This report recommends no change to the app's filter.**

**What does not depend on the clock.** These come from the filter's own arithmetic
("What was compared"), not from any recording.

- The app's smoothing is an EMA with a 72 ms time constant (alpha 0.5 at 50 ms ticks,
  0.129 at the replay's 10 ms ticks).
- It passes 0.91 of the amplitude of a 1 Hz swing and delays it 63 ms. Slow motion is
  delayed 67 ms.
- Its gain is inside 0.97 to 1.03 only up to 0.55 Hz. At 0.81 to 0.88 Hz it is 0.94 to
  0.93. So a 0.97 to 1.03 gain limit fails by construction for swings at those
  frequencies with this filter, whatever the data. The free-pendulum bench plan proposes
  that limit (A3) for a pendulum in that range. The plan should say which smoothing its
  signal is on before the limit is fixed.
- The corpus agrees on both clocks: app-angle gain against shank-plate rotation is 0.93
  with the filter and 0.99 (receive) or 1.00 (phone) without, and the lag is 65 ms.

**What does depend on the clock.** Same script, same 145 trials.

| | Receive clock | Phone clock |
|---|---|---|
| In-swing ticks that repeat the tick before | 79 % | 0 % |
| Unsmoothed angle about its own smooth curve, in swing (deg) | 3.18 | 0.15 |
| Shipped angle, the same (deg) | 0.61 | 0.04 |
| RMSE aligned, shipped / unsmoothed, median (deg) | 4.8 / 5.2 | 5.4 / 5.4 |
| N changes when the filter is removed | 52 of 143 | 41 of 143 |
| Stored PT moves > 0.05 / 0.1 / 0.3 when the filter is removed | 6 / 2 / 0 | 6 / 2 / 1 |
| Verdict changes when the filter is removed, stored / on screen | 2 of 136 / 3 of 138 | 0 of 136 / 3 of 137 |
| Verdict agreement with gap-filled optics, shipped / unsmoothed | 115 of 120 / 114 of 122 | 125 of 130 / 126 of 132 |
| Kappa, shipped / unsmoothed | 0.92 / 0.87 | 0.92 / 0.91 |
| N equal to optical N, shipped / unsmoothed | 71 of 127 / 82 of 128 | 86 of 136 / 94 of 137 |

- On the receive clock the unsmoothed angle is a staircase, and the EMA is mostly
  smoothing that (3.18 deg to 0.61). So the receive-clock tables mix two things: what the
  filter does to the swing and what it does to the staircase.
- On the phone clock there is no staircase. The filter still changes the score there: N
  differs on 41 of 143 trials, and the shipped curve lacks 51 of the 1467 extrema counted
  on the unsmoothed curve.

**Is smoothing needed? Only a conditional answer.**

- If the corpus is replayed and scored on the phone clock, and that replay holds up under
  review, this corpus shows no measured need for the filter. Without it, agreement with
  optics is about the same and no stored verdict changes. Still-segment jitter is
  0.04 deg unsmoothed, against the 1 deg an extremum needs before it is counted.
- If the corpus stays on the receive clock, that does not follow. There the filter removes
  a 3.18 deg staircase, and the two figures that favour it (aligned RMSE, kappa) are on
  that clock.
- On either clock, removing the filter changes N on about a third of trials (29 % to
  36 %). That is a scoring change, not a tidy-up.
- The candidates differ by one to three trials in verdict agreement. This corpus cannot
  rank them (section 4).

**Open before any filter decision:**

1. Which clock the corpus is replayed and scored on (PR #137's report).
2. A reviewed rerun of these tables on that clock.
3. Encoder truth from the bench. The optical reference cannot settle a difference of a
   few per cent in amplitude (section 4).
4. Test-retest reliability and a re-derived `HEALTHY_REF` under any candidate. Neither
   was computed here.

## What was compared

Each recording is replayed twice by `imu_calibration_tuner.replay_trial` at 10 ms ticks:
once with `REFERENCE_REPLAY_CONFIG` as it stands (the shipped angle), once with only
`ema_alpha` set to 1.0 (the unsmoothed angle). Every candidate is applied to that same
unsmoothed angle, so the AHRS, zero pose and flexion axis are identical across candidates.
This script's own EMA of the unsmoothed replay reproduces the shipped replay to 3e-14 deg
on every corpus trial and every synthetic recording.

| Smoothing | Live? | Gain 0.8 Hz | 1 Hz | 1.5 Hz | 2 Hz | 3 Hz | Lag at 1 Hz (ms) | Within 0.97-1.03 up to (Hz) |
|---|---|---|---|---|---|---|---|---|
| EMA 72 ms (shipped: alpha 0.5 at 50 ms, 0.129 at 10 ms) | yes | 0.940 | 0.911 | 0.827 | 0.741 | 0.593 | 63 | 0.55 |
| no smoothing | yes | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0 | 6+ |
| EMA 50 ms | yes | 0.970 | 0.954 | 0.905 | 0.847 | 0.729 | 44 | 0.75 |
| EMA 36 ms | yes | 0.984 | 0.976 | 0.947 | 0.912 | 0.829 | 31 | 1.10 |
| EMA 20 ms | yes | 0.995 | 0.992 | 0.983 | 0.970 | 0.937 | 15 | 2.00 |
| EMA 10 ms | yes | 0.999 | 0.998 | 0.996 | 0.993 | 0.984 | 6 | 4.15 |
| EMA 72 ms, lag-compensated (read 67 ms later) | replay only | 0.940 | 0.911 | 0.827 | 0.740 | 0.591 | -4 | 0.55 |
| EMA 72 ms, forward-backward | replay only | 0.884 | 0.830 | 0.684 | 0.550 | 0.352 | 0 | 0.35 |
| Butterworth 6 Hz, zero-phase | replay only | 1.000 | 0.999 | 0.996 | 0.988 | 0.943 | 0 | 2.50 |
| Butterworth 10 Hz, zero-phase | replay only | 1.000 | 1.000 | 1.000 | 0.999 | 0.993 | 0 | 4.30 |
| Savitzky-Golay 0.10 s, zero-phase | replay only | 1.000 | 1.000 | 1.000 | 0.999 | 0.996 | 0 | 5.15 |

Measured by passing a sinusoid through each filter and fitting the output; for the EMAs it
matches the transfer function to 1e-4. "Replay only" filters need samples from the future.
The scored path is a replay, so they can run there, but not in a live trace.

Data:

- **Corpus.** 159 paired phone and OptiTrack trials, 13 participants. 145 are evaluated:
  9 never zero in the replay, 4 have an unreadable component file, 1 has no overlap with
  its take. These are the same 145 as PR #130. The reference is shank-plate rotation, by
  `imu_optitrack_validation` unchanged. The shipped row reproduces PR #130's figures
  (gain 0.93, RMSE median 4.8 deg, p90 9.9; 145 aligned, 132 with the hold seen).
- **Synthetic phone.** `neuromech/phone_trial.py`, five swings by eight seeds, at the
  default sensor noise and at 4x (gyro and accelerometer both). The swings: the
  generator's default (0.9 Hz, 55 deg), heavily damped, small (25 deg), and two faster
  ones (1.6 and 2.5 Hz) for a short pendulum and the bench range. Truth is the planted
  angle, scored by the same scorer. Each recording is also made with a noise-free sensor
  and the same seed, so "what sensor noise alone does" is a like-for-like difference.

## 1. Tracking cost

Receive clock.

Corpus, app angle against shank-plate rotation. "Aligned" lets each curve shift by its own
best delay (up to 150 ms), as `imu_optitrack_validation` does for the app angle; "not
aligned" leaves it on the trial's time alignment, which is found once from the unsmoothed
sensor rotation. Bias and RMSE are over the 132 trials where both instruments saw the hold.

| Smoothing | Gain, aligned (p10-p90) | Lag (ms) | RMSE aligned, median / p90 (deg) | RMSE not aligned, median / p90 (deg) | Bias (deg) |
|---|---|---|---|---|---|
| EMA 72 ms (shipped) | 0.93 (0.84-0.98) | 65 | 4.8 / 9.9 | 8.1 / 11.7 | -3.4 |
| no smoothing | 0.99 (0.90-1.04) | 0 | 5.2 / 10.0 | 5.2 / 10.1 | -3.5 |
| EMA 50 ms | 0.96 (0.87-1.00) | 40 | 4.8 / 9.8 | 6.8 / 10.8 | -3.4 |
| EMA 36 ms | 0.98 (0.88-1.02) | 30 | 4.8 / 9.7 | 5.9 / 10.3 | -3.5 |
| EMA 20 ms | 0.99 (0.89-1.03) | 15 | 4.9 / 9.8 | 5.3 / 10.0 | -3.5 |
| EMA 10 ms | 0.99 (0.90-1.04) | 5 | 5.1 / 10.0 | 5.2 / 10.0 | -3.5 |
| EMA 72 ms, lag-compensated | 0.93 (0.85-0.97) | -5 | 4.8 / 9.8 | 4.8 / 10.6 | -3.4 |
| EMA 72 ms, forward-backward | 0.87 (0.77-0.91) | 5 | 5.2 / 10.2 | 5.2 / 10.6 | -3.3 |
| Butterworth 6 Hz, zero-phase | 0.99 (0.90-1.03) | 0 | 4.8 / 9.7 | 4.8 / 9.7 | -3.5 |
| Butterworth 10 Hz, zero-phase | 0.99 (0.90-1.04) | 0 | 4.9 / 9.8 | 4.9 / 10.7 | -3.5 |
| Savitzky-Golay 0.10 s, zero-phase | 0.99 (0.90-1.04) | 0 | 5.0 / 9.9 | 5.0 / 10.7 | -3.5 |

- Gain and lag are where the candidates differ. Median of the 13 participants' median
  gains: 0.93 shipped, 0.99 unsmoothed, so no one participant carries it.
- Aligned RMSE does not separate them. It is set by the -3.5 deg bias and the flexion-axis
  error, which no smoothing touches.
- Unsmoothed, the aligned RMSE is slightly *worse* than shipped (5.2 against 4.8). That is
  the burst staircase of section 5, not sensor noise: on the phone's clock every candidate
  reads 5.3 to 5.5 (5.7 for the forward-backward EMA; section 5a).
- The amplitude loss, three ways: predicted from each trial's own swing frequency, 0.919;
  tracking gain over the unsmoothed tracking gain, 0.934; first rebound (first counted
  trough to the next peak) over the unsmoothed one, 0.895. They differ for a reason. The
  regression gain includes the fall from the hold to the resting angle, which is slow and
  passes unattenuated; the rebound is the oscillation alone.

Synthetic phone against the planted motion, default noise (4x is the same to the second
decimal). Median over the eight seeds of each swing:

| Swing | Gain shipped / none | Lag shipped / none (ms) | RMSE shipped / none (deg) | First rebound over true, shipped / none | PT minus true, shipped / none |
|---|---|---|---|---|---|
| default 0.9 Hz, 55 deg | 0.927 / 0.999 | 65 / -2 | 6.1 / 1.4 | 0.92 / 1.00 | +0.008 / -0.006 |
| heavily damped | 0.927 / 0.994 | 69 / -3 | 3.0 / 1.4 | 0.88 / 0.99 | +0.009 / -0.002 |
| small, 25 deg | 0.897 / 0.982 | 64 / -3 | 3.3 / 2.1 | 0.91 / 1.00 | +0.013 / +0.001 |
| fast 1.6 Hz | 0.816 / 1.001 | 61 / -2 | 5.8 / 0.6 | 0.80 / 1.00 | +0.027 / +0.001 |
| fast 2.5 Hz | 0.667 / 1.000 | 53 / -2 | 7.4 / 1.0 | 0.64 / 1.00 | +0.043 / 0.000 |

The filter raises the PT score, more the faster the swing; on the 2.5 Hz swing it moves
the verdict on all 8 recordings (none without it). EMA 20 ms: gain 0.99 to 0.95 across the
five swings, lag 15 ms. Zero-phase Butterworth 6 Hz: 1.00 to 0.97, lag 0.

## 2. PT score and verdict

Receive clock.

Against the shipped smoothing, same trials, by `pendulastic_pt_score` unchanged. "Stored"
is drift correction on (what the app stores), "on screen" is off.

| Smoothing | A0 change, median (deg) | PT change, median | Stored: PT moves > 0.05 / 0.1 / 0.3 (of 143) | Stored: verdict changes (of 136) | On screen: PT moves > 0.05 / 0.1 / 0.3 (of 143) | On screen: verdict changes (of 138) | N changes (of 143) |
|---|---|---|---|---|---|---|---|
| no smoothing | +0.47 | -0.017 | 6 / 2 / 0 | 2 | 8 / 3 / 1 | 3 | 52 |
| EMA 50 ms | +0.14 | -0.008 | 3 / 1 / 0 | 1 | 4 / 4 / 1 | 2 | 24 |
| EMA 36 ms | +0.24 | -0.012 | 4 / 1 / 0 | 3 | 4 / 4 / 1 | 4 | 36 |
| EMA 20 ms | +0.35 | -0.015 | 5 / 3 / 0 | 3 | 6 / 4 / 1 | 4 | 47 |
| EMA 10 ms | +0.39 | -0.017 | 7 / 3 / 0 | 3 | 8 / 4 / 1 | 3 | 51 |
| EMA 72 ms, lag-compensated | +0.02 | +0.000 | 1 / 1 / 0 | 0 | 1 / 1 / 1 | 0 | 7 |
| EMA 72 ms, forward-backward | -1.78 | +0.012 | 5 / 2 / 1 | 4 | 4 / 3 / 1 | 5 | 26 |
| Butterworth 6 Hz, zero-phase | +0.47 | -0.016 | 3 / 2 / 0 | 2 | 3 / 3 / 1 | 2 | 50 |
| Butterworth 10 Hz, zero-phase | +0.46 | -0.017 | 6 / 2 / 0 | 2 | 7 / 3 / 1 | 2 | 51 |
| Savitzky-Golay 0.10 s, zero-phase | +0.43 | -0.017 | 6 / 2 / 0 | 2 | 7 / 3 / 1 | 2 | 52 |

Two of the 145 evaluated trials are not scored under either smoothing. One more is scored
with the filter and not without it (and, for the forward-backward EMA, two the other way).

N is the sensitive parameter: it changes on about a third of trials as soon as the filter
is lightened. The direction is that the filter removes small real extrema. Against the
unsmoothed curve, the shipped curve is missing 66 of 1467 counted extrema and has 4 that
the unsmoothed curve lacks, over 57 trials.

Against the gap-filled optical score (shank-plate rotation, gaps filled by linear
interpolation, both curves cut to the time they share, as `pt_disagreement_diag.py`'s
`v1b_gaps_filled`), on the 130 trials where sensor rotation is within 4 deg of the plate:

| Smoothing | Verdict agreement | Kappa | PT ICC | PT bias | A0 ICC | A0 minus optical, median (deg) | N equal | Optical extrema missed / invented (of) |
|---|---|---|---|---|---|---|---|---|
| EMA 72 ms (shipped) | 115 of 120 | 0.92 | 0.81 | +0.017 | 0.69 | -2.7 | 71 of 127 | 130 / 86 (1255) |
| no smoothing | 114 of 122 | 0.87 | 0.81 | -0.002 | 0.71 | -2.8 | 82 of 128 | 77 / 96 (1268) |
| EMA 50 ms | 115 of 120 | 0.92 | 0.81 | +0.008 | 0.69 | -2.8 | 83 of 127 | 100 / 84 (1255) |
| EMA 36 ms | 114 of 120 | 0.90 | 0.81 | +0.003 | 0.71 | -2.8 | 83 of 127 | 91 / 80 (1255) |
| EMA 20 ms | 114 of 121 | 0.89 | 0.81 | -0.000 | 0.71 | -3.0 | 84 of 128 | 87 / 97 (1268) |
| EMA 10 ms | 115 of 122 | 0.89 | 0.81 | -0.002 | 0.71 | -2.8 | 81 of 128 | 83 / 95 (1268) |
| EMA 72 ms, lag-compensated | 115 of 120 | 0.92 | 0.81 | +0.015 | 0.69 | -3.2 | 74 of 127 | 99 / 59 (1255) |
| EMA 72 ms, forward-backward | 112 of 119 | 0.89 | 0.80 | +0.034 | 0.57 | -5.3 | 56 of 127 | 122 / 44 (1252) |
| Butterworth 6 Hz, zero-phase | 114 of 121 | 0.89 | 0.81 | -0.001 | 0.71 | -3.0 | 84 of 128 | 82 / 93 (1268) |
| Butterworth 10 Hz, zero-phase | 114 of 121 | 0.89 | 0.81 | -0.002 | 0.71 | -2.9 | 86 of 128 | 79 / 93 (1268) |
| Savitzky-Golay 0.10 s, zero-phase | 115 of 122 | 0.89 | 0.81 | -0.003 | 0.71 | -2.8 | 83 of 128 | 80 / 95 (1268) |

- Without the filter the PT bias against optics goes from +0.017 to zero, N matches the
  optical N on 82 trials instead of 71, and 53 more of the optical curve's extrema are
  found for 10 more that it does not have.
- The verdict does not get better: 5 disagreements of 120 with the filter, 8 of 122
  without. The kappa difference (0.92 against 0.87) is those three trials, and it is the
  one figure here that favours the shipped filter. On the phone's clock it disappears
  (125 of 130 against 126 of 132; section 5).
- Over all 145 trials the picture is the same (126 of 133 against 126 of 135).

## 3. What the filter buys: noise

**Still segments of real recordings (receive clock).**
One-second windows in which the angle's slow part
(under 3 Hz) moves less than 0.5 deg: 404 s over 110 of the 145 trials. Jitter is what is
left above 3 Hz. "After the scorer" is after the scorer's own 0.10 s Savitzky-Golay, which
is what its peak finder is handed.

| Smoothing | Jitter RMS, median / p90 (deg) | After the scorer, median / p90 (deg) | Largest peak-to-peak after the scorer (deg) | Still-segment extrema of 1.0 deg or more / 0.2 deg or more |
|---|---|---|---|---|
| EMA 72 ms (shipped) | 0.019 / 0.030 | 0.019 / 0.029 | 0.23 | 0 / 186 |
| no smoothing | 0.052 / 0.075 | 0.042 / 0.064 | 0.54 | 0 / 708 |
| EMA 50 ms | 0.024 / 0.038 | 0.024 / 0.037 | 0.27 | 0 / 301 |
| EMA 36 ms | 0.029 / 0.045 | 0.028 / 0.043 | 0.31 | 0 / 410 |
| EMA 20 ms | 0.038 / 0.058 | 0.034 / 0.054 | 0.39 | 0 / 525 |
| EMA 10 ms | 0.045 / 0.068 | 0.040 / 0.060 | 0.48 | 0 / 642 |
| Butterworth 6 Hz, zero-phase | 0.030 / 0.048 | 0.029 / 0.047 | 0.51 | 0 / 437 |
| Butterworth 10 Hz, zero-phase | 0.039 / 0.061 | 0.037 / 0.059 | 0.53 | 0 / 591 |
| Savitzky-Golay 0.10 s, zero-phase | 0.042 / 0.064 | 0.039 / 0.061 | 0.53 | 0 / 627 |

The scorer counts an extremum only at a prominence of `max(1.0, 0.05 * A0)` degrees. No
candidate, including no smoothing, produced one still-segment wiggle of 1 deg in 404 s.
So jitter cannot invent an extremum on its own. It can only tip one that is already
within a few tenths of a degree of the threshold, and a decaying swing always has one of
those near its end. The lag-compensated and forward-backward rows are left out of this
table: their largest values come from edge effects next to motion.

**Synthetic phone.** Still segments are the hold and the tail, where the planted angle is
constant. "By sensor noise alone" compares each recording with its noise-free twin under
the same smoothing.

| Smoothing | Jitter RMS, 1x / 4x (deg) | Largest peak-to-peak after the scorer, 1x / 4x (deg) | Counted extrema changed by sensor noise alone, 1x / 4x | N changed by sensor noise alone, 1x / 4x (of 40) | Largest PT change from noise alone, 1x / 4x |
|---|---|---|---|---|---|
| EMA 72 ms (shipped) | 0.013 / 0.016 | 0.09 / 0.11 | 0 / 7 | 0 / 7 | 0.002 / 0.020 |
| no smoothing | 0.041 / 0.047 | 0.23 / 0.26 | 2 / 12 | 2 / 12 | 0.016 / 0.021 |
| EMA 50 ms | 0.017 / 0.021 | 0.11 / 0.14 | 0 / 9 | 0 / 9 | 0.003 / 0.020 |
| EMA 36 ms | 0.021 / 0.025 | 0.14 / 0.17 | 1 / 12 | 1 / 12 | 0.015 / 0.021 |
| EMA 20 ms | 0.028 / 0.033 | 0.18 / 0.22 | 1 / 13 | 1 / 13 | 0.015 / 0.020 |
| EMA 10 ms | 0.035 / 0.040 | 0.21 / 0.25 | 0 / 11 | 0 / 12 | 0.014 / 0.021 |
| Butterworth 6 Hz, zero-phase | 0.019 / 0.024 | 0.14 / 0.18 | 1 / 13 | 1 / 13 | 0.010 / 0.021 |
| Butterworth 10 Hz, zero-phase | 0.027 / 0.033 | 0.20 / 0.24 | 2 / 13 | 2 / 13 | 0.016 / 0.020 |
| Savitzky-Golay 0.10 s, zero-phase | 0.030 / 0.036 | 0.22 / 0.25 | 1 / 12 | 1 / 13 | 0.016 / 0.020 |

- This is the filter's measurable benefit: fewer N flips from noise (0 against 2 of 40 at
  the default noise, 7 against 12 at 4x). Each flip is half an oscillation on a marginal
  extremum and is worth at most 0.02 PT, with or without the filter.
- Against the *planted* motion the filter does not make N more right. N differs from the
  true N on 24 of 40 recordings with the filter and 23 without (default noise). The
  shipped curve misses 39 of 488 true extrema and invents none; the unsmoothed curve
  misses 8 and invents 15. Almost all of both are the same marginal extremum per swing,
  on one side of the threshold or the other, and are the same on every seed. That is a
  property of a hard threshold on a decaying swing, not of noise.
- No still-segment extremum of 1 deg at either noise level for any candidate.
- The jitter floor barely moves from 1x to 4x sensor noise and is the size seen on real
  recordings (0.04 to 0.05 deg unsmoothed). Why is not investigated here.

## 4. How the optical reference limits this

- **Dropped frames.** A median 28 % of optical frames are missing (p90 41 %). Tracking
  uses only grid points within 50 ms of a tracked frame, on a 60 Hz grid, with linear
  interpolation between frames. The optical PT score is computed on gap-filled curves, and
  a linear fill across a turning point clips it: the unsmoothed phone's first rebound
  reads 6 % larger than the gap-filled optical one, while its regression gain on tracked
  frames is 0.99. So the gap-filled optical amplitude cannot settle a difference of a few
  per cent, which is the difference between "no smoothing" and "EMA 36 ms".
- **Time alignment.** The instruments share no clock. The trial's lag is found from the
  phone's own unsmoothed rotation in 5 ms steps, and each candidate's extra delay in 5 ms
  steps by best correlation. Lags are good to about 5 ms, and "aligned" figures are best
  case by construction.
- **Its own filtering.** This code applies no smoothing to the plate rotation. Whatever
  Motive applied when reconstructing and labelling the markers is not known here. The
  optical scores go through the same 0.10 s scorer smoothing as the phone's.
- **What dominates the error.** Bias (-3.5 deg) and flexion-axis error set the RMSE
  (4.8 to 5.2 aligned for every candidate), so RMSE against optics is a weak test of a
  smoothing change. Gain, lag and the unaligned error are the usable ones.
- **Resolution.** The candidates differ by one to three trials in verdict agreement. The
  optical score's own agreement with the phone (PT ICC 0.81) is far too loose to rank
  them on that. 13 participants, trials within a participant are not independent, and no
  confidence intervals are given.
- **Range.** The corpus swings near 0.9 Hz. Nothing in it tests a faster swing; the
  synthetic rows do.

## 5. Found: the corpus is replayed on the receive clock

Each corpus sample carries two times: `t`, when the desktop received it, and
`phone_ts_ms`, the phone's own stamp. The replay integrates the gyro on the phone stamp
but places samples on its 10 ms ticks by `t`. The phone's 100 Hz stream reaches the
desktop in bursts: median 90 ms apart (p10-p90 46 to 99), about 9 samples each. So a tick
sees the orientation change only when a burst lands, and 79 % of in-swing ticks repeat the
tick before. The synthetic phone and the app's own recordings stamp `t` on the phone, and
have no such staircase.

PR #137 (`docs/reports/2026-11-25-corpus-replay-clock.md`) looked at this on its own and
is the reference for it. Its counts differ from the ones below by a trial or so; where
they differ, use that report's.

A sensitivity, not a proposal: the same replay with each sample's `t` taken from its phone
stamp before it is fed in (`restamp_on_phone_clock`; the replay code is not touched).

| | Receive clock (the footing) | Phone clock |
|---|---|---|
| In-swing ticks that repeat the tick before | 79 % | 0 % |
| Unsmoothed angle about its own smooth curve, in swing (deg) | 3.18 | 0.15 |
| Shipped angle, the same (deg) | 0.61 | 0.04 |
| Unsmoothed, after the scorer's own smoothing (deg) | 1.79 | 0.10 |
| Sensor rotation against the plate, offset removed, median (deg) | 2.6 | 1.4 |
| Trials with sensor rotation within 4 deg of the plate | 130 | 139 |
| Gain, shipped / unsmoothed | 0.93 / 0.99 | 0.93 / 1.00 |
| RMSE not aligned, shipped / unsmoothed (deg) | 8.1 / 5.2 | 8.3 / 5.5 |
| Verdict agreement with gap-filled optics, shipped / unsmoothed | 115 of 120 / 114 of 122 | 125 of 130 / 126 of 132 |
| PT ICC against gap-filled optics, shipped / unsmoothed | 0.81 / 0.81 | 0.85 / 0.90 |
| N equal to optical N, shipped / unsmoothed | 71 of 127 / 82 of 128 | 86 of 136 / 94 of 137 |

What this means for the question asked:

- The filter's cost is the same on both clocks (gain 0.93, lag 65 ms). The conclusion
  about cost does not depend on this.
- On the corpus as logged, the EMA is doing a job it was not chosen for: it takes the
  staircase from 3.2 deg to 0.6. The zero-phase 6 Hz Butterworth does that better (0.41)
  with no amplitude loss. On the phone clock there is nothing left to do (0.15 unsmoothed),
  as on the synthetic phone at its 60 Hz (0.66 unsmoothed, 0.15 after the scorer).
- So the receive-clock tables include a job the filter does only on that clock. The web
  app stamps samples on the phone (PR #137's report, section 1). What the filter is good
  for there is not shown by the receive-clock tables.

What it means beyond this question:

- With the shipped filter on both sides, moving from the receive clock to the phone clock
  moves the stored PT score by more than 0.05 on 7 of 143 trials, more than 0.1 on 5 and
  more than 0.3 on 1, changes 1 of 135 verdicts and N on 27 trials. On screen: 11, 7 and
  4 trials, and 4 verdicts. That is more than removing the filter does (section 2).
- The sensor tracks the plate closer than the 2026-11-18 validation reported, because
  that residual included the staircase (2.6 deg against 1.4 here, offset removed).
- The PT ICC step from 0.85 to 0.90 on the phone clock sits between two candidates that
  differ by one scored trial. Do not read it as more than that.

## 5a. The same tables on the phone clock

Not reviewed, and not a footing. These are the script's own tables for the re-stamped
replay of section 5, printed as it prints them, on the same 145 trials. They are here so
the receive-clock tables in sections 1 to 3 can be read against them. "Shipped" in the
second table is the shipped smoothing on the phone clock; the third table is against the
footing (shipped smoothing on the receive clock). The synthetic-phone tables in sections
1 and 3 are already on the phone's clock and are not repeated.

What they show:

- The filter's cost is unchanged: gain 0.93 against 1.00, lag 65 ms against 0.
- Aligned RMSE no longer separates shipped from unsmoothed (5.4 and 5.4). Unsmoothed
  in-swing roughness is 0.15 deg, against 3.18 on the receive clock.
- Removing the filter changes N on 41 of 143 trials and no stored verdict (3 of 137 on
  screen). The shipped curve lacks 51 of the unsmoothed curve's 1467 counted extrema and
  has 2 it lacks, over 42 trials.
- Against gap-filled optics the two are within a trial or two of each other: 125 of 130
  against 126 of 132, kappa 0.92 against 0.91. The PT ICC step (0.85 to 0.90) sits between
  candidates that differ by one scored trial; do not read it as more than that.
- Still-segment jitter is 0.016 deg shipped and 0.041 unsmoothed. No candidate produces a
  still-segment extremum of 1 deg.

### Phone clock: tracking against shank-plate rotation (145 of 159 paired trials, 13 participants)

Gyro samples arrive every 90 ms (p10-p90 46-99) in bursts of 8.9; on the phone's clock they are 10 ms apart. On this clock 0 % of in-swing ticks repeat the tick before.

| Smoothing | Gain, aligned (p10-p90) | Lag (ms) | RMSE aligned, median / p90 (deg) | RMSE not aligned, median / p90 (deg) | Bias (deg) | In-swing roughness, as output / after the scorer's smoothing (deg) | n / hold seen |
|---|---|---|---|---|---|---|---|
| EMA 72 ms (shipped) | 0.93 (0.82-0.98) | 65 | 5.4 / 9.7 | 8.3 / 11.6 | -3.7 | 0.04 / 0.04 | 145 / 131 |
| no smoothing | 1.00 (0.88-1.05) | 0 | 5.4 / 9.6 | 5.5 / 9.7 | -3.8 | 0.15 / 0.10 | 145 / 131 |
| EMA 50 ms | 0.97 (0.85-1.01) | 45 | 5.3 / 9.6 | 7.0 / 10.6 | -3.7 | 0.06 / 0.05 | 145 / 131 |
| EMA 36 ms | 0.98 (0.86-1.03) | 30 | 5.4 / 9.6 | 6.3 / 10.3 | -3.8 | 0.07 / 0.06 | 145 / 131 |
| EMA 20 ms | 1.00 (0.87-1.04) | 15 | 5.4 / 9.6 | 5.5 / 9.9 | -3.8 | 0.10 / 0.08 | 145 / 131 |
| EMA 10 ms | 1.00 (0.88-1.05) | 5 | 5.5 / 9.6 | 5.4 / 9.7 | -3.8 | 0.13 / 0.09 | 145 / 131 |
| EMA 72 ms, lag-compensated | 0.93 (0.82-0.98) | -5 | 5.4 / 9.7 | 5.5 / 9.8 | -3.7 | 0.04 / 0.04 | 145 / 131 |
| EMA 72 ms, forward-backward | 0.86 (0.77-0.92) | 5 | 5.7 / 9.9 | 5.8 / 9.9 | -3.6 | 0.02 / 0.02 | 145 / 131 |
| Butterworth 6 Hz, zero-phase | 1.00 (0.88-1.05) | 0 | 5.4 / 9.6 | 5.5 / 9.7 | -3.8 | 0.06 / 0.06 | 145 / 131 |
| Butterworth 10 Hz, zero-phase | 1.00 (0.88-1.05) | 0 | 5.4 / 9.6 | 5.5 / 9.7 | -3.8 | 0.09 / 0.08 | 145 / 131 |
| Savitzky-Golay 0.10 s, zero-phase | 1.00 (0.88-1.05) | 0 | 5.4 / 9.6 | 5.5 / 9.7 | -3.8 | 0.10 / 0.09 | 145 / 131 |

### Phone clock: PT score against the shipped smoothing (stored convention, drift correction on)

| Smoothing | A0 change, median (deg) | PT change, median | PT moves > 0.05 / 0.1 / 0.3 | Verdict changes | N changes | n scored / verdicts |
|---|---|---|---|---|---|---|
| EMA 72 ms (shipped) | +0.00 | +0.000 | 0 / 0 / 0 | 0 | 0 | 143 / 136 |
| no smoothing | +0.59 | -0.015 | 6 / 2 / 1 | 0 | 41 | 143 / 136 |
| EMA 50 ms | +0.15 | -0.009 | 3 / 2 / 0 | 1 | 20 | 143 / 136 |
| EMA 36 ms | +0.30 | -0.012 | 6 / 3 / 1 | 1 | 32 | 143 / 136 |
| EMA 20 ms | +0.45 | -0.013 | 7 / 3 / 1 | 1 | 37 | 143 / 136 |
| EMA 10 ms | +0.55 | -0.015 | 7 / 4 / 1 | 2 | 40 | 143 / 136 |
| EMA 72 ms, lag-compensated | +0.03 | +0.000 | 0 / 0 / 0 | 1 | 6 | 143 / 136 |
| EMA 72 ms, forward-backward | -1.81 | +0.011 | 4 / 3 / 2 | 1 | 33 | 142 / 132 |
| Butterworth 6 Hz, zero-phase | +0.55 | -0.015 | 6 / 4 / 1 | 1 | 41 | 143 / 136 |
| Butterworth 10 Hz, zero-phase | +0.58 | -0.015 | 7 / 3 / 1 | 1 | 41 | 143 / 136 |
| Savitzky-Golay 0.10 s, zero-phase | +0.58 | -0.015 | 7 / 3 / 1 | 1 | 42 | 143 / 136 |

### Phone clock: PT score against the footing (shipped smoothing on the receive clock)

| Smoothing | A0 change, median (deg) | PT change, median | PT moves > 0.05 / 0.1 / 0.3, stored | Verdict changes, stored | PT moves > 0.05 / 0.1 / 0.3, on screen | Verdict changes, on screen | N changes | n scored / verdicts |
|---|---|---|---|---|---|---|---|---|
| EMA 72 ms (shipped) | +0.05 | -0.001 | 7 / 5 / 1 | 1 | 11 / 7 / 4 | 4 | 27 | 143 / 135 |
| no smoothing | +0.60 | -0.017 | 9 / 5 / 2 | 1 | 11 / 8 / 3 | 5 | 60 | 143 / 135 |
| EMA 50 ms | +0.19 | -0.009 | 7 / 5 / 1 | 2 | 12 / 8 / 3 | 5 | 41 | 143 / 135 |
| EMA 36 ms | +0.31 | -0.014 | 9 / 5 / 2 | 2 | 11 / 9 / 3 | 5 | 51 | 143 / 135 |
| EMA 20 ms | +0.44 | -0.017 | 10 / 5 / 2 | 2 | 11 / 8 / 3 | 5 | 56 | 143 / 135 |
| EMA 10 ms | +0.53 | -0.017 | 11 / 6 / 2 | 3 | 11 / 8 / 3 | 5 | 59 | 143 / 135 |
| EMA 72 ms, lag-compensated | +0.05 | -0.001 | 6 / 5 / 1 | 2 | 11 / 7 / 4 | 4 | 28 | 143 / 135 |
| EMA 72 ms, forward-backward | -1.72 | +0.010 | 8 / 5 / 2 | 1 | 13 / 10 / 4 | 5 | 30 | 142 / 132 |
| Butterworth 6 Hz, zero-phase | +0.54 | -0.017 | 10 / 6 / 2 | 2 | 11 / 8 / 3 | 5 | 60 | 143 / 135 |
| Butterworth 10 Hz, zero-phase | +0.54 | -0.017 | 10 / 6 / 2 | 2 | 12 / 8 / 3 | 5 | 60 | 143 / 135 |
| Savitzky-Golay 0.10 s, zero-phase | +0.56 | -0.018 | 10 / 6 / 2 | 2 | 12 / 8 / 3 | 5 | 61 | 143 / 135 |

### Phone clock: the same on the on-screen convention (drift correction off)

| Smoothing | PT change, median | PT moves > 0.05 / 0.1 / 0.3 | Verdict changes | n scored / verdicts |
|---|---|---|---|---|
| EMA 72 ms (shipped) | +0.000 | 0 / 0 / 0 | 0 | 143 / 137 |
| no smoothing | -0.015 | 6 / 5 / 2 | 3 | 143 / 137 |
| EMA 50 ms | -0.008 | 3 / 3 / 2 | 1 | 143 / 137 |
| EMA 36 ms | -0.012 | 4 / 3 / 2 | 1 | 143 / 137 |
| EMA 20 ms | -0.015 | 6 / 4 / 2 | 3 | 143 / 137 |
| EMA 10 ms | -0.015 | 7 / 5 / 2 | 3 | 143 / 137 |
| EMA 72 ms, lag-compensated | +0.000 | 0 / 0 / 0 | 0 | 143 / 137 |
| EMA 72 ms, forward-backward | +0.011 | 3 / 2 / 2 | 2 | 142 / 134 |
| Butterworth 6 Hz, zero-phase | -0.016 | 6 / 5 / 2 | 3 | 143 / 137 |
| Butterworth 10 Hz, zero-phase | -0.015 | 7 / 5 / 2 | 3 | 143 / 137 |
| Savitzky-Golay 0.10 s, zero-phase | -0.015 | 6 / 5 / 2 | 3 | 143 / 137 |

### Phone clock: against the gap-filled optical score (well-tracked trials, n = 139)

| Smoothing | Verdict agreement | Kappa | PT ICC | PT bias | A0 ICC | A0 minus optical, median (deg) | N equal | Optical extrema missed / invented (of) |
|---|---|---|---|---|---|---|---|---|
| EMA 72 ms (shipped) | 125 of 130 | 0.92 | 0.85 | +0.023 | 0.68 | -2.7 | 86 of 136 | 171 / 123 (1385) |
| no smoothing | 126 of 132 | 0.91 | 0.90 | -0.001 | 0.68 | -1.9 | 94 of 137 | 119 / 127 (1398) |
| EMA 50 ms | 125 of 130 | 0.92 | 0.85 | +0.013 | 0.68 | -2.4 | 91 of 136 | 148 / 123 (1385) |
| EMA 36 ms | 126 of 132 | 0.91 | 0.90 | +0.002 | 0.68 | -2.2 | 95 of 137 | 142 / 138 (1398) |
| EMA 20 ms | 126 of 132 | 0.91 | 0.90 | +0.000 | 0.68 | -2.1 | 94 of 137 | 129 / 133 (1398) |
| EMA 10 ms | 126 of 132 | 0.91 | 0.90 | -0.001 | 0.68 | -2.1 | 94 of 137 | 121 / 129 (1398) |
| EMA 72 ms, lag-compensated | 124 of 130 | 0.91 | 0.85 | +0.023 | 0.67 | -2.4 | 83 of 136 | 140 / 92 (1385) |
| EMA 72 ms, forward-backward | 122 of 126 | 0.94 | 0.79 | +0.047 | 0.57 | -4.5 | 65 of 136 | 171 / 77 (1382) |
| Butterworth 6 Hz, zero-phase | 126 of 132 | 0.91 | 0.90 | -0.001 | 0.68 | -2.0 | 94 of 137 | 119 / 125 (1398) |
| Butterworth 10 Hz, zero-phase | 126 of 132 | 0.91 | 0.90 | -0.001 | 0.68 | -1.9 | 94 of 137 | 119 / 127 (1398) |
| Savitzky-Golay 0.10 s, zero-phase | 126 of 132 | 0.91 | 0.90 | -0.001 | 0.68 | -1.9 | 94 of 137 | 119 / 127 (1398) |

### Phone clock: against the gap-filled optical score (all evaluated trials)

| Smoothing | Verdict agreement | Kappa | PT ICC | PT bias | A0 ICC | A0 minus optical, median (deg) | N equal | Optical extrema missed / invented (of) |
|---|---|---|---|---|---|---|---|---|
| EMA 72 ms (shipped) | 127 of 134 | 0.90 | 0.85 | +0.025 | 0.15 | -2.7 | 88 of 141 | 201 / 151 (1440) |
| no smoothing | 129 of 136 | 0.90 | 0.90 | +0.000 | 0.15 | -2.0 | 94 of 142 | 144 / 153 (1453) |
| EMA 50 ms | 128 of 134 | 0.91 | 0.85 | +0.015 | 0.15 | -2.4 | 93 of 141 | 177 / 150 (1440) |
| EMA 36 ms | 129 of 136 | 0.90 | 0.90 | +0.004 | 0.15 | -2.3 | 95 of 142 | 169 / 165 (1453) |
| EMA 20 ms | 129 of 136 | 0.90 | 0.90 | +0.001 | 0.15 | -2.1 | 94 of 142 | 154 / 159 (1453) |
| EMA 10 ms | 129 of 136 | 0.90 | 0.90 | +0.000 | 0.15 | -2.1 | 94 of 142 | 146 / 155 (1453) |
| EMA 72 ms, lag-compensated | 126 of 134 | 0.88 | 0.85 | +0.025 | 0.15 | -2.5 | 85 of 141 | 165 / 115 (1440) |
| EMA 72 ms, forward-backward | 125 of 130 | 0.92 | 0.79 | +0.049 | 0.14 | -4.5 | 67 of 141 | 199 / 102 (1437) |
| Butterworth 6 Hz, zero-phase | 129 of 136 | 0.90 | 0.90 | +0.000 | 0.15 | -2.0 | 94 of 142 | 144 / 152 (1453) |
| Butterworth 10 Hz, zero-phase | 129 of 136 | 0.90 | 0.90 | +0.000 | 0.15 | -2.0 | 94 of 142 | 144 / 153 (1453) |
| Savitzky-Golay 0.10 s, zero-phase | 129 of 136 | 0.90 | 0.90 | +0.000 | 0.15 | -2.0 | 94 of 142 | 144 / 153 (1453) |

### Phone clock: jitter on still segments (434 s over 118 trials) and counted extrema

| Smoothing | Jitter RMS, median / p90 (deg) | After the scorer's own smoothing, median / p90 (deg) | Largest peak-to-peak (deg) | Still-segment extrema >= 1.0 / >= 0.2 deg | Counted extrema missed / invented against no smoothing (of) | Trials differing |
|---|---|---|---|---|---|---|
| EMA 72 ms (shipped) | 0.016 / 0.028 | 0.016 / 0.027 | 0.23 | 0 / 214 | 51 / 2 (1467) | 42 |
| no smoothing | 0.041 / 0.058 | 0.034 / 0.053 | 0.53 | 0 / 596 | 0 / 0 (1488) | 0 |
| EMA 50 ms | 0.021 / 0.035 | 0.020 / 0.034 | 0.29 | 0 / 300 | 29 / 2 (1467) | 26 |
| EMA 36 ms | 0.025 / 0.041 | 0.024 / 0.040 | 0.34 | 0 / 367 | 13 / 1 (1488) | 13 |
| EMA 20 ms | 0.032 / 0.049 | 0.029 / 0.048 | 0.43 | 0 / 480 | 5 / 1 (1488) | 6 |
| EMA 10 ms | 0.037 / 0.055 | 0.033 / 0.052 | 0.49 | 0 / 565 | 2 / 2 (1488) | 4 |
| EMA 72 ms, lag-compensated | 0.017 / 0.031 | 0.017 / 0.031 | 0.63 | 0 / 203 | 49 / 2 (1467) | 42 |
| EMA 72 ms, forward-backward | 0.009 / 0.017 | 0.009 / 0.017 | 0.32 | 0 / 74 | 122 / 1 (1469) | 71 |
| Butterworth 6 Hz, zero-phase | 0.025 / 0.044 | 0.024 / 0.043 | 0.60 | 0 / 395 | 3 / 1 (1488) | 4 |
| Butterworth 10 Hz, zero-phase | 0.033 / 0.052 | 0.031 / 0.050 | 0.53 | 0 / 518 | 1 / 1 (1488) | 2 |
| Savitzky-Golay 0.10 s, zero-phase | 0.034 / 0.053 | 0.033 / 0.052 | 0.53 | 0 / 553 | 0 / 1 (1488) | 1 |

### Phone clock: amplitude cost derived a second way

| Smoothing | Gain predicted from each trial's swing frequency | Tracking gain / unsmoothed tracking gain | First rebound / unsmoothed first rebound | First rebound / optical first rebound (well-tracked) | n |
|---|---|---|---|---|---|
| EMA 72 ms (shipped) | 0.919 | 0.935 | 0.901 | 0.949 (n 126) | 135 |
| no smoothing | 1.000 | 1.000 | 1.000 | 1.063 (n 129) | 135 |
| EMA 50 ms | 0.959 | 0.966 | 0.951 | 1.004 (n 127) | 135 |
| EMA 36 ms | 0.978 | 0.981 | 0.973 | 1.030 (n 129) | 135 |
| EMA 20 ms | 0.993 | 0.995 | 0.991 | 1.053 (n 129) | 135 |
| EMA 10 ms | 0.998 | 0.999 | 0.998 | 1.061 (n 129) | 135 |

## 6. If a candidate were adopted

This report does not propose adopting one. The list is what an adoption would involve.

This would be a scoring-footing change under the Quality bar: it lands alone, with the
corpus before and after and every changed trial explained, the Rust core run on real
trials, parity across the ports, an independent review and a version bump.

- **Footing id.** `ref-100hz-ema0.5-flexrec` names the EMA. A new id is needed in
  `REFERENCE_REPLAY_CONFIG` (Python), `ReplayConfig::reference()` and `SCORING_FOOTING`
  (Rust), the mirror in `neuromech/phone_trial.py` (`APP_EMA_ALPHA`, which sets each
  synthetic trial's expected values), and the pins in `tests/test_pt_zone_parity.py`.
- **`HEALTHY_REF`.** Derived from control curves on this footing. A0 rises (median
  +0.47 deg) and N rises on a third of trials, so it has to be re-derived, in the same PR,
  with a new `SCORE_FORMULA_ID`, in Python, Rust and C#. The PT changes in section 2 are
  against today's reference; a re-derived one would absorb part of the -0.017.
- **Three-port parity.** No smoothing is already expressible in Python and Rust
  (`alpha` 1.0 is passed through unchanged by both `rescale_ema_alpha`s), so it needs no
  new filter code; the C# scorer has no replay and only takes the new reference. A
  zero-phase filter is new code in Python and Rust with its own edge handling to hold in
  parity, and the live trace cannot run it, so the live and scored curves would differ by
  more than they already do.
- **Stored records.** Every stored record is on the EMA footing. The trends view already
  breaks a series where `scoring_footing` changes; it would break again. Records can be
  re-scored only where the raw export was kept.
- **Corpus and reports.** Every phone-derived corpus number moves, including PR #130's
  table and the 2026-11-18 validation. neuromech's intended bands and near-edge allowlist
  are judged on the app footing through `phone_trial` and would need re-running; the
  smoothing is the documented gap between the app's score and the 100 Hz kinematic score
  there, so that gap should shrink.
- **Bench plan.** A3 (gain) and, as I read it, A1 (whole-swing RMSE) and A9 (fitted lag
  against tap lag) all see the filter's 65 ms and 0.93. They should say which smoothing
  signal A is on before the limits are fixed.

## 7. Re-derived a second way

Before opening the PR I checked a sample of the numbers by a different route:

1. The shipped row reproduces PR #130's published figures (gain 0.93, RMSE median 4.8 deg,
   p90 9.9, 145 aligned, 132 with the hold seen), which were produced by other code paths
   in `imu_optitrack_validation.evaluate_trial`.
2. A hand-written loop EMA over the unsmoothed replay equals the shipped replay on all
   145 trials (largest difference 0.0 deg), so "unsmoothed" really is the shipped curve
   minus only its EMA.
3. Tracking on every fifth trial (28) with a separately written comparison
   (`track_against`: real optical frames only, no 60 Hz grid, no gap interpolation, its
   own 1 ms delay search): gain 0.925 shipped and 0.991 unsmoothed against 0.934 and 1.002
   from `tracking_agreement` on the same trials; lag 65 and 0 ms from both; shipped over
   unsmoothed 0.940 against 0.936.
4. The amplitude cost from the swing frequency alone (0.919) against the measured ratios
   (0.934 tracking, 0.895 first rebound), with the reason they differ in section 1.
5. PT scores on that sample through `imu_optitrack_validation.score_curve` instead of this
   script's scorer call: 58 of 58 identical.
6. Still-segment jitter from a periodogram of the unsmoothed windows with the EMA applied
   as its transfer function: 0.061 to 0.025 deg, against 0.052 to 0.019 from the
   time-domain high-pass. The two cut the 3 Hz boundary differently; the ratio agrees.

These checks share the same replay and the same optical loader. They test this script's
arithmetic, not those.

## Not verified

- **No other port was run.** Every candidate exists only in this Python script. The Rust
  core, the wasm and the app were not built or run; nothing here shows a candidate would
  hold parity.
- **No `HEALTHY_REF` re-derivation** under any candidate, and the zone bands are the
  provisional ones as they stand. Verdict counts are against today's reference and bands.
- **Test-retest reliability** under each candidate was not computed. It is the measure
  earlier scorer decisions were made on, and a smoother curve could plausibly help it.
- **The app's own recordings.** None is paired with truth, so none was analysed. What the
  filter buys in the app rests on the synthetic phone and on the re-stamped corpus.
- **The re-stamped replay** is a sensitivity. In this report the replay's hold and release
  logic was not reviewed on the phone clock, Rust was not run that way, and one trial's
  three sensors are 54 ms apart on it. PR #137's report covers the clock question and
  recommends the phone clock with a condition; the owner has not decided. The section 5a
  tables have not been reviewed, and they were not reconciled line by line with PR #137's.
- **The synthetic noise model** is white gyro and accelerometer noise with a fixed bias:
  no strap wobble, soft tissue or vibration. 4x is an arbitrary multiple. A real phone
  with a worse gyro, or a loose mount, was not represented.
- **Still segments of real recordings** are picked by a rule on the measured curve itself
  and include tremor; 35 of the 145 trials have none.
- **Motive's own filtering** of the marker data.
- **The live path** (the on-screen trace and its display smoothing) was not looked at.
- **Uncertainty.** No confidence intervals; trials within a participant are not
  independent; candidates that differ by a few trials are not distinguished.
- **The bench reading** of A1 and A9 is mine from the plan text; A3 is arithmetic.
- **Review.** Two independent reviews reproduced the numbers and asked for the summary
  to be rewritten around the clock, which this revision does. The second-way checks in
  section 7 are my own.
- 14 of the 159 paired trials are not in any figure (9 never zero, 4 unreadable, 1 no
  overlap).

## Regenerating

With the project `.venv`, from the repository root:

    python smoothing_filter_cost_benefit.py --part response
    python smoothing_filter_cost_benefit.py --part synthetic
    python smoothing_filter_cost_benefit.py --part corpus --cache-dir <a folder outside the repo>

The corpus part needs the recordings (found through `batch_imu_vs_optitrack_rmse`, about
20 minutes). It prints every table here, including section 5a, for both clocks;
`--out` writes the aggregates as
JSON. The by-swing synthetic table is in that JSON under `by_swing`.
