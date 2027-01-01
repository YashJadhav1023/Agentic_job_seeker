"""Page-side scripts of the career-page form filler (career_apply.py): read form controls, blockers and buttons."""
from __future__ import annotations

import page_reader_js

_SURFACE_HELPERS = page_reader_js.SEEN + page_reader_js.SURFACE   # one meaning of "visible" and one root for every script

# A password box that shows its text ("New password", type=text) is turned into a password box, as its own eye button would do.
# From then on every reader takes it for what it is: filled from the account store, covered in pictures, never put to the owner.
HIDE_PASSWORDS_JS = r"""
  for (const e of document.querySelectorAll('input:not([type]),input[type=text]')) {
    const by = (e.getAttribute('aria-labelledby') || '').split(/\s+/).map(i => (i && document.getElementById(i)?.innerText) || '').join(' ').trim();
    const says = [e.labels?.[0]?.innerText, by, e.getAttribute('aria-label'), e.placeholder].map(s => (s || '').replace(/[*\u2731:]|\(?\brequired\b\)?/gi, ' ').replace(/\s+/g, ' ').trim()).find(Boolean) || '';
    if (/^(?:new|current)-password$/.test(e.autocomplete || '')
        || /^(?:(?:your|my|a|the|new|old|current|create|choose|set|enter|confirm|re-?enter|re-?type|repeat|verify|neues|ihr|nouveau|votre|confirmer|nueva|confirmar|nova|nuova|conferma|nieuw|bevestig|nowe|nytt|bekr[\u00e4e]fta) )*(?:pass ?word|passwort|kennwort|mot de passe|contrase[\u00f1n]a|senha|wachtwoord|has[\u0142l]o|l[\u00f6o]senord|adgangskode|passord|parola)(?: (?:again|confirmation|best[\u00e4a]tigen|wiederholen|herhalen))?$/i.test(says))
      e.type = 'password';
  }
"""


def _hiding(script: str) -> str:
    head, body = script.split("{", 1)
    return head + "{" + HIDE_PASSWORDS_JS + body


# ---------------------------------------------------------------- page-side scripts
# The fields of the page as the filler takes them: what page_reader_js.READER_JS returns, without the controls nobody
# can answer yet (unknown, waiting, read-only, traps).
# A list drawn over the page's own <select> without any role (Chosen, nice-select and the like): nobody can read or operate
# the drawing, but the select behind it is what the form sends. It is shown, so that it is read and answered like any other;
# "chosen:updated" (CHOSEN_EVENT) makes the drawing show the choice. A select hidden without a drawing stays hidden.
CHOSEN_EVENT = "chosen:updated"
UNFOLD_JS = r"""(doc => {
  const view = doc.defaultView, css = e => view.getComputedStyle(e), box = e => e.getBoundingClientRect();
  const seen = e => e.getClientRects().length > 0 && css(e).visibility !== 'hidden' && box(e).width > 4 && box(e).height > 4;
  const say = e => (e.innerText || '').replace(/\s+/g, ' ').trim();
  for (const s of doc.querySelectorAll('select')) {
    const n = s.nextElementSibling;
    if (!n || s.disabled || s.options.length < 2 || seen(s) || !/^(?:DIV|SPAN)$/.test(n.tagName) || !seen(n) || s.parentElement.closest('[hidden],[aria-hidden=true],[inert]')) continue;
    if (n.matches('[role],[aria-haspopup]') || n.querySelector('[role],[aria-haspopup],[aria-expanded],button,select,textarea') || [...n.querySelectorAll('input')].some(seen)) continue;
    const cls = typeof n.className === 'string' ? n.className : '', now = s.selectedOptions[0];
    if (!/chosen|select|dropdown|combo/i.test(cls) || !(/chosen/i.test(cls) || now && say(n).startsWith(now.text.replace(/\s+/g, ' ').trim()))) continue;
    s.removeAttribute('hidden'); s.removeAttribute('aria-hidden'); if (s.tabIndex < 0) s.tabIndex = 0;
    for (const [k, v] of Object.entries({display: 'inline-block', visibility: 'visible', position: 'static', width: 'auto', height: 'auto', clip: 'auto', 'clip-path': 'none', opacity: '1'})) s.style.setProperty(k, v, 'important');
  }
})"""
COLLECT_JS = "() => { try { " + UNFOLD_JS + "(document); } catch (_) {}\n return (" + _hiding(page_reader_js.script(False, "offered.map(c => c.d)")) + ")(); }"

