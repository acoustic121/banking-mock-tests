#!/usr/bin/env python3
"""Build the mock-test data (data/index.json + data/tests/*.json) from slide-style MCQ PDFs.

Usage:
    python3 tools/build_tests.py                      # reads ~/Downloads/test series GK
    python3 tools/build_tests.py --src /path/to/pdfs  # any other folder

Needs PyMuPDF:  pip3 install pymupdf
Only English text is kept (Hindi lines are dropped). Questions whose answer key
cannot be found in the PDF are skipped and listed in the report.
"""
import fitz, re, json, os, glob, sys, collections

DEV = re.compile(r'[ऀ-ॿ]')
OPT = re.compile(r'^\s*[\(\[]?([A-Ea-e])\s*[\)\.\]]\s*(.*)$')
OPT_SP = re.compile(r'^\s*([A-E])\s+(\S.*)$')
JUNK = re.compile(
    r'SHEETAL|USE CODE|OLIVEBOARD|MAXIMUM DISCOUNT|t\.me/|sheetalshar|THOUGHT OF THE DAY|supercoaching|'
    r'Download the|testbook\.com|MA.AM OFFICIAL|^\s*@\s*\d|Month Best MCQs|Month Revision|^(BANK|SSC|UPSC|RAILWAY|STATE EXAM)$', re.I)
TICKCH = '✓✔✅☑√'
TICK = re.compile('[' + TICKCH + ']')
BULLET = re.compile(r'^\s*([•●▪◦\-–—*]|\d{1,2}\s*[\)\.]|[A-Za-z]\s*[\)])\s+')


def page_lines(page):
    raw = []
    for b in page.get_text("dict")["blocks"]:
        if b["type"] != 0:
            continue
        for l in b["lines"]:
            sp = [s for s in l["spans"] if s["text"].strip()]
            if not sp:
                continue
            t = "".join(s["text"] for s in l["spans"]).replace(" ", " ").strip()
            if not t:
                continue
            raw.append(dict(t=t, c=sp[0]["color"], f=sp[0]["flags"] & 16, font=sp[0]["font"], y=l["bbox"][1],
                            x=l["bbox"][0], bb=list(l["bbox"]),
                            cols=tuple(sorted({x["color"] for x in sp})), size=round(sp[0]["size"])))
    ticks = [l for l in raw if re.fullmatch(r'\s*[' + TICKCH + r']\s*', l["t"])]
    rest = [l for l in raw if l not in ticks]
    # a lone option letter ("A", "B." ...) belongs to the text on the same row, wherever it was written
    LONE = re.compile(r'[A-Ea-e][\.\)]?')
    lone = [l for l in rest if LONE.fullmatch(l["t"])]
    used = set()
    for lt in lone:
        mates = [l for l in rest if l is not lt and id(l) not in used and not LONE.fullmatch(l["t"])
                 and abs(l["y"] - lt["y"]) <= 6 and abs(((l["bb"][1] + l["bb"][3]) - (lt["bb"][1] + lt["bb"][3])) / 2) <= 8
                 and 0 < (l["x"] - lt["x"]) < 120 or (id(l) not in used and l is not lt and not LONE.fullmatch(l["t"]) and abs(l["y"] - lt["y"]) <= 6 and 0 < (lt["x"] - l["bb"][2]) < 60)]
        if len(mates) == 1:
            m = mates[0]
            used.add(id(m)); used.add(id(lt))
            m["_lone"] = lt
    out = []
    for l in rest:
        if id(l) in used and "_lone" not in l:
            continue                      # the lone letter itself, merged into its mate
        if "_lone" in l:
            lt = l.pop("_lone")
            if l["x"] > lt["x"]:
                l["t"] = lt["t"] + " " + l["t"]; l["x"] = lt["x"]
            else:
                l["t"] = lt["t"] + " " + l["t"]
            l["bb"] = [min(l["bb"][0], lt["bb"][0]), min(l["bb"][1], lt["bb"][1]), max(l["bb"][2], lt["bb"][2]), max(l["bb"][3], lt["bb"][3])]
            l["cols"] = tuple(sorted(set(l["cols"]) | set(lt["cols"])))
            if lt["c"] != 0xffffff and l["c"] == 0xffffff:
                l["c"] = lt["c"]
        out.append(l)
    for l in out:
        l["tick"] = bool(TICK.search(l["t"]))
    out.sort(key=lambda l: (l["y"], l["x"]))
    return out, ticks


