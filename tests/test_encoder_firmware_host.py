"""The logger sketch itself, built for the desktop against a stand-in Arduino core
(tests/firmware_host) and run. This checks the sketch's logic - counting, the sample clock,
the health counters, the commands - not a real board's electronics or timing.

Needs a C++ compiler: g++ or clang++, or `pip install ziglang`. Skipped without one."""
import importlib.util
import os
import shutil
import subprocess
import sys

import numpy as np
import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

import encoder_fixture_hub as H  # noqa: E402


def _compiler():
    for name in ("g++", "clang++"):
        if shutil.which(name):
            return [name]
    if importlib.util.find_spec("ziglang"):
        return [sys.executable, "-m", "ziglang", "c++"]
    return None


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    cc = _compiler()
    if cc is None:
        pytest.skip("no C++ compiler (g++, clang++ or the ziglang package)")
    exe = str(tmp_path_factory.mktemp("fw") / ("harness.exe" if os.name == "nt" else "harness"))
    subprocess.run(cc + ["-std=c++17", "-Wall", "-Wextra", "-Werror", "-x", "c++",
                         "-I", os.path.join(ROOT, "tests", "firmware_host"),
                         "-I", os.path.join(ROOT, "fixture_firmware", "encoder_logger"),
                         os.path.join(ROOT, "tests", "firmware_host", "harness.cpp"), "-o", exe], check=True)

    def run(scenario):
        text = subprocess.run([exe, scenario], check=True, capture_output=True, text=True).stdout
        lines = text.splitlines()
        res = {ln.split(",")[1]: int(ln.split(",")[2]) for ln in lines if ln.startswith("R,")}
        return [ln for ln in lines if not ln.startswith("R,")], res
    return run


def samples(lines):
    got = [H.parse_line(ln) for ln in lines]
    # The check sum is made in C++ on the board and checked in Python on the laptop: every line
    # the real sketch sends must pass, or the two disagree about how it is worked out.
    assert not [ln for ln, g in zip(lines, got) if g in (("X",), ("L",))]
    return np.array([(g[1], g[2]) for g in got if g and g[0] == "S"], dtype=np.int64)


def test_every_edge_is_counted_in_both_directions(harness):
    lines, r = harness("count")
    assert r["after_forward"] == 1000 and r["count"] == 600 and r["invalid"] == 0
    s = samples(lines)
    assert abs(s[-1, 1] - 600) <= 6 and np.abs(np.diff(s[:, 1])).max() <= 6   # the stream follows the count


def test_a_lost_edge_is_counted_as_invalid_not_guessed(harness):
    _, r = harness("glitch")
    # 10 steps forward; a jump of two, counted as invalid and added neither way; the stand-in
    # encoder's next step back onto its own sequence reads as one step backward; then 9 forward.
    assert r["invalid"] == 1 and r["count"] == 18


def test_samples_come_at_the_stated_rate_with_true_time_stamps(harness):
    lines, r = harness("stream")
    kind, h = H.parse_line(lines[0])
    assert kind == "H" and h["rate"] == "1000" and h["cpr"] == "2400" and h["cfg"] == "default"
    assert H.firmware_version(h) >= H.FIRMWARE_MIN
    t = samples(lines)[:, 0]
    assert len(t) >= 48 and r["missed"] == 0
    assert np.abs(np.diff(t) - 1000).max() <= 80                         # the stand-in loop takes 40 us a turn
    assert abs((t[-1] - t[0]) / (len(t) - 1) - 1000) < 2                 # and the rate does not drift


def test_time_is_continuous_across_the_board_clock_wrap(harness):
    lines, r = harness("wrap")
    raw = samples(lines)[:, 0]
    assert raw.max() < 2 ** 32 and np.any(np.diff(raw) < 0)              # the wire value does wrap
    clock = H.MicrosClock()
    full = np.array([clock.sample(int(v)) for v in raw])
    assert np.all(np.diff(full) > 0) and np.abs(np.diff(full) - 1000).max() <= 80 and r["missed"] == 0


def test_a_held_up_loop_is_counted_and_not_made_up_with_a_burst(harness):
    lines, r = harness("stall")
    t = samples(lines)[:, 0]
    assert r["missed"] == 25
    d = np.diff(t)
    # One hole. Afterwards it is back on its original grid: at most one short step, never a burst.
    assert d.max() > 25_000 and np.sum(d > 2000) == 1 and np.sum(d < 900) <= 1


def test_commands(harness):
    lines, r = harness("commands")
    s = samples(lines)
    ping = [H.parse_line(ln) for ln in lines if ln.startswith("P,")]
    assert len(ping) == 1 and ping[0][1] == 42
    k = lines.index(next(ln for ln in lines if ln.startswith("P,")))
    before = H.parse_line(lines[k - 1])[1]
    assert 0 < ping[0][2] - before < 1100                                # stamped when it arrived
    assert r["after_zero"] == 0
    zero = [H.parse_line(ln) for ln in lines if ln.startswith("Z,")]
    assert len(zero) == 1 and zero[0][1] == 2000000000                         # the hub's number, confirmed
    heads = [H.parse_line(ln)[1] for ln in lines if ln.startswith("#")]
    assert heads[0]["tok"] == "0" and heads[-1]["tok"] == "2000000000"         # 0 at start: how a restart shows
    assert all("sum" in h for h in heads)                                # and every header passed its check
    assert sum(ln.startswith("E,bad pins") for ln in lines) == 4         # the light, a repeat, one pin, no such pin
    assert "A,4,5,stored" in lines
    assert (r["pin_a"], r["pin_b"], r["count"]) == (4, 5, -12)           # new pins count; old ones do not
    kind, h = H.parse_line([ln for ln in lines if ln.startswith("#")][-1])
    assert (h["pins"], h["cfg"]) == ("4,5", "stored")
    assert len(s) > 10


def test_pin_search_reports_moving_pins_and_leaves_the_board_as_found(harness):
    lines, r = harness("find")
    found = [H.parse_line(ln) for ln in lines if ln.startswith("F,")]
    assert found[-1] == ("F", None, None)
    seen = {f[1]: f[2] for f in found[:-1]}
    assert set(seen) == {2, 3, 6, 7, 9} and 13 not in seen               # never the light
    assert H.choose_pins(sorted(((p, n) for p, n in seen.items()), key=lambda x: -x[1])) == (6, 7)
    assert r["mode_pin6_after"] == 0 and r["mode_pin2_after"] == 2       # pull-ups off again, except the encoder's
    assert r["missed"] == 0                                              # the 5 s search is not 5000 missed samples
    assert r["count"] == 99 and r["invalid"] == 0                        # the encoder went on counting meanwhile
    t = samples(lines)[:, 0]
    assert np.diff(t).max() > 4_000_000 and np.diff(t)[-3:].max() < 1100  # the stream resumes at its rate


def test_stored_pins_are_used_and_bad_stored_pins_are_not(harness):
    lines, r = harness("stored")
    assert (r["pin_a"], r["pin_b"]) == (4, 5) and "cfg=stored" in lines[0]
    lines, r = harness("stored_bad")
    assert (r["pin_a"], r["pin_b"]) == (2, 3) and "cfg=default" in lines[0]
