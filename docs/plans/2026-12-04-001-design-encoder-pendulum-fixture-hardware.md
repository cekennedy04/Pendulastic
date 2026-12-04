# Design: hardware for the free-pendulum encoder fixture (3D-printed parts, ESP32 logger, delay measurement)

Date: 2026-12-04. Status: **design for owner approval. Nothing is built, ordered or measured.**

**Extends:** `2026-11-18-001-plan-free-pendulum-encoder-weight-validation.md` (the test plan:
conditions, sessions, measures, acceptance criteria, data handling). That plan left the encoder,
its logging and the fixture build as **TO FILL**. This document fills them. Where the two
disagree, section 9 lists the difference and which one stands.
**Does not supersede anything.**

## 1. Intent

The owner wants a vertical-plane, pendulum-like validation of the phone, with an encoder at the
hinge as the reference, built simply: a 3D printer, a low-cost encoder and an Arduino-type
board. The starting paper is Choi, Jang and Kim (2010), "Calibration of Inertial Measurement
Units Using Pendulum Motion", Int. J. Aeronaut. Space Sci. 11(3):234-239: a rigid pendulum, the
IMU at the bob, an angle sensor at the hinge, no motor.

Why: the motor bench swings in a horizontal plane, so gravity gives the accelerometer nothing
and only the raw gyro could be graded there (0.58 deg). The supervisor's first step
(2026-11-18) is the phone against an encoder on a fixture where the phone is off the axis.

## 2. Goals, non-goals, anti-goals

Goals
- A fixture that meets section 3 of the November plan and can be built with a 3D printer,
  bought bearings and aluminium extrusion.
- An encoder log the merged analysis (`encoder_pendulum_validation.py`) can read, with a time
  stamp on every sample.
- A measurement of the phone's delay (owner, 2026-12-04), which the November plan could not
  give: its fitted lag absorbs any constant delay.

Non-goals
- No change to the Pendulastic app and no redeploy (owner, 2026-12-04).
- No calibration of the phone's sensor coefficients. The paper's regression is not used.
- No MAS, severity or clinical statement.

Anti-goals
- A reference that is not clearly better than the phone.
- A hinge in which the arm can slip on the shaft the encoder reads.
- Anything that disturbs the app's capture (a tap before release trips its release gate).

## 3. Constraints found

- The app is an installed iOS Safari web app on https. Safari on iPhone gives web apps no
  Bluetooth or USB, and a secure page may not open a plain connection to a local device.
- The app stamps samples with `event.timeStamp` (`webapp/src/capture.js`), which is time since
  that page started. The export holds no wall-clock anchor for it: the only wall-clock value
  per trial is `Date.now()` when the trial is saved (`webapp/src/session-store.js`). **So an
  app trial cannot be placed on another device's clock to millisecond accuracy without an app
  change.** This shapes section 6.
- iOS gives motion-sensor access only to pages in a secure context.
- The November plan loads the arm with up to 6 kg at 0.38 m (about 22 N.m at the pivot held
  horizontal). Printed plastic must not carry that load.
- Budget encoders output 5 V; ESP32 inputs are 3.3 V.
- Published builds read for this design (inverted-pendulum kits, Penduino, a magnet-damped
  teaching pendulum, IMU-against-encoder studies) give no bearing-supported hinge, no set-angle
  release and no timing-error figure. Penduino reports missed counts when counting in software.

## 4. Approaches

Reading the encoder
- A. Optical incremental encoder into a microcontroller, logged by the board. **Chosen** (owner).
- B. Encoder into the lab's LabVIEW logger. Reuses the `.bin` reader but ties the fixture to the
  old offline rig PC.
- C. Magnetic chip encoder. Cheapest; linearity errors of up to about 1 deg unless calibrated,
  so not clearly better than the phone.

Tying the board to the phone's clock
- 1. Inside the app over a secure link. Needs a new app screen and a redeploy. Rejected by the
  owner: no app change.
- 2. A page served by the board, opened in Safari on the same phone. **Chosen** (owner).
- 3. A laptop in the middle. Kept as the fallback if the board cannot serve a secure page.

## 5. Mechanical design

Bought metal carries the load; printed parts only locate things.

| Part | Choice | Notes |
|---|---|---|
| Frame | 20x40 mm aluminium extrusion upright on a base plate, held to a bench with two G-clamps; or the pivot bracket clamped at the bench edge so the arm hangs beside it | Must not rock with 6 kg held horizontal. Builder's choice of the two. |
| Shaft | 8 mm D-profile shaft, or unhardened 8 mm rod with a filed flat (hardened linear rod will not file) | 130 N at 50 mm bearing spacing gives about 32 MPa bending: ample. |
| Bearings | Two 8 mm pillow-block bearings (KP08 type) on two separate supports with an open gap between them, so the arm swings through the gap; or both bearings on one side with the arm outboard. The shaft centre of a KP08 is only about 15 mm above its mounting face, so the arm must not swing over that face. | Not printed blocks. The gap layout is chosen: this build is the pendulum only, no leg phantom (owner, 2026-12-04). |
| Arm | 20x20 mm extrusion, 0.50 m pivot to tip, radii marked every 0.05 m | As the November plan, section 3.2. |
| Arm-to-shaft hub | Metal 8 mm flange hub with set screws on the flat, bolted to the arm | The encoder reads the shaft, so any hub slip is a reference error. Mark hub and shaft with a paint line to show slip. |
| Encoder coupling | Bellows or rigid coupler (no jaw coupler: backlash), 8 mm to the encoder shaft size (6 mm assumed), on the shaft end outside one bearing | The encoder's own bearing carries no load. November plan, section 3.1. |
| Encoder | Optical incremental, **2000 lines or more** (8000 counts per turn, 0.045 deg), A/B and index, 5 V | The November plan requires 0.05 deg or finer. See section 9. |
| Travel | At least +/-75 deg clear | November plan. |