def tidy(t):
    t = re.sub(r'\s+', ' ', t).strip()
    t = re.sub(r'\s*[–—\-/|]\s*$', '', t)
    return t.strip()


def cut_hi(t):
    """English-only text from a bilingual string (Hindi may come before or after a ' / ' separator)."""
    t = re.sub(r'\s+', ' ', t).strip()
    if not DEV.search(t):
        return tidy(t)
    segs = [x.strip() for x in re.split(r'\s*/\s+|\s+/\s*', t)]
    clean = [x for x in segs if x and not DEV.search(x)]
    if clean:
        keep = [clean[0]]
        for c in clean[1:]:
            n0, n1 = norm(keep[-1]), norm(c)
            if n0 == n1 or n0.startswith(n1) or n1.startswith(n0):
                continue
            keep.append(c)
        return tidy(" / ".join(keep))
    m = DEV.search(t)
    t = t[:m.start()]
    t = re.sub(r'\s*(प्रश्न|Q)\s*:?\s*$', '', t.strip())
    return tidy(t)


def norm(s):
    return re.sub(r'[^a-z0-9]', '', s.lower())


def qsame(a, b):
    na, nb = norm(a), norm(b)
    n = min(len(na), len(nb), 60)
    return n >= 12 and na[:n] == nb[:n]


def option_seq(L, rx, gappy=False):
    seq = []
    want = "A"
    for i, l in enumerate(L):
        m = rx.match(l["t"])
        if not m:
            continue
        k = m.group(1).upper()
        if k == want or (gappy and k > want[0] if False else False):
            pass
        if gappy:
            if (not seq and k <= "C") or (seq and k > seq[-1][1]):
                seq.append((i, k, m.group(2)))
        elif k == want:
            seq.append((i, want, m.group(2)))
            want = chr(ord(want) + 1)
    return seq


def parse_page(page, gappy=False):
    L0, ticks = page_lines(page)
    L = [l for l in L0 if not JUNK.search(l["t"])]
    need = 1 if gappy else 4
    seq = option_seq(L, OPT, gappy)
    if len(seq) < need:
        s2 = option_seq(L, OPT_SP, gappy)
        if len(s2) >= need:
            seq = s2
    if len(seq) < need:
        return None
    first = seq[0][0]
    qtext = cut_hi(" ".join(l["t"] for l in L[:first]))
    qtext = re.sub(r'^\s*(Q\s*\.?\s*\d*\s*[\.\):]|\d{1,3}\s*[\.\)])\s*', '', qtext)
    opts = []
    consumed = set()
    for n, (i, k, rest) in enumerate(seq):
        end = seq[n + 1][0] if n + 1 < len(seq) else len(L)
        txt = [rest]
        base = L[i]
        prev = base
        consumed.add(i)
        for j in range(i + 1, end):
            l = L[j]
            h = max(prev["bb"][3] - prev["bb"][1], 8)
            if (re.fullmatch(r'[A-E]', l["t"]) or l["font"] != base["font"]
                    or l["size"] != base["size"] or (l["bb"][1] - prev["bb"][3]) > 0.6 * h):
                break
            txt.append(l["t"])
            consumed.add(j)
            prev = l
        full = cut_hi(" ".join(txt))
        opts.append(dict(k=k, t=full, style=(base["c"], base["f"], base["font"]), tick=base["tick"],
                         y=base["y"], bb=base["bb"], cols=base["cols"]))
    # ticks that stand alone: attach to the option row whose vertical centre is nearest
    for tk in ticks:
        cy = (tk["bb"][1] + tk["bb"][3]) / 2
        best = min(opts, key=lambda o: abs((o["bb"][1] + o["bb"][3]) / 2 - cy))
        best["tick"] = True
    # leftover text after the last option = extra explanation printed on the answer slide
    lastidx = max(consumed)
    tail = []
    for l in L[lastidx + 1:]:
        if re.fullmatch(r'[A-E]', l["t"]):
            continue
        t = cut_hi(l["t"]) if DEV.search(l["t"]) else l["t"]
        if t and len(t) > 2:
            tail.append(t)
    # lone answer-letter line after the options (e.g. "A" in yellow at the bottom)
    last_y = max(o["y"] for o in opts)
    lone = [l for l in L if re.fullmatch(r'[A-E]', l["t"]) and l["y"] >= last_y - 5]
    letter = lone[-1]["t"] if lone else None
    return dict(q=qtext, opts=opts, L=L, letter=letter, first=first, nopt=len(seq), tail=tail)


