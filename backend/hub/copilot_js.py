"""JavaScript that the phone Copilot runs inside the employer's page (see copilot.py for the contract).

Every script starts with the page check (SURFACE) and stops unless the page is the verified job. Only values in the
placeholders below are ever inserted, always as JSON. The scripts change form fields only: they never press Submit, Apply,
Next or Save, and never tick a consent box. A click is used solely to choose an answer (radio, checkbox, list option).
"""

# Identity papers and numbers (lower case, accents and punctuation removed). Never filled and never saved.
ID_WORDS = (r"pan|aadha?ar|passport|uan|ssn|social (?:security|insurance)|national (?:id|identity|identification|insurance)|nino|ni number|"
            r"tax (?:id|file number|identification)|tfn|voter|driv(?:ing|er s?|ers) ?licen[cs]e|nric|fin number|emirates id|iqama|cnic|cpf|"
            r"(?:government|govt|state|personal|photo) (?:issued )?id|identity (?:card|number|document|proof)|id (?:card|number|proof|document)")

# Which job a URL belongs to. SITES is made by the server (copilot._job_sites); the page cannot add to it.
SITE = r"""
  const SITES = __SITES__, TITLE = __TITLE__;
  const flat = s => String(s || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
    .replace(/[^\p{L}\p{N}+#]+/gu, ' ').trim();
  const titled = () => {
    const want = flat(TITLE);
    if (want.length < 6) return false;
    return [document.title, ...[...document.querySelectorAll('h1,h2,h3')].slice(0, 40).map(h => h.innerText)]
      .some(t => (' ' + flat(t) + ' ').includes(' ' + want + ' '));
  };
  // 'ok' = this job, 'other' = another job or employer, '' = cannot tell
  const verdict = u => {
    if (u.protocol !== 'https:' || u.username || u.password) return '';
    let result = '';
    for (const s of SITES) {
      if (s.origin !== u.origin) continue;
      const where = u.pathname + u.search;
      if (s.rx) {
        if (['for', 'token'].some(k => u.searchParams.getAll(k).length > 1)) { result = 'other'; continue; }
        const m = s.rx.map(rx => where.match(new RegExp(rx, 'i'))).find(Boolean);
        if (!m) continue;
        const tenant = (m[1] || '').toLowerCase(), id = (m[2] || '').toLowerCase();
        if (tenant !== s.tenant) { result = result || 'other'; continue; }
        const same = s.job && id && /^\d+$/.test(s.job) === /^\d+$/.test(id);
        if (same && s.job === id) return 'ok';
        if (same) { result = 'other'; continue; }
        if (titled()) return 'ok';
      } else if (s.path) {
        if (u.pathname === s.path || u.pathname.startsWith(s.path + '/')) return 'ok';
      } else {
        let plain = where;
        try { plain = decodeURIComponent(where); } catch (_) {}
        const id = flat(s.job), at = ' ' + flat(plain) + ' ';
        if (id.length > 2 && at.includes(' ' + id + ' ')) return 'ok';
        if (titled() && (!id || !/\d{4}/.test(at))) return 'ok';
      }
    }
    return result;
  };
  const frameDoc = el => {
    try {
      const d = el.contentDocument, at = d && d.defaultView && d.defaultView.location;
      if (!at || !d.body) return null;
      if (at.protocol === 'about:') return d;
      return at.origin === location.origin && verdict(new URL(at.href)) !== 'other' ? d : null;
    } catch (_) { return null; }
  };
"""

SURFACE = r"""(() => {
  const stop = state => ({state});
  let job;
  try { job = new URL(__POSTING__); } catch (_) { return stop('foreign'); }
  const here = new URL(location.href);
""" + SITE + r"""
  if (job.protocol !== 'https:' || here.protocol !== 'https:' || here.username || here.password) return stop('foreign');
  const known = verdict(here);
  if (here.origin !== job.origin ? known !== 'ok' : known === 'other')
    return stop(known === 'other' ? 'other_job' : 'foreign');
  const avature = here.origin === job.origin && job.hostname.endsWith('.avature.net');
  const jobId = u => u.searchParams.get('jobId') ||
      u.pathname.match(/\/(?:JobDetail|ApplicationMethods)\/(?:[^/]+\/)?(\d+)\/?$/i)?.[1];
  const id = avature && jobId(job);
  const site = u => u.pathname.replace(/^\/[a-z]{2}[_-][a-z]{2}\//i, '/').split('/')[1]?.toLowerCase();
  if (avature && (!id || id !== jobId(here) || site(job) !== site(here) ||
      here.searchParams.getAll('jobId').length > 1)) return stop('other_job');
  if (job.hostname.endsWith('.myworkdayjobs.com')) {
    const req = u => u.pathname.match(/_([\w-]*\d[\w-]*)(?:\/apply(?:\/.*)?)?\/?$/i)?.[1];
    if (req(job) && req(here) && req(job) !== req(here)) return stop('other_job');
  }
  const text = (document.body?.innerText || '').trim();
  const title = document.title.trim();
  if (/^(?:429\b|too many requests\b)/i.test(text) || /^(?:429\b|too many requests\b)/i.test(title))
    return stop('rate_limited');
  if (/^(?:403\b|access denied\b|request blocked\b|forbidden\b)/i.test(text)) return stop('denied');
  const visible = el => el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden' &&
    !el.closest('[hidden],[inert],[aria-hidden=true]');
  const FIELD = 'input,textarea,select,[role=combobox],[role=radiogroup],[contenteditable=true],[contenteditable=""],' +
    'button[aria-haspopup=listbox]';
  const all = [];
  let anyFile = false;
  const scan = (node, depth) => {
    for (const el of node.querySelectorAll('*')) {
      if (el.shadowRoot && depth < 8) scan(el.shadowRoot, depth + 1);
      if (el.matches('input[type=file]:enabled')) anyFile = true;
      if (el.matches('a,button,[role=button],iframe,' + FIELD) && visible(el)) {
        all.push(el);
        const inner = el.tagName === 'IFRAME' && depth < 8 && frameDoc(el);
        if (inner) scan(inner, depth + 1);
      }
    }
  };
  scan(document, 0);
  if (/^security check$/i.test(title) || /^security check\s+support id:/i.test(text) ||
      /^(?:verify (?:that )?you are human|complete the security check)\b/i.test(text) ||
      all.some(el => el.matches('iframe[src*="captcha-delivery.com/captcha"],input[autocomplete="one-time-code"]')))
    return stop('verification');
  // Avature's first-time path can be a hidden file input next to an unrelated returning-user login.
  if (id && jobId(here) === id && /\/ApplicationMethods\/?$/i.test(here.pathname) &&
      document.querySelectorAll('form#manualRegisterMethodsForm input#resumeFile[type=file]:enabled').length === 1 &&
      all.some(el => el.matches('.uploadResumeTriggerFile,#methodButton--file'))) return stop('upload');
  if (/\/(?:login|signin|sign-in|auth|register|signup)(?:[/.]|$)/i.test(here.pathname) ||
      all.some(el => el.matches('input[type=password]'))) return stop('login');
  if (/^(?:thank you for applying|your application (?:was submitted|has been (?:received|submitted))|application submitted successfully)\b/im.test(text))
    return stop('receipt');
  const controls = all.filter(el => el.matches(FIELD) &&
    !['hidden','button','image','submit','reset','search'].includes(el.tagName === 'BUTTON' ? '' : el.type) &&
    !el.closest('header,footer,nav,[role=search],[role=searchbox]') && !el.disabled && !el.readOnly);
  const candidate = controls.filter(el => /first.?name|last.?name|given.?name|family.?name|full.?name|phone|linkedin|cover.?letter|mobile/i.test(
    [el.name,el.id,el.autocomplete,el.placeholder,el.getAttribute('aria-label'),el.labels?.[0]?.innerText].join(' ')));
  const buttons = all.filter(el => el.matches('a,button,[role=button],input[type=submit],input[type=button]') &&
    !el.disabled && el.getAttribute('aria-disabled') !== 'true');
  const label = el => (el.innerText || el.value || el.getAttribute('aria-label') || '').trim();
  const apply = buttons.filter(el => /^(?:apply(?: now| manually| for this (?:job|position))?|start application)$/i.test(label(el)));
  const application = buttons.some(el => /^(?:submit|send|complete) application$/i.test(label(el)));
  const upload = controls.some(el => el.type === 'file');
  // A job board's question drawer or an application dialog on the job page itself.
  const asked = controls.some(el => { const box = el.closest('[class*=chatbot i],dialog,[role=dialog],[aria-modal=true]');
    return box && !/^(?:sign in|log in|subscribe)\b/i.test((box.innerText || '').trim()) &&
      /\b(?:apply|applying|application|recruiter|questions?)\b/i.test(box.className + ' ' + box.innerText); });
  if (upload && controls.every(el => el.type === 'file')) return stop('upload');
  if (!upload && !application && /^(?:sign in|log in|create (?:an? )?account) to (?:apply|continue)/im.test(text))
    return stop('login');
  if (candidate.length || application && controls.length || upload && controls.length > 1 || asked ||
      (controls.length && /\/(?:apply|application|applicationform|applymanually|oneclick-ui)(?:[/.]|$)/i.test(here.pathname) &&
       !apply.length && !buttons.some(el => /^(?:sign in|log in|create account)$/i.test(label(el)) && !el.closest('header,nav'))))
    return {state:'form', upload: upload || anyFile};
  // The form of this same job in the employer's applicant system, shown inside the page.
  for (const el of all) {
    if (el.tagName !== 'IFRAME' || el.clientHeight <= 180 || !el.src) continue;
    try { const u = new URL(el.src); if (u.origin !== here.origin && verdict(u) === 'ok') return {state:'embedded', next:u.href}; }
    catch (_) {}
  }
  if (apply.length) {
    // Related jobs load after the listing. Count only verified destinations for this requisition.
    const targets = new Set();
    if (id && /\/JobDetail(?:\/|$)/i.test(here.pathname)) {
      for (const el of apply) {
        if (el.tagName !== 'A' || !el.href) continue;
        let link;
        try { link = new URL(el.href, here); } catch (_) { continue; }
        if (link.origin === job.origin && site(link) === site(job) && !link.username && !link.password &&
            jobId(link) === id && /\/(?:Login|ApplicationMethods)(?:\/\d+)?\/?$/i.test(link.pathname) &&
            [...link.searchParams.keys()].every(k => k === 'jobId') &&
            link.searchParams.getAll('jobId').length <= 1 && !link.hash) targets.add(link.href);
      }
      if (targets.size === 1) return {state:'listing', next:[...targets][0]};
    }
    return stop('listing');
  }
  if (buttons.some(el => /^(?:sign in|log in|create account)$/i.test(label(el)) &&
      !el.matches('[data-automation-id=utilityButtonSignIn]') && !el.closest('header,nav'))) return stop('login');
  if (all.some(el => el.matches('iframe') && el.clientHeight > 180)) return stop('embedded');
  return stop('empty');
})()"""

