"""Career-page form filler (career_apply.py): the browser part. Reach the form, fill it step by step, submit, and the
helpers that hand a login / CAPTCHA / question to the user.

career_apply re-exports every name.
"""
from __future__ import annotations

import datetime
import ipaddress
import re
import time
from contextlib import ExitStack, suppress
from pathlib import Path
from urllib.parse import urlparse

from career_apply_decide import MAX_USER_QUESTIONS, _ask_missing, _with_group_saved_yes, decide, prepare_asker
from career_apply_fields import (APPLY_RX, CLOSED_RX, COOKIE_RX, LOGIN_WALL_RX, NEXT_RX, SUBMIT_RX, SUCCESS_RX, ALREADY_APPLIED_RX,
                                 digits, intent, is_form_host, title_matches, norm)
from career_apply_js import (BLOCKERS_JS, BUTTONS_JS, CHOSEN_EVENT, COLLECT_JS, FIELD_ERRORS_JS, SALARY_CONTEXT_JS,
                             SURFACE_JS, UNANSWERED_REQUIRED_JS, UPLOAD_BUSY_JS)

CONFIRMATION_WAIT_MS = 12000
UPLOAD_EVAL_MS = 2000  # B45 review 4 (L8): a detached upload input must not hang 30 s
RESUME_SETTLE_MS = 20000  # B45: the longest wait before Submit for a resume box that still shows work; never blocks Submit
STEP_WAIT_MS = 3000
STEP_RECHECK_MS = 5000  # LinkedIn only: one more wait for a slow step before step_stuck; Next is never pressed again
RESUME_UPLOAD_WAIT_MS = 20000  # LinkedIn can take several seconds to list a new upload; a refusal toast ends it early
# Wording of an upload-refusal toast in the UI languages the step navigation supports.
UPLOAD_FAILED_RX = re.compile(r"fail|error|try again|could ?n.?t|unable|not supported|too large|limit|"
                              r"[ée]chec|erreur|r[ée]essa|impossible|fehl|erneut|fall[oó]|int[ée]nt|falh|erro|tente|"
                              r"errore|riprova|impossibil|mislukt|opnieuw|विफल|त्रुटि", re.I)
# LinkedIn Easy Apply footer labels by UI language (en, fr, de, es, pt, it, nl, hi). Only a fallback: LinkedIn's own
# data-*-easy-apply-*-button attributes (BUTTONS_JS "li") decide first. Review counts as Next; it never submits.
LI_NEXT_RX = re.compile(r"^(next|continue|suivant|continuer|weiter|siguiente|continuar|próximo|avançar|seguinte|avanti|"
                        r"continua|successivo|volgende|doorgaan|verder|आगे|अगला|जारी रखें|"
                        r"review|vérifier|revoir|überprüfen|prüfen|revisar|rivedi|controlla|verifica|controleren|"
                        r"beoordelen|bekijken|समीक्षा करें|समीक्षा)\W*$", re.I)
LI_SUBMIT_RX = re.compile(r"^(submit application|envoyer la candidature|envoyer|soumettre la candidature|soumettre|"
                          r"bewerbung (?:absenden|senden|einreichen)|absenden|einreichen|enviar solicitud|"
                          r"enviar(?: (?:la|a|sua))? candidatura|enviar|invia(?: la)? candidatura|invia|"
                          r"sollicitatie (?:versturen|indienen)|versturen|indienen|आवेदन सबमिट करें|सबमिट करें|सबमिट)\W*$", re.I)
# Career sites use the same words, plus these. Whole-label matches only: a sentence that merely contains one never counts.
SITE_NEXT_RX = re.compile(r"^(next(?: (?:page|section))?|next\s*(?:\(\d+\s*/\s*\d+\)|\d+\s*(?:of|/)\s*\d+)|(?:next|continue|weiter|suivant)\s*[:>–-]\s*.{1,40}|go to (?:the )?(?:next (?:step|page)|review)|"
                          r"(?:continue|go|proceed)(?: (?:to|with))? (?:the )?(?:step \d+|next (?:step|page)|questions?|personal (?:details|information)|contact (?:details|information)|"
                          r"experience|education|resume|documents|additional (?:questions|information)|summary|application)|"
                          r"step \d+|get started|review (?:my|your|the) application|preview(?: (?:my |your |the )?application)?|"
                          r"save (?:and|&) (?:proceed|review|continue(?: to (?:the )?(?:next (?:step|page)|step \d+))?)|save (?:&|and) go to next.{0,20}|"
                          r"speichern (?:und|&) (?:weiter|fortfahren)|fortfahren|nächster(?: schritt)?|nächste seite|weiter zu schritt \d+|zum nächsten schritt|weiter zur zusammenfassung|"
                          r"étape suivante|page suivante|enregistrer (?:et|&) continuer|guardar y (?:continuar|seguir)|"
                          r"siguiente paso|salvar e continuar|próxima(?: etapa)?|salva e continua|prosegui|opslaan en doorgaan|volgende stap|ga verder|"
                          r"nästa(?: steg)?|fortsätt|næste|neste|fortsett|"
                          r"dalej|kontynuuj|następny(?: krok)?|další(?: krok)?|pokračovat|tovább|következő|devam(?: et)?|ileri|sonraki|kaydet ve devam et|înainte|ďalej|dalje|"
                          r"次へ(?:進む)?|確認する|確認画面へ(?:進む)?|入力内容を確認|下一步|下一页|保存并继续|継続|다음(?: 단계)?|저장 후 계속|계속|आगे बढ़ें|"
                          r"التالي|متابعة|استمرار|(?:حفظ و ?متابعة)|הבא|המשך|далее|продолжить|следующий(?: шаг)?|далі|продовжити|επόμενο|συνέχεια|ถัดไป|ต่อไป|tiếp(?: theo| tục)?|"
                          r"lanjut(?:kan)?|berikutnya|selanjutnya|seuraava|jatka|următorul|continuă)\W*$", re.I)
SITE_SUBMIT_RX = re.compile(r"^((?:submit|send|complete|finish|confirm|finali[sz]e)(?: (?:my|your|the|this))?(?: (?:job|online))? application(?: (?:now|form))?|"
                            r"submit(?: (?:now|form|cv|resume|profile|details|candidature|to employer|and (?:finish|apply|continue)|& (?:finish|apply|continue)))|"
                            r"(?:finish|save|confirm|complete|review|agree|accept|finali[sz]e) (?:and|&) (?:submit|send)(?: (?:my |your )?application)?|"
                            r"i agree,? submit(?: (?:my |your |the )?application)?|yes,? submit|lodge application|apply (?:for|to) (?:this |the )?(?:job|position|role|vacancy|opening)|"
                            r"apply & submit|(?:bewerbung |jetzt )?(?:absenden|abschicken|einreichen)|jetzt bewerbung absenden|zustimmen und absenden|bewerbung (?:jetzt )?(?:absenden|abschicken|senden|einreichen|abschließen)|"
                            r"jetzt bewerben|bewirb dich jetzt|bewerben sie sich jetzt|postulez|candidate-se|postúlate|solliciteer(?: nu)?|(?:envoyer|soumettre|valider|transmettre|déposer) (?:ma|la|votre) candidature|postuler|je postule|"
                            r"enviar (?:mi |minha )?(?:solicitud|candidatura|inscripción|aplicación|cv)|finalizar (?:candidatura|inscripción)|concluir candidatura|invia (?:la tua |la mia )?candidatura|"
                            r"(?:verzend|verstuur)(?: (?:mijn |je )?sollicitatie)?|solliciteer nu|sollicitatie verzenden|skicka(?: in)?(?: (?:min )?ansökan)?|send (?:inn )?(?:ansøgning|søknad)|"
                            r"wyślij(?: (?:aplikację|zgłoszenie|cv))?|aplikuj|odeslat(?: (?:odpověď|přihlášku))?|jelentkezés elküldése|elküldés|gönder|başvur|başvuruyu (?:gönder|tamamla)|"
                            r"відгукнутися|hantar|odoslať|pošalji|изпрати|"
                            r"応募する|応募を完了する|エントリーする|送信(?:する)?|この内容で(?:応募|送信)する|提交(?:申请)?|确认提交|投递(?:简历)?|제출(?:하기)?|지원하기|지원서 제출|최종 제출|आवेदन जमा करें|जमा करें|"
                            r"(?:إرسال|ارسال|تقديم|أرسل|قدم)(?: (?:ال)?(?:طلب|استمارة|نموذج)(?: التوظيف)?)?|(?:שליחה|שלח|שליחת|הגשת|הגש)(?: (?:מועמדות|טופס|בקשה))?|"
                            r"(?:отправить|подать)(?: (?:заявку|резюме|отклик|анкету))?|надіслати(?: (?:заявку|резюме))?|подати заявку|(?:υποβολή|αποστολή)(?: αίτησης)?|"
                            r"ส่ง(?:ใบสมัคร)?|(?:gửi|nộp)(?: (?:đơn|hồ sơ)(?: ứng tuyển)?)?|kirim(?:kan)?(?: lamaran)?|lähetä(?: hakemus)?|trimite(?: (?:aplicația|candidatura))?)\W*$", re.I)
# Letters none of the word lists around here can read (all but Latin, Devanagari, Chinese, Japanese and Korean ones), and the
# words in them that surely are no Submit.
_UNREAD_RX = re.compile(r"[^\W\d_a-zA-Z\u00aa-\u024f\u0900-\u097f\u1100-\u11ff\u1e00-\u1eff\u3040-\u30ff\u3130-\u318f\u3400-\u9fff\uac00-\ud7af\uff00-\uffef]")
_UNREAD_OTHER_RX = re.compile(r"حفظ|إلغاء|رجوع|السابق|بحث|دخول|تسجيل|رفع|تحميل|إضافة|שמור|שמירה|ביטול|בטל|חזרה|הקודם|חיפוש|כניסה|התחבר|הרשמה|העלה|הוסף|"
                              r"сохран|збере|отмен|скас|назад|поиск|пошук|войти|вход|увійти|регистр|реєстр|загруз|завантаж|добав|додат|"
                              r"αποθήκευ|ακύρωσ|πίσω|αναζήτησ|σύνδεσ|εγγραφ|μεταφόρτ|προσθήκ|บันทึก|ยกเลิก|ย้อนกลับ|ค้นหา|เข้าสู่ระบบ|ลงทะเบียน|อัปโหลด|เพิ่ม", re.I)
# Words that make a control something else, whichever of its labels (text or aria-label/title) carries them.
NOT_FINAL_RX = re.compile(r"\b(?:save (?:as )?(?:a )?draft|draft|for later|save (?:and|&) (?:exit|quit|close|finish later)|cancel|discard|withdraw|delete|remove|"
                          r"sign[ -]?(?:in|up|on)|log[ -]?(?:in|on)|register|create (?:an |your )?account|"
                          r"(?:with|via|using) (?:linkedin|google|facebook|apple|indeed|xing|seek|github|microsoft|whatsapp|naukri|glassdoor|monster|stepstone)|"
                          r"newsletter|subscri\w*|job alerts?|talent (?:community|network|pool)|search|find jobs|filter|upload|attach|browse|parse|"
                          r"feedback|contact (?:us|form)|enquiry|inquiry|message|chat|share|refer|coupon|review (?:this|us)|comment|"
                          r"verification|security code|resend|cookies?)\b|entwurf|abbrechen|brouillon|annuler|borrador|cancelar|rascunho|bozza|annulla|concept|annuleren", re.I)
# The visible words of an Apply control that opens a posting's application (career sites only).
_NOT_ADVANCE_RX = re.compile(
    r"^(?:save|save for later|save (?:and|&) (?:continue|finish) later|save progress|continue later|zwischenspeichern|später fortsetzen|back|previous|zurück|tallenna|保存|सहेजें)\W*$",
    re.I,
)
_RESUME_DRAFT_APPLY_RX = re.compile(r"^(?:continue|resume|view)(?: (?:your|my|the))? draft\W*$", re.I)
_SESSION_EXPIRED_RX = re.compile(r"\b(?:session (?:has |is )?expired|expired session|signed out|logged out|please start again)\b", re.I)
SITE_APPLY_RX = re.compile(r"^(apply (?:for|to) (?:this |the )?(?:job|position|role|vacancy|opening|opportunity|posting)(?: (?:now|online|today))?|"
                           r"apply (?:directly|online now|now online|via (?:our )?(?:website|form|application form)|again|as guest|without(?: an)? account)|reapply|1[- ]?click apply|i am interested|"
                           r"continue as guest|(?:submit|send)(?: (?:your|my))? (?:cv|resume|application)|"
                           r"(?:continue|resume|finish|complete|return to|edit)(?: (?:your|my|the))? application|(?:continue|view)(?: (?:your|my|the))? draft|"
                           r"bewerbung fortsetzen|reprendre ma candidature|continuar solicitud|"
                           r"start (?:applying|application|your application|the application)(?: now)?|"
                           r"begin (?:your |the )?application|(?:continue|proceed) to (?:apply|application)|apply (?:with|using) (?:cv|your (?:cv|resume)|resume)|"
                           # Other languages: the infinitive, the command forms (du/Sie, tú/usted, tu/vous) and the usual words around them.
                           r"(?:(?:jetzt|hier|online|direkt|gleich)[ -]?){0,2}bewerben|bewerben sie sich(?: (?:jetzt|hier|online|direkt)){0,2}|bewirb dich(?: (?:jetzt|hier|online|direkt)){0,2}|"
                           r"(?:auf diese stelle|für diese stelle|jetzt online) bewerben|zur (?:online-?)?bewerbung|"
                           r"(?:je )?postule[rz]?(?: (?:maintenant|en ligne|à cette offre|à l['’]offre|ici|dès maintenant))?|candidate[rz](?: (?:maintenant|en ligne|ici))?|"
                           r"(?:aplicar|aplica|aplique)(?: (?:ahora|aquí|ya|já|agora|aqui|a (?:la|esta) (?:oferta|vacante|vaga)))?|"
                           r"(?:postular(?:me|se)?|postula|postule|postúlate|postúlese)(?: (?:ahora|aquí|ya|a (?:la|esta) (?:oferta|vacante)))?|"
                           r"(?:inscribirme|inscribirse|inscríbete|inscríbase)(?: (?:ahora|aquí|ya|en (?:la|esta) oferta))?|(?:solicitar|solicita|solicite) (?:(?:este|el) )?(?:empleo|puesto|trabajo)(?: ahora)?|"
                           r"(?:candidatar|candidate|candidata)(?:-(?:se|te|me))?(?: (?:agora|já|aqui|à vaga|a esta vaga))?|quero me candidatar|inscreva-se(?: (?:agora|já|aqui|na vaga))?|"
                           r"(?:enviar|envía|envie) (?:(?:tu|su|sua|a) )?candidatura|(?:candidati|candidarsi|si candidi)(?: (?:ora|subito|qui|adesso))?|invia (?:(?:la )?tua |la )?candidatura|"
                           r"solliciteer(?: (?:nu|direct|hier|online|meteen))?|solliciteren|reageer op deze vacature|"
                           r"ansök(?: (?:nu|här|om tjänsten|om jobbet))?|sök (?:jobbet|tjänsten)(?: nu)?|(?:ansøg|søg)(?: (?:nu|her|jobbet|stillingen)){0,2}|"
                           r"søk (?:på )?(?:stillingen|jobben|nå|her)|hae (?:paikkaa|työpaikkaa|tehtävää|nyt)|(?:za)?aplikuj(?: (?:teraz|tutaj|na to stanowisko))?|"
                           r"odpovědět(?: na nabídku)?|přihlásit se na (?:pozici|místo)|(?:hemen |şimdi )?başvur|jelentkez(?:em|z|és)(?: most)?|"
                           # The same commands with "for this job" behind (or before) them.
                           r"(?:(?:jetzt|hier|online|direkt|gleich) ){0,2}(?:auf|für|um) (?:diese|die|dieses|dieser) (?:offene )?(?:stelle|position|stellenangebot|stellenanzeige|ausschreibung) bewerben|"
                           r"(?:bewirb dich|bewerben sie sich)(?: jetzt)? (?:auf|für|um) diese (?:stelle|position)|"
                           r"(?:je )?postule[rz]? (?:à|pour) (?:ce|cette|le|l['’]) ?(?:poste|emploi|offre|annonce)|"
                           r"(?:postular(?:me|se)?|postula|postule|postúlate|postúlese|aplicar|aplica|aplique|inscribirme|inscríbete|inscríbase) (?:a|en|para) (?:la|el|esta|este) (?:oferta|vacante|puesto|empleo|trabajo|posición)|"
                           r"(?:inscreva-se|inscrever-se|(?:candidatar|candidate|candidata)(?:-(?:se|te|me))?) (?:nesta|na|à|a esta|para esta|para a) (?:vaga|oportunidade|posição|oferta)|"
                           r"(?:candidati|candidarsi|si candidi)(?: (?:ora|subito))? (?:a|per) (?:questa|questo|la|il) (?:offerta|posizione|annuncio|lavoro|ruolo)|"
                           r"solliciteer(?: (?:nu|direct|hier|online|meteen))? op deze (?:vacature|functie|baan)|(?:nu|direct|hier|online|meteen|op deze vacature) solliciteren|"
                           r"(?:za)?aplikuj na (?:tę ofertę|to stanowisko|ofertę)|ucházet se o (?:tuto |toto )?(?:pozici|místo|práci|zaměstnání)|"
                           r"इस (?:नौकरी|पद|भूमिका) के लिए (?:अभी )?आवेदन करें|この(?:求人|仕事|職種|ポジション|募集)に(?:今すぐ)?応募(?:する)?|"
                           r"(?:立即|马上|现在)?(?:投递|应聘)(?:(?:该|此)?职位|简历)?|이 (?:공고|포지션|채용|직무)에 지원(?:하기)?|"
                           r"(?:今すぐ)?応募(?:する|画面へ)?|(?:ご)?応募はこちら(?:から)?|エントリー(?:する|はこちら)?|(?:立即|马上|现在)?申请(?:(?:该|此)?职位)?|投递简历|(?:지금 (?:바로 )?)?(?:입사 )?지원(?:하기|하세요)|(?:अभी )?आवेदन करें)\W*$", re.I)
EMBED_WAIT_MS = 30000  # from the opened page: the longest wait for a form that the page announces and that has not drawn yet
ENTRY_WAIT_MS = 8000  # after Apply: the longest read-only wait for the form to render; Apply is never pressed again
SLOW_CONFIRMATION_MS = 15000  # one more read-only wait while the page still shows the pressed Submit as busy
SAVE_WAIT_MS = 25000  # bounded wait while a step's Save/Next request or busy indicator is still running
NAVIGATION_TIMEOUT_MS = 20000
NAVIGATION_RETRIES = 1
TRANSIENT_NETWORK_CODES = {"ERR_CONNECTION_RESET", "ERR_CONNECTION_CLOSED", "ERR_CONNECTION_ABORTED",
                           "ERR_CONNECTION_TIMED_OUT", "ERR_TIMED_OUT", "ERR_NETWORK_CHANGED",
                           "ERR_INTERNET_DISCONNECTED", "ERR_EMPTY_RESPONSE", "ERR_TEMPORARILY_THROTTLED",
                           "ERR_HTTP2_PROTOCOL_ERROR", "ERR_QUIC_PROTOCOL_ERROR", "ERR_CONNECTION_REFUSED"}

ROOT = Path(__file__).resolve().parent.parent  # same as career_apply.ROOT; SHOTS is built from it at import, as before


SHOTS = ROOT / "data" / "career_apply"
MAX_STEPS = 40
OWNER_FILL_SEC = 20   # kept back from the owner's time so that his answers can still be put into the form
# ---------------------------------------------------------------- browser part
def settle(page, ms: int = 5000, extra: int = 400) -> None:
    """Wait until the page stops loading (bounded), then a short extra pause for client-side rendering."""
    try:
        page.wait_for_load_state("networkidle", timeout=ms)
    except Exception:  # noqa: BLE001 - chatty pages never go idle; carry on after the bound
        pass
    page.wait_for_timeout(extra)


def _scopes(page):
    scopes = [page]
    for frame in getattr(page, "frames", ()):
        if frame == page.main_frame:
            continue
        try:
            if frame.frame_element().is_visible():
                scopes.append(frame)
        except Exception:
            continue  # detached frames are not application surfaces
    return scopes


def _collect(scope) -> list:
    try:
        found = scope.evaluate(COLLECT_JS)
    except Exception:  # noqa: BLE001 - frame navigated away / cross-origin quirk
        return []
    import posting_page
    return posting_page.without_other_forms(scope, found) if isinstance(found, list) and found and isinstance(found[0], dict) else found


# Which of these controls stand in a form of their own that has its own button. A form without one is a part of the
# application (an upload box drawn as a form), and a control outside every form is never taken for another form's.
_RIVALS_JS = r"""ids => ids.filter(i => { const f = document.querySelector('[data-ajs="' + i + '"]')?.form;
  return !!f && [...f.querySelectorAll('button,input[type=submit],input[type=image],[role=button]')].some(b => (b.type === 'submit' || b.type === 'image')
    || /\b(?:submit|send|search|subscribe|sign|log ?in|apply|ask|refer)\b/i.test(b.innerText || b.value || '')); })"""


def _this_form(scope) -> list:
    """SEAM to the page reader (contract U12): the controls of the application form only. The reader scores the forms of a
    page and marks the controls of every other form with chosen=False (search, newsletter, a second enquiry form)."""
    descs = [d for d in _collect(scope) if (d.get("type") or "").lower() != "password"]  # typed by account_step.FormAccount only
    ids = [d["i"] for d in descs if d.get("chosen") is False and d.get("i")]
    if not ids or len(ids) == len(descs):
        return descs
    try:
        others = set(scope.evaluate(_RIVALS_JS, ids))
    except Exception:  # noqa: BLE001 - the page moved on
        return descs
    return [d for d in descs if d.get("i") not in others]


def _navigates_on(scope, descs) -> bool:
    """The next step is a part of the application itself: it asks for the resume or the person, or another Next follows."""
    return any(d.get("kind") == "file" or intent(d) in ("email", "first", "last", "name", "phone") for d in descs) or bool(_nav_controls(_buttons(scope))[0])


def _several_forms(descs) -> bool:
    """The reader could not tell which of several forms is the application: it then leaves `chosen` open everywhere."""
    own = [d for d in descs if d.get("form_id") not in (None, "", "page")]
    return len({d["form_id"] for d in own}) > 1 and all("chosen" in d and d["chosen"] is None for d in own)


def _looks_like_application(descs: list) -> bool:
    fillable = [d for d in descs if d["kind"] != "checkbox" and d.get("widget") != "popup_list"]
    has_file = any(d["kind"] == "file" and not d.get("chooser") and intent(d) == "resume" for d in descs)
    ident = any(intent(d) in ("email", "first", "last", "name", "phone") for d in fillable)
    return ident and (has_file or len(fillable) >= 3)


def _find_form(page, in_progress: bool = False):
    """-> (scope, descs) of the first frame that holds an application form, else (None, [])."""
    for sc in _scopes(page):
        descs = _collect(sc)
        if _looks_like_application(descs):
            return sc, descs
        surface = _application_surface(sc)
        if surface.get("application") or (in_progress and surface.get("form") and descs):
            buttons = _buttons(sc)
            # A disabled Next (waiting for required input) is still a real form.
            # Only recognises the form here; which button is pressed is decided per platform in apply_one.
            if any(_button_match(b, NEXT_RX) or _button_match(b, SUBMIT_RX) or _nav_kind(b, "linkedin") or _nav_kind(b, "career") for b in buttons):
                return sc, descs  # one screening question or a review page can have no identity controls
            if surface.get("application") and descs:
                return sc, descs
    return None, []


def _blockers(page) -> dict:
    out = {"challenge": False, "denied": False, "password": False, "body": ""}
    for sc in _scopes(page):
        try:
            r = sc.evaluate(BLOCKERS_JS)
        except Exception:  # noqa: BLE001
            continue
        out["challenge"] |= r["challenge"]
        out["denied"] |= r.get("denied", False)
        out["password"] |= r["password"]
        out["body"] += "\n" + r["body"]
    return out


def _buttons(scope) -> list:
    try:
        found = scope.evaluate(BUTTONS_JS)
        if sum(b.get("type") == "submit" for b in found) > 1:
            acts = scope.evaluate(_BUTTON_ACT_JS)
            for b in found:
                b["does"] = acts.get(str(b.get("i")), "")
        return found
    except Exception:  # noqa: BLE001
        return []


def _plain_label(t: str) -> str:
    """A control label without icon-font ligatures (arrow_forward), leading arrows or a trailing "button"."""
    t = re.sub(r"\b[a-z]+(?:_[a-z]+)+\b", " ", t or "")
    t = re.sub(r"^[^\w(]+|\s+button$", "", " ".join(t.split()), flags=re.I)
    return t.strip()


def _button_match(b, rx) -> bool:
    if b.get("cookie") or b.get("outside"):
        return False
    return any(rx.match(t) for t in (b.get("text", ""), b.get("aria", "")) if t)


def _labels(b) -> list[str]:
    return [t for t in dict.fromkeys(_plain_label(b.get(k, "")) for k in ("text", "aria")) if t]


def _apply_match(b) -> bool:
    """An Apply control of a career page, in any supported language."""
    if b.get("cookie") or b.get("outside") or b.get("aux"):
        return False
    if _button_match(b, APPLY_RX):
        return True
    labels = _labels(b)
    if any(_RESUME_DRAFT_APPLY_RX.match(t) for t in labels) and not any(
        re.search(r"\b(?:save|discard|delete|remove|cancel)\b", t, re.I) for t in labels
    ):
        return True
    return any(APPLY_RX.match(t) or SITE_APPLY_RX.match(t) for t in labels) and not any(NOT_FINAL_RX.search(t) for t in labels)


def _site_nav_kind(b):
    """'next' / 'submit' / None for a career form's control, from every label it has."""
    labels = _labels(b)
    if b.get("cookie") or b.get("aux") or not labels:
        return None
    # "Next: Upload documents" names the following step, not what this control does; "Continue - with Google" does not.
    if any(NOT_FINAL_RX.search(re.sub(r"^(?:next|continue)\s*[:>–-](?!.*\b(?:with|via|using|sign|log|register|account)\b).*$",
                                      "", t, flags=re.I)) for t in labels):
        return None
    if any(_NOT_ADVANCE_RX.match(t) for t in labels):
        return None
    if any(rx.match(t) for t in labels for rx in (NEXT_RX, LI_NEXT_RX, SITE_NEXT_RX)):
        return "next"
    if b.get("tag") == "a" and not b.get("soft"):
        # A link that leads somewhere is never Submit; an anchor scripted as a button can be, and so can a link without a
        # target in the form that holds the fields, when its words name the sending itself.
        if b.get("role") != "button" and not (_bare_link(b) and not any(_WEAK_SUBMIT_RX.fullmatch(t) for t in labels)) \
                or not re.match(r"^(?:#|javascript:|$)", b.get("href") or "", re.I):
            return None
    if any(rx.match(t) for t in labels for rx in (SUBMIT_RX, LI_SUBMIT_RX, SITE_SUBMIT_RX)):
        return "submit"
    # Structure-first fallback: an explicit type="submit" sole submit button of the form holding the fields,
    # excluding obvious non-final actions (every submit safety check still runs on it).
    if b.get("only_submit") and not any(_NON_SUBMIT_ACTION_RX.search(t) or _UNREAD_OTHER_RX.search(t) for t in labels):
        return "submit"
    return None


_NON_SUBMIT_ACTION_RX = re.compile(
    r"\b(?:add|edit|remove|delete|verify|resend|upload|attach|search|filter|cancel|back|previous|skip|save|close|dismiss|"
    r"reset|print|download|export|share|copy|show|hide|expand|collapse|toggle|sign|log|register|login|proceed to|go to|step \d+)\b",
    re.I,
)


_WEAK_SUBMIT_RX = re.compile(r"(?:apply(?: now)?|send|finish|confirm|complete)\W*", re.I)


def _bare_link(b) -> bool:
    """A link that leads nowhere, in the form that holds the fields: only a script makes it do something."""
    return (b.get("tag") == "a" and b.get("role") != "button" and not b.get("soft") and bool(b.get("owns_fields"))
            and bool(re.fullmatch(r"#!?|javascript:.*", (b.get("href") or "").strip(), re.I)))


def _nav_tier(b) -> int:
    """How surely a control belongs to the form: 0 a real control in it, 1 a scripted div/span/a, 2 beside the form that
    holds the fields, 3 outside the application box."""
    return 3 if b.get("outside") else 2 if b.get("beside") else 1 if b.get("soft") or _bare_link(b) and _site_nav_kind(b) == "submit" else 0


def _nav_controls(btns, platform="career", kind=None) -> tuple[list, list]:
    """(Next controls, Submit controls) of the current step: the best tier only, so a scripted or outside control is
    used just when the form has no real one. Several in one tier stay several: the caller then stops."""
    found = [(b, _nav_kind(b, platform, kind)) for b in btns if platform == "career" or not (b.get("outside") or b.get("soft"))]
    if platform != "career":
        return [b for b, k in found if k == "next"], [b for b, k in found if k == "submit"]
    # A control inside another form (contact, feedback) belongs to that form, never to this one.
    found = [(b, k) for b, k in found if not b.get("rival")
             and not (_nav_tier(b) and b.get("form_key", -1) >= 0 and not b.get("owns_fields"))]
    found = [(b, k) for b, k in found if k and not (
        (b.get("outside") or b.get("soft")) and k == "submit" and not b.get("owns_fields")
        and all(_WEAK_SUBMIT_RX.fullmatch(t) for t in _labels(b)))]
    if not found:
        return [], []
    if platform == "career" and any(k == "submit" for _, k in found):
        found = [(b, k) for b, k in found if not (k == "next" and all(_PREVIEW_ONLY_RX.match(t) for t in _labels(b)))]
    best = min(_nav_tier(b) for b, _ in found)
    return (_one_of_copies([b for b, k in found if k == "next" and _nav_tier(b) == best]),
            _one_of_copies([b for b, k in found if k == "submit" and _nav_tier(b) == best]))


_PREVIEW_ONLY_RX = re.compile(r"^preview(?: (?:my |your |the )?application)?\W*$", re.I)


# What a submit button adds to its form. Two buttons with the same words but another value or handler are two actions.
_BUTTON_ACT_JS = r"""() => Object.fromEntries(((deep) => deep(deep, document))((deep, r) => [...r.querySelectorAll('*')].flatMap(e =>
  (e.hasAttribute('data-ajsb') ? [e] : []).concat(e.shadowRoot ? deep(deep, e.shadowRoot) : []))).map(e => [e.getAttribute('data-ajsb'),
  ['name', 'value', 'formaction', 'formmethod', 'formtarget', 'formnovalidate', 'onclick'].map(a => a + '=' + (e.hasAttribute(a) ? e.getAttribute(a) : '-')).join('|')]))"""


def _one_of_copies(controls: list) -> list:
    """The same submit button above and below one form is one action: each copy sends that form, so one of them is pressed
    once. Same form means the same form element of the same document (form_key is counted per document, and controls of
    another document never come into one list). Other words, value or handler, or no form: they stay several."""
    active = [b for b in controls if not b["disabled"]]
    if len(active) > 1 and all(b.get("type") == "submit" and b.get("owns_fields") and b.get("form_key", -1) >= 0 for b in active) \
            and len({(b["form_key"], b.get("text"), b.get("aria"), b.get("form_action"), b.get("does")) for b in active}) == 1:
        return active[:1]
    return controls


def _submit_elsewhere(page, scope):
    """(scope, control) of the one enabled "submit application" control kept in another same-origin frame, else None.
    A control beside fields of its own belongs to those fields, not to this form."""
    hits = []
    for sc in _scopes(page):
        if sc is scope or not _same_application_origin(scope.url, sc.url):
            continue
        hits += [(sc, b) for b in _nav_controls(_buttons(sc))[1] if not b["disabled"] and not b.get("form_fields")
                 and (b.get("form_key", -1) >= 0 or not _collect(sc))
                 and any(re.search(r"\bsubmit\b|application|bewerbung|candidat|solicitud|sollicitatie|応募", t, re.I) for t in _labels(b))]
    return hits[0] if len(hits) == 1 else None


_COMMIT_FIELDS_JS = r"""() => {
  document.activeElement?.blur?.();
  for (const e of document.querySelectorAll('input[data-ajs],textarea[data-ajs],select[data-ajs]')) {
    if (!e.value || ['file', 'radio', 'checkbox', 'hidden'].includes(e.type)) continue;
    e.dispatchEvent(new Event('change', {bubbles: true}));
    e.dispatchEvent(new FocusEvent('blur'));
    e.dispatchEvent(new FocusEvent('focusout', {bubbles: true}));
  }
}"""


def _leave_field(scope) -> None:
    """Leave the field that was filled last, as a person does before looking for Submit: sites react to that (they check
    the answer, change it or ask the next question), and it must happen before the last look, not with the press."""
    try:
        scope.evaluate("() => { const e = document.activeElement; if (e && e !== document.body && e.matches('input,textarea,select')) e.blur(); }")
    except Exception:  # noqa: BLE001 - the page moved on
        pass


def _commit_fields(scope) -> None:
    """Leave the last field, as a person would: many forms enable Submit only after blur validation."""
    try:
        scope.evaluate(_COMMIT_FIELDS_JS)
    except Exception:  # noqa: BLE001 - the wait that follows reports a control that stays disabled
        pass


def _find_again(scope, b, platform, kind, wait_ms: int = 0):
    """The same enabled control in a fresh scan, else None. Every scan numbers the controls anew and pages redraw them,
    so a control found earlier is looked up again right before it is pressed."""
    end = time.monotonic() + wait_ms / 1000
    while True:
        again = [x for x in sum(_nav_controls(_buttons(scope), platform, kind), []) if not x["disabled"]
                 and (x.get("text"), x.get("aria"), x.get("form_key")) == (b.get("text"), b.get("aria"), b.get("form_key"))]
        if len(again) == 1:
            return again[0]
        if time.monotonic() >= end:
            return None
        time.sleep(0.2)


# The layer that lies over a control: tag its one way out that agrees to nothing (Reject, Close, No thanks). A layer with
# answers of the application, or one that asks about the application itself, is left alone.
_COVER_JS = r"""e => {
  document.querySelectorAll('[data-ajs-cover]').forEach(x => x.removeAttribute('data-ajs-cover'));
  e.scrollIntoView({block: 'center'});
  const r = e.getBoundingClientRect(), top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
  if (!top || top === e || e.contains(top) || top.contains(e)) return '';
  let layer = null;
  for (let w = top; w && w !== document.body && !w.contains(e); w = w.parentElement)
    if (['fixed', 'absolute', 'sticky'].includes(getComputedStyle(w).position) || w.matches('dialog,[role=dialog],[role=alertdialog],[aria-modal=true]')) layer = w;
  if (!layer) return '';
  const say = b => (b.innerText || b.value || '').replace(/\s+/g, ' ').trim(), name = b => (b.getAttribute('aria-label') || b.title || '').trim();
  let box = layer, all = [];
  for (let i = 0; i < 2 && box && box !== document.body && !box.contains(e); i++, box = box.parentElement) {   // a backdrop may lie beside its dialog
    all = [...box.querySelectorAll('button,[role=button],input[type=button],a')].filter(b => b.getClientRects().length);
    if (all.length) break;
  }
  if (!all.length || box.contains(e) || box.querySelector('input[type=file],input[type=tel],input[type=password],input[type=radio],select,textarea')
      || /are you sure|unsaved|discard|withdraw|delete|your (?:data|application|answers) (?:will|has)|cancel (?:your|the) application/i.test(box.innerText || '')) return '';
  const refuse = /^(?:(?:reject|decline|deny|refuse)(?: all)?(?: (?:optional|non-essential|unnecessary|additional))?(?: cookies)?|(?:use |allow |accept )?(?:only |strictly )*(?:necessary|essential|required)(?: cookies)?(?: only)?|(?:alle(?:s)? )?ablehnen|(?:tout )?refuser(?: tout)?|rechazar(?: tod[oa]s?)?|(?:rejeitar|recusar)(?: tudo| todos)?|rifiuta(?: tutt[io])?|(?:alles )?weigeren)$/i;
  const close = /^(?:close|dismiss|hide|no,? thanks|no thank you|not now|maybe later|skip|later|schlie(?:ß|ss)en|fermer|cerrar|fechar|chiudi|sluiten|[×✕✖x])(?: (?:this |the )?(?:dialog|popup|pop-up|modal|window|banner|message))?$/i;
  for (const rx of [refuse, close]) {
    const hits = all.filter(b => (rx.test(say(b)) || rx.test(name(b))) && !(b.tagName === 'A' && !/^(?:#|javascript:|$)/i.test(b.getAttribute('href') || '')));
    if (hits.length) { hits[0].setAttribute('data-ajs-cover', '1'); return 'found'; }
  }
  return ''; }"""


def _close_cover(page, scope, selector: str) -> bool:
    """Close what lies over this control. True when something was closed and the control is free again."""
    closed = False
    for _ in range(3):  # a cookie bar over a newsletter window
        try:
            if not scope.locator(selector).first.evaluate(_COVER_JS, timeout=3000):
                break
            scope.locator('[data-ajs-cover]').first.click(timeout=3000)
            closed = True
            page.wait_for_timeout(500)
        except Exception:  # noqa: BLE001 - the control or the layer is gone
            break
    return closed


def _close_page_layer(page) -> bool:
    """The same before a form was found: a newsletter window over the page hides the form and its Apply button."""
    return any(_close_cover(page, sc, selector) for sc in _scopes(page)
               for selector in ("form input:not([type=hidden]):not([type=file]):not([role=dialog] input):not([aria-modal=true] input)", "button:has-text('Apply'), a:has-text('Apply')") if _present(sc, selector))


def _present(scope, selector: str) -> bool:
    try:
        return scope.locator(selector).count() > 0
    except Exception:  # noqa: BLE001
        return False


def _close_layer(page, scope, descs) -> None:
    """A window that opened over the form while it was filled (newsletter, chat, cookies) hides the form from every reader."""
    field = next((d for d in descs if d.get("kind") in ("text", "textarea", "select") and not d.get("widget")), None)
    if field:
        _close_cover(page, scope, f'[data-ajs="{field["i"]}"]')


def _ready_to_click(page, scope, b, platform, kind):
    """The final control, once a trial (no event is sent) shows it can take a click; None when something covers it.
    A failure here proves that nothing was submitted."""
    def reachable(c):
        loc = scope.locator(f'[data-ajsb="{c["i"]}"]').first
        try:
            if loc.evaluate(CLICK_FILTER_JS):
                return True
            loc.click(trial=True, timeout=4000)
            return True
        except Exception:  # noqa: BLE001
            return False
    if reachable(b):
        return b
    if not _close_cover(page, scope, f'[data-ajsb="{b["i"]}"]'):
        _dismiss_blocking_modal(page)
    again = _find_again(scope, b, platform, kind)
    return again if again is not None and reachable(again) else None


def _nav_kind(b, platform="career", kind=None):
    """'next' (Next/Review), 'submit' or None. On LinkedIn: its data attributes first, then the label in any UI language."""
    if b.get("cookie"):
        return None
    if platform == "linkedin" and b.get("li"):
        return "submit" if b["li"] == "submit" else "next"
    if (kind == "personio" and b.get("tag") == "button" and b.get("form")
            and b.get("type") == "submit" and not b.get("disabled")
            and re.fullmatch(r"bewerbung (?:senden|absenden|einreichen)", norm(b.get("text")))):
        return "submit"
    if platform == "career":
        found = _site_nav_kind(b)
        if found == "submit" and kind in ("greenhouse", "lever") and not b.get("form"):
            return None
        return found
    if _button_match(b, NEXT_RX) or (platform == "linkedin" and _button_match(b, LI_NEXT_RX)):
        return "next"
    if b["tag"] != "a" and (_button_match(b, SUBMIT_RX) or (platform == "linkedin" and _button_match(b, LI_SUBMIT_RX))):
        if kind in ("greenhouse", "lever") and not b.get("form"):
            return None
        return "submit"
    return None


def _job_req_id(url: str) -> str:
    """The <req_id> of a /job/<req_id> detail URL, else ""."""
    try:
        segs = [s for s in urlparse(url or "").path.split("/") if s]
    except ValueError:
        return ""
    job_idx = next((i for i, s in enumerate(segs) if s.lower() == "job"), -1)
    req_id = segs[job_idx + 1].strip() if 0 <= job_idx < len(segs) - 1 else ""
    return req_id if re.fullmatch(r"[A-Za-z0-9_-]{6,80}", req_id) else ""


def _seq_values(url: str) -> set[str]:
    """The distinct jobSeqNo values in a URL's query, casefolded; an empty one is kept as ""."""
    from urllib.parse import parse_qs
    qs = parse_qs(urlparse(url).query, keep_blank_values=True)
    return {v.strip().casefold() for k, vs in qs.items() if k.lower() == "jobseqno" for v in vs}


def _seq_rank(req_id: str, seq: str) -> int:
    """2: jobSeqNo is the req id. 1: it holds a numeric req id between non-digits (HPE). 0: another posting."""
    if not req_id or not re.fullmatch(r"[a-z0-9_-]{1,160}", seq):
        return 0
    if seq == req_id.casefold():
        return 2
    return 1 if req_id.isdigit() and re.search(rf"(?<!\d){req_id}(?!\d)", seq) else 0


def _scan_posting_seq_links(url: str, cands: list[dict]) -> tuple[bool, list[dict]]:
    """-> (a same-origin link on a /job/<req_id> page names a jobSeqNo, the links that name this posting)."""
    from urllib.parse import urljoin
    req_id = _job_req_id(url)
    seen, exact, numeric = False, [], []
    if not req_id:
        return False, []
    for b in cands:
        href = (b.get("href") or "").strip()
        if not href:
            continue
        try:
            target = urljoin(url, href)
            if not _same_application_origin(url, target):
                continue
            seqs = _seq_values(target)
        except ValueError:
            continue
        if not seqs:
            continue
        seen = True
        rank = _seq_rank(req_id, next(iter(seqs))) if len(seqs) == 1 else 0
        if rank:
            (exact if rank == 2 else numeric).append(b)
    return seen, exact or numeric


def _match_posting_seq_links(url: str, cands: list[dict], *, result=None) -> list[dict]:
    """On Phenom-style detail pages (/job/<req_id>), keep only the Apply links whose ?jobSeqNo= names this posting.
    Empty when such links exist and none match; unchanged when no link has a jobSeqNo."""
    seen, matches = _scan_posting_seq_links(url, cands)
    if seen and not matches and result is not None:
        _stop_posting_seq(result)
    return matches if seen else cands


def _phenom_apply_url(source: str, buttons: list[dict]) -> str:
    """Follow the advertised form GET before a JS click can open a lead capture widget."""
    from urllib.parse import urljoin
    req = _job_req_id(source)
    if not req or not buttons:
        return ""
    origin = urlparse(source)
    prefix = origin.path.partition("/job/")[0]
    if (origin.scheme != "https" or not origin.hostname or origin.username is not None
            or origin.password is not None or not re.fullmatch(r"(?:/[\w-]+)*", prefix)):
        return ""
    targets = set()
    for b in buttons:
        if (not b.get("phenom_entry") or b.get("tag") != "a" or not b.get("href") or b.get("form")
                or b.get("data_urls") or b.get("disabled") or b.get("cookie")):
            return ""
        try:
            url = urljoin(source, b["href"])
            dest = urlparse(url)
            if (not _same_application_origin(source, url) or dest.hostname != origin.hostname
                    or dest.path not in (prefix + "/hvhapply", prefix + "/apply")
                    or dest.params or dest.fragment or dest.query != "jobSeqNo=" + req):
                return ""
        except ValueError:
            return ""
        targets.add(url)
    return next(iter(targets)) if len(targets) == 1 else ""


def _phenom_form_destination(target: str, current: str) -> bool:
    """The advertised hvhapply link can redirect to apply, retaining the requisition."""
    from urllib.parse import parse_qsl
    try:
        a, b = urlparse(target), urlparse(current)
        seqs = [v for k, v in parse_qsl(b.query, keep_blank_values=True) if k.lower() == "jobseqno"]
        return (_same_application_origin(target, current) and a.hostname == b.hostname
                and b.path.rstrip("/") in (a.path, a.path.rsplit("/", 1)[0] + "/apply")
                and not b.params and seqs == [a.query.removeprefix("jobSeqNo=")])
    except ValueError:
        return False


def _pin_posting_seq(job: dict, url: str, cand: dict) -> None:
    """Remember the verified jobSeqNo of the link about to be clicked, so a redirect cannot swap it."""
    from urllib.parse import urljoin
    _, matches = _scan_posting_seq_links(url, [cand])
    if matches:
        job["_posting_seq"] = next(iter(_seq_values(urljoin(url, matches[0]["href"].strip()))))


def _posting_seq_switched(job: dict, *urls: str) -> bool:
    """Keep a verified Phenom sequence across redirects, including redirects back to a detail URL."""
    origin = job.get("_verified_origin") or job.get("url") or ""
    pinned, req_id = job.get("_posting_seq"), _job_req_id(origin)
    if not pinned and not req_id:
        # A saved link may open the application directly without a detail page.
        try:
            original = _seq_values(origin)
        except ValueError:
            return True
        if original:
            if len(original) != 1 or "" in original:
                return True
            pinned = next(iter(original))
    if not pinned and not req_id:
        return False
    for url in urls:
        try:
            seqs = _seq_values(url)
        except ValueError:
            return True
        if pinned and (target_id := _job_req_id(url)) and not _seq_rank(target_id, pinned):
            return True
        if not seqs:
            continue
        seq = next(iter(seqs))
        if len(seqs) != 1 or not (seq == pinned if pinned else _seq_rank(req_id, seq)):
            return True
    return False


def _stop_posting_seq(res: dict) -> None:
    res.update(status="unconfirmed" if res.get("submission_attempted") else "no_form", reason_code="posting_mismatch",
               reason="The application link does not match this posting. Check the job before continuing.")


def _aria_fallback_hints(page) -> list[str]:
    """Read-only aria_snapshot() fallback (MIT idea adapted from sentient-engineering/jobber).

    Captures only structural interactive role labels when regular DOM queries find nothing,
    with emails/long numbers scrubbed so diagnostics never leak PII.
    """
    try:
        snap = page.locator("body").aria_snapshot(timeout=2000) or ""
    except Exception:  # noqa: BLE001
        return []
    hits = []
    for raw in snap.splitlines():
        line = raw.strip()
        if re.match(r"^- (?:button|link|textbox|combobox|searchbox)\b", line, re.I):
            cleaned = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "<email>", line)
            cleaned = re.sub(r"\d{6,}", "<num>", cleaned)[:120]
            if re.search(r"apply|submit|next|continue|sign in|log in|resume|email|phone|name", cleaned, re.I):
                hits.append(cleaned)
        if len(hits) >= 12:
            break
    return hits


def _apply_candidates(page, platform="career", allowed_publication=None, *, result=None):
    from ats import portals
    buttons = _buttons(page)
    url = getattr(page, "url", "") or ""
    portal = portals.detect(urlparse(url)) if platform == "career" else None
    career = platform == "career"
    # A submit-type Apply inside a wrapper form without any visible field (ASP.NET pages) only opens the application.
    cands = [b for b in buttons if not b["disabled"] and (_apply_match(b) if career else _button_match(b, APPLY_RX) and not b.get("soft"))
             and (not (b.get("form") and b.get("type") == "submit" and not (career and b.get("form_fields") == 0))
                  or (portal == "talentsoft" and b.get("tag") == "input"
                      and re.fullmatch(r"apply for (?:this |the )?vacancy\W*", (b.get("text") or b.get("aria") or "").strip(), re.I)))]
    if platform == "linkedin":
        easy = [b for b in cands if not _external_control(b) and _native_apply_target(b, page.url)
                and any(re.match(r"^easy apply\b", t, re.I) for t in (b.get("text", ""), b.get("aria", "")))]
        # LinkedIn's plain Apply commonly opens an employer site. Keep the
        # LinkedIn application route separate from the employer-career route.
        return easy
    if platform == "naukri":
        return [b for b in cands if not _external_control(b) and _native_apply_target(b, page.url)]
    if platform == "career":
        cands = [b for b in cands if not b.get("soft")] or cands
        # Workday translates the label, but its posting-specific link is stable.
        # Never replay the original Apply on the subsequent Apply Manually chooser.
        from ats_preflight import is_workday_host
        if is_workday_host(urlparse(url).hostname or "") and not _workday_manual(cands, url):
            links = [b for b in buttons if b.get("workday_entry")]
            if links:
                exact = [b for b in links if b.get("href") and not b.get("disabled") and not b.get("cookie")
                         and not b.get("form") and not b.get("data_urls")
                         and _workday_manual_link(url, b["href"], entry=True)]
                if exact and not urlparse(url).path.rstrip("/").endswith("/apply"):
                    return exact[:1]
                cands = [b for b in cands if not b.get("workday_entry")]
        # Some layouts (including Ashby) wrap a visual button in its actual
        # link. Collapse the child only when both describe the same action.
        links = {b["i"]: b for b in cands if b.get("tag") == "a" and b.get("href") and b.get("i")}
        if links:
            cands = [b for b in cands if not (
                b.get("tag") == "button" and not b.get("form") and not b.get("data_urls")
                and (parent := links.get(b.get("enclosing_link")))
                and b.get("text") == parent.get("text") and b.get("aria") == parent.get("aria")
                and not parent.get("data_urls"))]
        if portal:
            if portal == "smartrecruiters" and allowed_publication is None:
                allowed_publication = portals.capture_publication("smartrecruiters", page)
            cands = portals.entry_buttons(portal, url, buttons, cands, allowed_publication=allowed_publication)
        else:
            cands = _match_posting_seq_links(url, cands, result=result)
    return cands


def _external_control(button):
    return any(re.match(r"^(?:apply on (?:the )?(?:company|employer)(?:'s)? (?:site|website)|external apply|apply externally)\W*$", t, re.I)
               for t in (button.get("text", ""), button.get("aria", "")))


def _native_apply_target(button, source):
    href = button.get("href") or ""
    if not href:
        return button.get("tag") != "a"
    try:
        from urllib.parse import urljoin
        return _same_application_origin(source, urljoin(source, href))
    except ValueError:
        return False


def _same_application_origin(source, target):
    """No implicit trust of a different employer/ATS or a downgraded origin."""
    try:
        a, b = urlparse(source), urlparse(target)
        if (a.scheme not in ("http", "https") or b.scheme not in ("http", "https")
                or b.username is not None or b.password is not None):
            return False
        if not a.hostname or not b.hostname:
            return False
        return (a.hostname.lower().removeprefix("www.") == b.hostname.lower().removeprefix("www.")
                and a.port == b.port and (a.scheme == b.scheme or a.scheme == "http" and b.scheme == "https"))
    except (TypeError, ValueError):
        return False


def _own_sign_in_host(origin: str, page, company: str) -> bool:
    """The employer's own sign-in page on another service address of his domain: careers.acme.com and login.acme.com."""
    import site_accounts
    try:
        one, two = ((urlparse(u).hostname or "").lower().removeprefix("www.") for u in (origin, page.url))
        return (site_accounts._same_employer(one, two, both=True) and _same_brand_subdomain(origin, page.url, company)
                and _login_required(page, _blockers(page)))
    except (TypeError, ValueError):
        return False


_MULTI_TENANT_DOMAINS = {
    "myworkdayjobs.com", "myworkdaysite.com", "greenhouse.io", "lever.co", "ashbyhq.com",
    "smartrecruiters.com", "workable.com", "github.io", "gitlab.io", "pages.dev", "netlify.app",
    "vercel.app", "cloudfront.net", "amazonaws.com", "azurewebsites.net", "bamboohr.com",
    "oraclecloud.com", "taleo.net", "icims.com", "successfactors.com", "successfactors.eu",
    "darwinbox.in", "keka.com", "jobvite.com", "freshteam.com", "zohorecruit.com",
    "zohorecruit.in", "eightfold.ai", "phenompeople.com", "avature.net", "teamtailor.com",
    "personio.de", "personio.com", "herokuapp.com", "onrender.com", "blogspot.com",
    "wordpress.com", "google.com", "breezy.hr", "recruitee.com",
    "web.app", "firebaseapp.com", "notion.site", "force.com", "site.com",
    "webflow.io", "workers.dev", "duckdns.org", "nip.io", "sslip.io", "xip.io",
    "fly.dev", "railway.app", "glitch.me", "replit.app", "deno.dev", "surge.sh", "appspot.com",
    "no-ip.org", "ddns.net", "dynu.net", "ngrok.io", "ngrok-free.app", "trycloudflare.com",
    "linkedin.com", "facebook.com", "instagram.com", "twitter.com", "x.com", "youtube.com",
}
_TWO_PART_SUFFIXES = {
    "co.in", "co.uk", "com.au", "org.in", "ac.in", "gov.in", "net.in",
    "org.uk", "ac.uk", "gov.uk", "com.br", "co.jp", "co.nz", "co.za",
    "net.uk", "me.uk", "ltd.uk", "plc.uk", "sch.uk", "nic.in", "firm.in",
    "gen.in", "ind.in", "net.au", "org.au", "edu.au", "gov.au", "asn.au", "id.au",
    "com.sg", "net.sg", "org.sg", "gov.sg", "edu.sg", "per.sg",
    "co.id", "web.id", "or.id", "ac.id", "sch.id", "go.id", "net.id",
    "com.mx", "org.mx", "net.mx", "edu.mx", "gob.mx",
    "com.cn", "net.cn", "org.cn", "gov.cn", "edu.cn",
    "co.kr", "or.kr", "ne.kr", "ac.kr", "go.kr", "re.kr", "pe.kr",
    "com.tr", "net.tr", "org.tr", "edu.tr", "gov.tr",
    "com.tw", "net.tw", "org.tw", "edu.tw", "gov.tw", "idv.tw",
    "com.hk", "net.hk", "org.hk", "edu.hk", "gov.hk", "idv.hk",
    "com.my", "net.my", "org.my", "edu.my", "gov.my",
    "co.il", "org.il", "net.il", "ac.il", "gov.il",
    "net.nz", "org.nz", "ac.nz", "govt.nz", "school.nz", "maori.nz",
    "org.za", "net.za", "ac.za", "gov.za", "web.za",
    "ne.jp", "or.jp", "ac.jp", "go.jp", "ed.jp", "gr.jp",
    "net.br", "org.br", "gov.br", "edu.br",
    "com.ar", "net.ar", "org.ar", "edu.ar", "gob.ar",
    "com.co", "org.co", "net.co", "edu.co", "gov.co",
    "co.th", "ac.th", "or.th", "go.th", "in.th",
    "com.pk", "net.pk", "org.pk", "edu.pk", "gov.pk",
    "com.ph", "net.ph", "org.ph", "edu.ph", "gov.ph",
    "com.vn", "net.vn", "org.vn", "edu.vn", "gov.vn",
    "com.sa", "net.sa", "org.sa", "edu.sa", "gov.sa",
    "co.ae", "net.ae", "org.ae", "ac.ae", "gov.ae",
    "com.eg", "edu.eg", "gov.eg", "com.ng", "co.ke", "co.ug", "co.tz",
    "com.bd", "com.lk", "com.np", "com.pe", "com.ec", "com.uy", "com.ve",
    "com.pl", "net.pl", "org.pl", "com.ua", "net.ua", "org.ua",
}
# Conservative fallback for country-code suffixes not explicitly listed above.
_CC_SECOND_LEVEL = {"ac", "asn", "co", "com", "edu", "firm", "gen", "go", "gob",
                    "gov", "govt", "id", "idv", "ind", "mil", "net", "nic", "or",
                    "org", "sch", "school", "web"}


def _registrable_domain(host: str) -> str:
    h = (host or "").strip().lower().rstrip(".")
    if not h or "." not in h:
        return ""
    try:
        ipaddress.ip_address(h)
        return ""
    except ValueError:
        pass
    import career_resolve
    if career_resolve.ATS_HOST_RX.search(h):
        return ""
    parts = h.split(".")
    if len(parts) < 2 or any(not p for p in parts):
        return ""
    last2 = ".".join(parts[-2:])
    if last2 in _MULTI_TENANT_DOMAINS:
        return ""
    if last2 in _TWO_PART_SUFFIXES or (len(parts[-1]) == 2 and parts[-2] in _CC_SECOND_LEVEL):
        if len(parts) < 3:
            return ""
        reg = ".".join(parts[-3:])
        return "" if reg in _MULTI_TENANT_DOMAINS else reg
    return last2


def _same_brand_subdomain(origin: str, target: str, company: str = "") -> bool:
    import career_resolve
    try:
        a, b = urlparse(origin), urlparse(target)
        if (a.scheme not in ("http", "https") or b.scheme not in ("http", "https")
                or b.username is not None or b.password is not None):
            return False
        if a.scheme == "https" and b.scheme != "https":
            return False
        if b.port not in (None, 443 if b.scheme == "https" else 80):
            return False
        if a.port not in (None, 443 if a.scheme == "https" else 80) and a.port != b.port:
            return False
        if _same_application_origin(origin, target):
            return True
        ra, rb = _registrable_domain(a.hostname or ""), _registrable_domain(b.hostname or "")
        return bool(ra) and ra == rb and career_resolve.owned_registrable_domain(target, company)
    except (TypeError, ValueError):
        return False


def _employer_own_domain(url: str, company: str) -> bool:
    """True when `url` is https on the employer's own registrable domain, named exactly after the company
    (jobs.johnsoncontrols.com for Johnson Controls). Look-alikes (johnsoncontrolsjobs.com), the name as a mere
    subdomain, aggregators and ATS hosts are refused."""
    import career_resolve
    try:
        u = urlparse(url or "")
        if (u.scheme != "https" or u.username is not None or u.password is not None or u.port not in (None, 443)
                or not career_resolve.owned_registrable_domain(url, company)):
            return False
        label = re.sub(r"[^a-z0-9]", "", career_resolve._registrable_label(u.hostname or ""))
        name = re.sub(r"[^a-z0-9]", "", career_resolve._LEGAL_WORD_RX.sub(" ", str(company).lower()))
        return len(label) >= 3 and label == name
    except (TypeError, ValueError):
        return False


# Words around a tenant name in a portal's host ("careers-acme", "acme-jobs").
_TENANT_EXTRA_RX = re.compile(r"^(?:careers?|jobs?|recruiting|apply|hr)-|-(?:careers?|jobs?|recruiting|hr)$")


def _portal_proof(page, url: str, job: dict) -> str:
    """Why a hosted portal's page belongs to this company, "" = not proven. The address must name a tenant and one job. Then
    one of: the tenant is the company's whole name; the employer's own site linked to exactly this job; the page's own job
    data names the company, by its whole name, with the exact title. The title check itself is the caller's."""
    import ats
    import career_resolve
    from ats import portals
    kind, company = ats.detect(url), str(job.get("company") or "").strip()
    who = portals.identity(kind, url) if kind in portals.HOSTS else None
    if not who or not all(who) or not company:
        return ""
    if job.get("_linked_portal") == (kind, *who):
        return "employer_link"
    slug = _TENANT_EXTRA_RX.sub("", re.split(r"[.:]", str(who[0]).lower())[0])
    tenant = re.sub(r"[^a-z0-9]", "", slug) if career_resolve.hyphens_fit(slug, company) else ""
    names = {re.sub(r"[^a-z0-9]", "", x) for x in (career_resolve._LEGAL_WORD_RX.sub(" ", company.lower()), company.lower())}
    if len(tenant) >= 3 and tenant in names:
        return "tenant"
    try:
        found = career_resolve.job_data(page.content()) if page is not None else []
    except Exception:  # noqa: BLE001 - a page that is still moving proves nothing
        return ""
    exact = [p for p in found if _title_key(p.get("title")) in _title_keys(job)]
    return "job_data" if len(found) == len(exact) == 1 and career_resolve.names_company(exact[0], company) else ""


def _on_job_site(page, job: dict) -> bool:
    """The page is a job site that shows this employer's job, not the employer's own page: from the lists of job sites, or
    because its own job data names the employer's website on another domain and nothing in the address is the employer's."""
    import ats
    import career_resolve
    url, company = page.url or "", str(job.get("company") or "")
    if ats.detect(url) or is_form_host(url) or not url.startswith("http"):
        return False
    if career_resolve.is_job_site(url, company):
        return True
    if career_resolve.owned_registrable_domain(url, company):
        return False
    try:
        found = career_resolve.job_data(page.content())
    except Exception:  # noqa: BLE001
        return False
    if len(found) != 1 or not isinstance(found[0].get("hiringOrganization"), dict):
        return False
    org, u = found[0]["hiringOrganization"], urlparse(url)
    links = [x for v in (org.get("sameAs"), org.get("url")) for x in (v if isinstance(v, list) else [v]) if isinstance(x, str) and x]
    homes = {d for x in links if (d := _registrable_domain(urlparse(x).hostname or ""))} - _SOCIAL
    where = re.sub(r"[^a-z0-9]", "", ((u.hostname or "") + (u.path.split("/") + [""])[1]).lower())
    return bool(homes) and _registrable_domain(u.hostname or "") not in homes and not any(w in where for w in career_resolve._company_words(company))


# Profile pages that an organisation lists beside its website.
_SOCIAL = {"linkedin.com", "facebook.com", "twitter.com", "x.com", "instagram.com", "youtube.com", "wikipedia.org", "wikidata.org", "xing.com",
           "glassdoor.com", "crunchbase.com", "github.com", "tiktok.com"}


def _unproven(page, scope, why: str, attempted: bool) -> str:
    """What the bot saw, what was sent and what comes next, when a page or a form can not be tied to the job."""
    at = (urlparse((scope if scope is not None else page).url or "").hostname or "").lower() or "another site"
    saw = (f"The application form on this page comes from {at}, and the bot could not prove that it is the form of this job: {why}." if scope is not None else
           f"The link of this job led to {at}, and the bot could not prove that this is the employer's page for this job.")
    return f"{saw} " + ("It is not clear whether the application was sent. Check with the employer." if attempted else
                        "Nothing was sent. Open the page and apply there yourself.")


def _ukg_sign_in(origin: str, target: str) -> bool:
    """Identify the sign-in wall, without trusting it as a form, login or redirect destination."""
    from ats import portals
    from urllib.parse import urlsplit
    try:
        dest = urlsplit(target)
        return (dest.scheme == "https" and dest.netloc.lower() in {"signin-us.ukg.net", "signin-us.ukg.net:443"}
                and dest.path in {"/u/login", "/u/login/"} and portals.identity("ukg", origin) is not None)
    except ValueError:
        return False


def _redirected_to_job_index(origin, page):
    """A vacancy that now resolves to a directory can show matching titles and real Apply links."""
    src, dst = urlparse(origin), urlparse(page.url)
    if dst.query or dst.fragment or not re.search(r"/(?:vacanc(?:y|ies)|jobs?|positions?|openings?)/[^/]+", src.path, re.I):
        return False
    if not re.search(r"/(?:vacancies|jobs|positions|openings|search-jobs|job-search)/?$", dst.path, re.I):
        return False
    if dst.path.rstrip("/") == src.path.rstrip("/"):
        return False
    # /vacancy/<slug> -> /jobs and /jobs/<id> -> /jobs are bare indexes even before cards render.
    prefix = re.split(r"/(?:vacanc(?:y|ies)|jobs?|positions?|openings?)/", src.path, maxsplit=1, flags=re.I)[0]
    return prefix == dst.path.rstrip("/").rsplit("/", 1)[0]


def _checked_address(job, res, page, scope, shot_dir=None) -> str:
    """The address of the page that _route_changed looked at and did not refuse, "" = refused (res says why). A page can move
    between the look at its address and the look at its content: then it is looked at once more."""
    for _ in range(4):
        at = page.url
        if _route_changed(job, res, page, scope, shot_dir=shot_dir):
            return ""
        if page.url == at:
            return at
    res.update(status="unconfirmed" if res.get("submission_attempted") else "no_form", reason_code="unverified_redirect",
               reason="The page keeps moving to other addresses. Nothing more was filled.")
    return ""


def _shows_another_job(job, res, page, scope=None) -> bool:
    """True (res says why) when the open page, or the frame with its form, names another job, employer or place than the
    chosen job: a reused job number, a link that moved on, a single page app that shows its next job."""
    import posting_page
    if res.get("submission_attempted") and scope is None:
        return False  # the page after a press is judged by what it says about the application
    why = posting_page.another_job(page, job, form=scope is not None)
    if not why and scope is not None and scope is not page:
        why = posting_page.another_job(scope, job, url=str(job.get("url") or ""))
    if not why:
        return False
    attempted = bool(res.get("submission_attempted"))
    res.update(status="unconfirmed" if attempted else "no_form", reason_code="posting_mismatch",
               reason=f"{why} {'Check with the employer.' if attempted else 'Nothing was sent. Open the job and check its link.'}")
    return True


def _route_changed(job, res, page, scope=None, after_click=False, shot_dir=None):
    """True (res says why) when the page or form left the verified origin. A move to the company's own verified ATS is
    accepted before any submission, but never right after a click a live run counts as a possible submission
    (after_click: an Apply click that is not proven to have sent nothing, a Next click): the live run refuses that move, so a preview must
    refuse it too and never report a form ready that the live run would stop on."""
    if (res.get("application_method", "career") == "career"
            and _posting_seq_switched(job, page.url, scope.url if scope is not None else "")):
        _stop_posting_seq(res)
        return True
    origin = job.get("_verified_origin") or job["url"]
    scope_origin = job.get("_verified_scope") or origin
    page_ok = _same_application_origin(origin, page.url) or (
        scope is None and not res.get("submission_attempted") and _own_sign_in_host(origin, page, str(job.get("company") or "")))
    scope_ok = scope is None or _same_application_origin(origin, scope.url) or _same_application_origin(scope_origin, scope.url)
    if scope is not None and job.get("_embedded_form"):
        import form_embeds
        why = form_embeds.destination(job, page, scope, known=job["_embedded_form"])[1]
        if why:
            attempted = bool(res.get("submission_attempted"))
            res.update(status="unconfirmed" if attempted else "no_form", reason_code="posting_mismatch", reason=_unproven(page, scope, why, attempted))
            return True
    if page_ok and scope_ok:
        from ats import portals
        if res.get("application_method", "career") == "career":
            if not res.get("submission_attempted") and _redirected_to_job_index(origin, page):
                res.update(status="no_form", reason_code="posting_redirected",
                           reason="This link now opens the employer's jobs list. Find a current link for this exact role.")
                return True
            allowed_pub = job.get("_smartrecruiters_publication")
            for source, target in [(origin, page.url), (scope_origin, scope.url if scope is not None else scope_origin)]:
                if not portals.consistent(source, target, allowed_publication=allowed_pub):
                    attempted = bool(res.get("submission_attempted"))
                    res.update(status="unconfirmed" if attempted else "no_form", reason_code="posting_mismatch",
                               reason="The application changed employer or posting. Check the job before continuing.")
                    return True
            return _shows_another_job(job, res, page, scope)
        return False

    if (not page_ok and res.get("application_method", "career") == "career"
            and not res.get("submission_attempted") and _ukg_sign_in(origin, page.url)):
        blockers = _blockers(page)
        if blockers["challenge"]:
            res.update(status="no_form", reason_code="human_verification", reason="UKG requires a human check on its sign-in page.")
        elif blockers.get("denied"):
            res.update(status="error", reason_code="access_denied", reason="UKG denied access. Check the posting directly.")
        else:
            res.update(status="no_form", reason_code="account_required",
                       reason="UKG requires sign-in. Open the original posting and sign in on the company site.")
        return True

    def allowed_ats(url: str) -> bool:
        import ats
        import ats_preflight
        import career_resolve
        from urllib.parse import parse_qs, unquote
        try:
            src, dst = urlparse(origin), urlparse(url)
            if dst.username is not None or dst.password is not None:
                return False
            if dst.port not in (None, 443 if dst.scheme == "https" else 80):
                return False
        except (TypeError, ValueError):
            return False
        if src.scheme == "https" and dst.scheme != "https":
            return False
        if dst.scheme not in ("http", "https"):
            return False
        kind = ats.detect(url)
        company = (job.get("company") or "").strip()
        if not kind or not company:
            return False
        host = (dst.hostname or "").lower().rstrip(".")
        parts = [unquote(s).lower() for s in dst.path.split("/") if s]
        legal_rx = re.compile(r"\b(private|pvt|limited|ltd|llp|llc|inc|corp|corporation)\b\.?", re.I)
        if kind == "workday":
            company_words = [w for w in re.findall(r"[a-z0-9]+", company.lower()) if not legal_rx.fullmatch(w)]
            significant = [w for w in company_words
                           if len(w) >= 3 and w.isalpha() and w not in career_resolve.WORKDAY_GENERIC_COMPANY_WORDS]
            if not significant:
                return False
            wd_match = ats_preflight.WORKDAY_HOST_RX.fullmatch(host)
            if wd_match:
                tenant = wd_match[1].lower()
                if parts and re.fullmatch(r"[a-z]{2,3}-[a-z]{2}", parts[0]):
                    parts = parts[1:]
                if not parts:
                    return False
                site = parts[0]
            elif ats_preflight.WORKDAY_SITE_HOST_RX.fullmatch(host):
                if parts and re.fullmatch(r"[a-z]{2,3}-[a-z]{2}", parts[0]):
                    parts = parts[1:]
                if len(parts) < 3 or parts[0] != "recruiting":
                    return False
                tenant, site = parts[1], parts[2]
            else:
                return False
            joined_company = "".join(company_words)
            joined_sig = "".join(significant)
            company_word_set = set(company_words)
            sig_set = set(significant)
            for label in (tenant, site):
                tokens = [t for t in re.split(r"[_.0-9-]+", label) if t]
                token_set = set(tokens)
                alnum = re.sub(r"[^a-z0-9]", "", label)
                alnum_no_suffix = re.sub(r"(?:careers?|jobs?|external|software)$", "", alnum)
                if joined_company in (alnum, alnum_no_suffix) or joined_sig in (alnum, alnum_no_suffix):
                    return True
                non_generic = {t for t in token_set if len(t) > 2 and t not in career_resolve.WORKDAY_GENERIC_COMPANY_WORDS}
                if sig_set.issubset(token_set) and non_generic.issubset(company_word_set):
                    return True
            return False
        if not parts:
            return False
        slug = parts[0]
        from ats import portals
        if kind == "zohorecruit":
            tenant = re.sub(r"[^a-z0-9]", "", host.split(".", 1)[0])
            company_slug = re.sub(r"[^a-z0-9]", "", legal_rx.sub(" ", company.lower()))
            full_slug = re.sub(r"[^a-z0-9]", "", company.lower())
            return bool(portals.identity(kind, url)) and bool(tenant) and tenant in {x for x in (company_slug, full_slug) if x}
        if kind in portals.HOSTS and (kind != "smartrecruiters" or not portals.identity(kind, url)
                                      or not portals.identity(kind, url)[1].isdigit()):
            # A hosted portal is accepted with proof only: tenant, job number and whose tenant it is.
            return dst.scheme == "https" and bool(_portal_proof(page if url == page.url else None, url, job))
        if kind == "greenhouse" and slug == "embed":
            slug = (parse_qs(dst.query).get("for") or [""])[0].lower()
        board_slug = re.sub(r"[^a-z0-9]", "", slug) if career_resolve.hyphens_fit(slug, company) else ""
        company_slug = re.sub(r"[^a-z0-9]", "", legal_rx.sub(" ", company.lower()))
        full_slug = re.sub(r"[^a-z0-9]", "", company.lower())
        return bool(board_slug) and board_slug in {x for x in (company_slug, full_slug) if x}

    def exact_title_shown(title: str, scope_obj) -> bool:
        want = " ".join(title.casefold().split())
        if not want:
            return False
        try:
            body = (_body_text(scope_obj) if scope_obj is page
                    else scope_obj.evaluate("() => document.body ? document.body.innerText : ''")) or ""
        except Exception:  # noqa: BLE001
            body = ""
        if any(" ".join(line.casefold().split()) == want for line in body.splitlines()):
            return True
        try:
            doc_title = (scope_obj.title() if scope_obj is page
                         else scope_obj.evaluate("() => document.title || ''")) or ""
        except Exception:  # noqa: BLE001
            doc_title = ""
        return any(" ".join(seg.casefold().split()) == want
                   for seg in re.split(r"\s+(?:-|–|—|\||@|::)\s+", doc_title)) or _exact_title(scope_obj, job)

    def title_rendered() -> bool:
        """A trusted destination can still be a loading shell right after the redirect: wait briefly, read-only."""
        if exact_title_shown(title, page):
            return True
        company = job.get("company", "")
        if page_ok or not (allowed_ats(page.url) or _same_brand_subdomain(origin, page.url, company)
                           or _employer_own_domain(page.url, company)):
            return False
        for _ in range(10):
            if not callable(getattr(page, "wait_for_timeout", None)):
                return False
            page.wait_for_timeout(500)
            if exact_title_shown(title, page):
                return True
        return False

    if (not after_click and not res.get("submission_attempted") and scope is None
            and res.get("application_method", "career") == "career"):
        # forms.gle/<short_id> is Google's URL shortener (its slug differs from the expanded /forms/d/e/<form_id> ID).
        def _gform(u: str, rx: str):
            try:
                p = urlparse(u or "")
                if p.scheme != "https" or p.username is not None or p.password is not None or p.port not in (None, 443):
                    return None
                return re.fullmatch(rx, p.path), (p.hostname or "").lower(), p
            except (TypeError, ValueError):
                return None
        src_g = _gform(origin, r"/([A-Za-z0-9_-]{4,64})/?")
        dst_g = _gform(page.url, r"/forms/d/e/([A-Za-z0-9_-]{10,160})/(viewform|closedform)/?")
        if src_g and src_g[0] and src_g[1] == "forms.gle" and dst_g and dst_g[0] and dst_g[1] == "docs.google.com":
            blockers = _blockers(page)
            if not blockers["challenge"] and not blockers.get("denied") and not _login_required(page, blockers):
                if dst_g[0][2] == "closedform":
                    res.update(status="closed", reason="the job is closed / no longer accepting applications")
                    return True
                import selected_apply
                from posting_identity import canonical_posting_url
                dest = canonical_posting_url(page.url) or page.url
                blocked = selected_apply.reserve_redirect(job, dest, dry=bool(res.get("dry_run")))
                if blocked:
                    res["verified_url"] = dest
                    res.update(blocked)
                    return True
                job["_verified_origin"] = page.url
                res["verified_url"] = dest
                return False

    embedded, unproven = "", ""
    if res.get("application_method", "career") == "career" and not res.get("submission_attempted") and not after_click:
        title = (job.get("title") or "").strip()
        blockers = _blockers(page)
        cross_scope = scope is not None and not scope_ok and not _same_application_origin(page.url, scope.url)
        if cross_scope and page_ok:
            import form_embeds
            embedded, unproven = form_embeds.destination(job, page, scope)
            if not embedded:
                attempted = bool(res["submission_attempted"])
                res.update(status="unconfirmed" if attempted else "no_form", reason_code="unverified_redirect",
                           reason=_unproven(page, scope, unproven or "it could not be tied to this job", attempted))
                return True
        if (title and not blockers["challenge"] and not blockers.get("denied")
                and not _login_required(page, blockers)
                and (embedded or title_rendered())
                and (not cross_scope or embedded or exact_title_shown(title, scope))):
            company = job.get("company", "")
            urls_ok = (page_ok or allowed_ats(page.url) or _same_brand_subdomain(origin, page.url, company)
                       or (scope is None and _employer_own_domain(page.url, company))) and (
                scope is None or scope_ok or _same_application_origin(page.url, scope.url)
                or embedded or allowed_ats(scope.url) or _same_brand_subdomain(origin, scope.url, company)
            )
            if urls_ok and _shows_another_job(job, res, page, scope):
                return True
            if urls_ok:
                import ats
                from posting_identity import canonical_posting_url
                import selected_apply
                if not page_ok:
                    dest = canonical_posting_url(page.url) or page.url
                    blocked = selected_apply.reserve_redirect(job, dest, dry=bool(res.get("dry_run")))
                    if blocked:
                        res["verified_url"] = dest
                        res.update(blocked)
                        return True
                    job["_verified_origin"] = page.url
                    detected_ats = ats.detect(page.url)
                    if detected_ats:
                        res["ats"] = detected_ats  # verified ATS page switches to its adapter (apply_one reads it)
                    res["verified_url"] = dest
                if cross_scope:
                    dest_scope = canonical_posting_url(embedded or scope.url) or embedded or scope.url
                    blocked = selected_apply.reserve_redirect(job, dest_scope, dry=bool(res.get("dry_run")))
                    if blocked:
                        res["verified_url"] = dest_scope
                        res.update(blocked)
                        return True
                    if embedded:
                        job["_embedded_form"] = form_embeds.frame_of(scope.url)
                        if kind := ats.detect(scope.url):
                            res["ats"] = kind  # the form's own system fills its special controls
                    job["_verified_scope"] = embedded or scope.url
                    res["verified_url"] = dest_scope
                return False
    from posting_identity import canonical_posting_url
    dest_url = ""
    try:
        raw_url = page.url or ""
        if raw_url.startswith(("http://", "https://")):
            # Diagnostics need the destination path, not its signed query or fragment.
            canonical = canonical_posting_url(raw_url)
            if canonical:
                dest_url = urlparse(canonical)._replace(query="", fragment="").geturl()
    except Exception:  # noqa: BLE001
        dest_url = ""
    if dest_url:
        res["redirect_url"] = dest_url
    if shot_dir is not None:
        try:
            Path(shot_dir).mkdir(parents=True, exist_ok=True)
            shot = Path(shot_dir) / f"redirect-{digits(job.get('id')) or 'job'}-{int(time.time())}.png"
            page.screenshot(path=str(shot), full_page=True)
            res["screenshot"] = str(shot)
        except Exception:  # noqa: BLE001 - screenshot is diagnostic evidence only
            pass
    attempted = bool(res["submission_attempted"])
    res.update(status="unconfirmed" if attempted else "no_form", reason_code="unverified_redirect",
               reason=_unproven(page, scope if page_ok else None, unproven or ("the page did not show a verified application form for this job" if after_click else "the page asks for a sign-in or a human check, or does not show the exact job title"), attempted))
    return True


def _public_external_url(value, source):
    """Return only a direct public-looking employer/ATS link, without following it.

    This is evidence of the advertised destination, not proof that the target
    belongs to the employer. The caller must independently validate that route.
    """
    from career_apply_select import is_company_page
    try:
        if not isinstance(value, str) or not value or len(value) > 2048 or re.search(r"[\s\\\x00-\x1f\x7f]", value):
            return ""
        u = urlparse(value)
        host = (u.hostname or "").lower().rstrip(".")
        source_host = (urlparse(source).hostname or "").lower().rstrip(".")
        if u.scheme not in ("https", "http") or not host or u.username or u.password or host == source_host:
            return ""
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".test", ".invalid", ".example")):
            return ""
        try:
            ipaddress.ip_address(host)
            return ""  # do not hand off literal IP destinations
        except ValueError:
            if "." not in host or not re.fullmatch(r"[a-z0-9.-]+", host):
                return ""
        if u.port not in (None, 80, 443) or not (is_company_page(value) or is_form_host(value)):
            return ""
        return value
    except (TypeError, ValueError):
        return ""


def _passive_external_urls(button, source):
    """Return passive destination URLs declared on a control (href / data-*), or None if none are declared."""
    raw = []
    if button.get("tag") == "a":
        href = (button.get("href") or "").strip()
        if href and not href.startswith("#"):
            raw.append(href)
    for attr_val in button.get("data_urls") or ():
        val = str(attr_val or "").strip()
        if val and not val.startswith("#"):
            raw.append(val)
    if not raw:
        return None
    return {_employer_url(_unwrap_linkedin_redirect(val), source) for val in raw}


APPLY_PATH_SUFFIX_RX = re.compile(r"/(?:apply|application)/?$", re.I)


def _apply_link(page, job, buttons):
    """Career lane: the one employer destination this page's Apply controls declare (href / data-* URL), read from
    markup only; nothing is clicked. -> (url, detail), detail in: ats | not_ats | none | undeclared_control |
    ambiguous | title_mismatch. The URL loses its fragment and a trailing /apply or /application, so the bot lands
    on the job page, where the exact-title check and the ATS adapter start."""
    import ats
    if not job.get("title") or not title_matches(job["title"], _body_text(page), need=1.0):
        return "", "title_mismatch"
    controls = [b for b in buttons if not b["disabled"] and (_apply_match(b) or _external_control(b))
                and not (b.get("form") and b.get("type") == "submit")]
    if not controls:
        return "", "none"
    declared = [_passive_external_urls(b, page.url) for b in controls]
    if any(d is None for d in declared):
        return "", "undeclared_control"  # a control that names no destination is never clicked to find one
    urls = set().union(*declared)
    if "" in urls:
        return "", "ambiguous"  # an unsafe, job-board or LinkedIn destination among them
    urls = {APPLY_PATH_SUFFIX_RX.sub("", u.split("#", 1)[0]) for u in urls}
    if len(urls) != 1:
        return "", "ambiguous"
    url = next(iter(urls))
    kind = ats.detect(url)
    if kind:
        from ats import portals
        if kind in portals.HOSTS and (kind != "smartrecruiters" or not portals.identity(kind, url)
                                      or not portals.identity(kind, url)[1].isdigit()):
            who = portals.identity(kind, url)
            if not who or not all(who):
                return url, "not_ats"
            if _employer_own_domain(page.url, str(job.get("company") or "")) and _exact_title(page, job):
                job["_linked_portal"] = (kind, *who)  # the employer's own page of this job names this tenant and number
        return url, "ats"
    return url, "not_ats"


def _external_route(page, job, buttons, ctx=None, platform="", res=None, dry=True, on_stage=None):
    """The employer URL a matched job detail advertises for applying, or "".

    Sources, in order: (1) the single explicit Apply link (<a href>, or on Naukri also passive data-* URL
    attributes on an external Apply control) on the page; a LinkedIn safety/redirect href (linkedin.com/safety/go,
    /redir/redirect) is unwrapped locally to its `url` parameter, never requested; on LinkedIn also (2) LinkedIn's
    own apply data embedded in the job page's <script>/<code> blocks (companyApplyUrl / offsiteApplyUrl /
    externalApplyUrl), and (3) the URL of the tab the plain (non-Easy) Apply button opens: that tab is only read,
    then closed, nothing is typed or clicked in it. On Naukri an unverified button without a passive destination is
    never clicked in a preview (dry=True), and in a live run only a single clearly external "apply on company site"
    control is clicked after marking submission_attempted=True until a distinct external employer tab is confirmed.
    Every candidate must pass _employer_url (public http(s); no LinkedIn host, job board, IP or private host).
    LinkedIn tracking parameters (source=LinkedIn, trk, urlhash, refId, ...) are removed, so one destination
    repeated with and without them counts once and is handed off without them; any second distinct destination makes
    the result "". The caller re-verifies the route before any form is filled."""
    mark = on_stage or (lambda stage: _report_stage(job, stage))

    def record(key: str, val: str) -> None:
        if res is not None:
            res[key] = val

    body = _body_text(page)
    if not job.get("title") or not title_matches(job["title"], body, need=1.0):
        record("external_detail", "title_mismatch")
        return ""
    if job.get("company") and not title_matches(job["company"], body, need=1.0):
        record("external_detail", "company_mismatch")
        return ""
    candidates = [b for b in buttons if not b["disabled"] and (_button_match(b, APPLY_RX) or _external_control(b))]
    # Do not hand off if another enabled Apply control points elsewhere or has no explicit destination.
    if platform == "naukri":
        passive_sets = [_passive_external_urls(b, page.url) if (b["tag"] == "a" or _external_control(b)) else None
                        for b in candidates]
        if passive_sets and all(s is not None for s in passive_sets):
            urls = set().union(*passive_sets)
            if len(urls) == 1 and "" not in urls:
                src = "data" if any(b.get("data_urls") or b["tag"] != "a" for b in candidates) else "href"
                record("external_source", src)
                return next(iter(urls))
            record("external_detail", "ambiguous")
            return ""
        if any(s is not None for s in passive_sets):
            record("external_detail", "ambiguous")
            return ""
        # Naukri's company-site control has no passive URL: never click in preview, and in a live run click only
        # a single clearly external "apply on company site" button while recording a possible submission first.
        external = [b for b in candidates if _external_control(b) and b["tag"] != "a"
                    and not (b.get("form") and b.get("type") == "submit")]
        if dry or len(external) != len(candidates) or ctx is None:
            record("external_detail", "preview_no_click" if dry else (
                "ambiguous" if len(external) != len(candidates) else "popup_none_or_unsafe"))
            return ""
        unique = _unique_apply(external) if external else None
        if not unique or (ROOT / "data" / "STOP").exists():
            record("external_detail", "ambiguous" if not unique else "popup_none_or_unsafe")
            return ""
        before_url = page.url
        before_body = body
        prior_attempt = bool(res.get("submission_attempted")) if res is not None else False
        if res is not None:
            res["submission_attempted"] = True
            mark("apply_click")
        import career_apply_blanks as blanks
        traffic = blanks.traffic_of(page)
        if traffic is not None:
            traffic.start(before_url)
        info = {}
        try:
            dest = _popup_apply_url(ctx, page, unique, info)
            page.wait_for_timeout(2000)
            after_body = _body_text(page)
            here = page.url
        except Exception:  # noqa: BLE001 - the page is gone: nobody can say what the click did
            record("external_detail", "click_error")
            return ""
        same_page = here.split("#", 1)[0] == before_url.split("#", 1)[0]
        if not dest and not same_page and not _same_application_origin(before_url, here):
            dest, info["why"] = _employer_url(here, before_url), "destination_refused"  # it opened in this very tab
        # The button says that the employer takes the application, so the board is asked only one thing: did the click send
        # it anything (a request that is no statistic, or one that says "apply"), or show a receipt?
        if _may_be_sent(before_body, after_body) or _may_be_sent(before_body, info.get("text", "")):
            why = "receipt_text"
        elif not after_body.strip():
            why = "click_error"
        elif traffic is None or not traffic.silent(reads=True, own=True):
            why = "board_request"
        else:
            if res is not None:
                res["submission_attempted"] = prior_attempt
                mark("filling")  # proven: this press sent nothing
            if dest:
                record("external_source", "popup")
                return dest
            record("external_detail", info.get("why") or "no_tab")
            return ""
        record("external_detail", why)
        if res is not None and traffic is not None:
            res["apply_press"] = {"kind": "external", "proof": "", "requests": traffic.evidence()}
        return ""
    urls = {_employer_url(_unwrap_linkedin_redirect(b.get("href", "")), page.url) if b["tag"] == "a" else ""
            for b in candidates}
    if len(urls) == 1 and "" not in urls:
        record("external_source", "href")
        return next(iter(urls))
    if platform != "linkedin":
        record("external_detail", "ambiguous")
        return ""
    embedded = _embedded_apply_url(page)
    if embedded is not None:
        record("external_source" if embedded else "external_detail", "embedded" if embedded else "embedded_unsafe")
        return embedded  # "" when the embedded data is unsafe or ambiguous: do not fall through to a click
    if dry:
        record("external_detail", "preview_no_click")
        return ""
    prior_attempt = bool(res.get("submission_attempted")) if res is not None else False
    if res is not None:
        res["submission_attempted"] = True
        mark("apply_click")
    import career_apply_blanks as blanks
    before_body, traffic, info = _body_text(page), blanks.traffic_of(page), {}
    if traffic is not None:
        traffic.start(page.url)
    popup = _popup_apply_url(ctx, page, candidates, info) if ctx is not None else ""
    if res is not None and (popup or not info.get("why") or traffic is not None and not traffic.asks_to_apply()
                            and not _may_be_sent(before_body, _body_text(page)) and not _may_be_sent(before_body, info.get("text", ""))):
        res["submission_attempted"] = prior_attempt  # the employer's own address opened, nothing was pressed, or no request asked for an application
        mark("filling")
    record("external_source" if popup else "external_detail", "popup" if popup else "popup_none_or_unsafe")
    return popup


# LinkedIn's offsite-apply data in the job page's <script>/<code> blocks / data attributes. Group 1: plain JSON
# ("key":"value"); group 2: JSON inside a JS/JSON string (\"key\":\"value\"), as in server-driven UI payloads.
LINKEDIN_APPLY_KEY_RX = re.compile(r'"(?:companyApplyUrl|offsiteApplyUrl|externalApplyUrl)"\s*:\s*"((?:[^"\\]|\\.){1,2048}?)"'
                                   r'|\\"(?:companyApplyUrl|offsiteApplyUrl|externalApplyUrl)\\"\s*:\s*\\"((?:[^"\\]|\\[^"]){1,2048}?)\\"')
LINKEDIN_REDIRECT_HOST_RX = re.compile(r"(^|\.)(linkedin\.com|lnkd\.in|licdn\.com|linkedin\.cn)$", re.I)
# LinkedIn redirect pages that carry the destination in their `url` query parameter (unwrapped, never requested).
LINKEDIN_UNWRAP_HOST_RX = re.compile(r"(^|\.)linkedin\.(com|cn)$", re.I)
LINKEDIN_UNWRAP_PATH_RX = re.compile(r"^/(?:safety/go|redir/redirect|redir/general-malware-page|redir/phishing-page)/?$", re.I)
# Tracking parameters that do not change the destination: removed before the uniqueness check and the hand-off.
TRACKING_PARAM_RX = re.compile(r"^(?:urlhash|trk|trkinfo|trackingid|refid|lipi|utm_[a-z]+)$", re.I)
EMBEDDED_HTML_LIMIT = 3_000_000
EMBEDDED_APPLY_JS = r"""() => {
  const keys = /(?:companyApplyUrl|offsiteApplyUrl|externalApplyUrl)/;
  const blocks = [...document.querySelectorAll('script, code')]
    .slice(0, 1000).map(e => (e.textContent || '').slice(0, 2000000)).filter(t => keys.test(t));
  const attrs = [...document.querySelectorAll('[data-company-apply-url],[data-offsite-apply-url],[data-apply-url]')]
    .map(e => e.getAttribute('data-company-apply-url') || e.getAttribute('data-offsite-apply-url') || e.getAttribute('data-apply-url') || '');
  // Last resort (bounded): the apply data sits in markup outside any script/code block, e.g. an attribute.
  const html = (blocks.length || attrs.length) ? '' : (document.documentElement.outerHTML || '').slice(0, %d);
  return {blocks, attrs, html: keys.test(html) ? html : ''};
}""" % EMBEDDED_HTML_LIMIT
POPUP_WAIT_MS = 4000
POPUP_SETTLE_MS = 8000


def _unwrap_linkedin_redirect(value):
    """A linkedin.com safety/redirect link -> the destination in its `url` parameter (percent-decoded), else `value`.

    Pure string parsing: the redirect is never requested. The result still has to pass _employer_url."""
    from urllib.parse import parse_qs
    try:
        if not isinstance(value, str):
            return value
        u = urlparse(value.strip())
        host = (u.hostname or "").lower().rstrip(".")
        if u.scheme not in ("http", "https") or not LINKEDIN_UNWRAP_HOST_RX.search(host) or not LINKEDIN_UNWRAP_PATH_RX.match(u.path):
            return value
        inner = parse_qs(u.query).get("url") or []
        return inner[0] if len(inner) == 1 else ""  # missing or repeated `url`: no single destination
    except (TypeError, ValueError):
        return ""


def _strip_tracking(url):
    """Drop LinkedIn/marketing tracking parameters (source=LinkedIn, trk, urlhash, refId, utm_*); the rest is kept as is."""
    from urllib.parse import parse_qsl, urlencode
    u = urlparse(url)
    if not u.query:
        return url
    pairs = parse_qsl(u.query, keep_blank_values=True)
    kept = [(k, v) for k, v in pairs if not (TRACKING_PARAM_RX.match(k) or (k.lower() == "source" and v.lower() == "linkedin"))]
    if len(kept) == len(pairs):
        return url  # nothing to drop: keep the original query byte for byte
    return u._replace(query=urlencode(kept)).geturl()


def _employer_url(value, source):
    """_public_external_url, plus LinkedIn's own redirect/short-link hosts rejected; tracking parameters removed."""
    url = _public_external_url(value, source)
    if not url or LINKEDIN_REDIRECT_HOST_RX.search((urlparse(url).hostname or "").rstrip(".")):
        return ""
    return _strip_tracking(url)


def _json_unescape(value):
    """Undo JSON string escapes (\\u002F, \\/ ...), twice at most for JSON nested inside a JS/JSON string."""
    import json
    for _ in range(3):
        if "\\" not in value:
            return value
        value = json.loads('"' + value + '"')
    return value if "\\" not in value else ""


def _embedded_apply_url(page):
    """-> the one safe employer URL in LinkedIn's apply data, "" when the data is unsafe/ambiguous, None when absent."""
    import html as html_mod
    try:
        found = page.evaluate(EMBEDDED_APPLY_JS)
    except Exception:  # noqa: BLE001
        return None
    raw = list(found.get("attrs") or [])
    blocks = list(found.get("blocks") or [])
    if found.get("html"):
        blocks.append(html_mod.unescape(found["html"][:EMBEDDED_HTML_LIMIT]))
    for block in blocks:
        for m in LINKEDIN_APPLY_KEY_RX.finditer(block):
            try:
                raw.append(_json_unescape(m.group(1) if m.group(1) is not None else m.group(2)))
            except ValueError:
                raw.append("")
    raw = {r.strip() for r in raw if isinstance(r, str) and r.strip()}
    if not raw:
        return None
    safe = {_employer_url(r, page.url) for r in raw}
    return next(iter(safe)) if len(safe) == 1 and "" not in safe else ""


def _popup_apply_url(ctx, page, candidates, info=None):
    """Click the single plain Apply control once and read the URL of the tab it opens; close that tab untouched.
    info: receives "why" there is no address (click_error, no_tab, destination_refused) and the "text" of that tab."""
    info = {} if info is None else info
    plain = [b for b in candidates if b["tag"] != "a" and not any(re.match(r"^easy apply\b", t, re.I)
                                                                 for t in (b.get("text", ""), b.get("aria", "")))]
    plain = _unique_apply(plain) if plain else None
    if not plain or (ROOT / "data" / "STOP").exists():
        return ""
    info["why"] = "click_error"
    try:
        with ctx.expect_page(timeout=POPUP_WAIT_MS) as tab:
            _click_button(page, plain[0])
            info["why"] = "no_tab"
        popup = tab.value
    except Exception:  # noqa: BLE001 - no new tab: nothing to read
        return ""
    try:
        deadline = time.monotonic() + POPUP_SETTLE_MS / 1000
        url = ""
        while True:
            try:
                popup.wait_for_load_state("domcontentloaded", timeout=max(1, int((deadline - time.monotonic()) * 1000)))
            except Exception:  # noqa: BLE001 - an unreachable page still has its URL
                pass
            url = popup.url or ""
            host = (urlparse(url).hostname or "").lower()
            # LinkedIn opens its redirect first; wait (bounded) for it to land on the employer.
            if url not in ("", "about:blank") and not LINKEDIN_REDIRECT_HOST_RX.search(host):
                break
            if time.monotonic() >= deadline:
                break
            popup.wait_for_timeout(250)
        info["text"] = _body_text(popup)
        info["why"] = "destination_refused"
        return _employer_url(url, page.url)
    finally:
        _close_page(popup)


CLOSE_WAIT_MS = 5000


def _close_page(page) -> bool:
    """Close a tab, waiting at most CLOSE_WAIT_MS for it to go (microsoft/playwright#42366): a close that arrives while the
    tab switches documents (a redirect, or the browser's error page after a network error, see _settle_error_page) can be
    acknowledged and never done, and a plain page.close() then waits forever (CI hung on this, Dec 2026).
    run_before_unload=True returns at once, so the wait for the close event carries the bound. A leave-page prompt is
    accepted (the bot is done with the tab) and any other dialog dismissed. -> True when the tab is gone; False when its
    close was lost (N17): the caller retires the tab's context, which ends it.

    N18 (design note): run_before_unload=True lets the site's beforeunload handler run. Measured with Chromium on a local
    fixture (r9\\fix\\R3-S-verify\\unload_probe.py): that handler's sendBeacon / keepalive fetch were sent, its
    form.submit() was not (the browser does not navigate while the tab is closing); a plain close sent nothing but can
    wait forever. A person closing the tab runs the same handler; no evidence of an ATS submitting an application from it
    (Codex N18 found none either). Bounded closing is kept: a hang is the worse, measured risk."""
    try:
        if page.is_closed() is True:
            return True
        page.on("dialog", lambda d: d.accept() if d.type == "beforeunload" else d.dismiss())
        page.close(run_before_unload=True)
        # No event is handled between this check and the wait (the sync API handles events only inside a call), so a
        # close that already happened is seen here and is never waited for.
        if page.is_closed() is not True:
            page.wait_for_event("close", timeout=CLOSE_WAIT_MS)
        return True
    except Exception:  # noqa: BLE001 - a lost close (timeout) or a tab that closed meanwhile
        try:
            return page.is_closed() is True
        except Exception:  # noqa: BLE001
            return False


def _navigation_error(exc):
    """Sanitized classification, excluding URLs, stack traces and page content."""
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    code = re.search(r"net::(ERR_[A-Z0-9_]+)\b", str(exc))
    if code:
        return code.group(1), code.group(1) in TRANSIENT_NETWORK_CODES
    if isinstance(exc, PlaywrightTimeout):
        return "NAVIGATION_TIMEOUT", True
    return "NAVIGATION_ERROR", False


ERROR_PAGE_RX = re.compile(r"^chrome-error://")
ERROR_PAGE_WAIT_MS = 2000


def _settle_error_page(page) -> None:
    """After a failed load, wait (bounded) until the browser's own error page has loaded. A close that lands while it is
    still committing is lost and can wait forever, and an error tab left open reloads the posting by itself (measured
    with Chromium 156, Dec 2026). The error page loads in about 0.1 s. The tab must not show an error page already, or
    the URL matches at once and nothing is waited for: _leave_error_page moves every failed attempt to about:blank."""
    try:
        page.wait_for_url(ERROR_PAGE_RX, wait_until="load", timeout=ERROR_PAGE_WAIT_MS)
    except Exception:  # noqa: BLE001 - no error page (for example a timeout while the site still loads): go on
        pass


def _leave_error_page(page) -> None:
    """Move a tab off the browser's error page to about:blank (bounded) before the bot pauses, retries or closes it.
    Chromium reloads its error page by itself 1 s after it commits, then 5 s later (NetErrorAutoReloader, on in Chromium
    156 as Playwright launches it): an error tab that waits requests the posting again. And page.goto reports a failed
    load as soon as its error page starts to commit, so a retry made from an error page found the old error page's URL
    in _settle_error_page, and the close that followed could land inside the new page's commit: Chromium then refuses
    it ("Not attached to an active page"), Playwright ignores that, and the tab stayed open (CI, 17 Dec 2026)."""
    try:
        if ERROR_PAGE_RX.match(page.url):
            page.goto("about:blank", wait_until="load", timeout=ERROR_PAGE_WAIT_MS)
    except Exception:  # noqa: BLE001 - a tab that is gone or too slow is still closed, bounded, by _close_page
        pass


def _fallback_greenhouse_from_403(url: str, job: dict | None) -> str:
    """Resolve a public Greenhouse board posting when a branded careers page with gh_jid blocks automated GET (401/403)."""
    from urllib.parse import parse_qs
    import career_resolve
    if not job:
        return ""
    want_title = str(job.get("title") or "").strip()
    company = str(job.get("company") or "").strip()
    generic = career_resolve.WORKDAY_GENERIC_COMPANY_WORDS | {"www", "inc", "ltd", "llc", "llp", "plc", "pvt"}
    words = re.findall(r"[a-z0-9]+", career_resolve.SUFFIX_RX.sub(" ", company.lower()))
    if not want_title or not any(len(w) >= 3 and w not in generic for w in words):
        return ""
    try:
        parsed = urlparse(url or "")
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None
                or parsed.password is not None):
            return ""
    except (TypeError, ValueError):
        return ""
    gh_jids = parse_qs(parsed.query).get("gh_jid") or []
    if not gh_jids or not re.fullmatch(r"\d+", gh_jids[0].strip()):
        return ""
    gh_jid = gh_jids[0].strip()
    original_domain = _registrable_domain(parsed.hostname or "")
    base = career_resolve.slugs(company, original_domain)
    candidates = []
    for s in base:
        if s in generic or not re.fullmatch(r"[a-z0-9-]+", s):
            continue
        for cand in (s, *(f"{s}{suf}" for suf in ("inc", "hq", "io", "careers", "jobs", "tech"))):
            if cand and cand not in candidates:
                candidates.append(cand)

    def company_key(value):
        # Strip legal entity suffixes, but retain distinguishing company words.
        return re.sub(r"[^a-z0-9]", "", career_resolve._LEGAL_WORD_RX.sub(" ", str(value or "").lower()))

    def owned_board(data):
        name = company_key(data.get("company_name"))
        if name and name == company_key(company):
            return True
        absolute_url = str(data.get("absolute_url") or "")
        try:
            absolute = urlparse(absolute_url)
            if (absolute.scheme not in ("http", "https") or absolute.username is not None
                    or absolute.password is not None):
                return False
            board_domain = _registrable_domain(absolute.hostname or "")
            return bool(board_domain) and (board_domain == original_domain
                                           or career_resolve.owned_registrable_domain(absolute_url, company))
        except (TypeError, ValueError):
            return False

    for slug in candidates[:12]:
        if (ROOT / "data" / "STOP").exists():
            return ""
        api_url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{gh_jid}"
        try:
            r = career_resolve.requests.get(api_url, headers=career_resolve.UA, timeout=career_resolve.TIMEOUT,
                                            allow_redirects=False)
            if getattr(r, "status_code", 0) != 200:
                continue
            data = r.json() or {}
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(data, dict):
            continue
        got_title = str(data.get("title") or "").strip()
        if (not got_title or not title_matches(want_title, got_title)
                or career_resolve.title_similarity(want_title, got_title) < career_resolve.TITLE_MIN
                or not owned_board(data)):
            continue
        if (ROOT / "data" / "STOP").exists():
            return ""
        return f"https://job-boards.greenhouse.io/{slug}/jobs/{gh_jid}"
    return ""


def _navigation_url_refusal(url: str) -> str:
    """Refuse non-http(s), credentials, blocked hosts, non-public IPs, and DNS answers to non-public IPs."""
    import career_page_finder
    host, port, err = career_page_finder._url_refusal(url)
    if err:
        return err
    try:
        ipaddress.ip_address(host)
        return ""
    except ValueError:
        pass
    import socket
    try:
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return ""
    for entry in addresses:
        bad = career_page_finder._ip_refusal(entry[4][0])
        if bad:
            return bad
    return ""


def _observe_workday_posting(page, url, res):
    """Observe the existing Workday detail request. Never issue a second request or log its body."""
    import ats_preflight
    from urllib.parse import unquote
    if not ats_preflight.is_workday_host(urlparse(url).hostname or "") or not hasattr(page, "on"):
        return
    endpoint = ats_preflight.endpoint(url)
    if not endpoint:
        return
    expected = urlparse(endpoint)

    def observe(response):
        actual = urlparse(response.url)
        if (actual.scheme == expected.scheme and actual.netloc == expected.netloc
                and unquote(actual.path).rstrip("/") == unquote(expected.path).rstrip("/")
                and response.request.method == "GET"):
            res["workday_detail_http"] = response.status

    page.on("response", observe)


def _workday_detail_failed(res):
    status = res.get("workday_detail_http")
    if not status or status < 400 or res.get("submission_attempted"):
        return False
    code, message = {
        429: ("rate_limited", "Workday limited requests. Wait before trying again."),
        403: ("access_denied", "Workday denied access to this posting."),
        401: ("access_denied", "Workday denied access to this posting."),
        404: ("posting_unavailable", "Workday could not find this posting."),
        410: ("posting_unavailable", "Workday removed this posting."),
    }.get(status, ("http_error", "Workday could not load the job details."))
    res.update(status="error", reason_code=code, http_status=status,
               reason=f"{message} Job details returned HTTP {status}. Nothing was submitted.")
    return True


def _navigate_initial(page, url, res):
    """One bounded retry of initial GET navigation only; never retry an application action."""
    refusal = _navigation_url_refusal(url)
    if refusal:
        res.update(status="error", reason_code="unsafe_url", reason=refusal)
        return False
    _observe_workday_posting(page, url, res)
    for attempt in range(NAVIGATION_RETRIES + 1):
        if (ROOT / "data" / "STOP").exists():
            res.update(status="stopped", reason="kill switch requested before opening posting")
            return False
        res["navigation_attempts"] = attempt + 1
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT_MS)
        except Exception as exc:
            code, retryable = _navigation_error(exc)
            _settle_error_page(page)
            if _blocked(page, res):
                return False
            _leave_error_page(page)
            if retryable and attempt < NAVIGATION_RETRIES:
                page.wait_for_timeout(500)
                continue
            res.update(status="error", reason_code="navigation_failed", network_error=code,
                       reason=f"Posting navigation failed ({code}); no application action was taken")
            return False
        status = response.status if response else None
        if status and status >= 400:
            blocked = _blocked(page, res)
            host = (urlparse(url).hostname or "").lower()
            if status == 403 and (host == "naukri.com" or host.endswith(".naukri.com")) and (
                    not blocked or res.get("reason_code") == "access_denied"):
                # The actual Access Denied HTML also matches the generic blocker.
                # A real verification challenge still takes precedence.
                res.update(status="error", reason_code="access_denied", http_status=403,
                           reason="Naukri refused to show this posting to the server's browser (HTTP 403 Access Denied). "
                                  "Open it on your phone and apply yourself. Nothing was sent.")
                return False
            if blocked:
                return False
            if status in (404, 410):
                res.update(status="closed", reason_code="posting_unavailable", reason=f"Posting unavailable (HTTP {status})")
            else:
                res.update(status="error", reason_code="access_denied" if status in (401, 403) else "rate_limited" if status == 429 else "http_error",
                           reason=f"Posting returned HTTP {status}; no application action was taken")
            return False
        return True
    return False


_AMOUNT_IN_WORDS_RX = re.compile(r"[\d,. ]*\d (?:[A-Z]{3} )?per (?:year|month|week|day|hour)|[A-Z]{3} [\d,. ]*\d.* per (?:year|month|week|day|hour)")  # an answer of _pay_with_currency
_LOGIN_PATH_RX = re.compile(r"/(?:authwall|checkpoint|login|signin|nlogin)(?:[/.]|$)", re.I)
_HARD_LOGIN_WALL_RX = re.compile(
    r"you (?:must|need to) (?:be )?(?:logged|signed) ?in|"
    r"verify your (?:e-?mail|account|phone|mobile)(?: address)? (?:before|to (?:apply|continue|proceed|submit))\b|"
    r"enter (?:the |your )?(?:otp|verification code|one[- ]time (?:code|passcode|password))\b|"
    r"(?:sign|log)[ -]?in (?:with|using) [^\n.]{0,60}?(?:one[- ]time (?:code|passcode|password)|magic link)\b|"
    r"enter your e-?mail to (?:sign[ -]?in|log[ -]?in|continue|get a (?:code|link)|receive a (?:code|link))",
    re.I,
)
_VERIFICATION_FIELD_RX = re.compile(
    r"\b(?:otp|one[- ]?time(?:[ _-]?(?:code|passcode|password|pin))?|passcode|2fa|mfa|"
    r"(?:verification|verify|auth(?:entication)?|login|sign[ _-]?in|security)[ _-]?(?:code|pin|token))\b",
    re.I,
)
_CANDIDATE_ID_INTENTS = frozenset({"email", "first", "last", "name", "phone"})
_CANDIDATE_EXTRA_INTENTS = frozenset({
    "city", "state", "country", "postal_code", "linkedin", "github", "website",
    "current_company", "current_title", "years", "notice", "expected_ctc",
    "current_ctc", "degree", "degree_level", "university", "branch", "grad_year",
    "gpa", "skills", "cover", "work_auth", "sponsorship", "relocate",
})


def _strong_candidate_form(descs: list) -> bool:
    """Strong evidence of a visible candidate form: resume upload plus 2+ distinct candidate fields
    (including identity), with no password, captcha, or verification-code field."""
    if not any(d.get("kind") == "file" and not d.get("chooser") and intent(d) == "resume" for d in descs):
        return False
    id_intents, cand_intents = set(), set()
    for d in descs:
        if d.get("kind") in ("file", "checkbox"):
            continue
        if (d.get("type") or "").lower() == "password":
            return False
        fi = intent(d)
        if fi == "captcha":
            return False
        raw_meta = " ".join(str(d.get(k) or "") for k in ("label", "name", "id", "autocomplete"))
        if fi not in ("postal_code", "country", "city", "state") and _VERIFICATION_FIELD_RX.search(raw_meta):
            return False
        if fi in _CANDIDATE_ID_INTENTS:
            id_intents.add(fi)
            cand_intents.add(fi)
        elif fi in _CANDIDATE_EXTRA_INTENTS:
            cand_intents.add(fi)
    return bool(id_intents) and len(cand_intents) >= 2


def _candidate_form_scope(page):
    """-> (scope, descs) of the first visible frame holding strong candidate-form evidence, else (None, [])."""
    for sc in _scopes(page):
        descs = _collect(sc)
        if _strong_candidate_form(descs):
            return sc, descs
    return None, []


def _hard_login_blocker(page, blockers) -> bool:
    url = urlparse(getattr(page, "url", "") or "")
    if (blockers.get("password") or blockers.get("challenge") or blockers.get("denied")
            or re.search(r"/applicationmethods(?:[/.]|$)", url.path, re.I)
            or bool(_LOGIN_PATH_RX.search(url.path))
            or (url.hostname or "").lower() == "login.naukri.com"):
        return True
    body = blockers.get("body", "")
    if _HARD_LOGIN_WALL_RX.search(body):
        return True
    import account_step
    return bool(account_step.VERIFY_TEXT_RX.search(body) or account_step.EMAIL_LOGIN_WALL_RX.search(body)
                or account_step.in_account_recovery(url.geturl(), body))


def _fillable_candidate_form(page, blockers) -> bool:
    import account_step
    if blockers.get("password") and not blockers.get("challenge") and not blockers.get("denied") and account_step.application_sign_up(page):
        return True
    return not _hard_login_blocker(page, blockers) and _candidate_form_scope(page)[0] is not None


# Every visible password box stands in a small form of its own while another form asks for an application (a sign-in line in
# the page header). Without form tags nothing separates the two, so the box then still means login.
_LOGIN_BESIDE_JS = r"""() => {
  const seen = e => e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
  const typed = f => [...f.elements].filter(x => seen(x) && !['hidden', 'submit', 'button', 'reset', 'image'].includes(x.type) && x.tagName !== 'BUTTON' && x.tagName !== 'FIELDSET');
  const boxes = [...document.querySelectorAll('input[type=password]')].filter(seen);
  const small = f => f && typed(f).length <= 3 && !f.querySelector('input[type=file],textarea');
  if (!boxes.length || !boxes.every(b => small(b.form))) return false;
  return [...document.forms].some(f => !boxes.some(b => b.form === f) && typed(f).length >= 3
    && f.querySelector('input[type=file],input[type=email],input[type=tel],input[name*=email i],textarea')); }"""


def _login_beside_the_form(page) -> bool:
    for sc in _scopes(page):
        try:
            if sc.evaluate("() => [...document.querySelectorAll('input[type=password]')].some(e => e.getClientRects().length)") and not sc.evaluate(_LOGIN_BESIDE_JS):
                return False
        except Exception:  # noqa: BLE001 - unread: a password box keeps its meaning
            return False
    return True


def _login_required(page, blockers):
    import account_step
    url = urlparse(page.url)
    if blockers["password"] and account_step.application_sign_up(page):
        return False  # signing up is the first step of the application itself
    if (blockers["password"] and not _login_beside_the_form(page)
            or account_step.in_account_recovery(page.url, blockers["body"])
            or bool(_HARD_LOGIN_WALL_RX.search(blockers["body"]))
            or bool(_LOGIN_PATH_RX.search(url.path)) and not account_step.signed_in_page(page)  # a sign-in form can post to its own address
            or (url.hostname or "").lower() == "login.naukri.com"):
        return True
    if not LOGIN_WALL_RX.search(blockers["body"]):
        return False
    return not _fillable_candidate_form(page, blockers)


_CAPTCHA_CLIP_JS = r"""(id) => {
  const el = document.querySelector('[data-ajs="' + CSS.escape(id) + '"]');
  if (!el) return null;
  const vis = x => !!(x && (x.offsetWidth || x.offsetHeight || x.getClientRects().length));
  const others = [...document.querySelectorAll('input,select,textarea')].filter(x => {
    if (x === el) return false;
    const t = (x.type || '').toLowerCase();
    if (['hidden', 'submit', 'button', 'reset', 'image'].includes(t)) return false;
    return vis(x);
  });
  const badRects = [];
  for (const x of others) {
    const r = x.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) badRects.push(r);
    const lab = x.closest('label');
    if (lab && !lab.contains(el)) {
      const lr = lab.getBoundingClientRect();
      if (lr.width > 0 && lr.height > 0) badRects.push(lr);
    }
  }
  const piiRx = /\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b|(?:\+\d|\b\d{3}[-.\s])\d[\d\s().-]{5,}\d|\b(?:full\s*name|first\s*name|last\s*name|your\s*name|name|e-?mail|phone|mobile|telephone|address)\s*:/i;
  const isPiiNode = n => {
    if (!vis(n) || n.contains(el) || el.contains(n)) return false;
    if (n.closest('label') && n.closest('label').contains(el)) return false;
    const t = (n.innerText || n.textContent || '').trim();
    return !!t && piiRx.test(t);
  };
  for (const n of document.querySelectorAll('div,span,p,li,td,th,dd,dt,strong,em,b,small,h1,h2,h3,h4')) {
    if (!isPiiNode(n)) continue;
    const hasPiiChild = [...n.children].some(isPiiNode);
    if (hasPiiChild) continue;
    const nr = n.getBoundingClientRect();
    if (nr.width > 0 && nr.height > 0) badRects.push(nr);
  }
  const overlapsBad = rect => badRects.some(b =>
    rect.left < b.right && rect.right > b.left && rect.top < b.bottom && rect.bottom > b.top
  );
  const toRect = r => ({left: r.left, top: r.top, right: r.right, bottom: r.bottom});
  const unionRect = (a, b) => ({
    left: Math.min(a.left, b.left), top: Math.min(a.top, b.top),
    right: Math.max(a.right, b.right), bottom: Math.max(a.bottom, b.bottom),
  });
  const imgSig = node => [...node.querySelectorAll('img,canvas,svg')].map(n =>
    (n.getAttribute && (n.getAttribute('src') || n.getAttribute('id'))) || n.tagName
  ).join('|').slice(0, 300);

  let box = el;
  for (let w = el.parentElement, i = 0; i < 4 && w && w !== document.body && w.tagName !== 'FORM'; i++, w = w.parentElement) {
    if (others.some(o => w.contains(o))) break;
    const wr = toRect(w.getBoundingClientRect());
    if (overlapsBad(wr)) break;
    box = w;
  }
  let rect = toRect(box.getBoundingClientRect());
  // Also include an adjacent sibling captcha image/puzzle block if it holds no other form controls.
  for (const sib of [box.previousElementSibling, box.nextElementSibling]) {
    if (!sib || !vis(sib)) continue;
    if (others.some(o => sib.contains(o))) continue;
    const hasMedia = !!sib.querySelector('img,canvas,svg') || ['IMG', 'CANVAS', 'SVG'].includes(sib.tagName);
    const shortTxt = (sib.innerText || '').trim();
    if (!hasMedia && !(shortTxt && shortTxt.length <= 160 && /captcha|security|verify|type|enter|what is|\d+\s*[+\-*/x×]\s*\d+/i.test(shortTxt))) continue;
    const u = unionRect(rect, toRect(sib.getBoundingClientRect()));
    if (!overlapsBad(u)) rect = u;
  }
  // Clamp the crop away from any non-captcha input/label (subpixel-safe: ceil top/left, floor bottom/right).
  const elRect = toRect(el.getBoundingClientRect());
  for (const b of badRects) {
    if (rect.left >= b.right || rect.right <= b.left || rect.top >= b.bottom || rect.bottom <= b.top) continue;
    const bMidY = (b.top + b.bottom) / 2;
    const eMidY = (elRect.top + elRect.bottom) / 2;
    if (bMidY < eMidY && b.bottom <= elRect.top + 1) rect.top = Math.max(rect.top, b.bottom);
    else if (bMidY > eMidY && b.top >= elRect.bottom - 1) rect.bottom = Math.min(rect.bottom, b.top);
  }
  // Safe clamp to viewport (inward rounding guarantees 0px overlap with excluded rects).
  const x = Math.max(0, Math.ceil(rect.left));
  const y = Math.max(0, Math.ceil(rect.top));
  const right = Math.min(window.innerWidth, Math.floor(rect.right));
  const bottom = Math.min(window.innerHeight, Math.floor(rect.bottom));
  const width = right - x, height = bottom - y;
  if (width < 10 || height < 10 || overlapsBad({left: x, top: y, right, bottom})) {
    // Last resort: capture only a safe media element inside the block if present.
    const media = box.querySelector('img,canvas,svg');
    if (media) {
      const mr = toRect(media.getBoundingClientRect());
      if (!overlapsBad(mr) && mr.right - mr.left >= 10 && mr.bottom - mr.top >= 10) {
        return {x: Math.max(0, Math.floor(mr.left)), y: Math.max(0, Math.floor(mr.top)),
                width: Math.min(window.innerWidth, Math.ceil(mr.right)) - Math.max(0, Math.floor(mr.left)),
                height: Math.min(window.innerHeight, Math.ceil(mr.bottom)) - Math.max(0, Math.floor(mr.top)),
                sig: imgSig(box)};
      }
    }
    return null;
  }
  return {x, y, width, height, sig: imgSig(box)};
}"""


def _capture_captcha_image(page, scope, d: dict) -> tuple[bytes | None, str]:
    """Capture ONLY the captcha block PNG (no filled name, email, or phone). -> (png_bytes | None, img_sig)."""
    try:
        loc = scope.locator(f'[data-ajs="{d["i"]}"]').first
        loc.scroll_into_view_if_needed(timeout=3000)
        info = scope.evaluate(_CAPTCHA_CLIP_JS, d["i"])
        if not info:
            return None, ""
        clip = {k: info[k] for k in ("x", "y", "width", "height")}
        if scope is not page:
            fe = scope.frame_element().bounding_box()
            if not fe:
                return None, info.get("sig", "")
            clip["x"] += fe["x"]
            clip["y"] += fe["y"]
        png = page.screenshot(clip=clip, type="png")
        if not png or not bytes(png).startswith(b"\x89PNG") or len(png) > 2 * 1024 * 1024:
            return None, info.get("sig", "")
        return bytes(png), str(info.get("sig") or "")
    except Exception:  # noqa: BLE001
        return None, ""


def _blocked(page, res) -> bool:
    b = _blockers(page)
    if b["challenge"]:
        res.update(status="captcha", reason_code="human_verification",
                   reason=f"Human check: apply by hand ({page.url})")
        return True
    if _workday_detail_failed(res):
        return True
    if b.get("denied"):
        res.update(status="error", reason_code="access_denied", reason="Site denied access; manual review required")
        return True
    if _login_required(page, b):
        res.update(status="login", reason="needs an account / login")
        return True
    return False


# Workday lays a transparent click_filter over its buttons; the overlay is what takes the click.
CLICK_FILTER_JS = r"""e => {
  document.querySelectorAll('[data-ajsf]').forEach(x => x.removeAttribute('data-ajsf'));
  const a = e.getBoundingClientRect(), cx = a.left + a.width / 2, cy = a.top + a.height / 2;
  let n = e.parentElement;
  for (let k = 0; k < 3 && n; k++, n = n.parentElement) {
    for (const f of n.querySelectorAll('[data-automation-id=click_filter]')) {
      const r = f.getBoundingClientRect();
      if (r.width && r.height && r.left <= cx && r.right >= cx && r.top <= cy && r.bottom >= cy) { f.setAttribute('data-ajsf', '1'); return true; }
    }
  }
  return false;
}"""


def _click_button(scope, b):
    loc = scope.locator(f'[data-ajsb="{b["i"]}"]').first
    try:
        overlay = loc.evaluate(CLICK_FILTER_JS)
    except Exception:  # noqa: BLE001 - fall back to the plain click, which reports its own error
        overlay = False
    (scope.locator('[data-ajsf="1"]').first if overlay else loc).click(timeout=8000)


_CMP_DECLINE_SELECTORS = (
    "#onetrust-reject-all-handler",
    "#CybotCookiebotDialogBodyButtonDecline",
    "#didomi-notice-disagree-button",
    ".cky-btn-reject",
    ".osano-cm-deny",
    ".onetrust-close-btn-handler",
    "#onetrust-close-btn-container button",
)
_PRIVACY_MODAL_TITLE_RX = re.compile(
    r"\b(?:data privacy(?: agreement| policy| notice| statement)?|privacy(?: policy| notice| agreement| statement)|"
    r"data processing(?: agreement| notice| terms)?)\b",
    re.I,
)
_PRIVACY_MODAL_FORBIDDEN_RX = re.compile(
    r"\b(?:background check|drug test|work authori[sz]ation|legally authori[sz]ed|arbitration|non[- ]compete|"
    r"terms (?:and conditions|of (?:use|service))|t\s*(?:&|and)\s*c|talent pool|future (?:roles|positions|opportunities)|"
    r"submit (?:my |your )?application|pay|purchase|delete|withdraw)\b",
    re.I,
)
_MODAL_MARKETING_RX = re.compile(
    r"\b(?:job alerts?|recommended|newsletter|marketing|promotions?|communications?|opt[- ]?in|updates?|notifications?)\b",
    re.I,
)
_PRIVACY_MODAL_CONFIRM_RX = re.compile(
    r"^(?:i\s+agree|agree|i\s+accept|accept|confirm|acknowledge|continue|ok)\W*$",
    re.I,
)
_MODAL_INSPECT_JS = r"""() => {
  const isVis = e => {
    if (!e) return false;
    const r = e.getBoundingClientRect();
    if (r.width < 120 || r.height < 60) return false;
    const cs = getComputedStyle(e);
    return cs.display !== 'none' && cs.visibility !== 'hidden' && parseFloat(cs.opacity || '1') > 0.05;
  };
  const modals = [...document.querySelectorAll('[role=dialog],[aria-modal=true],dialog[open]')]
    .filter(isVis)
    .filter(e => !e.matches('#onetrust-banner-sdk,#onetrust-consent-sdk,#onetrust-pc-sdk,#CybotCookiebotDialog,#didomi-notice,#truste-consent-track,.qc-cmp2-container,.cky-consent-container,.osano-cm-window'));
  if (!modals.length) return null;
  // Pick the top-most visible non-form modal (ignore application wizards containing real inputs).
  const formInputSel = 'input[type=text],input[type=email],input[type=tel],input[type=password],input[type=file],input[type=number],input[type=url],input[type=radio],input:not([type]),textarea,select,[role=combobox],[role=radiogroup]';
  const blocking = modals.filter(m => !m.querySelector(formInputSel));
  if (!blocking.length) return null;
  const m = blocking[blocking.length - 1];
  const headingEl = m.querySelector('h1,h2,h3,[role=heading]');
  const heading = ((headingEl && headingEl.innerText) || m.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim().slice(0, 160);
  const checkboxes = [...m.querySelectorAll('input[type=checkbox],[role=checkbox]')].map(cb => {
    let lbl = '';
    const lbBy = cb.getAttribute('aria-labelledby');
    if (lbBy) lbl = lbBy.split(/\s+/).map(id => (document.getElementById(id) || {}).innerText || '').join(' ');
    if (!lbl && cb.id) {
      const lEl = m.querySelector(`label[for="${CSS.escape(cb.id)}"]`);
      if (lEl) lbl = lEl.innerText || '';
    }
    if (!lbl) lbl = cb.getAttribute('aria-label') || (cb.closest('label') || {}).innerText || '';
    return {
      label: lbl.replace(/\s+/g, ' ').trim().slice(0, 200),
      required: !!cb.required || cb.getAttribute('aria-required') === 'true',
      checked: !!cb.checked || cb.getAttribute('aria-checked') === 'true',
    };
  });
  const bodyClone = m.cloneNode(true);
  // Exclude optional alert/marketing checkbox label wrappers from policy-clause text inspection.
  bodyClone.querySelectorAll('input[type=checkbox],[role=checkbox]').forEach(cb => {
    const wrap = cb.closest('label,[class*=checkbox i],[class*=Checkbox]');
    if (wrap && wrap !== bodyClone) wrap.remove();
  });
  const body = (bodyClone.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 1200);
  const buttons = [];
  const btnNodes = [...m.querySelectorAll('button,[role=button]')];
  btnNodes.forEach((b, idx) => {
    if (!b.getBoundingClientRect().width || !b.getBoundingClientRect().height) return;
    b.setAttribute('data-ajs-modal-btn', String(idx));
    buttons.push({
      idx,
      text: (b.innerText || b.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim().slice(0, 80),
      disabled: !!b.disabled || b.getAttribute('aria-disabled') === 'true',
    });
  });
  return {heading, body, checkboxes, buttons};
}"""
_CMP_OVERLAY_CHECK_JS = """el => {
  const r = el.getBoundingClientRect();
  if (!r.width || !r.height) return false;
  const x = Math.min(Math.max(r.left + r.width / 2, 1), window.innerWidth - 1);
  const y = Math.min(Math.max(r.top + r.height / 2, 1), window.innerHeight - 1);
  const top = document.elementFromPoint(x, y);
  if (!top || top === el || el.contains(top) || top.contains(el)) return false;
  const cmpSel = '#onetrust-banner-sdk,#onetrust-consent-sdk,#onetrust-pc-sdk,.onetrust-pc-dark-filter,'
    + '#CybotCookiebotDialog,#CybotCookiebotDialogUnderlay,#didomi-notice,#truste-consent-track,'
    + '#usercentrics-root,.qc-cmp2-container,.cky-consent-container,.osano-cm-window,'
    + '[id*=cookie i],[class*=cookie i],[id*=consent-sdk i],[class*=dark-filter i],'
    + '[role=dialog],[aria-modal=true],[class*=dialog-backdrop i]';
  for (let cur = top; cur && cur.nodeType === 1; cur = cur.parentElement) {
    if (cur.matches(cmpSel)) return true;
    const cs = getComputedStyle(cur);
    const z = parseInt(cs.zIndex, 10) || 0;
    if ((cs.position === 'fixed' || cs.position === 'absolute') && z >= 1000 && !cur.querySelector('input[type=text],input[type=email],textarea')) {
      const hint = (cur.id + ' ' + String(cur.className) + ' ' + (cur.innerText || '')).toLowerCase();
      if (/cookie|consent|onetrust|privacy|didomi|cookiebot|modal|dialog/.test(hint)) return true;
    }
  }
  return false;
}"""


_COOKIE_REFUSE_RX = re.compile(r"^(?:(?:reject|decline|deny|refuse)(?: all)?(?: (?:optional|non-essential|unnecessary|additional))?(?: cookies)?|"
                               r"(?:use |allow |accept )?(?:only |strictly )*(?:necessary|essential|required)(?: cookies)?(?: only)?|(?:alle )?ablehnen|"
                               r"(?:tout )?refuser(?: tout)?|rechazar(?: tod[oa]s?)?|(?:rejeitar|recusar)(?: tudo| todos)?|rifiuta(?: tutt[io])?|(?:alles )?weigeren)$", re.I)


def _dismiss_cookies(page) -> bool:
    """Dismiss cookie/CMP banners preferring Reject/Decline/Close over accept. Returns True if a control was clicked."""
    try:
        buttons = _buttons(page)
        for b in buttons:
            if (b.get("cookie") and b["tag"] == "button" and not b.get("form")
                    and b["text"].strip().casefold() == "decline non-essential"):
                _click_button(page, b)
                page.wait_for_timeout(500)
                return True
        for sel in _CMP_DECLINE_SELECTORS:
            try:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible(timeout=200):
                    loc.click(timeout=2500)
                    page.wait_for_timeout(500)
                    return True
            except Exception:  # noqa: BLE001
                continue
        for b in buttons:  # refusing comes before agreeing
            if b.get("cookie") and b["tag"] != "a" and not b.get("form") and _COOKIE_REFUSE_RX.match(b["text"].strip()):
                _click_button(page, b)
                page.wait_for_timeout(500)
                return True
        for b in buttons:
            if b.get("cookie") and COOKIE_RX.match(b["text"]) and b["tag"] != "a":
                _click_button(page, b)
                page.wait_for_timeout(500)
                return True
    except Exception:  # noqa: BLE001
        pass
    return False


def _inspect_blocking_modal(page) -> dict | None:
    """Inspect a visible non-form blocking modal on `page`, returning metadata and `safe_confirm_idx` if pure privacy."""
    try:
        info = page.evaluate(_MODAL_INSPECT_JS)
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(info, dict):
        return None
    heading = str(info.get("heading") or "").strip()
    body = str(info.get("body") or "").strip()
    combined = f"{heading} {body}".strip()
    safe_confirm_idx = None
    is_privacy = bool(_PRIVACY_MODAL_TITLE_RX.search(combined))
    has_forbidden = bool(_PRIVACY_MODAL_FORBIDDEN_RX.search(combined))
    cbs = info.get("checkboxes") or []
    cbs_safe = all(
        (not cb.get("required")) and bool(_MODAL_MARKETING_RX.search(str(cb.get("label") or "")))
        for cb in cbs
    )
    if is_privacy and not has_forbidden and cbs_safe:
        matches = [
            b for b in (info.get("buttons") or [])
            if not b.get("disabled") and _PRIVACY_MODAL_CONFIRM_RX.fullmatch(str(b.get("text") or "").strip())
        ]
        if len(matches) == 1:
            safe_confirm_idx = matches[0]["idx"]
    info["safe_confirm_idx"] = safe_confirm_idx
    return info


def _describe_blocking_modal(page) -> str:
    info = _inspect_blocking_modal(page)
    if not info:
        return ""
    return (info.get("heading") or info.get("body") or "Blocking dialog").strip()[:160]


_UNFINISHED_DIALOG_JS = r"""() => {
  document.querySelectorAll('[data-ajs-cont]').forEach(e => e.removeAttribute('data-ajs-cont'));
  const dialogs = [...document.querySelectorAll('[role=dialog],[role=alertdialog],dialog,[aria-modal=true]')]
    .filter(e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden');
  const contRx = /^(?:continue|resume|continue (?:application|draft)|resume (?:application|draft)|pick up where you left off)\W*$/i;
  for (const d of dialogs) {
    if (d.querySelector('input:not([type=hidden]):not([type=button]):not([type=submit]),select,textarea,[contenteditable=true]')) continue;
    const text = (d.innerText || '').replace(/\s+/g, ' ').trim();
    if (!/\b(?:unfinished|incomplete|saved|existing|previous|in[- ]progress)\b/i.test(text) || !/\b(?:application|draft)\b/i.test(text)) continue;
    const btns = [...d.querySelectorAll('button,[role=button],input[type=button]')].filter(b =>
      b.getClientRects().length && !b.disabled && b.getAttribute('aria-disabled') !== 'true'
      && contRx.test((b.innerText || b.value || b.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim()));
    if (btns.length === 1) { btns[0].setAttribute('data-ajs-cont', '1'); return true; }
  }
  return false;
}"""

_NOTICE_DIALOG_JS = r"""() => {
  document.querySelectorAll('[data-ajs-notice]').forEach(e => e.removeAttribute('data-ajs-notice'));
  const dialogs = [...document.querySelectorAll('[role=dialog],[role=alertdialog],dialog,[aria-modal=true]')]
    .filter(e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden');
  const okRx = /^(?:ok(?:ay)?|got it|continue|stay signed in|keep working|keep me signed in|yes,? stay signed in|dismiss|close|acknowledge|understood|i understand)\W*$/i;
  const forbidRx = /\b(?:are you sure|discard|delete|withdraw|submit|send|apply|cancel (?:your|the) application|terms(?: and conditions)?|privacy policy|background check|consent|start over)\b/i;
  for (const d of dialogs) {
    if (d.querySelector('input:not([type=hidden]):not([type=button]):not([type=submit]),select,textarea,[contenteditable=true]')) continue;
    const text = (d.innerText || '').replace(/\s+/g, ' ').trim();
    if (!text || text.length > 500 || forbidRx.test(text)) continue;
    const all = [...d.querySelectorAll('button,[role=button],input[type=button]')].filter(b => b.getClientRects().length);
    if (all.length !== 1 || all[0].disabled || all[0].getAttribute('aria-disabled') === 'true') continue;
    const label = (all[0].innerText || all[0].value || all[0].getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();
    if (!okRx.test(label)) continue;
    all[0].setAttribute('data-ajs-notice', '1');
    return true;
  }
  return false;
}"""


def _continue_unfinished_dialog(page) -> bool:
    """Choose Continue (never Start over / Discard) on an unfinished-application modal."""
    for sc in _scopes(page):
        try:
            if sc.evaluate(_UNFINISHED_DIALOG_JS):
                sc.locator('[data-ajs-cont]').first.click(timeout=3000)
                page.wait_for_timeout(400)
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def _dismiss_notice_dialog(page) -> bool:
    """Close a fieldless single-button notice or session-keepalive dialog over a form step."""
    for sc in _scopes(page):
        try:
            if sc.evaluate(_NOTICE_DIALOG_JS):
                sc.locator('[data-ajs-notice]').first.click(timeout=3000)
                page.wait_for_timeout(400)
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def _dismiss_blocking_modal(page) -> str:
    """Clear cookie/CMP banners and pure Data Privacy Policy modals (leaving optional marketing opt-ins unchecked).

    Returns 'cookie', 'privacy_modal', or ''. Never auto-confirms modals containing form inputs, required checkboxes,
    broad Terms & Conditions, background checks, or talent-pool clauses.
    """
    if _dismiss_cookies(page):
        return "cookie"
    info = _inspect_blocking_modal(page)
    if not info or info.get("safe_confirm_idx") is None:
        return ""
    idx = info["safe_confirm_idx"]
    try:
        btn = page.locator(f'[data-ajs-modal-btn="{idx}"]').first
        if btn.count() > 0 and btn.is_visible(timeout=500):
            btn.click(timeout=4000)
            for _ in range(8):
                page.wait_for_timeout(200)
                if _inspect_blocking_modal(page) is None:
                    break
            return "privacy_modal"
    except Exception:  # noqa: BLE001
        pass
    return ""


def _is_cookie_overlay_blocking(loc) -> bool:
    try:
        return bool(loc.evaluate(_CMP_OVERLAY_CHECK_JS, timeout=1500))
    except Exception:  # noqa: BLE001
        return False


def _safe_click(page, loc, timeout: int = 4000) -> None:
    """Click `loc`; if a late CMP overlay or pure Data Privacy modal blocks pointer events, dismiss it once and retry."""
    try:
        loc.click(timeout=timeout)
        return
    except Exception:
        if page is None or not _is_cookie_overlay_blocking(loc):
            raise
        if not _dismiss_blocking_modal(page):
            raise
        for _ in range(8):
            if not _is_cookie_overlay_blocking(loc):
                break
            page.wait_for_timeout(200)
        loc.click(timeout=timeout)


def _find_options(scope, loc, selector: str) -> list:
    """Find visible dropdown options in `scope`, falling back to `loc.page` for body-portaled menus."""
    try:
        vis = [o for o in scope.locator(selector).all() if o.is_visible()]
        if vis:
            return vis
    except Exception:  # noqa: BLE001
        pass
    # Keep iframe boundaries intact: only widen when `scope` is a Locator inside the same document.
    page = getattr(loc, "page", None)
    if page is not None and scope is not page and not hasattr(scope, "frame_element"):
        try:
            return [o for o in page.locator(selector).all() if o.is_visible()]
        except Exception:  # noqa: BLE001
            pass
    return []


def _workday_manual_link(source, href, *, entry=False):
    """Workday inserts a locale and may percent-encode commas in the location segment."""
    from urllib.parse import unquote, urljoin
    from ats_preflight import WORKDAY_REQ_RX, _safe_segments, is_workday_host

    def _wd_segments(raw_path: str) -> list[str] | None:
        segs = [unquote(s) for s in raw_path.split("/") if s]
        if any(s in {".", ".."} or "/" in s or "\\" in s for s in segs):
            return None
        if segs and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", segs[0]):
            segs = segs[1:]
        return segs

    try:
        src, dst = urlparse(source), urlparse(urljoin(source, href))
        if (not is_workday_host(src.hostname) or src.scheme != "https" or dst.scheme != "https"
                or src.netloc != dst.netloc or dst.username is not None or dst.port not in (None, 443)
                or src.params or dst.params or dst.query or dst.fragment
                or not _safe_segments(src.path) or not _safe_segments(dst.path)):
            return False
        src_segs = _wd_segments(src.path)
        dst_segs = _wd_segments(dst.path)
        if not src_segs or not dst_segs:
            return False
        if src_segs and src_segs[-1] == "apply":
            src_segs = src_segs[:-1]
        if "job" not in src_segs:
            return False
        job_idx = src_segs.index("job")
        if job_idx < 1 or job_idx + 2 >= len(src_segs) or not WORKDAY_REQ_RX.search(src_segs[-1]):
            return False
        suffix = ["apply"] if entry else ["apply", "applyManually"]
        if dst_segs[-len(suffix):] != suffix:
            return False
        dst_core = dst_segs[:-len(suffix)]
        if len(dst_core) != len(src_segs):
            return False
        if dst_core[:job_idx + 1] != src_segs[:job_idx + 1] or dst_core[-1] != src_segs[-1]:
            return False
        return all(a.replace(",", "") == b.replace(",", "") for a, b in zip(src_segs[job_idx + 1:-1], dst_core[job_idx + 1:-1]))
    except (TypeError, ValueError):
        return False


def _workday_manual(cands, source=""):
    """A same-page Workday chooser is a second step, never retry its original Apply."""
    return [b for b in cands if not b.get("form") and not b.get("data_urls")
            and ((b.get("tag") == "button" and not b.get("href"))
                 or (b.get("tag") == "a" and b.get("href") and _workday_manual_link(source, b["href"])))
            and any(re.fullmatch(r"apply manually", (b.get(k) or "").strip(), re.I)
                    for k in ("text", "aria"))]


def _matching_listing(page, job, cands):
    """Narrow a list only when one job card binds an exact title and employer to a single link."""
    from urllib.parse import urljoin
    import career_resolve

    def key(s):
        return " ".join((s or "").casefold().split())

    title, company = key(job.get("title")), key(job.get("company"))
    if not title or not company:
        return []
    matches = []
    for b in cands:
        if b.get("tag") != "a" or not b.get("href") or b.get("data_urls") or b.get("form"):
            continue
        if key(b.get("card_title")) != title:
            continue
        employer = key(b.get("card_company"))
        if employer != company and (employer or not _employer_own_domain(page.url, job["company"])
                                    or career_resolve.names_one_posting(page.url)):
            continue
        if (b.get("card_location") and job.get("location")
                and key(b["card_location"]) != key(job["location"])):
            continue
        target = urljoin(page.url, b["href"])
        if (_same_application_origin(page.url, target) and career_resolve.names_one_posting(target)
                and target.split("#")[0] != page.url.split("#")[0]):
            matches.append(b)
    return matches if len(matches) == 1 else []


def _same_number(page_url: str, target: str) -> bool:
    """/jobs/4711/engineer and /apply/4711: the address carries the number of this posting and no other one: the number of the
    employer or a year alone, as in /firm/90210/apply/4712, proves nothing."""
    def numbers(url):
        u = urlparse(_strip_tracking(url))
        return set(re.findall(r"\d+", f"{u.path} {u.query}"))
    named, page_named = numbers(target), re.findall(r"\d+", urlparse(page_url).path)
    own = [n for n in page_named if len(n) >= 3 and not re.fullmatch(r"(?:19|20)\d\d", n)]
    from posting_identity import site_number
    here, there = site_number(page_url), site_number(target)
    if here and there and here != there or here and here not in "".join(f" {n} " for n in named).split():
        return False  # the number of a department or a branch is in every address of it
    return bool(own) and own[-1] in named and named <= numbers(page_url)


def _page_apply(page, job, cands):
    """The page's own Apply on a single-posting page: similar-job cards are left out and copies of one control collapse.
    Needs the exact title as a page heading (a label such as "Job title:" may stand before it), or as the name of a page
    without any heading. A page titled like the job under the heading "Open roles" is a list: its Apply can be another job's."""
    import career_resolve
    from urllib.parse import urljoin
    if not career_resolve.names_one_posting(page.url):
        return []
    try:
        headings = page.evaluate("() => [...document.querySelectorAll('h1')].filter(e => e.offsetHeight && e.innerText.trim()).map(e => e.innerText)") or []
    except Exception:  # noqa: BLE001
        return []
    if headings and not any(_title_key(x) in _title_keys(job) for h in headings for x in (h, re.sub(r"^\s*[^\W\d_][^:\n]{1,24}:\s*", "", h))):
        return []
    if not headings and not _exact_title(page, job):
        return []
    here = page.url.split("#")[0].split("?")[0].rstrip("/")
    own = []
    for b in cands:
        if b.get("card_title") and _title_key(b["card_title"]) not in _title_keys(job):
            continue
        if b.get("card_title") and b.get("card_location") and job.get("location") and norm(b["card_location"]) != norm(job["location"]):
            continue  # a similar job below: the same title in another place
        if b.get("href"):
            target = urljoin(page.url, b["href"]).split("#")[0]
            path = target.split("?")[0].rstrip("/")
            if career_resolve.names_one_posting(target) and path != here and not path.startswith(here + "/") and not _same_number(page.url, target):
                continue  # another posting's Apply
        own.append(b)
    if len(own) == 1:
        return own
    if own and len(own) < 4 and not any(b.get("href") or b.get("data_urls") for b in own) \
            and len({(b.get("tag"), norm(b.get("text"))) for b in own}) == 1:
        return own[:1]  # the same button above and below the description
    return []


def _unique_apply(cands):
    if len(cands) > 1 and all(b.get("href") for b in cands) and len({b["href"] for b in cands}) != 1:
        plain = {_strip_tracking(b["href"]).split("#")[0] for b in cands}
        if len(plain) == 1 and plain != {""}:
            return cands[:1]  # one destination, linked twice with different tracking values
    if len(cands) > 1 and len({b["href"] for b in cands}) != 1:
        return None
    if len(cands) > 1 and not cands[0]["href"]:
        # Sticky duplicate native controls occur on job details, but only a
        # single clearly designated portal control is safe to disambiguate.
        native = [b for b in cands if b.get("portal")]
        if len(native) != 1:
            return None
        cands = native
    return cands


def _link_target(source: str, b) -> str:
    """The page a plain Apply link opens ("" for a scripted control or an in-page anchor)."""
    from urllib.parse import urljoin
    href = (b.get("href") or "").strip()
    if b.get("tag") != "a" or not href or b.get("data_urls") or re.match(r"^(?:#|javascript:|mailto:|tel:)", href, re.I):
        return ""
    target = urljoin(source, href).split("#")[0]
    return target if target.startswith(("http://", "https://")) and target != source.split("#")[0] else ""


def _watch_navigations(ctx) -> tuple[list, object]:
    """Record top-level page requests as (method, url) until stop() is called."""
    seen = []

    def on_request(r):
        try:
            if r.is_navigation_request() and r.frame.parent_frame is None:
                seen.append((r.method, r.url.split("#")[0]))
        except Exception:  # noqa: BLE001 - a request without a frame is not a page navigation
            pass
    try:
        ctx.on("request", on_request)
    except Exception:  # noqa: BLE001
        return seen, lambda: None

    def stop():
        try:
            ctx.remove_listener("request", on_request)
        except Exception:  # noqa: BLE001
            pass
    return seen, stop


def _frame_apply(page, job, res) -> tuple:
    """(frame, its one Apply control) when the page itself has none (contract P3). A frame counts like a page: it belongs to
    the same site or to a known applicant system, and it (or the page around it) names this job. Several = none."""
    import ats
    from ats import portals
    hits = []
    for frame in _scopes(page)[1:]:
        url = frame.url if urlparse(frame.url).scheme in ("http", "https") else page.url  # srcdoc and about:blank belong to the page
        if not (_same_application_origin(page.url, url) or ats.detect(url) or portals.detect(urlparse(url))):
            continue
        try:
            text = frame.evaluate("() => document.body ? document.body.innerText : ''")
        except Exception:  # noqa: BLE001 - the frame moved on
            continue
        if job.get("title") and not (title_matches(job["title"], text, need=1.0) or title_matches(job["title"], _body_text(page), need=1.0)):
            continue
        own: dict = {}
        cands = [b for b in _apply_candidates(frame, result=own) if _native_apply_target(b, url)]
        if cands and not own.get("reason_code"):
            hits.append((frame, _unique_apply(cands)))
    return hits[0] if len(hits) == 1 and hits[0][1] else (None, [])


def _open_apply(ctx, page, cands=None, holder=None):
    """Follow one unambiguous Apply action; never retry a possibly dispatched click. holder: the frame that shows it."""
    cands = _unique_apply(_apply_candidates(page) if cands is None else cands)
    if cands is None:
        return None
    for b in cands[:1]:
        before_pages = set(ctx.pages)
        try:
            with ctx.expect_page(timeout=2500) as newp:
                _click_button(holder or page, b)
            np = newp.value
            np.wait_for_load_state("domcontentloaded", timeout=20000)
        except Exception:  # noqa: BLE001 - no new tab: same-page navigation or a modal
            settle(page, 4000, 600)
            extra = [p for p in ctx.pages if p not in before_pages]
            return _own_tab(page, extra) if extra else page
        return _own_tab(page, [np, *(p for p in ctx.pages if p not in before_pages and p is not np)])
    return page


def _own_tab(page, tabs: list):
    """The tab an Apply opened. When it opened several, the one on the page's own site (an advert opens beside it)."""
    if len(tabs) > 1:
        for tab in tabs:
            try:
                tab.wait_for_load_state("domcontentloaded", timeout=8000)
            except Exception:  # noqa: BLE001
                continue
        mine = [t for t in tabs if not t.is_closed() and _same_application_origin(page.url, t.url)]
        return mine[0] if len(mine) == 1 else tabs[0]
    return tabs[0]


_DROPZONE_SHOWS_JS = """(e, name) => {
  let w = e.parentElement;
  for (let i = 0; i < 4 && w && w !== document.body && w.tagName !== 'FORM'; i++, w = w.parentElement) {
    if (w.querySelectorAll('input[type=file]').length !== 1) return false;
    if (((w.innerText || w.textContent || '')).toLowerCase().includes(name)) return true;
  }
  return false;
}"""

# B45: tag the widget box that holds this file input alone (up to the form), before the upload. Greenhouse swaps the
# button row, input included, for the file name after a good upload, so the proof is read from the box.
_MARK_UPLOAD_BOX_JS = """e => {
  document.querySelectorAll('[data-ajs-upbox]').forEach(x => x.removeAttribute('data-ajs-upbox'));
  let box = null;
  for (let w = e.parentElement, i = 0; i < 6 && w && w !== document.body && w.tagName !== 'FORM'; i++, w = w.parentElement) {
    if (w.querySelectorAll('input[type=file]').length !== 1) break;
    box = w;
  }
  if (box) box.setAttribute('data-ajs-upbox', '1');
  // The narrower box with no other visible control: the resume busy check looks only there (UPLOAD_BUSY_JS).
  document.querySelectorAll('[data-ajs-ctrlbox]').forEach(x => x.removeAttribute('data-ajs-ctrlbox'));
  const shown = x => x !== e && x.type !== 'hidden' && !!(x.offsetWidth || x.offsetHeight || x.getClientRects().length);
  let cbox = null;
  for (let w = e.parentElement, i = 0; i < 6 && w && w !== document.body && w.tagName !== 'FORM'; i++, w = w.parentElement) {
    if ([...w.querySelectorAll('input,select,textarea')].some(shown)) break;
    cbox = w;
  }
  if (cbox) cbox.setAttribute('data-ajs-ctrlbox', '1');
}"""


def _box_shows(scope, fname: str) -> bool:
    if not fname:
        return False
    box = scope.locator("[data-ajs-upbox]")
    return bool(box.count() and box.first.evaluate(
        "(b, n) => b.querySelectorAll('input[type=file]').length <= 1 && (b.innerText || '').toLowerCase().includes(n)",
        fname, timeout=UPLOAD_EVAL_MS))


def _upload_shown(scope, loc, fname: str, allow_box: bool = True) -> bool:
    if loc.count() and loc.evaluate("e => e.files.length > 0", timeout=UPLOAD_EVAL_MS):
        return True
    if not fname:
        return False
    if loc.count() and loc.evaluate(_DROPZONE_SHOWS_JS, fname, timeout=UPLOAD_EVAL_MS):
        return True
    return allow_box and _box_shows(scope, fname)


def _iti_phone_ok(loc, actual, val) -> bool:
    """intl-tel-input moves the dial code into its country selector and keeps the national digits in the input.
    Accept that only for an explicit +CC number whose code is the one the selector shows (a country is never guessed)."""
    from locale_options import calling_code
    if not str(val).strip().startswith("+") or not actual.strip():
        return False
    if not loc.evaluate("e => !!e.closest('.iti') || e.classList.contains('iti__tel-input')"):
        return False
    cc, full = calling_code(val, ""), digits(val)
    if not cc or not full.startswith(cc):
        return False
    national = full[len(cc):]
    shown = loc.evaluate("""e => {
        const r = e.closest('.iti'); if (!r) return '';
        const c = r.querySelector('.iti__selected-country, .iti__selected-flag');
        const t = [r.querySelector('.iti__selected-dial-code')?.textContent, c?.getAttribute('title'), c?.getAttribute('aria-label')]
            .join(' ').match(/\\+\\s*\\d+/);
        return t ? t[0] : '';
    }""")
    if digits(shown) != cc:
        return False
    return len(national) >= 6 and digits(actual) in (national, "0" + national)


_LISTBOX_SELECTED_JS = r"""e => {
  const sel = e.querySelector('[role=option][aria-selected=true]');
  if (sel) return (sel.textContent || '').replace(/\s+/g, ' ').trim();
  const walker = document.createTreeWalker(e, NodeFilter.SHOW_TEXT);
  const seen = [];
  for (let t = walker.nextNode(); t; t = walker.nextNode()) {
    const p = t.parentElement;
    if (!p || p.closest('[role=option]') || !(p.offsetWidth || p.offsetHeight || p.getClientRects().length)) continue;
    const s = t.textContent.replace(/\s+/g, ' ').trim(); if (s) seen.push(s);
  }
  return seen.join(' ');
}"""


def _pick_listbox(loc, want: str) -> bool:
    """Open a div[role=listbox], click the one visible option that exactly matches, and verify what the listbox shows."""
    _safe_click(getattr(loc, "page", None), loc, timeout=6000)
    options = loc.locator("[role=option]:visible")
    if options.count() == 0:
        import json as _json
        ctrl = loc.get_attribute("aria-controls")
        if ctrl:
            options = loc.page.locator(f'[id={_json.dumps(ctrl)}] [role=option]:visible')
    options.first.wait_for(timeout=1000)
    matches = [o for o in options.all() if norm(o.inner_text()) == norm(want)]
    if len(matches) != 1:
        loc.page.keyboard.press("Escape")
        return False  # missing or ambiguous: never guess
    _safe_click(getattr(loc, "page", None), matches[0], timeout=3000)
    return norm(loc.evaluate(_LISTBOX_SELECTED_JS)) == norm(want)


# The first visible <label> of a native input, tagged for a click; 'link' when it holds a link or button a click could follow.
_INPUT_LABEL_JS = """e => {
  const l = [...(e.labels || [])].find(x => { const r = x.getBoundingClientRect(), s = getComputedStyle(x);
    return r.width >= 2 && r.height >= 2 && s.visibility !== 'hidden' && s.display !== 'none'; });
  if (!l) return '';
  if (l.querySelector('a,button')) return 'link';
  document.querySelectorAll('[data-ajs-label]').forEach(x => x.removeAttribute('data-ajs-label'));  // a stale tag would take the click
  l.setAttribute('data-ajs-label', '1');
  return 'label';
}"""


def _safe_is_checked(loc, timeout_ms: int = 2000) -> bool | None:
    try:
        return bool(loc.is_checked(timeout=timeout_ms))
    except Exception:  # noqa: BLE001 - detached/re-rendered input
        return None


def _relocate_input(scope, meta: dict):
    """If React replaced a radio/checkbox node on click, find the fresh matching control in `scope`."""
    name = (meta or {}).get("name") or ""
    value = (meta or {}).get("value")
    kind = (meta or {}).get("kind") or ""
    if not name or kind not in ("radio", "checkbox"):
        return None
    try:
        same_name = [
            el for el in scope.locator(f'input[type="{kind}"]').all()
            if (el.get_attribute("name", timeout=1000) or "") == name
        ]
        for el in same_name:
            raw_val = el.get_attribute("value", timeout=1000)
            el_val = "on" if raw_val is None else raw_val
            if el_val == (value or ""):
                return el
        # Standalone checkboxes (unique name in scope) can fall back safely; grouped checkboxes must match value.
        if kind == "checkbox" and len(same_name) == 1:
            return same_name[0]
    except Exception:  # noqa: BLE001
        return None
    return None


def _set_native_checked(scope, loc, checked: bool, why: dict | None = None) -> bool:
    """Set a native radio / checkbox and verify it with bounded timeouts. LinkedIn keeps the input visually hidden
    and draws it on its <label>, and may swallow label clicks or re-render the input node on change. A label holding
    a link (privacy notice) gets a click event on the input itself so the link is never followed."""
    meta = {}
    try:
        meta = loc.evaluate("e => ({kind: (e.type || '').toLowerCase(), name: e.name || '', value: e.value || ''})", timeout=2000)
    except Exception:  # noqa: BLE001
        pass

    def _is_done() -> bool:
        st = _safe_is_checked(loc)
        if st is not None:
            return st == checked
        fresh = _relocate_input(scope, meta)
        if fresh is None:
            return False
        return _safe_is_checked(fresh) == checked

    try:
        loc.set_checked(checked, timeout=3000, force=True)
    except Exception as e:  # noqa: BLE001 - hidden input: fall back to the label below
        if why is not None:
            why["first_error"] = type(e).__name__
    if _is_done():
        return True
    try:
        how = loc.evaluate(_INPUT_LABEL_JS, timeout=2000)
    except Exception as e:  # noqa: BLE001
        how = ""
        if why is not None:
            why["error"] = type(e).__name__
    if why is not None:
        why["fallback"] = how or "none"
    if how == "label":
        label = scope.locator("[data-ajs-label]").first
        try:
            _safe_click(getattr(loc, "page", None), label, timeout=3000)
        except Exception as e:  # noqa: BLE001 - another layer takes the pointer: click input below
            if why is not None:
                why["label_error"] = type(e).__name__
        finally:
            try:
                label.evaluate("e => e.removeAttribute('data-ajs-label')", timeout=1500)
            except Exception:  # noqa: BLE001 - the label re-rendered; the tag went with it
                pass
        if _is_done():
            return True
    # Also try direct input click when label click returned without changing state (React preventDefault / SDUI).
    for step in (lambda: loc.dispatch_event("click", timeout=2000),
                 lambda: loc.evaluate("e => { e.click(); return !!e.checked; }", timeout=2000)):
        try:
            step()
        except Exception as e:  # noqa: BLE001
            if why is not None and not why.get("error"):
                why["error"] = type(e).__name__
        if _is_done():
            return True
    if _safe_is_checked(loc) is None:
        fresh = _relocate_input(scope, meta)
        if fresh is not None:
            state = _safe_is_checked(fresh)
            if state == checked:
                return True
            try:
                fresh.evaluate("e => e.click()", timeout=2000)
                return _safe_is_checked(fresh) == checked
            except Exception:  # noqa: BLE001
                pass
    return False


def _parse_chip_items(val) -> list[str]:
    """Split a JSON array or comma/semicolon/newline list into unique ordered chip items."""
    import json as _json
    raw_items: list = []
    if isinstance(val, list):
        raw_items = val
    else:
        s = str(val or "").strip()
        if s.startswith("["):
            try:
                parsed = _json.loads(s)
                if isinstance(parsed, list):
                    raw_items = parsed
            except (ValueError, TypeError):
                raw_items = []
        if not raw_items and s:
            raw_items = re.split(r"[,;\n]+", s)
    out: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        t = str(item or "").strip()
        if t and t.casefold() not in seen:
            seen.add(t.casefold())
            out.append(t)
    return out


def _fill_chip_list(scope, loc, d: dict, val, why: dict | None = None) -> bool:
    """Fill a multi-value skill/tag chip widget (e.g. Keka #skills-container / #skillCheck)."""
    items = _parse_chip_items(val)
    if not items:
        return False
    _box_js = """el => {
      let best = el.parentElement;
      for (let w = el.parentElement; w && w !== document.body; w = w.parentElement) {
        const inputs = [...w.querySelectorAll('input[type=text],input:not([type]),input[type=email],input[type=tel],textarea,select')].filter(x => !x.disabled && x.type !== 'hidden');
        if (inputs.length > 1) break;
        if (w.matches('[id*="skills" i],[class*="skill" i],[class*="chip" i],[class*="tag-input" i],[class*="tags-input" i],[class*="token-input" i]')) {
          best = w;
          break;
        }
      }
      return best || el.parentElement;
    }"""
    _count_js = f"""(el, want) => {{
      const box = ({_box_js})(el);
      if (!box) return 0;
      const candidate = box.querySelector('[id$="-list"],[class*="skills-list" i],[class*="skill-list" i]');
      const list = (candidate && candidate.children.length > 0) ? candidate : box;
      const w = want.toLowerCase();
      let hits = 0;
      for (const node of list.querySelectorAll('span,li,div,a,button')) {{
        if (node.querySelector('input,textarea,select,button')) continue;
        if (node.children.length > 1) continue;
        if ((node.textContent || '').replace(/\\s+/g, ' ').trim().toLowerCase() === w) hits++;
      }}
      return hits;
    }}"""
    added = 0
    for item in items:
        try:
            before = int(loc.evaluate(_count_js, item, timeout=2000) or 0)
            if before > 0:
                # Chip already present in the widget (e.g. Keka rejects duplicate skills on re-pass).
                added += 1
                continue
            loc.fill(item, timeout=3000)
            loc.dispatch_event("input", timeout=1500)
            loc.dispatch_event("keyup", timeout=1500)
            clicked = False
            for _ in range(2):
                loc.page.wait_for_timeout(150)
                clicked = loc.evaluate(f"""el => {{
                  const box = ({_box_js})(el);
                  if (!box) return false;
                  const rx = /^(?:\\+|add(?: (?:a |new )?(?:skill|tag|keyword))?)$/i;
                  const triggers = [...box.querySelectorAll('#skillCheck,[onclick*="addNewSkill" i],[aria-label*="add skill" i],[aria-label*="add tag" i],button,span[onclick],a[role=button]')];
                  for (const t of triggers) {{
                    const r = t.getBoundingClientRect();
                    const cs = getComputedStyle(t);
                    if (!(r.width || r.height) || cs.display === 'none' || cs.visibility === 'hidden') continue;
                    // Never a control that sends the form or leaves the page.
                    if (t.tagName === 'BUTTON' && t.type === 'submit' && t.form) continue;
                    if (t.tagName === 'A' && !/^(?:#|javascript:|$)/i.test(t.getAttribute('href') || '')) continue;
                    const text = (t.textContent || '').replace(/\\s+/g, ' ').trim();
                    const aria = (t.getAttribute('aria-label') || '').trim();
                    const isSkillTrigger = t.id === 'skillCheck' || /addNewSkill/i.test(t.getAttribute('onclick') || '') || /add skill|add tag/i.test(aria);
                    if (isSkillTrigger || rx.test(text) || rx.test(aria)) {{
                      t.click();
                      return true;
                    }}
                  }}
                  return false;
                }}""", timeout=2000)
                if clicked:
                    break
            if not clicked:
                from ats.greenhouse import _press_combo_enter
                _press_combo_enter(scope, loc)  # the widget gets its Enter; no form is sent with it
            loc.page.wait_for_timeout(180)
            after = int(loc.evaluate(_count_js, item, timeout=2000) or 0)
            if after > before:
                added += 1
        except Exception as e:  # noqa: BLE001 - detach/timeout aborts chip loop and reports error type
            if why is not None:
                why["error"] = type(e).__name__
            break
    return added == len(items)


def _combobox_value(loc) -> str:
    """Read a combobox's value, falling back to an unambiguous sibling single-value label (e.g. React Select)."""
    raw = loc.input_value()
    if raw and raw.strip():
        return raw
    try:
        shown = loc.evaluate("""el => {
          const vis = n => !!(n && (n.offsetWidth || n.offsetHeight || n.getClientRects().length) && getComputedStyle(n).visibility !== 'hidden' && getComputedStyle(n).display !== 'none');
          const box = el.closest('[class*="valueContainer" i],[class*="value-container" i],[class*="ValueContainer"],[class*="control" i],[class*="selectBox" i],[class*="select-box" i]');
          if (!box || box === document.body) return '';
          const inputs = [...box.querySelectorAll('input:not([type=hidden]),[role=combobox]')].filter(x => !x.disabled);
          if (inputs.length !== 1) return '';
          const vals = [...box.querySelectorAll('[class*="singleValue" i],[class*="single-value" i],[class*="selectedValue" i],[class*="selected-value" i]')]
            .filter(vis).map(n => (n.innerText || n.textContent || '').replace(/\\s+/g, ' ').trim()).filter(Boolean);
          return vals.length === 1 ? vals[0] : '';
        }""", timeout=2000)
        return str(shown or "")
    except Exception:  # noqa: BLE001 - detached/custom element falls back to empty
        return raw or ""


def _open_combobox(scope, loc, selector: str = "[role=option]") -> None:
    """Open a combobox reliably across click overlays, ArrowDown triggers, and toggle chevrons."""
    page = getattr(loc, "page", None)
    try:
        expanded = (loc.get_attribute("aria-expanded", timeout=1000) or "").lower() == "true"
        has_opts = bool(_find_options(scope, loc, selector))
        if not expanded or not has_opts:
            _safe_click(page, loc, timeout=4000)
            if page is not None:
                page.wait_for_timeout(200)
            if (loc.get_attribute("aria-expanded", timeout=1000) or "").lower() != "true":
                loc.press("ArrowDown", timeout=2000)
                if page is not None:
                    page.wait_for_timeout(200)
            if (loc.get_attribute("aria-expanded", timeout=1000) or "").lower() != "true":
                toggle = loc.locator("xpath=..").locator("button[aria-expanded], [aria-haspopup='listbox']").first
                if toggle.count() > 0 and toggle.is_visible(timeout=500):
                    _safe_click(page, toggle, timeout=3000)
                    if page is not None:
                        page.wait_for_timeout(200)
    except Exception:  # noqa: BLE001 - fall back to fill() below, which reports its own error
        pass


# A list of suggestions that came up under a text box while its answer was typed. "before" marks the lists already shown.
_SUGGEST_JS = r"""(e, before) => {
  const seen = x => x.getClientRects().length > 0 && getComputedStyle(x).visibility !== 'hidden' && !x.closest('[hidden],[aria-hidden=true]');
  const kind = '[role=listbox],[role=option],[class*=suggest i],[class*=autocomplete i],[class*=typeahead i],[class*=results i],[class*=dropdown i],[class*=options i],[class*=menu i],.pac-container';
  const root = e.getRootNode(), lists = [...root.querySelectorAll(kind)].concat(root === document ? [] : [...document.querySelectorAll(kind)])
    .filter(x => seen(x) && !x.contains(e) && !x.closest('nav,header,footer'));
  if (before) { lists.forEach(x => x.setAttribute('data-ajs-old-list', '1')); return []; }
  root.querySelectorAll('[data-ajs-pick]').forEach(x => x.removeAttribute('data-ajs-pick'));
  const a = e.getBoundingClientRect(), text = x => (x.innerText || '').replace(/\s+/g, ' ').trim();
  const fresh = lists.filter(x => !x.hasAttribute('data-ajs-old-list') && !x.closest('[data-ajs-old-list]'));
  for (const list of fresh) {
    const b = list.getBoundingClientRect();
    if (b.right < a.left - 200 || b.left > a.right + 200 || b.top > a.bottom + 120 || b.bottom < a.top - 120) continue;
    const sure = !!list.closest('.pac-container,[role=listbox],[class*=suggest i],[class*=autocomplete i],[class*=typeahead i]');
    let items = list.matches('[role=option]') ? fresh.filter(x => x.matches('[role=option]')) : [...list.querySelectorAll('[role=option]')];
    if (!items.length) items = [...list.querySelectorAll('li,div,a,button')].filter(x => !x.querySelector('li,div,a,button') && (x.tagName !== 'DIV' || sure || getComputedStyle(x).cursor === 'pointer'));
    items = items.filter(x => seen(x) && text(x) && text(x).length < 200 && !x.querySelector('input,select,textarea') && x.getAttribute('aria-disabled') !== 'true'
      && (x.getAttribute('role') === 'option' || getComputedStyle(x).cursor === 'pointer' || x.onclick || sure && x.tagName === 'DIV' && !/^(?:no |powered by|loading|searching)/i.test(text(x)) || x.tagName === 'LI' && !/^no (?:results?|matches|options)\b/i.test(text(x))));
    if (!items.length) continue;
    items.slice(0, 60).forEach((x, i) => x.setAttribute('data-ajs-pick', String(i)));
    return items.slice(0, 60).map(text);
  }
  return []; }"""
_TYPEAHEAD_JS = """e => ['list', 'both'].includes(e.getAttribute('aria-autocomplete')) || !!e.getAttribute('aria-haspopup') || e.hasAttribute('aria-expanded')
  || !!e.getAttribute('aria-controls') || /autocomplete|typeahead|autosuggest|combo|places/i.test(e.className + ' ' + e.id + ' ' + (e.parentElement?.className || ''))"""


def _suggestions(loc, before: bool = False) -> list:
    try:
        return loc.evaluate(_SUGGEST_JS, before, timeout=2000) or []
    except Exception:  # noqa: BLE001 - the page redraws this control
        return []


# Ways to write one and the same street word. Only the last word of a street name may be shortened by a list.
_STREET_WORDS = {"street": "st", "road": "rd", "lane": "ln", "avenue": "ave", "av": "ave", "drive": "dr", "boulevard": "blvd", "square": "sq", "court": "ct",
                 "place": "pl", "highway": "hwy", "parkway": "pkwy", "terrace": "ter", "apartment": "apt", "circle": "cir", "marg": "mg", "strasse": "str", "straße": "str"}
_PLACE_LABEL_RX = re.compile(r"\b(?:address|street|city|town|location|locality|suburb|district|area|postcode|zip|anschrift|adresse|direcci[oó]n|endere[cç]o|indirizzo|adres)\b", re.I)
SLOW_LIST_MS = 3500  # a list fetched by the site after the last letter; only for a box that says it has one


def _entry_words(text) -> list[str]:
    """Words with the signs that belong to them: "C#" is not "C++", "3.5" not "3-5" and "21/4" not "4/21"."""
    return [_STREET_WORDS.get(w, w) for w in re.findall(r"\d+(?:[./]\d+)+\w*|\w+(?:[+#]+(?!\w))?", str(text or "").casefold())]


def _home_words(F: dict) -> set[str]:
    """The words of the applicant's own place, which an entry may add to his answer: city, state, postcode, country."""
    from locale_options import _country
    from posting_identity import _STATE_ABBR
    out = {w for k in ("city", "state", "postal_code", "country") for w in _entry_words(F.get(k))}
    iso = _country(F.get("country") or "")
    out |= {str(iso or "").casefold(), *{"US": ("usa", "us"), "GB": ("uk",)}.get(iso, ())} - {""}
    if iso == "IN":
        out |= {k for k, name in _STATE_ABBR.items() if name == str(F.get("state") or "").casefold()}
    return out


_PLACE_NEUTRAL = {"city", "district", "division", "metropolitan", "area", "region", "greater", "urban", "rural", "state", "taluka", "of", "the", "and"}


def _in_his_country(entry: str, F: dict) -> bool:
    """An entry that begins with his city may still be a place of the same name elsewhere: "Pune, Indiana, United States"."""
    import career_resolve
    first = _entry_words(re.split(r"\s*[,(]", entry.strip())[0])
    if set(first) - set(_entry_words(F.get("city"))) - _PLACE_NEUTRAL - _home_words(F):
        return False
    his = ", ".join(str(F.get(k)) for k in ("city", "state", "country") if F.get(k))
    known = [[p for p in career_resolve._places(t) if p[-1].isupper()] for t in (his, entry)]
    if not known[1]:  # words after his city that name no place anybody knows: "Pune, Somewhere Else"
        return not set(_entry_words(entry)) - set(_entry_words(F.get("city"))) - _PLACE_NEUTRAL - _home_words(F)
    return not known[0] or career_resolve._locations_match(his, entry)


def _own_entry(fact, entries: list, F: dict, place: bool = True) -> int | None:
    """Which entry of the site's own list is the applicant's fact; None unless it is exactly one. An entry may write a street
    word shorter and add the short name of what it names ("... (RIT)") and, for a place, his own city, state, postcode
    or country. Any other word makes it another entry, and so does a missing one or another house number."""
    equal = [i for i, t in enumerate(entries) if norm(t) == norm(str(fact))]
    if equal:
        return equal[0] if len(equal) == 1 else None
    want = _entry_words(fact)
    if not want or len("".join(want)) < 3:
        return None
    short = {"".join(w[0] for w in re.findall(r"\w+", str(fact).casefold()) if w not in ("of", "the", "and", "for") or keep) for keep in (True, False)}
    may_add = short | (_home_words(F) if place else set())
    hits = []
    for i, t in enumerate(entries):
        words = _entry_words(t)
        rest = list(words)
        for w in want:
            if w not in rest:
                break
            rest.remove(w)
        else:
            numbers = [w for w in want if w[0].isdigit()]
            if [w for w in words if w in numbers] != numbers:
                continue  # "Flat 3, 14 Fern Road" is not "Flat 14, 3 Fern Road"
            first = min(words.index(w) for w in want)  # a postcode stands behind the street, a house number before it
            # A postcode he never gave speaks neither for nor against the entry; one that differs from his does.
            open_code = place and not F.get("postal_code")
            if all(w in may_add or open_code and re.fullmatch(r"\d{5,6}", w) and words.index(w) > first for w in rest):
                hits.append(i)
    return hits[0] if len(hits) == 1 else None


def _list_queries(val, place: bool) -> list[str]:
    """Shorter ways to ask the site's list for the same thing when the whole answer finds nothing. What is chosen is still
    decided by the whole answer."""
    parts = [p.strip() for p in str(val).split(",") if p.strip()]
    out = []
    if place:
        streets = [p for p in parts if re.search(r"\d", p) and len(re.findall(r"[^\W\d_]{3,}", p)) >= 1 and not re.match(r"^(?:flat|apt|apartment|unit|room|floor|house no|no)\b", p, re.I)]
        out = [*streets[:1], *([re.sub(r"^\W*\d+\w*\W+", "", streets[0])] if streets else []), *parts[:1]]
    else:
        words = str(val).split()
        out = [" ".join(words[:3]), " ".join(words[:2])]
    return [q for q in dict.fromkeys(out) if len(q) >= 3 and norm(q) != norm(str(val))][:3]


def _choose_suggestion(scope, loc, d, val, F, why) -> bool | None:
    """Contract U7: a list came up while the answer was typed, so typed text alone is no answer. Exactly one equal entry is
    clicked and read back; without one the box is emptied and the entries are kept for the question. None = no list."""
    from career_apply_blanks import traffic_of
    page = loc.page
    own = loc.evaluate("e => e.list ? [...e.list.options].map(o => o.value || o.text).filter(Boolean) : []", timeout=2000)
    if own:  # <datalist>: the browser draws it, no element of the page shows it
        hits = [t for t in own if norm(t) == norm(str(val))]
        if not hits and (one := _own_entry(val, own, F or {}, intent(d) == "city" or bool(_PLACE_LABEL_RX.search(_field_name(d))))) is not None:
            hits = [own[one]]
        if len(hits) == 1:
            if loc.input_value(timeout=2000) != hits[0]:
                loc.fill(hits[0], timeout=3000)
            d["verified_text"] = hits[0]
            return True
        if why is not None:
            why.update(reason="the site accepts only an entry of its own list", options=list(dict.fromkeys(own))[:30])
        loc.fill("", timeout=3000)
        return False
    try:
        likely = bool(loc.evaluate(_TYPEAHEAD_JS, timeout=2000))
    except Exception:  # noqa: BLE001
        return None
    traffic, F = traffic_of(scope), F or {}
    place = intent(d) == "city" or bool(_PLACE_LABEL_RX.search(_field_name(d)))

    def look() -> list:
        start = time.monotonic()
        while True:
            page.wait_for_timeout(120)
            shown = _suggestions(loc)
            waited = time.monotonic() - start
            if shown or waited > SLOW_LIST_MS / 1000 or not d.get("slow_list") and (
                    waited > 2.5 or waited > (1.2 if likely or place else 0.25) and not (traffic and traffic.busy())):
                break
        if shown:
            page.wait_for_timeout(200)  # the list may still be the one for the first letters
        return shown and (_suggestions(loc) or shown)

    def own(shown: list) -> list[int]:
        hits = [i for i, t in enumerate(shown) if norm(t) == norm(str(val))]
        if not hits and intent(d) == "city":
            from ats import kit
            for rx in kit.city_patterns(F) if F.get("city") else []:
                hits = [i for i, t in enumerate(shown) if re.search(rx, t, re.I) and _in_his_country(t, F)]
                if hits:
                    break
        if not hits:
            one = _own_entry(val, shown, F, place)
            hits = [] if one is None else [one]
        return hits
    known = F.get("_list_query", {}).get(norm(str(val)))  # the words that brought up this entry before
    if known:
        loc.fill(known, timeout=3000)
    shown = look()
    seen, hits, query = list(shown), own(shown), known or str(val)
    if not hits and (shown or d.get("slow_list") or d.get("required") and likely):
        for query in _list_queries(val, place):  # one box, a few shorter questions to its list
            loc.fill(query, timeout=3000)
            shown = look()
            for t in shown:
                if t not in seen:
                    seen.append(t)
                    F.setdefault("_list_query", {})[norm(t)] = query
            hits = own(shown)
            if hits or len(shown) > 1:
                break
        else:
            if not seen:
                loc.fill(str(val), timeout=3000)  # no list at all: the text itself is the answer
                return False if d.get("slow_list") else None
    if not seen:
        return None
    if len(hits) != 1:
        if why is not None:
            why.update(reason="the site accepts only an entry of its own list", options=list(dict.fromkeys(seen))[:30])
        loc.fill("", timeout=3000)
        page.keyboard.press("Tab")
        return False
    picked = shown[hits[0]]
    had = _tags(loc, picked)
    scope.locator(f'[data-ajs-pick="{hits[0]}"]').first.click(timeout=3000)
    page.wait_for_timeout(250)
    now = loc.input_value(timeout=2000)
    if norm(now) in (norm(picked), norm(str(val))):
        d["verified_text"] = now
        return True
    chip = not now.strip() and _became_chip(loc, d, picked, had)
    if not chip and why is not None:
        why["reason"] = "the site did not take the entry chosen from its list"
    return bool(chip)


# The entry stands as a tag beside the emptied box: an element of its own with these words (and perhaps its own "remove"),
# never the list itself, its entries, a label or a button that could only add it. -> how many stand there; one that can be
# removed again is a chosen one for certain and counts 1000.
_CHIP_JS = r"""(e, t) => {
  const clean = s => (s || '').replace(/[\u200b\u00a0]/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase(), want = clean(t);
  const seen = x => x.getClientRects().length > 0 && getComputedStyle(x).visibility !== 'hidden' && !x.closest('[hidden],[aria-hidden=true]');
  let n = 0, all = null;
  for (let w = e.parentElement, i = 0; want && i < 3 && w && w.tagName !== 'FORM' && w !== document.body; i++, w = w.parentElement) {
    if (i && [...w.querySelectorAll('input,select,textarea,[role=combobox]')].some(x => x !== e && x.type !== 'hidden' && seen(x))) break;  // another question
    all = w;
  }
  if (all) {
    for (const x of all.querySelectorAll('*')) {
      if (x.contains(e) || !seen(x) || x.closest('[role=listbox],[role=option],[role=menu],[data-ajs-pick],label,legend,[aria-live],[role=status],[role=alert]')) continue;
      const b = x.closest('button');
      if (b && !/remove|delete|clear|(?:^|\s)[x\u00d7\u2715\u2716]\s*$/i.test((b.getAttribute('aria-label') || '') + ' ' + b.innerText)) continue;
      const s = clean(x.innerText);
      if (s === want) n += b || [...(x.parentElement || x).querySelectorAll('button,[role=button],[aria-label]')].some(y => !y.contains(e) && /remove|delete|clear/i.test(y.getAttribute('aria-label') || '')) ? 1000 : 1;
      else if (s.startsWith(want) && /^\W*(?:x|remove|delete|clear)?\W*$/.test(s.slice(want.length))) n += 1000;
    }
  }
  return n; }"""


def _tags(loc, text: str) -> int:
    return int(loc.evaluate(_CHIP_JS, text, timeout=2000) or 0)


def _became_chip(loc, d, picked: str, had: int) -> bool:
    """The chosen entry became a tag beside the emptied box: from now on an empty box is the right state. had: how many such words
    stood there before the choice ("Popular: Python"); they prove nothing."""
    now = _tags(loc, picked)
    d["became_chip"] = now > had or now >= 1000
    return d["became_chip"]


def _chosen_text(loc, d, picked: str, had: int) -> str:
    """What a searchable list shows after an entry was clicked: its own text, or the entry that became a tag."""
    for _ in range(4):
        shown = _combobox_value(loc)
        if shown.strip():
            return shown
        if _became_chip(loc, d, picked, had):
            return picked
        loc.page.wait_for_timeout(150)
    return shown


def _apply_action(scope, d, act, val, F=None, why: dict | None = None) -> bool:
    """Fill one control, choose from the list that comes up while typing, and verify it."""
    typed = act == "fill" and d.get("kind") == "text" and d.get("tag") != "textarea" and not d.get("widget") and intent(d) not in ("phone", "email")
    if not typed or d.get("role") == "combobox":
        done = _apply_control(scope, d, act, val, F, why)
        if typed and not done:  # typed but not chosen is never left behind as an answer
            try:
                loc = scope.locator(f'[data-ajs="{d["i"]}"]').first
                shown = _suggestions(loc)
                if shown and why is not None:
                    why.setdefault("reason", "the site accepts only an entry of its own list")
                    why.setdefault("options", list(dict.fromkeys(shown))[:30])
                if loc.input_value(timeout=2000) and loc.is_editable(timeout=2000):
                    loc.fill("", timeout=3000)
            except Exception:  # noqa: BLE001 - the control reports its own failure already
                pass
        return done
    loc = scope.locator(f'[data-ajs="{d["i"]}"]').first
    _suggestions(loc, before=True)
    if not _apply_control(scope, d, act, val, F, why):
        return False
    try:
        return _choose_suggestion(scope, loc, d, val, F, why) is not False
    except Exception as e:  # noqa: BLE001
        if why is not None:
            why["error"] = type(e).__name__
        return False


def _drive(scope, loc, d: dict, act: str, val) -> bool:
    """Set a control that is no form element (a switch made as a button, an ARIA slider, a rich editor in a frame of its
    own) the way a person does, and read back what the page itself shows. False: it does not hold the answer."""
    page = getattr(loc, "page", None)
    if d["widget"] == "switch":
        on = act == "choose" and val == 0
        if act != "choose" or val not in (0, 1):
            return False
        if (loc.get_attribute("aria-checked") == "true") != on:
            _safe_click(page, loc, timeout=6000)
            page.wait_for_timeout(150)
        ok = (loc.get_attribute("aria-checked") == "true") == on
        if ok:
            loc.evaluate("(e, v) => e.setAttribute('data-ajs-answered', v)", "yes" if on else "no")
        return ok
    if act != "fill":
        return False
    if d["widget"] == "editor_frame":
        frame = loc.element_handle(timeout=2000).content_frame()
        body = frame.locator("body").first
        body.click(timeout=4000)
        page.keyboard.press("Control+a")
        page.keyboard.insert_text(str(val))
        page.wait_for_timeout(150)
        actual = " ".join((body.inner_text(timeout=2000) or "").split())
        return bool(actual) and actual == " ".join(str(val).split())
    want = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*", str(val))

    def now() -> float:
        return float(loc.get_attribute("aria-valuenow", timeout=2000) or "nan")
    if not want or d.get("min") and float(want[1]) < float(d["min"]) or d.get("max") and float(want[1]) > float(d["max"]):
        return False
    goal, at = float(want[1]), now()
    loc.focus(timeout=2000)
    if at == goal:  # a slider that was never moved counts as unanswered on many pages: move it once and back
        for key in ("ArrowRight", "ArrowLeft") if not d.get("max") or goal < float(d["max"]) else ("ArrowLeft", "ArrowRight"):
            page.keyboard.press(key)
        at = now()
    for _ in range(400):
        if at == goal:
            return True
        page.keyboard.press("ArrowRight" if at < goal else "ArrowLeft")
        before, at = at, now()
        if at == before or (before < goal) != (at <= goal) and at != goal:  # it does not move, or steps over the answer
            return False
    return False


def _combobox_entry(scope, loc, d, val, F: dict, options: list, why: dict | None) -> bool:
    """A searchable list without an entry equal to the answer: take the one entry that is his fact, looked up with shorter
    words when needed; else the box stays empty and `why` gets every entry that was shown."""
    import json
    page, place = loc.page, intent(d) == "city" or bool(_PLACE_LABEL_RX.search(_field_name(d)))
    texts = [" ".join(o.inner_text().split()) for o in options]
    hidden = re.compile(r"^(?:no (?:results?|matches|options?|items?)\b|loading|searching)", re.I)
    known = F.get("_list_query", {}).get(norm(str(val)))
    seen = [t for t in texts if t and not hidden.match(t)]
    for query in ["", *([known] if known else []), *([] if len(seen) > 1 or not d.get("required") else _list_queries(val, place))]:
        if query:
            loc.fill(query, timeout=4000)
            for _ in range(int(SLOW_LIST_MS / 250)):
                page.wait_for_timeout(250)
                control = loc.get_attribute("aria-controls")
                options = _find_options(scope, loc, f'[id={json.dumps(control)}] [role=option]' if control else "[role=option]")
                if options:
                    page.wait_for_timeout(200)
                    options = _find_options(scope, loc, f'[id={json.dumps(control)}] [role=option]' if control else "[role=option]")
                    break
            texts = [" ".join(o.inner_text().split()) for o in options]
            for t in texts:
                if t and t not in seen and not hidden.match(t):
                    seen.append(t)
                    F.setdefault("_list_query", {})[norm(t)] = query
        hit = _own_entry(val, texts, F, place) if texts else None
        if hit is not None:
            had = _tags(loc, texts[hit])
            _safe_click(page, options[hit], timeout=3000)
            page.wait_for_timeout(200)
            actual = d["verified_text"] = _chosen_text(loc, d, texts[hit], had)
            return bool(actual.strip()) and norm(actual) in (norm(texts[hit]), norm(str(val)))
        if query and len(texts) > 1:
            break
    if seen and why is not None:
        why.update(reason="the site accepts only an entry of its own list", options=list(dict.fromkeys(seen))[:30])
    return False


# What a drawn list says it holds: the text of its trigger without the entries of a list that lives inside the trigger.
_TRIGGER_TEXT_JS = r"""e => { if (e.tagName === 'INPUT') return e.value;
  const t = n => n.nodeType === 3 ? n.nodeValue : n.nodeType !== 1 || n.matches('[role=listbox],[role=option],[role=menu],script,style') ? '' : [...n.childNodes].map(t).join(' ');
  return t(e).replace(/\s+/g, ' ').trim(); }"""


def _mouse_away(page) -> None:
    """Take the mouse off the form, as a person does after a choice: a menu that opens under the mouse closes again."""
    try:
        page.mouse.move(0, 0)
        page.wait_for_timeout(50)
    except Exception:  # noqa: BLE001 - an engine without a mouse has no such menu
        pass


def _apply_control(scope, d, act, val, F=None, why: dict | None = None) -> bool:
    """Fill one control and verify it. On failure `why` (when given) gets the control kind/role/tag, the action and the
    exception type, never the answer, so a live "could not fill required field" explains itself."""
    if why is not None:
        why.update(kind=d.get("kind", ""), role=d.get("role", ""), tag=d.get("tag", ""), act=act)
    loc = scope.locator(f'[data-ajs="{d["i"]}"]').first
    try:
        if d.get("widget") in ("switch", "aria_slider", "editor_frame"):
            return _drive(scope, loc, d, act, val)
        if act == "fill":
            if d.get("widget") == "chip_list":
                return _fill_chip_list(scope, loc, d, val, why=why)
            if d.get("widget") == "contenteditable":
                _safe_click(getattr(loc, "page", None), loc, timeout=4000)
                try:
                    loc.fill(str(val), timeout=4000)
                except Exception:  # noqa: BLE001 - some rich editors ignore fill(); use keyboard insert
                    loc.page.keyboard.press("Control+a")
                    loc.page.keyboard.press("Backspace")
                    loc.page.keyboard.insert_text(str(val))
                actual = (loc.inner_text(timeout=2000) or "").strip()
                return bool(actual) and norm(actual) == norm(str(val))
            if d.get("role") == "combobox":
                from career_apply_fields import PHONE_CODE_RX
                from locale_options import match_locale_option, search_terms
                phone_code = bool(PHONE_CODE_RX.search(norm(d.get("label"))))
                if intent(d) == "country" or phone_code:
                    # Searchable lists may render only the results of the current query.
                    # Try known translations and pick exactly one factual match.
                    import json
                    control = loc.get_attribute("aria-controls")
                    selector = f'[id={json.dumps(control)}] [role=option]' if control else '[role=option]'
                    _open_combobox(scope, loc, selector)
                    for query in search_terms(val, phone=phone_code):
                        loc.fill(query, timeout=6000)
                        loc.page.wait_for_timeout(600)
                        control = loc.get_attribute("aria-controls") or control
                        selector = f'[id={json.dumps(control)}] [role=option]' if control else '[role=option]'
                        visible = _find_options(scope, loc, selector)
                        if not visible:
                            _open_combobox(scope, loc, selector)
                            loc.page.wait_for_timeout(400)
                            visible = _find_options(scope, loc, selector)
                        choices = [{"text": o.inner_text()} for o in visible]
                        handled, index = match_locale_option(choices, val)
                        if not handled or index is None:
                            continue
                        _safe_click(getattr(loc, "page", None), visible[index], timeout=3000)
                        actual = d["verified_text"] = _combobox_value(loc)
                        return bool(actual.strip()) and match_locale_option([{"text": actual}], choices[index]["text"]) == (True, 0)
                    loc.fill("", timeout=3000)
                    return False
            if d.get("role") == "combobox":
                _open_combobox(scope, loc)
            loc.fill(str(val), timeout=6000)
            if d.get("role") == "combobox":
                import json as _json
                from career_apply_blanks import traffic_of
                loc.page.wait_for_timeout(600)
                control = loc.get_attribute("aria-controls")
                cb_sel = f'[id={_json.dumps(control)}] [role=option]' if control else '[role=option]'
                # Search both `scope` and document body portals for dynamic combobox menus.
                vis_opts = _find_options(scope, loc, cb_sel)
                listed = (loc.get_attribute("aria-autocomplete") or "").lower() in ("list", "both")
                for _ in range(int((SLOW_LIST_MS - 600) / 200) if listed else 0):  # a list the site fetches or draws late
                    if vis_opts or not listed and not (traffic_of(scope) and traffic_of(scope).busy()):
                        break
                    loc.page.wait_for_timeout(200)
                    control = loc.get_attribute("aria-controls") or control
                    cb_sel = f'[id={_json.dumps(control)}] [role=option]' if control else '[role=option]'
                    vis_opts = _find_options(scope, loc, cb_sel)
                if not vis_opts:
                    _open_combobox(scope, loc, cb_sel)
                    loc.page.wait_for_timeout(400)
                    control = loc.get_attribute("aria-controls") or control
                    cb_sel = f'[id={_json.dumps(control)}] [role=option]' if control else '[role=option]'
                    vis_opts = _find_options(scope, loc, cb_sel)
                if control and not vis_opts:
                    vis_opts = _find_options(scope, loc, '[role=option]')
                matches = [o for o in vis_opts if norm(o.inner_text()) == norm(val)]
                if not matches and (intent(d) == "city" or re.search(r"\b(?:city|location)\b", d.get("label") or "", re.I)):
                    # "Pune" typed, "Pune, Maharashtra, India" listed: take the first city pattern with exactly one hit.
                    from ats import kit
                    pats = kit.city_patterns(F) if F and F.get("city") else [f"^{re.escape(str(val))}\\b"] if str(val).strip() else []
                    visible = vis_opts
                    texts = [o.inner_text().strip() for o in visible]
                    for p in pats:
                        hits = [i for i, t in enumerate(texts) if re.search(p, t, re.I) and (not (F and F.get("city")) or _in_his_country(t, F))]
                        if hits:
                            if len(hits) != 1:
                                return False  # ambiguous: never guess
                            chosen = texts[hits[0]]
                            had = _tags(loc, chosen)
                            _safe_click(getattr(loc, "page", None), visible[hits[0]], timeout=3000)
                            actual = d["verified_text"] = _chosen_text(loc, d, chosen, had)
                            return bool(actual.strip()) and (norm(actual) in (norm(val), norm(chosen))
                                                             or any(re.search(p2, actual, re.I) for p2 in pats))
                    return _combobox_entry(scope, loc, d, val, F or {}, vis_opts, why)
                if len(matches) != 1:
                    return _combobox_entry(scope, loc, d, val, F or {}, vis_opts, why)
                picked = matches[0].inner_text()
                had = _tags(loc, picked)
                _safe_click(getattr(loc, "page", None), matches[0], timeout=3000)
            # The text this check reads is what later looks compare with. A second reading could be the site's own value already.
            actual = d["verified_text"] = _chosen_text(loc, d, picked, had) if d.get("role") == "combobox" else loc.input_value()
            if intent(d) == "phone" and actual.strip() and digits(actual) != digits(val):
                return _iti_phone_ok(loc, actual, val)
            matches_value = digits(actual) == digits(val) if intent(d) == "phone" else norm(actual) == norm(val)
            from career_apply_fields import SALARY_INTENTS
            val_s, act_s = str(val).strip(), actual.strip()
            if not matches_value and intent(d) in SALARY_INTENTS and re.fullmatch(r"[\d,\s]+(?:\.00?)?", val_s):
                # A salary box may group rupees (6,00,000) or append zero cents (6,00,000.00).
                val_digits = re.sub(r"\D", "", val_s.split(".", 1)[0])
                act_base = act_s.split(".", 1)[0]
                matches_value = (
                    bool(re.fullmatch(r"[\d,\s]+(?:\.00?)?", act_s))
                    and bool(val_digits)
                    and re.sub(r"\D", "", act_base) == val_digits
                )
            if not actual.strip() or not matches_value:
                return False
        elif act == "select":
            if d.get("widget") == "popup_list":
                import career_apply_popup
                _mouse_away(loc.page)  # a menu that is open only while the mouse is over it counts as one that was there before
                want = d["options"][val]["text"]
                if not career_apply_popup.choose(scope, loc, want):
                    return False
                _mouse_away(loc.page)
                return norm(want) in norm(loc.evaluate(_TRIGGER_TEXT_JS, timeout=2000))
            if d.get("multi") and d.get("tag") == "select":
                wanted = sorted(val if isinstance(val, list) else [val])
                loc.select_option(index=wanted, timeout=6000)
                loc.evaluate("(e, name) => { if (e.nextElementSibling) e.dispatchEvent(new Event(name, {bubbles: true})); }", CHOSEN_EVENT, timeout=2000)
                return sorted(loc.evaluate("e => [...e.selectedOptions].map(o => o.index)", timeout=2000)) == wanted
            if d.get("role") == "listbox" and loc.evaluate("e => e.tagName") != "SELECT":
                return _pick_listbox(loc, d["options"][val]["text"])
            loc.select_option(index=val, timeout=6000)
            loc.evaluate("(e, name) => { if (e.nextElementSibling) e.dispatchEvent(new Event(name, {bubbles: true})); }", CHOSEN_EVENT, timeout=2000)
            if loc.input_value() != str(d["options"][val].get("value", "")):
                return False
        elif act == "choose":  # radio group
            target = scope.locator(f'[data-ajs="{d["options"][val]["i"]}"]').first
            if d.get("widget") == "yesno_buttons":
                _safe_click(getattr(loc, "page", None), target, timeout=6000)
                loc.page.wait_for_timeout(150)
                from ats import onepage
                return onepage._is_yesno_selected(target)
            if target.get_attribute("role") == "radio" and target.evaluate("e => e.tagName") != "INPUT":
                _safe_click(getattr(loc, "page", None), target, timeout=6000)
                return target.get_attribute("aria-checked") == "true"
            return _set_native_checked(scope, target, True, why)
        elif act in ("check", "uncheck"):
            checked = act == "check"
            if loc.get_attribute("role") == "checkbox" and loc.evaluate("e => e.tagName") != "INPUT":
                if (loc.get_attribute("aria-checked") == "true") != checked:
                    _safe_click(getattr(loc, "page", None), loc, timeout=6000)
                ok = (loc.get_attribute("aria-checked") == "true") == checked
            else:
                ok = _set_native_checked(scope, loc, checked, why)
            if ok:
                try:
                    loc.evaluate("(e, v) => e.setAttribute('data-ajs-answered', v)", "yes" if checked else "no")
                except Exception:  # noqa: BLE001
                    pass
            return ok
        elif act == "upload":
            import career_apply_upload
            return career_apply_upload.attach(scope, d, val, why)
        return True
    except Exception as e:  # noqa: BLE001
        if why is not None:
            why["error"] = type(e).__name__
        return False


NAUKRI_APPLIED_JS = r"""() => {
  // B50 review: an 'Applied' on another job's card (similar / recommended jobs, job tuples) is not this job.
  const other = e => !!e.closest('[class*="similar" i],[class*="recommend" i],[class*="tuple" i],[class*="simjob" i],' +
                                 '[class*="other-jobs" i],[class*="more-jobs" i],aside');
  const vis = e => !!(e && (e.offsetWidth || e.offsetHeight || e.getClientRects().length)) && !other(e);
  if ([...document.querySelectorAll('#already-applied,[class*="already-applied"]')].some(vis)) return true;
  return [...document.querySelectorAll('button,[role=button]')].some(b => vis(b) && /^\s*applied\s*$/i.test(b.innerText || ''));
}"""


def _naukri_posting_shows_applied(page, job: dict, res: dict) -> bool:
    """B50 (Infosys on Naukri, 26 Dec 2026): after an uncertain end (no toast, or the page navigated away), open the
    posting ONCE, read-only, and look for Naukri's own 'Applied' button. Never clicks; a miss leaves Check if sent."""
    if res.get("posting_rechecked"):
        return False
    res["posting_rechecked"] = True
    url = str(job.get("url") or "")
    if not url or _navigation_url_refusal(url) or (ROOT / "data" / "STOP").exists():
        return False
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT_MS)
        page.wait_for_timeout(1500)
        shown = bool(page.evaluate(NAUKRI_APPLIED_JS))
    except Exception:  # noqa: BLE001 - a failed look proves nothing either way
        return False
    if shown:
        res.update(status="applied", reason="the Naukri posting now shows Applied", submission_confirmed=True,
                   evidence="Naukri posting shows Applied", confirmation_url=page.url, reason_code="",
                   network_error=None)
    return shown


_REQUIRED_EXTRA_DOC_JS = r"""() => {
  const isVis = e => {
    if (!e) return false;
    const r = e.getBoundingClientRect();
    if (!r.width || !r.height) return false;
    const cs = getComputedStyle(e);
    return cs.display !== 'none' && cs.visibility !== 'hidden';
  };
  const labelRx = /(?:additional|supporting|other|extra|required)\s+documents?/i;
  const btnRx = /^(?:add|upload|attach)\s+(?:an?\s+)?(?:attachment|document|file)s?\b/i;
  const out = [];
  for (const el of document.querySelectorAll('label,h1,h2,h3,h4,legend,span,div,p')) {
    if (!isVis(el) || el.children.length > 4) continue;
    // Skip container wrappers whose inner label/heading already holds the field title.
    if (el.tagName === 'DIV' && el.querySelector('button,[role=button],label,h1,h2,h3,h4,legend')) continue;
    const t = (el.innerText || '').replace(/\s+/g, ' ').trim();
    if (!t || t.length > 80 || !labelRx.test(t) || !/\*/.test(t)) continue;
    const box = el.closest('div,section,fieldset') || el.parentElement;
    if (!box) continue;
    // Skip only when a file input inside this widget already holds a file, or a real filename is displayed.
    const hasInputFile = [...box.querySelectorAll('input[type=file]')].some(f => f.files && f.files.length > 0);
    if (hasInputFile) continue;
    const hasAttached = [...box.querySelectorAll('span,div,a,li')].some(n => isVis(n) && /\b[A-Za-z0-9_-]{2,}\.(?:pdf|docx?|png|jpe?g)\b/i.test(n.innerText || ''));
    if (hasAttached) continue;
    const hasBtn = [...box.querySelectorAll('button,[role=button],a,label')].some(b => isVis(b) && btnRx.test((b.innerText || '').replace(/\s+/g, ' ').trim()));
    if (hasBtn && !out.includes(t)) out.push(t);
  }
  return out.slice(0, 4);
}"""


def _required_extra_documents(scope) -> list[str]:
    """Detect visible required non-<input type=file> extra attachment controls (e.g. Keka Additional Documents *)."""
    try:
        hits = scope.evaluate(_REQUIRED_EXTRA_DOC_JS)
        return [str(x).strip()[:80] for x in (hits or []) if str(x).strip()]
    except Exception:  # noqa: BLE001
        return []


def _record_unfilled_questions(descs: list[dict], job: dict) -> None:
    """Record unfilled non-file/non-marketing controls blocking a disabled Submit in form_qa so users answer once."""
    try:
        import form_qa
        for d in descs or []:
            kind = d.get("kind")
            empty = ((kind in ("text", "textarea", "select") and not str(d.get("value") or "").strip())
                     or (kind in ("checkbox", "radio") and not d.get("checked")))
            if not empty or kind == "file":
                continue
            it = intent(d)
            if it in ("marketing", "captcha", "middle"):
                continue
            lbl = (d.get("label") or d.get("name") or "").strip()
            if not lbl:
                continue
            opts = [o.get("text", "") for o in d.get("options") or [] if not o.get("placeholder")]
            form_qa.record_unanswered(
                lbl,
                opts,
                job.get("company", ""),
                group=(d.get("group") or "").strip(),
                location=job.get("location", ""),
                job_url=job.get("url", ""),
                job_id=job.get("id"),
                job_title=job.get("title", ""),
            )
    except Exception:  # noqa: BLE001 - QA recording must never break apply outcomes
        pass


def _field_empty(d: dict) -> bool:
    kind = d.get("kind")
    return bool((kind in ("text", "textarea", "select") and not str(d.get("value") or "").strip())
                or (kind in ("checkbox", "radio") and not d.get("checked")))


def _missing_fields(descs: list[dict]) -> list[dict]:
    """The questions that stopped a form, kept with the task (never an answer): selected_apply.requeue_answered_jobs
    retries the job once saved answers cover all of them. [] when a file is missing: no saved answer supplies one."""
    if any(d.get("kind") == "file" or intent(d) == "captcha" for d in descs):
        return []
    return [{"label": str(d.get("label") or d.get("name") or "")[:300], "kind": d.get("kind") or "text",
             "group": str(d.get("group") or "")[:300],
             "options": [str(o.get("text") or "")[:120] for o in d.get("options") or [] if not o.get("placeholder")][:60]}
            for d in descs][:30]


def _unfilled_labels(descs: list[dict], limit: int = 8) -> list[str]:
    """B50: the controls a disabled Submit may be waiting for (empty boxes, unticked boxes, no file), by label only."""
    out = []
    for d in descs or []:
        kind = d.get("kind")
        empty = ((kind in ("text", "textarea", "select") and not str(d.get("value") or "").strip())
                 or (kind in ("checkbox", "radio") and not d.get("checked"))
                 or (kind == "file" and not d.get("uploaded")))
        name = _field_name(d) if empty else ""
        if name and name not in out:
            out.append(name)
    return out[:limit]


# The visible text; what a web component draws is not part of its page's innerText.
_TEXT_JS = """() => { const parts = [document.body ? document.body.innerText : ''];
  const walk = (root, deep) => { for (const e of root.querySelectorAll('*')) if (e.shadowRoot) {
    if (e.getClientRects().length || getComputedStyle(e).display === 'contents') for (const c of e.shadowRoot.children) if (c.innerText && !c.matches('style,script,template')) parts.push(c.innerText);
    if (deep < 5) walk(e.shadowRoot, deep + 1); } };
  if (document.body) walk(document.body, 0);
  return parts.join('\\n'); }"""


def _body_text(page) -> str:
    try:
        return "\n".join(sc.evaluate(_TEXT_JS) for sc in _scopes(page))
    except Exception:  # noqa: BLE001
        return ""


def _salary_context_text(page) -> str:
    """Visible page text for salary currency checks, excluding unselected <select>/listbox options."""
    try:
        return "\n".join(sc.evaluate(SALARY_CONTEXT_JS) for sc in _scopes(page))
    except Exception:  # noqa: BLE001
        return _body_text(page)


def _stop_for_answers(res: dict, fields: list[dict], job: dict, reason: str, code: str) -> dict:
    """Nothing was sent; these named fields need the owner's answer. The job is retried when they are answered."""
    names = list(dict.fromkeys(_field_name(d) or d.get("kind") or "field" for d in fields))
    _record_unfilled_questions(fields, job)
    res["missing_fields"] = _missing_fields(fields)
    res["field_failures"] += [n[:120] for n in names if n[:120] not in res["field_failures"]]
    res.update(status="unresolved", reason_code=code, submission_attempted=False,
               missing_questions=list(dict.fromkeys(str(d.get("label") or "").split(" | ")[0].strip()[:300] or _field_name(d) for d in fields))[:12],
               reason=reason + "; ".join(n[:80] for n in names[:6]) + ". Nothing was sent.")
    return res


def _last_look(page, scope, platform: str, form_state) -> tuple[list[dict], list[dict]] | None:
    """(unanswered required controls, controls nobody here can operate) right before Submit. None: the form could not be
    read twice, so nobody knows whether it is complete, and it is not sent."""
    import career_apply_blanks as blanks
    for again in (False, True):
        try:
            return _blank_fields(scope, platform, form_state, strict=True), blanks.standing(scope, strict=True) if platform == "career" else []
        except Exception:  # noqa: BLE001 - reported without page text by career_apply_blanks._skip
            if not again:
                page.wait_for_timeout(700)
    return None


# A number that is never stored (a government id) must not stay in a picture of the filled form either.
_HIDE_NUMBERS_JS = """([values, on]) => { for (const e of document.querySelectorAll('input,textarea')) {
  if (on && values.includes(e.value)) { e.dataset.nrCover = e.style.webkitTextSecurity || ''; e.style.webkitTextSecurity = 'disc'; }
  else if (!on && 'nrCover' in e.dataset) { e.style.webkitTextSecurity = e.dataset.nrCover; delete e.dataset.nrCover; } } }"""


def _picture(page, path, F: dict) -> None:
    """A picture of the whole page as evidence for the owner, with the numbers of _only_here covered."""
    values = [v for v in map(str, (F.get("_only_here") or {}).values()) if len(v) > 3]
    frames = list(page.frames) if values else []
    try:
        for frame in frames:
            frame.evaluate(_HIDE_NUMBERS_JS, [values, True])  # an error here means no picture
        page.screenshot(path=str(path), full_page=True)
    finally:
        for frame in frames:
            try:
                frame.evaluate(_HIDE_NUMBERS_JS, [values, False])
            except Exception:  # noqa: BLE001 - the frame is gone, and its picture with it
                pass


def _blank_fields(scope, platform: str, form_state=None, strict: bool = False) -> list[dict]:
    """Every visible required control that holds no value on the live page right now (career_apply_blanks.gaps), plus the
    required choices only UNANSWERED_REQUIRED_JS sees. LinkedIn and Naukri choose the resume in a step of their own."""
    import career_apply_blanks as blanks
    out = blanks.gaps(scope, files=platform == "career", uploads=getattr(form_state, "uploads", None), strict=strict)
    known = {norm(re.sub(r"[*:\u2731]", "", blanks.name(d))) for d in out} | {norm(re.sub(r"[*:\u2731]", "", str(d.get("group") or ""))) for d in out}
    try:
        choices = _of_this_form(scope, UNANSWERED_REQUIRED_JS)
    except Exception:  # noqa: BLE001
        if strict:
            raise
        choices = []
    return out + [{"kind": "radio", "label": label, "required": True, "options": []} for label in choices
                  if norm(re.sub(r"[*:\u2731]", "", label)) not in known]


def _stop_for_controls(res: dict, fields: list[dict], job: dict) -> dict:
    """Required controls the bot cannot operate: no answer helps, so nothing is asked and nothing is pressed."""
    names = list(dict.fromkeys(_field_name(d) for d in fields if _field_name(d)))
    inside = [str(x) for d in fields if d.get("widget") == "closed_section" for x in d.get("inside") or []]
    res["field_failures"] += [n for n in names if n not in res["field_failures"]]
    res.update(status="unresolved", reason_code="unsupported_control", missing_questions=(names + inside)[:12],
               reason="could not fill required field " + "; ".join(n[:120] for n in names[:5]) + (f" ({'; '.join(x[:60] for x in inside[:4])})" if inside else "")
               + ": the bot cannot operate this kind of control. It did not press the button. Open the form and complete it yourself.")
    return res


def _refresh_answers(F: dict, job: dict) -> None:
    """Answers saved since the form was opened (a late reply on the phone, another job) join the ones it started with."""
    try:
        import core
        import form_qa
        read_at = core.now_iso()
        where = {"aliases": form_qa.greenhouse_company_aliases(job), "location": job.get("location", "")}
        F.setdefault("qa", {}).update(form_qa.answers(job.get("company", ""), **where))
        F.setdefault("qa_context", {}).update(form_qa.answer_contexts(job.get("company", ""), **where))
        F["_answers_read_at"] = read_at  # selected_apply.stamp_answers: an answer saved after this was not used here
    except Exception as e:  # noqa: BLE001 - the form goes on with the answers it has
        print(f"saved answers not reread: {type(e).__name__}", flush=True)


def _read_foreign_labels(descs: list, job: dict) -> None:
    """Translate all questions of this page that no local rule can read in one request, before they are decided one by
    one. Each question is translated once and kept; without the model they are asked as written."""
    try:
        import form_qa
        labels = [(d.get("label"), job.get("company", "")) for d in descs
                  if d.get("kind") in ("text", "textarea", "radio", "select", "tel") and _field_empty(d)]
        form_qa.translate_saved_questions(labels)
    except Exception as e:  # noqa: BLE001 - optional
        print(f"page questions not translated: {type(e).__name__}", flush=True)


def _answered_now(d: dict, F: dict, job: dict) -> bool:
    act, _, note = decide(dict(d, required=True), F, job)
    return act not in ("unresolved", "skip") or act == "skip" and note == "prefilled"  # the box already holds the answer


def _open_questions(scope, F: dict, job: dict, ask, taken: list[str]) -> list[dict]:
    """The other required questions on this page that nothing answers yet, to be asked together with the ATS widgets'."""
    names = {norm(re.sub(r"[*:\u2731]", "", t)) for t in taken}
    out = []
    for d in _collect(scope):
        label = norm(re.sub(r"[*:\u2731]", "", str(d.get("label") or "").split("|")[0]))
        if (not d.get("required") or not _field_empty(d) or d.get("kind") == "file" or not label or label in names
                or intent(d) in ("captcha", "marketing") or d.get("widget") == "popup_list" and not d.get("options")):
            continue
        if decide(d, F, job, ask)[0] == "unresolved":
            out.append(d)
    _probe_combobox_options(scope, out)
    return out


def _probe_combobox_options(scope, descs: list) -> None:
    """For required unresolved role=combobox inputs with no captured options, open briefly to read visible choices."""
    import json as _json
    for d in descs:
        if d.get("role") != "combobox" or d.get("options") or not d.get("required") or not d.get("i"):
            continue
        loc = scope.locator(f'[data-ajs="{d["i"]}"]').first
        marked_pre = False
        try:
            scope.evaluate("""() => {
              document.querySelectorAll('[role=listbox]').forEach(lb => {
                const r = lb.getBoundingClientRect();
                const cs = getComputedStyle(lb);
                if ((r.width || r.height) && cs.display !== 'none' && cs.visibility !== 'hidden') {
                  lb.setAttribute('data-ajs-pre-lb', '1');
                }
              });
            }""")
            marked_pre = True
            _safe_click(getattr(loc, "page", None), loc, timeout=2000)
            loc.page.wait_for_timeout(300)
            ctrl_ids = (loc.get_attribute("aria-controls", timeout=1000) or "").split()
            expanded = (loc.get_attribute("aria-expanded", timeout=1000) or "").lower() == "true"
            if ctrl_ids:
                sel = ", ".join(f"[id={_json.dumps(cid)}] [role=option]" for cid in ctrl_ids)
                lb_sel = ", ".join(
                    f"[id={_json.dumps(cid)}][role=listbox]:not([data-ajs-pre-lb]), "
                    f"[id={_json.dumps(cid)}] [role=listbox]:not([data-ajs-pre-lb])"
                    for cid in ctrl_ids
                )
            else:
                sel = "[role=listbox]:not([data-ajs-pre-lb]) [role=option]"
                lb_sel = "[role=listbox]:not([data-ajs-pre-lb])"
            lb_opened = False
            try:
                lb_opened = any(lb.is_visible(timeout=300) for lb in scope.locator(lb_sel).all())
            except Exception:  # noqa: BLE001
                lb_opened = False
            opts = []
            seen = set()
            truncated = False
            for o in scope.locator(sel).all():
                try:
                    if not o.is_visible(timeout=500):
                        continue
                    t = " ".join((o.inner_text(timeout=500) or "").split()).strip()
                except Exception:  # noqa: BLE001
                    continue
                if t and t.casefold() not in seen:
                    if len(opts) >= 50:
                        truncated = True
                        break
                    seen.add(t.casefold())
                    opts.append({"text": t, "value": t, "placeholder": False})
            if expanded or lb_opened:
                try:
                    loc.press("Escape", timeout=1000)
                except Exception:  # noqa: BLE001
                    pass
            # Only attach options when the complete list was captured; truncated lists would block valid replies.
            if opts and not truncated:
                d["options"] = opts
        except Exception:  # noqa: BLE001 - never fail form scan when probing optional UI choices
            continue
        finally:
            if marked_pre:
                try:
                    scope.evaluate("() => document.querySelectorAll('[data-ajs-pre-lb]').forEach(e => e.removeAttribute('data-ajs-pre-lb'))")
                except Exception:  # noqa: BLE001
                    pass


def _new_text(before: str, after: str) -> str:
    seen = {ln.strip() for ln in before.splitlines()}
    return "\n".join(ln.strip() for ln in after.splitlines() if ln.strip() and ln.strip() not in seen)


_PAGE_TITLES_JS = r"""() => {
  const out = [...document.querySelectorAll('h1,[itemprop=title]')].filter(e => e.offsetWidth || e.offsetHeight).map(e => e.innerText);
  out.push(document.querySelector('meta[property="og:title"]')?.content || '');
  const walk = o => { if (Array.isArray(o)) o.forEach(walk); else if (o && typeof o === 'object') {
    if (String(o['@type'] || '') === 'JobPosting') out.push(String(o.title || '')); if (o['@graph']) walk(o['@graph']); } };
  for (const n of document.querySelectorAll('script[type="application/ld+json"]')) { try { walk(JSON.parse(n.textContent)); } catch (_) {} }
  return {names: out.map(t => (t || '').replace(/\s+/g, ' ').trim()).filter(t => t && t.length < 250).slice(0, 12), doc: document.title || ''};
}"""
_GENDER_MARK_RX = re.compile(r"\(\s*(?:all genders|gn|[mwfdhxi*](?:\s*[/|,*]\s*[mwfdhxi*])+)\s*\)|(?<!\w)[mwfdhx](?:\s*[/|]\s*[mwfdhx]){1,3}(?!\w)", re.I)
_TITLE_SEP_RX = re.compile(r"\s+(?:-|–|—|\||@|::)\s+|\s*,\s+")


def _title_key(title) -> str:
    return " ".join(re.sub(r"[^\w+#.]+", " ", _GENDER_MARK_RX.sub(" ", str(title or "").casefold())).split())


def _title_keys(job) -> set[str]:
    """The exact title, also without a trailing part that only repeats the job's own location or company."""
    title = str(job.get("title") or "")
    parts = _TITLE_SEP_RX.split(title)
    known = set(_title_key(f"{job.get('location') or ''} {job.get('company') or ''} remote hybrid onsite india").split())
    while len(parts) > 1 and set(_title_key(parts[-1]).split()) <= known:
        parts.pop()
    return {k for k in (_title_key(title), _title_key(" ".join(parts))) if k}


def _page_titles(scope) -> tuple[list[str], str]:
    try:
        found = scope.evaluate(_PAGE_TITLES_JS)
        return [str(t) for t in found["names"]], str(found["doc"])
    except Exception:  # noqa: BLE001
        return [], ""


def _exact_title(scope, job) -> bool:
    """A page heading, og:title or JobPosting markup names exactly this job."""
    want = _title_keys(job)
    names, doc = _page_titles(scope)
    return any(_title_key(n) in want for n in names) or any(_title_key(p) in want for p in re.split(r"\s+(?:-|–|—|\||@|::)\s+", doc))


def _mentions_title(page, job, body: str, wait_ms: int = 0) -> bool:
    """title_matches on the visible text, else an exact title in the page's own identity; waits for a late render."""
    end = time.monotonic() + wait_ms / 1000
    while True:
        if title_matches(job.get("title", ""), body) or _exact_title(page, job):
            return True
        if time.monotonic() >= end or not callable(getattr(page, "wait_for_timeout", None)):
            return False
        page.wait_for_timeout(500)
        body = _blockers(page)["body"]


def _wait_render(page, title: str, ms: int = 10000) -> None:
    """Single-page apps (Workday, Oracle, SuccessFactors) show a shell first and render the job a few seconds later."""
    wait = getattr(page, "wait_for_timeout", None)
    if not callable(wait):
        return
    end = time.time() + ms / 1000
    while time.time() < end:
        body = _blockers(page)["body"]
        if _states_match(CLOSED_RX, body) or _find_form(page)[0] is not None or _apply_candidates(page):
            return
        if _blocked(page, {}):
            return
        wait(800)


def _report_stage(job: dict | None, stage: str) -> None:
    if job is None:
        return
    cb = job.get("_emit_stage")
    if callable(cb):
        cb(stage)
    else:
        job["_last_stage"] = stage


def _published_by_preflight(page, res: dict) -> bool:
    """The exact Ashby/Workday posting id in the URL is published, so a title the body does not repeat is not a mismatch."""
    if res.get("ats") not in ("ashby", "workday"):
        return False
    import ats_preflight
    try:
        return ats_preflight.check(page.url).get("state") == "published"
    except Exception:  # noqa: BLE001 - preflight is advisory; fall back to the title stop
        return False


_SIGNED_IN_RX = re.compile(r"\b(?:sign|log)[ -]?out\b|\bmy (?:applications|account|profile|candidate home)\b|\babmelden\b|\bmeine bewerbungen\b|se déconnecter|"
                           r"mes candidatures|cerrar sesión|mis (?:postulaciones|solicitudes|candidaturas)|\buitloggen\b|minhas candidaturas", re.I)


def _known_here(page, job: dict, traffic, urls) -> bool:
    """Could one of the sites this press reached know who the visitor is? Only then can one press be a whole application.
    Any doubt counts as yes: a cookie from before this attempt, a stored account or sign-in, a page that shows one."""
    import site_accounts
    before = job.get("_known_sites")
    if before is None:
        return True
    try:
        asked = {*urls, *(r.url for r in (traffic.log if traffic is not None else ()) if r.method not in ("GET", "HEAD", "OPTIONS"))}
        for url in asked:
            host = (urlparse(url).hostname or "").lower()
            key = site_accounts.account_key(url, host)
            if (_registrable_domain(host) or host) in before or site_accounts.get(key) or site_accounts.pending(key) \
                    or site_accounts.owner_managed(url) or site_accounts.signed_in(url):
                return True
        return _known_by_page(page, urls) or bool(_SIGNED_IN_RX.search(_body_text(page)))
    except Exception:  # noqa: BLE001 - an unreadable store or page: assume he is known
        return True


# Which entries of the site's own storage know the visitor. Read before the first page of this attempt could write one.
_STORED_JS = r"""() => { try { if (sessionStorage.getItem('__ajsKnown') !== null) return;
  const rx = /token|session|auth|jwt|user|candidate|applicant|member|profile|account|login/i, anon = /anon|analytic|amplitude|mixpanel|segment|_ga|visitor|csrf|consent/i;
  const hit = Object.keys(localStorage).some(k => rx.test(k) && !anon.test(k) && String(localStorage.getItem(k) || '').length > 3 && !/^(?:null|false|undefined|\{\}|\[\])$/.test(localStorage.getItem(k)));
  sessionStorage.setItem('__ajsKnown', hit ? '1' : '0'); } catch (_) {} }"""
# A link that carries the visitor's own key: he is known without a cookie.
_PERSONAL_LINK_RX = re.compile(r"[?&](?:candidate|applicant|user|member|person|profile|contact|recipient|invite|invitation|(?:auth|access|login)?[_-]?token|auth|jwt|sso|e-?mail|uid)(?:[_-]?(?:id|key|token|hash))?=[^&#]{4,}", re.I)


def _known_by_page(page, urls) -> bool:
    if any(_PERSONAL_LINK_RX.search(str(u or "")) for u in urls):
        return True
    try:
        return any(f.evaluate("() => { try { return sessionStorage.getItem('__ajsKnown') === '1'; } catch (_) { return false; } }") is True
                   for f in page.frames if f.url.startswith("http") and _same_application_origin(page.url, f.url))
    except Exception:  # noqa: BLE001
        return False


def _press_proof(page, before: str, traffic, known: bool) -> str:
    """Why this press of Apply sent no application: "anonymous" (nobody is known here and nothing was typed), "silent" (no
    request that could be one left the browser), "" = not proven. A text that sounds like a receipt always wins."""
    tabs = [page, *(p for p in (traffic.ctx.pages if traffic is not None else ()) if p is not page and p not in traffic.before)]
    if any(_may_be_sent(before, _body_text(p)) for p in tabs):
        return ""
    if not known and (traffic is None or not traffic.asks_to_apply(sockets=False)):
        return "anonymous"  # a request that itself says "apply" is no proof: the site may know him in a way not seen here
    return "silent" if traffic is not None and traffic.silent() else ""


_MARK_MENUS_JS = r"""() => { document.querySelectorAll('[data-ajs-menu]').forEach(e => e.removeAttribute('data-ajs-menu'));
  document.querySelectorAll('[role=menu],[role=listbox],[class*=dropdown-menu i],[class*=dropdown-content i],[popover]').forEach(e => {
    if (!(e.offsetWidth || e.offsetHeight)) e.setAttribute('data-ajs-menu', 'closed'); }); }"""
_MENU_OPENED_JS = r"""() => { let n = 0; document.querySelectorAll('[data-ajs-menu=closed]').forEach(e => {
    if ((e.offsetWidth || e.offsetHeight) && getComputedStyle(e).visibility !== 'hidden') { e.setAttribute('data-ajs-menu', 'open'); n++; } }); return n; }"""


def _apply_menu(page, job, button, before: str, traffic) -> bool:
    """Press a control that was marked as a menu button. True = it only opened its menu: a menu that was hidden is visible,
    the address is the same, nothing but reading left the browser, and no text sounds like a receipt."""
    url = page.url
    try:
        page.evaluate(_MARK_MENUS_JS)
        _click_button(page, button)
    except Exception:  # noqa: BLE001 - the press may still have gone out: judged like every other
        return False
    for _ in range(8):
        page.wait_for_timeout(150)
        if page.evaluate(_MENU_OPENED_JS):
            break
    else:
        return False
    page.wait_for_timeout(400)
    return page.url == url and traffic is not None and traffic.silent(reads=True) and not _may_be_sent(before, _body_text(page))


_ADDRESS_KEYS_RX = re.compile(r'\\?"(?:apply|application|externalApply|jobApply)_?-?(?:url|link)\\?"\s*:\s*\\?"((?:[^"\\]|\\[^"]){8,1500}?)\\?"', re.I)


def _declared_apply_url(page, job: dict) -> str:
    """The employer portal's address this page's own data declares for exactly this job, proven like a link from a job
    board; "" otherwise. The data block that holds it must carry the job number of the page's own address."""
    import career_resolve
    numbers = {p.casefold() for p in re.split(r"[/?&=]", urlparse(page.url).path) if re.search(r"\d{3,}", p) and re.fullmatch(r"[\w-]{3,30}", p)}
    if not numbers or not _exact_title(page, job) or not _employer_own_domain(page.url, str(job.get("company") or "")):
        return ""
    try:
        blocks = page.evaluate("() => [...document.querySelectorAll('script:not([src])')].map(s => (s.textContent || '').slice(0, 2000000)).filter(t => /apply/i.test(t)).slice(0, 60)")
    except Exception:  # noqa: BLE001
        return ""
    found = set()
    for text in blocks:
        for m in _ADDRESS_KEYS_RX.finditer(text):
            start = end = m.start()
            depth = 0
            while start > 0 and depth <= 0:  # the innermost {...} around the address
                start -= 1
                depth += {"{": 1, "}": -1}.get(text[start], 0)
            depth, end = 1, m.end()
            while end < len(text) and depth:
                depth += {"{": 1, "}": -1}.get(text[end], 0)
                end += 1
            values = {v.casefold() for v in re.findall(r'\\?"\s*:\s*\\?"?([\w-]{3,30})\\?"?', text[start:end])}
            try:
                url = _json_unescape(m[1])
            except ValueError:
                continue
            if values & numbers:
                found.add(APPLY_PATH_SUFFIX_RX.sub("", url.split("#", 1)[0]))
    return career_resolve.verify_explicit_route(job, found.pop()) if len(found) == 1 else ""


def _published_entry(page, job: dict, res: dict) -> tuple[str, str]:
    """A posting page without any Apply control: ("closed", "") when the portal's public answer says that this job takes no
    application any more, ("", address) when a proven address leads on, else ("", "")."""
    import career_resolve
    if res.get("ats") == "workday":
        state = career_resolve.workday_open(page.url, str(job.get("title") or ""))
        u = urlparse(page.url)
        target = u._replace(path=re.sub(r"/apply/?$", "", u.path.rstrip("/")) + "/apply/applyManually", query="", fragment="").geturl()
        if state is False:
            return "closed", ""
        return "", target if state and not u.path.endswith("/applyManually") and _workday_manual_link(page.url.split("?")[0].split("#")[0], target) else ""
    return "", "" if res.get("ats") else _declared_apply_url(page, job)


# Two more ways to say "closed". They also stand as a spare text in the source of open jobs, so they count only when they are
# visible and the page offers no Apply.
_CLOSED_TOO_RX = re.compile(r"\b(?:job|position|role|posting|vacancy|opening|opportunity)\b[^.\n]{0,60}?(?:\b(?:is|are) not|\b(?:is|are)n['\u2019]t|['\u2019]s not) (?:currently )?available(?: any ?more| any longer)?\s*(?:[.!]|$)", re.I | re.M)


def _states_match(rx, body: str):
    for line in (body or "").splitlines():
        if line.strip() and (m := _states_a_fact(rx, line)):
            return m
    return None


def _closed(page, body: str) -> bool:
    return bool((_states_match(CLOSED_RX, body) or _CLOSED_TOO_RX.search(body)) and _find_form(page)[0] is None and not _apply_candidates(page))


def _press_took(page, press: dict) -> bool:
    """The site knows the visitor, and it took a request of this press that is not explained by opening or saving something."""
    import career_apply_blanks as blanks
    traffic = blanks.traffic_of(page)
    return bool(press.get("known") and traffic is not None and traffic.took_something())


def _reset_login_attempt(page, platform: str, res: dict, before_apply: str, press: dict | None = None) -> None:
    """Clicking Apply on a generic career page can redirect straight to a login/sign-up wall (nothing filled or sent).
    Clear submission_attempted so apply_one runs account_step instead of reporting form_unconfirmed."""
    if press and res["submission_attempted"] and _press_took(page, press):
        res.update(status="unconfirmed", reason_code="apply_unclear", reason="The site took a request of the Apply button and then asked to sign in. Check with the employer.")
        return
    if (platform == "career" and res.get("status") == "login"
            and not res.get("filled") and not res.get("steps")
            and not _may_be_sent(before_apply, _body_text(page))):
        res["submission_attempted"] = False


def _reach_form(ctx, page, job: dict, res: dict, check_title: bool = True, drawer=None, on_stage=None):
    """Open the application form from where `page` is. -> (page, scope, descs); scope None = res says why.
    drawer(page, before) -> naukri_questions.answer_drawer result: answers Naukri's question drawer after its Apply."""
    mark = on_stage or (lambda stage: _report_stage(job, stage))
    press: dict = {}
    try:
        page, scope, descs = _open_form(ctx, page, job, res, check_title, drawer, mark, press)
    except BaseException:  # the job's time limit, or a page that broke: a request that left after the press was judged still counts
        import career_apply_blanks as blanks
        traffic = blanks.traffic_of(page) if press.get("proof") and not res["submission_attempted"] and not res.get("dry_run") else None
        if traffic is not None and (traffic.asks_to_apply(sockets=False) or press["proof"] == "silent" and not traffic.silent()):
            res["submission_attempted"] = True
            with suppress(Exception):  # the first error is the one to report
                mark("apply_click")
        raise
    _settle_press(page, res, scope, press)
    return page, scope, descs


def _await_embed(page, res: dict, until: float, targets, pressed: bool = False, reload: bool = False) -> tuple:
    """A form of an applicant system that the page announces and that has not drawn yet: wait for it until `until`. reload:
    nothing was pressed so far, so the page may be opened once more when its loader failed. -> (scope, descs, "strong" when
    the form is still announced and missing at the end, "failed" when the second look at the page failed: res says how)"""
    import career_apply_blanks as blanks
    import form_embeds
    sign, quiet = form_embeds.announced(page, targets, pressed), 0
    if sign:
        with suppress(Exception):  # many pages start their scripts, or draw a box, only when somebody moves or scrolls to it
            page.mouse.move(200, 300)
            page.evaluate("ids => { const e = ids.map(i => document.getElementById(i)).find(Boolean) || [...document.querySelectorAll('script[type*=\"-\"]')].map(s => s.parentElement).find(Boolean); if (e) e.scrollIntoView({block: 'center'}); }", list(targets))
    while sign:
        scope, descs = _find_form(page)
        if scope is not None:
            return scope, descs, ""
        if _blockers(page)["challenge"]:
            return None, [], "challenge"
        if time.monotonic() >= until:
            break
        if reload and until - time.monotonic() > 5.0 and form_embeds.loader_failed(page, blanks.traffic_of(page)):
            reload = False
            res["form_reloads"] = 1
            if not _navigate_initial(page, page.url, res):
                return None, [], "failed"
            settle(page)
            _dismiss_cookies(page)
        page.wait_for_timeout(500)
        sign = form_embeds.announced(page, targets, pressed)
        quiet = 0 if sign else quiet + 1
        if not sign and quiet < 5:
            sign = "weak"  # the mark went away: the form takes its place in a moment
    scope, descs = _find_form(page)
    return scope, descs, "strong" if scope is None and not quiet and sign == "strong" else ""


def _goes_on(page, platform: str, res: dict, traffic) -> bool:
    """The page behind an Apply link has a next step (a form, another Apply, a sign-in, a human check), or it says that there
    is none (closed, an error page): the address that was opened took no application."""
    if _find_form(page)[0] is not None or _apply_candidates(page, platform) or _set_sign_in_only(page, platform, {**res, "submission_attempted": False}):
        return True
    seen = _blockers(page)
    if seen.get("password") or seen.get("challenge") or seen.get("denied") or _closed(page, seen.get("body") or ""):
        return True
    import account_step
    if account_step.kind(page) or account_step._scope(page, "code")[0] is not None or account_step._email_only_scope(page)[0] is not None:
        return True
    return traffic is not None and any(r.is_navigation_request() and (traffic.status.get(r) or 0) >= 400 and r.url.split("#")[0] == page.url.split("#")[0]
                                       for r in traffic.log if not isinstance(r, str))


def _settle_press(page, res: dict, scope, press: dict) -> None:
    """The last word about the presses of Apply in this step: what was called clean must still be clean (a request can leave
    late, a receipt can appear late), and the result says so in plain words. Evidence without anything private is kept."""
    if not press or res.get("dry_run"):
        return
    import career_apply_blanks as blanks
    traffic = blanks.traffic_of(page)
    proof = press.get("proof", "")
    res["apply_press"] = {"kind": press["kind"], "proof": proof, "requests": traffic.evidence() if traffic is not None else []}
    if scope is not None or res.get("submission_confirmed") or res["status"] == "already_applied":
        return
    if not res["submission_attempted"]:
        if (_may_be_sent(press["before"], _body_text(page))
                or proof == "known_portal" and res["status"] not in ("login", "captcha") and _press_took(page, press)
                or proof == "silent" and res["status"] not in ("login", "captcha") and not traffic.silent()):
            res.update(status="unconfirmed", submission_attempted=True, reason_code="apply_unclear",
                       reason="After Apply the site sent something or showed a text that may be a confirmation. Check with the employer.")
            res["apply_press"]["proof"] = ""
        elif res["status"] in ("no_form", "error") and "othing was s" not in res["reason"]:
            res["reason"] = f"{res['reason'].rstrip('. ')}. Nothing was sent."


def _open_form(ctx, page, job: dict, res: dict, check_title, drawer, mark, press: dict):
    """The steps of _reach_form. press: receives what the last press of Apply was and what proves that it sent nothing."""
    mark("form_scan")
    import career_apply_blanks as blanks
    import form_embeds
    opened_at = time.monotonic()

    def confirmed(before: str, form) -> str:
        """After a press of Apply: the page's own confirmation, when the site also took a request of it. form: the application
        form that is open now, if any. Words of progress ("Application submitted", step 2 of 3) beside it are none."""
        traffic, after = blanks.traffic_of(page), _body_text(page)
        if traffic is not None and traffic.on and not traffic.accepted():
            return ""  # _settle_press says "not sure" when the words may be a confirmation
        if form is not None:
            return _finished(before, after)
        said = submission_evidence(before, after, form_gone=True, sent=bool(traffic is not None and traffic.accepted()), job=job, page=page)
        return said if said and not _open_point(_new_text(before, after), job) else ""
    platform = res.get("application_method", "career")
    if _route_changed(job, res, page):
        return page, None, []
    if _blocked(page, res):
        return page, None, []
    if platform == "career":
        _continue_unfinished_dialog(page)
    scope, descs = _find_form(page)
    if check_title and scope is not None and not is_form_host(page.url) and not _mentions_title(page, job, _body_text(page)) \
            and not _published_by_preflight(page, res):
        res.update(status="no_form", reason="The page with this form does not show the title of the job you chose, so it was not filled. Nothing was sent. Check the link of the job.")
        return page, None, []
    if check_title and scope is not None and platform == "linkedin":
        why = _posting_mismatch(page, job, _body_text(page))
        if why:
            res.update(status="no_form", reason_code="posting_mismatch", reason=why)
            return page, None, []
    if _states_match(ALREADY_APPLIED_RX, _body_text(page)) and not res["submission_attempted"]:
        res.update(status="already_applied", reason="the selected job shows a preexisting application", historical_confirmation=True)
        return page, None, []
    if scope is None:
        # Also wait after login (check_title=False): Workday and other SPAs render the wizard seconds after auth.
        _wait_render(page, job.get("title", ""), ms=16000 if res.get("ats") == "workday" else 10000)
        if _route_changed(job, res, page) or _blocked(page, res):
            return page, None, []
        scope, descs = _find_form(page)
    hops = 0
    link_hop = False
    manual_ready = False
    entry_hash = ""
    entry_btn_used = None
    entry_manual_used = False
    entry_host = urlparse(page.url).hostname or ""
    aria_fallback_tried = False
    aria_fallback_used = False
    stagehand_used = False
    # A live Apply click on a known ATS opens its form without counting as a submission; if it does NOT lead to a
    # form (or shows a confirmation), its outcome is treated like any other Apply click: never retried.
    ats_clicked = False
    entry_click = False  # an Apply click on a non-ATS page: the form may not move to another site after it
    pressed = False      # a live press of Apply was dispatched; a text that sounds like a receipt counts from then on
    menu_open = menu_used = manual_tried = False

    def judge(before: str, *urls, board: bool = False) -> bool:
        """Right after a press settled: did it send an application? False clears submission_attempted, with its proof."""
        traffic = blanks.traffic_of(page)
        known = board or not check_title or bool(res.get("filled") or res.get("steps")) or _known_here(page, job, traffic, urls)
        press.update(before=before, kind="board_apply" if board else "entry", proof=_press_proof(page, before, traffic, known), known=known)
        if board and _blockers(page)["challenge"]:
            press["proof"] = ""  # the board holds this press back: passing its check may still send it
        if press["proof"]:
            res["submission_attempted"] = False
            mark("filling")  # every press so far is proven clean; what follows (a sign-in, the form) sends nothing by itself
        return not press["proof"]
    if scope is None and check_title:
        body = _blockers(page)["body"]
        if _closed(page, body):
            res.update(status="closed", reason="the job is closed / no longer accepting applications")
            return page, None, []
        if not (is_form_host(page.url) or is_form_host(job.get("url", ""))) \
                and not _mentions_title(page, job, body, wait_ms=8000 if platform == "career" else 0) \
                and not _published_by_preflight(page, res):
            import career_resolve
            one = platform != "career" or career_resolve.names_one_posting(page.url)
            res.update(status="no_form", reason="This page does not show the title of the job you chose: the job may be gone, or the link is wrong. Nothing was sent." if one else
                       "This link opens the company's home page or job list, not one job. Open the exact job and use its link.")
            return page, None, []
        why = _posting_mismatch(page, job, body) if platform == "linkedin" else ""
        if why:
            res.update(status="no_form", reason_code="posting_mismatch", reason=why)
            return page, None, []
    layer_closed = False
    targets: list = []
    if scope is None and platform == "career" and not res.get("ats"):
        refused: dict = {}  # an Apply link of another posting was left out: the loop below says so
        aims = form_embeds.targets_of(page.url, _apply_candidates(page, platform, result=refused))
        if aims is not None and not refused:  # no Apply of this page leads away from it: a form that is announced here is the way in
            targets = aims
            at = page.url
            scope, descs, missing = _await_embed(page, res, opened_at + EMBED_WAIT_MS / 1000, targets, reload=check_title and not res["submission_attempted"])
            if missing == "failed" or missing == "challenge" and _blocked(page, res):
                return page, None, []
            if (page.url != at or res.get("form_reloads")) and _route_changed(job, res, page) or _blocked(page, res):
                return page, None, []
            if scope is not None and _states_match(ALREADY_APPLIED_RX, _body_text(page)) and not res["submission_attempted"]:
                res.update(status="already_applied", reason="the selected job shows a preexisting application", historical_confirmation=True)
                return page, None, []
            if missing and missing != "challenge":
                form_embeds.not_loaded(res, time.monotonic() - opened_at)
                return page, None, []
    while scope is None and hops < 2:  # a job description page: go through its Apply button
        if hops:
            mark("form_scan")
        if _blocked(page, res):
            return page, None, []
        cands = _apply_candidates(page, platform, allowed_publication=job.get("_smartrecruiters_publication"), result=res)
        if platform == "career":
            cands = [b for b in cands if _native_apply_target(b, page.url)]
            if not cands and res.get("reason_code") == "posting_mismatch":  # never fall back to another posting
                return page, None, []
            if menu_open:
                cands = [b for b in cands if b.get("in_menu")]
            if cands:
                import posting_page
                own = posting_page.of_this_job(page, job, cands)
                if not own:
                    res.update(status="no_form", reason_code="ambiguous_posting",
                               reason="The Apply button on this page belongs to another job, so it was not pressed. This job shows no Apply button of its own: it may be closed."
                               if len(cands) == 1 else "several Apply buttons: this is a job list, not one job, and none of them belongs to the job you chose")
                    return page, None, []
                cands = own
            if (cands or scope is not None) and _on_job_site(page, job):
                res.update(status="no_form", reason_code="job_site",
                           reason="This is a job site, not the employer's own page, so its Apply button was not pressed. "
                                  "The employer's own posting is needed.")
                return page, None, []
            if res.get("ats") == "workday" and manual_ready:
                cands = _workday_manual(cands, page.url)
                if len(cands) != 1:
                    res.update(status="no_form", reason="The Workday application chooser changed. Check the posting.")
                    return page, None, []
                entry_manual_used = True
            elif len(cands) > 1 and _unique_apply(cands) is None:
                cands = _matching_listing(page, job, cands) or _page_apply(page, job, cands) or cands
        holder = None
        if platform == "career" and not cands and not res["submission_attempted"]:
            if _continue_unfinished_dialog(page):
                scope, descs = _find_form(page, in_progress=True)
                continue
            if not layer_closed and _close_page_layer(page):
                layer_closed = True
                scope, descs = _find_form(page)
                continue
            holder, cands = _frame_apply(page, job, res)
        if platform == "career" and cands:
            import form_layouts
            cur_host = form_layouts.normalize_host(page.url)
            cur_hash = form_layouts.entry_fingerprint(res.get("ats") or "", cur_host, cands, url=page.url)
            entry_recipe = form_layouts.lookup(res.get("ats") or "", cur_host, cur_hash, step_kind="entry")
            if entry_recipe:
                cands = form_layouts.prefer_by_recipe(cands, entry_recipe)
                res["layout_entry_hint"] = True
            if not entry_hash:
                entry_hash = cur_hash
                entry_host = cur_host
        if not cands:
            # An ATS Apply (Workday / Greenhouse / Lever / Ashby) only opens its form and submits with an explicit
            # Submit, so no form after it means nothing was sent: needs_review, not form_unconfirmed.
            buttons = _buttons(page)
            if (platform == "career" and not link_hop and not res["submission_attempted"] and not ats_clicked
                    and not res.get("ats")):
                link, detail = _apply_link(page, job, buttons)
                res["apply_link_detail"] = detail
                if link:
                    res["apply_link"] = link
                if detail == "ats":
                    link_hop = True
                    if not _navigate_initial(page, link, res):  # STOP checked first; one GET, never a click
                        return page, None, []
                    settle(page)
                    _wait_render(page, job.get("title", ""))  # Workday renders the job after a shell
                    if _route_changed(job, res, page):  # the redirect rules: own ATS, exact title, no wall, reserve
                        return page, None, []
                    res["apply_link_detail"] = "followed"
                    _dismiss_cookies(page)
                    if _blocked(page, res):
                        return page, None, []
                    scope, descs = _find_form(page)
                    continue  # not an Apply action: Workday still needs both hops (Apply, then Apply Manually)
            if (platform == "career" and not manual_tried and not hops and not res["submission_attempted"] and not ats_clicked
                    and not any(_apply_match(x) for x in buttons)):
                manual_tried = True
                state, target = _published_entry(page, job, res)
                if state == "closed":
                    res.update(status="closed", reason="the job is closed / no longer accepting applications")
                    return page, None, []
                if target:
                    link_hop = True
                    if not _navigate_initial(page, target, res):  # one GET of a proven address, never a click
                        return page, None, []
                    settle(page)
                    _wait_render(page, job.get("title", ""))
                    if _route_changed(job, res, page) or _blocked(page, res):
                        return page, None, []
                    res["apply_link_detail"] = "followed"
                    _dismiss_cookies(page)
                    scope, descs = _find_form(page)
                    continue
            external = (_external_route(page, job, buttons, ctx, platform, res=res, dry=bool(res.get("dry_run")), on_stage=mark)
                        if platform in ("linkedin", "naukri") and not res["submission_attempted"] else "")
            if external:
                res.update(status="no_form", reason_code="external_route", external_url=external,
                           external_evidence="explicit_apply_link", reason="Posting advertises a separate employer application link")
                return page, None, []
            if res["submission_attempted"]:
                res.update(status="unconfirmed", reason="An application action was already taken; no second Apply action is permitted")
            elif platform in ("linkedin", "naukri") and any(_button_match(x, APPLY_RX) and not x["disabled"] for x in buttons):
                res.update(status="no_form", reason_code="external_route_unresolved" if platform == "linkedin" else "unsupported_control",
                           reason=("LinkedIn external destination not verified in preview; requires a live run"
                                   if platform == "linkedin" and res.get("external_detail") == "preview_no_click"
                                   else f"no supported {platform.title()} Apply control; external destination not verified"
                                   + (". Nothing was sent. Apply on the company's own site yourself."
                                      if res.get("external_detail") in ("no_tab", "destination_refused") else "")))
            elif res.get("apply_link_detail") == "not_ats":
                apply_link = res.get("apply_link", "")
                host = (urlparse(apply_link).hostname or "").lower()
                res.update(
                    status="no_form",
                    reason=f"The company page sends applicants to {host}, which the bot cannot check; apply there yourself: {apply_link}",
                )
            elif any(_apply_match(x) for x in buttons):
                res.update(status="no_form", reason="application control is disabled or requires manual review")
            elif not _set_sign_in_only(page, platform, res, buttons):
                # Tier 3 guarded self-learning fallback: only on generic career pages, never on login/CAPTCHA/STOP.
                if (platform == "career" and not res.get("ats") and not aria_fallback_tried
                        and not res["submission_attempted"] and not (ROOT / "data" / "STOP").exists()):
                    aria_fallback_tried = True
                    import layout_fallback
                    prop = layout_fallback.propose_apply_control(page)
                    if prop is not None:
                        loc = prop["locator"]
                        href = ""
                        try:
                            href = loc.get_attribute("href") or ""
                        except Exception:  # noqa: BLE001
                            href = ""
                        from urllib.parse import urljoin
                        if href and not _match_posting_seq_links(page.url, [{"href": href}]):
                            _stop_posting_seq(res)
                            return page, None, []
                        if not href or _same_application_origin(page.url, urljoin(page.url, href)):
                            _pin_posting_seq(job, page.url, {"href": href})
                            entry_url = page.url
                            before_apply = _body_text(page)
                            entry_click = True
                            if not res.get("dry_run"):
                                res["submission_attempted"] = True
                            mark("apply_click")
                            traffic = blanks.traffic_of(page)
                            if traffic is not None:
                                traffic.start(entry_url)
                            before_pages = set(ctx.pages)
                            try:
                                with ctx.expect_page(timeout=2500) as newp:
                                    loc.click(timeout=8000)
                                np = newp.value
                                np.wait_for_load_state("domcontentloaded", timeout=20000)
                                page = np
                            except Exception:  # noqa: BLE001
                                settle(page, 4000, 600)
                                extra = [p for p in ctx.pages if p not in before_pages]
                                if extra:
                                    page = extra[0]
                            aria_fallback_used = True
                            stagehand_used = bool(prop.get("stagehand"))
                            entry_btn_used = {
                                "tag": prop["tag"],
                                "role": prop["role"],
                                "text": prop["text"],
                                "shadow": bool(prop.get("shadow")),
                            }
                            import form_layouts
                            entry_host = entry_host or form_layouts.normalize_host(entry_url)
                            entry_hash = entry_hash or form_layouts.entry_fingerprint(
                                "", entry_host, [entry_btn_used], url=entry_url)
                            hops += 1
                            settle(page)
                            pressed = not res.get("dry_run")
                            entry_click = judge(before_apply, entry_url, page.url)
                            if _route_changed(job, res, page, after_click=entry_click):
                                return page, None, []
                            _dismiss_cookies(page)
                            if _blocked(page, res):
                                _reset_login_attempt(page, platform, res, before_apply, press)
                                return page, None, []
                            scope, descs = _find_form(page, in_progress=True)
                            if scope is not None and not _press_took(page, press):
                                res["submission_attempted"] = False
                                res["tier3_fallback"] = True
                                if stagehand_used:
                                    res["tier3_stagehand"] = True
                                continue
                hints = _aria_fallback_hints(page)
                if hints:
                    res["aria_hints"] = hints
                if res["submission_attempted"]:
                    res.update(status="unconfirmed", reason="Apply was pressed and no form appeared. It is not proven that nothing was sent.")
                elif res.get("ats") == "workday":
                    res.update(status="no_form", reason_code="workday_apply_missing",
                               reason="Workday shows this job without an Apply button. Open the posting and check whether it is still open.")
                else:
                    res.update(status="no_form", reason_code="unsupported_control", reason="This page shows no application form and no Apply button the bot can use. Nothing was sent. Open the page and apply there yourself.")
            return page, None, []
        if res["submission_attempted"]:
            res.update(status="unconfirmed", reason="An application action was already taken; no second Apply action is permitted")
            return page, None, []
        # The verified native button can be later in DOM order. Pin and learn the
        # same action that _open_apply will dispatch, never the unfiltered first one.
        several = cands
        cands = _unique_apply(cands)
        if cands is None:
            # What the buttons were: without it nobody can tell later why no single one could be proven.
            res["entry_buttons"] = [{"text": str(b.get("text") or b.get("aria") or "")[:60], "tag": b.get("tag"), "card": str(b.get("card_title") or "")[:80],
                                     "path": urlparse(str(b.get("href") or "")).path[:120]} for b in several[:8]]
            if platform == "career" and res.get("layout_entry_hint") and entry_hash:
                import form_layouts
                form_layouts.record_failure(res.get("ats") or "", entry_host, entry_hash, "entry", "ambiguous")
            res.update(status="no_form", reason_code="ambiguous_posting",
                       reason="Several Apply buttons. No single verified match for this job. Open the exact job listing.")
            return page, None, []
        if (ROOT / "data" / "STOP").exists():
            res.update(status="stopped", reason="kill switch requested before application action")
            return page, None, []
        one_click = platform == "naukri"
        followed = False
        entry_url = page.url
        before_apply = _body_text(page)
        if one_click:
            if res.get("dry_run"):
                res.update(status="preview_ready", reason="Naukri Apply may submit immediately; preview stopped before that action")
                return page, None, []
            if (ROOT / "data" / "STOP").exists():
                res.update(status="stopped", reason="kill switch requested before submission")
                return page, None, []
        direct = (_phenom_apply_url(entry_url, cands)
                  if platform == "career" and not res.get("ats") and not hops else "")
        entry_click = entry_click or not res.get("ats")
        if not direct and not res.get("dry_run") and not res.get("ats"):
            # An Apply handler may submit rather than open a form. If its outcome
            # is unclear, never retry it or hand off to a different route.
            # (Workday / Greenhouse / Lever / Ashby Apply only opens their form; they submit with an explicit Submit.)
            res["submission_attempted"] = True
        if res.get("ats") == "smartrecruiters" and not job.get("_smartrecruiters_publication"):
            from ats import portals
            pub = portals.capture_publication("smartrecruiters", page)
            if pub:
                job["_smartrecruiters_publication"] = pub
        mark("apply_click")
        if platform == "career" and cands[0].get("menu") and not menu_used and holder is None:
            menu_used = True
            traffic = blanks.traffic_of(page)
            if traffic is not None:
                traffic.start(entry_url)
            menu_open = _apply_menu(page, job, cands[0], before_apply, traffic)
            if menu_open:  # nothing was sent; the one Apply inside the menu is the entry action, pressed once
                res["submission_attempted"] = False
                mark("filling")
                continue
            nxt = page     # it did something else: this was the press, and it is judged like every other
        else:
            nxt, menu_open = None, False
        if entry_btn_used is None and cands:
            entry_btn_used = cands[0]
        _pin_posting_seq(job, page.url, cands[0])
        if direct:
            # No click or fallback after dispatch. The destination must still identify this role.
            if not _navigate_initial(page, direct, res):
                return page, None, []
            nxt = page
        elif nxt is None:
            navigations, stop_watching = _watch_navigations(ctx)
            traffic = blanks.traffic_of(page)
            if traffic is not None:
                traffic.start(entry_url)
            if res.get("ats") and not res.get("dry_run"):  # when the time runs out during this press, its requests decide (_reach_form)
                press.update(before=before_apply, kind="entry", proof="known_portal")
            try:
                nxt = _open_apply(ctx, page, cands, holder)
            finally:
                stop_watching()
            # The browser only opened (GET) the address the link itself declares, with no field filled: that is reading
            # a page, not sending an application, so a missing form afterwards leaves nothing uncertain.
            target = "" if res.get("ats") or one_click or nxt is None or holder else _link_target(entry_url, cands[0])
            followed = bool(target and all(m == "GET" for m, _ in navigations)
                            and (navigations and navigations[0][1] == target
                                 or not navigations and nxt.url.split("#")[0] == target))
        if nxt is None:
            res.update(status="no_form", reason="several Apply buttons: this is a job list, not one job")
            return page, None, []
        if res.get("ats") and not res.get("dry_run"):
            ats_clicked = True
        hops += 1
        if nxt is not page:
            page = nxt
        settle(page)
        if not direct:
            pressed = not res.get("dry_run")
            if platform == "linkedin" and _find_form(page, in_progress=True)[0] is None:
                # Easy Apply opens a dialog with its own Submit. LinkedIn counts every click by POST, so silence is measured
                # by what the requests say: none of them may ask for an application.
                press.update(before=before_apply, kind="entry", proof="")
                traffic = blanks.traffic_of(page)
                if traffic is not None and not traffic.asks_to_apply() and not _may_be_sent(before_apply, _body_text(page)):
                    press["proof"] = "no_apply_request"
                    res["submission_attempted"] = False
            elif res.get("ats"):
                press.update(before=before_apply, kind="entry", proof="known_portal",
                             known=not check_title or _known_here(page, job, blanks.traffic_of(page), (entry_url, page.url)))
            else:
                unclear = judge(before_apply, entry_url, page.url, board=one_click)
                if followed and pressed and press.get("known") and press["proof"] in ("", "silent"):
                    # He is known here, and the browser opened the address the link declares. That is reading a page when
                    # something to go on with opened: a form, the next Apply, or a page that offers only to sign in (so nobody
                    # is signed in there, and nobody applied). Else opening the address may have been the application itself.
                    taken, goes_on = blanks.traffic_of(page), False
                    for _ in range(12):
                        goes_on = _goes_on(page, platform, res, taken)
                        if goes_on:
                            break
                        page.wait_for_timeout(500)
                    unclear = not goes_on or _may_be_sent(before_apply, _body_text(page)) or bool(taken is not None and taken.took_something(opens=False))
                    press["proof"] = "" if unclear else press["proof"] or "link_opened"
                    res["submission_attempted"] = bool(unclear)
                    if not unclear:
                        mark("filling")
            if not res.get("ats"):
                entry_click = bool(press.get("proof", "") == "") if platform != "career" else unclear
        if direct and not _phenom_form_destination(direct, page.url):
            if not _blocked(page, res):
                _stop_posting_seq(res)
            return page, None, []
        if _route_changed(job, res, page, after_click=entry_click):
            return page, None, []
        if followed and not link_hop and not _same_application_origin(entry_url, page.url):
            # The link led to the verified employer/ATS posting. That page's own Apply steps start from here.
            link_hop = True
            hops -= 1
            entry_hash, entry_btn_used = "", None
        _dismiss_cookies(page)
        if entry_hash and entry_btn_used and res.get("ats") in ("avature", "workday"):
            # A verified account gate or a first-time resume chooser is a successful
            # entry, even when the job form is only visible after authentication.
            from ats import portals
            import form_layouts
            kind = res["ats"]
            linked = (entry_btn_used.get("href") or "")
            identity = portals.identity("avature", entry_url) if kind == "avature" else None
            matched = ((identity and identity == portals.identity("avature", page.url))
                       or (kind == "workday" and _workday_manual_link(entry_url, linked, entry=True)
                           and _same_application_origin(entry_url, page.url)
                           and (_workday_manual_link(entry_url, page.url, entry=True)
                                or _workday_manual_link(entry_url, page.url))))
            if matched:
                gate = _blockers(page)
                resume = kind == "avature" and page.locator(
                    "form#manualRegisterMethodsForm input#resumeFile[type=file]").count() == 1
                if (gate.get("password") or resume) and not gate["challenge"] and not gate.get("denied"):
                    form_layouts.record_entry(kind, entry_host, entry_hash,
                                              form_layouts.build_entry_recipe(entry_btn_used, hops=hops),
                                              status="account_opened")
        if _blocked(page, res):
            _reset_login_attempt(page, platform, res, before_apply, press)
            return page, None, []
        scope, descs = _find_form(page, in_progress=True)
        if not one_click and (res["submission_attempted"] or pressed):
            evidence = confirmed(before_apply, scope)
            if evidence:
                res.update(status="applied", reason="new application confirmation after Apply", submission_confirmed=True,
                           submission_attempted=True, evidence=evidence, confirmation_url=page.url)
                return page, None, []
        if one_click:
            deadline = time.monotonic() + CONFIRMATION_WAIT_MS / 1000
            drawer_done = False
            while True:
                evidence = confirmed(before_apply, scope)
                if evidence:
                    mark("confirmation")
                    res.update(status="applied", reason="new confirmation after Naukri Apply", submission_confirmed=True,
                               evidence=evidence, confirmation_url=page.url)
                    return page, None, []
                if drawer is not None and not drawer_done:
                    import naukri_questions
                    if naukri_questions.drawer_open(page):
                        drawer_done = True  # answered once; its outcome is never retried
                        res["submission_attempted"], press["proof"] = True, ""  # from here on an answer can send the application
                        mark("drawer")
                        q = drawer(page, before_apply)
                        res["filled"] += q["answered"]
                        res["naukri_questions"] = [a for a, _ in q["planned"]]
                        if q["status"] == "applied":
                            mark("confirmation")
                            res.update(status="applied", reason="Naukri confirmed the application after its questions",
                                       submission_confirmed=True, evidence=q["evidence"], confirmation_url=page.url)
                            return page, None, []
                        if q["status"] == "requires_input":
                            res.update(status="unresolved", reason_code="naukri_question",
                                       reason="Naukri asked a question nothing could answer: " + "; ".join(q["questions"])[:300]
                                       + " (answer it in the app under form_questions)")
                            res["field_failures"] += [str(x)[:120] for x in q["questions"]]
                            return page, None, []
                        if q["status"] == "stopped":
                            res.update(status="stopped", reason=q["reason"])
                            return page, None, []
                        if q["status"] == "preview_ready":
                            res.update(status="preview_ready", reason=q["reason"])
                            return page, None, []
                        if q["status"] == "blocked":
                            if not _blocked(page, res):
                                res.update(status="unconfirmed", reason="Naukri question drawer asked for a password or CAPTCHA")
                            return page, None, []
                        if q["status"] != "closed":  # stalled / timeout: left as is, never retried
                            res.update(status="unconfirmed", reason="Naukri questions not finished: " + q["reason"])
                            return page, None, []
                        deadline = time.monotonic() + CONFIRMATION_WAIT_MS / 1000  # drawer closed: wait for the confirmation
                        mark("confirmation")
                        scope, descs = _find_form(page, in_progress=True)
                        continue
                if scope is not None:
                    break
                current = _blockers(page)
                if current["challenge"] or _login_required(page, current):
                    _blocked(page, res)
                    return page, None, []
                if time.monotonic() >= deadline:
                    if _naukri_posting_shows_applied(page, job, res):
                        return page, None, []
                    if not drawer_done and not res["submission_attempted"]:
                        res.update(status="no_form", reason_code="unsupported_control",
                                   reason="Naukri's Apply button did nothing: no form, no message and no request. Nothing was sent.")
                        return page, None, []
                    res.update(status="unconfirmed", reason="Naukri questions were answered but no confirmation appeared" if drawer_done
                               else "Naukri Apply was clicked but no confirmation or application form appeared")
                    return page, None, []
                mark("confirmation")
                page.wait_for_timeout(250)
                if platform == "career":
                    _continue_unfinished_dialog(page)
                scope, descs = _find_form(page, in_progress=True)
        if _states_match(ALREADY_APPLIED_RX, _body_text(page)) and not res["submission_attempted"]:
            res.update(status="already_applied", reason="the selected job shows a preexisting application", historical_confirmation=True)
            return page, None, []
        if scope is None and not one_click and nxt is not None:
            # A click may open a delayed modal, or (single-page apps) change the URL and render the form or a
            # sign-in wall seconds later. Wait for it read-only, but never repeat the initial Apply action.
            deadline = time.monotonic() + max(STEP_WAIT_MS, ENTRY_WAIT_MS if platform == "career" else 0) / 1000
            seen_url = page.url
            manual_ready = False
            while time.monotonic() < deadline:
                if _blocked(page, res):
                    _reset_login_attempt(page, platform, res, before_apply, press)
                    return page, None, []
                if page.url != seen_url:
                    seen_url = page.url
                    if _route_changed(job, res, page, after_click=entry_click):
                        return page, None, []
                if res["submission_attempted"] or pressed:
                    evidence = confirmed(before_apply, scope)
                    if evidence:
                        res.update(status="applied", reason="new application confirmation after Apply", submission_confirmed=True,
                                   submission_attempted=True, evidence=evidence, confirmation_url=page.url)
                        return page, None, []
                if not res["submission_attempted"] and _states_match(ALREADY_APPLIED_RX, _body_text(page)):
                    res.update(status="already_applied", reason="the selected job shows a preexisting application",
                               historical_confirmation=True)
                    return page, None, []
                page.wait_for_timeout(250)
                if platform == "career":
                    _continue_unfinished_dialog(page)
                scope, descs = _find_form(page, in_progress=True)
                if scope is not None:
                    break
                if (followed and page.url != entry_url and time.monotonic() > deadline - (ENTRY_WAIT_MS - STEP_WAIT_MS) / 1000
                        and _apply_candidates(page, platform)):
                    break  # an intermediate page with its own Apply; the loop goes through it
                if (platform == "career" and res.get("ats") == "workday" and hops == 1
                        and not _workday_manual(cands, entry_url) and not res.get("submission_attempted")
                        and len(_workday_manual(_apply_candidates(page, platform), page.url)) == 1):
                    manual_ready = True
                    break
            if scope is None and page.url != seen_url and _route_changed(job, res, page, after_click=entry_click):
                return page, None, []
            if scope is None and platform == "career" and not res.get("ats") and not manual_ready and page.url.split("#")[0] == entry_url.split("#")[0]:
                scope, descs, missing = _await_embed(page, res, opened_at + EMBED_WAIT_MS / 1000, targets, pressed=True)
                if missing == "challenge" and _blocked(page, res):
                    return page, None, []
                if missing and missing != "challenge" and not res["submission_attempted"]:
                    form_embeds.not_loaded(res, time.monotonic() - opened_at)
                    return page, None, []
            if scope is None and page.url == entry_url and not manual_ready:
                break
        if scope is not None and not one_click and res["submission_attempted"]:
            if _route_changed(job, res, page, scope, after_click=entry_click):
                return page, None, []
            if _press_took(page, press) and not any(d.get("kind") == "file" and intent(d) == "resume" for d in descs):
                res.update(status="unconfirmed", reason_code="apply_unclear", reason="The site took a request of the Apply button and then showed more questions without "
                           "asking for a resume: the application may be sent already. Check with the employer.")
                return page, None, []
            # A distinct, trusted application form appeared: the entry action
            # opened that form rather than providing submission evidence.
            res["submission_attempted"] = False
            press["proof"] = press.get("proof") or "form_open"
            mark("filling")
    if scope is None:
        if not _blocked(page, res):
            if res.get("submission_attempted"):
                res.update(status="unconfirmed", reason_code="apply_unclear",
                           reason="After Apply was pressed, no application form appeared and it is not clear whether something was sent. Check with the employer.")
            elif not _set_sign_in_only(page, platform, res):
                hints = _aria_fallback_hints(page)
                if hints:
                    res["aria_hints"] = hints
                res.update(status="no_form", reason="The page opened, but no application form appeared on it. Nothing was sent. Open the page and apply there yourself.")
    elif _route_changed(job, res, page, scope, after_click=entry_click):
        return page, None, []
    elif platform == "career" and hops > 0 and entry_hash:
        import form_layouts
        seq_param = "jobSeqNo" if "jobseqno=" in (entry_btn_used or {}).get("href", "").lower() else ""
        form_layouts.record_entry(
            res.get("ats") or "", entry_host, entry_hash,
            form_layouts.build_entry_recipe(
                entry_btn_used, hops=hops, manual_link=entry_manual_used,
                seq_param=seq_param, aria_fallback=aria_fallback_used,
                stagehand=stagehand_used,
            ),
            status="form_opened",
        )
    return page, scope, descs


_SIGN_IN_ONLY_RX = re.compile(
    r"^(?:sign[ -]?in|log[ -]?in|candidate (?:sign|log)[ -]?in|create (?:an |your )?account)\W*$",
    re.I,
)


def _set_sign_in_only(page, platform: str, res: dict, buttons=None) -> bool:
    """Detect career portals showing only Sign In / Create Account with no open Apply button."""
    if platform != "career" or res.get("submission_attempted"):
        return False
    if _apply_candidates(page, platform):
        return False  # Workday keeps its utility Sign In in the header above an open chooser.
    sign_in_only = False
    if res.get("ats") == "workday":
        try:
            sign_in_only = page.locator("[data-automation-id='utilityButtonSignIn']").count() > 0
        except Exception:  # noqa: BLE001
            sign_in_only = False
    if not sign_in_only:
        btns = buttons if buttons is not None else _buttons(page)
        sign_in_only = any(
            not b.get("disabled") and not b.get("cookie")
            and _SIGN_IN_ONLY_RX.match((b.get("text") or b.get("aria") or "").strip())
            for b in btns
        )
    if not sign_in_only:
        return False
    blockers = _blockers(page)
    if _fillable_candidate_form(page, blockers):
        return False
    if res.get("ats") == "workday":
        if _workday_detail_failed(res):
            return True
        # The permanent utility header also renders above a blank or partial SPA shell.
        prompt = re.search(r"\b(?:sign|log)[ -]?in to (?:view|apply|start|access|complete|continue)\b|"
                           r"\b(?:create|register) an account to (?:apply|continue)\b", blockers["body"], re.I)
        if not prompt and not _login_required(page, blockers):
            res.update(status="no_form", reason_code="workday_apply_missing",
                       reason="Workday showed no usable Apply button. Open the posting to check whether applications are available. Nothing was submitted.")
            return True
    from ats import portals
    site_name = portals.DISPLAY_NAMES.get((res.get("ats") or "").lower(), "company")
    res.update(
        status="no_form",
        reason_code="account_required",
        reason=f"This {site_name} portal shows Sign In only with no open Apply button (closed or account-required). Apply on the company site if still open.",
    )
    return True


def _resume_option(index: int, card: dict) -> str:
    option = f"{index}. {card['name']}"
    if card.get("date"):
        option += f" ({card['date']})"
    if card.get("selected"):
        option += " (selected)"
    return option


def _choose_saved_resume(cards: list[dict], raw_reply) -> dict | None:
    """Resolve an owner reply (1-based index, document ID, or option text) to a unique saved resume card."""
    reply = str(raw_reply if raw_reply is not None else "").strip()
    if not reply:
        return None
    if reply.isdigit():
        idx = int(reply)
        return cards[idx - 1] if 1 <= idx <= len(cards) else None
    by_id = [c for c in cards if c["value"].strip() == reply]
    if len(by_id) == 1:
        return by_id[0]
    by_opt = [c for i, c in enumerate(cards, 1)
              if reply.lower() in (_resume_option(i, c).lower(), f"{i}. {c['name']} ({c['value'][:12]})".lower(),
                                   f"{i}. {c['name']}".lower())]
    return by_opt[0] if len(by_opt) == 1 else None


def _linkedin_resume_step(scope, F, dry, res, state=None, ask_user=None):
    """None: ordinary step; True: resume step handled; False: stop safely."""
    import hashlib
    import tempfile
    import core
    from career_apply_js import LINKEDIN_RESUME_JS
    from selected_apply import RESUME_HOLD_MINUTES

    def fail(reason="Could not verify the current Job Seeker resume on LinkedIn"):
        res.update(status="unresolved", reason_code="resume_not_selected", reason=reason)
        return False

    def read():
        return scope.evaluate(LINKEDIN_RESUME_JS)

    def loc(tag):
        return scope.locator(f'[data-ajs-li-resume="{tag}"]')

    def identity(card):
        if card["value"].strip():
            return ("document", card["value"])
        return ("dom", card["id"]) if card["id"] else None

    def match(info, card_name, key=None):
        return [c for c in info["cards"] if c["name"] == card_name and (not key or identity(c) == key)]

    def select(card):
        if not card["selected"]:
            loc(card["label"] or card["tag"]).click(timeout=3000)

    try:
        info = read()
        if info is None:
            return fail() if state else None
        parts = [re.sub(r"[^\w-]+", "_", str(F.get(k, ""))).strip("_") for k in ("first", "last")]
        if not all(parts):
            return fail("Your first and last name are needed to name the resume for LinkedIn. Complete your profile.")
        name = "_".join(parts) + "_Resume.pdf"
        source = Path(F.get("resume_path") or "")
        if not source.is_file():
            return fail("The saved resume file is missing on the server. Upload your resume in the app again.")
        data = source.read_bytes()
        if not data.startswith(b"%PDF-"):
            return fail("The saved resume is not a PDF file. Upload your resume as a PDF in the app.")
        digest = hashlib.sha256(data).hexdigest()
        res["resume_filename"] = name
        def norm(x):
            return re.sub(r"[\s_-]+", "_", Path(x.strip()).name.casefold())

        def owner_resume_names():
            """Candidate names for refusal-time fallback, and names of older files that disqualify a match."""
            current_names, older = set(), set()
            raw_name = Path(F.get("resume_path") or "").name
            if raw_name and raw_name.casefold() != "resume.pdf":
                current_names.add(norm(raw_name))
            resume_meta = core.kv_get("resume:meta") or {}
            # Local metadata identifies the current filename, not the contents of a LinkedIn card.
            if resume_meta.get("original_filename") and resume_meta.get("sha256") == digest:
                current_names.add(norm(resume_meta["original_filename"]))
            resumes_dir = ROOT / "data" / "resumes"
            if resumes_dir.is_dir():
                for item in resumes_dir.glob("*.pdf"):
                    history_names = {norm(x) for x in (item.name, re.sub(r"^\d{8}-\d{6}_", "", item.name)) if x.strip()}
                    try:
                        if history_names & current_names and hashlib.sha256(item.read_bytes()).hexdigest() == digest:
                            continue
                    except OSError:
                        pass  # unknown contents cannot establish that an older name is safe
                    older.update(history_names)
            return current_names, older

        attempted_upload = False
        remember = True
        if state:
            # A replan or pre-navigation check must never upload again.
            verified = match(info, state["name"], state["identity"])
            if (state["sha256"] != digest or len(verified) != 1
                    or not verified[0]["selected"] or sum(c["selected"] for c in info["cards"]) != 1):
                return fail()
            return True
        stored = core.kv_get("linkedin_resume_sha256")
        meta = core.kv_get("linkedin_resume_card", {})
        if not isinstance(meta, dict):
            meta = {}
        # The upload button can appear before the saved list or the selected document.
        # Reading the cards again is safe in preview and never opens a file chooser.
        pending_record = bool(meta.get("pending")) and meta.get("sha256") == digest and meta.get("name") == name
        pending_prev = meta.get("before_upload") if pending_record and isinstance(meta.get("before_upload"), list) else None
        expected_id = meta.get("value") if meta.get("sha256") == digest else ""
        for _ in range(10):
            if info["cards"]:
                if expected_id and any(c["value"] == expected_id for c in info["cards"]):
                    break
                if pending_prev is not None and any(
                        c["name"] == name and c["value"].strip() and c["value"] not in pending_prev
                        for c in info["cards"]):
                    break
                if not expected_id and pending_prev is None:
                    break
            scope.wait_for_timeout(150)
            info = read()
            if info is None:
                return fail()
        candidates = match(info, name)
        blocked = core.kv_get("linkedin_resume_upload_blocked")
        blocked_meta = core.kv_get("linkedin_resume_upload_blocked_meta", {})
        if not isinstance(blocked_meta, dict):
            blocked_meta = {}
        # A changed PDF alone cannot clear an account-level upload refusal.
        has_at = False
        if blocked:
            b_cards = blocked_meta.get("card_count")
            b_at = blocked_meta.get("at")
            has_cards = isinstance(b_cards, int) and not isinstance(b_cards, bool)
            has_at = isinstance(b_at, (int, float)) and not isinstance(b_at, bool)
            cards_reduced = has_cards and 0 < len(info["cards"]) < b_cards
            backoff_elapsed = has_at and (time.time() - b_at >= RESUME_HOLD_MINUTES * 60)
            if cards_reduced or backoff_elapsed:
                blocked = ""
            elif not dry and info["cards"] and (not has_cards or not has_at):
                # Lazily backfill legacy plain-string block rows so they can auto-recover later.
                core.kv_set("linkedin_resume_upload_blocked_meta", {
                    "sha256": blocked_meta.get("sha256") or digest,
                    "card_count": b_cards if has_cards else len(info["cards"]),
                    "at": b_at if has_at else time.time(),
                })
        # A pending upload can be confirmed across page loads only by a new document ID.
        # Older pending records without a snapshot cannot confirm an upload.
        pending = bool(meta.get("pending")) and meta.get("sha256") == digest and meta.get("name") == name
        if pending:
            previous = meta.get("before_upload")
            candidates = [c for c in candidates
                          if previous is not None and c["value"].strip() and c["value"] not in previous]
            if not candidates and (dry or ask_user is None or not info["cards"]):
                return fail("Could not confirm the pending resume upload with a new LinkedIn document ID. "
                            "Check the saved resumes in LinkedIn's job application settings.")
            known = candidates if len(candidates) == 1 else []
        elif stored == digest:
            # Generated DOM IDs can change between jobs. Only a unique document
            # value can disambiguate identical filenames across page loads.
            key = meta.get("value", "").strip() if meta.get("sha256") == digest else ""
            if key:
                known = [c for c in info["cards"] if c["value"].strip() == key]
            else:
                known = candidates if len(candidates) == 1 else []
        else:
            known = []
        # If a saved document disappeared, let the owner rebind it explicitly. Never
        # replace a known document by filename alone or re-upload a pending file.
        needs_confirmation = (pending or stored == digest and (expected_id or candidates)) and len(known) != 1
        if needs_confirmation and (dry or ask_user is None):
            return fail("Confirm the replacement resume on LinkedIn before continuing.")
        if len(known) == 1:
            if dry:
                res["resume_action"] = "would_select"
                return True
            select(known[0])
            action = "selected_existing"
            target_key = identity(known[0])
            expected_name = known[0]["name"]
        elif dry:
            res["resume_action"] = "would_upload"
            return True
        else:
            # A saved document uploaded outside this app has no local content hash.
            # Ask before uploading another copy. A name or the default check alone cannot bind it.
            selectable = [c for c in info["cards"] if c["name"] and identity(c)]
            current_names, _ = owner_resume_names()
            current_names.add(norm(name))
            selectable.sort(key=lambda c: (norm(c["name"]) not in current_names, not c["selected"]))
            selectable = selectable[:10]
            chosen = None
            if needs_confirmation and not selectable:
                return fail("No saved resume could be verified on LinkedIn. Check your saved documents.")
            if ask_user is not None and selectable and (needs_confirmation or blocked or not stored
                                                         or not info["uploads"] and not info["files"]):
                opts = [_resume_option(i, c) for i, c in enumerate(selectable, 1)]
                q = f"Which saved LinkedIn resume matches {name}? Reply with its number (1-{len(selectable)})."
                can_upload = not pending and not blocked and bool(info["uploads"] or info["files"])
                if can_upload:
                    q += " Reply 0 to upload the current PDF instead."
                reply = ask_user(q, opts)
                if not (can_upload and str(reply).strip() == "0"):
                    chosen = _choose_saved_resume(selectable, reply)
                    if not chosen or sum(identity(c) == identity(chosen) for c in info["cards"]) != 1:
                        return fail("Confirm which saved LinkedIn resume to use before continuing.")
                    # A regenerated DOM id is useful only on this page, never for another application.
                    remember = bool(chosen["value"].strip())
            if chosen:
                select(chosen)
                action = "selected_existing"
                target_key = identity(chosen)
                expected_name = chosen["name"]
            elif blocked and (info["cards"] or has_at):
                return fail(f"LinkedIn refused a resume upload earlier. Uploads pause for {RESUME_HOLD_MINUTES} minutes. "
                            "You can still choose a verified saved resume.")
            else:
                before = {identity(c) for c in candidates}
                if len(info["uploads"]) > 1 or (not info["uploads"] and len(info["files"]) != 1):
                    return fail()
                alerts = set(_linkedin_alerts(scope))
                # Recorded just before the file is sent, so a copy LinkedIn lists late is reused, never uploaded twice.
                pending_meta = {"sha256": digest, "name": name, "value": "", "pending": True,
                                "before_upload": sorted({c["value"] for c in info["cards"] if c["value"].strip()})}
                with tempfile.TemporaryDirectory(prefix="ajs-li-resume-") as directory:
                    path = Path(directory) / name
                    path.write_bytes(data)
                    if info["uploads"]:
                        page = getattr(scope, "page", scope)
                        with page.expect_file_chooser(timeout=5000) as chooser:
                            loc(info["uploads"][0]).click(timeout=3000)
                        core.kv_set("linkedin_resume_card", pending_meta)
                        chooser.value.set_files(str(path), timeout=5000)
                    else:
                        core.kv_set("linkedin_resume_card", pending_meta)
                        loc(info["files"][0]).set_input_files(str(path), timeout=5000)
                    attempted_upload = True
                    deadline = time.monotonic() + RESUME_UPLOAD_WAIT_MS / 1000
                    refused_at = None
                    action = "uploaded"
                    expected_name = name
                    while True:
                        current = read()
                        fresh = [c for c in match(current, name) if identity(c) not in before] if current else []
                        if len(fresh) == 1:
                            select(fresh[0])
                            target_key = identity(fresh[0])
                            break
                        # A new error toast without a new card: LinkedIn refused the file ("Failed to upload resume. Please
                        # try again."). A success toast can show before its card, so only an error-like toast counts, after a
                        # short grace; any other toast just waits for the card until the upload deadline.
                        refused = [a for a in _linkedin_alerts(scope) if a not in alerts and UPLOAD_FAILED_RX.search(a)]
                        refused_at = (refused_at or time.monotonic()) if refused else None
                        if refused and time.monotonic() - refused_at >= 3:
                            cards = (current or {}).get("cards") or []
                            current_names, older = owner_resume_names()
                            named = [(c, norm(c["name"])) for c in cards if c.get("name") and c["name"].strip()]
                            hits = [c for c, n in named if n in current_names]
                            # A card named like an older upload may be the current one too, so it makes the pick unclear.
                            if len(hits) == 1 and not any(n in older for _, n in named):
                                hit = hits[0]
                                hit_key = identity(hit)
                                previous_doc = meta.get("value", "").strip() if meta.get("sha256") != digest else ""
                                if (hit_key and sum(identity(c) == hit_key for c in cards) == 1
                                        and not (previous_doc and hit["value"].strip() == previous_doc)):
                                    select(hit)  # the matched card itself: a numeric document value is not a position
                                    action = "selected_existing"
                                    target_key = hit_key
                                    expected_name = hit["name"]
                                    # A filename cannot establish the saved document's content even when local metadata agrees.
                                    remember = False
                                    break
                            core.kv_set("linkedin_resume_card", meta)
                            core.kv_set("linkedin_resume_upload_blocked", refused[0][:150])
                            core.kv_set("linkedin_resume_upload_blocked_meta", {
                                "sha256": digest,
                                "card_count": len(info["cards"]),
                                "at": time.time(),
                            })
                            return fail("LinkedIn did not accept the resume upload: " + refused[0][:150])
                        if time.monotonic() >= deadline:
                            return fail(f"LinkedIn did not list the uploaded resume within {RESUME_UPLOAD_WAIT_MS // 1000} seconds. "
                                        "It is not uploaded again until LinkedIn shows it.")
                        scope.wait_for_timeout(250)
        current = read()
        verified = match(current, expected_name, target_key) if current else []
        if len(verified) != 1 or not verified[0]["selected"]:
            return fail()
        if sum(c["selected"] for c in current["cards"]) != 1:
            return fail()
        if remember:
            core.kv_set("linkedin_resume_card", {"sha256": digest, "name": verified[0]["name"],
                                                  "value": verified[0]["value"]})
            core.kv_set("linkedin_resume_sha256", digest)
        else:  # the refused upload's pending record must not outlive it
            core.kv_set("linkedin_resume_card", meta)
        core.kv_set("linkedin_resume_upload_blocked", "")
        core.kv_set("linkedin_resume_upload_blocked_meta", {})
        if state is not None:
            state.update(sha256=digest, name=verified[0]["name"], identity=identity(verified[0]))
        if attempted_upload:  # LinkedIn's upload/refusal toast covers the footer and would intercept the Next click
            try:
                scope.evaluate("() => document.querySelectorAll('section:has([data-testid=toasts-title]) [role=alert] button')"
                               ".forEach(b => b.click())")
            except Exception:  # noqa: BLE001 - a toast left in place only delays Next
                pass
        if res.get("resume_action") != "uploaded":
            res["resume_action"] = action
        return True
    except Exception:
        return fail()


def _avature_first_time(page, job, res):
    """Some Avature sites put the resume chooser between Create account and registration."""
    from ats import portals
    from urllib.parse import urljoin
    if (res.get("ats") != "avature" or res.get("dry_run") or res.get("submission_attempted")
            or res.get("status") != "login" or _stop_requested()):
        return
    origin = job.get("_verified_origin") or job["url"]
    posting = portals.identity("avature", origin)
    start = page.url
    if (not posting or not _same_application_origin(origin, start)
            or portals.identity("avature", start) != posting
            or not re.search(r"/Login/?$", urlparse(start).path, re.I)):
        return
    blockers = _blockers(page)
    if blockers["challenge"] or blockers.get("denied"):
        return
    links = set()
    for b in _buttons(page):
        if (b.get("tag") != "a" or not b.get("href") or b.get("cookie") or b.get("disabled")
                or not re.fullmatch(r"(?:create (?:an? |your )?account|register|sign[ -]?up)",
                                    (b.get("text") or b.get("aria") or "").strip(), re.I)):
            continue
        dest = urljoin(start, b["href"])
        parsed = urlparse(dest)
        if (_same_application_origin(origin, dest) and portals.identity("avature", dest) == posting
                and re.search(r"/ApplicationMethods/?$", parsed.path, re.I)
                and parsed.query == "jobId=" + posting[1] and not parsed.fragment):
            links.add(dest)
    if len(links) != 1 or _stop_requested() or page.url != start:
        return
    if not _navigate_initial(page, links.pop(), res):
        return
    settle(page, 4000, 500)
    if _route_changed(job, res, page):
        return
    _dismiss_cookies(page)
    if not _blocked(page, res):
        res.update(status="no_form", reason_code="resume_upload_required",
                   reason="The new applicant path starts with a resume before registration.")


RESUME_STEP_WAIT_S = 45  # a site can take this long to read an uploaded resume
_UPLOAD_GO_RX = re.compile(r"^(?:upload(?: (?:resume|cv|file))?|continue|next|submit|save(?: (?:and|&) continue)?|proceed)\W*$", re.I)
_UPLOAD_REFUSED_RX = re.compile(r"\b(?:file|resume|r[ée]sum[ée]|cv|document|upload)\b[^.\n]{0,80}\b(?:too (?:large|big)|not (?:supported|allowed|accepted|valid|be (?:read|uploaded|processed))|"
                                r"invalid|unsupported|failed|fails?|error|exceeds?|corrupt\w*)|\b(?:invalid|unsupported) (?:file|document|format)|unable to (?:read|upload|process)", re.I)
_WITHOUT_RESUME_RX = re.compile(r"\bwithout (?:an? |my |your )?(?:resume|r[ée]sum[ée]|cv|file)\b|\b(?:upload|add|attach)\b.{0,30}\blater\b|"
                                r"\b(?:apply|enter|fill|continue)\b.{0,30}\bmanual(?:ly)?\b|\bno (?:resume|cv)\b|\bskip\b", re.I)


def _without_resume(page, source, expected) -> str:
    """The page's own "continue without a resume" link of exactly this posting, else ""."""
    from ats import portals
    from urllib.parse import urljoin
    links = set()
    for b in _buttons(page):
        if b.get("tag") != "a" or not b.get("href") or b.get("cookie") or b.get("disabled") or not _WITHOUT_RESUME_RX.search(b.get("text") or b.get("aria") or ""):
            continue
        dest = urljoin(page.url, b["href"]).split("#", 1)[0]
        if dest != page.url.split("#", 1)[0] and _same_application_origin(source, dest) and portals.identity("avature", dest) == expected:
            links.add(dest)
    return links.pop() if len(links) == 1 else ""


def _avature_resume_step(page, job, res, facts):
    """Advance the first-time upload path next to Avature's unrelated existing-user login.

    Only the exact original posting's resume form qualifies. Sending a file is a live
    action, never a preview and never evidence that an application was submitted.
    """
    from ats import portals
    if (res.get("ats") != "avature" or res.get("submission_attempted") or res.get("resume_action")
            or res.get("status") not in ("login", "no_form") or res.get("reason_code") == "posting_mismatch"):
        return False
    source = job.get("_verified_origin") or job["url"]
    start = page.url
    expected = portals.identity("avature", source)
    if (not expected or not _same_application_origin(source, start)
            or portals.identity("avature", start) != expected
            or not re.search(r"/ApplicationMethods/?$", urlparse(start).path, re.I)):
        return False
    blockers = _blockers(page)
    if blockers.get("challenge") or blockers.get("denied"):
        return False
    trigger = page.locator(".uploadResumeTriggerFile, #methodButton--file")
    form = page.locator("form#manualRegisterMethodsForm")
    file = form.locator("input#resumeFile[type=file]:enabled")
    if (trigger.count() != 1 or not trigger.is_visible() or form.count() != 1
            or file.count() != 1 or form.locator("input[type=file],input[type=password]").count() != 1):
        return False
    action = form.evaluate("e => new URL(e.action || location.href, location.href).href")
    if not _same_application_origin(start, action) or portals.identity("avature", action) != expected:
        return False
    if form.locator("input[name=jobId i]").evaluate_all(
            "(els, id) => els.some(e => e.value !== id)", expected[1]):
        return False
    if res.get("dry_run"):
        res.update(status="preview_ready", resume_action="would_upload",
                   reason="The application starts with a resume upload. Preview stopped before sending files.")
        return False
    path = Path(facts.get("resume_path") or "")
    if not path.is_file() or path.suffix.lower() not in {".pdf", ".docx", ".doc"}:
        res.update(status="no_form", reason_code="resume_upload_required",
                   reason="Choose a resume to begin the application. Nothing was submitted.")
        return False
    if _stop_requested() or page.url != start:
        res.update(status="stopped", reason="Application stopped before the resume upload.")
        return False
    res["resume_action"] = "upload_attempted"
    refusal = ""
    try:
        before = _body_text(page)
        file.set_input_files(str(path), timeout=8000)
        settle(page, 5000, 600)
        # The first-time flow must advance without a second upload or a click in the login panel.
        began, pressed = time.monotonic(), False
        while page.url == start and file.count() and trigger.is_visible() and not _stop_requested():
            said = _UPLOAD_REFUSED_RX.search(_new_text(before, _body_text(page)))
            if said:
                refusal = " ".join(said.group(0).split())[:120]
                break
            if time.monotonic() - began > RESUME_STEP_WAIT_S:
                break
            if not pressed and time.monotonic() - began > 3:  # the form's own button, once; never one of the login panel
                go = form.locator("button:enabled,input[type=submit]:enabled,a[role=button]")
                own = [i for i in range(go.count()) if go.nth(i).is_visible()
                       and _UPLOAD_GO_RX.match((go.nth(i).evaluate("e => e.innerText || e.value || ''") or "").strip())]
                pressed = True
                if len(own) == 1:
                    go.nth(own[0]).click(timeout=5000)
            page.wait_for_timeout(500)
        if _route_changed(job, res, page):
            return False
        if page.url != start or not file.count() or not trigger.is_visible():
            res.pop("reason_code", None)
            res.update(status="error", reason="", resume_action="upload_step_advanced")
            return True
    except Exception:  # A navigation during upload can detach the control. Never re-upload.
        if _route_changed(job, res, page):
            return False
        if page.url != start:
            res.update(status="error", reason="", resume_action="upload_step_advanced")
            return True
    if _stop_requested():
        res.update(status="stopped", reason="Application stopped at the resume upload. Nothing was submitted.")
        return False
    try:  # the page's own way on without a file; the form asks for the resume again later
        other = _without_resume(page, source, expected)
        if other and _navigate_initial(page, other, res):
            settle(page, 5000, 600)
            if _route_changed(job, res, page):
                return False
            if page.url != start:
                res.pop("reason_code", None)
                res.update(status="error", reason="", resume_action="upload_later")
                return True
    except Exception:  # noqa: BLE001 - the stop below says what happened
        pass
    res.update(status="no_form", reason_code="resume_upload_required",
               reason="The resume step did not advance" + (f': the site says "{refusal}"' if refusal else "")
               + ". Check the file on the company site. No application was submitted.")
    return False


def apply_one(ctx, job: dict, F: dict, dry: bool, ask=None, shot_dir: Path = SHOTS, step_pause_ms: int = 700, human=None,
              account=None, ask_user=None, platform: str = "career", wait_mail=None) -> dict:
    """Try to apply to one job. Never raises. Result: {status, reason, filled, steps, screenshot}.

    status: applied | already_applied | dry_filled | unconfirmed | unresolved | captcha | login | no_form | error | stopped
    human(page, kind, reason) -> bool: hand a login wall / CAPTCHA to the user (see attention.py) and wait; True = the user
    finished it and the run continues on the same page. None = stop at such pages, as before.
    account(page) -> 'ok' | 'captcha' | 'failed' | 'skipped': sign up / sign in by itself first (account_step.py).
    ask_user(question, options) -> str | None: a required question nothing else can answer is asked in the app.
    wait_mail(host, since) -> {"code", "link"}: a code an ATS emails after Submit (Greenhouse); defaults to the one
    make_account() attaches to `account` (verify_mail.wait_for). On Workday / Greenhouse / Lever / Ashby (ats.detect)
    the ats adapter fills that site's custom widgets each step; every other site keeps the generic behaviour.
    """
    import account_step
    import answer_sources
    import ats
    if platform not in {"career", "linkedin", "naukri"}:
        raise ValueError("unsupported application platform")
    caller_job = job
    job = {**job, "application_method": platform}
    res = {"job_id": job.get("id"), "url": job.get("url"), "status": "error", "reason": "", "filled": 0, "steps": 0,
           "screenshot": "", "dry_run": bool(dry), "application_method": platform, "submission_confirmed": False, "submission_attempted": False,
           "evidence": "", "field_failures": []}
    caller_job["_apply_progress"] = res  # read by selected_apply.timeout_outcome when the job limit interrupts this call
    mark = lambda stage: _report_stage(caller_job, stage)
    kind = ats.detect(job.get("url", "")) if platform == "career" else None
    if kind:
        res["ats"] = kind
    res.update(owner_help=False, model_answered=False)

    def track_help(fn):
        if fn is None:
            return None

        def tracked(*args, **kwargs):
            res["owner_help"] = True
            return fn(*args, **kwargs)
        tracked.accepts_image = bool(getattr(fn, "accepts_image", False))
        if callable(getattr(fn, "many", None)):
            def many(questions):
                res["owner_help"] = True
                return fn.many(questions)
            tracked.many = many
        return tracked

    human, ask_user = track_help(human), track_help(ask_user)
    code_source = wait_mail or getattr(account, "wait_mail", None)
    ask_code = track_help(getattr(account, "ask_code", None))
    challenge = None if dry or code_source is None else getattr(account, "mail_challenge", None)
    held = ExitStack()  # the platform mail lock of an open code challenge (N13), released when this job ends
    page = None
    asked = set()
    opened_pages = set()
    import career_apply_blanks as blanks
    itself = None
    traffic = blanks.Traffic(ctx)  # from before the first page: proof of what a press of Submit sent
    import posting_page
    posting_page.job_of_run.set(job)
    try:  # sites with a cookie from before this attempt may know the visitor (see _known_here)
        hosts = {str(c.get("domain") or "").lower().lstrip(".") for c in ctx.cookies()}
        job["_known_sites"] = {_registrable_domain(h) or h for h in hosts}
        ctx.add_init_script(f"({_STORED_JS})()")
    except Exception:  # noqa: BLE001 - unknown stays unknown: he counts as known everywhere
        pass
    budget = {"left": MAX_USER_QUESTIONS}
    advanced = set()

    def drawer(p, before):  # Naukri's question drawer after its one-click Apply (naukri_questions.py)
        import naukri_questions
        return naukri_questions.answer_drawer(p, F, job, ask=ask, ask_user=ask_user, dry=dry, before=before,
                                              stop=lambda: (ROOT / "data" / "STOP").exists())
    drawer = drawer if platform == "naukri" else None

    form_account = account_step.FormAccount()

    def sign_in_stage() -> None:
        """Nothing of the application is filled or sent while the site asks for an account."""
        if res["submission_attempted"]:
            return
        try:
            mark("sign_in")
        except ValueError:  # selected_apply does not list this stage yet
            mark("form_scan")

    def hand_over(kind: str, reason: str) -> bool:
        if human is None or kind in asked or _stop_requested():
            return False
        asked.add(kind)
        try:
            return bool(human(page, kind, reason))
        except Exception:  # noqa: BLE001 - help that fails is no help; the job just stops as before
            return False

    def own_account() -> str:
        if account is None:
            return "failed"
        try:
            sign_in_stage()
            outcome = account(page) or "failed"
            issue = getattr(account, "last_issue", None)
            if outcome == "failed" and isinstance(issue, str) and issue:
                res["account_issue"] = issue
                if issue == "still_signup_form" and account_step.site_words():
                    res["site_message"] = account_step.site_words()
            return outcome
        except Exception:  # noqa: BLE001 - a broken sign-up page falls back to the user
            return "failed"

    def past_login(reason: str):
        """-> 'account' (the bot got past it), 'human' (the user did), or None."""
        st = own_account()
        if st == "ok":
            return "account"
        if st == "captcha" and hand_over("human_check", "CAPTCHA on the sign-up / sign-in page"):
            if own_account() == "ok":
                return "account"
        issue = str(res.get("account_issue") or "")
        if issue == "signup_in_progress":
            return None  # another job makes this account right now: this one is tried again, the owner is not asked
        for offer in (True, False):  # the second request comes only after "create one for me" did not work
            if not offer:
                asked.discard("login")
            sign_in_stage()
            caller_job["_sign_in_ask"] = {"issue": issue, "offer": offer and account is not None and issue != "account_exists"}
            done = hand_over("login", reason)
            caller_job.pop("_sign_in_ask", None)
            if "login" in asked and _stop_requested():
                res.update(status="stopped", reason="kill switch requested while the site waited for a sign-in")
                return None
            if elsewhere := caller_job.pop("_sign_in_elsewhere", None):
                res.update(account_issue="other_site_unfinished", sign_in_site=elsewhere)
            if not caller_job.pop("_create_account", None):
                return "human" if done else None
            st = own_account()
            if st == "ok" or st == "captcha" and hand_over("human_check", "CAPTCHA on the sign-up / sign-in page") and own_account() == "ok":
                return "account"
            issue = str(res.get("account_issue") or "")
        return None
    try:
        mark("navigation")
        page = ctx.new_page()
        opened_pages.add(page)
        entry = ats.entry_url(kind, job["url"])
        opened = _navigate_initial(page, entry, res)
        if (not opened and res.get("reason_code") == "access_denied"
                and res.get("application_method", "career") == "career"):
            gh_url = _fallback_greenhouse_from_403(entry, job)
            if _stop_requested():
                res.pop("reason_code", None)
                res.update(status="stopped", reason="kill switch requested before opening posting")
                return res
            if gh_url:
                import selected_apply
                blocked = selected_apply.reserve_redirect(job, gh_url, dry=bool(dry))
                if blocked:
                    res.pop("reason_code", None)
                    res.update(blocked)
                    return res
                if _stop_requested():
                    res.pop("reason_code", None)
                    res.update(status="stopped", reason="kill switch requested before opening posting")
                    return res
                gh_refusal = _navigation_url_refusal(gh_url)
                if gh_refusal:
                    res.update(status="error", reason_code="unsafe_url", reason=gh_refusal)
                    return res
                try:
                    response = page.goto(gh_url, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT_MS)
                except Exception:  # Keep the original access denial if the fallback fails.
                    return res
                if response is not None and response.status < 400:
                    job["_verified_origin"] = gh_url
                    res.pop("reason_code", None)
                    res.update(verified_url=gh_url, ats="greenhouse", reason="")
                    opened = True
        if opened:
            settle(page)
            if _route_changed(job, res, page, shot_dir=shot_dir):
                return res
            _dismiss_cookies(page)
            page, scope, descs = _reach_form(ctx, page, job, res, drawer=drawer, on_stage=mark)
        else:
            scope, descs = None, []
        if page not in opened_pages:
            opened_pages.add(page)
        if scope is None and platform == "career" and res.get("ats") == "avature":
            import site_accounts
            store = site_accounts.account_key(page.url, urlparse(page.url).hostname or "")
            claim = site_accounts.open_claim(store) or {}
            saved = (site_accounts.get(store) or claim.get("sent") and not claim.get("tested") or site_accounts.owner_managed(page.url)) if not dry and account else None
            # Existing applicants use their saved login instead of starting a second registration.
            if not saved:
                if account is not None and not dry:
                    _avature_first_time(page, job, res)
                if _avature_resume_step(page, job, res, F):
                    page, scope, descs = _reach_form(ctx, page, job, res, check_title=False, drawer=drawer, on_stage=mark)
                    opened_pages.add(page)

        def _open_portal_signin() -> bool:
            if res.get("ats") == "workday":
                try:
                    btn = page.locator("[data-automation-id='utilityButtonSignIn']").first
                    if btn.is_visible(timeout=2000):
                        btn.click(timeout=5000)
                        settle(page, 4000, 600)
                        b_wd = _blockers(page)
                        import account_step
                        if b_wd.get("password") or _login_required(page, b_wd) or account_step._email_only_scope(page)[0] is not None:
                            return True
                except Exception:  # noqa: BLE001
                    pass
            try:
                cands = [
                    b for b in _buttons(page)
                    if not b.get("disabled") and not b.get("cookie")
                    and _SIGN_IN_ONLY_RX.match((b.get("text") or b.get("aria") or "").strip())
                ]
                if not cands:
                    return False
                import account_step
                import site_accounts
                from urllib.parse import urljoin
                host = urlparse(page.url).hostname or ""
                key = site_accounts.account_key(page.url, host)
                saved = site_accounts.get(key) or site_accounts.pending(key) or site_accounts.owner_managed(page.url)
                cands = [b for b in cands if account_step._account_action(b)
                         and (not b.get("href") or _same_application_origin(page.url, urljoin(page.url, b["href"])))]
                preferred = [b for b in cands if bool(re.search(
                    r"create|register|sign[ -]?up", (b.get("text") or b.get("aria") or ""), re.I)) == (not saved)]
                pick = preferred or cands
                if len(pick) != 1:
                    return False
                _click_button(page, pick[0])
                settle(page, 4000, 600)
                if _route_changed(job, res, page):
                    return False
                b_after = _blockers(page)
                return bool(b_after.get("password") or _login_required(page, b_after) or account_step._email_only_scope(page)[0] is not None)
            except Exception:  # noqa: BLE001
                return False

        if (scope is None and not dry and platform == "career"
                and res.get("status") == "no_form" and res.get("reason_code") == "account_required"
                and not res["submission_attempted"] and account is not None and not _stop_requested()
                and not _blockers(page).get("challenge") and not _blockers(page).get("denied")):
            if _open_portal_signin():
                res.pop("reason_code", None)
                res.update(status="login", reason="needs an account / login")

        def form_from_here():
            """The form after a sign-in: from the page it ended on, else from the posting. Career portals often end a
            sign-in on their own home page (Candidate Home), or on another host. -> (page, scope, descs)"""
            now, found, fields = _reach_form(ctx, page, job, res, check_title=False, drawer=drawer, on_stage=mark)
            opened_pages.add(now)
            if (found is None and platform == "career" and not res["submission_attempted"]
                    and res.get("status") not in ("login", "captcha", "already_applied", "applied")
                    and not _stop_requested() and now.url.split("#", 1)[0] != entry.split("#", 1)[0]
                    and not res.get("resume_action") and not _blockers(now).get("password")):
                try:
                    now.goto(entry, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT_MS)
                    settle(now, 6000, 700)
                    _dismiss_cookies(now)
                    res.pop("reason_code", None)
                    res.update(status="error", reason="")
                    now, found, fields = _reach_form(ctx, now, job, res, check_title=False, drawer=drawer, on_stage=mark)
                    opened_pages.add(now)
                except Exception:  # noqa: BLE001 - the stop below says where it ended
                    pass
            return now, found, fields

        if scope is None and res["status"] in ("login", "captcha") and not res["submission_attempted"]:
            # Validate the destination before any automated account action. A manual-only
            # handoff can also be requested when the initial navigation did not complete.
            if account is not None and _route_changed(job, res, page):
                return res
            ok = past_login(res["reason"]) if res["status"] == "login" else hand_over("human_check", res["reason"])
            if ok:
                settle(page, 6000, 700)
                res.pop("account_issue", None)
                _dismiss_cookies(page)
                if res.get("reason_code") == "human_verification":
                    res.pop("reason_code")
                res.update(status="error", reason="")
                page, scope, descs = form_from_here()
                # A sign-up that ends on "now sign in": the posting asks again, and the saved login is there now.
                if (scope is None and res.get("status") == "login" and ok == "account" and not res["submission_attempted"]
                        and not res.get("resume_action") and not _stop_requested() and own_account() == "ok"):
                    settle(page, 6000, 700)
                    res.pop("account_issue", None)
                    res.update(status="error", reason="")
                    page, scope, descs = form_from_here()
                if scope is None:
                    b_after = _blockers(page)
                    if res.get("status") == "login":
                        import account_step
                        if account_step.in_account_recovery(page.url, b_after.get("body", "")):
                            res["account_issue"] = "password_recovery"
                        elif b_after.get("password"):
                            res["account_issue"] = "password_still_present"
                    path_after = urlparse(getattr(page, "url", "") or "").path[:120]
                    res["post_login_note"] = (
                        f"kind={ok} status={res.get('status')} reason_code={res.get('reason_code') or ''} "
                        f"has_pw={bool(b_after.get('password'))} path={path_after}"
                    )
                    print(
                        f"ACCOUNT_POST_LOGIN {res['post_login_note']}",
                        flush=True,
                    )
        def needs_agreement(attempted: bool, text: str = "") -> dict:
            """An agreement page is the owner's to accept (contract P7)."""
            text = text or _agreement(page)
            res.update(status="unresolved", reason_code="consent_required", submission_attempted=attempted,
                       reason=f'The site asks you to accept "{text}" before the form goes on. The bot does not accept it for you. '
                              + ("" if attempted else "Nothing was sent. ") + "Open the posting, read it, and apply there or retry.")
            return res
        gate = _consent_place(page, F) if scope is None and platform == "career" and res["status"] == "no_form" and not _agreement(page) else ""
        if gate:
            return needs_agreement(res["submission_attempted"] and not traffic.nothing_sent(), gate)
        if scope is None and platform == "career" and res["status"] == "no_form" and _agreement(page):
            return needs_agreement(res["submission_attempted"] and not traffic.nothing_sent())
        if scope is None:
            return res

        step = 0
        replans, plans, seen_questions = 0, 0, set()
        list_answers: dict = {}  # text box -> the entry of the site's own list the owner chose
        digits_only: set = set()  # text boxes that threw the words of an amount away
        dropped: set = set()     # text boxes whose typed answer the page threw away: they wait for an entry of a list

        def plan_anew(fields: list[dict], when: str) -> bool:
            """The form changed after it was filled: plan the step again. A new question may come up to MAX_PLANS times; a
            form that keeps changing without one never comes to rest (then res says so)."""
            nonlocal replans, plans
            shown = {_question_key(d) for d in fields}
            plans += 1
            replans += 0 if shown - seen_questions else 1
            seen_questions.update(shown)
            if replans <= 3 and plans < blanks.MAX_PLANS:
                return True
            res.update(status="unresolved", reason_code="unstable_form", reason=f"Form fields kept changing after {when}; manual review required")
            return False
        resume_states = {}
        import career_apply_upload
        form_states: dict[int, career_apply_upload.FormState] = {}
        resume_sent, resume_refused, refused_final = False, "", False
        ats_rounds: dict[tuple, int] = {}
        refusals, blank_rounds, late_rounds = blanks.Refusals(), {}, 0
        opened: dict[int, list] = {}  # step -> the closed sections opened there

        def needs_answers(fields: list[dict], reason: str, code: str = "input_required") -> dict:
            """Stop before anything is sent: exactly these fields still need the owner. Retried once they are answered."""
            return _stop_for_answers(res, fields, job, reason, code)

        def refused_again(press, before_text: str) -> str:
            """After a press with no result: "" = not proven, "again" = correct the named fields, "stop" = res says which."""
            fields = press.refused(_new_text(before_text, _body_text(page))) if press else []
            if not fields:
                return ""
            res["submission_attempted"] = False  # proven: the page rejected the form and no request carried it away
            res["refused_submits"] = refusals.count + 1
            seen_before = refusals.count >= blanks.MAX_REFUSALS
            refusals.add(fields)
            print(f"FORM_REFUSED fields={len(fields)} round={refusals.count}", flush=True)
            if seen_before:
                needs_answers(fields, "The form did not accept these fields: ")
                return "stop"
            blanks.require(scope, refusals.values)
            res.update(status="error", reason="", reason_code="")
            return "again"

        def sent_itself() -> bool:
            """The page sent the application while it was being filled, without a press: never press after that."""
            if platform != "career" or res["submission_attempted"] or not traffic.alone:
                return False
            left = traffic.left_alone(page.url, [F.get("email"), F.get("first"), F.get("last")])
            said = _finished(step_text["was"], _body_text(page)) if left else ""
            if left != "sent" and not said:
                return False
            res.update(submission_attempted=True, maybe_sent=True, reason_code="", status="unconfirmed",
                       reason="The site sent the application by itself while the form was being filled. The bot did not press Submit.")
            if said and not _this_form(scope):
                res.update(status="applied", submission_confirmed=True, evidence=said, confirmation_url=page.url)
            return True
        itself, step_text = sent_itself, {"step": -1, "was": ""}

        def sent_with(evidence: str) -> dict:
            if platform == "career" and step_hash and filled_items:
                form_layouts.record_step(kind or "", step_host, step_hash,
                                         form_layouts.build_form_recipe(descs, filled_items, submit, nav_kind="submit"), status="applied")
            res.update(status="applied", reason="new application confirmation shown", submission_confirmed=True,
                       evidence=evidence, confirmation_url=page.url)
            return res
        sign_in_instead = False

        def account_refused(before_text: str) -> bool:
            """The form did not go on because of the account it makes. True: go through the step again."""
            nonlocal sign_in_instead
            verdict = form_account.after(page, before_text) if platform == "career" and not dry else ""
            sign_in_instead = verdict == "exists"
            return verdict in ("exists", "rule")
        save_retried: set[int] = set()
        while step < MAX_STEPS:
            res["steps"] = step + 1
            mark("form_scan")
            if platform == "career" and step_text["step"] != step:
                step_text.update(step=step, was=_body_text(page))
                traffic.alone.clear()
            if (ROOT / "data" / "STOP").exists():
                res.update(status="stopped", reason="kill switch requested before submission")
                return res
            if _route_changed(job, res, page, scope, shot_dir=shot_dir):
                return res
            if platform == "career":
                # Late CMP banners, unfinished-draft dialogs, or pure Data Privacy modals can appear on any form step.
                _continue_unfinished_dialog(page)
                _dismiss_blocking_modal(page)
            kind = res.get("ats")  # a verified redirect to Workday / Greenhouse / Lever / Ashby switches to its adapter
            b = _blockers(page)
            if b["challenge"]:
                if hand_over("human_check", "Human check on the form"):
                    continue
                res.update(status="captcha", reason_code="human_verification",
                           reason=f"Human check: apply by hand ({page.url})")
                return res
            if platform == "career" and not dry and not sign_in_instead and b["password"]:
                typed = form_account.fill(page, F)
                sign_in_instead = typed == "sign_in"
                if typed == "failed":
                    res.update(status="login", account_issue=form_account.issue, reason="the form asks to create an account / log in")
                    return res
            if sign_in_instead or _login_required(page, b):
                sign_in_instead = False
                if res["submission_attempted"]:
                    res.update(status="unconfirmed", reason="Login required after a possible submission; review before retrying")
                    return res
                how = past_login("the form asks to create an account / log in")
                if how == "account":  # the bot signed up / in: the page moved on, find the form again
                    settle(page, 6000, 700)
                    res.update(status="error", reason="")
                    page, scope, descs = form_from_here()
                    if scope is None:
                        b_after = _blockers(page)
                        print(
                            f"ACCOUNT_POST_LOGIN kind=account status={res.get('status')} "
                            f"reason_code={res.get('reason_code') or ''} has_pw={bool(b_after.get('password'))}",
                            flush=True,
                        )
                        return res
                    continue
                if how == "human":
                    settle(page)
                    scope = _find_form(page)[0] or scope
                    continue
                if res["status"] != "stopped":
                    res.update(status="login", reason="the form asks to create an account / log in")
                return res
            job_ctx = job
            if kind and not job.get("page_text"):
                job_ctx = dict(job, page_text=_salary_context_text(page))  # ATS dropdowns share the page-text salary context
            if kind:
                unanswered = ats.prepare(kind, scope, F, job_ctx, ask)
                if unanswered:
                    opts_map = job_ctx.get("_missing_options") or job.get("_missing_options") or {}
                    synthetic = [
                        {
                            "kind": "select" if opts_map.get(lbl) else "text",
                            "label": lbl,
                            "name": lbl,
                            "required": True,
                            "options": [{"text": str(o), "value": str(o)} for o in (opts_map.get(lbl) or [])],
                        }
                        for lbl in unanswered
                    ]
                    others = _open_questions(scope, F, job_ctx, ask, unanswered)  # the rest of the page is asked with them
                    answered = 0
                    if ask_user is not None and budget["left"] > 0:
                        answered = _ask_missing(synthetic + others, F, job_ctx, ask_user, budget, all_descs=synthetic + others)
                    if not answered:
                        _refresh_answers(F, job)  # a late answer, or one given for another job
                    known = [d["label"] for d in synthetic if _answered_now(d, F, job_ctx)]
                    # Run the adapter again with the answers. A set of questions that stays open twice is a control problem.
                    if (answered or known) and ats_rounds.get(tuple(unanswered), 0) < 2:
                        ats_rounds[tuple(unanswered)] = ats_rounds.get(tuple(unanswered), 0) + 1
                        continue
                    open_now = [d for d in others if not _answered_now(d, F, job_ctx)]
                    try:
                        import form_qa
                        for label in unanswered:
                            form_qa.record_unanswered(label, opts_map.get(label, []), job.get("company", ""),
                                                      location=job.get("location", ""), job_url=job.get("url", ""),
                                                      job_id=job.get("id"), job_title=job.get("title", ""))
                    except Exception:  # noqa: BLE001 - bookkeeping must not change the result
                        pass
                    _record_unfilled_questions(open_now, job)
                    names = list(unanswered) + [_field_name(d) for d in open_now]
                    res["field_failures"] += [u[:120] for u in names if u[:120] not in res["field_failures"]]
                    res.update(status="unresolved", reason_code="ats_unanswered",
                               missing_questions=names,
                               missing_fields=[{"label": str(u)[:300], "kind": "select" if opts_map.get(u) else "text",
                                                "options": [str(o)[:120] for o in opts_map.get(u) or []][:60]} for u in unanswered]
                               + _missing_fields(open_now),
                               reason=f"required {kind.title()} fields not answerable: " + "; ".join(u[:60] for u in unanswered[:5])
                               + (" (the form did not take your answer to: " + "; ".join(u[:60] for u in known[:5]) + ")" if known else ""))
                    return res
            resume_state = resume_states.setdefault(step, {})
            resume_step = _linkedin_resume_step(scope, F, dry, res, resume_state, ask_user=ask_user) if platform == "linkedin" else None
            if resume_step is False:
                return res
            blanks.wait_quiet(scope)  # an earlier answer can bring up its question a moment later
            if platform == "career" and blanks.open_section(scope, opened.setdefault(step, [])):
                blanks.wait_quiet(scope)
            descs = _this_form(scope)
            if platform == "career" and _several_forms(descs):
                res.update(status="unresolved", reason_code="several_forms",
                           reason="The page shows several forms and it is not clear which one is the application. Nothing was filled or sent.")
                return res
            seen_questions.update(_question_key(d) for d in descs)
            if platform == "career":
                import career_apply_popup
                career_apply_popup.read_options(scope, descs, lambda d: d.get("required") or intent(d))
                if any(d.get("widget") == "popup_list" for d in descs):
                    _mouse_away(page)
            if platform != "career":
                descs = [d for d in descs if not d.get("chooser")]
            form_state = form_states.setdefault(step, career_apply_upload.FormState())
            keep_resume = False
            if platform == "career" and not resume_sent:
                slot_result = _current_resume_in_slot(page, scope, F, dry, res, form_state, job, ask_user)
                if slot_result == "stop":
                    return res
                if slot_result == "again":
                    resume_sent = True
                    page.wait_for_timeout(300)
                    continue
                keep_resume = slot_result == "keep"
            if kind == "workday":
                from ats import workday
                if not workday.national_phone_fields(scope, descs, F):
                    res.update(status="unresolved", reason_code="input_required",
                               reason="The Workday phone code does not match your saved number. Check the country phone code.")
                    return res
            import form_layouts
            step_host = form_layouts.normalize_host(page.url)
            step_hash = form_layouts.form_fingerprint(kind or "", step_host, descs) if platform == "career" else ""
            step_recipe_hit = None
            if platform == "career" and step_hash:
                step_recipe_hit = form_layouts.lookup(kind or "", step_host, step_hash, step_kind="form")
                if step_recipe_hit:
                    res["layout_cache_hit"] = True
            filled_items = []
            plan, bad, missing = [], [], []
            preview_upload = False
            if not job_ctx.get("page_text") and any(intent(d) in ("expected_ctc", "current_ctc", "min_ctc") for d in descs):
                job_ctx = dict(job, page_text=_salary_context_text(page))  # exclude unselected currency <select> options
            if "documents" not in F:
                try:
                    import documents as _docs
                    F = dict(F, documents=_docs.vault_paths())
                except Exception:  # noqa: BLE001
                    pass
            F_plan = _with_group_saved_yes(F, descs)
            if ask is not None:
                _read_foreign_labels(descs, job)
                prepare_asker([d for d in descs if d.get("kind") != "file"], F_plan, job_ctx, ask)
            for d in descs:
                if platform == "career" and career_apply_upload.is_file_choice(d) and (resume_sent or keep_resume):
                    continue  # which saved file is sent was settled in the resume slot
                if resume_step and d.get("linkedin_resume") or platform != "career" and d.get("widget") == "popup_list":
                    continue
                if _question_key(d) in digits_only:
                    d["type"] = "number"  # seen while filling: this box throws letters away
                act, val, note = decide(d, F_plan, job_ctx, ask)
                d["said_by"] = (note, getattr(ask, "source", ""))
                if act == "fill" and _question_key(d) in list_answers:
                    val = list_answers[_question_key(d)]
                if _question_key(d) in dropped:
                    d["slow_list"] = True
                fname = Path(str(val)).name.strip().lower() if val else ""
                lbl_l = (d.get("label") or "").lower()
                already_replace = (
                    not d.get("required")
                    and bool(fname)
                    and bool(re.search(rf"(?<![a-z0-9._-]){re.escape(fname)}(?![a-z0-9._-])", lbl_l))
                    and bool(re.search(r"\breplace\b", lbl_l))
                )
                if act == "upload" and intent(d) == "resume" and (d.get("resume_done") or already_replace) and _resume_still_held(scope, d, val):
                    continue  # a dropzone that already holds the resume (or cleared its input after parsing)
                if (act == "upload" and platform == "career" and intent(d) == "resume"
                        and (keep_resume or res.get("resume_replaced") and career_apply_upload.in_current_slot(scope, d, val))):
                    continue  # the slot holds the resume the owner wants there
                if act == "upload" and platform == "career":
                    turn = form_state.turn(scope, d, val)
                    if turn == "dropped" and d.get("required") and intent(d) == "resume":
                        res.update(status="unresolved", reason_code="resume_upload_failed",
                                   reason=_resume_not_sent(d, "the site removed the file again after two uploads"))
                        return res
                    if turn != "go":
                        continue
                if platform == "linkedin" and act == "upload":
                    if resume_step:  # the resume step already chose the resume; a second resume control is unexpected
                        res.update(status="unresolved", reason_code="resume_not_selected",
                                   reason="LinkedIn upload control was not verified; manual review required")
                        return res
                    if dry:  # a preview never uploads: LinkedIn keeps every uploaded file as a saved resume
                        res.update(resume_action="would_upload", resume_filename=Path(val).name)
                        preview_upload = preview_upload or bool(d.get("required"))
                        continue
                    # A live run on a page the resume step does not know keeps the plain upload below.
                if act == "unresolved":
                    bad.append(f"{(d.get('label') or d.get('name') or d['kind'])[:60]} ({note})")
                    missing.append(d)
                elif act != "skip":
                    plan.append((d, act, val))
            if bad:
                captcha_missing = [d for d in missing if intent(d) == "captcha"]
                other_missing = [d for d in missing if intent(d) != "captcha"]
                # Always ask owner approval before attaching sensitive 'ask'-tier vault documents (payslips/offer/relieving).
                if ask_user is not None and not dry and other_missing:
                    from career_apply_fields import file_doc_intent
                    import documents as _docs
                    approved_any = False
                    for md in other_missing:
                        if md.get("kind") != "file" or intent(md) == "resume":
                            continue
                        dkey = file_doc_intent(md.get("label") or md.get("name") or "")
                        if not dkey or _docs.tier_of(dkey) != "ask":
                            continue
                        entry = (F.get("documents") or {}).get(dkey)
                        if not entry or not entry.get("path") or dkey in (F.get("_approved_docs") or set()):
                            continue
                        if budget["left"] <= 0:
                            break
                        budget["left"] -= 1
                        spec_lbl = (_docs.DOC_TYPES.get(dkey) or {}).get("label") or dkey
                        prompt = (
                            f"Attach {entry.get('filename') or spec_lbl} ({spec_lbl}) "
                            f"for {job.get('title') or 'this role'} at {job.get('company') or 'this employer'}?"
                        )
                        try:
                            reply = str(ask_user(prompt, ["Yes", "No"]) or "").strip().casefold()
                        except Exception:  # noqa: BLE001
                            reply = ""
                        if reply in ("yes", "y", "approve", "allow", "attach"):
                            approved_set = set(F.get("_approved_docs") or ())
                            approved_set.add(dkey)
                            F = dict(F, _approved_docs=approved_set)
                            approved_any = True
                    if approved_any:
                        continue
                if other_missing:
                    if ask_user is not None:
                        _probe_combobox_options(scope, other_missing)
                    if ask_user is not None and _ask_missing(other_missing, F, job_ctx, ask_user, budget, all_descs=descs):
                        continue  # the user answered in the app: plan this step again with the answers
                    _refresh_answers(F, job)  # answered a moment too late, or for another job
                    if late_rounds < 2 and any(_answered_now(d, F, job_ctx) for d in other_missing):
                        late_rounds += 1
                        continue
                    try:
                        import form_qa
                        from career_apply_decide import _checkbox_option_text, _group_checkbox_members
                        groups = _group_checkbox_members(descs)
                        recorded_groups = set()
                        for d in other_missing:
                            if d["kind"] == "file" or intent(d) == "marketing":
                                continue
                            grp = (d.get("group") or "").strip()
                            if d["kind"] == "checkbox" and grp and grp in groups:
                                if grp in recorded_groups:
                                    continue
                                recorded_groups.add(grp)
                                opts = [_checkbox_option_text(m) for m in groups[grp] if _checkbox_option_text(m)]
                                form_qa.record_unanswered(grp, opts, job.get("company", ""),
                                                          location=job.get("location", ""), job_url=job.get("url", ""),
                                                          job_id=job.get("id"), job_title=job.get("title", ""),
                                                          multi=True)
                                continue
                            raw_lbl = d.get("label") or d.get("name") or ""
                            clean_lbl = raw_lbl.split("|")[0].strip() if d.get("widget") == "chip_list" and "|" in raw_lbl else raw_lbl
                            form_qa.record_unanswered(clean_lbl,
                                                      [o.get("text", "") for o in d.get("options") or [] if not o.get("placeholder")],
                                                      job.get("company", ""), group=grp,
                                                      location=job.get("location", ""), job_url=job.get("url", ""),
                                                      job_id=job.get("id"), job_title=job.get("title", ""),
                                                      multi=bool(d.get("multi")))
                    except Exception:  # noqa: BLE001 - bookkeeping must not change the result
                        pass
                    res["missing_fields"] = _missing_fields(other_missing)
                    res.update(status="unresolved", reason="required fields not answerable: " + "; ".join(bad[:5]) +
                               " (answer in the app under form_questions; employer-specific answers stay with this company)")
                    return res
                if captcha_missing:
                    import attention
                    cd = captcha_missing[0]
                    png, img_sig = _capture_captcha_image(page, scope, cd)
                    if ask_user is None or not png:
                        res.update(status="captcha", reason_code="human_verification",
                                   reason=f"Human check: apply by hand ({page.url})")
                        return res
                    raw_label = (cd.get("label") or cd.get("name") or "Captcha").split("|")[0].strip()
                    prompt = (f"Captcha: {raw_label}" if raw_label and raw_label.lower() != "captcha"
                              else "Type the characters shown in the captcha image")
                    reloaded = {"yes": False}
                    start_url = page.url

                    def _on_load(_p):
                        reloaded["yes"] = True

                    page.on("load", _on_load)
                    try:
                        with attention.question_meta(key="", qtype="captcha", image=png):
                            if getattr(ask_user, "accepts_image", False):
                                raw_reply = ask_user(prompt, [], image=png)
                            else:
                                raw_reply = ask_user(prompt, [])
                    finally:
                        try:
                            page.remove_listener("load", _on_load)
                        except Exception:  # noqa: BLE001
                            pass
                    reply = str(raw_reply if raw_reply is not None else "").strip()
                    if not reply or _stop_requested() or reloaded["yes"] or page.url != start_url:
                        res.update(status="captcha", reason_code="captcha_timeout",
                                   reason="Captcha not answered in time")
                        return res
                    cur_info = None
                    try:
                        cur_info = scope.evaluate(_CAPTCHA_CLIP_JS, cd["i"])
                    except Exception:  # noqa: BLE001
                        cur_info = None
                    if not cur_info or (img_sig and str(cur_info.get("sig") or "") != img_sig):
                        res.update(status="captcha", reason_code="captcha_timeout",
                                   reason="Captcha not answered in time")
                        return res
                    loc = scope.locator(f'[data-ajs="{cd["i"]}"]').first
                    loc.fill(reply, timeout=6000)
                    try:
                        loc.evaluate("""e => {
                          for (const ev of ['input', 'change', 'keyup']) {
                            e.dispatchEvent(new Event(ev, {bubbles: true}));
                          }
                          e.blur();
                        }""", timeout=2000)
                        page.wait_for_timeout(200)
                    except Exception:  # noqa: BLE001
                        pass
                    if loc.input_value() != reply:
                        res.update(status="captcha", reason_code="captcha_timeout",
                                   reason="Captcha not answered in time")
                        return res
                    loc.evaluate("e => e.setAttribute('data-ajs-captcha-answered', '1')")
                    continue
            if platform == "career":  # the resume first: sites parse it and rewrite the other fields
                plan.sort(key=lambda p: not (p[1] == "upload" and intent(p[0]) == "resume"))
            uploads_left = sum(act == "upload" and intent(d) == "resume" for d, act, _ in plan) if platform == "career" else 0
            if platform == "career":
                _close_layer(page, scope, descs)  # a window that opened over the form before anything was filled
            plan_again = False
            stuck: list[tuple[dict, list, str]] = []  # required boxes that took no answer: (field, entries of its list, why)
            filling_at: tuple = ()

            def still_here() -> bool:  # the page or frame can move on by itself at any moment; res says why it may not be filled
                nonlocal filling_at
                frame_url = "" if scope is None or scope is page else str(getattr(scope, "url", "") or "")
                now_at = (page.url, frame_url)
                if platform == "career" and now_at != filling_at:
                    checked = _checked_address(job, res, page, scope, shot_dir)
                    filling_at = (checked, frame_url) if checked else ()
                return platform != "career" or bool(filling_at)
            form_state.still_here = still_here
            for d, act, val in plan:
                if not still_here():
                    return res
                if act == "upload" and _stop_requested():  # the switch keeps files off the employer's server too
                    res.update(status="stopped", reason="kill switch requested before submission")
                    return res
                why: dict = {}
                resume_slot = platform == "career" and act == "upload" and intent(d) == "resume"
                if resume_slot and form_state.rerenders < 3 and not scope.locator(f'[data-ajs="{d["i"]}"]').count():
                    form_state.rerenders += 1  # an earlier upload rebuilt this slot
                    plan_again = True
                    break
                done = _apply_action(scope, d, act, val, F, why=why)
                if (platform == "career" and act == "fill" and not done and not why.get("error") and not why.get("options")
                        and not d.get("widget") and d.get("role") != "combobox"):
                    page.wait_for_timeout(500)  # typed, then cleared or rewritten by the page at that moment: once more
                    done = _apply_action(scope, d, act, val, F, why=why)
                if platform == "career" and act == "upload":
                    form_state.uploaded(d, val, done)
                    if resume_slot:
                        uploads_left -= 1
                        resume_sent = resume_sent or done
                        if done:
                            F["_uploaded_doc"] = "resume"
                        if done and not dry:
                            career_apply_upload.note_resume_on_site(scope, val)
                        if not done and not career_apply_upload.PARSER_SLOT_RX.search(d.get("label") or ""):
                            resume_refused = _resume_not_sent(d, why.get("reason", ""))
                    else:
                        F.pop("_uploaded_doc", None)
                elif platform == "career" and done:
                    form_state.remember(d, act, val)
                elif (platform == "career" and form_state.rerenders < 3
                      and not scope.locator(f'[data-ajs="{d["i"]}"]').count()):
                    form_state.rerenders += 1  # the page rebuilt this field while the step was being filled
                    page.wait_for_timeout(400)
                    plan_again = True
                    break
                if done:
                    res["filled"] += 1
                    if not dry:
                        answer_sources.filled(d, act, F, job)
                    vmode = ("sibling_count" if d.get("widget") == "chip_list"
                             else "upload" if act == "upload"
                             else "checked" if act in ("check", "radio")
                             else "readback")
                    filled_items.append({"desc": d, "act": act, "verified": True, "verify_mode": vmode})
                    if act == "upload" and intent(d) == "resume":
                        _dismiss_blocking_modal(page)
                        _mark_resume_done(scope, d)
                        _tag_resume_box(scope)
                else:
                    filled_items.append({"desc": d, "act": act, "verified": False, "verify_mode": "failed"})
                    if platform == "career" and step_recipe_hit and d.get("required"):
                        form_layouts.record_failure(kind or "", step_host, step_hash, "form", status="field_failed")
                    res["field_failures"].append((d.get("label") or d.get("name") or d["kind"])[:120])
                    why["error"] = why.get("error") or why.get("first_error") or "not_verified"
                    why["required"] = bool(d.get("required"))
                    if platform == "career" and act == "fill" and (career_apply_upload._shown(scope, d) or "").strip():
                        if not why.get("error"):  # a slow page is no site that replaces values
                            why.setdefault("reason", "the site shows another value than your answer")
                        form_state.remember(d, act, val, failed=True)  # an optional one is tried again, and never sent like this
                    if platform == "career" and act == "fill" and _AMOUNT_IN_WORDS_RX.fullmatch(str(val)) and _question_key(d) not in digits_only:
                        digits_only.add(_question_key(d))  # "1800000 INR per year" became "1800000": a bare number is his to give
                        try:
                            scope.locator(f'[data-ajs="{d["i"]}"]').first.fill("", timeout=3000)
                        except Exception:  # noqa: BLE001 - the box is read again anyway
                            pass
                        form_state.forget(d)
                        plan_again = True
                        break
                    choices = why.pop("options", None)
                    res.setdefault("field_failure_detail", []).append(why)
                    print("FIELD_FAIL " + " ".join(f"{k}={v}" for k, v in why.items()), flush=True)  # never the answer
                    if d.get("required"):
                        failed_loc = scope.locator(f'[data-ajs="{d["i"]}"]').first
                        blocking_modal = _describe_blocking_modal(page) if _is_cookie_overlay_blocking(failed_loc) else ""
                    else:
                        blocking_modal = ""
                    if blocking_modal:
                        res.update(status="unresolved", reason_code="blocked_by_modal",
                                   reason=f"Blocked by dialog on the form: {blocking_modal}")
                        return res
                    if act == "upload" and d.get("required") and intent(d) == "resume":
                        # B45 (job 729): never press Submit without the resume; nothing was sent, so Retry stays open.
                        res.update(status="unresolved", reason_code="resume_upload_failed",
                                   reason=_resume_not_sent(d, why.get("reason", "")))
                        return res
                    if d.get("required"):  # the other answers still go in; what is open is asked once, at the end of the step
                        stuck.append((d, choices or [], str(why.get("reason") or "")))
                if resume_slot and uploads_left == 0 and form_state.rerenders < 3 and form_state.changed(descs, _this_form(scope)):
                    form_state.rerenders += 1  # the site parsed it: fields were added, filled or rebuilt
                    plan_again = True
                    break
            if plan_again:
                continue
            if stuck:
                for d, choices, _ in stuck:
                    if not choices or ask_user is None or _question_key(d) in list_answers or budget["left"] <= 0:
                        continue
                    budget["left"] -= 1
                    entry = _ask_for_entry(d, choices, job, F, ask_user)
                    if not entry:
                        break  # nobody is there: do not wait again for every box
                    list_answers[_question_key(d)] = entry
                    plan_again = True
                if plan_again:
                    continue
                hard = next((x for x in stuck if not x[1]), None)
                if hard is None:
                    return needs_answers([dict(d, options=[{"text": o, "value": o} for o in choices], value="") for d, choices, _ in stuck],
                                         "The site accepts only an entry of its own list here: ")
                res.update(status="unresolved", reason=f"could not fill required field {(hard[0].get('label') or hard[0]['kind'])[:300]}"
                           + (f": {hard[2]}" if hard[2] else ""),
                           missing_fields=_missing_fields([dict(d, options=[{"text": o, "value": o} for o in choices] or d.get("options") or []) for d, choices, _ in stuck]))
                return res
            if platform == "career":
                _leave_field(scope)
            page.wait_for_timeout(step_pause_ms)
            if _blocked(page, res):
                if res["status"] == "captcha" and hand_over("human_check", res["reason"]):
                    settle(page)
                    if _blocked(page, res):
                        return res
                    res.update(status="error", reason="", reason_code="")
                else:
                    return res
            if preview_upload:  # the form cannot go on without the file the preview must not upload
                res.update(status="dry_filled", reason="DRY-RUN: stopped at the required resume upload; "
                           "a live run uploads the current resume here. Not submitted")
                return res
            if dry and platform == "career" and account_step.application_sign_up(page):
                res.update(status="dry_filled", reason="DRY-RUN: this step also creates the account; form filled, nothing sent, no account made")
                return res
            if platform == "career":
                _close_layer(page, scope, descs)
            if platform == "career" and _answers_lost(scope, form_state, F, res):
                return res
            again = refusals.unchanged(scope)
            if again:  # what the site refused is still there: pressing again would only be refused again
                return needs_answers(again, "The form did not accept these fields: ")
            # Conditional questions and replacement upload controls may appear
            # after filling. Re-plan a bounded number of times before advancing.
            refreshed = _this_form(scope)
            if _field_structure(refreshed) != _field_structure(descs):
                if not plan_anew(refreshed, "filling"):
                    return res
                continue
            errors = refusals.live(_field_errors(scope))
            if errors and platform == "career":  # the page may have dropped an answer in this moment: put it back once
                blanks.wait_quiet(scope)
                if _answers_lost(scope, form_state, F, res):
                    return res
                errors = refusals.live(_field_errors(scope))
                fresh = _this_form(scope)
                if _field_structure(fresh) != _field_structure(descs):  # the error stands on a question that came up just now
                    if not plan_anew(fresh, "filling"):
                        return res
                    continue
            if errors:
                res.update(status="unresolved", reason="field validation failed: " + "; ".join(errors)[:400])
                return res

            btns = _buttons(scope)
            next_controls, submit_controls = _nav_controls(btns, platform, kind)
            nxt = next((x for x in next_controls if not x["disabled"]), None)
            submit = next((x for x in submit_controls if not x["disabled"]), None)
            nav_scope = scope
            if platform == "career" and not nxt and not submit and (next_controls or submit_controls):
                _commit_fields(scope)
            # Asynchronous upload/validation may keep navigation disabled briefly.
            deadline = time.monotonic() + STEP_WAIT_MS / 1000
            upload_deadline = time.monotonic() + career_apply_upload.UPLOAD_LIMIT_MS / 1000
            # Career forms may also render their control slightly after the fields are filled; a control outside the
            # form is used only when none of its own appears (a page slider also has a "Next").
            while ((next_controls and not nxt) or (not next_controls and submit_controls and not submit)
                   or (platform == "career" and all(_nav_tier(x) >= 2 for x in next_controls + submit_controls))) and (
                       time.monotonic() < deadline
                       or (platform == "career" and not _stop_requested() and time.monotonic() < upload_deadline
                           and (bool(_upload_busy(scope)) or traffic.has_open_write(max_s=career_apply_upload.UPLOAD_LIMIT_MS / 1000)))):
                if _blocked(page, res):
                    return res
                page.wait_for_timeout(250)
                btns = _buttons(scope)
                next_controls, submit_controls = _nav_controls(btns, platform, kind)
                nxt = next((x for x in next_controls if not x["disabled"]), None)
                submit = next((x for x in submit_controls if not x["disabled"]), None)
            if platform == "career" and not next_controls and not submit_controls:
                elsewhere = _submit_elsewhere(page, scope)
                if elsewhere:
                    nav_scope, submit = elsewhere
                    submit_controls = [submit]
            if platform == "career" and _answers_lost(scope, form_state, F, res):
                return res
            refreshed = _this_form(scope)
            if _field_structure(refreshed) != _field_structure(descs):
                if not plan_anew(refreshed, "validation"):
                    return res
                continue
            errors = refusals.live(_field_errors(scope))
            if errors and platform == "career":  # the page may have dropped an answer in this moment: put it back once
                blanks.wait_quiet(scope)
                if _answers_lost(scope, form_state, F, res):
                    return res
                errors = refusals.live(_field_errors(scope))
                fresh = _this_form(scope)
                if _field_structure(fresh) != _field_structure(descs):  # the error stands on a question that came up just now
                    if not plan_anew(fresh, "filling"):
                        return res
                    continue
            if errors:
                res.update(status="unresolved", reason="field validation failed: " + "; ".join(errors)[:400])
                return res
            if next_controls and not nxt:
                res.update(status="unresolved", reason="Next/Review is disabled after filling the form")
                return res
            if not nxt and submit_controls:
                extra_docs = _required_extra_documents(scope)
                if extra_docs:
                    res.update(
                        status="unresolved",
                        reason_code="extra_document_required",
                        reason="This employer requires extra documents to be uploaded manually: " + "; ".join(extra_docs),
                    )
                    return res
            if not nxt and submit_controls and not submit:
                held_by = _unfilled_labels(refreshed)
                res["missing_fields"] = _missing_fields([d for d in refreshed if d.get("required") and _field_empty(d)])
                _record_unfilled_questions(refreshed, job)
                res.update(status="unresolved", reason_code="submit_disabled",
                           reason="Submit is disabled after filling the form"
                           + (f"; still empty or unticked: {'; '.join(held_by)}" if held_by else ""))
                return res
            if _route_changed(job, res, page, scope, shot_dir=shot_dir):
                return res
            if resume_step and not dry and not _linkedin_resume_step(scope, F, dry, res, resume_state):
                res.update(status="unresolved", reason_code="resume_not_selected",
                           reason="Current resume selection could not be verified before advancing")
                return res
            active_submits = [x for x in submit_controls if not x["disabled"]]
            if not nxt and len(active_submits) > 1:
                try:
                    owned_ids = set(scope.evaluate("""(ids) => {
                        const formOf = e => e && (e.form || e.closest('form'));
                        const forms = [...document.querySelectorAll('[data-ajs]')].map(formOf);
                        if (!forms.length || forms.some(f => !f) || new Set(forms).size !== 1) return [];
                        const owner = forms[0];
                        return ids.filter(id => formOf(document.querySelector('[data-ajsb="' + id + '"]')) === owner);
                    }""", [x["i"] for x in active_submits]) or [])
                except Exception:  # noqa: BLE001
                    owned_ids = set()
                in_form = [x for x in active_submits if x["i"] in owned_ids]
                if len(in_form) == 1:
                    submit = in_form[0]
                    active_submits = in_form
            if (nxt and sum(not x["disabled"] for x in next_controls) != 1) or (not nxt and len(active_submits) > 1):
                res.update(status="unresolved", reason="Multiple active navigation controls; manual review required")
                return res
            final = submit is not None and nxt is None
            if final and platform == "career" and not resume_sent and F.get("resume_path") and form_state.rerenders < 3:
                state_, off = career_apply_upload.wait_for_switched_off_resume(page, scope)
                if state_ == "ready":  # the upload box came to life after the step was filled
                    form_state.rerenders += 1
                    continue
                if state_ == "off" and off.get("required"):
                    res.update(status="unresolved", reason_code="resume_upload_failed",
                               reason=_resume_not_sent(off, "the site keeps the upload box switched off"))
                    return res
            blank = _blank_fields(scope, platform, form_state)
            if blank and blank_rounds.get(step, 0) < blanks.MAX_REPLANS:
                blank_rounds[step] = blank_rounds.get(step, 0) + 1  # fill what is known now, ask for the rest
                _refresh_answers(F, job)
                dropped.update(_question_key(d) for d in blank if d.get("kind") == "text")
                blanks.require(scope, {blanks.key(d) for d in blank})
                continue
            if blank and (final or platform != "career"):  # LinkedIn and Naukri keep a step with an empty field in place anyway
                return needs_answers(blank, "Required choices are still unanswered before Submit: ")
            if platform == "career":
                stands = blanks.standing(scope)
                if any(d.get("widget") == "closed_section" for d in stands) and blanks.open_section(scope, opened.setdefault(step, [])):
                    continue  # an accordion closed it again: its questions are filled now
                if not nxt and blanks.open_tab(scope, opened.setdefault(step, [])):
                    blanks.wait_quiet(scope)
                    continue  # a tab nobody opened yet holds required questions of this form
                if stands:
                    return _stop_for_controls(res, stands, job)
            if final:
                form_state.wait_after_answer(page)
                blanks.wait_quiet(scope)
                if platform == "career":
                    _close_layer(page, scope, descs)
                late = _this_form(scope)
                if _field_structure(late) != _field_structure(refreshed):
                    if not plan_anew(late, "filling"):
                        return res
                    continue
            if final and not dry:
                _wait_resume_settle(page, scope)  # B45 (job 868): a short wait only; Submit follows whatever it shows
                if platform == "career" and resume_refused and not resume_sent:
                    res.update(status="unresolved", reason_code="resume_upload_failed", reason=resume_refused)
                    return res
            if final or nxt is None:
                shot_dir.mkdir(parents=True, exist_ok=True)
                shot = shot_dir / f"{job.get('id') or 'job'}-{int(time.time())}.png"
                try:
                    _picture(page, shot, F)
                    res["screenshot"] = str(shot)
                except Exception:  # noqa: BLE001
                    pass

            if dry and final:
                if platform == "career" and step_hash and filled_items:
                    form_layouts.record_step(
                        kind or "", step_host, step_hash,
                        form_layouts.build_form_recipe(descs, filled_items, submit, nav_kind="submit"),
                        status="dry_filled",
                    )
                res.update(status="dry_filled", reason="DRY-RUN: reached final review, form filled, not submitted")
                return res
            if final:
                if challenge is not None and hasattr(ats._module(kind), "after_submit"):
                    # N13: this Submit can make the ATS email a code that names no application (two roles at one
                    # employer): hold the platform's mail lock from before the click until the code is used.
                    try:
                        held.enter_context(challenge(urlparse(page.url).hostname or ""))
                    except TimeoutError:
                        res.update(status="unresolved", reason_code="mail_challenge_busy",
                                   reason="Another application on this site is still waiting for its emailed code; "
                                          "retry this posting later.")
                        return res
                if (ROOT / "data" / "STOP").exists():
                    res.update(status="stopped", reason="kill switch requested before submission")
                    return res
                if platform == "career":
                    ready = _ready_to_click(page, nav_scope, submit, platform, kind)
                    if ready is None:
                        res.update(status="no_form", reason_code="unsupported_control",
                                   reason="Something on the page covers the Submit button, so it could not be pressed. Nothing was sent.")
                        return res
                    submit = ready
                    form_state.wait_after_upload(page)
                    if _answers_lost(scope, form_state, F, res):  # the last look before the click
                        return res
                    back = career_apply_upload.old_resume(scope, F.get("resume_path")) if res.get("resume_replaced") else None
                    if back and not back["current"] and set(back["old"]) & set(res["resume_replaced"]["old"]):
                        res.update(status="unresolved", reason_code="resume_upload_failed",
                                   reason="Not sent: the site put the older resume back into the form. The bot did not press Submit. Retry, or apply yourself.")
                        return res
                    submit = _find_again(nav_scope, submit, platform, kind, STEP_WAIT_MS)
                    if submit is None:
                        res.update(status="no_form", reason_code="unsupported_control",
                                   reason="The Submit button changed or was disabled just before it could be pressed. Nothing was sent.")
                        return res
                if not _checked_address(job, res, page, scope, shot_dir):
                    return res
                looked = _last_look(page, scope, platform, form_state)  # the page may have changed while the button was awaited
                if looked is None:
                    if not sent_itself():
                        res.update(status="unresolved", reason_code="unsupported_control",
                                   reason="The form could not be read right before Submit, so the bot did not press it. Nothing was sent. Retry, or apply yourself.")
                    return res
                blank, stands = looked
                if blank and any(_question_key(d) not in seen_questions for d in blank) and plan_anew(blank, "filling"):
                    continue  # a question that came up at the last moment
                if blank:
                    return needs_answers(blank, "Required choices are still unanswered before Submit: ")
                if stands:
                    return _stop_for_controls(res, stands, job)
                if refused_final and traffic.sent_later([blanks.value(d) for d in _this_form(scope) if d.get("kind") in ("text", "textarea")]):
                    res.update(status="unconfirmed", submission_attempted=True, maybe_sent=True,
                               reason="The site showed an error and then sent the application by itself. Submit was not pressed a second time.")
                    return res
                if platform == "linkedin":
                    still = _untick_follow(scope, F)
                    if still:
                        res["note"] = f'"{still[:80]}" could not be unticked'
                if sent_itself():
                    return res
                press = pressed = blanks.Submission(page, scope, traffic, submit)
                before = _body_text(page)
                native = _watch_native_dialogs(page)
                if _stop_requested():  # switched on during the last checks above
                    native.stop()
                    res.update(status="stopped", reason="kill switch requested before submission")
                    return res
                prior_attempt = res["submission_attempted"]
                submit_sig = _step_signature(scope, buttons=btns)
                res["submission_attempted"] = True  # a click error can occur after the browser dispatched the event
                submitted_at = time.time()
                form_account.pressed()
                mark("apply_click")
                held.callback(native.stop)
                _click_button(nav_scope, submit)
                mark("confirmation")
                after, claim, doubt = before, "", ""
                said: dict = {}  # every new line the site showed since the press: a short message may be gone again soon
                for round_ in range(2):  # round 2 only after an ATS post-Submit step (Greenhouse security code)
                    deadline = time.monotonic() + CONFIRMATION_WAIT_MS / 1000
                    extended = platform != "career"
                    while time.monotonic() < deadline or not extended:
                        if time.monotonic() >= deadline:
                            extended = True  # only watched longer; Submit is never pressed again
                            if not _submit_in_progress(nav_scope, submit, platform, kind):
                                break
                            deadline = time.monotonic() + SLOW_CONFIRMATION_MS / 1000
                        page.wait_for_timeout(min(500, max(1, int((deadline - time.monotonic()) * 1000))))
                        if _route_changed(job, res, page, shot_dir=shot_dir):
                            return res
                        after = "\n".join([_body_text(page), *native.messages, *_popup_texts(page, native.pages)])
                        said.update(dict.fromkeys(_new_text(before, after).splitlines()))
                        evidence = submission_evidence(before, after, job=job, page=page) or _may_be_sent(before, after) and submission_evidence(
                            before, after, form_gone=pressed.form_gone(), sent=traffic.accepted(), job=job, page=page)
                        claim = evidence or claim  # a short message may be gone when the server answers
                        if claim:
                            doubt = press.contradicted() if press else ""
                            if not doubt and not evidence and _FAILED_RX.search(_new_text(before, after)):
                                doubt = "it then showed an error"
                            doubt = doubt or _open_point(_new_text(before, after), job)
                            if not doubt:
                                return sent_with(claim)
                    if claim and doubt == "wait":  # shown, and still no answer that speaks against it
                        if pressed.form_gone():
                            return sent_with(claim)
                        doubt = "the form is still open and its server has not answered"
                    if round_ or not kind or (ROOT / "data" / "STOP").exists():
                        break
                    if not ats.after_submit(kind, page, scope, code_source, ask_code, submitted_at):
                        break
                    res["security_code"] = "entered"
                    press = None  # a first Submit was accepted
                native.stop()
                opened_pages.update(native.pages)
                errs = _new_text(before, after)
                # B45 review 3: an error text alone never proves "not sent". blanks.Submission wants the untouched form,
                # the page's message on a named field and no request that can have carried the application.
                shot_dir.mkdir(parents=True, exist_ok=True)
                after_shot = shot_dir / f"{job.get('id') or 'job'}-{int(time.time())}-after-submit.png"
                try:  # evidence for the owner: what the page showed when no confirmation came
                    _picture(page, after_shot, F)
                    res["after_submit_screenshot"] = str(after_shot)
                except Exception:  # noqa: BLE001
                    pass
                nothing_left = press is not None and not claim and traffic.nothing_sent() and not press.maybe_sent()
                if nothing_left and _blockers(page)["challenge"]:
                    res.update(status="captcha", reason_code="human_verification", submission_attempted=False,
                               reason=f"The site asks for a human check after Submit. Nothing was sent: apply by hand ({page.url})")
                    return res
                refusal, sentence = blanks.site_refusal(said)
                asks = native.question or _second_confirmation(page, before, nothing_left and not refusal)
                if asks:
                    nothing = press is not None and traffic.nothing_sent()
                    res.update(status="unresolved" if nothing else "unconfirmed", reason_code="second_confirmation" if nothing else "",
                               submission_attempted=not nothing,
                               reason=f'After Submit the site asked "{asks[:160]}". The bot did not confirm it. '
                                      + ("Nothing was sent. Open the form and send it yourself." if nothing else "Check whether it was sent."))
                    if not nothing:
                        res["maybe_sent"] = True
                    return res
                if (platform == "career" and not claim and press is not None
                        and re.search(r"\b(?:review|preview)\b", " ".join(_labels(submit)), re.I)
                        and not _may_be_sent(before, after)
                        and (traffic.nothing_sent() or traffic.only_saved())
                        and pressed.form_gone()):
                    # E.g. "Review and submit" that only opens a review page whose real Submit still waits.
                    sc2, desc2 = _find_form(page, in_progress=True)
                    if sc2 is None:
                        sc2, desc2, _ = _next_step(page, scope, submit_sig)
                    if sc2 is not None:
                        updated = _step_signature(sc2, descs=desc2)
                        if (updated != submit_sig and updated not in advanced
                                and any(not b["disabled"] for b in _nav_controls(_buttons(sc2), platform, kind)[1])):
                            advanced.add(submit_sig)
                            scope = sc2
                            res["submission_attempted"] = prior_attempt
                            form_account.accepted(page)
                            if not dry and not prior_attempt:
                                mark("filling")
                            step += 1
                            replans, plans = 0, 0
                            seen_questions.clear()
                            F.pop("_uploaded_doc", None)
                            continue
                if form_account.password and not claim and not _may_be_sent(before, after) and account_refused(before):
                    res["submission_attempted"] = False  # the site refused the account and still shows the form
                    continue
                if (not _may_be_sent(before, after)
                        and not _submit_in_progress(nav_scope, submit, platform, kind)):  # with STOP on, the loop ends before any second press
                    verdict = refused_again(press, before)
                    refused_final = bool(verdict)
                    if verdict == "again":
                        continue
                    if verdict:
                        return res
                    missing_line = press.says_missing(errs) if nothing_left and platform == "career" else ""
                    if missing_line:
                        res.update(status="unresolved", reason_code="unsupported_control", submission_attempted=False, site_message=missing_line,
                                   reason=f'The site did not accept the form: "{missing_line}". Nothing was sent. Open the form and complete it yourself.')
                        res["refused_submits"] = refusals.count + 1
                        return res
                    if nothing_left and platform == "career" and refusal:
                        # The site's own words, and the proof that no request took the form away.
                        res.update(status="unresolved", reason_code="site_refused", submission_attempted=False, site_message=sentence,
                                   reason=f'The site said: "{sentence}". Nothing was sent.' + (" The job is probably closed." if refusal == "closed" else ""))
                        res["refused_submits"] = refusals.count + 1
                        return res
                    shown = press.new_message(said) if nothing_left and platform == "career" else ""
                    if shown:  # any language, any wording: the proof is the form that stayed and the request that never left
                        res.update(status="unresolved", reason_code="site_refused", submission_attempted=False,
                                   reason=f'The site did not accept the form and shows: "{shown}". Nothing was sent. Open the form and complete it yourself.')
                        res["refused_submits"] = refusals.count + 1
                        return res
                    if (nothing_left and platform == "career" and not said and traffic.silent() and press.untouched()
                            and any(_nav_kind(b, platform, kind) == "submit" and not b["disabled"] and norm(b.get("text")) == norm(submit.get("text"))
                                    for b in _buttons(nav_scope))):
                        res.update(status="unresolved", reason_code="step_stuck", submission_attempted=False,
                                   reason="Submit did nothing on this page: no message and no request. Nothing was sent. Retry, or apply yourself.")
                        res["refused_submits"] = refusals.count + 1
                        return res
                hint = re.search(r"(required|invalid|error|please (enter|select|fill|provide)|must)[^\n]{0,80}", errs, re.I)
                try:
                    after_btns = _buttons(nav_scope)
                except Exception:  # noqa: BLE001 - page may have navigated or closed after Submit
                    after_btns = []
                submit_disabled_after = any(
                    _nav_kind(b, platform, kind) == "submit" and b.get("disabled")
                    and norm(b.get("text")) == norm(submit.get("text"))
                    for b in after_btns
                )
                reason = "no confirmation after Submit" + (f": {hint.group(0)[:100]}" if hint else "")
                known = _states_match(ALREADY_APPLIED_RX, errs)
                if claim and doubt not in ("", "wait"):
                    reason = f'the page says "{claim[:120]}", but {doubt}'
                elif known:
                    reason = f'no confirmation after Submit: the site says "{known.group(0)[:80]}"'
                elif refusal:
                    reason = f'no confirmation after Submit: the site said "{sentence[:160]}"'
                    res["site_message"] = sentence
                elif _blockers(page)["challenge"]:
                    reason = "no confirmation after Submit: the site then showed a human check"
                elif native.messages:
                    reason = f'no confirmation after Submit: the site said "{" ".join(native.messages[-1].split())[:160]}"'
                if submit_disabled_after:
                    reason += "; submit button appeared disabled"
                    res["submit_button_disabled_after"] = True
                res.update(status="unconfirmed", reason=reason)
                if press is None or claim or press.maybe_sent() or _may_be_sent(before, after):
                    res["maybe_sent"] = True  # selected_apply.likely_not_sent: the word "required" on this page means nothing
                if (ROOT / "data" / "STOP").exists():
                    res["reason"] = "kill switch requested after Submit; no emailed code was entered"
                return res
            if nxt is None:
                if platform == "career" and step_kind(scope, descs, btns, None) == "agreement":
                    return needs_agreement(res["submission_attempted"])
                res.update(status="no_form", reason="no Next/Submit button found")
                return res
            if (ROOT / "data" / "STOP").exists():
                res.update(status="stopped", reason="kill switch requested before advancing the form")
                return res
            signature = _step_signature(scope, buttons=btns)
            again_next = _find_again(scope, nxt, platform, kind, 1000) if platform == "career" else None
            if platform == "career" and again_next is None:  # the button changed while the form was checked: it may be Submit now
                if not plan_anew(_this_form(scope), "filling"):
                    return res
                continue
            if signature in advanced:
                if form_account.said:  # the step that makes the account came back, and the site says why
                    res["site_message"] = form_account.said
                    res.update(status="unresolved", reason=f'The site showed its account step again and said: "{form_account.said}". Open the form and complete it yourself.')
                    return res
                res.update(status="unresolved", reason="application returned to a previously visited step; stopped to avoid repeated clicks")
                return res
            advanced.add(signature)
            prior_attempt = res["submission_attempted"]
            wd_step = ""
            before_wd_body = ""
            if kind == "workday" and _button_match(nxt, re.compile(r"^save and continue$", re.I)):
                wd_step = workday.pending_step(scope)
                if wd_step:
                    before_wd_body = _body_text(page)
            if sent_itself():
                return res
            press, before = (blanks.Submission(page, scope, traffic), _body_text(page)) if platform == "career" and not dry else (None, "")
            if _stop_requested():
                res.update(status="stopped", reason="kill switch requested before advancing the form")
                return res
            if not dry:
                form_account.pressed()
                res["submission_attempted"] = True  # uncertain until a distinct next form is observed
                mark("apply_click")
            _click_button(scope, again_next or nxt)
            settle(page, 4000, 800)
            deadline = time.monotonic() + STEP_WAIT_MS / 1000
            save_deadline = time.monotonic() + SAVE_WAIT_MS / 1000
            notices_dismissed = 0
            rechecked, correct = False, False
            while True:
                if _route_changed(job, res, page, after_click=True):  # a live run counts this Next as a possible submit
                    return res
                if _blocked(page, res):
                    if res["status"] == "captcha" and hand_over("human_check", res["reason"]):
                        settle(page)
                        if _blocked(page, res):
                            return res
                        res.update(status="error", reason="", reason_code="")
                    else:
                        return res
                if wd_step and scope.url == signature[0]:
                    body = _body_text(page)
                    if workday.validation_blocked(scope, wd_step, body, before_wd_body) and not _may_be_sent(before_wd_body, body):
                        rejected = [d for d in blanks.look(scope) if d["invalid"] or d.get("required") and d["held"] is False]
                        if rejected:
                            needs_answers(rejected, "")
                        res.update(status="unresolved", reason_code="input_required", submission_attempted=prior_attempt,
                                   reason="Workday rejected one or more answers on this step. Review the highlighted fields.")
                        return res
                if press is not None and form_account.password and account_refused(before):
                    res["submission_attempted"] = prior_attempt  # the site refused the account, so this step went nowhere
                    advanced.discard(signature)
                    correct = True
                    break
                if press is not None and form_account.issue in ("still_signup_form", "password_rule") and not _may_be_sent(before, _body_text(page)):
                    res.update(status="login", submission_attempted=prior_attempt, account_issue=form_account.issue, reason="the form asks to create an account / log in")
                    if form_account.issue == "still_signup_form" and account_step.site_words():
                        res["site_message"] = account_step.site_words()
                    return res
                sc2, desc2 = _find_form(page, in_progress=True)
                if sc2 is None and platform == "career" and notices_dismissed < 2 and _dismiss_notice_dialog(page):
                    notices_dismissed += 1
                    continue
                if sc2 is None and platform == "career":
                    sc2, desc2, found = _next_step(page, scope, signature)
                    shown = _body_text(page) if press is not None else ""
                    receipt = press is not None and _may_be_sent(before, shown)
                    # "Your application is complete. Review it and press Submit" is a step: its own Submit still waits.
                    if receipt and sc2 is not None and _nav_controls(_buttons(sc2), platform, kind)[1] and not _finished(before, shown):
                        receipt = False
                    if receipt and press.form_gone() and traffic.accepted():
                        evidence = _finished(before, shown) if sc2 is not None else submission_evidence(before, shown, form_gone=True, sent=True, job=job, page=page)
                        if evidence and not press.contradicted() and not _open_point(_new_text(before, shown), job):  # this Next was the last step
                            res.update(status="applied", reason="new application confirmation shown", submission_confirmed=True,
                                       submission_attempted=True, evidence=evidence, confirmation_url=page.url)
                            return res
                    if receipt:
                        sc2, desc2 = None, []  # a page that sounds like a receipt is never the next step
                    elif found == "agreement":
                        return needs_agreement(prior_attempt)
                done = _finished(before, _body_text(page)) if sc2 is not None and press is not None and traffic.accepted() else ""
                if done:  # the form that is shown now belongs to something else (another job, a survey)
                    res.update(status="applied", reason="new application confirmation shown", submission_confirmed=True,
                               submission_attempted=True, evidence=done, confirmation_url=page.url)
                    return res
                if sc2 is not None:
                    updated = _step_signature(sc2, descs=desc2)
                    if updated != signature:
                        if updated in advanced:
                            res.update(status="unresolved", reason="application returned to a previously visited step; stopped to avoid repeated clicks")
                            return res
                        scope = sc2
                        if _route_changed(job, res, page, scope, after_click=True):
                            return res
                        if platform == "career" and step_hash and filled_items:
                            form_layouts.record_step(
                                kind or "", step_host, step_hash,
                                form_layouts.build_form_recipe(descs, filled_items, nxt, nav_kind="next"),
                                status="step_advanced",
                            )
                        res["submission_attempted"] = prior_attempt
                        if press is not None and not prior_attempt and traffic.sent_whole() and not _navigates_on(sc2, desc2):
                            res["_sent_by_step"] = True  # the last step may only add to an application that has left
                        form_account.accepted(page)
                        if not dry and not prior_attempt:
                            mark("filling")
                        step += 1
                        replans, plans = 0, 0
                        seen_questions.clear()
                        F.pop("_uploaded_doc", None)
                        break
                if time.monotonic() >= deadline and platform == "linkedin" and sc2 is not None and not rechecked:
                    # A slow LinkedIn step: watch once more for it to change. Next is not pressed again.
                    rechecked = True
                    deadline = time.monotonic() + STEP_RECHECK_MS / 1000
                elif time.monotonic() >= deadline and platform == "linkedin" and sc2 is not None:
                    # The same step is still shown after one press (Next is never pressed again): stop with what the
                    # step says instead of waiting for the task timeout. A press that left the step in place sent nothing.
                    errors = _linkedin_alerts(sc2) + _field_errors(sc2)
                    res["submission_attempted"] = prior_attempt
                    stuck = _stuck_diagnostics(sc2)
                    shot_dir.mkdir(parents=True, exist_ok=True)
                    # File name from ids only: no name, company or title of the job or the applicant.
                    shot = shot_dir / f"step-stuck-{digits(job.get('id')) or 'job'}-step{step + 1}-{int(time.time())}.png"
                    try:
                        _picture(page, shot, F)
                        res["screenshot"] = str(shot)
                    except Exception:  # noqa: BLE001 - evidence only
                        pass
                    # Retain validation state without field names, answers or document URLs.
                    res["step_diagnostics"] = {
                        "step": step + 1,
                        "resume_action": res.get("resume_action", ""),
                        "controls": [{"kind": d.get("kind") if d.get("kind") in
                                      ("text", "textarea", "radio", "select", "checkbox", "file") else "other",
                                      "required": bool(d.get("required")), "disabled": bool(d.get("disabled")),
                                      "invalid": bool(d.get("invalid"))} for d in desc2[:60]],
                        "errors": len(errors),
                        "uncollected_required": int(stuck.get("missed") or 0),
                        "inline_errors": str(stuck.get("inline") or "")[:200],
                    }
                    res.update(status="unresolved", reason_code="step_stuck",
                               reason="Next/Review did not advance the application"
                               + (": " + "; ".join(dict.fromkeys(errors))[:250] if errors else ""))
                    return res
                if time.monotonic() >= deadline and press and not prior_attempt:
                    verdict = refused_again(press, before)  # a refused Next sends nothing either
                    if verdict == "stop":
                        return res
                    if verdict:
                        form_account.refused()
                        advanced.discard(signature)
                        correct = True
                        break
                if (time.monotonic() >= deadline and platform == "career" and not _stop_requested()
                        and time.monotonic() < save_deadline
                        and (_submit_in_progress(scope, nxt, platform, kind)
                             or (traffic is not None and traffic.has_open_save(max_s=SAVE_WAIT_MS / 1000)))):
                    deadline = min(save_deadline, time.monotonic() + 2.0)
                    page.wait_for_timeout(250)
                    continue
                if time.monotonic() >= deadline:
                    errors = _field_errors(sc2) if sc2 is not None else []
                    # Or everything that left was the site saving this step, by its own words.
                    saved_only = press is not None and traffic.only_saved()
                    saved = sc2 is not None and press is not None and press.untouched() and saved_only
                    new_after = _new_text(before, _body_text(page))
                    if saved_only and not _may_be_sent(before, _body_text(page)):
                        res["submission_attempted"] = prior_attempt  # only a draft/save address ran, so nothing was sent
                        res["reason_code"] = "step_stuck"
                        if (expired := _SESSION_EXPIRED_RX.search(new_after)):
                            line = next((" ".join(x.split())[:160] for x in new_after.splitlines() if _SESSION_EXPIRED_RX.search(x)), expired.group(0))
                            res.update(status="unresolved", reason_code="session_expired", site_message=line,
                                       reason=f'The site said: "{line}". Nothing was sent.')
                            return res
                        if (saved and not prior_attempt and step not in save_retried and not _stop_requested()
                                and _FAILED_RX.search(new_after)
                                and all((code := traffic._reply(r)) == 0 or code in range(500, 600) for r in traffic.writes)
                                and any(not b["disabled"] and _nav_kind(b, platform, kind) == "next" for b in _buttons(sc2))):
                            save_retried.add(step)
                            advanced.discard(signature)
                            correct = True
                            break
                    elif press is not None and not _may_be_sent(before, _body_text(page)) and traffic.nothing_sent():
                        res["submission_attempted"] = prior_attempt  # no request left the browser, so nothing was sent
                        res["reason_code"] = "step_stuck"
                    if sc2 is not None:
                        stuck = _stuck_diagnostics(sc2)
                        res["step_diagnostics"] = {
                            "step": step + 1,
                            "resume_action": res.get("resume_action", ""),
                            "controls": [{"kind": d.get("kind") if d.get("kind") in
                                          ("text", "textarea", "radio", "select", "checkbox", "file") else "other",
                                          "required": bool(d.get("required")), "disabled": bool(d.get("disabled")),
                                          "invalid": bool(d.get("invalid"))} for d in (desc2 or [])[:60]],
                            "errors": len(errors),
                            "uncollected_required": int(stuck.get("missed") or 0),
                            "inline_errors": str(stuck.get("inline") or "")[:200],
                        }
                    res.update(status="unresolved", reason="Next/Review did not advance the application"
                               + (": " + "; ".join(errors)[:250] if errors else "" if sc2 is not None or platform != "career"
                                  else ": the next page shows no Next or Submit button the bot recognises"))
                    return res
                page.wait_for_timeout(250)
            if correct:
                continue
        res.update(status="unresolved", reason=f"form has more than {MAX_STEPS} steps")
        return res
    except Exception as e:  # noqa: BLE001 - one broken site must not stop the batch
        code, _ = _navigation_error(e)
        if (platform == "naukri" and res["submission_attempted"] and not dry and page is not None
                and _naukri_posting_shows_applied(page, job, res)):
            return res
        res.update(status="unconfirmed" if res["submission_attempted"] else "error",
                   reason_code="browser_action_error", network_error=code,
                   reason=("submission may have been sent; " if res["submission_attempted"] else "") + f"browser action failed ({code})")
        return res
    finally:
        posting_page.job_of_run.set(None)
        if getattr(account, "owner_help", False):
            res["owner_help"] = True
        if res["submission_confirmed"] and page is not None:
            try:
                form_account.accepted(page)
            except Exception:  # noqa: BLE001 - the page is gone: the sign-up stays open and is tested next time
                pass
        res["model_answered"] = getattr(ask, "answered", False) is True
        res["model_available"] = ask is not None
        res["model_attempted"] = getattr(ask, "attempted", False) is True or res["model_answered"]
        if itself is not None and not res["submission_attempted"]:
            try:
                itself()
            except Exception:  # noqa: BLE001 - the page is gone: the result stands
                pass
        if res.pop("_sent_by_step", False) and not res["submission_attempted"] and not dry:
            res.update(submission_attempted=True, maybe_sent=True, reason_code="apply_unclear",
                       reason="An earlier step already sent your details and resume, and the last page asks for more: " + str(res.get("reason") or "")[:300] + ". The application may be sent. Check with the employer.")
        if res.get("refused_submits") and not res["submission_attempted"] and traffic.sent_later():
            res.update(submission_attempted=True, maybe_sent=True, reason="The site showed an error and then sent the application by itself; check with the employer.")
        if res["submission_attempted"] and not res["submission_confirmed"] and not dry:
            res["status"] = "unconfirmed"
        if not res["field_failures"] and not res["submission_confirmed"]:  # never empty while fields stayed blank
            res["field_failures"] = [str(f.get("label") or "")[:120] for f in res.get("missing_fields") or []] or \
                                    [str(q)[:120] for q in res.get("missing_questions") or []]
        if F.get("_answers_read_at"):
            res["answers_read_at"] = F["_answers_read_at"]
        if not res["screenshot"] and (res["status"] == "no_form" or not dry and (res["status"] in ("login", "captcha") or res.get("account_issue"))):
            _stop_picture(page, shot_dir, job, res, F)  # why it stopped is seen on the page only
        traffic.close()
        held.close()
        for p in list(opened_pages):
            _close_page(p)


_HIDE_SECRETS_JS = r"""(secrets) => {
  const all = []; const walk = root => { for (const e of root.querySelectorAll('*')) { all.push(e); if (e.shadowRoot) walk(e.shadowRoot); } }; walk(document);
  const hide = e => { e.style.setProperty('visibility', 'hidden', 'important'); for (const c of e.querySelectorAll('*')) c.style.setProperty('visibility', 'hidden', 'important'); };
  const bare = t => String(t || '').replace(/\s+/g, '').toLowerCase();
  for (const s of (secrets || []).map(bare).filter(s => s.length > 3)) for (const e of all) {   // a site that repeats the password in its own words
    if (/^(?:script|style|html|head|body)$/i.test(e.tagName)) continue;
    const has = x => bare(x.textContent).includes(s);
    if (has(e) && ![...e.children].some(has) || [e.value, ...[...e.attributes].map(a => a.value)].some(v => typeof v === 'string' && bare(v).includes(s))) hide(e);
  }
  for (const e of document.querySelectorAll('input')) {
  const t = [e.name, e.id, e.autocomplete, e.getAttribute('aria-label'), e.placeholder, ...[...(e.labels || [])].map(l => l.innerText)].join(' ');
  if (e.type === 'password' || /passwor|passwort|kennwort|passcode|one.?time|\botp\b|verif|\bcode\b|\bpin\b/i.test(t)) {
    e.style.webkitTextSecurity = 'disc';
    for (const p of ['color', '-webkit-text-fill-color']) e.style.setProperty(p, 'transparent', 'important');   // not even its length
    e.style.setProperty('text-shadow', 'none', 'important'); } } }"""


def _stop_picture(page, shot_dir: Path, job: dict, res: dict, F: dict) -> None:
    """What the page showed when no form was found, or a sign-in, a sign-up or the resume step stopped. Passwords and codes are covered."""
    try:
        if page is None or page.is_closed():
            return
        import site_accounts
        for frame in page.frames:
            frame.evaluate(_HIDE_SECRETS_JS, site_accounts.passwords())  # an error here means no picture
        shot_dir.mkdir(parents=True, exist_ok=True)
        shot = shot_dir / f"{'stop' if res['status'] == 'no_form' and not res.get('account_issue') else 'sign-in-stop'}-{digits(job.get('id')) or 'job'}-{int(time.time())}.png"
        _picture(page, shot, {"_only_here": {**(F.get("_only_here") or {}), **{f"_{n}": p for n, p in enumerate(site_accounts.passwords())}}})
        res["screenshot"] = str(shot)
    except Exception as exc:  # noqa: BLE001 - evidence only
        print(f"  account step: no picture of the stop ({type(exc).__name__})", flush=True)


def _stop_requested() -> bool:
    """The STOP switch, for owner waits (attention.wait / wait_value end within one poll)."""
    return (ROOT / "data" / "STOP").exists()


def make_account(profile: dict, F: dict, job: dict):
    """account() for apply_one: sign up / sign in on the career site by itself (account_step.py). The phone/email code
    is read from Gmail, or asked in the app; the job label goes into that request."""
    import account_step
    import attention
    import verify_mail
    from urllib.parse import urlparse
    label = " @ ".join(x for x in (job.get("title", ""), job.get("company", "")) if x)

    def ask_account(kind, site, url, reason):
        account.owner_help = True
        from selected_apply import owner_wait
        with owner_wait():
            return attention.ask_value(kind, site, url, reason, job=label, profile=profile, stop=_stop_requested)

    def wait_mail(host, since):  # N1: the STOP switch ends the mail wait, and a code found after STOP is dropped
        company = str(job.get("company", "") or "")
        extra_companies = ()
        try:
            import form_qa
            slug = form_qa.greenhouse_slug(str(job.get("url", "") or ""))
        except Exception:
            slug = ""
        if slug and (not company.strip()
                     or re.sub(r"[^a-z0-9]", "", company.lower()) == re.sub(r"[^a-z0-9]", "", slug.lower())):
            board_name = form_qa.greenhouse_board_name(str(job.get("url", "") or ""))
            if board_name:
                extra_companies = (board_name,)
        return verify_mail.wait_for(profile, host, since, company=company,
                                     extra_companies=extra_companies, stop=_stop_requested)

    details = make_user_asker(profile, job)

    def ask_details(question, options, *args, **kw):  # a required box of the sign-up form that the profile does not answer
        account.owner_help = True
        return details(question, options, *args, **kw)

    def account(page):
        host = urlparse(page.url).hostname or ""
        account.last_issue = ""

        def account_log(message):
            match = re.search(r"\(([a-z_]{3,50})\)$", message)
            if match:
                account.last_issue = match[1]
            print(message, flush=True)

        try:
            # N13: a sign-up or sign-in can make the site email a code that names no application: hold the
            # platform's mail lock from before that click until the code is used (one open challenge per platform).
            token = account_step.form_help.set({"job": job, "ask": None, "budget": {"left": MAX_USER_QUESTIONS},
                                                "ask_user": ask_details if attention.available(profile) else None})
            try:
                with verify_mail.challenge(host):
                    return account_step.run(page, F, host, False, ask_value=ask_account, wait_mail=wait_mail, log=account_log)
            finally:
                account_step.form_help.reset(token)
        except TimeoutError:
            return "failed"  # another lane keeps its challenge open on this platform
    # Also used by apply_one for a code an ATS emails after Submit (Greenhouse security code); asked in the app if
    # the mail does not arrive. Read-only mail access, as for the account step. The employer binds the mail to this
    # application when two lanes wait on one recruiting platform (L9); mail_challenge serializes the code challenges
    # of one platform from before the Submit that triggers them (N13).
    account.wait_mail = wait_mail
    account.mail_challenge = verify_mail.challenge
    account.ask_code = lambda host, url: attention.ask_value("otp", host, url, f"Enter the security code {host} emailed you "
                                                             "for this application", job=label, profile=profile,
                                                             stop=_stop_requested)
    return account


def make_user_asker(profile: dict, job: dict):
    """ask_user() for apply_one: the question (and its options) appears in the app; the form waits for the answer."""
    import attention
    label = " @ ".join(x for x in (job.get("title", ""), job.get("company", "")) if x)
    site = job.get("company") or "A company"
    # Kept with the job, not with this browser: a second pass in the same run (Chromium after Obscura, the visible window)
    # must not put a question to the owner again that he already skipped or let expire.
    skipped = job.setdefault("_skipped_questions", set())  # (question, its options)

    def was_skipped(question, options) -> bool:
        """The same question again. Other options make it another question; one pass may also not have read them at all."""
        mine = tuple(sorted(str(o) for o in options or []))
        return any(q == question and (not o or not mine or o == mine) for q, o in skipped)

    def skip(question, options) -> None:
        skipped.add((question, tuple(sorted(str(o) for o in options or []))))

    def awaited(meta, question):
        """The question as a form asks it, and its field, for a job that its time limit interrupts."""
        # A confirmation also shows a saved answer, and a grouped field its group: keep only the field's own question,
        # or the answer given later is stored under a text that no form asks.
        group, choices = str(meta.get("group") or ""), list(meta.get("choices") or [])
        text = str(meta.get("key") or question) if meta.get("suggest") or group else question
        return text, {"options": [] if meta.get("suggest") and choices == ["Yes", "No"] else choices,
                      "group": group, "multi": bool(meta.get("multi"))}

    def time_left() -> float | None:
        """How long this form can still wait. A question the owner cannot answer in that time is not shown at all."""
        from selected_apply import owner_time_left
        left = owner_time_left()
        return None if left is None else left - OWNER_FILL_SEC

    def ask_together(questions):
        """Every open question of this page at once: one wait, one deadline (attention.ask_values)."""
        out = [None] * len(questions)
        todo = [i for i, q in enumerate(questions) if not was_skipped(q["shown"], q["options"])]
        if not todo or attention.too_late(time_left):
            return out
        waits = [awaited(questions[i]["meta"], questions[i]["shown"]) for i in todo]
        job["_awaiting_answer"], job["_awaiting_field"] = waits[0]
        job["_awaiting_more"] = [{"label": text[:300], "kind": "select" if f["options"] and not f["multi"] else "text",
                                  "options": [] if f["multi"] else [str(o)[:120] for o in f["options"]][:60],
                                  **({"group": f["group"][:300]} if f["group"] else {})} for text, f in waits[1:]]
        from selected_apply import owner_wait
        with owner_wait():
            got = attention.ask_values(site, job.get("url", ""), [
                {"reason": questions[i]["shown"] + (f" Options: {' / '.join(questions[i]['options'])}" if questions[i]["options"] else ""),
                 "meta": {**questions[i]["meta"], "longest": time_left}} for i in todo],
                job=label, profile=profile, stop=_stop_requested, location=str(job.get("location") or ""))
        for k in ("_awaiting_answer", "_awaiting_field", "_awaiting_more"):
            job.pop(k, None)
        for i, value in zip(todo, got):
            out[i] = value
            if not value:
                skip(questions[i]["shown"], questions[i]["options"])
        return out

    def ask_user(question, options, image: bytes | None = None):
        meta = attention._QUESTION_META.get() or {}
        qtype = str(meta.get("qtype") or "")
        img = image if image is not None else meta.get("image")
        # A reply to another question causes a replan. Don't immediately ask
        # again for a field the owner already skipped in this application.
        ordinary = not img and qtype != "captcha"
        if ordinary and (was_skipped(question, options) or attention.too_late(time_left)):
            return None
        reason = question + (f" Options: {' / '.join(options)}" if options else "")
        # Left set if the job limit interrupts the wait: selected_apply.timeout_outcome then knows nothing was sent.
        job["_awaiting_answer"], job["_awaiting_field"] = awaited(meta, question)
        from selected_apply import owner_wait
        with owner_wait(), attention.question_limit(time_left if ordinary else None):
            answer = attention.ask_value("question", site, job.get("url", ""), reason, job=label, profile=profile,
                                          stop=_stop_requested, location=str(job.get("location") or ""),
                                          image=img, qtype=qtype)
        job.pop("_awaiting_answer", None)
        job.pop("_awaiting_field", None)
        if ordinary and not answer:
            skip(question, options)
        return answer
    ask_user.accepts_image = True
    ask_user.many = ask_together
    return ask_user


SIGN_IN_RETURN_S = 20  # how long a finished "Sign in with ..." may take to come back to the employer
SIGN_IN_RETURN_ROUNDS = 2


def make_human(profile: dict, job: dict):
    """human() for apply_one: notify the user and wait in the visible browser (attention.py). None when unavailable."""
    import attention
    if not attention.available(profile):
        return None
    import account_step
    from urllib.parse import urlparse

    def human(page, kind, reason):
        site = (urlparse(page.url).hostname or "the site").replace("www.", "")
        site = "Workday" if "myworkdayjobs" in site else site
        wall_url, create = page.url, []

        def elsewhere() -> str:
            """The other site where a "Sign in with ..." is still open: a window it opened, or this page itself."""
            import remote_view
            import site_accounts
            from career_apply_select import BOARD_RX
            popup = getattr(remote_view, "open_popup", lambda _page: None)(page)
            here = (urlparse(popup.url if popup else page.url).hostname or "").lower()
            hosts = [(urlparse(u).hostname or "").lower() for u in (wall_url, job.get("url") or "", job.get("apply_url") or "")]
            own = hosts[:1] + [h for h in hosts[1:] if not BOARD_RX.search(h)]
            if popup is not None:
                return here or "another site"
            if not here or here in own or any(h and (_same_application_origin(f"https://{h}", f"https://{here}")
                                                     or site_accounts._same_employer(here, h, both=False)) for h in own):
                return ""
            return "" if _candidate_form_scope(page)[0] is not None else here  # the employer's form may live on a third site

        def cleared():
            if create:
                return True
            if kind == "login" and elsewhere():
                return False
            b = _blockers(page)
            if kind == "human_check":
                return not b["challenge"]
            if b.get("challenge") or b.get("denied") or account_step.in_account_recovery(page.url, b["body"]):
                return False
            if account_step.signed_in_page(page) and not account_step.VERIFY_TEXT_RX.search(b["body"]):
                return True
            if re.search(r"/(?:authwall|checkpoint|login|signin|nlogin|applicationmethods)(?:[/.?]|$)", urlparse(page.url).path, re.I):
                return False
            if _fillable_candidate_form(page, b):
                return True
            if (b["password"] or _login_required(page, b)
                    or account_step.VERIFY_TEXT_RX.search(b["body"])
                    or account_step.EMAIL_LOGIN_WALL_RX.search(b["body"])
                    or account_step._email_only_scope(page)[0] is not None):
                return False
            # Workday keeps the same URL across sign-in, recovery, and the actual wizard.
            # A blank loading page or a "check email" interstitial is not evidence of login.
            if site == "Workday" and "/job/" in urlparse(page.url).path.lower():
                if re.search(r"(?im)^\s*(?:sign out|log out|candidate home)\s*$", b["body"]):
                    return True
                return bool(_find_form(page)[0] is not None and any(
                    _nav_kind(btn) in ("next", "submit") for btn in _buttons(page)))
            return True
        # The page can finish loading while the account helper is returning.
        # Rescan a real form before opening a login alert, then let _reach_form
        # check its origin and identity again before any input.
        if kind == "login":
            if _fillable_candidate_form(page, _blockers(page)):
                return True
            ask = job.get("_sign_in_ask") or {}
            offer = bool(ask.get("offer"))
            reason = account_step.sign_in_request(reason if site != "Workday" else "Sign in with your employer account; "
                                                  "Forgot Password works here too", str(ask.get("issue") or ""), offer)
        try:
            page.bring_to_front()
        except Exception:  # noqa: BLE001 - best-effort focus before opening remote browser
            pass
        import remote_view
        from selected_apply import owner_wait

        def view(rid):
            if kind == "login" and offer:
                remote_view.on_create_account(rid, lambda: create.append(True))
            return remote_view.session(rid, page)

        def request(text):
            with owner_wait():
                return attention.ask_and_wait(kind, site, page.url, text, cleared, job=f"{job.get('title')} @ {job.get('company')}",
                                              profile=profile, sleep=lambda sec: page.wait_for_timeout(int(sec * 1000)),
                                              stop=_stop_requested, wait_hook=view)
        done = request(reason)
        if kind != "login":
            return done
        # A sign-in through another site is finished only when that site has sent the browser back.
        for _ in range(SIGN_IN_RETURN_ROUNDS):
            if not done or create or not elsewhere():
                break
            for _ in range(SIGN_IN_RETURN_S):
                if not elsewhere() or _stop_requested():
                    break
                page.wait_for_timeout(1000)
            other = elsewhere()
            if not other or _stop_requested():
                break
            done = request(f"The sign-in on {other} is not finished: it has not returned to {urlparse(wall_url).hostname or site}. "
                           f"Finish it in this window, or go back and use an email and password. {account_step.GOOGLE_NOTE}")
        if create:
            import site_accounts
            site_accounts.no_account_here(wall_url)
            job["_create_account"] = True
            if page.url != wall_url:
                page.goto(wall_url, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT_MS)
            return True
        other = elsewhere()
        if other:
            job["_sign_in_elsewhere"] = other
            return False
        if done:
            account_step.note_hand_sign_in(page, wall_url, cleared, company=str(job.get("company") or ""))
        return done
    return human


def _submit_in_progress(scope, submit, platform, kind) -> bool:
    """After Submit: the pressed control is now disabled or shows a busy label, so the site is still working."""
    for b in _buttons(scope):
        if b.get("form_key") != submit.get("form_key"):
            continue
        if b.get("disabled") and _nav_kind(b, platform, kind) == "submit":
            return True
        if any(re.match(r"^(?:submitting|sending|processing|please wait|loading|saving|wird gesendet|envoi en cours|enviando)\b", t, re.I)
               for t in _labels(b)):
            return True
    return False


# Confirmations SUCCESS_RX does not cover: more English forms and the languages the form controls support.
SITE_SUCCESS_RX = re.compile(
    r"\bthank(?:s| you)(?: very much| so much)? for (?:submitting|sending|completing) (?:your|the) (?:job )?application\b|\bthanks for your application\b|"
    r"\byou(?:'ve|’ve| have) successfully (?:submitted|sent|completed) (?:your|the) (?:job )?application\b|"
    r"\bwe(?:'ve|’ve| have)?(?: successfully)? (?:got|received) your (?:job )?application\b|"
    r"\b(?:your )?job application (?:has been |was )(?:successfully )?(?:received|submitted|sent)\b|"
    r"\b(?:your )?(?:job )?application has (?:now|just) been (?:successfully )?(?:received|submitted|sent)\b|"
    r"\bvielen dank für (?:deine|ihre) bewerbung\b|\bbewerbung (?:ist |wurde )?(?:bei uns )?(?:erfolgreich )?(?:eingegangen|gesendet|abgeschickt|übermittelt|eingereicht)\b|"
    r"\bmerci (?:pour|d['’]avoir envoyé) votre candidature\b|\bvotre candidature a (?:bien )?été (?:bien )?(?:envoyée|transmise|enregistrée|reçue|prise en compte)\b|"
    r"\bgracias por (?:postular\w*|tu solicitud|su solicitud|tu candidatura|su candidatura)\b|"
    r"\b(?:solicitud|candidatura|postulación) (?:ha sido |fue |foi |è stata )?(?:correctamente |con éxito |com sucesso )?(?:enviada|recibida|recebida|inviata|ricevuta)\b|"
    r"\bobrigad[oa] (?:por se candidatar|pela (?:sua )?candidatura)\b|\bgrazie per (?:la tua candidatura|esserti candidat[oa])\b|"
    r"\b(?:bedankt|dank) voor (?:je|uw|jouw) sollicitatie\b|\bsollicitatie is (?:succesvol )?(?:verzonden|ontvangen|verstuurd)\b|"
    r"\btack för din ansökan\b|\btak for din ansøgning\b|\btakk for (?:din )?søknad\w*|\bdziękujemy za (?:aplikację|zgłoszenie)\b|"
    r"ご?応募(?:が完了(?:(?:いた|致)?しました(?!ら)|です)|を受け付け(?:(?:いた|致)?し|させていただき)?ました(?!ら)|(?:いただき|頂き)?(?:誠に)?ありがとうございま)|"
    r"申请已(?:成功)?提交(?!后|之后)|投递成功(?!后|之后|率)|지원이 완료(?:되었|됐)습니다", re.I)
# "Once / if / as soon as ..." before such words announces a confirmation; it is not one.
_NOT_YET_RX = re.compile(r"\b(?:once|when|whenever|after|until|before|if|whether|as soon as|sobald|wenn|falls|nachdem|bevor|bis|ob|"
                         r"lorsque|quand|dès|si|après|avant|une fois|cuando|una vez|después|antes|quando|assim que|depois|após|se|appena|dopo|"
                         r"zodra|wanneer|als|nadat|när|når|efter|etter|gdy|jeśli|po)\b", re.I)


# Words around such a phrase that make it an instruction, a question, a count or a look back.
_BEFORE_RX = re.compile(r"\b(?:make sure|ensure|check|so that|to be (?:considered|valid)|you(?:['\u2019]ll| will| can| should| must) (?:see|find|get|read))\b\W*(?:\w+\W+){0,4}$|"
                        r"\b(?:last|previous|earlier|older|former|other|another) (?:job )?$", re.I)
_BEFORE_COMPLETE_RX = re.compile(r"\b(?:please|confirm|verify|sure|need|must|only|percent)\b", re.I)
_AFTER_RX = re.compile(r"^[^\w.!?]*(?:(?:no|none|0|false|pending|nein|non)\b|(?:only|as soon|once|when|if|after|until|unless|with errors?|by (?:post|mail|phone|e-?mail)|"
                       r"in (?:19|20)\d\d)\b)|^[^.!?]{0,30}?\b\d+\s*(?:%|percent\b|(?:of|/|out of)\s*\d)|^[^.!?]*\?", re.I)
# The page says that it did not work, whatever else it says.
_FAILED_RX = re.compile(r"\b(?:error (?:has |have )?occurred|went wrong|with errors|(?:please )?try again|unfortunately,? (?:an?|we|your|the|something|there)\b[^.]{0,40}\b(?:error|problem|could|unable|fail\w*)|"
                        r"(?:please )?(?:correct|fix|complete|fill in|check) (?:all |any |the )*(?:marked|highlighted|required|missing|red|errors?|fields?|following (?:errors?|fields?|required|problems?|issues?))\b)|"
                        r"fehler (?:ist )?aufgetreten|erreur (?:est survenue|s['\u2019]est produite)|(?:se produjo|ha ocurrido) un error|ocorreu um erro|si è verificato un errore", re.I)


def _states_a_fact(rx, line: str):
    """The match that states a fact: no condition ("Once your application is submitted ..."), no negative, no instruction
    ("Make sure your application is complete"), no question, no count ("complete at 60%") and no look back."""
    for m in rx.finditer(line):
        start = re.split(r"[.!?。！]", line[:m.start()])[-1]
        if (not _NOT_YET_RX.search(start) and not re.search(r"n['\u2019]t\b", start, re.I) and not _BEFORE_RX.search(start) and not _AFTER_RX.search(line[m.end():])
                and not re.search(r"\bonly\b", start, re.I) and not (re.search(r"complete", m.group(0), re.I) and _BEFORE_COMPLETE_RX.search(start))):
            return m
    return None


def _finished(before: str, after: str) -> str:
    """The page says in a full sentence that the application has arrived, and nothing more is asked for it. Used where a form
    is still on the page: "Thank you for applying" alone may head the next step."""
    new = _new_text(before, after)
    if _MORE_TO_DO_RX.search(new):
        return ""
    for line in new.splitlines():
        if re.search(r"\b(?:application (?:has been|was|is)|received your|you(?:['\u2019]ve| have) (?:successfully )?(?:applied|submitted)|bewerbung|candidature|solicitud|candidatura|sollicitatie)\b", line, re.I):
            found = submission_evidence(before, line)
            if found and not re.search(r"\bcomplete", found, re.I):  # complete = filled in, on a page before the Submit
                return found
    return ""


def _application_surface(scope) -> dict:
    try:
        return scope.evaluate(SURFACE_JS)
    except Exception:
        return {}


# Any other sentence about this application that sounds like a receipt. The words alone prove nothing (contract P8): the form
# must be gone and the application's own site must have accepted a write.
_RECEIPT_RX = re.compile(r"\b(?:received|submitted|completed?|thanks?|thank you|successful(?:ly)?|you applied on \w)", re.I)
_RECEIPT_ABOUT_RX = re.compile(r"\bapplication\b|\bapplying\b|\bsubmission\b|\bsuccessfully submitted\b|\byou applied on \w", re.I)
_NOT_DONE_RX = re.compile(r"\b(?:not|never|no(?!\.? ?\d)|cannot|failed|errors?|problems?|incomplete|unsuccessful\w*|draft|sav(?:ed|ing)|pending|almost|nearly|"
                          r"remaining|start(?:ed|ing)?|beg[iau]n(?:ning)?|please|percent|steps?|in progress|verif\w+|interest(?:ed)?|"
                          r"(?:can|could|may|might|should|must|will|would|shall|to|needs?) (?:\w+ )?(?:be |get )?(?:complet|submit|receiv|finish)\w*|"
                          r"(?:complete|submit|finish|continue) (?:your|the|this|an?|my))\b|n['\u2019]t\b|%|\?", re.I)
_LOOK_BACK_RX = re.compile(r"\b(?:last|previous|earlier|older|former|another|other) (?:job )?application|\bbeing (?:received|submitted|completed)\b|\bcontinues?\b|"
                           r"\b(?:make sure|ensure|check|so that)\b|[:=]\s*(?:0|no)\b|\b\d+\s*(?:of|/)\s*\d", re.I)
_MORE_TO_DO_RX = re.compile(r"\b(?:verify|confirm|validate) (?:your|the|this) (?:e-?mail|address|account|identity|application|submission)|"
                            r"\b(?:to|and|then|must|please|before (?:we|you)) (?:complete|finish|finali[sz]e|submit|activate|sign) (?:it|this|your|the)\b|"
                            r"\b(?:one|a|the) (?:more|last|final|next) step\b|\bis not (?:yet )?(?:complete|submitted|finished)\b", re.I)


_MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
_DATE_RX = re.compile(r"\b(\d{4})-(\d\d)-(\d\d)\b|\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b|\b(\d{1,2})(?:st|nd|rd|th)?\.? (jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?(?: (\d{4}))?\b|"
                      r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? (\d{1,2})(?:st|nd|rd|th)?\b,?(?: (\d{4}))?", re.I)


def _older_date(line: str) -> bool:
    """The line carries a day that is over: it speaks about an earlier application."""
    today = datetime.date.today()
    for m in _DATE_RX.finditer(line):
        g = m.groups()
        tries = ([(g[0], g[1], g[2])] if g[0] else [(g[5], g[4], g[3]), (g[5], g[3], g[4])] if g[3] else
                 [(g[8] or today.year, _MONTHS[g[7].lower()], g[6])] if g[6] else [(g[11] or today.year, _MONTHS[g[9].lower()], g[10])])
        days = []
        for y, mo, d in tries:
            with suppress(ValueError):
                day = datetime.date(int(y), int(mo), int(d))
                if not (g[0] or g[3] or g[8] or g[11]) and (day - today).days > 180:
                    day = day.replace(year=day.year - 1)  # "3 December" read in January
                days.append((today - day).days)
        if days and all(gone > 1 for gone in days):
            return True
    return False


def _about_this(new: str, job: dict | None) -> str:
    """The new lines without those about another application: one that names another job, or a day that is over."""
    if not job:
        return new
    import posting_page
    return "\n".join(x for x in new.splitlines() if not _older_date(x) and not any(
        posting_page.is_other_title(p, job) for p in re.split(r"\t+|\s*[|,•·:]\s*|\s[-–—]\s|\b(?:as|for|as an?|for the)\b(?= )", x)))


# Something is still open, or the site did not take it, whatever else the page says.
_OPEN_STEP_RX = re.compile(r"\b(?:open|click|follow|use|press|tap)\b[^.\n]{0,40}\b(?:link|button)\b[^.\n]{0,40}\b(?:e-?mail|mail|inbox|message)\b(?![^.\n]{0,60}\b(?:track|view|manage|see|check|follow|status)\b)|\bonly then\b|"
                           r"\b(?:could|can|did|was|were)(?: ?not|n['\u2019]t) (?:take|accept|process|save|store|register|receive) (?:your|the|this)\b", re.I)


def _open_point(new: str, job: dict | None = None) -> str:
    """Why the page's own confirmation is not believed: another line says that the site did not take it, or that a step is open."""
    import career_apply_blanks as blanks
    line = next((x for x in new.splitlines() if _OPEN_STEP_RX.search(x)), "")
    if line:
        return f'it also says "{line.strip()[:160]}"'
    kind, sentence = blanks.site_refusal([x for x in new.splitlines() if not SUCCESS_RX.search(x)])
    return f'it also says "{sentence[:160]}"' if kind in ("closed", "session_ended", "not_accepted", "not_eligible", "limit") else ""


_BARE_RX = re.compile(r"\b(?:your|we|you|thanks?|thank|has|have|was|is)\b|\b(?:ihre?|deine?|votre|su|tu|sua|je|uw)\b", re.I)
_LISTED_JS = r"""line => { const one = t => String(t || '').replace(/\s+/g, ' ').trim(), hits = [...document.querySelectorAll('li,td,th,dt,dd,ol *,[class*=step i],[class*=timeline i],[class*=progress i],[class*=tracker i],[class*=stage i]')]
  .filter(e => e.getClientRects().length && one(e.innerText) === one(line)); return hits.length > 0; }"""


def _only_a_label(line: str, page) -> bool:
    """"Application submitted" as an entry of a list, a table or a row of steps names a state, not this application."""
    if page is None or _BARE_RX.search(line) or len(line.split()) > 6 and "\t" not in line:
        return False
    if "\t" in line:
        return True
    try:
        return any(sc.evaluate(_LISTED_JS, line) is True for sc in _scopes(page))
    except Exception:  # noqa: BLE001
        return False


def submission_evidence(before: str, after: str, *, form_gone: bool = False, sent: bool = False, job: dict | None = None, page=None) -> str:
    """Require a new, explicit application confirmation. URLs and generic thanks are insufficient.
    form_gone: nothing of the form is left. sent: the application's own site accepted a write (blanks.Traffic.accepted).
    job, page: lines about another job or an older application, and mere labels in a list of states, are left out."""
    previous = {norm(m.group(0)) for rx in (SUCCESS_RX, SITE_SUCCESS_RX) for m in rx.finditer(before)}
    new = _about_this(_new_text(before, after), job)
    if page is not None:
        new = "\n".join(x for x in new.splitlines() if not (SUCCESS_RX.search(x) or _RECEIPT_RX.search(x)) or not _only_a_label(x, page))
    lines = new.splitlines()
    failed = {i + near for i, line in enumerate(lines) if _FAILED_RX.search(line) for near in (-2, -1, 0, 1, 2)}
    for i, line in enumerate(lines):
        if i in failed:
            continue
        if re.search(r"\b(?:not|never|hasn['\u2019]t|wasn['\u2019]t|isn['\u2019]t|unable|failed|could not|cannot|once|when|after|until|"
                     r"nicht|n['\u2019]a pas|échoué|non è|niet|inte|ikke)\b", line, re.I) and not SUCCESS_RX.search(line):
            continue
        if re.search(r"\b(?:not|never|hasn['\u2019]t|wasn['\u2019]t|isn['\u2019]t|unable|failed|could not|cannot)\b", line, re.I):
            continue
        match = _states_a_fact(SUCCESS_RX, line) or _states_a_fact(SITE_SUCCESS_RX, line)
        if match and norm(match.group(0)) not in previous:
            return line[:300]
    return _receipt(new) if form_gone and sent and not _MORE_TO_DO_RX.search(new) else ""


def _receipt(text: str) -> str:
    return next((sentence.strip()[:300] for sentence in re.split(r"(?<=[.!?])\s+|\n", text)
                 if _RECEIPT_RX.search(sentence) and _RECEIPT_ABOUT_RX.search(sentence) and not _LOOK_BACK_RX.search(sentence)
                 and not _NOT_DONE_RX.search(sentence) and not _NOT_YET_RX.search(sentence)), "")


def _may_be_sent(before: str, after: str) -> bool:
    """Is there any text that could be a confirmation? Then nobody may call the application "not sent"."""
    return bool(submission_evidence(before, after) or _receipt(_new_text(before, after)))


def _field_name(d: dict) -> str:
    """The form's own name for a control (first label part), without a required mark. Never an answer."""
    name = str(d.get("label") or d.get("name") or d.get("kind") or "").split(" | ")[0]
    return re.sub(r"[\s*:\u2731]+$", "", re.sub(r"\(optional\)", "", name, flags=re.I)).strip()[:120]


def _resume_not_sent(d: dict, detail: str = "") -> str:
    return (f"Not sent: the resume did not attach to the form ({_field_name(d)}){': ' + detail if detail else ''}. "
            "The bot did not press Submit. Retry, or apply yourself.")


def _answers_lost(scope, state, F, res) -> bool:
    """Read the step back and refill what the page cleared; True (with the reason in res) when it cannot be kept."""
    import career_apply_upload
    lost = career_apply_upload.recheck(scope, state, F)
    if lost.get("moved"):
        return True  # res says where to
    refused = "" if lost else state.refusal(scope)
    if refused:
        slot = max(state.uploads.values(), key=lambda s: s["at"])["desc"]
        if intent(slot) == "resume":
            res.update(status="unresolved", reason_code="resume_upload_failed", reason=_resume_not_sent(slot, refused))
            return True
    if not lost:
        return False
    if lost["resume"]:
        res.update(status="unresolved", reason_code="resume_upload_failed",
                   reason=_resume_not_sent({"label": lost["field"]}, "the site removed the file again after the upload"))
    elif lost["kept"]:
        res.update(status="unresolved", reason_code="value_replaced",
                   reason=f"The site keeps replacing your answer in {lost['field'][:300]} with a value of its own. Nothing was sent. "
                          "Open the form, correct this field and send it yourself.")
    else:
        res.update(status="unresolved", reason=f"could not fill required field {lost['field'][:300]}: the site cleared it again each time it was filled")
    return True


OLD_RESUME_QUESTION = "The employer's site still holds an older resume. Replace it with your current NextRole resume?"


def _current_resume_in_slot(page, scope, F, dry, res, state, job, ask_user) -> str:
    """Contract 12.8: the resume saved in NextRole takes the place of an older one in this application's resume slot.
    "" = nothing to do, "again" = the slot changed, "keep" = the owner wants the old one, "stop" = res says why."""
    import career_apply_upload as uploads
    path = F.get("resume_path")
    slot = uploads.old_resume(scope, path)
    if not slot:
        return ""
    if dry:
        res["resume_action"] = "would_replace"  # a preview changes nothing on the site
        return "keep"
    if not (slot["current"] and slot["radios"]):  # choosing the current one among saved files replaces nothing
        import form_qa
        saved = form_qa.saved(F, OLD_RESUME_QUESTION, job)
        wish = uploads.preference(dict(F, replace_old_resume=saved) if uploads.preference(F, "replace_old_resume") is None else F, "replace_old_resume")
        if wish is None and ask_user is not None:
            try:
                reply = str(ask_user(OLD_RESUME_QUESTION, ["Yes", "No"]) or "").strip()
            except Exception:  # noqa: BLE001 - nobody answered
                reply = ""
            wish = uploads.preference({"replace_old_resume": reply}, "replace_old_resume")
            if wish is not None:
                form_qa.keep(F, OLD_RESUME_QUESTION, reply, job)
                try:
                    form_qa.remember(OLD_RESUME_QUESTION, reply, job.get("company", ""), location=job.get("location", ""),
                                     job_url=job.get("url", ""), job_id=job.get("id"), job_title=job.get("title", ""), options=["Yes", "No"])
                except Exception as e:  # noqa: BLE001 - the answer still counts for this application
                    print(f"resume wish not saved: {type(e).__name__}", flush=True)
        if wish is None:
            _stop_for_answers(res, [{"kind": "radio", "label": OLD_RESUME_QUESTION, "required": True,
                                     "options": [{"text": "Yes", "value": "Yes"}, {"text": "No", "value": "No"}]}],
                              job, "Your decision is needed: ", "input_required")
            return "stop"
        if not wish:
            res["resume_action"] = "kept_old"
            return "keep"
    why: dict = {}
    how = uploads.replace_old_resume(scope, slot, path, state, why)
    if not how:
        removed = bool(state.old_resume.get("removed"))
        if why.get("stopped") and not removed:
            res.update(status="stopped", reason="kill switch requested before submission")
            return "stop"
        res.update(status="unresolved", reason_code="resume_upload_failed",
                   reason="Not sent: your current resume could not take the place of the older one on the site: " + str(why.get("reason") or "no reason shown")[:300]
                   + (". The older resume is no longer in this form" if removed else "") + ". The bot did not press Submit. Retry, or apply yourself.")
        return "stop"
    res["resume_action"], res["resume_replaced"] = how, {"old": slot["old"][:5], "new": Path(str(path)).name}
    print(f"RESUME_SLOT {how} old={len(slot['old'])}", flush=True)
    uploads.note_resume_on_site(scope, path)
    _tag_resume_box(scope)
    return "again"


def _untick_follow(scope, F) -> str:
    """LinkedIn ticks "Follow <company>" by itself. It is taken out unless the owner asked for it. "" = done or not there."""
    from career_apply_upload import preference
    if preference(F, "follow_company"):
        return ""
    try:
        return scope.evaluate(r"""() => { let left = '';
          for (const e of document.querySelectorAll('input[type=checkbox]')) {
            const label = [...(e.labels || [])].map(l => l.innerText || '').join(' ').replace(/\s+/g, ' ').trim() || e.getAttribute('aria-label') || '';
            if (!/follow-?company/i.test(e.id + ' ' + e.name) && !/^follow\b.{1,120}\b(?:page|to stay|company|updates?)\b/i.test(label)) continue;
            if (e.checked) (e.labels?.[0] || e).click();
            if (e.checked) e.click();
            if (e.checked) left = label || 'Follow company'; }
          return left; }""") or ""
    except Exception as e:  # noqa: BLE001 - never a reason to lose the application
        print(f"follow box unread: {type(e).__name__}", flush=True)
        return ""


def _upload_busy(scope) -> str:
    try:
        return scope.evaluate(UPLOAD_BUSY_JS) or ""
    except Exception:  # noqa: BLE001 - an unreadable page shows no busy status
        return ""


def _wait_resume_settle(page, scope) -> None:
    """Wait at most RESUME_SETTLE_MS while the resume upload box shows work in progress, ending early on STOP.
    It never blocks or fails the application: Submit follows whatever the box shows (final B45 shape)."""
    deadline = time.monotonic() + RESUME_SETTLE_MS / 1000
    while _upload_busy(scope) and time.monotonic() < deadline and not (ROOT / "data" / "STOP").exists():
        page.wait_for_timeout(250)


def _mark_resume_done(scope, d: dict) -> None:
    try:
        loc = scope.locator(f'[data-ajs="{d["i"]}"]').first
        if loc.count():
            loc.evaluate("e => { e.setAttribute('data-ajs-resume-done', '1'); e.__ajsTook = true; }", timeout=UPLOAD_EVAL_MS)
    except Exception:  # noqa: BLE001 - a swapped-out input is gone and cannot be uploaded into again
        pass


def _resume_still_held(scope, d: dict, val: str) -> bool:
    if d.get("uploaded"):
        return True
    fname = Path(str(val)).name.strip().lower()
    if not fname:
        return False
    try:
        loc = scope.locator(f'[data-ajs="{d["i"]}"]').first
        return bool(loc.count() and loc.evaluate(_DROPZONE_SHOWS_JS, fname, timeout=UPLOAD_EVAL_MS))
    except Exception:  # noqa: BLE001 - unreadable input: do not assume it still holds the resume
        return False


def _tag_resume_box(scope) -> None:
    try:
        scope.evaluate("() => document.querySelector('[data-ajs-ctrlbox]')?.setAttribute('data-ajs-resumebox', '1')")
    except Exception:  # noqa: BLE001 - the tag only helps the busy check
        pass

def _of_this_form(scope, script: str) -> list:
    """The result of a page script that skips disabled controls, without the controls of other forms on the page. Those
    count as disabled for this one synchronous call; nothing in the page changes."""
    found = scope.evaluate(script) or []
    if not found:
        return found
    own = [d["i"] for d in _this_form(scope) if d.get("i")]
    return scope.evaluate("""ids => { const own = new Set(ids.map(i => document.querySelector('[data-ajs="' + i + '"]')?.form).filter(Boolean));
      const others = own.size ? [...document.querySelectorAll('input,select,textarea')].filter(e => e.form && !own.has(e.form)
        && [...e.form.querySelectorAll('button,input[type=submit]')].some(b => b.type === 'submit')) : [];
      others.forEach(e => Object.defineProperty(e, 'disabled', {value: true, configurable: true}));
      try { return (%s)(); } finally { others.forEach(e => { delete e.disabled; }); } }""" % script, own) or []


def _field_errors(scope) -> list[str]:
    try:
        return _of_this_form(scope, FIELD_ERRORS_JS)
    except Exception:
        return []


def _linkedin_alerts(scope) -> list[str]:
    from career_apply_js import LINKEDIN_ALERTS_JS
    try:
        return scope.evaluate(LINKEDIN_ALERTS_JS) or []
    except Exception:  # noqa: BLE001 - only used to explain a stop
        return []


# step_stuck evidence: visible required controls the last _collect did not tag (data-ajs), and the visible text of
# LinkedIn inline errors / live regions. Element text only: input values are not part of innerText.
from career_apply_js import _SURFACE_HELPERS  # noqa: E402
STUCK_DIAGNOSTICS_JS = r"""() => {
""" + _SURFACE_HELPERS + r"""
  const missed = [...root.querySelectorAll('[aria-required=true],[required]')]
    .filter(e => vis(e) && !e.hasAttribute('data-ajs') && !e.querySelector('[data-ajs]')).length;
  const counterNoise = /^\d+\s*(?:\/\s*\d+|\bof\s+\d+\s+characters?)(?:\s+\d+\s+of\s+\d+\s+characters?)?$/i;
  const inline = [...document.querySelectorAll('.artdeco-inline-feedback,[role=alert],[aria-live]')]
    .filter(e => vis(e) && !e.querySelector('input,select,textarea')).map(txt)
    .filter(s => s && !counterNoise.test(s.trim()));
  return {missed, inline: [...new Set(inline)].join('; ').slice(0, 200)};
}"""


def _stuck_diagnostics(scope) -> dict:
    try:
        return scope.evaluate(STUCK_DIAGNOSTICS_JS) or {}
    except Exception:  # noqa: BLE001 - only used to explain a stop
        return {}


LINKEDIN_JOB_PATH_RX = re.compile(r"/jobs/view/(?:[^/?#]*-)?(\d+)(?:[/?#]|$)")
LINKEDIN_JOB_QUERY_RX = re.compile(r"(?:^|&)currentJobId=(\d+)(?:&|$)")


def _linkedin_job_id(url) -> str:
    """The numeric LinkedIn job id in a linkedin.com job URL (/jobs/view/<id>, /jobs/view/<slug>-<id>, currentJobId)."""
    try:
        u = urlparse(url or "")
    except (TypeError, ValueError):
        return ""
    if not LINKEDIN_UNWRAP_HOST_RX.search((u.hostname or "").rstrip(".")):
        return ""
    m = LINKEDIN_JOB_PATH_RX.search(u.path) or LINKEDIN_JOB_QUERY_RX.search(u.query)
    return m.group(1) if m else ""


def _posting_mismatch(page, job: dict, body: str) -> str:
    """LinkedIn: why this page is not the selected posting ("" = it is). Company as _external_route checks it; the
    numeric job id of job["url"] against page.url and the canonical link."""
    # Only linkedin.com pages, where every live LinkedIn posting is shown (offline fixtures on other hosts are not).
    if not LINKEDIN_UNWRAP_HOST_RX.search((urlparse(page.url).hostname or "").rstrip(".")):
        return ""
    if job.get("company") and not title_matches(job["company"], body, need=1.0):
        return "the page names a different company than the selected job"
    want = _linkedin_job_id(job.get("url", ""))
    if not want:
        return ""
    try:
        canonical = page.evaluate("() => document.querySelector('link[rel=canonical]')?.href || ''")
    except Exception:  # noqa: BLE001
        canonical = ""
    if any(got and got != want for got in (_linkedin_job_id(page.url), _linkedin_job_id(canonical))):
        return "the page shows a different LinkedIn job than the selected one"
    return ""


def _step_signature(scope, descs=None, buttons=None):
    """Structural fingerprint; ignore filled values, checked state and transient validation text."""
    surface = _application_surface(scope)
    descs = _collect(scope) if descs is None else descs
    buttons = _buttons(scope) if buttons is None else buttons
    fields = _field_structure(descs)
    actions = tuple((norm(b.get("text")), norm(b.get("aria"))) for b in buttons
                    if _button_match(b, NEXT_RX) or _button_match(b, SUBMIT_RX) or _nav_kind(b))
    return (scope.url, surface.get("key"), norm(surface.get("heading")), fields, actions)


def _ask_for_entry(d: dict, choices: list, job: dict, F: dict, ask_user) -> str:
    """The site takes only an entry of its own list and none equals the saved answer: the owner picks one. "" = no answer."""
    import form_qa
    label = _field_name(d)
    try:
        reply = str(ask_user(label, list(choices)) or "").strip()
    except Exception:  # noqa: BLE001 - nobody answered
        return ""
    entry = next((c for c in choices if norm(c) == norm(reply)), "")
    if entry:
        import question_meaning as qm
        if qm.always_asked(qm.understand(d, job)) or qm.always_asked(qm.understand({"label": label, "kind": "text"}, job)):
            from career_apply_decide import _once_key
            F.setdefault("_only_here", {})[_once_key(d)] = entry  # a government id and the like: for this form only, never stored
            return entry
        form_qa.keep(F, dict(d, label=label), entry, job)
        try:
            form_qa.remember(label, entry, job.get("company", ""), location=job.get("location", ""), job_url=job.get("url", ""),
                             job_id=job.get("id"), job_title=job.get("title", ""), options=list(choices), context=form_qa.place(dict(d, label=label), job)[1])
        except Exception as e:  # noqa: BLE001 - it still counts for this application
            print(f"list answer not saved: {type(e).__name__}", flush=True)
    return entry


def _question_key(d: dict) -> tuple:
    return d.get("kind"), norm(d.get("label")), norm(d.get("group"))


_AGREE_RX = re.compile(r"^(?:(?:yes,? )?i (?:accept|agree|consent|acknowledge)|(?:accept|agree)(?: (?:&|and) (?:continue|proceed))?|i have read .{0,60}|"
                       r"(?:ich )?(?:akzeptiere[n]?|stimme zu|zustimmen)|j['\u2019]accepte|accepter|acepto|aceptar|aceito|aceitar|accetto|accetta|akkoord|accepteren)\W*$", re.I)
_AGREE_ABOUT_RX = re.compile(r"agreement|privacy|consent|terms|conditions|declaration|disclaimer|statement|data protection|datenschutz|einwilligung|"
                             r"confidentialit|privacidad|privacidade|protecci[oó]n de datos|informativa|voorwaarden", re.I)


def step_kind(scope, descs, buttons, last_signature) -> str:
    """What the page in front of us is, inside an application that already runs: "form" (fields and Next/Submit), "review"
    (Next/Submit alone), "agreement" (the owner must accept something), "unknown" (the same step as before, or none of these)."""
    if last_signature is not None and _step_signature(scope, descs=descs, buttons=buttons) == last_signature:
        return "unknown"
    # A link that leads to an address (similar jobs, home) is no step of this form.
    moves = [b for b in sum(_nav_controls(buttons), []) if b.get("tag") != "a" or b.get("soft") or re.match(r"^(?:#|javascript:|$)", b.get("href") or "", re.I)]
    fields = [d for d in descs if d.get("widget") != "popup_list"]
    if moves:
        return "form" if fields else "review"
    # A step with one open question and no button: such a page moves on by itself once the question is answered.
    if any(d.get("required") and d.get("chosen") is not False and d.get("kind") in ("radio", "select", "text", "textarea") and _field_empty(d)
           and (d.get("type") or "").lower() not in ("password", "search", "email") for d in fields):
        return "form"
    surface = _application_surface(scope)
    if (all(d.get("kind") == "checkbox" for d in fields) and _AGREE_ABOUT_RX.search(f"{surface.get('heading') or ''} {(surface.get('text') or '')[:800]}")
            and any(not b.get("cookie") and not b.get("aux") and any(_AGREE_RX.match(t) for t in _labels(b)) for b in buttons)):
        return "agreement"
    return "unknown"


def _agreement(page) -> str:
    """The heading of an agreement page ("" = this is none)."""
    for sc in _scopes(page):
        if step_kind(sc, _collect(sc), _buttons(sc), None) == "agreement":
            surface = _application_surface(sc)
            heads = [h.strip() for h in re.split(r"\n|\s{2,}", surface.get("heading") or "") if h.strip()]
            return next((h for h in heads if _AGREE_ABOUT_RX.search(h)), heads[0] if heads else "an agreement")[:120]
    return ""


_PLACE_GATE_RX = re.compile(r"(?:country|location|place|region) (?:of|and|or|/|&) ?(?:your )?(?:residence|language)|residence|residing|where (?:do you live|are you (?:based|located))|"
                            r"select your (?:country|location|region)|country|wohnsitz|wohnort|pays de r[eé]sidence|pa[ií]s de residencia|pa[ií]s de resid[eê]ncia", re.I)
_LANGUAGE_RX = re.compile(r"\blanguage\b|sprache|langue|idioma|lingua|\btaal\b", re.I)


def _consent_place(page, F: dict) -> str:
    """A step before the form that shows its consent text only after the country (and language) was chosen: nothing but such
    lists and no way on. His country and English are chosen, so that the text can be shown to him; accepting stays his.
    -> what is to be accepted, "" = this is no such step."""
    from locale_options import match_locale_option
    country = str(F.get("country") or "")

    def is_home(part: str) -> bool:
        return bool(country) and match_locale_option([{"text": part}], country) == (True, 0)
    for sc in _scopes(page):
        fields = _collect(sc)
        if not fields or len(fields) > 2 or any(d.get("kind") != "select" or d.get("widget") for d in fields) or sum(_nav_controls(_buttons(sc)), []):
            continue
        before = _body_text(page)
        for d in fields:
            label, options = _field_name(d), d.get("options") or []
            parts = [[p.strip() for p in re.split(r"\s[-\u2013\u2014|/]\s|[,()|/]", str(o.get("text") or "")) if p.strip()] for o in options]
            home = [i for i, ps in enumerate(parts) if any(is_home(p) for p in ps)]
            english = [i for i, ps in enumerate(parts) if any(norm(p) == "english" for p in ps)]
            if _PLACE_GATE_RX.search(label) and home:
                hits = home if len(home) == 1 else [i for i in home if i in english]
            elif _LANGUAGE_RX.search(label) and not home:
                hits = english
            else:
                hits = []
            if len(hits) != 1 or not _apply_action(sc, d, "select", hits[0], F):
                return ""
            for _ in range(12):  # the text is fetched or drawn for this country
                page.wait_for_timeout(250)
                found = _agreement(page)
                if found:
                    return found
                # The button that accepts came with this choice, so the text that came with it is what it accepts.
                if any(not b.get("cookie") and not b.get("aux") and any(_AGREE_RX.match(t) for t in _labels(b)) for b in _buttons(sc)):
                    new = [x for x in (" ".join(y.split()) for y in _new_text(before, _body_text(page)).splitlines()) if len(x) > 20]
                    return (new[0] if new else _application_surface(sc).get("heading") or "an agreement")[:120].strip()
        return ""
    return ""


def _next_step(page, scope, signature) -> tuple:
    """(scope, fields, kind) of the step a Next led to, although it does not look like a form of its own: a review page
    without fields, or questions on a page without a form tag. The caller checked job, login and human check already."""
    for sc in _scopes(page):
        if not _same_application_origin(signature[0], sc.url) and sc is not scope:
            continue
        descs, buttons = _collect(sc), _buttons(sc)
        kind = step_kind(sc, descs, buttons, signature)
        if kind != "unknown":
            return sc, descs, kind
    return None, [], "unknown"


_SURE_RX = re.compile(r"\b(?:are you sure|do you (?:really |still )?(?:want|wish) to (?:submit|send|apply|continue|proceed)|(?:please )?confirm (?:your |the )?(?:submission|application)|"
                      r"(?:ready|about) to (?:submit|send)|(?:cannot|can't|won't be able to|not be able to) (?:be )?(?:edit|change)\w* (?:it |your application )?after|"
                      r"sind sie sicher|möchten sie .{0,40}(?:absenden|senden)|[êe]tes-vous s[ûu]r|est[áa]s? seguro|tem certeza|sei sicuro|weet (?:je|u) (?:het )?zeker)\b", re.I)
_ERROR_WORDS_RX = re.compile(r"\b(?:required|invalid|error|missing|failed|incorrect|try again|cookies?|newsletter)\b", re.I)
_OPEN_DIALOG_JS = r"""() => [...document.querySelectorAll('[role=dialog],[role=alertdialog],dialog[open],[aria-modal=true]')]
  .filter(e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden' && e.querySelector('button,[role=button],input[type=submit],input[type=button],a'))
  .map(e => ({text: (e.innerText || '').trim(), own: (window.__ajsDialogs || []).includes(e) || (window.__ajsPressedEls || []).some(x => x[1] && e.contains(x[1]))
    || [...e.querySelectorAll('input:not([type=hidden]),textarea,select')].filter(x => x.getClientRects().length).length > 1})).filter(x => x.text)"""


def _second_confirmation(page, before: str, nothing_sent: bool = False) -> str:
    """The question of a dialog that opened after Submit ("Are you sure?"). It is reported, never pressed. When surely
    nothing was sent, a new dialog with a button that sends, continues or confirms counts whatever its words are.
    A dialog that was open before, or that holds the form itself, is no new question: only a new line in it can ask one."""
    known = " ".join(before.split())
    lines = {" ".join(x.split()) for x in before.splitlines()}
    for sc in _scopes(page):
        try:
            texts = sc.evaluate(_OPEN_DIALOG_JS)
        except Exception:  # noqa: BLE001
            continue
        for found in texts:
            if found["own"]:
                asked = next((x for x in (" ".join(y.split()) for y in found["text"].splitlines()) if x and x not in lines and _SURE_RX.search(x)), "")
                if asked:
                    return asked[:160]
                continue
            t = " ".join(found["text"].split())
            if t not in known and _SURE_RX.search(t):
                return next((x.strip() for x in re.split(r"(?<=[.?!])\s", t) if _SURE_RX.search(x)), t)[:160]
            if nothing_sent and t not in known and re.search(r"\b(?:submit|send|confirm|continue|proceed|apply|yes|absenden|senden|envoyer|enviar|invia)\b", t, re.I) and not _ERROR_WORDS_RX.search(t):
                return t[:160]
    return ""


def _popup_texts(page, pages) -> list[str]:
    """What the tabs opened by the press show, as far as they belong to the same site."""
    return [_body_text(p) for p in pages if not p.is_closed() and _same_application_origin(page.url, p.url)]


def _watch_native_dialogs(page):
    """What the press opens outside the page: the browser's own confirm() box is answered No (as before) and its question
    is kept, the text of an alert() is kept, and so are the tabs."""
    from types import SimpleNamespace
    seen = SimpleNamespace(question="", messages=[], pages=[])

    def on_dialog(dialog):
        try:
            if dialog.type == "confirm":
                seen.question = seen.question or dialog.message or "Are you sure?"
            elif dialog.type == "alert" and dialog.message:
                seen.messages.append(dialog.message)
            dialog.accept() if dialog.type in ("alert", "beforeunload") else dialog.dismiss()
        except Exception:  # noqa: BLE001 - the page is gone
            pass

    def stop():
        for event, fn in (("dialog", on_dialog), ("popup", on_popup)):
            try:
                page.remove_listener(event, fn)
            except Exception:  # noqa: BLE001
                pass
    def on_popup(tab):
        seen.pages.append(tab)

    for event, fn in (("dialog", on_dialog), ("popup", on_popup)):
        try:
            page.on(event, fn)
        except Exception:  # noqa: BLE001 - a stand-in page in a test
            pass
    seen.stop = stop
    return seen


def _field_structure(descs):
    return tuple((d["kind"], norm(d.get("label")), d.get("name", ""), d.get("id", ""), bool(d.get("required")),
                  tuple(norm(o.get("text")) for o in d.get("options", []) if d.get("widget") != "popup_list")) for d in descs
                 if not d.get("chooser"))  # an upload button shows the file name afterwards: not a new question
