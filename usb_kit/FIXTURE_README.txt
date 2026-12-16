ENCODER PENDULUM PILOT - BOARD AND LAPTOP PROGRAMS
Board program (firmware) 1.2.0. In the repository this file is usb_kit/FIXTURE_README.txt.
This replaces the 1.0.0 and 1.1.0 copies. The laptop program on this drive only accepts firmware 1.2.0
or newer: a board carrying an older one must have the program uploaded again.

Nothing here has run on a real board or a real phone. The board program builds for the
boards listed below and its logic passes on a simulated board; the phone page has only been
run in a desktop browser.

WHAT IS IN THIS FOLDER
  fixture_firmware\encoder_logger\encoder_logger.ino
                          The program for the board. ONE file for any Arduino-type board.
                          Counts the encoder and sends the angle count and the time to the
                          laptop 500 or 1000 times a second over USB. Needs no extra libraries.
  encoder_fixture_hub.py  The laptop program. Finds the board, serves the phone page, saves
                          the recordings, can also upload the board program.
  fixture_hub_page.html   The page the phone opens (Enable motion, Zero, Start, Stop).
  encoder_delay_test.py, encoder_esp32_csv.py
                          Used by the laptop program. Keep them beside it.
  encoder_pendulum_validation.py
                          Compares the app's angle with the encoder (see APP TRACKING ACCURACY).
  imu_filter_comparison.py, fixture_phone_export.py
                          Compare ways of filtering the phone's motion (see WHICH FILTER).
  every other .py file and the neuromech folder
                          Used by encoder_pendulum_validation.py. Keep them beside it.
  requirements.txt        Python packages these programs need.
  RUN_SHEET.md            Step-by-step setup and checks for a session.

Keep these files together in one folder.

FIXING THE BRACKET TO THE TABLE (before the first swing of every session)
  The bracket sits on the table top at a corner: lip against the front edge, one ordinary C-clamp
  over the SIDE edge, on the printed circle with a washer or coin under its pad. Never clamp the
  front edge: the arm swings there. Snug, not hard. Nothing soft under the bracket.
  Clamp it BEFORE the arm goes on: with the arm and phone on it can tip off the table.
  Check it at the start of EVERY session and every 10 swings. In every recording, the angle with the
  arm hanging still must be the same (within 0.15) before and after; if not, do not count it.
  Holding it by hand is for setting up only; with the arm on, it tips over unclamped. Full steps are in PRINT_GUIDE.txt, with the print files.

BOARDS (name to give after --board)
  teensy40, teensy41                 1000 readings a second   3.3 V signals only
  uno, nano, mega, leonardo, micro    500 readings a second   5 V
  unor4minima, unor4wifi             1000 readings a second   5 V
  esp32, esp8266, pico               1000 readings a second   3.3 V signals only
On an Uno or Nano the encoder's two signal wires must be on pins 2 and 3.

ONE-TIME SETUP ON A COMPUTER
  1. Install Arduino IDE 2 from arduino.cc/en/software.
  2. Uno, Nano, Mega, Leonardo, Micro work straight away. For a Teensy: File > Preferences >
     "Additional boards manager URLs", paste
        https://www.pjrc.com/teensy/package_teensy_index.json
     then Boards Manager, search "Teensy", Install. Other boards: install their package the
     same way from Boards Manager.
  3. Install Python 3.10 or newer from python.org, then in this folder run:
        python -m pip install -r requirements.txt

BEFORE PUTTING THE PROGRAM ON A BOARD
  * Uploading ERASES whatever program is on the board. If someone else set the board up,
    get their OK first.
  * Use a USB cable that carries data. Many are charge-only.
  * On a 3.3 V board, check the two encoder signal lines with a meter first (encoder powered,
    shaft still). Anything above about 3.4 V means pull-ups to 5 V, which damages the board.
  * The encoder needs 5 V or more on its supply. Measure it; a USB port can give 4.6 V.

