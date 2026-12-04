# Paired phone-against-OptiTrack validation with the optical gap fill bounded at 0.5 s for PT (2026-12-04)

Dated note. Analysis only: the scorer, the loader on main, `HEALTHY_REF`, the Rust core and the app are
not changed. Aggregates only; per-trial tables are local. The deck is not edited.

Owner request (2026-12-02): cap gap filling in the phone-versus-OptiTrack comparison and re-run it. The
limit was first written as 0.25 s; the owner then asked for a recommendation and said to proceed with it.
The recommendation was 0.5 s **for scoring PT and the parameters from the optical curve, not for the
waveform tracking**: scoring tracking against a straight line across a half-second gap measures the
interpolation, not the phone. So there are two named limits in `optitrack_gap_fill.py`:

- `MAX_FILL_GAP_S = 0.5`: PT and parameters from the optical curve (`pt_disagreement_diag.py`, the
  default of the sweep in `paired_validation_fill_limit.py`). Gaps longer than 0.5 s stay unfilled.
- `TRACKING_MAX_DIST_TO_FRAME_S = 0.05`: `imu_optitrack_validation._on_grid`, which compares the phone's
  waveform with the optical one sample by sample. This is what main already did (a grid point is bridged
  only if a tracked frame is within 0.05 s, about a 0.1 s gap). `imu_optitrack_validation.py` is
  **unchanged from main** in this PR.

Code: `optitrack_gap_fill.py`, `paired_validation_fill_limit.py` (the limit sweep),
`compare_validation_runs.py` (the before/after tables); tests in `tests/test_optitrack_gap_fill.py`,
`tests/test_paired_validation_fill_limit.py`, `tests/test_compare_validation_runs.py`, none of which need
recordings.

## Answer

**1. The tracking numbers do not move.** Re-run of `imu_optitrack_validation.py` after this PR, on the
same 159 trials: the per-trial output is byte-identical to the run of main. Sensor (fitted axis): median
RMSE 3.86 deg, bias -0.42, limits of agreement -9.95 to +9.10, shared hold 132 of 145. App angle: median
4.79, bias -3.44. The PT and parameter figures of that module do not move either (kappa 0.60, 105 of 137):
it never filled gaps when scoring PT.

**2. Where the optical gaps are filled to score PT, 0.5 s is where phone and optics agree.** Sensor
rotation against shank rotation, the same 130 well-tracked trials in every row (the diagnosis' own
selection, made with the unchanged tracking grid, so it does not depend on the fill limit):

| optical fill limit | verdict agreement (n compared) | kappa | PT ICC trial / leg | A0 ICC | area ratio ICC | optical PT median (phone 0.119) |
|---|---|---|---|---|---|---|
| none (as recorded) | 96 of 125 | 0.61 | 0.78 / 0.77 | 0.57 | 0.48 | 0.218 |
| 0.05 s | 94 of 124 | 0.60 | 0.74 / 0.70 | 0.56 | 0.49 | 0.209 |
| 0.1 s | 98 of 124 | 0.64 | 0.75 / 0.71 | 0.56 | 0.51 | 0.199 |
| 0.25 s | 107 of 124 | 0.76 | 0.76 / 0.74 | 0.56 | 0.59 | 0.163 |
| **0.5 s** | 118 of 124 | **0.91** | 0.83 / 0.89 | 0.56 | 0.72 | 0.125 |
| every gap | 118 of 123 | 0.92 | 0.86 / 0.82 | 0.76 | 0.81 | 0.126 |

