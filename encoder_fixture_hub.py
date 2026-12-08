"""Laptop hub for the encoder pendulum: the phone and the encoder meet here.

A small board (any Arduino-compatible one running fixture_firmware/encoder_logger) counts the
encoder and streams `(t_us, count)` over USB. This program reads that stream, serves one https
page to the phone, and for every recording writes

    <out>/pfMMDD_NNN.csv          encoder, in the logger format `encoder_esp32_csv` reads
    <out>/pfMMDD_NNN_phone.json   phone motion and clock exchanges, for `encoder_delay_test`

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
    board -> hub   "# pendulastic-board fw=1.0.0 board=uno cpr=2400 rate=500 pins=2,3 cfg=default
                      missed=0 invalid=0"                                at start, and on "i"
                   "S,<t_us>,<count>"      every sample; t_us is the board's 32-bit micros()
                   "P,<id>,<t_us>"         reply to a ping
                   "F,<pin>,<changes>" ... "F,done"                      reply to "f"
                   "A,<A>,<B>,stored|session"   "E,<text>"               reply to "a"
    hub -> board   "p<id>"  ping     "z"  zero the count     "i"  send the header again
                   "f"  watch every pin for 5 s     "a<A>,<B>"  use these encoder pins

Every recording carries two health figures from the board, and the page shows them:
    missed samples        the stream has holes (a hole over 5 ms makes the file unreadable)
    invalid transitions   the encoder signal lost an edge or picked up noise: the angle is
                          uncertain by 0.3 degrees per event, and angle work refuses the file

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
import socket
import ssl
import threading
import time

from aiohttp import WSMsgType, web

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "fixture_hub_page.html")
MAX_RECORD_S = 300
PING_TIMEOUT_S = 0.25
BAUD = 500000
FIRMWARE_DIR = "encoder_logger"
FIRMWARE_MIN = (1, 0, 0)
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
        self._paused = False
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

    def _ping_reply(self, pid, t_us):
        fut = self._pings.pop(pid, None)
        if fut is not None and self.loop is not None:
            self.loop.call_soon_threadsafe(lambda: fut.done() or fut.set_result(t_us))

    # called by the hub
    def start_recording(self):
        with self._lock:
            self._recording, self._paused = [], False

    def pause_recording(self):
        """Stop keeping samples but hold on to what was kept, until stop_recording()."""
        with self._lock:
            self._paused = True

    def stop_recording(self):
        with self._lock:
            rec, self._recording, self._paused = self._recording, None, False
        return rec or []

    async def ping(self) -> int:
        """Board time in microseconds, stamped by the board when the ping reaches it."""
        self._ping_id = (self._ping_id + 1) % 1_000_000
        pid = self._ping_id
        fut = self.loop.create_future()
        self._pings[pid] = fut
        self._send(f"p{pid}\n")
        try:
            return await asyncio.wait_for(fut, PING_TIMEOUT_S)
        finally:
            self._pings.pop(pid, None)

    def zero(self):
        self._send("z\n")

    async def health(self):
        """{"missed": n, "invalid": n} as the board counts them now, or None if it did not say."""
        return {"missed": 0, "invalid": 0}

    def describe(self) -> str:
        return self.firmware

    def _send(self, text):
        raise NotImplementedError

    def close(self):
        pass


def parse_line(line: str):
    """One whole line from the board ->
    ("S", t_us, count) | ("P", id, t_us) | ("F", pin, changes) | ("F", None, None) |
    ("A", a, b, how) | ("E", text) | ("H", dict) | None for anything else."""
    line = line.strip()
    if not line:
        return None
    if line.startswith("# pendulastic-"):
        return ("H", dict(kv.split("=", 1) for kv in line.split()[2:] if "=" in kv))
    if line.startswith("E,"):
        return ("E", line[2:])
    parts = line.split(",")
    try:
        if parts[0] == "S" and len(parts) == 3:
            return ("S", int(parts[1]), int(parts[2]))
        if parts[0] == "P" and len(parts) == 3:
            return ("P", int(parts[1]), int(parts[2]))
        if parts[0] == "F" and len(parts) == 2 and parts[1] == "done":
            return ("F", None, None)
        if parts[0] == "F" and len(parts) == 3:
            return ("F", int(parts[1]), int(parts[2]))
        if parts[0] == "A" and len(parts) == 4:
            return ("A", int(parts[1]), int(parts[2]), parts[3])
    except ValueError:
        return None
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

    def sample(self, t: int) -> int:
        if t >= self.WRAP:                        # a board that already sends more than 32 bits
            return t
        if self._last32 is not None and self._last32 - t > self.WRAP // 2:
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
    """A real board. With no port named, every USB serial device is asked in turn and the one
    that answers with the fixture header is used."""
    HELLO_S = 6.0            # an Uno restarts when its port is opened and takes about 2 s to speak

    def __init__(self, port=None, say=print):
        super().__init__()
        import serial
        self._serial = serial
        self._buf = LineBuffer()
        self._clock = MicrosClock()
        self.header = {}
        self._header_seq = 0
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
            if self._hello(ser):
                self._ser, self.port = ser, dev
                break
            ser.close()
            tried.append(f"{label}: no answer from the fixture program")
        if self._ser is None:
            if not tried:
                raise HubError("no USB serial device is visible (is the cable a data cable, and the board plugged in?). "
                               "Try the page with --simulate.")
            raise HubError("no board running the fixture program was found:\n  " + "\n  ".join(tried) +
                           "\nPut the program on the board first (--upload --board <name>), or name the port with --port.")
        if firmware_version(self.header) < FIRMWARE_MIN:
            raise HubError(f"the board runs fixture firmware {self.header.get('fw', '?')}; this hub needs "
                           f"{'.'.join(map(str, FIRMWARE_MIN))} or newer. Upload again with --upload.")
        self.connected = True
        self._run = True
        threading.Thread(target=self._reader, daemon=True).start()
        if self.header.get("cfg") == "default":
            say(f"NOTE: the board is using its default encoder pins ({self.pins}). If the angle does not move, "
                f"run --find-pins.")

    def _hello(self, ser) -> bool:
        end, next_ask = time.time() + self.HELLO_S, 0.0
        while time.time() < end:
            if time.time() >= next_ask:
                try:
                    ser.write(b"i\n")
                except Exception:
                    return False
                next_ask = time.time() + 0.5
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
        got = parse_line(text)
        if got is None:
            return
        if got[0] == "S":
            self._sample(self._clock.sample(got[1]), got[2])
        elif got[0] == "P":
            self._ping_reply(got[1], self._clock.near(got[2]))
        elif got[0] == "F":
            self.found.append((got[1], got[2]))
        elif got[0] in ("A", "E"):
            self.replies.append(got)
        else:
            h = got[1]
            self.header = h
            self.firmware = f"{h.get('board', 'board')}-{h.get('fw', 'unknown')}"
            self.counts_per_rev = int(h.get("cpr", 0))
            self.sample_rate_hz = int(h.get("rate", 1000))
            self.pins = h.get("pins")
            self._header_seq += 1

    def _reader(self):
        while self._run:
            try:
                data = self._ser.read(self._ser.in_waiting or 1)
            except Exception:
                self.connected = False
                return
            for line in self._buf.feed(data):
                self._line(line)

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
        for _ in range(120):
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
                    self._fresh_header()
                    return r[3]
            time.sleep(0.02)
        raise HubError("the board did not confirm the pins")

    def _send(self, text):
        self._ser.write(text.encode("ascii"))

    def close(self):
        self._run = False
        if self._ser is not None:
            self._ser.close()


class SimLink(Link):
    """A made-up board: the arm is held at 40 degrees, released 2 s after each recording starts
    and swings at 0.9 Hz. Its clock is deliberately offset from the laptop's."""
    firmware = "simulated"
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
        return 40.0 * math.exp(-s / 8.0) * math.cos(2 * math.pi * 0.9 * s)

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

    def zero(self):
        pass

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
        if r["delay_ms"] is not None:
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


