"""The one reader of application pages: what each control asks, whether it must be answered, what surrounds it and
whether a person can see it. Everything is judged by structure (HTML, ARIA, CSS, layout), never by an employer.

SEEN      clean/txt/drawn/vis/human: text and visibility, shared by every page script
SURFACE   the part of the page that is the application (dialog, form), shared by fields, buttons and errors
READER    const RD = {...}: the reader itself, without knowledge of the surface, so another script can embed it
READER_JS       () => every control, also those nobody can answer yet (kind "unknown", waiting, read-only, traps)
INVENTORY_JS    () => required marks on the page and those no control was found for. A measurement: it blocks nothing

A descriptor keeps the keys of the old scanner and adds: question, need, need_why, section, entry, parent, peers, hint,
unit, format, origin, state, seen, trap, form_id, chosen, parts, suggest. `required` is need == "yes"."""
from __future__ import annotations

import json
import re

from question_canonical_data import HEADINGS_OF_OTHERS


def _whole_words(parts: str) -> str:
    """'acil|(anne|baba)' as a JavaScript pattern in which the words between brackets count only as whole words."""
    return re.sub(r"\(([^()]*)\)", r"(?:^|[^\\p{L}])(?:\1)(?![\\p{L}])", parts)


# Whole words for Yes and No, in the languages forms come in. Read by the page reader and by ats/onepage.py.
YES_NO_JS = r"""  const YES = /^(?:yes|ja|oui|s[i\u00ed\u00ec]|sim|tak|evet|\u306f\u3044|\u662f|\uc608|\u0939\u093e\u0901)(?![\p{L}\p{N}])/iu, NO = /^(?:no|nein|non|n\u00e3o|nao|nee|nej|nie|hay\u0131r|\u3044\u3044\u3048|\u5426|\uc544\ub2c8\uc694|\u0928\u0939\u0940\u0902)(?![\p{L}\p{N}])/iu;
"""

_ELSEWHERE = json.dumps("|".join(_whole_words(x) for x in HEADINGS_OF_OTHERS.values()))

# ---------------------------------------------------------------- text and visibility
SEEN = r"""
  const INVISIBLE = /[\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]/g;
  const clean = s => String(s ?? '').normalize('NFKC').replace(INVISIBLE, '').replace(/\s+/g, ' ').trim();
  const txt = n => ((n && (n.innerText || n.textContent)) || '').replace(INVISIBLE, '').replace(/\s+/g, ' ').trim();
  const up = e => e.assignedSlot || e.parentElement || (e.getRootNode && e.getRootNode().host) || null;
  // An element with display: contents has no box; its text and children stand in the box around it.
  const drawn = e => {
    if (!e || !e.getClientRects) return false;
    const cs = getComputedStyle(e);
    return cs.visibility === 'visible' && (e.getClientRects().length > 0 || cs.display === 'contents' && drawn(up(e)));
  };
  // Letters nobody can read: without a size, transparent, or in the colour of the ground they stand on. Where that ground can
  // not be told (a picture, a box laid under the text, a dark or see-through page) they count as seen.
  const faintCache = new WeakMap(), CLEAR = /^(?:transparent|rgba\(.*, ?0\))$/;
  const faint = e => { if (!e || e.nodeType !== 1) return false; if (!faintCache.has(e)) faintCache.set(e, faintNow(e)); return faintCache.get(e); };
  // Any CSS colour as [red, green, blue, opacity]; one written as oklch(), lab() or color() is painted once and read back.
  const inks = new Map();
  const ink = c => {
    if (inks.has(c)) return inks.get(c);
    let v = null;
    if (/^rgba?\(/.test(c)) { v = (c.match(/[\d.]+/g) || []).map(Number); if (v.length === 3) v.push(1); }
    else try {
      const g = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
      g.fillStyle = c; g.fillRect(0, 0, 1, 1);
      v = [...g.getImageData(0, 0, 1, 1).data]; v[3] /= 255;
    } catch (_) {}
    inks.set(c, v && v.length === 4 ? v : null);
    return inks.get(c);
  };
  const over = (top, ground) => [0, 1, 2].map(i => top[i] * top[3] + ground[i] * (1 - top[3])).concat(1);
  const faintNow = e => {
    const cs = getComputedStyle(e), veils = [];   // veils: the see-through grounds between the text and the first full one
    if (parseFloat(cs.fontSize) < 1.5) return true;
    if (cs.textShadow !== 'none' || cs.webkitTextFillColor && cs.webkitTextFillColor !== cs.color || parseFloat(cs.webkitTextStrokeWidth) > 0) return false;
    const same = ground => {
      const text = ink(cs.color);
      let a = ink(ground);
      if (!text || !a || veils.includes(null)) return false;
      for (const v of veils.reverse()) a = over(v, a);
      const b = over(text, a);
      return [0, 1, 2].every(i => Math.abs(a[i] - b[i]) <= 6);
    };
    const painted = (p, which) => { const s = getComputedStyle(p, which); return !/^(?:none|normal)$/.test(s.content) && s.display !== 'none' && (s.backgroundImage !== 'none' || !CLEAR.test(s.backgroundColor)); };
    for (let p = e; p && p.nodeType === 1; p = up(p)) {
      const s = getComputedStyle(p);
      if (s.backgroundImage !== 'none') return false;
      if (p !== e && !CLEAR.test(cs.color) && [...p.children].some(x => !x.contains(e) && /absolute|fixed/.test(getComputedStyle(x).position))) return false;
      if (!CLEAR.test(cs.color) && (/inset/.test(s.boxShadow) || s.mixBlendMode !== 'normal' || painted(p, '::before') || painted(p, '::after'))) return false;
      if (CLEAR.test(s.backgroundColor)) continue;
      const ground = ink(s.backgroundColor);
      if (!ground || ground[3] >= 1) return CLEAR.test(cs.color) || same(s.backgroundColor);
      veils.push(ground);
    }
    return CLEAR.test(cs.color) || window === window.top && !/dark/.test(getComputedStyle(document.documentElement).colorScheme) && same('rgb(255, 255, 255)');
  };
  // Drawn, of a real size and offered to every reader: the test for buttons, headings and lists.
  const vis = el => {
    if (!el || el.closest('[hidden],[aria-hidden=true],[inert]') || !drawn(el) || parseFloat(getComputedStyle(el).opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width >= 2 && r.height >= 2 && r.right >= 0 && r.left <= window.innerWidth + 50;   // else an off-screen honeypot
  };
  // Can a person see it and get to it? Judged with everything around it: transparent, clipped or folded parents, and
  // places no scrolling reaches. Far below or beside the fold is fine: a person scrolls there.
  const humanCache = new WeakMap();
  const human = el => {
    if (!el) return false;
    if (!humanCache.has(el)) humanCache.set(el, humanNow(el));
    return humanCache.get(el);
  };
  const humanNow = el => {
    if (!drawn(el)) return false;
    if (getComputedStyle(el).display === 'contents') return human(up(el));
    let r = el.getBoundingClientRect(), box = {left: r.left, top: r.top, right: r.right, bottom: r.bottom}, opacity = 1, out = '';
    if (r.width < 2 || r.height < 2) return false;
    for (let e = el; e && e.nodeType === 1; e = up(e)) {
      const cs = getComputedStyle(e), pos = cs.position, page = e === document.body || e === document.documentElement;
      opacity *= parseFloat(cs.opacity) * (/opacity\((?:0?\.0\d*|0|0%)\)/.test(cs.filter) ? 0 : 1);
      // Still fading in: it will be seen.
      if (opacity < 0.05 && e.getAnimations && e.getAnimations().some(a => a.playState === 'running')) opacity = 1;
      if (opacity < 0.05 || e.hasAttribute('inert')) return false;
      const cut = /^rect\(([^)]*)\)$/.exec(cs.clip);
      if (cut && /absolute|fixed/.test(pos)) { const v = cut[1].split(/[\s,]+/).map(parseFloat); if (v[2] - v[0] <= 1 || v[1] - v[3] <= 1) return false; }
      if (/^(?:inset\((?:[5-9]\d|\d{3,})(?:\.\d+)?%|circle\(0|ellipse\(0|polygon\(0(?:px|%)? 0(?:px|%)?(?:, ?0(?:px|%)? 0(?:px|%)?)+\))/.test(cs.clipPath)) return false;
      if (e !== el && !page && !(out === 'fixed' || out === 'absolute' && pos === 'static') && (cs.overflowX !== 'visible' || cs.overflowY !== 'visible')) {
        const p = e.getBoundingClientRect();
        if (p.width < 2 || p.height < 2) return false;
        const rolls = v => /auto|scroll|overlay/.test(v);
        // Inside a box that scrolls, its own place counts; a box that only cuts off hides what lies outside of it.
        if (rolls(cs.overflowX) || rolls(cs.overflowY)) {
          if (box.bottom - p.top + e.scrollTop <= 0 || cs.direction !== 'rtl' && box.right - p.left + e.scrollLeft <= 0) return false;
          box = {left: p.left, top: p.top, right: p.right, bottom: p.bottom};
        } else if (box.right <= p.left + 1 || box.left >= p.right - 1 || box.bottom <= p.top + 1 || box.top >= p.bottom - 1) return false;
      }
      if (pos === 'fixed') out = 'fixed'; else if (pos === 'absolute' && out !== 'fixed') out = 'absolute';
      else if (pos !== 'static' && out === 'absolute') out = '';
    }
    const d = document.documentElement, wide = Math.max(d.scrollWidth, document.body ? document.body.scrollWidth : 0, window.innerWidth);
    // A wide table is scrolled to; a box thousands of pixels beside the page is only there for robots.
    const far = Math.min(wide, Math.max(2 * window.innerWidth, 2000)), rtl = getComputedStyle(d).direction === 'rtl', from = rtl ? window.innerWidth - far : 0;
    return box.bottom + (out === 'fixed' ? 0 : scrollY) > 1 && box.right + (out === 'fixed' ? 0 : scrollX) > from + 1 && box.left + (out === 'fixed' ? 0 : scrollX) < from + far;
  };
  // Tier 2: bounded, cycle-safe traversal into open Shadow DOM trees so custom web components
  // (Stencil, Lit, UKG, Salesforce LWC) expose their labels, inputs, and buttons transparently.
  const queryDeep = (start, selector, maxDepth = 6) => {
    const found = [];
    const seenRoots = new WeakSet();
    const walk = (node, depth) => {
      if (!node || depth > maxDepth || seenRoots.has(node)) return;
      seenRoots.add(node);
      if (node.querySelectorAll) {
        for (const el of node.querySelectorAll(selector)) found.push(el);
        for (const host of node.querySelectorAll('*')) {
          if (host.shadowRoot) walk(host.shadowRoot, depth + 1);
        }
      }
    };
    walk(start, 0);
    return found;
  };
  // A styled radio, tick box or drop-down: the real input is hidden and its label or drawn box is what a person sees and
  // presses. aria-hidden on that label only keeps screen readers from hearing it twice. Returns the visible part or null.
  const CHOICE = 'input[type=radio],input[type=checkbox]';
  const drawnBox = '.select2-container,.select2,.chosen-container,.selectize-control,.nice-select,.choices,.bootstrap-select,.ts-wrapper,.ui-selectmenu-button,[role=combobox],[class*=dropdown i],[class*=select i]';
  const shown = el => {
    if (!el || el.closest('[hidden],[inert]')) return null;
    if (human(el)) return el;
    if (el.matches(CHOICE)) {
      const label = [...(el.labels || [])].find(human);
      if (label) return label;
      const box = up(el);   // an invisible input laid over the drawing beside it
      return drawn(el) && human(box) && !box.matches('form,body,fieldset') && box.querySelectorAll('input,select,textarea').length === 1
        && [...box.children].some(x => x !== el && human(x)) ? box : null;
    }
    if (el.tagName === 'SELECT') {
      const near = [el.nextElementSibling, el.previousElementSibling, el.nextElementSibling?.nextElementSibling, up(el)];
      return near.find((e, i) => e && human(e) && e.matches(drawnBox) && !e.matches('input,select,textarea,label') && (i < 3 ? !e.querySelector('select') : e.querySelectorAll('input:not([type=hidden]),select,textarea').length <= 2)) || null;
    }
    return null;
  };
"""

# ---------------------------------------------------------------- the application on the page
# The same root for fields, navigation and validation. Prefer the actual application dialog over unrelated cookie,
# sign-in or messaging popups.
SURFACE = r"""
  const known = '.jobs-easy-apply-modal,.jobs-easy-apply-content,[data-test-modal-id="easy-apply-modal"],.apply-form,#apply-form,#application-form,.application-form,.application-modal,.apply-modal';
  const application = e => {
    if (!e || e === document) return false;
    const headings = [e.getAttribute('aria-label') || '', ...[...e.querySelectorAll('h1,h2,h3,legend,[role=heading]')].filter(vis).map(txt)].join(' ');
    const ab = (e.getAttribute('aria-labelledby') || '').split(/\s+/).map(id => txt(document.getElementById(id))).join(' ');
    // LinkedIn's Easy Apply screen marker holds in every UI language (live markup, 15 Dec 2026)
    return e.matches(known) || !!e.querySelector('[data-sdui-screen*=".easyapply." i]') || /easy apply|apply to |job application|application (?:form|review)|review (?:your )?application|screening questions/i.test(headings + ' ' + ab);
  };
  // Cookie/privacy popups are never the application surface, and their toggles are not application fields.
  const cookieNamed = '[id*=cookie i],[class*=cookie i],[aria-label*=cookie i],#onetrust-banner-sdk,#onetrust-consent-sdk,#CybotCookiebotDialog,#didomi-notice,#truste-consent-track,#usercentrics-root,.qc-cmp2-container,.cky-consent-container,.osano-cm-window';
  const dialogSel = '[role=dialog],[role=alertdialog],dialog,[aria-modal=true]';
  const cookiePopup = e => {
    if (e === document.body || e === document.documentElement) return false;
    if (e.matches('#onetrust-banner-sdk,#onetrust-consent-sdk,#onetrust-pc-sdk,.onetrust-pc-dark-filter,#CybotCookiebotDialog,#CybotCookiebotDialogUnderlay,#didomi-notice,#truste-consent-track,#usercentrics-root,.qc-cmp2-container,.cky-consent-container,.osano-cm-window')) return true;
    const named = e.matches(cookieNamed), dialog = e.matches(dialogSel);
    if (!named && !dialog) return false;
    // A page or form wrapper whose class merely mentions cookies is not a popup.
    if (e.matches(known) || e.querySelector('textarea,select,input:not([type]),input[type=text],input[type=email],input[type=tel],input[type=file],' + known)
        || !dialog && e.querySelector('main,[role=main],h1,input[type=radio]')) return false;
    if (named && (e.querySelector('button,[role=button],input[type=button],input[type=submit]')
        || !e.closest('form') && e.querySelector('a[href]'))) return true;
    if (!dialog || application(e)) return false;
    const title = [e.getAttribute('aria-label') || '', ...(e.getAttribute('aria-labelledby') || '').split(/\s+/).map(id => txt(document.getElementById(id))),
      ...[...e.querySelectorAll('h1,h2,h3,[role=heading]')].map(txt)].join(' ');
    if (/\bcookies?\b/i.test(title)) return true;
    const actions = [...e.querySelectorAll('button,[role=button],a[href],input[type=button],input[type=submit]')]
      .map(b => (txt(b) || b.value || b.getAttribute('aria-label') || '').trim()).filter(Boolean);
    // Toggle-style consent dialogs: a cookie-specific action plus cookie text.
    if (/\bcookies?\b/i.test(txt(e)) && actions.some(a => /^(?:(?:accept|allow|reject|decline) (?:all(?: cookies)?|cookies)|(?:save|confirm) (?:my )?(?:choices|cookie (?:preferences|settings)))$/i.test(a))) return true;
    if (e.querySelector('input:not([type=hidden]):not([type=button]):not([type=submit])')
        || actions.some(a => /^(?:(?:easy )?apply(?: now| for (?:this )?(?:job|position|role))?|(?:save (?:and|&) )?(?:next|continue)|review(?: (?:your )?application)?|(?:submit|send)(?: (?:your )?application)?|finish|confirm)$/i.test(a))) return false;
    const privacy = /^(?:(?:view |read )?(?:our )?(?:privacy|cookies?) (?:statement|policy|notice|settings|preferences)|(?:accept|allow|reject|decline) (?:all(?: cookies)?|cookies))$/i;
    const body = txt(e);
    return (body.length < 2000 && /\bcookies?\b/i.test(body))
      || actions.some(a => privacy.test(a)) && actions.every(a => privacy.test(a) || /^(?:close(?: dialog)?|dismiss|got it|ok(?:ay)?|[×✕x])$/i.test(a));
  };
  // Reuse the classification during this scan only. Re-evaluate after any page update.
  const popupCache = new WeakMap();
  const inCookie = el => {
    for (let e = el; e && e.nodeType === 1; e = e.parentElement || e.getRootNode().host) {
      if (!popupCache.has(e)) popupCache.set(e, cookiePopup(e));
      if (popupCache.get(e)) return true;
    }
    return false;
  };
  // One root for fields, buttons, errors and surface info. A modal stays the root even while empty, so
  // nothing behind it is ever filled or submitted.
  // A non-modal popup counts only if it has fields or a form action, so a chat widget never hides a page form.
  const modal = e => e.matches('[aria-modal=true],:modal');
  const usable = e => modal(e) || (application(e) && !!e.querySelector('button,[role=button],input[type=submit]'))
    || queryDeep(e, 'input:not([type=hidden]):not([type=button]):not([type=submit]),textarea,select,[role=radiogroup],[role=checkbox],[role=listbox],[contenteditable="true"],[role="textbox"]')
      .some(x => !unrelated(x))
    || queryDeep(e, 'button,a[href],[role=button],input[type=submit],input[type=button],ukg-button')
      .some(x => !unrelated(x) && /\b(?:apply|next|continue|review|submit|finish|confirm|done)\b|^ok(?:ay)?$/i.test(txt(x) || x.value || x.getAttribute('aria-label') || ''));
  // Phenom's chat composer can ask for a name. Its Send button is not
  // an application submission. Keep a real form usable beside the chat.
  // Any other floating chat is only set aside when a real application form stands beside it: an application can be a chat too.
  const CHAT_BOX = /(?:^|[\s_-])(?:live|web)?chat(?:bot|box|widget|window|drawer)?(?=$|[\s_-]|[A-Z])/i;
  const typedIn = 'input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=image]):not([type=reset]),textarea,select';
  const floats = e => { for (; e && e.nodeType === 1; e = up(e)) if (['fixed', 'sticky'].includes(getComputedStyle(e).position)) return true; return false; };
  const chatAround = e => { for (; e && e.nodeType === 1 && e !== document.body && e !== document.documentElement; e = up(e))
    if (CHAT_BOX.test([e.id, e.getAttribute('class'), e.getAttribute('aria-label')].join(' ')) && floats(e)) return e; return null; };
  let formBeside = null;
  const besideForm = () => formBeside ??= queryDeep(document, 'form').some(f => !chatAround(f) && f.querySelector('input[type=email],input[type=tel],input[type=file]')
    && [...f.querySelectorAll(typedIn)].filter(x => x.type === 'file' || vis(x)).length > 2);
  const inChat = e => !!e.closest('#PhenomChatbotWidgetWindow,.chatbot-widget-window') || !!chatAround(e) && besideForm();
  // A window that only wants an address for a newsletter or job alerts lies over the page. It is no part of the application.
  const NEWS = /newsletter|mailing list|job[ -]?alerts?|\bsubscri|abonn|suscr[i\u00ed]b|iscriviti|bolet[i\u00ed]n|infolettre/i;
  const newsWindow = e => {
    if (!(e.matches('[role=dialog],[role=alertdialog],dialog,[aria-modal=true]') || e.matches('[id*=newsletter i],[class*=newsletter i]') && floats(e))) return false;
    const fields = [...e.querySelectorAll(typedIn)].filter(vis);
    if (!fields.length || fields.length > 3 || !fields.some(x => x.type === 'email' || x.type === 'text')
        || fields.some(x => !['email', 'text', 'checkbox'].includes(x.type)) || e.querySelector('input[type=file],input[type=password]') || application(e)) return false;
    const says = [e.id, e.getAttribute('class'), e.getAttribute('aria-label'), ...[...e.querySelectorAll('h1,h2,h3,[role=heading],button,input[type=submit]')].map(x => txt(x) || x.value || ''),
      ...[...e.querySelectorAll('form')].map(f => [f.id, f.getAttribute('class'), f.getAttribute('action')].join(' '))].join(' ');
    return NEWS.test(says) && !/\bappl(?:y|ication)\b/i.test(says);
  };
  const newsCache = new WeakMap();
  const inNews = el => {
    for (let e = el; e && e.nodeType === 1 && e !== document.body; e = up(e)) {
      if (!newsCache.has(e)) newsCache.set(e, newsWindow(e));
      if (newsCache.get(e)) return true;
    }
    return false;
  };
  const unrelated = e => inCookie(e) || inChat(e) || inNews(e);
  const surfaces = [...document.querySelectorAll('[role=dialog],dialog,[aria-modal=true],' + known)]
      .filter(e => vis(e) && !unrelated(e) && usable(e));
  // Prefer a dialog to a full-page form behind it. Keep the outer wrapper so
  // that a navigation footer outside the inner form remains reachable.
  const dialogs = surfaces.filter(e => e.matches(dialogSel));
  const entry = e => [...e.querySelectorAll('button,[role=button],a[href]')].some(x =>
    vis(x) && !unrelated(x) && /^(?:easy )?apply(?: now| manually| for this job)?$/i.test(txt(x)));
  const root = dialogs.filter(modal).pop() || dialogs.filter(application).pop()
      || dialogs.filter(entry).pop() || surfaces.find(application) || dialogs.pop() || document;
"""

