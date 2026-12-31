"""The join: an employer that refuses the sign-up. The application stops honestly and the owner reads the site's own words."""
import pytest

from accept_world import Site, World
from conftest import launch_chromium


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture
def world(tmp_path, monkeypatch):
    return lambda **options: World(monkeypatch, tmp_path / "app", Site(tmp_path / "site.json", **options))


@pytest.mark.parametrize("plain", [False, True], ids=["covered", "typed_text_given_back"])
@pytest.mark.parametrize("first_step", [False, True], ids=["own_page", "first_step"])
def test_a_refused_sign_up_is_told_in_the_words_of_the_site(world, browser, first_step, plain):
    w = world(down=True, shows_typed=plain, **({"sign_up": "step_one", "wall": "step_one"} if first_step else {}))
    t = w.apply(browser)
    assert t["state"] not in ("applied", "form_unconfirmed") and not w.site.applications and w.site.sign_ups
    assert "could not create your account" in t["result"]["reason"].lower(), (t["state"], t["result"]["reason"], t["result"].get("reason_code"))
    assert not [a["reason"] for a in w.asked if "password *" in a["reason"].lower()]