# Visible prose for salary currency checks: walks live visible text nodes, skips <select>/<option>/listbox/
# script/style/noscript/hidden subtrees, and appends only the SELECTED option of visible currency selects.
SALARY_CONTEXT_JS = r"""() => {
  if (!document.body) return '';
  const skipTags = new Set(['SELECT', 'OPTION', 'OPTGROUP', 'SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE']);
  const isHidden = el => {
    if (!el || el.nodeType !== 1) return false;
    if (skipTags.has(el.tagName)) return true;
    const role = (el.getAttribute('role') || '').toLowerCase();
    if (role === 'listbox' || role === 'option') return true;
    if (el.hasAttribute('hidden') || el.getAttribute('aria-hidden') === 'true' || el.hasAttribute('inert')) return true;
    const cs = getComputedStyle(el);
    return cs.display === 'none' || cs.visibility === 'hidden' || cs.visibility === 'collapse';
  };
  if (isHidden(document.body)) return '';
  const parts = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      if (node.nodeType === 1) return isHidden(node) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_SKIP;
      return NodeFilter.FILTER_ACCEPT;
    }
  });
  let cur;
  while ((cur = walker.nextNode())) {
    const t = (cur.nodeValue || '').replace(/\s+/g, ' ').trim();
    if (t) parts.push(t);
  }
  const selected = [];
  for (const s of document.querySelectorAll('select')) {
    const r = s.getBoundingClientRect();
    if (!(r.width || r.height) || s.closest('[hidden],[aria-hidden=true],[inert]')) continue;
    const cs = getComputedStyle(s);
    if (cs.display === 'none' || cs.visibility === 'hidden' || cs.visibility === 'collapse') continue;
    const hint = (s.name || '') + ' ' + (s.id || '') + ' ' + (s.getAttribute('aria-label') || '');
    if (/currency|curr\b/i.test(hint) && s.selectedIndex >= 0) {
      const opt = (s.options[s.selectedIndex].text || s.value || '').trim();
      if (opt) selected.push('selected currency: ' + opt);
    }
  }
  return parts.join(' ') + (selected.length ? '\n' + selected.join('\n') : '');
}"""

# Keep security checks and login walls document-wide, even over a form or
# cookie dialog. Field-level validation uses the shared root in FIELD_ERRORS_JS.
BLOCKERS_JS = r"""
() => {
""" + HIDE_PASSWORDS_JS + r"""
  const vis = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length)
      && !el.closest('[hidden],[aria-hidden=true],[inert]') && getComputedStyle(el).visibility !== 'hidden';
  const big = el => { const r = el.getBoundingClientRect(); return r.width > 60 && r.height > 40; };
  const allFrames = [...document.querySelectorAll('iframe')];
  const frames = allFrames.filter(f => vis(f) && big(f)).map(f => f.src || '');
  const hardChallengeFrame = allFrames.some(f => {
    if (!/^https:\/\/geo\.captcha-delivery\.com\/captcha\//i.test(f.src || '')) return false;
    if (f.closest('[hidden],[aria-hidden=true],[inert]')) return false;
    const cs = getComputedStyle(f);
    return cs.display !== 'none' && cs.visibility !== 'hidden';
  });
  const isChallengeFrame = s => {
    if (/^https:\/\/geo\.captcha-delivery\.com\//i.test(s)) return true;
    if (/hcaptcha|turnstile|arkoselabs|funcaptcha|geetest|recaptcha\/(?:api2|enterprise)\/bframe/i.test(s)) return true;
    if (/recaptcha\/(?:api2|enterprise)\/anchor/i.test(s)) return !/[?&]size=invisible(?:[&#]|$)/i.test(s);
    return false;
  };
  const challenge = hardChallengeFrame || frames.some(isChallengeFrame)
      || [...document.querySelectorAll('.g-recaptcha,.h-captcha,.cf-turnstile,.geetest_widget,.geetest_panel,.nc_wrapper')].some(e => vis(e) && big(e));
  const password = [...document.querySelectorAll('input[type=password]')].some(vis);
  let body = (document.body && document.body.innerText || '').slice(0, 20000);
  // Zoho's optional Apply with LinkedIn widget sits beside the ordinary form.
  // Suppress just its prompt. Passwords and separate login walls still block.
  if (/^[a-z0-9-]+\.zohorecruit\.(?:com|in|eu|com\.au)$/i.test(location.hostname)
      && [...document.querySelectorAll('form .crc-form-row input[name^="rec-form_"]')].some(vis)) {
    const prompt = document.querySelector('p.awli-text.xlarge-logged-out-text')?.innerText.trim();
    if (/^please sign in to apply with [^\n]+$/i.test(prompt || '')) body = body.replace(prompt, '');
  }
  // Workday can return a plain-text security wall with HTTP 200. A screening
  // requirement in the job description is not a challenge.
  const securityWall = /^\s*security check[ \t]*\r?\n/i.test(body)
    && /^[ \t]*support id[ \t]*:/im.test(body.slice(0, 500));
  const humanPrompt = /(?:verify (?:that )?you(?: are|'re) (?:a )?human|confirm (?:that )?you are human|checking your browser|complete the captcha|drag (?:the )?(?:slider|puzzle)|slide to (?:verify|unlock|complete)|complete the puzzle)/i.test(body.slice(0,1500))
    || securityWall || /^(?:security check|security verification|human verification|captcha challenge)$/i.test((document.title || '').trim());
  const denied = /^(?:access denied|403 forbidden|request blocked|forbidden)(?:\b|\s|$)/i.test(body.trim()) ||
    /^(?:access denied|403 forbidden|request blocked|forbidden)$/i.test((document.title || '').trim());
  return {challenge: challenge || humanPrompt, denied, password, body};
}
"""

