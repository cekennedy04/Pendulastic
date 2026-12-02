# PT score with and without a lateral-motion term (2026-12-02)

Analysis only. The scorer, `HEALTHY_REF`, the Rust core and the app are unchanged; the
score with the extra term exists only inside `lateral_pt_score_term.py`. Read once by a second agent and by Codex; no human
review. Follows `2026-12-01-lateral-swing-components.md`, which supplies the lateral
measures.

## Question

The owner asked: score every trial with the PT score as it is and again with lateral
swing added as one more term, and see which tells controls from not-controls better.

## Answer

**On these 22 people the score with the lateral term ranks patients above controls more
often than the score without it. That is a result about this sample, not evidence that
the term should be added: the groups were recorded at different times, the lateral
measure was picked on the same people, and it cannot be tested on the phone. The lateral
measure alone does as well as the combined score.**

- **Shipped 5-term score, control against all patients** (9 controls, 13 patients). AUC
  without the lateral term is 0.74 to 0.76. With it, 0.87 to 0.92. The gain is 0.11 to
  0.19 across the two curves and the two forms of the measure. Its interval excludes zero
  on the curve as recorded (0.05 to 0.36 as a share of the swing, 0.02 to 0.32 in
  degrees) and includes zero once dropped frames are filled (-0.01 to 0.32, -0.03 to
  0.29).
- **All 7 Popovic terms.** Gain 0.12 to 0.32, largest on the curve as recorded, where the
  7-term score without the lateral term is close to a coin toss (0.61).
- **The existing terms add nothing to the lateral measure.** Alone it reaches 0.94 to
  0.95 as a share of the swing and 0.91 in degrees. The combined score minus the lateral
  measure alone is -0.03 (-0.13 to 0.07) on the 5 terms. So this does not show that the
  six-term sum is a good equation.
- **The lateral term is not an equal one.** It has no upper limit, and for the median
  patient it is as large as the five existing deviations together (stroke 1.75 against
  1.31, MS 0.94 against 0.65, as a share of the swing). Limited to 1, the gain on the 5
  terms is 0.10 to 0.14, and its interval excludes zero only for the share measure on the
  curve as recorded.
- **Where the gain is.** With dropped frames filled the existing score already separates
  stroke from control completely in this sample, and the gain is all in MS (0.65 to 0.85
  on the 5 terms). On the curve as recorded the gain is about the same for both.
- **Within the early recording period** (7 controls, 4 MS), the only comparison free of
  the date split, the gain on the 5 terms is 0.07 to 0.29 depending on curve and measure.
  Every interval reaches or crosses zero, and the lateral measure alone is 0.86 with an
  interval down to 0.50.

## Why this does not settle it

- **Recording date.** Every stroke participant and most MS participants were recorded
  late, most controls early, and the lateral measure rises with the recording date
  (components report). Control against patient is partly early against late. The early
  period boundary was itself chosen after looking at the data.
- **Everything was chosen on these people.** The measure was the row that separated best
  of six in the components report; the form of the term, the curves and the comparisons
  were all tried on the same 22 participants. Taking the reference without the
  participant being scored does not undo that.
- **Part of the share measure is swing size.** Patients swing less far, which raises a
  share of the swing with no extra lateral motion, and swing size is what the existing
  terms already measure. In degrees the gain is smaller.
- **Small numbers, and intervals that are too narrow.** Nine controls and thirteen
  patients. Several intervals include zero. They leave out the uncertainty in the lateral
  reference and in the choice of measure.
- **OptiTrack only.** The phone has fewer than three controls with usable lateral
  values, so nothing here says the app could measure this term.
- **The existing terms are flattered in both scores.** Some controls helped set the
  shipped `HEALTHY_REF`. Only the lateral term is scored against a reference the control
  did not help set.
- **No weights were fitted**, on purpose: with 22 people a fitted weight would only
  memorise them.

