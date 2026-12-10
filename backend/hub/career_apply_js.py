"""Page-side scripts of the career-page form filler (career_apply.py): read form controls, blockers and buttons."""
from __future__ import annotations


# ---------------------------------------------------------------- page-side scripts
COLLECT_JS = r"""
() => {
  const vis = el => {
    if (!(el.offsetWidth || el.offsetHeight || el.getClientRects().length)) return false;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none' || parseFloat(cs.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2 || r.right < 0 || r.left > window.innerWidth + 50) return false;   // off-screen honeypot
    return true;
  };
  const txt = n => ((n && (n.innerText || n.textContent)) || '').replace(/\s+/g, ' ').trim();
  document.querySelectorAll('[data-ajs]').forEach(e => e.removeAttribute('data-ajs'));   // tags from an earlier step would collide
  const dialogs = [...document.querySelectorAll('[role=dialog],dialog,[aria-modal=true]')].filter(vis);
  const root = dialogs.length ? dialogs[dialogs.length - 1] : document;
  const out = [], seenGroup = new Set();
  let n = 0;
  const labelOf = el => {
    const p = [];
    if (el.id) { const l = document.querySelector('label[for="' + CSS.escape(el.id) + '"]'); if (l) p.push(txt(l)); }
    const w = el.closest('label'); if (w) p.push(txt(w));
    const ab = el.getAttribute('aria-labelledby');
    if (ab) ab.split(/\s+/).forEach(id => { const x = document.getElementById(id); if (x) p.push(txt(x)); });
    p.push(el.getAttribute('aria-label') || '', el.placeholder || '');
    if (!p.join('').trim()) {
      const wrap = el.closest('div,li,p,fieldset');
      const l = wrap && wrap.querySelector('label,legend,[class*=label],[class*=question]');
      if (l) p.push(txt(l));
    }
    return p.join(' | ').slice(0, 300);
  };
  const groupQuestion = el => {
    const g = el.closest('fieldset,[role=radiogroup],[role=group]');
    if (g) {
      const lg = g.querySelector('legend'); if (lg) return txt(lg);
      const a = g.getAttribute('aria-label'); if (a) return a;
      const ab = g.getAttribute('aria-labelledby');
      if (ab) { const x = document.getElementById(ab.split(/\s+/)[0]); if (x) return txt(x); }
    }
    let w = el.closest('div,li'); 
    for (let i = 0; i < 3 && w; i++, w = w.parentElement) {
      const q = w.querySelector('legend,label:not(:has(input)),[class*=question],[class*=label],h3,h4,p');
      if (q && !q.contains(el) && txt(q)) return txt(q);
    }
    return '';
  };
  for (const el of root.querySelectorAll('input,textarea,select')) {
    if (el.closest('header,nav,footer,[role=search],[role=banner]')) continue;
    const type = (el.type || 'text').toLowerCase();
    if (['hidden','submit','button','image','reset','search'].includes(type) || el.disabled) continue;
    const visible = vis(el);
    const labelledControl = ['radio','checkbox'].includes(type) && [...(el.labels || [])].some(vis);
    if (!visible && type !== 'file' && !labelledControl) continue;   // hidden text inputs are honeypots
    if (el.closest('[hidden],[aria-hidden=true]')) continue;
    if (el.getAttribute('aria-hidden') === 'true' || el.tabIndex === -1 && type !== 'radio' && type !== 'checkbox' && type !== 'file') continue;
    if (el.readOnly) continue;
    const d = {tag: el.tagName.toLowerCase(), type, name: el.name || '', id: el.id || '', required: false, value: el.value || '',
               checked: !!el.checked, maxlength: el.maxLength > 0 ? el.maxLength : 0, role: el.getAttribute('role') || '',
               autocomplete: el.getAttribute('autocomplete') || '', options: [], label: ''};
    if (type === 'radio') {
      const key = el.name || ('r' + n);
      if (seenGroup.has(key)) continue; seenGroup.add(key);
      const radios = [...root.querySelectorAll('input[type=radio]')].filter(r => (r.name || '') === (el.name || '') && !r.disabled);
      d.options = radios.map(r => { r.setAttribute('data-ajs', 'o' + (++n)); return {i: r.getAttribute('data-ajs'), text: txt(r.closest('label') || document.querySelector('label[for="' + CSS.escape(r.id || '_') + '"]') || r.parentElement) || r.value, value: r.value, checked: r.checked}; });
      d.label = groupQuestion(el);
      const group = el.closest('fieldset,[role=radiogroup],[role=group]');
      d.required = radios.some(r => r.required || r.getAttribute('aria-required') === 'true')
          || group?.getAttribute('aria-required') === 'true' || /\*|required/i.test(d.label);
      d.checked = radios.some(r => r.checked);
      d.i = d.options.length ? d.options[0].i : null;
      d.kind = 'radio';
    } else {
      el.setAttribute('data-ajs', 'e' + (++n)); d.i = el.getAttribute('data-ajs');
      d.label = type === 'checkbox' ? (labelOf(el) || groupQuestion(el)) : labelOf(el);
      d.required = el.required || el.getAttribute('aria-required') === 'true' || (/\*/.test(d.label) && !/optional/i.test(d.label));
      d.kind = el.tagName === 'SELECT' ? 'select' : el.tagName === 'TEXTAREA' ? 'textarea' : type === 'file' ? 'file' : type === 'checkbox' ? 'checkbox' : 'text';
      if (el.tagName === 'SELECT') d.options = [...el.options].map(o => ({text: txt(o), value: o.value, placeholder: !o.value || /^(select|choose|please|--|—)/i.test(txt(o))}));
      if (type === 'file') { d.accept = el.accept || ''; d.uploaded = !!el.files?.length; }
    }
    out.push(d);
  }
  for (const group of root.querySelectorAll('[role=radiogroup]')) {
    if (!vis(group) || group.querySelector('input[type=radio]')) continue;
    const radios = [...group.querySelectorAll('[role=radio]')].filter(r => vis(r) && r.getAttribute('aria-disabled') !== 'true');
    if (!radios.length) continue;
    const label = group.getAttribute('aria-label') || (group.getAttribute('aria-labelledby') || '').split(/\s+/)
      .map(id => txt(document.getElementById(id))).join(' ').trim() || txt(group.querySelector('legend,label,h3,h4'));
    const options = radios.map(r => { r.setAttribute('data-ajs', 'o' + (++n)); return {i: r.getAttribute('data-ajs'),
      text: txt(r) || r.getAttribute('aria-label') || '', value: r.getAttribute('data-value') || txt(r),
      checked: r.getAttribute('aria-checked') === 'true'}; });
    out.push({kind:'radio', type:'radio', label, options, i:options[0].i, checked:options.some(o => o.checked),
      required:group.getAttribute('aria-required') === 'true' || /\*|required/i.test(label), value:'', name:group.id || ''});
  }
  for (const el of root.querySelectorAll('[role=checkbox]')) {
    if (!vis(el) || el.tagName === 'INPUT' || el.querySelector('input') || el.getAttribute('aria-disabled') === 'true') continue;
    el.setAttribute('data-ajs', 'e' + (++n));
    const label = labelOf(el) || txt(el);
    out.push({kind:'checkbox', type:'checkbox', i:el.getAttribute('data-ajs'), label, name:el.id || '',
      checked:el.getAttribute('aria-checked') === 'true', required:el.getAttribute('aria-required') === 'true' || /\*/.test(label),
      options:[], value:''});
  }
  return out;
}
"""

