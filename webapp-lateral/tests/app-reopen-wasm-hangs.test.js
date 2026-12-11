// A wasm load that never settles (a stalled fetch on a bad connection) must
// not leave a tapped trial unopened: after a bounded wait the stored trial
// renders without a score.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { installPage, seedParticipant, storedTrial } from './app-page-harness.mjs';

globalThis.fetch = () => new Promise(() => {});

const { el, openTrial } = installPage({ seed: { ...seedParticipant(), trials: [storedTrial()] } });
const { WASM_WAIT_MS } = await import('../src/app.js');

test('a stored trial opens without a score when the wasm load hangs', { timeout: 20000 }, async () => {
  assert.ok(WASM_WAIT_MS > 0 && WASM_WAIT_MS <= 5000, `an operator waits ${WASM_WAIT_MS} ms on a tap`);
  const started = Date.now();
  await openTrial(0);
  assert.ok(Date.now() - started < WASM_WAIT_MS + 3000, 'the tap waited on the hung load');
  assert.equal(el('pt-score').hidden, false);
  assert.equal(el('pt-score-value').textContent, 'score not available');
  assert.match(el('result').innerHTML, /a0_deg<\/td><td>55\.0000/);
  assert.match(el('axis-fit-note').textContent, /^Check this trial: /);
});
