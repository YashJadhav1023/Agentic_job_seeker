"""One English form for a question whatever its spelling or language, and a low confidence whenever that is not certain."""
import re
import time

import pytest

import core
import form_qa
import question_canonical as qc
import question_canonical_data as data
from career_apply_fields import intent

YN = ("Yes", "No")


@pytest.fixture(autouse=True)
def own_words(monkeypatch):
    monkeypatch.setattr(core, "load_profile", lambda: {})
    qc._LEARNED.clear()


def canon(question, options=(), **context):
    return qc.canonical(question, options, context or None)


def same(question):
    """The comparison form_qa already makes between two questions."""
    return form_qa.canonical_question(question)


# ------------------------------------------------------------------------------------------------ spelling
@pytest.mark.parametrize("written,meant", [
    ("How many years of experiance do you have in Kuberntes?", "How many years of experience do you have in Kubernetes?"),
    ("How many yrs of exp do you have in k8s?", "How many years of experience do you have in Kubernetes?"),
    ("How many yeers of expereince do you have with Terrafrom and Dokcer ?", "How many years of experience do you have with Terraform and Docker?"),
    ("YOE in AWS", "years of experience in AWS"),
    ("No. of years of experience in AWS", "Number of years of experience in AWS"),
    ("Totl yrs of exprience", "Total years of experience"),
    ("noticeperiod", "Notice period"), ("NoticePeriod *", "Notice period"), ("notice_period", "Notice period"), ("Notice Peroid", "Notice period"),
    ("Whatisyournoticeperiod", "What is your notice period?"),
    ("Pleaseeee enter ur notice period", "Please enter your notice period"),
    ("Curent Comapny Name", "Current company name"), ("Current organisation", "Current company"), ("Present employer", "Current employer"),
    ("Passing year", "Graduation year"), ("Year of passing *", "Graduation year"), ("Mobile no.", "Mobile number"), ("DOB", "Date of birth"),
    ("ECTC", "Expected CTC"), ("Curr. CTC", "Current CTC"), ("Exp. salary", "Expected salary"), ("What is your expeted salery?", "What is your expected salary?"),
    ("Do you have a valid driving licence?", "Do you have a valid driving license?"),
    ("Are you legaly authorised to work in India?", "Are you legally authorized to work in India?"),
    ("Do you have experiencee with Azuer?", "Do you have experience with Azure?"),
    ("Do you have experience with Java Script?", "Do you have experience with JavaScript?"),
    ("Willing to relocate to Banglore?", "Willing to relocate to Bangalore?"),
    ("Do you have 5years of experience?", "Do you have 5 years of experience?"),
    ("EXPERINCE IN KUBERNETES", "Experience in Kubernetes"),
    ("What is your nationalty ?", "What is your nationality?"),
    ("Preferred   location  :", "Preferred location"), ("Total Exprience in yrs", "Total experience in years"), ("What is your Linkdin profile?", "What is your Linkedin profile?"),
])
def test_spelling_and_short_forms(written, meant):
    got = canon(written)
    assert got.text.casefold().strip(" ?.") == meant.casefold().strip(" ?.")
    assert got.language == "en" and got.usable and got.original == written


@pytest.mark.parametrize("text,fixed", [
    ("ImiÄ™ i nazwisko", "Full name"), ("PrÃ©nom", "First name"), ("KÃ¼ndigungsfrist", "Notice period"),
    ("à¤†à¤ªà¤•à¤¾ à¤¨à¤¾à¤®", "Full name"), ("What is your &quot;notice&#32;period&quot;?", 'What is your "notice period"?'),
    ("Imi\ufffd i nazwisko", "Full name"), ("notice\u200b period", "notice period"), ("Ｎｏｔｉｃｅ ｐｅｒｉｏｄ", "Notice period"),
])
def test_broken_encoding_is_repaired(text, fixed):
    assert canon(text).text == fixed and canon(text).usable


