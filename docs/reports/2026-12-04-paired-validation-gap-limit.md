# Paired phone-against-OptiTrack validation with the optical gap fill bounded at 0.5 s (2026-12-04)

Dated note. Analysis only: the scorer, the loader on main, `HEALTHY_REF`, the Rust core and the app are
not changed. Aggregates only; per-trial tables are local. The deck is not edited.

Owner request (2026-12-02): cap gap filling in the phone-versus-OptiTrack comparison and re-run it. The
limit was first written as 0.25 s. The owner then asked for a recommendation and said to proceed with
it; the recommendation was **0.5 s**, so the limit is 0.5 s. It is one constant,
`optitrack_gap_fill.MAX_FILL_GAP_S`, used by `imu_optitrack_validation.py` (its `_on_grid`, which
bridged 0.05 s from the nearest frame, about a 0.1 s gap) and `pt_disagreement_diag.py` (which filled
every gap). Gaps longer than 0.5 s stay unfilled and are left out. Code: `optitrack_gap_fill.py`,
`paired_validation_fill_limit.py` (the limit sweep), `compare_validation_runs.py` (the before/after
tables); tests in `tests/test_optitrack_gap_fill.py`, `tests/test_paired_validation_fill_limit.py`,
`tests/test_compare_validation_runs.py`, none of which need recordings.

## Answer

**1. At 0.5 s the PT and parameter numbers in `imu_optitrack_validation.py` still do not move, but the
tracking numbers on the deck get worse, more than at 0.25 s.** That module never filled gaps when scoring
PT, so only tracking is affected. At 0.5 s the aligned optical curve is bridged by a straight line
across gaps up to 0.5 s, and tracking is scored against that line.

| Deck number (sensor, fitted axis) | before | after (0.5 s) | (0.25 s, earlier run) |
|---|---|---|---|
| median RMSE | 3.86 deg | 4.05 deg | 3.86 deg |
| bias | -0.42 deg | -0.21 deg | -0.29 deg |
| limits of agreement | -9.95 to +9.10 | -10.56 to +10.15 | -10.31 to +9.73 |
| trials with a shared hold | 132 of 145 | 124 of 145 (one gains, nine lose) | 132 of 145 |
| PT verdict kappa (module scoring, gaps not filled) | 0.60 | 0.60 | 0.60 |

App angle: median RMSE 4.79 to 5.11 deg, bias -3.44 to -3.42, shared hold 132 to 124.

**2. Where gaps ARE filled for PT, 0.5 s is where phone and optics agree.** Sensor rotation against shank
rotation, selection made at the 0.5 s limit (113 well-tracked trials; the 132-trial table at the 0.25 s
selection is kept below):

| optical fill limit | verdict agreement (n compared) | kappa | PT ICC trial / leg | optical PT median (phone 0.140) |
|---|---|---|---|---|
| none (as recorded) | 90 of 108 | 0.72 | 0.79 / 0.81 | 0.232 |
| 0.05 s | 89 of 107 | 0.72 | 0.75 / 0.73 | 0.212 |
| 0.1 s | 92 of 107 | 0.76 | 0.76 / 0.73 | 0.205 |
| 0.25 s | 96 of 107 | 0.82 | 0.76 / 0.74 | 0.197 |
| **0.5 s** | 100 of 107 | **0.89** | 0.82 / 0.88 | 0.160 |
| every gap | 101 of 106 | 0.92 | 0.86 / 0.81 | 0.157 |

**The cost of 0.5 s, stated plainly.**

- The punch-out test (#154), a hole cut into a take that was whole, gave at 0.5 s a 90th percentile
  |dPT| of 0.029, 2 of 324 positions crossing the 0.2 line, and a maximum |dPT| of 0.64. At 0.25 s the
  same test gave 0.006 or less at 90% of positions and no crossing. So a 0.5 s fill is not harmless: it
  occasionally changes a verdict, and by a lot when it does.
- 7 of 281 takes still keep a gap above 0.5 s inside the swing (77 of 281 above 0.25 s). Those takes are
  scored with the gap left in the curve the scorer is handed.
- Tracking is scored against the filled curve too, so the deck's tracking figures worsen slightly (median
  RMSE 3.86 to 4.05 deg, nine trials lose a shared hold). The filled stretch is a straight line where
  the leg was swinging, not a fault in the phone.
