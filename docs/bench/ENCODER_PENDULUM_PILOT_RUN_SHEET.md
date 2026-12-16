# Encoder pendulum pilot: run sheet

Status 2026-12-08: written before any hardware has run. The laptop program and the phone page
are tested against a simulated encoder only. The board program (firmware 1.2.0) builds for the
boards listed below and its logic passes on a simulated board; it has never run on a real one.
The phone page has been run in a desktop browser only, never on a phone. Printed parts are
drafts. Correct this sheet as each step is first done for real.

Design: `docs/plans/2026-12-04-001-design-encoder-pendulum-fixture-hardware.md`.
Test plan: `docs/plans/2026-11-18-001-plan-free-pendulum-encoder-weight-validation.md`.

## What is on the bench

- Orange 3806-OPTI-600-AB-OC encoder (0.15 deg per count: pilot only).
- A small board, USB to the laptop. Any Arduino-compatible board works; the one on hand is
  believed to be a Teensy 4.0 on a lab-made carrier board (not yet confirmed over USB).
- Printed bracket and two-piece arm (`fixture_cad/`). The arm hangs on the encoder itself: phone
  only, no weights.
- The bracket sits on the table top at a corner, its lip against the front edge, held by one
  ordinary C-clamp over the SIDE edge, 60 mm back from the front (the printed circle), never the
  front edge: the arm hits it. Unclamped, it can tip off the table once the arm and phone are on.

## Boards

One program, `fixture_firmware/encoder_logger`, for all of them. It needs no extra libraries.

| Board | Name for `--board` | Sample rate | Signal level | Built here |
|---|---|---|---|---|
| Teensy 4.0 / 4.1 | `teensy40`, `teensy41` | 1000 Hz | 3.3 V only | yes |
| Arduino Uno, Nano | `uno`, `nano` | 500 Hz | 5 V | yes |
| Arduino Mega, Leonardo, Micro | `mega`, `leonardo`, `micro` | 500 Hz | 5 V | yes |
| Arduino Uno R4 Minima / WiFi | `unor4minima`, `unor4wifi` | 1000 Hz | 5 V | yes |
| ESP32, ESP8266, Raspberry Pi Pico, SAMD boards | `esp32`, `esp8266`, `pico`, or the arduino-cli name | 1000 Hz | 3.3 V only | by the repository's build check only |

"Built here" means the program compiles for that board on the owner's laptop. No board has
run it. The 8-bit boards send 500 samples a second because they cannot format 1000; joining
samples 2 ms apart with straight lines costs under 0.01 deg on the hardest swing planned.

On an Uno or Nano the encoder must be on pins 2 and 3 (the only two that can interrupt).

**Board clocks.** Teensy, Leonardo/Micro, ESP32, ESP8266 and Pico are timed by a crystal (within
0.01 %). Uno R3, Nano and Mega use a ceramic resonator (about 0.5 % off); Nano Every and Uno R4
use an internal oscillator (1 to 2 % off, and it moves with temperature). The delay test fits the
clock rate and stays valid up to 3 %; it flags `board_clock_off`. But every time in the encoder
file is the board's own, so a swing frequency or period read from a file made on one of those
boards is off by the same fraction. The hub measures the rate against the laptop for each
recording of 5 s or more, writes it in the file (`board_clock_ppm`) and warns above 0.1 %. Times
are never rescaled for you. For frequency work use a crystal board.

**Pin checks.** On Uno R4 and SAMD boards the program cannot tell whether a pin can interrupt, so a
wrong pin is accepted and simply never counts. The hub warns when the count never changes in a
recording.

## One-time setup

1. **Before plugging the encoder into a powered 3.3 V board**, measure the A and B lines with
   a meter, encoder powered, shaft still: anything above about 3.4 V means there are pull-ups
   to 5 V, which damages a 3.3 V board. (The board's own protection clamps the reading, so
   "about 3.3 V" is not proof; above 3.4 V is the warning.) Also measure the encoder's supply:
   it needs 5 V or more, and a USB port can give as little as 4.6 V.