def fills(page):
    r = []
    for d in page.get_drawings():
        if d.get("fill") is not None:
            rc = d["rect"]
            if rc.width > 20 and rc.height > 8 and rc.width < page.rect.width * 0.98:
                r.append((tuple(round(c, 2) for c in d["fill"]), rc))
    return r


def detect_answer(qp, ap, qpage, apage):
    ao = ap["opts"]
    qmap = {o["k"]: o for o in qp["opts"]}
    t = [o["k"] for o in ao if o["tick"]]
    if len(t) == 1:
        return t[0], "tick"
    if ap.get("letter"):
        return ap["letter"], "letter"
    if qp is not ap:
        d = [a["k"] for a in ao if a["k"] in qmap and (a["style"] != qmap[a["k"]]["style"] or a["cols"] != qmap[a["k"]]["cols"])]
        if len(d) == 1:
            return d[0], "style"
    cnt = collections.Counter(o["style"] for o in ao)
    if len(cnt) > 1:
        odd = [o["k"] for o in ao if cnt[o["style"]] == 1]
        if len(odd) == 1:
            return odd[0], "outlier"
    fa = fills(apage)
    fq = {(c, round(r.x0), round(r.y0)) for c, r in fills(qpage)} if qp is not ap else set()
    new = [(c, r) for c, r in fa if (c, round(r.x0), round(r.y0)) not in fq]
    hit = []
    for o in ao:
        cy = (o["bb"][1] + o["bb"][3]) / 2
        for c, r in new:
            if r.y0 - 2 <= cy <= r.y1 + 2 and r.x0 - 5 <= o["bb"][0] <= r.x1:
                hit.append(o["k"])
                break
    if len(hit) == 1:
        return hit[0], "fill"
    return None, "none"


def explanation(doc, idxs):
    """text paragraphs from pages in idxs, English only."""
    paras = []
    for i in idxs:
        L, _ = page_lines(doc[i])
        L = [l for l in L if not JUNK.search(l["t"])]
        L.sort(key=lambda l: (round(l["y"]), l["x"]))
        prev = None
        cur = None
        for l in L:
            t = l["t"]
            if DEV.search(t):
                t = cut_hi(t)
                if not t:
                    continue
            if len(t) < 3:
                continue
            newp = False
            if prev is None:
                newp = True
            elif BULLET.match(t):
                newp = True
            elif l["y"] - prev["bb"][3] > 14:
                newp = True
            if newp:
                cur = [t]
                paras.append(cur)
            else:
                cur.append(t)
            prev = l
    out = []
    for p in paras:
        s = tidy(" ".join(p))
        s = re.sub(r'^[•●▪◦\-–—*]\s*', '', s)
        if len(s) > 2:
            out.append(s)
    return out


