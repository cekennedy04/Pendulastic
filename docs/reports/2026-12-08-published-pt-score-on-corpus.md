# The published PT score on the corpus (2026-12-08)

Dated note. Analysis only: the app, the Rust core and the C# scorer are not changed. Group
aggregates only; per-trial and per-leg rows are in a local workbook, not in the repository.
No score here is compared with a MAS grade.

Code: `popovic_pt_score.py` (the score), `popovic_exact_collect.py` (per-trial parameters),
`popovic_exact_report.py` (tables). Tests: `tests/test_popovic_pt_score.py`,
`tests/test_popovic_exact_report.py`; neither reads recordings.

## What was asked

The owner asked (2026-12-08) for the app's score to be computed exactly as published, with
healthy values measured on our own controls, bands re-derived, and signal handling left alone.

## The published score

Equation (1) of Popović-Maneski et al., IEEE Trans Neural Syst Rehabil Eng 2018;26(1):181-187,
<https://doi.org/10.1109/TNSRE.2017.2771466> (source: PubMed):

- seven terms, all two-sided: R2n, N, φmax (rad), ωmax and ωmin (rad/s), f, area (%);
- six are `|subject − healthy| / (7 × healthy)`; the area term is `|area% − healthy area%| / 700`;
- the subject value is the mean of three trials, the healthy value the mean of the healthy group;
- N counts maxima of the knee angle above 1°; the area starts at the first minimum;
- no subject is refused.

Two things in the paper itself:

- Table I prints healthy scores of 0.38 to 0.93 and says healthy is "< 1". Equation (1) with
  Table II's spread gives about 0.08 for a subject one SD off on every term, so the printed
  scores are on another scale. The "< 1" line is not used here.
- The paper's healthy group measured peak velocities of 5.96 and −4.84 rad/s against the
  11-17 and −12 to −9 it quotes from Bajd & Vodovnik, i.e. its healthy values were its own.

## How it was run

- Signal handling is the scorer's own and unchanged: release detection, drift correction,
  neutral angle, smoothing, oscillation window, abs(). `compute_pt_params` only returns four
  extra read-only values.
- A subject is one leg in one session; its value is the mean of that leg's trials.
- Healthy values are the mean over control legs (baseline sessions). Each control is scored
  against healthy values derived without that person.
- The app's gate is kept (owner, 2026-12-08): excursion 30-120°, 2 s minimum, an oscillation found.
- Choices the paper leaves open are listed in the module docstring. The one that matters: the
  oscillation window closes under 5 % of A0, above the paper's 1°, so N is lower than a strict
  count (controls 4.9 against 6.3; they differ on 47 of 55 control trials).

## Results

Second run, after an independent review (same day). The review found that the first run scored
phone legs against healthy values from the one control person with phone data, and that the
scorer's own R2n cannot fall below 0.625; both are corrected here. Phone legs are always scored
against the OptiTrack shank healthy values, and R2n uses A1 = start angle minus the first
minimum, signed, as the paper words it.

321 trials found; 246 OptiTrack shank and 154 phone trials used after the gate and exclusions.

**Healthy values** (OptiTrack shank, gaps filled; 15 control legs, 8 people, 54 trials):

| | R2n | N | φmax rad | ωmax rad/s | ωmin rad/s | f Hz | area % |
|---|---|---|---|---|---|---|---|
| our controls | 0.928 | 5.03 | 0.649 | 5.25 | −4.10 | 0.907 | 22.8 |
| SD across legs | 0.154 | 1.21 | 0.123 | 0.86 | 0.70 | 0.053 | 18.0 |
| paper's healthy group | 1.05 | 7.28 | 0.70 | 5.96 | −4.84 | 0.96 | 6.94 |

The area is the unstable one: three times the paper's, with an SD nearly as large as its mean.
On the knee-angle curve the velocities are 6.10 and −4.97, so the healthy values depend on
which optical curve they are taken from.

**The gate** (published score, single trials; first run): OptiTrack shank ICC 0.05 with no gate,
0.49 with it; the largest single-trial score falls from 8.87 to 1.16. The gate is kept.

**Repeat trials on the same leg** (gated, ICC(1,1)):

| curve | published | current |
|---|---|---|
| phone, stored | 0.57 | 0.62 |
| phone, on-screen | 0.66 | 0.58 |
| OptiTrack knee angle | 0.64 | 0.49 |
| OptiTrack shank | 0.49 | 0.71 |

Mixed. Neither score is consistently the more repeatable one.

**Phone against OptiTrack, same trial** (134 pairs): published score mean difference −0.002,
mean absolute difference 0.073; current +0.003 and 0.030. The area differs most between
instruments (median 13 percentage points).

**Groups** (leg scores, gated):

| curve | group | legs | published median (IQR) | current median (IQR) |
|---|---|---|---|---|
| OptiTrack shank | control | 15 | 0.139 (0.109-0.191) | 0.069 (0.042-0.123) |
| OptiTrack shank | stroke | 7 | 0.306 (0.216-0.416) | 0.287 (0.189-0.396) |
| OptiTrack shank | MS | 41 | 0.160 (0.106-0.273) | 0.090 (0.048-0.236) |
| phone, stored | control | 2 (1 person) | 0.245 | 0.031 |
| phone, stored | stroke | 7 | 0.328 (0.227-0.409) | 0.293 (0.213-0.411) |
| phone, stored | MS | 31 | 0.166 (0.133-0.216) | 0.140 (0.052-0.204) |

