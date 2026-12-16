"""Laptop hub for the encoder pendulum: the phone and the encoder meet here.

A small board (any Arduino-compatible one running fixture_firmware/encoder_logger) counts the
encoder and streams `(t_us, count)` over USB. This program reads that stream, serves one https
page to the phone, and for every recording writes

    <out>/pfMMDD_NNN.csv          encoder, in the logger format `encoder_esp32_csv` reads
    <out>/pfMMDD_NNN_phone.json   phone motion and clock exchanges, for `encoder_delay_test`
    <out>/pfMMDD_NNN_app.jsonl    the same phone motion in the app's raw export format

The phone never changes the Pendulastic app. Two uses:

* Delay test: open the page on the phone, Enable motion, Start, release the arm, Stop. The
  page records the motion sensor and swaps time stamps with the board through this program
  about 50 times a second; the delay and its bound come back on the page.
* App trial: capture in the Pendulastic app as usual and use this page (on the laptop or a
  second device) only to Start and Stop the encoder file. Those are lined up by waveform later.

Every clock exchange is stamped by the board itself (one stamp serves as receive and send
time), so the bound covers the whole chain: Wi-Fi, this program and USB.

    python encoder_fixture_hub.py                 # board on USB, found automatically
    python encoder_fixture_hub.py --simulate      # no board: a made-up swing, to try the page

Protocol with the firmware, text lines at 500 or 1000 a second (the board says which):
    board -> hub   "# pendulastic-board fw=1.2.0 board=uno cpr=2400 rate=500 pins=2,3 cfg=default
                      missed=0 invalid=0 tok=0 sum=<sum>"                               at start, and on "i"
                   "S,<t_us>,<count>,<sum>"   every sample; t_us is the board's 32-bit micros()
                   "P,<id>,<t_us>,<sum>"      reply to a ping
                   <sum> is the sum of the characters before its comma, modulo 256. A line that
                   fails it is dropped and counted, never used.
                   "F,<pin>,<changes>" ... "F,done"                      reply to "f"
                   "A,<A>,<B>,stored|session"   "E,<text>"               reply to "a"
                   "Z,<tok>,<t_us>,<sum>"     reply to "z<tok>"
    hub -> board   "p<id>"  ping     "z<tok>"  zero the count    "i"  send the header again
                   "f"  watch every pin for 5 s     "a<A>,<B>"  use these encoder pins

Every recording carries these, and the page warns about each that is not clean:
    missed samples        the stream has holes (a hole over 5 ms makes the file unreadable)
    invalid transitions   the encoder signal lost an edge or picked up noise: the angle is
                          uncertain by 0.3 degrees per event, and angle work refuses the file
    damaged lines         lines that failed their check sum on the way to the laptop
    board clock ppm       how fast the board's clock ran against the laptop's (recordings of
                          5 s or more). A board without a crystal can be 1 % off.
Zero. The hub gives the board a fresh number with every Zero and the board repeats it in its
header until it restarts (then it reads 0). The hub reads the header before and after every
recording, so a restart of any kind (power, cable, reset button, the port being opened) cannot
pass unseen: it refuses to record until Zero is pressed again with the arm at rest, and a
recording a restart fell inside is not saved. Zero is needed once after the hub starts.

Setting up a board:
    python encoder_fixture_hub.py --upload --board uno    # or teensy40, mega, nano, esp32, ... (erases what is there)
    python encoder_fixture_hub.py --find-pins     # turn the encoder by hand when asked
    python encoder_fixture_hub.py --set-pins 2,3  # the two pins it reported
After a session:
    python encoder_fixture_hub.py --summarise     # delay by phone model, from the saved files
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import datetime
import ipaddress
import json
import math
import os
import uuid
import random
import socket
import ssl
import threading
import time

import numpy as np
from aiohttp import WSMsgType, web

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "fixture_hub_page.html")
MAX_RECORD_S = 300
#: Zero is refused if the count moved more than this in ZERO_STILL_S: the arm must hang still.
ZERO_STILL_COUNTS = 1
ZERO_STILL_S = 0.5
#: At Stop, an arm that is still but further than this from its Zero is reported: if it was
#: hanging at rest, counts were lost (or Zero was pressed while it was not hanging still).
REST_TOL_DEG = 0.5
#: Where a recording goes if the sessions folder cannot be written (None: the home folder).
SPARE_DIR = None
PING_TIMEOUT_S = 0.25
BAUD = 500000
FIRMWARE_DIR = "encoder_logger"
FIRMWARE_MIN = (1, 2, 0)
#: USB makers whose serial ports are worth asking first (boards and the usual USB-serial chips).
KNOWN_VIDS = (0x16C0, 0x2341, 0x2A03, 0x1A86, 0x10C4, 0x0403, 0x303A, 0x2E8A, 0x239A, 0x1B4F, 0x0483)
BOARD_ALIASES = {
    "teensy40": "teensy:avr:teensy40", "teensy41": "teensy:avr:teensy41", "uno": "arduino:avr:uno",
    "nano": "arduino:avr:nano", "mega": "arduino:avr:mega", "leonardo": "arduino:avr:leonardo",
    "micro": "arduino:avr:micro", "unor4minima": "arduino:renesas_uno:minima",
    "unor4wifi": "arduino:renesas_uno:unor4wifi", "esp32": "esp32:esp32:esp32",
    "esp8266": "esp8266:esp8266:nodemcuv2", "pico": "rp2040:rp2040:rpipico",
}


class HubError(RuntimeError):
    pass


class Link:
    """What a board connection gives the hub. Samples arrive on a reader thread."""
    firmware = "unknown"
    counts_per_rev = 0
    sample_rate_hz = 1000

    def __init__(self):
        self._lock = threading.Lock()
        self._recording = None
        self._host = []                           # laptop time of each kept sample, seconds
        self.rec_host = []
        self._paused = False
        self.restarted = False                    # the board's count is not known to start from a Zero
        self._restart_in_recording = False
        self.bad_lines = 0                        # lines whose check sum did not match
        self.last = (0, 0)
        self.connected = False
        self._pings = {}
        self._ping_id = 0
        self.loop = None

    # called by the reader thread
    def _sample(self, t_us, count):
        self.last = (t_us, count)
        with self._lock:
            if self._recording is not None and not self._paused and len(self._recording) < MAX_RECORD_S * 1000:
                self._recording.append((t_us, count))
                self._host.append(time.perf_counter())

    def _ping_reply(self, pid, t_us):
        fut = self._pings.pop(pid, None)
        if fut is not None and self.loop is not None:
            self.loop.call_soon_threadsafe(lambda: fut.done() or fut.set_result(t_us))

    # called by the hub
    def start_recording(self):
        with self._lock:
            self._recording, self._host, self._paused = [], [], False
            self._restart_in_recording = False

    def pause_recording(self):
        """Stop keeping samples but hold on to what was kept, until stop_recording()."""
        with self._lock:
            self._paused = True

    def stop_recording(self):
        with self._lock:
            rec, self._recording, self._paused = self._recording, None, False
            self.rec_host, self._host = self._host, []
        return rec or []

    async def ping(self) -> int:
        """Board time in microseconds, stamped by the board when the ping reaches it."""
        self._ping_id = (self._ping_id + 1) % 1_000_000
        pid = self._ping_id
        fut = self.loop.create_future()
        self._pings[pid] = fut
        try:
            self._send(f"p{pid}\n")
            return await asyncio.wait_for(fut, PING_TIMEOUT_S)
        finally:
            self._pings.pop(pid, None)

    async def zero(self):
        """Zero the count. Raises HubError unless the board confirms it."""
        raise NotImplementedError

    def discard_recording(self):
        with self._lock:
            self._recording, self._host, self._paused = None, [], False

    async def health(self):
        """{"missed": n, "invalid": n} as the board counts them now, or None if it did not say."""
        return {"missed": 0, "invalid": 0}

    def describe(self) -> str:
        return self.firmware

    def _send(self, text):
        raise NotImplementedError

    def close(self):
        pass


def line_sum(text: str) -> int:
    """The check the board puts at the end of its S and P lines: the sum of the characters
    before the last comma, modulo 256."""
    return sum(text.encode("ascii", "replace")) % 256


def parse_line(line: str):
    """One whole line from the board ->
    ("S", t_us, count) | ("P", id, t_us) | ("Z", token, t_us) | ("F", pin, changes) | ("F", None, None) |
    ("A", a, b, how) | ("E", text) | ("H", dict) |
    ("L",) a sample or ping line from firmware older than 1.1.0 (no check sum; not used) |
    ("X",) a line that arrived damaged | None for anything else.
    A header from firmware 1.2.0 on ends " sum=<sum>"; one that fails it is ("X",). A header
    with no sum (older firmware) is returned without a "sum" key, for the caller to refuse."""
    line = line.strip()
    if not line:
        return None
    if line.startswith("# pendulastic-"):
        h = dict(kv.split("=", 1) for kv in line.split()[2:] if "=" in kv)
        if "sum" in h:
            cut = line.rfind(" sum=")
            if not h["sum"].isdigit() or int(h["sum"]) != line_sum(line[:cut]) or line[cut + 5:] != h["sum"]:
                return ("X",)
        return ("H", h)
    if line.startswith("E,"):
        return ("E", line[2:])
    parts = line.split(",")
    try:
        if parts[0] in ("S", "P", "Z"):
            if len(parts) == 3:
                int(parts[1]), int(parts[2])
                return ("L",)
            if len(parts) != 4 or int(parts[3]) != line_sum(line[:line.rindex(",")]):
                return ("X",)
            return (parts[0], int(parts[1]), int(parts[2]))
        if parts[0] == "F" and len(parts) == 2 and parts[1] == "done":
            return ("F", None, None)
        if parts[0] == "F" and len(parts) == 3:
            return ("F", int(parts[1]), int(parts[2]))
        if parts[0] == "A" and len(parts) == 4:
            return ("A", int(parts[1]), int(parts[2]), parts[3])
    except ValueError:
        return ("X",) if parts[0] in ("S", "P", "Z") else None
    return None


class LineBuffer:
    """Bytes in, whole lines out. A line is only handed on once its newline has arrived, so a
    read that stops mid-line can never be taken for a shorter, valid-looking line."""

    def __init__(self):
        self._tail = b""

    def feed(self, data: bytes):
        chunks = (self._tail + data).split(b"\n")
        self._tail = chunks.pop()
        if len(self._tail) > 400:                 # not our protocol: do not grow without limit
            self._tail = b""
        return [c.decode("ascii", "replace") for c in chunks]


class MicrosClock:
    """The board sends its 32-bit micros(), which wraps every 71.6 minutes. Samples arrive
    hundreds of times a second, so every wrap is seen; this carries them."""
    WRAP = 1 << 32

    def __init__(self):
        self._last32 = None
        self._high = 0

    #: A wrap is only a wrap if the last sample was this close to the top and the new one this
    #: close to the bottom. (The sample stream pauses for up to 6 s during a pin search.)
    WRAP_EDGE = 10_000_000

    def _wrapped(self, t: int) -> bool:
        return self._last32 is not None and self._last32 > self.WRAP - self.WRAP_EDGE and t < self.WRAP_EDGE

    def went_back(self, t: int) -> bool:
        """True if `t` is earlier than the last sample and is not a wrap: a running board's
        clock never does that, so the board restarted."""
        return self._last32 is not None and t < self._last32 and not self._wrapped(t)

    def sample(self, t: int) -> int:
        if t >= self.WRAP:                        # a board that already sends more than 32 bits
            return t
        if self._last32 is not None and t < self._last32 and self._wrapped(t):
            self._high += self.WRAP
        self._last32 = t
        return self._high + t

    def near(self, t: int) -> int:
        """A stamp that is not a sample (a ping reply): the full time closest to the last sample."""
        if t >= self.WRAP or self._last32 is None:
            return t
        ref = self._high + self._last32
        return min((self._high + t + k * self.WRAP for k in (-1, 0, 1)), key=lambda v: abs(v - ref))


def firmware_version(header: dict):
    try:
        return tuple(int(v) for v in header.get("fw", "").split("."))
    except ValueError:
        return ()


def usb_serial_ports():
    """USB serial devices, likeliest boards first. A laptop's built-in COM port has no USB id."""
    from serial.tools import list_ports
    ports = [p for p in list_ports.comports() if p.vid is not None]
    return sorted(ports, key=lambda p: (p.vid not in KNOWN_VIDS, p.device))


