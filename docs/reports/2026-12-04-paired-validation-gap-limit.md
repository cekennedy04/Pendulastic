# Paired phone-against-OptiTrack validation with the optical gap fill bounded at 0.25 s (2026-12-04)

Dated note. Analysis only: the scorer, the loader on main, `HEALTHY_REF`, the Rust core and the app are
not changed. Aggregates only; per-trial tables are local. The deck is not edited.

Owner request (2026-12-02): cap gap filling at 0.25 s in the phone-versus-OptiTrack comparison and
re-run it. The limit is one constant, `optitrack_gap_fill.MAX_FILL_GAP_S`, used by
`imu_optitrack_validation.py` (its `_on_grid`, which bridged 0.05 s from the nearest frame, about a
0.1 s gap) and `pt_disagreement_diag.py` (which filled every gap). Gaps longer than 0.25 s stay
unfilled and are left out as before. Code: `optitrack_gap_fill.py`,
`paired_validation_fill_limit.py` (the limit sweep), `compare_validation_runs.py` (the before/after
tables); tests in `tests/test_optitrack_gap_fill.py`, `tests/test_paired_validation_fill_limit.py`,
`tests/test_compare_validation_runs.py`, none of which need recordings.

## Answer

**1. The tracking numbers on the deck move slightly; the PT and parameter numbers on the deck do
not move, because `imu_optitrack_validation.py` never filled gaps when scoring PT.** It filled only to
align the curves for tracking. So the cap changes tracking and nothing else in that module.

| Deck number (sensor, fitted axis) | before | after (0.25 s) |
|---|---|---|
| median RMSE | 3.86 deg (3.9) | 3.86 deg (3.9, unchanged) |
| bias | -0.42 deg (-0.4) | -0.29 deg (-0.3) |
| limits of agreement | -9.95 to +9.10 (-9.9 to +9.1) | -10.31 to +9.73 (-10.3 to +9.7) |
| trials with a shared hold | 132 of 145 | 132 of 145 (one trial gains a hold, one loses it) |
| PT verdict kappa (module scoring, gaps not filled) | 0.60 | 0.60 |
| parameter ICCs (module scoring, gaps not filled) | see below | identical |

**2. Where gaps ARE filled for PT, the 0.25 s cap costs agreement against the earlier unlimited
fill.** On the same 132 paired trials, sensor rotation against shank rotation:

| optical fill limit | optical scorable | verdict agreement (n compared) | kappa | PT ICC trial / leg | A0 ICC | area ratio ICC |
|---|---|---|---|---|---|---|
| none (as recorded) | 132 | 96 of 127 | 0.59 | 0.77 / 0.76 | 0.57 | 0.45 |
| 0.05 s | 132 | 93 of 126 | 0.57 | 0.74 / 0.69 | 0.56 | 0.47 |
| 0.1 s | 132 | 98 of 126 | 0.62 | 0.74 / 0.70 | 0.56 | 0.49 |
| **0.25 s** | 132 | 107 of 126 | **0.73** | 0.76 / 0.73 | 0.56 | 0.56 |
| 0.5 s | 132 | 120 of 126 | **0.91** | 0.83 / 0.89 | 0.55 | 0.72 |
| every gap | 131 | 120 of 125 | **0.92** | 0.86 / 0.82 | 0.75 | 0.81 |

**The trade-off.** 0.25 s is the longest limit the punch-out test (#154) supports, because a fill
that long barely moves the score on a take that was whole. Real takes also have gaps inside the
swing longer than 0.25 s (77 of 281 takes, against 7 for 0.5 s), and a take scored with those gaps
left in is distorted: the optical PT median is 0.172 at 0.25 s against 0.124 at 0.5 s and every gap
(phone 0.118), and the verdict kappa is 0.73 against 0.91 and 0.92. So the limit that is safe for
a fill in a whole take (0.25 s) is not the limit at which phone and optics agree (0.5 s). The
punch-out test cannot say whether a longer fill is right for the long real gaps, because a take
with such gaps has no truth behind them; it says only that a 0.5 s hole cut into a whole take
moves PT by 0.029 or less on 90% of positions and crosses the 0.2 line in 2 of 324. **This report
does not pick the limit; that goes back to the owner.**

## What changed, run on the same trials

159 optical takes; the before and after runs of `imu_optitrack_validation.py` cover the same 159 trials
(no trial gains or loses an alignment). `pt_disagreement_diag.py`'s well-tracked set is 130 trials
before and 132 after, because its selection uses the same grid function; the limit sweep above uses
the 132. Not verified: the diagnosis' own before and after on identical trials (the two extra trials
move its medians a little).

### Tracking: sensor (rotation about its fitted axis)

