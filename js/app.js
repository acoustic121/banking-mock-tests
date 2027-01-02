import { store } from './store.js';
import * as cloud from './cloud.js';

/* ------------------------------------------------------------------ helpers */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const app = $('#app');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const fmtDate = (ts) => {
  const d = new Date(ts);
  return `${d.getDate()} ${MONTHS[d.getMonth()]}${d.getFullYear() !== new Date().getFullYear() ? ' ' + d.getFullYear() : ''}`;
};
const fmtDateTime = (ts) => {
  const d = new Date(ts);
  return `${fmtDate(ts)}, ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
};
const fmtNum = (n) => String(Math.round(n * 100) / 100);
const fmtDur = (s) => {
  s = Math.max(0, Math.round(s));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
  const p = (v) => String(v).padStart(2, '0');
  return h ? `${h}:${p(m)}:${p(x)}` : `${p(m)}:${p(x)}`;
};
const LET = 'ABCDEFGH';
const newId = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 8);

const I = (d, extra = '') => `<svg viewBox="0 0 24 24" ${extra}>${d}</svg>`;
const ICON = {
  bank: '<svg viewBox="0 0 32 32"><path d="M16 6 5 12v2h22v-2L16 6Zm-8 10v7H6v3h20v-3h-2v-7h-3v7h-3v-7h-4v7h-3v-7H8Z"/></svg>',
  home: I('<path d="M3 11 12 3l9 8"/><path d="M5 10v10h14V10"/><path d="M10 20v-6h4v6"/>'),
  tests: I('<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h4"/>'),
  done: I('<circle cx="12" cy="12" r="9"/><path d="m8 12.5 3 3 5-6"/>'),
  gear: I('<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3h0a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5h0a1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8v0a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"/>'),
  search: I('<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>'),
  menu: I('<path d="M4 6h16M4 12h16M4 18h16"/>'),
  back: I('<path d="M19 12H5M11 6l-6 6 6 6"/>'),
  q: I('<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h3"/>'),
  marks: I('<circle cx="12" cy="9" r="5"/><path d="m8.5 13.5-1.5 7 5-3 5 3-1.5-7"/>'),
  bulb: I('<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2V16h5v-.1c0-.8.4-1.5 1-2A6 6 0 0 0 12 3Z"/>'),
  clock: I('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'),
};

/* ------------------------------------------------------------------ state */
let tests = [];
const cache = {};
const ui = { q: '', filter: 'all', tag: 'all', sort: 'name' };
let user = null;
let cloudErr = false;
let run = null;            // active attempt
let sol = { idx: 0, filter: 'all' };
let timerId = null;

const totalQ = () => tests.reduce((a, t) => a + t.count, 0);
const byId = (id) => tests.find((t) => t.id === id);
const scoreOf = (qs, answers, m) => {
  let correct = 0, wrong = 0;
  for (const q of qs) {
    const a = answers[q.id];
    if (a === undefined || a === null) continue;
    if (a === q.a) correct++; else wrong++;
  }
  const c = Number(m.correct), w = Number(m.wrong);
  return { correct, wrong, skipped: qs.length - correct - wrong, score: Math.round((correct * c - wrong * w) * 100) / 100, max: Math.round(qs.length * c * 100) / 100 };
};
const statsFor = (id) => {
  const at = store.attemptsFor(id);
  if (!at.length) return null;
  const pct = (a) => (a.max ? a.score / a.max : 0);
  return { n: at.length, last: at[at.length - 1], best: at.reduce((b, a) => (pct(a) > pct(b) ? a : b)), all: at };
};
const attemptedIds = () => tests.filter((t) => store.attemptsFor(t.id).length).map((t) => t.id);

async function loadTest(id) {
  if (cache[id]) return cache[id];
  const meta = byId(id);
  if (!meta) throw new Error('Unknown test');
  const r = await fetch(meta.file, { cache: 'no-cache' });
  if (!r.ok) throw new Error('Could not load ' + meta.file);
  cache[id] = await r.json();
  return cache[id];
}

function toast(msg) {
  const el = $('#toast');
  el.innerHTML = `<div>${esc(msg)}</div>`;
  clearTimeout(toast.t);
  toast.t = setTimeout(() => (el.innerHTML = ''), 2600);
}

function modal(html) {
  const m = $('#modal');
  m.innerHTML = `<div class="overlay" data-act="modal-bg"><div class="dlg" role="dialog" aria-modal="true">${html}</div></div>`;
}
const closeModal = () => ($('#modal').innerHTML = '');

/* ------------------------------------------------------------------ shell */
function navLink(key, active, href, label, icon, count) {
  return `<a href="${href}" class="${active === key ? 'on' : ''}">${icon}<span>${label}</span>${count !== undefined ? `<span class="count">${count}</span>` : ''}</a>`;
}

function shell(active, inner) {
  const av = user
    ? `<div class="avatar">${user.photo ? `<img src="${esc(user.photo)}" alt="" referrerpolicy="no-referrer">` : esc((user.name || '?')[0].toUpperCase())}</div>`
    : '';
  return `<div class="shell">
    <aside class="side" id="side">
      <a class="brand" href="#/"><span class="logo">${ICON.bank}</span>BankPrep</a>
      <nav class="nav">
        <div class="nav-h">Menu</div>
        ${navLink('home', active, '#/', 'Home', ICON.home)}
        ${navLink('tests', active, '#/tests', 'All Tests', ICON.tests, tests.length)}
        ${navLink('attempted', active, '#/attempted', 'Attempted Tests', ICON.done, attemptedIds().length)}
        <div class="nav-h">Account</div>
        ${navLink('settings', active, '#/settings', 'Settings', ICON.gear)}
      </nav>
      <div class="side-foot">${tests.length} tests &middot; ${totalQ().toLocaleString()} questions<br>${user ? 'Synced as ' + esc(user.name) : 'History saved in this browser'}</div>
    </aside>
    <div class="main">
      <header class="top">
        <button class="burger" data-act="burger" aria-label="Menu">${ICON.menu}</button>
        <div class="search"><input id="q" type="search" placeholder="Search tests, e.g. SBI Clerk, October…" autocomplete="off" value="${esc(ui.q)}">${ICON.search}</div>
        <div class="userchip">${user ? `<span class="nm">${esc(user.name)}</span>` : (cloud.cloudEnabled && !cloudErr ? '<button class="btn solid sm" data-act="signin">Sign in</button>' : '')}${av}</div>
      </header>
      <main class="page">${inner}</main>
    </div>
  </div>`;
}

function mount(active, inner) {
  app.innerHTML = shell(active, inner);
  const q = $('#q');
  q.addEventListener('input', () => {
    ui.q = q.value;
    const onList = ['tests', 'attempted'].includes(active);
    if (!onList) {
      location.hash = '#/tests';
      setTimeout(() => { const n = $('#q'); if (n) { n.focus(); n.setSelectionRange(n.value.length, n.value.length); } }, 50);
    } else renderList(active);
  });
}

/* ------------------------------------------------------------------ test cards */
function testCard(t) {
  const st = statsFor(t.id);
  const prog = store.getProgress(t.id);
  const m = store.settings;
  const marks = fmtNum(t.count * m.correct);
  let cls = '', pbar = '', btns, foot;
  if (st) {
    const a = st.last, pct = a.max ? Math.max(0, Math.min(100, (a.score / a.max) * 100)) : 0;
    const tone = pct >= 60 ? 'good' : pct >= 35 ? 'mid' : 'low';
    cls = `card-main ${tone}" style="--p:${pct.toFixed(1)}%`;
    pbar = `<div class="pbar"><i class="${tone === 'good' ? '' : tone}" style="width:${pct.toFixed(1)}%"></i></div>`;
    btns = prog
      ? `<button class="btn solid" data-act="start" data-id="${t.id}">Resume</button><button class="btn" data-act="solution" data-id="${t.id}" data-att="${a.id}">Solution</button>`
      : `<button class="btn" data-act="solution" data-id="${t.id}" data-att="${a.id}">Solution</button><button class="btn" data-act="analysis" data-id="${t.id}" data-att="${a.id}">Analysis</button>`;
    foot = `<span class="tag">${esc(t.tag)}</span><span class="sep"></span><span>Last attempted on ${fmtDate(a.submittedAt)}</span><span class="sep"></span><span>${st.n} attempt${st.n > 1 ? 's' : ''}</span>
      <button class="re" data-act="start" data-id="${t.id}">${prog ? 'Resume' : 'Reattempt'} <span class="arr">&rarr;</span></button>`;
  } else {
    cls = 'card-main';
    btns = `<button class="btn solid" data-act="start" data-id="${t.id}">${prog ? 'Resume' : 'Start Now'}</button>`;
    foot = `<span class="tag">${esc(t.tag)}</span><span class="sep"></span><span>${prog ? 'In progress' : 'Not attempted yet'}</span>`;
  }
  const metaScore = st
    ? `<span>${ICON.marks}${fmtNum(st.last.score)}/${fmtNum(st.last.max)} Marks (last) &middot; best ${fmtNum(st.best.score)}</span>`
    : `<span>${ICON.marks}${marks} Marks</span>`;
  return `<article class="card">
    <div class="${cls}">
      <div>
        <h3>${esc(t.title)} ${prog ? '<span class="badge">In progress</span>' : ''}</h3>
        <div class="meta"><span>${ICON.q}${t.count} Questions</span>${metaScore}<span>${ICON.bulb}${t.withExpl ? t.withExpl + ' with explanations' + (t.withAi ? ` (${t.withAi} AI)` : '') : 'No explanations'}</span></div>
      </div>
      <div class="card-btns">${btns}</div>
    </div>${pbar}
    <div class="card-foot">${foot}</div>
  </article>`;
}

function filteredTests(mode) {
  const q = ui.q.trim().toLowerCase();
  let list = tests.filter((t) => {
    if (q && !(t.title.toLowerCase().includes(q) || t.tag.toLowerCase().includes(q))) return false;
    if (ui.tag !== 'all' && t.tag !== ui.tag) return false;
    const done = store.attemptsFor(t.id).length > 0;
    if (mode === 'attempted' && !done) return false;
    if (mode === 'tests' && ui.filter === 'new' && done) return false;
    if (mode === 'tests' && ui.filter === 'done' && !done) return false;
    return true;
  });
  const last = (t) => { const s = statsFor(t.id); return s ? s.last.submittedAt : 0; };
  const sorters = {
    name: (a, b) => a.title.localeCompare(b.title, undefined, { numeric: true, sensitivity: 'base' }),
    recent: (a, b) => last(b) - last(a) || a.title.localeCompare(b.title),
    added: (a, b) => (b.added || '').localeCompare(a.added || '') || a.title.localeCompare(b.title),
    size: (a, b) => b.count - a.count,
  };
  // "New first" chip: purely newest-added first (then the older ones), attempted or not
  if (mode === 'tests' && ui.filter === 'newfirst') return list.sort(sorters.added);
  list.sort(sorters[mode === 'attempted' && ui.sort === 'name' ? 'recent' : ui.sort] || sorters.name);
  // tests the user has attempted come first, then the unattempted ones (each group keeps the chosen sort order)
  const tried = (t) => (store.attemptsFor(t.id).length ? 0 : 1);
  return list.map((t, i) => [t, i]).sort((a, b) => tried(a[0]) - tried(b[0]) || a[1] - b[1]).map((x) => x[0]);
}

function renderList(mode) {
  const box = $('#list');
  if (!box) return;
  const list = filteredTests(mode);
  box.innerHTML = list.length
    ? list.map(testCard).join('')
    : `<div class="empty">${mode === 'attempted' && !attemptedIds().length ? 'You have not attempted any test yet.' : 'No tests match your search or filters.'}</div>`;
  const c = $('#count');
  if (c) c.textContent = `${list.length} of ${mode === 'attempted' ? attemptedIds().length : tests.length} tests`;
}

function listPage(mode) {
  const tags = [...new Set(tests.map((t) => t.tag))].sort();
  const filters = mode === 'tests'
    ? [['all', 'All'], ['newfirst', 'New first'], ['new', 'Not attempted'], ['done', 'Attempted']].map(([k, l]) => `<button class="chip ${ui.filter === k ? 'on' : ''}" data-act="filter" data-k="${k}">${l}</button>`).join('')
    : '';
  const tagChips = tags.length > 1
    ? `<button class="chip ${ui.tag === 'all' ? 'on' : ''}" data-act="tag" data-k="all">All types</button>` + tags.map((g) => `<button class="chip ${ui.tag === g ? 'on' : ''}" data-act="tag" data-k="${esc(g)}">${esc(g)}</button>`).join('')
    : '';
  mount(mode, `<h1>${mode === 'tests' ? 'All Tests' : 'Attempted Tests'}</h1>
    <div class="sub" id="count"></div>
    <div class="bar">${filters}${filters && tagChips ? '<span class="sep"></span>' : ''}${tagChips}
      <select id="sort" aria-label="Sort tests"><option value="name">Sort: A &rarr; Z</option><option value="recent">Sort: Recently attempted</option><option value="added">Sort: Recently added</option><option value="size">Sort: Most questions</option></select>
    </div>
    <div class="cards" id="list"></div>`);
  const s = $('#sort');
  s.value = mode === 'attempted' && ui.sort === 'name' ? 'recent' : ui.sort;
  s.addEventListener('change', () => {
    ui.sort = s.value;
    if (ui.filter === 'newfirst') { ui.filter = 'all'; route(); return; } // picking a sort leaves "New first"
    renderList(mode);
  });
  renderList(mode);
}

/* ------------------------------------------------------------------ home */
function homePage() {
  const all = store.allAttempts();
  const done = attemptedIds().length;
  const acc = all.length ? all.reduce((s, a) => s + (a.correct + a.wrong ? a.correct / (a.correct + a.wrong) : 0), 0) / all.length : null;
  const qs = all.reduce((s, a) => s + a.correct + a.wrong, 0);
  const inprog = tests.filter((t) => store.getProgress(t.id));
  const recent = [...all].sort((a, b) => b.submittedAt - a.submittedAt).slice(0, 6);
  const fresh = tests.filter((t) => !store.attemptsFor(t.id).length).slice(0, 4);
  mount('home', `<h1>Welcome back</h1><div class="sub">Pick a test, attempt it as many times as you like &mdash; every attempt is saved with your answers.</div>
    <div class="tiles">
      <div class="tile"><div class="k">Tests available</div><div class="v">${tests.length}</div></div>
      <div class="tile"><div class="k">Tests attempted</div><div class="v">${done} <small>of ${tests.length}</small></div></div>
      <div class="tile"><div class="k">Total attempts</div><div class="v">${all.length}</div></div>
      <div class="tile"><div class="k">Avg. accuracy</div><div class="v">${acc === null ? '&ndash;' : Math.round(acc * 100) + '<small>%</small>'}</div></div>
      <div class="tile"><div class="k">Questions answered</div><div class="v">${qs.toLocaleString()}</div></div>
    </div>
    ${inprog.length ? `<div class="sec-h"><h2>Continue where you left off</h2></div><div class="cards">${inprog.map(testCard).join('')}</div>` : ''}
    ${recent.length ? `<div class="sec-h"><h2>Recent attempts</h2><a href="#/attempted">View all attempted</a></div>
      <table class="tbl"><thead><tr><th>Test</th><th>When</th><th>Score</th><th>Accuracy</th><th></th></tr></thead><tbody>
      ${recent.map((a) => `<tr><td>${esc(a.title)}</td><td>${fmtDateTime(a.submittedAt)}</td><td>${fmtNum(a.score)}/${fmtNum(a.max)}</td><td>${a.correct + a.wrong ? Math.round((a.correct / (a.correct + a.wrong)) * 100) : 0}%</td>
      <td><button class="btn sm" data-act="analysis" data-id="${a.testId}" data-att="${a.id}">Analysis</button></td></tr>`).join('')}
      </tbody></table>` : ''}
    ${fresh.length ? `<div class="sec-h"><h2>Not attempted yet</h2><a href="#/tests">Browse all tests</a></div><div class="cards">${fresh.map(testCard).join('')}</div>` : ''}`);
}

/* ------------------------------------------------------------------ start / attempt */
async function openStart(id) {
  const meta = byId(id);
  if (!meta) return;
  const m = store.settings;
  const prog = store.getProgress(id);
  if (prog) {
    const answered = Object.keys(prog.answers || {}).length;
    modal(`<h2>Resume your attempt?</h2><p class="muted">${esc(meta.title)}</p>
      <div class="kv"><div><b>${answered}/${meta.count}</b><span>answered so far</span></div><div><b>${fmtDur(prog.elapsed || 0)}</b><span>time spent</span></div></div>
      <div class="acts"><button class="btn ghost" data-act="close">Cancel</button><button class="btn" data-act="fresh" data-id="${id}">Start fresh</button><button class="btn solid" data-act="go" data-id="${id}">Resume</button></div>`);
    return;
  }
  const att = store.attemptsFor(id).length;
  modal(`<h2>${esc(meta.title)}</h2><p class="muted">${att ? `Attempt #${att + 1}. Your earlier attempts stay saved.` : 'Unlimited attempts. Every attempt is saved.'}</p>
    <div class="kv"><div><b>${meta.count}</b><span>questions</span></div><div><b>${fmtNum(meta.count * m.correct)}</b><span>total marks</span></div>
    <div><b>+${fmtNum(m.correct)} / &minus;${fmtNum(m.wrong)}</b><span>per right / wrong answer</span></div><div><b>No limit</b><span>timer counts up</span></div></div>
    <ul><li>Your progress is saved automatically &mdash; you can leave and resume later.</li><li>Shortcuts: <b>A&ndash;E</b> or <b>1&ndash;5</b> pick an option, <b>&larr; &rarr;</b> move, <b>M</b> mark, <b>X</b> clear.</li></ul>
    <div class="acts"><button class="btn ghost" data-act="close">Cancel</button><button class="btn solid" data-act="go" data-id="${id}">Start Test</button></div>`);
}

function persist() {
  if (!run) return;
  store.setProgress(run.testId, { idx: run.idx, answers: run.answers, marked: run.marked, visited: run.visited, times: run.times, elapsed: run.elapsed, startedAt: run.startedAt, paused: !!run.paused });
}

function stopTimer() { clearInterval(timerId); timerId = null; }

function startTimer() {
  stopTimer();
  let n = 0;
  timerId = setInterval(() => {
    if (!run || run.paused || document.visibilityState !== 'visible') return;
    run.elapsed++;
    const t = cache[run.testId];
    const q = t.questions[run.idx];
    run.times[q.id] = (run.times[q.id] || 0) + 1;
    const el = $('#timer'); if (el) el.textContent = fmtDur(run.elapsed);
    const qt = $('#qtime'); if (qt) qt.textContent = fmtDur(run.times[q.id]);
    if (++n % 10 === 0) persist();
  }, 1000);
}

function qState(q) {
  const a = run.answers[q.id];
  if (a !== undefined && a !== null) return 'ans';
  return run.visited[q.id] ? 'nans' : '';
}

async function attemptPage(id) {
  mount0('<div class="page"><div class="empty">Loading test…</div></div>');
  const t = await loadTest(id);
  if (!run || run.testId !== id) {
    const p = store.getProgress(id);
    run = p
      ? { testId: id, idx: Math.min(p.idx || 0, t.questions.length - 1), answers: p.answers || {}, marked: p.marked || {}, visited: p.visited || {}, times: p.times || {}, elapsed: p.elapsed || 0, startedAt: p.startedAt || Date.now(), paused: !!p.paused }
      : { testId: id, idx: 0, answers: {}, marked: {}, visited: {}, times: {}, elapsed: 0, startedAt: Date.now() };
  }
  renderAttempt();
  startTimer();
}
const mount0 = (html) => { app.innerHTML = html; };

function paletteHTML(t, mode) {
  const qs = t.questions;
  let counts, grid, legend;
  if (mode === 'run') {
    const ans = qs.filter((q) => qState(q) === 'ans').length;
    const nans = qs.filter((q) => qState(q) === 'nans').length;
    const nv = qs.length - ans - nans;
    const mk = qs.filter((q) => run.marked[q.id]).length;
    counts = `<div class="counts"><span><b class="b-ok">${ans}</b> Answered</span><span><b style="background:var(--red)">${nans}</b> Not answered</span><span><b style="background:#8a93a0">${nv}</b> Not visited</span><span><b class="b-mk">${mk}</b> Marked</span></div>`;
    legend = `<div class="legend"><span><i class="dot ans"></i>Answered</span><span><i class="dot nans"></i>Not answered</span><span><i class="dot"></i>Not visited</span><span><i class="dot mk"></i>Marked</span></div>`;
    grid = qs.map((q, i) => {
      const s = qState(q);
      return `<button class="pn ${s} ${run.marked[q.id] && s !== 'ans' ? 'mk' : ''} ${i === run.idx ? 'cur' : ''}" data-act="jump" data-i="${i}" aria-label="Question ${i + 1}">${i + 1}${run.marked[q.id] && s === 'ans' ? '<span class="mdot"></span>' : ''}</button>`;
    }).join('');
  } else {
    const st = sol.status;
    const c = (k) => st.filter((x) => x === k).length;
    counts = `<div class="counts"><span><b class="b-ok">${c('ok')}</b> Correct</span><span><b class="b-bad">${c('bad')}</b> Incorrect</span><span><b class="b-skip">${c('skip')}</b> Unattempted</span></div>`;
    legend = `<div class="flt">${[['all', 'All'], ['ok', 'Correct'], ['bad', 'Incorrect'], ['skip', 'Unattempted']].map(([k, l]) => `<button class="chip ${sol.filter === k ? 'on' : ''}" data-act="sfilter" data-k="${k}">${l}</button>`).join('')}</div>`;
    grid = qs.map((q, i) => (sol.filter === 'all' || st[i] === sol.filter)
      ? `<button class="pn ${st[i] === 'skip' ? '' : st[i]} ${i === sol.idx ? 'cur' : ''}" data-act="sjump" data-i="${i}" aria-label="Question ${i + 1}">${i + 1}</button>` : '').join('');
  }
  return { counts, legend, grid };
}

function renderAttempt() {
  const t = cache[run.testId];
  const q = t.questions[run.idx];
  const n = t.questions.length;
  const m = store.settings;
  run.visited[q.id] = 1;
  const sel = run.answers[q.id];
  const p = paletteHTML(t, 'run');
  const last = run.idx === n - 1;
  app.innerHTML = `<div class="exam">
    <div class="exam-top">
      <button class="back" data-act="leave" aria-label="Leave test">${ICON.back}</button>
      <div><div class="t1">Mock Test</div><div class="t2">${esc(t.title)}</div></div>
      <div class="right"><span class="timer" id="timer" title="Time elapsed">${fmtDur(run.elapsed)}</span>
        <button class="btn sm pause-btn" data-act="pause" title="Pause the test (timer stops)" aria-label="Pause test"><svg viewBox="0 0 24 24" style="width:14px;height:14px;fill:currentColor;vertical-align:-2px;margin-right:5px"><rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/></svg><span class="ptxt">Pause</span></button>
        <button class="btn sm palette-toggle" data-act="pal">Palette</button>
        <button class="btn sm" data-act="submit">Submit Test</button></div>
    </div>
    <div class="exam-body">
      <section class="qwrap">
        <div class="qhead"><span class="qno">Question No.${run.idx + 1} <span class="muted" style="font-weight:500">of ${n}</span></span>
          <span class="pill m">+${fmtNum(m.correct)} / &minus;${fmtNum(m.wrong)}</span>${run.marked[q.id] ? '<span class="pill mk">Marked for review</span>' : ''}${q.ocr ? '<span class="pill ocr" title="Read from an image in the PDF (OCR). If a number looks odd, check the PDF.">OCR</span>' : ''}
          <span class="spacer"></span><span class="tm">${ICON.clock.replace('<svg', '<svg style="width:16px;height:16px;vertical-align:-3px;stroke:currentColor;fill:none;stroke-width:2;margin-right:4px"')}<span id="qtime">${fmtDur(run.times[q.id] || 0)}</span></span></div>
        <div class="qscroll" id="qscroll"><p class="qtext">${esc(q.q)}</p>
          <div class="opts">${q.o.map((o, i) => `<button class="opt ${sel === i ? 'sel' : ''}" data-act="pick" data-i="${i}"><span class="l">${LET[i]}</span><span>${esc(o)}</span></button>`).join('')}</div></div>
        <div class="qfoot">
          <button class="btn mark ${run.marked[q.id] ? 'on' : ''}" data-act="mark">${run.marked[q.id] ? 'Unmark' : (last ? 'Mark for review' : 'Mark for review &amp; Next')}</button>
          <button class="btn ghost" data-act="clear" ${sel === undefined || sel === null ? 'disabled' : ''}>Clear response</button>
          <span class="grow"></span>
          <button class="btn ghost" data-act="prev" ${run.idx === 0 ? 'disabled' : ''}>Previous</button>
          <button class="btn pri" data-act="${last ? 'submit' : 'next'}">${last ? 'Submit Test' : 'Save &amp; Next'}</button>
        </div>
      </section>
      <aside class="palette" id="pal">
        <div class="pal-top"><div class="pal-user"><div class="avatar">${user ? esc((user.name || '?')[0].toUpperCase()) : 'Y'}</div>${user ? esc(user.name) : 'You'}</div>${p.counts}${p.legend}</div>
        <div class="sec-title">All questions (${n})</div>
        <div class="pal-grid">${p.grid}</div>
        <div class="pal-foot"><button class="btn solid" data-act="submit">Submit Test</button></div>
      </aside>
      ${run.paused ? `<div class="paused" role="dialog" aria-label="Test paused"><div class="paused-card">
        <div class="pz">&#9208;</div><h2>Test paused</h2>
        <p>Your timer is stopped at <b>${fmtDur(run.elapsed)}</b> and your answers are saved. The questions are hidden until you resume.</p>
        <button class="btn pri big" data-act="resume">Resume test</button>
        <button class="btn ghost" data-act="leave">Leave test</button></div></div>` : ''}
    </div></div>`;
  scrollPal();
}

function scrollPal() {
  const g = $('.pal-grid'), c = $('.pn.cur');
  if (!g || !c) return;
  const gr = g.getBoundingClientRect(), cr = c.getBoundingClientRect();
  if (cr.top < gr.top || cr.bottom > gr.bottom) g.scrollTop += cr.top - gr.top - 40;
}

function goQ(i) {
  const t = cache[run.testId];
  run.idx = Math.max(0, Math.min(t.questions.length - 1, i));
  persist();
  renderAttempt();
}

function submitDialog() {
  const t = cache[run.testId];
  const qs = t.questions;
  const ans = qs.filter((q) => qState(q) === 'ans').length;
  const mk = qs.filter((q) => run.marked[q.id]).length;
  modal(`<h2>Submit this test?</h2><p class="muted">${esc(t.title)}</p>
    <div class="kv"><div><b>${ans}</b><span>answered</span></div><div><b>${qs.length - ans}</b><span>not answered</span></div>
    <div><b>${mk}</b><span>marked for review</span></div><div><b>${fmtDur(run.elapsed)}</b><span>time taken</span></div></div>
    <p>You can reattempt this test any time &mdash; this attempt will be saved.</p>
    <div class="acts"><button class="btn ghost" data-act="close">Keep working</button><button class="btn solid" data-act="finish">Submit</button></div>`);
}

function finishRun() {
  const t = cache[run.testId];
  const m = store.settings;
  const r = scoreOf(t.questions, run.answers, m);
  const a = {
    id: newId(), testId: t.id, title: t.title, startedAt: run.startedAt, submittedAt: Date.now(), duration: run.elapsed,
    answers: run.answers, times: run.times, total: t.questions.length, correct: r.correct, wrong: r.wrong, skipped: r.skipped,
    score: r.score, max: r.max, marking: { c: Number(m.correct), w: Number(m.wrong) },
  };
  store.addAttempt(a);
  store.clearProgress(t.id);
  stopTimer();
  run = null;
  closeModal();
  if (user) cloud.pushAttempt(a).catch(() => toast('Saved on this device; cloud sync failed — it will retry on next sign-in.'));
  location.hash = `#/result/${t.id}/${a.id}`;
}

