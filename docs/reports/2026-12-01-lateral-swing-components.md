# What the out-of-plane tilt of the swing is made of (2026-12-01)

Dated note. Analysis only: the scorer, the loaders, the Rust core and the app are not
changed. Group-level numbers only; the per-trial table is local and not in the repository.
No statistic is shown for fewer than three participants. Nothing here is a clinical claim,
and nothing is compared with a MAS grade.

Follows `docs/reports/2026-11-30-lateral-motion-by-group.md`, which is not superseded: its
tilt number and its conclusion about recording date stand. This note takes that one
number apart.

Code: `lateral_swing_components.py` (tests in `tests/test_lateral_swing_components.py`,
which need no recordings). The tables between the two markers are written by the script;
the prose is not. Run on `main` at `532343e`.

## Question

The earlier "tilt" lumps together everything that is not rotation about the swing axis.
The owner asked for the real sideways motion to be separated from the rest.

## Answer

**Almost none of the out-of-plane rotation is sideways motion during the swing. About
nine tenths of it is an offset that comes on as the leg drops and then stays. Motion in
step with the swing is 1 to 2 degrees. The offset is larger than the earlier report
showed, and both instruments see it.**

- **Size.** With the swing axis taken from the swings after the drop, the out-of-plane
  rotation is 7.0 deg RMS in controls, 12.9 in stroke and 16.4 in MS on OptiTrack
  (participant medians; 9, 4 and 9 participants). The earlier report gave 2.6, 4.3 and
  5.1 deg. It fitted one axis to the whole rotation since release, and that fit tilts
  toward the offset and hides most of it.
- **Both instruments agree on it.** On the 158 trials both measured, the median is 15.3
  deg on OptiTrack and 15.8 deg on the phone, Spearman 0.67 over trials. The plate and
  the phone are mounted separately, so this is the leg, not one mount slipping.
- **What it is made of** (share of the mean square, median over participants, OptiTrack):
  slow part 84 % (tip 41, twist 43), motion in step with the swing 3 %, unexplained 6 %.
  The phone gives 91 %, 3 % and 4 %.
- **Real sideways motion during the swing is small.** Sideways tip in step with the
  swing: 0.9 deg RMS in controls, 1.5 in stroke, 1.2 in MS. Twist in step with the
  swing: 0.6, 2.5 and 1.4 deg.
- **The knee centre shifts sideways by 6 to 9 mm RMS** (controls 5.9 mm, stroke 5.8, MS
  8.6). This is the leg as a whole moving, which the thigh does; OptiTrack only.
- **Tip against twist is a soft split.** It needs the direction of the shank's long
  axis. Turning that axis by 20 deg moves the tip from 6.4 to 5.0 deg on OptiTrack and
  from 7.2 to 8.9 on the phone. The two instruments get their long axis differently and
  agree on the total better than on the split. Read "tip" and "twist" as approximate;
  read their sum as measured.

**By group, the picture from the earlier report holds for the offset, and one component
does not follow it.**

- **The offset follows the recording date, like the tilt did.** Every slow-part and
  rest-offset measure correlates with the recording date (Spearman 0.54 to 0.65), and
  adjusted for date the MS offset from control is not distinguishable from zero (total:
  +1.4 deg, 95 % interval -3.7 to +6.4).
- **Twist in step with the swing does not go away.** Adjusted for date, MS is +0.9 deg
  above control (0.1 to 1.6) and stroke +1.6 (0.6 to 2.6). As a share of the flexion
  swing: controls 3.3 %, MS 10.5 %, stroke 18.5 %; adjusted offsets +7.3 (0.8 to 13.7)
  and +17.8 (9.2 to 26.5) points. Within the one period that has both groups (7 controls,
  4 MS) it is 0.5 against 1.7 deg, Cliff's delta -0.93, p = 0.012.