## What would settle it

Controls and patients recorded in the same sessions, the lateral measure and the form of
the term fixed in advance as written here, and enough phone recordings of controls to
test it on the instrument the app uses.

## Method

- **Curves.** The OptiTrack shank plate's rotation about its own swing axis, as recorded
  and with dropped frames interpolated, scored by `compute_pt_params` and
  `compute_pt_score` unchanged.
- **Trials.** Set A of the components report, where the scorer calls the curve
  interpretable and the trial has a lateral value: 258 of 268 as recorded, 259 with
  frames filled. The trials left out are mostly swings the scorer refuses, so the most
  impaired swings are missing from both scores. No participant is lost.
- **Lateral term.** `max(0, L - L_ref) / max(L_ref, 0.1)`, the form the scorer uses for
  `area_ratio`, divided like every term by the number of terms scored. `L` is motion in
  step with the swing (tip and twist together), as a share of the flexion swing or in
  degrees. `L_ref` is the median over control participants; for a control, over the
  other controls. In the early-period row it comes from the early controls only.
- **People.** One value per participant: the median over leg-sessions of the leg-session
  median.
- **Accuracy.** Area under the ROC curve, control against not-control. It uses ranks
  only. The interval for a difference resamples participants within each class, 4000
  times, both scores on the same resample, with the scores as already computed.

<!-- BEGIN GENERATED TABLES -->

*Generated by `lateral_pt_score_term.py`. Aggregates only. Nothing is shown for a class of fewer than 3 participants. AUC is the chance that a patient scores above a control: 0.5 is a coin toss, 1.0 is perfect. Intervals are 95 % from 4000 resamples of the participants. They are too narrow: the lateral reference is not estimated again in each resample, and choosing the measure is not in them. An interval cannot pass 1.00, so 1.00 (1.00 to 1.00) with 4 patients means no overlap in this sample and nothing more, and a difference whose upper score is 1.00 cannot go below zero.*

### OptiTrack shank curve, as recorded; lateral term: motion in step with the swing, % of the flexion swing

| Terms | Control against | Controls | Patients | AUC without | AUC with | With minus without | Lateral measure alone | With minus lateral alone |
|---|---|---|---|---|---|---|---|---|
| the 5 scored terms | all patients | 9 | 13 | 0.74 (0.50 to 0.93) | 0.92 (0.79 to 1.00) | +0.19 (0.05 to 0.36) | 0.95 (0.84 to 1.00) | -0.03 (-0.13 to 0.07) |
| the 5 scored terms | stroke | 9 | 4 | 0.83 (0.56 to 1.00) | 1.00 (1.00 to 1.00) | +0.17 (0.00 to 0.44) | 1.00 (1.00 to 1.00) | +0.00 (0.00 to 0.00) |
| the 5 scored terms | MS | 9 | 9 | 0.69 (0.43 to 0.91) | 0.89 (0.70 to 1.00) | +0.20 (0.05 to 0.40) | 0.93 (0.78 to 1.00) | -0.04 (-0.19 to 0.10) |
| the 5 scored terms | MS, early period only | 7 | 4 | 0.64 (0.21 to 1.00) | 0.82 (0.46 to 1.00) | +0.18 (0.00 to 0.46) | 0.86 (0.50 to 1.00) | -0.04 (-0.21 to 0.14) |
| all 7 Popovic terms | all patients | 9 | 13 | 0.61 (0.36 to 0.85) | 0.92 (0.79 to 1.00) | +0.32 (0.13 to 0.50) | 0.95 (0.84 to 1.00) | -0.03 (-0.10 to 0.03) |
| all 7 Popovic terms | stroke | 9 | 4 | 0.83 (0.56 to 1.00) | 1.00 (1.00 to 1.00) | +0.17 (0.00 to 0.44) | 1.00 (1.00 to 1.00) | +0.00 (0.00 to 0.00) |
| all 7 Popovic terms | MS | 9 | 9 | 0.51 (0.23 to 0.78) | 0.89 (0.70 to 1.00) | +0.38 (0.17 to 0.63) | 0.93 (0.78 to 1.00) | -0.04 (-0.15 to 0.05) |
| all 7 Popovic terms | MS, early period only | 7 | 4 | 0.46 (0.00 to 0.96) | 0.75 (0.36 to 1.00) | +0.29 (0.00 to 0.68) | 0.86 (0.50 to 1.00) | -0.11 (-0.39 to 0.04) |