SAME_LETTERS = ("java javascript c c++ c# gcp gcc sap sas azure azul react redux not now nor non scala scale spark spring podman postman kafka flask flink "
                "redis helm vault mysql mssql nosql gitlab github openstack openshift aks eks ecs gke rust ruby r go").split()


@pytest.mark.parametrize("word", SAME_LETTERS)
def test_short_and_technical_words_are_never_changed_into_a_neighbour(word):
    for shown in (word, word.upper(), word.capitalize()):
        text = f"Do you have experience with {shown}?"
        got = canon(text)
        assert got.text == text and got.confidence == 1 and not got.corrections


def test_no_repair_joins_two_known_names():
    names = [w for w in data.SKILLS | qc._COUNTRY_WORDS | data.NEGATIONS if re.fullmatch(r"[a-z]+", w)]
    vocabulary = qc._vocabulary()
    assert all(w in vocabulary.known for w in data.WORDS | data.NEGATIONS | {n for n in names if n in data.SKILLS})
    for real in ("contrast", "counties", "steam", "string", "latter", "containing", "quiet"):
        assert canon(f"Describe the {real} of it").text == f"Describe the {real} of it"


@pytest.mark.parametrize("text", [
    "Do you nto require sponsorship?", "Are you unwiling to relocate?", "Do you have nott worked here?", "Are you notwilling to travel?", "Can you work withot a visa?",
    "Are you authorized to work in Austrlia?",  # one letter from Australia and from Austria
])
def test_a_word_that_may_negate_or_may_be_two_names_lowers_the_confidence(text):
    got = canon(text)
    assert not got.usable and got.reasons
    assert got.text.split()[1:3] == text.split()[1:3]  # nothing was guessed


@pytest.mark.parametrize("text", [
    "Have you worked for Rolex?", "Have you previously worked for Experien?", "Are you employed by Compani Ltd?", "Interest Picker", "Have You Ever Worked At Tecnical Group?",
    "Exp date of visa", "10th passing year", "Is your answer no?", "Do you have experience with GCP or GCC?", "Are you now working?",
])
def test_names_and_other_meanings_stay_as_written(text):
    assert canon(text).text == text


def test_a_company_name_from_the_context_is_not_corrected():
    assert canon("Are you interested in Strateg?", company="Strateg").text == "Are you interested in Strateg?"


def test_saved_questions_teach_words_but_not_their_own_typos():
    assert canon("Experience with kubevirt operater", known=["Do you know kubevirt?"], skills=[]).text.startswith("Experience with kubevirt")
    assert canon("Your experiance", known=["Your experiance", "Total experiance"], skills=[]).text == "Your experience"
    assert canon("Years of experience with crossplain", known=[], skills=["crossplane"]).text.endswith("crossplane")
    form_qa.remember("Skill experience years: kyverno", "1")
    qc._LEARNED.clear()
    assert canon("Years of experience with kyvreno").text == "Years of experience with kyverno"


# ------------------------------------------------------------------------------------------------ languages
SLOTS = {
    "skills": {"de": "Kubernetes und Docker", "fr": "Kubernetes et Docker", "es": "Kubernetes y Docker", "pt": "Kubernetes e Docker", "it": "Kubernetes e Docker",
               "nl": "Kubernetes en Docker", "pl": "Kubernetes i Docker", "hi": "Kubernetes और Docker", "hi-Latn": "Kubernetes aur Docker"},
    "country": {"de": "Deutschland", "fr": "France", "es": "España", "pt": "Brasil", "it": "Italia", "nl": "Nederland", "pl": "Polsce", "hi": "भारत", "hi-Latn": "India"},
    "city": {"de": "München", "fr": "Lyon", "es": "Sevilla", "pt": "Porto", "it": "Milano", "nl": "Utrecht", "pl": "Warszawie", "hi-Latn": "Pune"},
    "language": {"de": "Englisch", "fr": "anglais", "es": "inglés", "pt": "inglês", "it": "inglese", "nl": "Engels", "pl": "angielsku", "hi": "अंग्रेजी", "hi-Latn": "english"},
    "company": dict.fromkeys(data.LANGUAGES, "Acme"), "pay": {},
}


