# Does filling an OptiTrack gap reflect the true motion? Punch-out test (2026-12-02)

Dated note. Analysis only: the scorer, the loader, `HEALTHY_REF`, the Rust core and the app are
not changed. Aggregates and participant counts only; the per-trial table is local and not in
the repository. Nothing here is a clinical claim.

Code: `optitrack_gap_fill_validation.py` (tests in `tests/test_optitrack_gap_fill_validation.py`,
which need no recordings). The tables between the two markers are written by the script; the
prose around them is not.

## The question

`STATUS.md` listed it as open: the control result under the 0.2 line (#135) holds on OptiTrack
only when gaps of up to 0.5 s are filled, and nobody had checked that such a fill recovers the
motion. A real take has no truth behind its dropped frames, so the test makes one: take a
nearly whole take, cut a hole of known length into it, fill it, and ask whether the score moves.

## Answer

**Within the limits below, yes up to 0.25 s, and mostly yes at 0.5 s.** On 27 nearly whole takes from
5 participants, with 324 hole positions per length and fill, the PT score of the filled curve
matches the original almost always:

- **0.1 s:** largest change in PT score 0.023; no trial crosses the 0.2 line; none lost.
- **0.25 s:** 90% of positions move the score by 0.006 or less (0.015 when the hole contains a
  turning point); largest change 0.12 (linear fill), 0.085 (smooth cubic); no 0.2-line crossings.
- **0.5 s:** 90% of positions move it by 0.029 or less (0.041 with a turning point), 6% by more
  than 0.05, and the largest change is 0.64. Two of 324 positions cross the 0.2 line. A0 moves
  by 0.8 degrees or less at the 90th percentile.
- A straight line across a turning point cuts the peak: by a median 1.4 degrees at 0.25 s and
  2.9 degrees at 0.5 s. A smooth cubic cuts it slightly less (1.2 and 2.7), and changes the
  score slightly less, but the difference is small.
- No filled trial stops being accepted by the scorer.

What a bounded fill buys on the real corpus: 99.5% of the gaps are 0.05 s or shorter
(single dropped frames). Of 281 takes with a swing window, 165 have a gap inside the swing
longer than 0.05 s, 129 longer than 0.1 s, 77 longer than 0.25 s and 7 longer than 0.5 s. So a
0.25 s limit leaves 77 takes with a hole inside the swing; a 0.5 s limit leaves 7.

## Limits of this test

- **Few donors.** Only 27 takes are whole enough to serve as a truth, from 5 participants, and
  they are the cleanest tracking, not a random sample of takes. Real dropouts follow occlusion,
  which is not random in time and may fall on fast motion more often than these evenly spread
  holes do.
- **One curve.** The hole is cut in the shank flexion curve, not in the marker triad that
  produces it. A real dropout can lose the plate pose for a different reason than a gap in the
  curve (for example a flipped pose on return), which a fill does not repair.
- **Holes are one per take.** A real take can have several in a row.
- A change of 0.04 is small against the 0.2 line only for scores far from it; for a score
  near the line, two of 324 positions at 0.5 s flipped it.
- **Not done:** the paired IMU and OptiTrack validation (`imu_optitrack_validation.py`,
  `pt_disagreement_diag.py`) was not re-run with a bounded fill. `pt_disagreement_diag.py`
  still fills without a limit (kappa 0.63 to 0.92) and `imu_optitrack_validation.py` bridges
  0.05 s. Whether to bound the fill in either is a separate decision.

<!-- BEGIN GENERATED TABLES -->
## Donors

292 OptiTrack takes read (8 unreadable). 28 are donors (at most 1% of frames missing, no gap longer than 0.1 s, not excluded); 27 of them score on the current scorer and carry the punch-out test, from 5 participants.

## Punch-out test

12 gap positions per take and gap length, spread across the swing. |dPT| is the filled curve's PT score against the truth's own; the tolerance is 0.05. `line flips` counts trials that cross the 0.2 line because of the fill, `lost` counts trials the scorer stops accepting.

### all positions

| gap (s) | fill | n | median abs dPT | p90 | max | share > 0.05 | median abs dA0 (deg) | p90 | line flips | lost | median peak cut (deg) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0.1 | linear | 324 | 0.000 | 0.001 | 0.023 | 0.00 | 0.0 | 0.0 | 0 | 0 | 0.1 |
| 0.1 | pchip | 324 | 0.000 | 0.000 | 0.017 | 0.00 | 0.0 | 0.0 | 0 | 0 | 0.0 |
| 0.25 | linear | 324 | 0.000 | 0.006 | 0.120 | 0.02 | 0.0 | 0.2 | 0 | 0 | 0.2 |
| 0.25 | pchip | 324 | 0.000 | 0.003 | 0.085 | 0.01 | 0.0 | 0.1 | 0 | 0 | 0.1 |
| 0.5 | linear | 324 | 0.000 | 0.029 | 0.643 | 0.06 | 0.0 | 0.8 | 2 | 0 | 0.5 |
| 0.5 | pchip | 324 | 0.000 | 0.024 | 0.517 | 0.04 | 0.0 | 0.5 | 2 | 0 | 0.2 |

### gap contains a turning point

| gap (s) | fill | n | median abs dPT | p90 | max | share > 0.05 | median abs dA0 (deg) | p90 | line flips | lost | median peak cut (deg) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0.1 | linear | 34 | 0.000 | 0.003 | 0.008 | 0.00 | 0.0 | 0.0 | 0 | 0 | 0.4 |
| 0.1 | pchip | 34 | 0.000 | 0.002 | 0.008 | 0.00 | 0.0 | 0.0 | 0 | 0 | 0.3 |
| 0.25 | linear | 76 | 0.000 | 0.015 | 0.120 | 0.04 | 0.0 | 0.0 | 0 | 0 | 1.4 |
| 0.25 | pchip | 76 | 0.000 | 0.013 | 0.085 | 0.03 | 0.0 | 0.0 | 0 | 0 | 1.2 |
| 0.5 | linear | 147 | 0.000 | 0.041 | 0.643 | 0.10 | 0.0 | 0.2 | 2 | 0 | 2.9 |
| 0.5 | pchip | 147 | 0.000 | 0.036 | 0.517 | 0.09 | 0.0 | 0.2 | 2 | 0 | 2.7 |

### gap contains no turning point

| gap (s) | fill | n | median abs dPT | p90 | max | share > 0.05 | median abs dA0 (deg) | p90 | line flips | lost | median peak cut (deg) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0.1 | linear | 290 | 0.000 | 0.000 | 0.023 | 0.00 | 0.0 | 0.0 | 0 | 0 | 0.1 |
| 0.1 | pchip | 290 | 0.000 | 0.000 | 0.017 | 0.00 | 0.0 | 0.0 | 0 | 0 | 0.0 |
| 0.25 | linear | 248 | 0.000 | 0.004 | 0.109 | 0.01 | 0.0 | 0.6 | 0 | 0 | 0.1 |
| 0.25 | pchip | 248 | 0.000 | 0.002 | 0.053 | 0.00 | 0.0 | 0.2 | 0 | 0 | 0.0 |
| 0.5 | linear | 177 | 0.000 | 0.020 | 0.097 | 0.02 | 0.0 | 1.3 | 0 | 0 | 0.2 |
| 0.5 | pchip | 177 | 0.000 | 0.017 | 0.061 | 0.01 | 0.0 | 0.6 | 0 | 0 | 0.1 |

## Real gaps

284 takes, 81315 gaps. Share of gaps no longer than each limit, and how much of the take a fill bounded at that limit recovers (median over takes, as share of frames).

| limit (s) | gaps filled | median share of frames still missing | takes with a gap in the swing longer than the limit |
|---|---|---|---|
| 0.05 | 0.9948 | 0.010 | 165 of 281 |
| 0.1 | 0.9963 | 0.003 | 129 of 281 |
| 0.25 | 0.9980 | 0.001 | 77 of 281 |
| 0.5 | 0.9997 | 0.000 | 7 of 281 |
| unlimited | 1.0000 | 0.273 (as recorded) | 0 of 281 |

<!-- END GENERATED TABLES -->