BUTTONS_JS = r"""() => {
""" + _SURFACE_HELPERS + r"""
  queryDeep(document, '[data-ajsb]').forEach(e => e.removeAttribute('data-ajsb'));
  const out = []; let n = 0;
  const btnSel = 'button,input[type=submit],input[type=button],input[type=image],a[role=button],[role=button],a[href],a.js-oneclick[data-sr-track="apply"],a#st-apply,ukg-button,[data-automation="apply-now-button"]';
  const candidates = [...root.querySelectorAll(btnSel)];
  const seenEls = new Set(candidates);
  const shadowHosts = new Set();
  for (const el of root.querySelectorAll('*')) {
    if (seenEls.has(el) || !el.tagName || !el.tagName.includes('-')) continue;
    const tn = el.tagName.toLowerCase();
    if (!/(?:button|btn)$/.test(tn) && !tn.includes('button')) continue;
    if (el.shadowRoot && el.shadowRoot.querySelector('button,[role=button],a[href]')) {
      candidates.push(el);
      seenEls.add(el);
      shadowHosts.add(el.shadowRoot);
    }
  }
  // Also discover light/nested buttons inside non-button shadow roots (e.g. a whole form web component).
  for (const el of queryDeep(root, btnSel)) {
    if (seenEls.has(el)) continue;
    const rn = el.getRootNode && el.getRootNode();
    if (shadowHosts.has(rn)) continue;
    candidates.push(el);
    seenEls.add(el);
  }
  // Cookie popup actions outside the root are kept too, tagged cookie, so they can still be dismissed.
  if (root !== document) {
    for (const el of queryDeep(document, btnSel)) if (!seenEls.has(el) && inCookie(el)) candidates.push(el);
  }
  // Tier 2b: clickable div/span/anchor controls without button semantics. Only short action wording counts, and
  // never a wrapper around a real control.
  const action = /\b(?:apply|submit|send|next|continue|proceed|finish|complete)\b|bewerb|bewirb|absenden|einreichen|weiter|postul|postúl|inscr[ií]b|inscreva|envoyer|soumettre|suivant|enviar|solicit|candidat|aplic|siguiente|seguinte|próximo|invia|avanti|sollicit|verstu|verzend|volgende|ansök|skicka|ansøg|søk|søg|\bhae\b|aplikuj|wyślij|başvur|jelentkez|přihlásit|odpovědět|आवेदन|応募|送信|次へ|申请|提交|지원|제출/i;
  const softEls = new Set();
  for (const el of queryDeep(root, '[onclick],[tabindex],[class*=btn i],[class*=button i],a:not([href])')) {
    if (seenEls.has(el) || !/^(?:DIV|SPAN|A|LI)$/.test(el.tagName) || el.closest(btnSel) || el.querySelector(btnSel + ',input,select,textarea')) continue;
    const t = txt(el);
    if (!t || t.length > 60 || !action.test(t) || getComputedStyle(el).cursor !== 'pointer') continue;
    if ([...softEls].some(x => x.contains(el) || el.contains(x))) continue;
    softEls.add(el); seenEls.add(el); candidates.push(el);
  }
  // A form's action bar may sit outside the recognised application box (a sticky footer beside it). Those controls are
  // reported as `outside` and used only by the final-control detector, never as an ordinary button.
  const outside = new Set();
  if (root !== document && !root.matches(dialogSel)) {
    const pager = '[class*=carousel i],[class*=slider i],[class*=slick i],[class*=swiper i],[class*=pagination i],[aria-roledescription=carousel]';
    for (const el of queryDeep(document, btnSel)) {
      if (seenEls.has(el) || inCookie(el) || el.closest(pager)) continue;
      outside.add(el); seenEls.add(el); candidates.push(el);
    }
  }
  // header/footer inside article, main or section belongs to that content; only the page's own ones are site chrome.
  const siteChrome = el => {
    let c = el.closest('header,footer');
    while (c && c.parentElement?.closest('article,main,section,aside,[role=main]')) c = c.parentElement.closest('header,footer');
    return c;
  };
  const formOf = el => el.form || el.closest('form');
  const typed = 'input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=image]):not([type=reset]),textarea,select';
  // A form of another purpose (search, newsletter, job alert, sign-in): its button is never the application's Submit.
  const auxCache = new WeakMap();
  const auxiliary = f => {
    if (!f) return false;
    if (!auxCache.has(f)) {
      const fields = [...f.querySelectorAll(typed)].filter(vis);
      const what = [f.id, f.getAttribute('name'), f.getAttribute('class'), f.getAttribute('action'), f.getAttribute('aria-label')].join(' ');
      auxCache.set(f, !f.querySelector('input[type=file],textarea') && (f.matches('[role=search]')
        || fields.length <= 4 && fields.some(x => x.type === 'search' || x.type === 'password')
        || fields.length > 0 && fields.length <= 2 && /newsletter|subscri|job-?alert|talent-?(?:community|network)|search|log-?in|sign-?in/i.test(what)));
    }
    return auxCache.get(f);
  };
  // Which form holds the fields the last field scan found. Another form with fields of its own (contact, feedback) is a
  // rival; a control in no form while all those fields are in one form is only `beside` it.
  const owners = queryDeep(document, 'input[data-ajs],textarea[data-ajs],select[data-ajs]').map(formOf);
  const held = f => owners.filter(o => o === f).length;
  const most = Math.max(0, ...[...new Set(owners)].filter(Boolean).map(held));
  const oneOwner = owners.length > 0 && !!owners[0] && owners.every(o => o === owners[0]);
  for (const el of candidates) {
    // Phenom renders steps (including Review) as clickable carousel items.
    // They jump between steps and are not the form's Next/Submit action.
    if (el.matches('li.slick-slide[role=button], [role=progressbar] [role=button]') || inChat(el) || inNews(el)) continue;
    const cookie = el.matches(cookieNamed) || inCookie(el);
    const inPageChrome = siteChrome(el);
    const inFormChrome = !!(inPageChrome && inPageChrome.closest('form'));
    if (!vis(el) || el.getAttribute('aria-hidden') === 'true' || !cookie && el.closest('nav,[role=search]')) continue;
    const barred = !cookie && !inFormChrome && !!inPageChrome && (root === document || outside.has(el));
    if (barred) {
      // Site chrome stays out, except a header that is the posting's own (it holds the page's h1) and a bottom
      // action bar, which only the final-control detector may use.
      const own = root === document && inPageChrome.tagName === 'HEADER' && !!inPageChrome.querySelector('h1');
      const bar = inPageChrome.tagName === 'FOOTER' && [...inPageChrome.querySelectorAll('a[href]')].filter(vis).length < 4;
      if (!own && !bar) continue;
      if (!own && !action.test([txt(el), el.value, el.getAttribute('aria-label')].join(' '))) continue;
      if (!own) outside.add(el);
    }
    if (['radio','checkbox','option','tab'].includes(el.getAttribute('role'))) continue;
    const shadowCtrl = el.shadowRoot ? el.shadowRoot.querySelector('button,[role=button],a[href]') : null;
    const isShadow = !!(el.tagName.includes('-') && shadowCtrl);
    const aria = (el.getAttribute('aria-label') || (el.getAttribute('aria-labelledby') || '').split(/\s+/)
      .map(id => txt(document.getElementById(id))).join(' ') || el.getAttribute('title') || shadowCtrl?.getAttribute('aria-label')
      || el.getAttribute('alt') || el.querySelector('img[alt]')?.getAttribute('alt') || el.querySelector('svg title')?.textContent || '').trim().slice(0,250);
    // The browser itself labels a submit input that has no value attribute.
    const t = ((el.innerText || (el.type === 'image' ? '' : el.value) || (isShadow ? el.textContent.trim() || txt(shadowCtrl) : '') || aria
      || (el.tagName === 'INPUT' && el.type === 'submit' ? 'Submit' : '')) + '').replace(/\s+/g, ' ').trim();
    if (!t || t.length > 250) continue;
    el.setAttribute('data-ajsb', 'b' + (++n));
      const card = el.closest('article,li,[data-job-id],[itemtype$="/JobPosting"],.job-card,.job-listing');
      const single = selector => {
        const found = card?.querySelectorAll(selector);
        return found?.length === 1 && vis(found[0]) ? txt(found[0]).slice(0,250) : '';
      };
    const automationId = (el.getAttribute('data-automation-id') || '').trim();
    const autoAttr = (el.getAttribute('data-automation') || '').trim();
    const phAttr = (el.getAttribute('data-ph-at-id') || '').trim();
    const selHint = /^(?:adventureButton|applyManually|signInButton|createAccountButton|utilityButtonSignIn)$/i.test(automationId)
      ? 'data-automation-id=' + automationId
      : autoAttr && /^[a-z0-9_.:-]{1,60}$/i.test(autoAttr) ? 'data-automation=' + autoAttr
      : phAttr && /^[a-z0-9_.:-]{1,60}$/i.test(phAttr) ? 'data-ph-at-id=' + phAttr
      : (el.id && /^[a-z0-9_.:-]{1,50}$/i.test(el.id) && !/\d{6,}/.test(el.id) ? 'id=' + el.id : '');
    out.push({i: 'b' + n, text: t, aria, href: el.getAttribute('href') || '', tag: el.tagName.toLowerCase(),
        role: el.getAttribute('role') || (isShadow ? (shadowCtrl.getAttribute('role') || shadowCtrl.tagName.toLowerCase()) : ''),
        shadow: isShadow, selector_hint: selHint,
        enclosing_link: el.parentElement?.closest('a[href]')?.getAttribute('data-ajsb') || '',
        card_title: single('[itemprop="title"],[data-job-title],.job-title') || single('h2,h3,h4'),
        card_company: single('[itemprop="hiringOrganization"],[data-company-name],.company-name,.job-company'),
        card_location: single('[itemprop="jobLocation"],[data-job-location],.job-location'),
      type: el.type || (isShadow ? (shadowCtrl.type || 'button') : ''), form: !!el.form, id:el.id || '',
      soft: softEls.has(el), outside: outside.has(el), aux: auxiliary(formOf(el)),
      form_key: formOf(el) ? [...document.forms].indexOf(formOf(el)) : -1, form_action: el.getAttribute('formaction') || '',
      form_fields: formOf(el) ? [...formOf(el).querySelectorAll(typed)].filter(vis).length : 0,
      owns_fields: !!formOf(el)?.querySelector('[data-ajs]'), beside: oneOwner && !formOf(el),
      // The one explicit type="submit" button of the form holding the fields.
      only_submit: (el.getAttribute('type') || '').toLowerCase() === 'submit' && !!formOf(el)?.querySelector('[data-ajs]')
        && [...formOf(el).elements].filter(x => (x.getAttribute('type') || '').toLowerCase() === 'submit' && vis(x)).length === 1,
      rival: !!formOf(el) && held(formOf(el)) < most && [...formOf(el).querySelectorAll(typed)].some(vis),
      data_urls: ['data-company-apply-url', 'data-offsite-apply-url', 'data-apply-url',
                  'data-external-url', 'data-redirect-url', 'data-url', 'data-href']
        .map(a => (el.getAttribute(a) || '').trim()).filter(Boolean),
      workday_entry: el.matches('a[data-automation-id="adventureButton"]'),
      phenom_entry: el.matches('a[data-ph-at-id="apply-link"][href]:not([download])'),
      smart_entry: el.matches('button[data-test="apply-button"],button[data-testid="apply-button"],a.js-oneclick[data-sr-track="apply"],#st-apply'),
      zoho_entry: el.matches('lyte-button#detail-page-applybtn > button') ? 'header'
        : el.matches('.cw-footer-action lyte-button > button.cw-aply-job-action') ? 'footer' : '',
      portal: el.matches('.jobs-apply-button,#apply-button,.apply-button,button.apply-message,.apply-now-button,[data-automation="apply-now-button"]'),
      // LinkedIn Easy Apply's own navigation attributes, independent of the UI language
      li: el.matches('[data-easy-apply-next-button],[data-live-test-easy-apply-next-button]') ? 'next'
        : el.matches('[data-easy-apply-review-button],[data-live-test-easy-apply-review-button]') ? 'review'
        : el.matches('[data-easy-apply-submit-button],[data-live-test-easy-apply-submit-button]') ? 'submit' : '',
      cookie,
      // A control that opens a menu (its real entries are inside), and an entry of the menu that was just opened.
      menu: /^(?:true|menu)$/i.test(el.getAttribute('aria-haspopup') || '') || /^dropdown$/i.test(el.getAttribute('data-toggle') || el.getAttribute('data-bs-toggle') || '')
        || el.hasAttribute('aria-expanded') && el.hasAttribute('aria-controls') && !el.getAttribute('href'),
      in_menu: !!el.closest('[data-ajs-menu=open]'),
      disabled: !!el.disabled || el.hasAttribute('disabled') || el.getAttribute('aria-disabled') === 'true' || !!(shadowCtrl && shadowCtrl.disabled)});
  }
  return out;
}
"""