class SerialLink(Link):
    """A real board. With no port named, each USB serial device is listened to in turn and the
    one already sending the fixture's lines is used. Nothing is written to a device until it has
    shown itself to be the fixture board: some other instrument on USB must not be sent
    commands it could act on. (Opening a port does restart most Arduino-type boards; that
    cannot be avoided, so unplug other such instruments or name the port.) A port named with
    --port is the owner's word and is asked at once."""
    HELLO_S = 6.0            # an Uno restarts when its port is opened and takes about 2 s to speak
    ZERO_WAIT_S = 1.0

    def __init__(self, port=None, say=print):
        super().__init__()
        import serial
        self._serial = serial
        self._buf = LineBuffer()
        self._clock = MicrosClock()
        self.header = {}
        self._header_seq = 0
        self.token = None                         # the number given with the last confirmed Zero
        self._zero_ack = None
        self._ours = 0                            # sample lines seen, good or old-style
        self.pins = None
        self.found = collections.deque()
        self.replies = collections.deque()
        self._ser = None
        tried = []
        for dev, label in ([(port, port)] if port else [(p.device, f"{p.device} ({p.description})")
                                                        for p in usb_serial_ports()]):
            try:
                ser = serial.Serial(dev, BAUD, timeout=0.2)
            except Exception as ex:
                tried.append(f"{label}: could not be opened ({ex})")
                continue
            self._buf, self._clock, self.header, self._ours = LineBuffer(), MicrosClock(), {}, 0
            self.bad_lines = 0
            if self._hello(ser, ask_at_once=bool(port)):
                self._ser, self.port = ser, dev
                break
            ser.close()
            tried.append(f"{label}: not sending the fixture program's lines")
        if self._ser is None:
            if not tried:
                raise HubError("no USB serial device is visible (is the cable a data cable, and the board plugged in?). "
                               "Try the page with --simulate.")
            raise HubError("no board running the fixture program was found:\n  " + "\n  ".join(tried) +
                           "\nPut the program on the board first (--upload --board <name>), or name the port with --port.")
        if firmware_version(self.header) < FIRMWARE_MIN:
            self._ser.close()
            raise HubError(f"the board runs fixture firmware {self.header.get('fw', '?')}; this hub needs "
                           f"{'.'.join(map(str, FIRMWARE_MIN))} or newer. Upload again with --upload.")
        self._clock = MicrosClock()               # opening the port may have restarted the board
        self.restarted = True                     # nothing is known about its count until a Zero
        self.connected = True
        self._run = True
        threading.Thread(target=self._reader, daemon=True).start()
        if self.header.get("cfg") == "default":
            say(f"NOTE: the board is using its default encoder pins ({self.pins}). If the angle does not move, "
                f"run --find-pins.")

    def _hello(self, ser, ask_at_once=False) -> bool:
        """True once this device has sent the fixture header. The header is only asked for after
        the device has sent sample lines of its own accord (or the port was named)."""
        end, next_ask = time.monotonic() + self.HELLO_S, 0.0
        while time.monotonic() < end:
            if (ask_at_once or self._ours >= 3) and time.monotonic() >= next_ask:
                try:
                    ser.write(b"i\n")
                except Exception:
                    return False
                next_ask = time.monotonic() + 0.5
            try:
                data = ser.read(ser.in_waiting or 1)
            except Exception:
                return False
            for line in self._buf.feed(data):
                self._line(line)
            if self.header:
                return True
        return False

    def _line(self, text):
        cut = text.find("# pendulastic-")
        if cut > 0:                               # a restart cut a sample line short; the header follows it
            self.bad_lines += 1
            text = text[cut:]
        try:
            got = parse_line(text)
        except Exception:
            got = ("X",)
        if got is None:
            if text.strip() and self.connected:   # this firmware sends nothing the hub does not know
                self.bad_lines += 1
            return
        if got[0] == "X":
            self.bad_lines += 1
        elif got[0] == "L":
            self._ours += 1
            if self.connected:                    # a comma was lost: firmware this new sends no such line
                self.bad_lines += 1
        elif got[0] == "S":
            self._ours += 1
            if self.connected and self._clock.went_back(got[1]):
                self._restart()
            self._sample(self._clock.sample(got[1]), got[2])
        elif got[0] == "P":
            self._ping_reply(got[1], self._clock.near(got[2]))
        elif got[0] == "Z":
            self._zero_ack = got[1]
        elif got[0] == "F":
            self.found.append((got[1], got[2]))
        elif got[0] in ("A", "E"):
            self.replies.append(got)
        else:
            self._header(got[1])

    def _header(self, h):
        new_enough = firmware_version(h) >= FIRMWARE_MIN
        if "sum" not in h and (self.connected or new_enough):
            self.bad_lines += 1                   # lost its check sum on the way: not believed
            return
        try:
            cpr, rate = int(h["cpr"]), int(h["rate"])
            tok = int(h.get("tok", 0)) if new_enough else 0
        except (KeyError, ValueError):
            self.bad_lines += 1
            return
        if cpr <= 0 or rate <= 0 or (self.connected and (cpr, rate) != (self.counts_per_rev, self.sample_rate_hz)):
            self.bad_lines += 1
            return
        if self.connected and self.token is not None and tok != self.token:
            self._restart()                       # the board no longer holds the number of the last Zero
        self.header = h
        self.firmware = f"{h.get('board', 'board')}-{h.get('fw', 'unknown')}"
        self.counts_per_rev, self.sample_rate_hz = cpr, rate
        self.pins = h.get("pins")
        self._header_seq += 1

    def _restart(self):
        """The board started again: its count is back at 0 wherever the arm was, and its clock
        is back near 0. A recording under way is no longer one recording."""
        self._clock = MicrosClock()
        with self._lock:
            self.restarted = True
            self.token = None
            self._restart_in_recording |= self._recording is not None

    def _reader(self):
        while self._run:
            try:
                data = self._ser.read(self._ser.in_waiting or 1)
            except Exception:
                self._lost()
                return
            for line in self._buf.feed(data):
                self._line(line)

    def _lost(self):
        """The port is gone (cable pulled, or a native-USB board restarted)."""
        self.connected = False
        with self._lock:
            self.restarted = True
            self.token = None
            self._restart_in_recording |= self._recording is not None

    async def zero(self):
        token = random.randint(1, 2_000_000_000)
        self._zero_ack = None
        self._send(f"z{token}\n")
        end = time.monotonic() + self.ZERO_WAIT_S
        while time.monotonic() < end:
            if self._zero_ack == token:
                with self._lock:
                    self.token, self.restarted = token, False
                return
            await asyncio.sleep(0.005)
        raise HubError("the board did not confirm the Zero. Press Zero again")

    def describe(self) -> str:
        h = self.header
        return f"{h.get('board', 'board')}, program {h.get('fw', '?')}, pins {h.get('pins', '?')} ({h.get('cfg', '?')})"

    def _fresh_header(self, wait_s=0.6):
        seq = self._header_seq
        self._send("i\n")
        end = time.time() + wait_s
        while time.time() < end:
            if self._header_seq != seq:
                return self.header
            time.sleep(0.005)
        return None

    async def health(self):
        seq = self._header_seq
        self._send("i\n")
        end = time.monotonic() + 0.6
        while time.monotonic() < end:
            if self._header_seq != seq:
                try:
                    return {"missed": int(self.header["missed"]), "invalid": int(self.header["invalid"])}
                except (KeyError, ValueError):
                    return None
            await asyncio.sleep(0.005)
        return None

    def find_pins(self, say=print):
        """Which pins move while the encoder is turned by hand: [(pin, changes)], busiest first."""
        self.found.clear()
        self.replies.clear()
        say("Turn the encoder back and forth by hand for five seconds, starting now...")
        self._send("f\n")
        end = time.time() + 8.0
        out = []
        while time.time() < end:
            while self.found:
                pin, n = self.found.popleft()
                if pin is None:
                    refused = [r[1] for r in self.replies if r[0] == "E"]
                    if refused:
                        raise HubError(refused[0])
                    return sorted(out, key=lambda r: -r[1])
                out.append((pin, n))
            time.sleep(0.05)
        raise HubError("the board did not finish the pin search (is the fixture firmware on it?)")

    def set_pins(self, a: int, b: int) -> str:
        """Tell the board which pins the encoder is on. Returns "stored" or "session" (a board
        with no storage forgets at power-off); raises with the board's own words if it refuses."""
        self.replies.clear()
        self._send(f"a{int(a)},{int(b)}\n")
        end = time.time() + 2.0
        while time.time() < end:
            while self.replies:
                r = self.replies.popleft()
                if r[0] == "E":
                    raise HubError(f"the board refused pins {a},{b}: {r[1]}")
                if (r[1], r[2]) == (int(a), int(b)):
                    if not (self._fresh_header() or self._fresh_header()):
                        raise HubError("the board took the pins but did not send its header again; run the "
                                       "command once more to check")
                    return r[3]
            time.sleep(0.02)
        raise HubError("the board did not confirm the pins")

    def _send(self, text):
        if not self.connected and self._run:
            raise HubError("the board is no longer connected: check the cable, then start the hub again")
        try:
            self._ser.write(text.encode("ascii"))
        except Exception:
            self._lost()
            raise HubError("the board is no longer connected: check the cable, then start the hub "
                           "again") from None

    def close(self):
        self._run = False
        if self._ser is not None:
            self._ser.close()


