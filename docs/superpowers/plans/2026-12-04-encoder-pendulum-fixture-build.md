# Encoder Pendulum Fixture Build Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the free-pendulum encoder fixture: an ESP32-S3 logger whose files the merged analysis reads, a separate phone-delay test, and the mechanical build with its commissioning checks.

**Architecture:** The board counts quadrature in hardware, samples `(time, count)` at 1 kHz to a microSD card and serves a small page on its own Wi-Fi network. Python stays at the repo root next to `encoder_pendulum_validation.py`: one new encoder reader registered under the name `esp32_csv`, and one script for the delay test. Firmware and CAD live in a new `pendulum_fixture/` folder.

**Tech Stack:** ESP32-S3 (Arduino framework, PlatformIO), Python 3 with numpy and pytest (the repo's `.venv`), plain HTML and JavaScript for the board's pages.

**Spec:** `docs/plans/2026-12-04-001-design-encoder-pendulum-fixture-hardware.md`, which extends `docs/plans/2026-11-18-001-plan-free-pendulum-encoder-weight-validation.md`. Read both.

## Global Constraints

- No change to anything under `webapp/` or `mobile-imu-core/`. No redeploy.
- No MAS, severity or clinical statement anywhere.
- Encoder: 2000 lines or more (8000 counts per turn). A 600-line encoder is for pilot P0 only and every file from it is labelled by its `counts_per_rev` header.
- Bearings, shaft, hub and coupler are bought metal parts. Printed parts carry no pendulum load.
- No tap before release. The sync tap is at the end of raw recordings only.
- Recordings and photos go under `Pendulastic_Mobile_App_Trial/pendulum_fixture/` (gitignored). Nothing recorded is committed. The repository is public.
- Never spell a participant folder name in code (not relevant here, but the rule stands).
- Quadrature is counted by the hardware pulse counter. No software edge counting.
- Results of any analysis go into the local workbook with README, data and trial sheets.
- Commit trailer: `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.
- Tasks 0, 2 (bench steps), 4 and 5 need the owner at the hardware. An agent prepares, the owner runs.

## Review Focus

1. microSD card missing, full or write-failed: the page shows an error and Start is refused; no recording is reported as saved (Task 2).
2. Recording runs past 180 s: the board stops and marks the file `truncated=1`; the reader refuses a truncated file unless told otherwise (Tasks 1 and 2).
3. Encoder wired with A and B swapped (angle sign reversed): the reader accepts either sign, and the header carries no sign claim (Task 1).
4. Phone drops off the board's Wi-Fi or the page is reloaded mid-recording: the recording continues on the board and can be stopped after rejoining (Task 2).
5. Board reboot mid-session: file numbers continue from the highest on the card and are never reused (Task 2).
6. Delay test with too few or all-slow exchanges: the script reports the bound as it is and refuses to give a delay when fewer than 50 exchanges exist (Task 3).

---

### Task 0: Two throwaway checks (owner at the phone; nothing is kept)

**Files:** scratch only, outside the repo. Results are written into the design's section 6 as one dated line each.

- [ ] **S1.** Join each test iPhone to a Wi-Fi network with no internet (any spare router, or a second phone's hotspot with mobile data off). Open the installed Pendulastic app, run one Quick Test swing by hand, save and export. Pass: the trial saves and exports with no error.
- [ ] **S2.** Flash an ESP32-S3 with a minimal sketch: Wi-Fi access point, `esp_https_server` with a self-signed certificate, one page that requests motion permission, logs `performance.now() - event.timeStamp` for 30 s, and runs 500 timestamp exchanges over a secure WebSocket (board replies with its receive and send times in microseconds). Pass: Safari opens the page after the certificate warning; motion events arrive; the clock offset repeats within 3 ms over five runs; `performance.now() - event.timeStamp` stays within a 5 ms band. Record the shortest round trip seen.
- [ ] **Decision.** S1 fail: stop and tell the owner. S2 fail: Task 3 uses fallback 3 of the design (page served by `pendulastic_phone_server.py` on a laptop, board on USB); note it at the top of this plan before starting Task 2.

### Task 1: Encoder file format and Python reader

**Files:**
- Create: `encoder_esp32_csv.py`
- Modify: `encoder_pendulum_validation.py` (register the reader where `ENCODER_READERS` is defined; one line in the `session.json` checks near line 1390 so `n_channels` is not demanded for this format)
- Modify: `docs/bench/FREE_PENDULUM_ENCODER_ANALYSIS.md` (add the format to the session.json checklist)
- Test: `tests/test_encoder_esp32_csv.py`

**File format (version 1), fixed here for Tasks 1 to 3:**

```
# pendulastic-encoder v1
# firmware=0.1.0
# counts_per_rev=8000
# sample_rate_hz=1000
# zero_count=0
# rest_count_end=1
# truncated=0
# index_counts=
t_us,count
1203456,0
1204456,0
```

`t_us` is the board's microsecond clock (64-bit, not reset per file). `count` is the signed quadrature count. `index_counts` is a comma list of counts latched at index pulses, possibly empty.

**Interfaces:**
- Produces: `read_esp32_csv(path, *, counts_per_rev=None, sample_rate_hz=None, allow_truncated=False) -> EncoderTrace`, registered as `ENCODER_READERS["esp32_csv"]`. `angle_deg = (count - zero_count) * 360 / counts_per_rev`; `t_s = (t_us - t_us[0]) / 1e6`; `fs_hz` from the header. `meta` holds `format`, `firmware`, `counts_per_rev`, `zero_count`, `rest_drift_counts` (`rest_count_end - zero_count`), `max_dt_ms`, `index_counts`, `t0_us`.
- Produces: `write_esp32_csv(path, t_us, count, *, counts_per_rev, zero_count=0, rest_count_end=None, truncated=False, firmware="test")` for tests and for Task 3's synthetic data.

- [ ] **Step 1: Write the failing tests** in `tests/test_encoder_esp32_csv.py`:

```python
def test_round_trip_gives_degrees_and_seconds(tmp_path):
    t = 5_000_000 + np.arange(3000) * 1000
    c = np.round(8000 / 360 * 40 * np.cos(2 * np.pi * 0.9 * (t - t[0]) / 1e6)).astype(int)
    p = tmp_path / "pf1204_001.csv"
    write_esp32_csv(p, t, c, counts_per_rev=8000)
    tr = read_encoder(p, "esp32_csv")
    assert tr.fs_hz == 1000 and tr.t_s[0] == 0
    assert abs(tr.angle_deg.max() - 40) < 0.05
    assert tr.meta["t0_us"] == 5_000_000

def test_option_disagreeing_with_header_is_refused(tmp_path): ...
    # counts_per_rev=2400 passed for a file whose header says 8000 -> ValidationError naming counts_per_rev
def test_truncated_file_is_refused_unless_allowed(tmp_path): ...
def test_gap_longer_than_20_ms_is_refused(tmp_path): ...
    # remove 30 consecutive samples -> ValidationError naming the gap and its time
def test_missing_header_key_is_refused(tmp_path): ...
    # drop the zero_count line -> ValidationError naming zero_count
def test_reversed_sign_is_read(tmp_path): ...
    # negate count -> reads, angle_deg.min() close to -40
def test_rest_drift_is_reported_not_refused(tmp_path): ...
    # rest_count_end=5 -> meta["rest_drift_counts"] == 5
def test_session_json_with_esp32_csv_needs_no_n_channels(tmp_path): ...
```

- [ ] **Step 2:** Run `.venv/Scripts/python.exe -m pytest tests/test_encoder_esp32_csv.py -v`. Expected: FAIL, module not found.
- [ ] **Step 3:** Implement `encoder_esp32_csv.py` and the registration. Errors are `encoder_pendulum_validation.ValidationError`. Import the reader lazily inside `encoder_pendulum_validation.py` to avoid a circular import.
- [ ] **Step 4:** Run the new tests, then `tests/test_encoder_pendulum_validation.py`, `tests/test_encoder_pendulum_independent.py` and `tests/test_encoder_pendulum_damped.py`. Expected: all PASS.
- [ ] **Step 5:** Commit `feat(fixture): esp32_csv encoder reader for the free-pendulum analysis`.

### Task 2: Logger firmware and control page

**Files:**
- Create: `pendulum_fixture/firmware/platformio.ini`, `pendulum_fixture/firmware/src/main.cpp`, `pendulum_fixture/firmware/src/recorder.{h,cpp}`, `pendulum_fixture/firmware/src/web.{h,cpp}`, `pendulum_fixture/firmware/data/index.html`
- Create: `pendulum_fixture/README.md` (wiring table, how to flash, how to run a recording)
- Test: `tests/test_encoder_esp32_csv.py::test_real_board_file_reads` (skipped unless `PENDULUM_FIXTURE_SAMPLE` points at a file from the board)

**Interfaces:**
- Consumes: the version 1 file format from Task 1.
- Produces HTTP endpoints on `192.168.4.1`: `GET /status` (JSON: `recording`, `count`, `angle_deg`, `sd_ok`, `free_mb`, `last_file`), `POST /zero`, `POST /start`, `POST /stop`, `GET /files` (JSON list), `GET /files/<name>`. Network name `pendulum-encoder`.
- Produces: `counts_per_rev` as one build-time constant in `platformio.ini` (`-DCOUNTS_PER_REV=8000`), written into every file header.

**Decisions:**
- Pulse counter: ESP-IDF `pulse_cnt` driver, both channels, all four edges, glitch filter 1 microsecond, overflow accumulated into a 64-bit count.
- Sampling: `esp_timer` periodic at 1000 microseconds reading `(esp_timer_get_time(), count)` into a PSRAM buffer of 180 000 records; a lower-priority task writes the buffer to the card after Stop. At 180 s the recording stops itself with `truncated=1`.
- Pins and whether pull-ups or a level shifter are used: decided when the encoder is in hand (measure the output type first) and recorded in the README wiring table.
- File name `pf<MMDD>_NNN.csv`. The date comes from the page (`POST /start?date=MMDD`), because the board has no clock. `NNN` continues from the highest number on the card.
- `/start` is refused with a readable message if the card is missing or has under 20 MB free.

- [ ] **Step 1:** Scaffold the PlatformIO project; `pio run` builds. Commit.
- [ ] **Step 2:** Recorder with a fake count source (a compile flag generating a 0.9 Hz sinusoid in counts). Flash, record 10 s from the page, download the file, and run `PENDULUM_FIXTURE_SAMPLE=<file> pytest tests/test_encoder_esp32_csv.py::test_real_board_file_reads`. Pass: reads; `max_dt_ms` under 2; amplitude and frequency as generated. Commit.
- [ ] **Step 3:** Real pulse counter. Bench check by hand with the encoder on the desk: turn the shaft exactly one turn between two marks, ten times each way. Pass: 8000 counts within 2 each time (or 4 times the line count of the encoder fitted); the count returns to zero within 2 after ten turns out and back. Commit.
- [ ] **Step 4:** Review Focus checks, each done by hand and ticked in the README's commissioning list: card removed (Start refused, message shown); run to 180 s (`truncated=1`); phone leaves the network for 20 s during a recording (recording completes); power cycle (next file number continues).
- [ ] **Step 5:** Count integrity with Wi-Fi busy: spin the shaft by hand at speed for 30 s while the page polls `/status` at 10 per second; return to the start mark. Pass: count within 2 of zero.

### Task 3: Delay test (page, exchange, analysis)

**Files:**
- Create: `pendulum_fixture/firmware/data/delay.html`; add to `web.cpp` the https server, the self-signed certificate and the secure WebSocket `/ts`
- Create: `encoder_delay_test.py`
- Test: `tests/test_encoder_delay_test.py`

**Interfaces:**
- Consumes: `read_esp32_csv` and `write_esp32_csv` (Task 1); `meta["t0_us"]` places the encoder samples on the board clock.
- The page downloads one JSON per swing:

```
{"version": 1, "phone_model": "...", "user_agent": "...", "encoder_file": "pf1204_003.csv",
 "motion": [[event_ts_ms, ax, ay, az, rot_beta_dps, rot_gamma_dps, rot_alpha_dps], ...],
 "handler_minus_event_ms": [...],
 "exchanges": [[t_send_ms, board_rx_us, board_tx_us, t_recv_ms], ...]}
```

  `event_ts_ms`, `t_send_ms` and `t_recv_ms` are on the page's `performance` timeline. The exchange runs at about 50 per second for the whole recording.
- Produces: `clock_offset(exchanges, span_ms=None) -> ClockFit`, mapping phone time to board time with an offset and a rate. Each exchange confines the offset to an interval; a linear programme over all of them gives the range still possible, and `bound_ms` is its half-width. (Revised after independent review, 2026-12-04; the first version used the 5% shortest round trips and `rtt_min_ms / 2`, which was not a true bound.)
- Produces: `delay_ms(phone_json, encoder_trace) -> DelayResult(delay_ms, bound_ms, lag_ms, clock, swing_axis, polarity, corr, n_cycles, flags)`. Positive delay means the phone's time stamps are late against the encoder. Lag is the per-lag-normalised cross-correlation of the phone's swing-axis rate against the encoder's rate, searched from -50 to 250 ms. Refuses: correlation under 0.9, a rival peak, phone and encoder starting to move more than 150 ms apart after the delay is applied.
- CLI: `python encoder_delay_test.py <phone.json> <encoder.csv> [--out report_dir]` prints one line per swing and writes `delay.csv`.

- [ ] **Step 1: Write the failing tests.** (As first planned; `tests/test_encoder_delay_test.py` is the current set, and its bound limit is 2.5 ms.) Synthetic swing: 0.9 Hz, 40 deg, decay time 8 s, encoder at 1 kHz, phone at 60 Hz with 1 ms time rounding.

```python
def test_recovers_known_delay_with_symmetric_jitter():
    # true delay 23 ms, clock offset 1 234 567 ms, round trips 3 ms + exponential jitter (mean 4 ms) each way
    r = delay_ms(phone, enc)
    assert abs(r.delay_ms - 23) < 1.0 and r.bound_ms <= 2.0

def test_bound_covers_the_error_with_asymmetric_path():
    # downlink always 3 ms slower than uplink
    assert abs(r.delay_ms - 23) <= r.bound_ms + 1.0

def test_clock_drift_is_fitted():
    # phone clock 80 ppm fast over 60 s -> drift_ppm within 10 of 80, delay still within 1 ms

def test_fewer_than_50_exchanges_is_refused(): ...
def test_reports_bound_when_every_exchange_is_slow():
    # shortest round trip 40 ms -> bound_ms == 20, delay still returned
def test_handler_minus_event_spread_over_5_ms_is_flagged(): ...
```

- [ ] **Step 2:** Run `pytest tests/test_encoder_delay_test.py -v`. Expected: FAIL, module not found.
- [ ] **Step 3:** Implement `encoder_delay_test.py`.
- [ ] **Step 4:** Run the tests. Expected: PASS. Commit `feat(fixture): phone delay test against the encoder clock`.
- [ ] **Step 5:** Firmware: https, secure WebSocket and `delay.html` (Start begins the board recording, the motion log and the exchange together; Stop ends all three and downloads the JSON). Commit.
- [ ] **Step 6 (owner):** one real swing by hand with the encoder on the desk and the phone taped to a ruler on the shaft. Pass: the script returns a delay with a bound; record both in the README. This is a function check, not a result.

### Task 4: Mechanical build (owner builds; an agent prepares the files)

**Files:**
- Create: `pendulum_fixture/BOM.md` (every bought part with a size, quantity and the open choice it depends on)
- Create: `pendulum_fixture/cad/` (source CAD and STL for: encoder bracket, phone cradle, angle peg plate, board case, cable clip, weight-carrier spacers)
- Create: `pendulum_fixture/ASSEMBLY.md` (ordered steps with the checks below)

**Fixed by the spec:** 20x20 extrusion arm, 0.50 m pivot to tip, radii marked every 0.05 m; 8 mm D-shaft; two KP08 pillow blocks on separate supports with an open gap for the arm; metal 8 mm flange hub; bellows or rigid coupler; travel of at least +/-75 deg; phone cradle locks at 0.10, 0.20, 0.30 and 0.40 m, takes a tether and has a screw-adjusted jaw; pegs at 20, 40 and 60 deg; frame holds 22 N.m without rocking.

- [ ] **Step 1:** Write `BOM.md`. Encoder bracket and coupler rows are marked "depends on encoder model". The owner approves the list before ordering.
- [ ] **Step 2:** Model and print the cradle and peg plate first (they do not depend on the encoder). Check the cradle on each test iPhone, with and without its case.
- [ ] **Step 3:** When the encoder is in hand: measure body, shaft and output type; model and print the bracket; choose the coupler; fill the wiring table.
- [ ] **Step 4:** Assemble. Checks, each written into `ASSEMBLY.md` with the measured value: pivot axis level (bubble or phone level; log the tilt); free travel at least +/-75 deg; paint line across hub and shaft; the frame does not move when the heaviest load is held horizontal; the bare arm, released from 40 deg, swings for at least 20 cycles (bearing drag is low).

### Task 5: Commissioning (owner at the fixture)

**Files:**
- Create: `docs/reports/<date>-encoder-fixture-commissioning.md` (aggregate results only)
- Local workbook under `Pendulastic_Mobile_App_Trial/pendulum_fixture/` with README, data and trial sheets

- [ ] **Step 1:** Encoder against a digital inclinometer with the arm clamped at 0, 30, 60 and 90 deg, three times each. Pass: within 0.3 deg (November plan, section 3.1). If it fails, stop: nothing is measured against an unverified reference.
- [ ] **Step 2:** Ten swings from 40 deg with no phone. Pass: `rest_drift_counts` within 1 on every file; `max_dt_ms` under 2; the hub paint line unbroken.
- [ ] **Step 3:** Tap resonance with the phone clamped at 0.30 m and the heaviest load fitted: the ring after a tap is above 15 Hz in the phone gyro (November plan, section 3.2).
- [ ] **Step 4:** Optional hinge check from the paper: fit `theta'' + c1*theta' + c2*sin(theta) = 0` to the Step 2 swings and report the residual. A residual that grows as the swing dies points at bearing stiction.
- [ ] **Step 5:** Run pilot P0 of the November plan (its section 6) with `"encoder": {"format": "esp32_csv", ...}` in `session.json`, through `encoder_pendulum_validation.py session`. Fix what breaks. The November plan's freeze of analysis and criteria happens here, before S1.
- [ ] **Step 6:** Delay test block: at least 10 swings at each of 20, 40 and 60 deg per iPhone. Report the median delay, its spread and the bound, per phone model.
- [ ] **Step 7:** Write the commissioning report and the workbook. Update `STATUS.md` section 1a.

## Order and dependencies

Task 0 first. Tasks 1 and 4 (steps 1 and 2) can start at once and need no hardware decision. Task 2 needs a board; its step 3 needs the encoder. Task 3 needs Tasks 1 and 2 and the outcome of S2. Task 5 needs everything.
