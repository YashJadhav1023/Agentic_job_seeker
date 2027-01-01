"""JavaScript that the phone Copilot runs inside the employer's page (see copilot.py for the contract).

Every script starts with the page check (SURFACE) and stops unless the page is the verified job. Only values in the
placeholders below are ever inserted, always as JSON. The scripts change form fields only: they never press Submit, Apply,
Next or Save, and never tick a consent box. A click is used solely to choose an answer (radio, checkbox, list option).
"""
from career_apply_js import CHOSEN_EVENT, UNFOLD_JS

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

# What the owner touches is known from the moment the page was checked, not only from the first tap on Autofill.
WATCH = r"""
  if (!window.__nrOwner) {
    // from: nobody had touched the page when the watching began, so every later look knows what the owner changed.
    const owner = {touched: new WeakSet(), acting: false, from: !!navigator.userActivation && !navigator.userActivation.hasBeenActive};
    for (const t of ['input', 'change']) document.addEventListener(t, e => { if (e.isTrusted && !owner.acting) { const el = e.composedPath()[0]; if (el) owner.touched.add(el); } }, true);
    // at: when he last typed or tapped. box: where the cursor stands when no script of ours put it there.
    owner.follow = root => { root.addEventListener('keydown', e => { if (e.isTrusted) owner.at = Date.now(); }, true);
      root.addEventListener('pointerdown', e => { if (e.isTrusted) owner.at = Date.now(); }, true);
      root.addEventListener('input', e => { if (e.isTrusted && !owner.acting) owner.at = Date.now(); }, true);
      root.addEventListener('focusin', e => { if (!owner.moving) owner.box = e.composedPath()[0]; }, true); };
    owner.follow(document);
    Object.defineProperty(window, '__nrOwner', {value: owner, configurable: true, enumerable: false});
  }
"""

# The words of a label for the table lookup and for the line sent to the server. question_meaning.py has the same three
# functions; tests/fixtures/quick_key_cases.json is the test of both.
LABELS = r"""
  const INVISIBLE = /[\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]/g;
  const tidy = s => String(s == null ? '' : s).normalize('NFKC').replace(INVISIBLE, '').replace(/\s+/g, ' ').trim();
  const quickKey = s => String(s == null ? '' : s).replace(INVISIBLE, '').normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase()
    .replace(/\((?:required|mandatory|optional)\)/g, ' ').replace(/[^\p{L}\p{N}+#]+/gu, ' ').trim();
  const joinLabel = (section, entry, question, hint, now) => {
    const gt = s => tidy(s).replaceAll('>', '\u203a'), bar = s => tidy(s).replaceAll('|', '\u00a6');
    section = bar(gt(section));
    const where = entry && !new RegExp('(?:^|[^0-9])' + entry + '$').test(section) ? (section || 'Entry') + ' ' + entry : section;
    return (where ? where + ' > ' : '') + gt(question) + (tidy(hint) ? ' | ' + bar(hint) : '') + (tidy(now) ? ' | now: ' + bar(now) : '');
  };
"""