**What the deck's PT-score slide would carry** (sensor against shank): the module scoring the deck uses
today (gaps not filled, 137 trials): verdict kappa 0.60, PT ICC 0.67, A0 ICC 0.53, area ratio ICC 0.14.
With the optical gaps filled to 0.5 s, on the 130 well-tracked trials: kappa 0.91 (118 of 124 compared),
PT ICC 0.83, A0 ICC 0.56, area ratio ICC 0.72. These are two different trial sets and two different
window and grid conventions; the like-for-like comparison is the same 130 trials with no fill (kappa 0.61,
PT 0.78, A0 0.57, area ratio 0.48) against 0.5 s (above). The app angle, 130 trials: kappa 0.58 with no
fill to 0.91 at 0.5 s (115 of 121), PT ICC 0.73 to 0.78, A0 0.58 to 0.57, area ratio 0.43 to 0.65.

**The cost of 0.5 s, stated plainly.**

- The punch-out test (#154), a hole cut into a take that was whole, gave at 0.5 s a 90th percentile
  |dPT| of 0.029, 2 of 324 positions crossing the 0.2 line, and a maximum |dPT| of 0.64. At 0.25 s the
  same test gave 0.006 or less at 90% of positions and no crossing. So a 0.5 s fill is not harmless: it
  occasionally changes a verdict, and by a lot when it does.
- 7 of 281 takes still keep a gap above 0.5 s inside the swing (77 of 281 above 0.25 s). Those takes are
  scored with the gap left in the curve the scorer is handed.
- The punch-out test cannot say whether a longer fill is right for the long real gaps, because a take
  with such gaps has no truth behind them.

Why 0.5 s: the verdict kappa between phone and optics is 0.91 at 0.5 s against 0.76 at 0.25 s, and the
optical PT median (0.125) moves to within 0.01 of the phone's (0.119).

## What changed, run on the same trials

159 optical takes; the before run is main as it was, the after run is this PR, both of
`imu_optitrack_validation.py`.

### Tracking: sensor (rotation about its fitted axis)

| | before | after (this PR) |
|---|---|---|
| trials aligned | 145 | 145 |
| trials with a shared hold | 132 | 132 |
| median RMSE (deg) | 3.86 | 3.86 |
| 90th percentile RMSE (deg) | 6.77 | 6.77 |
| bias (deg) | -0.42 | -0.42 |
| limits of agreement, low (deg) | -9.95 | -9.95 |
| limits of agreement, high (deg) | +9.10 | +9.10 |
| median offset-removed RMSE (deg) | 2.58 | 2.58 |
| median gain | 1.00 | 1.00 |
| median r | 0.988 | 0.988 |
| trials with r under 0.9 | 2 | 2 |

Same trials in both runs: 159 (only before 0, only after 0). Gain an alignment: 0; lose one: 0. Gain a shared hold: 0; lose one: 0.

### Tracking: app angle

| | before | after (this PR) |
|---|---|---|
| trials aligned | 145 | 145 |
| trials with a shared hold | 132 | 132 |
| median RMSE (deg) | 4.79 | 4.79 |
| 90th percentile RMSE (deg) | 9.90 | 9.90 |
| bias (deg) | -3.44 | -3.44 |
| limits of agreement, low (deg) | -15.72 | -15.72 |
| limits of agreement, high (deg) | +8.85 | +8.85 |
| median offset-removed RMSE (deg) | 2.09 | 2.09 |
| median gain | 0.93 | 0.93 |
| median r | 0.994 | 0.994 |
| trials with r under 0.9 | 6 | 6 |

Same trials in both runs: 159 (only before 0, only after 0). Gain an alignment: 0; lose one: 0. Gain a shared hold: 0; lose one: 0.

### PT agreement: sensor rotation against shank rotation, as scored in this module (optical gaps not filled)

| | before | after (this PR) |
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

| | before | after (this PR) |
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
rate; sensor rotation against shank rotation). Before: every gap filled. After: gaps up to 0.5 s. Its
well-tracked set is 130 trials after; before it was 129 scored in this step (130 selected).

| | before (every gap) | after (0.5 s) |
|---|---|---|
| trials in the step | 129 | 130 |
| PT ICC | 0.86 | 0.83 |
| A0 ICC | 0.76 | 0.56 |
| area ratio ICC | 0.81 | 0.72 |
| optical PT median | 0.126 | 0.125 |
| optical area ratio median | 0.055 | 0.057 |