SURFACE_JS = r"""() => {
""" + _SURFACE_HELPERS + r"""
  const heading = [...root.querySelectorAll('h1,h2,h3,legend,[role=heading],[role=progressbar],[aria-current=step]')]
    .filter(e => vis(e) && !inCookie(e)).map(e => txt(e) + ' ' + (e.getAttribute('aria-valuenow') || '')).join(' ').slice(0,1500);
  // Workday's application wizard is a full page with a step progress bar, not a dialog.
  const wizard = !!document.querySelector('[data-automation-id=progressBarActiveStep]');
  return {dialog:root !== document, application:application(root) || wizard,
    form:!!(root.matches?.('form') || root.querySelector('form')),
    heading, key:root.id || '', text:(root.innerText || root.body?.innerText || '').slice(0,12000)};
}
"""

# Does one tick answer for the boxes around this one? Only when they share a name or their group says "at least one".
# Boxes that merely stand in one fieldset (terms, privacy) are each required on their own.
ONE_OF_JS = r"""
  const oneOfMany = box => {
    if (box.name && [...(box.form || document).querySelectorAll('input[type=checkbox]')].filter(x => x.name === box.name).length > 1) return true;
    const g = box.closest('fieldset,[role=group]');
    if (!g || g.querySelectorAll('input[type=checkbox]').length < 2) return false;
    const by = (g.getAttribute('aria-labelledby') || '').split(/\s+/).map(i => document.getElementById(i)?.textContent || '');
    const notes = [...g.querySelectorAll('legend,p,small,h3,h4,[class*=hint i],[class*=help i],[class*=description i]')]
      .filter(x => !x.querySelector('input') && !x.closest('label')).map(x => x.textContent);
    return /at least one|one or more|all that appl|any that appl|select any|choose any|mindestens|au moins|al menos|pelo menos|almeno|minstens/i
      .test([g.getAttribute('aria-label') || '', ...by, ...notes].join(' '));
  };
"""

