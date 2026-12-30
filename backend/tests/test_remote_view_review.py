"""Attempts to break the live window, found in the independent review: two viewers, a changed picture size, late input."""
import json
import struct
import threading
import time

import attention
import remote_view
from test_remote_view import _FakePage, _stream, clock, env, live  # noqa: F401 - fixtures


def _jpeg(width, height, fill=b"x"):
    size = struct.pack(">BHHB", 8, height, width, 1)
    return b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0" + struct.pack(">H", len(size) + 5) + size + b"\x01\x11\x00" + fill


def test_a_held_request_does_not_undo_a_newer_picture_choice(live):
    """The app asks again when the owner picks another quality and leaves the held request to finish by itself."""
    same = {"If-None-Match": f'"{live.etag}"'}
    held = threading.Thread(target=lambda: live.client.get(live.url + "/frame?wait_ms=2600&q=auto", headers=same))
    held.start()
    time.sleep(0.4)
    live.client.get(live.url + "/frame?q=low&w=720")
    seen = []
    while held.is_alive():
        seen.append((remote_view.session_dir(live.rid) / "view.json").read_text())
        time.sleep(0.05)
    assert seen and {json.loads(s)["q"] for s in seen} == {"low"}


def test_two_viewers_with_other_wishes_do_not_restart_the_stream_all_the_time(clock):
    page, stream = _stream(71)
    stream.start_viewing()
    wishes = (remote_view.view_prefs("low", 720), remote_view.view_prefs("auto", 0))
    for i in range(100):  # ten seconds of two apps taking turns
        remote_view.read_frame(71, prefs=wishes[i % 2])
        clock.t += 0.1
        stream.step_once()
    assert page.cdp.count("Page.startScreencast") < 12
    # One viewer who changes his mind still gets what he asked for last.
    for _ in range(60):
        remote_view.read_frame(71, prefs=wishes[0])
        clock.t += 0.1
        stream.step_once()
    assert stream.prefs["q"] == "low"


def test_input_accepted_just_before_done_still_reaches_the_page():
    rid = attention.request("login", "Example", "https://x.example/", "sign in",
                            profile={"human_help": {"enabled": True, "wait_minutes": 1}, "notifications": {}})
    page = _FakePage()
    late = []

    def wait(ms):  # the app is watching; the last moment of the nap: the text and "I'm done" arrive together
        time.sleep(ms / 1000)
        remote_view.touch_viewer(rid)
        if ms <= 20 and not late:
            late.append(1)
            time.sleep(0.6)
            remote_view.enqueue_command(rid, {"type": "key", "key": "Enter"})
            attention.resolve(rid, "done")

    page.wait_for_timeout = wait
    assert attention.wait(rid, lambda: False, poll=0.5, wait_hook=lambda r: remote_view.session(r, page)) is True
    assert page.pressed == ["Enter"]


def test_a_stream_picture_of_another_shape_is_not_used(clock):
    """A visible browser window smaller than the page would stream a cut picture, and taps would land beside the target."""
    page, stream = _stream(73)  # the page is 1280 x 780
    stream.start_viewing()
    page.cdp.push(_jpeg(960, 585))
    clock.t += 0.1
    stream.step_once()
    assert stream.shown[0] == "cast" and stream.can_cast
    page.cdp.push(_jpeg(960, 420))
    clock.t += 0.1
    stream.step_once()
    assert not stream.can_cast and not stream.cast_on
    page.cdp.jpeg = b"\xff\xd8\xff\xe0whole page"
    clock.t += 0.2
    stream.step_once()
    assert remote_view.read_frame(73)["jpeg"].startswith(b"\xff\xd8\xff\xe0whole page")
