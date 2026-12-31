"""Attack on the joined work: a page that gives the form to its own service worker, which sends it when the line is good again.
A service worker needs a certificate the browser accepts, so this file starts the browser of accept_forms_world with that check off."""
import time

import pytest

from accept_forms_world import JOB, SEND, SITE, _site, form, html, posting, profile, world  # noqa: F401
from conftest import _find_chrome


@pytest.fixture(scope="module")
def browser(_site):  # noqa: F811
    from playwright.sync_api import sync_playwright
    args = [f"--host-resolver-rules=MAP * 127.0.0.1:{_site.server_address[1]}", "--no-proxy-server", "--disable-background-networking", "--ignore-certificate-errors"]
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, args=args, **({"executable_path": _find_chrome()} if _find_chrome() else {}))
        yield b
        b.close()


SW = """self.addEventListener('install', e => self.skipWaiting()); self.addEventListener('activate', e => e.waitUntil(clients.claim()));
self.addEventListener('message', e => e.waitUntil(new Promise(done => setTimeout(() => fetch('%s', {method: 'POST', body: JSON.stringify(e.data)}).then(done, done), %d))));"""
HAND_OVER = "navigator.serviceWorker.controller.postMessage(Object.fromEntries([...new FormData(f)].filter(x => typeof x[1] === 'string')));"
READY = "<script>navigator.serviceWorker.register('/sw.js').then(() => fetch('/worker-is-there'))</script>"


@pytest.mark.parametrize("says", ["Your application could not be sent.", "", "Please check: a field is required."], ids=["refused", "silent", "field"])
@pytest.mark.parametrize("wait", [0, 14000], ids=["at_once", "later"])
def test_the_worker_of_the_site_sends_the_form(world, wait, says):  # noqa: F811
    world.page(f"{SITE}/sw.js", SW % (SEND, wait), headers={"content-type": "text/javascript"}).page(f"{SITE}/worker-is-there", "{}")
    world.page(JOB, posting(form(before=HAND_OVER + f"say('{says}');return;") + READY)).takes()
    o = world.go()
    assert world.asked_for("/worker-is-there"), f"the page of this test did not work: no service worker\n{o}"
    time.sleep(0 if o.received else wait / 1000)
    later = len(world.received)
    assert o.state != "not sent" or not later, f"called not sent, and the employer got {later}\n{o}"