PUTTING THE PROGRAM ON THE BOARD (either way)
  A. Arduino IDE: open fixture_firmware\encoder_logger\encoder_logger.ino, pick the board
     and its port at the top, click Upload (the arrow).
  B. From this folder:
        python encoder_fixture_hub.py --upload --board teensy40
     (use your board's name from the list above)

TELLING THE BOARD WHICH PINS THE ENCODER IS ON
        python encoder_fixture_hub.py --find-pins
     Turn the encoder by hand for 5 seconds. It prints the two pins that moved.
        python encoder_fixture_hub.py --set-pins A,B      (the two numbers it printed)
     Most boards remember them; the program says if yours does not.

RUNNING A SESSION
        python encoder_fixture_hub.py
     It finds the board by itself and prints an https address. Put the phone on the same
     Wi-Fi, open that address in the phone's standard browser (Safari on iPhone, Chrome on
     Android) and accept the certificate warning once. Tap Enable motion, then Zero / Start /
     Stop. Recordings are saved in data\fixture_sessions next to the program.

  AFTER EVERY SESSION copy the data\fixture_sessions folder to the computer or a backup. If
  you run the program from the USB stick, that folder is on the stick and is the only copy.
  Putting a newer version of these programs on the stick (usb_kit/build_usb.py --replace)
  keeps that folder, but a lost or broken stick does not.

  The page warns after a recording if the board skipped samples, saw a bad encoder signal,
  lost lines on the way to the laptop, never moved, or has a clock more than 0.1 % off the
  laptop's. A clean recording has no warning.
  PRESS ZERO FIRST, with the arm hanging still, each time the laptop program is started.
  Zero is refused while the arm moves. If encoder edges are lost after the Zero (while lifting
  the arm, or between recordings) Start is refused until Zero is pressed again.
  It will not record until the board has confirmed a Zero. If the board restarts for any
  reason it asks for Zero again, and a recording the restart fell inside is not saved.
  If the cable comes out: plug it in, start the laptop program again, press Zero.
  Boards without a crystal (Uno, Nano, Mega, Uno R4) keep time 0.5 to 2 % off. The delay
  test allows for it; a swing frequency read from their files is off by the same fraction.
  Teensy, Leonardo, Micro, ESP32 and Pico are crystal-timed.

  Try it with no board at all (a made-up swing):
        python encoder_fixture_hub.py --simulate
  Delay by phone model, from the saved recordings:
        python encoder_fixture_hub.py --summarise

Follow RUN_SHEET.md for the checks to do the first time a real board is connected.

APP TRACKING ACCURACY (the app's angle against the encoder)
  Every recording with the phone also saves pfMMDD_NNN_app.jsonl, the phone's raw motion in the
  app's own format, to run the app's angle method on. It is the BROWSER's motion (about 60 samples
  a second; on an iPhone Apple's processed values), not what the app records (100 a second, raw),
  so it checks the method, not the app's own recording. To check that, record in the app as well:
        python encoder_pendulum_validation.py trial --phone data\fixture_sessions\pfMMDD_NNN_app.jsonl --encoder data\fixture_sessions\pfMMDD_NNN.csv --encoder-format esp32_csv --encoder-fs 1000 --radius-m 0.30 --out report --plots
  Give --encoder-fs 500 for an Uno, Nano, Mega, Leonardo or Micro, and the MEASURED distance
  from the pivot to the phone, in metres, after --radius-m.
  To check the analysis works on this computer, with made-up data and no board:
        python encoder_pendulum_validation.py synth --out synth_check
  It should end with a line starting "OVERALL (iphone):". On made-up data that line reads
  FAIL (A5, A7, Z*); that is the known result, not a fault of this computer.

WHICH FILTER FOLLOWS THE ENCODER BEST
        python imu_filter_comparison.py data\fixture_sessions --plots
  Tries the app's method and others on the same raw phone motion and writes the results in
  filter_report. Press Stop only after the arm hangs still. Names a filter only from at least 6
  swings (2 or more on each of two days, from each release angle, one phone model) and only if
  it stays ahead when the timing is moved within its uncertainty.
  While recording keep the hub page in front on the phone and the phone unlocked (auto-lock Never):
  a hidden page stops the motion and the phone's part gets no delay figure or app export. If the phone says it could not
  send its recording, do not reload: tap Save and copy the file into data\fixture_sessions.
  A phone recording saved on the phone (Save button) and copied into data\fixture_sessions by hand
  gets its delay figure and app export with:
        python encoder_delay_test.py data\fixture_sessions\pfMMDD_NNN_phone.json data\fixture_sessions\pfMMDD_NNN.csv
        python fixture_phone_export.py data\fixture_sessions\pfMMDD_NNN_phone.json

NOTES (checked 2026-12-08 on a clean copy of this folder with Python 3.12)
  * --summarise stops with a "cannot find the path" error if no recording has been saved yet
    on this computer. That is expected; it works once data\fixture_sessions exists.
  * RUN_SHEET.md names two files under docs\plans. They are background reading and are not
    on this drive.
  * If "python" is not found on the new computer, use "py" in its place.
