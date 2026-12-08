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

321 trials found; 246 OptiTrack shank and 154 phone trials used after the gate and exclusions.

**Healthy values** (OptiTrack shank, gaps filled; 15 control legs, 8 people, 54 trials):

| | R2n | N | φmax rad | ωmax rad/s | ωmin rad/s | f Hz | area % |
|---|---|---|---|---|---|---|---|
| our controls | 0.935 | 5.03 | 0.649 | 5.25 | −4.10 | 0.907 | 22.8 |
| leave-one-person-out | 0.913-0.963 | 4.87-5.20 | 0.626-0.677 | 5.00-5.51 | −4.28 to −3.91 | 0.894-0.915 | 19.7-26.3 |
| SD across legs | 0.149 | 1.21 | 0.123 | 0.86 | 0.70 | 0.053 | 18.0 |
| paper's healthy group | 1.05 | 7.28 | 0.70 | 5.96 | −4.84 | 0.96 | 6.94 |

The area is the unstable one: three times the paper's, with an SD nearly as large as its mean.

**The gate** (published score, single trials):

| curve | gate | ICC(1,1) | within-leg SD | largest score |
|---|---|---|---|---|
| OptiTrack shank | none | 0.05 | 0.560 | 8.87 |
| OptiTrack shank | kept | 0.50 | 0.123 | 1.16 |
| phone, stored | none | 0.68 | 0.115 | 0.92 |
| phone, stored | kept | 0.73 | 0.085 | 0.84 |

**Repeat trials on the same leg** (gated):

| curve | published ICC | current ICC | published SD / median | current SD / median |
|---|---|---|---|---|
| phone, stored | 0.73 | 0.61 | 0.33 | 0.86 |
| phone, on-screen | 0.76 | 0.57 | 0.35 | 1.03 |
| OptiTrack knee angle | 0.64 | 0.49 | 0.38 | 0.91 |
| OptiTrack shank | 0.50 | 0.71 | 0.79 | 1.17 |

**Phone against OptiTrack, same leg and session** (37 legs, phone scored against the OptiTrack
healthy values): published mean difference +0.001, mean absolute difference 0.047; current
+0.013 and 0.034. The area differs most between instruments (median 13 percentage points).

**Groups** (OptiTrack shank, gated; leg scores):

| group | legs | published median (IQR) | current median (IQR) |
|---|---|---|---|
| control | 15 | 0.138 (0.109-0.184) | 0.069 (0.042-0.123) |
| stroke | 7 | 0.303 (0.216-0.402) | 0.287 (0.189-0.396) |
| MS | 41 | 0.159 (0.106-0.273) | 0.090 (0.048-0.236) |

Control against patient legs: AUC 0.59 published, 0.62 current on the shank curve; 0.57 and
0.54 on the knee-angle curve. Neither separates the groups well and neither is clearly better.
17 of 48 patient legs score above every control on the published score, 5 of 48 on the current.
Group is confounded with recording period, so this is description, not a claim.

**Band candidates** (control legs only, leave-one-person-out, OptiTrack shank, gated):
median 0.138, 75th percentile 0.184, 90th 0.208, largest 0.227, mean + 2 SD 0.249.

## Limits

- 15 control legs from 8 people, none examined by a clinician.
- One control person has phone data. Their two legs score 0.24 and 0.25 on the phone, above
  every OptiTrack control leg, because they swing faster than the control mean and both
  velocity terms are two-sided.
- Legs here have 1 to 6 trials, not always three.
- The exact formula's score scale is not the paper's printed scale (see above).
