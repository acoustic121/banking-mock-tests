"""Fill in missing explanations with the Gemini API (used by build_tests.py).

- Only questions that have NO explanation from the PDF are sent to the AI.
- The correct answer always comes from the PDF; the AI only explains it.
- Results are cached in tools/ai_explanations.json (commit it), so each question is explained once
  and rebuilding never loses or regenerates them.
- Needs an API key: set GEMINI_API_KEY in your environment, or put  GEMINI_API_KEY=...  in a file named .env
  in the repo root (.env is git-ignored). Free key: https://aistudio.google.com/apikey
- Optional: GEMINI_MODEL=<model name> to force a model; otherwise the newest "flash" model is picked automatically.
"""
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

API = 'https://generativelanguage.googleapis.com/v1beta'
BATCH = 8            # questions per request
PAUSE = 5            # seconds between requests (free tier allows roughly 10-15 per minute)
LETTERS = 'ABCDEFGH'

PROMPT = """You are a tutor for Indian banking exams (SBI/IBPS/RRB Clerk, PO). Below are multiple-choice questions.
The correct option for each question is GIVEN - do not question it. For each question write a short explanation
for revision, as 2 to 4 bullet points (each under 200 characters, plain English):
  * the first bullet says why the given option is correct;
  * the others give 1-3 useful related facts a student should remember for the exam.
Strict rules:
  * Never contradict the given correct answer.
  * Do not invent specific numbers, dates, names or figures you are not sure about. Many questions are about very recent
    events (2026) that you may not know: in that case use only what the question and options state, plus well-established
    general background (for example what an institution or scheme is, its headquarters or founding year only if you are sure).
  * No markdown, no numbering inside the bullets.
Return ONLY a JSON array, one object per question: [{"id": "<id>", "bullets": ["...", "..."]}]

Questions:
"""


def load_env(repo_dir):
    p = os.path.join(repo_dir, '.env')
    if os.path.exists(p):
        for line in open(p, encoding='utf-8'):
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"\''))


def _http(method, url, key, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={'x-goog-api-key': key, 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def pick_model(key, models):
    """Newest stable 'flash' model that supports generateContent. `models` = API model list."""
    best = None
    for m in models:
        name = m.get('name', '').replace('models/', '')
        if 'generateContent' not in m.get('supportedGenerationMethods', []):
            continue
        mt = re.fullmatch(r'gemini-(\d+(?:\.\d+)?)-flash(-preview[\w\-]*)?', name)
        if not mt:
            continue
        rank = (0 if mt.group(2) else 1, float(mt.group(1)))   # prefer stable models, then the higher version
        if best is None or rank > best[0]:
            best = (rank, name)
    return best[1] if best else None


def _call(key, model, prompt):
    body = {'contents': [{'parts': [{'text': prompt}]}],
            'generationConfig': {'temperature': 0.3, 'responseMimeType': 'application/json'}}
    r = _http('POST', f'{API}/models/{model}:generateContent', key, body)
    return r['candidates'][0]['content']['parts'][0]['text']


def _clean(bullets):
    out = []
    for b in bullets if isinstance(bullets, list) else []:
        if not isinstance(b, str):
            continue
        b = re.sub(r'^\s*([•\-*–]|\d+[\.\)])\s*', '', b).strip()
        if len(b) > 300:
            b = b[:300].rsplit(' ', 1)[0] + '…'
        if len(b) >= 8:
            out.append(b)
    return out[:5]


def _explain_batch(key, model, items):
    lines = []
    for it in items:
        opts = ' | '.join(f'{LETTERS[i]}) {o}' for i, o in enumerate(it['o']))
        lines.append(f"id: {it['id']}\nQuestion: {it['q']}\nOptions: {opts}\n"
                     f"Correct answer: {LETTERS[it['a']]}) {it['o'][it['a']]}\n")
    text = _call(key, model, PROMPT + '\n'.join(lines))
    data = json.loads(text)
    ids = {it['id'] for it in items}
    got = {}
    for d in data if isinstance(data, list) else []:
        if isinstance(d, dict) and d.get('id') in ids:
            b = _clean(d.get('bullets'))
            if len(b) >= 2:
                got[d['id']] = b
    return got


def fill(rows, cache_path, limit=None, log=print):
    """rows: question dicts with keys id,q,o,a,e. Sets row['e'] and row['ai']=1 where an explanation is added.
    Returns (added_from_cache, generated, still_missing)."""
    cache = {}
    if os.path.exists(cache_path):
        cache = json.load(open(cache_path, encoding='utf-8'))
    todo = []
    from_cache = 0
    for r in rows:
        if r['e']:
            continue
        k = f"{r['id']}:{r['a']}"
        if k in cache:
            r['e'], r['ai'] = cache[k]['b'], 1
            from_cache += 1
        else:
            todo.append(r)
    generated = 0
    key = os.environ.get('GEMINI_API_KEY', '').strip()
    if todo and not key:
        log(f"  {len(todo)} questions have no explanation. Set GEMINI_API_KEY (see tools/ai_explain.py) to add AI explanations.")
        return from_cache, 0, len(todo)
    if todo:
        try:
            model = os.environ.get('GEMINI_MODEL', '').strip()
            if not model:
                models = _http('GET', f'{API}/models?pageSize=200', key).get('models', [])
                model = pick_model(key, models)
                if not model:
                    log('  Could not find a Gemini "flash" model for this key. Set GEMINI_MODEL=<model name>.')
                    return from_cache, 0, len(todo)
            log(f"  Asking Gemini ({model}) to explain {len(todo)} questions in batches of {BATCH}...")
            queue = todo[:limit] if limit else todo
            for i in range(0, len(queue), BATCH):
                batch = queue[i:i + BATCH]
                got = None
                for attempt in range(5):
                    try:
                        got = _explain_batch(key, model, batch)
                        break
                    except urllib.error.HTTPError as e:
                        msg = e.read().decode('utf-8', 'replace')[:300]
                        if e.code in (429, 500, 503):
                            wait = 20 * (attempt + 1)
                            log(f"    API busy/limit ({e.code}); waiting {wait}s...")
                            time.sleep(wait)
                        else:
                            raise RuntimeError(f"Gemini API error {e.code}: {msg}")
                    except (json.JSONDecodeError, KeyError, IndexError):
                        log('    unreadable AI reply; retrying...')
                        time.sleep(3)
                if got is None:
                    log('    giving up for now; run again later to continue (progress is saved).')
                    break
                for r in batch:
                    if r['id'] in got:
                        cache[f"{r['id']}:{r['a']}"] = {'b': got[r['id']], 'm': model, 't': datetime.date.today().isoformat()}
                        r['e'], r['ai'] = got[r['id']], 1
                        generated += 1
                json.dump(cache, open(cache_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
                log(f"    {min(i + BATCH, len(queue))}/{len(queue)} done")
                time.sleep(PAUSE)
        except (RuntimeError, urllib.error.URLError) as e:
            log(f"  AI step stopped: {e}")
    missing = sum(1 for r in rows if not r['e'])
    return from_cache, generated, missing