/* ------------------------------------------------------------------ analysis */
async function resultPage(id, attId) {
  mount0('<div class="page"><div class="empty">Loading…</div></div>');
  const t = await loadTest(id);
  const a = store.getAttempt(attId);
  if (!a) { location.hash = '#/tests'; return; }
  const hist = store.attemptsFor(id);
  const idx = hist.findIndex((x) => x.id === attId);
  const prev = idx > 0 ? hist[idx - 1] : null;
  const attempted = a.correct + a.wrong;
  const acc = attempted ? Math.round((a.correct / attempted) * 100) : 0;
  const delta = prev ? a.score - prev.score : null;
  const rows = t.questions.map((q, i) => ({ q, i, ans: a.answers[q.id], time: (a.times || {})[q.id] || 0 }));
  const bad = rows.filter((r) => r.ans !== undefined && r.ans !== null && r.ans !== r.q.a);
  const skip = rows.filter((r) => r.ans === undefined || r.ans === null);
  const slow = [...rows].sort((x, y) => y.time - x.time).slice(0, 5).filter((r) => r.time > 0);
  const link = (r, cls) => `<a href="#/solution/${id}/${attId}?q=${r.i + 1}"><span class="n" style="background:${cls}">${r.i + 1}</span><span>${esc(r.q.q.length > 170 ? r.q.q.slice(0, 170) + '…' : r.q.q)}</span></a>`;
  mount('attempted', `<div class="row" style="margin-bottom:6px"><a href="#/attempted" class="btn ghost sm">&larr; Back</a></div>
    <h1>${esc(t.title)}</h1><div class="sub">Attempt #${idx + 1} &middot; ${fmtDateTime(a.submittedAt)}${delta !== null ? ` &middot; <b style="color:${delta >= 0 ? 'var(--green-d)' : 'var(--red)'}">${delta >= 0 ? '+' : ''}${fmtNum(delta)} vs previous attempt</b>` : ''}</div>
    <div class="hero">
      <div class="donut" style="--c:${(a.correct / a.total) * 100};--w:${(a.wrong / a.total) * 100}"><div><span><b>${fmtNum(a.score)}</b><br><small>of ${fmtNum(a.max)}</small></span></div></div>
      <div class="stats">
        <div class="stat"><b>${acc}%</b><span>Accuracy</span></div>
        <div class="stat"><b style="color:var(--green-d)">${a.correct}</b><span>Correct</span></div>
        <div class="stat"><b style="color:var(--red)">${a.wrong}</b><span>Incorrect</span></div>
        <div class="stat"><b>${a.skipped}</b><span>Unattempted</span></div>
        <div class="stat"><b>${fmtDur(a.duration)}</b><span>Time taken</span></div>
        <div class="stat"><b>${fmtDur(a.duration / a.total)}</b><span>Avg / question</span></div>
      </div>
      <div class="row" style="flex-direction:column;align-items:stretch"><button class="btn solid" data-act="solution" data-id="${id}" data-att="${attId}">View Solutions</button><button class="btn" data-act="start" data-id="${id}">Reattempt</button></div>
    </div>
    <div class="sec-h"><h2>Attempt history</h2><span class="muted">${hist.length} attempt${hist.length > 1 ? 's' : ''}</span></div>
    <table class="tbl"><thead><tr><th>#</th><th>Date</th><th>Score</th><th>Accuracy</th><th>Time</th><th></th></tr></thead><tbody>
      ${[...hist].reverse().map((h) => { const n = hist.indexOf(h) + 1; const at = h.correct + h.wrong; return `<tr class="${h.id === attId ? 'cur' : ''}"><td>${n}</td><td>${fmtDateTime(h.submittedAt)}</td><td>${fmtNum(h.score)}/${fmtNum(h.max)}</td><td>${at ? Math.round((h.correct / at) * 100) : 0}%</td><td>${fmtDur(h.duration)}</td>
      <td><button class="btn sm" data-act="solution" data-id="${id}" data-att="${h.id}">Solution</button> ${h.id !== attId ? `<button class="btn sm ghost" data-act="analysis" data-id="${id}" data-att="${h.id}">Analysis</button>` : ''}</td></tr>`; }).join('')}
    </tbody></table>
    ${bad.length ? `<div class="sec-h"><h2>Incorrect (${bad.length})</h2></div><div class="revisit">${bad.map((r) => link(r, 'var(--red)')).join('')}</div>` : ''}
    ${skip.length ? `<div class="sec-h"><h2>Unattempted (${skip.length})</h2></div><div class="revisit">${skip.slice(0, 30).map((r) => link(r, '#8a93a0')).join('')}${skip.length > 30 ? `<a href="#/solution/${id}/${attId}"><span class="muted">…and ${skip.length - 30} more in the solutions view</span></a>` : ''}</div>` : ''}
    ${slow.length ? `<div class="sec-h"><h2>Took you the longest</h2></div><div class="revisit">${slow.map((r) => `<a href="#/solution/${id}/${attId}?q=${r.i + 1}"><span class="n" style="background:var(--blue)">${fmtDur(r.time)}</span><span>Q${r.i + 1}. ${esc(r.q.q.length > 150 ? r.q.q.slice(0, 150) + '…' : r.q.q)}</span></a>`).join('')}</div>` : ''}`);
}