class SimLink(Link):
    """A made-up board: the arm is held at 40 degrees, released 2 s after each recording starts
    and swings at SWING_HZ (the 390 mm arm, estimated). Its clock is deliberately offset from the laptop's."""
    firmware = "simulated"
    SWING_HZ = 0.9
    counts_per_rev = 2400

    def __init__(self, hold_s=2.0):
        super().__init__()
        self.connected = True
        self.hold_s = hold_s
        self._t0 = time.perf_counter()
        self._release_us = None
        self._k = 0
        self._run = True
        threading.Thread(target=self._reader, daemon=True).start()

    def now_us(self):
        return 5_000_000 + int((time.perf_counter() - self._t0) * 1e6)

    def angle_deg(self, t_us):
        if self._release_us is None or t_us < self._release_us:
            return 40.0
        s = (t_us - self._release_us) / 1e6
        return 40.0 * math.exp(-s / 8.0) * math.cos(2 * math.pi * self.SWING_HZ * s)

    def _reader(self):
        while self._run:
            now = self.now_us()
            while 5_000_000 + self._k * 1000 <= now:
                t = 5_000_000 + self._k * 1000
                self._sample(t, round(self.angle_deg(t) * self.counts_per_rev / 360.0))
                self._k += 1
            time.sleep(0.002)

    def start_recording(self):
        self._release_us = self.now_us() + int(self.hold_s * 1e6)
        super().start_recording()

    async def ping(self):
        return self.now_us()

    async def zero(self):
        self.restarted = False

    def _send(self, text):
        pass

    def close(self):
        self._run = False


