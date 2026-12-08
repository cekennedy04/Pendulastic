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

// ---- the five-term score is off the screen (owner decision 2026-12-08) ----
import { readFileSync } from 'node:fs';
import { sessionSeries } from '../src/views/trends.js';

test('every five-term score element is marked never-displayed, and the gate note is not', () => {
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  const css = readFileSync(new URL('../src/app.css', import.meta.url), 'utf8');
  assert.match(css, /\.legacy-score\s*\{\s*display:\s*none\s*!important;\s*\}/);
  for (const id of ['pt-score-disclaimer', 'pt-score-unmeasured', 'pt-score-summary', 'metric-list',
    'pt-score-breakdown-label', 'pt-score-breakdown', 'param-select']) {
    assert.match(html, new RegExp(`id="${id}" class="legacy-score"`), id);
  }
  assert.doesNotMatch(html, /id="pt-score-excursion" class="legacy-score"/);
  assert.doesNotMatch(html, /id="published-score"[^>]*legacy-score/);
  assert.doesNotMatch(html, /PT7 composite/);
});

test('a trend point is the leg score of the session group, not a median of trial scores', () => {
  const sessions = [{ id: 's1', timestamp: 10 }];
  const t = (n) => ({ ...trial({ timestamp: n }), session_id: 's1', params: { a0_deg: 50 } });
  const seen = [];
  const points = sessionSeries(sessions, { s1: [t(1), t(2), t(3)] }, {
    scoreOf: () => { throw new Error('per-trial score must not be used'); },
    groupScoreOf: (group) => { seen.push(group.length); return 0.2; },
  });
  assert.equal(points.length, 1);
  assert.equal(points[0].pt7, 0.2);
  assert.deepEqual(seen, [3]);
});

test('the panel names its leg, and an unset side is its own group', async () => {
  const { legText, NO_PUBLISHED_TEXT } = await import('../src/published-score.js');
  assert.equal(legText('left'), 'left leg');
  assert.equal(legText('right'), 'right leg');
  assert.equal(legText(null), 'leg not set');
  const trials = [trial({ side: null }), trial({ side: undefined }), trial()];
  assert.equal(legPublishedTrials(trials, undefined).length, 2);
  assert.equal(legPublishedTrials(trials, 'left').length, 1);
  assert.ok(!/worse|MAS|spastic/i.test(NO_PUBLISHED_TEXT));
});