The earlier report's reading (`2026-11-18-pt-score-disagreement-diagnosis.md`: the disagreement is mostly
dropped frames; kappa 0.63 to 0.92 once gaps are filled) holds for a fill that reaches the long gaps:
kappa is 0.91 at 0.5 s, 0.76 at 0.25 s, 0.92 with every gap filled. A0 does not recover at 0.5 s (0.56
against 0.76 with every gap).

## Limit sweep (both phone curves)

Every row within a table is the same 130 trials; only the optical fill limit changes.

### Trials

159 trials with an OptiTrack take; 130 are paired and well tracked (lag found, tracking agreement ok, SD under 4 deg; the diagnosis' own selection); 13 could not be read. Median share of optical frames missing on them: 0.28.

### Phone curve: sensor rotation about its fitted axis

| optical fill limit | optical scorable | verdict agreement | kappa | optical not interpretable | PT ICC (trial) | PT ICC (leg) | PT optical median | PT phone median | A0 ICC | area ratio ICC |
|---|---|---|---|---|---|---|---|---|---|---|
| none | 130 of 130 | 96 of 125 | 0.61 | 0 | 0.78 | 0.77 | 0.218 | 0.119 | 0.57 | 0.48 |
| 0.05 s | 130 of 130 | 94 of 124 | 0.60 | 1 | 0.74 | 0.70 | 0.209 | 0.119 | 0.56 | 0.49 |
| 0.1 s | 130 of 130 | 98 of 124 | 0.64 | 1 | 0.75 | 0.71 | 0.199 | 0.119 | 0.56 | 0.51 |
| 0.25 s | 130 of 130 | 107 of 124 | 0.76 | 1 | 0.76 | 0.74 | 0.163 | 0.119 | 0.56 | 0.59 |
| 0.5 s | 130 of 130 | 118 of 124 | 0.91 | 1 | 0.83 | 0.89 | 0.125 | 0.119 | 0.56 | 0.72 |
| all | 129 of 130 | 118 of 123 | 0.92 | 1 | 0.86 | 0.82 | 0.126 | 0.120 | 0.76 | 0.81 |

### Phone curve: the app's angle

| optical fill limit | optical scorable | verdict agreement | kappa | optical not interpretable | PT ICC (trial) | PT ICC (leg) | PT optical median | PT phone median | A0 ICC | area ratio ICC |
|---|---|---|---|---|---|---|---|---|---|---|
| none | 130 of 130 | 92 of 122 | 0.58 | 0 | 0.73 | 0.66 | 0.208 | 0.135 | 0.58 | 0.43 |
| 0.05 s | 130 of 130 | 92 of 121 | 0.60 | 1 | 0.70 | 0.57 | 0.206 | 0.135 | 0.58 | 0.45 |
| 0.1 s | 130 of 130 | 96 of 121 | 0.65 | 1 | 0.70 | 0.58 | 0.196 | 0.135 | 0.58 | 0.47 |
| 0.25 s | 130 of 130 | 105 of 121 | 0.76 | 1 | 0.72 | 0.62 | 0.161 | 0.135 | 0.58 | 0.54 |
| 0.5 s | 130 of 130 | 115 of 121 | 0.91 | 1 | 0.78 | 0.85 | 0.125 | 0.135 | 0.57 | 0.65 |
| all | 129 of 130 | 115 of 120 | 0.92 | 1 | 0.81 | 0.95 | 0.126 | 0.135 | 0.69 | 0.74 |

### Earlier run, when the tracking grid used the PT fill limit too (132 trials at 0.25 s; not the final setup)

### Phone curve: sensor rotation about its fitted axis

| optical fill limit | optical scorable | verdict agreement | kappa | optical not interpretable | PT ICC (trial) | PT ICC (leg) | PT optical median | PT phone median | A0 ICC | area ratio ICC |
|---|---|---|---|---|---|---|---|---|---|---|
| none | 132 of 132 | 96 of 127 | 0.59 | 0 | 0.77 | 0.76 | 0.224 | 0.118 | 0.57 | 0.45 |
| 0.05 s | 132 of 132 | 93 of 126 | 0.57 | 1 | 0.74 | 0.69 | 0.211 | 0.118 | 0.56 | 0.47 |
| 0.1 s | 132 of 132 | 98 of 126 | 0.62 | 1 | 0.74 | 0.70 | 0.203 | 0.118 | 0.56 | 0.49 |
| 0.25 s | 132 of 132 | 107 of 126 | 0.73 | 1 | 0.76 | 0.73 | 0.172 | 0.118 | 0.56 | 0.56 |
| 0.5 s | 132 of 132 | 120 of 126 | 0.91 | 1 | 0.83 | 0.89 | 0.124 | 0.118 | 0.55 | 0.72 |
| all | 131 of 132 | 120 of 125 | 0.92 | 1 | 0.86 | 0.82 | 0.124 | 0.118 | 0.75 | 0.81 |

### Phone curve: the app's angle

| optical fill limit | optical scorable | verdict agreement | kappa | optical not interpretable | PT ICC (trial) | PT ICC (leg) | PT optical median | PT phone median | A0 ICC | area ratio ICC |
|---|---|---|---|---|---|---|---|---|---|---|
| none | 132 of 132 | 92 of 124 | 0.56 | 0 | 0.73 | 0.66 | 0.218 | 0.133 | 0.58 | 0.41 |
| 0.05 s | 132 of 132 | 91 of 123 | 0.56 | 1 | 0.69 | 0.57 | 0.209 | 0.133 | 0.58 | 0.43 |
| 0.1 s | 132 of 132 | 96 of 123 | 0.63 | 1 | 0.70 | 0.58 | 0.199 | 0.133 | 0.58 | 0.45 |
| 0.25 s | 132 of 132 | 105 of 123 | 0.74 | 1 | 0.71 | 0.62 | 0.165 | 0.133 | 0.58 | 0.51 |
| 0.5 s | 132 of 132 | 117 of 123 | 0.91 | 1 | 0.78 | 0.85 | 0.124 | 0.133 | 0.57 | 0.65 |
| all | 131 of 132 | 117 of 122 | 0.92 | 1 | 0.81 | 0.95 | 0.124 | 0.135 | 0.68 | 0.74 |

## Limits and what was not checked

- Selection: the well-tracked set is chosen with the tracking grid, which is unchanged from main, so it is
  the same 130 trials at every fill limit. In an earlier run of this PR the tracking grid used the PT fill
  limit too, and the set then depended on it (132 trials at 0.25 s, 113 at 0.5 s); that setup is not the
  final one, and its tables are kept above only as evidence of how sensitive the selection is to the grid.
- `smoothing_filter_cost_benefit.py` uses `_on_grid` only to set the optical curve's sense. With
  `_on_grid` back to main's code its numbers are those of the dated note
  `2026-11-25-smoothing-filter-cost-benefit.md`; it was not re-run for this final setup. (It was run on the
  earlier setup and its numbers moved: tracking median RMSE 4.8 to 5.1 deg; that run is not the PR.)
- The worst sensor-tracking trials are mostly a constant offset that appears within 0.6 s of release, and 6
  of the 12 worst have no missing optical frames in the drop (manager session note); a fill does not remove
  those and this run does not claim to.
- A real gap inside the swing that is longer than the limit is left in the curve the scorer is handed. That
  is the likely reason agreement is lower at 0.25 s than at 0.5 s (the optical PT median falls from 0.163 to
  0.125 as the limit grows), but this run does not isolate it.
- The PT comparison on the deck (137 trials, gaps not filled) and the sweep (130 trials, window and grid
  of the diagnosis) are different trial sets and conventions; their numbers are not interchangeable.
