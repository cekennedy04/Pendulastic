"""The laptop hub: board protocol, recording to the logger format, and the whole chain
(phone clock -> hub -> board clock -> delay figure) against the simulated board."""
import asyncio
import datetime
import os
import sys
import time

import numpy as np
import pytest
from aiohttp import ClientSession, web

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import encoder_fixture_hub as H  # noqa: E402
from encoder_esp32_csv import read_esp32_csv  # noqa: E402


def summed(text):
    """A sample or ping line as the board sends it: with its check sum on the end."""
    return f"{text},{H.line_sum(text)}"


def test_board_lines_are_parsed():
    assert H.parse_line(summed("S,5000123,-41") + "\n") == ("S", 5000123, -41)
    assert H.parse_line(summed("P,17,5000999")) == ("P", 17, 5000999)
    assert H.line_sum("S,100,5") == (83 + 44 + 49 + 48 + 48 + 44 + 53) % 256
    kind, h = H.parse_line("# pendulastic-teensy fw=0.1.0 cpr=2400 rate=1000 missed=0")
    assert kind == "H" and h["cpr"] == "2400" and h["fw"] == "0.1.0"


@pytest.mark.parametrize("junk", ["", "hello", "F,x,1", "Q,1,2,3"])
def test_junk_from_the_board_is_ignored(junk):
    assert H.parse_line(junk) is None


@pytest.mark.parametrize("line", ["S,12", "S,a,b", "P,1", "S,5000123,-41,0", "S,5000123,-4,%d" % 0,
                                  "S,123456,1042,x", "S,1,2,3,4"])
def test_a_damaged_sample_line_is_told_apart_from_a_good_one(line):
    """On a board whose USB goes through a serial chip a character can be lost or changed.
    'S,123456,1042' with the 4 dropped is still a number; only the check sum shows it."""
    assert H.parse_line(line) == ("X",)


def test_one_changed_or_dropped_digit_fails_the_check():
    good = summed("S,123456,1042")
    assert H.parse_line(good) == ("S", 123456, 1042)
    assert H.parse_line(good.replace("1042", "1043")) == ("X",)
    assert H.parse_line(good.replace("1042", "102")) == ("X",)
    # What a plain sum cannot see: two characters changing places. A serial link loses or flips
    # characters, it does not reorder them; the file's time and gap checks are the net for the rest.
    assert H.parse_line(good.replace("123456", "123465")) == ("S", 123465, 1042)


def test_lines_from_older_firmware_are_recognised_but_not_used():
    assert H.parse_line("S,5000123,-41") == ("L",) and H.parse_line("P,17,5000999") == ("L",)


def test_trial_names_count_up_and_skip_used_numbers(tmp_path):
    day = datetime.date(2026, 12, 4)
    assert H.next_trial_name(str(tmp_path), day) == "pf1204_001"
    (tmp_path / "pf1204_001.csv").write_text("")
    (tmp_path / "pf1204_007_phone.json").write_text("")
    assert H.next_trial_name(str(tmp_path), day) == "pf1204_008"


def test_serial_link_without_a_board_says_so(monkeypatch):
    from serial.tools import list_ports
    monkeypatch.setattr(list_ports, "comports", lambda: [])
    with pytest.raises(H.HubError, match="no USB serial device"):
        H.SerialLink()


def test_certificate_is_made_once(tmp_path):
    a = H.self_signed_cert(str(tmp_path), "192.168.1.20")
    b = H.self_signed_cert(str(tmp_path), "192.168.1.20")
    assert a == b and os.path.getsize(a[0]) > 500


async def _session(tmp_path, body, hold_s=2.0):
    link = H.SimLink(hold_s=hold_s)
    link.loop = asyncio.get_running_loop()
    runner = web.AppRunner(H.make_app(link, str(tmp_path)))
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    try:
        async with ClientSession() as s:
            return await body(link, s, f"http://127.0.0.1:{port}")
    finally:
        link.close()
        await runner.cleanup()


def test_encoder_only_recording_is_a_readable_logger_file(tmp_path):
    async def body(link, s, url):
        async with s.ws_connect(url + "/ws") as ws:
            await ws.send_json({"k": "start"})
            started = await ws.receive_json()
            await asyncio.sleep(1.0)
            await ws.send_json({"k": "stop"})
            return started, await ws.receive_json()
    started, stopped = asyncio.run(_session(tmp_path, body))
    assert started["k"] == "started" and stopped["encoder_file"] == started["trial"] + ".csv"
    tr = read_esp32_csv(tmp_path / stopped["encoder_file"])
    assert 900 <= len(tr.t_s) <= 1100 and tr.meta["counts_per_rev"] == 2400
    assert tr.meta["firmware"] == "simulated" and abs(tr.angle_deg[0] - 40) < 0.2


def test_start_and_stop_reach_every_open_page(tmp_path):
    """Stop pressed on the laptop must reach the phone, or the phone never sends its part."""
    async def body(link, s, url):
        async with s.ws_connect(url + "/ws") as phone, s.ws_connect(url + "/ws") as laptop:
            await laptop.send_str("not json")                       # ignored, the page stays connected
            await laptop.send_json({"k": "start"})
            heard = [await phone.receive_json(timeout=5), await laptop.receive_json(timeout=5)]
            await asyncio.sleep(0.5)
            await laptop.send_json({"k": "stop"})
            return heard + [await phone.receive_json(timeout=5), await laptop.receive_json(timeout=5)]
    a, b, c, d = asyncio.run(_session(tmp_path, body))
    assert a["k"] == b["k"] == "started" and c["k"] == d["k"] == "stopped"
    assert c["encoder_file"] == a["trial"] + ".csv"


