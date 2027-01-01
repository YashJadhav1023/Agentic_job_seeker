"""Round 3, hunter apply-flow: the words of buttons on employer sites, without a browser. Every line is a wording that application
systems use; the whole flows with some of them are in test_r3_flow_steps.py."""
import pytest

import career_apply_browser as cb


def kind(text):
    return cb._site_nav_kind({"text": text, "aria": "", "tag": "button", "type": "button"})


NEXT = {
    "en steps": ["Save and Continue to next step", "Continue to step 2", "Step 2", "Go to step 2", "Next (2/5)", "Next 2 of 5"],
    "en others": ["Continue application", "Continue with application", "Save and review", "Get started"],
    "en review": ["Review my application", "Preview", "Preview application", "Go to review"],
    "de": ["Weiter zu Schritt 2", "Nächste Seite", "Nächster", "Zum nächsten Schritt", "Weiter zur Zusammenfassung", "Speichern & weiter"],
    "fr es pt it nl": ["Page suivante", "Enregistrer & continuer", "Guardar y seguir", "Próxima", "Prosegui", "Volgende stap", "Ga verder"],
    "sv pl cs hu tr ro sk hr": ["Nästa steg", "Następny", "Następny krok", "Další krok", "Következő", "Devam et", "Sonraki", "Kaydet ve devam et", "Înainte", "Ďalej", "Dalje"],
    "ja zh ko hi": ["次へ進む", "確認する", "確認画面へ進む", "入力内容を確認", "下一页", "保存并继续", "継続", "다음 단계", "저장 후 계속", "계속", "आगे बढ़ें"],
}
SUBMIT = {
    "en": ["Confirm & send", "Agree and submit", "Accept and submit", "I agree, submit application", "Submit & continue", "Submit and continue", "Finalize application",
           "Finalise and submit", "Yes, submit", "Submit to employer", "Lodge application"],
    "de fr es pt nl": ["Jetzt Bewerbung absenden", "Zustimmen und absenden", "Déposer ma candidature", "Enviar mi CV", "Finalizar inscripción", "Concluir candidatura", "Solliciteer nu"],
    "pl hu tr uk ms sk hr bg": ["Wyślij CV", "Jelentkezés elküldése", "Elküldés", "Gönder", "Başvur", "Başvuruyu tamamla", "Відгукнутися", "Hantar", "Odoslať", "Pošalji", "Изпрати"],
    "ja zh ko hi": ["応募を完了する", "エントリーする", "确认提交", "지원하기", "최종 제출", "आवेदन जमा करें", "जमा करें"],
}
APPLY = {
    "goes on with a draft": ["Continue application", "Resume application", "Finish your application", "Complete your application", "Continue draft", "Return to application", "View draft",
                             "Bewerbung fortsetzen", "Reprendre ma candidature", "Continuar solicitud"],
    "again": ["Apply again", "Reapply"],
    "without an account": ["Apply as guest", "Continue as guest", "Apply without account"],
    "other words": ["1-click apply", "I am interested", "Submit your CV", "Send your CV", "Submit your application"],
}


@pytest.mark.parametrize("group", NEXT)
def test_leads_on(group):
    assert not {t: kind(t) for t in NEXT[group] if kind(t) != "next"}


@pytest.mark.parametrize("group", SUBMIT)
def test_sends(group):
    assert not {t: kind(t) for t in SUBMIT[group] if kind(t) != "submit"}


@pytest.mark.parametrize("group", APPLY)
def test_opens_the_application(group):
    assert not [t for t in APPLY[group] if not cb._apply_match({"text": t, "aria": "", "tag": "button"})]


@pytest.mark.parametrize("text", ["Save", "Save for later", "Save and continue later", "Save & continue later", "Save and exit", "Save progress", "Continue later", "Save and finish later",
                                  "Zwischenspeichern", "Später fortsetzen", "Cancel", "Withdraw application", "Save draft", "Back", "Previous", "Zurück"])
def test_control_these_neither_lead_on_nor_send(text):
    assert kind(text) is None, kind(text)