def example(phrase):
    """One question that a table pattern stands for: the first alternative everywhere, without the optional parts."""
    source = phrase.source
    while re.search(r"\[[^\[\]]*\]", source):
        source = re.sub(r"\[[^\[\]]*\]", " ", source)
    while re.search(r"\([^()]*\)", source):
        source = re.sub(r"\(([^()|]*)[^()]*\)", r" \1 ", source)
    source = source.split("|")[0]
    return " ".join(re.sub(r"\{(\w+)\}", lambda m: SLOTS[m[1]].get(phrase.language, ""), source).split())


@pytest.mark.parametrize("language", data.LANGUAGES)
def test_every_table_entry_is_found_and_agrees_with_its_source(language):
    wrong = []
    for phrase in qc._phrases()[language]:
        text = example(phrase)
        got = canon(text, language=language)
        slots = {k: qc._fold(v[language]) for k, v in SLOTS.items() if "{" + k + "}" in phrase.english and language in v}
        expected = qc._fill(phrase.english, slots, language, text, qc._vocabulary())
        consent = got.category == "consent"
        if got.text.casefold() != (expected or "").casefold() or got.language != language or got.reasons and not consent or got.usable == consent:
            wrong.append((text, got, expected))
    assert not wrong, wrong[:5]


@pytest.mark.parametrize("foreign,english", [
    ("Wie viele Jahre Erfahrung haben Sie mit Kubernetes, Docker?", "How many years of experience with Docker and Kubernetes?"),
    ("Haben Sie Erfahrung mit Docker oder Podman?", "Do you have experience with Podman or Docker?"),
    ("Combien d'années d'expérience avez-vous avec Terraform ?", "Years of experience in Terraform"),
    ("¿Cuántos años de experiencia tienes en Kubernetes y Docker?", "How many years of experience with Kubernetes, Docker ?"),
    ("Quantos anos de experiência você tem com Java?", "How many years of experience do you have with Java?"),
    ("Quanti anni di esperienza hai con C#?", "How many years of experience do you have in C#?"),
    ("Hoeveel jaar ervaring heb je met Kubernetes?", "How many years of experience do you have in Kubernetes?"),
    ("Ile lat doświadczenia masz w pracy z Docker?", "How many years of experience do you have in Docker?"),
    ("क्या आपको Python में अनुभव है?", "Do you have experience with Python?"),
    ("Aapke paas AWS mein kitne saal ka experience hai?", "How many years of experience do you have in AWS?"),
    ("Are you atleast 18 years old?".replace("atleast", "at least"), "Are you 18 years of age or older?"),
    ("Sind Sie mindestens 18 Jahre alt?", "Are you 18 years of age or older?"), ("Czy masz ukończone 18 lat?", "Are you 18 years of age or older?"),
    ("Ab wann können Sie anfangen?", "What is your earliest start date?"), ("Anrede", "Salutation"),
    ("Wohnen Sie derzeit in Bangalore?", "Are you currently based in Bengaluru?"),
])
def test_form_qa_reads_the_translation_as_the_same_question(foreign, english):
    got = canon(foreign)
    assert got.usable and same(got.text) == same(english) is not None