- **Sideways travel of the knee centre** also separates controls from MS within that
  period (5.8 against 9.4 mm, delta -0.93, p = 0.012), but not after the date adjustment
  (+0.9 mm, -1.8 to +3.6).
- **These two are leads, not findings.** 86 tests are in the main table and none is
  corrected. The straight-line date adjustment rests on two controls recorded late. The
  split of the swing-locked part into tip and twist is as soft as the split above. Stroke
  is four participants who swing less far and for a shorter time, so a share of the
  flexion swing flatters nobody.

**The range seen in controls (added later on 2026-12-01, table C7; descriptive, no test;
read once by a second agent and by Codex, no human review).** The owner asked what a
healthy amount of lateral swing is.

- **As a share of the flexion swing, motion in step with the swing (tip and twist
  together) is 5 to 13 % in the nine controls** (median 8 %). All four stroke participants
  (20 to 40 %) and seven of the nine MS participants (8 to 27 %) are above the highest
  control.
- **In degrees the groups overlap more.** Controls are 0.8 to 2.5 deg RMS, and three of
  four stroke and four of nine MS participants are above the highest control. The swing
  the percentage is taken of is smaller in the patient groups (participant median 12.7
  deg in stroke and 15.2 in MS against 17.9 in controls), and that does part of the
  separating. This is the share that the leads above say "flatters nobody".
- **It is not adjusted for recording date, and it follows the date like the rest.** The
  tip and twist shares each correlate with the date (Spearman 0.62, table C2). All four
  stroke participants were recorded in the late period, where there are two controls, so
  stroke against control cannot be told apart from late against early. Within the early
  period (7 controls, 4 MS) three of the four MS participants are above every control.
- **The total out-of-plane rotation gives no usable range.** Controls span 4.4 to 14.1
  deg, and two of four stroke and six of nine MS participants are above that. Most of it
  is the offset.
- **It is a description, not a cut-off.** The upper end is one control; against the
  second highest, eight of nine MS participants are above. It is the row that separates
  best out of the six looked at, picked after looking. The phone has too few controls to
  give a range.

**For the PT score:** nothing here supports adding a lateral term now. If one is ever
added, the candidate is motion in step with the swing as a share of the flexion swing,
not the tilt RMS, which is mostly a static offset. It would need controls and patients
recorded in the same sessions first.

## What the offset could be

Not established by this analysis. Three things would each produce an offset that comes on
during the drop and stays:

- **The knee itself.** The tibia turns about its long axis as the knee leaves full
  extension. The test releases the leg near extension and the leg rests flexed.
- **The release.** The examiner holds the heel; the leg may be held turned and let go.
- **The axis.** An offset between release and rest and "the leg dropped about a slightly
  different axis than it then swung about" are the same observation. This note describes
  it as an offset; it cannot tell the two apart.

That the offset follows the recording date points at the release or the setup at least
as much as at the knee.

## Tables

<!-- BEGIN GENERATED TABLES -->

*Generated by `lateral_swing_components.py`. Aggregates only. No statistic is shown for fewer than 3 participants. Every number is a size: signs (left or right, inward or outward) are not resolved.*

### C1. What the out-of-plane rotation is made of

Share of the out-of-plane mean square (sideways tip and twist together), median over participants, set A. The slow and swing-locked parts and the remainder do not add to exactly 100 %: they are not fitted to be orthogonal.

| Instrument | Participants | Tip, slow | Tip, swing-locked | Tip, unexplained | Twist, slow | Twist, swing-locked | Twist, unexplained |
|---|---|---|---|---|---|---|---|
| OptiTrack shank plate | 22 | 41 % | 2 % | 2 % | 43 % | 1 % | 4 % |
| phone | 14 | 44 % | 2 % | 3 % | 47 % | 1 % | 1 % |

### C2. By group (participant values, set A)

Cells are median (participants). Shift is the Hodges-Lehmann shift of control against MS with an approximate 95 % interval; delta is Cliff's delta. The last two columns are each group's offset from control after a straight-line adjustment for the participant's median recording date (95 % interval).

