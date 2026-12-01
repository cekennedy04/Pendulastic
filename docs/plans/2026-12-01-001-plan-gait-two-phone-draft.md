# Plan (draft): gait analysis with two phones that talk to each other

Date: 2026-12-01. Branch: `gait-app`.
**This is a separate product from Pendulastic (owner, 2026-12-01).** It lives on the long-lived
`gait-app` branch, which is not merged into `main`. Pendulastic stays a pendulum-test app and
its work continues on `main` in parallel. Nothing on this branch changes Pendulastic's app,
Rust core or scorer.
**Supersedes:** none. This is the first plan for gait with two IMUs.
**Related:** `2026-08-21-001-feat-phone-imu-pendulum-app-plan.md` (the single-phone app this
would sit beside) and `2026-11-18-001-plan-free-pendulum-encoder-weight-validation.md` (the
tap-sync and bench conventions reused here).

Status: first design draft, revised the same day for the owner's decisions below. Nothing
here is built or measured. No app, Rust core, scorer or web app code changes with this plan.
**Sections 1, 2.3, 4 and 5 were written for the thigh + shank placement, before the owner
chose both shanks first. They are kept because they apply to the later knee-flexion stage;
read them with section 6's new order in mind.**

No clinical claim is made or planned. Every quantity below is a movement measurement to be
compared with OptiTrack, not a grade or a diagnosis.

How to read the labels:

- **[checked]** I opened the source on 2026-12-01 and it says this. Sources are in section 9.
- **[repo]** read from this repository.
- **[assumed]** / **[not verified]** my reasoning or memory. Not checked. Do not rely on it.

## Owner decisions (2026-12-01)

1. **Purpose:** use two phone IMUs to assess the quality of a person's gait.
2. **First placement: one phone on each shank,** just above the ankle on the outer side,
   strapped the same way on both legs. It gives the timing, variability and left-right
   asymmetry measures. Thigh + shank knee flexion is a later stage.
3. **The first human experiment for this product is walking.** Pendulastic remains solely
   the pendulum test; no two-phone pendulum stage is planned here.
4. **The two phones report together,** as one combined result. **Preferably with no
   server.** Whether a serverless link works on iPhone is not verified (section 3), so the
   linking test on real phones is moved to Stage 1. A relay is the fallback and needs the
   owner's separate yes.
5. **Phones:** iPhone and Android both.
6. **Who is measured first:** healthy controls. The owner confirms the approved protocol
   covers walking with phones on the legs before anyone outside the lab is recorded.

Still open:

- **Must pairing work with no internet?** Default: no; offline falls back to "record on each
  phone, merge afterwards".
- **Is a live result needed during the walk?** Default: no; the combined report appears after
  the recording.
- **Which walking task.** Default [assumed]: a straight fixed-distance walk such as the
  10-metre walk, so that walking speed comes from the distance and the timing. To be chosen
  with the supervisor.
- **Which measures the report shows, and their accuracy limits.** PROPOSED list in Stage 2.

## 1. Why a second phone