@pytest.mark.parametrize("label,name", [
    ("Kündigungsfrist", "notice"), ("Quel est votre préavis ?", "notice"), ("Oczekiwania finansowe", "expected_ctc"), ("Aapka current ctc kitna hai?", "current_ctc"),
    ("Imię", "first"), ("Cognome", "last"), ("Numer telefonu komórkowego", "phone"), ("Correo electrónico", "email"), ("Sind Sie bereit umzuziehen?", "relocate"),
    ("Benötigen Sie Visa-Sponsoring?", "sponsorship"), ("Êtes-vous autorisé(e) à travailler en France ?", "work_auth"), ("Code postal", "postal_code"),
    ("Wie haben Sie von dieser Stelle erfahren?", "hear"), ("Datum der Geburt", None), ("Staatsangehörigkeit", "demographic"),
])
def test_existing_intents_understand_the_translation(label, name):
    got = canon(label)
    if name is None:
        assert not got.usable and got.source == "none"
    else:
        assert got.usable and intent({"kind": "text", "label": got.text}) in (name, "nationality" if name == "demographic" else name)


@pytest.mark.parametrize("a,b", [
    ("Haben Sie Erfahrung mit Docker und Podman?", "Haben Sie Erfahrung mit Docker oder Podman?"),
    ("Haben Sie Erfahrung mit Java?", "Haben Sie Erfahrung mit JavaScript?"),
    ("Aktuelles Gehalt", "Gehaltsvorstellung"),
    ("Gehaltsvorstellung (brutto pro Jahr)", "Gehaltsvorstellung (netto pro Jahr)"),
    ("Gehaltsvorstellung (brutto pro Jahr)", "Gehaltsvorstellung (brutto pro Monat)"),
    ("Oczekiwania finansowe (PLN)", "Oczekiwania finansowe (EUR)"),
    ("Sind Sie berechtigt in Deutschland zu arbeiten?", "Sind Sie berechtigt in Österreich zu arbeiten?"),
    ("Benötigen Sie Visasponsoring?", "Benötigen Sie jetzt oder in Zukunft Visasponsoring?"),
    ("Sprechen Sie Englisch?", "Sprechen Sie Deutsch?"),
    ("Hai lavorato in precedenza per Acme?", "Hai lavorato in precedenza per Beta?"),
    ("Wie viele Jahre Berufserfahrung haben Sie?", "Wie viele Jahre relevante Berufserfahrung haben Sie?"),
    ("Wohnen Sie derzeit in Köln?", "Sind Sie bereit nach Köln umzuziehen?"),
])
def test_different_questions_stay_different(a, b):
    assert canon(a).text != canon(b).text and canon(a).usable and canon(b).usable


@pytest.mark.parametrize("text", [
    "Haben Sie keine Erfahrung mit Docker?", "Sind Sie nicht bereit umzuziehen?", "Vous n'avez pas besoin d'un parrainage pour un visa ?", "¿No está dispuesto a reubicarse?",
    "Czy nie wymagasz sponsorowania wizy?", "क्या आपको Python में अनुभव नहीं है?", "Haben Sie Erfahrung mit Docker und Vertriebssteuerung?",
    "Wie viele Monate Erfahrung haben Sie mit Docker?", "Sind Sie unter 18 Jahre alt?", "Sind Sie bereit, nach Berlin oder München umzuziehen?",
    "Haben Sie Erfahrung mit Docker, sofern vorhanden?",
])
def test_negated_extended_or_unknown_questions_are_not_translated_by_a_table(text):
    got = canon(text)
    assert not got.usable and got.source == "none"


def test_foreign_typos_are_repaired_only_inside_a_complete_known_question():
    assert canon("Geburtsdatm").text == "Date of birth" and canon("Wie viele Jahre Erfahurng haben Sie mit Dokcer?").text.startswith("How many years of experience")
    assert canon("Verfuegbar ab").text == "Earliest start date" and canon("Kuendigungsfrist").text == "Notice period"
    assert not canon("Kundigungsschutz").usable


def test_legal_age_is_not_turned_into_a_number():
    assert canon("Czy jesteś pełnoletni?").text == canon("Sind Sie volljährig?").text == "Are you of legal age?"


