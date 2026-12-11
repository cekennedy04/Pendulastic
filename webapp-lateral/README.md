# webapp-lateral: Pendulastic Lateral

**A separate app from Pendulastic (`webapp/`).** It is the same capture app in
every way but one: lateral swing is an **eighth PT parameter**, and the PT
score on screen is the eight-term score. Plan:
`docs/plans/2026-12-09-001-plan-pendulastic-lateral-app.md` (owner decisions of
2026-12-09).

Not validated. The banner saying so is required by the spec and has no
dismiss control.

**Deployment:** its own Vercel project, `pendulastic-lateral`, at
https://pendulastic-lateral.vercel.app. **Not deployed yet.** A first deploy
needs the owner's yes (`STATUS.md`). Pendulastic stays at
https://pendulastic-app.vercel.app and is not touched by anything here.

## What differs from Pendulastic

| | Pendulastic (`webapp/`) | Pendulastic Lateral (this folder) |
|---|---|---|
| PT score on screen | Popović-Maneski 2018 eq. 1, 7 terms over 7 | the same 7 terms plus lateral swing, every term over 8 |
| Per-trial record | `published` (7 parameters) | `published` and `lateral_swing` (the eighth, with its parts) |
| Name | Pendulastic | Pendulastic Lateral, plus a violet strip on every screen |
| IndexedDB | `pendulastic` | `pendulastic-lateral` |
| Service-worker caches | `pendulastic-<build>` | `ptlateral-<build>` (the main app deletes every `pendulastic-*` cache but its own) |
| Research switch key | `pendulastic_research` | `pendulastic_lateral_research` |
| Export schema | `pendulastic/session-export/v9` | `pendulastic-lateral/session-export/v1`, `app: "pendulastic-lateral"` |
| Export file names | `pendulastic-...` | `pendulastic-lateral-...` |
| Import | its own exports only | its own exports only; a Pendulastic export is refused, with where it belongs |
| Vercel project | `pendulastic-app` | `pendulastic-lateral` |

`tests/lateral-isolation.test.js` checks each row. The two apps never read
each other's data. On a phone they install as two apps on two origins.

### The eighth parameter: lateral swing

Lateral swing is the sideways tip and the twist that move in step with the swing,
together, as a percentage of the flexion swing (`locked_pct`). It comes from the
phone's orientation over the swing window, in `mobile-imu-core/src/lateral_swing.rs`.
That file is pinned to `pendulastic_lateral_score.py` and to the analysis in
`docs/reports/2026-12-01-lateral-swing-components.md`. It is not the
`Out-of-plane motion` capture-quality note (`lateral_fraction`), which this app
still shows, unscored, as Pendulastic does.

### The score

```text
PT8 = sum over the 7 published terms, each over 8 instead of 7
    + |L - 8.1| / (8 * 8.1)
```

The arithmetic is in `mobile-imu-core/src/lateral_score.rs`. The control value 8.1 % is the
median of 9 control people measured by motion capture (the same source as
the seven published references). It has **not been checked on the phone**:
fewer than three controls have phone recordings. The eight-term score has
no control range yet, so from three trials on it is shown with no verdict
("no control range yet for this score"). A trial whose lateral swing was not
measured is left out of the leg's mean, and the screen says how many were left out.

### Keeping the two apps in step

This folder began as a copy of `webapp/` at the commit that added it. A fix
to Pendulastic does not reach this app by itself. Port it here as well, or
decide not to. `diff -r webapp webapp-lateral` shows every difference. Outside
the rows above there should be none.

## Views

