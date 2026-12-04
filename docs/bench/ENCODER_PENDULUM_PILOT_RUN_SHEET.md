# Encoder pendulum pilot: run sheet

Status 2026-12-04: written before any hardware has run. The laptop program and the phone page
are tested against a simulated encoder only. The firmware compiles but has never run on the
board. Printed parts are drafts. Correct this sheet as each step is first done for real.

Design: `docs/plans/2026-12-04-001-design-encoder-pendulum-fixture-hardware.md`.
Test plan: `docs/plans/2026-11-18-001-plan-free-pendulum-encoder-weight-validation.md`.

## What is on the bench

- Orange 3806-OPTI-600-AB-OC encoder (0.15 deg per count: pilot only).
- Teensy 4.0 on a lab-made carrier board, USB to the laptop.
- Printed bracket, arm, phone cradle and release peg plate (`fixture_cad/`, branch
  `feat/fixture-printed-pilot`). The arm hangs on the encoder itself: phone only, no weights.

## One-time setup

1. **Before plugging the encoder into a powered board**, measure the carrier's A and B lines
   with a meter: they must idle at about 3.3 V, never 5 V. A Teensy 4.0 pin is damaged by 5 V.
2. USB data cable from the Teensy to the laptop. Windows chimes when it sees the board.
3. Put the firmware on the board. This erases the program that is on it now; get the board
   owner's agreement first.
   `python encoder_fixture_hub.py --upload`
4. Find which pins the encoder is on, turning it by hand when asked, then store them.
   `python encoder_fixture_hub.py --find-pins`
   `python encoder_fixture_hub.py --set-pins A,B`
5. Start the hub and open the address it prints on the phone (same Wi-Fi; a campus network
   that blocks device-to-device traffic needs the laptop's hotspot instead). Accept the
   certificate warning once.
   `python encoder_fixture_hub.py`

## Checks before the first real recording

- [ ] Arm hanging still: press Zero. The page reads 0.0 deg and stays there.
- [ ] Turn the arm one full turn and back: the page returns to 0.0 deg (no lost counts).
- [ ] Hold the arm on the 20, 40 and 60 deg pegs: note what the page reads at each.
- [ ] Shortest round trip on the page: note it. It limits how tight the delay bound can be.
- [ ] `performance.now() - event.timeStamp` is not flagged (`timeline_spread`) on a test run.

## Delay test (page on the phone)

1. Phone in the cradle, jaw tight, tether on. Type the phone model and case on or off.
2. Enable motion. Arm on a peg, held still.
3. Start. Wait two seconds. Release. Do not touch the bench.
4. When the arm has stopped, Stop. The page shows the delay and the clock bound, or says why
   it refused. A recording that starts mid-swing is flagged `release_not_recorded`.
5. Five swings per phone and per release angle. Then the next phone.

Afterwards: `python encoder_fixture_hub.py --summarise` prints delay by phone model.

## App trial (tracking accuracy; the app is unchanged)

1. Open the hub page on the laptop, or on a second phone. Start.
2. Capture the swing in the Pendulastic app as usual and export it.
3. Stop on the hub page. Note the `pfMMDD_NNN` name next to the app export's name.
4. Tap the bench once at the END of the recording if a sync mark is wanted, never before
   release (it trips the app's release detector).
5. Analyse with `encoder_pendulum_validation.py trial --encoder-format esp32_csv`.

## Files

`data/fixture_sessions/pfMMDD_NNN.csv` (encoder) and `pfMMDD_NNN_phone.json` (delay test).
`data/` is not tracked and is never deleted. No participant data is involved.

## Known limits of the pilot

- 0.15 deg encoder steps; the plan asks for 0.05 deg or better.
- The encoder's bearing carries the arm. No weights until the metal pivot is built.
- Arm 245 mm, not 500 mm.
- The delay bound includes Wi-Fi, the laptop and USB. Its size on real hardware is not known.