def test_two_languages_in_one_label():
    got = canon("日本での就労資格はありますか？Are you authorized to work in Japan? *")
    assert got.text == "Are you authorized to work in Japan?" and got.source == "bilingual" and got.usable
    assert canon("Nombre completo / Full name").text == "Full name" and canon("Vorname (First name)").text == "First name"
    assert not canon("日本での就労資格がないですか？Are you authorized to work in Japan?").usable  # the Japanese half is negated
    assert not canon("Vorname / Last name").usable
    assert canon("Postal Code / Zip Code / Pin Code / EIR Code").text == "Postal Code / Zip Code / Pin Code / EIR Code"


def test_same_word_in_two_languages_needs_the_choices_to_decide():
    assert canon("Land").text == "Country"
    assert canon("Name").text == "Name" and canon("Position").confidence == 1
    assert qc.options_language(["Tak", "Nie"]) == "pl" and qc.options_language(["Ja", "Nie"]) != "pl"


# ------------------------------------------------------------------------------------------------ consent and categories
def test_consent_from_another_text_is_never_usable():
    for text in ("Wyrażam zgodę na przetwarzanie moich danych osobowych", "J'accepte le traitement de mes données personnelles",
                 "I agre to the privacy polcy of Acme"):
        got = canon(text)
        assert got.category == "consent" and not got.usable
    assert canon("I agree to the privacy policy of Acme").confidence == 1


def test_categories():
    assert canon("Are you authorized to work in India?").category == "legal" and canon("Geschlecht").category == "protected"
    assert canon("Notice period").category == ""


# ------------------------------------------------------------------------------------------------ options
@pytest.mark.parametrize("options,english,index", [
    (["Tak", "Nie"], "No", 1), (["Ja", "Nein"], "Yes", 0), (["Oui", "Non"], "Yes", 0), (["Sí", "No"], "Yes", 0), (["Sim", "Não"], "No", 1), (["Ja", "Nee"], "No", 1),
    (["हाँ", "नहीं"], "Yes", 0), (["Haan", "Nahi"], "No", 1), (["Ano", "Ne"], "Yes", 0), (["はい", "いいえ"], "No", 1), (["Да", "Нет"], "Yes", 0),
    ([{"text": "Bitte wählen"}, {"text": "Ja"}, {"text": "Nein"}], "No", 2), (["Herr", "Frau", "Divers"], "Mr", 0), (["Männlich", "Weiblich", "Keine Angabe"], "Prefer not to say", 2),
    (["1-2 Jahre", "3-5 Jahre", "mehr als 5 Jahre"], "3-5 years", 1), (["1 mois", "2 mois", "3 mois"], "2 months", 1), (["od zaraz", "1 miesiąc", "3 miesiące"], "3 months", 2),
    (["Indien", "Deutschland"], "India", 0), (["Yes", "No"], "No", 1),
    (["Tak", "Nie", "Nie dotyczy"], "Yes", None), (["Ja, unter Bedingungen", "Ja", "Nein"], "Maybe", None), (["Tak", "Tak"], "Yes", None), (["Oui", "Non"], "", None),
])
def test_an_option_is_chosen_by_meaning(options, english, index):
    assert qc.pick_option(options, english) == index


def test_options_are_returned_in_english():
    assert canon("Czy wymagasz sponsorowania wizy?", ["Tak", "Nie"]).options == ("Yes", "No")
    assert canon("Are you willing to relocate?", YN).options == YN
    assert canon("Kündigungsfrist", ["sofort", "4 Wochen", "nach Vereinbarung"]).options == ("Immediately", "4 weeks", "")
    assert qc.option_english("Nie", "de") == "Never" and qc.option_english("Nie", "pl") == "No"
    assert qc.option_english("ein Monat", "de") == "1 month"


