"""Whose job does this page show, and is this form the application for it?

One place for the proof that a page, a button or a form belongs to another job than the chosen one. Everything is read from what
the page says about itself: its heading, the lines below it, its job data and its address. Silence is no contradiction."""
from __future__ import annotations

from contextvars import ContextVar
import re
from urllib.parse import urlsplit

from posting_identity import site_number

job_of_run: ContextVar[dict | None] = ContextVar("job_of_run", default=None)  # the chosen job, for readers that get only a page

_READ_JS = r"""() => {
  const vis = e => !!e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden';
  const one = t => String(t || '').replace(/\s+/g, ' ').trim();
  const h1 = [...document.querySelectorAll('h1')].filter(e => vis(e) && one(e.innerText));
  const near = [];
  if (h1.length) {  // the short lines right below the heading: "Acme, Pune, India"
    let box = h1[0];
    while (box.parentElement && box.parentElement !== document.documentElement && one(box.innerText).length - one(h1[0].innerText).length < 40) box = box.parentElement;
    const lines = String(box.innerText || '').split('\n').map(one).filter(Boolean);
    const at = lines.indexOf(one(h1[0].innerText.split('\n').find(x => one(x))));
    for (const line of lines.slice(at + 1, at + 7)) { if (line.length > 120) break; near.push(line); }
  }
  return {h1: h1.map(e => one(e.innerText)).slice(0, 6), near, doc: one(document.title), site: one(document.querySelector('meta[property="og:site_name"]')?.content),
    data: [...document.querySelectorAll('script[type="application/ld+json"]')].slice(0, 20).map(s => s.textContent.slice(0, 200000)), text: one(document.body?.innerText).slice(0, 20000)};
}"""


def read(scope) -> dict:
    try:
        seen = scope.evaluate(_READ_JS)
    except Exception:  # noqa: BLE001 - a page that is still moving says nothing
        return {}
    if not isinstance(seen, dict) or not isinstance(seen.get("h1"), list):
        return {}
    import career_resolve
    seen["posts"] = career_resolve.job_data("".join(f'<script type="application/ld+json">{t}</script>' for t in seen.get("data") or []))
    return seen


# ---------------------------------------------------------------- titles
_SEP_RX = re.compile(r"\s+(?:-|–|—|\||@|::|·)\s+|\n")
_FILLER = set("apply applying application for now to the a an of at and in on with as our your job role position vacancy opening career careers join us we are hiring m w d f x all genders remote hybrid onsite "
              "full time part fulltime parttime permanent contract form online new urgent".split())
_LEVELS = {"senior", "sr", "junior", "jr", "lead", "principal", "staff", "head", "chief", "director", "intern", "internship", "trainee", "apprentice", "graduate", "assistant", "deputy"}
_LONGER = {"sr": "senior", "jr": "junior", "internship": "intern"}


def _words(title) -> set:
    import career_apply_browser as cb
    return {_LONGER.get(w, w) for w in cb._title_key(title).split()} - _FILLER


def names_title(text, job: dict) -> bool:
    import career_apply_browser as cb
    line = f" {cb._title_key(text)} "
    return any(f" {k} " in line for k in cb._title_keys(job))


def is_other_title(text, job: dict, levels: bool = False) -> bool:
    """A text that is the title of another job: it names a profession, and each title has a word the other lacks. levels:
    another level alone ("Senior ...") makes it another job too. Boards often leave it out, so only where two jobs can meet."""
    from apply_confirm import JOB_NOUN_RX
    if re.search(r"[.!?…]\s*$|(?<!\bsr)(?<!\bjr)[.!?]\s+\S|\b(?:we|you|our|your|us|wir|nous|nosotros)\b", str(text or "").strip(), re.I):
        return False  # a sentence about a job ("We look for an engineer."), not its name
    if not text or len(str(text)) > 120 or not JOB_NOUN_RX.search(str(text)) or names_title(text, job) and not (levels and _words(text) & _LEVELS - _words(job.get("title"))):
        return False
    known = _words(f"{job.get('location') or ''} {job.get('company') or ''}")
    theirs, ours = _words(text) - known, _words(job.get("title")) - known
    return bool(theirs - ours and ours - theirs or levels and theirs and (theirs ^ ours) & _LEVELS)