def test_a_stop_that_cannot_save_is_told_to_every_page(tmp_path):
    async def body(link, s, url):
        async with s.ws_connect(url + "/ws") as phone, s.ws_connect(url + "/ws") as laptop:
            await laptop.send_json({"k": "start"})
            await phone.receive_json(timeout=5), await laptop.receive_json(timeout=5)

            async def silent():
                return None
            link.health = silent                                    # the board stops answering
            await laptop.send_json({"k": "stop"})
            got = [await phone.receive_json(timeout=5), await laptop.receive_json(timeout=5)]
            async with s.get(url + "/status") as r:
                return got, await r.json()
    (a, b), status = asyncio.run(_session(tmp_path, body))
    assert a["k"] == b["k"] == "error" and a["not_saved"] and "nothing was saved" in a["text"]
    assert status["recording"] is None and status["last_saved"] is None


def test_status_names_the_last_saved_recording_for_a_page_that_missed_stop(tmp_path):
    async def body(link, s, url):
        async with s.ws_connect(url + "/ws") as ws:
            await ws.send_json({"k": "start"})
            await ws.receive_json(timeout=5)
            await asyncio.sleep(0.3)
            await ws.send_json({"k": "stop"})
            stopped = await ws.receive_json(timeout=5)
        async with s.get(url + "/status") as r:
            return stopped, await r.json()
    stopped, status = asyncio.run(_session(tmp_path, body))
    assert status["last_saved"] == stopped


def test_a_second_phones_part_is_kept_beside_the_first_not_dropped(tmp_path):
    """The first to arrive is not necessarily the phone on the arm, so neither part is thrown away."""
    async def body(link, s, url):
        async with s.ws_connect(url + "/ws") as ws:
            await ws.send_json({"k": "start"})
            await ws.receive_json(timeout=5)
            await asyncio.sleep(0.3)
            await ws.send_json({"k": "stop"})
            name = (await ws.receive_json(timeout=5))["encoder_file"]
        got = []
        for uid in ("a", "a", "b", "b"):                         # first, its retry, another phone, its retry
            async with s.post(url + "/upload", json={"encoder_file": name, "upload_id": uid, "motion": []}) as r:
                got.append((r.status, (await r.json()).get("phone_file"), bool((await r.json()).get("note"))))
        return name, got
    name, got = asyncio.run(_session(tmp_path, body))
    stem = name[:-4]
    assert got == [(200, stem + "_phone.json", False), (200, stem + "_phone.json", False),
                   (200, stem + "_phone_2.json", True), (200, stem + "_phone_2.json", True)]
    assert sorted(p.name for p in tmp_path.glob(stem + "_phone*")) == [stem + "_phone.json", stem + "_phone_2.json"]


def test_every_start_has_its_own_id_even_when_the_name_is_reused(tmp_path):
    async def body(link, s, url):
        async with s.ws_connect(url + "/ws") as ws:
            await ws.send_json({"k": "start"})
            a = await ws.receive_json(timeout=5)
            real = link.health

            async def silent():
                return None
            link.health = silent                                    # this Stop cannot save
            await ws.send_json({"k": "stop"})
            failed = await ws.receive_json(timeout=5)
            link.health = real
            await ws.send_json({"k": "start"})
            b = await ws.receive_json(timeout=5)
            return a, failed, b
    a, failed, b = asyncio.run(_session(tmp_path, body))
    assert failed["not_saved"] and failed["run"] == a["run"]
    assert b["trial"] == a["trial"] and b["run"] != a["run"]         # same name, different recording


def test_two_pages_pressing_stop_together_both_hear_it_was_saved(tmp_path):
    async def body(link, s, url):
        async with s.ws_connect(url + "/ws") as one, s.ws_connect(url + "/ws") as two:
            await one.send_json({"k": "start"})
            await one.receive_json(timeout=5), await two.receive_json(timeout=5)
            await asyncio.sleep(0.3)
            real = link.health

            async def slow():
                await asyncio.sleep(0.2)
                return await real()
            link.health = slow
            await one.send_json({"k": "stop"})
            await asyncio.sleep(0.05)
            await two.send_json({"k": "stop"})
            got = [await one.receive_json(timeout=5), await two.receive_json(timeout=5)]
            await asyncio.sleep(0.5)
            for ws in (one, two):                                   # nothing else may follow
                with pytest.raises(asyncio.TimeoutError):
                    await ws.receive_json(timeout=0.3)
            return got
    a, b = asyncio.run(_session(tmp_path, body))
    assert a["k"] == b["k"] == "stopped" and a["run"] == b["run"]


def test_status_gives_the_running_start_id_and_a_second_stop_is_marked(tmp_path):
    async def body(link, s, url):
        async with s.ws_connect(url + "/ws") as ws:
            await ws.send_json({"k": "start"})
            started = await ws.receive_json(timeout=5)
            async with s.get(url + "/status") as r:
                during = await r.json()
            await asyncio.sleep(0.3)
            await ws.send_json({"k": "stop"})
            await ws.receive_json(timeout=5)
            await ws.send_json({"k": "stop"})                         # a second tap
            again = await ws.receive_json(timeout=5)
            async with s.get(url + "/status") as r:
                after = await r.json()
            return started, during, again, after
    started, during, again, after = asyncio.run(_session(tmp_path, body))
    assert during["run"] == started["run"] and after["run"] is None
    assert again["k"] == "error" and again["nothing_to_stop"]


def test_stop_without_start_and_double_start_are_refused(tmp_path):
    async def body(link, s, url):
        async with s.ws_connect(url + "/ws") as ws:
            await ws.send_json({"k": "stop"})
            a = await ws.receive_json()
            await ws.send_json({"k": "start"})
            await ws.receive_json()
            await ws.send_json({"k": "start"})
            return a, await ws.receive_json()
    a, b = asyncio.run(_session(tmp_path, body))
    assert a["k"] == "error" and b["k"] == "error" and "still recording" in b["text"]


def test_upload_for_an_unknown_recording_is_refused(tmp_path):
    async def body(link, s, url):
        async with s.post(url + "/upload", json={"encoder_file": "../../x.csv", "motion": []}) as r:
            return r.status
    assert asyncio.run(_session(tmp_path, body)) == 400