def parse_pdf(path):
    doc = fitz.open(path)
    pages = [parse_page(p) for p in doc]
    gap = {}
    for i, p in enumerate(doc):
        if pages[i] is None and i > 0 and pages[i - 1] is not None:
            gap[i] = parse_page(p, gappy=True)
    qs = []
    i = 0
    n = len(pages)
    while i < n:
        pp = pages[i]
        if pp is None:
            i += 1
            continue
        same = False
        nx = pages[i + 1] if i + 1 < n else None
        if nx is None and (i + 1) in gap and gap[i + 1] is not None:
            nx = gap[i + 1]
        if nx is not None:
            same = qsame(nx["q"], pp["q"])
        if same:
            ap = nx
            ans, how = detect_answer(pp, ap, doc[i], doc[i + 1])
            last = i + 1
        else:
            ans, how = detect_answer(pp, pp, doc[i], doc[i])
            if ans is None:
                how = "single"
            last = i
        # explanation pages: following non-question pages until next question page
        ex = []
        j = last + 1
        while j < n and pages[j] is None and j - last <= 4:
            ex.append(j)
            j += 1
        qs.append(dict(q=pp["q"], o=[o["t"] for o in pp["opts"]], a=ans, how=how, pg=i + 1, ex=ex, _doc=doc,
                       tail=(ap["tail"] if same else [])))
        i = last + 1
    for q in qs:
        tl=q.pop("tail")
        q["e"] = ([tidy(" ".join(tl))] if tl else []) + explanation(doc, q.pop("ex"))
        q.pop("_doc")
    return qs, doc



import argparse, datetime, hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def slug(name):
    s = re.sub(r'\.pdf$', '', name, flags=re.I)
    s = re.sub(r'[^A-Za-z0-9]+', '-', s).strip('-').lower()
    return s


def title_of(name):
    t = re.sub(r'\.pdf$', '', name, flags=re.I).replace('_', ' ')
    return re.sub(r'\s+', ' ', t).strip()


def tag_of(title):
    t = title.lower()
    if 'sbi clerk' in t: return 'SBI Clerk'
    if 'rrb clerk' in t: return 'RRB Clerk'
    if 'govt scheme' in t: return 'Govt Schemes'
    if 'digital' in t: return 'Digital Awareness'
    if 'banking' in t: return 'Banking & Financial CA'
    if 'current affairs' in t or 'monthly' in t or 'cal' in t.split(): return 'Monthly Current Affairs'
    return 'General'


def qid(q):
    return hashlib.sha1(norm(q).encode()).hexdigest()[:10]


def clean_expl(items):
    out = []
    for e in items:
        e = re.sub(r'^\s*(\d{1,2}\s*[\)\.]|[•●▪◦\-–—*])\s*', '', e).strip()
        if len(e) < 4 or re.fullmatch(r'[\W\d]+', e):
            continue
        if len(e) > 300:
            cut = e[:300]
            cut = cut[:cut.rfind(' ')] if ' ' in cut else cut
            e = cut.rstrip(',;: ') + '…'
        out.append(e)
        if len(out) >= 6:
            break
    return out