The app is six sections toggled by `src/router.js`: **home** (tiles),
**capture**, **trials** (this session's history), **mas** (assessment entry),
**session** (participant, leg, export, close), and **trends** (history over
time, and figure export).

Views use `.view` / `.view.active`, never the `hidden` attribute -- see the
note above the `.view` rule in `src/app.css` for why.

Leaving the capture view is refused while a trial is recording: a live
capture owns a `devicemotion` listener, a flush interval, and a screen wake
lock, and navigating away would orphan all three.

Recording requires a participant and a leg. Both are entered in **session**
and persist in the `settings` store across a reload and a relaunch; there is
no longer a hardcoded test participant.

## Ending a trial

A trial ends when the limb has been still for five seconds. There is
deliberately **no maximum trial length**: a limb with sustained clonus never
settles and never self-terminates, so the clinician ends it. That is a
clinical finding, not a fault. After 30 seconds without settling the app
prompts, but the prompt never stops anything.

Five seconds because `neutral_deg` is the settled-tail median and `scoring.rs`
expresses every angle relative to it, so a short tail shifts the whole
waveform including `a0_deg`. The opposite failure -- an over-long tail
fabricating oscillations -- is already guarded by `ACTIVE_WINDOW_CAP_SEC`.

Stillness is the per-sample gyro magnitude against `ZERO_CAPTURE_GUARD_RAD_S`,
**not** `is_stationary_window`. `stillness.rs` records that the stricter
gyro+accel bound never fires for a meaningful fraction of genuinely fine
trials, because strapped-sensor accel noise exceeds its 0.18 m/s² bound even
at rest -- with no time cap, using it would leave those trials recording
indefinitely.

## Capture quality

Every trial records what its tail is actually worth:

| `capture_quality` | Meaning |
| --- | --- |
| `clean` | self-terminated after the full five seconds |
| `short` | stopped after settling began but before the target |
| `unsettled` | stopped while the limb was still moving |

Flagged, never rejected. `short` and `unsettled` stay distinct because their
`neutral_deg` estimates fail differently: one has a partial settled tail, the
other none.

`capture_protocol_version: 2` marks trials recorded under this rule.
Everything earlier is protocol 1 **by absence** -- a consumer must read a
missing field as 1, never as an error. This exists so a longitudinal analysis
cannot silently mix operator-terminated recordings with settle-terminated
ones, since tail length is exactly what `neutral_deg` is computed from.

## Guidance

The guide carries a progress bar: toward the hold target while HOLDING, toward
the settle target while RELEASED, and nothing in MOVING or READY. A reset
shows as an empty bar rather than an animated shrink, so a lost hold does not
read as a slow one.

Audio is **additive only**. One blip per completed second of stability, and a
longer lower tone on completion. Every cue has a visual counterpart, so a
muted phone, a phone in a pocket, or a clinician who is deaf loses no
information, and nothing in capture is gated on audio succeeding. iOS requires
a user gesture to start an `AudioContext`, so the Start tap unlocks it; if
that fails the app records normally and silently.

The "How to hold the leg" block is **static instruction, not feedback** -- the
phone is on the shank and cannot sense where the clinician's hands are.
**Its wording is not yet confirmed against the study protocol** and says so on
screen; confirm before clinical use.

## MAS export

A session with assessments exports `<base>-mas.csv` alongside the trial
`.jsonl` files, with exactly `mas_validation.DEFAULT_MAS_FIELDS` as its
header, so `append_mas_score()` ingests it unchanged. `mas_grade` may be `-1`
("not yet assessed"); it may never be blank. The optional grades take the
inverse rule -- blank is valid, `-1` is not. See
`docs/superpowers/specs/2026-08-31-mobile-webapp-workbench-restyle-design.md`.

A half-filled MAS form is saved as a draft in the `settings` store (not
`sessionStorage`, which is cleared exactly when a standalone app is
terminated). Drafts are keyed per participant and leg, and the most recently
saved one is resumed.

## Trends

`view-trends` shows one point per session per leg: MAS grade, A0, and the PT7
composite. Points are the **median** of that session's trials -- single-trial
discrimination for this instrument has been measured at worse than chance, so
a per-trial scatter would plot noise while looking like signal. A session with
fewer than two trials, or with unmeasured parameters, draws a hollow point so
a thin session reads as thin.

The MAS axis is **ordinal with a fixed 0..5 domain**. `1+` is a position
between `1` and `2`, not the number 1.5, and fixing the domain stops a
participant who only ever scored 1 and 2 being drawn as though those two
grades were the whole scale of spasticity. A pending (`-1`) assessment leaves
a **gap**, never a point at zero -- zero means "no spasticity", the opposite
of "not yet assessed".

The PT7 chart carries two captions drawn **into the canvas**, so they survive
export: the score is non-monotonic in severity, and it is recomputed against
the current `HEALTHY_REF`, so recalibrating that reference moves the whole
historical curve. There is deliberately no fitted trend line, no zone shading
and no improving/worsening indicator -- each would assert an interpretation
the app suppresses everywhere else (see `ZONE_CLASSIFICATION_CALIBRATED`).

The composite is not stored -- it would go stale as `HEALTHY_REF` moves -- so
it is recomputed from each trial's stored scalars through
`pt_score_from_params`, a wasm entry point added for exactly this.
`WasmSession::finish_pt_score` only works on a live session with samples
pushed into it. The wasm is loaded lazily on first entry to this view, so the
capture path does not pay for it; if that load fails, MAS and A0 still render
because both are stored values.

The source line above the charts always states provenance -- how many sessions
came from this device and how many were imported. A history assembled on one
phone is partial by construction, and a partial clinical series that does not
say so is worse than an empty one.

## Importing a session bundle

Trends ingests a `-manifest.json` (v1 or v2) plus its optional `-mas.csv` --
the same artifacts this app exports.

Import is **additive**: it never deletes or overwrites. Trials dedupe on `id`,
assessments on `(leg, condition, assessed_date)`, so re-importing the same
bundle reports "nothing new" rather than duplicating. A bundle whose
`clinic_patient_id` does not match the selected participant is **refused**,
not re-attributed -- silently filing another person's trials under the
selected participant is unrecoverable once the ids are rewritten. An
unrecognised schema is refused by name, so an old export is distinguishable
from a corrupt file.

## Exporting a figure

Each chart exports as a PNG rendered at 3x through the same renderer used on
screen, so a figure cannot drift from what was displayed. Filenames share the
session-export stem (`pendulastic-<id>-<stamp>-trend-<chart>.png`). The
background is painted explicitly: a canvas starts transparent, and a
transparent PNG on a dark slide would render the axis labels and the PT7
captions invisible.


## Build step (required before serving or testing)

```
npm run build:wasm
```

This must be run once after cloning, and again after any change under
`mobile-imu-core/src/`. It:

1. builds `mobile-imu-core` for `wasm32-unknown-unknown` in release mode, and
2. runs `wasm-bindgen --target web` to generate `src/wasm/`.

Prerequisites: `cargo`, the `wasm32-unknown-unknown` target
(`rustup target add wasm32-unknown-unknown`), and a `wasm-bindgen` CLI whose
version matches the `wasm-bindgen` crate resolved in
`mobile-imu-core/Cargo.lock`. The script reads that pinned version, checks the
CLI against it, and prints the exact `cargo install` command if it is missing
or mismatched — a mismatched CLI does not fail loudly, it emits bindings the
compiled `.wasm` does not agree with.

Without this step, `npm test` fails immediately with a message pointing back
here rather than an opaque module-not-found stack.

## Why `src/wasm/` is not committed

It is generated output, and it is not reproducible across machines. The
`.wasm` binary embeds the building machine's cargo registry path (including
its username), source paths using that operating system's separators, and the
`rustc` version and commit hash. Two developers on two machines building the
identical Rust source get byte-different artifacts.