@pytest.mark.parametrize("swing_hz", [0.9, 1.25])
def test_whole_chain_recovers_a_known_phone_delay(tmp_path, monkeypatch, swing_hz):
    """A pretend phone with its own clock records a swing 23 ms late. The hub must hand back
    23 ms, within the bound it states, using only the exchanges and the two recordings."""
    DELAY, PHONE_CLOCK = 23.0, 777_000.0
    monkeypatch.setattr(H.SimLink, "SWING_HZ", swing_hz)

    def phone_now():
        return time.perf_counter() * 1000.0 + PHONE_CLOCK

    async def body(link, s, url):
        exchanges = []
        async with s.ws_connect(url + "/ws") as ws:
            await ws.send_json({"k": "start"})
            await ws.receive_json()
            t_start = phone_now()
            while phone_now() - t_start < 9000.0:
                send = round(phone_now())                     # browsers round to 1 ms
                await ws.send_json({"k": "x", "s": send})
                m = await ws.receive_json()
                exchanges.append([m["s"], m["rx"], m["tx"], round(phone_now()) + 1])
                await asyncio.sleep(0.02)
            t_stop = phone_now()
            await ws.send_json({"k": "stop"})
            stopped = await ws.receive_json()

        def board_ms(tp):                                     # the truth the hub is never told
            return 5000.0 + (tp - PHONE_CLOCK) - link._t0 * 1000.0

        def rate(tp, h=0.1):
            a = [link.angle_deg(int((board_ms(tp + d) - DELAY) * 1000.0)) for d in (h, -h)]
            return (a[0] - a[1]) / (2 * h / 1000.0)

        stamps = np.round(np.arange(t_start + 50, t_stop - 50, 1000.0 / 60.0))
        motion = [[float(t), 0.0, -9.8, 0.0, 0.0, rate(t), 0.0] for t in stamps]
        phone = {"version": 1, "phone_model": "pretend", "encoder_file": stopped["encoder_file"], "motion": motion,
                 "handler_minus_event_ms": [1.0] * len(motion), "exchanges": exchanges}
        async with s.post(url + "/upload", json=phone) as r:
            return await r.json()

    out = asyncio.run(_session(tmp_path, body))
    assert out["ok"] and "delay" in out, out
    d = out["delay"]
    assert abs(d["delay_ms"] - DELAY) <= d["bound_ms"] + 1.0, d
    assert d["bound_ms"] < 5.0 and d["corr"] > 0.99
    assert (tmp_path / (out["trial"] + "_phone.json")).exists()
    import encoder_pendulum_validation as V
    recs = V.load_phone_export(tmp_path / out["app_export"])     # one recording also serves the app analysis
    assert len(recs) == 2 * out["motion_samples"]


def test_pin_search_lines_are_parsed():
    assert H.parse_line("F,7,412") == ("F", 7, 412)
    assert H.parse_line("F,done") == ("F", None, None)


def test_two_equally_busy_pins_are_the_encoder():
    assert H.choose_pins([(8, 410), (7, 402)]) == (7, 8)


@pytest.mark.parametrize("found, why", [
    ([], "0 pin"), ([(7, 400)], "1 pin"), ([(7, 12), (8, 11)], "too few"),
    ([(7, 400), (8, 90)], "about equal"), ([(7, 400), (8, 390), (9, 380)], "more than two")])
def test_unclear_pin_searches_are_refused(found, why):
    with pytest.raises(H.HubError, match=why):
        H.choose_pins(found)


def test_upload_without_a_board_stops_with_a_reason(monkeypatch, capsys):
    monkeypatch.setattr(H, "find_arduino_cli", lambda: None)
    assert H.upload_firmware() == 2 and "arduino-cli not found" in capsys.readouterr().out


def test_summary_groups_delay_by_phone_model(tmp_path, monkeypatch):
    import json
    import encoder_delay_test as D
    import encoder_esp32_csv as E
    for name, model in (("pf1204_001", "iPhone A"), ("pf1204_002", "iPhone A"), ("pf1204_003", "iPhone B"),
                        ("pf1204_004", "iPhone B")):
        (tmp_path / f"{name}_phone.json").write_text(json.dumps({"phone_model": model, "trial": name}))
    answers = {"pf1204_001": 20.0, "pf1204_002": 24.0, "pf1204_003": 31.0}

    class R:
        bound_ms, corr, flags = 2.0, 0.99, []

    def fake(phone, enc):
        if phone["trial"] not in answers:
            raise D.DelayTestError("no clear peak")
        r = R(); r.delay_ms = answers[phone["trial"]]
        return r
    monkeypatch.setattr(D, "delay_ms", fake)
    monkeypatch.setattr(E, "read_esp32_csv", lambda path, **_: None)
    rows, models = H.summarise(str(tmp_path))
    assert len(rows) == 4 and rows[3]["refused"] == "no clear peak"
    a, b = models
    assert (a["phone_model"], a["n"], a["median_delay_ms"]) == ("iPhone A", 2, 22.0)
    assert (b["phone_model"], b["n"], b["median_delay_ms"]) == ("iPhone B", 1, 31.0)


# ---------------------------------------------------------------- any board: protocol 1.0

def headed(text):
    """A header line as firmware 1.2.0 sends it: with its check sum on the end."""
    return f"{text} sum={H.line_sum(text)}"


HEADER = headed("# pendulastic-board fw=1.2.0 board=uno cpr=2400 rate=500 pins=2,3 cfg=default missed=0 "
                "invalid=0 tok=0")


def test_new_board_lines_are_parsed():
    kind, h = H.parse_line(HEADER)
    assert kind == "H" and (h["board"], h["rate"], h["cfg"], h["invalid"]) == ("uno", "500", "default", "0")
    assert H.parse_line("A,4,5,stored") == ("A", 4, 5, "stored")
    assert H.parse_line("E,bad pins: two different pins") == ("E", "bad pins: two different pins")
    assert H.parse_line(HEADER.replace("cpr=2400", "cpr=240")) == ("X",)      # a digit lost on the wire
    assert H.parse_line(summed("Z,7041,123456")) == ("Z", 7041, 123456)
    assert H.firmware_version(h) == (1, 2, 0) and H.firmware_version({"fw": "0.2.0"}) < H.FIRMWARE_MIN


