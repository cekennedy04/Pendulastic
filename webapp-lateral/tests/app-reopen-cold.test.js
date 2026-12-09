// The cold path to a stored trial: page load, Trials, tap. No capture has
// run, so nothing has loaded the wasm on the main thread before the tap, and
// the reopened trial's score header depends on showTrial loading it itself.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { installPage, seedParticipant, storedTrial } from './app-page-harness.mjs';

const wasmUrl = new URL('../src/wasm/mobile_imu_core_bg.wasm', import.meta.url);
if (!existsSync(wasmUrl)) {
  throw new Error('webapp-lateral/src/wasm/ is missing. Run `npm run build:wasm` from webapp-lateral/ first.');
}
// The generated bindings fetch the .wasm next to them; node's fetch does not
// read file: URLs, so the same bytes are served here.
let fetched = 0;
globalThis.fetch = async () => {
  fetched += 1;
  return new Response(readFileSync(wasmUrl), { headers: { 'content-type': 'application/wasm' } });
};

const { el, openTrial, until } = installPage({ seed: { ...seedParticipant(), trials: [storedTrial()] } });
await import('../src/app.js');
await until(() => el('view-capture') !== null, 'the page');

test('a stored trial opened straight after page load gets its own score header', async () => {
  assert.equal(fetched, 0, 'nothing loads the wasm on the main thread before a trial is opened');
  await openTrial(0);
  assert.equal(fetched, 1, 'opening a stored trial loads the wasm');
  assert.equal(el('pt-score').hidden, false);
  assert.match(el('pt-score-value').textContent, /^\d+\.\d{4}$/);
  assert.equal(el('pt-score-label').textContent, 'Stored record (score recomputed)');
  assert.equal(
    el('convention-note').textContent,
    'Stored record: analysis (drift-corrected). Waveform marks, neutral line and angle scale: live.',
  );
  assert.match(el('axis-fit-note').textContent, /^Check this trial: /);
  assert.equal(el('export-actions').hidden, true);
});
