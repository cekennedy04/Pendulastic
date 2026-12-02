# Where "23" and "24" verdict changes for the seed fix come from

**Date:** 2026-12-02. **Status:** a record of two November reports that never reached
`main`. Nothing was re-run for this note.

## Answer

**Both numbers are the same run counted two ways, and neither is what the app did.**

- The gravity-seed fix (#98) was checked on 179 phone trials on 2026-11-10 with the
  Python reference scorer, old seed against new seed, on-screen convention.
- **23** counts the trials whose score category changed among healthy, borderline,
  impaired and refused: 10 went from refused to scored, 9 from impaired to borderline,
  and 4 moved one step between healthy and borderline.
- **24** is the same 23 plus one trial that went from refused to not scorable at all.
  The Rust confirmation of 2026-11-11 counted it this way, over all 179 trials.
- On the stored convention the same run gives 20.
- Replayed through the Rust core at the app's settings of that date (20 Hz ticks,
  smoothing 0.3, no flexion projection), 36 categories changed on screen and 39 stored.
  Only 13 of the on-screen changes fall on the same trials as the Python 24.

## Why no report on `main` backs either number

- Both reports list individual trials by participant, leg and session. This repository
  is public, so they were left on local branches (`docs/seed-fix-corpus-check`,
  `docs/seed-fix-rust-confirmation`) and later kept only as local `archive/` tags
  (`STATUS.md` section 5.5).
- The numbers reached the deck and `STATUS.md` through the description of PR #92, which
  quotes both reports. PR #92 was closed and split into #98 and #99.

## How to quote it

- Say "24 of 179 score categories changed at the reference settings on 2026-11-10". Do
  not say "MAS verdicts": the categories were the healthy, borderline and impaired zones,
  which are no longer shown, and no MAS rating was involved.
- The number describes the scorer and settings of that date. The footing has changed
  twice since (#110, #130), so it is history, not a current result.
- The other figures from the same run that the deck quotes are unchanged: every scored
  trial moves, A0 by a median 4.4 degrees, and A0 test-retest ICC goes from 0.31 to 0.51.