# ---------------------------------------------------------------- companies
def _company_rx(company: str):
    """The company's own words next to each other. "Quill Moor" stands for "Quill-Moor", but "Quillmoor" is another name."""
    import career_resolve
    words = re.findall(r"[^\W_]+", career_resolve._LEGAL_WORD_RX.sub(" ", career_resolve._without_country(company)))
    return re.compile(r"(?<![^\W_])" + r"[\W_]*".join(map(re.escape, words)) + r"(?![^\W_])", re.I) if words else None


def names_company(text, company: str) -> bool:
    rx = _company_rx(str(company or ""))
    return bool(rx and rx.search(str(text or "")))


def _related(name: str, company: str) -> bool:
    """One name holds the other, or they share a word that is not a word of every company."""
    import career_resolve
    if names_company(name, company) or names_company(company, name):
        return True
    small = career_resolve.WORKDAY_GENERIC_COMPANY_WORDS | {"group", "company", "holding", "holdings", "the", "and", "gmbh", "international", "partners"}
    return bool(career_resolve._company_words(name) & career_resolve._company_words(company) - small)


def _other_company(seen: dict, job: dict, source: str, target: str) -> bool:
    company = str(job.get("company") or "")
    if not company.strip():
        return False
    if len(seen.get("posts") or []) == 1:
        org = seen["posts"][0].get("hiringOrganization")
        name = org.get("name") if isinstance(org, dict) else org
        if isinstance(name, str) and len(name.strip()) > 1:
            return not _related(name, company)
    shown = " \n ".join([*seen.get("h1", []), *seen.get("near", []), str(seen.get("doc") or ""), str(seen.get("site") or "")])
    if not shown.strip() or names_company(shown, company) or names_company(seen.get("text"), company):
        return False
    key = re.sub(r"[\W_]+", "", company).lower()
    if len(key) < 3:
        return False
    # The old address named the employer, the new one does not, and neither does the page: it is somebody else's now.
    flat = [re.sub(r"[\W_]+", "", url.lower()) for url in (source, target)]
    return key in flat[0] and key not in flat[1]


# ---------------------------------------------------------------- places
_OPEN_PLACE_RX = re.compile(r"\b(?:remote|hybrid|anywhere|multiple|various|worldwide|global|home ?office|several|all locations)\b", re.I)


def _known_places(text: str) -> list:
    """The places of a text whose country is known, else []."""
    import career_resolve
    return [p for p in career_resolve._places(text) if len(p) > 1 and p[-1].isupper()]


def _other_place(seen: dict, job: dict) -> bool:
    import career_resolve
    ours = str(job.get("location") or "")
    if _OPEN_PLACE_RX.search(ours) or not _known_places(ours):
        return False
    posts = seen.get("posts") or []
    named = [p for p in [career_resolve._posting_places(posts[0]) if len(posts) == 1 else ""] if p]
    if not named:
        rx = _company_rx(str(job.get("company") or ""))
        for line in seen.get("near") or []:
            parts = [p for p in re.split(r"\s*[,;|·•]\s*|\s[-–—]\s", re.sub(r"^\s*(?:job )?(?:location|place|office|city|standort|lieu)\s*:\s*", "", line, flags=re.I)) if p.strip() and not (rx and rx.search(p))]
            if parts and len(parts) <= 5:
                named.append(", ".join(parts))
    if any(_OPEN_PLACE_RX.search(p) for p in named):
        return False
    known = [p for p in named if _known_places(p)]
    return bool(known) and not any(career_resolve._locations_match(ours, p) for p in known)