That makes a committed copy actively misleading in two directions:

- Any byte-exact check against it fails for reasons that have nothing to do
  with the code, so it gets switched off — after which the repo looks
  protected while nothing is checking.
- A committed binary that nobody rebuilds can silently lag
  `mobile-imu-core/src/`, leaving the browser running different maths than
  `cargo test` verifies. On a clinical measurement that failure mode is not a
  crash; it is a plausible, clean-looking wrong number.

So the artifact is built, never stored. CI builds it from source before
running the webapp tests, exactly as `npm run build:wasm` does locally, which
means what CI tests is necessarily what ships.

## Tests

```
npm test
```

Runs `node --test` over `tests/`. `tests/worker.test.js` drives the real
shipping `.wasm` — the fixture-replay seam exists because no driver can
synthesise a `DeviceMotionEvent` in Safari, so the worker protocol and the
scoring path are testable but the live sensor plumbing is not. On-device
behaviour is checked by a human operator, not by this suite.

## Serving

Any static file server over the repo's `webapp-lateral/` directory works; ES modules
and `new Worker(..., {type:'module'})` both require HTTP, not `file://`. iOS
requires HTTPS (or `localhost`) before `DeviceMotionEvent.requestPermission()`
will resolve.

## Testing on a real iPhone

`DeviceMotionEvent.requestPermission()` is only granted in a secure context,
so the page must be served over HTTPS — opening it from the filesystem or over
plain http:// fails at the permission call, and fails unhelpfully.

