import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  hasPublished, legPublishedTrials, stateText, publishedView, PUBLISHED_KEYS, PUBLISHED_NOTE,
} from '../src/published-score.js';

const P = { R2n: 0.9, N: 5, phi_max_rad: 0.6, omega_max_rad_s: 5, omega_min_rad_s: -4, f: 0.9, area_pct: 20 };
const trial = (over = {}) => ({ side: 'left', excluded_at: null, scorable: true, research: false,
  timestamp: 1, published: { ...P }, ...over });

test('a trial needs all seven published parameters to count', () => {
  assert.equal(hasPublished(trial()), true);
  assert.equal(hasPublished(trial({ published: undefined })), false);
  assert.equal(hasPublished(trial({ published: { ...P, f: null } })), false);
});

test('a leg score takes only that side, and leaves out excluded, unscorable, research and refused trials', () => {
  const trials = [
    trial({ timestamp: 3, published: { ...P, N: 3 } }),
    trial({ timestamp: 1, published: { ...P, N: 1 } }),
    trial({ side: 'right' }),
    trial({ excluded_at: 5 }),
    trial({ scorable: false }),
    trial({ research: true }),
    trial({ published: undefined }),
    trial({ timestamp: 9, refused: true }),
  ];
  const got = legPublishedTrials(trials, 'left', (t) => t.refused === true);
  assert.deepEqual(got.map((p) => p.N), [1, 3]);
});

test('fewer than three trials is worded as provisional, and outside is never worded as worse', () => {
  assert.equal(stateText('provisional', 2), 'provisional: 2 of 3 trials');
  assert.equal(stateText('within_control_range', 3), 'within the control range');
  assert.equal(stateText('outside_control_range', 3), 'outside the control range');
  assert.equal(stateText('invalid_input', 3), 'not available');
  assert.doesNotMatch(stateText('outside_control_range', 3) + PUBLISHED_NOTE, /worse|impaired|spastic|MAS|Ashworth/i);
});

test('the view lists the seven terms in the paper order with leg, control and term', () => {
  const terms = Object.fromEntries(PUBLISHED_KEYS.map((k, i) => [k, 0.01 * (i + 1)]));
  const view = publishedView({ n_trials: 3, score: 0.28, state: 'outside_control_range',
    mean: P, healthy: P, terms });
  assert.equal(view.value, '0.280');
  assert.equal(view.trials, '3 trials');
  assert.deepEqual(view.rows.map((r) => r.key), PUBLISHED_KEYS);
  assert.equal(view.rows[6].leg, '20.0');
  assert.equal(view.rows[0].term, '0.010');
});

test('no qualifying trial, or an older core, shows nothing rather than a zero', () => {
  assert.equal(publishedView(null), null);
  assert.equal(publishedView({ n_trials: 0, score: null, state: 'provisional', mean: null }), null);
  assert.equal(publishedView({ n_trials: 2, score: null, state: 'invalid_input' }), null);
});