| | before | after |
|---|---|---|
| trials aligned | 145 | 145 |
| trials with a shared hold | 132 | 132 |
| median RMSE (deg) | 3.86 | 3.86 |
| 90th percentile RMSE (deg) | 6.77 | 6.79 |
| bias (deg) | -0.42 | -0.29 |
| limits of agreement, low (deg) | -9.95 | -10.31 |
| limits of agreement, high (deg) | +9.10 | +9.73 |
| median offset-removed RMSE (deg) | 2.58 | 2.58 |
| median gain | 1.00 | 1.00 |
| median r | 0.988 | 0.989 |
| trials with r under 0.9 | 2 | 2 |

Same trials in both runs: 159 (only before 0, only after 0). Gain an alignment: 0; lose one: 0. Gain a shared hold: 1; lose one: 1.

### Tracking: app angle

| | before | after |
|---|---|---|
| trials aligned | 145 | 145 |
| trials with a shared hold | 132 | 132 |
| median RMSE (deg) | 4.79 | 4.78 |
| 90th percentile RMSE (deg) | 9.90 | 9.88 |
| bias (deg) | -3.44 | -3.24 |
| limits of agreement, low (deg) | -15.72 | -15.93 |
| limits of agreement, high (deg) | +8.85 | +9.44 |
| median offset-removed RMSE (deg) | 2.09 | 2.11 |
| median gain | 0.93 | 0.93 |
| median r | 0.994 | 0.994 |
| trials with r under 0.9 | 6 | 6 |

Same trials in both runs: 159 (only before 0, only after 0). Gain an alignment: 0; lose one: 0. Gain a shared hold: 1; lose one: 1.

### PT agreement: sensor rotation against shank rotation, as scored in this module (optical gaps not filled)

| | before | after |
|---|---|---|
| verdict agreement | 105 of 137 | 105 of 137 |
| kappa | 0.60 | 0.60 |
| pt ICC (trial) | 0.67 (n 137) | 0.67 (n 137) |
| A0_deg ICC (trial) | 0.53 (n 137) | 0.53 (n 137) |
| R2n ICC (trial) | 0.47 (n 137) | 0.47 (n 137) |
| area_ratio ICC (trial) | 0.14 (n 137) | 0.14 (n 137) |
| phi_max_ratio ICC (trial) | 0.89 (n 137) | 0.89 (n 137) |
| f ICC (trial) | 0.92 (n 137) | 0.92 (n 137) |
| N ICC (trial) | 0.97 (n 137) | 0.97 (n 137) |
| pt ICC (leg) | 0.81 (n 37) | 0.81 (n 37) |
| A0_deg ICC (leg) | 0.67 (n 37) | 0.67 (n 37) |
| R2n ICC (leg) | 0.56 (n 37) | 0.56 (n 37) |
| area_ratio ICC (leg) | 0.25 (n 37) | 0.25 (n 37) |
| phi_max_ratio ICC (leg) | 0.89 (n 37) | 0.89 (n 37) |
| f ICC (leg) | 0.99 (n 37) | 0.99 (n 37) |
| N ICC (leg) | 0.97 (n 37) | 0.97 (n 37) |

### PT agreement: app angle against shank rotation, as scored in this module (optical gaps not filled)

| | before | after |
|---|---|---|
| verdict agreement | 99 of 133 | 99 of 133 |
| kappa | 0.56 | 0.56 |
| pt ICC (trial) | 0.66 (n 133) | 0.66 (n 133) |
| A0_deg ICC (trial) | 0.55 (n 133) | 0.55 (n 133) |
| R2n ICC (trial) | 0.48 (n 133) | 0.48 (n 133) |
| area_ratio ICC (trial) | 0.15 (n 133) | 0.15 (n 133) |
| phi_max_ratio ICC (trial) | 0.85 (n 133) | 0.85 (n 133) |
| f ICC (trial) | 0.57 (n 133) | 0.57 (n 133) |
| N ICC (trial) | 0.94 (n 133) | 0.94 (n 133) |
| pt ICC (leg) | 0.77 (n 37) | 0.77 (n 37) |
| A0_deg ICC (leg) | 0.65 (n 37) | 0.65 (n 37) |
| R2n ICC (leg) | 0.58 (n 37) | 0.58 (n 37) |
| area_ratio ICC (leg) | 0.16 (n 37) | 0.16 (n 37) |
| phi_max_ratio ICC (leg) | 0.89 (n 37) | 0.89 (n 37) |
| f ICC (leg) | 0.99 (n 37) | 0.99 (n 37) |
| N ICC (leg) | 0.93 (n 37) | 0.93 (n 37) |


## The diagnosis script, before and after