### OptiTrack shank curve, as recorded; lateral term: motion in step with the swing, RMS (deg)

| Terms | Control against | Controls | Patients | AUC without | AUC with | With minus without | Lateral measure alone | With minus lateral alone |
|---|---|---|---|---|---|---|---|---|
| the 5 scored terms | all patients | 9 | 13 | 0.74 (0.50 to 0.93) | 0.88 (0.71 to 1.00) | +0.15 (0.02 to 0.32) | 0.91 (0.77 to 1.00) | -0.03 (-0.13 to 0.04) |
| the 5 scored terms | stroke | 9 | 4 | 0.83 (0.56 to 1.00) | 0.94 (0.78 to 1.00) | +0.11 (0.00 to 0.31) | 0.94 (0.78 to 1.00) | +0.00 (-0.22 to 0.19) |
| the 5 scored terms | MS | 9 | 9 | 0.69 (0.43 to 0.91) | 0.85 (0.65 to 1.00) | +0.16 (0.00 to 0.36) | 0.90 (0.74 to 1.00) | -0.05 (-0.15 to 0.02) |
| the 5 scored terms | MS, early period only | 7 | 4 | 0.64 (0.21 to 1.00) | 0.93 (0.71 to 1.00) | +0.29 (0.00 to 0.64) | 0.93 (0.71 to 1.00) | +0.00 (-0.14 to 0.14) |
| all 7 Popovic terms | all patients | 9 | 13 | 0.61 (0.36 to 0.85) | 0.89 (0.72 to 1.00) | +0.28 (0.10 to 0.49) | 0.91 (0.77 to 1.00) | -0.03 (-0.12 to 0.06) |
| all 7 Popovic terms | stroke | 9 | 4 | 0.83 (0.56 to 1.00) | 0.94 (0.78 to 1.00) | +0.11 (0.00 to 0.33) | 0.94 (0.78 to 1.00) | +0.00 (-0.22 to 0.19) |
| all 7 Popovic terms | MS | 9 | 9 | 0.51 (0.23 to 0.78) | 0.86 (0.67 to 1.00) | +0.36 (0.12 to 0.62) | 0.90 (0.74 to 1.00) | -0.04 (-0.15 to 0.05) |
| all 7 Popovic terms | MS, early period only | 7 | 4 | 0.46 (0.00 to 0.96) | 0.89 (0.64 to 1.00) | +0.43 (0.04 to 0.82) | 0.93 (0.71 to 1.00) | -0.04 (-0.21 to 0.14) |

### OptiTrack shank curve, dropped frames filled; lateral term: motion in step with the swing, % of the flexion swing