# ------------------------------------------------------------------------------------------------ model translation
@pytest.fixture
def model(monkeypatch):
    """A stand-in for the approved provider: replies by question, counts calls."""
    import llm
    state = {"replies": {}, "calls": [], "model": "openai/gpt-oss-20b"}
    monkeypatch.setattr(llm, "cfg", lambda *a: {"provider": "openai", "base_url": "https://api.groq.com/openai/v1", "model": state["model"]})
    monkeypatch.setattr(llm, "available", lambda c: (True, ""))

    def chat(prompt, cfg, retries):
        state["calls"].append(prompt)
        reply = next((v for k, v in state["replies"].items() if k in prompt), "")
        if isinstance(reply, Exception):
            raise reply
        return {"english": reply}
    monkeypatch.setattr(llm, "chat_json", chat)
    return state


ASK = {"allow_model": True, "known": (), "skills": ()}
POLISH = "Jakie masz doświadczenie z monitoringiem w Prometheus?"


def test_model_is_only_used_when_allowed_and_its_answer_is_kept(model, monkeypatch):
    model["replies"] = {"monitoringiem": "What experience do you have with monitoring in Prometheus?"}
    assert not canon(POLISH).usable and not model["calls"]
    got = qc.canonical(POLISH, (), ASK)
    assert got.usable and got.source == "translation" and got.text == "What experience do you have with monitoring in Prometheus?" and got.original == POLISH
    qc._segment.cache_clear()
    model["replies"], model["model"] = {}, "openai/gpt-oss-120b"  # another model later, and no model at all
    assert qc.canonical(POLISH + " *", (), ASK).text == got.text and canon(POLISH).text == got.text and len(model["calls"]) == 1
    with core.db() as c:
        assert [tuple(r) for r in c.execute("SELECT source_hash, model FROM question_translation")] == [(qc.source_hash(POLISH), "openai/gpt-oss-20b")]


@pytest.mark.parametrize("failure", ["", RuntimeError("429"), "Jakie masz doświadczenie zawodowe?"])
def test_a_failed_translation_is_retried_later_and_never_stored(model, monkeypatch, failure):
    model["replies"] = {"monitoringiem": failure}
    assert not qc.canonical(POLISH, (), ASK).usable
    assert not qc.canonical(POLISH, (), ASK).usable and len(model["calls"]) == 1  # not again at once
    with core.db() as c:
        assert c.execute("SELECT COUNT(*) FROM question_translation").fetchone()[0] == 0
    model["replies"] = {"monitoringiem": "What experience do you have with monitoring in Prometheus?"}
    now = time.time()
    monkeypatch.setattr(qc.time, "time", lambda: now + qc.RETRY_SEC + 5)
    assert qc.canonical(POLISH, (), ASK).usable and len(model["calls"]) == 2


@pytest.mark.parametrize("source,english", [
    ("Czy nie masz doświadczenia z monitoringiem w Prometheus?", "Do you have experience with monitoring in Prometheus?"),           # negation lost
    ("Haben Sie schon eigene Projekte mit Terraform umgesetzt?", "Have you already not implemented your own projects with Terraform?"),  # negation added
    ("Haben Sie schon eigene Projekte mit Terraform umgesetzt?", "Have you already implemented your own projects with Ansible?"),      # other tool
    ("Haben Sie mindestens 3 Jahre in Teams gearbeitet?", "Have you worked in teams for at least 5 years?"),                           # other number
    ("Haben Sie mindestens 3 Jahre in Teams gearbeitet?", "Have you worked in teams for at least 3 months?"),                          # other unit
    ("Haben Sie mindestens 3 Jahre in Teams gearbeitet?", "Have you worked in teams for less than 3 years?"),                          # other direction
    ("Wie hoch ist aktuell Ihre Verfügbarkeit in Stunden?", "What is your desired availability in hours?"),                           # current / desired
    ("Haben Sie Kunden in Österreich betreut?", "Have you looked after customers in Germany?"),                                        # other country
    ("Haben Sie Kunden für Acme betreut?", "Have you looked after customers for Zebra?"),                                              # other company
    ("Arbeiten Sie gerne mit Docker oder Podman im Team?", "Do you like working with Docker and Podman in a team?"),                   # or / and
])
def test_a_translation_that_changed_the_meaning_is_not_used(model, source, english):
    model["replies"] = {source[:20]: english}
    got = qc.canonical(source, (), {**ASK, "company": "Acme"})
    assert model["calls"] and got.source == "translation" and not got.usable and got.reasons


