// A stored trial must still open when the wasm cannot be loaded: no score,
// but its parameters, its convention line and its capture-quality notes.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { installPage, seedParticipant, storedTrial } from './app-page-harness.mjs';

globalThis.fetch = async () => { throw new Error('offline'); };

const { el, openTrial } = installPage({ seed: { ...seedParticipant(), trials: [storedTrial()] } });
const warn = console.warn;
console.warn = () => {}; // the app reports the failed load once
await import('../src/app.js');

test('a stored trial opens without a score when the wasm fails to load', async () => {
  await openTrial(0);
  console.warn = warn;
  assert.equal(el('view-capture') !== null, true);
  assert.equal(el('pt-score').hidden, false, 'the panel holding the notes was hidden');
  assert.equal(el('pt-score-value').textContent, 'score not available');
  assert.equal(el('result').hidden, false);
  assert.match(el('result').innerHTML, /a0_deg<\/td><td>55\.0000/);
  assert.equal(
    el('convention-note').textContent,
    'Stored record: analysis (drift-corrected). Waveform marks, neutral line and angle scale: live.',
  );
  assert.equal(el('axis-fit-note').hidden, false);
  assert.match(el('axis-fit-note').textContent, /^Check this trial: /);
  assert.match(el('lateral-note').textContent, /18% of the swing/);
});