Printed parts (PLA or PETG): encoder bracket; rigid phone cradle with a screw-adjusted jaw (several iPhone models, with or without a case;
model and case logged per session) that locks at 0.10, 0.20, 0.30 and 0.40 m and takes a
tether; angle plate with pegs at 20, 40 and 60 deg; board case and cable
clip; spacers for the weight carrier (the plates sit on a steel bolt through a T-nut, not on
plastic). The bracket and coupler are the only parts that depend on the encoder model.

Optional, not in the first build: a magnet on the arm tip passing an aluminium or copper plate
on a screw adjuster, for repeatable extra damping. The November plan says the swing need not
resemble a leg and asks only for "light friction" if most swings run past 60 s. Keep any magnet
at least 0.15 m from the phone.

## 6. Electronics, firmware and timing

Board: an ESP32-S3 development board with PSRAM (Wi-Fi built in, hardware pulse counter).
Programmed from the Arduino software. A Teensy 4.0 on USB is the board for fallback 3.

Wiring: encoder powered from the board's 5 V pin. Before connecting A, B and Z, measure the
output type. Open-collector outputs take pull-ups to 3.3 V and connect directly; push-pull 5 V
outputs go through a level shifter.

Counting and logging
- Quadrature on all four edges in the hardware pulse counter, with its glitch filter. No
  software counting.
- A hardware timer at 1 kHz stores `(board time in microseconds, count)` into a memory buffer
  sized for 180 s (hold, a swing of up to 60 s, the still period, the end tap and two app
  switches on the phone). Raw counts are stored; degrees are computed in analysis.
- Zero: set with the arm hanging at rest at the start of a session, by a button on the page.
  The count with the arm back at rest is logged at the end of every recording; a change of
  more than one count from the zero means lost counts or a slipped hub. The index pulse, if it
  falls inside the swing, is read on an interrupt as a second check, good to about one count.
- Each recording is written to a microSD card on the board as `pf<MMDD>_NNN.csv`: a header
  (firmware version, counts per turn, zero count, rest count at the end, clock-exchange
  results) then `t_us,count`. A session of 30 swings is tens of megabytes as text, which is more
  than the board's own flash holds.

Reaching the board: it runs its own Wi-Fi network and serves a small page. The phone or a laptop
joins that network. The page has: Zero, Start, Stop, a live angle readout, the list of
recordings to download, and the clock exchange.

Two timing products, kept separate

1. **Trials captured in the app** (all sessions in the November plan). Unchanged from that plan:
   aligned to the encoder by cross-correlation, clock-rate regression and the end tap. The
   operator starts the board recording from the page, switches to the app, captures, and
   switches back to stop. These give tracking accuracy. They cannot give true delay (section 3).
2. **Delay test** (new, a short separate block). A page served by the board over https with a
   self-signed certificate (accepted once in Safari) records the phone's motion sensor with
   `event.timeStamp` exactly as the app does, and in the same page exchanges time stamps with
   the board about 100 times before and after each swing, on one kept-open connection. The
   board stamps the time it receives each request and the time it sends each reply, so its own
   handling time is removed. Each exchange confines the clock offset to an interval (a request
   cannot arrive before it is sent, a reply cannot be received before it is sent); the offset
   and clock rate are fitted through all of them. The page also logs `performance.now() - event.timeStamp` in the motion handler,
   to show the two share one timeline; the phone stays awake and the page in front throughout.
   **Accuracy (owner, 2026-12-04: as accurate as possible).** The half-width of the clock
   offsets that every exchange still allows is reported with every delay figure as its bound
   (revised after independent review, 2026-12-04: "half the shortest round trip" was not a
   true bound for the first estimator). To make it small: the phone is joined to the board's own network (one radio
   hop); the exchange runs on a WebSocket at about 50 per second for the whole recording, which
   also keeps the phone's radio from sleeping; several hundred exchanges are taken. The target is a bound of +/-2 ms or better (about
   +/-2.5 ms in simulation with a 1 ms allowance for time-stamp rounding); the measured bound is what is
   reported, whatever it is. Browser clocks are rounded to 1 ms, which averages out over a
   swing. Optional cross-check by a second physical route: the board sounds a click at a time it
   records and the page records the phone's microphone. Agreement between the two routes is the
   evidence against a hidden bias; it is added only if the bound alone is not accepted.
   - What it measures: the delay of the phone's motion sensor as a browser page receives it,
     the same interface the app uses. It is not measured inside the installed app.
   - To measure inside the app later, the export would need one added field (the page's start
     time on the wall clock). That is an app change and is not part of this design.

