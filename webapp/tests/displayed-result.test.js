// displayedResult on a worker message that is only partly there. Each case is
// one the page can meet: a worker that failed halfway, or an older one.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { displayedResult } from '../src/app.js';

const base = {
  params: { a0_deg: 61 }, ptScore: { score: 0.9, unmeasured: ['f'] }, trajectory: { neutral_deg: 120 },
  scoringQuality: { q: 'live' },
};

// The analysis params arrived and their score did not. The live score is NOT
// shown beside analysis params (that would be two conventions on one screen,
// the thing option A removes): the header has no score, and says so.
test('analysis params without an analysis score show no score, not the live one', () => {
  const shown = displayedResult({ ...base, paramsDetrended: { a0_deg: 57 }, ptScoreDetrended: null,
    trajectoryDetrended: { neutral_deg: 118 }, scoringQualityDetrended: { q: 'analysis' } });
  assert.equal(shown.convention, 'analysis');
  assert.deepEqual(shown.params, { a0_deg: 57 });
  assert.equal(shown.ptScore, null);
  assert.equal(shown.refusal, null);
});

test('analysis params without a quality report store "not reported", never the live one', () => {
  const shown = displayedResult({ ...base, paramsDetrended: { a0_deg: 57 }, ptScoreDetrended: { score: 0.4 },
    trajectoryDetrended: null });
  assert.equal(shown.scoringQuality, null);
  assert.equal(shown.trajectoryConvention, 'live');
});

test('an analysis trajectory with no analysis params is ignored', () => {
  const shown = displayedResult({ ...base, paramsDetrended: null, trajectoryDetrended: { neutral_deg: 118 },
    detrendedRefusal: 'insufficient_samples' });
  assert.equal(shown.convention, 'live');
  assert.equal(shown.trajectory.neutral_deg, 120);
  assert.equal(shown.trajectoryConvention, 'live');
});
