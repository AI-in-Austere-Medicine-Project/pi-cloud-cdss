// The v2.0 Pocket page's sound (owner, 2026-12-06): a new action stops what is playing at
// once and nothing queues; audio from an older answer that arrives late is not played; the
// display always shows the latest answer in full; "Repeat" plays the last answer from the
// start; a mute button.
//
// Loads the real <script> out of pocket_v2.html into a stubbed DOM. /pocket/say answers are
// held until the scenario releases them, in any order. Audio is a stub that records every
// play and pause with the answer it belongs to. Prints, as JSON, the events and the display.
//   node pocket_v2_harness.js static/pocket_v2.html <scenario>
// Scenarios: interrupt, late, repeat, mute, talk, full, buttons, notice, notice-again, tabs, example,
// hint, help, help-muted (tabs, examples, the hint and Help: owner, 2026-12-07).
'use strict';
const fs = require('fs');
const vm = require('vm');

const HTML = fs.readFileSync(process.argv[2], 'utf8');
const SCRIPT = HTML.split('<script>')[1].split('</script>')[0];
const SCENARIO = process.argv[3] || 'interrupt';
// This browser tab's storage: the session id, and for notice-again the notice already collapsed.
const tab = { 'pocket-sid': 'pw-test' };
if (SCENARIO === 'notice-again') tab['pocket-notice'] = 'collapsed';
const events = [];
const bodies = [];

function el(id) {
  const e = {
    id, innerHTML: '', textContent: '', value: '', className: '', style: {}, dataset: {}, hidden: false,
    attrs: {}, children: [], open: false, disabled: false,
    _on: {}, addEventListener(t, f) { this._on[t] = f; },
    querySelector() { return el('q'); }, querySelectorAll() { return []; },
    classList: { _s: new Set(), add(c) { this._s.add(c); }, remove(c) { this._s.delete(c); },
                 toggle(c, on) { if (on === undefined ? !this._s.has(c) : on) this._s.add(c); else this._s.delete(c); },
                 contains(c) { return this._s.has(c); } },
    setAttribute(k, v) { this.attrs[k] = String(v); }, getAttribute(k) { return this.attrs[k]; },
    replaceChildren(...k) { this.children = k; }, appendChild(c) { this.children.push(c); }, prepend(c) { this.children.unshift(c); },
    focus() { focused = this.id; }, scrollIntoView() {},
    showModal() { this.open = true; }, close() { this.open = false; if (this._on.close) this._on.close({}); },
  };
  return e;
}
const els = {};
let focused = null;
const document = {
  getElementById(id) { return els[id] || (els[id] = el(id)); },
  querySelectorAll() { return []; },
  createElement(tag) { return el(tag); },
  addEventListener() {},
};
const held = [];
const EXAMPLES = [
  { id: 'whole', say: 'ketamine for pain, I V, eighty kilos', shows: 'A whole request at once.' },
  { id: 'everyday', say: 'versed for seizure, I V, eighty kilos', shows: 'Everyday words and a brand name.' },
  { id: 'asks', say: 'narcan for overdose, adult', shows: 'Pocket asks back.' },
];
function json(body) { return { ok: true, status: 200, json: async () => body }; }
function answer(kind, text, extra) {
  return Object.assign({ turn_id: 't-' + text.slice(0, 8), kind, text, spoken: text, asks: null, choices: [],
                         volume_ml: null, timings: {}, audio_wav_b64: Buffer.from(text).toString('base64') }, extra || {});
}
async function fetch(url, opts) {
  if (url.startsWith('/pocket/status')) return json({ available: true, start_up: 'Pocket ready.', pocket_commit: 'abc', bank_version: 'v', set: 'EMS', busy: false, words: 5, entries: 7, drugs: 3 });
  if (url.startsWith('/pocket/menu')) return json({ drugs: [], procedures: [] });
  if (url.startsWith('/pocket/examples')) return json(EXAMPLES);
  if (url.startsWith('/pocket/help/audio')) return { ok: true, status: 200, blob: async () => ({ text: 'help-audio' }) };
  if (url.startsWith('/pocket/help')) return json({ written: "Pocket's help, as written.", spoken: "Pocket's help, as said." });
  if (url.startsWith('/issue_tags')) return json({ tags: [] });
  if (url.startsWith('/pocket/say') || url.startsWith('/pocket/hear')) {
    const text = url.startsWith('/pocket/say') ? JSON.parse(opts.body).text : '(voice)';
    if (url.startsWith('/pocket/say')) bodies.push(JSON.parse(opts.body));
    events.push(['sent', text]);
    return new Promise(resolve => held.push({ text, resolve }));
  }
  return json({});
}
class Audio {
  constructor(url) { this.label = url.slice(5); this.currentTime = 0; this.paused = true; this._on = {}; }
  addEventListener(t, f) { this._on[t] = f; }
  play() { this.paused = false; events.push(['play', this.label, this.currentTime]); return Promise.resolve(); }
  pause() { if (!this.paused) events.push(['pause', this.label]); this.paused = true; }
}
class AudioContext {
  constructor() { this.sampleRate = 48000; this.state = 'running'; }
  createMediaStreamSource() { return { connect() {}, disconnect() {} }; }
  createScriptProcessor() { return { connect() {}, disconnect() {} }; }
  get destination() { return {}; }
  close() {}
}
const ctx = {
  document, fetch, Audio, AudioContext, console, URLSearchParams, setTimeout, Promise, JSON, Math, Number, String, Object, Array,
  Uint8Array, Float32Array, DataView,
  setInterval() { return 0; },
  performance: { now: () => 1000 },
  sessionStorage: { getItem: k => (k in tab ? tab[k] : null), setItem(k, v) { tab[k] = String(v); } },
  atob: s => Buffer.from(s, 'base64').toString('binary'),
  Blob: class { constructor(parts) { this.text = Buffer.from(parts[0]).toString(); } },
  URL: { createObjectURL: b => 'blob:' + b.text, revokeObjectURL() {} },
  navigator: { mediaDevices: { getUserMedia: async () => ({ getTracks: () => [] }) } },
  addEventListener() {},
};
ctx.window = ctx; ctx.window.isSecureContext = true;
vm.createContext(ctx);
vm.runInContext(SCRIPT, ctx);
const tick = () => new Promise(r => setImmediate(r));
async function settle() { for (let k = 0; k < 30; k++) await tick(); }
const click = id => els[id]._on.click({ preventDefault() {} });
async function release(text, body) {
  const i = held.findIndex(h => h.text === text);
  const [h] = held.splice(i, 1);
  h.resolve(json(body));
  await settle();
}
function typeIn(text) { document.getElementById('typed').value = text; els.row._on.submit({ preventDefault() {} }); }
const display = () => ({ label: els.dlabel.textContent, main: els.dmain.textContent,
                         volume: els.volume.textContent, detail: els.ddetail.textContent });