| Terms | Control against | Controls | Patients | AUC without | AUC with | With minus without | Lateral measure alone | With minus lateral alone |
|---|---|---|---|---|---|---|---|---|
| the 5 scored terms | all patients | 9 | 13 | 0.76 (0.54 to 0.94) | 0.90 (0.74 to 1.00) | +0.14 (-0.01 to 0.32) | 0.94 (0.82 to 1.00) | -0.04 (-0.13 to 0.02) |
| the 5 scored terms | stroke | 9 | 4 | 1.00 (1.00 to 1.00) | 1.00 (1.00 to 1.00) | +0.00 (0.00 to 0.00) | 1.00 (1.00 to 1.00) | +0.00 (0.00 to 0.00) |
| the 5 scored terms | MS | 9 | 9 | 0.65 (0.38 to 0.89) | 0.85 (0.64 to 1.00) | +0.20 (0.00 to 0.46) | 0.91 (0.75 to 1.00) | -0.06 (-0.19 to 0.02) |
| the 5 scored terms | MS, early period only | 7 | 4 | 0.71 (0.36 to 1.00) | 0.79 (0.36 to 1.00) | +0.07 (-0.14 to 0.36) | 0.86 (0.50 to 1.00) | -0.07 (-0.29 to 0.00) |
| all 7 Popovic terms | all patients | 9 | 13 | 0.77 (0.55 to 0.95) | 0.92 (0.78 to 1.00) | +0.15 (0.00 to 0.35) | 0.94 (0.82 to 1.00) | -0.02 (-0.10 to 0.05) |
| all 7 Popovic terms | stroke | 9 | 4 | 1.00 (1.00 to 1.00) | 1.00 (1.00 to 1.00) | +0.00 (0.00 to 0.00) | 1.00 (1.00 to 1.00) | +0.00 (0.00 to 0.00) |
| all 7 Popovic terms | MS | 9 | 9 | 0.67 (0.38 to 0.90) | 0.89 (0.68 to 1.00) | +0.22 (0.00 to 0.48) | 0.91 (0.75 to 1.00) | -0.02 (-0.14 to 0.07) |
| all 7 Popovic terms | MS, early period only | 7 | 4 | 0.54 (0.04 to 1.00) | 0.79 (0.36 to 1.00) | +0.25 (0.00 to 0.75) | 0.86 (0.50 to 1.00) | -0.07 (-0.29 to 0.00) |

### OptiTrack shank curve, dropped frames filled; lateral term: motion in step with the swing, RMS (deg)

| Terms | Control against | Controls | Patients | AUC without | AUC with | With minus without | Lateral measure alone | With minus lateral alone |
|---|---|---|---|---|---|---|---|---|
| the 5 scored terms | all patients | 9 | 13 | 0.76 (0.54 to 0.94) | 0.87 (0.70 to 1.00) | +0.11 (-0.03 to 0.29) | 0.91 (0.77 to 1.00) | -0.04 (-0.17 to 0.06) |
| the 5 scored terms | stroke | 9 | 4 | 1.00 (1.00 to 1.00) | 1.00 (1.00 to 1.00) | +0.00 (0.00 to 0.00) | 0.94 (0.78 to 1.00) | +0.06 (0.00 to 0.22) |
| the 5 scored terms | MS | 9 | 9 | 0.65 (0.38 to 0.89) | 0.81 (0.59 to 0.98) | +0.16 (-0.02 to 0.40) | 0.90 (0.74 to 1.00) | -0.09 (-0.25 to 0.04) |
| the 5 scored terms | MS, early period only | 7 | 4 | 0.71 (0.36 to 1.00) | 0.89 (0.64 to 1.00) | +0.18 (-0.04 to 0.50) | 0.93 (0.71 to 1.00) | -0.04 (-0.21 to 0.00) |
| all 7 Popovic terms | all patients | 9 | 13 | 0.77 (0.55 to 0.95) | 0.89 (0.72 to 1.00) | +0.12 (-0.05 to 0.33) | 0.91 (0.77 to 1.00) | -0.03 (-0.14 to 0.07) |
| all 7 Popovic terms | stroke | 9 | 4 | 1.00 (1.00 to 1.00) | 1.00 (1.00 to 1.00) | +0.00 (0.00 to 0.00) | 0.94 (0.78 to 1.00) | +0.06 (0.00 to 0.22) |
| all 7 Popovic terms | MS | 9 | 9 | 0.67 (0.38 to 0.90) | 0.84 (0.63 to 1.00) | +0.17 (-0.06 to 0.46) | 0.90 (0.74 to 1.00) | -0.06 (-0.21 to 0.05) |
| all 7 Popovic terms | MS, early period only | 7 | 4 | 0.54 (0.04 to 1.00) | 0.79 (0.39 to 1.00) | +0.25 (0.00 to 0.64) | 0.93 (0.71 to 1.00) | -0.14 (-0.43 to 0.00) |