# Page reading shared by the filler and the resume step.
COMMON = r"""
  const fold = s => String(s == null ? '' : s).normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
  const clean = s => String(s || '').replace(/\s+/g, ' ').trim();
  const css = (el, pseudo) => el.ownerDocument.defaultView.getComputedStyle(el, pseudo);
  const vis = el => !!(el && el.isConnected && (el.offsetWidth || el.offsetHeight || el.getClientRects().length)
    && !el.closest('[hidden],[aria-hidden=true],[inert]') && css(el).visibility !== 'hidden');
  const up = el => el.parentElement || (el.getRootNode && el.getRootNode().host) || null;
  const roots = () => {
    const out = [], seen = new Set();
    const walk = (node, depth) => {
      if (!node || depth > 8 || seen.has(node) || out.length > 400) return;
      seen.add(node); out.push(node);
      for (const el of node.querySelectorAll('*')) {
        if (el.shadowRoot) walk(el.shadowRoot, depth + 1);
        else if (el.tagName === 'IFRAME' && vis(el)) walk(frameDoc(el), depth + 1);
      }
    };
    walk(document, 0);
    return out;
  };
  const find = sel => roots().flatMap(r => [...r.querySelectorAll(sel)]);
  const words = s => clean(String(s || '').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[_\-.\[\]:]+/g, ' '));
  // Visible words of a node, without the text of the controls in it.
  const DROP = 'select,textarea,button,script,style,svg,noscript,[role=option],[role=listbox],[role=combobox],[contenteditable],[hidden]';
  const textOf = (node, skip, drop = DROP) => {
    const parts = [];
    const walk = n => {
      if (n.nodeType === 3) { parts.push(n.nodeValue); return; }
      if (n.nodeType !== 1 && n.nodeType !== 11 || n !== node && n.nodeType === 1 && n.matches(drop) || skip && skip.has(n)) return;
      for (const c of n.childNodes) walk(c);
    };
    if (node) walk(node);
    return clean(parts.join(' '));
  };
  const byIds = (el, attr) => {
    const root = el.getRootNode();
    return (el.getAttribute(attr) || '').split(/\s+/).filter(Boolean)
      .map(id => (root.getElementById && root.getElementById(id)) || el.ownerDocument.getElementById(id)).filter(n => n && n !== el);
  };
"""

RESUME_FIND = r"""
  const RESUME = /\b(?:resume|cv|curriculum vitae|lebenslauf)\b/;
  const NOT_RESUME = /\b(?:cover|letter|photo|picture|image|avatar|selfie|passport|aadhaar|aadhar|pan|id proof|identity|licen[cs]e|certificates?|transcript|marksheet|payslip|salary slip|portfolio|relieving|signature|other documents?|additional)\b/;
  const PARSER = /\b(?:autofill|auto fill|prefill|pre fill|parse|import)\b/;
  const fileText = input => {
    const own = [...byIds(input, 'aria-labelledby'), ...(input.labels || [])].map(n => textOf(n, null, 'script,style,svg'));
    for (const a of ['aria-label', 'name', 'id', 'title', 'data-qa', 'data-testid', 'data-automation-id']) own.push(words(input.getAttribute(a)));
    return fold(own.join(' '));
  };
  // The field's own visible label, when it names something: "Work samples", but not "Attach" or "Drop your file here".
  const PLAIN = /\b(?:an?|the|or|and|to|from|your?|here|it|this|is|in|of|for|with|be|no|not|must|should|can|files?|documents?|attach(?:ed|ment)?|upload(?:ed)?|browse|choose|chosen|select(?:ed)?|click|tap|press|drag|drop|add|new|pdf|docx?|rtf|txt|odt|m?b|kb|max(?:imum)?|size|supported|accepted|allowed|types?|formats?|only|less|than|up|under|device|computer|local|dropbox|google|drive|one ?drive|enter|manually|paste|required|optional|replace|change|field|\d+m?k?b?)\b/g;
  const otherName = input => {
    const t = fold([...byIds(input, 'aria-labelledby'), ...(input.labels || [])].map(n => textOf(n, null, 'script,style,svg')).join(' '));
    return !RESUME.test(t) && /\p{L}/u.test(t.replace(PLAIN, ' '));
  };
  // -> {input, how, box} ; how: found | none | unclear
  const findResume = () => {
    const inputs = find('input[type=file]').filter(i => !i.disabled && !i.closest('header,footer,nav,[inert]'));
    const good = [];
    let doubt = false;
    for (const input of inputs) {
      const own = fileText(input);
      let near = '', box = up(input);
      for (let n = up(input), k = 0; n && k < 7 && !/^(?:BODY|HTML)$/.test(n.tagName); n = up(n), k++) {
        if (inputs.some(o => o !== input && (n.contains(o) || n.shadowRoot && n.shadowRoot.contains(o)))) break;
        box = n;
        const t = fold(textOf(n, null, 'script,style,svg,select,textarea') + ' ' + (n.getAttribute('label') || ''));
        if (t.length > 700) break;
        near = t;
        if (n.tagName === 'FORM' || RESUME.test(t) || NOT_RESUME.test(t)) break;
      }
      const no = NOT_RESUME.test(own) || !RESUME.test(own) && NOT_RESUME.test(near);
      if (!RESUME.test(own) && !RESUME.test(near)) { if (!NOT_RESUME.test(own + ' ' + near)) doubt = true; continue; }
      if (no) { if (RESUME.test(own)) doubt = true; continue; }
      if (!RESUME.test(own) && otherName(input)) { doubt = true; continue; }  // only the words around it mention a resume
      good.push({input, box, parser: PARSER.test(own + ' ' + near), req: input.required || input.getAttribute('aria-required') === 'true'});
    }
    const real = good.filter(g => !g.parser), must = real.filter(g => g.req);
    const pick = real.length === 1 ? real[0] : must.length === 1 ? must[0] : !real.length && good.length === 1 ? good[0] : null;
    return pick ? {how: 'found', ...pick} : {how: good.length || doubt ? 'unclear' : 'none'};
  };
  const FILE_NAME = /[\w)\]]\.(?:pdf|docx?|rtf|odt)\b/i;
  const hasFile = f => f.input.files.length > 0 || FILE_NAME.test(textOf(f.box, null, 'script,style,svg'));
"""

