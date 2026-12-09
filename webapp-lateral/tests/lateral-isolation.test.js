// Pendulastic Lateral must never be confused with Pendulastic (owner,
// 2026-12-09): its own name on every screen, its own storage, caches,
// export format and deploy target. These tests read the main app's files
// beside this folder where that is the only way to prove the two differ.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const here = (rel) => readFileSync(fileURLToPath(new URL(`../${rel}`, import.meta.url)), 'utf8');
const mainUrl = new URL('../../webapp/', import.meta.url);
const hasMain = existsSync(fileURLToPath(mainUrl));
const main = (rel) => readFileSync(fileURLToPath(new URL(rel, mainUrl)), 'utf8');

test('the name is on the title, the home screen, the install name and every screen', () => {
  const html = here('index.html');
  assert.match(html, /<title>Pendulastic Lateral<\/title>/);
  assert.match(html, /<h1>Pendulastic Lateral<\/h1>/);
  // The identity strip sits outside every view, so it shows on all of them.
  const strip = html.indexOf('id="app-identity"');
  assert.ok(strip > 0 && strip < html.indexOf('<main>'), 'the identity strip is outside the views');
  const manifest = JSON.parse(here('manifest.json'));
  assert.equal(manifest.name, 'Pendulastic Lateral');
  assert.notEqual(manifest.short_name, 'Pendulastic');
  assert.match(here('src/install-gate.js'), /open Pendulastic Lateral from your Home Screen/);
});

test('the IndexedDB name is its own', async () => {
  const { DB_NAME } = await import('../src/db.js');
  assert.equal(DB_NAME, 'pendulastic-lateral');
  if (hasMain) assert.match(main('src/db.js'), /export const DB_NAME = 'pendulastic';/);
});

test('the research switch is its own', async () => {
  const { RESEARCH_KEY } = await import('../src/research-mode.js');
  assert.equal(RESEARCH_KEY, 'pendulastic_lateral_research');
});

test('the service-worker cache prefix cannot be deleted by the main app', () => {
  const sw = here('sw.js');
  const prefix = /const CACHE_PREFIX = '([^']+)';/.exec(sw)[1];
  assert.equal(prefix, 'ptlateral-');
  // The main app deletes every cache starting with "pendulastic-" but its own.
  if (hasMain) {
    assert.match(main('sw.js'), /n\.startsWith\('pendulastic-'\)/);
  }
  assert.ok(!prefix.startsWith('pendulastic-'));
  // And this app deletes only its own.
  assert.match(sw, /n\.startsWith\(CACHE_PREFIX\) && n !== CACHE/);
  assert.doesNotMatch(sw, /startsWith\('pendulastic-'\)/);
});

test('the export schema is its own, and the two apps refuse each other\'s', async () => {
  const { buildExportFiles } = await import('../src/export.js');
  const files = buildExportFiles({
    session: { id: 's', timestamp: Date.UTC(2026, 11, 9) },
    patient: { clinic_patient_id: 'P-1' },
    trials: [{ side: 'left', timestamp: 1, params: {}, raw_jsonl: '', lateral_swing: { locked_pct: 9 } }],
  });
  const m = JSON.parse(files.find((f) => f.name.endsWith('-manifest.json')).text);
  assert.equal(m.schema, 'pendulastic-lateral/session-export/v1');
  assert.equal(m.app, 'pendulastic-lateral');
  assert.deepEqual(m.trials[0].lateral_swing, { locked_pct: 9 });
  assert.ok(files.every((f) => f.name.startsWith('pendulastic-lateral-')), 'every exported file is named for this app');

  const { parseManifest } = await import('../src/trend-import.js');
  const text = JSON.stringify(m);
  assert.equal(parseManifest(text).schema, m.schema);
  assert.throws(() => parseManifest(JSON.stringify({ ...m, schema: 'pendulastic/session-export/v9' })),
    /not a Pendulastic Lateral one/);
  if (hasMain) {
    const mainImport = await import(new URL('src/trend-import.js', mainUrl).href);
    assert.throws(() => mainImport.parseManifest(text), /Unsupported export schema/,
      'the main app must refuse a Pendulastic Lateral export');
  }
});

test('the deploy goes to its own Vercel project, never the main app\'s', async () => {
  const { VERCEL_PROJECT, LIVE_URL, DEPLOY_ARGS } = await import('../scripts/deploy.mjs');
  assert.equal(VERCEL_PROJECT, 'pendulastic-lateral');
  assert.equal(LIVE_URL, 'https://pendulastic-lateral.vercel.app');
  assert.ok(!DEPLOY_ARGS.includes('pendulastic-app'));
  if (hasMain) {
    const mainDeploy = await import(new URL('scripts/deploy.mjs', mainUrl).href);
    assert.notEqual(mainDeploy.VERCEL_PROJECT, VERCEL_PROJECT);
  }
});

test('the build scripts write into this folder, not the main app\'s', () => {
  for (const f of ['scripts/build-wasm.mjs', 'scripts/build-shell.mjs', 'scripts/build-dist.mjs']) {
    const src = here(f);
    assert.doesNotMatch(src, /new URL\('webapp\//, `${f} still writes into webapp/`);
    assert.match(src, /new URL\('webapp-lateral\//, `${f} must name webapp-lateral/`);
  }
});

test('the dev server has its own port, so the two never share a service worker', { skip: !hasMain }, () => {
  const port = (src) => src.match(/^PORT = (\d+)$/m)?.[1];
  assert.equal(port(here('dev_server.py')), '8901');
  assert.notEqual(port(here('dev_server.py')), port(main('dev_server.py')));
  assert.match(here('src/app.js'), /location\.port !== '8901'/);
});