def test_a_line_is_only_used_once_its_newline_arrives():
    """A read that stops mid-line must not turn 'S,123456,1042' into the valid-looking 'S,123456,1'."""
    buf = H.LineBuffer()
    assert buf.feed(b"S,100,5\nS,123456,1") == ["S,100,5"]
    assert buf.feed(b"042\nS,2") == ["S,123456,1042"]
    assert buf.feed(b"00,7\n") == ["S,200,7"]


def test_board_clock_wraps_are_carried():
    c, W = H.MicrosClock(), 1 << 32
    ts = [W - 3000, W - 2000, W - 1000, 0, 1000, 2000]
    full = [c.sample(t) for t in ts]
    assert np.all(np.diff(full) == 1000) and full[-1] == W + 2000
    assert c.near(2500) == W + 2500              # a ping just after the wrap
    assert c.near(W - 500) == W - 500            # a ping stamped just before it, arriving after
    d = H.MicrosClock()
    d.sample(5_000_000)
    assert d.sample(4_000_000) == 4_000_000      # a restart is not a wrap: time is seen to go backwards


def test_health_between_two_readings():
    assert H.recording_health({"missed": 3, "invalid": 1}, {"missed": 3, "invalid": 1}) == (0, 0)
    assert H.recording_health({"missed": 3, "invalid": 1}, {"missed": 5, "invalid": 4}) == (2, 3)
    assert H.recording_health(None, {"missed": 5, "invalid": 4}) == (None, None)
    assert H.recording_health({"missed": 9, "invalid": 0}, {"missed": 1, "invalid": 0}) == (None, 0)   # board restarted
    assert H.health_warnings(0, 0, 2400) == []
    w = H.health_warnings(2, 3, 2400)
    assert "2 sample" in w[0] and "0.9 deg" in w[1]
    assert "did not report" in H.health_warnings(None, None, 2400)[0]


def test_boards_are_read_from_either_arduino_cli_layout():
    new = '{"detected_ports":[{"matching_boards":[{"name":"Arduino Uno","fqbn":"arduino:avr:uno"}],' \
          '"port":{"address":"COM7"}},{"port":{"address":"COM3"}}]}'
    old = '[{"address":"COM7","boards":[{"name":"Arduino Uno","fqbn":"arduino:avr:uno"}]}]'
    assert H.detected_boards(new) == H.detected_boards(old) == [("COM7", "arduino:avr:uno", "Arduino Uno")]
    assert H.detected_boards("not json") == []


class FakeBoard:
    """What pyserial would give for a board running the fixture program (or, silent=True, for
    some other USB serial device)."""

    def __init__(self, header=HEADER, silent=False, storage=True, old_lines=False):
        self.header, self.silent, self.storage, self.old_lines = header, silent, storage, old_lines
        self.out, self.closed, self.missed, self.invalid = b"", False, 0, 0
        self.pins = "2,3"
        self.written = b""
        self.t_us, self.streaming, self.tok, self.dead = 1000, True, 0, False

    def _head(self):
        h, had_sum = self.header.rsplit(" sum=", 1)[0], " sum=" in self.header
        h = h.replace("pins=2,3", f"pins={self.pins}").replace("tok=0", f"tok={self.tok}")
        h = h.replace("missed=0", f"missed={self.missed}").replace("invalid=0", f"invalid={self.invalid}")
        return headed(h) if had_sum else h

    def _s(self, text):
        return (text if self.old_lines else summed(text)) + "\n"

    def write(self, data):
        if self.dead:
            raise OSError("the port is gone")
        self.written += data
        if self.silent:
            return
        for cmd in data.decode().split():
            if cmd.startswith("z"):
                self.tok = int(cmd[1:])
                self.out += self._s(f"Z,{self.tok},{self.t_us}").encode()
            elif cmd == "i":
                self.out += (self._head() + "\n").encode()
            elif cmd.startswith("p"):
                self.out += self._s(f"P,{cmd[1:]},123456").encode()
            elif cmd.startswith("a"):
                a, b = cmd[1:].split(",")
                if a == b or "13" in (a, b):
                    self.out += b"E,bad pins: two different pins\n"
                else:
                    self.pins = f"{a},{b}"
                    self.out += f"A,{a},{b},{'stored' if self.storage else 'session'}\n".encode()

    @property
    def in_waiting(self):
        return len(self.out)

    def read(self, n):
        if not self.out:
            time.sleep(0.005)
            if self.silent or not self.streaming:
                return b""
            self.t_us += 2000                      # the board sends samples whether asked or not
            return self._s(f"S,{self.t_us},0").encode()
        data, self.out = self.out[:n], self.out[n:]
        return data

    def close(self):
        self.closed = True


class Port:
    def __init__(self, device, vid=0x2341, description="USB Serial Device"):
        self.device, self.vid, self.description = device, vid, description


def _boards(monkeypatch, boards, ports):
    import serial
    from serial.tools import list_ports
    monkeypatch.setattr(list_ports, "comports", lambda: ports)
    monkeypatch.setattr(serial, "Serial", lambda dev, baud, timeout: boards[dev])
    monkeypatch.setattr(H.SerialLink, "HELLO_S", 0.4)


def test_the_board_is_found_among_other_usb_devices(monkeypatch):
    boards = {"COM5": FakeBoard(silent=True), "COM9": FakeBoard()}
    _boards(monkeypatch, boards, [Port("COM3", vid=None), Port("COM5", vid=0x1234), Port("COM9")])
    notes = []
    link = H.SerialLink(say=notes.append)
    try:
        assert link.port == "COM9" and link.sample_rate_hz == 500 and link.counts_per_rev == 2400
        assert "uno" in link.describe() and "default" in link.describe()
        assert notes and "default encoder pins" in notes[0]
    finally:
        link.close()