const playing = () => events.filter(e => e[0] === 'play').map(e => e[1]);

(async () => {
  await settle();
  const out = { scenario: SCENARIO };
  if (SCENARIO === 'interrupt') {
    typeIn('why'); await release('why', answer('why', 'First answer.'));
    click('newpatient');
    out.at_tap = events.slice();                        // before the new answer is back
    await release('new patient', answer('control', 'New patient.'));
  } else if (SCENARIO === 'late') {
    typeIn('why'); click('newpatient');
    await release('new patient', answer('control', 'Newer answer.'));
    await release('why', answer('why', 'Older answer.'));
  } else if (SCENARIO === 'repeat') {
    const dose = 'Fentanyl twenty micrograms. Zero point four mils of fifty micrograms per mil.';
    typeIn('why'); await release('why', answer('dose', dose, { volume_ml: 0.4 }));
    click('repeat');
    out.at_tap = events.slice();
    await release('repeat', answer('repeat', dose, { volume_ml: 0.4 }));
  } else if (SCENARIO === 'mute') {
    typeIn('why'); await release('why', answer('why', 'Before mute.'));
    click('mute'); out.pressed = els.mute.attrs['aria-pressed'];
    click('newpatient'); await release('new patient', answer('control', 'While muted.'));
    click('mute'); out.unpressed = els.mute.attrs['aria-pressed'];
    typeIn('why'); await release('why', answer('why', 'After mute.'));
  } else if (SCENARIO === 'talk') {
    typeIn('why'); await release('why', answer('why', 'Playing when talk starts.'));
    els.talk._on.pointerdown({ preventDefault() {} });
    await settle();
  } else if (SCENARIO === 'buttons') {
    // The two device buttons take their labels from Pocket's current question and send the
    // word on the label (owner, 2026-12-06).
    const labels = () => [els.confirm.textContent, els.cancel.textContent];
    out.labels = [];
    out.labels.push(['start', labels()]);
    typeIn('fentanyl'); await release('fentanyl', answer('readback', 'Fentanyl, Pain management, IV, eighty kilos. Confirm?', { asks: 'confirm' }));
    out.labels.push(['readback', labels()]);
    click('confirm'); await release('confirm', answer('dose', 'A dose.'));
    typeIn('failed airway'); await release('failed airway', answer('ask', 'Can you ventilate? Say yes or no.', { asks: 'yes_no' }));
    out.labels.push(['yes_no', labels()]);
    click('confirm'); await release('yes', answer('step', 'Surgical airway.', { asks: 'step' }));
    out.labels.push(['step', labels()]);
    typeIn('failed airway'); await release('failed airway', answer('ask', 'Can you ventilate? Say yes or no.', { asks: 'yes_no' }));
    click('cancel'); await release('no', answer('step', 'Emergency pathway.', { asks: 'step' }));
    typeIn('fentanyl'); await release('fentanyl', answer('readback', 'Fentanyl, Pain management, IV, eighty kilos. Confirm?', { asks: 'confirm' }));
    click('cancel'); await release('cancel', answer('control', 'Cancelled.'));
  } else if (SCENARIO === 'notice' || SCENARIO === 'notice-again') {
    const state = () => ({ full_hidden: els['notice-full'].hidden, slim_hidden: els['notice-slim'].hidden,
                           ok_expanded: els['notice-ok'].attrs['aria-expanded'],
                           slim_expanded: els['notice-slim'].attrs['aria-expanded'],
                           stored: tab['pocket-notice'] || null, focused });
    out.at_load = state();
    if (SCENARIO === 'notice') {
      click('notice-ok'); out.after_ok = state();
      click('notice-slim'); out.after_slim = state();
    }
  } else if (SCENARIO === 'tabs') {
    // Tabs are navigation only: they switch the picker's view and send nothing.
    const KEYS = ['drugs', 'procs', 'examples', 'help'];
    const view = () => KEYS.filter(k => !els['panel-' + k].hidden).join(',');
    out.views = [];
    for (const k of [...KEYS, 'drugs']) { click('tab-' + k); await settle(); out.views.push([k, view()]); }
    els['tab-drugs']._on.keydown({ key: 'ArrowLeft', preventDefault() {} });   // wraps round to Help
    await settle();
    out.selected = KEYS.map(k => els['tab-' + k].attrs['aria-selected']);
    out.focused = focused;
  } else if (SCENARIO === 'example') {
    click('tab-examples');
    els['ex-list'].children[0]._on.click({ preventDefault() {} });
    out.typed = els.typed.value;
    await release('ketamine for pain, I V, eighty kilos',
                  answer('readback', 'Ketamine, Pain, IV, eighty kilos. Confirm?', { asks: 'confirm' }));
    out.bodies = bodies;
    const you = /<div class="you">(.*?)<\/div>/.exec(els.log.children[0].innerHTML)[1];
    out.logged = you.replace(/<[^>]+>/g, '');
  } else if (SCENARIO === 'hint') {
    const hint = () => (els.tryhint.hidden ? '' : els.tryhint.textContent);
    out.hints = [['ready', hint()]];
    typeIn('fentanyl'); await release('fentanyl', answer('readback', 'Fentanyl. Confirm?', { asks: 'confirm' }));
    out.hints.push(['readback', hint()]);
    click('confirm'); await release('confirm', answer('dose', 'A dose.'));
    out.hints.push(['dose', hint()]);
    els.talk._on.pointerdown({ preventDefault() {} }); await settle();
    out.hints.push(['listening', hint()]);
    els.talk._on.pointerup({ preventDefault() {} }); await settle();
    out.hints.push(['ready again', hint()]);
  } else if (SCENARIO === 'help' || SCENARIO === 'help-muted') {
    if (SCENARIO === 'help-muted') click('mute');
    typeIn('fentanyl'); await release('fentanyl', answer('readback', 'Fentanyl. Confirm?', { asks: 'confirm' }));
    click('tab-help'); await settle();
    out.help_text = els['help-text'].textContent;
    click('help-aloud'); await settle();
    click('help-cansay');
    await release('what can i say', answer('menu', 'Say confirm, cancel, repeat, or why.'));
    out.cansay = els['cansay-out'].textContent;
    out.view = ['drugs', 'procs', 'examples', 'help'].filter(k => !els['panel-' + k].hidden).join(',') +
      (els.choices.hidden ? '' : '+choices');
  } else if (SCENARIO === 'full') {
    const long = 'Which indication: Pain management, ACS or STEMI, Constant crush injury over four hours, or Procedural Sedation?';
    typeIn('why'); await release('why', answer('ask', long, { asks: 'use' }));
  }
  out.events = events;
  out.playing_now = playing();
  out.display = display();
  console.log(JSON.stringify(out));
})();