# ---------------------------------------------------------------- what a control asks
READER = r"""
const RD = (() => {
""" + SEEN + r"""
  const STAR = /[*\u2731\u2217\uff0a\u204e\u66b1]/, ONLY_STAR = /^[\s*\u2731\u2217\uff0a\u204e]+$/;
  const REQ = 'required|mandatory|compulsory|pflichtfeld|pflichtangabe|erforderlich|obligatoire|requise?|obligatori[oa]|requerid[oa]|obrigat[o\u00f3]ri[oa]|obbligatori[oa]|richiest[oa]|verplicht|obligatorisk?t?|p\u00e5kr\u00e6vet|p\u00e5krevd|pakollinen|wymagan[eya]|povinn[\u00e9\u00fd\u00e1]|k\u00f6telez\u0151|obligatoriu|zorunlu|gerekli|wajib|b\u1eaft bu\u1ed9c|\u03c5\u03c0\u03bf\u03c7\u03c1\u03b5\u03c9\u03c4\u03b9\u03ba\u03cc|\u043e\u0431\u044f\u0437\u0430\u0442\u0435\u043b\u044c\u043d\u043e\u0435?(?: \u043f\u043e\u043b\u0435)?|\u043e\u0431\u043e\u0432.\u044f\u0437\u043a\u043e\u0432\u043e|\u0645\u0637\u0644\u0648\u0628|\u0625\u0644\u0632\u0627\u0645\u064a|\u0625\u062c\u0628\u0627\u0631\u064a|\u05d7\u05d5\u05d1\u05d4|\u05e0\u05d3\u05e8\u05e9|\u0905\u0928\u093f\u0935\u093e\u0930\u094d\u092f|\u0906\u0935\u0936\u094d\u092f\u0915|\u5fc5\u9808|\u5fc5\u987b|\u5fc5\u586b|\ud544\uc218';
  const REQ_WORD = new RegExp(`\\(\\s*(?:${REQ})\\s*\\)|(?:^|[-\u2013\u2014|:]\\s*)(?:${REQ})$|^required\\b(?! (?:skills?|experience|qualif))`, 'i');
  const OPT = '(?<![\\p{L}\\p{N}])(?:optional(?:e|es)?|facultati(?:f|v[eo]?)|opcional|opzionale|optionnel(?:le)?|freiwillig|fakultativ|facoltativ[oa]|niet verplicht|nicht erforderlich|kein pflichtfeld|valgfri[tt]?|frivillig[tt]?|vapaaehtoinen|opcjonaln[eya]|nieobowi\u0105zkow[eya]|nepovinn[\u00e9\u00fd\u00e1]|nem k\u00f6telez\u0151|op\u021bional|iste\u011fe ba\u011fl\u0131|opsiyonel|opsional|kh\u00f4ng b\u1eaft bu\u1ed9c|\u03c0\u03c1\u03bf\u03b1\u03b9\u03c1\u03b5\u03c4\u03b9\u03ba\u03cc|\u043d\u0435\u043e\u0431\u044f\u0437\u0430\u0442\u0435\u043b\u044c\u043d\u043e\u0435?|\u043f\u043e \u0436\u0435\u043b\u0430\u043d\u0438\u044e|\u043d\u0435\u043e\u0431\u043e\u0432.\u044f\u0437\u043a\u043e\u0432\u043e|\u0627\u062e\u062a\u064a\u0627\u0631\u064a|\u05d0\u05d5\u05e4\u05e6\u05d9\u05d5\u05e0\u05dc\u05d9|\u05e8\u05e9\u05d5\u05ea|\u0935\u0948\u0915\u0932\u094d\u092a\u093f\u0915|\u0910\u091a\u094d\u091b\u093f\u0915|\u4efb\u610f|\u9078\u586b|\u9009\u586b|\uc120\ud0dd)(?![\\p{L}\\p{N}])';
  // The word marks a question at its edge ("Fax (optional)", "Optional: ..."). In the middle it is part of what is asked:
  // "Would you attend optional weekend training? *".
  const OPTIONAL = new RegExp(`[(\\[]\\s*(?:[^()\\[\\]]{0,20} )?${OPT}|(?:^|[-\u2013\u2014|:,.]\\s*)${OPT}(?=\\s*(?:$|[-\u2013\u2014|:,.)\\]*]))|${OPT}[\\s.:*)\\]]*$|\\b(?:is|are|ist|est|es|\u00e9) ${OPT}`, 'iu');
  const ONLY_OPT = new RegExp(`^\\(?\\s*${OPT}\\s*\\)?[.:]?$`, 'iu');
  // "* = required" explains the star, it marks nothing. "* Country" is a mark.
  const SOFT = /\bif (?:any|applicable|available|none)\b/i;
  const FOOTNOTE = /^[("']?[*\u2731\u2217\uff0a][\s"')=:\u2013-]*(?:(?:[\p{L}]+ ){0,4}(?:indicates|denotes|marks|means|are|is|=)\b.{0,30})?(?:required|mandatory|compulsory|pflicht\w*|erforderlich|obligatoires?|requis|obligatorios?|requeridos?|obrigat[o\u00f3]rios?|obbligatori\w*|verplicht\w*)\b|\b(?:marked|markiert|marqu\w+|marcad\w+)\b.{0,40}[*\u2731\u2217\uff0a]|[*\u2731\u2217\uff0a].{0,12}\b(?:indicates|denotes|marks|means)\b/iu;
  const ALL_NEEDED = /\b(?:all|every|each)\b.{0,50}\b(?:mandatory|required|compulsory)\b.{0,40}\b(?:unless|except|other than|but)\b/i;
  const ANSWER = '(?:your |ihre |votre |tu |su |sua |uw )?(?:answer|response|reply|text|antwort|r\u00e9ponse|respuesta|resposta|risposta|antwoord)';
  const GENERIC = new RegExp('^(?:(?:short|long|free|enter|type|write|add|provide)? ?' + ANSWER + '(?: here)?|(?:please )?(?:type|enter|write|start typing|click)(?: (?:here|something|a value|text|to \\w+|and press enter))?.{0,14}|(?:text|input|combo|list|drop|search|value|form)[ -]?(?:field|box|input|area|down)?|field|(?:please )?(?:select|choose|pick)(?: (?:an?|one|your|the))?(?: ?(?:option|value|answer|one|item)s?)?|search(?: here)?|open|toggle flyout|required|optional|none|n/?a|untitled)[\\s.:*\u2026]*$', 'i');
  const EXAMPLE = /^(?:\(?(?:e\.? ?g\b|ex\b|i\.? ?e\b|for example|example|such as|like\b|z\. ?b\b|par ex|p\. ?ej|bijv)|\S+@\S+\.\w+$|https?:|www\.|[+(]?\d[\d\s()+.,/-]*$)|^(?:[dmyjtah]{1,4}[\s./-]+){1,2}[dmyjtah]{2,4}$|^(?:dd?|mm?|yyyy|yy|tt|jjjj|aaaa)$|^(?:enter|type|add|select|choose|search|start)\b.{0,40}$/i;
  const LOOSE = /^(?:(?:if|in case)\b.*|(?:falls|wenn|si|se|als|hvis)\b.*|(?:please )?(?:specify|explain|elaborate|describe|(?:provide|give|add|enter) (?:(?:more|further|the|any) )*(?:details?|reasons?|information))|(?:others?|details?|comments?|remarks?|reasons?|notes?|explanation|specification)(?:[ ,(-]+(?:please )?(?:specify|explain|describe|state)\)?)?|which one|which ones|how so|why(?: not)?)[\s.:?*\u2731]*$/i;
  const LEAVE = /\b(?:leave|keep) (?:this|it|the)\b[^.]{0,30}\b(?:blank|empty)\b(?!,? (?:if|when|unless) (?!you(?:'re| are) (?:a )?(?:human|person|real)))|\b(?:do not|don't|dont) (?:fill|complete|enter|write|type|use)\b[^.]{0,30}\b(?:this|the) (?:field|box|input)\b(?!,? (?:if|when|unless))|\b(?:do not|don't|dont) fill (?:this|it)(?: in| out)?[\s.!]*$|\bif you(?:'re| are) (?:a )?(?:human|not a (?:ro)?bot)\b|\bnicht ausf\u00fcllen\b|\b(?:feld|frei|leer) lassen\b|\bne (?:pas remplir|remplissez pas)\b|\blaiss\w+ (?:ce champ )?vide\b|\bno (?:rellen\w+|complet\w+) este\b|\bdej\w+ (?:este campo )?en blanco\b|\bn\u00e3o preench\w+\b|\bdeix\w+ (?:este campo )?em branco\b/i;
  const UNIT_WORD = '(?:rs\\.?|inr|usd|eur|gbp|aed|sgd|aud|cad|chf|jpy|sek|nok|dkk|pln|zar|sar|qar|myr|php|idr|thb|hkd|nzd|brl|mxn|[\u20b9$\u20ac\u00a3\u00a5]|rupees?|dollars?|euros?|lakhs?|lacs?|lpa|crores?|cr|thousands?|k|%|percent|years?|yrs?|months?|mths?|weeks?|wks?|days?|hours?|hrs?|annum|annually|yearly|monthly|jahre?|monate?|tage?|wochen?|ans?|mois|jours?)';
  // "linkedin.com/in/" before a box: the box takes only the rest of the address.
  const ADDRESS_START = /^(?:https?:\/\/)?(?:[a-z0-9-]+\.)+[a-z]{2,}\/(?:[\w.~-]+\/)*@?$|^https?:\/\/(?:www\.)?$/i;
  const UNIT = new RegExp('^\\(?(?:in )?(?:(?:per|a|/|p\\.?) ?)?' + UNIT_WORD + '(?:(?: ?/ ?| per | an? | p\\.? ?| |\\.)(?:' + UNIT_WORD + '|a\\.?|m\\.?|pa|pm))*\\)?\\.?$|^\\+\\d{1,4}$|' + ADDRESS_START.source, 'i');
  const MASK = /(?<![\p{L}\d])(?:(?:DD?|TT|JJ|GG)[\s./-]+(?:MMM?)[\s./-]+(?:YYYY|YY|JJJJ|AAAA)|(?:YYYY|JJJJ|AAAA)[\s./-]+MMM?(?:[\s./-]+(?:DD?|TT|JJ))?|MMM?[\s./-]+(?:(?:DD?|TT|JJ)[\s./-]+)?(?:YYYY|YY|JJJJ|AAAA))(?![\p{L}\d])/iu;
  const ERROR_BOX = '[role=alert],[role=status],[aria-live]:not([aria-live=off]),[class*=error i],[class*=invalid i],[class*=validation-message i]';
  const ASIDE = 'small,sub,sup,[class*=help i],[class*=hint i],[class*=desc i],[class*=counter i],[class*=tooltip i],[class*=note i],[class*=caption i],[class*=sublabel i],[class*=sub-label i]';
  const HEAD = 'h1,h2,h3,h4,h5,h6,[role=heading]';
  const FIELD = 'input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=image]):not([type=reset]),textarea,select';
  const NO_TEXT = 'select,textarea,button,input,option,datalist,script,style,noscript,template,svg,iframe,[role=button],[role=option],[role=listbox],[role=combobox],[role=menu],.select2-container,.select2-choice,.chosen-container,.selectize-control,[class*=select__placeholder i],[class*=singlevalue i],[class*=single-value i]';
  const ONLY_REQ = new RegExp(`^\\(?\\s*(?:${REQ})\\s*\\)?[.:]?$`, 'i');
  const attr = (e, a) => (e && e.getAttribute && e.getAttribute(a) || '').trim();
  const cls = e => typeof e.className === 'string' ? e.className : '';
  const norm = s => clean(s).toLowerCase().replace(/[\s*:\u2731\u2217.]+$/, '').replace(/^[\s*\u2731\u2217]+/, '').trim();
  const holds = (w, e) => { for (let x = e; x; x = up(x)) if (x === w) return true; return false; };
  const byId = (el, id) => { const r = el.getRootNode(); return r.getElementById && r.getElementById(id) || document.getElementById(id); };
  const refs = (el, a) => attr(el, a).split(/\s+/).filter(Boolean).map(id => byId(el, id)).filter(Boolean);
  // The text of a label without what its own controls show ("Country" and not "Country Select India France"), without a
  // tooltip in it and without letters nobody can see. "Current company<span>Required</span>" is "Current company (Required)".
  const STEPS = 'nav,[role=navigation],[role=tablist],[aria-label*=step i]:not(input):not(select):not(textarea):not(form),[class*=stepper i],[class*=breadcrumb i],[class*=progress-step i],[class*=progressbar i]';   // where he is on the way through the form
  const TIP = '[role=tooltip],[class*=tooltip i]';
  const markIn = (n, before) => { const t = clean(n.textContent || ''); return t.length <= 30 && (ONLY_REQ.test(t) || ONLY_OPT.test(t)) && /\S/.test(before) && (/\S$/.test(before) && !/^\s/.test(n.textContent) || boxed(n)); };
  const say = node => {
    if (!node) return '';
    const inner = node.querySelectorAll ? [...node.querySelectorAll('*')] : [];
    if (!inner.some(n => n.matches(NO_TEXT + ',' + TIP) || ONLY_REQ.test(clean(n.textContent || '')) || ONLY_OPT.test(clean(n.textContent || '')) || (n.textContent || '').trim() && faint(n))) return txt(node) || pictureName(node);
    const was = drawn(node), read = all => {
      const parts = [];
      const walk = n => {
        if (n.nodeType === 3) { if (all || !faint(n.parentElement)) parts.push(n.nodeValue); return; }
        if (n.nodeType !== 1 || n.matches(NO_TEXT) || !all && n.matches(TIP) || was && getComputedStyle(n).display === 'none') return;
        if (markIn(n, parts.join(''))) { parts.push(' (' + clean(n.textContent).replace(/^\(|\)$/g, '') + ') '); return; }
        if (n.tagName === 'BR' || !/^inline/.test(getComputedStyle(n).display)) parts.push(' ');
        n.childNodes.forEach(walk);
        if (!/^inline/.test(getComputedStyle(n).display)) parts.push(' ');
      };
      node.childNodes.forEach(walk);
      return parts.join('').replace(INVISIBLE, '').replace(/\s+/g, ' ').trim();
    };
    return read(false) || read(true) || pictureName(node);
  };
  // A picture says in its description what a person sees on it.
  const pictureName = node => {
    const all = node && node.querySelectorAll ? [node, ...node.querySelectorAll('img,svg,[role=img]')] : [];
    const said = all.filter(n => n.matches('img,svg,[role=img]') && !n.closest('[aria-hidden=true]')).map(n => clean(attr(n, 'alt') || attr(n, 'aria-label') || attr(n, 'title') || (n.tagName === 'svg' ? n.querySelector('title')?.textContent : '')));
    return [...new Set(said)].filter(t => /[\p{L}\p{N}]/u.test(t) && !ONLY_REQ.test(t) && !/\.(?:png|jpe?g|gif|svg|webp)$/i.test(t)).join(' ');
  };
  // A star (or the word) drawn by CSS, or a "required" class on the label (Ashby, Workday, MUI and many others).
  // An empty box for the message "this is required" is no mark.
  const MESSAGE = /err|invalid|msg|message|warn|alert|valid/i;
  const cssStar = l => {
    if (!l || MESSAGE.test(cls(l)) && !(l.textContent || '').trim()) return false;
    if (/(?:^|[\s_-])(?:is-)?(?:required|mandatory)(?:$|[\s_-])/i.test(cls(l)) && !/optional|not[-_\s]*required|unrequired/i.test(cls(l))) return true;
    return ['::after', '::before'].some(p => { const v = getComputedStyle(l, p).content; return !!v && v !== 'none' && v !== 'normal' && (STAR.test(v) || ONLY_REQ.test(clean(v.replace(/["']/g, '')))); });
  };
  // The same as a small picture or an icon of a font, without any text of its own.
  const PICTURE = 'img,svg,i,span,em,b,[role=img]';
  const picture = n => {
    if (n.childElementCount && n.tagName !== 'svg' || !n.matches(PICTURE) || n.tagName !== 'svg' && (n.textContent || '').trim() || !drawn(n) || n.getBoundingClientRect().width < 2 || MESSAGE.test(attr(n, 'class'))) return false;
    const says = [attr(n, 'alt'), attr(n, 'aria-label'), attr(n, 'title'), n.tagName === 'svg' ? clean(n.querySelector('title')?.textContent) : ''];
    return says.some(t => t && (ONLY_STAR.test(t) || ONLY_REQ.test(t))) || /(?:^|[\s_-])(?:asterisk|required|mandatory)(?:$|[\s_-])/i.test(attr(n, 'class')) && !/optional|not[-_\s]*required/i.test(attr(n, 'class'));
  };
  const pictured = l => !!l && !!l.querySelectorAll && [...l.querySelectorAll(PICTURE)].some(picture);
  // "A* search", "5* hotels", "*.yaml" and "3 * 4" hold a star that marks nothing.
  const NAME_STAR = /(?<![\p{L}\p{N}])[\p{L}\p{N}]\*(?=\s+\p{L})|\*\.\w+|\d\s*\*\s*(?=\d)/gu;
  // "\u2020 required field": the page says itself which sign it uses.
  const SIGN = /^([\u2020\u2021\u00a7\u00a4#^~!\u00b0])[\s=:\u2013-]*(?:(?:[\p{L}]+ ){0,3}(?:indicates|denotes|marks|means|are|is|=)\b.{0,20})?(?:required|mandatory|compulsory|pflicht\w*|erforderlich|obligatoires?|obligatorios?|obrigat[o\u00f3]rios?|obbligatori\w*|verplicht\w*)\b.{0,25}$/iu;
  let sign = '';
  const ownSign = root => { sign = ''; for (const e of root.querySelectorAll('p,small,span,div,li,em,i,legend,label')) { const t = e.childElementCount > 2 ? '' : clean(e.textContent || ''), hit = t && t.length < 70 && SIGN.exec(t); if (hit && vis(e)) { sign = hit[1]; return; } } };
  const starred = t => STAR.test(t.replace(NAME_STAR, ' ')) && !FOOTNOTE.test(t) || !!sign && t.length > 1 && (t.endsWith(sign) || t.startsWith(sign)) && !SIGN.test(t);
  // "*We never share your data." explains or adds something; nobody answers it.
  const remark = t => /^\s*\*+\s*(?:\S+\s+){2,}\S+[.!]$/.test(t);

  // "City [Required]": the word in a small box of its own marks the question. In "Is a visa <b>required</b>" it is part of it.
  const pill = (n, run) => {
    const t = clean(n.textContent || ''); if (t.length > 30 || !ONLY_REQ.test(t) && !ONLY_OPT.test(t)) return false;
    return /\S$/.test(run.raw[run.raw.length - 1] || ' ') && !/^\s/.test(n.textContent) || boxed(n);
  };
  const boxed = n => {
    const cs = getComputedStyle(n);
    return parseFloat(cs.paddingLeft) > 0 || parseFloat(cs.borderLeftWidth) > 0 || !/^(?:transparent|rgba\(.*, 0\))$/.test(cs.backgroundColor);
  };

  // ---------------------------------------------------------------- a small layout model: controls and texts in reading order
  // ctl: Map element -> control. A control is one question: a box, a list or a whole group of radio buttons.
  const model = (root, controls) => {
    const owner = new Map(), inside = new Map(), claims = new Map(), seqs = new Map();
    for (const c of controls) {
      for (const e of [c.el, c.box, ...(c.members || [])]) if (e) owner.set(e, c);
      const seen = new Set();
      for (const e of new Set([c.box || c.el, ...(c.members || [])]))
        for (let w = e; w; w = up(w)) { if (seen.has(w)) break; seen.add(w); if (!inside.has(w)) inside.set(w, new Set()); inside.get(w).add(c); if (w === root) break; }
    }
    const within = w => inside.get(w) || new Set();
    const alone = (w, c) => { const s = within(w); return s.size === 1 && s.has(c); };
    // The runs of visible text and the controls of w, in reading order.
    const seq = w => {
      if (seqs.has(w)) return seqs.get(w);
      const out = [];
      let run = null;
      const flush = () => { if (run) { run.t = run.raw.join('').replace(INVISIBLE, '').replace(/\s+/g, ' ').trim(); if (run.t || run.css) { run.t = run.t || '*'; out.push(run); } run = null; } };
      const walk = n => {
        if (n.nodeType === 3) {
          if (!n.nodeValue.replace(INVISIBLE, '').trim()) { if (run) run.raw.push(' '); return; }
          const p = n.parentElement || n.getRootNode().host;
          if (!drawn(p) || faint(p)) return;
          run = run || {raw: [], nodes: [], el: p, css: false};
          run.raw.push(n.nodeValue); run.nodes.push(n);
          return;
        }
        if (n.nodeType !== 1 && n.nodeType !== 11) return;
        if (n.nodeType === 1) {
          const c = owner.get(n);
          if (!c && picture(n)) { run = run || {raw: [], nodes: [], el: n, css: false}; run.css = true; run.cssEl = n; return; }
          if (c) { flush(); if (!out.some(x => x.c === c)) out.push({c}); if (n.matches(NO_TEXT) || n !== c.box || n === c.el) return; }
          else if (n.matches(NO_TEXT)) { flush(); return; }
          const cs = getComputedStyle(n);
          if (cs.display === 'none') return;
          // A star in a flex row is laid out as a box of its own and still belongs to the text before it.
          const star = ONLY_STAR.test(n.textContent || '');
          const block = !star && n.matches('br,label,legend,[role=tooltip],[class*=addon i],[class*=prefix i],[class*=suffix i],[class*=unit i]') || !star && !/^inline|^contents|^ruby/.test(cs.display) || SHOWS_NOTHING.test((n.textContent || '').slice(0, 40));
          const badge = !block && !!run && pill(n, run);
          if (block || badge) flush();
          if (cssStar(n) && (run || n.childNodes.length || !n.children.length)) { run = run || {raw: [], nodes: [], el: n, css: false}; run.css = true; run.cssEl = n; }
          if (n.shadowRoot) walk(n.shadowRoot); else if (n.tagName === 'SLOT' && n.assignedNodes().length) n.assignedNodes().forEach(walk); else n.childNodes.forEach(walk);
          if (block || badge) flush();
        } else n.childNodes.forEach(walk);
      };
      if (w.shadowRoot) walk(w.shadowRoot);
      w.childNodes.forEach(walk);
      flush();
      seqs.set(w, out);
      return out;
    };
    const claim = (node, c) => { if (!node) return; const it = document.createTreeWalker(node, NodeFilter.SHOW_TEXT); for (let t; (t = it.nextNode());) if (!claims.has(t)) claims.set(t, c); };
    const claimRun = (x, c) => x.nodes.forEach(t => claims.has(t) || claims.set(t, c));
    const free = (x, c) => x.nodes ? x.nodes.every(t => !claims.has(t) || claims.get(t) === c) : false;
    const rect = x => { if (!x.rect) { const r = document.createRange(); if (x.nodes.length) { r.setStartBefore(x.nodes[0]); r.setEndAfter(x.nodes[x.nodes.length - 1]); x.rect = r.getBoundingClientRect(); } else x.rect = x.el.getBoundingClientRect(); } return x.rect; };
    return {within, alone, seq, claim, claimRun, free, rect, owner, claims, count: controls.length};
  };
  const SHOWS_NOTHING = /^\s*[-\u2013\u2014]+\s*(?:none|select\b.*|choose\b.*)[-\u2013\u2014\s]*$/i;   // the present choice of a drawn list, not text of the question
  const OPTION = {};
  const errorish = x => !!x.el.closest(ERROR_BOX);
  const aside = x => { const a = x.el.closest(ASIDE); return !!a && !starred(x.t) && !/\?\s*$/.test(x.t) && !a.matches('form,fieldset'); };
  const markOnly = x => ONLY_STAR.test(x.t) || ONLY_REQ.test(x.t) || ONLY_OPT.test(x.t);
  const counter = x => /^\d+\s*(?:\/|of)\s*\d+\b|^\d+ (?:characters?|words?)\b/i.test(x.t);
  // How much a run of text looks like the question of the control beside it.
  const weight = x => (starred(x.t) || x.css ? 4 : 0) + (/\?\s*[*\u2731]?\s*$/.test(x.t) ? 3 : 0) + (/:\s*$/.test(x.t) ? 2 : 0)
    + (x.el.closest('label,legend,' + HEAD) || /label|question|title|prompt/i.test(cls(x.el)) ? 3 : 0);
  const usable = (x, c, m) => x.nodes && x.nodes.length && m.free(x, c) && !errorish(x) && !markOnly(x) && !counter(x) && !FOOTNOTE.test(x.t) && !ALL_NEEDED.test(x.t) && !UNIT.test(x.t)
    && x.t.length <= (starred(x.t) || /\?\s*$/.test(x.t) ? 4000 : 600) && /[\p{L}\p{N}]/u.test(x.t) && !(c.options && c.options.includes(norm(x.t)));

  // ---------------------------------------------------------------- where the question of a control stands when no label is tied to it
  const inTable = (c, m) => {
    const box = c.members ? c.el : c.box || c.el, cell = box.closest('td,th,[role=cell],[role=gridcell]');
    const row = cell && cell.closest('tr,[role=row]');
    if (!row || c.d && c.d.kind === 'checkbox' && m.within(cell).size > 1) return null;   // several boxes in one cell: each has its own text
    const cells = [...row.children], at = cells.indexOf(cell), empty = x => !m.within(x).size;
    let left = '', node = null;
    for (let i = at - 1; i >= 0; i--) { if (!empty(cells[i])) break; const t = say(cells[i]); if (t && !ONLY_STAR.test(t)) { left = t; node = cells[i]; break; } }
    const table = row.closest('table,[role=table],[role=grid]'), rows = table ? [...table.querySelectorAll('tr,[role=row]')].filter(r => r.closest('table,[role=table],[role=grid]') === table) : [];
    const first = rows[0];
    let head = '', headNode = null;
    const number = /^\d+[.)]?$/;
    if (first && first !== row && [...first.children].every(empty) && first.children.length === cells.length && ![...first.children].some(x => x.colSpan > 1) && (first.closest('thead') || [...first.children].filter(x => x.matches('th,[role=columnheader]')).length > 1)) {
      headNode = first.children[at]; head = say(headNode);
      if (head && !left && at && empty(cells[0])) { left = say(cells[0]); node = cells[0]; }   // the row is named once, in front
      if (head && number.test(left)) { left = ''; node = null; }
    }
    const caption = table ? say(table.querySelector('caption')) : '';
    if (c.members && c.members.length > 1) {   // one row of a rating table: the row names the thing, the caption asks
      const th = cells.find(x => empty(x) && say(x));
      return th ? {t: say(th), node: th, near: caption, from: 'row', marks: [caption]} : null;
    }
    if (!left && !head) {   // the labels may stand in the row above
      const over = rows[rows.indexOf(row) - 1], x = over && over.children.length === cells.length && over.children[at];
      if (x && empty(x) && say(x)) return {t: say(x), node: x, from: 'above', marks: []};
      return null;
    }
    const t = head && left ? (norm(head).includes(norm(left)) ? head : `${head} - ${left}`) : head || left;
    return {t, node: node || headNode, more: headNode, from: head ? 'column' : 'cell', marks: [caption, left, head]};
  };
  const gap = (a, b) => Math.max(0, Math.max(a.left, b.left) - Math.min(a.right, b.right)) + Math.max(0, Math.max(a.top, b.top) - Math.min(a.bottom, b.bottom));
  const around = (c, m, root) => {
    let w = c.members && c.members.length > 1 ? c.box : up(c.box || c.el), back = null, level = 0;
    // 1. The block of this control alone: a person reads whatever stands in it as its question.
    const table = inTable(c, m);
    for (; w && w !== root && w !== document.body && level < 10 && m.alone(w, c) && w.tagName !== 'FORM'; w = up(w), level++) {
      if (table && w.matches('tr,[role=row]')) return table;
      const list = m.seq(w), me = list.findIndex(x => x.c === c), ok = list.map((x, i) => ({x, i})).filter(o => usable(o.x, c, m) && !aside(o.x));
      if (!ok.length) continue;
      const chat = ok.map(o => chatOf(o.x)).find(Boolean);
      if (chat && ok.every(o => chat.contains(o.x.el))) {
        const open = openMessages(list, chat), now = ok.filter(o => open.includes(o.x) && !onButton(o.x, m)), asks = now.filter(o => /\?\s*[*\u2731]?\s*$/.test(o.x.t) || starred(o.x.t));
        const last = (asks.length ? asks : now).pop();
        if (last) return {...found(last.x), from: 'block'};
        continue;
      }
      const best = ok.reduce((a, b) => { const s = weight(b.x) - weight(a.x); return s > 0 || s === 0 && a.i > me && b.i < me ? b : a; });
      if (weight(best.x) >= 3) return {...found(best.x), from: 'block'};
      back = back || {...found(best.x), from: 'block'};
    }
    if (back) return back;
    if (table) return table;
    // 2. Several controls in one block: text before each, or text after each, as the block does it throughout.
    for (; w && w !== document.body && level < 14; w = up(w), level++) {
      const list = m.seq(w), n = list.filter(x => x.c).length, me = list.findIndex(x => x.c === c);
      if (me < 0) break;
      const is = x => x && !x.c && usable(x, c, m), ctl = list.map((x, i) => x.c ? i : -1).filter(i => i >= 0);
      const text = (i, d) => { for (let k = i + d; list[k] && !list[k].c; k += d) if (list[k].nodes && list[k].nodes.length && !errorish(list[k]) && !markOnly(list[k]) && !UNIT.test(list[k].t) && !counter(list[k]) && !(list[i].c.options || []).includes(norm(list[k].t))) return list[k]; return null; };
      const before = ctl.every(i => text(i, -1)), after = ctl.every(i => text(i, 1)), pre = text(me, -1), post = text(me, 1);
      let pick = null;
      if (before && !after && is(pre)) pick = pre;
      else if (after && !before && is(post)) pick = post;
      else if (before && after) {
        const cost = d => ctl.reduce((s, i) => s + gap(m.rect(text(i, d)), (list[i].c.box || list[i].c.el).getBoundingClientRect()), 0);
        const under = ctl.every(i => aside(text(i, 1))), a = cost(-1), b = cost(1);
        const title = text(ctl[0], -1);
        if ((under || b + 3 * n < a) && is(post)) {   // "Name *  [ ] First  [ ] Last": the caption with its title
          const small = [post.t, title.t].every(t => norm(t).split(' ').length <= 3);
          return {t: small ? `${post.t.replace(/[\s*:]+$/, '')} ${title.t}` : post.t, node: post.el, run: post, near: title.t, from: 'caption', marks: [title.t]};
        }
        if (!under && a + 3 * n < b && is(pre)) pick = pre;
      }
      if (pick && !(aside(pick) && !starred(pick.t))) return {...found(pick), from: 'order'};
      // 3. A grid: the text straight above or to the left, when this control is also the nearest one to that text.
      const r = (c.box || c.el).getBoundingClientRect(), boxes = list.filter(x => x.c && x.c !== c).map(x => (x.c.box || x.c.el).getBoundingClientRect());
      const dist = (t, b) => {
        const over = Math.min(t.right, b.right) - Math.max(t.left, b.left), side = Math.min(t.bottom, b.bottom) - Math.max(t.top, b.top);
        if (over > 0 && t.bottom <= b.top + 4 && b.top - t.bottom <= 80) return b.top - t.bottom;
        return side > 0 && t.right <= b.left + 4 && b.left - t.right <= 320 ? b.left - t.right : Infinity;
      };
      const near = list.filter(is).map(x => ({x, d: dist(m.rect(x), r)})).filter(o => o.d < Infinity).sort((a, b) => a.d - b.d)[0];
      if (near && !boxes.some(b => dist(m.rect(near.x), b) <= near.d)) return {...found(near.x), from: 'grid'};
      if (w === root || w.tagName === 'FORM') break;
    }
    return null;
  };
  // An answer that was folded under a bar: the bar asks.
  const opener = (c, m) => {
    for (let w = up(c.box || c.el), i = 0; w && i < 8 && m.alone(w, c) && w.tagName !== 'FORM'; w = up(w), i++) {
      const b = w.id && w.getRootNode().querySelector('[aria-expanded=true][aria-controls~="' + CSS.escape(w.id) + '"]') || [w.previousElementSibling].find(x => x && x.matches('[aria-expanded=true]'));
      const t = b && !m.within(b).size && drawn(b) ? txt(b) : '';
      if (t && /[\p{L}]/u.test(t)) return {t, node: b, marks: []};
    }
    return null;
  };
  const found = x => ({t: x.t, node: x.el, run: x, css: x.css, marks: []});
  // <my-field label="First name"><#shadow-root><input>: the component carries the question of the only control in it.
  const hostName = (c, m) => {
    for (let e = c.box || c.el, i = 0; e && i < 4; i++) {
      const h = e.getRootNode && e.getRootNode().host;
      if (!h || !m.alone(h, c)) return null;
      // Two names that differ are read together: label "Name", aria-label "Name of your manager".
      const names = [clean(attr(h, 'label')), clean(attr(h, 'aria-label'))].filter(Boolean), [a, b] = names.map(norm);
      const t = names.length < 2 || a.includes(b) ? names[0] || '' : b.includes(a) ? names[1] : names.join(' - ');
      if (/\p{L}/u.test(t) && !GENERIC.test(t) && !EXAMPLE.test(t)) return {t, from: 'host', node: null, marks: [], host: h};
      e = h;
    }
    return null;
  };
  // A chat asks one thing after the other: what stands before the owner's last reply is over, and of the messages after it
  // the last one that asks is the question. Only what follows the question can explain it.
  // A chat is a list of messages around one answer. The word in a class name is not enough: "wechat-id" is a field, and a page
  // that offers a chat ("has-chat") is an ordinary form.
  const CHAT_CLASS = /(?:^|[\s_-])(?:live|web)?chat(?:bot|box|room|window|drawer)?(?=$|[\s_-]|[A-Z])/i;
  const CHAT_SAID = '[class*=msg i],[class*=bubble i],[class*=message i]:not([class*=error i]),li[class*=bot i],[class*=botItem i]';
  const chatOf = x => {
    let said = false;
    for (let e = x && x.el; e && e !== document.body; e = e.parentElement) {
      if (e.matches('[role=log]')) return e;
      if (said && CHAT_CLASS.test(cls(e)) && !e.matches('form,main')) return e;
      said = said || e.matches(CHAT_SAID);
    }
    return null;
  };
  const saidByOwner = (x, chat) => { const u = x.el.closest('[class*=user i]'); return !!u && u !== chat && chat.contains(u); };
  const openMessages = (list, chat) => { const at = list.map(x => !x.c && !!x.nodes && chat.contains(x.el) && saidByOwner(x, chat)).lastIndexOf(true); return list.slice(at + 1); };
  // The words on a button say what it does, not what the box beside it wants. A text that can only be focused or clicked, or
  // that is styled like a button, may be a remark ("Previous employer only"): it counts as a button when it says what it does.
  const DOES = /^(?:save|send|submit|next|continue|back|previous|skip|clear|reset|cancel|close|edit|change|add|remove|delete|upload|browse|apply|ok|okay|done|confirm|search|undo|retry|speichern|senden|weiter|enregistrer|envoyer|suivant|guardar|enviar|siguiente|salvar|salva|invia|opslaan|zapisz|dalej)(?: (?:this|the|and|my|a|an|another|answer|question|draft|field|file|now|all|more|next|continue|changes))*$/i;
  const onButton = (x, m) => {
    const p = x.nodes && x.nodes.length && x.nodes[0].parentElement, real = p && p.closest('button,[role=button],[class*=sendMsg i]'), b = real || p && DOES.test(x.t) && p.closest('a,[onclick],[tabindex="0"],[class*=btn i],[class*=button i]');
    return !!b && !m.within(b).size && x.t.length <= 60 && x.nodes.every(t => b.contains(t));
  };

  // aria-labelledby="g1 l1": the parts together are one name. A part that another box points at as well is the title of their
  // block (over); a help text or a whole paragraph is a note.
  const namedBy = el => {
    const all = refs(el, 'aria-labelledby').filter(x => x !== el && !el.contains(x) && say(x)), home = el.getRootNode(), several = all.length > 1;
    const CONTROL = FIELD + ',button,[role=combobox],[role=radiogroup],[role=slider],[role=spinbutton],[role=textbox],[role=switch],[contenteditable]';
    const wide = several ? all.filter(x => x.id && [...home.querySelectorAll('[aria-labelledby~="' + CSS.escape(x.id) + '"]')].some(o => o !== el && o.matches(CONTROL) && !o.contains(el) && !el.contains(o))) : [];
    const over = wide.length < all.length ? wide : [], own = all.filter(x => !over.includes(x));
    const note = own.filter((x, i) => i && (x.closest(ASIDE + ',' + ERROR_BOX) || say(x).split(' ').length > 8));
    return {over, notes: note, own: own.filter(x => !note.includes(x)), t: own.filter(x => !note.includes(x)).map(say).join(' ')};
  };

  // ---------------------------------------------------------------- the texts tied to a control
  // -> [{t, from, node}] in the order the scanner always joined them.
  const tied = el => {
    const p = [], add = (t, from, node) => { if (t) p.push({t, from, node}); };
    // Zoho nests an input several custom elements below its row label.
    // A section can also be a row; never borrow another control's label.
    const row = el.closest('form .crc-form-row');
    if (row && (el.matches('[name^="rec-form_"],lyte-autocomplete input,input[type=file],rec-captcha-component input'))
        && !row.querySelector('.crc-form-row')
        && ![...row.querySelectorAll('input,textarea,select')].some(x => x !== el && x.type !== 'hidden' && x.getClientRects().length > 0 && getComputedStyle(x).visibility !== 'hidden')) {
      const label = row.querySelector(':scope > label.crm-from-label');
      if (label) add(txt(label), 'row', label);
    }
    if (el.id) {
      const id = '[id="' + CSS.escape(el.id) + '"]', all = '[for="' + CSS.escape(el.id) + '"]';
      // An id used twice names the first element only. The label counts inside the block where the id is unique.
      let r = el.getRootNode();
      if (r.querySelectorAll && r.querySelectorAll(id).length > 1) { r = null; for (let w = el.parentElement; w && w.querySelectorAll(id).length === 1; w = w.parentElement) r = w; }
      const ls = r && r.querySelectorAll ? [...r.querySelectorAll('label' + all)].map(l => ({l, t: say(l)})).filter(o => o.t && !o.l.closest('[role=alert]') && !/(?:^|[\s-])error(?:$|[\s-])/i.test(cls(o.l))) : [];
      const best = ls.find(o => drawn(o.l)) || ls[0];
      if (best) add(best.t, 'for', best.l);
    }
    const w = el.closest('label');
    if (w && !p.some(x => x.node === w)) add(say(w), 'wrap', w);
    const by = namedBy(el);
    if (by.t) p.push({t: by.t, from: 'labelledby', node: by.own[0], nodes: by.own});
    for (const x of by.notes) add(say(x), 'labelledby', x);
    add(txt({textContent: attr(el, 'aria-label')}), 'aria', null);
    add(txt({textContent: el.placeholder || attr(el, 'placeholder') || attr(el, 'data-placeholder')}), 'placeholder', null);
    add(txt({textContent: attr(el, 'title')}), 'title', null);
    return p;
  };
  const LABEL = new Set(['row', 'for', 'wrap', 'labelledby', 'group', 'aria']);
  const real = x => LABEL.has(x.from) && /[\p{L}\p{N}]/u.test(x.t) && !(x.from === 'aria' && (GENERIC.test(x.t) || EXAMPLE.test(x.t))) && !/^(?:required|optional)[\s*:]*$/i.test(x.t);
  // Same text twice ("Q*" from the label, "Q" from aria-label) is one part: compare without a trailing * or :.
  const join = parts => {
    const seenP = new Set();
    return parts.map(x => x.t).filter(t => { const k = t.toLowerCase().replace(/[\s*:\u2731]+$/, '').replace(/\s+/g, ' ').trim();
      if (!k || seenP.has(k)) return false; seenP.add(k); return true; }).join(' | ').slice(0, 300);
  };
  // The name of a group of controls: legend, aria-label, aria-labelledby or a label for the group itself.
  const groupName = g => {
    if (!g) return null;
    const lg = g.matches('fieldset') ? [...g.children].find(x => x.tagName === 'LEGEND') || g.querySelector('legend') : g.querySelector('legend');
    if (lg && say(lg)) return {t: say(lg), node: lg, from: 'group'};
    const a = attr(g, 'aria-label');
    if (a) return {t: txt({textContent: a}), node: null, from: 'group'};
    const by = namedBy(g);
    if (by.t) return {t: [by.t, ...by.notes.map(say)].join(' '), node: by.own[0], nodes: [...by.own, ...by.notes], from: 'group'};
    if (g.id) { const gl = g.getRootNode().querySelector('label[for="' + CSS.escape(g.id) + '"]'); if (gl && say(gl)) return {t: say(gl), node: gl, from: 'group'}; }
    return null;
  };

  // ---------------------------------------------------------------- headings, entries, parents
  // The same in the other languages whose labels are read: whose data a block holds must not get lost with its heading.
  const PLACE_ELSEWHERE = new RegExp(""" + _ELSEWHERE + r""", 'iu');
  const PLACE = /contact(?! (?:info|details|data|me|us))|emergency|refer|spouse|partner|father|mother|parent|dependen|nominee|guardian|famil|manager|supervisor|previous|past|education|employ|experience|history/i;
  const TITLE_WORD = /\bappl(?:y|ying|ication|icant form)\b|\bbewerb|\bpostul|\bcandidatur|\bsolicitud\b|\bcandidatar|\bsollicit|\u5fdc\u52df|\u7533\u8bf7/i;
  const level = h => +attr(h, 'aria-level') || (/^H[1-6]$/.test(h.tagName) ? +h.tagName[1] : 6);
  const sections = (c, m, root) => {
    const out = [], title = norm(document.title);
    let child = c.box || c.el, w = up(child), lvl = 9, whole = false, between = 0;
    // Above the whole application a heading counts only when it leads straight into it. The text of the job, a side column
    // and what the employer says about itself have headings too.
    const leads = (h, s) => {
      const a = h.node.getBoundingClientRect(), b = child.getBoundingClientRect(), all = txt(s), rest = all.length - Math.max(0, all.lastIndexOf(txt(h.node))) - txt(h.node).length;
      return between + rest <= 200 && !s.closest('aside,[role=complementary]') && !h.node.closest('aside,[role=complementary]') && a.bottom <= b.top + 4 && Math.min(a.right, b.right) > Math.max(a.left, b.left);
    };
    const take = (t, node, l) => {
      const n = norm(t);
      if (!n || n.length > 120 || !PLACE.test(t) && !PLACE_ELSEWHERE.test(clean(t)) && (TITLE_WORD.test(t) || title.includes(n) && l <= 2) || n === norm(c.question) || out.some(x => norm(x.t) === n)) return;
      out.push({t: clean(t), node, l});
    };
    const heading = s => {
      if (s.nodeType !== 1 || m.within(s).size || !drawn(s) || s.matches('nav,header nav,footer,button:not([aria-expanded=true]),[role=button]:not([aria-expanded=true]),script,style')) return null;
      if (s.matches('[aria-expanded=true]')) return {t: txt(s), node: s, l: 7};
      const h = s.matches(HEAD) ? s : (x => x.length === 1 ? x[0] : x.length ? x[x.length - 1] : null)([...s.querySelectorAll(HEAD)].filter(drawn));
      if (h) return {t: txt(h), node: h, l: level(h)};
      const t = txt(s), cs = t && t.length <= 80 && getComputedStyle(s);   // a bold line of its own above several questions
      if (!cs || t.replace(/[^\p{L}]/gu, '').length < 3 || s.closest('[role=toolbar],[class*=toolbar i]') || /[?.*\u2731]\s*$/.test(t) || s.querySelectorAll('*').length > 4 || s.closest(ERROR_BOX)) return null;
      const bold = [s, ...s.querySelectorAll('*')].some(x => +getComputedStyle(x).fontWeight >= 600 && txt(x) === t) || /section-?(?:title|head)|heading/i.test(cls(s)) || s.tagName === 'SUMMARY';
      return bold && !/^\d+$/.test(t) ? {t, node: s, l: 7} : null;
    };
    const claimedByOther = h => { const it = h.node && document.createTreeWalker(h.node, NodeFilter.SHOW_TEXT), t = it && it.nextNode(); return !!t && m.claims.has(t); };
    for (; w; child = w, w = up(w)) {
      whole = whole || child.tagName === 'FORM' || m.within(child).size === m.count && m.count > 1;
      for (let s = child.previousElementSibling; s; s = s.previousElementSibling) {
        const h = heading(s);
        if (h && h.l < lvl && !claimedByOther(h) && (!whole || leads(h, s))) { take(h.t, h.node, h.l); lvl = h.l; }
        if (whole && drawn(s)) between += txt(s).length;
      }
      if (w.matches('fieldset,[role=group],[role=region],details,section[aria-label],section[aria-labelledby]') && m.within(w).size > 1) {
        const g = w.tagName === 'DETAILS' ? {t: txt(w.querySelector('summary')), node: w.querySelector('summary')} : groupName(w);
        if (g && g.t && !claimedByOther(g)) { take(g.t, g.node, 0); }
      }
      // <my-group label="Emergency contact"> around the components of its boxes is a heading that only the component knows.
      if (w.tagName.includes('-') && w !== (c.src || {}).host && (m.within(w).size > 1 || (c.src || {}).host)) {
        const t = clean(attr(w, 'label') || attr(w, 'aria-label'));
        if (/\p{L}/u.test(t) && !GENERIC.test(t)) take(t, null, 0);
      }
      if (w === root || w === document.body) break;
    }
    // The page title in an h1 says nothing about a block once a nearer heading does.
    return out.length > 1 ? out.filter(x => x.l !== 1) : out;
  };
  const COUNTER = /\b(?:step|page|section|part|question|form|of|schritt|seite|\u00e9tape|paso|etapa|passo)\s*$/i;
  const numberOf = t => { const m = /^(.*?)(?:#|n[o\u00ba]\.?)?\s*(\d{1,2})(?:\s*[:(\u2013-].*)?$/i.exec(clean(t)); return m && /\p{L}/u.test(m[1]) && !COUNTER.test(m[1]) && !/\d$/.test(m[1]) && +m[2] > 0 && +m[2] < 30 ? +m[2] : 0; };

  // ---------------------------------------------------------------- one compound question in several boxes
  const MONTHS = /^(?:jan|feb|mar|m\u00e4r|apr|may|mai|jun|jul|aug|sep|oct|okt|nov|dec|dez|ene|abr|ago|dic|f\u00e9v|avr|ao\u00fbt|d\u00e9c)/i;
  const part = c => {
    const el = c.el, own = [attr(el, 'aria-label'), attr(el, 'placeholder'), c.question || '', attr(el, 'name').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[^a-z]+/gi, ' ')].map(norm);
    const os = c.el.tagName === 'SELECT' ? [...el.options].map(o => txt(o)).filter(t => t && !GENERIC.test(t) && !/^[-\u2013\u2014. ]*$|^(?:dd?|mm?m?|yyyy|yy|tt?|jjjj|jj|aaaa)$/i.test(t)) : [];
    const most = rx => os.length > 1 && os.filter(t => rx.test(t)).length >= os.length * 0.8;
    const is = rx => own.some(t => rx.test(t));
    if (c.lead || DURATION.test(norm(c.question))) return '';   // an amount of time, not a date
    if (is(/^ext(?:ension|n)?(?: (?:number|no))?$/)) return 'extension';
    if (os.length) {
      if (os.length >= 12 && most(MONTHS)) return 'month';
      if (most(/^(?:19|20)\d\d$/)) return 'year';
      if (os.length >= 28 && os.length <= 32 && most(/^\d{1,2}$/)) return 'day';
      if (os.length === 12 && most(/^\d{1,2}$/)) return 'month';
      if (most(/\+\s?\d{1,4}\b/)) return 'code';
      if (most(/^(?:[A-Z]{3}\b|[\u20b9$\u20ac\u00a3\u00a5])/) && (is(/currency|w\u00e4hrung|devise|moneda/) || os.some(t => /\b(?:USD|EUR|INR|GBP)\b/.test(t)))) return 'currency';
      if (most(/^(?:per |\/|in |\/ )?(?:hour|day|week|month|year|annum|ann|quarter|hourly|daily|weekly|monthly|yearly|annually|lpa|lakhs?|days?|weeks?|months?|years?)\b/i)) return 'period';
    }
    if (is(/(?:^| )(?:country|dial|calling|phone|isd|mobile) ?(?:country )?code$/) || attr(el, 'autocomplete').endsWith('tel-country-code')) return 'code';
    if (is(/^(?:dd?|tt|day|tag|jour|d[i\u00ed]a|giorno|dag)$/)) return 'day';
    if (is(/^(?:mm|months?|monate?|mois|mes(?:es)?|mese|maand)$/)) return 'month';
    if (is(/^(?:yyyy|yy|jjjj|aaaa|years?|jahre?|ann\u00e9e|a\u00f1os?|anno|jaar)$/)) return 'year';
    if (is(/^currency$/)) return 'currency';
    if (is(/^code$/) && /\+/.test(attr(el, 'placeholder') + el.value)) return 'code';
    if (is(/^(?:(?:phone|mobile|telephone|cell) ?)?(?:number|no)$/)) return 'number';
    return '';
  };

  // ---------------------------------------------------------------- the reading of all controls
  // controls: [{el, box, members, options, d}] in the scanner's order; d is the half-filled descriptor.
  const describe = (controls, root) => {
    ownSign(root);
    const m = model(root, controls);
    for (const c of controls) {
      c.tied = c.tied || (c.members ? [] : tied(c.el));
      // What stands on an option is never the question.
      if (c.members) for (const r of c.members) for (const l of [r, r.closest('label'), ...(r.labels || [])]) if (l && c.members.filter(x => x === l || l.contains(x)).length < 2) m.claim(l, OPTION);
    }
    // First what is tied to a control, then what merely stands near one.
    for (const c of controls) {
      const g = c.group;
      const hit = c.members ? (g && (m.within(g).size === 1 || g.matches('[role=radiogroup]')) ? groupName(g) : null) || c.tied.find(real) : c.tied.find(real);
      c.src = hit || null;
      if (hit) { c.question = hit.t; for (const n of hit.nodes || [hit.node]) if (n) m.claim(n, c); }
    }
    const ticks = controls.filter(c => c.d.kind === 'checkbox');
    near(ticks, m, root);
    prompts(ticks, controls, m, root);
    near(controls, m, root);
    // Visible text and its copy for screen readers in one label: said once.
    controls.forEach(c => { c.question = clean(c.question || '').replace(/^(.{3,}?)[\s*:\u2731]* \1(?=[\s*:\u2731]*$)/, '$1'); if (c.question.length > 1000) c.question = c.question.slice(0, 300).trim() + ' \u2026 ' + c.question.slice(-690).trim(); });
    lonely(m, root);
    for (const c of controls) about(c, m, root);
    durations(controls, m, root);
    pieces(controls, m, root);
    titled(controls, m, root);
    const over = new Map(controls.map(c => [c, c.heads]));
    for (const c of controls) {
      // A heading over the whole form is its title, unless it says that the page is about somebody or something else.
      const mine = controls.filter(x => x.form === c.form);
      const heads = c.heads = c.heads.filter(h => PLACE.test(h.t) || PLACE_ELSEWHERE.test(clean(h.t)) || mine.length < 2 || !mine.every(x => over.get(x).some(y => y.node === h.node && y.t === h.t))), near = heads.slice(0, 2);
      c.d.section = near.map(x => x.t.replace(/[\s*\u2731:]+$/, '')).reverse().join(' / ').slice(0, 200);
      c.d.entry = near.map(x => numberOf(x.t)).find(Boolean) || 0;
    }
    compound(controls, m, root);
    const sorted = [...controls].sort((a, b) => a === b ? 0 : before(a.box || a.el, b.box || b.el));
    entries(sorted, m, root);
    rounds(sorted);
    sorted.forEach((c, i) => {
      const d = c.d, q = norm(c.question);
      if (i && (LOOSE.test(q) || !q && sorted[i - 1].d.options?.some(o => /^other\b/i.test(o.text)))) {
        const p = sorted.slice(0, i).reverse().find(x => x.form === c.form && x.question && !LOOSE.test(norm(x.question)));
        if (p && sorted.indexOf(p) >= i - 3) d.parent = clean((p.d.group || p.question).replace(/[\s*\u2731]+$/, ''));
      }
      d.peers = [...new Set(sorted.filter(x => x !== c && x.form === c.form && x.d.section === d.section && x.d.entry === d.entry && ['text', 'textarea', 'select', 'file'].includes(x.d.kind) && x.question)
        .map(x => x.question.replace(/[\s*\u2731]+$/, '').slice(0, 80)))].slice(0, 20);
    });
    const best = chosenForm(controls, root);
    for (const c of controls) { c.d.form_id = c.form; c.d.chosen = best.tie ? null : best.ids.includes(c.form); }
    needs(controls);
    return m;
  };
  const near = (list, m, root) => {
    for (const c of list) {
      if (c.src) continue;
      // The title of a group belongs to all its boxes, not to the first of them.
      const at = around(c, m, root), g = c.group && c.members ? groupName(c.group) : null;
      const from = at && !(at.node && at.node.closest('legend') && m.within(at.node.closest('fieldset') || root).size > 1) ? at : null;
      const ph = c.tied.find(x => x.from === 'placeholder' && !GENERIC.test(x.t) && !EXAMPLE.test(x.t) && /\p{L}/u.test(x.t)), ti = c.tied.find(x => x.from === 'title' && !GENERIC.test(x.t) && !EXAMPLE.test(x.t));
      const first = c.el.tagName === 'SELECT' && c.el.options[0], named = first && (!first.value || first.disabled) ? clean(txt(first)).replace(/^[-\u2013\u2014<\[\s]+|[-\u2013\u2014>\]\s]+$/g, '') : '';
      const own = /\p{L}{2}/u.test(named) && !GENERIC.test(named) && !EXAMPLE.test(named) ? {t: named, from: 'placeholder', node: null, marks: []} : null;
      const told = refs(c.el, 'aria-describedby').find(x => !x.closest(ERROR_BOX) && (starred(txt(x)) || /\?\s*[*\u2731]?$/.test(txt(x))));
      const host = hostName(c, m), strong = from && weight(from.run || {t: from.t, el: from.node || root}) >= 3;
      c.src = (strong && !(host && from.node && from.node.getRootNode() !== c.el.getRootNode()) ? from : null) || host || (told ? {t: txt(told), node: told, from: 'described', marks: []} : null) || c.tied.find(x => x.from === 'upload') || from || g || ph || own || ti || opener(c, m) || null;
      if (!c.src) continue;
      c.question = c.src.t;
      if (c.src.run) m.claimRun(c.src.run, c); else if (c.src.node) m.claim(c.src.node, c);
      if (c.src.more) m.claim(c.src.more, c);
    }
  };
  // One question over several tick boxes: boxes of one name, of one fieldset, or alone together under a line that asks.
  const prompts = (ticks, controls, m, root) => {
    const done = new Set();
    for (const c of ticks) {
      if (done.has(c)) continue;
      const g = c.el.closest('fieldset,[role=group]'), input = c.el.tagName === 'INPUT';
      let set = input && c.d.name ? ticks.filter(x => x.d.name === c.d.name && x.el.tagName === 'INPUT' && x.el.form === c.el.form) : [], free = false;
      c.sameName = set.length > 1;
      if (!c.sameName) set = g ? ticks.filter(x => !done.has(x) && x.el.closest('fieldset,[role=group]') === g) : [];
      if (set.length < 2) {
        for (let w = up(c.box || c.el); w && w !== root && w.tagName !== 'FORM'; w = up(w)) {
          const all = [...m.within(w)];
          if (!all.every(x => ticks.includes(x) && !done.has(x) && !(x.d.name && ticks.some(y => y !== x && y.d.name === x.d.name)))) break;
          if (all.length > 1) { set = all; free = true; break; }
        }
      }
      let above = null;
      if (set.length < 2 && input) {   // side by side under a line that asks, without a box around them
        let w = up(c.box || c.el);
        while (w && w !== root && w !== document.body && m.within(w).size < 2) w = up(w);
        const list = w ? m.seq(w).filter(x => x.c || !x.nodes.length || !x.nodes.every(t => ticks.includes(m.claims.get(t)) || m.claims.get(t) === OPTION)) : [], at = list.findIndex(x => x.c === c);
        let a = at, b = at;
        while (a > 0 && list[a - 1].c && ticks.includes(list[a - 1].c)) a--;
        while (list[b + 1] && list[b + 1].c && ticks.includes(list[b + 1].c)) b++;
        const line = list[a - 1];
        if (b > a && line && !line.c && line.nodes.length && !errorish(line) && !m.claims.has(line.nodes[0])) { set = list.slice(a, b + 1).map(x => x.c); free = true; above = found(line); }
      }
      if (set.length < 2) continue;
      let box = up(set[0].el);
      while (box && !set.every(x => holds(box, x.el))) box = up(box);
      const one = {el: set[0].el, box, members: set.map(x => x.el), options: set.map(x => norm(x.question || '')), d: {kind: 'radio'}};
      const m2 = model(root, controls.filter(x => !set.includes(x)).concat(one));
      m.claims.forEach((v, k) => m2.claims.set(k, v));
      let p = g && [...m.within(g)].every(x => set.includes(x)) ? groupName(g) : null;
      p = p || above || around(one, m2, root) || (g ? groupName(g) : null);
      if (free && !(p && set.every(x => x.question && x.question.length <= 80) && (starred(p.t) || p.css || /[?:]\s*$|\b(?:which|what|select|choose|pick|all that apply)\b/i.test(p.t)))) continue;
      for (const x of set) { done.add(x); x.sameName = c.sameName; x.prompt = p; }
      if (p && p.run) m.claimRun(p.run, c); else if (p && p.node) m.claim(p.node, c);
    }
  };
  // A star in a cell or box of its own, among several controls: it belongs to the control it stands beside on its line.
  // Where both sides are possible the page decides: it puts its stars before or after, not both.
  const lonely = (m, root) => {
    const list = m.seq(root), open = [], votes = {p: 0, n: 0};
    const boxOf = e => { for (let w = e; w && w !== root; w = up(w)) if (m.owner.has(w)) return m.owner.get(w); return null; };
    const whose = x => x && (x.c || x.nodes.map(t => m.claims.get(t)).find(c => c && c.d) || boxOf(x.el)) || null, rect = x => x.c ? (x.c.box || x.c.el).getBoundingClientRect() : m.rect(x);
    const level = (a, b) => Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 0;
    const mark = (x, c) => { c.star = true; m.claimRun(x, c); if (!x.nodes.length) x.taken = true; };
    list.forEach((x, i) => {
      if (x.c || x.nodes.some(t => m.claims.has(t))) return;
      const p = list[i - 1], n = list[i + 1], P = whose(p), N = whose(n), r = m.rect(x);
      if (!ONLY_STAR.test(x.t)) {   // the name is given to screen readers, the same text with its star to the eye
        const c = [N, P].find(c => c && c.question && norm(c.question) === norm(x.t));
        if (c) { if (starred(x.t) || x.css) c.star = true; m.claimRun(x, c); }
        return;
      }
      if (P && P === N) return mark(x, P);
      const byP = P && level(r, rect(p)), byN = N && level(r, rect(n));
      if (byP && byN) open.push({x, P, N, d: gap(r, rect(p)) - gap(r, rect(n))});
      else if (byP || byN) { votes[byP ? 'p' : 'n']++; mark(x, byP ? P : N); }
      else if (!P !== !N && gap(r, rect(P ? p : n)) <= 40) mark(x, P || N);
    });
    for (const o of open) mark(o.x, (votes.p !== votes.n ? votes.p > votes.n : o.d <= 0) ? o.P : o.N);
  };
  // "Total experience *  [ ] Years  [ ] Months": the caption is a unit, the question stands above.
  // The same for an amount in lakhs and thousands, and for the two ends of a range.
  const DURATION = /^(?:in )?(?:years|yrs|months|mths|weeks|wks|days|hours|hrs|jahre|monate|ann\u00e9es|mois|a\u00f1os|meses|anni|mesi|crores?|lakhs?|lacs?|thousands?|min(?:imum)?|max(?:imum)?)$/i;
  const END_OF_RANGE = /^m(?:in|ax)/;
  // Beside a box for years, the box for months asks for the months left over: 2 years are "2" and "0", never "2" and "24".
  const LONGER = [/^(?:years|yrs|jahre|ann|a\u00f1os|anni)/, /^(?:mo|mths|mesi|meses)/, /^(?:weeks|wks)/, /^days/, /^(?:hours|hrs)/, /^crore/, /^(?:lakh|lac)/, /^thousand/];
  const durations = (controls, m, root) => {
    for (const c of controls) {
      if (c.lead || !['text', 'select', 'unknown'].includes(c.d.kind) || !DURATION.test(norm(c.question))) continue;
      let in1 = c.box || c.el;
      for (let w = up(c.box || c.el), i = 0; w && w !== document.body && i < 6; w = up(w), i++) {
        const all = [...m.within(w)];
        const only = all.every(x => x.lead || DURATION.test(norm(x.question)));
        if (!only) all.splice(0, all.length, ...m.within(in1)); else in1 = w;
        const list = m.seq(w), lead = !only ? lineAbove(m, in1, all[0], root) : list.slice(0, list.findIndex(x => x.c)).filter(x => x.nodes.length && !errorish(x) && !markOnly(x) && !aside(x) && !UNIT.test(x.t) && !DURATION.test(norm(x.t)) && x.nodes.every(t => !m.claims.has(t))).pop();
        if (!lead) { if (!only || w === root || w.tagName === 'FORM') break; continue; }
        const units = all.map(x => x.lead ? '' : clean(x.question).replace(/[\s*:]+$/, '').toLowerCase().replace(/^in /, '')), size = u => LONGER.findIndex(rx => rx.test(u));
        for (const [at, x] of all.entries()) {
          if (x.lead) continue;
          const more = units.filter(u => size(u) >= 0 && size(u) < size(units[at])).pop();
          x.lead = lead; x.d.unit = END_OF_RANGE.test(units[at]) ? '' : units[at];
          x.mark = x.mark || starred(lead.t) || lead.css; if (OPTIONAL.test(lead.t) && !x.mark) x.optional = true;
          x.question = x.d.question = `${clean(lead.t).replace(/[\s*:\u2731]+$/, '')} (${units[at]}${more ? ` beyond the full ${more}` : ''})`;
          x.src = {t: x.question, from: 'compound', node: null, marks: []};
        }
        m.claimRun(lead, c);
        break;
      }
    }
  };
  // A text with a mark above several boxes of one block that have no mark themselves: all of them must be answered.
  const titled = (controls, m, root) => {
    for (const x of m.seq(root)) {
      if (x.c || !x.nodes.length || !(starred(x.t) || x.css) || x.t.length > 120 || !/\p{L}/u.test(x.t) || errorish(x) || remark(x.t) || FOOTNOTE.test(x.t) || x.nodes.some(t => m.claims.has(t)) || x.el.closest(HEAD + ',caption,legend,button,[role=button],a[href]')) continue;
      let w = up(x.el);
      for (let i = 0; w && w !== root && w.tagName !== 'FORM' && i < 3 && !m.within(w).size; i++) w = up(w);
      const all = w && w !== root && w.tagName !== 'FORM' ? [...m.within(w)] : [], list = all.length ? m.seq(w) : [];
      if (all.length < 2 || all.length > 6 || all.length === controls.length || all.some(c => c.mark || c.optional) || list.findIndex(y => !y.c && y.nodes.includes(x.nodes[0])) > list.findIndex(y => y.c)) continue;
      for (const c of all) { c.mark = true; if (!c.heads.some(h => norm(h.t) === norm(x.t))) c.heads.unshift({t: clean(x.t), node: x.el, l: 7}); }
      m.claimRun(x, all[0]);
    }
  };
  const before = (a, b) => {
    const path = e => { const p = []; for (let x = e; x; x = up(x)) p.unshift(x); return p; }, x = path(a), y = path(b);
    let i = 0; while (x[i] && x[i] === y[i]) i++;
    if (!x[i] || !y[i]) return x.length - y.length;
    const f = x[i].compareDocumentPosition(y[i]);
    return f & 4 ? -1 : f & 2 ? 1 : 0;
  };
  const formOf = (c, root) => {
    let f = c.el.form || null;
    for (let e = c.el; e && !f; e = up(e)) if (e.tagName === 'FORM') f = e;
    return f;
  };
  // <my-field required><#shadow-root><input>: the mark is on the component, not on the box in it.
  const component = (el, c, m) => {
    for (let w = up(c.box || el), i = 0; w && i < 6 && m.alone(w, c); w = up(w), i++)
      if (w.tagName.includes('-') && (w.hasAttribute('required') && attr(w, 'required') !== 'false' || attr(w, 'aria-required') === 'true')) return true;
    return false;
  };
  // Everything about one control that needs no other control.
  const about = (c, m, root) => {
    const d = c.d, el = c.el, src = c.src || {}, f = formOf(c, root);
    c.formEl = f;
    c.form = f ? f.id || attr(f, 'name') || 'form:' + [...document.querySelectorAll('form')].indexOf(f) : 'page';
    const own = src.node ? [src.node] : [], labels = [...own, ...c.tied.filter(x => x.node && x.from !== 'wrap').map(x => x.node)];
    // ---- the block of this control alone, and what else is written in it
    let block = null;
    for (let w = up(c.box || el), i = 0; w && w !== root && w !== document.body && w.tagName !== 'FORM' && i < 8 && m.alone(w, c); w = up(w), i++) block = w;
    c.block = block;
    const chat = src.run && chatOf(src.run), order = block ? m.seq(block) : [], asked = chat ? order.findIndex(x => x === src.run || !x.c && x.nodes.some(t => src.run.nodes.includes(t))) : -1;
    const rest = order.filter((x, i) => !(chat && (i < asked || !x.c && saidByOwner(x, chat))) && !(!x.c && onButton(x, m))).filter(x => !x.c && !(src.run === x) && !(x.nodes.length && x.nodes.every(t => m.claims.get(t) === c) && !src.run));
    const joined = c.tied.map(x => norm(x.t)).concat(norm(c.question)), said = [];
    const tell = t => { const n = norm(t); if (n && n.length <= 400 && !GENERIC.test(n) && !joined.includes(n) && !said.some(s => norm(s) === n)) said.push(clean(t)); };
    // ---- unit: short text printed right before or after the box
    const r = (c.box || el).getBoundingClientRect(), list = [];
    for (let w = up(c.box || el), i = 0; w && i < 4 && w !== document.body; w = up(w), i++) { list.push(...m.seq(w).filter(x => x.nodes && UNIT.test(x.t))); if (w.tagName === 'FORM' || w === root) break; }
    const beside = b => Math.min(b.bottom, r.bottom) - Math.max(b.top, r.top) > 0 && (Math.abs(b.left - r.right) <= 40 || Math.abs(r.left - b.right) <= 40 || b.left >= r.left - 2 && b.right <= r.right + 2);
    // On a narrow screen the box falls below the printed start of its address: they are still one line of the page.
    const inline = e => /^inline/.test(getComputedStyle(e).display);
    const begins = x => { const b = m.rect(x), box = c.box || el, near = box.previousElementSibling; return b.left <= r.left && beside(b) || b.bottom <= r.top + 2 && r.top - b.bottom < 24 && inline(box) && (x.el === box.parentElement || x.el === near && inline(near)); };
    const digits = d.kind === 'select' && d.options.length > 1 && d.options.every(o => o.placeholder || /^\d+\+?$/.test(o.text));
    const printed = ['text', 'textarea'].includes(d.kind) || digits ? list.find(x => m.free(x, c) && (ADDRESS_START.test(x.t) ? begins(x) : beside(m.rect(x)))) : null;
    d.unit = printed ? clean(printed.t).replace(/^\((.*)\)$/, '$1') : '';
    if (!d.unit && d.kind === 'text') {
      const box = up(up(el) || el) && up(up(up(el) || el)) || up(el);
      const still = box && box !== root && [...box.querySelectorAll('input[readonly]')].find(x => x !== el && human(x) && UNIT.test(clean(x.value)) && beside(x.getBoundingClientRect()));
      if (still) d.unit = clean(still.value);
    }
    for (const x of refs(el, 'aria-describedby')) if (!x.closest(ERROR_BOX) && !/error/i.test(x.id) && !holds(x, el)) { if (!own.includes(x) && drawn(x)) tell(say(x)); }
    for (const l of own) for (const x of l.querySelectorAll ? l.querySelectorAll(TIP) : []) if (drawn(x) && !faint(x) && !norm(c.question).includes(norm(txt(x)))) tell(txt(x));
    for (const x of rest) if (m.free(x, c) && !x.el.closest(HEAD + ',th,[role=columnheader],' + STEPS) && human(x.el) && !errorish(x) && !markOnly(x) && !(printed && x.t === printed.t) && !FOOTNOTE.test(x.t) && !(c.options && c.options.includes(norm(x.t))) && !['checkbox', 'file'].includes(d.kind)) tell(x.t);
    d.hint = said.join(' | ').slice(0, 400);
    // Under a field the site has just refused the same sentence is its complaint.
    if (attr(c.el, 'aria-invalid') !== 'true' && said.some(t => /\b(?:this|the) (?:field|question|answer|information) is (?:required|mandatory)\b|^(?:required|mandatory) (?:field|question)\b/i.test(t))) c.star = true;
    const written = [c.question, ...c.tied.map(x => x.t), d.hint].join(' ');
    const mask = MASK.exec(written);
    d.format = mask ? mask[0].replace(/\s+/g, '').toUpperCase() : /^\+\d{0,3}|\b(?:include|with|incl\w*) (?:the |your )?(?:country|dialling|dialing|area) code\b/i.test([attr(el, 'placeholder'), d.hint].join(' ').trim()) ? '+CC' : '';
    d.question = c.question;
    // ---- the mark
    const texts = [c.question, ...labels.map(txt), ...(src.marks || []), ...c.tied.filter(x => real(x)).map(x => x.t)];
    if (c.prompt) { texts.push(c.prompt.t); if (c.prompt.node) labels.push(c.prompt.node); }
    const names = c.members ? c.members : [el], group = c.group || el.closest('fieldset,[role=radiogroup],[role=group]');
    const native = names.some(x => x.required || x.hasAttribute('data-ajs-required') || attr(x, 'aria-required') === 'true') || attr(group && m.within(group).size === 1 ? group : null, 'aria-required') === 'true'
      || c.members && attr(group, 'aria-required') === 'true' || component(el, c, m);
    const beforeIt = l => { const s = l && l.nextElementSibling, t = s && !m.within(s).size ? txt(s) : ''; return !!t && ONLY_STAR.test(t); };
    const around1 = block ? m.seq(block) : [], me = around1.findIndex(x => x.c === c);
    // A label tied to another control, even one that is not listed here, marks that one.
    const others = x => { const l = x.el.closest('label[for]'), at = l && l.htmlFor && l.getRootNode().getElementById?.(l.htmlFor); return !!at && at !== el && !(c.members || []).includes(at) && !(c.box && c.box.contains(at)); };
    const near = around1.some((x, i) => !x.c && (x.css && !m.within(x.cssEl).size || ONLY_STAR.test(x.t) || ONLY_REQ.test(x.t) && !errorish(x) || !others(x) && starred(x.t) && x.nodes.length && !remark(x.t) && !errorish(x) && (x.t.length <= 60 || i < me) && (src.run ? x.nodes.some(t => src.run.nodes.includes(t)) : x.nodes.every(t => !m.claims.has(t))) && (m.claimRun(x, c), true)));
    const caption = src.run && src.run.css || c.prompt && c.prompt.css;
    const badge = l => !!l && [l, ...l.querySelectorAll('*')].some(x => !x.children.length && ONLY_REQ.test(txt(x)) && !x.closest(ERROR_BOX) && (boxed(x) || !/^(?:is|are|was|were|do|does|did|will|would|can|have|has)\b/i.test(txt(l))));
    c.optional = texts.some(t => OPTIONAL.test(t) || SOFT.test(t) && !starred(t)) || [attr(el, 'placeholder'), ...rest.filter(x => m.free(x, c)).map(x => x.t)].some(t => ONLY_OPT.test(t)) || !native && attr(el, 'aria-required') === 'false';
    c.mark = native || !c.optional && (texts.some(t => starred(t) || REQ_WORD.test(t)) || labels.some(l => l && (cssStar(l) || badge(l) || pictured(l) || beforeIt(l) || beforeIt(l.parentElement))) || near || !!caption || !!c.star || ONLY_REQ.test(attr(el, 'placeholder')));
    c.native = native;
    // Ashby and others put the mark on the title of the field entry, not on the label the control is tied to.
    const fe = el.closest('[class*=fieldEntry],[class*=field-entry]');
    if (!c.mark && !c.optional && fe && m.within(fe).size === 1) c.mark = [...fe.querySelectorAll(':scope > label,:scope > legend,:scope > [class*=question-title]')].some(cssStar);
    // ---- the place on the page
    const heads = sections(c, m, root);
    for (const x of namedBy(c.members && c.group || el).over) { const t = clean(say(x)); if (!heads.some(h => norm(h.t) === norm(t))) heads.unshift({t, node: x, l: 7}); }
    c.heads = heads;
    if (!c.mark && !c.optional && heads[0] && heads[0].l !== 1 && (starred(heads[0].t) || heads[0].node && cssStar(heads[0].node))) c.mark = true;
    d.parent = ''; d.peers = []; d.parts = d.parts || [];
    d.trap = false;
    d.origin = origin(c);
  };
  // The line that stands right above a row of boxes, outside of their common box.
  const lineAbove = (m, w, first, root) => {
    for (let u = up(w), i = 0; u && i < 4; u = up(u), i++) {
      const list = m.seq(u), x = list[list.findIndex(y => y.c === first) - 1];
      if (x) return !x.c && x.nodes.length && !errorish(x) && !markOnly(x) && !UNIT.test(x.t) && x.nodes.every(t => !m.claims.has(t)) ? x : null;
      if (u === root || u.tagName === 'FORM') return null;
    }
    return null;
  };
  // The text above a row of boxes: the name of their group, or the last line before the first of them.
  const titleOf = (w, all, m, root) => {
    const g = groupName(w.closest('fieldset,[role=group]'));
    let lead = null;
    for (let u = w; u && !lead && u !== document.body && u.tagName !== 'FORM' && m.within(u).size === m.within(w).size; u = up(u)) {
      const list = m.seq(u), first = list.findIndex(x => x.c);
      lead = list.slice(0, Math.max(first, 0)).filter(x => x.nodes.length && !errorish(x) && !markOnly(x) && !aside(x)).pop() || null;
    }
    return {g, lead: lead || lineAbove(m, w, all[0], root)};
  };
  // "Mobile number  [987] [654] [3210]": boxes without a name that say how many signs each takes. They are one question, and
  // every box takes its own signs of the answer.
  const pieces = (controls, m, root) => {
    const bare = c => !c.src && !c.question && c.d.kind === 'text' && c.d.maxlength > 0 && c.d.maxlength <= 6 && !part(c);
    for (const c of controls) {
      if (!bare(c) || c.d.parts.length) continue;
      let w = up(c.box || c.el);
      while (w && w !== document.body && m.within(w).size < 2) w = up(w);
      const all = w ? [...m.within(w)] : [];
      if (all.length < 2 || all.length > 8 || !all.every(bare)) continue;
      const {g, lead} = titleOf(w, all, m, root), title = g && m.within(w.closest('fieldset,[role=group]')).size === all.length ? g.t : lead ? lead.t : '';
      if (!title) continue;
      if (lead && title === lead.t) m.claimRun(lead, all[0]);
      const sum = all.reduce((n, x) => n + x.d.maxlength, 0);
      let at = 0;
      const parts = all.map(x => ({role: `digits ${at + 1}-${at += x.d.maxlength} of ${sum}`, i: x.d.i}));
      all.forEach((x, k) => { x.role = parts[k].role; x.d.parts = parts; x.question = x.d.question = clean(title); x.src = {t: x.question, from: 'compound', node: null, marks: []}; x.mark = x.mark || starred(title) || !g && !!lead && lead.css; });
    }
  };
  // Boxes that together hold one answer.
  const BARE = document.createElement('i');   // read a caption alone, without the box it stands on
  const compound = (controls, m, root) => {
    const FAMILY = [['day', 'month', 'year'], ['amount', 'currency', 'period'], ['code', 'number']];
    for (const c of controls) if (['text', 'select'].includes(c.d.kind) && !c.d.parts.length) c.role = part(c);
    for (const c of controls) {
      if (!c.role || c.role === 'extension' || c.d.parts.length) continue;
      const fam = FAMILY.find(f => f.includes(c.role));
      for (let w = up(c.box || c.el), i = 0; w && w !== document.body && i < 7; w = up(w), i++) {
        const all = [...m.within(w)].filter(x => x.role !== 'extension');
        if (all.length < 2) continue;
        if (all.length > 4) break;
        const open = all.filter(x => !x.role && x.d.kind === 'text');
        if (fam !== FAMILY[0] && open.length === 1 && all.filter(x => x.role).every(x => fam.includes(x.role))) open[0].role = fam[0] === 'code' ? 'number' : 'amount';
        const roles = all.map(x => x.role);
        if (roles.every(r => fam.includes(r)) && new Set(roles).size === roles.length) {
          const parts = all.map(x => ({role: x.role, i: x.d.i}));
          all.forEach(x => { x.d.parts = parts; });
          // A box without a name of its own ("DD") is a piece of the question above all of them.
          const {g, lead} = titleOf(w, all, m, root), named = all.find(x => x.question && !part({...x, question: ''}) || x.role === 'amount' || x.role === 'number');
          const title = g ? g.t : lead && !UNIT.test(lead.t) ? lead.t : named ? named.question : '';
          if (!g && lead && title === lead.t) m.claimRun(lead, all[0]);
          const CAPTION = {code: 'country code', currency: 'currency', period: 'period'}, PIECE = {day: 'Day', month: 'Month', year: 'Year'};
          for (const x of all) {
            const side = CAPTION[x.role], weak = !x.src || fam === FAMILY[0] && lead && part({...x, el: BARE}) !== '' || x.src.from === 'placeholder' || x.src.from === 'title' || side && norm(x.question) === norm(title);
            if (!weak || !title) continue;
            // The small list beside the number asks something else than the number: it says so.
            x.question = clean(side ? `${title.replace(/[\s*:\u2731]+$/, '')} (${side})` : title);
            x.d.question = x.question; x.mark = x.mark || starred(title) || !!lead && lead.css;
            if (fam === FAMILY[0]) x.src = x.src || {t: PIECE[x.role], from: 'compound', node: null, marks: []};
            else x.src = {t: x.question, from: 'compound', node: x.src && x.src.node, marks: []};
          }
          if (all.some(x => x.mark && x.role !== 'currency' && x.role !== 'period' && x.role !== 'code')) all.forEach(x => { if (!x.optional) x.mark = true; });
        } else if (open.length === 1) open[0].role = '';
        break;
      }
    }
  };
  // Repeated blocks: "Employment 2", the second block with the same title, or the second block with the same questions.
  const entries = (sorted, m, root) => {
    const same = new Map(), seen = new Set();   // blocks of one title that also begin with the same question
    for (const c of sorted) for (const h of c.heads.slice(0, 1)) if (h.node && h.l !== 1 && !seen.has(h.node)) { seen.add(h.node); const k = norm(h.t) + '|' + norm(c.question); if (!same.has(k)) same.set(k, []); same.get(k).push(h.node); }
    for (const c of sorted) {
      if (c.d.entry) continue;
      const h = c.heads[0], twins = h && h.node ? [...same.values()].find(x => x.includes(h.node)) || [] : [];
      if (twins.length > 1) { c.d.entry = twins.indexOf(h.node) + 1; continue; }
      for (let w = up(c.box || c.el), i = 0; w && w !== root && w !== document.body && i < 8; w = up(w), i++) {
        if (m.within(w).size < 2 || m.within(w).size > 25) { if (m.within(w).size > 25) break; continue; }
        const sign = x => [...m.within(x)].map(y => norm(y.question)).join('|'), mine = sign(w);
        const row = [...(w.parentElement ? w.parentElement.children : [])].filter(x => x.tagName === w.tagName && m.within(x).size && sign(x) === mine);
        if (row.length > 1 && /\p{L}/u.test(mine)) { c.d.entry = row.indexOf(w) + 1; break; }
      }
    }
  };
  // The same questions once more in the same section, without any box around each round: "Company, Title, Company, Title".
  const rounds = sorted => {
    const groups = new Map();
    for (const c of sorted) if (!c.d.entry && c.d.seen !== false && c.question) { const k = c.form + '|' + c.d.section; groups.has(k) ? groups.get(k).push(c) : groups.set(k, [c]); }
    for (const list of groups.values()) {
      const at = new Map();
      list.forEach((c, i) => { const q = norm(c.question); if (i && norm(list[i - 1].question) === q) return; at.has(q) ? at.get(q).push(i) : at.set(q, [i]); });
      const again = [...at.values()].filter(x => x.length > 1), n = again.length ? again[0].length : 0;
      if (again.length < 2 || !again.every(x => x.length === n) || again[1][0] > again[0][1]) continue;
      list.forEach((c, i) => { if (i >= again[0][0]) c.d.entry = again[0].filter(k => k <= i).length; });
    }
  };
  // yes, no or unknown. A star on one question of the form makes the unmarked ones optional; a form that marks only the
  // optional ones makes the unmarked ones required; a form that marks nothing proves nothing.
  const needs = controls => {
    for (const id of new Set(controls.map(c => c.form))) {
      const all = controls.filter(c => c.form === id && c.d.seen !== false), marks = all.some(c => c.mark), optional = all.some(c => c.optional && !c.mark && OPTIONAL.test([c.question, c.d.hint, ...c.tied.map(x => x.t)].join(' ') + (c.block ? txt(c.block) : '')));
      const says = !marks && ALL_NEEDED.test(txt(all[0] && all[0].formEl || document.body).slice(0, 20000)) || all.length && ALL_NEEDED.test(txt(all[0].formEl || null).slice(0, 20000));
      for (const c of all.concat(controls.filter(x => x.form === id && x.d.seen === false))) {
        const d = c.d, readable = !!c.question && d.kind !== 'unknown';
        d.need_why = '';
        if (c.mark) d.need = 'yes';
        else if (c.optional) d.need = 'no';
        else if (!readable) { d.need = 'unknown'; d.need_why = 'unread'; }
        else if (says || optional && !marks) d.need = 'yes';
        else if (marks) d.need = 'no';
        else { d.need = 'unknown'; d.need_why = 'unmarked'; }
        d.required = d.need === 'yes';
      }
    }
  };
  // Who put the present value there. The page keeps the memory between two looks; whoever writes tells it with RD.wrote.
  const memory = () => window.__ajsMemory || (window.__ajsMemory = {of: new WeakMap(), by: new Map()});
  const valueNow = c => { const d = c.d; return d.kind === 'radio' ? (d.options || []).filter(o => o.checked).map(o => o.text).join('|') : d.kind === 'checkbox' ? (d.checked ? 'on' : '') : d.kind === 'select' && (d.options || []).some(o => o.placeholder && String(o.value) === String(d.value)) ? '' : clean(d.value); };
  const origin = c => {
    const mem = memory(), now = valueNow(c), key = [c.d.kind, c.el.id, attr(c.el, 'name'), norm(c.question)].join('\u001f');
    let was = mem.of.get(c.el) || mem.by.get(key);
    const uploaded = !!document.querySelector('[data-ajs-resumebox],[data-ajs-resume-done]') || [...document.querySelectorAll('input[type=file]')].some(f => f.files && f.files.length);
    if (!was) { was = {first: now, who: now ? (uploaded && mem.looked ? 'parser' : 'page') : 'empty', at: now}; }
    else if (now !== was.at) { was.who = !now ? 'empty' : was.wrote && was.wrote.value === now ? was.wrote.who : uploaded ? 'parser' : 'unknown'; was.at = now; }
    mem.of.set(c.el, was); mem.by.set(key, was);
    return was.who;
  };
  const wrote = (el, who) => { const mem = memory(), was = mem.of.get(el) || {first: '', who: '', at: ''}; const v = el.type === 'checkbox' ? (el.checked ? 'on' : '') : clean('value' in el ? el.value : txt(el)); was.wrote = {who, value: v}; was.who = v ? who : 'empty'; was.at = v; mem.of.set(el, was); };
  // ---------------------------------------------------------------- which form is the application
  const APPLY = /\b(?:submit|send|apply|next|continue|review|finish|save (?:and|&) continue)\b|bewerb|absenden|weiter|postul|envoyer|suivant|enviar|solicit|candidat|siguiente|pr\u00f3ximo|invia|avanti|sollicit|verstu|ans\u00f6k|\u5fdc\u52df|\u9001\u4fe1|\u6b21\u3078|\u63d0\u4ea4|\uc81c\ucd9c/i;
  const chosenForm = (controls, root) => {
    const groups = [...new Set(controls.map(c => c.form))].map(id => {
      const cs = controls.filter(c => c.form === id && c.d.seen !== false), f = cs[0] && cs[0].formEl, box = f || root;
      const press = 'button,input[type=submit],input[type=button],input[type=image],[role=button]', far = f && f.id ? '[form="' + CSS.escape(f.id) + '"]' : '';
      // A button outside of the form can name it: <button form=apply>.
      const buttons = [...new Set([...(box.querySelectorAll ? box.querySelectorAll(press) : []), ...(far ? [...document.querySelectorAll(far)].filter(b => b.matches(press)) : [])])]
        .filter(b => (f ? !b.form || b.form === f : !b.closest('form') && !b.form) && !noSubmit(b));
      const words = buttons.map(b => txt(b) || b.value || attr(b, 'aria-label') || attr(b, 'alt')).join(' | ');
      const has = rx => cs.some(c => rx.test([c.question, c.el.name, c.el.id, c.el.type, attr(c.el, 'autocomplete')].join(' ')));
      const about = [f && f.id, f && cls(f), f && attr(f, 'action'), f && attr(f, 'aria-label'), f && attr(f, 'role')].join(' ');
      let s = Math.min(cs.length, 12) * 0.25;
      if (cs.some(c => c.d.kind === 'file')) s += 3;
      if (has(/e-?mail|correo|courriel|\u90ae\u4ef6|\u30e1\u30fc\u30eb/i)) s += 1;
      if (has(/\bname|surname|nachname|nom\b|nombre|\u59d3\u540d|\u6c0f\u540d/i)) s += 1;
      if (has(/\btel\b|phone|mobile|telefon|\u96fb\u8a71|\u7535\u8bdd/i)) s += 1;
      if (/\bapply\b|\bapplication\b|bewerb|postul|candidat|\u5fdc\u52df|\u7533\u8bf7/i.test(words)) s += 2; else if (APPLY.test(words)) s += 0.5;
      if (/appl(?:y|ication)|candidate|bewerb/i.test(about)) s += 1;
      if (cs.some(c => c.el.type === 'password')) s -= 3;
      if (/search|newsletter|subscri|alert|log-?in|sign-?in|refer|feedback|contact-?us/i.test(about) || f && attr(f, 'role') === 'search') s -= 3;
      if (/\b(?:subscribe|sign in|log in|search|refer)\b|job alert/i.test(words)) s -= 2;
      return {id, score: s, buttons: buttons.length};
    });
    // Forms without a button of their own are pieces of one application (one form per question, an upload form). Together
    // they are one rival of the forms that can be sent.
    const loose = groups.filter(g => !g.buttons), whole = groups.filter(g => g.buttons).map(g => ({ids: [g.id], score: g.score}));
    if (loose.length) whole.push({ids: loose.map(g => g.id), score: loose.reduce((n, g) => n + Math.max(g.score, 0), 0) || Math.max(...loose.map(g => g.score)), loose: true});
    whole.sort((a, b) => b.score - a.score);
    const top = whole[0] || {ids: [''], score: 0}, tie = whole.length > 1 && whole[0].score - whole[1].score < 1 && !whole[1].loose;
    const more = top.loose ? [] : loose.filter(g => g.score >= 1).map(g => g.id);
    return {id: top.ids[0], ids: top.ids.filter(id => !top.loose || top.ids.length === 1 || groups.find(g => g.id === id).score > 0).concat(more), tie, scores: groups.map(g => ({id: g.id, score: g.score}))};
  };
  const noSubmit = b => !!b.closest('nav,[role=search]') || /^(?:cancel|close|back|reset)$/i.test(txt(b));
  return {INVISIBLE, clean, txt, up, drawn, vis, human, faint, say, shown, queryDeep, norm, holds, tied, real, join, groupName, APPLY, remark, starred, cssStar, errorish, describe, sections, origin, wrote, chosenForm, LEAVE, ONLY_STAR, UNIT, HEAD, FIELD};
})();
"""