**OptiTrack shank plate**

| Measure | control | stroke | MS | Kruskal-Wallis p | control vs MS: shift | Delta | p | Delta stroke vs MS | Spearman with date | MS offset, date-adjusted | stroke offset, date-adjusted |
|---|---|---|---|---|---|---|---|---|---|---|---|
| sideways tip, total RMS (deg) | 5.44 (9) | 5.74 (4) | 8.43 (9) | 0.093 | -3.40 (-8.12 to 0.14) | -0.56 | 0.052 | -0.56 | 0.54 (p 0.010) | -0.27 (-3.22 to 2.67) | -6.48 (-10.46 to -2.49) |
| twist, total RMS (deg) | 3.51 (9) | 11.47 (4) | 7.55 (9) | 0.041 | -3.81 (-9.03 to -0.80) | -0.63 | 0.027 | 0.17 | 0.65 (p 0.001) | 1.47 (-3.26 to 6.20) | 1.54 (-4.86 to 7.93) |
| sideways tip, rest offset (deg) | 5.23 (9) | 5.37 (4) | 7.88 (9) | 0.125 | -3.41 (-8.13 to 0.36) | -0.53 | 0.064 | -0.50 | 0.56 (p 0.006) | -0.60 (-3.67 to 2.46) | -6.88 (-11.02 to -2.73) |
| twist, rest offset (deg) | 3.29 (9) | 11.13 (4) | 6.90 (9) | 0.161 | -3.33 (-7.76 to 0.90) | -0.38 | 0.185 | 0.28 | 0.55 (p 0.007) | 1.12 (-4.05 to 6.29) | 2.06 (-4.93 to 9.06) |
| sideways tip, slow part RMS (deg) | 5.50 (9) | 5.29 (4) | 8.08 (9) | 0.109 | -3.24 (-7.99 to 0.22) | -0.56 | 0.052 | -0.50 | 0.56 (p 0.007) | -0.43 (-3.48 to 2.62) | -6.73 (-10.85 to -2.60) |
| twist, slow part RMS (deg) | 3.24 (9) | 11.09 (4) | 6.95 (9) | 0.087 | -3.61 (-9.00 to 0.65) | -0.48 | 0.093 | 0.28 | 0.58 (p 0.004) | 1.36 (-3.57 to 6.28) | 2.04 (-4.62 to 8.70) |
| sideways tip, swing-locked RMS (deg) | 0.87 (9) | 1.52 (4) | 1.22 (9) | 0.170 | -0.41 (-1.23 to 0.05) | -0.51 | 0.077 | -0.17 | 0.53 (p 0.011) | 0.11 (-0.59 to 0.81) | -0.33 (-1.28 to 0.62) |
| twist, swing-locked RMS (deg) | 0.60 (9) | 2.52 (4) | 1.43 (9) | 0.001 | -0.85 (-1.29 to -0.44) | -0.85 | 0.003 | 0.61 | 0.60 (p 0.003) | 0.88 (0.14 to 1.61) | 1.58 (0.59 to 2.58) |
| sideways tip, swing-locked, % of the flexion swing | 5.30 (9) | 11.90 (4) | 10.48 (9) | 0.051 | -4.61 (-8.56 to -0.62) | -0.65 | 0.022 | 0.11 | 0.62 (p 0.002) | 1.80 (-3.31 to 6.90) | 1.51 (-5.39 to 8.41) |
| twist, swing-locked, % of the flexion swing | 3.26 (9) | 18.54 (4) | 10.48 (9) | <0.001 | -6.76 (-9.41 to -2.88) | -0.90 | 0.001 | 0.83 | 0.62 (p 0.002) | 7.25 (0.84 to 13.66) | 17.83 (9.16 to 26.49) |
| sideways tip, unexplained RMS (deg) | 1.07 (9) | 1.63 (4) | 1.96 (9) | 0.067 | -0.74 (-1.47 to -0.09) | -0.63 | 0.027 | -0.39 | 0.67 (p <0.001) | 0.03 (-0.58 to 0.63) | -0.83 (-1.65 to -0.01) |
| twist, unexplained RMS (deg) | 1.39 (9) | 2.17 (4) | 2.71 (9) | 0.008 | -1.24 (-1.77 to -0.60) | -0.75 | 0.008 | -0.78 | 0.66 (p <0.001) | 0.22 (-0.54 to 0.99) | -0.81 (-1.85 to 0.22) |
| knee centre, sideways travel RMS (mm) | 5.9 (9) | 5.8 (4) | 8.6 (9) | 0.008 | -2.6 (-5.6 to -1.1) | -0.75 | 0.008 | -0.89 | 0.45 (p 0.035) | 0.9 (-1.8 to 3.6) | -4.1 (-7.8 to -0.4) |
| thigh bar, out-of-plane turn RMS (deg) | 2.70 (9) | 1.69 (4) | 2.61 (9) | 0.575 | -0.46 (-1.57 to 0.69) | -0.14 | 0.659 | -0.44 | -0.28 (p 0.208) | 1.28 (0.25 to 2.30) | 0.87 (-0.52 to 2.26) |
| all out-of-plane rotation, RMS (deg) [tip and twist together] | 6.99 (9) | 12.90 (4) | 16.39 (9) | 0.056 | -5.61 (-11.69 to -1.64) | -0.68 | 0.017 | -0.06 | 0.59 (p 0.004) | 1.36 (-3.66 to 6.39) | -3.56 (-10.36 to 3.24) |