def choose_pins(found):
    """The two encoder pins from a pin search, or a HubError saying what was seen instead.
    A and B of one encoder change about equally often; anything else moving is something else."""
    if len(found) < 2:
        raise HubError(f"{len(found)} pin(s) moved; an encoder moves two. Was it turned, and is it powered?")
    (a, na), (b, nb) = found[0], found[1]
    if min(na, nb) < 20:
        raise HubError(f"too few changes to be sure (pins {a} and {b}: {na} and {nb}); turn it further")
    if min(na, nb) / max(na, nb) < 0.7:
        raise HubError(f"pins {a} and {b} changed {na} and {nb} times; A and B should be about equal")
    if len(found) > 2 and found[2][1] > 0.3 * min(na, nb):
        raise HubError(f"more than two pins are busy ({found}); choose by hand with --set-pins")
    return tuple(sorted((a, b)))


#: Flags that make a delay figure a different quantity from the others (timed when the page
#: received the sample, not when the sensor took it) or an impossible one, so it is listed but
#: not pooled.
NOT_COMPARABLE = {"event_time_not_page_clock", "negative_delay"}


def summarise(out_dir):
    """One row per saved delay recording and a line per phone model."""
    from encoder_delay_test import DelayTestError, delay_ms
    from encoder_esp32_csv import read_esp32_csv
    rows = []
    for f in sorted(os.listdir(out_dir)):
        if not f.endswith("_phone.json"):
            continue
        with open(os.path.join(out_dir, f), encoding="utf-8") as fh:
            phone = json.load(fh)
        row = {"trial": f[:-len("_phone.json")], "phone_model": (phone.get("phone_model") or "not given").strip()}
        try:
            r = delay_ms(phone, read_esp32_csv(os.path.join(out_dir, row["trial"] + ".csv"), allow_signal_errors=True))
            row.update(delay_ms=round(r.delay_ms, 2), bound_ms=round(r.bound_ms, 2), corr=round(r.corr, 4),
                       flags=";".join(r.flags), refused="")
        except (DelayTestError, RuntimeError, OSError) as ex:
            row.update(delay_ms=None, bound_ms=None, corr=None, flags="", refused=str(ex))
        rows.append(row)
    by_model = {}
    for r in rows:
        if r["delay_ms"] is not None and not set(r["flags"].split(";")) & NOT_COMPARABLE:
            by_model.setdefault(r["phone_model"], []).append(r)
    models = []
    for model, rs in sorted(by_model.items()):
        d = sorted(x["delay_ms"] for x in rs)
        models.append({"phone_model": model, "n": len(d), "median_delay_ms": d[len(d) // 2] if len(d) % 2 else
                       round((d[len(d) // 2 - 1] + d[len(d) // 2]) / 2, 2), "min_delay_ms": d[0], "max_delay_ms": d[-1],
                       "worst_bound_ms": max(x["bound_ms"] for x in rs)})
    return rows, models


def next_trial_name(out_dir, today=None):
    today = today or datetime.date.today()
    stem = f"pf{today:%m%d}_"
    used = [int(f[len(stem):len(stem) + 3]) for f in os.listdir(out_dir)
            if f.startswith(stem) and f[len(stem):len(stem) + 3].isdigit()]
    return f"{stem}{max(used, default=0) + 1:03d}"


def recording_health(before, after):
    """(missed samples, invalid transitions) during one recording from the board's running
    totals read just before and just after it; None for a figure the board did not give."""
    if not before or not after:
        return None, None
    out = []
    for key in ("missed", "invalid"):
        d = after[key] - before[key]
        out.append(d if d >= 0 else None)         # the board restarted in between
    return tuple(out)


#: Recordings shorter than this give no board clock rate: the laptop's timing of USB data is
#: only good to a fraction of a millisecond.
CLOCK_RATE_MIN_S = 5.0
#: A crystal is within 0.01 %. A board timed by a ceramic resonator or its internal oscillator
#: (Uno R3, Mega, Nano Every, Uno R4) can be 0.5 to 2 % off, and every time in its file with it.
CLOCK_RATE_WARN_PPM = 1000.0


def board_clock_ppm(board_us, host_s):
    """How fast the board's clock runs against the laptop's over one recording, in parts per
    million (positive: the board counts more microseconds than really pass), or None if the
    recording is too short. USB hands samples over late and in clumps but never early, so the
    smallest (laptop - board) near each end is the one that was not held up."""
    b, h = np.asarray(board_us, float), np.asarray(host_s, float) * 1e6
    n = len(b)
    if n != len(h) or n < 100 or b[-1] - b[0] < CLOCK_RATE_MIN_S * 1e6:
        return None
    k = max(10, n // 10)
    d = h - b
    i, j = int(np.argmin(d[:k])), n - k + int(np.argmin(d[n - k:]))
    host_span = h[j] - h[i]
    return float(((b[j] - b[i]) - host_span) / host_span * 1e6) if host_span > 0 else None


def health_warnings(missed, invalid, counts_per_rev, bad_lines=0, clock_ppm=None, moved=True, truncated=False,
                    rest_off_deg=None):
    warn = []
    if truncated:
        warn.append(f"The recording reached the {MAX_RECORD_S // 60}-minute limit and everything after it was "
                    f"dropped: press Stop sooner.")
    if rest_off_deg is not None and abs(rest_off_deg) > REST_TOL_DEG:
        warn.append(f"The arm ended still {rest_off_deg:+.1f} deg from where it was zeroed. If it was hanging at rest "
                    f"at Stop, encoder counts were lost or Zero was pressed while it was not hanging still: every "
                    f"angle in this file may be off by that much. Let it hang still and press Zero again.")
    if bad_lines:
        warn.append(f"{bad_lines} line(s) from the board arrived damaged and were dropped: the serial link is "
                    f"losing data (cable, or a USB-to-serial chip that cannot keep up).")
    if clock_ppm is not None and abs(clock_ppm) > CLOCK_RATE_WARN_PPM:
        warn.append(f"The board's clock runs {abs(clock_ppm) / 1e4:.2f} % {'fast' if clock_ppm > 0 else 'slow'} "
                    f"against the laptop's (this board has no crystal). The delay figure allows for it; any "
                    f"frequency or period read from this file is off by the same fraction.")
    if not moved:
        warn.append("The encoder count never changed during this recording: wrong pins, the encoder is not "
                    "powered, or the arm did not move.")
    if missed is None or invalid is None:
        warn.append("The board did not report its health counters for this recording.")
    if missed:
        warn.append(f"{missed} sample(s) were skipped by the board: the stream has holes.")
    if invalid:
        deg = 2 * 360.0 / counts_per_rev
        warn.append(f"{invalid} invalid encoder transition(s): an edge was lost or noise got in. The angle may be "
                    f"off by up to {invalid * deg:.1f} deg; check the wiring and pull-ups before trusting it.")
    return warn


def make_app(link: Link, out_dir: str) -> web.Application:
    os.makedirs(out_dir, exist_ok=True)
    app = web.Application(client_max_size=64 * 1024 * 1024)
    # `run` is new at every Start, unlike the trial's name, which a Start after a failed Stop reuses.
    state = {"trial": None, "run": None, "health0": None, "bad0": 0, "pinging": False, "last": None,
             "zero_health": None}                 # the board's counters when it was last zeroed
    busy = asyncio.Lock()                         # Start, Stop and Zero one at a time, from any page
    pages: set = set()                            # every open page hears Start and Stop, whoever pressed it

    async def tell_all(msg):
        for p in list(pages):
            try:
                await p.send_json(msg)
            except (ConnectionError, RuntimeError):
                pages.discard(p)

    async def page(_):
        return web.FileResponse(PAGE, headers={"Cache-Control": "no-store"})

    def stop_and_write(health1):
        from encoder_esp32_csv import write_esp32_csv
        rec = link.stop_recording()
        name, state["trial"] = state["trial"], None
        health0, state["health0"] = state["health0"], None
        bad = link.bad_lines - state["bad0"]
        if link._restart_in_recording or link.restarted:
            raise HubError("the board restarted during the recording (power or cable): nothing was saved. "
                           "Put the arm at rest, press Zero, and record again")
        if len(rec) < 10:
            raise HubError("the board sent no samples during the recording")
        if not link.counts_per_rev:
            raise HubError("the board has not said how many counts per turn it has")
        missed, invalid = recording_health(health0, health1)
        _, since_zero = recording_health(state["zero_health"], health1)
        ppm = board_clock_ppm([r[0] for r in rec], link.rec_host)
        moved = max(r[1] for r in rec) != min(r[1] for r in rec)
        truncated = len(rec) >= MAX_RECORD_S * 1000
        # Still for the last second: then its count says how far from the Zero it came to rest.
        tail = [r[1] for r in rec[-int(link.sample_rate_hz):]]
        still = len(rec) >= 2 * link.sample_rate_hz and max(tail) - min(tail) <= ZERO_STILL_COUNTS
        rest_off = rec[-1][1] * 360.0 / link.counts_per_rev if still else None
        args = dict(counts_per_rev=link.counts_per_rev, zero_count=0, rest_count_end=rec[-1][1], truncated=truncated,
                    firmware=link.firmware, sample_rate_hz=link.sample_rate_hz,
                    extra={"missed_samples": "unknown" if missed is None else missed,
                           "invalid_transitions": "unknown" if invalid is None else invalid,
                           "invalid_transitions_since_zero": "unknown" if since_zero is None else since_zero,
                           "damaged_lines": bad,
                           "board_clock_ppm": "unknown" if ppm is None else round(ppm)})
        warn = health_warnings(missed, invalid, link.counts_per_rev, bad, ppm, moved, truncated, rest_off)
        path = os.path.join(out_dir, name + ".csv")
        try:
            write_esp32_csv(path, [r[0] for r in rec], [r[1] for r in rec], **args)
        except OSError as ex:
            # The folder cannot be written (stick removed, disk full, file open elsewhere). The samples
            # are still in memory: put them where a file can be written, and say where.
            spare = os.path.join(SPARE_DIR or os.path.expanduser("~"), name + ".csv")
            try:
                write_esp32_csv(spare, [r[0] for r in rec], [r[1] for r in rec], **args)
            except OSError as ex2:
                raise HubError(f"the recording could not be saved ({ex}; also {ex2}): nothing was kept") from ex2
            warn.insert(0, f"{path} could not be written ({ex}). The encoder recording was saved as {spare} "
                           f"instead: copy it into {out_dir} before analysing it. The phone's part was not "
                           f"paired with it: use Save on the phone.")
        return name, len(rec), warn

    async def ws(request):
        sock = web.WebSocketResponse(heartbeat=20)
        await sock.prepare(request)
        pages.add(sock)
        try:
            await serve(sock)
        finally:
            pages.discard(sock)
        return sock

    async def serve(sock):
        async for msg in sock:
            if msg.type != WSMsgType.TEXT:
                continue
            try:
                m = json.loads(msg.data)
                kind = m.get("k")
            except (ValueError, AttributeError):
                continue                              # garbled: ignore it, keep the connection
            try:
                if kind == "x":                       # clock exchange: stamped by the board itself
                    if not link.connected:
                        continue                      # /status already says so; 50 times a second need not
                    try:
                        t_us = await link.ping()
                    except (HubError, asyncio.TimeoutError):
                        continue                      # a lost exchange is simply not used; Start and Stop
                    await sock.send_json({"k": "x", "s": m["s"], "rx": t_us, "tx": t_us})   # say if the board is gone
                elif kind == "start":
                    async with busy:
                        if state["trial"]:
                            # Usually a second tap on Start: the page keeps its instructions on screen.
                            await sock.send_json({"k": "error", "already_recording": True,
                                                  "text": f"{state['trial']} is still recording; stop it first"})
                            continue
                        if not link.connected:
                            raise HubError("the board is no longer connected: check the cable and start the hub again")
                        health0 = await link.health() or await link.health()     # also shows a restart
                        if link.restarted:
                            raise HubError("the encoder has not been zeroed since the board (or the hub) last "
                                           "started: let the arm hang at rest, press Zero, then Start")
                        if health0 is None:
                            raise HubError("the board did not answer when asked for its counters; try Start again")
                        _, lost = recording_health(state["zero_health"], health0)
                        if lost:
                            raise HubError(f"{lost} encoder transition(s) were lost since the Zero (while the arm "
                                           f"was lifted, or between recordings), so the angle may be off by up to "
                                           f"{lost * 720.0 / (link.counts_per_rev or 2400):.1f} deg. Let the arm "
                                           f"hang still, press Zero, then Start")
                        state["health0"], state["bad0"] = health0, link.bad_lines
                        state["trial"], state["run"] = next_trial_name(out_dir), uuid.uuid4().hex[:12]
                        link.start_recording()
                    await tell_all({"k": "started", "trial": state["trial"], "run": state["run"]})
                elif kind == "stop":
                    if not state["trial"]:
                        # Usually a second tap on Stop, after the first saved it: the page ignores it.
                        await sock.send_json({"k": "error", "text": "nothing is recording", "nothing_to_stop": True})
                        continue
                    run = state["run"]
                    try:
                        await stop()
                    except Exception as ex:                   # noqa: BLE001 - every failure must be told
                        # Every page was recording this one: every page must hear it was not saved.
                        if not isinstance(ex, (HubError, asyncio.TimeoutError)):
                            import traceback
                            traceback.print_exc()             # for whoever looks at the laptop
                            ex = HubError(f"the recording could not be saved ({type(ex).__name__}: {ex})")
                        await tell_all({"k": "error", "text": str(ex) or "the board did not answer",
                                        "not_saved": True, "run": run})
                elif kind == "zero":
                    async with busy:
                        if state["trial"]:
                            raise HubError("a recording is running: Zero would put a step in it. Stop first")
                        seen = []
                        for _ in range(int(ZERO_STILL_S / 0.02) + 1):
                            seen.append(link.last[1])
                            await asyncio.sleep(0.02)
                        if max(seen) - min(seen) > ZERO_STILL_COUNTS:
                            moved = (max(seen) - min(seen)) * 360.0 / (link.counts_per_rev or 2400)
                            raise HubError(f"the arm is moving ({moved:.1f} deg in half a second): let it hang "
                                           f"still, then press Zero")
                        await link.zero()
                        state["zero_health"] = await link.health()
                    await sock.send_json({"k": "zeroed"})
            except asyncio.TimeoutError:
                await sock.send_json({"k": "error", "text": "the board did not answer a clock ping"})
            except HubError as ex:
                await sock.send_json({"k": "error", "text": str(ex)})

    async def stop():
        async with busy:
            if not state["trial"]:
                return                                  # another page's Stop got there first and saved it
            link.pause_recording()                      # nothing after Stop is kept
            try:
                health1 = await link.health() or await link.health()
                if health1 is None:       # no header: a restart since the Zero cannot be ruled out
                    raise HubError("the board stopped answering, so the recording cannot be checked: "
                                   "nothing was saved. Check the board, press Zero, and record again")
            except HubError:
                link.discard_recording()
                state["trial"] = None
                raise
            run = state["run"]
            name, n, warn = stop_and_write(health1)
            state["last"] = {"k": "stopped", "trial": name, "run": run, "encoder_file": name + ".csv",
                             "samples": n, "warnings": warn}
        await tell_all(state["last"])

    async def status(_):
        t_us, count = link.last
        cpr = link.counts_per_rev or 1
        return web.json_response({"connected": link.connected, "firmware": link.firmware, "board": link.describe(),
                                  "counts_per_rev": link.counts_per_rev, "count": count,
                                  "angle_deg": round(count * 360.0 / cpr, 2), "recording": state["trial"],
                                  "run": state["run"] if state["trial"] else None, "last_saved": state["last"]})

    async def upload(request):
        phone = await request.json()
        name = os.path.splitext(os.path.basename(str(phone.get("encoder_file", ""))))[0]
        csv_path = os.path.join(out_dir, name + ".csv")
        if not name.startswith("pf") or not os.path.exists(csv_path):
            return web.json_response({"ok": False, "text": "no encoder file of that name"}, status=400)
        # The first phone's part is pfX_phone.json. Another page's is kept beside it as pfX_phone_2.json
        # (and so on), never dropped: the first to arrive is not necessarily the one on the arm.
        # The same page sending again (a retry whose answer was lost) replaces its own file.
        dest, n = None, 1
        while True:
            cand = os.path.join(out_dir, name + ("_phone.json" if n == 1 else f"_phone_{n}.json"))
            if not os.path.exists(cand):
                dest = dest or cand
                break
            try:
                with open(cand, encoding="utf-8") as f:
                    if phone.get("upload_id") and json.load(f).get("upload_id") == phone.get("upload_id"):
                        dest = cand
                        break
            except (OSError, ValueError):
                pass
            n += 1
        first = dest.endswith("_phone.json")
        tmp = dest + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(phone, f)
        os.replace(tmp, dest)                         # never a half-written file under the real name
        out = {"ok": True, "trial": name, "phone_file": os.path.basename(dest),
               "motion_samples": len(phone.get("motion", [])), "exchanges": len(phone.get("exchanges", []))}
        if not first:
            out["note"] = (f"another page had already sent a phone part for {name}, so this one was kept as "
                           f"{os.path.basename(dest)}. Keep the one from the phone on the arm as {name}_phone.json "
                           f"and delete the other; use one phone per recording.")
        from encoder_delay_test import hidden_problem
        hidden = hidden_problem(phone)
        if hidden:
            out["refused"] = hidden                    # its raw file is kept; nothing is worked out from it
            return web.json_response(out)
        from fixture_phone_export import PhoneExportError, write_app_export
        if first:
            try:                                      # the same recording in the app's own format
                write_app_export(phone, os.path.join(out_dir, name + "_app.jsonl"))
                out["app_export"] = name + "_app.jsonl"
            except PhoneExportError as ex:
                out["app_export_refused"] = str(ex)
        if len(phone.get("motion", [])) >= 100:
            from encoder_delay_test import DelayTestError, delay_ms
            from encoder_esp32_csv import read_esp32_csv
            try:
                r = delay_ms(phone, read_esp32_csv(csv_path, allow_signal_errors=True))
                out["delay"] = {"delay_ms": round(r.delay_ms, 2), "bound_ms": round(r.bound_ms, 2),
                                "corr": round(r.corr, 4), "polarity": r.polarity, "flags": r.flags}
            except (DelayTestError, RuntimeError) as ex:
                out["refused"] = str(ex)
        return web.json_response(out)

    app.add_routes([web.get("/", page), web.get("/ws", ws), web.get("/status", status), web.post("/upload", upload)])
    return app


def local_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def self_signed_cert(cert_dir: str, ip: str):
    """A certificate for this laptop's address, made once and kept. Safari warns the first time."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    os.makedirs(cert_dir, exist_ok=True)
    crt, key = os.path.join(cert_dir, f"hub_{ip}.crt"), os.path.join(cert_dir, f"hub_{ip}.key")
    if os.path.exists(crt) and os.path.exists(key):
        return crt, key
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "pendulastic-fixture-hub")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=365))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(ip)),
                                                        x509.DNSName("localhost")]), critical=False)
            .sign(k, hashes.SHA256()))
    with open(crt, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))
    with open(key, "wb") as f:
        f.write(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                serialization.NoEncryption()))
    return crt, key


def find_arduino_cli():
    import shutil
    for c in (shutil.which("arduino-cli"),
              os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "arduino-ide", "resources", "app", "lib",
                           "backend", "resources", "arduino-cli.exe")):
        if c and os.path.exists(c):
            return c
    return None


def detected_boards(listing_json: str):
    """[(port, fqbn, name)] from `arduino-cli board list --format json` (both layouts it has used)."""
    try:
        data = json.loads(listing_json)
    except ValueError:
        return []
    ports = data.get("detected_ports", []) if isinstance(data, dict) else data
    out = []
    for entry in ports or []:
        address = (entry.get("port") or {}).get("address") or entry.get("address")
        for b in entry.get("matching_boards") or entry.get("boards") or []:
            if address and b.get("fqbn"):
                out.append((address, b["fqbn"], b.get("name", "")))
    return out


def upload_firmware(board=None, port=None) -> int:
    """Compile and upload. Erases whatever program is on the board."""
    import subprocess
    cli = find_arduino_cli()
    if not cli:
        print("STOPPED: arduino-cli not found (install the Arduino IDE; it brings arduino-cli with it)")
        return 2
    sketch = os.path.join(HERE, "fixture_firmware", FIRMWARE_DIR)
    seen = detected_boards(subprocess.run([cli, "board", "list", "--format", "json"],
                                          capture_output=True, text=True).stdout)
    fqbn = BOARD_ALIASES.get(board.lower(), board) if board else None
    if fqbn and ":" not in fqbn:
        print(f"STOPPED: '{board}' is not a board name this program knows. Use one of "
              f"{', '.join(sorted(BOARD_ALIASES))}, or the full name arduino-cli uses (like arduino:avr:uno).")
        return 2
    if fqbn is None:
        if len(seen) != 1:
            print("STOPPED: " + ("no board was recognised on USB" if not seen else
                                 "more than one board is plugged in: " + ", ".join(f"{p} {n}" for p, _, n in seen)) +
                  ". Say which with --board <name> (and --port <port> if needed). Names: " +
                  ", ".join(sorted(BOARD_ALIASES)))
            return 2
        port, fqbn = port or seen[0][0], seen[0][1]
    if port is None:
        same = [p for p, f, _ in seen if f == fqbn]
        usb = [p.device for p in usb_serial_ports()]
        port = same[0] if same else (usb[0] if len(usb) == 1 else None)
    rc = subprocess.call([cli, "compile", "--fqbn", fqbn, sketch])
    if rc:
        print(f"STOPPED: the program did not build for {fqbn}. If the board package is missing, install it in the "
              f"Arduino IDE (Tools > Board > Boards Manager).")
        return rc
    if not port:
        print(f"STOPPED: the program builds for {fqbn}, but the board's port is not clear (is the cable a data "
              f"cable?). Name it with --port.")
        return 2
    print(f"Uploading to {fqbn} on {port} ...", flush=True)
    return subprocess.call([cli, "upload", "--fqbn", fqbn, "-p", port, sketch])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--simulate", action="store_true", help="no board: a made-up swing")
    ap.add_argument("--port", help="serial port of the board (default: found by asking each USB serial device)")
    ap.add_argument("--board", help="for --upload: " + ", ".join(sorted(BOARD_ALIASES)) + ", or an arduino-cli name")
    ap.add_argument("--out", default=os.path.join(HERE, "data", "fixture_sessions"), help="where recordings go")
    ap.add_argument("--http-port", type=int, default=8443)
    ap.add_argument("--no-tls", action="store_true", help="plain http on this laptop only, to check the page "
                    "(a phone needs https to give motion data)")
    ap.add_argument("--upload", action="store_true", help="compile the firmware and put it on the board (erases it)")
    ap.add_argument("--find-pins", action="store_true", help="report which pins move as the encoder is turned")
    ap.add_argument("--set-pins", metavar="A,B", help="tell the board which two pins the encoder is on")
    ap.add_argument("--summarise", action="store_true", help="delay by phone model from the saved recordings")
    x = ap.parse_args(argv)
    if x.summarise:
        rows, models = summarise(x.out)
        for r in rows:
            print(f"{r['trial']}  {r['phone_model']:24s} " + (f"{r['delay_ms']:+7.2f} ms  +/-{r['bound_ms']:.2f}  {r['flags']}"
                                                              if r["delay_ms"] is not None else f"REFUSED: {r['refused']}"))
        for m in models:
            print(f"{m['phone_model']:24s} n={m['n']}  median {m['median_delay_ms']:+.2f} ms  "
                  f"range {m['min_delay_ms']:+.2f} to {m['max_delay_ms']:+.2f}  worst bound +/-{m['worst_bound_ms']:.2f}")
        return 0
    if x.upload:
        return upload_firmware(x.board, x.port)
    if x.find_pins or x.set_pins:
        try:
            link = SerialLink(x.port)
            if x.set_pins:
                try:
                    a, b = (int(v) for v in x.set_pins.split(","))
                except ValueError:
                    raise HubError("give the pins as two numbers, like --set-pins 2,3") from None
                how = link.set_pins(a, b)
                print(f"The board now reads the encoder on pins {link.pins}." +
                      ("" if how == "stored" else " This board cannot remember them: set them again after each power-up."))
            else:
                found = link.find_pins()
                print("Pins that moved (pin, changes):", found or "none")
                a, b = choose_pins(found)
                print(f"The encoder is on pins {a} and {b} (the board is set to {link.pins}).\n"
                      f"To store them:  python encoder_fixture_hub.py --set-pins {a},{b}")
            link.close()
            return 0
        except HubError as ex:
            print(f"STOPPED: {ex}")
            return 2
    try:
        link = SimLink() if x.simulate else SerialLink(x.port)
    except HubError as ex:
        print(f"STOPPED: {ex}")
        return 2
    ip = "127.0.0.1" if x.no_tls else local_ip()
    ctx = None
    if not x.no_tls:
        crt, key = self_signed_cert(os.path.join(HERE, "data", "fixture_hub_cert"), ip)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(crt, key)

    async def run():
        link.loop = asyncio.get_running_loop()
        runner = web.AppRunner(make_app(link, x.out))
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1" if x.no_tls else "0.0.0.0", x.http_port, ssl_context=ctx).start()
        print(f"Board: {'simulated' if x.simulate else link.port + ' - ' + link.describe()}")
        if x.no_tls:
            print(f"On this laptop only:  http://127.0.0.1:{x.http_port}/")
        else:
            print(f"On the phone (same Wi-Fi as this laptop) open:  https://{ip}:{x.http_port}/")
            print("The browser warns about the certificate once. iPhone: Show Details, then visit this website. "
                  "Android: Advanced, then Proceed.")
        print(f"Recordings go to {x.out}\nCtrl+C to stop.", flush=True)
        await asyncio.Event().wait()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
    finally:
        link.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