def test_a_silent_usb_device_is_named_in_the_refusal(monkeypatch):
    _boards(monkeypatch, {"COM5": FakeBoard(silent=True)}, [Port("COM5")])
    with pytest.raises(H.HubError, match="COM5.*not sending(?s:.*)--upload"):
        H.SerialLink()


def test_nothing_is_written_to_a_device_that_is_not_the_board(monkeypatch):
    """Some other instrument on USB must not be sent 'i' (or anything): it might act on it."""
    other, board = FakeBoard(silent=True), FakeBoard()
    _boards(monkeypatch, {"COM5": other, "COM9": board}, [Port("COM5"), Port("COM9")])
    link = H.SerialLink(say=lambda *_: None)
    link.close()
    assert other.written == b"" and other.closed and b"i" in board.written


def test_a_named_port_is_asked_at_once(monkeypatch):
    board = FakeBoard()
    board.streaming = False
    _boards(monkeypatch, {"COM9": board}, [Port("COM9")])
    link = H.SerialLink("COM9", say=lambda *_: None)
    link.close()
    assert link.port == "COM9"


def test_old_firmware_is_refused(monkeypatch):
    old = "# pendulastic-teensy fw=0.2.0 cpr=2400 rate=1000 pins=2,3 missed=0"
    board = FakeBoard(header=old, old_lines=True)
    _boards(monkeypatch, {"COM9": board}, [Port("COM9")])
    with pytest.raises(H.HubError, match="0.2.0.*needs 1.2.0"):
        H.SerialLink()
    assert board.closed


def test_set_pins_reports_what_the_board_said(monkeypatch):
    board = FakeBoard(storage=False)
    _boards(monkeypatch, {"COM9": board}, [Port("COM9")])
    link = H.SerialLink(say=lambda *_: None)
    try:
        assert link.set_pins(4, 5) == "session" and link.pins == "4,5"
        with pytest.raises(H.HubError, match="refused pins 2,13"):
            link.set_pins(2, 13)
    finally:
        link.close()


def test_health_is_read_from_the_board_and_samples_cross_a_clock_wrap(monkeypatch):
    board = FakeBoard()
    _boards(monkeypatch, {"COM9": board}, [Port("COM9")])
    link = H.SerialLink(say=lambda *_: None)

    async def body():
        link.loop = asyncio.get_running_loop()
        before = await link.health()
        board.streaming = False
        await asyncio.sleep(0.05)
        link._clock = H.MicrosClock()
        link.start_recording()
        W = 1 << 32
        board.out += "".join(summed(f"S,{(W - 4000 + 2000 * k) % W},{k}") + "\n" for k in range(6)).encode()
        board.missed, board.invalid = 1, 2
        await asyncio.sleep(0.1)
        return before, await link.health(), link.stop_recording(), await link.ping()
    try:
        before, after, rec, ping = asyncio.run(body())
    finally:
        link.close()
    assert H.recording_health(before, after) == (1, 2)
    assert [c for _, c in rec] == list(range(6)) and np.all(np.diff([t for t, _ in rec]) == 2000)
    assert ping == (1 << 32) + 123456            # the ping stamp is put on the same carried clock


def test_a_recording_with_signal_errors_warns_and_is_refused_for_angle_work(tmp_path):
    from encoder_pendulum_validation import ValidationError

    class Noisy(H.SimLink):
        n = 0

        async def health(self):
            Noisy.n += 1
            return {"missed": 0, "invalid": 0 if Noisy.n == 1 else 3}

    async def body():
        link = Noisy(hold_s=0.1)
        link.loop = asyncio.get_running_loop()
        runner = web.AppRunner(H.make_app(link, str(tmp_path)))
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        try:
            async with ClientSession() as s, s.ws_connect(f"http://127.0.0.1:{port}/ws") as ws:
                await ws.send_json({"k": "start"})
                await ws.receive_json()
                await asyncio.sleep(0.5)
                await ws.send_json({"k": "stop"})
                return await ws.receive_json()
        finally:
            link.close()
            await runner.cleanup()
    stopped = asyncio.run(body())
    assert len(stopped["warnings"]) == 1 and "3 invalid" in stopped["warnings"][0]
    path = tmp_path / stopped["encoder_file"]
    with pytest.raises(ValidationError, match="3 invalid encoder transition"):
        read_esp32_csv(path)
    assert read_esp32_csv(path, allow_signal_errors=True).meta["invalid_transitions"] == 3


def test_a_clean_recording_carries_zero_health_counts(tmp_path):
    async def body(link, s, url):
        async with s.ws_connect(url + "/ws") as ws:
            await ws.send_json({"k": "start"})
            await ws.receive_json()
            await asyncio.sleep(0.4)
            await ws.send_json({"k": "stop"})
            return await ws.receive_json()
    stopped = asyncio.run(_session(tmp_path, body, hold_s=0.1))
    meta = read_esp32_csv(tmp_path / stopped["encoder_file"]).meta
    assert stopped["warnings"] == [] and (meta["missed_samples"], meta["invalid_transitions"]) == (0, 0)
    assert meta["damaged_lines"] == 0 and meta["board_clock_ppm"] is None     # too short to time the clock


# ---------------------------------------------------------------- review 2: what a recording must not hide

def _record(tmp_path, seconds, prepare=None, hold_s=0.1, during=None):
    async def body(link, s, url):
        if prepare:
            prepare(link)
        async with s.ws_connect(url + "/ws") as ws:
            await ws.send_json({"k": "start"})
            first = await ws.receive_json()
            if first["k"] != "started":
                return first, link
            await asyncio.sleep(seconds)
            if during:
                during(link)
            await ws.send_json({"k": "stop"})
            return await ws.receive_json(), link
    return asyncio.run(_session(tmp_path, body, hold_s=hold_s))