**phone**

| Measure | control | stroke | MS | Kruskal-Wallis p | control vs MS: shift | Delta | p | Delta stroke vs MS | Spearman with date | MS offset, date-adjusted | stroke offset, date-adjusted |
|---|---|---|---|---|---|---|---|---|---|---|---|
| sideways tip, total RMS (deg) | n<3 | 4.60 (4) | 15.65 (8) | 0.017 | n/a | n/a | n/a | -0.88 | n/a | n/a | n/a |
| twist, total RMS (deg) | n<3 | 12.27 (4) | 12.23 (8) | 0.734 | n/a | n/a | n/a | 0.12 | n/a | n/a | n/a |
| sideways tip, rest offset (deg) | n<3 | 3.50 (4) | 15.57 (8) | 0.027 | n/a | n/a | n/a | -0.81 | n/a | n/a | n/a |
| twist, rest offset (deg) | n<3 | 12.15 (4) | 11.14 (8) | 0.734 | n/a | n/a | n/a | 0.12 | n/a | n/a | n/a |
| sideways tip, slow part RMS (deg) | n<3 | 3.92 (4) | 15.26 (8) | 0.017 | n/a | n/a | n/a | -0.88 | n/a | n/a | n/a |
| twist, slow part RMS (deg) | n<3 | 11.92 (4) | 11.60 (8) | 0.734 | n/a | n/a | n/a | 0.12 | n/a | n/a | n/a |
| sideways tip, swing-locked RMS (deg) | n<3 | 1.32 (4) | 2.25 (8) | 0.126 | n/a | n/a | n/a | -0.56 | n/a | n/a | n/a |
| twist, swing-locked RMS (deg) | n<3 | 1.46 (4) | 1.01 (8) | 0.126 | n/a | n/a | n/a | 0.56 | n/a | n/a | n/a |
| sideways tip, swing-locked, % of the flexion swing | n<3 | 12.59 (4) | 16.52 (8) | 0.396 | n/a | n/a | n/a | -0.31 | n/a | n/a | n/a |
| twist, swing-locked, % of the flexion swing | n<3 | 13.38 (4) | 6.98 (8) | 0.011 | n/a | n/a | n/a | 0.94 | n/a | n/a | n/a |
| sideways tip, unexplained RMS (deg) | n<3 | 1.75 (4) | 2.77 (8) | 0.089 | n/a | n/a | n/a | -0.62 | n/a | n/a | n/a |
| twist, unexplained RMS (deg) | n<3 | 1.78 (4) | 1.91 (8) | 0.396 | n/a | n/a | n/a | -0.31 | n/a | n/a | n/a |
| all out-of-plane rotation, RMS (deg) [tip and twist together] | n<3 | 13.47 (4) | 18.30 (8) | 0.174 | n/a | n/a | n/a | -0.50 | n/a | n/a | n/a |