def test_translated_consent_legal_and_uncheckable_languages_stay_below_the_level(model):
    model["replies"] = {
        "Vous déclarez": "You declare that you have read and understood the privacy notice for applications to EVERIENCE.",
        "arbeitsrechtlich": "Are you allowed to work in Germany without a visa?",
        "Avustralya": "Which working hours do you like?",
    }
    consent = qc.canonical("Vous déclarez avoir lu et compris l'avis de confidentialité relative aux candidatures de EVERIENCE.*", ("Yes", "No"), ASK)
    assert consent.category == "consent" and consent.text.startswith("You declare") and not consent.usable
    legal = qc.canonical("Dürfen Sie arbeitsrechtlich ohne Visum in Deutschland arbeiten?", (), ASK)
    assert legal.category == "legal" and not legal.usable
    assert not qc.canonical("Avustralya saatleri için uygun musunuz?", (), ASK).usable


def test_nothing_private_is_sent(model):
    for text in ("Czy Twój adres e-mail to jan@example.test?", "Ile wynosi Twoje wynagrodzenie za projekt?", "Czy numer to 1234567?", "Imię i nazwisko*"):
        qc.canonical(text, ("Prywatna odpowiedź",), {**ASK, "company": "Acme"})
    assert not model["calls"]
    qc.canonical(POLISH, ("Tajna opcja",), {**ASK, "company": "Sekret GmbH"})
    assert len(model["calls"]) == 1 and "Tajna" not in model["calls"][0] and "Sekret" not in model["calls"][0]


def test_an_unapproved_or_broken_provider_never_stops_the_form(monkeypatch):
    import llm
    monkeypatch.setattr(llm, "cfg", lambda *a: {"provider": "ollama", "model": "x"})
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: pytest.fail("must not be called"))
    assert not qc.canonical(POLISH, (), ASK).usable
    monkeypatch.setattr(llm, "cfg", lambda *a: 1 / 0)
    assert not qc.canonical(POLISH, (), ASK).usable
    monkeypatch.setattr(core, "db", lambda: 1 / 0)
    assert qc.canonical("Notice period").text == "Notice period" and not qc.canonical(POLISH).usable


# ------------------------------------------------------------------------------------------------ form details
def test_parts_after_a_bar_and_empty_input():
    assert canon("Title | No selection").text == "Title" and canon("Skills * | Add new skill").text == "Skills"
    assert canon("Vorname | Kündigungsfrist").text == "First name | Notice period"
    assert canon("").text == "" and canon("5,000 - 10,000").text == "5,000 - 10,000" and canon(None).text == ""
    assert canon("Verfügbar ab (erforderlich)").text == "Earliest start date"


def test_real_english_questions_are_left_alone():
    for text in ("How many years of experience with Kubernetes, Docker ?", "Are you 18 years of age or older?", "Which key open source technologies do you have experience with?",
                 "How many years of in-depth hands-on experience do you have with AWS concepts (EC2, VPC, RDS, S3, Lambda, IAM, KMS, Route 53 (DNS), Load Balancers, Shield, WAF, GuardDuty, Security Hub) ?",
                 "Are you an ex-Infosys employee? If Yes: Please provide your Infosys Employee ID, If No: Mention NA", "Does the deemed export rule affect your employment by Everpure?",
                 "Are you bound by any current or pending non-compete, confidentiality or similar agreements with another employer or entity?", "How many years of experience with m365? (0-50)"):
        got = canon(text)
        assert got.confidence == 1 and not got.corrections and got.text == re.sub(r" \?", "?", text)