def test_a_count_that_never_changes_is_warned_about(tmp_path):
    """Wrong pins, or an unpowered encoder, on a board that cannot check its pins (Uno R4, SAMD)."""
    stopped, _ = _record(tmp_path, 0.4, hold_s=5.0)
    assert len(stopped["warnings"]) == 1 and "never changed" in stopped["warnings"][0]


def test_a_restarted_board_must_be_zeroed_before_recording(tmp_path):
    async def body(link, s, url):
        link.restarted = True
        async with s.ws_connect(url + "/ws") as ws:
            await ws.send_json({"k": "start"})
            refused = await ws.receive_json()
            await ws.send_json({"k": "zero"})
            await ws.receive_json()
            await ws.send_json({"k": "start"})
            return refused, await ws.receive_json()
    refused, started = asyncio.run(_session(tmp_path, body))
    assert refused["k"] == "error" and "not been zeroed" in refused["text"] and "Zero" in refused["text"]
    assert started["k"] == "started"


def test_a_restart_during_a_recording_saves_nothing(tmp_path):
    stopped, _ = _record(tmp_path, 0.3, during=lambda link: setattr(link, "_restart_in_recording", True))
    assert stopped["k"] == "error" and "restarted during the recording" in stopped["text"]
    assert not [f for f in os.listdir(tmp_path) if f.endswith(".csv")]


def _zeroed_link(monkeypatch):
    board = FakeBoard()
    _boards(monkeypatch, {"COM9": board}, [Port("COM9")])
    link = H.SerialLink(say=lambda *_: None)
    assert link.restarted                       # nothing is known about the count until a Zero
    asyncio.run(link.zero())
    assert not link.restarted and board.tok == link.token and link.token > 0
    return board, link


@pytest.mark.parametrize("how", ["asked header", "unasked header", "header glued to a cut line",
                                 "clock back", "clock back from the upper half"])
def test_the_link_notices_a_restart(monkeypatch, how):
    """After a restart the board no longer holds the number of the last Zero, and says so in
    every header; its clock also starts again. Either is enough."""
    board, link = _zeroed_link(monkeypatch)
    try:
        assert asyncio.run(link.health()) == {"missed": 0, "invalid": 0} and not link.restarted
        if how == "clock back from the upper half":
            board.t_us = 3_000_000_000           # 50 minutes up: past half of the 32-bit clock
            time.sleep(0.1)
            assert not link.restarted
        link.start_recording()
        bad0 = link.bad_lines
        if how.startswith("clock"):
            board.t_us = 1_700_000 if "upper" in how else 0
        else:
            board.tok = 0                        # what a restart does to it
            if how == "asked header":
                assert asyncio.run(link.health()) is not None
            elif how == "unasked header":
                board.out += (board._head() + "\n").encode()
            else:
                board.out += b"S,30000" + (board._head() + "\n").encode()
        time.sleep(0.2)
        assert link.restarted and link._restart_in_recording and link.token is None
        if how == "header glued to a cut line":
            assert link.bad_lines == bad0 + 1
        asyncio.run(link.zero())
        assert not link.restarted
    finally:
        link.close()


def test_a_zero_the_board_does_not_confirm_is_not_believed(monkeypatch):
    board = FakeBoard()
    _boards(monkeypatch, {"COM9": board}, [Port("COM9")])
    monkeypatch.setattr(H.SerialLink, "ZERO_WAIT_S", 0.1)
    link = H.SerialLink(say=lambda *_: None)
    try:
        board.silent = True                      # the command is lost on the way
        with pytest.raises(H.HubError, match="did not confirm the Zero"):
            asyncio.run(link.zero())
        assert link.restarted
    finally:
        link.close()


def test_a_pulled_cable_is_an_error_not_a_crash(monkeypatch):
    board, link = _zeroed_link(monkeypatch)
    try:
        board.dead = True
        with pytest.raises(H.HubError, match="no longer connected"):
            asyncio.run(link.health())
        assert not link.connected and link.restarted
    finally:
        link._run = False


def test_damaged_lines_of_every_kind_are_counted_and_change_nothing(monkeypatch):
    board, link = _zeroed_link(monkeypatch)
    try:
        bad0 = link.bad_lines
        lost_sum = HEADER.rsplit(" sum=", 1)[0]
        for line in (HEADER.replace("cpr=2400", "cpr=240"),      # a digit lost: fails its sum
                     HEADER.replace("invalid=0", "invalid=7"),    # a counter changed: fails its sum
                     lost_sum,                                    # the sum itself lost
                     "S,123456,104", "S,1,2,3", ",5000,12,44", "S5000,12,99"):
            board.out += (line + "\n").encode()
        time.sleep(0.3)
        assert link.counts_per_rev == 2400 and link.bad_lines == bad0 + 7 and not link.restarted
        assert asyncio.run(link.health()) == {"missed": 0, "invalid": 0}
    finally:
        link.close()


def test_zero_is_refused_while_recording_and_the_board_gone_ends_the_recording(tmp_path):
    async def body(link, s, url):
        async with s.ws_connect(url + "/ws") as ws:
            await ws.send_json({"k": "start"})
            await ws.receive_json()
            await ws.send_json({"k": "zero"})
            refused = await ws.receive_json()

            async def gone():
                raise H.HubError("the board is no longer connected")
            link.health = gone
            await ws.send_json({"k": "stop"})
            stopped = await ws.receive_json()
            await ws.send_json({"k": "stop"})
            return refused, stopped, await ws.receive_json()
    refused, stopped, again = asyncio.run(_session(tmp_path, body))
    assert refused["k"] == "error" and "Stop first" in refused["text"]
    assert stopped["k"] == "error" and "no longer connected" in stopped["text"]
    assert again["text"] == "nothing is recording" and not [f for f in os.listdir(tmp_path) if f.endswith(".csv")]


