"""Laptop hub for the encoder pendulum: the phone and the encoder meet here.

The Teensy counts the encoder and streams `(t_us, count)` over USB. This program reads that
stream, serves one https page to the phone, and for every recording writes

    <out>/pfMMDD_NNN.csv          encoder, in the logger format `encoder_esp32_csv` reads
    <out>/pfMMDD_NNN_phone.json   phone motion and clock exchanges, for `encoder_delay_test`

The phone never changes the Pendulastic app. Two uses:

* Delay test: open the page on the phone, Enable motion, Start, release the arm, Stop. The
  page records the motion sensor and swaps time stamps with the Teensy through this program
  about 50 times a second; the delay and its bound come back on the page.
* App trial: capture in the Pendulastic app as usual and use this page (on the laptop or a
  second device) only to Start and Stop the encoder file. Those are lined up by waveform later.

Every clock exchange is stamped by the Teensy itself (one stamp serves as receive and send
time), so the bound covers the whole chain: Wi-Fi, this program and USB.

    python encoder_fixture_hub.py                 # Teensy on USB, found automatically
    python encoder_fixture_hub.py --simulate      # no board: a made-up swing, to try the page

Protocol with the firmware (fixture_firmware/teensy40_encoder), text lines at 1 kHz:
    board -> hub   "# pendulastic-teensy fw=0.1.0 cpr=2400 rate=1000"   once, and on "i"
                   "S,<t_us>,<count>"                                    every sample
                   "P,<id>,<t_us>"                                       reply to a ping
                   "F,<pin>,<changes>" ... "F,done"                      reply to "f"
    hub -> board   "p<id>"  ping     "z"  zero the count     "i"  send the header again
                   "f"  watch every pin for 5 s     "a<A>,<B>"  store the encoder pins, restart

Setting up a board whose wiring is not known:
    python encoder_fixture_hub.py --upload        # put the firmware on the Teensy (erases what is there)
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
TEENSY_VID = 0x16C0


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
        self.last = (0, 0)
        self.connected = False
        self._pings = {}
        self._ping_id = 0
        self.loop = None

    # called by the reader thread
    def _sample(self, t_us, count):
        self.last = (t_us, count)
        with self._lock:
            if self._recording is not None and len(self._recording) < MAX_RECORD_S * 1000:
                self._recording.append((t_us, count))

    def _ping_reply(self, pid, t_us):
        fut = self._pings.pop(pid, None)
        if fut is not None and self.loop is not None:
            self.loop.call_soon_threadsafe(lambda: fut.done() or fut.set_result(t_us))

    # called by the hub
    def start_recording(self):
        with self._lock:
            self._recording = []

    def stop_recording(self):
        with self._lock:
            rec, self._recording = self._recording, None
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

    def _send(self, text):
        raise NotImplementedError

    def close(self):
        pass


def parse_line(line: str):
    """One line from the board -> ("S", t_us, count) | ("P", id, t_us) | ("H", dict) | None."""
    line = line.strip()
    if not line:
        return None
    if line.startswith("# pendulastic-teensy"):
        return ("H", dict(kv.split("=", 1) for kv in line.split()[2:] if "=" in kv))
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
    except ValueError:
        return None
    return None


class SerialLink(Link):
    def __init__(self, port=None):
        super().__init__()
        import serial
        from serial.tools import list_ports
        if port is None:
            found = [p.device for p in list_ports.comports() if p.vid == TEENSY_VID]
            if not found:
                raise HubError("no Teensy found on USB (is the cable a data cable?). "
                               "Name the port with --port, or try the page with --simulate.")
            port = found[0]
        self.port = port
        self._ser = serial.Serial(port, 115200, timeout=0.5)
        self.connected = True
        self._run = True
        self.pins = None
        self.found = collections.deque()
        threading.Thread(target=self._reader, daemon=True).start()
        self._send("i\n")

    def _reader(self):
        while self._run:
            try:
                raw = self._ser.readline()
            except Exception:
                self.connected = False
                return
            got = parse_line(raw.decode("ascii", "replace"))
            if got is None:
                continue
            if got[0] == "S":
                self._sample(got[1], got[2])
            elif got[0] == "P":
                self._ping_reply(got[1], got[2])
            elif got[0] == "F":
                self.found.append((got[1], got[2]))
            else:
                h = got[1]
                self.firmware = "teensy40-" + h.get("fw", "unknown")
                self.counts_per_rev = int(h.get("cpr", 0))
                self.sample_rate_hz = int(h.get("rate", 1000))
                self.pins = h.get("pins")

    def find_pins(self, say=print):
        """Which pins move while the encoder is turned by hand: [(pin, changes)], busiest first."""
        self.found.clear()
        say("Turn the encoder back and forth by hand for five seconds, starting now...")
        self._send("f\n")
        end = time.time() + 8.0
        out = []
        while time.time() < end:
            while self.found:
                pin, n = self.found.popleft()
                if pin is None:
                    return sorted(out, key=lambda r: -r[1])
                out.append((pin, n))
            time.sleep(0.05)
        raise HubError("the board did not finish the pin search (is the fixture firmware on it?)")

    def _send(self, text):
        self._ser.write(text.encode("ascii"))

    def close(self):
        self._run = False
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
            r = delay_ms(phone, read_esp32_csv(os.path.join(out_dir, row["trial"] + ".csv")))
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


def make_app(link: Link, out_dir: str) -> web.Application:
    os.makedirs(out_dir, exist_ok=True)
    app = web.Application(client_max_size=64 * 1024 * 1024)
    state = {"trial": None}

    async def page(_):
        return web.FileResponse(PAGE, headers={"Cache-Control": "no-store"})

    def stop_and_write():
        from encoder_esp32_csv import write_esp32_csv
        rec = link.stop_recording()
        name, state["trial"] = state["trial"], None
        if len(rec) < 10:
            raise HubError("the board sent no samples during the recording")
        if not link.counts_per_rev:
            raise HubError("the board has not said how many counts per turn it has")
        path = os.path.join(out_dir, name + ".csv")
        write_esp32_csv(path, [r[0] for r in rec], [r[1] for r in rec], counts_per_rev=link.counts_per_rev,
                        zero_count=0, rest_count_end=rec[-1][1], truncated=len(rec) >= MAX_RECORD_S * 1000,
                        firmware=link.firmware, sample_rate_hz=link.sample_rate_hz)
        return name, len(rec)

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
                    state["trial"] = next_trial_name(out_dir)
                    link.start_recording()
                    await sock.send_json({"k": "started", "trial": state["trial"]})
                elif kind == "stop":
                    if not state["trial"]:
                        raise HubError("nothing is recording")
                    name, n = stop_and_write()
                    await sock.send_json({"k": "stopped", "trial": name, "encoder_file": name + ".csv", "samples": n})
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
        return web.json_response({"connected": link.connected, "firmware": link.firmware,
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
                r = delay_ms(phone, read_esp32_csv(csv_path))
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


def upload_firmware() -> int:
    """Compile and upload. Erases whatever program is on the Teensy."""
    import subprocess
    cli = find_arduino_cli()
    if not cli:
        print("STOPPED: arduino-cli not found (install the Arduino IDE and the Teensy board package)")
        return 2
    sketch = os.path.join(HERE, "fixture_firmware", "teensy40_encoder")
    rc = subprocess.call([cli, "compile", "--fqbn", "teensy:avr:teensy40", sketch])
    if rc:
        return rc
    boards = subprocess.run([cli, "board", "list"], capture_output=True, text=True).stdout
    port = next((ln.split()[0] for ln in boards.splitlines() if "teensy" in ln.lower()), None)
    if not port:
        print("STOPPED: the firmware compiles, but no Teensy is visible on USB (is the cable a data cable?)")
        return 2
    return subprocess.call([cli, "upload", "--fqbn", "teensy:avr:teensy40", "-p", port, sketch])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--simulate", action="store_true", help="no board: a made-up swing")
    ap.add_argument("--port", help="serial port of the Teensy (default: found by USB id)")
    ap.add_argument("--out", default=os.path.join(HERE, "data", "fixture_sessions"), help="where recordings go")
    ap.add_argument("--http-port", type=int, default=8443)
    ap.add_argument("--no-tls", action="store_true", help="plain http on this laptop only, to check the page "
                    "(a phone needs https to give motion data)")
    ap.add_argument("--upload", action="store_true", help="compile the firmware and put it on the Teensy")
    ap.add_argument("--find-pins", action="store_true", help="report which pins move as the encoder is turned")
    ap.add_argument("--set-pins", metavar="A,B", help="store the encoder pins on the board")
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
        return upload_firmware()
    if x.find_pins or x.set_pins:
        try:
            link = SerialLink(x.port)
            time.sleep(0.5)
            if x.set_pins:
                link._send(f"a{x.set_pins}\n")
                time.sleep(1.5)
                print(f"Asked the board to use pins {x.set_pins}; it restarts. Run --find-pins or start the hub to confirm.")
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
        print(f"Board: {'simulated' if x.simulate else link.port}")
        if x.no_tls:
            print(f"On this laptop only:  http://127.0.0.1:{x.http_port}/")
        else:
            print(f"On the phone (same Wi-Fi as this laptop) open:  https://{ip}:{x.http_port}/")
            print("Safari will warn about the certificate once: Show Details, then visit this website.")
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
