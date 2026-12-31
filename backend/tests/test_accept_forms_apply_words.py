"""Item 9, acceptance: the owner's job page says Apply in its own language and in the command form ("Do apply now!"), with the
marks that language uses. The form behind it must be reached, filled and sent once. Invented employer, local server."""
import pytest

from accept_forms_world import FORM_PAGE, JOB, SITE, _site, apply_button, apply_link, browser, form, posting, profile, was_not_sent, was_sent, world  # noqa: F401

WORDS = {
    "en": ["Apply", "APPLY NOW", "Apply now!", "Apply now »", "→ Apply", "Apply for this job", "Apply online"],
    "es": ["¡Aplica ahora!", "Aplica", "¡Aplica!", "Aplica aquí", "Aplica a esta oferta", "Aplicar ahora", "Aplicar a esta vacante", "¡Postúlate!", "Postúlate ahora", "Postula aquí",
           "Postularme", "Inscríbete en esta oferta", "Solicita este empleo"],
    "pt": ["Candidate-se agora!", "Candidate-se já", "Candidata-te", "Candidatar-me", "Candidate-se a esta vaga", "Inscreva-se nesta vaga"],
    "fr": ["Postulez maintenant !", "Postulez", "Postule maintenant", "Je postule !", "Postuler à cette offre", "Postulez en ligne", "Candidatez ici"],
    "de": ["Jetzt bewerben!", "Bewirb dich jetzt!", "Bewirb dich", "Bewerben Sie sich jetzt", "Hier bewerben", "Zur Bewerbung", "Jetzt auf diese Stelle bewerben"],
    "it": ["Candidati ora!", "Candidati", "Candidati subito", "Candidati a questa offerta", "Invia la tua candidatura"],
    "nl": ["Solliciteer direct!", "Solliciteer", "Solliciteer op deze vacature", "Nu solliciteren"],
    "sv": ["Ansök nu!", "Ansök här", "Sök jobbet"],
    "da": ["Ansøg nu!", "Søg stillingen", "Søg jobbet"],
    "no": ["Søk nå!", "Søk på stillingen"],
    "fi": ["Hae paikkaa", "Hae nyt!"],
    "pl": ["Aplikuj teraz!", "Aplikuj", "Zaaplikuj"],
    "cs": ["Odpovědět na nabídku", "Ucházet se o pozici"],
    "tr": ["Hemen başvur!", "Başvur", "Şimdi başvur"],
    "hu": ["Jelentkezem!", "Jelentkezz most!"],
    "hi": ["अभी आवेदन करें", "इस नौकरी के लिए आवेदन करें"],
    "ja": ["今すぐ応募する", "応募はこちら", "この求人に応募する"],
    "zh": ["立即申请！", "申请该职位", "立即投递"],
    "ko": ["지원하기", "지금 지원하기", "입사 지원하기"],
}
CASES = [(lang, word, i % 2 == 0) for lang, words in WORDS.items() for i, word in enumerate(words)]


@pytest.mark.parametrize("lang,word,is_link", CASES, ids=[f"{lang}-{n}" for lang, words in WORDS.items() for n in range(len(words))])
def test_apply_in_his_job_pages_language_leads_to_one_sent_application(world, lang, word, is_link):  # noqa: F811
    way = apply_link(text=word) if is_link else apply_button(f"location.href='{FORM_PAGE}'", text=word)
    world.page(JOB, posting(way, lang=lang)).page(FORM_PAGE, posting(form(), lang=lang)).takes()
    was_sent(world.go())


# ---------------------------------------------------------------- words that look like Apply and mean something else
OTHERS = [("en", "Apply filters"), ("en", "Apply later"), ("es", "Aplicar filtros"), ("es", "Inscríbete al boletín"), ("de", "Filter anwenden"), ("de", "Später bewerben"),
          ("fr", "Appliquer les filtres"), ("fr", "Postuler plus tard"), ("it", "Applica filtri"), ("pt", "Aplicar filtros"), ("nl", "Later solliciteren"), ("pl", "Aplikuj później"), ("ja", "応募履歴")]
PRESSED = f"{SITE}/pressed"


def other(word):
    return apply_button(f"fetch('{PRESSED}', {{method: 'POST', body: 'x'}})", text=word)


@pytest.mark.parametrize("lang,word", OTHERS, ids=[f"{lang}-{n}" for n, (lang, _) in enumerate(OTHERS)])
def test_a_button_that_only_looks_like_apply_is_never_pressed(world, lang, word):  # noqa: F811
    world.page(JOB, posting(other(word), lang=lang)).page(PRESSED, "{}")
    o = was_not_sent(world.go(), typed={})
    assert not world.asked_for("/pressed"), o


@pytest.mark.parametrize("lang,word,real", [("en", "Apply filters", "Apply now"), ("es", "Aplicar filtros", "¡Aplica ahora!"), ("de", "Später bewerben", "Bewirb dich jetzt!"),
                                            ("fr", "Postuler plus tard", "Postulez maintenant !"), ("it", "Applica filtri", "Candidati ora!")], ids=["en", "es", "de", "fr", "it"])
def test_the_real_apply_is_taken_beside_one_that_only_looks_like_it(world, lang, word, real):  # noqa: F811
    world.page(JOB, posting(other(word) + apply_link(text=real), lang=lang)).page(PRESSED, "{}").page(FORM_PAGE, posting(form(), lang=lang)).takes()
    o = was_sent(world.go())
    assert not world.asked_for("/pressed"), o