FIELD_ERRORS_JS = r"""() => {
""" + _SURFACE_HELPERS + ONE_OF_JS + r"""
  const cbGroup = e => {
    if (e.type !== 'checkbox') return null;
    const g = e.closest('fieldset,[role=group]');
    if (g) {
      const boxes = [...g.querySelectorAll('input[type=checkbox]')].filter(x => !x.disabled);
      if (boxes.length > 1) {
        const ab = (g.getAttribute('aria-labelledby') || '').split(/\s+/).map(id => txt(document.getElementById(id))).filter(Boolean).join(' ');
        const q = (txt(g.querySelector('legend')) || g.getAttribute('aria-label') || ab || txt(g.querySelector('label:not(:has(input)),[class*=question],[class*=label],h3,h4,p')) || 'this question').slice(0, 140);
        return {boxes, q};
      }
    }
    if (e.name) {
      const boxes = [...root.querySelectorAll('input[type=checkbox]')].filter(x => x.name === e.name && !x.disabled);
      if (boxes.length > 1) {
        let q = 'this question';
        for (let w = e.closest('div,li,p'), i = 0; i < 4 && w && w !== root && w !== document.body; i++, w = w.parentElement) {
          if ([...w.querySelectorAll('input,select,textarea')].some(x => x.type !== 'hidden' && x.name !== e.name)) break;
          const l = w.querySelector('legend,label:not(:has(input)),[class*=question],[class*=label],h3,h4,p');
          if (l && !l.contains(e) && txt(l)) { q = txt(l).slice(0, 140); break; }
        }
        return {boxes, q};
      }
    }
    return null;
  };
  return [...root.querySelectorAll('input,select,textarea,[aria-invalid=true]')]
    .filter(e => !e.disabled && !unrelated(e) && (vis(e) || e.type === 'file' && e.hasAttribute('data-ajs'))
      && (e.getAttribute('aria-invalid') === 'true' || e.validity?.valid === false))
    .map(e => {
      // Required checkbox group ("at least one"): once any box in the group is checked, unchecked siblings'
      // valueMissing is satisfied; when none is checked, report the group once instead of each box's message.
      const grp = e.validity?.valueMissing && e.getAttribute('aria-invalid') !== 'true' && e.type === 'checkbox' && oneOfMany(e) ? cbGroup(e) : null;
      if (grp) {
        if (grp.boxes.some(x => x.checked)) return '';
        return ('select at least one option for ' + grp.q).slice(0,180);
      }
      const ab = (e.getAttribute('aria-labelledby') || '').split(/\s+/)
        .map(id => { const node = document.getElementById(id); return node ? txt(node) : ''; }).filter(Boolean).join(' ');
      const wrap = e.closest('fieldset,[class*=form-group],[class*=formField],[data-automation-id*=formField],[class*=field-entry],[class*=fieldWrapper],[class*=field-wrapper]');
      const soleCtrl = wrap && wrap.querySelectorAll('input:not([type=hidden]),select,textarea').length === 1;
      const wrapLblNode = soleCtrl ? wrap.querySelector('legend,label:not(:has(input)):not(:has(select)):not(:has(textarea))') : null;
      const wrapLbl = wrapLblNode ? txt(wrapLblNode) : '';
      const fieldName = (e.labels?.[0]?.innerText || e.getAttribute('aria-label') || ab || wrapLbl || e.name || e.id || 'field').replace(/\s+/g, ' ').trim();
      return (fieldName + ': ' + (e.validationMessage || 'invalid value')).slice(0,180); })
    .filter(Boolean)
    .filter((m, i, a) => a.indexOf(m) === i).slice(0,5);
}
"""