### C3. The same, within the one period that has controls and MS (OptiTrack)

EXPLORATORY: trials recorded before 2026-08-01, a boundary chosen after looking at the data.

| Measure | control | MS | shift (95 % interval) | Delta | p |
|---|---|---|---|---|---|
| sideways tip, total RMS (deg) | 3.67 (7) | 6.78 (4) | -2.56 (-9.12 to 1.67) | -0.64 | 0.109 |
| twist, total RMS (deg) | 3.35 (7) | 7.75 (4) | -3.01 (-9.63 to -0.94) | -0.86 | 0.024 |
| sideways tip, rest offset (deg) | 3.71 (7) | 6.34 (4) | -2.63 (-7.96 to 1.92) | -0.57 | 0.164 |
| twist, rest offset (deg) | 2.97 (7) | 7.15 (4) | -2.30 (-8.78 to 0.43) | -0.57 | 0.164 |
| sideways tip, swing-locked RMS (deg) | 0.83 (7) | 1.60 (4) | -0.54 (-2.06 to 0.38) | -0.71 | 0.073 |
| twist, swing-locked RMS (deg) | 0.51 (7) | 1.70 (4) | -1.14 (-1.44 to -0.35) | -0.93 | 0.012 |
| sideways tip, swing-locked, % of the flexion swing | 4.85 (7) | 10.66 (4) | -4.61 (-11.62 to 2.36) | -0.57 | 0.164 |
| knee centre, sideways travel RMS (mm) | 5.8 (7) | 9.4 (4) | -3.7 (-8.0 to -0.7) | -0.93 | 0.012 |

### C4. How much the tip and twist split depends on the long axis

The long axis turned by 20 deg about the swing axis. Median over participants of the trial values, set A, all groups together.

| Instrument | Participants | Tip RMS | Tip RMS, axis turned | Twist RMS | Twist RMS, axis turned |
|---|---|---|---|---|---|
| OptiTrack shank plate | 22 | 6.38 | 5.04 | 7.40 | 6.51 |
| phone | 14 | 7.22 | 8.87 | 11.23 | 10.56 |

### C5. Phone against OptiTrack on the same trials

Set A trials that both instruments measured. Trials of one person are not independent, so the correlation is descriptive.

| Measure | Trials | Participants | OptiTrack median | Phone median | Spearman over trials |
|---|---|---|---|---|---|
| all out-of-plane rotation, RMS (deg) [tip and twist together] | 158 | 14 | 15.32 | 15.82 | 0.67 |
| sideways tip, total RMS (deg) | 158 | 14 | 8.06 | 9.48 | 0.61 |
| twist, total RMS (deg) | 158 | 14 | 9.41 | 9.14 | 0.64 |
| sideways tip, swing-locked RMS (deg) | 158 | 14 | 1.73 | 1.75 | 0.71 |
| twist, swing-locked RMS (deg) | 158 | 14 | 1.40 | 1.18 | 0.49 |

### C6. Trials