def health_warnings(missed, invalid, counts_per_rev):
    warn = []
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
    state = {"trial": None, "health0": None}

    async def page(_):
        return web.FileResponse(PAGE, headers={"Cache-Control": "no-store"})

    def stop_and_write(health1):
        from encoder_esp32_csv import write_esp32_csv
        rec = link.stop_recording()
        name, state["trial"] = state["trial"], None
        health0, state["health0"] = state["health0"], None
        if len(rec) < 10:
            raise HubError("the board sent no samples during the recording")
        if not link.counts_per_rev:
            raise HubError("the board has not said how many counts per turn it has")
        missed, invalid = recording_health(health0, health1)
        path = os.path.join(out_dir, name + ".csv")
        write_esp32_csv(path, [r[0] for r in rec], [r[1] for r in rec], counts_per_rev=link.counts_per_rev,
                        zero_count=0, rest_count_end=rec[-1][1], truncated=len(rec) >= MAX_RECORD_S * 1000,
                        firmware=link.firmware, sample_rate_hz=link.sample_rate_hz,
                        extra={"missed_samples": "unknown" if missed is None else missed,
                               "invalid_transitions": "unknown" if invalid is None else invalid})
        return name, len(rec), health_warnings(missed, invalid, link.counts_per_rev)

    async def ws(request):
        sock = web.WebSocketResponse(heartbeat=20)
        await sock.prepare(request)
        async for msg in sock:
            if msg.type != WSMsgType.TEXT:
                continue
            m = json.loads(msg.data)
            kind = m.get("k")
            try:
                if kind == "x":                       # clock exchange: stamped by the board itself
                    t_us = await link.ping()
                    await sock.send_json({"k": "x", "s": m["s"], "rx": t_us, "tx": t_us})
                elif kind == "start":
                    if state["trial"]:
                        raise HubError(f"{state['trial']} is still recording; stop it first")
                    state["health0"] = await link.health()     # before the first sample is kept
                    state["trial"] = next_trial_name(out_dir)
                    link.start_recording()
                    await sock.send_json({"k": "started", "trial": state["trial"]})
                elif kind == "stop":
                    if not state["trial"]:
                        raise HubError("nothing is recording")
                    link.pause_recording()                      # nothing after Stop is kept
                    name, n, warn = stop_and_write(await link.health())
                    await sock.send_json({"k": "stopped", "trial": name, "encoder_file": name + ".csv",
                                          "samples": n, "warnings": warn})
                elif kind == "zero":
                    link.zero()
                    await sock.send_json({"k": "zeroed"})
            except asyncio.TimeoutError:
                await sock.send_json({"k": "error", "text": "the board did not answer a clock ping"})
            except HubError as ex:
                await sock.send_json({"k": "error", "text": str(ex)})
        return sock

    async def status(_):
        t_us, count = link.last
        cpr = link.counts_per_rev or 1
        return web.json_response({"connected": link.connected, "firmware": link.firmware, "board": link.describe(),
                                  "counts_per_rev": link.counts_per_rev, "count": count,
                                  "angle_deg": round(count * 360.0 / cpr, 2), "recording": state["trial"]})

    async def upload(request):
        phone = await request.json()
        name = os.path.splitext(os.path.basename(str(phone.get("encoder_file", ""))))[0]
        csv_path = os.path.join(out_dir, name + ".csv")
        if not name.startswith("pf") or not os.path.exists(csv_path):
            return web.json_response({"ok": False, "text": "no encoder file of that name"}, status=400)
        with open(os.path.join(out_dir, name + "_phone.json"), "w", encoding="utf-8") as f:
            json.dump(phone, f)
        out = {"ok": True, "trial": name, "motion_samples": len(phone.get("motion", [])),
               "exchanges": len(phone.get("exchanges", []))}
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