# ---------------------------------------------------------------- every control of the page
_SCAN = r"""
  if (TAG) queryDeep(document, '[data-ajs]').forEach(e => e.removeAttribute('data-ajs'));   // tags from an earlier step would collide
  const {clean: plain, human: seen, shown: visiblePart, tied, real, join, groupName, norm: fold} = RD;
  const controls = [], hidden = [], taken = new Set();
  let n = 0;
  const nothing = /^[-\u2013\u2014 ]*make a selection[-\u2013\u2014 ]*$|^[-\u2013\u2014<\[(\s]*(?:(?:please )?(?:select|choose(?! not\b)|pick)\b.*|(?:no|none) (?:selection|selected|option selected)|not selected|nothing selected|select|bitte (?:aus)?w\u00e4hlen.*|(?:aus)?w\u00e4hlen(?: sie)?.*|(?:s\u00e9lectionne[zr]|choisi(?:r|ssez))\b.*|(?:seleccion[ae]r?|elija|elige|escoja)\b.*|selecion[ae]r?\b.*|selezion[ae]r?\b.*|(?:maak een keuze|kies|selecteer)\b.*|wybierz\b.*|\u9078\u629e.*|\u8bf7\u9009\u62e9.*|\uc120\ud0dd.*)$|^[-\u2013\u2014.\u2026_ ]*$/i;
  const noChoice = t => nothing.test(t) || /^none$/i.test(t);
  const optionOf = o => ({text: txt(o), value: o.value, placeholder: !o.value || nothing.test(txt(o)) || /^(?:please|--|\u2014)/i.test(txt(o)) || o.index === 0 && /^(?:-1|_none)$/.test(o.value) && !/^(?:yes|no)\b/i.test(txt(o))});
  // Only a group that holds this one file input and no other VISIBLE input/select/textarea names it (a hidden or
  // collapsed "enter manually" box does not count).
  const there = x => x.type !== 'hidden' && x.getClientRects().length > 0 && getComputedStyle(x).visibility !== 'hidden';
  const fileGroup = el => { const g = el.closest('[role=group][aria-labelledby]');
    return g && g.querySelectorAll('input[type=file]').length === 1
      && ![...g.querySelectorAll('input,select,textarea')].some(x => x.type !== 'file' && there(x)) ? g : null; };
  const DOC = /resume|r\u00e9sum\u00e9|curriculum|\bcv\b|cover[ _-]?letter|passport|identity|certificate|transcript|photograph|photo|portfolio/i;
  const fileNames = el => {
    const p = tied(el), fg = fileGroup(el);
    // Greenhouse job boards (live, 25 Dec 2026): the hidden input's own label says "Attach"; the field name sits on the
    // role=group wrapper's aria-labelledby. Use it only when that group holds this one file input.
    if (fg) p.unshift(...(fg.getAttribute('aria-labelledby') || '').split(/\s+/).map(id => document.getElementById(id)).filter(x => txt(x)).map(x => ({t: txt(x), from: 'group', node: x})));
    if (!DOC.test(p.map(x => x.t).join(' '))) {
      // Custom upload widgets often put "Curriculum" in a sibling heading or
      // text node instead of a real label. Inspect only the nearby widget.
      // Hidden inputs of the widget (tokens, file ids) are not other fields; a second file input always is.
      let w = el.parentElement;
      for (let i = 0; i < 5 && w && w !== root && w !== document.body; i++, w = w.parentElement) {
        const t = txt(w);
        if ([...w.querySelectorAll('input,select,textarea')].some(x => x !== el && (x.type === 'file' || there(x))) || t.length > 250) break;
        if (DOC.test(t)) { p.push({t, from: 'upload', node: null}); break; }
      }
    }
    return p;
  };
  // Skip embedded job-alert / newsletter signup widgets (e.g. Cardinal Health's af__Form with Interest Picker)
  // so they are never mistaken for the job application form. Real forms with a resume upload or Apply/Submit stay.
  const isAlertForm = form => {
    if (!form || form.querySelector('input[type=file]')) return false;
    const cls = typeof form.className === 'string' ? form.className : '';
    const btns = [...form.querySelectorAll('button,input[type=submit],input[type=button]')];
    const hasApplyBtn = btns.some(b => /\bapply\b|\bsubmit application\b|\bnext\b|\bcontinue\b/i.test(txt(b) + ' ' + (b.value || '') + ' ' + (b.getAttribute('aria-label') || '')));
    if (hasApplyBtn) return false;
    if (/\baf__Form\b/.test(cls) && form.querySelector('[name="interestPicker"],#interestpicker-add-button,[aria-label*="job alert" i]')) return true;
    const hasAlertBtn = btns.some(b => /\b(?:add job alert|create (?:a )?job alert|sign up for (?:job )?alerts?|subscribe|join (?:our )?talent (?:community|network))\b/i.test(txt(b) + ' ' + (b.value || '') + ' ' + (b.getAttribute('aria-label') || '')));
    return hasAlertBtn && !!form.querySelector('input[name*="interestPicker" i],input[id*="jobalert" i],[class*="interest-picker" i],[class*="job-alert" i]');
  };
  // The upload widget around a hidden file input: this input alone, no other visible field, and a visible control or
  // drop zone that says so. Without one a hidden file input stays a honeypot.
  const uploadRx = /\b(?:upload|attach|browse|choose|select|add|drag|drop|hochladen|ausw\u00e4hlen|datei|parcourir|joindre|adjuntar|subir)\b/i;
  const says = b => { const t = txt(b) || b.getAttribute('aria-label') || ''; return t.length < 200 && uploadRx.test(t); };
  const uploadBox = el => {
    for (let w = el.parentElement, i = 0; i < 5 && w && w !== root && w !== document.body && w.tagName !== 'FORM'; i++, w = w.parentElement) {
      if (w.querySelectorAll('input[type=file]').length !== 1 || [...w.querySelectorAll('input,select,textarea')].some(x => x !== el && there(x))) return null;
      if (vis(w) && [w, ...w.querySelectorAll('button,[role=button],label,a,[class*=drop i],[class*=upload i]')].some(b => vis(b) && says(b))) return w;
    }
    return null;
  };
  // A hidden box that only carries what a visible control beside it shows (react-select, MUI, phone widgets).
  const carrier = el => {
    if (tied(el).some(real)) return false;
    for (let w = up(el), i = 0; i < 4 && w && w !== root && !w.matches('form,body,fieldset'); i++, w = up(w))
      if ([...w.querySelectorAll('input:not([type=hidden]),textarea,select,[role=combobox],[aria-haspopup],[contenteditable],[role=slider],[role=switch],[role=checkbox],[role=radio],button')].some(x => x !== el && !x.contains(el) && seen(x))) return true;
    return false;
  };
  // Something opaque of the page lies over it for good (z-index below its surroundings). A sticky header, a cookie bar or
  // a dialog is not that: a person scrolls or closes it.
  const buried = el => {
    const r0 = el.getBoundingClientRect();
    for (let e = el, i = 0; e && i < 3 && e !== root && e !== document.body; e = up(e), i++)
      for (let s = e.nextElementSibling; s; s = s.nextElementSibling) {
        const cs = getComputedStyle(s), r = s.getBoundingClientRect();
        if (cs.position === 'absolute' && r.left <= r0.left + 1 && r.top <= r0.top + 1 && r.right >= r0.right - 1 && r.bottom >= r0.bottom - 1 && drawn(s) && parseFloat(cs.opacity) > 0.95
            && /^rgb\(|, 1\)$/.test(cs.backgroundColor) && cs.pointerEvents !== 'none' && !txt(s) && !s.querySelector('input,select,textarea,button,[tabindex],svg,img')) return true;
      }
    let low = false;
    for (let e = el; e && e !== root && e !== document.body; e = up(e)) if (parseInt(getComputedStyle(e).zIndex, 10) < 0) low = true;
    if (!low) return false;
    const x = scrollX, y = scrollY;
    el.scrollIntoView({block: 'center', behavior: 'instant'});
    const r = el.getBoundingClientRect(), top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    window.scrollTo({left: x, top: y, behavior: 'instant'});
    if (!top || top === el || el.contains(top)) return false;
    for (let e = top; e && e !== document.body; e = up(e)) if (/fixed|sticky/.test(getComputedStyle(e).position)) return false;
    return true;
  };
  // The head and foot of the page are no part of the form; the head of a section and the foot of the form itself are.
  const chrome = el => { const h = root === document && el.closest('header,footer'); return !!h && !h.parentElement?.closest('form,fieldset,[role=dialog],dialog'); };
  const outside = el => el.closest('nav,[role=search],[role=banner]') || chrome(el) || el.closest('[data-ajs-skip]') || unrelated(el);
  const tag = (el, k) => { const i = k + (++n); taken.add(el); return i; };
  const add = c => { c.tags = c.tags || [[c.el, c.d.i]]; c.d.seen = c.d.seen !== false; c.d.state = c.d.state || 'ok'; controls.push(c); return c; };
  // A list of suggestions that opens while typing makes the box a choice, whatever its role says.
  const suggest = el => {
    if (el.list) return {how: 'datalist', options: [...el.list.options].map(o => o.value || txt(o)).filter(Boolean).slice(0, 300)};
    if (el.getAttribute('role') === 'combobox') return {how: 'combobox', options: []};
    const near = el.parentElement && !el.parentElement.matches('form,body') ? el.parentElement : null;
    const owned = [el.getAttribute('aria-controls'), el.getAttribute('aria-owns')].some(v => v && document.getElementById(v)?.matches('[role=listbox],[role=grid],ul'));
    if (/^(?:list|both)$/.test(el.getAttribute('aria-autocomplete') || '') || /listbox|true/.test(el.getAttribute('aria-haspopup') || '') || owned
        || /(?:^|[\s_-])(?:pac-target-input|ui-autocomplete-input|tt-input|awesomplete|typeahead|autosuggest|location-input)(?:$|[\s_-])/i.test(typeof el.className === 'string' ? el.className : '')
        || near && near.querySelectorAll('input:not([type=hidden]),textarea,select').length === 1 && near.querySelector('[class*=dropdown-results i],[class*=autocomplete i]:not(input),[class*=suggestion i],[class*=typeahead i]:not(input),[role=listbox]')) return {how: 'list', options: []};
    return null;
  };
  const inputs = queryDeep(root, 'input,textarea,select'), radioSeen = new Set();
  for (const el of inputs) {
    if (el.closest('nav,[role=search],[role=banner]') || chrome(el)) continue;
    if (el.closest('[data-ajs-skip]') || unrelated(el)) continue;
    // Zoho exposes both a parser and the actual resume attachment. Only attach
    // to the latter so autofill cannot overwrite reviewed answers.
    if (el.matches('input[type=file][name="rec-easyresume_file"]')
        && [...root.querySelectorAll('.crc-form-row input[type=file][name^="rec-form_"]')]
          .some(file => !file.disabled && /^(?:resume|r\u00e9sum\u00e9|cv)\b/i.test(join(fileNames(file))))) continue;
    if (el.matches('.ashby-application-form-autofill-input-root input[type=file]')
        && root.querySelector('input[type=file]#_systemfield_resume')) continue;
    if (el.closest('rec-skills-component') && el.placeholder === 'Search and add skills') continue;
    if (isAlertForm(el.closest('form'))) continue;
    const type = (el.type || 'text').toLowerCase();
    if (['hidden','submit','button','image','reset','search'].includes(type)) continue;
    const choice = ['radio','checkbox'].includes(type), waiting = el.matches(':disabled');
    const names = type === 'file' ? fileNames(el) : null, fileLabel = names ? join(names) : '';
    let part = null;
    if (type === 'file') {
      const visible = vis(el);
      const fileHint = /resume|r\u00e9sum\u00e9|curriculum|\bcv\b|cover[ _-]?letter|attachment|upload/i.test([fileLabel,el.name,el.id].join(' ').replace(/([a-z])([A-Z])/g,'$1 $2').replace(/_/g,' '));
      const inUploadBox = !visible && !!uploadBox(el);
      const labelledFile = fileHint && (vis(el.parentElement) || [...(el.labels || [])].some(vis)) || inUploadBox;
      if (!visible && !labelledFile) continue;   // an unlabelled hidden file input is a honeypot
      if (!inUploadBox && el.parentElement?.closest('[hidden],[aria-hidden=true],[inert]')) continue;
      part = el;
    } else {
      part = visiblePart(el);
      if (el.tagName === 'SELECT' && !drawn(el) && (part || carrier(el))) continue;   // folded away: the drawn list beside it is read below
      const silent = !choice && el.tagName !== 'SELECT' && (el.closest('[aria-hidden=true]') || el.tabIndex === -1) || choice && el.closest('[aria-hidden=true]')
        || el.tagName === 'SELECT' && (el.closest('[aria-hidden=true]') || el.tabIndex === -1) && part === el && !up(el)?.querySelector('.select2-container,.select2');
      if (!part || silent || !choice && el.tagName !== 'SELECT' && buried(el)) {
        if (choice ? !!part || radioSeen.has(el) : carrier(el)) continue;
        if (type === 'radio' && hidden.some(h => h.type === 'radio' && h.el.name === el.name)) continue;
        hidden.push({el, type, choice, drawn: drawn(el), waiting});
        continue;
      }
    }
    // Per HTML spec, readonly only applies to text-editing inputs; UI kits (e.g. Eightfold)
    // put readonly="" on radio/checkbox/file/select controls that are still interactive.
    const locked = el.readOnly && el.tagName !== 'SELECT' && !['radio','checkbox','file'].includes(type);
    if (locked && (el.matches('[role=combobox],[aria-haspopup=listbox]') || RD.UNIT.test(plain(el.value)))) continue;   // a list (read below), or a printed unit
    const held = (el.value || '').replace(INVISIBLE, '').trim() ? el.value : '';
    const d = {tag: el.tagName.toLowerCase(), type, name: el.name || '', id: el.id || '', required: false, value: held,
               checked: !!el.checked, maxlength: el.maxLength > 0 ? el.maxLength : 0, role: el.getAttribute('role') || '',
               autocomplete: el.getAttribute('autocomplete') || '', options: [], label: '', state: waiting ? 'waiting' : locked ? 'readonly' : 'ok'};
    const c = {el, box: part, d};
    if (type === 'radio') {
      const group = el.closest('fieldset,[role=radiogroup],[role=group]');
      if (radioSeen.has(el)) continue;
      // Without a name and a group: the radio buttons that stand alone together in one block.
      let alone = up(el);
      while (!el.name && !group && alone && !alone.matches('form,body') && alone.querySelectorAll('input[type=radio]').length < 2 && !alone.querySelector('input:not([type=radio]):not([type=hidden]),select,textarea')) alone = up(alone);
      const block = !el.name && !group && alone && !alone.querySelector('input:not([type=radio]):not([type=hidden]),input[type=radio][name],select,textarea') ? alone : null;
      // One component may reuse a name inside its own shadow root; then every root is a question of its own.
      const home = el.getRootNode(), many = home !== document && [...home.querySelectorAll('input[type=radio]')].filter(r => r.name === el.name).length > 1;
      const near = inputs.filter(r => r.type === 'radio' && (el.name ? r.name === el.name && r.form === el.form && (!many || r.getRootNode() === home) : group ? !r.name && r.closest('fieldset,[role=radiogroup],[role=group]') === group : block ? block.contains(r) : r === el));
      near.forEach(r => radioSeen.add(r));
      let radios = near.filter(r => !r.disabled);
      d.state = radios.length ? 'ok' : 'waiting';
      if (!radios.length) radios = near;
      const column = r => { const cell = r.closest('td,th'), tr = cell && cell.parentElement, first = tr && tr.closest('table')?.querySelector('tr');
        return first && first !== tr && first.children.length === tr.children.length ? txt(first.children[[...tr.children].indexOf(cell)]) : ''; };
      const optText = r => {
        const t = RD.say(r.closest('label') || [...(r.labels || [])].find(l => RD.say(l)) || null) || (r.parentElement?.querySelectorAll('input,select,textarea').length === 1 ? txt(r.parentElement) : '');
        if (t) return t;
        // LinkedIn 2026: an empty <label> and the option text in a sibling box; use the nearest box holding only this radio
        for (let w = r.parentElement, i = 0; i < 4 && w && w !== document.body; i++, w = w.parentElement) {
          if (w.querySelectorAll('input,select,textarea').length !== 1) break;
          const x = RD.say(w); if (x) return x;
        }
        const aria = (r.getAttribute('aria-label') || '').split(',')[0].trim();
        if (column(r) || aria) return column(r) || aria;
        const next = r.nextSibling && plain(r.nextSibling.textContent);   // <input> Yes <input> No
        return next && next.length <= 120 ? next : r.value;
      };
      c.members = radios; c.group = group;
      d.options = radios.map(r => ({i: tag(r, 'o'), text: optText(r), value: r.value, checked: r.checked}));
      // Five stars all say "\u2605": only the value tells them apart.
      if (radios.length > 1 && new Set(d.options.map(o => fold(o.text))).size === 1 && new Set(d.options.map(o => o.value)).size === radios.length) d.options.forEach(o => { o.text = o.value; });
      if (radios.length > 1) { let w = up(radios[0]); while (w && !radios.every(r => RD.holds(w, r))) w = up(w);
        // Loose radio buttons between other questions have no box of their own.
        c.box = w && ![...w.querySelectorAll('input:not([type=hidden]),select,textarea')].some(x => !radios.includes(x)) ? w : part; }
      c.options = d.options.map(o => fold(o.text));
      c.tags = radios.map((r, k) => [r, d.options[k].i]);
      d.checked = radios.some(r => r.checked);
      d.linkedin_resume = radios.some(r => r.hasAttribute('data-ajs-li-resume'));
      d.i = d.options[0].i;
      d.kind = 'radio';
    } else {
      d.i = tag(el, 'e');
      if (names) c.tied = names;
      d.placeholder = (el.getAttribute('placeholder') || '').trim();
      d.captcha_answered = el.hasAttribute('data-ajs-captcha-answered');
      d.kind = el.tagName === 'SELECT' ? 'select' : el.tagName === 'TEXTAREA' ? 'textarea' : type === 'file' ? 'file' : type === 'checkbox' ? 'checkbox' : 'text';
      if (d.kind === 'text' && type === 'text' || type === 'email' || type === 'tel') { const s = suggest(el); if (s) d.suggest = s; }
      // Multi-value skill/tag chip input (e.g. Keka #skills-container with #skillCheck onclick="addNewSkill()").
      if (d.kind === 'text') {
        const singleInputBox = el => {
          let best = el.parentElement;
          for (let w = el.parentElement; w && w !== root && w !== document.body; w = w.parentElement) {
            const boxes = [...w.querySelectorAll('input[type=text],input:not([type]),input[type=email],input[type=tel],textarea,select')].filter(x => !x.disabled && x.type !== 'hidden');
            if (boxes.length > 1) break;
            if (w.matches('[id*="skills" i],[class*="skill" i],[class*="chip" i],[class*="tag-input" i],[class*="tags-input" i],[class*="token-input" i]')) {
              best = w;
              break;
            }
          }
          return (best && best !== root && best !== document.body) ? best : el.parentElement;
        };
        const box = singleInputBox(el);
        const hasSkillAdd = !!(box && box.querySelector('#skillCheck,[onclick*="addNewSkill" i],[aria-label*="add skill" i],[aria-label*="add tag" i]'));
        const hasAddBtn = !!(box && [...box.querySelectorAll('button,span[onclick],a[role=button]')].some(b => {
          const t = txt(b).trim();
          const a = (b.getAttribute('aria-label') || '').trim();
          const rx = /^(?:\+|add(?: (?:a |new )?(?:skill|tag|keyword))?)$/i;
          return rx.test(t) || rx.test(a);
        }));
        const hasList = !!(box && box.querySelector('[id$="-list"],[class*="skills-list" i],[class*="skill-list" i],[class*="chip" i],[class*="tag-input" i],[class*="tags-input" i],[class*="token-input" i]'));
        if (hasSkillAdd || /\badd (?:a |new )?(?:skill|tag|keyword)\b/i.test(d.placeholder) || (hasAddBtn && hasList)) {
          d.multi = true;
          d.widget = 'chip_list';
          if (!d.value && box) {
            const chips = [...box.querySelectorAll('[id^="skill-"]:not([id$="-input-field"]),[class*="chip-label" i],[class*="tag-label" i]')]
              .map(node => {
                const clone = node.cloneNode(true);
                clone.querySelectorAll('input,textarea,select,button,[onclick*="remove" i],[class*="close" i]').forEach(x => x.remove());
                return (clone.textContent || '').replace(/\s+/g, ' ').trim();
              })
              .filter(Boolean);
            if (chips.length) d.value = [...new Set(chips)].join(', ');
          }
        }
      }
      if (d.role === 'combobox' && !d.value) {
        // React Select and similar comboboxes clear <input>.value after selection and render the chosen label in a sibling single-value element.
        const box = el.closest('[class*="valueContainer" i],[class*="value-container" i],[class*="ValueContainer"],[class*="control" i],[class*="selectBox" i],[class*="select-box" i]');
        if (box && box !== root && box !== document.body) {
          const boxInputs = [...box.querySelectorAll('input:not([type=hidden]),[role=combobox]')].filter(x => !x.disabled);
          if (boxInputs.length === 1) {
            const vals = [...box.querySelectorAll('[class*="singleValue" i],[class*="single-value" i],[class*="selectedValue" i],[class*="selected-value" i]')]
              .filter(vis).map(txt).filter(Boolean);
            if (vals.length === 1 && !/^(?:select|choose|please)\b/i.test(vals[0])) d.value = vals[0];
          }
        }
      }
      if (el.tagName === 'SELECT') { d.options = [...el.options].map(optionOf); if (el.multiple) { d.multi = true; d.selected = [...el.selectedOptions].map(o => o.index); } }
      if (type === 'file') { d.accept = el.accept || ''; d.uploaded = !!el.files?.length; d.linkedin_resume = el.hasAttribute('data-ajs-li-resume');
        d.resume_done = el.hasAttribute('data-ajs-resume-done');
        const fg = fileGroup(el); if (fg?.getAttribute('aria-required') === 'true') c.group = fg; }
    }
    add(c);
  }
  for (const group of queryDeep(root, '[role=radiogroup]')) {
    if (!vis(group) || group.querySelector('input[type=radio]') || group.closest('[data-ajs-skip]') || unrelated(group)) continue;
    const radios = [...group.querySelectorAll('[role=radio]')].filter(r => vis(r) && r.getAttribute('aria-disabled') !== 'true');
    if (!radios.length) continue;
    const options = radios.map(r => ({i: tag(r, 'o'), text: txt(r) || r.getAttribute('aria-label') || RD.say(r), value: r.getAttribute('data-value') || txt(r),
      checked: r.getAttribute('aria-checked') === 'true'}));
    add({el: group, box: group, members: radios, group, options: options.map(o => fold(o.text)), tags: radios.map((r, k) => [r, options[k].i]),
      d: {kind:'radio', type:'radio', label:'', options, i:options[0].i, checked:options.some(o => o.checked), required:false, value:'', name:group.id || '',
        linkedin_resume:radios.some(r => r.hasAttribute('data-ajs-li-resume'))}});
  }
  for (const el of queryDeep(root, '[role=checkbox]')) {
    if (!vis(el) || el.tagName === 'INPUT' || el.querySelector('input') || el.getAttribute('aria-disabled') === 'true'
        || el.closest('[data-ajs-skip]') || unrelated(el)) continue;
    const c = {el, box: el, d: {kind:'checkbox', type:'checkbox', i:tag(el, 'e'), label:'', name:el.id || '', checked:el.getAttribute('aria-checked') === 'true', required:false, options:[], value:''}};
    c.tied = tied(el);
    if (!c.tied.some(real) && txt(el)) c.tied.push({t: txt(el), from: 'group', node: el});
    add(c);
  }
  // Google Forms dropdowns: a div[role=listbox] that is not an ATS combobox menu (those are referenced by aria-controls).
  const cleanTxt = e => (e.textContent || '').replace(INVISIBLE, '').replace(/\s+/g, ' ').trim();
  for (const el of queryDeep(root, '[role=listbox]')) {
    if (!vis(el) || el.tagName === 'SELECT' || el.querySelector('input,select,textarea') || el.closest('[data-ajs-skip]') || el.getAttribute('aria-disabled') === 'true' || unrelated(el)) continue;
    if (el.id && queryDeep(document, '[aria-controls~="' + CSS.escape(el.id) + '"],[aria-owns~="' + CSS.escape(el.id) + '"]').length) continue;
    const opts = [...el.querySelectorAll('[role=option]')];
    if (!opts.length) continue;
    const chosen = opts.find(o => o.getAttribute('aria-selected') === 'true');
    add({el, box: el, d: {kind:'select', type:'select', tag:'div', role:'listbox', i:tag(el, 'e'), label:'', name:el.id || '', id:el.id || '', required:false,
      value: chosen ? (chosen.getAttribute('data-value') ?? cleanTxt(chosen)) : '', checked:false, maxlength:0, autocomplete:'',
      options: opts.map(o => { const text = cleanTxt(o), value = o.getAttribute('data-value') ?? text;
        return {text, value, placeholder: value === '' || nothing.test(text)}; })}});
  }
  for (const el of queryDeep(root, '[contenteditable]:not([contenteditable=false]),[role="textbox"]')) {
    if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.closest('[data-ajs-skip]') || unrelated(el)) continue;
    if (!vis(el) || el.closest('nav,[role=search],[role=banner]') || chrome(el)) continue;
    if (el.getAttribute('aria-disabled') === 'true' || el.getAttribute('aria-readonly') === 'true' || !el.isContentEditable && el.getAttribute('contenteditable') === null && el.getAttribute('role') !== 'textbox') continue;
    if (el.parentElement?.closest('[contenteditable]:not([contenteditable=false])') || el.matches('body') && !el.isContentEditable) continue;
    add({el, box: el, d: {kind:'textarea', type:'textarea', widget:'contenteditable', tag:el.tagName.toLowerCase(),
      role:el.getAttribute('role') || 'textbox', i:tag(el, 'e'), label:'', name:el.id || '', id:el.id || '',
      value: cleanTxt(el), checked:false, maxlength:0, autocomplete:'', options:[], required:false}});
  }
  // A dropdown whose trigger is no typed input: a button or div that opens a list, or a read-only combobox. Reported
  // with what it shows now; career_apply_popup reads the options by opening it (kept in data-ajs-popopts).
  // Workday, Zoho Recruit and the job boards have their own handling of these controls.
  const ownDropdowns = /(?:^|\.)(?:linkedin|naukri|indeed|myworkdayjobs|myworkdaysite|zohorecruit)\.\w+$/i.test(location.hostname)
    || !!root.querySelector('[data-automation-id],.crc-form-row,lyte-dropdown');
  const trigger = el => {
    if (taken.has(el) || el.disabled || el.getAttribute('aria-disabled') === 'true' || unrelated(el) || !vis(el)
        || el.closest('[data-ajs-skip],.iti,nav,[role=navigation],[role=search],[role=toolbar],[role=banner],[role=listbox],[role=menu]') || chrome(el) || root === document && (!formLike(el) && document.querySelector('form'))
        || [...el.querySelectorAll('input:not([type=hidden]),select,textarea,[role=combobox],[aria-haspopup]')].some(x => taken.has(x) || seen(x)) || [...taken].some(x => x !== el && (x.contains(el) || el.contains(x)))) return null;
    // The chevron beside a typed combobox belongs to that input.
    if ([...(el.parentElement?.querySelectorAll('input:not([type=hidden]),select') || [])].some(x => x !== el && vis(x))
        || [...(el.parentElement?.parentElement?.querySelectorAll('input[role=combobox]') || [])].some(x => x !== el && vis(x) && !x.readOnly)) return null;
    // The box a plugin drew over a native list: the list itself is read above.
    if (controls.some(c => c.el.tagName === 'SELECT' && c.box !== c.el && (c.box === el || c.box.contains(el)))) return null;
    return (el.tagName === 'INPUT' ? el.value : txt(el)).replace(/[\u200b\u25be\u25bc\u2304]/g, '').trim();
  };
  // Inside a form, or beside the fields of an application that has no form element.
  const formLike = el => { for (let e = el; e; e = up(e)) if (e.tagName === 'FORM') return true; return controls.length >= 2 && !document.querySelector('form'); };
  const lists = 'button[aria-haspopup=listbox],[role=combobox]:not(input):not(select):not(textarea),input[readonly][role=combobox],input[readonly][aria-haspopup=listbox]';
  const loose = [];
  for (const el of queryDeep(root, lists + ',[aria-haspopup=listbox]:not(input),[aria-haspopup=menu],[aria-haspopup=true]:not(input),[aria-haspopup=grid]:not(input),[aria-haspopup=tree]:not(input)')) {
    const now = trigger(el);
    if (now === null || el.getAttribute('role') === 'menuitem') continue;
    if (!el.matches(lists) && !nothing.test(now) && !(el.getAttribute('aria-haspopup') === 'listbox')) continue;   // "More", "Share": a menu of actions
    loose.push({el, now});
  }
  // A drawn list without any role: something to press that says "Select" under a question of its own.
  if (!ownDropdowns) for (const el of queryDeep(root, 'div,span,a,button')) {
    if (el.children.length > 4 || (el.textContent || '').length > 60 || !nothing.test(plain(el.textContent)) || !nothing.test(txt(el)) || !/\p{L}/u.test(txt(el)) || getComputedStyle(el).cursor !== 'pointer' || loose.some(x => x.el.contains(el) || el.contains(x.el))) continue;
    let top = el;
    while (top.parentElement && txt(top.parentElement) === txt(el) && getComputedStyle(top.parentElement).cursor === 'pointer') top = top.parentElement;
    const now = trigger(top);
    if (now !== null && !top.closest('label')) loose.push({el: top, now, bare: true});
  }
  for (const {el, now: all, bare} of loose) {
    // Some kits put the question inside the box that opens the list.
    const inner = [...el.querySelectorAll('label')].find(seen), now = inner ? all.replace(txt(inner), '').trim() : all;
    let texts = [];
    try { texts = JSON.parse(el.getAttribute('data-ajs-popopts') || '[]'); } catch (_) {}
    const c = {el, box: el, now, bare, popup: true, d: {kind:'select', type:'select', widget:'popup_list', tag:el.tagName.toLowerCase(), role:'', i:tag(el, 'e'), label:'',
      name:el.getAttribute('name') || '', id:el.id || '', value: now, checked:false, maxlength:0, autocomplete:'', required:false, own: ownDropdowns,
      options: texts.map(t => ({text:t, value:t, placeholder: noChoice(t)}))}};
    // Its name must not change with the choice it shows.
    c.tied = tied(el).filter(x => !(x.node && el.contains(x.node))).map(x => now.length > 1 && x.t !== now && x.from !== 'placeholder' ? {...x, t: x.t.split(now).join(' ').replace(/\s+/g, ' ').replace(/[\s|\u2013-]+$/, '').trim()} : x)
      .filter(x => x.t && fold(x.t) !== fold(now) && !(x.from === 'title' || x.from === 'wrap' && nothing.test(x.t)));
    if (inner && txt(inner)) c.tied.unshift({t: txt(inner), from: 'for', node: inner});
    add(c);
  }
  // Tier 2: a question answered by pressing one of its buttons: Yes and No in any order and letter case, with or without a third choice.
""" + YES_NO_JS + r"""  const YES_START = new RegExp(YES.source.replace(/\(\?!.*$/, ''), 'iu');
  const presses = e => e.tagName === 'BUTTON' || e.getAttribute('role') === 'button' || e.hasAttribute('onclick') || getComputedStyle(e).cursor === 'pointer';
  const pressAt = x => presses(x) ? x : [...x.children].length === 1 && presses(x.children[0]) ? x.children[0] : null;
  const seenYN = new Set();
  for (const yes of queryDeep(root, 'button,[role=button],div,li,span,label')) {
    if ((yes.textContent || '').length > 120 || !YES_START.test(plain(yes.textContent)) || !YES.test(txt(yes)) || !vis(yes) || !presses(yes) || yes.closest('[data-ajs-skip],[data-ajs-yn],[role=radiogroup],[role=listbox],[role=menu],[role=alertdialog]') || unrelated(yes)) continue;
    if (yes.getAttribute('role') === 'radio' || taken.has(yes) || yes.closest('a[href]')) continue;
    let box = up(yes), btns = [];
    for (let i = 0; i < 2 && box && box !== root; i++, box = up(box)) {
      btns = [...box.children].map(pressAt).filter(b => b && vis(b) && txt(b));
      if (btns.length > 1) break;
    }
    if (!box || seenYN.has(box) || btns.length < 2 || btns.length > 6 || !btns.includes(yes) && !btns.some(b => b.contains(yes))) continue;
    const words = btns.map(txt);
    if (words.filter(t => YES.test(t)).length !== 1 || !words.some(t => NO.test(t)) || words.some(t => t.length > 120 || /\b(?:submit|cancel|continue|delete|withdraw|leave|discard|go back)\b/i.test(t))) continue;
    if (box.querySelector('input[type=radio],[role=radio]') || btns.some(b => taken.has(b))) continue;
    seenYN.add(box);
    const entry = box.closest('[class*=fieldEntry],[class*=field-entry],fieldset,[role=group]') || box.parentElement;
    const sel = b => b.getAttribute('aria-pressed') === 'true' || b.getAttribute('aria-checked') === 'true' || b.getAttribute('aria-selected') === 'true'
      || b.getAttribute('data-selected') === 'true' || b.getAttribute('data-active') === 'true'
      || /^(?:active|selected|checked)$/i.test(b.getAttribute('data-state') || '')
      || /(?:^|[\s_-])(?:active|selected|pressed|checked)(?:$|[\s_-])/i.test(typeof b.className === 'string' ? b.className : '');
    const head = b => { const first = [...b.children].map(txt).find(Boolean) || ''; return b.children.length > 1 && (YES.test(first) || NO.test(first)) ? first : txt(b); };
    const options = btns.map(b => ({i: tag(b, 'o'), text: head(b), value: head(b), checked: sel(b)}));
    const named = entry && entry.getAttribute('aria-label');
    const c = {el: btns[0], box, members: btns, group: entry && entry.matches('fieldset,[role=group],[role=radiogroup]') ? entry : null, options: options.map(o => fold(o.text)).concat(words.map(fold)), yesno: true,
      tags: btns.map((b, k) => [b, options[k].i]), tied: named ? [{t: named, from: 'group', node: null}] : [],
      d: {kind:'radio', type:'radio', widget:'yesno_buttons', label:'', options, i:options[0].i, checked: options.some(o => o.checked), required:false, value:'', name:(entry && entry.id) || ''}};
    add(c);
  }
  // A question answered by pressing one of several buttons that say themselves whether they are pressed. Read as a choice
  // only when the question carries a required mark (see below): elsewhere such buttons are filters and tool bars.
  for (const b of queryDeep(root, 'button[aria-pressed],[role=button][aria-pressed]')) {
    if (taken.has(b) || outside(b) || !vis(b) || !txt(b) || b.closest('[data-ajs-yn],[role=toolbar],[role=radiogroup],[role=listbox],[role=menu],[class*=toolbar i]')) continue;
    let box = up(b), btns = [];
    for (let i = 0; i < 4 && box && box !== root && !box.matches('form,body'); i++, box = up(box)) {
      btns = [...box.querySelectorAll('button[aria-pressed],[role=button][aria-pressed]')].filter(x => vis(x) && txt(x));
      if (btns.length > 1) break;
    }
    if (btns.length < 2 || btns.length > 40 || btns.some(x => taken.has(x)) || new Set(btns.map(x => fold(txt(x)))).size !== btns.length || !box || box === root || box.matches('form,body')
        || [...box.querySelectorAll('input:not([type=hidden]),select,textarea')].some(seen)) continue;
    const options = btns.map(x => ({i: tag(x, 'o'), text: txt(x), value: txt(x), checked: x.getAttribute('aria-pressed') === 'true'}));
    const c = {el: btns[0], box, members: btns, group: null, options: options.map(o => fold(o.text)), pressed: true, tags: btns.map((x, k) => [x, options[k].i]),
      d: {kind:'radio', type:'radio', widget:'yesno_buttons', label:'', options, i:options[0].i, checked: options.some(o => o.checked), required:false, value:'', name:box.id || ''}};
    const by = (box.getAttribute('aria-labelledby') || '').split(/\s+/).map(id => id && document.getElementById(id)).filter(Boolean), named = by.map(txt).join(' ').trim() || box.getAttribute('aria-label') || '';
    c.tied = named ? [{t: named, from: 'group', node: by[0] || null}] : [];
    add(c);
  }
  // Controls a person sees and no code here can answer yet. They are named, never guessed. The three kinds in DRIVES are
  // operated by the server's filler (career_apply_browser._drive), so its own scan (not FULL) gets them as ordinary fields.
  const unknown = (el, widget, more = {}) => add({el, box: el, unknown: true, d: {kind:'unknown', type:'unknown', widget, tag:el.tagName.toLowerCase(), i:tag(el, 'e'), label:'', name:el.getAttribute('name') || '', id:el.id || '',
    role:el.getAttribute('role') || '', value:'', checked:false, maxlength:0, autocomplete:'', options:[], required:false, ...more}});
  for (const el of queryDeep(root, '[role=slider],[role=spinbutton],[role=switch],iframe')) {
    if (el.tagName === 'INPUT' || outside(el) || !vis(el) && el.getAttribute('role') !== 'slider' || !seen(el) || [...taken].some(x => x.contains(el))) continue;
    if (!FULL && el.tagName !== 'IFRAME' && el.getAttribute('aria-disabled') === 'true' || el.getAttribute('aria-readonly') === 'true') continue;
    if (el.tagName === 'IFRAME') {
      let body = null;
      try { body = el.contentDocument && el.contentDocument.body; } catch (_) {}
      if (body && (body.isContentEditable || el.contentDocument.designMode === 'on')) unknown(el, 'editor_frame', {value: plain(body.innerText), ...(FULL ? {} : {kind: 'textarea', type: 'textarea'})});
    } else if (!FULL && el.getAttribute('role') === 'switch') {
      const i = tag(el, 'e'), on = el.getAttribute('aria-checked') === 'true';
      // A switch that stands on "off" says nothing yet: "no" is an answer only when the filler put it there.
      const options = [{i, text: 'Yes', value: 'Yes', checked: on}, {i: i + '-no', text: 'No', value: 'No', checked: !on && el.getAttribute('data-ajs-answered') === 'no'}];
      add({el, box: el, unknown: true, d: {kind:'radio', type:'radio', widget:'switch', tag:el.tagName.toLowerCase(), i, label:'', name:el.getAttribute('name') || '', id:el.id || '', role:'switch', value:'', checked: options.some(o => o.checked), options, required:false}});
    } else if (!FULL && el.getAttribute('role') === 'slider' && el.getAttribute('aria-valuenow') !== null) {
      unknown(el, 'aria_slider', {kind: 'text', type: 'range', role: '', value: el.getAttribute('aria-valuenow') || '', min: el.getAttribute('aria-valuemin') || '', max: el.getAttribute('aria-valuemax') || ''});
    } else unknown(el, el.getAttribute('role'), {value: el.getAttribute('aria-valuetext') || el.getAttribute('aria-valuenow') || '', checked: el.getAttribute('aria-checked') === 'true'});
  }

  // ---------------------------------------------------------------- meaning of the surroundings
  const top = root === document ? document.body : root;
  let m = null, broken = '';
  try { m = RD.describe(controls, top); } catch (e) { broken = String(e && e.message || e).slice(0, 200); }   // an engine without a needed call: the plain fields still work
  const labels = c => {
    const d = c.d, src = c.src;
    if (!src) return c.members ? '' : join(c.tied || []);
    if (c.members || c.unknown) return src.t.slice(0, 300);
    return join(c.tied.includes(src) ? c.tied : [{t: src.t}, ...c.tied]);
  };
  for (const c of controls) {
    const d = c.d;
    if (broken) { d.reader_error = broken; c.src = c.src || (c.tied || (c.tied = c.members ? [] : tied(c.el))).find(x => x.t) || (c.members && groupName(c.group)); d.required = (c.members || [c.el]).some(x => x.required || x.getAttribute('aria-required') === 'true'); d.need = d.required ? 'yes' : 'unknown'; }
    d.label = labels(c);
    if (c.popup) {
      const bare = d.label.replace(/[\s*:\u2731]+$/, '');
      if (noChoice(c.now) || c.now === bare || c.el.hasAttribute('data-placeholder') || !!c.el.querySelector('[data-placeholder]')) d.value = '';
      // A menu button without a question is no field: "Actions", a language menu, a profile menu.
      if (!d.label || (c.bare || root === document && !formLike(c.el)) && !(c.src && (RD.starred(c.src.t) || c.src.css || c.mark || c.src.node && c.src.node.closest('label,[class*=label i],[class*=question i]')))) c.drop = true;
    }
    if (c.yesno && !d.label) c.drop = true;
    if (c.pressed && (!d.label || d.need !== 'yes')) c.drop = true;
    // Several of these buttons may be pressed: one choice would not answer it.
    if (c.pressed && /\b(?:all that|select all|one or more|multiple|as many|at least|up to \d|max(?:imum)?)\b/i.test([d.label, d.hint || ''].join(' '))) { d.kind = d.type = 'unknown'; d.widget = 'buttons'; }
    // A checkbox that is one option of a "select all that apply" group: remember the group's prompt so the app can
    // show ONE multi-select question instead of separate Yes/No cards. Single boxes (e.g. consent) stay standalone.
    // Phenom wraps notification opt-ins and a separate data agreement in one fieldset headed "You are applying for - <role>".
    if (d.kind === 'checkbox' && c.prompt && c.prompt.t !== d.label && !/^you are applying for\b/i.test(c.prompt.t)) { d.group = c.prompt.t; d.group_key = c.sameName ? d.name : c.prompt.t; }
    const about = [d.label, d.hint || ''].join(' ');
    d.trap = !c.members && RD.LEAVE.test(about) && ['text', 'textarea', 'checkbox', 'select'].includes(d.kind);
  }
  const list = controls.filter(c => !c.drop);
  // ---------------------------------------------------------------- fields no person can see
  for (const h of hidden) {
    const el = h.el, parts = tied(el), src = parts.find(real), t = src ? src.t : '';
    const mark = el.required || el.getAttribute('aria-required') === 'true' || RD.starred(t) || src && src.node && RD.cssStar(src.node);
    if (h.choice && controls.some(c => c.d.type === h.type && c.d.name && c.d.name === el.name)) continue;   // one option of a group that is shown
    if (!mark && (!h.drawn || h.choice)) continue;   // folded away and optional: another step or an answer that opens it
    // The person reads the question, only the box behind it is hidden: a control we do not know. When the drawn one is
    // already listed, this is its carrier.
    const asked = !!mark && !!src && !!src.node && seen(src.node);
    if (asked && list.some(c => c.d.seen && (c.d.question === plain(t) || RD.holds(c.el, el)))) continue;
    const d = {kind: mark ? 'unknown' : el.tagName === 'SELECT' ? 'select' : el.tagName === 'TEXTAREA' ? 'textarea' : 'text', widget: 'hidden_field', tag: el.tagName.toLowerCase(), type: h.type, name: el.name || '', id: el.id || '', i: tag(el, 'e'),
      label: join(parts), question: plain(t), value: el.value || '', checked: !!el.checked, maxlength: 0, role: '', autocomplete: el.getAttribute('autocomplete') || '', options: el.tagName === 'SELECT' ? [...el.options].map(optionOf) : [],
      required: !!mark, need: mark ? 'yes' : 'no', need_why: '', section: '', entry: 0, parent: '', peers: [], hint: '', unit: '', format: '', origin: el.value ? 'page' : 'empty', state: h.waiting ? 'waiting' : 'ok',
      seen: asked, folded: !asked && !h.drawn, trap: h.drawn && !mark, form_id: el.form ? el.form.id || el.form.getAttribute('name') || 'form:' + [...document.querySelectorAll('form')].indexOf(el.form) : 'page', chosen: null, parts: []};
    list.push({el, d, tags: [[el, d.i]]});
  }
  // A resume widget without a file input: its button opens a file chooser, or it only takes a dropped file. Reported only
  // beside real applicant fields, and never when pressing it would submit the form.
  const resumeRx = /resume|r\u00e9sum\u00e9|curriculum|\bcv\b|lebenslauf/i;
  const named = d => [d.label, d.name, d.id].join(' ').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/_/g, ' ');
  const usual = list.filter(c => c.d.seen && c.d.kind !== 'unknown' && !c.d.own && c.d.state === 'ok').map(c => c.d);
  if (!usual.some(d => d.kind === 'file' && resumeRx.test(named(d))) && !root.querySelector('[data-ajs-li-resume]')
      && usual.filter(d => ['text','select','textarea','radio'].includes(d.kind)).length >= 2 && usual.some(d => /e-?mail|name/i.test(named(d)))) {
    const widget = e => {
      let best = null;
      for (let w = e, i = 0; i < 5 && w && w !== root && w !== document.body && w.tagName !== 'FORM'; i++, w = w.parentElement) {
        if ([...w.querySelectorAll('input,select,textarea')].some(x => x.type === 'file' || there(x)) || txt(w).length > 250) break;
        best = w;
      }
      return best;
    };
    const hits = queryDeep(root, 'button,[role=button],label,a,[class*=dropzone i],[class*=drop-zone i],[class*=drop_zone i],[class*=file-drop i]').filter(e => {
      if (!vis(e) || unrelated(e) || e.disabled || e.getAttribute('aria-disabled') === 'true' || e.closest('[data-ajs-skip],nav,header,footer')) return false;
      if (e.tagName === 'BUTTON' && e.type === 'submit' && e.form || e.tagName === 'LABEL' && e.control
          || e.tagName === 'A' && !/^(?:#|javascript:|$)/i.test(e.getAttribute('href') || '')) return false;
      const t = txt(e) || e.getAttribute('aria-label') || '', w = widget(e);
      return !!w && t.length < 120 && says(e) && resumeRx.test(t + ' ' + txt(w)) && !/cover[ _-]?letter/i.test(t + ' ' + txt(w))
        && !/dropbox|google|drive|onedrive|linkedin|indeed|manual|paste|\btype\b|auto-?\s?fill|\bpars|remove|delete|build|create|template/i.test(t);
    });
    const e = hits.find(x => !hits.some(y => y !== x && x.contains(y)));
    if (e && new Set(hits.map(widget)).size === 1) {
      const w = widget(e), all = txt(w), must = /[*\u2731]|\brequired\b/i.test(all) || w.getAttribute('aria-required') === 'true' || e.hasAttribute('data-ajs-required');
      const near = list.find(c => c.d.form_id) || {d: {}};
      list.push({el: e, chooser: w, tags: [[e, tag(e, 'e')]], d: {kind:'file', type:'file', chooser:true, tag:e.tagName.toLowerCase(), i:'e' + n, label:all || txt(e), name:'', id:e.id || '',
        required:must, value:'', checked:false, options:[], accept:'',
        uploaded:/\.(?:pdf|docx?|rtf|txt)\b/i.test(all) && /remove|delete|replace|change|[\u00d7\u2715]/i.test(all), resume_done:e.hasAttribute('data-ajs-resume-done'),
        question: plain(all || txt(e)), need: must ? 'yes' : 'unknown', need_why: must ? '' : 'unmarked', section:'', entry:0, parent:'', peers:[], hint:'', unit:'', format:'', origin:'empty', state:'ok', seen:true, trap:false,
        form_id: near.d.form_id || 'page', chosen: near.d.chosen ?? null, parts:[]}});
    }
  }
  // ---------------------------------------------------------------- required marks nobody claimed
  // A question with a mark and something to press, but no control that is understood, is returned once as unknown. What is
  // left over then is only counted (INVENTORY_JS): it says that something was missed, never what to do.
  const inventory = {marks: 0, unmatched: []};
  if (FULL && m) {
    const PRESS = '[role=slider],[role=switch],[role=spinbutton],[role=radio],[role=option],[role=menuitem],[draggable=true],[tabindex]:not([tabindex="-1"]),[onclick],button,iframe,canvas,[contenteditable],[aria-haspopup],a[href^="#"],a[href^="javascript"],a:not([href])';
    // The application: everything between its first control and the button that sends it, not the text of the job around it.
    const best = RD.chosenForm(controls, top), mine = controls.filter(c => best.ids.includes(c.d.form_id));
    let area = mine[0] ? up(mine[0].box || mine[0].el) : top;
    const sends = e => [...e.querySelectorAll('button,input[type=submit],[role=button]')].some(b => RD.APPLY.test(txt(b) || b.value || ''));
    while (area && area !== top && !(mine.every(c => RD.holds(area, c.el)) && (area.tagName === 'FORM' || sends(area)))) area = up(area);
    area = area || top;
    const heads = new Set(list.flatMap(c => (c.heads || []).map(h => h.node)).filter(Boolean));
    for (const x of m.seq(top)) {
      if (x.c || !x.nodes || !(RD.starred(x.t) || x.css) || !x.el.isConnected || !seen(x.el) || outside(x.el) || RD.errorish(x) || x.el.closest('button,[role=button],a[href]:not([href^="#"]),[class*=rating i][aria-label],[role=img]')) continue;
      if (!/[\p{L}\p{N}]/u.test(x.t) && !x.css && !RD.ONLY_STAR.test(x.t) || !RD.holds(area, x.el)) continue;
      const claimed = x.taken || x.nodes.some(t => m.claims.has(t)) || [...heads].some(h => h.contains(x.el)) || !!x.el.closest('caption,legend') && m.within(x.el.closest('table,fieldset') || top).size > 0;
      if (!claimed && RD.remark(x.t)) continue;
      inventory.marks++;
      if (claimed) continue;
      let hit = null, w = up(x.el);
      for (let i = 0; w && i < 5 && !hit; i++, w = up(w)) {
        const inside = [...m.within(w)].filter(c => !c.drop);
        if (w === top || w.tagName === 'FORM' || inside.length > 1 && inside.length === controls.filter(c => !c.drop).length) break;   // the whole form is nobody's question
        if (inside.length) { hit = inside.length === 1 || inside.every(c => c.mark || c.optional || c.d.parts.length) || RD.ONLY_STAR.test(x.t) ? inside[0] : null; break; }
        const chooser = list.find(c => c.chooser && (c.chooser.contains(x.el) || w.contains(c.chooser)));
        if (chooser) { hit = chooser; break; }
        if (RD.ONLY_STAR.test(x.t)) continue;
        const own = [...w.querySelectorAll(PRESS + ',div,span')].filter(e => !x.el.contains(e) && !e.contains(x.el) && seen(e) && (e.matches(PRESS) || getComputedStyle(e).cursor === 'pointer') && !taken.has(e) && !(e.matches('button,[role=button]') && (e.type === 'submit' && e.form || RD.APPLY.test(txt(e)))));
        if (own.length) {
          const first = own[0], btns = own.filter(e => e.matches('button,[role=radio],[role=option],[draggable=true]') || e.getAttribute('role') === 'button');
          const say = e => txt(e) && /[\p{L}\p{N}]/u.test(txt(e)) ? txt(e) : plain(e.getAttribute('aria-label') || e.getAttribute('title') || txt(e));
          const d = {kind:'unknown', type:'unknown', widget: first.draggable ? 'ranking' : btns.length > 1 ? 'buttons' : first.getAttribute('role') || first.tagName.toLowerCase(), tag:first.tagName.toLowerCase(), i:tag(first, 'e'), label:x.t.slice(0, 300), question:plain(x.t),
            name:'', id:first.id || '', role:first.getAttribute('role') || '', value:'', checked:false, maxlength:0, autocomplete:'', options: btns.slice(0, 40).map(b => ({text: say(b), value: say(b), checked: b.getAttribute('aria-pressed') === 'true' || b.getAttribute('aria-checked') === 'true'})),
            required:true, need:'yes', need_why:'', section:'', entry:0, parent:'', peers:[], hint:'', unit:'', format:'', origin:'unknown', state:'ok', seen:true, trap:false, form_id:'page', chosen:null, parts:[]};
          const c = {el: first, box: w, d, tags: [[first, d.i]], question: d.question, tied: []};
          const f = first.closest('form'); if (f) d.form_id = f.id || f.getAttribute('name') || 'form:' + [...document.querySelectorAll('form')].indexOf(f);
          d.section = RD.sections(c, m, top).slice(0, 2).reverse().map(h => h.t.replace(/[\s*\u2731:]+$/, '')).join(' / ');
          list.push(c); m.claimRun(x, c); hit = c;
        }
      }
      if (!hit) inventory.unmatched.push({text: x.t.slice(0, 120), tag: x.el.tagName.toLowerCase()});
    }
    // A closed section that holds required questions: nobody can answer what is folded away.
    for (const b of queryDeep(root, '[aria-expanded=false],summary')) {
      if (b.hasAttribute('aria-haspopup') || b.matches('[role=combobox],input') || outside(b) || !seen(b) || b.tagName === 'SUMMARY' && b.parentElement.open) continue;
      const head = b.closest(RD.HEAD) || b, body = (b.getAttribute('aria-controls') || '').split(/\s+/).map(id => id && document.getElementById(id)).find(Boolean)
        || (b.tagName === 'SUMMARY' ? b.parentElement : head.nextElementSibling);
      if (!body) continue;
      if (body.querySelector('input[type=password]')) continue;   // a folded login box beside the form
      const inside = [...body.querySelectorAll(RD.FIELD)].filter(e => !drawn(e) && !e.disabled).map(e => ({e, src: tied(e).find(real)}))
        .filter(o => o.e.required || o.e.getAttribute('aria-required') === 'true' || o.src && (RD.starred(o.src.t) || o.src.node && RD.cssStar(o.src.node)));
      if (!inside.length) continue;
      const names = [...new Set(inside.map(o => o.src ? plain(o.src.t) : o.e.name))].filter(Boolean);
      const d = {kind:'unknown', type:'unknown', widget:'closed_section', tag:b.tagName.toLowerCase(), i:tag(b, 'e'), label:txt(b).slice(0, 300), question:plain(txt(b)), name:'', id:b.id || '', role:b.getAttribute('role') || '', value:'', checked:false, maxlength:0, autocomplete:'', options:[],
        inside: names.slice(0, 20), empty: inside.filter(o => /^(?:radio|checkbox)$/.test(o.e.type) ? ![...body.querySelectorAll('input')].some(x => x.checked && (x === o.e || o.e.name && x.name === o.e.name)) : !(o.e.value || '').trim()).length, required:true, need:'yes', need_why:'', section:'', entry:0, parent:'', peers:[], hint:names.join(' | ').slice(0, 400), unit:'', format:'', origin:'unknown', state:'ok', seen:true, trap:false, form_id:'page', chosen:null, parts:[]};
      const f = inside[0].e.form || b.closest('form'); if (f) d.form_id = f.id || f.getAttribute('name') || 'form:' + [...document.querySelectorAll('form')].indexOf(f);
      list.push({el: b, d, tags: [[b, d.i]]});
    }
  }
  if (m) { const best = RD.chosenForm(controls, top); for (const c of list) if (!controls.includes(c) && c.d.seen) c.d.chosen = best.tie ? null : best.ids.includes(c.d.form_id); }
  // A caller of the old scanner gets exactly the controls it can fill.
  const offered = FULL ? list : list.filter(c => c.d.kind !== 'unknown' && c.d.seen && !c.d.trap && c.d.state === 'ok' && !c.d.own);
  if (TAG) for (const c of offered) for (const [el, i] of c.tags) el.setAttribute('data-ajs', i);
  return RESULT;
"""