Checks before the design is fixed (throwaway, one evening each)
- S1. The installed app captures and saves a trial while the phone is joined to a Wi-Fi network
  with no internet, on each iPhone to be tested.
- S2. An ESP32-S3 serves an https page that Safari accepts and that receives motion events;
  repeated clock exchanges agree to within 3 ms, and `performance.now() - event.timeStamp`
  stays constant. If S2 fails, use fallback 3: the existing
  `pendulastic_phone_server.py` serves the page from a laptop and the board logs over USB.

### 6a. Hardware on hand (owner, 2026-12-04, from photos)

This replaces the ESP32-S3 for the pilot. Nothing here has been powered or measured yet.

- **Encoder:** Orange 3806-OPTI-600-AB-OC. 600 pulses per turn (2,400 counts, 0.15 deg per
  step), channels A and B only (no index), open-collector outputs. Label: red VCC, black GND,
  green A, white B, shield earth. A metal flange hub is already on its shaft. Pilot only: the
  November plan asks for 0.05 deg or better. Supply voltage and shaft diameter are not
  confirmed (a sibling Orange model lists 5 to 24 V and 6 mm).
- **Microcontroller:** Teensy 4.0 (chip marked MIMXRT1062), soldered to a lab-made carrier
  board. Its pins must never see 5 V. Power the encoder from the 5 V pin and pull A and B up
  to the 3.3 V pin (about 2.2 to 4.7 kilohm), on two pins the hardware quadrature counter
  supports.
- **Carrier board:** carries a Mean Well MDD02L-05 isolated 5 V converter and an empty
  radio footprint. Not used: an isolated supply has its own ground, and open-collector
  outputs need the encoder and the Teensy to share one. The encoder is wired to the Teensy
  pin holes directly.
- **Consequences:** no Wi-Fi and no SD card. The Teensy streams `(t_us, count)` at 1 kHz
  over USB to a laptop, which writes the same file format. For the delay test the laptop
  serves the page and relays the timestamp exchange (the fallback in section 6); USB adds
  timing jitter to the bound, size not yet measured. An ESP32-S3 is bought only if that
  bound proves too loose.

## 7. Analysis

- Add an encoder format to `encoder_pendulum_validation.read_encoder` for the board's CSV
  (counts, per-sample time). The `.bin` path is untouched. Tests on synthetic files.
- A small script for the delay test (lag minus offset, with the exchange statistics).
- Optional hinge check from the paper: fit `theta'' + c1*theta' + c2*sin(theta) = 0` to each
  encoder swing; a poor fit points at bearing stiction or a loose hub.
- Encoder against a digital inclinometer at 0, 30, 60 and 90 deg before the first session
  (November plan, within 0.3 deg), and the rest-count check in section 6.
- Per the owner's standing rule, results go into the local workbook with README, data and trial
  sheets.

## 8. Left to the builder

Frame layout; exact bought part numbers; print settings; CAD; page layout; buffer and file
details; whether the weight carrier is one bolt or two.

## 9. Differences from the November plan and from today's conversation

| Topic | November plan | Earlier today | Stands |
|---|---|---|---|
| Encoder reading | LabVIEW or a DAQ card, TO FILL | ESP32 board | ESP32 board (owner, 2026-12-04) |
| Resolution | 0.05 deg or finer | a 600-pulse encoder (0.15 deg) was assumed | 2000 lines or more. A 600-pulse encoder may be used for the pilot P0 only, labelled as such. Owner's encoder model is still unknown. |
| Hinge | "ball bearings" | printed hinge blocks | bought pillow blocks and metal hub, because of the 6 kg load |
| Sync tap | at the end, raw recordings only, never before a scored capture | a tap before each release | the November plan |
| Damping | not required; light friction if needed | magnet damper as standard | optional |
| Arm length | 0.50 m | 0.40 m | 0.50 m |
| Delay | not measurable (lag absorbs it) | wanted (owner) | the separate delay test in section 6 |
| Phones | one iPhone and one Android | - | several iPhones (owner, 2026-12-04). Android is not in this build's scope; the November plan's Android sessions are the owner's to keep or drop. |
| Leg phantom | Stage 2 on the same fixture | - | not on this build (owner, 2026-12-04) |
| File format | LabVIEW `.bin` preferred, CSV allowed | CSV | CSV with per-sample time, plus a new reader |

## 10. Open items for the owner

1. The encoder on hand: part number or pulses per turn, voltage, shaft diameter.
2. Whether measuring delay through a browser page (not inside the app) meets the supervisor's
   need.
3. Rough budget. Estimate, not quoted: board and card reader 20, encoder 25 to 40, bearings, shaft, hub and
   coupler 25, extrusion and fixings 40, in US dollars; weights not included.