- The punch-out test cannot say whether a longer fill is right for the long real gaps, because a take
  with such gaps has no truth behind them.

Why 0.5 s: the verdict kappa between phone and optics is 0.89 at 0.5 s against 0.82 at 0.25 s, and the
optical PT median (0.160) moves to within 0.02 of the phone's (0.140).

## What changed, run on the same trials

159 optical takes; the before and after runs of `imu_optitrack_validation.py` cover the same 159 trials
(no trial gains or loses an alignment). The limit sweep and `pt_disagreement_diag.py` select
well-tracked trials with the same grid function, so their set depends on the limit: 130 trials before
(unlimited fill in the diagnosis), 132 at 0.25 s, 113 at 0.5 s. Each set is stated with its table.

### Tracking: sensor (rotation about its fitted axis)

| | before | after (0.5 s) |
|---|---|---|
| trials aligned | 145 | 145 |
| trials with a shared hold | 132 | 124 |
| median RMSE (deg) | 3.86 | 4.05 |
| 90th percentile RMSE (deg) | 6.77 | 6.91 |
| bias (deg) | -0.42 | -0.21 |
| limits of agreement, low (deg) | -9.95 | -10.56 |
| limits of agreement, high (deg) | +9.10 | +10.15 |
| median offset-removed RMSE (deg) | 2.58 | 2.83 |
| median gain | 1.00 | 1.01 |
| median r | 0.988 | 0.987 |
| trials with r under 0.9 | 2 | 2 |

Same trials in both runs: 159 (only before 0, only after 0). Gain an alignment: 0; lose one: 0. Gain a shared hold: 1; lose one: 9.

### Tracking: app angle

| | before | after (0.5 s) |
|---|---|---|
| trials aligned | 145 | 145 |
| trials with a shared hold | 132 | 124 |
| median RMSE (deg) | 4.79 | 5.11 |
| 90th percentile RMSE (deg) | 9.90 | 9.85 |
| bias (deg) | -3.44 | -3.42 |
| limits of agreement, low (deg) | -15.72 | -15.60 |
| limits of agreement, high (deg) | +8.85 | +8.76 |
| median offset-removed RMSE (deg) | 2.09 | 2.37 |
| median gain | 0.93 | 0.93 |
| median r | 0.994 | 0.993 |
| trials with r under 0.9 | 6 | 6 |

Same trials in both runs: 159 (only before 0, only after 0). Gain an alignment: 0; lose one: 0. Gain a shared hold: 1; lose one: 9.

### PT agreement: sensor rotation against shank rotation, as scored in this module (optical gaps not filled)

| | before | after (0.5 s) |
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

| | before | after (0.5 s) |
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
rate; sensor rotation against shank rotation). Before: every gap filled. After: gaps up to 0.5 s. The two
columns are not on the same trials (129 against 113).

| | before (every gap) | after (0.5 s) |
|---|---|---|
| trials in the step | 129 | 113 |
| PT ICC | 0.86 | 0.82 |
| A0 ICC | 0.76 | 0.55 |
| area ratio ICC | 0.81 | 0.70 |
| optical PT median | 0.126 | 0.160 |
| optical area ratio median | 0.055 | 0.059 |

The earlier report's reading (`2026-11-18-pt-score-disagreement-diagnosis.md`: the disagreement is mostly
dropped frames; kappa 0.63 to 0.92 once gaps are filled) holds for a fill that reaches the long gaps:
kappa is 0.89 at 0.5 s, 0.82 at 0.25 s, 0.92 with every gap filled.

## Limit sweep (both phone curves)

Every row within a table is the same trials; only the optical fill limit changes. The selection (lag found,
tracking agreement ok, SD under 4 deg) is made at the 0.5 s limit, so these are the 113 trials.

### Trials