```
miniconda3/python.exe webapp-lateral/dev_server.py
```

Prints a URL and a QR code for the machine's LAN address, using the same
self-signed certificate helper as `pendulastic_phone_server.py`. Safari will
show a certificate interstitial once per host: Show Details → visit this
website → Visit Website.

Requires `npm run build:wasm` to have been run first; the server checks and
tells you if not.

## Deploying to Vercel (the live app)

This app deploys to its own Vercel project, `pendulastic-lateral`, at
**https://pendulastic-lateral.vercel.app** (not deployed yet; the first deploy
needs the owner's yes, and the project is created by the first `npm run deploy`). Deploying is a **local build followed
by a folder upload** — it is *not* triggered by pushing to GitHub, and cannot
be (see the next section for why). To ship a new build, from a clean checkout
of `origin/main`:

```
cd webapp-lateral
npm ci                                        # first time only (package-lock.json is committed)
npx vercel login                              # first time only; opens the browser
npm run deploy:dry-run                        # optional: every check and the build, no upload
npm run deploy
```

`npm run deploy` (`scripts/deploy.mjs`) is the only supported way to deploy. It:

1. refuses if anything under `webapp-lateral/` or `mobile-imu-core/` is uncommitted;
2. refuses unless `HEAD` is exactly `origin/main` (it fetches first) — merge
   the PR, then deploy;
3. runs `npm run build:dist` and then `npm test` against that fresh build;
4. runs `npx vercel deploy --prod --yes --project pendulastic-lateral dist` —
   always with `--project`, so it can never land in whatever project the
   folder happens to be linked to;
5. fetches `https://pendulastic-lateral.vercel.app/src/build-id.js` and fails
   unless its `BUILD_ID` equals the one just built;
6. restores the tracked `src/build-id.js` that `build:dist` rewrote, pass or
   fail.

`--dry-run` (`npm run deploy:dry-run`) does 1–3 and 6 and prints the deploy
command instead of running it. Record the `BUILD_ID` it prints; after a real
deploy the app's footer (Session view) shows the same id.

Prerequisites are the same as the build step above: Node, `cargo` with the
`wasm32-unknown-unknown` target, and a matching `wasm-bindgen` CLI. `npx vercel`
downloads the Vercel CLI on first use; you need to be a member of the Vercel
account that owns `pendulastic-lateral` (or create your own project — the CLI
prompts to create one if the name does not exist under your account).

Things that will bite you:

- **Do not link the GitHub repo in the Vercel dashboard.** Vercel infers a
  *Python* framework preset from the `.py`-heavy repo root, stores it
  server-side, and applies it before reading the uploaded `vercel.json`, so
  every deploy fails with "No python entrypoint found" and re-uploading a
  corrected config does not help. Always deploy by CLI upload into a project
  that was created by the CLI.
- **`build:dist` writes `dist/vercel.json` for you** (alongside `_headers`):
  `framework: null`, empty build/install commands, and `Cache-Control:
  no-cache` on `sw.js` and `src/build-id.js`. Vercel ignores `_headers`, so
  without `vercel.json` installed phones never notice a new build exists.
  `tests/dist-build.test.js` keeps the two files in step; do not hand-edit
  either.