# ---------------------------------------------------------------- the page as a whole
def _where(url: str) -> tuple:
    u = urlsplit(str(url or ""))
    return (u.hostname or "").lower().removeprefix("www."), u.path.rstrip("/").lower(), site_number(url)


def another_job(scope, job: dict, url: str = "", form: bool = False) -> str:
    """Why this page shows another job than the chosen one, "" = nothing says so. url: its address. form: the application form
    is open, so a page of another number that never names the job is refused as well."""
    seen = read(scope)
    if not seen or not str(job.get("title") or "").strip():
        return ""
    url = url or getattr(scope, "url", "") or ""
    posts = [str(p.get("title") or "") for p in seen["posts"]] if len(seen["posts"]) == 1 else []
    heads, doc = posts + seen["h1"], _SEP_RX.split(str(seen.get("doc") or ""))
    sources = [u for u in (job.get("board_url"), job.get("url")) if u]
    moved = bool(sources) and url.startswith("http") and _where(url) != _where(sources[0])
    named = any(names_title(t, job) and not is_other_title(t, job, moved) for t in heads)
    if not named and any(is_other_title(t, job, moved) for t in heads or doc) and not (not moved and any(names_title(t, job) for t in doc)):
        return "The page now shows another job than the one you chose." if moved else "The job title on this page is not the one you chose."
    if not moved:
        return ""
    if _other_company(seen, job, sources[-1], url):
        return "The page belongs to another company."
    if _other_place(seen, job):
        return "The page shows this job in another place."
    old, new = site_number(sources[-1]), site_number(url)
    if (form and not named and old and new and old != new and urlsplit(url).hostname == urlsplit(sources[-1]).hostname
            and not names_title(seen.get("text"), job) and not names_title(seen.get("doc"), job)):
        return "The form has another job number and does not name the job."
    return ""


# ---------------------------------------------------------------- the button
_OTHERS_RX = re.compile(r"^\W*(?:(?:view |see |browse |our |all |some )*(?:similar|other|more|related|recommended|further|current|latest|open|additional|nearby|featured)\b[^.!?]{0,30}\b(?:jobs?|roles?|positions?|openings?|vacanc(?:y|ies)|opportunit(?:y|ies)|careers?)|"
                        r"(?:jobs?|roles?|positions?) (?:you (?:may|might) (?:also )?like|for you|like this|near you)|you (?:may|might) also (?:like|be interested in)|people also (?:viewed|applied)|"
                        r"(?:ähnliche|weitere|andere|passende) (?:jobs?|stellen\w*|positionen)|(?:offres?|postes?|emplois?) (?:similaires?|recommandée?s?)|(?:autres|d['’]autres) (?:offres?|postes?|emplois?)|"
                        r"(?:otras?|más) (?:ofertas?|vacantes?|empleos?)|(?:ofertas?|vacantes?|empleos?|vagas?) (?:similares?|relacionad[ao]s?)|outras vagas|(?:altre|simili) (?:offerte|posizioni)|"
                        r"(?:vergelijkbare|andere) (?:vacatures|banen))\b", re.I)