| Instrument | Outcome | Trials |
|---|---|---|
| OptiTrack shank plate | used | 268 |
| OptiTrack shank plate | dropped: could not be loaded (GeometryError) | 8 |
| OptiTrack shank plate | dropped: could not be loaded (ValueError) | 1 |
| OptiTrack shank plate | measured, kept out by the registry | 15 |
| phone | used | 191 |
| phone | dropped: phone never zeroed (no release found) | 12 |
| phone | dropped: unreadable phone file | 4 |
| phone | measured, kept out by the registry | 3 |

### C7. The range seen in controls, and where the patients fall

Participant values, set A. Descriptive: no test. The highest control is one person, so the count in brackets is what it would be against the second highest control. Patients swing less far, which raises every percentage of the flexion swing. The groups were recorded at different times (C2, Spearman with date), and nothing here is adjusted for that.

**OptiTrack shank plate**

| Measure | control: min to max, median (n) | stroke | MS | stroke above the highest control (second highest) | MS above the highest control (second highest) |
|---|---|---|---|---|---|
| motion in step with the swing, tip and twist together, % of the flexion swing | 5.1 to 13.2, 8.1 (9) | 20.4 to 39.8, 22.6 (4) | 7.8 to 26.6, 15.9 (9) | 4 of 4 (4) | 7 of 9 (8) |
| motion in step with the swing, tip and twist together, RMS (deg) | 0.80 to 2.47, 1.36 (9) | 1.84 to 3.48, 3.05 (4) | 1.37 to 3.83, 2.46 (9) | 3 of 4 (4) | 4 of 9 (8) |
| sideways tip, swing-locked RMS (deg) | 0.52 to 1.67, 0.87 (9) | 0.58 to 2.02, 1.52 (4) | 0.82 to 3.31, 1.22 (9) | 2 of 4 (2) | 4 of 9 (4) |
| twist, swing-locked RMS (deg) | 0.38 to 1.49, 0.60 (9) | 1.60 to 2.92, 2.52 (4) | 0.86 to 3.43, 1.43 (9) | 4 of 4 (4) | 4 of 9 (8) |
| all out-of-plane rotation, RMS (deg) | 4.4 to 14.1, 7.0 (9) | 4.8 to 18.4, 12.9 (4) | 6.4 to 25.7, 16.4 (9) | 2 of 4 (2) | 6 of 9 (6) |
| knee centre, sideways travel RMS (mm) | 3.8 to 14.4, 5.9 (9) | 4.1 to 6.9, 5.8 (4) | 6.5 to 13.7, 8.6 (9) | 0 of 4 (0) | 0 of 9 (8) |

**phone**

| Measure | control: min to max, median (n) | stroke | MS | stroke above the highest control (second highest) | MS above the highest control (second highest) |
|---|---|---|---|---|---|
| motion in step with the swing, tip and twist together, % of the flexion swing | n<3 | 11.3 to 35.8, 21.3 (4) | 7.5 to 41.0, 19.8 (8) | not shown | not shown |
| motion in step with the swing, tip and twist together, RMS (deg) | n<3 | 1.62 to 3.12, 2.25 (4) | 1.34 to 6.18, 2.85 (8) | not shown | not shown |
| sideways tip, swing-locked RMS (deg) | n<3 | 0.90 to 1.79, 1.32 (4) | 0.92 to 5.34, 2.25 (8) | not shown | not shown |
| twist, swing-locked RMS (deg) | n<3 | 1.00 to 2.83, 1.46 (4) | 0.64 to 1.50, 1.01 (8) | not shown | not shown |
| all out-of-plane rotation, RMS (deg) | n<3 | 9.2 to 17.8, 13.5 (4) | 13.8 to 33.5, 18.3 (8) | not shown | not shown |

**OptiTrack shank plate, recorded before the period boundary only**

A group's range is not shown where the recordings left out belong to fewer than 3 of its participants: set beside the table above it would give their values away. The counts are against the controls recorded in this period.