# ---------------------------------------------------------------- one source of polarity, words that are no slips, short forms
@pytest.mark.parametrize("text,expected", [
    ("Are you willing to travel?", False), ("Are you unwilling to travel?", True), ("Do you lack a passport?", True), ("Is it incorrect that you hold a licence?", True), ("Are you under 18?", True),
    ("Are you not unwilling to travel?", None), ("Do you not lack a passport?", None), ("Do you have at least 3 years of experience?", False), ("Can't you travel?", True),
])
def test_one_source_of_polarity(text, expected):
    assert qc.negated(text) is expected
    assert qc.positive("are you unwilling to travel") == ("are you willing to travel", 1)


@pytest.mark.parametrize("word", "rewarding rotations salaried certifies qualifies relocates interviewers tester carers linker computes reuse decode importing arrange contacting summaries".split())
def test_a_real_word_is_never_repaired_into_another(word):
    assert word in canon(f"Do you have {word} in your work?").text


def test_real_slips_are_still_repaired():
    assert canon("Do you have experiance with Kubernets?").text == "Do you have experience with Kubernetes?"


@pytest.mark.parametrize("asked,english", [
    ("Ville actuelle", "Current city"), ("\u0935\u0930\u094d\u0924\u092e\u093e\u0928 \u0936\u0939\u0930", "Current city"), ("Wie lang ist Ihre K\u00fcndigungsfrist?", "Notice period"),
    ("Exp\u00e9rience totale (ann\u00e9es)", "How many years of total work experience do you have?"), ("A\u00f1os de experiencia total", "How many years of total work experience do you have?"),
    ("Forename(s)", "Forename(s)"), ("Desig.", "Designation"), ("Expctd CTC", "Expected CTC"), ("Valid DL? (driving licence)", "Valid driving licence"),
    ("Kya aap night shift me kaam kar sakte ho?", "Are you willing to work night shifts?"), ("Kya aap rotational shift me kaam kar sakte ho?", "Are you willing to work in shifts?"),
    ("Czy ma Pan/Pani pozwolenie na legaln\u0105 prac\u0119 w Polsce?", "Do you have a valid work permit for Poland?"),  # a permit, not the right to work
])
def test_labels_that_were_asked_for_want_of_a_reading(asked, english):
    got = canon(asked)
    assert got.usable and got.text.replace("license", "licence").casefold() == english.casefold()


def test_letters_in_brackets_are_only_replaced_by_their_own_words():
    assert "SAP" in canon("SAP (systems and products)").text and "PM" in canon("PM (product owner)").text


@pytest.mark.parametrize("text,wrong", [("Telefoonnummer van een referentie", "Phone number"), ("Cidade onde estudou", "City"), ("Expérience hors de votre pays, en années", "Total experience in years")])
def test_a_translation_that_leaves_a_word_out_is_asked_and_not_kept_for_others(model, monkeypatch, tmp_path, text, wrong):
    """The model answered fluently and dropped the word that decides. Nothing local says the opposite, so only the missing word shows it."""
    model["replies"] = {text: wrong}
    got = qc.canonical(text, (), ASK)
    assert not got.usable, got
    assert not qc.cached_translation("something else")
    with core.db() as c:
        rows = [r[0] for r in c.execute("SELECT english FROM question_translation WHERE english<>''")] if c.execute(
            "SELECT 1 FROM sqlite_master WHERE name='question_translation'").fetchone() else []
    assert wrong not in rows


def test_a_translation_with_every_word_in_it_is_used(model):
    text = "Was ist Ihr liebstes Werkzeug für Deployments?"
    model["replies"] = {text: "What is your favourite tool for deployments?"}
    assert qc.canonical(text, (), ASK).usable