- **A rebuild requires a redeploy.** Nothing keeps the live site in sync with
  the repo. After any change under `mobile-imu-core/src/` or `webapp-lateral/src/`,
  merge it, then run `npm run deploy` again.
- **Testers must *install* the app, not bookmark it.** iOS evicts IndexedDB
  for ordinary sites after ~7 days of disuse, and recordings live on the
  phone. A Home Screen install is exempt. Export trials (in-app export) before
  clearing site data or changing hosts.

`npm run deploy` already checks the served `BUILD_ID`. To check by eye as
well: open the URL in a private Safari tab and confirm the build id shown at
the bottom of the app's Session view matches the one the deploy printed.

## Deploying to a static host

`dev_server.py` is deliberately dev-only (see its module docstring), and its
origin is the laptop's LAN IP — a DHCP lease that can move at any time. To
Safari, a changed IP is a changed origin, which orphans everything scoped to
the old one: the installed Home Screen app, the service worker and its
offline cache, and the entire IndexedDB — every trial stored on the phone. A
static host with a fixed hostname (Netlify, Cloudflare Pages, GitHub Pages,
etc.) gives the app a stable, laptop-independent origin instead.

```
npm run build:dist
```

Builds `src/wasm/` from scratch (`build:wasm`, so the deployed wasm is always
current — see above) and assembles `webapp-lateral/dist/`, the directory to upload.
It contains exactly what the app needs at runtime — `index.html`, `sw.js`,
`manifest.json`, every file `sw.js`'s offline shell lists, the compiled wasm
pair, and a `_headers` file — and nothing else: no `tests/`, `scripts/`,
`captures/` (participant-adjacent capture data), `dev_server.py`, `README.md`,
or `docs/`.

Deploy `webapp-lateral/dist/`'s contents with whatever CLI your host provides (e.g.
`netlify deploy` or `wrangler pages deploy`), pointed at that directory. This
is a **local build plus a manual upload, not a git-triggered build** — a
host's own build step would need a Rust toolchain (`cargo` + `wasm-bindgen`)
just to run `build:wasm`, which most static hosts don't offer and none of them
need to if the build already happened locally.

**A rebuild requires a redeploy.** The wasm is not committed (see above), so
whatever is live on the host is exactly whatever `webapp-lateral/dist/` contained the
last time someone ran the upload — there is no CI or git hook keeping it in
sync with the repo. After any change under `mobile-imu-core/src/` or
`webapp-lateral/src/`, `npm run build:dist` and re-upload, or the phone keeps scoring
with old maths, or serving old JS, indefinitely.

`_headers` (the Netlify/Cloudflare Pages format) pins two things a real host's
defaults would otherwise get wrong: `sw.js` and `src/build-id.js` are served
`Cache-Control: no-cache`, because they carry the cache key the whole offline
design is keyed on — if the browser's HTTP cache serves either of them stale,
an installed phone never notices a new build exists (see `sw.js`'s own
comments); and `.wasm` is served as `application/wasm`, because Safari's
`instantiateStreaming` rejects `application/octet-stream` with a content-type
error that names neither the file nor the reason. **GitHub Pages ignores
`_headers` entirely** — it has no equivalent header-configuration mechanism —
so deploying there means either accepting the staleness/content-type risk
above or fronting it with something that can add headers (e.g. Cloudflare in
front of Pages). Netlify and Cloudflare Pages both honor `_headers` natively.

**Changing the origin orphans everything.** Moving from `dev_server.py`'s LAN
IP to a static host's hostname is itself an origin change, with the same
consequence described above: the installed app, its service-worker cache, and
every trial in IndexedDB are tied to the origin they were created under and do
not carry over. Before switching an in-use phone from the dev server to a
real host — or between two different static hosts — **export any trials you
care about first** (the in-app export, not a copy of the database file), then
reinstall against the new origin.