| Measure | control: min to max, median (n) | stroke | MS | stroke above the highest control (second highest) | MS above the highest control (second highest) |
|---|---|---|---|---|---|
| motion in step with the swing, tip and twist together, % of the flexion swing | not shown (7) | none | 7.8 to 22.9, 15.5 (4) | none | 3 of 4 (3) |
| motion in step with the swing, tip and twist together, RMS (deg) | not shown (7) | none | 1.37 to 3.48, 2.62 (4) | none | 3 of 4 (3) |
| sideways tip, swing-locked RMS (deg) | not shown (7) | none | 0.87 to 2.89, 1.60 (4) | none | 2 of 4 (2) |
| twist, swing-locked RMS (deg) | not shown (7) | none | 0.86 to 1.95, 1.70 (4) | none | 3 of 4 (4) |
| all out-of-plane rotation, RMS (deg) | not shown (7) | none | 6.4 to 16.0, 12.0 (4) | none | 2 of 4 (2) |
| knee centre, sideways travel RMS (mm) | not shown (7) | none | 6.5 to 13.7, 9.4 (4) | none | 3 of 4 (4) |

Tests in C2: 86, and more in C3. No correction for multiple comparisons is applied; read each p with that in mind.

<!-- END GENERATED TABLES -->

## Method

**Rotation.** The shank plate's (OptiTrack) or phone's rotation from its pose at release,
over the same swing window the earlier report used.

**Swing axis.** Fitted to the rotation from the rest pose (the mean pose over the last
fifth of the window), over the samples after the first swing period when at least 6 deg
of swing is left there, otherwise over the whole window. This differs from the earlier
report on purpose (see Size, above).

**Split.** Each rotation is split exactly into flexion about the swing axis followed by a
rotation about an axis perpendicular to it. That second rotation is resolved along the
shank's long axis carried with the flexion (twist) and along the third direction
(sideways tip, which moves the foot sideways).

**Long axis.** OptiTrack: the line from the fitted knee centre (the fixed point that best
explains the plate's positions given its rotations) to the plate. Phone: the shank is
taken to hang along gravity over the last fifth of the window.

**Parts in time.** Slow part: the running mean over one swing period. Rest offset: the
size of the series over the last fifth of the window. Swing-locked: what is left,
regressed on the oscillating flexion, its square and its rate. Unexplained: the
remainder. The parts are not fitted to be orthogonal and need not sum to the total.

**Knee centre travel.** The part of the plate's position that rotation about the fitted
knee centre does not explain, along the swing axis, RMS about its mean.

**Aggregation, exclusions, groups, dates and tests** are those of the earlier report,
imported from `lateral_motion_by_group.py`: trial, then leg-session median, then
participant median; every test on participant values; set A exclusions.

## Limits

- **In-phase motion cannot be seen.** A sideways tip exactly in step with flexion and
  proportional to it is a swing axis pointing somewhere else, and the fitted axis takes
  it up. The swing-locked part is therefore the shank tracing an ellipse or a curve, not
  all sideways motion.
- **Sizes only.** Left or right, inward or outward are not resolved: the metadata has no
  affected side and the axis sign is arbitrary.
- **The phone's slow part includes heading drift.** The phone has no magnetometer
  correction, so turning about the vertical is integrated from the gyro. The phone reads
  the tip much higher than OptiTrack in MS (15.7 against 8.4 deg), and this is one
  possible reason; the gravity assumption for its long axis is another.
- **The swing-locked share is biased low by about a tenth** on a synthetic swing, because
  the drop inflates the measured swing size.
- **Thigh rotation is not removed** from the tip and twist. The thigh bar's out-of-plane
  turn is 1.7 to 2.7 deg RMS and does not differ between groups; it is a line, so its
  twist is not seen.
- **Group and recording period cannot be separated**, as in the earlier report.
- **No correction for multiple comparisons.**
- **No independent review yet.** The earlier report changed its headline after one.

## Not done

- A figure.
- The same split by leg, condition or swing number.
- Any change to the app's `lateral_motion`, which still uses the axis rule from before
  #130.