FILL = r"""(() => {
  const probe = () => (__GUARD__);
""" + SITE + COMMON + RESUME_FIND + r"""
  // What the owner touched stays known to every later script on this page.
  let known, spent;
  try { ({touched: known, spent} = window.__nrCopilot); window.__nrCopilot.stop(); } catch (_) {}
  let surface = probe();
  if (surface.state !== 'form') return JSON.stringify({...surface, filled: 0, missing: 0});
  const DATA = __DATA__;
  const F = DATA.fields;
  DATA.country.names = DATA.country.names.map(fold);

  // ---- words that decide what must stay with the owner
  const PRIVATE = /\b(?:pass ?word|pass ?code|otp|one ?time|verification code|security code|(?:re)?captcha|""" + ID_WORDS + r"""|form ?16|bank account|account number|ifsc|iban|cvv|card number|date of birth|birth ?date|birthday|dob|mother s maiden|signature)\b/;
  const CONSENT = /\b(?:agree|agreement|consent|acknowledge|certify|attest|accurate|true and|read and understood|understand|gdpr|polic(?:y|ies)|confirm|declare|declaration|authori[sz]e|privacy|terms|newsletter|marketing|promotions?|promotional|subscribe|sms|text messages?|whatsapp (?:updates|messages)|talent (?:community|network|pool)|contact me|future (?:jobs|roles|openings|opportunities)|updates|communications|notify|alerts?|remember me|opt in|undertake|permission)\b/;
  // Any choice worded as the owner's own agreement, whatever the question above it says.
  const I_AGREE = /^(?:yes )?(?:i|we)(?: hereby| do| have)?(?: not)? (?:agree|accept|consent|acknowledge|authori[sz]e|certify|confirm|declare|read)\b|\bby (?:tick|check|click|select|submit)/;
  const NOT_MINE = /\b(?:father|mother|spouse|guardian|parent|nominee|manager|supervisor|references?|referee|referral|referrer|referred|emergency|recruiter|friend|relative|employee id|alternate|secondary|alternative)\b/;
  const IGNORE = /\b(?:search|newsletter|subscribe|job alerts?|extension)\b/;
  const YESNO_Q = /^(?:are|do|does|did|would|will|have|has|had|is|was|were|can|could|may|should)\b/;
  const EMPTY = /^(?:[-\u2013\u2014.\s]*|[-\s]*(?:please |kindly )?(?:select|choose|pick|start typing|type to|search|none selected|no selection)\b.*)$/i;

  // The same key as form_qa.key: "> 5 years" is not "< 5 years", and "\u20ac" is not "$".
  const SIGNS = {'\u2265': ' ge ', '\u2264': ' le ', '\u20ac': ' eur ', '\u00a3': ' gbp ', '\u20b9': ' inr ', '$': ' dollar ', '\u00a5': ' yen '};
  const keyOf = s => String(s || '').slice(0, 300).split('|')[0]
    .replace(/&([gl])t;/g, (m, x) => x === 'g' ? '>' : '<')
    .replace(/([<>]) ?(=?)(?= ?[$\u20ac\u00a3\u20b9]? ?\d)/g, (m, x, e) => ' ' + (x === '>' ? 'g' : 'l') + (e ? 'e' : 't') + ' ')
    .replace(/[\u2265\u2264\u20ac\u00a3\u20b9$\u00a5]/g, c => SIGNS[c])
    .toLowerCase().replace(/[^a-z0-9+#]+/g, ' ').trim();
  const bare = s => clean(String(s || '').replace(/[*\u2731\u2217]|\((?:required|optional|mandatory)\)|\brequired\b\s*$/gi, ' '));
  const hash = s => {
    let a = 0xdeadbeef, b = 0x41c6ce57;
    for (let i = 0; i < s.length; i++) { const c = s.charCodeAt(i); a = Math.imul(a ^ c, 2654435761); b = Math.imul(b ^ c, 1597334677); }
    return 'q' + (a >>> 0).toString(36) + (b >>> 0).toString(36);
  };

  // ---- labels
  const CONTROL = 'input:not([type=hidden]),textarea,select,[role=combobox],[role=radio],[contenteditable=true],[contenteditable=""],button[aria-haspopup=listbox]';
  const context = (el, mine, skip) => {
    for (let n = up(el), k = 0; n && k < 6 && !/^(?:FORM|BODY|HTML|MAIN)$/.test(n.tagName); n = up(n), k++) {
      if ([...n.querySelectorAll(CONTROL)].some(o => !mine.has(o) && vis(o))) break;
      const t = textOf(n, skip) || (n.shadowRoot && (n.getAttribute('label') || n.getAttribute('aria-label'))) || '';
      if (/[\p{L}\p{N}]/u.test(t)) return {text: t.slice(0, 400), node: n};
    }
    return {text: ''};
  };
  const groupText = el => {
    const g = el.closest('fieldset,[role=group],[role=radiogroup]');
    if (!g) return '';
    return clean([...byIds(g, 'aria-labelledby').map(n => textOf(n)), g.getAttribute('aria-label') || '',
      textOf(g.querySelector(':scope > legend'))].join(' '));
  };
  // A chat asks one thing at a time: the newest message is the question.
  const chatAsk = el => {
    const chat = el.closest('[class*=chatbot i]');
    return chat && [...chat.querySelectorAll('[class*=botMsg i],[class*=botItem i]')].filter(m => vis(m) && textOf(m)).pop();
  };
  const labelOf = el => {
    const root = el.getRootNode();
    let nodes = byIds(el, 'aria-labelledby').filter(n => !el.contains(n) && textOf(n));
    if (!nodes.length) nodes = [...(el.labels || [])];
    if (!nodes.length && el.id) nodes = [...root.querySelectorAll('label[for="' + CSS.escape(el.id) + '"]')];
    let text = clean(nodes.map(n => textOf(n)).join(' '));
    const said = !text && chatAsk(el);
    if (said) { nodes = [said]; text = textOf(said); }
    if (!text) text = clean(el.getAttribute('aria-label'));
    if (!text && root.host) {
      const h = root.host;
      text = clean(h.getAttribute('label') || h.getAttribute('aria-label') ||
        (h.id && textOf(h.getRootNode().querySelector('label[for="' + CSS.escape(h.id) + '"]'))) || '');
    }
    if (!text) { const c = context(el, new Set([el])); text = c.text; if (c.node) nodes = [c.node]; }
    const hint = clean(el.placeholder || el.getAttribute('data-placeholder') || el.getAttribute('aria-placeholder'));
    return {text: text || hint, hint, nodes};
  };
  const starred = (text, nodes) => /[*\u2731\u2217]|\(required\)|\brequired$/i.test(text) ||
    nodes.some(n => /[*\u2731]/.test(css(n, '::after').content + css(n, '::before').content));

  // ---- controls -> items {el, kind, label, req, value(), options?}
  const inHeader = el => !!el.closest('header,footer,nav,[role=search],[role=searchbox]');
  const isCombo = el => el.tagName !== 'SELECT' && (el.getAttribute('role') === 'combobox' || el.getAttribute('aria-haspopup') === 'listbox' ||
    el.tagName === 'INPUT' && /^(?:list|both)$/.test(el.getAttribute('aria-autocomplete') || ''));
  const comboText = el => {
    const own = el.tagName === 'INPUT' ? clean(el.value) : clean(el.innerText);
    if (own && !EMPTY.test(own)) return own;
    for (let n = up(el), k = 0; n && k < 5; n = up(n), k++) {
      if ([...n.querySelectorAll(CONTROL)].some(o => o !== el && vis(o))) break;
      const hit = n.querySelector('[class*=singleValue i],[class*=single-value i],[class*=multiValue i],[class*=multi-value i],[data-automation-id=selectedItem]');
      if (hit && clean(hit.innerText)) return clean(hit.innerText);
    }
    return '';
  };
  const optionLabel = i => {
    const t = clean([...byIds(i, 'aria-labelledby'), ...(i.labels || [])].map(n => textOf(n)).join(' ')) || clean(i.getAttribute('aria-label'));
    if (t || i.tagName !== 'INPUT') return t || clean(i.innerText);
    return clean(i.nextSibling && i.nextSibling.textContent) || (i.value === 'on' ? '' : i.value);
  };
  const shown = i => vis(i) || [...(i.labels || [])].some(vis);
  const collect = () => {
    const items = [], groups = new Map();
    const add = (key, el) => { if (!groups.has(key)) groups.set(key, []); groups.get(key).push(el); };
    const keys = new WeakMap(); let n = 0;
    const idOf = o => { if (!keys.has(o)) keys.set(o, ++n); return keys.get(o); };
    for (const root of roots()) {
      for (const el of root.querySelectorAll(CONTROL)) {
        const t = (el.tagName === 'INPUT' ? el.type : '').toLowerCase();
        if (['hidden', 'password', 'file', 'submit', 'button', 'reset', 'image', 'search', 'range', 'color'].includes(t)) continue;
        if (el.disabled || el.getAttribute('aria-disabled') === 'true' || inHeader(el)) continue;
        if (t === 'radio' || el.getAttribute('role') === 'radio') {
          if (!shown(el)) continue;
          const box = el.closest('[role=radiogroup],fieldset');
          add('r' + idOf(root) + '|' + (el.name ? idOf(el.form || root) + el.name : idOf(box || up(el))), el);
        } else if (t === 'checkbox') {
          if (!shown(el)) continue;
          const box = el.closest('fieldset,[role=group],[data-automation-id$=CheckboxGroup]');
          const many = box && box.querySelectorAll('input[type=checkbox]').length > 1;
          add('c' + idOf(root) + '|' + (el.name && root.querySelectorAll('input[type=checkbox][name="' + CSS.escape(el.name) + '"]').length > 1
            ? idOf(el.form || root) + el.name : many && groupText(el) ? idOf(box) : idOf(el)), el);
        } else if (isCombo(el)) {
          if (!vis(el) || el.closest('[role=listbox],[class*=iti__]:not(.iti)') && !el.matches('.iti__tel-input')) continue;
          const l = labelOf(el);
          if (el.tagName === 'BUTTON' || el.getAttribute('role') === 'button') l.text = clean(l.text.replace(/\bselect one\b/ig, ''));
          items.push({el, kind: 'combo', ...l, value: () => comboText(el)});
        } else if (el.tagName === 'SELECT') {
          if (!vis(el)) continue;
          items.push({el, kind: 'select', ...labelOf(el), multi: el.multiple, options: [...el.options].map(o => ({text: clean(o.text), value: o.value, off: o.disabled, el: o})),
            value: () => { const o = el.selectedOptions[0]; return !el.value || !o || EMPTY.test(o.text) ? '' : el.value; }});
        } else if (el.isContentEditable && !/^(?:INPUT|TEXTAREA)$/.test(el.tagName)) {
          if (!vis(el)) continue;
          items.push({el, kind: 'rich', ...labelOf(el), value: () => clean(el.innerText)});
        } else if (/^(?:INPUT|TEXTAREA)$/.test(el.tagName)) {
          if (!vis(el) || el.readOnly) continue;
          items.push({el, kind: el.tagName === 'TEXTAREA' ? 'textarea' : 'text', ...labelOf(el), value: () => clean(el.value)});
        }
      }
      // A question answered with a pair of plain Yes / No buttons (Ashby).
      for (const b of root.querySelectorAll('button[type=button]')) {
        const pair = b.parentElement && [...b.parentElement.children];
        if (!pair || pair[0] !== b || !vis(b) || inHeader(b)) continue;
        const two = pair.filter(p => p.tagName === 'BUTTON');
        if (two.length !== 2 || !/^yes$/i.test(clean(two[0].innerText)) || !/^no$/i.test(clean(two[1].innerText)) || two[1].type !== 'button') continue;
        two.forEach(p => add('b' + idOf(up(b)), p));
      }
    }
    for (const [key, els] of groups) {
      const multi = key[0] === 'c' && els.length > 1;
      const skip = new Set(els.flatMap(i => [i, ...(i.labels || []), ...byIds(i, 'aria-labelledby')]));
      const options = els.map(i => ({text: optionLabel(i), value: i.value || i.getAttribute('data-value') || '', off: i.disabled, el: i}));
      const on = i => i.checked === true || /^true$/.test(i.getAttribute('aria-checked') || i.getAttribute('aria-pressed') || '') ||
        key[0] === 'b' && /\b(?:active|selected|pressed)\b|_active/i.test(i.className);
      const item = {el: els[0], els, options, multi, value: () => els.some(on) ? 'on' : '', on};
      if (key[0] === 'c' && !multi) {
        const l = labelOf(els[0]);
        items.push({...item, kind: 'check', ...l, options: []});
      } else {
        // The answers often sit next to their own words, so leave those words out of the question.
        const near = new Set([...skip, ...els.map(i => i.nextSibling).filter(s => s && s.nodeType === 3)]);
        const said = chatAsk(els[0]);
        const c = groupText(els[0]) ? {text: groupText(els[0])} : said ? {text: textOf(said, near), node: said} : context(els[0], new Set(els), near);
        items.push({...item, kind: multi ? 'checks' : 'radio', text: c.text, hint: '', nodes: c.node ? [c.node] : []});
      }
    }
    for (const it of items) {
      it.attrs = words([it.el.name || '', it.el.id || ''].join(' '));
      it.label = bare(it.text) || it.attrs;
      it.group = it.kind === 'radio' || it.kind === 'checks' ? '' : groupText(it.el);
      it.req = it.el.required === true || (it.els || []).some(e => e.required) || it.el.getAttribute('aria-required') === 'true' ||
        !!it.el.closest('[role=radiogroup][aria-required=true]') || starred(it.text, it.nodes || []);
      it.id = hash(fold(it.label) + '|' + it.kind + (it.kind === 'radio' || it.kind === 'checks' ? '|' + it.options.map(o => fold(o.text)).join('|') : ''));
    }
    return items;
  };

  // ---- choosing an option
  const LEVELS = [['doctor', /\b(?:ph ?d|doctor(?:ate|al)?)\b/], ['master', /\b(?:masters?|m ?tech|mba|mca|m ?sc|m ?e|post ?graduat(?:e|ion))\b/],
    ['bachelor', /\b(?:bachelors?|b ?tech|b ?e|bca|b ?sc|b ?com|bba|under ?graduate)\b/], ['associate', /\bassociates?\b/],
    ['diploma', /\bdiploma\b/], ['school', /\b(?:high school|secondary|hsc|ssc|ged|12th|10th|intermediate)\b/]];
  const level = s => { const hits = LEVELS.filter(([, rx]) => rx.test(fold(s))); return hits.length === 1 ? hits[0][0] : ''; };
  const range = (raw, unit) => {
    const t = String(raw).toLowerCase().replace(/[\u2013\u2014]/g, '-');
    const scale = unit === 'days' ? (/month/.test(t) ? 30 : /week/.test(t) ? 7 : 1) : /month/.test(t) && !/year|yr/.test(t) ? 1 / 12 : 1;
    const n = '(\\d+(?:\\.\\d+)?)';
    let m;
    if (/^\s*(?:immediate(?:ly)?|fresher|none|no experience)\b/.test(t)) return x => x === 0;
    if ((m = t.match(new RegExp(n + '\\s*(?:years?|yrs?|days?|months?|weeks?)?\\s*(?:-|to)\\s*' + n)))) return x => x >= m[1] * scale && x <= m[2] * scale;
    if ((m = t.match(new RegExp('(?:more than|over|above|greater than|>)\\s*' + n)))) return x => x > m[1] * scale;
    if ((m = t.match(new RegExp('(?:less than|under|below|<)\\s*' + n)))) return x => x < m[1] * scale;
    if ((m = t.match(new RegExp('(?:up ?to|within)\\s*' + n))) || (m = t.match(new RegExp(n + '\\s*(?:years?|yrs?|days?|months?|weeks?)?\\s+or less')))) return x => x <= m[1] * scale;
    if ((m = t.match(new RegExp(n + '\\s*(?:years?|yrs?|days?|months?|weeks?)?\\s*(?:\\+|(?:or|and) (?:more|above|over))')))) return x => x >= m[1] * scale;
    const all = t.match(/\d+(?:\.\d+)?/g);
    return all && all.length === 1 ? x => x === all[0] * scale : () => false;
  };
  const only = (opts, test) => { const hits = opts.filter(test); return hits.length === 1 ? hits[0] : null; };
  const choose = (options, want, fact) => {
    const opts = options.filter(o => !o.off && clean(o.text) && !EMPTY.test(o.text)), w = fold(want);
    if (!w || !opts.length) return null;
    const same = opts.filter(o => fold(o.text) === w);
    if (same.length) return same.length === 1 ? same[0] : null;
    let hit = only(opts, o => o.value && fold(o.value) === w);
    if (hit) return hit;
    if (/^(?:yes|no|true|false)$/.test(w)) {
      const rx = /^(?:yes|true)$/.test(w) ? /^(?:yes|true|y)\b/ : /^(?:no|false|n)\b/;
      return only(opts, o => rx.test(fold(o.text)));
    }
    if (fact === 'country' || fact === 'dial') {
      const C = DATA.country, code = '+' + C.dial;
      const name = t => fold(clean(t).replace(/\(?\+\s*\d[\d\s-]*\)?/g, ' '));
      return only(opts, o => C.names.includes(name(o.text)) || C.iso.includes(o.value.toLowerCase()) && !/^(?:yes|no)$/i.test(o.text)) ||
        (fact === 'dial' && C.dial ? only(opts, o => clean(o.text).replace(/\s/g, '') === code || o.value.replace(/\s/g, '') === code ||
          !/[a-z]/i.test(o.text) && clean(o.text) === C.dial) : null);
    }
    if (fact === 'degree' || fact === 'degree_level') { const l = level(want); return l ? only(opts, o => level(o.text) === l) : null; }
    if (fact === 'experience_years' || fact === 'notice_period_days') {
      const v = parseFloat(want), unit = fact === 'notice_period_days' ? 'days' : 'years';
      return isNaN(v) ? null : only(opts, o => range(o.text, unit)(v));
    }
    if (fact === 'city') {
      const first = opts.filter(o => fold(o.text.split(',')[0]) === w);
      const home = first.filter(o => DATA.country.names.some(n => (' ' + fold(o.text) + ' ').includes(' ' + n + ' ')) &&
        (!F.state || o.text.split(',').length < 3 || fold(o.text).includes(fold(F.state))));
      return home.length === 1 ? home[0] : first.length === 1 && !home.length ? first[0] : null;
    }
    return null;
  };

  // ---- what each field asks for
  const RULES = [
    ['first_name', /^f ?name$|^first$|\b(?:first|given|fore) ?names?\b/, 8], ['last_name', /^l ?name$|^last$|^surname\b|\b(?:last|family|sur) ?names?\b/, 8],
    ['full_name', /^(?:your |candidate |applicant |legal |complete )*name$|\b(?:full|your|candidate|applicant) (?:legal )?name\b/, 8],
    ['email', /\be ?mail\b/, 8], ['linkedin', /\blinked ?in\b/, 8], ['github', /\bgit ?hub\b/, 8],
    ['portfolio', /\b(?:portfolio|website|personal site|blog)\b/, 8],
    ['dial', /\b(?:country|phone|dial(?:ing|ling)?|isd|calling) code\b|^(?:phone )?country (?:phone )?code\b/, 6],
    ['phone', /\b(?:phone|mobile|telephone|contact number|cell|whatsapp)\b/, 8],
    ['postal_code', /\b(?:postal|postcode|zip|pin ?code)\b/, 6],
    ['notice_period_days', /\bnotice period\b/, 9], ['expected_ctc_inr', /\bexpected (?:annual )?(?:ctc|salary|compensation)\b/, 9],
    ['current_ctc_inr', /\bcurrent (?:annual )?(?:ctc|salary|compensation)\b/, 9],
    ['current_company', /\b(?:current|present|latest|most recent) (?:or \w+ )?(?:company|employer|organi[sz]ation)\b/, 8],
    ['current_title', /\b(?:current|present|latest|most recent) (?:or \w+ )?(?:job )?(?:title|role|designation|position)\b/, 8],
    ['experience_years', /\btotal\b.*\bexperience\b|^(?:work |professional |overall |relevant )*experience(?: in)?(?: years?| yrs?)?$|^(?:number of )?years? of (?:work |professional |overall |total )*experience$|^how many years of (?:work |professional |overall |total )*experience do you have$/, 12],
    ['earliest_start_date', /\b(?:start(?:ing)?|joining|available|availability) date\b|\bdate of joining\b|\bavailable (?:from|to start)\b|\bearliest\b.*\b(?:start|join)\b/, 9],
    ['city', /^(?:your |current |present |home |residential )*(?:city|town|location)\b/, 6],
    ['state', /^(?:your |current |home )*(?:state|province|region)\b/, 5], ['country', /^(?:your |current |home |residential |select )*country\b/, 6],
    ['graduation_year', /\b(?:graduation|passing|completion) year\b|\byear of (?:graduation|passing|completion)\b/, 7],
    ['field_of_study', /\b(?:major|field of study|speciali[sz]ation)\b/, 6],
    ['degree', /\b(?:degree|qualification|education level|level of education)\b/, 7], ['university', /\b(?:university|college|school|institution|institute)\b/, 6],
    ['gpa', /\b(?:c?gpa|percentage|grade)\b/, 6], ['cover_note', /\bcover (?:letter|note)\b|\bmessage to (?:the )?(?:hiring|recruit)/, 9],
    ['headline', /^(?:professional |profile |your )*(?:headline|summary|bio)\b/, 5],
  ];
  const AUTO = {'given-name': 'first_name', 'family-name': 'last_name', name: 'full_name', email: 'email', tel: 'phone', 'tel-national': 'phone',
    'tel-country-code': 'dial', 'address-level2': 'city', 'address-level1': 'state', country: 'country', 'country-name': 'country',
    'postal-code': 'postal_code', organization: 'current_company', 'organization-title': 'current_title'};
  const ATTR = {'first name': 'first_name', firstname: 'first_name', 'last name': 'last_name', lastname: 'last_name', 'full name': 'full_name',
    fullname: 'full_name', email: 'email', 'email address': 'email', phone: 'phone', 'phone number': 'phone', mobile: 'phone', country: 'country', city: 'city'};
  const NOT = {phone: /\btype\b|\bcode\b/, city: /\b(?:preferred|desired|job|work|relocat|company|office)/, country: /\b(?:citizen|birth|nationality|passport)/,
    experience_years: /\b(?:with|in (?!years)|using|on|as)\b/, notice_period_days: /\b(?:negotia|serving|buy|last|reason)/, email: /\bmanager/,
    university: /\b(?:name of|high) school\b/, current_title: /\breason/, current_company: /\b(?:reason|location|leave|leaving|size)/,
    degree: /\bcertif/, earliest_start_date: /\b(?:end|previous|employment)\b/, first_name: /\b(?:last|family|full)\b/};
  const factOf = it => {
    const auto = String(it.el.autocomplete || '').toLowerCase().split(/\s+/).pop();
    const texts = [bare(it.text), bare(it.hint)].filter(Boolean).map(fold);
    if (NOT_MINE.test(texts.join(' ') + ' ' + fold(it.group))) return '';
    for (const t of texts) {
      if (/\b(?:willing|open|able|ready|willingness) to relocate$|^relocat(?:e|ion)$/.test(t.replace(/ (?:for|if) (?:this|the|required|needed).*$/, ''))) return 'willing_to_relocate';
      if (YESNO_Q.test(t) || /\bplease (?:state|explain|describe)\b/.test(t)) return '';
    }
    if (AUTO[auto]) return AUTO[auto];
    for (const t of texts) {
      const size = t.split(' ').length;
      for (const [k, rx, max] of RULES) if (size <= max && rx.test(t) && !(NOT[k] && NOT[k].test(t))) {
        // "Location" inside a job or school entry is that entry's place, not the owner's home.
        if (/^(?:city|state|country|phone)$/.test(k) && /\b(?:experience|employment|education)\b/.test(fold(it.group))) return '';
        return k;
      }
    }
    const names = [it.el.name, it.el.id].map(a => fold(words(a)));
    return names.map(a => ATTR[a]).find(Boolean) || (texts.length ? '' : (RULES.find(([, rx]) => names.some(a => a && rx.test(a))) || [''])[0]);
  };
  const isDial = it => it.kind === 'select' && it.options.filter(o => /\+\s?\d/.test(o.text)).length > it.options.length / 2;
  let items = [];
  const phoneFor = it => {
    const P = DATA.phone, el = it.el;
    if (!P.national || P.national === P.full) return P.full;
    if (el.closest('.iti')) return P.full;
    if (/\btel-national\b/.test(el.autocomplete || '') || el.maxLength > 0 && el.maxLength < P.full.length || /\bwithout\b.*\bcode\b|\b10 digits?\b/.test(fold(it.text + ' ' + it.hint))) return P.national;
    const dial = items.find(o => o !== it && (o.fact === 'dial' || isDial(o)));
    if (!dial) return P.full;
    if (dial.value()) {
      const v = dial.kind === 'select' ? dial.el.selectedOptions[0].text + ' ' + dial.el.value : dial.value();
      return (v.match(/\d+/g) || []).includes(P.dial) || DATA.country.names.includes(fold(v.replace(/[+\d()]/g, ' '))) ? P.national : P.full;
    }
    return dial.kind === 'combo' && !tried.has(dial.id) ? null : P.full;
  };
  const saved = it => {
    const mine = new Set([it.label, it.text, it.hint, bare(it.hint), it.el.getAttribute('aria-label')].map(keyOf).filter(Boolean));
    const hits = new Set(DATA.answers.filter(a => a.key && mine.has(a.key)).map(a => a.answer));
    return hits.size > 1 ? null : hits.size ? [...hits][0] : undefined;
  };
  const truth = v => /^(?:true|yes|y|1)$/i.test(clean(v)) ? 'Yes' : /^(?:false|no|n|0)$/i.test(clean(v)) ? 'No' : '';
  // -> {value, from, fact} or null
  const answerFor = it => {
    if (it.id in DATA.drafts) return {value: DATA.drafts[it.id], from: 'draft', fact: it.fact};
    const s = saved(it);
    if (s === null) return null;
    if (s !== undefined) return {value: s, from: 'saved', fact: it.fact};
    const k = it.fact, t = fold(it.text + ' ' + it.hint);
    if (!k) return null;
    if (k === 'dial') return DATA.country.dial ? {value: it.kind === 'text' ? '+' + DATA.country.dial : F.country || '+' + DATA.country.dial, from: 'profile', fact: k} : null;
    let v = F[k];
    if (k === 'phone') v = isDial(it) ? F.country : F.phone ? phoneFor(it) : '';
    if (k === 'phone' && isDial(it)) return v ? {value: v, from: 'profile', fact: 'dial'} : null;
    if (k === 'degree' && it.options) v = F.degree || F.degree_level;
    if (!v) return null;
    if (k === 'willing_to_relocate') v = truth(v);
    if (/_ctc_inr$/.test(k)) {
      if (it.options && it.options.length || it.kind === 'combo' || /\b(?:usd|eur|gbp|aed|sgd|cad|aud|hourly|per hour|monthly|per month|month)\b|[$\u20ac\u00a3]/.test(t + ' ' + it.text)) return null;
      if (/\b(?:lakhs?|lacs?|lpa)\b/.test(t)) v = String(+(v / 100000).toFixed(2));
    }
    if (k === 'notice_period_days' && !(it.options && it.options.length) && it.kind !== 'combo') {
      const per = /\bmonths?\b/.test(t) ? 30 : /\bweeks?\b/.test(t) ? 7 : 1;
      if (v % per) return null;
      v = String(v / per);
      if (it.el.type !== 'number' && per === 1 && !/\bdays?\b/.test(t)) v += v === '1' ? ' day' : ' days';
    }
    return v ? {value: String(v), from: 'profile', fact: k} : null;
  };

  // ---- writing values
  const fire = (el, type, extra) => el.dispatchEvent(new (el.ownerDocument.defaultView[extra && extra.kind || 'Event'])(type, {bubbles: true, composed: true, ...extra}));
  const alnum = s => String(s).toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
  const write = (el, val) => {
    const W = el.ownerDocument.defaultView, proto = el.tagName === 'TEXTAREA' ? W.HTMLTextAreaElement : W.HTMLInputElement;
    Object.getOwnPropertyDescriptor(proto.prototype, 'value').set.call(el, val);
    fire(el, 'input', {kind: 'InputEvent', inputType: 'insertText', data: val});
  };
  const isoOf = v => {
    const s = clean(v);
    let m = s.match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (m) return m.slice(1);
    m = s.match(/^(\d{1,2})(?:st|nd|rd|th)? ([a-z]{3,9}),? (\d{4})$/i) || (m = s.match(/^([a-z]{3,9}) (\d{1,2}),? (\d{4})$/i)) && [m[0], m[2], m[1], m[3]];
    const mon = m ? 'janfebmaraprmayjunjulaugsepoctnovdec'.indexOf(m[2].slice(0, 3).toLowerCase()) / 3 + 1 : 0;
    return mon >= 1 && Number.isInteger(mon) ? [m[3], String(mon).padStart(2, '0'), m[1].padStart(2, '0')] : null;
  };
  const DATE_HINT = /\b(?:d{1,2}|m{1,2}|y{4})[\/.\- ](?:d{1,2}|m{1,2})[\/.\- ](?:d{1,2}|y{4})\b/i;
  const setText = (it, raw) => {
    const el = it.el;
    let val = String(raw);
    const hint = (it.hint + ' ' + it.text).match(DATE_HINT);
    if (/^(?:date|month)$/.test(el.type) || hint) {
      const d = isoOf(val);
      if (!d) return false;
      val = el.type === 'date' ? d.join('-') : el.type === 'month' ? d[0] + '-' + d[1]
        : hint[0].toLowerCase().replace(/y{4}/, d[0]).replace(/m{1,2}/, d[1]).replace(/d{1,2}/, d[2]);
    } else if (/^(?:time|week|datetime-local)$/.test(el.type)) return false;
    if (el.type === 'number') { const m = val.match(/^\s*(\d+(?:\.\d+)?)(?:\s*(?:days?|years?|yrs?|months?|weeks?))?\s*$/i); if (!m) return false; val = m[1]; }
    if (el.maxLength > 0 && val.length > el.maxLength) return false;
    if (el.list && el.list.options.length && !(val = (choose([...el.list.options].map(o => ({text: o.label || o.value, value: o.value})), val, it.fact) || {}).value)) return false;
    el.focus && el.focus({preventScroll: true});
    write(el, val);
    fire(el, 'change'); fire(el, 'blur', {kind: 'FocusEvent'}); fire(el, 'focusout', {kind: 'FocusEvent'});
    const got = alnum(el.value), want = alnum(val);
    if (got && (got === want || it.fact === 'phone' && got.length >= 7 && (want.endsWith(got) || got.endsWith(want)))) return true;
    if (got && el.value === val) return true;
    return false;
  };
  const setRich = (it, val) => {
    const el = it.el, d = el.ownerDocument;
    el.focus({preventScroll: true});
    try { d.getSelection().selectAllChildren(el); d.execCommand('insertText', false, val); } catch (_) {}
    if (alnum(el.innerText) !== alnum(val)) { el.textContent = val; fire(el, 'input', {kind: 'InputEvent', inputType: 'insertText', data: val}); }
    fire(el, 'blur', {kind: 'FocusEvent'}); fire(el, 'focusout', {kind: 'FocusEvent'});
    return alnum(el.innerText) === alnum(val);
  };
  // A click may only choose an answer. Anything that could send the form or leave the page is refused.
  const safeClick = el => {
    const host = el.closest('a,button,input') || el;
    if (host.tagName === 'A' && host.hasAttribute('href')) return false;
    if (host.tagName === 'BUTTON' && host.type === 'submit' && host.form) return false;
    if (host.tagName === 'INPUT' && /^(?:submit|image|button|reset|file)$/.test(host.type)) return false;
    return !/^(?:submit|apply|next|continue|save|send|finish|delete|sign in|log in)(?: (?:now|application|and continue))?$/i.test(clean(el.innerText || el.value));
  };
  const press = el => {
    if (!safeClick(el)) return false;
    for (const t of ['pointerdown', 'mousedown', 'pointerup', 'mouseup']) fire(el, t, {kind: t[0] === 'p' ? 'PointerEvent' : 'MouseEvent', cancelable: true, button: 0});
    el.click();
    return true;
  };
  const listOf = v => {
    if (/^\s*\[.*\]\s*$/s.test(v)) try { v = JSON.parse(v); } catch (_) {}  // a saved multiple choice is a JSON list
    return (Array.isArray(v) ? v : String(v).split(/\s*[,;]\s*/)).map(clean).filter(Boolean);
  };
  // true = filled, null = answered and nothing to change, false = could not
  const apply = (it, a) => {
    if (it.kind === 'select') {
      const picks = it.multi ? listOf(a.value).map(v => choose(it.options, v, a.fact)) : [choose(it.options, a.value, a.fact)];
      if (!picks.length || picks.some(p => !p)) return false;
      const W = it.el.ownerDocument.defaultView;
      if (it.multi) picks.forEach(p => { p.el.selected = true; });
      else Object.getOwnPropertyDescriptor(W.HTMLSelectElement.prototype, 'selectedIndex').set.call(it.el, picks[0].el.index);
      fire(it.el, 'input'); fire(it.el, 'change'); fire(it.el, 'blur', {kind: 'FocusEvent'});
      return picks.every(p => p.el.selected);
    }
    if (it.kind === 'radio') { const p = choose(it.options, a.value, a.fact); return !!p && press(p.el) && (it.on(p.el) || p.el.tagName === 'BUTTON'); }
    if (it.kind === 'check') {
      const yes = truth(a.value);
      return yes === 'No' ? null : yes === 'Yes' && press(it.el) && it.on(it.el);
    }
    if (it.kind === 'checks') {
      const picks = listOf(a.value).map(v => choose(it.options, v, a.fact));
      return picks.length > 0 && picks.every(Boolean) && picks.every(p => it.on(p.el) || press(p.el)) && picks.every(p => it.on(p.el));
    }
    return it.kind === 'rich' ? setRich(it, String(a.value)) : setText(it, a.value);
  };

  // ---- custom dropdowns open and close, so they run after the plain fields
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const optionsNow = (el, before) => {
    const lists = [...byIds(el, 'aria-controls'), ...byIds(el, 'aria-owns')];
    let nodes = lists.flatMap(l => [...l.querySelectorAll('[role=option]'), ...(l.matches('[role=listbox]') ? l.querySelectorAll('li:not([role])') : [])]);
    if (!nodes.some(vis)) nodes = find('[role=option],[role=listbox] li:not([role])').filter(o => !before.has(o));
    return nodes.filter(o => vis(o) && !o.querySelector('a[href]')).map(o => ({text: clean(o.innerText), value: o.getAttribute('data-value') || '', off: o.getAttribute('aria-disabled') === 'true', el: o}));
  };
  const settle = async (read, ms, old) => {
    let last = '';
    for (let t = 0; t < ms && live; t += 80) {
      await wait(80);
      const o = read(), sig = o.map(x => x.text).join('|');
      if (o.length && sig === last && sig !== old) return o;
      last = sig;
    }
    return read();
  };
  const isOpen = el => el.getAttribute('aria-expanded') === 'true';
  const runCombo = async it => {
    const el = it.el, a = answerFor(it), typable = el.tagName === 'INPUT' && !el.readOnly;
    if (!safeClick(el)) return false;
    const before = new Set(find('[role=option],[role=listbox] li').filter(vis));
    const read = () => optionsNow(el, before);
    el.focus && el.focus({preventScroll: true});
    press(el);
    if (typable && !isOpen(el)) { const box = el.closest('[class*=control i]'); if (box) fire(box, 'mousedown', {kind: 'MouseEvent', button: 0}); }
    let opts = await settle(read, 900);
    let hit = a && choose(opts, a.value, a.fact);
    if (opts.length && !hit) {  // long lists render only the rows in view
      let box = opts[0].el;
      while (box && !(box.scrollHeight > box.clientHeight + 8 && box.clientHeight > 40 && /auto|scroll/.test(css(box).overflowY))) box = box.parentElement;
      const seen = new Map(opts.map(o => [o.text, o]));
      for (let k = 0; box && k < 40 && live; k++) {
        const top = box.scrollTop;
        box.scrollTop = top + box.clientHeight * 0.8;
        if (box.scrollTop === top) break;
        await wait(50);
        read().forEach(o => seen.has(o.text) || seen.set(o.text, o));
      }
      opts = [...seen.values()];
      hit = a && choose(opts, a.value, a.fact);
      if (hit && !hit.el.isConnected) {
        for (box.scrollTop = 0; live; box.scrollTop += box.clientHeight * 0.8) {
          await wait(50);
          const now = read().find(o => o.text === hit.text), top = box.scrollTop;
          if (now) { hit = now; break; }
          if (top + box.clientHeight >= box.scrollHeight - 2) { hit = null; break; }
        }
      }
    }
    it.found = opts.length && opts.length <= 150 && !opts.some(o => o.text.length > 160) ? opts : [];
    const consent = opts.some(o => I_AGREE.test(fold(o.text)));
    if (consent) hit = null;
    if (a && !hit && typable && !consent) {
      const terms = [...new Set([String(a.value), ...(a.fact === 'dial' ? ['+' + DATA.country.dial] : [])])].slice(0, 2);
      for (const term of terms) {
        if (term.length > 80) break;
        const old = read().map(x => x.text).join('|');
        write(el, term);
        const now = await settle(read, 1800, old);
        hit = choose(now, a.value, a.fact);
        if (hit) break;
      }
    }
    if (hit && !kept(it) && live && probe().state === 'form' && press(hit.el)) {
      await wait(150);
      const now = fold(comboText(el)), want = fold(hit.text);
      if (now && (now === want || now.includes(want) || want.includes(now) && now.length > 1) || hit.el.getAttribute('aria-selected') === 'true') {
        fire(el, 'blur', {kind: 'FocusEvent'}); fire(el, 'focusout', {kind: 'FocusEvent'});
        return true;
      }
    }
    if (typable && el.value && !kept(it)) write(el, '');
    if (isOpen(el) && !typable) press(el);  // the same control closes its own list; Escape could close the whole dialog
    fire(el, 'blur', {kind: 'FocusEvent'}); fire(el, 'focusout', {kind: 'FocusEvent'});
    if (el.blur) el.blur();
    return false;
  };

  // ---- passes
  const started = Date.now(), path = location.pathname, touched = known instanceof WeakSet ? known : new WeakSet(), done = new WeakSet(), tried = new Set();
  const filledLabels = [];
  let live = true, busy = false, filled = 0, drafted = 0, passes = 0, timer = 0, last = {}, firstShown = false;
  // The owner's own answer to a listed question is the one thing that may go into a field he cleared, and only once:
  // the app runs the same script again for later taps.
  const used = spent instanceof Set ? spent : new Set(), own = !!DATA.own && !used.has(DATA.own);
  if (DATA.own) used.add(DATA.own);
  const kept = it => (it.els || [it.el]).some(e => touched.has(e)) && !(own && it.id in DATA.drafts && !done.has(it.el));
  let acting = false;  // our own click on an answer also makes a trusted change event
  const watchers = [], listening = new WeakSet();
  const mark = (el, colour, gap) => { const s = (el.offsetWidth < 4 && el.labels && el.labels[0] || el).style; s.outline = '2px solid ' + colour; s.outlineOffset = gap; };
  const finish = () => { live = false; clearTimeout(timer); watchers.forEach(o => o.disconnect()); };
  const ownerTyped = e => { if (e.isTrusted && !acting) { const t = e.composedPath()[0]; if (t) touched.add(t); } };
  const pass = () => {
    passes++;
    items = collect();
    items.forEach(it => seenIds.add(it.id));
    for (const it of items) it.fact = PRIVATE.test(fold(it.label)) ? '' : factOf(it);
    let missing = 0, firstMissing = null;
    const missingLabels = [], manual = [], questions = [], combos = [];
    // Phone numbers depend on the country selector beside them, so selectors go first.
    const order = [...items].sort((a, b) => (a.kind === 'select' ? 0 : 1) - (b.kind === 'select' ? 0 : 1));
    const open = new Map();
    for (const it of order) {
      const t = fold(it.label + ' ' + it.hint + ' ' + (it.kind === 'check' ? it.group : ''));
      if (it.value() || IGNORE.test(t)) continue;
      const asksConsent = /^(?:check|checks|radio|select|combo)$/.test(it.kind) && (
        CONSENT.test(t.replace(/\bauthori[sz](?:ed|ation) to work\b|\bwork authori[sz]ation\b/g, '')) ||
        I_AGREE.test(t) || (it.options || seenOptions.get(it.id) || []).some(o => I_AGREE.test(fold(o.text))));
      if (PRIVATE.test(t) || asksConsent) {
        if (it.req || asksConsent) manual.push({id: it.id, label: it.label.slice(0, 120), reason: asksConsent ? 'consent' : 'private'});
        continue;
      }
      const held = kept(it) || passes > 1 && it.el.ownerDocument.activeElement === it.el && it.kind !== 'combo' || done.has(it.el);
      if (it.kind === 'combo') {
        const key = it.id;
        if (!held && !tried.has(key) && combos.length < 25) { combos.push(it); continue; }
        it.found = seenOptions.get(key) || [];
      } else if (!held) {
        const a = answerFor(it);
        if (a) {
          if (it.fact === 'phone' && a.value == null) continue;
          acting = true;
          let ok;
          try { ok = apply(it, a); } finally { acting = false; }
          if (ok) {
            filled++; done.add(it.el);
            if (a.from === 'draft') drafted++;
            filledLabels.push(it.label.slice(0, 80));
            mark(it.el, a.from === 'draft' ? '#2563eb' : '#16a34a', '1px');
            continue;
          }
          if (ok === null) continue;
        }
      }
      open.set(it, true);
    }
    for (const it of items) {
      if (!open.has(it)) continue;
      const options = it.kind === 'combo' ? it.found : it.options || [];
      if (it.label && questions.length < 60 && !it.el.matches('[class*=captcha i]') && !(it.kind === 'check' && !it.req) && options.length <= 150) {
        const kind = {check: 'checkbox', checks: 'checkbox', rich: 'textarea', combo: options.length ? 'select' : 'text'}[it.kind] ||
          (it.kind === 'text' && /^(?:number|date|url|email|tel)$/.test(it.el.type) ? it.el.type : it.kind);
        const names = options.filter(o => !o.off && o.text && !EMPTY.test(o.text)).map(o => o.text.slice(0, 160));
        if (!questions.some(q => q.id === it.id) && (it.kind === 'check' || !/^(?:select|radio)$/.test(kind) || names.length))
          questions.push({id: it.id, label: it.label.slice(0, 400), kind, options: names, multi: !!it.multi, required: it.req,
            ...(it.el.maxLength > 0 ? {max_chars: it.el.maxLength} : {})});
      }
      if (!it.req) continue;
      missing++;
      mark(it.el, '#f59e0b', '2px');
      firstMissing = firstMissing || it.el;
      if (missingLabels.length < 8) missingLabels.push(it.label.slice(0, 60));
    }
    questions.sort((a, b) => b.required - a.required);
    const r = findResume();
    last = {missing, missingLabels, manual: manual.slice(0, 12), questions: questions.slice(0, 25),
      resume: r.how === 'found' ? {status: hasFile(r) ? 'already_attached' : 'needed', required: r.req} : {status: r.how === 'none' ? 'no_field' : 'unclear'}};
    if (firstMissing && !combos.length && !firstShown) { firstShown = true; firstMissing.scrollIntoView && firstMissing.scrollIntoView({behavior: 'smooth', block: 'center'}); }
    return combos;
  };
  const seenOptions = new Map(), seenIds = new Set();
  // For the app: bring one listed field (or 'resume') into view. Read-only, no focus and no click.
  const show = id => {
    const it = id === 'resume' ? null : collect().find(i => i.id === id), box = id === 'resume' ? findResume().box : null;
    const el = it ? (it.els || [it.el]).find(vis) || (it.el.labels && it.el.labels[0]) || it.el : box;
    if (!el) return false;
    el.scrollIntoView({behavior: 'smooth', block: 'center'});
    if (it) mark(it.el, '#f59e0b', '2px');
    return true;
  };
  // For the app, read-only. fresh: empty fields that appeared after this script stopped (the next step of the same page);
  // left: listed fields the owner has not filled in the meantime; resume: the resume field now holds a file.
  const peek = () => {
    if (probe().state !== 'form') return {};
    const empty = collect().filter(i => !i.value()), open = new Set(empty.map(i => i.id)), r = findResume();
    return {fresh: live ? 0 : new Set(empty.filter(i => !seenIds.has(i.id) && i.label && !IGNORE.test(fold(i.label)) &&
        !PRIVATE.test(fold(i.label)) && !(i.kind === 'check' && !i.req)).map(i => i.id)).size,
      left: [...(last.questions || []), ...(last.manual || [])].map(q => q.id).filter(id => open.has(id)),
      resume: r.how === 'found' && hasFile(r)};
  };
  const report = () => ({...surface, filled, ...last, filledLabels: filledLabels.slice(0, 40), drafted,
    pending: live && (busy || Date.now() - started < 1500), watching: live});
  const step = async first => {
    if (!live || busy) return;
    busy = true;
    try {
      if (location.pathname !== path || Date.now() - started > 20000 || passes > 24) return finish();
      if (!first) {
        surface = probe();
        if (surface.state !== 'form') return finish();
      }
      let combos = first || pass();
      for (let round = 0; combos.length && live && round < 4; round++) {
        for (const it of combos) {
          if (!live || !it.el.isConnected || kept(it) || it.value()) continue;
          tried.add(it.id);
          const a = answerFor(it);
          if (await runCombo(it)) {
            filled++; done.add(it.el);
            if (a.from === 'draft') drafted++;
            filledLabels.push(it.label.slice(0, 80));
            mark(it.el, a.from === 'draft' ? '#2563eb' : '#16a34a', '1px');
          } else seenOptions.set(it.id, it.found || []);
        }
        if (!live || location.pathname !== path) return finish();
        combos = pass();
      }
      watch();
    } catch (_) {
    } finally { busy = false; }
  };
  const later = ms => { clearTimeout(timer); timer = setTimeout(step, ms); };
  const watch = () => {
    for (const r of roots()) {
      if (listening.has(r)) continue;
      listening.add(r);
      if (r.nodeType === 9) for (const t of ['input', 'change']) r.addEventListener(t, ownerTyped, true);
      const o = new MutationObserver(() => { if (live && !busy) later(300); });
      o.observe(r, {childList: true, subtree: true, attributes: true, attributeFilter: ['hidden', 'disabled', 'aria-hidden', 'aria-disabled']});
      watchers.push(o);
    }
  };
  Object.defineProperty(window, '__nrCopilot', {value: Object.freeze({status: report, stop: finish, show, peek, touched, spent: used}), configurable: true, enumerable: false});
  watch();
  const combos = pass();
  if (combos.length) step(combos);
  // Fields shown by a class change or a slow script are not always seen as a mutation.
  for (const ms of [700, 2000, 4500, 9000, 15000]) setTimeout(() => { if (live && !busy) step(); }, ms);
  setTimeout(finish, 20500);
  return JSON.stringify(report());
})()"""