# B45: a resume the site is still reading ("Analyzing resume..." on Lever, live job 868), looked for ONLY inside the
# resume upload box: the largest box around a resume file input that holds no other visible control (up to 6
# levels), or the box the bot tagged at a verified resume upload (data-ajs-resumebox; the input may be swapped out).
# Returns the short status line, 'busy' for aria-busy inside that box, or ''. "Uploading 100%" is finished.
UPLOAD_BUSY_JS = r"""() => {
  const vis = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const txt = e => (e.innerText || e.textContent || '').replace(/\s+/g, ' ').trim();
  const rx = /^(?:analy[sz]ing|uploading|parsing|processing|reading|scanning)\b[^.!?…]{0,40}?(?:\.{3}|…|(?<!\d)(\d{1,3})\s*%)$/i;
  const resumeInput = f => /resume|résumé|\bcv\b|curriculum/i.test([f.id, f.name, f.getAttribute('aria-label'),
    ...[...(f.labels || [])].map(txt)].join(' '));
  const boxes = [...document.querySelectorAll('[data-ajs-resumebox],[data-ajs-ctrlbox]')];
  for (const f of document.querySelectorAll('input[type=file]')) {
    if (!resumeInput(f)) continue;
    let box = null;
    for (let w = f.parentElement, i = 0; i < 6 && w && w !== document.body && w.tagName !== 'FORM'; i++, w = w.parentElement) {
      if ([...w.querySelectorAll('input,select,textarea')].filter(x => x !== f && x.type !== 'hidden' && vis(x)).length) break;
      box = w;
    }
    if (box) boxes.push(box);
  }
  for (const box of boxes) {
    for (const e of [box, ...box.querySelectorAll('*')]) {
      if (e.children.length > 3 || !vis(e)) continue;
      const t = txt(e), m = t.length <= 60 && rx.exec(t);
      if (m && !(m[1] && Number(m[1]) >= 100)) return t;
      // "Uploading", "Upload in progress", "Uploading resume.pdf": the same status without dots.
      if (t.length <= 80 && /^(?:(?:uploading|parsing|processing|analy[sz]ing|scanning)(?: (?:your |the )?(?:file|resume|cv|document)| \S+\.(?:pdf|docx?))?|upload in progress|please wait)$/i.test(t)) return t;
    }
    if ((box.getAttribute('aria-busy') === 'true' && vis(box)) || [...box.querySelectorAll('[aria-busy=true],[role=progressbar]:not([aria-valuenow])')].some(vis))
      return 'busy';
  }
  return '';
}
"""

