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


def test_board_lines_are_parsed():
    assert H.parse_line("S,5000123,-41\n") == ("S", 5000123, -41)
    assert H.parse_line("P,17,5000999") == ("P", 17, 5000999)
    kind, h = H.parse_line("# pendulastic-teensy fw=0.1.0 cpr=2400 rate=1000 missed=0")
    assert kind == "H" and h["cpr"] == "2400" and h["fw"] == "0.1.0"


@pytest.mark.parametrize("junk", ["", "S,12", "S,a,b", "hello", "P,1"])
def test_junk_from_the_board_is_ignored(junk):
    assert H.parse_line(junk) is None


def test_trial_names_count_up_and_skip_used_numbers(tmp_path):
    day = datetime.date(2026, 12, 4)
    assert H.next_trial_name(str(tmp_path), day) == "pf1204_001"
    (tmp_path / "pf1204_001.csv").write_text("")
    (tmp_path / "pf1204_007_phone.json").write_text("")
    assert H.next_trial_name(str(tmp_path), day) == "pf1204_008"


def test_serial_link_without_a_board_says_so(monkeypatch):
    from serial.tools import list_ports
    monkeypatch.setattr(list_ports, "comports", lambda: [])
    with pytest.raises(H.HubError, match="no Teensy"):
        H.SerialLink()


def test_certificate_is_made_once(tmp_path):
    a = H.self_signed_cert(str(tmp_path), "192.168.1.20")
    b = H.self_signed_cert(str(tmp_path), "192.168.1.20")
    assert a == b and os.path.getsize(a[0]) > 500


async def _session(tmp_path, body):
    link = H.SimLink(hold_s=2.0)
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


def test_whole_chain_recovers_a_known_phone_delay(tmp_path):
    """A pretend phone with its own clock records a swing 23 ms late. The hub must hand back
    23 ms, within the bound it states, using only the exchanges and the two recordings."""
    DELAY, PHONE_CLOCK = 23.0, 777_000.0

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
    monkeypatch.setattr(E, "read_esp32_csv", lambda path: None)
    rows, models = H.summarise(str(tmp_path))
    assert len(rows) == 4 and rows[3]["refused"] == "no clear peak"
    a, b = models
    assert (a["phone_model"], a["n"], a["median_delay_ms"]) == ("iPhone A", 2, 22.0)
    assert (b["phone_model"], b["n"], b["median_delay_ms"]) == ("iPhone B", 1, 31.0)