159 trials with an OptiTrack take; 113 are paired and well tracked (lag found, tracking agreement ok, SD under 4 deg; the diagnosis' own selection); 13 could not be read. Median share of optical frames missing on them: 0.28.

### Phone curve: sensor rotation about its fitted axis

| optical fill limit | optical scorable | verdict agreement | kappa | optical not interpretable | PT ICC (trial) | PT ICC (leg) | PT optical median | PT phone median | A0 ICC | area ratio ICC |
|---|---|---|---|---|---|---|---|---|---|---|
| none | 113 of 113 | 90 of 108 | 0.72 | 0 | 0.79 | 0.81 | 0.232 | 0.140 | 0.56 | 0.55 |
| 0.05 s | 113 of 113 | 89 of 107 | 0.72 | 1 | 0.75 | 0.73 | 0.212 | 0.140 | 0.55 | 0.58 |
| 0.1 s | 113 of 113 | 92 of 107 | 0.76 | 1 | 0.76 | 0.73 | 0.205 | 0.140 | 0.55 | 0.59 |
| 0.25 s | 113 of 113 | 96 of 107 | 0.82 | 1 | 0.76 | 0.74 | 0.197 | 0.140 | 0.55 | 0.64 |
| 0.5 s | 113 of 113 | 100 of 107 | 0.89 | 1 | 0.82 | 0.88 | 0.160 | 0.140 | 0.55 | 0.70 |
| all | 112 of 113 | 101 of 106 | 0.92 | 1 | 0.86 | 0.81 | 0.157 | 0.140 | 0.77 | 0.81 |

### Phone curve: the app's angle

| optical fill limit | optical scorable | verdict agreement | kappa | optical not interpretable | PT ICC (trial) | PT ICC (leg) | PT optical median | PT phone median | A0 ICC | area ratio ICC |
|---|---|---|---|---|---|---|---|---|---|---|
| none | 113 of 113 | 86 of 106 | 0.68 | 0 | 0.74 | 0.73 | 0.229 | 0.153 | 0.59 | 0.50 |
| 0.05 s | 113 of 113 | 87 of 105 | 0.71 | 1 | 0.71 | 0.63 | 0.210 | 0.153 | 0.59 | 0.52 |
| 0.1 s | 113 of 113 | 90 of 105 | 0.76 | 1 | 0.71 | 0.63 | 0.203 | 0.153 | 0.59 | 0.54 |
| 0.25 s | 113 of 113 | 94 of 105 | 0.82 | 1 | 0.71 | 0.64 | 0.189 | 0.153 | 0.59 | 0.58 |
| 0.5 s | 113 of 113 | 98 of 105 | 0.88 | 1 | 0.77 | 0.82 | 0.153 | 0.153 | 0.59 | 0.64 |
| all | 112 of 113 | 99 of 104 | 0.91 | 1 | 0.80 | 0.94 | 0.156 | 0.156 | 0.70 | 0.73 |

### The same sweep on the 132 trials selected at the 0.25 s limit (earlier run, kept as evidence)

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

- Selection: the well-tracked set depends on the limit used for the tracking check (132 trials at 0.25 s,
  113 at 0.5 s), so the agreement at a given fill limit is not on the same trials in the two sweeps. The
  order of kappa is the same in both (none lowest, 0.5 s close to every gap).
- `smoothing_filter_cost_benefit.py` also calls `_on_grid`. It was re-run at 0.5 s (corpus part). Its numbers move with the limit and the note `2026-11-25-smoothing-filter-cost-benefit.md` (dated, not edited) predates the change: for the shipped smoothing, tracking median RMSE 4.8 to 5.1 deg (p90 9.9 to 9.8); on its phone-clock sensitivity 5.4 to 5.6 deg, trials with a shared hold 131 to 124 of 145, and the well-tracked set in its gap-filled comparison goes from 120 to 104 trials (verdict agreement 115 of 120 to 99 of 104). Its synthetic and sinusoid parts do not use the optical grid and were not re-run. The ranking of the smoothings was not re-examined.
- The worst sensor-tracking trials are mostly a constant offset that appears within 0.6 s of release, and 6
  of the 12 worst have no missing optical frames in the drop (manager session note); a fill does not remove
  those and this run does not claim to.
- A real gap inside the swing that is longer than the limit is left in the curve the scorer is handed. That
  is the likely reason agreement is lower at 0.25 s than at 0.5 s (the optical PT median falls from 0.197 to
  0.160 as the limit grows), but this run does not isolate it.