# LinkedIn's current resume page uses native radios with filename aria-labels
# and an upload button which may create its file input only when clicked.
LINKEDIN_RESUME_JS = r"""() => {
""" + _SURFACE_HELPERS + r"""
  document.querySelectorAll('[data-ajs-li-resume]').forEach(e => e.removeAttribute('data-ajs-li-resume'));
  if (!application(root)) return null;
  const uploads = [...root.querySelectorAll('button,label,[role=button]')].filter(e =>
    vis(e) && /^(?:upload (?:a |your |new )?(?:resume|résumé|cv)|(?:télécharger|importer) (?:un |votre )?cv)$/i.test(
      (e.getAttribute('aria-label') || txt(e)).trim()));
  const radios = [...root.querySelectorAll('input[type=radio],[role=radio]')].filter(e =>
    !e.disabled && !e.closest('[hidden],[aria-hidden=true],[inert]') &&
    (vis(e) || vis(e.parentElement) || [...(e.labels || [])].some(vis)));
  const filename = e => {
    const named = (e.getAttribute('aria-labelledby') || '').split(/\s+/)
      .map(id => document.getElementById(id)).filter(n => n && root.contains(n)).map(txt);
    const labels = [e.getAttribute('aria-label'), ...named, txt(e.closest('label') || e.labels?.[0]),
      e.parentElement?.getAttribute('aria-label'), e.getAttribute('title'), txt(e)];
    for (const label of labels) {
      const name = (label || '').trim().replace(/^(?:select|choose) (?:resume |cv )?/i, '')
        .match(/^(.{1,200}?\.(?:pdf|docx?))(?:$|(?:,|\s+[·|–—-])\s+.*$)/i)?.[1];
      if (name && !/[\\/]/.test(name)) return name;
    }
    return '';
  };
  // Many saved cards are called resume.pdf. Show only a date from the same
  // card to help the owner distinguish them. Never include a download URL.
  const savedDate = e => {
    for (let p=e.parentElement; p && p!==root; p=p.parentElement) {
      if (p.querySelectorAll('input[type=radio],[role=radio]').length !== 1) break;
      const date = txt(p).match(/\b(?:\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}-\d{2}-\d{2})\b/);
      if (date) return date[0];
    }
    return '';
  };
  const groups = new Set(radios.filter(e => /\.(pdf|docx?)$/i.test(filename(e))).map(e => e.name || e.closest('[role=radiogroup]') || e));
  const files = [...root.querySelectorAll('input[type=file]')].filter(e =>
    !e.disabled && !e.parentElement?.closest('[hidden],[aria-hidden=true],[inert]') &&
    /resume|résumé|\bcv\b|curriculum/i.test([e.id,e.name,e.getAttribute('aria-label'),...([...e.labels || []].map(txt))].join(' ')));
  if (!uploads.length && !groups.size && !files.length) return null;
  const cards = radios.filter(e => groups.has(e.name || e.closest('[role=radiogroup]') || e));
  const mark = (e, i) => {e.setAttribute('data-ajs-li-resume', i); return i;};
  return {
    cards: cards.map((e,i) => ({tag:mark(e,'r'+i), name:filename(e), date:savedDate(e), id:e.id || '',
      value:e.getAttribute('data-document-id') || e.getAttribute('data-value') ||
        (e.getAttribute('value') === 'on' ? '' : e.getAttribute('value')) || '',
      label:!vis(e) && [...(e.labels || [])].some(vis) ? mark([...e.labels].find(vis),'l'+i) : '',
      selected:!!e.checked || e.getAttribute('aria-checked')==='true'})),
    uploads:uploads.map((e,i)=>mark(e,'b'+i)),
    files:files.map((e,i)=>mark(e,'f'+i))
  };
}
"""

# Visible LinkedIn alerts: the upload toast ("Failed to upload resume. Please try again.", a [role=alert] inside the
# Easy Apply <dialog>) and inline step errors. Any language: callers compare against the alerts seen before.
LINKEDIN_ALERTS_JS = r"""() => {
""" + _SURFACE_HELPERS + r"""
  return [...document.querySelectorAll('[role=alert],.artdeco-inline-feedback--error,[data-test-form-element-error-messages]')]
    .filter(vis).map(txt).filter(Boolean).map(t => t.slice(0, 200)).slice(0, 5);
}
"""

