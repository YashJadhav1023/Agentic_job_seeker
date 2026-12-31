"""Shared page runtime of the synthetic applicant-system pages in platform_layouts.py. Synthetic data only.

A layout is a list of steps (HTML). `data-k` names the answer a widget holds and `data-r` marks it as required by the
site; the product never reads either. The page behaves as the real systems do: a required answer that is missing keeps the
step open with an inline error, and Submit posts everything the form holds, so the runner can compare it with the truth.
"""
import json

JS = r"""
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const hit = (name, data) => name === 'submitted' ? fetch('/__event/' + name, {method: 'POST', body: JSON.stringify(data || {})}) : fetch('/__event/' + name + '?d=' + encodeURIComponent(JSON.stringify(data || {})));
const DATA = {};
const deep = (root, sel) => { const out = [...root.querySelectorAll(sel)];
  for (const e of root.querySelectorAll('*')) if (e.shadowRoot) out.push(...deep(e.shadowRoot, sel)); return out; };
const clean = s => (s || '').replace(/\s+/g, ' ').trim();
function valueOf(box) {
  if ('v' in box.dataset) return box.dataset.v;                         // custom widgets keep their state here
  const radios = deep(box, 'input[type=radio]');
  if (radios.length) { const r = radios.find(x => x.checked); return r ? clean(r.dataset.t || r.closest('label')?.innerText || r.labels?.[0]?.innerText || r.value) : ''; }
  const e = box.matches('input,select,textarea') ? box : deep(box, 'input,select,textarea')[0];
  if (!e) return '';
  if (e.type === 'checkbox') return e.checked ? 'checked' : '';
  if (e.type === 'file') return e.files.length ? e.files[0].name : '';
  if (e.tagName === 'SELECT') return e.selectedOptions[0] && e.value ? clean(e.selectedOptions[0].text) : '';
  return (box.dataset.dial || '') + e.value;
}
function check() {
  const bad = [];
  for (const b of deep(document, '[data-k]')) { const v = valueOf(b); DATA[b.dataset.k] = v; if ('r' in b.dataset && !v) bad.push(b.dataset.k); }
  for (const b of deep(document, '[data-k][data-same]')) if (DATA[b.dataset.k] !== DATA[b.dataset.same]) bad.push(b.dataset.k);
  const err = $('#err');
  if (err) err.innerHTML = bad.length ? ERR : '';
  if (bad.length) hit('rejected', {fields: bad});
  return !bad.length;
}
let step = 0;
function show() { $('#app').innerHTML = STEPS[step]; if (window.onstep) onstep(step); }
function next() { if (!check()) return; hit('next'); step++; show(); }
function back() { if (step) { step--; show(); } }
function submitted() { if (!check()) return; hit('submitted', DATA); done(); }
function parsed(delay, values) { setTimeout(() => { for (const [k, v] of Object.entries(values)) { const b = deep(document, `[data-k="${k}"]`)[0];
  const e = b && deep(b, 'input,textarea,select')[0]; if (!e) continue; e.value = v; e.dispatchEvent(new Event('input', {bubbles: true}));
  e.dispatchEvent(new Event('change', {bubbles: true})); } }, delay); }
function closeMenus() { $$('.menu').forEach(m => m.remove()); }
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeMenus(); });
// A drop-down whose list is rendered on demand. cfg: {opts, role, list, where: 'body'|'near', text: selector that shows the choice, id}
function menu(ctl, cfg) {
  const open = !!$('.menu'); closeMenus(); if (open && ctl.tagName !== 'INPUT') return;
  const box = ctl.closest('[data-k]'), q = ctl.tagName === 'INPUT' && !ctl.readOnly ? ctl.value.toLowerCase() : '';
  const m = document.createElement('div'); m.className = 'menu'; m.setAttribute('role', cfg.list || 'listbox'); if (cfg.id) m.id = cfg.id;
  for (const t of cfg.opts.filter(o => !q || o.toLowerCase().includes(q))) { const o = document.createElement('div');
    if (cfg.role !== '') o.setAttribute('role', cfg.role || 'option'); o.className = 'opt'; o.textContent = t;
    o.addEventListener('mousedown', e => e.preventDefault());
    o.onclick = () => { box.dataset.v = t; const s = cfg.text ? box.querySelector(cfg.text) : ctl; if (s.tagName === 'INPUT') s.value = t; else s.textContent = t;
      ctl.setAttribute('aria-expanded', 'false'); closeMenus(); };
    m.append(o); }
  ctl.setAttribute('aria-expanded', 'true');
  if (cfg.where === 'near') ctl.after(m); else document.body.append(m);
}
"""

CSS = """<style>body{font:14px sans-serif;max-width:760px;margin:20px auto}.menu{border:1px solid #999;background:#fff;max-height:260px;overflow:auto}
.opt{padding:6px;cursor:pointer}.f{margin:12px 0}.err{color:#b00}input,select,textarea{padding:6px}[contenteditable]{min-height:30px;border:1px solid #999}
.hid{position:absolute!important;clip:rect(0 0 0 0);width:1px;height:1px;overflow:hidden}
</style>"""


def page(title, steps, *, done, err='<div role="alert" class="err">Please complete all required fields.</div>', head="", extra="", wrap="{app}"):
    """done: JS run after a successful Submit. wrap: chrome around the application."""
    app = wrap.replace("{app}", '<div id="app"></div>')
    return (f"<!doctype html><meta charset=utf-8><title>{title}</title>{CSS}{head}{app}<div id=err></div>"
            f"<script>const STEPS = {json.dumps(steps)}, ERR = {json.dumps(err)};{JS}\nfunction done() {{ {done} }}\n{extra}\nshow();</script>")


def say(html):
    return f"$('#app').innerHTML = {json.dumps(html)};"


def go(url):
    return f"setTimeout(() => location.href = {json.dumps(url)}, 60);"
