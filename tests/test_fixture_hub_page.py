"""The hub page's own script, run under Node against a pretend hub (tests/fixture_hub_page_harness.js).

Covers what the page decides by itself: which recording its motion belongs to, when it sends, and
what it offers when sending fails. Not covered, because only a phone has them: the motion sensors,
the screen wake lock, and whether the phone's browser downloads the Save file.
"""
import json
import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
NODE = shutil.which("node")


@pytest.fixture(scope="module")
def page():
    if not NODE:
        pytest.skip("node is not installed")
    out = subprocess.run([NODE, os.path.join(HERE, "fixture_hub_page_harness.js")], capture_output=True, text=True,
                         timeout=60)
    result = json.loads(out.stdout.strip().splitlines()[-1])
    assert "error" not in result, result.get("error")
    return result


def test_an_ordinary_recording_is_sent_once_with_its_motion(page):
    assert page["ordinary"]["uploads"] == [["pf1214_001.csv", 200]]
    assert page["ordinary"]["keep"] is True                       # sent: nothing to save on the phone


def test_after_a_failed_stop_a_missed_start_sends_nothing_under_the_reused_name(page):
    r = page["missed_start_after_failed_stop"]
    assert r["uploads"] == 0 and "missed the start" in r["msg"]


def test_a_refused_second_phone_does_not_offer_a_file_that_would_overwrite_the_first(page):
    r = page["refused_second_phone"]
    assert r["uploads"] == 1 and r["keep"] is True and "was not kept" in r["msg"]


def test_a_missed_stop_followed_by_a_start_still_sends_the_earlier_part(page):
    r = page["missed_stop_then_start"]
    assert r["uploads"] == [["pf1214_003.csv", 200]]
    assert r["msg"].startswith("Recording pf1214_004")            # the new recording's instructions stay on top


def test_a_failed_send_offers_save_and_does_not_cover_the_next_recordings_instructions(page):
    r = page["failed_send"]
    assert r["tries"] >= 2 and r["keep_hidden"] is False
    assert r["msg"].startswith("Recording pf1214_006")
