"""The hub page's own script, run under Node against a pretend hub (tests/fixture_hub_page_harness.js).

Covers what the page decides by itself: which recording its motion belongs to, when it sends, what it
shows, and what it offers when sending fails. Not covered, because only a phone has them: the motion
sensors, the screen wake lock, and whether the phone's browser downloads the Save file.
"""
import json
import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
NODE = shutil.which("node")


def run_page(page_path=None):
    env = dict(os.environ, **({"FIXTURE_PAGE": page_path} if page_path else {}))
    out = subprocess.run([NODE, os.path.join(HERE, "fixture_hub_page_harness.js")], capture_output=True, text=True,
                         timeout=60, env=env)
    result = json.loads(out.stdout.strip().splitlines()[-1])
    assert "error" not in result, result.get("error")
    return result


@pytest.fixture(scope="module")
def page():
    if not NODE:
        pytest.skip("node is not installed")
    return run_page()


def test_an_ordinary_recording_is_sent_once_with_its_motion(page):
    r = page["ordinary"]
    assert r["uploads"] == [["pf1214_001.csv", 200]] and r["keep"] is True and r["msg"] == "pf1214_001 saved."


def test_the_clock_step_is_measured_at_enable_and_each_try_may_take_60_s(page):
    r = page["ordinary"]
    assert r["clock_step_ms"] > 0
    assert 60000 in r["timeouts"]


def test_after_a_failed_stop_a_missed_start_sends_nothing_under_the_reused_name(page):
    r = page["missed_start_after_failed_stop"]
    assert r["uploads"] == [] and "missed the start" in r["msg"]


def test_a_refused_second_phone_does_not_offer_a_file_that_would_overwrite_the_first(page):
    r = page["refused_second_phone"]
    assert r["uploads"] == 1 and r["keep"] is True and "was not kept" in r["msg"]


def test_a_missed_stop_followed_by_a_start_still_sends_the_earlier_part_as_it_was(page):
    r = page["missed_stop_then_start"]
    assert r["uploads"] == [["pf1214_003.csv", 200]]                 # not the 50 samples of the new one
    assert r["msg"].startswith("Recording pf1214_004")                # the new recording's instructions stay on top
    assert r["counter"] != 200                                        # the counter is the new recording's


def test_a_late_failure_is_added_below_and_offers_save(page):
    r = page["late_failure"]
    assert r["tries"] == 3 and r["keep"] is False
    assert r["msg"].startswith("Recording pf1214_006") and "EARLIER RECORDING" in r["msg"] and "could not be sent" in r["msg"]
    assert r["cls"] == ""                                             # the current instructions are not turned red


def test_the_status_check_sends_a_part_whose_stop_was_missed(page):
    r = page["poll_missed_stop"]
    assert r["uploads"] == [["pf1214_007.csv", 200]] and r["msg"] == "pf1214_007 saved."


def test_the_status_check_sends_a_part_whose_stop_and_next_start_were_missed(page):
    r = page["poll_missed_stop_and_start"]
    assert r["uploads"] == [["pf1214_008.csv", 200]] and r["stop_enabled"]


def test_a_status_reply_from_before_start_does_not_end_the_new_recording(page):
    assert page["stale_reply"] == {"uploads": 0, "still_recording": True}


def test_a_second_tap_on_stop_leaves_the_result_on_the_page(page):
    assert page["double_stop"]["same"]


def test_the_status_check_does_not_send_a_part_the_hub_did_not_save(page):
    r = page["poll_ended_unsaved"]
    assert r["uploads"] == [] and "without being saved" in r["msg"]


def test_a_late_stop_after_the_status_check_sent_the_part_does_not_send_it_again(page):
    assert page["stop_after_poll"]["uploads"] == [["pf1214_014.csv", 200]]


def test_a_restart_under_the_same_name_does_not_take_the_failed_recordings_motion(page):
    r = page["missed_failure_and_restart"]
    assert r["uploads"] == [] and "missed the start" in r["msg"]


def test_a_second_tap_on_start_cannot_cover_the_instructions(page):
    r = page["double_start"]
    assert r["greyed"] and r["msg"].startswith("Recording pf1214_016") and r["cls"] == ""


def test_a_refused_start_can_be_pressed_again(page):
    assert page["refused_start"]["start_enabled"]


def test_a_phone_without_motion_enabled_is_warned_in_red_and_the_laptop_is_not(page):
    phone, laptop = page["no_enable"]["phone"], page["no_enable"]["laptop"]
    assert phone[0] == "bad" and "Tap Enable motion" in phone[1]
    assert laptop[0] == "" and "Tap Enable motion" not in laptop[1]
