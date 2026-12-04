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
    hub -> board   "p<id>"  ping     "z"  zero the count     "i"  send the header again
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
            else:
                h = got[1]
                self.firmware = "teensy40-" + h.get("fw", "unknown")
                self.counts_per_rev = int(h.get("cpr", 0))
                self.sample_rate_hz = int(h.get("rate", 1000))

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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--simulate", action="store_true", help="no board: a made-up swing")
    ap.add_argument("--port", help="serial port of the Teensy (default: found by USB id)")
    ap.add_argument("--out", default=os.path.join(HERE, "data", "fixture_sessions"), help="where recordings go")
    ap.add_argument("--http-port", type=int, default=8443)
    x = ap.parse_args(argv)
    try:
        link = SimLink() if x.simulate else SerialLink(x.port)
    except HubError as ex:
        print(f"STOPPED: {ex}")
        return 2
    ip = local_ip()
    crt, key = self_signed_cert(os.path.join(HERE, "data", "fixture_hub_cert"), ip)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(crt, key)

    async def run():
        link.loop = asyncio.get_running_loop()
        runner = web.AppRunner(make_app(link, x.out))
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", x.http_port, ssl_context=ctx).start()
        print(f"Board: {'simulated' if x.simulate else link.port}")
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