`pt_disagreement_diag.py`, step "v1b_gaps_filled" (same window, optical gaps filled, each curve at its own
rate; sensor rotation against shank rotation). Before: every gap filled. After: gaps up to 0.25 s.

| | before (every gap) | after (0.25 s) |
|---|---|---|
| trials in the step | 129 | 132 |
| PT ICC | 0.86 | 0.76 |
| A0 ICC | 0.76 | 0.56 |
| area ratio ICC | 0.81 | 0.56 |
| optical PT median (phone 0.12) | 0.126 | 0.172 |
| optical area ratio median (phone 0.056) | 0.055 | 0.073 |

The earlier report's reading (`2026-11-18-pt-score-disagreement-diagnosis.md`: the disagreement is mostly
dropped frames; kappa 0.63 to 0.92 once gaps are filled) holds only for a fill that reaches the long
gaps. With a 0.25 s cap the kappa is 0.73.

## Limit sweep (both phone curves)

Every row is the same 132 trials; only the optical fill limit changes.

## Trials

159 trials with an OptiTrack take; 132 are paired and well tracked (lag found, tracking agreement ok, SD under 4 deg; the diagnosis' own selection); 13 could not be read. Median share of optical frames missing on them: 0.28.

## Phone curve: sensor rotation about its fitted axis

| optical fill limit | optical scorable | verdict agreement | kappa | optical not interpretable | PT ICC (trial) | PT ICC (leg) | PT optical median | PT phone median | A0 ICC | area ratio ICC |
|---|---|---|---|---|---|---|---|---|---|---|
| none | 132 of 132 | 96 of 127 | 0.59 | 0 | 0.77 | 0.76 | 0.224 | 0.118 | 0.57 | 0.45 |
| 0.05 s | 132 of 132 | 93 of 126 | 0.57 | 1 | 0.74 | 0.69 | 0.211 | 0.118 | 0.56 | 0.47 |
| 0.1 s | 132 of 132 | 98 of 126 | 0.62 | 1 | 0.74 | 0.70 | 0.203 | 0.118 | 0.56 | 0.49 |
| 0.25 s | 132 of 132 | 107 of 126 | 0.73 | 1 | 0.76 | 0.73 | 0.172 | 0.118 | 0.56 | 0.56 |
| 0.5 s | 132 of 132 | 120 of 126 | 0.91 | 1 | 0.83 | 0.89 | 0.124 | 0.118 | 0.55 | 0.72 |
| all | 131 of 132 | 120 of 125 | 0.92 | 1 | 0.86 | 0.82 | 0.124 | 0.118 | 0.75 | 0.81 |

## Phone curve: the app's angle

| optical fill limit | optical scorable | verdict agreement | kappa | optical not interpretable | PT ICC (trial) | PT ICC (leg) | PT optical median | PT phone median | A0 ICC | area ratio ICC |
|---|---|---|---|---|---|---|---|---|---|---|
| none | 132 of 132 | 92 of 124 | 0.56 | 0 | 0.73 | 0.66 | 0.218 | 0.133 | 0.58 | 0.41 |
| 0.05 s | 132 of 132 | 91 of 123 | 0.56 | 1 | 0.69 | 0.57 | 0.209 | 0.133 | 0.58 | 0.43 |
| 0.1 s | 132 of 132 | 96 of 123 | 0.63 | 1 | 0.70 | 0.58 | 0.199 | 0.133 | 0.58 | 0.45 |
| 0.25 s | 132 of 132 | 105 of 123 | 0.74 | 1 | 0.71 | 0.62 | 0.165 | 0.133 | 0.58 | 0.51 |
| 0.5 s | 132 of 132 | 117 of 123 | 0.91 | 1 | 0.78 | 0.85 | 0.124 | 0.133 | 0.57 | 0.65 |
| all | 131 of 132 | 117 of 122 | 0.92 | 1 | 0.81 | 0.95 | 0.124 | 0.135 | 0.68 | 0.74 |


## Limits and what was not checked

- Selection: tracking agreement is computed on the bounded grid, so two trials enter the well-tracked set at
  0.25 s that did not before; the before/after of the tracking summary is on all 159 trials.
- `smoothing_filter_cost_benefit.py` also calls `_on_grid`; its numbers move slightly with the new limit and
  were not re-run here.
- The worst sensor-tracking trials are mostly a constant offset that appears within 0.6 s of release, and 6
  of the 12 worst have no missing optical frames in the drop (manager session note); a fill does not remove
  those and this run does not claim to.
- A real gap inside the swing that is longer than the limit is left in the curve the scorer is handed. That
  is the likely reason agreement is lower at 0.25 s than at 0.5 s (the optical PT median falls from 0.172 to
  0.124 as the limit grows), but this run does not isolate it.