# For each Apply control: the headings above it (nearest first) and the short lines right before it in its own block.
_ABOVE_JS = r"""ids => {
  const vis = e => !!e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden';
  const one = t => String(t || '').replace(/\s+/g, ' ').trim();
  const heads = [...document.querySelectorAll('h1,h2,h3,h4,h5,[role=heading]')].filter(e => vis(e) && one(e.innerText));
  const out = {};
  for (const id of ids) {
    const el = document.querySelector('[data-ajsb="' + id + '"]');
    if (!el) continue;
    const above = heads.filter(h => h.compareDocumentPosition(el) & 4 && !h.contains(el) && !el.contains(h));
    const h1 = above.filter(h => h.tagName === 'H1').pop();
    const own = above.filter(h => !h1 || h === h1 || h1.compareDocumentPosition(h) & 4).reverse().map(h => one(h.innerText).slice(0, 160));
    const lines = [];
    let node = el;
    for (let i = 0; i < 5 && node && lines.length < 3; i++) {  // the text right before the control, block by block
      let prev = node.previousSibling, hit = false;
      while (prev && lines.length < 3) {
        const t = one(prev.nodeType === 3 ? prev.textContent : prev.nodeType === 1 && vis(prev) ? prev.innerText : '');
        if (t) { hit = true; if (t.length > 160 || prev.nodeType === 1 && prev.matches('h1')) { prev = null; break; } for (const l of (prev.innerText || prev.textContent).split('\n').map(one).filter(Boolean).reverse()) lines.push(l); }
        prev = prev && prev.previousSibling;
      }
      if (hit && !prev && lines.length && i > 1) break;
      node = node.parentElement;
      if (!node || node.matches('main,body,article,h1')) break;
    }
    out[id] = {heads: own.slice(0, 6), lines: lines.slice(0, 3)};
  }
  return out;
}"""


def _card_of_another(b: dict, near: dict, job: dict, url: str) -> str:
    """"card": its box, heading or list belongs to another job. "line": only the words before it name one. "" = nothing says so."""
    title = str(b.get("card_title") or "")
    if is_other_title(title, job, True):
        return "card"
    place = str(b.get("card_location") or "")
    if title and names_title(title, job) and place and _other_place({"near": [place]}, job):
        return "card"
    lines, heads = near.get("lines") or [], near.get("heads") or []
    if len(heads) > 1 and is_other_title(heads[0], job, True):
        return "card"
    by_line = ""
    for line in lines:
        if is_other_title(line, job, True) or any(is_other_title(p, job, True) for p in re.split(r"\s*[,|·•]\s*|\s[-–—]\s", line)):
            by_line = "line"
        elif names_title(line, job) and _other_place({"near": [", ".join(p for p in re.split(r"\s*[,|·•]\s*", line) if not names_title(p, job))]}, job):
            by_line = "line"
        if by_line or names_title(line, job):
            break
    below = next((i for i, h in enumerate(heads) if _OTHERS_RX.search(h)), -1)
    if below < 0 or any(names_title(h, job) and not is_other_title(h, job) for h in heads[:below]) or any(names_title(x, job) for x in lines):
        return by_line
    from urllib.parse import urljoin
    here, there = site_number(url), site_number(urljoin(url, str(b.get("href") or "")))
    return by_line if b.get("href") and here and here == there else "card"


def of_this_job(page, job: dict, cands: list) -> list:
    """The Apply controls without those that stand at another job: in its card, below its name or in the list of similar jobs."""
    if not cands or not str(job.get("title") or "").strip():
        return cands
    try:
        near = page.evaluate(_ABOVE_JS, [b["i"] for b in cands if b.get("i")])
    except Exception:  # noqa: BLE001
        near = {}
    near = near if isinstance(near, dict) else {}
    of = [_card_of_another(b, near.get(b.get("i")) or {}, job, getattr(page, "url", "") or "") for b in cands]
    # Words before a button can refuse it. They can not choose one of several: in a flat list they may belong to the one above.
    return cands if "line" in of and "" in of else [b for b, other in zip(cands, of) if not other]