def test_board_clock_rate_is_measured_against_the_laptop():
    rng = np.random.default_rng(3)
    true_s = np.arange(0, 20, 0.002)
    for ppm in (0.0, 40.0, -5000.0, 12000.0):
        board_us = 7e6 + true_s * 1e6 * (1 + ppm * 1e-6)
        host_s = 100.0 + true_s + rng.exponential(0.002, len(true_s))        # USB only ever delays
        got = H.board_clock_ppm(board_us, host_s)
        assert abs(got - ppm) < 150.0, (ppm, got)
    assert H.board_clock_ppm(board_us[:1000], host_s[:1000]) is None          # 2 s: too short to say


def test_warnings_say_what_was_seen():
    assert H.health_warnings(0, 0, 2400) == []
    w = H.health_warnings(0, 0, 2400, bad_lines=3, clock_ppm=-8200.0, moved=True)
    assert len(w) == 2 and "3 line(s)" in w[0] and "0.82 % slow" in w[1]
    assert H.health_warnings(0, 0, 2400, clock_ppm=300.0) == []


def test_figures_timed_by_the_page_are_listed_but_not_pooled(tmp_path, monkeypatch):
    import json
    import encoder_delay_test as D
    import encoder_esp32_csv as E
    for name in ("pf1204_001", "pf1204_002", "pf1204_003", "pf1204_004"):
        (tmp_path / f"{name}_phone.json").write_text(json.dumps({"phone_model": "Phone C", "trial": name}))

    class R:
        bound_ms, corr = 2.0, 0.99

    def fake(phone, enc):
        r = R()
        r.delay_ms = {"pf1204_001": 20.0, "pf1204_002": 22.0, "pf1204_003": 60.0, "pf1204_004": -30.0}[phone["trial"]]
        r.flags = {"pf1204_003": ["event_time_not_page_clock"], "pf1204_004": ["coarse_clock", "negative_delay"]}.get(
            phone["trial"], [])
        return r
    monkeypatch.setattr(D, "delay_ms", fake)
    monkeypatch.setattr(E, "read_esp32_csv", lambda path, **_: None)
    rows, models = H.summarise(str(tmp_path))
    assert len(rows) == 4 and rows[2]["delay_ms"] == 60.0 and rows[3]["delay_ms"] == -30.0
    assert (models[0]["n"], models[0]["median_delay_ms"], models[0]["min_delay_ms"], models[0]["max_delay_ms"]) == \
        (2, 21.0, 20.0, 22.0)


# ---------------------------------------------------------------- review 3: the whole path, page to board

def _board_session(tmp_path, monkeypatch, body):
    """The hub's own page protocol against a SerialLink on a stand-in board."""
    board = FakeBoard()
    _boards(monkeypatch, {"COM9": board}, [Port("COM9")])

    async def run():
        link = H.SerialLink(say=lambda *_: None)
        link.loop = asyncio.get_running_loop()
        runner = web.AppRunner(H.make_app(link, str(tmp_path)))
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        try:
            async with ClientSession() as s, s.ws_connect(f"http://127.0.0.1:{port}/ws") as ws:
                async def ask(kind):
                    await ws.send_json({"k": kind})
                    return await ws.receive_json()
                return await body(board, link, ask)
        finally:
            link.close()
            await runner.cleanup()
    return asyncio.run(run())


def test_page_to_board_zero_is_needed_first_and_a_restart_saves_nothing(tmp_path, monkeypatch):
    async def body(board, link, ask):
        first = await ask("start")                   # a hub just started: nothing is known about the count
        zeroed = await ask("zero")
        started = await ask("start")
        await asyncio.sleep(0.3)
        board.tok = 0                                # the board restarts mid-recording
        stopped = await ask("stop")
        again = await ask("start")                   # and the next Start asks for Zero
        await ask("zero")
        ok = await ask("start")
        await asyncio.sleep(0.3)
        return first, zeroed, started, stopped, again, ok, await ask("stop")
    first, zeroed, started, stopped, again, ok, saved = _board_session(tmp_path, monkeypatch, body)
    assert first["k"] == "error" and "press Zero" in first["text"]
    assert zeroed["k"] == "zeroed" and started["k"] == "started"
    assert stopped["k"] == "error" and "restarted during the recording" in stopped["text"]
    assert again["k"] == "error" and "press Zero" in again["text"]
    assert ok["k"] == "started" and saved["k"] == "stopped"
    assert [f for f in os.listdir(tmp_path) if f.endswith(".csv")] == [saved["encoder_file"]]


def test_a_board_that_stops_answering_at_stop_saves_nothing(tmp_path, monkeypatch):
    """Without the header after the recording, a restart since the Zero cannot be ruled out."""
    async def body(board, link, ask):
        await ask("zero")
        await ask("start")
        await asyncio.sleep(0.2)
        board.silent = True
        stopped = await ask("stop")
        return stopped, await ask("stop")
    stopped, again = _board_session(tmp_path, monkeypatch, body)
    assert stopped["k"] == "error" and "stopped answering" in stopped["text"]
    assert again["text"] == "nothing is recording" and not [f for f in os.listdir(tmp_path) if f.endswith(".csv")]


# ---------------------------------------------------------------- review 2026-12-16 (items 1, 2, 3, 5)

def _counting_health(link, invalid):
    """The board's running totals: `invalid[0]` lost edges so far, changed by the test."""
    async def health():
        return {"missed": 0, "invalid": invalid[0]}
    link.health = health


def test_edges_lost_between_the_zero_and_start_refuse_the_start(tmp_path):
    """Item 1: a lost edge while lifting the arm offsets every later angle, outside any recording."""
    async def body(link, s, url):
        lost = [0]
        _counting_health(link, lost)
        async with s.ws_connect(url + "/ws") as ws:
            await ws.send_json({"k": "zero"})
            assert (await ws.receive_json(timeout=5))["k"] == "zeroed"
            lost[0] = 2                                        # two lost while the arm was lifted to 40 deg
            await ws.send_json({"k": "start"})
            refused = await ws.receive_json(timeout=5)
            await ws.send_json({"k": "zero"})
            await ws.receive_json(timeout=5)
            await ws.send_json({"k": "start"})                 # zeroed again: fine
            return refused, await ws.receive_json(timeout=5)
    refused, started = asyncio.run(_session(tmp_path, body))
    assert refused["k"] == "error" and "2 encoder transition(s) were lost since the Zero" in refused["text"]
    assert started["k"] == "started"