/* ------------------------------------------------------------------ solution */
async function solutionPage(id, attId, qn) {
  mount0('<div class="page"><div class="empty">Loading…</div></div>');
  const t = await loadTest(id);
  const a = store.getAttempt(attId);
  if (!a) { location.hash = '#/tests'; return; }
  sol.t = t; sol.a = a; sol.id = id; sol.attId = attId;
  sol.status = t.questions.map((q) => {
    const x = a.answers[q.id];
    return x === undefined || x === null ? 'skip' : x === q.a ? 'ok' : 'bad';
  });
  if (sol.lastAtt !== attId) sol.filter = 'all';
  sol.lastAtt = attId;
  sol.idx = qn ? Math.max(0, Math.min(t.questions.length - 1, qn - 1)) : 0;
  renderSolution();
}

function visibleIdx() {
  return sol.t.questions.map((_, i) => i).filter((i) => sol.filter === 'all' || sol.status[i] === sol.filter);
}

function renderSolution() {
  const { t, a } = sol;
  const q = t.questions[sol.idx];
  const n = t.questions.length;
  const ans = a.answers[q.id];
  const st = sol.status[sol.idx];
  const p = paletteHTML(t, 'sol');
  const vis = visibleIdx();
  const pos = vis.indexOf(sol.idx);
  const time = (a.times || {})[q.id] || 0;
  const mk = a.marking || { c: 1, w: 0.25 };
  const got = st === 'ok' ? mk.c : st === 'bad' ? -mk.w : 0;
  app.innerHTML = `<div class="exam">
    <div class="exam-top">
      <button class="back" data-act="to-analysis" aria-label="Back to analysis">${ICON.back}</button>
      <div><div class="t1">Solutions</div><div class="t2">${esc(t.title)} &middot; ${fmtDateTime(a.submittedAt)}</div></div>
      <div class="right"><button class="btn sm palette-toggle" data-act="pal">Palette</button><button class="btn sm" data-act="to-analysis">Analysis</button><button class="btn sm hide-s" data-act="start" data-id="${t.id}">Reattempt</button></div>
    </div>
    <div class="exam-body">
      <section class="qwrap">
        <div class="qhead"><span class="qno">Question No.${sol.idx + 1} <span class="muted" style="font-weight:500">of ${n}</span></span>
          <span class="pill ${st}">${st === 'ok' ? 'Correct' : st === 'bad' ? 'Incorrect' : 'Skipped'}</span>
          <span class="pill m">Marks ${got > 0 ? '+' : ''}${fmtNum(got)}</span><span class="spacer"></span><span class="tm">You: ${fmtDur(time)}</span></div>
        <div class="qscroll sol"><p class="qtext">${esc(q.q)}</p>
          <div class="opts">${q.o.map((o, i) => {
            const right = i === q.a, mine = ans === i;
            const cls = right ? 'right' : mine ? 'wrong' : '';
            const tag = right ? `<span class="tick">&#10003; ${mine ? 'Your answer &middot; Correct' : 'Correct answer'}</span>` : mine ? '<span class="tick">&#10007; Your answer</span>' : '';
            return `<button class="opt ${cls}" disabled><span class="l">${LET[i]}</span><span>${esc(o)}</span>${tag}</button>`;
          }).join('')}</div>
          ${q.e && q.e.length
            ? `<div class="expl"><h4>${ICON.bulb.replace('<svg', '<svg style="width:18px;height:18px;stroke:currentColor;fill:none;stroke-width:2"')} Explanation${q.ai ? ' <span class="ai-tag" title="Written by AI because the source PDF has no explanation. Treat it as a study aid and verify facts.">AI-generated &middot; verify</span>' : ''}</h4><ul>${q.e.map((e) => `<li>${esc(e)}</li>`).join('')}</ul></div>`
            : '<div class="expl none">The source PDF has no explanation for this question.</div>'}
          ${q.ocr ? '<div class="ocr-note">This question was read from an image in the PDF (OCR). If a number or name looks odd, check it against the PDF.</div>' : ''}
        </div>
        <div class="qfoot">
          <span class="grow"></span>
          <button class="btn ghost" data-act="sprev" ${pos <= 0 ? 'disabled' : ''}>Previous</button>
          <button class="btn pri" data-act="snext" ${pos < 0 || pos >= vis.length - 1 ? 'disabled' : ''}>Next</button>
        </div>
      </section>
      <aside class="palette" id="pal">
        <div class="pal-top"><div class="pal-user"><div class="avatar">${user ? esc((user.name || '?')[0].toUpperCase()) : 'Y'}</div>${user ? esc(user.name) : 'You'}</div>${p.counts}${p.legend}</div>
        <div class="sec-title">Questions (${vis.length})</div>
        <div class="pal-grid">${p.grid}</div>
      </aside>
    </div></div>`;
  scrollPal();
}

function solMove(d) {
  const vis = visibleIdx();
  const pos = vis.indexOf(sol.idx);
  const np = pos < 0 ? 0 : pos + d;
  if (np >= 0 && np < vis.length) { sol.idx = vis[np]; renderSolution(); }
}

/* ------------------------------------------------------------------ settings */
function settingsPage() {
  const m = store.settings;
  let acct;
  if (!cloud.cloudEnabled) {
    acct = `<p>Sync across devices is <b>not set up yet</b>. Your history is saved in this browser. To turn on Google sign-in + sync, add your Firebase config in <code>js/firebase-config.js</code> (steps are in the README), then push to GitHub.</p><div class="note">Until then, use <b>Export backup</b> below to move your history between devices.</div>`;
  } else if (user) {
    acct = `<p>Signed in as <b>${esc(user.name)}</b> (${esc(user.email || '')}). Your attempts sync automatically.</p><div class="row"><button class="btn" data-act="sync">Sync now</button><button class="btn ghost" data-act="signout">Sign out</button></div>`;
  } else {
    acct = `<p>Sign in with Google to keep your attempts and answers in sync across phone and laptop.</p>${cloudErr ? '<div class="note" style="margin-bottom:10px">Firebase could not load (offline or blocked). History is still saved in this browser.</div>' : ''}<button class="btn solid" data-act="signin">Sign in with Google</button>`;
  }
  mount('settings', `<h1>Settings</h1><div class="sub">Marking scheme, account sync and backups.</div>
    <div class="set-card"><h3>Marking scheme</h3><p>Used to score new attempts. Banking prelims usually award 1 mark and deduct &frac14; (0.25) for a wrong answer &mdash; change it to match your exam. Past attempts keep the scheme they were scored with.</p>
      <div class="row"><label>Marks per correct answer<input id="mc" type="number" step="0.25" min="0" value="${m.correct}"></label><label>Negative marks per wrong answer<input id="mw" type="number" step="0.05" min="0" value="${m.wrong}"></label><button class="btn solid" data-act="savemark" style="align-self:flex-end">Save</button></div></div>
    <div class="set-card"><h3>Account &amp; sync</h3>${acct}</div>
    <div class="set-card"><h3>Backup</h3><p>Your attempts are stored in this browser. Export them to a file as a safety copy, or import a file from another device.</p>
      <div class="row"><button class="btn" data-act="export">Export backup</button><label class="btn ghost" style="cursor:pointer">Import backup<input id="imp" type="file" accept="application/json,.json" hidden></label><button class="btn danger" data-act="reset">Erase local history</button></div></div>`);
  $('#imp').addEventListener('change', async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    try {
      const n = store.importJSON(await f.text());
      toast(`Imported ${n} new attempt${n === 1 ? '' : 's'}`);
      if (user) syncNow(true);
      settingsPage();
    } catch (err) { toast('Import failed: ' + err.message); }
  });
}

/* ------------------------------------------------------------------ cloud sync */
async function syncNow(silent) {
  if (!user) return;
  try {
    const r = await cloud.pullAll();
    const n = store.mergeAttempts(r.attempts);
    if (r.settings) store.setSettings(r.settings);
    const have = new Set(r.attempts.map((a) => a.id));
    for (const a of store.allAttempts()) if (!have.has(a.id)) await cloud.pushAttempt(a);
    if (!r.settings) await cloud.pushSettings(store.settings);
    if (!silent || n) toast(n ? `Synced — ${n} attempt${n > 1 ? 's' : ''} pulled from your account` : 'Everything is up to date');
    route();
  } catch (e) {
    console.warn(e);
    toast('Sync failed: ' + (e.code || e.message) + ' (check Firestore rules / sign-in domain)');
  }
}

/* ------------------------------------------------------------------ actions */
const actions = {
  burger() { $('#side').classList.toggle('open'); },
  filter(el) { ui.filter = el.dataset.k; if (ui.filter === 'all') { ui.tag = 'all'; ui.q = ''; } route(); },
  tag(el) { ui.tag = el.dataset.k; route(); },
  start(el) { closeModal(); openStart(el.dataset.id); },
  close() { closeModal(); },
  'modal-bg'(el, e) { if (e.target === el) closeModal(); },
  go(el) { closeModal(); location.hash = `#/attempt/${el.dataset.id}`; },
  fresh(el) { store.clearProgress(el.dataset.id); if (run && run.testId === el.dataset.id) run = null; closeModal(); location.hash = `#/attempt/${el.dataset.id}`; },
  solution(el) { location.hash = `#/solution/${el.dataset.id}/${el.dataset.att}`; },
  analysis(el) { location.hash = `#/result/${el.dataset.id}/${el.dataset.att}`; },
  'to-analysis'() { location.hash = `#/result/${sol.id}/${sol.attId}`; },
  leave() {
    modal(`<h2>Leave this test?</h2><p>Your answers and time are saved &mdash; you can resume from the test list at any time.</p>
      <div class="acts"><button class="btn ghost" data-act="close">Stay</button><button class="btn solid" data-act="leave-ok">Leave</button></div>`);
  },
  'leave-ok'() { persist(); stopTimer(); run = null; closeModal(); location.hash = '#/tests'; },
  pal() { $('#pal').classList.toggle('open'); },
  pause() { if (!run) return; run.paused = true; persist(); renderAttempt(); },
  resume() { if (!run) return; run.paused = false; persist(); renderAttempt(); },
  pick(el) {
    const q = cache[run.testId].questions[run.idx];
    run.answers[q.id] = Number(el.dataset.i);
    persist(); renderAttempt();
  },
  clear() { const q = cache[run.testId].questions[run.idx]; delete run.answers[q.id]; persist(); renderAttempt(); },
  mark() {
    const qs = cache[run.testId].questions, q = qs[run.idx];
    const wasMarked = !!run.marked[q.id];
    if (wasMarked) delete run.marked[q.id]; else run.marked[q.id] = 1;
    persist();
    // marking (not unmarking) moves on to the next question, except on the last one
    if (!wasMarked && run.idx < qs.length - 1) goQ(run.idx + 1); else renderAttempt();
  },
  next() { goQ(run.idx + 1); },
  prev() { goQ(run.idx - 1); },
  jump(el) { goQ(Number(el.dataset.i)); $('#pal') && $('#pal').classList.remove('open'); },
  submit() { submitDialog(); },
  finish() { finishRun(); },
  sjump(el) { sol.idx = Number(el.dataset.i); renderSolution(); },
  sprev() { solMove(-1); },
  snext() { solMove(1); },
  sfilter(el) {
    sol.filter = el.dataset.k;
    const vis = visibleIdx();
    if (vis.length && !vis.includes(sol.idx)) sol.idx = vis[0];
    renderSolution();
  },
  savemark() {
    const c = parseFloat($('#mc').value), w = parseFloat($('#mw').value);
    if (!(c > 0) || !(w >= 0)) { toast('Enter marks > 0 and a negative mark of 0 or more'); return; }
    store.setSettings({ correct: c, wrong: w });
    if (user) cloud.pushSettings(store.settings).catch(() => {});
    toast('Marking scheme saved');
  },
  signin() {
    cloud.signIn().then(closeModal).catch((e) => {
      if (e.code === 'auth/popup-closed-by-user' || e.code === 'auth/cancelled-popup-request') return;
      toast('Sign-in failed: ' + (e.code || e.message));
    });
  },
  later() { try { sessionStorage.setItem('bp.signin.skip', '1'); } catch (e) { /* ignore */ } closeModal(); },
  signout() { cloud.signOutUser().then(() => toast('Signed out')); },
  sync() { syncNow(false); },
  export() {
    const blob = new Blob([store.exportJSON()], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `bankprep-backup-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  },
  reset() {
    modal(`<h2>Erase local history?</h2><p>This removes all attempts, answers and in-progress tests stored in <b>this browser</b>. ${user ? 'Your cloud copy is not deleted and will sync back on next sign-in.' : 'Export a backup first if you want to keep them.'}</p>
      <div class="acts"><button class="btn ghost" data-act="close">Cancel</button><button class="btn danger" data-act="reset-ok">Erase</button></div>`);
  },
  'reset-ok'() { store.reset(); closeModal(); toast('Local history erased'); route(); },
};

document.addEventListener('click', (e) => {
  const el = e.target.closest('[data-act]');
  if (!el || el.disabled) return;
  if (run && run.paused && $('.exam') && !['resume', 'leave', 'leave-ok', 'close', 'modal-bg', 'burger'].includes(el.dataset.act)) return; // paused: only Resume / Leave work
  const f = actions[el.dataset.act];
  if (f) f(el, e);
});

document.addEventListener('keydown', (e) => {
  if (e.target.matches('input, textarea, select') || e.ctrlKey || e.metaKey || e.altKey) return;
  const exam = $('.exam');
  if (!exam) return;
  if ($('#modal .overlay')) { if (e.key === 'Escape') closeModal(); return; }
  if (run && location.hash.startsWith('#/attempt/')) {
    if (run.paused) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); actions.resume(); } return; }
    const t = cache[run.testId], q = t.questions[run.idx], k = e.key.toLowerCase();
    let i = 'abcdefgh'.indexOf(k); if (i < 0 && /^[1-8]$/.test(k)) i = Number(k) - 1;
    if (i >= 0 && i < q.o.length) { run.answers[q.id] = i; persist(); renderAttempt(); }
    else if (e.key === 'ArrowRight' || k === 'n') goQ(run.idx + 1);
    else if (e.key === 'ArrowLeft' || k === 'p') goQ(run.idx - 1);
    else if (k === 'm') actions.mark();
    else if (k === 'x' || e.key === 'Backspace' || e.key === 'Delete') actions.clear();
  } else if (location.hash.startsWith('#/solution/')) {
    if (e.key === 'ArrowRight' || e.key.toLowerCase() === 'n') solMove(1);
    else if (e.key === 'ArrowLeft' || e.key.toLowerCase() === 'p') solMove(-1);
  }
});

window.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') persist(); });
window.addEventListener('beforeunload', persist);

/* ------------------------------------------------------------------ router */
function route() {
  const [path, query = ''] = location.hash.replace(/^#\/?/, '').split('?');
  const parts = path.split('/').filter(Boolean).map(decodeURIComponent);
  const qs = new URLSearchParams(query);
  const page = parts[0] || 'home';
  if (page !== 'attempt') stopTimer();
  window.scrollTo(0, 0);
  if (!tests.length) return;
  const need = (id) => { if (!byId(id)) { location.hash = '#/tests'; return false; } return true; };
  switch (page) {
    case 'home': return homePage();
    case 'tests': return listPage('tests');
    case 'attempted': return listPage('attempted');
    case 'settings': return settingsPage();
    case 'attempt': if (need(parts[1])) attemptPage(parts[1]); return;
    case 'result': if (need(parts[1])) resultPage(parts[1], parts[2]); return;
    case 'solution': if (need(parts[1])) solutionPage(parts[1], parts[2], Number(qs.get('q')) || 0); return;
    default: location.hash = '#/';
  }
}
window.addEventListener('hashchange', () => { closeModal(); route(); });
store.onChange(() => { /* views re-render on navigation */ });

// Ask visitors who are not signed in to register / sign in with Google, so the history follows them to every device.
function askSignIn() {
  if (user || cloudErr || !cloud.cloudEnabled) return;
  try { if (sessionStorage.getItem('bp.signin.skip')) return; } catch (e) { /* storage blocked: ask anyway */ }
  if ((location.hash.split('/')[1] || '') === 'attempt') return;     // never interrupt a test in progress
  modal(`<h2>Sign in to save your progress</h2>
    <p>Register or sign in with your Google account once. Your attempts, answers and analysis are then saved online and are the same on your phone and your laptop.</p>
    <div class="row" style="margin-top:14px"><button class="btn solid" data-act="signin">Continue with Google</button><button class="btn ghost" data-act="later">Not now</button></div>
    <p style="font-size:13px;opacity:.75;margin-top:12px">Use the same Google account on every device. Without signing in, your history stays only in this browser.</p>`);
}

async function boot() {
  app.innerHTML = '<div class="page"><div class="empty">Loading tests…</div></div>';
  try {
    const r = await fetch('data/index.json', { cache: 'no-cache' });
    if (!r.ok) throw new Error(r.status);
    tests = await r.json();
  } catch (e) {
    app.innerHTML = `<div class="page"><div class="empty"><h2>Could not load the test list</h2><p>If you opened <code>index.html</code> directly from disk, run a small web server instead:<br><code>python3 -m http.server 8000</code> in this folder, then open <code>http://localhost:8000</code>. On GitHub Pages this works automatically.</p></div></div>`;
    return;
  }
  route();
  cloud.initCloud(async (u, err) => {
    user = u;
    cloudErr = !!err;
    if (u) { await syncNow(true); return; }
    route();
    askSignIn();
  });
}
boot();