# ---------------------------------------------------------------- the form
_PURPOSE_RX = re.compile(
    r"\btalent (?:network|community|pool|alert)|\bjob ?(?:alerts?|agent|mail)\b|\bjobs? by e-?mail\b|\bnewsletter\b|\bstay in touch\b|\bkeep me (?:posted|informed|updated)\b|\bget notified\b|"
    r"\b(?:speculative|unsolicited|spontaneous|general|open) (?:job )?application\b|\b(?:initiativ|blind)bewerbung|\bcandidature spontanée|\bcandidatura (?:espontánea|spontanea|espontânea)|\bopen sollicitatie|"
    r"\brefer (?:a|your) (?:friend|colleague)\b|\b(?:recommend|tell) a friend\b|\bemployee referral\b|\bfreunde? empfehlen|\brecommander un ami|"
    r"\bcontact us\b|\bask (?:us )?(?:a|your) question\b|\brequest (?:a )?(?:demo|call ?back|information)\b|\btalentpool|\btalent-?netzwerk|\bjob-?abo\b|\balertes? emploi|\balertas? de (?:empleo|vagas?)", re.I)
# Every form with fields (and its own heading): the heading inside it, else the last one above it in the smallest box that holds both.
_FORM_HEADS_JS = r"""() => {
  const vis = e => !!e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden';
  const one = t => String(t || '').replace(/\s+/g, ' ').trim();
  const H = 'h1,h2,h3,h4,h5,legend,[role=heading]', out = [];
  [...document.querySelectorAll('form')].forEach((f, n) => {
    const marks = [...f.querySelectorAll('[data-ajs]')];
    const first = [...f.querySelectorAll('input:not([type=hidden]),select,textarea')].find(vis);
    if (!marks.length || !first) return;
    const mine = h => { let b = h.parentElement; while (b && !b.querySelector('form')) b = b.parentElement; return !b || b.contains(f); };  // not the heading of another form's own box
    let head = [...f.querySelectorAll(H)].filter(h => vis(h) && one(h.innerText) && h.compareDocumentPosition(first) & 4).pop();
    for (let box = f, i = 0; !head && i < 6 && box.parentElement && box !== document.body; i++) {
      box = box.parentElement;
      if ([...box.querySelectorAll('form')].filter(x => x !== f && vis(x) && x.querySelector('input:not([type=hidden])') && x.compareDocumentPosition(f) & 4).length) {
        head = [...box.querySelectorAll(H)].filter(h => vis(h) && mine(h) && one(h.innerText) && h.compareDocumentPosition(f) & 4).pop();
        break;
      }
      head = [...box.querySelectorAll(H)].filter(h => vis(h) && mine(h) && one(h.innerText) && h.compareDocumentPosition(f) & 4 && !h.contains(f)).pop();
    }
    out.push({head: head ? one(head.innerText).slice(0, 200) : '', main: !!head && head.tagName === 'H1', button: one([...f.querySelectorAll('button,input[type=submit]')].filter(vis).map(b => b.innerText || b.value).join(' | ')).slice(0, 200),
      ids: marks.map(e => e.getAttribute('data-ajs'))});
  });
  return out;
}"""


def is_other_purpose(head: str, job: dict | None) -> bool:
    """The heading of a form says that it is something else than the application for this job."""
    job = job or {}
    m = _PURPOSE_RX.search(head or "")
    if m and not re.search(re.escape(m[0]), str(job.get("title") or ""), re.I):
        return True
    return bool(job.get("title")) and bool(re.match(r"^\W*(?:also )?(?:apply|bewerben|postuler)\b", head or "", re.I)) and is_other_title(head, job)


def without_other_forms(scope, descs: list) -> list:
    """The controls of the page without those of a form that is not the application: talent network, job alert, referral, another job."""
    ids = {d.get("i") for d in descs if d.get("i")}
    if not ids or not any(d.get("form_id") not in (None, "", "page") for d in descs) and not any("form_id" not in d for d in descs):
        return descs
    try:
        forms = scope.evaluate(_FORM_HEADS_JS)
    except Exception:  # noqa: BLE001
        return descs
    job, other = job_of_run.get(), set()
    for f in forms if isinstance(forms, list) else []:
        if isinstance(f, dict) and is_other_purpose(str(f.get("head") or ""), job):
            other |= set(f.get("ids") or [])
    return [d for d in descs if d.get("i") not in other] if other else descs
