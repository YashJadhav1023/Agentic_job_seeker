"""Page-side scripts of the career-page form filler (career_apply.py): read form controls, blockers and buttons."""
from __future__ import annotations


# Use the same application root for fields, navigation and validation. Prefer the
# actual application dialog over unrelated cookie, sign-in or messaging popups.
_SURFACE_HELPERS = r"""
  const vis = el => {
    if (!el || el.closest('[hidden],[aria-hidden=true],[inert]')) return false;
    if (!(el.offsetWidth || el.offsetHeight || el.getClientRects().length)) return false;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none' || parseFloat(cs.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2 || r.right < 0 || r.left > window.innerWidth + 50) return false;   // off-screen honeypot
    return true;
  };
  const txt = n => ((n && (n.innerText || n.textContent)) || '').replace(/\s+/g, ' ').trim();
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
  const labelInRoot = el => {
    const rn = el.getRootNode && el.getRootNode();
    if (el.id && rn && rn.querySelector) {
      try { const l = rn.querySelector('label[for="' + CSS.escape(el.id) + '"]'); if (l) return txt(l); } catch (_) {}
    }
    return '';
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
  const inChat = e => !!e.closest('#PhenomChatbotWidgetWindow,.chatbot-widget-window');
  const unrelated = e => inCookie(e) || inChat(e);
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

# ---------------------------------------------------------------- page-side scripts
COLLECT_JS = r"""() => {
""" + _SURFACE_HELPERS + r"""
  queryDeep(document, '[data-ajs]').forEach(e => e.removeAttribute('data-ajs'));   // tags from an earlier step would collide
  const out = [], seenGroup = new Set();
  let n = 0;
  // Only a group that holds this one file input and no other VISIBLE input/select/textarea names it (a hidden or
  // collapsed "enter manually" box does not count).
  const shown = x => x.type !== 'hidden' && x.getClientRects().length > 0 && getComputedStyle(x).visibility !== 'hidden';
  const fileGroup = el => { const g = el.closest('[role=group][aria-labelledby]');
    return g && g.querySelectorAll('input[type=file]').length === 1
      && ![...g.querySelectorAll('input,select,textarea')].some(x => x.type !== 'file' && shown(x)) ? g : null; };
  const labelOf = el => {
    const p = [];
    // Zoho nests an input several custom elements below its row label.
    // A section can also be a row; never borrow another control's label.
    const row = el.closest('form .crc-form-row');
    if (row && (el.matches('[name^="rec-form_"],lyte-autocomplete input,input[type=file],rec-captcha-component input'))
        && !row.querySelector('.crc-form-row')
        && ![...row.querySelectorAll('input,textarea,select')].some(x => x !== el && x.type !== 'hidden' && shown(x))) {
      const label = row.querySelector(':scope > label.crm-from-label');
      if (label) p.push(txt(label));
    }
    if (el.id) { const l = document.querySelector('label[for="' + CSS.escape(el.id) + '"]'); if (l) p.push(txt(l)); }
    const shadowLab = labelInRoot(el); if (shadowLab) p.push(shadowLab);
    const w = el.closest('label'); if (w) p.push(txt(w));
    const ab = el.getAttribute('aria-labelledby');
    if (ab) ab.split(/\s+/).forEach(id => { const x = document.getElementById(id); if (x) p.push(txt(x)); });
    p.push(el.getAttribute('aria-label') || '', el.placeholder || '', el.getAttribute('title') || '');
    if (!p.join('').trim()) {
      // Lever puts the label box beside the field box, one or two wrappers up. Go on only while the box holds
      // this control alone, so a field never borrows another field's label.
      let w = el.closest('div,li,p,fieldset');
      for (let i = 0; i < 3 && w && w !== root && w !== document.body; i++, w = w.parentElement) {
        if ([...w.querySelectorAll('input,select,textarea')].filter(x => x.type !== 'hidden').length !== 1) break;
        const q = w.querySelector('label,legend,[class*=label],[class*=question]');
        if (q && !q.contains(el) && txt(q)) { p.push(txt(q)); break; }
      }
    }
    if (!p.join('').trim() && (el.type === 'checkbox' || el.type === 'radio')) {
      // B50 (Keka, live 26 Dec 2026): the consent text is a sibling <span>, not a <label>. Take the text of the
      // nearest box that holds this control alone, so the box never borrows another field's label.
      let w = el.parentElement;
      for (let i = 0; i < 3 && w && w !== root && w !== document.body; i++, w = w.parentElement) {
        if ([...w.querySelectorAll('input,select,textarea')].filter(x => x.type !== 'hidden').length !== 1) break;
        const t = txt(w);
        if (t && t.length <= 400) { p.push(t); break; }
      }
    }
    // Greenhouse job boards (live, 25 Dec 2026): the hidden input's own label says "Attach"; the field name sits on the
    // role=group wrapper's aria-labelledby. Use it only when that group holds this one file input.
    const fg = el.type === 'file' ? fileGroup(el) : null;
    if (fg) p.unshift(...(fg.getAttribute('aria-labelledby') || '').split(/\s+/)
      .map(id => txt(document.getElementById(id))).filter(Boolean));   // document order of the ids
    if (el.type === 'file' && !/resume|résumé|curriculum|\bcv\b|cover[ _-]?letter|passport|identity|certificate|transcript|photograph|photo|portfolio/i.test(p.join(' '))) {
      // Custom upload widgets often put "Curriculum" in a sibling heading or
      // text node instead of a real label. Inspect only the nearby widget.
      // Hidden inputs of the widget (tokens, file ids) are not other fields; a second file input always is.
      let w = el.parentElement;
      for (let i = 0; i < 5 && w && w !== root && w !== document.body; i++, w = w.parentElement) {
        const t = txt(w);
        if ([...w.querySelectorAll('input,select,textarea')].some(x => x !== el && (x.type === 'file' || shown(x))) || t.length > 250) break;
        if (/resume|résumé|curriculum|\bcv\b|cover[ _-]?letter|passport|identity|certificate|transcript|photograph|photo|portfolio/i.test(t)) { p.push(t); break; }
      }
    }
    // Same text twice ("Q*" from the label, "Q" from aria-label) is one part: compare without a trailing * or :.
    const seenP = new Set();
    return p.filter(x => { const k = x.toLowerCase().replace(/[\s*:\u2731]+$/, '').replace(/\s+/g, ' ').trim();
      if (!k || seenP.has(k)) return false; seenP.add(k); return true; }).join(' | ').slice(0, 300);
  };
  // Ashby marks a required question with a CSS ::after asterisk or a "required" class on its label, not in the text.
  const isReqEl = l => {
    if (!l || !l.matches('label,legend,[class*=label],[class*=question-title]')) return false;
    const c = typeof l.className === 'string' ? l.className : '';
    if (/(?:^|[\s_-])required(?:$|[\s_-])/i.test(c) && !/optional|not[-_\s]*required|unrequired/i.test(c)) return !/optional/i.test(txt(l));
    return ['::after', '::before'].some(p => { const v = getComputedStyle(l, p).content;
      return !!v && v !== 'none' && v !== 'normal' && /[*\u2731]/.test(v); }) && !/optional/i.test(txt(l));
  };
  const reqLabel = el => {
    const ls = [];
    if (el.id) { const l = document.querySelector('label[for="' + CSS.escape(el.id) + '"]'); if (l) ls.push(l); }
    (el.getAttribute('aria-labelledby') || '').split(/\s+/).forEach(id => { const x = document.getElementById(id); if (x) ls.push(x); });
    const g = el.closest('fieldset,[role=radiogroup],[role=group]');
    if (g) {
      if (g.querySelector('legend')) ls.push(g.querySelector('legend'));
      if (g.id) { const gl = document.querySelector('label[for="' + CSS.escape(g.id) + '"]'); if (gl) ls.push(gl); }
    }
    const fe = el.closest('[class*=fieldEntry],[class*=field-entry]');
    if (fe) ls.push(...fe.querySelectorAll(':scope > label,:scope > legend,:scope > [class*=question-title]'));
    return ls.some(isReqEl);
  };
  const isOptionLabel = (node, container) => {
    if (!node) return true;
    if (node.closest('[class*=radio-module_selector],[class*=selector-label],[class*=option-label],[role=option]')) return true;
    const forId = node.tagName === 'LABEL' ? node.getAttribute('for') : '';
    if (forId) {
      const target = document.getElementById(forId);
      if (target && ['radio', 'checkbox'].includes((target.type || '').toLowerCase()) && (!container || container.contains(target))) return true;
    }
    return false;
  };
  const promptIn = (box, el, skipBox) => {
    if (!box) return '';
    for (const q of box.querySelectorAll('legend,label:not(:has(input)),[class*=question],[class*=label],h3,h4,p')) {
      if (el && q.contains(el)) continue;
      if (skipBox && skipBox.contains(q)) continue;
      if (isOptionLabel(q, box)) continue;
      const t = txt(q);
      if (t) return t;
    }
    return '';
  };
  const groupQuestion = el => {
    const g = el.closest('fieldset,[role=radiogroup],[role=group]');
    if (g) {
      const lg = g.querySelector('legend'); if (lg && txt(lg)) return txt(lg);
      const a = g.getAttribute('aria-label'); if (a && a.trim()) return a.trim();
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
    const own = el.name || el.id;
    let w = (g && g.parentElement) || el.closest('div,li');
    for (let i = 0; i < 3 && w && w !== root && w !== document.body; i++, w = w.parentElement) {
      if (own && [...w.querySelectorAll('input,select,textarea')].some(x => x.type !== 'hidden' && (x.name || x.id) !== own)) break;
      const t = promptIn(w, el, g);
      if (t) return t;
    }
    // Lever cards put the question text one or two boxes higher. Go on only while the box holds this question alone,
    // so a group never borrows another field's label.
    for (let i = 0; own && i < 3 && w && w !== document.body; i++, w = w.parentElement) {
      if ([...w.querySelectorAll('input,select,textarea')].some(x => x.type !== 'hidden' && (x.name || x.id) !== own)) break;
      const t = promptIn(w, el, g);
      if (t) return t;
    }
    return '';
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
  const uploadRx = /\b(?:upload|attach|browse|choose|select|add|drag|drop|hochladen|auswählen|datei|parcourir|joindre|adjuntar|subir)\b/i;
  const says = b => { const t = txt(b) || b.getAttribute('aria-label') || ''; return t.length < 200 && uploadRx.test(t); };
  const uploadBox = el => {
    for (let w = el.parentElement, i = 0; i < 5 && w && w !== root && w !== document.body && w.tagName !== 'FORM'; i++, w = w.parentElement) {
      if (w.querySelectorAll('input[type=file]').length !== 1 || [...w.querySelectorAll('input,select,textarea')].some(x => x !== el && shown(x))) return null;
      if (vis(w) && [w, ...w.querySelectorAll('button,[role=button],label,a,[class*=drop i],[class*=upload i]')].some(b => vis(b) && says(b))) return w;
    }
    return null;
  };
  const unnamedRadioGroups = new Map();
  for (const el of queryDeep(root, 'input,textarea,select')) {
    if (el.closest('nav,[role=search],[role=banner]') || (root === document && el.closest('header,footer'))) continue;
    if (el.closest('[data-ajs-skip]') || unrelated(el)) continue;
    // Zoho exposes both a parser and the actual resume attachment. Only attach
    // to the latter so autofill cannot overwrite reviewed answers.
    if (el.matches('input[type=file][name="rec-easyresume_file"]')
        && [...root.querySelectorAll('.crc-form-row input[type=file][name^="rec-form_"]')]
          .some(file => !file.disabled && /^(?:resume|résumé|cv)\b/i.test(labelOf(file)))) continue;
    if (el.matches('.ashby-application-form-autofill-input-root input[type=file]')
        && root.querySelector('input[type=file]#_systemfield_resume')) continue;
    if (el.closest('rec-skills-component') && el.placeholder === 'Search and add skills') continue;
    if (isAlertForm(el.closest('form'))) continue;
    const type = (el.type || 'text').toLowerCase();
    if (['hidden','submit','button','image','reset','search'].includes(type) || el.disabled) continue;
    const visible = vis(el);
    const labelledControl = ['radio','checkbox'].includes(type) && [...(el.labels || [])].some(vis);
    const fileLabel = type === 'file' ? labelOf(el) : '';
    const fileHint = /resume|résumé|curriculum|\bcv\b|cover[ _-]?letter|attachment|upload/i.test([fileLabel,el.name,el.id].join(' ').replace(/([a-z])([A-Z])/g,'$1 $2').replace(/_/g,' '));
    const inUploadBox = type === 'file' && !visible && !!uploadBox(el);
    const labelledFile = type === 'file' && (fileHint && (vis(el.parentElement) || [...(el.labels || [])].some(vis)) || inUploadBox);
    if (!visible && !labelledFile && !labelledControl) continue;   // hidden text inputs and unlabelled file inputs are honeypots
    if (!inUploadBox && el.parentElement?.closest('[hidden],[aria-hidden=true],[inert]')) continue;
    if (type !== 'file' && (el.closest('[hidden],[aria-hidden=true],[inert]') || el.tabIndex === -1 && type !== 'radio' && type !== 'checkbox')) continue;
    // Per HTML spec, readonly only applies to text-editing inputs; UI kits (e.g. Eightfold)
    // put readonly="" on radio/checkbox/file/select controls that are still interactive.
    if (el.readOnly && el.tagName !== 'SELECT' && !['radio','checkbox','file'].includes(type)) continue;
    const d = {tag: el.tagName.toLowerCase(), type, name: el.name || '', id: el.id || '', required: false, value: el.value || '',
               checked: !!el.checked, maxlength: el.maxLength > 0 ? el.maxLength : 0, role: el.getAttribute('role') || '',
               autocomplete: el.getAttribute('autocomplete') || '', options: [], label: ''};
    if (type === 'radio') {
      const group = el.closest('fieldset,[role=radiogroup],[role=group]');
      let key = el.name || '';
      let radios;
      if (key) {
        if (seenGroup.has(key)) continue;
        seenGroup.add(key);
        radios = [...root.querySelectorAll('input[type=radio]')].filter(r => (r.name || '') === key && !r.disabled);
      } else if (group) {
        if (unnamedRadioGroups.has(group)) continue;
        unnamedRadioGroups.set(group, true);
        radios = [...group.querySelectorAll('input[type=radio]')].filter(r => !r.name && !r.disabled);
      } else {
        radios = [el];
      }
      const optText = r => {
        const t = txt(r.closest('label') || (r.id ? document.querySelector('label[for="' + CSS.escape(r.id) + '"]') : null) || r.parentElement);
        if (t) return t;
        // LinkedIn 2026: an empty <label> and the option text in a sibling box; use the nearest box holding only this radio
        for (let w = r.parentElement, i = 0; i < 4 && w && w !== document.body; i++, w = w.parentElement) {
          if (w.querySelectorAll('input,select,textarea').length !== 1) break;
          const x = txt(w); if (x) return x;
        }
        const aria = (r.getAttribute('aria-label') || '').split(',')[0].trim();
        return aria || r.value;
      };
      d.options = radios.map(r => { r.setAttribute('data-ajs', 'o' + (++n)); return {i: r.getAttribute('data-ajs'), text: optText(r), value: r.value, checked: r.checked}; });
      d.label = groupQuestion(el);
      d.required = radios.some(r => r.required || r.getAttribute('aria-required') === 'true')
          || group?.getAttribute('aria-required') === 'true' || /[*\u2731]|required/i.test(d.label) || reqLabel(el);
      d.checked = radios.some(r => r.checked);
      d.linkedin_resume = radios.some(r => r.hasAttribute('data-ajs-li-resume'));
      d.i = d.options.length ? d.options[0].i : null;
      d.kind = 'radio';
    } else {
      el.setAttribute('data-ajs', 'e' + (++n)); d.i = el.getAttribute('data-ajs');
      d.label = type === 'checkbox' ? (labelOf(el) || groupQuestion(el)) : type === 'file' ? fileLabel : labelOf(el);
      d.placeholder = (el.getAttribute('placeholder') || '').trim();
      // A checkbox that is one option of a "select all that apply" group: remember the group's prompt so the app can
      // show ONE multi-select question instead of separate Yes/No cards. Single boxes (e.g. consent) stay standalone.
      if (type === 'checkbox') {
        const cg = el.closest('fieldset,[role=group]');
        const sameName = el.name ? [...root.querySelectorAll('input[type=checkbox]')].filter(x => x.name === el.name && !x.disabled && (vis(x) || [...(x.labels || [])].some(vis))) : [];
        const inFieldsetGroup = cg && cg.querySelectorAll('input[type=checkbox]').length > 1;
        if (inFieldsetGroup || sameName.length > 1) {
          const gq = groupQuestion(el);
          // Phenom wraps notification opt-ins and a separate data agreement
          // in one fieldset headed "You are applying for - <role>".
          if (gq && gq !== d.label && !/^you are applying for\b/i.test(gq)) {
            d.group = gq;
            d.group_key = el.name || gq;
          }
        }
      }
      d.captcha_answered = el.hasAttribute('data-ajs-captcha-answered');
      d.required = el.required || el.getAttribute('aria-required') === 'true' || ((/[*\u2731]/.test(d.label) || reqLabel(el)) && !/optional/i.test(d.label));
      d.kind = el.tagName === 'SELECT' ? 'select' : el.tagName === 'TEXTAREA' ? 'textarea' : type === 'file' ? 'file' : type === 'checkbox' ? 'checkbox' : 'text';
      // Multi-value skill/tag chip input (e.g. Keka #skills-container with #skillCheck onclick="addNewSkill()").
      if (d.kind === 'text') {
        const singleInputBox = el => {
          let best = el.parentElement;
          for (let w = el.parentElement; w && w !== root && w !== document.body; w = w.parentElement) {
            const inputs = [...w.querySelectorAll('input[type=text],input:not([type]),input[type=email],input[type=tel],textarea,select')].filter(x => !x.disabled && x.type !== 'hidden');
            if (inputs.length > 1) break;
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
      if (el.tagName === 'SELECT') d.options = [...el.options].map(o => ({text: txt(o), value: o.value, placeholder: !o.value || /^(select|choose|please|--|—)/i.test(txt(o))}));
      if (type === 'file') { d.accept = el.accept || ''; d.uploaded = !!el.files?.length; d.linkedin_resume = el.hasAttribute('data-ajs-li-resume');
        d.resume_done = el.hasAttribute('data-ajs-resume-done');
        if (fileGroup(el)?.getAttribute('aria-required') === 'true') d.required = true; }
    }
    out.push(d);
  }
  for (const group of root.querySelectorAll('[role=radiogroup]')) {
    if (!vis(group) || group.querySelector('input[type=radio]') || group.closest('[data-ajs-skip]') || unrelated(group)) continue;
    const radios = [...group.querySelectorAll('[role=radio]')].filter(r => vis(r) && r.getAttribute('aria-disabled') !== 'true');
    if (!radios.length) continue;
    const label = group.getAttribute('aria-label') || (group.getAttribute('aria-labelledby') || '').split(/\s+/)
      .map(id => txt(document.getElementById(id))).join(' ').trim() || txt(group.querySelector('legend,label,h3,h4'));
    const options = radios.map(r => { r.setAttribute('data-ajs', 'o' + (++n)); return {i: r.getAttribute('data-ajs'),
      text: txt(r) || r.getAttribute('aria-label') || '', value: r.getAttribute('data-value') || txt(r),
      checked: r.getAttribute('aria-checked') === 'true'}; });
    out.push({kind:'radio', type:'radio', label, options, i:options[0].i, checked:options.some(o => o.checked),
      required:group.getAttribute('aria-required') === 'true' || /[*\u2731]|required/i.test(label), value:'', name:group.id || '',
      linkedin_resume:radios.some(r => r.hasAttribute('data-ajs-li-resume'))});
  }
  for (const el of root.querySelectorAll('[role=checkbox]')) {
    if (!vis(el) || el.tagName === 'INPUT' || el.querySelector('input') || el.getAttribute('aria-disabled') === 'true'
        || el.closest('[data-ajs-skip]') || unrelated(el)) continue;
    el.setAttribute('data-ajs', 'e' + (++n));
    const label = labelOf(el) || txt(el);
    const cd = {kind:'checkbox', type:'checkbox', i:el.getAttribute('data-ajs'), label, name:el.id || '',
      checked:el.getAttribute('aria-checked') === 'true', required:el.getAttribute('aria-required') === 'true' || /[*\u2731]/.test(label),
      options:[], value:''};
    const cg = el.closest('fieldset,[role=group]');
    if (cg && cg.querySelectorAll('input[type=checkbox],[role=checkbox]').length > 1) {
      const gq = groupQuestion(el);
      if (gq && gq !== label && !/^you are applying for\b/i.test(gq)) { cd.group = gq; cd.group_key = gq; }
    }
    out.push(cd);
  }
  // Google Forms dropdowns: a div[role=listbox] that is not an ATS combobox menu (those are referenced by aria-controls).
  const cleanTxt = e => (e.textContent || '').replace(/\s+/g, ' ').trim();
  for (const el of root.querySelectorAll('[role=listbox]')) {
    if (!vis(el) || el.tagName === 'SELECT' || el.querySelector('input,select,textarea') || el.closest('[data-ajs-skip]') || el.getAttribute('aria-disabled') === 'true' || unrelated(el)) continue;
    if (el.id && document.querySelector('[aria-controls~="' + CSS.escape(el.id) + '"],[aria-owns~="' + CSS.escape(el.id) + '"]')) continue;
    const opts = [...el.querySelectorAll('[role=option]')];
    if (!opts.length) continue;
    el.setAttribute('data-ajs', 'e' + (++n));
    const label = labelOf(el);
    const chosen = opts.find(o => o.getAttribute('aria-selected') === 'true');
    out.push({kind:'select', type:'select', tag:'div', role:'listbox', i:el.getAttribute('data-ajs'), label, name:el.id || '', id:el.id || '',
      required: el.getAttribute('aria-required') === 'true' || (/[*\u2731]/.test(label) && !/optional/i.test(label)) || reqLabel(el),
      value: chosen ? (chosen.getAttribute('data-value') ?? cleanTxt(chosen)) : '', checked:false, maxlength:0, autocomplete:'',
      options: opts.map(o => { const text = cleanTxt(o), value = o.getAttribute('data-value') ?? text;
        return {text, value, placeholder: value === '' || /^(select|choose|please|--|—)/i.test(text)}; })});
  }
  for (const el of queryDeep(root, '[contenteditable="true"],[role="textbox"]')) {
    if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.closest('[data-ajs-skip]') || unrelated(el)) continue;
    if (!vis(el) || el.closest('nav,[role=search],[role=banner]') || (root === document && el.closest('header,footer'))) continue;
    if (el.getAttribute('aria-disabled') === 'true' || el.getAttribute('aria-readonly') === 'true') continue;
    el.setAttribute('data-ajs', 'e' + (++n));
    const label = labelOf(el);
    out.push({kind:'textarea', type:'textarea', widget:'contenteditable', tag:el.tagName.toLowerCase(),
      role:el.getAttribute('role') || 'textbox', i:el.getAttribute('data-ajs'), label, name:el.id || '', id:el.id || '',
      value: cleanTxt(el), checked:false, maxlength:0, autocomplete:'', options:[],
      required: el.getAttribute('aria-required') === 'true' || (/[*\u2731]/.test(label) && !/optional/i.test(label)) || reqLabel(el)});
  }
  // A dropdown whose trigger is no typed input: a button or div that opens a list, or a read-only combobox. Reported
  // with what it shows now; career_apply_popup reads the options by opening it (kept in data-ajs-popopts).
  const noChoice = /^(?:(?:please )?(?:select|choose|pick)\b.*|(?:no|none) (?:selection|selected|option selected)|not selected|none|[-–—.… ]*)$/i;
  // Workday, Zoho Recruit and the job boards have their own handling of these controls.
  const ownDropdowns = /(?:^|\.)(?:linkedin|naukri|indeed|myworkdayjobs|myworkdaysite|zohorecruit)\.\w+$/i.test(location.hostname)
    || !!root.querySelector('[data-automation-id],.crc-form-row,lyte-dropdown');
  for (const el of ownDropdowns ? [] : root.querySelectorAll('button[aria-haspopup=listbox],[role=combobox]:not(input):not(select):not(textarea),input[readonly][role=combobox],input[readonly][aria-haspopup=listbox]')) {
    if (!vis(el) || el.disabled || el.getAttribute('aria-disabled') === 'true' || el.hasAttribute('data-ajs') || unrelated(el)
        || el.closest('[data-ajs-skip],.iti,nav,[role=navigation],[role=search],[role=toolbar],[role=banner]') || root === document && (!el.closest('form') || el.closest('header,footer'))
        || el.querySelector('input:not([type=hidden]),select,textarea')) continue;
    // The chevron beside a typed combobox belongs to that input.
    if ([...(el.parentElement?.querySelectorAll('input:not([type=hidden]),select') || [])].some(x => x !== el && vis(x))
        || [...(el.parentElement?.parentElement?.querySelectorAll('input[role=combobox]') || [])].some(x => x !== el && vis(x) && !x.readOnly)) continue;
    const now = (el.tagName === 'INPUT' ? el.value : txt(el)).replace(/[\u200b\u25be\u25bc\u2304]/g, '').trim();
    let label = labelOf(el);
    if (now.length > 1 && label !== now) label = label.split(now).join(' ').replace(/\s+/g, ' ').replace(/[\s|]+$/, '').trim();  // the name must not change with the choice
    if (!label || label.length > 300) continue;  // unnamed: nothing to answer
    const empty = noChoice.test(now) || now === label.replace(/[\s*\u2731:]+$/, '') || el.hasAttribute('data-placeholder') || !!el.querySelector('[data-placeholder]');
    let texts = [];
    try { texts = JSON.parse(el.getAttribute('data-ajs-popopts') || '[]'); } catch (_) {}
    el.setAttribute('data-ajs', 'e' + (++n));
    out.push({kind:'select', type:'select', widget:'popup_list', tag:el.tagName.toLowerCase(), role:'', i:el.getAttribute('data-ajs'), label,
      name:el.getAttribute('name') || '', id:el.id || '', value: empty ? '' : now, checked:false, maxlength:0, autocomplete:'',
      required: el.getAttribute('aria-required') === 'true' || !!el.required || ((/[*\u2731]/.test(label) || reqLabel(el)) && !/optional/i.test(label)),
      options: texts.map(t => ({text:t, value:t, placeholder: noChoice.test(t)}))});
  }
  // Tier 2: generic Yes/No two-button pairs on any career site (not only Ashby).
  const seenYN = new Set();
  for (const yes of queryDeep(root, 'button')) {
    if (!vis(yes) || txt(yes) !== 'Yes' || yes.closest('[data-ajs-skip],[data-ajs-yn],[role=radiogroup]') || unrelated(yes)) continue;
    if (yes.getAttribute('role') === 'radio' || yes.hasAttribute('data-ajs')) continue;
    const box = yes.parentElement;
    if (!box || seenYN.has(box)) continue;
    const btns = [...box.querySelectorAll(':scope > button')];
    if (btns.length !== 2 || btns[0] !== yes || txt(btns[1]) !== 'No') continue;
    if (box.querySelector('input[type=radio],[role=radio]')) continue;
    seenYN.add(box);
    const entry = box.closest('[class*=fieldEntry],[class*=field-entry],fieldset,[role=group]') || box.parentElement;
    const lab = entry && (entry.querySelector('label,legend') || null);
    const label = (entry && entry.getAttribute('aria-label')) || txt(lab) || groupQuestion(yes);
    const sel = b => b.getAttribute('aria-pressed') === 'true' || b.getAttribute('aria-checked') === 'true' || b.getAttribute('aria-selected') === 'true'
      || b.getAttribute('data-selected') === 'true' || b.getAttribute('data-active') === 'true'
      || /^(?:active|selected|checked)$/i.test(b.getAttribute('data-state') || '')
      || /(?:^|[\s_-])(?:active|selected|pressed|checked)(?:$|[\s_-])/i.test(typeof b.className === 'string' ? b.className : '');
    const options = btns.map(b => {
      b.setAttribute('data-ajs', 'o' + (++n));
      return {i: b.getAttribute('data-ajs'), text: txt(b), value: txt(b), checked: sel(b)};
    });
    out.push({kind:'radio', type:'radio', widget:'yesno_buttons', label, options, i:options[0].i,
      checked: options.some(o => o.checked),
      required: (entry && entry.getAttribute('aria-required') === 'true') || /[*\u2731]|required/i.test(label) || (lab ? isReqEl(lab) : false),
      value:'', name:(entry && entry.id) || ''});
  }
  // A resume widget without a file input: its button opens a file chooser, or it only takes a dropped file. Reported only
  // beside real applicant fields, and never when pressing it would submit the form.
  const resumeRx = /resume|résumé|curriculum|\bcv\b|lebenslauf/i;
  const named = d => [d.label, d.name, d.id].join(' ').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/_/g, ' ');
  if (!out.some(d => d.kind === 'file' && resumeRx.test(named(d))) && !root.querySelector('[data-ajs-li-resume]')
      && out.filter(d => ['text','select','textarea','radio'].includes(d.kind)).length >= 2 && out.some(d => /e-?mail|name/i.test(named(d)))) {
    const widget = e => {
      let best = null;
      for (let w = e, i = 0; i < 5 && w && w !== root && w !== document.body && w.tagName !== 'FORM'; i++, w = w.parentElement) {
        if ([...w.querySelectorAll('input,select,textarea')].some(x => x.type === 'file' || shown(x)) || txt(w).length > 250) break;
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
      const w = widget(e), all = txt(w);
      e.setAttribute('data-ajs', 'e' + (++n));
      out.push({kind:'file', type:'file', chooser:true, tag:e.tagName.toLowerCase(), i:e.getAttribute('data-ajs'), label:all || txt(e), name:'', id:e.id || '',
        required:/[*\u2731]|\brequired\b/i.test(all) || w.getAttribute('aria-required') === 'true', value:'', checked:false, options:[], accept:'',
        uploaded:/\.(?:pdf|docx?|rtf|txt)\b/i.test(all) && /remove|delete|replace|change|[×✕]/i.test(all), resume_done:e.hasAttribute('data-ajs-resume-done')});
    }
  }
  // The site refused a Submit because of these controls (career_apply_blanks.require): required, marked or not.
  for (const e of queryDeep(root, '[data-ajs-required]')) { const d = out.find(x => x.i === e.getAttribute('data-ajs')); if (d) d.required = true; }
  return out;
}
"""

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
  const action = /\b(?:apply|submit|send|next|continue|proceed|finish|complete)\b|bewerb|absenden|einreichen|weiter|postul|envoyer|soumettre|suivant|enviar|solicit|candidat|aplic|siguiente|seguinte|próximo|invia|avanti|sollicit|verstu|verzend|volgende|ansök|skicka|ansøg|søk|aplikuj|wyślij|応募|送信|次へ|申请|提交|지원|제출/i;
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
    if (el.matches('li.slick-slide[role=button], [role=progressbar] [role=button]') || inChat(el)) continue;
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
    const t = ((el.innerText || (el.type === 'image' ? '' : el.value) || (isShadow ? el.textContent : '') || aria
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

FIELD_ERRORS_JS = r"""() => {
""" + _SURFACE_HELPERS + r"""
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
      const grp = e.validity?.valueMissing && e.getAttribute('aria-invalid') !== 'true' ? cbGroup(e) : null;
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
""" + _SURFACE_HELPERS + r"""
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
    const anyVis = items.some(r => vis(r) || [...(r.labels || [])].some(vis));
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
    if (!(vis(c) || [...(c.labels || [])].some(vis))) continue;
    const isReq = c.required || c.getAttribute('aria-required') === 'true';
    if (!isReq || c.checked || c.getAttribute('data-ajs-answered') === 'no') continue;
    const g = c.closest('fieldset,[role=group]');
    const siblings = g ? [...g.querySelectorAll('input[type=checkbox]')].filter(x => !x.disabled) : [];
    const sameName = c.name ? [...root.querySelectorAll('input[type=checkbox]')].filter(x => x.name === c.name && !x.disabled) : [];
    if (siblings.length > 1 && siblings.some(x => x.checked)) continue;
    if (sameName.length > 1 && sameName.some(x => x.checked)) continue;
    const key = (siblings.length > 1 ? g : sameName.length > 1 ? c.name : c);
    if (seen.has(key)) continue;
    seen.add(key);
    add((siblings.length > 1 || sameName.length > 1) ? labelForGroup(g, c)
        : (c.labels?.[0]?.innerText || c.getAttribute('aria-label') || c.name || 'required checkbox'));
  }
  return missing.slice(0, 6);
}"""