STATUS = r"""(() => {
  let fill = {}, resume;
  try { fill = window.__nrCopilot ? window.__nrCopilot.status() : {}; } catch (_) {}
  try { resume = window.__nrResume && window.__nrResume.status(); } catch (_) {}
  return JSON.stringify({state: 'none', filled: 0, missing: 0, ...fill, ...(resume ? {resume} : {})});
})()"""

# A function expression: the app calls it once with the base64 of the resume it downloaded.
RESUME = r"""(b64 => {
  const surface = (__GUARD__);
  const NAME = __NAME__, TYPE = __TYPE__, LIMIT = __LIMIT__;
  const out = (status, reason, extra) => JSON.stringify({status, reason: reason || '', pending: false, ...extra});
  if (surface.state !== 'form' && surface.state !== 'upload') return out('blocked', surface.state);
""" + SITE + COMMON + RESUME_FIND + r"""
  if (typeof b64 !== 'string' || !b64.startsWith('JVBER') || b64.length > LIMIT * 4 / 3 + 8) return out('failed', 'bad_file');
  const f = findResume();
  if (f.how !== 'found') return out(f.how === 'none' ? 'no_field' : 'unclear', f.how === 'none' ? 'no_resume_field' : 'several_file_fields');
  let before = null;
  try { before = window.__nrResume && window.__nrResume.status(); } catch (_) {}
  if (before && before.pending) return JSON.stringify(before);
  if (hasFile(f) && !(before && before.status === 'failed')) return out('already_attached', 'file_present');
  const accept = f.input.accept.toLowerCase().split(',').map(s => s.trim()).filter(Boolean);
  if (accept.length && !accept.some(a => ['.pdf', 'application/pdf', 'application/*', '*/*', '*'].includes(a))) return out('failed', 'pdf_not_accepted');
  const chain = [];
  for (let n = f.box, k = 0; n && k < 6 && !/^(?:BODY|HTML)$/.test(n.tagName); n = up(n), k++) chain.push(n);
  const area = () => chain.find(n => n.isConnected) || document.body;
  const ERR = /\b(?:error|failed|failure|too large|too big|exceeds?|invalid|unsupported|not supported|not allowed|try again|unable|could ?n.?t|corrupt)\b/i;
  const errors = () => {
    const near = [...area().querySelectorAll('[role=alert],[class*=error i],[class*=invalid i],[aria-live]'), ...find('[role=alert],[role=status]')];
    return near.filter(vis).map(n => clean(n.innerText)).filter(t => t && ERR.test(t));
  };
  const known = new Set(errors());
  const names = () => { const t = fold(textOf(area(), null, 'script,style,svg')); return t.split(fold(NAME)).length + t.split(fold(NAME.replace(/\.\w+$/, '').slice(0, 14))).length; };
  const shownBefore = names();
  try {
    const W = f.input.ownerDocument.defaultView, raw = atob(b64), bytes = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
    const dt = new W.DataTransfer();
    dt.items.add(new W.File([bytes], NAME, {type: TYPE, lastModified: Date.now()}));
    f.input.files = dt.files;
  } catch (_) { return out('failed', 'browser_refused'); }
  b64 = '';
  if (f.input.files.length !== 1 || !f.input.files[0].size) return out('failed', 'browser_refused');
  let now = {status: 'attaching', reason: '', pending: true, name: NAME};
  Object.defineProperty(window, '__nrResume', {value: Object.freeze({status: () => now}), configurable: true, enumerable: false});
  for (const t of ['input', 'change']) f.input.dispatchEvent(new (f.input.ownerDocument.defaultView.Event)(t, {bubbles: true, composed: true}));
  const start = Date.now();
  const check = () => {
    const age = Date.now() - start, bad = errors().find(t => !known.has(t)), box = area();
    const working = [...box.querySelectorAll('[role=progressbar],[aria-busy=true],[class*=spinner i],[class*=uploading i]')].some(vis) ||
      /\b(?:uploading|processing|parsing)\b/i.test(textOf(box, null, 'script,style,svg'));
    const set = (status, reason, extra) => { now = {status, reason, pending: false, name: NAME, ...extra}; };
    if (bad) { set('failed', 'page_error', {message: bad.slice(0, 160)}); return; }
    if (!working && (names() > shownBefore || /\b(?:uploaded successfully|upload(?:ed)? complete|successfully uploaded|attached successfully)\b/i.test(textOf(box)))) set('uploaded', 'page_confirmed');
    else if (!working && age > 3000) f.input.isConnected && f.input.files.length ? set('attached', 'file_selected') : set('failed', 'page_cleared_file');
    else if (age > 30000) set('unconfirmed', 'still_uploading');
    if (age < 31000) setTimeout(check, 250);
  };
  setTimeout(check, 150);
  return JSON.stringify(now);
})"""