2. USB data cable from the board to the laptop. Windows chimes when it sees the board.
3. Put the program on the board. This erases the program that is on it now; get the board
   owner's agreement first.
   `python encoder_fixture_hub.py --upload --board teensy40` (or the board's name from the table)
4. Find which pins the encoder is on, turning it by hand when asked, then set them. Boards
   with storage remember them; the hub says if this one does not.
   `python encoder_fixture_hub.py --find-pins`
   `python encoder_fixture_hub.py --set-pins A,B`
5. Start the hub and open the address it prints on the phone (same Wi-Fi; a campus network
   that blocks device-to-device traffic needs the laptop's hotspot instead). Accept the
   certificate warning once (iPhone: Show Details, then visit this website. Android: Advanced,
   then Proceed). Use the phone's standard browser: Safari on iPhone, Chrome on Android.
   `python encoder_fixture_hub.py`

## What the board reports with every recording

- **Missed samples:** the board skipped readings because it was held up. The stream has holes;
  a hole over 5 ms makes the file unreadable.
- **Invalid transitions:** both encoder channels changed between two looks, so an edge was
  lost or noise got in. The angle is then uncertain by 0.3 deg per event. The page shows a
  warning, and angle analysis refuses the file. This encoder has no once-per-turn mark, so
  this counter and the return-to-zero check are the only two defences against a slipped count.

- **Damaged lines:** lines that failed their check sum between the board and the laptop and
  were dropped (boards whose USB goes through a serial chip: Uno, Nano, Mega, ESP32, ESP8266).
- **Board clock rate:** see "Board clocks" above.
- **Not reported:** if the board did not answer when asked for its counters, the file says
  `unknown` and angle analysis refuses it, the same as for a known signal error.

**Zero comes first.** Press Zero with the arm hanging at rest once after the hub starts, and
again whenever the page asks. The hub gives the board a new number with each Zero and the board
confirms it; the page says "the board confirmed it". After any restart (a brown-out, the reset
button, the hub opening the port) the board has forgotten that number, and the hub reads it
before and after every recording. So it refuses to start a recording until Zero is pressed, and
does not save a recording a restart fell inside. Zero is refused while a recording is running,
and while the arm is moving (it watches the count for half a second): let it hang still first.
Lost edges are counted from the Zero, not only during a recording: if any were lost while the
arm was being lifted, or between recordings, Start is refused until Zero is pressed again. At
Stop, an arm that has come to rest away from its Zero (by more than 0.5 deg) is warned about.

If the USB cable comes out, the page shows "not connected". Plug it back in, start the hub
again, and press Zero.

Every line the board sends, the header included, carries a check sum; a line that fails it is
dropped and counted, never used.

When no port is named the hub only listens to each USB serial device, and sends nothing to one
until it has seen the fixture's own lines coming from it.

A clean recording has 0 of each. If invalid transitions appear, fit two pull-up resistors
(2.2 to 4.7 kilohm, from A and from B to the board's logic voltage) and shorten the cable.

## Checks before the first real recording

- [ ] C-clamp snug, before the arm goes on: push the top of the bracket by hand. The plate may bend
      about 1 mm and spring back; the foot must not slide, lift or rock. Again after the first half
      hour, at the start of every session and every 10 swings. Press Zero again afterwards. Pencil
      line on the table along the foot. Swings with the bracket held by hand do not count.
- [ ] Arm hanging still: press Zero. The page reads 0.0 deg and stays there.
- [ ] Turn the arm exactly one full turn against a mark: the page reads 360.0 or -360.0 deg.
- [ ] Turn it back: the page returns to 0.0 deg (no lost counts).
- [ ] Record 20 swings: the saved file shows 0 missed samples and 0 invalid transitions, and
      the arm comes back to within 0.3 deg of 0.
- [ ] Time 20 swings with a stopwatch: the period from the file agrees (checks the board's clock).
- [ ] Note `board_clock_ppm` from a 30 s recording. Under 100 on a crystal board.
- [ ] Start the hub and press Start without Zero: it refuses and asks for Zero.
- [ ] Press the board's reset button (if it has one), then Start: it refuses and asks for Zero.
- [ ] Pull the USB cable: the page shows "not connected" and Start gives a plain message.
- [ ] Once, leave the hub running for 75 minutes and record a swing: time runs on through the
      board clock's 71.6 minute wrap.
- [ ] Hold the block still at about 40 deg: the page and an inclinometer laid on the arm agree.
- [ ] Every session, first swing: a 40 deg release (20 if the arm sits more than 6 mm out) left
      to ring down. Note how many seconds until the swings are under 10 deg. More than 20 % shorter than in the
      first session, or the shaft rough or ticking when turned slowly by hand: stop (the
      encoder's bearing carries the arm).
- [ ] Shortest round trip on the page: note it. It limits how tight the delay bound can be.
- [ ] `performance.now() - event.timeStamp` is not flagged (`timeline_spread`) on a test run.

## Delay test (page on the phone)

1. Phone in its mount, held firmly. Type the phone model and case on or off. Any phone with a
   gyroscope works; the page says so if the phone sends no rotation rate, sends motion too
   slowly, or its browser rounds the clock too coarsely to give a figure.
2. Enable motion. There is no release peg (removed 2026-12-08: a stop near the shaft multiplies
   any push about 8 times onto the encoder's bearing). With the page's live angle in view, hold
   the block by its sides and lift it to the target angle (within 2 deg), held still. 20 or 40
   deg; 40 only if the arm sits 6 mm or less in front of the bracket. No 60 deg on this rig: it
   bends the encoder's bearing past its rating (see the print guide).
3. Start. Wait two seconds. Open the hand and take it away below the arm; do not push. Do not
   touch the bench.
4. When the arm has stopped, Stop. The page shows the delay and the clock bound, or says why
   it refused. A recording that starts mid-swing is flagged `release_not_recorded`.
   Other flags to act on: `event_stamp_offset` (the browser's sensor stamps sit more than 5 ms
   from the page's clock; the delay may read short by that much), `event_time_not_page_clock`
   (the stamps were unusable, arrival times were used: the figure is listed but kept out of
   the per-model median), `negative_delay` (below zero by more than the bound: something is
   wrong, do not report it).
5. Five swings per phone and per release angle. Then the next phone.

Afterwards: `python encoder_fixture_hub.py --summarise` prints delay by phone model.

## App trial (tracking accuracy)

One recording on the hub page is enough: the hub saves the phone's raw motion as `pfMMDD_NNN_app.jsonl`,
in the app's own export format. Leave it running until the arm hangs still.

`python encoder_pendulum_validation.py trial --phone data/fixture_sessions/pfMMDD_NNN_app.jsonl --encoder data/fixture_sessions/pfMMDD_NNN.csv --encoder-format esp32_csv --encoder-fs 1000 --radius-m 0.30 --out report --plots`

This checks the app's calculations on the raw motion, not the app itself. To check the app itself,
record in it as well:

1. Open the hub page on the laptop, or on a second phone. Start.
2. Capture the swing in the Pendulastic app as usual and export it.
3. Stop on the hub page. Note the `pfMMDD_NNN` name next to the app export's name.
4. Tap the bench once at the END of the recording if a sync mark is wanted, never before
   release (it trips the app's release detector).
5. Analyse with `encoder_pendulum_validation.py trial --encoder-format esp32_csv`.

## Which filter follows the encoder best

`python imu_filter_comparison.py data/fixture_sessions --plots`

Runs the app's method and seven others on the same raw motion from every recording and scores each
against the encoder (`filter_report/filter_comparison.md`). For each swing: hold still two seconds,
release, and press Stop only once the arm hangs still. It names no filter from fewer than 6 swings or
from one day only, and never one that needs the end of the recording. It needs at least 2 swings on
each of two days, at least 2 from each release angle used, and one phone model (`--phone` picks one).
It names no filter if the first two swap places when the phone's timing is moved within its clock
uncertainty, or if the first beats the second on fewer than two thirds of the swings. Swings flagged
`negative_delay` or `event_time_not_page_clock`, and swings with a pause in the phone's motion of
more than six usual intervals (about 100 ms) during the swing, are not counted. Its "app" row is the
app's method on the reference analysis settings, not exactly what the phone shows live, and takes its
own zero a moment after the release, so compare it on the "offset removed" column.

During every recording keep the hub page in front on the phone and the phone unlocked (set its
auto-lock to Never). If the page is hidden even briefly the phone's motion stops: the hub keeps the
phone's raw file but gives it no delay figure and no app export. Start and Stop work from any open hub page. If the phone says
its recording could not be sent, do not reload: tap Save and copy the file into
`data/fixture_sessions`. Then `python encoder_delay_test.py <file>_phone.json <file>.csv` gives its delay and
`python fixture_phone_export.py <file>_phone.json` its app export. On an iPhone nothing stops a reload,
so do not touch the page until the result shows. Use one phone per recording: if a second page with
motion enabled sends a part too, it is kept as `<file>_phone_2.json` and the page says so; keep the
arm phone's as `<file>_phone.json` and delete the other.

What the browser gives is not what the app records: about 60 samples a second (the app: 100),
no magnetometer, and on an iPhone Apple's processed motion rather than the raw sensors.

## Files

`data/fixture_sessions/pfMMDD_NNN.csv` (encoder) and `pfMMDD_NNN_phone.json` (the phone's raw
motion, all the browser gives) and `pfMMDD_NNN_app.jsonl` (the same in the app's format).
`data/` is not tracked and is never deleted, also not when the USB copy is rebuilt. Copy it off the
stick after every session. No participant data is involved.

## Known limits of the pilot

- 0.15 deg encoder steps; the plan asks for 0.05 deg or better.
- The encoder's bearing carries the arm. No weights until the metal pivot is built.
- One fixed arm length, 390 mm from the shaft centre to the tip (two printed pieces, keyed and
  cable-tied), not the 500 mm the plan describes. It swings at about 0.9 Hz with the phone on and
  peaks at about 220 deg/s from 40 deg (calculated with guessed weights). If the pen line across the
  arm joint breaks, the swings since it was drawn do not count.
- Every recording: the arm's resting angle before the lift and after it stops must agree within one
  count (0.15 deg), and the pencil line must still match the foot; otherwise the swing is void. A
  bracket that flexes and springs back during the swing is not caught by this.
- Releases from 20 and 40 deg only; 60 deg waits for the metal pivot.
- The delay bound includes Wi-Fi, the laptop and USB. Its size on real hardware is not known.
- Only hardware can show: that the internal pull-ups are strong enough for this encoder at
  speed (invalid transitions stay 0), that 500000 baud holds on a clone board's serial chip
  (damaged lines stay 0), how each phone's browser stamps motion events, and the real size of
  the board clock error. The checks above are where each of these shows up.
- On an Uno, Nano or Mega, sending the header (at each Start and Stop) may hold the board up
  long enough to skip one sample. If recordings on such a board always show exactly 1 missed
  sample, that is the cause; note it and report it, the firmware can be changed.
- The phone page's logic is tested in Node (`tests/test_fixture_hub_page.py`) but never on a real
  iPhone: motion permission, wake lock, the certificate and event stamps are checked only at the bench.