def test_zero_is_refused_while_the_arm_moves(tmp_path):
    """Item 2."""
    async def body(link, s, url):
        link._release_us = link.now_us() - 500_000            # swinging
        async with s.ws_connect(url + "/ws") as ws:
            await ws.send_json({"k": "zero"})
            moving = await ws.receive_json(timeout=5)
            link._release_us = None                            # held still
            await asyncio.sleep(0.1)                           # (the made-up board jumps there at once)
            await ws.send_json({"k": "zero"})
            return moving, await ws.receive_json(timeout=5)
    moving, still = asyncio.run(_session(tmp_path, body))
    assert moving["k"] == "error" and "the arm is moving" in moving["text"], moving
    assert still["k"] == "zeroed", still


def test_an_arm_that_ends_still_away_from_its_zero_is_warned_about(tmp_path):
    """Item 1: the end of the recording shows whether counts were lost since the Zero."""
    def hold(link):
        link.angle_deg = lambda t_us: 3.0                      # still, 3 deg from the Zero
    stopped, _ = _record(tmp_path, 2.5, prepare=hold)
    assert any("ended still +3.0 deg from where it was zeroed" in w for w in stopped["warnings"])
    def hang(link):
        link.angle_deg = lambda t_us: 0.0 if t_us > (link._release_us or 1e18) else 40.0
    stopped, _ = _record(tmp_path, 2.5, prepare=hang)
    assert not any("zeroed" in w for w in stopped["warnings"])


def test_a_recording_at_the_time_limit_is_warned_about(monkeypatch, tmp_path):
    monkeypatch.setattr(H, "MAX_RECORD_S", 0.3)
    stopped, _ = _record(tmp_path, 0.8)
    assert any("limit" in w for w in stopped["warnings"])
    with pytest.raises(Exception, match="marked truncated"):                # and the file says so
        read_esp32_csv(tmp_path / stopped["encoder_file"])


def _swing_upload(link, s, url, **extra):
    async def go():
        async with s.ws_connect(url + "/ws") as ws:
            await ws.send_json({"k": "start"})
            await ws.receive_json(timeout=5)
            await asyncio.sleep(0.4)
            await ws.send_json({"k": "stop"})
            name = (await ws.receive_json(timeout=5))["encoder_file"]
        t = [1000.0 + i * 1000 / 60 for i in range(200)]
        phone = {"version": 3, "encoder_file": name, "upload_id": "u1", "phone_model": "pretend",
                 "motion": [[x, 0, 9.8, 0, 0, 0, 0, 0, 0, 0] for x in t],
                 "handler_minus_event_ms": [1.0] * len(t), "exchanges": [], "clock_step_ms": 1.0, **extra}
        async with s.post(url + "/upload", json=phone) as r:
            return name, r.status, await r.json()
    return go()


def test_a_page_that_was_hidden_is_kept_but_not_used(tmp_path):
    """Item 3: a hidden page's motion may stop and restart on a clock that went on."""
    async def body(link, s, url):
        return await _swing_upload(link, s, url, times_page_hidden=1)
    name, status, out = asyncio.run(_session(tmp_path, body))
    stem = name[:-4]
    assert status == 200 and "hidden 1 time(s)" in out["refused"]
    assert (tmp_path / (stem + "_phone.json")).exists() and not (tmp_path / (stem + "_app.jsonl")).exists()
    assert "delay" not in out


def test_the_hidden_check_is_also_in_the_export_and_the_delay_test():
    import encoder_delay_test as D
    import fixture_phone_export as X
    phone = {"times_page_hidden": 2, "motion": [[i * 16.7, 0, 9.8, 0, 0, 0, 0, 0, 0, 0] for i in range(200)],
             "handler_minus_event_ms": [1.0] * 200}
    with pytest.raises(X.PhoneExportError, match="hidden 2"):
        X.motion_rows(phone)
    with pytest.raises(D.DelayTestError, match="hidden 2"):
        D.delay_ms(phone, None)


def test_a_folder_that_cannot_be_written_does_not_lose_the_recording(monkeypatch, tmp_path):
    """Item 5: an OSError at Stop used to kill the page's connection and drop the samples."""
    import encoder_esp32_csv
    spare = tmp_path / "spare"
    spare.mkdir()
    monkeypatch.setattr(H, "SPARE_DIR", str(spare))
    real = encoder_esp32_csv.write_esp32_csv

    def flaky(path, *a, **k):
        if str(spare) not in str(path):
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, *a, **k)
    monkeypatch.setattr(encoder_esp32_csv, "write_esp32_csv", flaky)
    stopped, _ = _record(tmp_path, 0.4)
    assert stopped["k"] == "stopped" and "could not be written" in stopped["warnings"][0]
    assert len(read_esp32_csv(spare / stopped["encoder_file"]).t_s) > 100


def test_an_unexpected_failure_at_stop_is_told_to_every_page(monkeypatch, tmp_path):
    """Item 5: anything else is told to every page, and the page can record again."""
    import encoder_esp32_csv
    monkeypatch.setattr(H, "SPARE_DIR", str(tmp_path))

    def broken(*a, **k):
        raise ValueError("bad value")
    monkeypatch.setattr(encoder_esp32_csv, "write_esp32_csv", broken)

    async def body(link, s, url):
        async with s.ws_connect(url + "/ws") as ws:
            await ws.send_json({"k": "start"})
            await ws.receive_json(timeout=5)
            await asyncio.sleep(0.3)
            await ws.send_json({"k": "stop"})
            told = await ws.receive_json(timeout=5)
            await ws.send_json({"k": "start"})
            return told, await ws.receive_json(timeout=5)
    told, again = asyncio.run(_session(tmp_path, body))
    assert told["k"] == "error" and told["not_saved"] and "ValueError" in told["text"]
    assert again["k"] == "started"