_READ = READER + "  const {INVISIBLE, clean, txt, up, drawn, vis, human, shown, queryDeep} = RD;\n" + SURFACE


def script(full: bool, result: str, tag: bool = True) -> str:
    """One look at the page. full: every control, else only those the filler can answer today. tag: mark each control
    with its number (data-ajs), so that it can be found again; the numbers of an earlier look are then void."""
    return f"() => {{\n  const FULL = {str(full).lower()}, TAG = {str(tag).lower()};\n" + _READ + _SCAN.replace("return RESULT", "return " + result) + "}"


READER_JS = script(True, "offered.map(c => c.d)")
# What stands between the filled form and Submit although no code can fill it: a required control nobody can operate, a
# read-only box that is empty, a closed section with an unanswered required question. The numbers of the last look stay.
# What an adapter handled (its mark is set aside by career_apply_blanks.standing) and a slot that shows its file are done.
STANDING_JS = script(True, """offered.filter(c => ![c.el, c.box].some(e => e && (e.closest('[data-ajs-skip-aside]') || e.querySelector('[data-ajs-skip-aside]')))
    && !(c.d.kind === 'unknown' && c.box && /[\\w)\\]-]\\.(?:pdf|docx?|rtf|txt|odt)\\b/i.test(txt(c.box))) && c.d.need === 'yes' && c.d.seen && !c.d.trap && c.d.chosen !== false
    && (c.d.kind === 'unknown' ? !['switch', 'editor_frame'].includes(c.d.widget) && !(c.d.widget === 'slider' && c.el.getAttribute('aria-valuenow') !== null)
          && !(c.d.widget === 'hidden_field' && c.d.value) && (c.d.widget !== 'closed_section' || c.d.empty > 0)
        : c.d.state === 'readonly' && !c.d.value)).map(c => c.d)""", tag=False)
# Opens the first closed section (not named in `done`) that holds an unanswered required question. -> its name, "" = none.
OPEN_SECTION_JS = "(done) => (" + script(True, """(() => { for (const c of offered) {
    const b = c.el, d = c.d, name = d.question || d.i;
    if (d.widget !== 'closed_section' || !d.empty || d.chosen === false || done.includes(name) || b.type === 'submit' && b.form || /^(?:\\+|(?:add|edit|show|hide|view|read|see)\\b|(?:more|less)$)/i.test(name)
        || b.tagName === 'A' && !/^(?:#.*|javascript:.*|)$/i.test(b.getAttribute('href') || '')) continue;
    b.click(); return name; } return ''; })()""", tag=False) + ")()"
INVENTORY_JS = script(True, "{...inventory, controls: offered.length, forms: m ? RD.chosenForm(controls, top) : null, error: broken}", tag=False)