### Sensitivity: the lateral deviation limited to 1

Without a limit the lateral term can outweigh the other terms together. Control against all patients.

| Curve | Lateral term | Terms | AUC without | AUC with, limited | With minus without |
|---|---|---|---|---|---|
| OptiTrack shank curve, as recorded | motion in step with the swing, % of the flexion swing | the 5 scored terms | 0.74 | 0.87 (0.68 to 1.00) | +0.14 (0.03 to 0.28) |
| OptiTrack shank curve, as recorded | motion in step with the swing, % of the flexion swing | all 7 Popovic terms | 0.61 | 0.84 (0.63 to 0.98) | +0.23 (0.08 to 0.40) |
| OptiTrack shank curve, as recorded | motion in step with the swing, RMS (deg) | the 5 scored terms | 0.74 | 0.86 (0.67 to 1.00) | +0.13 (0.00 to 0.31) |
| OptiTrack shank curve, as recorded | motion in step with the swing, RMS (deg) | all 7 Popovic terms | 0.61 | 0.82 (0.61 to 0.98) | +0.21 (0.05 to 0.39) |
| OptiTrack shank curve, dropped frames filled | motion in step with the swing, % of the flexion swing | the 5 scored terms | 0.76 | 0.90 (0.74 to 1.00) | +0.14 (-0.01 to 0.32) |
| OptiTrack shank curve, dropped frames filled | motion in step with the swing, % of the flexion swing | all 7 Popovic terms | 0.77 | 0.91 (0.75 to 1.00) | +0.14 (-0.00 to 0.32) |
| OptiTrack shank curve, dropped frames filled | motion in step with the swing, RMS (deg) | the 5 scored terms | 0.76 | 0.86 (0.69 to 0.99) | +0.10 (-0.03 to 0.27) |
| OptiTrack shank curve, dropped frames filled | motion in step with the swing, RMS (deg) | all 7 Popovic terms | 0.77 | 0.87 (0.70 to 1.00) | +0.10 (-0.03 to 0.28) |

### How large the lateral term is beside the others

Median over participants of the deviations before they are divided by the number of terms; 5 scored terms, curve as recorded.

| Lateral term | Group | Participants | Lateral deviation | Sum of the 5 existing deviations |
|---|---|---|---|---|
| motion in step with the swing, % of the flexion swing | control | 9 | 0.05 | 0.58 |
| motion in step with the swing, % of the flexion swing | stroke | 4 | 1.75 | 1.31 |
| motion in step with the swing, % of the flexion swing | MS | 9 | 0.94 | 0.65 |
| motion in step with the swing, RMS (deg) | control | 9 | 0.15 | 0.58 |
| motion in step with the swing, RMS (deg) | stroke | 4 | 1.24 | 1.31 |
| motion in step with the swing, RMS (deg) | MS | 9 | 0.81 | 0.65 |

### Trials behind the tables

| Curve | Trials in set A with a lateral value | of them scored and used |
|---|---|---|
| OptiTrack shank curve, as recorded | 268 | 258 |
| OptiTrack shank curve, dropped frames filled | 268 | 259 |

<!-- END GENERATED TABLES -->

## Reproduce

```
.venv/Scripts/python.exe lateral_pt_score_term.py --report docs/reports/2026-12-02-lateral-pt-score-term.md
.venv/Scripts/python.exe lateral_pt_score_term.py --from-csv --report docs/reports/2026-12-02-lateral-pt-score-term.md
```

The per-trial tables stay local (`Model_Analysis_Outputs/lateral_by_group/`).
