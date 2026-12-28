"""Original employer fields stay authoritative when the UI shows English help."""
import json
import pytest

import attention
import career_apply_browser as browser
import career_apply_decide as decide
import career_apply_fields as fields
import form_qa
import question_english as en


@pytest.mark.parametrize("label,key", [
    ("Imię i nazwisko*", "name"), ("Imię", "first"), ("Nazwisko *", "last"),
    ("Nombre completo", "name"), ("Prénom", "first"), ("Vollständiger Name", "name"),
    ("Adres e-mail", "email"), ("Numer telefonu", "phone"),
])
def test_use_existing_facts_for_exact_labels(label, key):
    d = {"label": label, "kind": "text", "required": True}
    assert fields.intent(d) == key
    assert decide.decide(d, {key: "provided"}, {})[:2] == ("fill", "provided")
    assert en.field_intent(label + " innej osoby") is None


def test_only_a_resume_control_gets_the_resume():
    assert fields.intent({"kind": "file", "label": "Lebenslauf hochladen"}) == "resume"
    assert fields.intent({"kind": "file", "label": "Passport", "name": "resume"}) is None


def test_english_display_does_not_change_the_original_or_the_choices(monkeypatch):
    monkeypatch.delenv("JOBHUB_API_TOKEN", raising=False)
    q = ("*Zgadzam się na przetwarzanie moich danych osobowych przez Example Sp. z o.o. w celu realizacji "
         "procesu rekrutacji. Wyrażenie zgody jest dobrowolne, ale niezbędne do realizacji procesu rekrutacji.")
    with attention.question_meta(q, choices=["Tak", "Nie"]):
        rid = attention.request("question", "example", "", q, profile={"human_help": {"enabled": True}})
    original = attention.get(rid)
    assert original["qkey"] == original["reason"] == q
    display = attention.pending()[0]
    assert "voluntary but necessary" in display["reason"] and q in display["reason"]
    assert json.loads(display["expect"])["choices"] == ["Tak", "Nie"]
    assert not en.english(q.replace("dobrowolne", "obowiązkowe"))
    assert attention.answer(rid, "Tak")
    assert attention.wait_value(rid) == "Tak"


def test_existing_prompt_translation_and_options_are_kept_on_pending_screen(monkeypatch):
    q = "Imię i nazwisko*"
    monkeypatch.setattr(form_qa, "pending", lambda: [{"id": 432, "question": q, "options": []}])
    display = form_qa.pending_for_display()[0]
    assert display["original_question"] == q and "Full name" in display["question"]
    assert display["id"] == 432 and display["options"] == []


def test_model_display_only_no_fallback_or_private_data(monkeypatch):
    import llm
    monkeypatch.setattr(llm, "cfg", lambda: {"provider": "openai", "base_url": "https://api.groq.com/openai/v1",
                                            "model": "openai/gpt-oss-20b", "fallback_provider": "other"})
    monkeypatch.setattr(llm, "available", lambda c: (True, ""))
    calls = []

    def stub(prompt, cfg, retries):
        assert not cfg["fallback_provider"] and retries == 0
        calls.append(prompt)
        return {"english": "Which working hours do you prefer?"}

    monkeypatch.setattr(llm, "chat_json", stub)
    en._translate.cache_clear()
    try:
        for private in ["Czy znasz ten token?", "Czy masz adres e-mail?", "¿Visita https://example.test?",
                        "Select an option", "Czy numer to 1234567?", "Imię i nazwisko*"]:
            en.english(private, allow_model=True)
        assert calls == []
        assert en.english("Jakie godziny preferujesz?", allow_model=True) == "Which working hours do you prefer?"
        # No script allowlist. Include Latin text without accents, and unrelated scripts.
        for prompt in ("Jam kerja apa yang Anda sukai?", "ما ساعات العمل التي تفضلها؟", "希望する勤務時間は？",
                       "आप किस समय काम करना पसंद करते हैं?", "Кое работно време предпочитате?"):
            assert en.english(prompt, allow_model=True) == "Which working hours do you prefer?"
        assert len(calls) == 6
        monkeypatch.setattr(llm, "cfg", lambda: {"provider": "none"})
        assert not en.english("Jakie godziny preferujesz?", allow_model=True)
    finally:
        en._translate.cache_clear()


def test_no_repeat_of_skipped_question_in_a_single_run(monkeypatch):
    calls = []
    monkeypatch.setattr(attention, "ask_value", lambda *a, **k: calls.append(a[3]))
    ask = browser.make_user_asker({}, {"company": "Example"})
    ask("Device type", ["Home", "Work"])
    ask("Other field", [])
    ask("Device type", ["Home", "Work"])
    assert len(calls) == 2
    ask("Device type", ["Home", "Mobile"])
    assert len(calls) == 3


@pytest.mark.parametrize("raw,expected", [
    ("+44 20 7946 0000", "2079460000"), ("0044 20 7946 0000", "2079460000"),
    ("020 7946 0000", "02079460000"), ("+1 202 555 0100", "2025550100"),
])
def test_national_phone_respects_country_split(raw, expected):
    d = {"kind": "text", "label": "Phone Number *", "autocomplete": "section-personal tel-national", "required": True}
    assert decide.decide(d, {"phone": raw}, {})[:2] == ("fill", expected)
    assert decide.decide(dict(d, maxlength=6), {"phone": raw}, {})[0] == "unresolved"
    assert decide.decide(dict(d, autocomplete="tel"), {"phone": raw}, {})[:2] == ("fill", raw)


def test_cisco_privacy_is_not_one_marketing_multiselect():
    from conftest import launch_chromium
    from contextlib import contextmanager
    with contextmanager(launch_chromium)() as b:
        page = b.new_page()
        page.set_content("""<form><fieldset><legend>You are applying for - Cloud Engineer</legend>
        <label><input type=checkbox name=sms>Send SMS Messages</label>
        <label><input type=checkbox name=email>Send Emails</label>
        <label><input type=checkbox name=wa>Send WhatsApp</label>
        <label><input type=checkbox required name=privacy>I acknowledge and agree to my personal data being collected</label>
        </fieldset></form>""")
        descs = browser._collect(page)
        assert len(descs) == 4
        assert not decide._group_checkbox_members(descs)
        assert [fields.intent(d) for d in descs[:3]] == ["marketing"] * 3
        assert all(decide.decide(d, {}, {})[0] == "skip" for d in descs[:3])
        assert descs[-1]["required"]
        page.close()