FILL = r"""(() => {
  const probe = () => (__GUARD__);
""" + SITE + COMMON + RESUME_FIND + LABELS + r"""
  // What the owner touched and what we wrote stays known to every later script on this page.
  let spent, wroteAt, agreed, asked, ids, given;
  try { ({spent, wroteAt, agreed, asked, ids, given} = window.__nrCopilot); window.__nrCopilot.stop(); } catch (_) {}
  // Which control each id was given to. of: control -> its description, number and id; twice: descriptions that more than one
  // control had; told: id -> the question as it was listed.
  if (!(ids && ids.of instanceof WeakMap)) ids = {of: new WeakMap(), twice: new Set(), told: new Map(), page: Math.random(), n: 0};
  const toldBefore = new Map(ids.told);
  let surface = probe();
  if (surface.state !== 'form') return JSON.stringify({...surface, filled: 0, missing: 0});
""" + WATCH + r"""
  const owner = window.__nrOwner;
  // quick: the server's answers to labels that need no further reading. drafts: the server's answers to fields listed
  // before; questions: the question each of them answers, as it was listed. also: other full spellings of the same answer,
  // for lists that are only read while typing. The page script decides nothing about the meaning of a question; it only
  // compares complete texts.
  const DATA = __DATA__;
  const NEUTRAL = new Set(DATA.neutral), IDENTITY = new Set(DATA.identity), STEADY = new Set(DATA.steady), KNOWN = new Set(DATA.known), SURNAME = new Set(DATA.surname), OTHERS = new RegExp(DATA.others, 'i');

  // ---- words that decide what must stay with the owner
  const PRIVATE = /\b(?:pass ?word|pass ?code|otp|one ?time|verification code|security code|(?:re)?captcha|""" + ID_WORDS + r"""|form ?16|bank account|account number|ifsc|iban|cvv|card number|date of birth|birth ?date|birthday|dob|mother s maiden|signature)\b/;
  const CONSENT = /\b(?:agree|agreement|consent|acknowledge|certify|attest|accurate|true and|read and understood|understand|gdpr|polic(?:y|ies)|confirm|declare|declaration|authori[sz]e|privacy|terms|newsletter|marketing|promotions?|promotional|subscribe|sms|text messages?|whatsapp (?:updates|messages)|talent (?:community|network|pool)|contact me|future (?:jobs|roles|openings|opportunities)|updates|communications|notify|alerts?|remember me|opt in|undertake|permission)\b/;
  // Any choice worded as the owner's own agreement, whatever the question above it says.
  const I_AGREE = /^(?:yes )?(?:i|we)(?: hereby| do| have)?(?: not)? (?:agree|accept|consent|acknowledge|authori[sz]e|certify|confirm|declare|read)\b|\bby (?:tick|check|click|select|submit)/;
  const EMPTY = /^(?:[-\u2013\u2014.\s]*|[-\s]*(?:please |kindly )?(?:select|choose|pick|start typing|type to|search|none selected|no selection)\b.*)$/i;

  const bare = s => clean(String(s || '').replace(/[*\u2731\u2217]|\((?:required|optional|mandatory)\)|\brequired\b\s*$/gi, ' '));
  const hash = s => {
    let a = 0xdeadbeef, b = 0x41c6ce57;
    for (let i = 0; i < s.length; i++) { const c = s.charCodeAt(i); a = Math.imul(a ^ c, 2654435761); b = Math.imul(b ^ c, 1597334677); }
    return 'q' + (a >>> 0).toString(36) + (b >>> 0).toString(36);
  };

  // ---- the page, read by the same text as on the server (page_reader_js.py), once for every document of this form
  const READ = (window, document) => {
    const {location, CSS, NodeFilter, scrollX, scrollY, history} = window, getComputedStyle = (...a) => window.getComputedStyle(...a);
    return (__READER__)();
  };
  const CONTROL = 'input:not([type=hidden]),textarea,select,[role=combobox],[role=radio],[contenteditable=true],[contenteditable=""],button[aria-haspopup=listbox]';
  const docsNow = () => roots().filter(r => r.nodeType === 9 && !(r !== document && (r.designMode === 'on' || r.body && r.body.isContentEditable)));
  const placed = f => { const around = f.doc === document ? '' : aroundFrame(f.doc, f.sends);
    return around ? f.list.map(c => neutral(c.d.section) ? {...c, d: {...c.d, section: around}} : c) : f.list; };
  // Fields of the application only. Two forms that look alike: nobody can say which one is meant, so nothing is filled.
  const readAll = () => {
    const found = docsNow().map(doc => {
      const got = READ(doc.defaultView, doc), score = Math.max(-99, ...((got.best || {}).scores || []).map(s => s.score));
      return {doc, ...got, score, sends: !!doc.querySelector('button:not([type=button]),input[type=submit],input[type=image],button[type=button],[role=button]')};
    }).filter(f => f.list.length);
    const whole = found.filter(f => f.sends).sort((a, b) => b.score - a.score), top = whole[0];
    const twin = whole.length > 1 && top.score - whole[1].score < 1;
    return found.filter(f => !top || f === top || !f.sends && f.score > 0 || twin && f === whole[1])
      .flatMap(f => placed(f).map(c => ({...c, tie: twin && f.sends || c.d.chosen === null, wrote: f.wrote})));
  };

  const isOn = i => i.checked === true || /^true$/.test(i.getAttribute('aria-checked') || i.getAttribute('aria-pressed') || i.getAttribute('aria-selected') || i.getAttribute('data-selected') || '') ||
    /^(?:active|selected|checked)$/i.test(i.getAttribute('data-state') || '') || i.type !== 'radio' && i.type !== 'checkbox' && /(?:^|[\s_-])(?:active|selected|pressed|checked)(?:$|[\s_-])/i.test(typeof i.className === 'string' ? i.className : '');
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
  const attrName = el => words([el.getAttribute('name') || '', el.id || ''].join(' ')).replace(/\b[a-z]*\d[\w]*\b/gi, ' ').trim();
  const collect = () => {
    const items = [], groups = new Map();
    for (const {d, el, box, members, tie} of readAll()) {
      const t = (d.type || '').toLowerCase();
      if (d.chosen === false || d.seen === false || d.trap || d.kind === 'file' || t === 'password' || t === 'color' || el.closest('[class*=captcha i]')) continue;
      const it = {d, el, box: box || el, els: members || null, tie, need: d.need, req: d.need === 'yes', multi: !!d.multi, options: [], hint: d.hint || '', state: d.state || 'ok'};
      const opts = (els, texts) => els.map((e, k) => ({text: clean(texts[k]), value: e.value || e.getAttribute('data-value') || '', off: !!e.disabled, el: e}));
      if (d.widget === 'editor_frame') {
        it.kind = 'rich'; it.el = el.contentDocument.body; it.value = () => clean(it.el.innerText);
      } else if (d.kind === 'unknown') {
        it.kind = 'unknown'; it.value = () => clean(String(d.value || '')) || (d.checked ? 'on' : '');
      } else if (d.kind === 'radio') {
        it.kind = 'radio'; it.options = opts(members, d.options.map(o => o.text)); it.on = isOn;
        it.value = () => { const o = it.options.find(o => isOn(o.el)); return o ? o.text || 'on' : ''; };
      } else if (d.kind === 'checkbox' && d.group_key) {
        const key = [d.form_id, d.section, d.entry, d.group_key].join('\u001f');
        const g = groups.get(key) || it, one = {text: clean(d.question || d.label), value: el.value || '', off: !!el.disabled, el};
        g.options.push(one);
        if (g !== it) { g.req = g.req || it.req; g.els.push(el); continue; }
        groups.set(key, it); it.kind = 'checks'; it.multi = true; it.els = [el]; it.on = isOn; it.question = d.group;
        it.value = () => it.options.filter(o => isOn(o.el)).map(o => o.text || 'on').join(', ');
      } else if (d.kind === 'checkbox') {
        it.kind = 'check'; it.els = [el]; it.on = isOn; it.value = () => isOn(el) ? 'Yes' : '';
      } else if (el.tagName === 'SELECT') {
        it.kind = 'select'; it.multi = el.multiple;
        it.options = [...el.options].map((o, k) => ({text: clean(o.text), value: o.value, off: o.disabled || !!(d.options[k] || {}).placeholder, el: o}));
        it.value = () => it.options.filter(o => o.el.selected && !o.off && o.text && !EMPTY.test(o.text)).map(o => o.text).join(', ');
      } else if (d.kind === 'select') {
        it.kind = 'combo'; it.found = d.role === 'listbox' ? d.options.filter(o => !o.placeholder).map(o => ({text: clean(o.text), value: o.value})) : [];
        it.value = () => { const now = comboText(el); return !now || EMPTY.test(now) || !d.value && (now === clean(d.placeholder) || fold(now) === fold(d.question) || now === it.shown) ? '' : now; };
        it.shown = d.value ? '' : comboText(el);
      } else if (d.widget === 'contenteditable') {
        it.kind = 'rich'; it.value = () => clean(el.innerText);
      } else if (d.suggest && d.suggest.how !== 'datalist') {
        it.kind = 'combo'; it.found = []; it.value = () => comboText(el);
      } else {
        it.kind = d.kind === 'textarea' ? 'textarea' : 'text';
        if (d.suggest) it.list = d.suggest.options.map(o => ({text: clean(o), value: o}));
        it.value = () => clean(el.value);
      }
      items.push(it);
    }
    // The list of country codes right before a box: the box takes the number without the code.
    const codes = it => /^(?:select|combo)$/.test(it.kind) && (/\b(?:phone|country|calling|dial(?:l?ing)?|isd|std)(?: \w+)? code\b/.test(fold(it.d.question)) ||
      it.options.length > 1 && it.options.filter(o => /^\+\d|\+\d{1,4}\)?$/.test(o.text)).length * 2 > it.options.length);
    items.forEach((it, k) => { const b = items[k - 1]; it.codeBox = b; it.codeBefore = !!b && it.kind === 'text' && !it.role && b.d.section === it.d.section && b.d.entry === it.d.entry && codes(b) &&
      (it.d.type === 'tel' || /\b(?:phone|mobile|number|telephone)\b/.test(fold(it.d.question))); });
    const seen = new Set();
    for (const it of items) {
      const d = it.d;
      it.label = bare(it.question || d.question) || bare(attrName(it.el)) || (it.req ? 'A field without a name' : '');
      it.unnamed = !bare(it.question || d.question);
      it.role = ((d.parts || []).find(p => p.i === d.i) || {}).role || '';
      it.plain = neutral(d.section) || quickKey(d.section) === quickKey(it.label);  // a box around the question alone repeats it
      const at = [it.plain ? '' : fold(d.section), d.entry > 1 ? d.entry : '', fold(it.label), it.kind, it.role, it.kind === 'radio' || it.kind === 'checks' ? it.options.map(o => fold(o.text)).join('|') : ''].join('|');
      it.at = at;
      if (seen.has(at)) ids.twice.add(at);
      seen.add(at);
    }
    // One description on one control names it on every page load. Controls that look the same are told apart by the control
    // itself: such an id is never given to another one, also not when a box is added, removed or drawn again.
    // The number of such a box in its name stays with it too.
    const known = it => { const was = ids.of.get(it.el); return was && was.at === it.at ? was : null; }, taken = new Map();
    for (const it of items) taken.set(it.at, new Set([...(taken.get(it.at) || []), ...(known(it) ? [known(it).nth] : [])]));
    for (const it of items) {
      let was = known(it);
      if (!was) {
        let nth = 1;
        while (taken.get(it.at).has(nth)) nth++;
        taken.get(it.at).add(nth);
        was = {at: it.at, nth, id: ids.twice.has(it.at) ? hash([it.at, ids.page, ++ids.n].join('#')) : hash(it.at)};
        ids.of.set(it.el, was);
      }
      it.id = was.id;
      it.entry = it.d.entry || (was.nth > 1 ? was.nth : 0);
    }
    return items;
  };
  // A heading that says nothing about whose data the block holds. The words come from the server; the title of this job is one too.
  // Only the whole title: a word of it ("Emergency" of "Emergency Nurse") can name somebody else's block.
  const titleKey = quickKey(TITLE), elsewhere = new RegExp(DATA.elsewhere, 'iu');
  const ofOthers = s => OTHERS.test(fold(s)) || elsewhere.test(clean(s));
  const neutral = section => { const s = ' ' + quickKey(section) + ' ';
    return !(titleKey && s.trim() === titleKey && !titleKey.includes(' ') && ofOthers(section)) && (titleKey ? s.replace(' ' + titleKey + ' ', ' ') : s).split(' ').every(w => !w || /^\d+$/.test(w) || NEUTRAL.has(w)); };
  // A frame stands under a heading of the page around it. sends: it has a button of its own, so it may be a whole form and
  // only a heading about somebody else counts. The same for the title of the page (h1).
  const aroundFrame = (doc, sends) => {
    const frame = doc.defaultView && doc.defaultView.frameElement;
    if (!frame) return '';
    const own = [frame.getAttribute('aria-label'), frame.title, ...byIds(frame, 'aria-labelledby').map(n => textOf(n))].map(clean).find(t => t && ofOthers(t));
    const head = [...frame.getRootNode().querySelectorAll('h1,h2,h3,h4,h5,h6,legend,[role=heading]')].filter(h => vis(h) && h.compareDocumentPosition(frame) & 4).filter(h => textOf(h)).pop(), above = head ? textOf(head) : '';
    return (own || (sends || head && head.tagName === 'H1' ? ofOthers(above) : !neutral(above)) && (own || above) || aroundFrame(frame.ownerDocument, sends) || '').slice(0, 120);
  };

  // ---- the line the server reads: "Reference 1 > Name | as on ID | now: Asha Rao"
  const wireLabel = (it, now) => {
    const d = it.d, notes = [], say = (name, v) => { if (clean(v)) notes.push(name + ': ' + clean(v).replaceAll('|', ' ')); };
    if (clean(d.hint)) notes.push(clean(d.hint).slice(0, 160));
    say('unit', d.unit); say('format', d.format); say('after', (d.parent || '').slice(0, 100));
    if (it.role) notes.push('part: ' + it.role + ' (' + d.parts.map(p => p.role).join('/') + ')');
    if (it.unnamed) say('autocomplete', d.autocomplete || 'none');
    else if (it.codeBefore || /\btel-national\b/.test(d.autocomplete || '')) say('autocomplete', 'tel-national');
    // The boxes beside it, only when they can change whose answer is asked for.
    const peers = (d.peers || []).map(bare).filter(p => fold(p) !== fold(it.label) && !PRIVATE.test(fold(p))), odd = peers.filter(p => OTHERS.test(fold(p)) || SURNAME.has(quickKey(p)) && /\bname\b/.test(fold(it.label)));
    it.odd = [];
    const named = peers.filter(p => IDENTITY.has(quickKey(p))), plainForm = named.length || peers.every(p => KNOWN.has(quickKey(p)));
    if (peers.length && it.label.split(' ').length < 5 && !STEADY.has(quickKey(it.label)) && !OTHERS.test(fold(it.label)) && (odd.length || !plainForm)) {
      const short = p => p.slice(0, 60).replaceAll(';', ',');
      it.odd = odd.slice(0, 5).map(p => tidy(short(p)).replaceAll('|', '\u00a6'));
      notes.push('beside: ' + [...new Set([...odd, ...named, ...peers])].slice(0, 5).map(short).join('; '));
    }
    const place = it.plain && it.entry < 2 ? '' : d.section;
    return joinLabel(place, place || it.entry > 1 ? it.entry : 0, it.label.slice(0, 300), notes.join(' | '), clean(now).slice(0, 120)).slice(0, 900);
  };

  // The question in words for a person, without the notes for the server.
  const spoken = it => { const place = it.plain && it.entry < 2 ? '' : it.d.section;
    return (joinLabel(place, place || it.entry > 1 ? it.entry : 0, it.label.slice(0, 300), '', '').replace(' > ', ': ') + (it.role ? ' (' + it.role + ')' : '')).slice(0, 400); };

  // ---- choosing an option: the same text, and only one of them
  const only = (opts, test) => { const hits = opts.filter(test); return hits.length === 1 ? hits[0] : null; };
  const chooseOne = (options, want) => {
    const opts = options.filter(o => !o.off && clean(o.text) && !EMPTY.test(o.text)), w = clean(want).slice(0, 160);
    if (!w) return null;
    const same = opts.filter(o => o.text.slice(0, 160) === w);
    if (same.length) return same.length === 1 ? same[0] : null;
    const signs = s => fold(String(s).replace(/[+#%<>]/g, c => ' ' + c.charCodeAt(0) + 'z '));
    return only(opts, o => signs(o.text) === signs(w));
  };
  const choose = (options, a) => { for (const want of [a.value, ...(a.also || [])]) { const hit = chooseOne(options, want); if (hit) return hit; } return null; };

  // ---- the answer of the server for this field, or null
  // quickKey drops the signs that make another question of it ("Expected salary (\u20ac)"): such a label is for the server.
  const instant = it => {
    const d = it.d;
    if (it.tie || it.unnamed || [...it.label].some(c => DATA.signs.includes(c)) || it.codeBefore || d.chosen !== true || !it.plain || it.entry > 1 || it.role || d.unit || d.format || d.parent || d.hint || it.multi || it.list || it.state !== 'ok') return null;
    if (!/^(?:text|textarea|select|radio)$/.test(it.kind) || it.kind === 'text' && !/^(?:text|email|tel|url|)$/.test(d.type || '')) return null;
    const key = quickKey(it.label), hit = Object.hasOwn(DATA.quick, key) ? DATA.quick[key] : null, peers = (d.peers || []).map(quickKey).filter(p => p !== key);
    if (!hit || peers.some(p => OTHERS.test(p)) || hit.topic === 'name' && peers.some(p => SURNAME.has(p)) || peers.length && !STEADY.has(key) && !peers.some(p => IDENTITY.has(p)) && !peers.every(p => KNOWN.has(p))) return null;
    if (it.options.length ? !chooseOne(it.options, hit.value) : it.el.maxLength > 0 && it.el.maxLength < hit.value.length) return null;
    return {value: hit.value, from: 'profile'};
  };
  // An answer belongs to one control AND to the question that was asked there: the same words in the same place, with the
  // same hint, unit, format and part. When any of it is different or unknown the answer is not used and the field stays
  // listed. Not compared: the value in the box, and neighbours that do not change whose answer is asked for.
  const terms = label => tidy(label).replace(/ \| now: [^|]*$/, '').split(/\s[|\u00a6]\s/).filter((x, k) => !k || !x.startsWith('beside: ')).join(' | ');
  const answered = it => {
    if (!Object.hasOwn(DATA.drafts, it.id)) return false;
    const q = Object.hasOwn(DATA.questions, it.id) ? DATA.questions[it.id] : toldBefore.get(it.id), now = wireLabel(it, '');
    return typeof q === 'string' && terms(q) === terms(now) && (own || it.odd.every(p => q.includes(p)));  // odd: a box beside it that changes whose answer is asked for
  };
  // The number without its code is right only beside his own code.
  const codeFits = it => {
    const b = it.codeBox, now = b.value(), digits = now.match(/\+\s?(\d{1,4})/) || now.match(/^(?:00)?(\d{1,4})$/), a = draft(b);
    return !DATA.dial || !!now && (digits ? digits[1] === DATA.dial : !!a && holds(b, a));
  };
  // What the owner said about one control is not said about a later one that asks in the same words ("Save and add another").
  const forAnother = it => !!DATA.own && given.has(it.id) && given.get(it.id) !== it.el;
  const draft = it => !it.tie && answered(it) && !forAnother(it) && (own || (!it.role || partsReady(it)) && (!it.codeBefore || codeFits(it))) ? {value: DATA.drafts[it.id], also: DATA.also[it.id], from: 'draft'} : null;
  // A date in three boxes: all of them or none.
  const partsReady = it => { const all = new Set(it.d.parts.map(p => p.i)), mine = items.filter(o => all.has(o.d.i) && o.el.ownerDocument === it.el.ownerDocument); return mine.length === all.size && mine.every(answered); };
  let items = [];

  // ---- what stands in the field already
  const alnum = s => String(s).toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
  // Does the box show the value that was written, only drawn in its own way? Spaces, letter case, "https://", the separators of
  // a number or a date and the country code of his own phone may differ. A sign that makes another value of it may not get
  // lost: 6.5 is not 65, a+b@x.org is not ab@x.org, +91 98... is not +1 98...
  const amount = s => {  // "6,50,000" and "650.000" -> 650000, "8,5" -> 8.5, "6,500.00" -> 6500
    const m = clean(s).replace(/^(?:\u20b9|rs\.?|inr)\s*|\s*(?:\u20b9|inr|\/-)$/gi, '').replace(/[\s'\u2019]/g, '');
    if (!/^\d[\d.,]*$/.test(m)) return NaN;
    const cut = Math.max(m.lastIndexOf('.'), m.lastIndexOf(',')), tail = m.length - cut - 1;
    return cut < 0 ? +m : tail === 3 ? +m.replace(/[.,]/g, '') : +(m.slice(0, cut).replace(/[.,]/g, '') + '.' + m.slice(cut + 1));
  };
  const shows = (got, want) => {
    const flatten = s => clean(s).toLowerCase().replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"').replace(/\s/g, ''), g = flatten(got), w = flatten(want), num = s => s.replace(/\D/g, '');
    if (!g || !w) return false;
    if (g === w) return true;
    if (/^\d+(?:\.\d+)?$/.test(w)) return amount(got) === +w || /^0?\d+$/.test(g) && +g === +w || /^\d{7,}$/.test(w) && /^[\d()-]+$/.test(g) && num(g) === w || /^\d{7,}$/.test(w) && !!DATA.dial && /^\+[\d()-]+$/.test(g) && num(g) === DATA.dial + w;
    if (/^\+[\d()./-]{7,}$/.test(w)) return /^\+?[\d()./-]+$/.test(g) && (num(g) === num(w) || !g.startsWith('+') && !!DATA.dial && w.replace(/^\+/, '').startsWith(DATA.dial) && num(g).replace(/^0/, '') === num(w).slice(DATA.dial.length));
    if (/^\d[\d./-]+$/.test(w)) return /^\d[\d./-]+$/.test(g) && num(g) === num(w);
    const link = s => s.replace(/^https?:\/\//, '').replace(/^www\./, '').replace(/\/$/, '');
    return /[./]/.test(w) && !w.includes('@') && link(g) === link(w);
  };
  const alike = (a, b) => shows(a, b) || shows(b, a);
  const ours = it => { const now = it.value(), was = wroteAt.get(it.el), ok = agreed.get(it.id); return !!now && (was !== undefined && alike(now, was) || ok !== undefined && alike(now, ok)); };
  const holds = (it, a) => {
    const now = it.value();
    if (it.kind === 'checks' || it.multi) { const want = listOf(a.value).map(v => chooseOne(it.options, v)); return want.length > 0 && want.every(Boolean) && it.options.every(o => want.includes(o) === (it.kind === 'select' ? o.el.selected : it.on(o.el))); }
    if (it.kind === 'radio' || it.kind === 'select') { const o = choose(it.options, a); return !!o && (it.kind === 'select' ? o.el.selected : it.on(o.el)); }
    if (it.kind === 'check') return now === truth(a.value);
    return [a.value, ...(a.also || [])].some(v => shows(now, v) || !/[@/\d]/.test(v + now) && fold(v) === fold(now) && fold(now).length > 1);
  };
  // Is this value certainly the page's own and not the owner's? Then a stored fact may replace it.
  const pristine = it => {
    const el = it.el, all = it.els || [el], nat = all.every(e => /^(?:INPUT|TEXTAREA|SELECT)$/.test(e.tagName));
    if (all.some(e => owner.touched.has(e))) return false;
    if (navigator.userActivation && !navigator.userActivation.hasBeenActive) return true;
    if (owner.from && el.ownerDocument === document && nat && it.kind !== 'combo') return true;
    if (el.tagName === 'SELECT') { const o = [...el.options], set = o.filter(x => x.defaultSelected); return set.length ? o.every(x => x.selected === x.defaultSelected) : el.selectedIndex === 0; }
    if (it.kind === 'radio' || it.kind === 'check' || it.kind === 'checks') return nat && all.every(e => e.checked === e.defaultChecked);
    // Libraries that copy each keystroke into the attribute prove nothing by it.
    return nat && it.kind !== 'combo' && el.value === el.defaultValue && !Object.keys(el).some(k => /^__react|^__vue|^_value/.test(k));
  };
  const truth = v => /^(?:true|yes|y|1)$/i.test(clean(v)) ? 'Yes' : /^(?:false|no|n|0)$/i.test(clean(v)) ? 'No' : '';

  // ---- writing values
  const fire = (el, type, extra) => el.dispatchEvent(new (el.ownerDocument.defaultView[extra && extra.kind || 'Event'])(type, {bubbles: true, composed: true, ...extra}));
  const put = (el, val) => {
    const W = el.ownerDocument.defaultView, proto = el.tagName === 'TEXTAREA' ? W.HTMLTextAreaElement : W.HTMLInputElement;
    Object.getOwnPropertyDescriptor(proto.prototype, 'value').set.call(el, val);
  };
  const write = (el, val) => {
    put(el, val);
    fire(el, 'input', {kind: 'InputEvent', inputType: 'insertText', data: val});
  };
  // The cursor goes back to the box the owner writes in, so his next letter does not land in ours.
  const cursor = () => { let a = document.activeElement; for (let inner; a && (inner = a.shadowRoot ? a.shadowRoot.activeElement : a.tagName === 'IFRAME' && frameDoc(a) ? frameDoc(a).activeElement : null);) a = inner; return a; };
  const enter = el => { owner.moving = true; try { el.focus && el.focus({preventScroll: true}); } finally { owner.moving = false; } };
  const giveBack = was => { if (was && was === owner.box && was.isConnected && was.matches('input,textarea,select,[contenteditable]') && cursor() !== was) enter(was); };
  const leave = el => { fire(el, 'blur', {kind: 'FocusEvent'}); fire(el, 'focusout', {kind: 'FocusEvent'}); };
  const setText = (it, raw) => {
    const el = it.el;
    let val = String(raw);
    if (/^(?:date|month)$/.test(el.type)) {  // the server writes dates for these boxes as 2031-02-15
      if (!(el.type === 'month' ? /^\d{4}-\d{2}(?:-\d{2})?$/ : /^\d{4}-\d{2}-\d{2}$/).test(val)) return false;
      if (el.type === 'month') val = val.slice(0, 7);
    } else if (/^(?:time|week|datetime-local)$/.test(el.type)) return false;
    if (/^(?:number|range)$/.test(el.type)) { const m = val.match(/^\s*(\d+(?:\.\d+)?)\s*$/); if (!m) return false; val = m[1]; }
    if (el.maxLength > 0 && val.length > el.maxLength) return false;
    if (it.list && it.list.length) { const o = chooseOne(it.list, val); if (!o) return false; val = o.value; }
    const before = el.value;
    enter(el);
    write(el, val);
    fire(el, 'change'); leave(el);
    // The owner's own amount may get the sign of the currency the box asks for.
    if (el.value && (el.value === val || el.type !== 'number' && el.type !== 'range' && (shows(el.value, val) || own && shows(el.value.replace(/^\s*\p{Sc}|[\p{Sc}%]\s*$/gu, ''), val)))) return true;
    if (el.value !== before) { write(el, before); fire(el, 'change'); if (el.value !== before) put(el, before); }  // the box made something else of it
    return false;
  };
  // A box that takes one word after the other: Enter adds it. Taken only when the box empties itself each time.
  const setChips = (it, a) => {
    const el = it.el, list = listOf(a.value);
    for (const v of list) {
      enter(el);
      write(el, v);
      for (const t of ['keydown', 'keypress', 'keyup']) fire(el, t, {kind: 'KeyboardEvent', key: 'Enter', code: 'Enter', keyCode: 13, which: 13, cancelable: true});
      if (el.value) { write(el, ''); return false; }
    }
    return list.length > 0;
  };
  const setRich = (it, val) => {
    const el = it.el, d = el.ownerDocument;
    enter(el);
    try { d.getSelection().selectAllChildren(el); d.execCommand('insertText', false, val); } catch (_) {}
    if (alnum(el.innerText) !== alnum(val)) { el.textContent = val; fire(el, 'input', {kind: 'InputEvent', inputType: 'insertText', data: val}); }
    leave(el);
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
      const picks = it.multi ? listOf(a.value).map(v => chooseOne(it.options, v)) : [choose(it.options, a)];
      if (!picks.length || picks.some(p => !p)) return false;
      const W = it.el.ownerDocument.defaultView;
      if (it.multi) it.options.forEach(o => { o.el.selected = picks.includes(o); });
      else Object.getOwnPropertyDescriptor(W.HTMLSelectElement.prototype, 'selectedIndex').set.call(it.el, picks[0].el.index);
      fire(it.el, 'input'); fire(it.el, 'change'); fire(it.el, '""" + CHOSEN_EVENT + r"""'); fire(it.el, 'blur', {kind: 'FocusEvent'});
      return picks.every(p => p.el.selected);
    }
    if (it.kind === 'radio') { const p = choose(it.options, a); return !!p && (it.on(p.el) || press(p.el) && (it.on(p.el) || p.el.tagName !== 'INPUT')); }
    if (it.kind === 'check') {
      const yes = truth(a.value);
      if (!yes || (yes === 'Yes') === it.on(it.el)) return yes ? null : false;
      return press(it.el) && it.on(it.el) === (yes === 'Yes');
    }
    if (it.kind === 'checks') {
      const picks = listOf(a.value).map(v => chooseOne(it.options, v));
      if (!picks.length || picks.some(p => !p)) return false;
      return it.options.every(o => it.on(o.el) === picks.includes(o) || press(o.el)) && it.options.every(o => it.on(o.el) === picks.includes(o));
    }
    if (it.d.widget === 'chip_list') return setChips(it, a);
    return it.kind === 'rich' ? setRich(it, String(a.value)) : setText(it, a.value);
  };

  // ---- custom dropdowns open and close, so they run after the plain fields
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const LEAF = 'li,div,a,button,span,td';
  const optionsNow = (el, before, drawn) => {
    const lists = [...byIds(el, 'aria-controls'), ...byIds(el, 'aria-owns'), ...(el.matches('[role=listbox]') ? [el] : [])];
    let nodes = lists.flatMap(l => [...l.querySelectorAll('[role=option]'), ...(l.matches('[role=listbox]') ? l.querySelectorAll('li:not([role])') : [])]);
    if (!nodes.some(vis)) nodes = find('[role=option],[role=listbox] li:not([role])').filter(o => !before.has(o));
    if (!nodes.some(vis)) {  // a list drawn without any role: what appeared just now and can be pressed
      const fresh = find(LEAF).filter(o => !drawn.has(o) && o !== el && !o.contains(el) && vis(o) && clean(o.innerText) && clean(o.innerText).length <= 160 && (o.tagName === 'LI' || css(o).cursor === 'pointer'));
      nodes = fresh.filter(o => !fresh.some(x => x !== o && x.contains(o)));
    }
    return nodes.filter(o => vis(o) && !o.querySelector('a[href]')).map(o => ({text: clean(o.innerText), value: o.getAttribute('data-value') || '', off: o.getAttribute('aria-disabled') === 'true', el: o}));
  };
  // An entry that only says that the real ones are still being fetched. While it stands there, the list is waited for longer.
  const LOADING = /^(?:loading|searching|fetching|please wait|one moment)\b/i, NONE = /^(?:no (?:results?|match\w*|locations?|options?|entr(?:y|ies)|items?|places?|address\w*)\b|nothing found)/i;
  const arriving = o => o.length > 0 && o.every(x => LOADING.test(x.text));
  const settle = async (read, ms, old) => {
    let last = '', until = ms;
    for (let t = 0; t < until && live; t += 80) {
      await wait(80);
      const o = read(), sig = o.map(x => x.text).join('|');
      if (arriving(o)) { until = Math.max(ms, 4000); last = ''; continue; }
      if (o.length && sig === last && sig !== old) return o;
      last = sig;
    }
    return read().filter(x => !LOADING.test(x.text));
  };
  // He typed or tapped there a moment ago: opening a list would take the cursor away from him.
  const writing = () => Date.now() - (owner.at || 0) < 4000 && cursor() === owner.box && !!owner.box && owner.box.matches('input,textarea,[contenteditable]');
  const isOpen = el => el.getAttribute('aria-expanded') === 'true';
  const runCombo = async (it, a) => {
    const el = it.el, typable = el.tagName === 'INPUT' && !el.readOnly, was = el.tagName === 'INPUT' ? el.value : '';
    if (!safeClick(el)) return false;
    const before = new Set(find('[role=option],[role=listbox] li').filter(vis)), drawn = new Set(find(LEAF).filter(vis));
    const read = () => optionsNow(el, before, drawn), since = Date.now();
    // He tapped or typed while the script worked, and the cursor stands in this very box: his next letter must land in it.
    const here = () => typable && (owner.at || 0) >= since && cursor() === el;
    // A list in a dialog of its own: while it is open the page reader sees that dialog only, and a search box in it.
    const popup = () => byIds(el, 'aria-controls').filter(b => vis(b) && !b.contains(el)), asks = () => [...(el.labels || []), ...byIds(el, 'aria-labelledby').filter(x => x !== el)].map(x => clean(x.innerText)).join('|'), asked0 = asks();
    enter(el);
    press(el);
    if (typable && !isOpen(el)) { const box = el.closest('[class*=control i]'); if (box) fire(box, 'mousedown', {kind: 'MouseEvent', button: 0}); }
    let opts = await settle(read, typable && !el.getAttribute('role') ? 400 : 900);
    if (kept(it)) return false;  // he writes in it himself by now
    let hit = a && choose(opts, a);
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
      hit = a && choose(opts, a);
      if (hit && !hit.el.isConnected) {
        for (box.scrollTop = 0; live; box.scrollTop += box.clientHeight * 0.8) {
          await wait(50);
          const now = read().find(o => o.text === hit.text), top = box.scrollTop;
          if (now) { hit = now; break; }
          if (top + box.clientHeight >= box.scrollHeight - 2) { hit = null; break; }
        }
      }
    }
    const listed = o => o.length && o.length <= 150 && !o.some(x => x.text.length > 160) ? o : [];
    it.found = listed(opts);
    const consent = opts.some(o => I_AGREE.test(fold(o.text)));
    if (consent) hit = null;
    const search = typable ? el : popup().flatMap(b => [...b.querySelectorAll('input')]).find(x => vis(x) && /^(?:text|search)$/.test(x.type) && !x.readOnly);
    if (a && !hit && search && !consent && !kept(it) && !here() && String(a.value).length <= 80) {
      const old = opts.map(x => x.text).join('|');
      write(search, String(a.value));
      const now = await settle(read, 1800, old);
      if (kept(it)) return false;
      hit = choose(now, a);
      if (!hit && now.length) it.found = listed(now);
    }
    // While the list opened the page may have made another question of it.
    const same = all => all.some(x => x.el === el && x.id === it.id && (a.from !== 'draft' || answered(x))) ||
      !all.some(x => x.el === el) && el.isConnected && !!asked0 && asks() === asked0 && popup().some(b => b.contains(hit.el) && b.matches('[role=dialog],dialog'));
    if (hit && !kept(it) && live && probe().state === 'form' && same(collect()) && press(hit.el)) {
      await wait(150);
      const now = fold(comboText(el)), want = fold(hit.text);
      if (kept(it)) return false;
      if (now && !(now !== want && opts.some(o => fold(o.text) === now)) && (now === want || now.includes(want) || want.includes(now) && now.length > 1) || hit.el.getAttribute('aria-selected') === 'true') { leave(el); return true; }
    }
    if (kept(it)) return false;
    if (typable && el.value !== was) write(el, was);
    if (here()) return false;
    if (!typable && search && search.value) write(search, '');
    if (isOpen(el) && !typable) press(el);  // the same control closes its own list; Escape could close the whole dialog
    else if (!typable && read().length && !el.hasAttribute('aria-expanded')) press(el);
    leave(el);
    if (el.blur) el.blur();
    return false;
  };

  // ---- a list of places that comes up a moment after the box was filled: typed text alone is no answer there
  const PLACE = /\b(?:address|street|city|town|location|locality|suburb|district|area|postcode|zip)\b/;
  const mayList = it => it.kind === 'text' && !it.list && it.el.tagName === 'INPUT' && /^(?:text|search)$/.test(it.el.type) && PLACE.test(fold(it.label));
  const looks = [], late = new WeakSet();
  const lateLists = async () => {
    let cleared = false;
    for (const {it, a, drawn, at} of looks.splice(0)) {
      const el = it.el, first = fold(a.value).split(' ')[0];
      const near = o => { const p = o.el.getBoundingClientRect(), b = el.getBoundingClientRect(); return p.left < b.right + 200 && p.right > b.left - 200 && p.top < b.bottom + 400 && p.bottom > b.top - 400; };
      const read = () => { const o = optionsNow(el, drawn, drawn).filter(x => !x.off && !x.el.closest('label,nav,header,footer') && !LOADING.test(x.text) && !NONE.test(x.text) && near(x)); return o.some(x => fold(x.text).split(' ').includes(first)) ? o : []; };
      const o = await settle(read, Math.max(200, 1300 - (Date.now() - at)));
      if (!live) return false;
      if (!o.length || !el.isConnected || kept(it)) continue;
      const hit = choose(o, a);
      if (hit && probe().state === 'form' && press(hit.el)) {
        await wait(150);
        const now = it.value();
        if (now && [hit.text, a.value].some(v => fold(v) === fold(now))) { wroteAt.set(el, now); agreed.set(it.id, now); continue; }
      }
      if (kept(it)) continue;
      write(el, ''); fire(el, 'change'); leave(el);
      filled--; if (a.from === 'draft') drafted--;
      const k = filledLabels.lastIndexOf(it.label.slice(0, 80)); if (k >= 0) filledLabels.splice(k, 1);
      done.delete(el); wroteAt.delete(el); agreed.delete(it.id);
      late.add(el); tried.add(it.id); seenOptions.set(it.id, o.length <= 150 ? o : []); cleared = true;
    }
    return cleared;
  };
  // What only the filler knows about a control: a phone box beside a drawn country picker is typed into, a typed part of a
  // date holds nothing while it shows "MM", and a box whose list came late is a list.
  const asFilled = it => {
    const el = it.el, b = it.codeBox;
    if (late.has(el)) return Object.assign(it, {kind: 'combo', found: [], value: () => comboText(el)});
    if (it.kind === 'combo' && el.tagName === 'INPUT' && el.type === 'tel' && el.getAttribute('role') !== 'combobox'
        && !(b && /^(?:select|combo)$/.test(b.kind) && (/\bcode\b/.test(fold(b.d.question)) || b.options.some(o => /\+\d/.test(o.text))))) return Object.assign(it, {kind: 'text', value: () => clean(el.value)});
    if (el.getAttribute('role') === 'spinbutton' && it.kind === 'rich') return Object.assign(it, {part: true, value: () => /\d/.test(el.innerText) ? clean(el.innerText) : ''});
    return it;
  };
  // Required questions in a tab nobody opened yet. They are named; the owner opens the tab and they are filled then.
  const inTabs = () => docsNow().flatMap(doc => [...doc.querySelectorAll('[role=tab][aria-controls]')].flatMap(t => {
    const box = doc.getElementById(t.getAttribute('aria-controls')), form = box && box.closest('form');
    if (!box || vis(box) || !vis(t) || box.querySelector('input[type=password]') || !items.some(i => i.el.form && i.el.form === form)) return [];
    const say = e => clean(e.labels && e.labels[0] && e.labels[0].textContent) || e.getAttribute('aria-label') || '';
    const empty = e => /^(?:radio|checkbox)$/.test(e.type) ? !e.checked && ![...form.elements].some(x => x.checked && x.name && x.name === e.name) : !clean(e.value);
    return [...box.querySelectorAll('input:not([type=hidden]),select,textarea')].filter(e => !e.disabled && say(e) && (e.required || e.getAttribute('aria-required') === 'true' || /[*\u2731]\s*$/.test(say(e))) && empty(e))
      .map(e => ({id: hash('tab|' + t.getAttribute('aria-controls') + '|' + (e.name || e.id) + '|' + say(e)), label: (bare(say(e)) + ' (in the tab "' + clean(t.innerText).slice(0, 40) + '")').slice(0, 120), reason: 'control', now: ''}));
  }));

  // ---- passes
  const started = Date.now(), path = location.pathname, touched = owner.touched, done = new WeakSet(), tried = new Set();
  given = given instanceof Map ? given : new Map();
  wroteAt = wroteAt instanceof WeakMap ? wroteAt : new WeakMap(); agreed = agreed instanceof Map ? agreed : new Map();
  const offered = new Set(asked), listed = new Set(asked), filledLabels = [];
  let live = true, busy = false, filled = 0, drafted = 0, passes = 0, timer = 0, last = {}, firstShown = false;
  // The owner's own answer to a listed question is the one thing that may go into a field he cleared, and only once:
  // the app runs the same script again for later taps.
  const used = spent instanceof Set ? spent : new Set(), own = !!DATA.own && !used.has(DATA.own);
  if (DATA.own) used.add(DATA.own);
  const mine = it => own && !done.has(it.el) && answered(it);
  const kept = it => (it.els || [it.el]).some(e => touched.has(e)) && !mine(it);
  const watchers = [], listening = new WeakSet();
  const mark = (el, colour, gap) => { const s = (el.offsetWidth < 4 && el.labels && el.labels[0] || el).style; s.outline = '2px solid ' + colour; s.outlineOffset = gap; };
  const finish = () => { live = false; clearTimeout(timer); watchers.forEach(o => o.disconnect()); };
  const ownerTyped = e => { if (e.isTrusted && !owner.acting) { const t = e.composedPath()[0]; if (t) touched.add(t); } };
  const wrote = (it, a) => {
    filled++; done.add(it.el);
    if (a.from === 'draft') { drafted++; if (DATA.own) given.set(it.id, it.el); }
    const now = it.value();
    if (now) { wroteAt.set(it.el, now); agreed.set(it.id, now); }
    filledLabels.push(it.label.slice(0, 80));
    mark(it.el, a.from === 'draft' ? '#2563eb' : '#16a34a', '1px');
  };
  const pass = () => {
    passes++;
    docsNow().forEach(doc => { try { (""" + UNFOLD_JS + r""")(doc); } catch (_) {} });
    items = collect().map(asFilled);
    items.forEach(it => seenIds.add(it.id));
    let missing = 0, firstMissing = null;
    const missingLabels = [], manual = [], questions = [], combos = [], open = new Map();
    const byHand = (it, reason) => manual.push({id: it.id, label: spoken(it).slice(0, 120), reason, now: it.value()});
    for (const it of items) {
      const now = it.value(), a = draft(it);
      const t = fold(it.label + ' ' + it.hint + ' ' + (it.kind === 'check' ? it.d.group || it.d.section || '' : ''));
      const asksConsent = /^(?:check|checks|radio|select|combo)$/.test(it.kind) && (
        CONSENT.test(t.replace(/\bauthori[sz](?:ed|ation) to work\b|\bwork authori[sz]ation\b/g, '')) ||
        I_AGREE.test(t) || [...it.options, ...(it.found || []), ...(seenOptions.get(it.id) || [])].some(o => I_AGREE.test(fold(o.text))));
      if (PRIVATE.test(t) || it.plain === false && PRIVATE.test(fold(it.d.section)) || asksConsent) {
        if (!now && (it.req || asksConsent)) byHand(it, asksConsent ? 'consent' : 'private');
        continue;
      }
      if (it.kind === 'unknown' || it.state !== 'ok' || it.part) {  // seen, but nothing here can answer it
        if (it.req && (it.kind === 'unknown' || !now)) byHand(it, 'control');
        continue;
      }
      if (now) {
        if (kept(it) || ours(it) && !mine(it)) continue;
        if (a && holds(it, a)) { agreed.set(it.id, now); done.add(it.el); continue; }  // the server confirmed it
        const known = a ? null : instant(it);
        if (known && holds(it, known)) { agreed.set(it.id, now); continue; }
        if (!a || !mine(it) && !pristine(it)) { open.set(it, now); continue; }
      }
      if (it.tie) { if (!now) byHand(it, 'control'); continue; }
      const held = kept(it) || passes > 1 && it.el.ownerDocument.activeElement === it.el && it.kind !== 'combo' || done.has(it.el);
      if (it.kind === 'combo') {
        if (!held && !tried.has(it.id) && combos.length < 25) { combos.push(it); continue; }
        it.found = seenOptions.get(it.id) || it.found || [];
      } else if (!held) {
        const answer = a || (now ? null : instant(it));
        if (answer) {
          const at = cursor(), drawn = mayList(it) ? new Set(find('[role=option],' + LEAF).filter(vis)) : null;
          owner.acting = true;
          let ok;
          try { ok = apply(it, answer); } finally { owner.acting = false; giveBack(at); }
          if (ok) { wrote(it, answer); if (drawn) looks.push({it, a: answer, drawn, at: Date.now()}); continue; }
          if (ok === null) continue;
        }
      }
      open.set(it, now);
    }
    for (const it of items) {
      if (!open.has(it)) continue;
      const now = open.get(it), options = it.kind === 'combo' ? it.found : it.list || it.options;
      const extra = it.kind === 'check' && it.need === 'no' && !now;  // an optional tick box: the server is asked once, the owner never
      if (it.label && !(extra && offered.has(it.id))) {
        if (extra) listed.add(it.id);
        const names = options.filter(o => !o.off && o.text && !EMPTY.test(o.text)).map(o => o.text.slice(0, 160));
        const kind = {check: 'checkbox', checks: 'checkbox', rich: 'textarea', combo: names.length ? 'select' : 'text'}[it.kind] || (it.list && it.list.length ? 'select' :
          it.kind === 'text' ? {number: 'number', range: 'number', date: 'date', month: 'date', url: 'url', email: 'email', tel: 'tel'}[it.el.type] || 'text' : it.kind);
        if (options.length > 400) { if (it.req && !now) byHand(it, 'control'); }
        else if (it.kind === 'check' || !/^(?:select|radio)$/.test(kind) || names.length)
          ids.told.set(it.id, wireLabel(it, '')), questions.push({id: it.id, label: wireLabel(it, now), title: spoken(it), kind, options: names, multi: it.multi, required: it.req, now,
            ...(it.el.maxLength > 0 ? {max_chars: it.el.maxLength} : {})});
      }
      if (!it.req || now) continue;
      missing++;
      mark(it.el, '#f59e0b', '2px');
      firstMissing = firstMissing || it.el;
      if (missingLabels.length < 8) missingLabels.push(it.label.slice(0, 60));
    }
    manual.push(...inTabs().filter((x, k, all) => all.findIndex(y => y.id === x.id) === k));
    // Empty fields come before the ones the page filled, required ones before the others.
    questions.sort((a, b) => !!a.now - !!b.now || b.required - a.required);
    manual.sort((a, b) => (a.reason === 'control') - (b.reason === 'control'));
    const r = findResume();
    last = {missing, missingLabels, manual: manual.slice(0, 12), questions: questions.slice(0, 25), more: Math.max(0, questions.length - 25) + Math.max(0, manual.length - 12),
      resume: r.how === 'found' ? {status: hasFile(r) ? 'already_attached' : 'needed', required: r.req} : {status: r.how === 'none' ? 'no_field' : 'unclear'}};
    if (firstMissing && !combos.length && !firstShown) { firstShown = true; firstMissing.scrollIntoView && firstMissing.scrollIntoView({behavior: 'smooth', block: 'center'}); }
    return combos;
  };
  const seenOptions = new Map(), seenIds = new Set();
  // For the app: bring one listed field (or 'resume') into view. Read-only, no focus and no click.
  const show = id => {
    const it = id === 'resume' ? null : collect().find(i => i.id === id), box = id === 'resume' ? findResume().box : null;
    const el = it ? (it.els || [it.el]).find(vis) || (it.el.labels && it.el.labels[0]) || it.box : box;
    if (!el) return false;
    el.scrollIntoView({behavior: 'smooth', block: 'center'});
    if (it) mark(it.el, '#f59e0b', '2px');
    return true;
  };
  // For the app, read-only. fresh: empty fields that appeared after this script stopped (the next step of the same page);
  // left: listed fields the owner has not answered in the meantime; resume: the resume field now holds a file.
  const peek = () => {
    if (probe().state !== 'form') return {};
    const now = collect().map(asFilled), at = new Map(now.map(i => [i.id, i])), r = findResume(), folded = new Set(inTabs().map(x => x.id));
    const waits = q => { const i = at.get(q.id); if (folded.has(q.id)) return true; return !!i && !(i.els || [i.el]).some(e => touched.has(e) && i.value()) && i.value() === q.now; };
    return {fresh: live ? 0 : now.filter(i => !i.value() && !seenIds.has(i.id) && i.label && i.kind !== 'unknown' && !i.part && i.state === 'ok' &&
        !PRIVATE.test(fold(i.label)) && !(i.kind === 'check' && !i.req)).length,
      left: [...(last.questions || []), ...(last.manual || [])].filter(waits).map(q => q.id),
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
      if (looks.length && await lateLists()) combos = pass();
      for (let round = 0; combos.length && live && round < 4; round++) {
        for (const it of combos) {
          if (!live || !it.el.isConnected || kept(it)) continue;
          while (live && writing() && Date.now() - started < 20000) await wait(150);
          if (!live || !it.el.isConnected || kept(it)) continue;
          const a = draft(it), now = it.value(), at = cursor();
          if (now && !(a && (mine(it) || pristine(it)))) continue;
          tried.add(it.id);
          if (await runCombo(it, a)) wrote(it, a); else seenOptions.set(it.id, it.found || []);
          if (!cursor() || cursor().matches('body') || cursor() === it.el && !kept(it)) giveBack(at);
        }
        if (!live || location.pathname !== path) return finish();
        combos = pass();
        if (looks.length && await lateLists()) combos = pass();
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
      if (r.nodeType === 9 && r !== document) { for (const t of ['input', 'change']) r.addEventListener(t, ownerTyped, true); if (owner.follow) owner.follow(r); }
      const o = new MutationObserver(() => { if (live && !busy) later(300); });
      o.observe(r, {childList: true, subtree: true, attributes: true, attributeFilter: ['hidden', 'disabled', 'aria-hidden', 'aria-disabled']});
      watchers.push(o);
    }
  };
  Object.defineProperty(window, '__nrCopilot', {value: Object.freeze({status: report, stop: finish, show, peek, touched, spent: used, wroteAt, agreed, asked: listed, ids, given}), configurable: true, enumerable: false});
  watch();
  const combos = pass();
  if (combos.length || looks.length) step(combos);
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