# Defense-in-depth pre-submit audit: catch any visible required radio group or required checkbox
# still unanswered on the active form (even if a custom wrapper hid it from COLLECT_JS or an adapter).
UNANSWERED_REQUIRED_JS = r"""() => {
""" + _SURFACE_HELPERS + ONE_OF_JS + r"""
  const missing = [];
  const seen = new Set();
  const add = (label) => {
    const clean = (label || '').replace(/\s+/g, ' ').trim().slice(0, 140);
    if (clean && !missing.includes(clean)) missing.push(clean);
  };
  const labelForGroup = (g, el) => {
    if (g) {
      const lg = g.querySelector('legend'); if (lg && txt(lg)) return txt(lg);
      const al = g.getAttribute('aria-label'); if (al && al.trim()) return al.trim();
      const ab = g.getAttribute('aria-labelledby');
      if (ab) {
        const parts = ab.split(/\s+/).map(id => { const n = document.getElementById(id); return n ? txt(n) : ''; }).filter(Boolean);
        if (parts.length) return parts.join(' ').trim();
      }
      if (g.id) {
        const gl = document.querySelector('label[for="' + CSS.escape(g.id) + '"]');
        if (gl && txt(gl)) return txt(gl);
      }
    }
    const base = g || el;
    let w = base ? base.parentElement : null;
    for (let i = 0; i < 4 && w && w !== root && w !== document.body; i++, w = w.parentElement) {
      for (const q of w.querySelectorAll('legend,label:not(:has(input)),[class*=question],h3,h4,p')) {
        if (base && q.contains(base)) continue;
        if (g && g.contains(q)) continue;
        if (q.closest('[class*=radio-module_selector],[class*=selector-label],[class*=option-label],[role=option]')) continue;
        const forId = q.tagName === 'LABEL' ? q.getAttribute('for') : '';
        if (forId) {
          const target = document.getElementById(forId);
          if (target && ['radio', 'checkbox'].includes((target.type || '').toLowerCase())) continue;
        }
        const t = txt(q);
        if (t) return t;
      }
    }
    return (el && (el.getAttribute('aria-label') || el.name || el.id)) || 'required choice';
  };
  const byKey = new Map();
  for (const r of queryDeep(root, 'input[type=radio]')) {
    if (r.disabled || unrelated(r) || r.closest('[hidden],[aria-hidden=true],[inert]')) continue;
    const g = r.closest('fieldset,[role=radiogroup],[role=group]');
    const k = r.name ? ('n:' + r.name) : g ? g : r;
    if (!byKey.has(k)) byKey.set(k, {g, items: []});
    byKey.get(k).items.push(r);
  }
  for (const {g, items} of byKey.values()) {
    const anyVis = items.some(shown);
    if (!anyVis) continue;
    const isReq = items.some(r => r.required || r.getAttribute('aria-required') === 'true')
      || g?.getAttribute('aria-required') === 'true';
    if (!isReq) continue;
    if (items.some(r => r.checked || r.getAttribute('aria-checked') === 'true')) continue;
    add(labelForGroup(g, items[0]));
  }
  for (const g of queryDeep(root, '[role=radiogroup]')) {
    if (!vis(g) || unrelated(g) || g.querySelector('input[type=radio]')) continue;
    const radios = [...g.querySelectorAll('[role=radio]')].filter(r => vis(r) && r.getAttribute('aria-disabled') !== 'true');
    if (!radios.length) continue;
    const isReq = g.getAttribute('aria-required') === 'true' || radios.some(r => r.getAttribute('aria-required') === 'true');
    if (!isReq) continue;
    if (radios.some(r => r.getAttribute('aria-checked') === 'true')) continue;
    add(labelForGroup(g, radios[0]));
  }
  for (const c of queryDeep(root, 'input[type=checkbox]')) {
    if (c.disabled || unrelated(c) || c.closest('[hidden],[aria-hidden=true],[inert]')) continue;
    if (!shown(c)) continue;
    const isReq = c.required || c.getAttribute('aria-required') === 'true';
    if (!isReq || c.checked || c.getAttribute('data-ajs-answered') === 'no') continue;
    const g = c.closest('fieldset,[role=group]');
    const siblings = g ? [...g.querySelectorAll('input[type=checkbox]')].filter(x => !x.disabled) : [];
    const sameName = c.name ? [...root.querySelectorAll('input[type=checkbox]')].filter(x => x.name === c.name && !x.disabled) : [];
    const shared = oneOfMany(c);
    if (shared && siblings.length > 1 && siblings.some(x => x.checked)) continue;
    if (sameName.length > 1 && sameName.some(x => x.checked)) continue;
    const key = !shared ? c : siblings.length > 1 ? g : sameName.length > 1 ? c.name : c;
    if (seen.has(key)) continue;
    seen.add(key);
    add(shared && (siblings.length > 1 || sameName.length > 1) ? labelForGroup(g, c)
        : (c.labels?.[0]?.innerText || c.getAttribute('aria-label') || c.name || 'required checkbox'));
  }
  return missing.slice(0, 6);
}"""