def load_overrides():
    """tools/answer_overrides.json: {"<test-id>": {"<start of question text>": "C", ...}, ...}
    Use it to fix any answer the PDF parser got wrong (e.g. a slide with hand-drawn marks)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'answer_overrides.json')
    if os.path.exists(path):
        return {k: v for k, v in json.load(open(path)).items() if not k.startswith('_')}
    return {}


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description='Build the mock-test data from PDFs and (optionally) add AI explanations.')
    ap.add_argument('--src', default=os.path.expanduser('~/Downloads/test series GK'))
    ap.add_argument('--out', default=os.path.join(here, '..', 'data'))
    ap.add_argument('--no-ai', action='store_true', help='do not add AI explanations')
    ap.add_argument('--ai-limit', type=int, default=None, help='max number of NEW AI explanations this run (try 5 first)')
    ap.add_argument('--list-missing', action='store_true', help='write tools/missing_explanations.json (questions with no explanation) and stop')
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    os.makedirs(os.path.join(out, 'tests'), exist_ok=True)
    idx_path = os.path.join(out, 'index.json')
    old = {}
    if os.path.exists(idx_path):
        for t in json.load(open(idx_path)):
            old[t['id']] = t
    today = datetime.date.today().isoformat()
    overrides = load_overrides()
    built = []
    print(f"Reading PDFs from: {a.src}\n")
    for f in sorted(glob.glob(os.path.join(a.src, '*.pdf'))):
        name = os.path.basename(f)
        qs, doc = parse_pdf(f)
        seen = set(); rows = []; dropped = collections.Counter()
        for q in qs:
            if not q['a']:
                dropped['no answer key in PDF'] += 1; continue
            if len(q['o']) < 2 or any(not o for o in q['o']):
                dropped['options missing/unreadable'] += 1; continue
            ai = ord(q['a']) - 65
            if ai >= len(q['o']):
                dropped['bad answer letter'] += 1; continue
            if len(q['q']) < 8:
                dropped['question text unreadable'] += 1; continue
            key = norm(q['q']) + '|' + '|'.join(norm(o) for o in q['o'])
            if key in seen:
                dropped['duplicate'] += 1; continue
            seen.add(key)
            for prefix, letter in overrides.get(slug(name), {}).items():
                if q['q'].lower().startswith(prefix.lower()) and 0 <= ord(letter) - 65 < len(q['o']):
                    ai = ord(letter) - 65
            rows.append(dict(id=qid(q['q']), q=q['q'], o=q['o'], a=ai, e=clean_expl(q['e'])))
        # two different questions can share a hash only if text is identical; make ids unique anyway
        ids = collections.Counter(r['id'] for r in rows)
        for r in rows:
            if ids[r['id']] > 1:
                r['id'] = hashlib.sha1((r['id'] + '|'.join(r['o'])).encode()).hexdigest()[:10]
        title = title_of(name)
        built.append(dict(tid=slug(name), title=title, rows=rows, dropped=dropped))
        pdf_expl = sum(1 for r in rows if r['e'])
        extra = f"  (skipped: {dict(dropped)})" if dropped else ''
        print(f"{title[:62]:62} {len(rows):4} questions, {pdf_expl:4} explained in PDF{extra}")

    if a.list_missing:
        cache = {}
        cp = os.path.join(here, 'ai_explanations.json')
        if os.path.exists(cp):
            cache = json.load(open(cp, encoding='utf-8'))
        miss = [dict(key=f"{r['id']}:{r['a']}", question=r['q'], options=r['o'], correct=chr(65 + r['a']))
                for b in built for r in b['rows'] if not r['e'] and f"{r['id']}:{r['a']}" not in cache]
        json.dump(miss, open(os.path.join(here, 'missing_explanations.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(f"\n{len(miss)} questions need an explanation -> tools/missing_explanations.json")
        return

    # ---- explanations the PDF does not have: reuse cached AI ones, generate the rest ----
    allrows = [r for b in built for r in b['rows']]
    if not a.no_ai:
        import ai_explain
        ai_explain.load_env(os.path.join(here, '..'))
        print('\nExplanations for questions the PDF does not explain:')
        cached, gen, missing = ai_explain.fill(allrows, os.path.join(here, 'ai_explanations.json'), limit=a.ai_limit)
        print(f"  from cache: {cached}, newly written by AI: {gen}, still without explanation: {missing}")

    index = []
    for b in built:
        json.dump(dict(id=b['tid'], title=b['title'], questions=b['rows']),
                  open(os.path.join(out, 'tests', b['tid'] + '.json'), 'w'), ensure_ascii=False, separators=(',', ':'))
        index.append(dict(id=b['tid'], title=b['title'], tag=tag_of(b['title']), count=len(b['rows']),
                          withExpl=sum(1 for r in b['rows'] if r['e']), withAi=sum(1 for r in b['rows'] if r.get('ai')),
                          file=f"data/tests/{b['tid']}.json", added=old.get(b['tid'], {}).get('added', today)))
    index.sort(key=lambda t: t['title'].lower())
    json.dump(index, open(idx_path, 'w'), ensure_ascii=False, indent=1)
    print(f"\nWrote {len(index)} tests, {sum(t['count'] for t in index)} questions -> {out}")


if __name__ == '__main__':
    main()