BLOCKERS_JS = r"""
() => {
  const vis = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const big = el => { const r = el.getBoundingClientRect(); return r.width > 60 && r.height > 40; };
  const frames = [...document.querySelectorAll('iframe')].filter(f => vis(f) && big(f)).map(f => f.src || '');
  const challenge = frames.some(s => /hcaptcha|turnstile|arkoselabs|funcaptcha|recaptcha\/api2\/(anchor|bframe)/i.test(s))
      || [...document.querySelectorAll('.g-recaptcha,.h-captcha,.cf-turnstile')].some(e => vis(e) && big(e));
  const password = [...document.querySelectorAll('input[type=password]')].some(vis);
  const body = (document.body && document.body.innerText || '').slice(0, 20000);
  return {challenge, password, body};
}
"""

BUTTONS_JS = r"""
() => {
  const vis = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  document.querySelectorAll('[data-ajsb]').forEach(e => e.removeAttribute('data-ajsb'));
  const out = []; let n = 0;
  const dialogs = [...document.querySelectorAll('[role=dialog],dialog,[aria-modal=true]')].filter(vis);
  const root = dialogs.length ? dialogs[dialogs.length - 1] : document;
  for (const el of root.querySelectorAll('button,input[type=submit],input[type=button],a[role=button],[role=button],a[href]')) {
    if (!vis(el) || el.closest('header,nav,footer')) continue;
    const t = ((el.innerText || el.value || el.getAttribute('aria-label') || '') + '').replace(/\s+/g, ' ').trim();
    if (!t || t.length > 50) continue;
    el.setAttribute('data-ajsb', 'b' + (++n));
    out.push({i: 'b' + n, text: t, href: el.getAttribute('href') || '', tag: el.tagName.toLowerCase(),
      cookie:!!el.closest('[id*=cookie i],[class*=cookie i],[aria-label*=cookie i],#onetrust-banner-sdk'),
      disabled: !!el.disabled || el.getAttribute('aria-disabled') === 'true'});
  }
  return out;
}
"""
