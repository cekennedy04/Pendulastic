PENDULASTIC SYNC RECORDER - PHONE IMU + OPTITRACK (MOTIVE), CAMERA OPTIONAL
In the repository this file is usb_kit/RECORDER_README.txt.

The recorder is pendulastic_app.py. It starts and stops the phone's motion recording and
Motive's take together, and names both after the participant, leg and trial.

Checked 2026-12-08 on a clean copy with Python 3.12: the install below completes and the
program starts and listens for the phone. NOT checked on that copy: a recording with a real
phone, and anything with Motive (no Motive on the computer it was checked on).

WHAT THE COMPUTER NEEDS
  * Windows, with Motive installed ON THE SAME COMPUTER. The recorder talks to Motive at
    127.0.0.1 only; it cannot drive Motive on another computer.
  * Python 3.11, 3.12 or 3.13 from python.org (tick "Add python.exe to PATH").
  * Internet once, for the first start (about 10 minutes of package installs).
  * The phone and the computer on the same Wi-Fi (or the computer on the phone's hotspot).

GETTING THE PROGRAM
  From GitHub (needs Git from git-scm.com), in a folder on the C: drive:
        git clone https://github.com/cekennedy04/Pendulastic.git
  or on github.com/cekennedy04/Pendulastic choose Code > Download ZIP and unzip it on C:.
  To update a clone later:  git pull   (inside the Pendulastic folder).
  From a USB copy: copy the whole Recorder folder to C: first. Do not run it from the stick.

STARTING IT
  Double-click START_RECORDER.bat. The first time it builds a Python environment (.venv) in
  the program folder and installs the packages; after that it starts at once. Keep the black
  window open: messages about the phone port and about Motive appear only there.
  If Windows Firewall asks about Python, allow it on private networks, or the phone cannot
  connect.
  Without the .bat:
        py -3.12 -m venv .venv
        .venv\Scripts\python.exe -m pip install -r requirements.txt
        .venv\Scripts\python.exe pendulastic_app.py

MOTIVE, ONCE
  * Open Motive with the calibrated system and the rigid bodies you track.
  * In Motive's streaming settings turn NatNet streaming on and allow remote commands, with
    the command port at 1510 (Motive's default).
  * Motive must be able to write into the recorder's folder: takes go to
    OptiTrack_Recordings inside it.
  * The recorder gives NO clear sign when Motive is not running or not listening. Its line
    "OptiTrack (Motive)" only means the recorder's own Motive part loaded. For the first
    trial of a session, watch Motive start and stop recording, and check the .tak file exists.

THE PHONE
  Either of these. Both give the same data.
  A. The "Sensor Stream" app. Tick "iPhone IMU" in the recorder; it shows
     "Sensor Stream app -> <address>:5000". Type that address into the app, set the app's
     update interval to 10 ms, and start streaming. Below 25 readings a second the recorder
     refuses to start a recording and says so.
  B. The phone's browser, no app. Tick "Phone IMU (browser)"; a QR code and an https address
     (port 8881) appear. Open it on the phone, accept the certificate warning (Advanced, then
     Proceed), tap "Start Streaming", and keep that tab open with the screen on.
  One phone is enough. If two connect, the first is taken as the upper segment and the second
  as the lower one; a third is ignored. To change which is which, close the recorder, start
  it again and connect them in the right order.
  Nothing on screen says "connected". The proof is in the countdown (below).

RECORDING A TRIAL
  1. On the first screen choose "Live Recording Session".
  2. Fill in "Participant ID", "Leg", "MS Status" (MS / Stroke / Control / Other) and
     "Trial Number".
  3. Under "RECORDING SOURCE" tick the phone source (A or B above). Untick "RGB" unless you
     want the camera too.
  4. Click "Research sources (OptiTrack, Video File)" and tick "OptiTrack".
  5. Strap the phone on, hold the leg still at the start position, click "START RECORDING".
     A 5-second countdown runs. While the phone is still, the recorder takes its zero by
     itself and shows "calibrated". If it shows "HOLD STILL" and then a "Sensor Not Stable"
     box, the phone was moving or is not connected: answer No and sort it out first.
  6. When the countdown ends the recorder starts the phone file and then tells Motive to
     start. Release the leg.
  7. When the leg is at rest click "STOP". The window freezes for about 6 seconds while
     Motive saves and exports. Do not click during that.
  8. "New Trial" on the review screen adds 1 to the trial number. With "Record multiple
     trials" ticked, STOP goes straight back to the form with the next trial number instead.
  A trial recorded again under the same participant, leg, status and trial number OVERWRITES
  the earlier phone files without asking. Change the trial number first.

WHERE THE FILES GO (all inside the program folder; this cannot be changed in the program)
  Phone:
     data\PID_<id>_LEG_<Left|Right>_<MS Status>_TRIAL_<n>_imu.csv        the angle
     data\PID_<id>_LEG_<Left|Right>_<MS Status>_TRIAL_<n>_imu_raw.jsonl  every raw reading,
                                                    each with the computer's clock time
  OptiTrack (written by Motive):
     OptiTrack_Recordings\<participant folder>\<Leg>\<MS Status>\trial_<n>_optitrack.tak
     ...\trial_<n>_optitrack.csv    if Motive's automatic export worked
  If the .csv is not there, export it by hand in Motive: File > Export > CSV, Rotation on,
  format Quaternion, Markers off, into the same folder under the same name.
  The participant folder is Participant_<id> for an ID this computer has not seen before,
  whatever "MS Status" says. Analysis looks participants up by ID, so this is harmless.
  Camera, only if "RGB" was ticked: data\..._TRIAL_<n>.avi . The angle-from-video file needs
  model files that are not in the repository; without them it comes out empty. The phone and
  OptiTrack recordings are not affected.

HOW THE PHONE AND OPTITRACK ARE LINED UP
  The recorder starts both within a fraction of a second of each other but writes no shared
  sync mark, and it does not save the moment it told Motive to start. The two recordings are
  lined up afterwards from the swing itself, in analysis. Keep the raw .jsonl and the .tak.

BRINGING DATA BACK
  Copy the data folder and the OptiTrack_Recordings folder. They hold participant recordings:
  never commit them to GitHub (the repository ignores them) and do not leave them on a shared
  stick.

IF SOMETHING IS WRONG
  * Phone cannot connect: same Wi-Fi? Firewall allowed Python? Is another Pendulastic
    program open (only one can use port 5000)? The black window says if the port is taken.
  * "Gyro rate too low to record": set the sensor app's update interval to 10 ms.
  * Motive did not record: is it open on this computer, with remote commands on, port 1510?
  * The first start stopped during the install: check the internet and double-click
    START_RECORDER.bat again; it starts the install over.
