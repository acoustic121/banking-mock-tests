// Local persistence (browser storage). Cloud sync (Firebase) layers on top of this in app.js.
const KEY = 'bankprep.v1';
const DEFAULTS = () => ({ settings: { correct: 1, wrong: 0.25 }, attempts: [], progress: {} });

function load() {
  try {
    const r = JSON.parse(localStorage.getItem(KEY) || 'null');
    if (!r) return DEFAULTS();
    const d = DEFAULTS();
    return { settings: { ...d.settings, ...(r.settings || {}) }, attempts: r.attempts || [], progress: r.progress || {} };
  } catch (e) {
    return DEFAULTS();
  }
}

let S = load();
const listeners = [];
let warned = false;

function save() {
  try {
    localStorage.setItem(KEY, JSON.stringify(S));
  } catch (e) {
    if (!warned) { warned = true; console.warn('Could not save to browser storage', e); }
  }
  listeners.forEach((f) => f());
}

export const store = {
  onChange(fn) { listeners.push(fn); },
  get settings() { return S.settings; },
  setSettings(p) { S.settings = { ...S.settings, ...p }; save(); },

  allAttempts() { return S.attempts; },
  attemptsFor(testId) {
    return S.attempts.filter((a) => a.testId === testId).sort((a, b) => a.submittedAt - b.submittedAt);
  },
  getAttempt(id) { return S.attempts.find((a) => a.id === id); },
  addAttempt(a) {
    if (!S.attempts.some((x) => x.id === a.id)) S.attempts.push(a);
    save();
  },
  // merge attempts coming from the cloud / an import; returns how many were new
  mergeAttempts(list) {
    let n = 0;
    const have = new Set(S.attempts.map((a) => a.id));
    for (const a of list || []) {
      if (a && a.id && !have.has(a.id)) { S.attempts.push(a); have.add(a.id); n++; }
    }
    if (n) save();
    return n;
  },

  getProgress(testId) { return S.progress[testId] || null; },
  setProgress(testId, p) { S.progress[testId] = p; save(); },
  clearProgress(testId) { delete S.progress[testId]; save(); },
  allProgress() { return S.progress; },

  exportJSON() {
    return JSON.stringify({ app: 'bankprep', version: 1, exportedAt: new Date().toISOString(), settings: S.settings, attempts: S.attempts }, null, 1);
  },
  importJSON(text) {
    const d = JSON.parse(text);
    if (!d || !Array.isArray(d.attempts)) throw new Error('Not a BankPrep backup file');
    if (d.settings) S.settings = { ...S.settings, ...d.settings };
    const n = this.mergeAttempts(d.attempts);
    save();
    return n;
  },
  reset() { S = DEFAULTS(); save(); },
};