Control against patient legs on OptiTrack: AUC 0.59 published, 0.62 current (shank); 0.58 and
0.54 (knee angle). Neither separates the groups well. Group is confounded with recording
period, so this is description, not a claim.

**The one control person with phone data scores 0.24-0.25 on the published score**, above
every OptiTrack control leg and above most patient phone legs, and 0.03 on the current score.
Nearly all of that is on the faster, larger-swing side of the control mean: the published terms
are two-sided, so a leg that swings more freely than the average control is scored the same as
one that swings less.

**Where a line could go** (control legs, leave-one-person-out, OptiTrack shank): 90th
percentile 0.209, largest 0.229, mean + 2 SD 0.252. Resampling the control people moves these
to 0.175-0.229, 0.192-0.229 and 0.204-0.281. A single trial differs from its leg's all-trial
score by 0.055 on average (90th percentile 0.10), so a 0.04-wide middle band is narrower than
the measurement.

**Release height.** φmax and both velocities are in absolute units. Control trials in the
lowest third of A0 (35-62°) score a median 0.172, the middle third (63-70°) 0.121, the highest
(70-86°) 0.178.

**Trials per score.** Averaging trial scores instead of averaging parameters and scoring once
reads 0.02-0.03 higher.

## Third run: the phone as the app that ships computes it

Run before the redeploy, on the web app's own built core (`webapp/scripts/replay-trial.mjs`,
which drives the same worker and wasm the phone runs). Two questions.

**Does the shipped core compute the same score as the Python?** Yes. For each of the 192 corpus
phone trials the app scores, the Python (`compute_pt_params` then `popovic_params`) was run on
the app's own angle curve, in both drift conventions. All seven published parameters agree on
every trial (384 of 384 comparisons; largest difference 1e-11).

**What does the app show for the corpus?** The phone rows above come from the Python replay,
which differs from the app in two ways that are not the score: it runs on the desktop's receive
clock (see `2026-11-25-corpus-replay-clock.md`) and to the end of the file, where the app uses
the phone's clock and ends the trial when the leg settles. Replayed the app's way (206 readable
trials, 192 scored, 14 with no swing found):

| Phone, as the app computes it | Python replay (run 2) | App core (run 3) |
|---|---|---|
| Control person, 2 legs: published score, on-screen | 0.26, 0.26 | 0.19, 0.19 |
| Control person, 2 legs: published score, stored | 0.24, 0.25 | 0.18, 0.18 |
| Stroke legs (7), median, stored / on-screen | 0.33 / 0.33 | 0.32 / 0.36 |
| MS legs (31), median, stored / on-screen | 0.17 / 0.16 | 0.16 / 0.15 |
| ICC, published score, stored / on-screen | 0.57 / 0.66 | 0.65 / 0.71 |
| ICC, five-term score, stored / on-screen | 0.62 / 0.58 | 0.76 / 0.79 |
| Phone minus shank, single-trial published score, mean abs. | 0.073 | 0.073 |
| Phone minus shank, area term input, mean abs. (points) | 20.2 | 18.8 |

Read with care:

- The control person with phone data now sits inside the 0.25 line rather than on it. It is
  still one person.
- On the app's own footing the five-term score is the more repeatable of the two on the phone
  (0.76-0.79 against 0.65-0.71). Run 2 had this mixed. The published score is shown because the
  owner asked for the published formula, not because it measures better.
- Between the two replays the same trial's parameters move: release height by a median of 0.9
  deg, peak velocity by a median of 0.6 rad/s (the receive clock's staircase), area by a median
  of 8 to 10 points. Area is the least stable input from the phone: it disagrees with the shank
  plate by 19 points on average, against a spread of 26 across all trials.
- The gate agrees between the two replays on 97-98 % of trials.

The OptiTrack rows, the healthy values and the 0.25 line are unchanged: they do not depend on
the phone.

## Decisions (owner delegated to the author and an independent reviewer, 2026-12-08)

1. One line, not three: "within / outside the control range" at 0.25, provisional, shown only
   on a three-trial score. The reviewer would rather show no band on the phone until control
   people are recorded with the phone.
2. N keeps the scorer's oscillation window.
3. The score is the equation applied to the mean of the parameters over the session's trials
   for that leg; fewer than three trials is provisional and carries no band.
4. Wording: "differs from the control average", never "worse"; no MAS language.

"As published" means equation (1) as typeset with the choices listed in the module docstring.

## Limits

- 15 control legs from 8 people, none examined by a clinician.
- Legs here have 1 to 6 trials, not always three.
- The exact formula's score scale is not the paper's printed scale (see above).
- The velocities are the derivative of the angle, not a gyroscope reading as in the paper, and
  the area changes by about 18 points between the drift-corrected and uncorrected phone curve.
  Both are signal handling and were left alone.
- The shipped scorer's own R2n still adds the trough's distance from neutral. Not changed here.