The 2026-12-01 comparison with OptiTrack (PR #143, open; not yet on `main`) reports that a
shank-mounted phone follows shank rotation to a median of 3.9 degrees, but reads about 7 degrees
off the optical knee angle, and that the offset rises with thigh motion [repo]. A phone on the
shank cannot see the thigh. A second phone on the thigh can.

The same report says its figures are agreement **after** each trial is shifted in time to its
best fit [repo]. A two-phone method cannot lean on that: the two phones must be aligned with
each other without help from the optical system. Section 4 is about that.

## 2. What two phone IMUs can and cannot give

### 2.1 Placement A: thigh + shank, same leg (later stage)

Gives:

- **Sagittal knee flexion angle** over time: shank rotation minus thigh rotation about the knee
  axis. From it, range of motion and peak flexion per stride.
- **Sagittal rotation of each segment** on its own.
- **Stride timing of that leg** from the shank gyro (stride time, cadence, stance and swing
  share). Event detection from shank gyros is established with dedicated sensors; see below.
- **A knee angle for the pendulum test** that accounts for thigh motion.

Placement: both phones on the lateral side of the leg, long axis along the segment, screen
out, strapped firmly; thigh phone on the lower half of the thigh, shank phone where the
pendulum test puts it now [assumed; to be piloted]. The method must not depend on exact
mounting (section 5).

### 2.2 Placement B: one phone on each shank (first, owner 2026-12-01)

Gives **bilateral timing**: step time, stride time, stance and swing on both sides, double
support, left-right symmetry, and stride-to-stride variability. No joint angle.

- Stride time, cadence, and stance and swing share **per leg need no shared clock**: each
  phone times its own leg.
- Step time, double support and left-right asymmetry of timing compare the two phones, so
  they need both on one clock (section 4). How tight is not derived here [assumed: tens of
  milliseconds matter for double support; to be set in Stage 0].
- It mainly uses each shank's forward-back rotation rate, so the exact angle of the phone on
  the leg matters less than for a joint angle [assumed; to be piloted].
- Placement: outer side of the shank just above the ankle, long axis along the leg, screen
  out, the same on both legs [assumed; to be piloted]. Where the pendulum test puts the phone
  is the starting point.
- Whether these measures separate good from poor gait in any group is a clinical question
  this plan does not answer and makes no claim about.

### 2.3 What the literature supports

- **Knee flexion from thigh and shank IMUs without magnetometers.** Seel, Raisch and Schauer
  (2014) find the joint axis in each sensor's frame from about ten seconds of arbitrary leg
  motion, then fuse gyro and accelerometer angles. Against optical capture: knee RMSE 0.71 deg
  on a prosthesis and 3.30 deg on the human leg. One subject, six trials, 60 Hz research IMUs.
  They attribute the fourfold gap mainly to skin and muscle motion [checked].
- **Axis from principal components.** McGrath, Fineman and Stirling (2018) take the knee axis
  from PCA of the relative angular velocity of thigh and shank IMUs. 15 subjects, Timed Up and
  Go, optical reference. Zero-mean RMSE 3.49 deg on simulated IMU data and 9.69 deg on measured
  IMU data; they name orientation estimation and mounting offsets as main error sources
  [checked]. This is close to what `flex_axis.rs` does for one phone [repo].
- **Gait events from leg gyroscopes.** Aminian et al. (2002) detect heel strike and toe-off
  from leg gyroscopes against foot pressure sensors. The abstract reports no significant
  toe-off error and a heel-strike delay of about 10 ms [checked: abstract only; full text,
  sensor placement and subject count not read].
- **Two phones for a joint angle.** Andersson et al. (2024), the method the old desktop server
  cites [repo], strapped phones to the torso and thigh at 100 Hz and took the hip angle as the
  difference of Euler angles. Its validation is a pendulum bench at about 10 degrees against
  OptiTrack. The paper does not say how the two phones were synchronised [checked].

What that does **not** establish:

- That **phones in a browser** reach these figures. The studies above use research IMUs or
  native sensor streams. The web app receives paired events at about 60 Hz [repo:
  `docs/reports/2026-11-25-corpus-replay-clock.md`; not re-measured]. The W3C specification
  lets the browser pick the rate and limits precision to 0.1 deg/s and 0.1 m/s^2 [checked].
- That a phone stays put on a thigh during walking. A phone is much heavier and larger than a
  research IMU [assumed]. Expect more soft-tissue motion than Seel et al. saw, worst at heel
  strike. This is the main technical risk.
- That gait events can be found in a phone's shank gyro at 60 Hz. Likely, not shown
  [not verified].

### 2.4 What two phones cannot give

- **Knee abduction and rotation, or any angle that needs heading.** The app's fusion uses no
  magnetometer by design [repo: `lib.rs`], so each phone's heading is arbitrary and drifts on
  its own. Only angles about a roughly horizontal axis are observable.
- **Hip and ankle angles** (a third and fourth segment are needed), and both knees at once.
- **Stride length and walking speed** to a known accuracy. Aminian et al. estimate them with a
  leg model [checked: abstract]; whether that holds for phones is unknown [not verified].
- **An anatomical zero.** The angle is relative to a calibration pose (standing straight is
  taken as zero). A person who cannot straighten the knee reads offset by that amount.
- **Forces, moments, foot clearance, balance.**

## 3. How the two phones talk to each other

### 3.1 Options

| Option | iOS Safari | Android Chrome | Needs | Offline |
|---|---|---|---|---|
| A. Record separately, merge after | Works: it is today's capture, twice | Works | A shared sync motion; files moved to one place by the existing share export | Fully |
| B. WebSocket through a small relay | Supported [not re-checked] | Supported [not re-checked] | A server both phones can reach over TLS | Only with a server on the local network |
| C. WebRTC data channel, phone to phone | `RTCDataChannel` since Safari 11 [checked] | Since Chrome 24 [checked] | Signalling to set up the link; a network that lets the phones reach each other | Only if signalling is done without a server |
| D. Web Bluetooth | **Not supported** [checked] | Since Chrome 56 [checked] | Not usable, see below | - |

Notes:

- **A is not really "talking".** It is the fallback that always works, and the right way to
  run the first experiments, because it needs no new networking.
- **B, relay.** Simple and the same on both platforms. The app is served over HTTPS, so a relay
  on a lab laptop would need a trusted TLS certificate; a plain `ws://` address on the local
  network is expected to be blocked as mixed content [not verified for WebSocket: the MDN page
  I opened covers fetch and images, and gives no exemption for local IP addresses]. A hosted
  relay needs internet in the room. The app is deployed as static files on Vercel [repo];
  whether that host can hold a WebSocket open is [not verified]. Assume a separate small host.
- **C, WebRTC.** The data then flows directly between phones, but the link still has to be
  set up by exchanging two text blobs (offer and answer). Online, the relay from B does that.
  Offline, the phones could show and scan QR codes [assumed; untried]. On a local network the
  phones advertise themselves by mDNS names, which resolve only on the same network and need
  the network to pass multicast [checked: WebKit bug and IETF draft titles and summaries from
  2018 to 2022; current iOS behaviour not verified]. Older Safari withheld local addresses
  unless camera or microphone access was granted (2017 bug report; current state
  [not verified]). Institutional Wi-Fi often isolates clients [assumed]; one phone's hotspot
  is the likely workaround [untried]. **This is the least certain item in the plan and needs a
  spike on the real phones before anything is built on it.**
- **D, Web Bluetooth.** MDN's compatibility data marks Safari as unsupported, and iOS browsers
  follow Safari [checked]. The API connects a page to a remote peripheral; MDN describes no way
  for a page to act as the peripheral [checked: MDN; the specification itself not opened]. So
  two browsers cannot connect to each other with it, even on two Android phones. Ruled out.
- **Motion access** on iOS needs `DeviceMotionEvent.requestPermission()` from a tap (Safari
  14.5+ in MDN's data), and the events need a secure context [checked]. The app already
  handles this [repo: `capture.js`]. Each phone asks separately.
- Whether WebRTC behaves the same in an **installed** iOS web app as in a Safari tab is
  [not verified].

### 3.2 Recommended design

**Each phone always records its own raw samples locally, exactly as the app does now. The link
carries control only.** A dropped link then never loses data, and option A is always available
as the fallback.

- Roles: one phone is the **controller** (the operator holds or watches it before strapping),
  the other the **follower**. Each is told its segment (thigh or shank; left or right).
- The link carries: pairing, role assignment, start and stop, a time exchange (section 4),
  recording status ("still recording, n samples"), and at the end the follower's raw log sent
  to the controller for merging. Optionally a low-rate live preview later.
- Stage order for the link: none (A) for Stages 0 to 2; then a spike comparing B and C on the
  real phones; default C with a hosted signalling relay if the spike passes, else B.
- Offline: record separately and merge afterwards. Pairing is an online convenience.

## 4. Clock synchronisation

### 4.1 How accurate it must be

If the thigh stream is late by `dt`, the knee angle is wrong by about the thigh's angular rate
times `dt`. For bilateral timing, a clock error adds directly to step time and double support.

| Use | Rate of the slower-aligned segment | Sync for 1 deg (or stated) error |
|---|---|---|
| Pendulum test, thigh correction | tens of deg/s [assumed; the thigh moves a median 14 deg per swing, repo] | about 20 ms |
| Walking, knee angle | up to about 300 deg/s [assumed; one unrefereed source gives a 314 deg/s knee peak] | about 3 ms |
| Bilateral timing | - | 5 ms target, so that sync is not worse than the roughly 10 ms event detection in Aminian et al. [checked: abstract] |

At 60 Hz the samples are 16.7 ms apart. A 3 ms target therefore needs both streams resampled
onto a common grid by interpolation, not matched sample to sample. This is the main reason to
start with the pendulum test.

Two phone clocks also drift apart. A difference of tens of parts per million [assumed] is a few
milliseconds per minute. One sync point per recording is not enough for walking.

### 4.2 How to get it: both methods, for different jobs

**A shared motion is the measurement of record.** Before strapping, hold the two phones
together as one block and rotate them back and forth a few times; do it again at the end.

- Two bodies moving as one have the same angular speed whatever their orientation. The
  magnitude of the gyro vector is therefore the same signal on both phones, with no alignment
  needed. Cross-correlating it gives the clock offset, and a smooth rotation can be located to
  a fraction of a sample [assumed; to be measured in Stage 0].
- Start and end together give offset and drift (a straight line through two points).
- A tap is an impulse, and at 60 Hz it can fall between samples. Use rotation as the primary
  motion; keep a tap as a visible marker only.
- It measures the whole chain, sensor to timestamp. A network exchange cannot: it aligns the
  two JavaScript clocks, not the delay between a physical sample and its event, and that delay
  may differ between phone models [not verified].
- Sync motions stay outside the analysed window, as in the free-pendulum plan [repo].

**A network time exchange is the convenience.** Once the phones are linked, the controller
sends pings and the follower echoes them with its own time (the four-timestamp exchange NTP
uses); the lowest round trips give the offset.

- It lets the app start both phones together, pair the right recordings, and warn when the
  shared-motion offset and the network offset disagree.
- Expected accuracy is a few milliseconds on a local link [not verified]. Browser timers are
  coarsened to 100 microseconds, or 5 with cross-origin isolation [checked: MDN], which is
  not the limit here.
- The app stamps samples with `event.timeStamp` [repo], which counts from each page's own
  start [checked: MDN]. The exchange must use the same clock, not wall time.

Fallback when the phones are already strapped on: a still stand, then one firm stamp or small
jump. Coarser [assumed]; acceptable for the pendulum test, not for walking.

## 5. Sensor-to-segment alignment and the joint angle

### 5.1 The maths

Each phone runs its own orientation filter and gives a quaternion `q_i(t)`, `i` being thigh
(`t`) or shank (`s`). The headings of the two are unrelated, so the two quaternions are never
compared directly. The steps:

1. **Knee axis in each phone's own frame**, unit vectors `j_t` and `j_s`. From a calibration
   movement in the sagittal plane, as the dominant direction of that phone's gyro vectors
   (what `flex_axis.rs` does today for the shank). Check it later against Seel's two-sensor
   constraint, which needs no special movement: for a hinge, `|w_t x j_t| = |w_s x j_s|` at
   every instant [checked].
2. **Same sense for both axes.** `j` and `-j` are both valid, so the two must be made to point
   the same anatomical way (say, laterally). Fix it by a mounting rule (both screens out) and
   confirm it from data: flexing the knee with the thigh still must read positive.
3. **Zero pose.** Stand still and straight for two seconds at a common instant `t0`. The
   existing stillness test applies.
4. **Rotation of each segment about its axis since `t0`.** Take the rotation from `q_i(t0)` to
   `q_i(t)` in the phone's frame, write it as an angle `a` about a unit vector `u`, and
   project: `psi_i(t) = a * dot(u, j_i)`. Signed.
5. **Knee flexion:** `theta(t) = psi_s(t) - psi_t(t)`, on the common clock from section 4.

An equivalent form avoids the quaternion history: the rate of knee flexion is
`dot(w_s, j_s) - dot(w_t, j_t)` [checked: Seel et al.]; integrate it, and correct its drift
with each segment's tilt from gravity. Use it as a cross-check.

Limits of this maths:

- **The knee is treated as a hinge.** Seel et al. note the neglected rotations can reach about
  8 degrees [checked].
- **The axis must not be near vertical**, or gravity says nothing about the angle. Fine for
  walking and the seated pendulum test; not for side-lying.
- **Drift during walking.** The filter skips its accelerometer correction during rotation and
  impacts [repo: `ahrs.rs`], so over a walking bout each phone mostly integrates its gyro, and
  the two drift independently. Whether the correction re-engages in stance is [not verified].
  Mitigations to test: a still stand at both ends, short bouts, and Seel's accelerometer
  angle.
- **A walking calibration movement** has not been chosen. Candidates: a few seated knee swings
  (gives `j_s`) plus standing hip swings (gives `j_t`), or Seel's arbitrary motion for both.

### 5.2 What carries over from the Rust core

Read from `mobile-imu-core/src/` and `webapp/src/` on `main` [repo]:

| Part | Carries over? |
|---|---|
| `ahrs.rs` (Madgwick filter, gravity seed, quaternion helpers) | Yes, one instance per phone, unchanged |
| `flex_axis.rs` (axis from the gyro second moment; lateral motion) | Yes for step 1, per phone. The thigh has not been tried |
| `stillness.rs`, `calibration.rs` (still detection, gyro bias) | Yes, for the zero pose and bias |
| `resample.rs` (fixed tick grid) | Yes, for putting both streams on one grid after clock mapping |
| `export_jsonl.rs` | Yes. Each line already has a `role` field, always `"distal"` today; a thigh phone would be `"proximal"`. A recording-level sync record is new |
| `signal.rs` | Probably (filters); not read in detail |
| `session.rs`, `replay.rs`, `scoring.rs`, `pt_score.rs`, `goniometry.rs` | No. Release detection and pendulum parameters. Gait must not touch them |
| `capture.js`, `worker.js`, `db.js`, `export.js`, `sw.js`, research raw recording | Yes: permission, sampling, storage, file export and offline shell are per phone and already work |

Three things are new: a **signed** segment angle (the pendulum path reports an unsigned swing
[repo: `flex_axis.rs` doc]; that path stays as it is), the two-stream merge with clock mapping,
and stride segmentation. They would be a new module beside the pendulum code, prototyped in
Python first and ported with parity fixtures, as the scorer was. Any change under
`mobile-imu-core/src/` changes `BUILD_ID` and needs a restamp (`CLAUDE.md`).

The old desktop server (`pendulastic_imu_server.py`) already took a proximal and a distal phone
and subtracted Euler angles [repo]. It is not a base to build on: it compares headings, and the
corpus holds no two-phone recording to test it with (`imu_absolute_vs_knee.py` header) [repo].

## 6. Staged build order (revised for the owner's decisions)

Each stage has a question, a way to validate it, and a stop rule. Limits marked **PROPOSED**
are placeholders for the owner and supervisor to set.

**Stage 0. Two phones as one block (smallest first experiment; no new app code).**
Tape two phones rigidly together, one iPhone and one Android if possible. On each, use the
Pendulastic app's research raw recording as it is. Rotate the block, rest, swing it by hand
for a minute, rest, rotate again. Export both logs; analyse offline in Python.

- Question: can two browser recordings be put on one clock, and do two phones agree on a
  rotation when they are known to move as one?
- Validation: (a) the clock line fitted from the start motion alone predicts the end motion's
  offset, PROPOSED within 5 ms; (b) the angle between the two phones, which is truly zero,
  PROPOSED under 1 deg RMS over the swing; (c) sample rate and timestamp gaps per phone.
- If (a) fails, left-right timing comparisons are out of reach in a browser and only the
  per-leg measures remain.
- Cost: an afternoon and one analysis script. No server, no people, no OptiTrack.

**Stage 1. Linking spike on real phones (moved up).** On an iPhone and an Android phone, try
to pair with no server: a WebRTC data channel set up by scanning a code shown on the other
phone. Try it in the browser and as an installed web app, on Wi-Fi, on a phone hotspot and
with no network. Section 3 marks this as not verified on iOS.

- Question: can the two phones exchange start, stop and their records with no server?
- Validation: the link comes up on every pairing tried; one phone receives the other's
  record and shows both; a deliberately dropped link loses no samples (each phone keeps its
  own record).
- Stop rule: if serverless pairing does not work on iPhone, stop and bring the owner the
  two fallbacks: a small relay for pairing and control only, or record on each phone and
  combine by transferring a file. Neither is built without the owner's yes.

**Stage 2. Walking, both shanks, lab members then healthy controls.** Straight walks through
the OptiTrack volume with the sync motion at both ends. Recorded on each phone, combined
afterwards.

- Question: do two shank phones give stride timing and its left-right comparison?
- PROPOSED measures: cadence; stride time and its variability per leg; stance and swing
  share per leg; step time and its left-right asymmetry; double support.
- Validation: each measure against the same measure from OptiTrack foot or shank markers,
  per stride and per person, with the phones aligned to each other by their own sync only.
  Walking speed, if reported, is distance over time from the walking task, checked with a
  stopwatch.
- Stop rule: if a phone visibly slips or bounces on the leg, fix the mount before analysing.
- Who: lab members first; healthy controls once the owner confirms the protocol covers it.

**Stage 3. The gait app.** A separate app on this branch that reuses the sensor capture and
orientation code: pairing screen, common start and stop, the combined report on one phone,
export. Needs its own plan, a Rust port of the Stage 2 analysis with fixtures, and no deploy
without the owner's yes. Where it is hosted and what it is called are not decided.

**Stage 4 (later). Knee flexion from thigh + shank.** Sections 1, 2.1, 4 and 5. A hinge on
the bench first, then walking, against OptiTrack. It needs tighter sync and sensor-to-segment
alignment than Stages 0 to 3.

## 7. Risks

- **Thigh mounting.** Most likely to limit accuracy; see 2.3.
- **Browser timing.** Unknown event latency and jitter per phone model. Stage 0 measures it.
- **Linking on iOS.** See 3.1, option C. Contained by the "control only" design.
- **Scope creep into the pendulum app.** The gait code must not change pendulum scoring, and
  nothing from this branch is merged into `main` without its own decision.
- **A shared core on a diverging branch.** `gait-app` was cut from `main` and will fall
  behind it. How the two products share the sensor core (merge `main` in regularly, or split
  the core out) is not decided.
- **Phone size and mass on the lower shank** may change how the leg swings or how the strap
  holds [assumed; to be piloted].

## 8. Not in this plan

Any MAS or severity statement; spasticity measures during gait; magnetometer use; a native
app; foot or pelvis sensors; a third phone; participant sessions.

## 9. Sources opened on 2026-12-01

Literature:

- Seel T, Raisch J, Schauer T. IMU-based joint angle measurement for gait analysis. Sensors
  2014;14(4):6891-6909. Full text read: `pmc.ncbi.nlm.nih.gov/articles/PMC4029684`. Note: the
  abstract says "about 3 deg" and "about 1 deg"; the table averages are 3.30 and 1.62 deg on
  the human leg.
- McGrath T, Fineman R, Stirling L. An auto-calibrating knee flexion-extension axis estimator
  using principal component analysis with inertial sensors. Sensors 2018;18(6):1882 (erratum
  2019;19(7):1504). Full text read: `pmc.ncbi.nlm.nih.gov/articles/PMC6021833`.
- Aminian K, Najafi B, Bula C, Leyvraz P-F, Robert P. Spatio-temporal parameters of gait
  measured by an ambulatory system using miniature gyroscopes. J Biomech 2002;35(5):689-699.
  **Abstract only**: `infoscience.epfl.ch/record/97062`.
- Andersson et al. Smartphone IMU sensors for human identification through hip joint angle
  analysis. Sensors 2024;24(15):4769. First 100,000 characters of `mdpi.com/1424-8220/24/15/4769`
  read; author list not transcribed.

Browser support (MDN browser-compat-data, `main` branch, raw JSON): `api/RTCDataChannel.json`,
`api/Bluetooth.json`, `api/DeviceMotionEvent.json`. MDN pages: Web Bluetooth API,
`Performance.now()`, Mixed content. W3C: Device Orientation and Motion
(`w3.org/TR/orientation-event`, first 100,000 characters).

Search summaries only, pages not opened: WebKit bugs 101034 (Web Bluetooth), 174500, 176921,
189503 and the IETF mDNS ICE candidates draft; a 1998 student gait page for the 314 deg/s
figure.

Not checked at all: WebSocket support tables; WebRTC inside an installed iOS web app; current
iOS handling of local ICE candidates; QR-code signalling; hotspot behaviour; phone clock drift;
sensor-to-event latency; phone mass against research IMUs; thigh angular rates in walking and
in the pendulum test; gait event detection from a phone at 60 Hz.
