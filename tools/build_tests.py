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
    r'SHEETAL\s*SHARMA|SHEETALTO|USE CODE|OLIVEBOARD|MAXIMUM DISCOUNT|t\.me/|sheetalshar|THOUGHT OF THE DAY|supercoaching|'
    r'Download the|testbook\.com|MA.AM OFFICIAL|^\s*@\s*\d|Month Best MCQs|Month Revision|^(BANK|SSC|UPSC|RAILWAY|STATE EXAM)$', re.I)
TICKCH = '✓✔✅☑√'
TICK = re.compile('[' + TICKCH + ']')
BULLET = re.compile(r'^\s*([•●▪◦\-–—*]|\d{1,2}\s*[\)\.]|[A-Za-z]\s*[\)])\s+')


# ----------------------------------------------------------------------------------------------
# OCR for slides whose text is baked into an image (macOS Vision via tools/ocr_vision.swift)
# ----------------------------------------------------------------------------------------------
import subprocess, tempfile, shutil
OCR = {}          # (pdf path, page index) -> list of line dicts (same shape as page_lines output)
HERE = os.path.dirname(os.path.abspath(__file__))
AD = re.compile(r'oliveboard|testbook|download|super\s*pass|coupon|375\+|exams covered|telegram|instagram|youtube|'
                r'www\.|\.com|home\s*work|comment\s*box|subscribers|GA WITH SHEETAL|follow us|scan the qr|better preparation|'
                r'question batch|score booster|exam-oriented|performance improvement|topic-wise|leads to bigger|mains 20\d\d|'
                r'all-in-one guide|thank\s*you|hinglish|ace banking|with ga!|rrb exam with', re.I)
OPT_START = re.compile(r'^\s*[\(\[]?[A-Ea-e]\s*[\)\.\]]')


def ocr_binary():
    """Path of the compiled OCR helper (compiled on first use, about a minute), or None if unavailable."""
    exe = os.path.join(HERE, '.bin', 'ocr_vision')
    src = os.path.join(HERE, 'ocr_vision.swift')
    if os.path.exists(exe) and os.path.getmtime(exe) >= os.path.getmtime(src):
        return exe
    if sys.platform != 'darwin' or not shutil.which('swiftc'):
        return None
    os.makedirs(os.path.dirname(exe), exist_ok=True)
    print('  (first use: compiling the OCR helper, this takes about a minute)')
    r = subprocess.run(['swiftc', '-O', src, '-o', exe], capture_output=True, text=True)
    return exe if r.returncode == 0 and os.path.exists(exe) else None


# the OCR sometimes returns Cyrillic look-alikes for Latin letters (e.g. "А)" for "A)")
_CYR = str.maketrans({'А': 'A', 'В': 'B', 'С': 'C', 'Е': 'E', 'Н': 'H', 'К': 'K', 'М': 'M', 'О': 'O', 'Р': 'P', 'Т': 'T', 'Х': 'X',
                      'а': 'a', 'в': 'B', 'с': 'c', 'е': 'e', 'о': 'o', 'р': 'p', 'х': 'x', 'у': 'y', 'і': 'i', 'ѕ': 's'})


def _fix_ocr(lines):
    out = []
    for l in lines:
        l = dict(l)
        l['t'] = l['t'].translate(_CYR)
        if AD.search(l['t']):
            continue                      # ad/banner text (also applied to cached OCR lines)
        l['t'] = re.sub(r'\b(?:Al|Ai)\b(?=[- ](?:powered|based|driven|enabled|assisted|led|tool|platform|model|chatbot|agent|fintech))', 'AI', l['t'])
        if OPT_START.match(l['t']):
            l['t'] = re.sub(r'(?<=[A-Z]{3}) [Vv√]$', '', l['t'])   # a hand-drawn tick after an ALL-CAPS answer, read as "V"
        out.append(l)
    return out


def _native_lines(page):
    L, _ = page_lines(page, native_only=True)
    return [l for l in L if not JUNK.search(l['t'])]


def needs_ocr(page):
    if len(_native_lines(page)) > 3:
        return False
    area = page.rect.width * page.rect.height
    return any((b[2] - b[0]) * (b[3] - b[1]) > 0.18 * area for b in (im['bbox'] for im in page.get_image_info()))


def _classify(img, box):
    """'red' | 'blue' | 'dark' for the ink inside box (pixel coords) - used to drop hand-written marks."""
    x0, y0, x1, y1 = [int(v) for v in box]
    crop = img.crop((max(x0, 0), max(y0, 0), max(x1, x0 + 1), max(y1, y0 + 1)))
    px = list(crop.getdata())
    red = sum(1 for r, g, b in px if r > 150 and g < 95 and b < 95)
    blue = sum(1 for r, g, b in px if b > 140 and r < 100 and g < 130 and b - r > 60)
    dark = sum(1 for r, g, b in px if r < 110 and g < 110 and b < 110)
    ink = red + blue + dark
    if ink == 0:
        return 'dark'
    if red / ink > 0.35:
        return 'red'
    if blue / ink > 0.35:
        return 'blue'
    return 'dark'


def _first_glyph_bars(img, tok, iw, ih):
    """Number of wide horizontal bars in the first real glyph of a token: 2 for the rupee sign, 1 for a digit 7.
    Thin leading glyphs (a bracket) are skipped."""
    x, y, h = tok['x'] * iw, tok['y'] * ih, tok['h'] * ih
    crop = img.crop((max(int(x) - 4, 0), int(y), int(x + max(h * 2.2, 12)), int(y + h))).convert('L')
    W, H = crop.size
    px = crop.load()
    col_ink = [any(px[c, r] < 140 for r in range(H)) for c in range(W)]
    groups, c = [], 0
    while c < W:
        if col_ink[c]:
            s = c
            while c < W and col_ink[c]:
                c += 1
            groups.append((s, c))
        else:
            c += 1
    for (x0, x1) in groups[:3]:
        gw = x1 - x0
        if gw < 0.3 * h:               # bracket, comma, dot, or a narrow digit such as 1
            continue
        clusters, inrun = 0, False
        for r in range(H):
            frac = sum(1 for cc in range(x0, x1) if px[cc, r] < 140) / gw
            if frac >= 0.6 and not inrun:
                clusters += 1
                inrun = True
            elif frac < 0.6:
                inrun = False
        return clusters
    return 0


def _fix_rupee(text, toks, img, iw, ih, confirmed=frozenset()):
    """The OCR reads the rupee sign as 7, Z, ', ` or a dot. Decide by the glyph shape and put a real ₹ back."""
    pos = 0
    for tk in toks or []:
        i = text.find(tk['s'], pos)
        if i < 0:
            continue
        pos = i + len(tk['s'])
        first = tk['s'][0]
        bars = _first_glyph_bars(img, tk, iw, ih)
        if bars >= 2 or first in '·`' or tk['s'] in confirmed:
            text = text[:i] + '₹' + tk['s'][1:] + text[pos:]
            pos = i + len(tk['s'])
    return text


def run_ocr(path, doc):
    """Fill OCR[(doc.name, i)] for pages of doc that need it. Results are cached by file content in tools/.cache/."""
    todo = [i for i, p in enumerate(doc) if needs_ocr(p)]
    if not todo:
        return 0
    import hashlib as _h
    h = _h.sha1()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    cdir = os.path.join(HERE, '.cache')
    cfile = os.path.join(cdir, f'ocr-v8-{h.hexdigest()[:16]}.json')
    if os.path.exists(cfile):
        cached = json.load(open(cfile))
        for i in todo:
            if str(i) in cached:
                OCR[(doc.name, i)] = [dict(l, cols=tuple(l['cols'])) for l in cached[str(i)]]
        if all((doc.name, i) in OCR for i in todo):
            return len(todo)
    exe = ocr_binary()
    if not exe:
        print('  OCR is not available on this computer (needs macOS with Xcode command line tools): '
              f'{len(todo)} image-only slides in this PDF are skipped.')
        return 0
    from PIL import Image
    # Oliveboard-style PDFs carry a text watermark on (almost) every slide; their image slides are real content.
    # In other PDFs image slides are mostly ads/infographics, so there only prose-like lines count as explanation text.
    olive = sum(1 for p in doc if re.search(r'SHEETAL|OLIVEBOARD', p.get_text('text'))) >= 0.5 * len(doc)
    tmp = tempfile.mkdtemp(prefix='bp_ocr_')
    try:
        zoom = 3.0
        files = []
        for i in todo:
            fn = os.path.join(tmp, f'p{i}.png')
            doc[i].get_pixmap(matrix=fitz.Matrix(zoom, zoom)).save(fn)
            files.append(fn)
        results = {}
        for k in range(0, len(files), 40):
            out = subprocess.run([exe] + files[k:k + 40], capture_output=True, text=True).stdout
            for line in out.splitlines():
                try:
                    d = json.loads(line)
                    results[d['path']] = d.get('lines', [])
                except json.JSONDecodeError:
                    pass
        for i, fn in zip(todo, files):
            img = Image.open(fn).convert('RGB')
            W, H = doc[i].rect.width, doc[i].rect.height
            iw, ih = img.size
            lines = []
            # a token confirmed as a rupee amount once on the slide is the same amount when it appears again (e.g. in a recap line)
            confirmed = {tk['s'] for o in results.get(fn, []) for tk in o.get('toks', [])
                         if tk['s'][0] in '·`' or _first_glyph_bars(img, tk, iw, ih) >= 2}
            for o in results.get(fn, []):
                t = re.sub(r'\s+', ' ', o['t']).strip()
                t = _fix_rupee(t, o.get('toks'), img, iw, ih, confirmed)
                if o.get('conf', 1) < 0.45 or len(re.sub(r'[^A-Za-z0-9]', '', t)) < 2:
                    continue
                if JUNK.search(t) or AD.search(t):
                    continue
                box = (o['x'] * iw, o['y'] * ih, (o['x'] + o['w']) * iw, (o['y'] + o['h']) * ih)
                ink = _classify(img, box)
                # hand-written pen marks are red/blue; keep a red line only if it is an option (the highlighted answer)
                if ink == 'blue' or (ink == 'red' and not OPT_START.match(t)):
                    continue
                if OPT_START.match(t):
                    # typed answer highlight sits at the left; hand-written notes are further right on the same row
                    bw = box[2] - box[0]
                    left = (box[0], box[1], box[0] + max(min(bw, 170), bw * 0.4), box[3])
                    ink = _classify(img, left)
                color = 0xff0000 if ink == 'red' else 0x0
                bb = [o['x'] * W, o['y'] * H, (o['x'] + o['w']) * W, (o['y'] + o['h']) * H]
                words = t.split()
                prose = len(words) >= 5 and t[-1] in '.!?:'
                weak = (len(words) < 3) if olive else not prose
                lines.append(dict(t=t, c=color, f=0, font='ocr', y=bb[1], x=bb[0], bb=bb, cols=(color,),
                                  size=round(bb[3] - bb[1]), tick=False, ocr=True, weak=weak))
            lines.sort(key=lambda l: (round(l['y'] / 5), l['x']))
            OCR[(doc.name, i)] = lines
        os.makedirs(cdir, exist_ok=True)
        json.dump({str(i): OCR[(doc.name, i)] for i in todo}, open(cfile, 'w'))
        return len(todo)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def page_lines(page, native_only=False, relaxed=False):
    key = (page.parent.name, page.number)
    if not native_only and key in OCR:
        return _fix_ocr(OCR[key]), []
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
    # the same text drawn twice on top of itself (e.g. white-on-green answer row + a dark copy): keep one,
    # otherwise the option letter and its text no longer pair up
    seen, uniq = [], []
    for l in rest:
        if any(u["t"] == l["t"] and all(abs(u["bb"][i] - l["bb"][i]) <= 3 for i in range(4)) for u in seen):
            continue
        seen.append(l); uniq.append(l)
    rest = uniq
    if relaxed:
        # two-column bilingual options: the Hindi copy sits in a right-hand column and is interleaved by height with the
        # (possibly wrapped) English lines, which breaks option text; it is dropped anyway
        en_fonts = {l["font"] for l in rest if l["x"] < 300 and not DEV.search(l["t"])}
        rest = [l for l in rest if not (l["x"] >= 300 and (DEV.search(l["t"]) or l["font"] not in en_fonts))]
    # a lone option letter ("A", "B." ...) belongs to the text on the same row, wherever it was written
    LONE = re.compile(r'[A-Ea-e][\.\)]?')
    lone = [l for l in rest if LONE.fullmatch(l["t"])]
    used = set()
    for lt in lone:
        mates = [l for l in rest if l is not lt and id(l) not in used and not LONE.fullmatch(l["t"])
                 and abs(l["y"] - lt["y"]) <= 6 and abs(((l["bb"][1] + l["bb"][3]) - (lt["bb"][1] + lt["bb"][3])) / 2) <= 8
                 and 0 < (l["x"] - lt["x"]) < 120 or (id(l) not in used and l is not lt and not LONE.fullmatch(l["t"]) and abs(l["y"] - lt["y"]) <= 6 and 0 < (lt["x"] - l["bb"][2]) < 60)]
        if not mates and relaxed:
            # wrapped option: the letter is centred on the row, so it can sit between the option's first and second line
            c = (lt["bb"][1] + lt["bb"][3]) / 2
            cand = [l for l in rest if l is not lt and id(l) not in used and not LONE.fullmatch(l["t"])
                    and 0 < l["x"] - lt["x"] < 120 and l["bb"][1] - 3 <= c <= l["bb"][3] + 3]
            if cand:
                mates = [min(cand, key=lambda l: l["y"])]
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
        # bilingual line whose Hindi half is only digits/Latin ("91 / 91", "IFSCA / IFSCA"): keep one copy
        m = re.fullmatch(r'(.+?)\s+/\s+(.+)', t) or re.fullmatch(r'(.+?)/(.+)', t)
        if m and norm(m.group(1)) and norm(m.group(1)) == norm(m.group(2)):
            return tidy(m.group(1))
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


# channel watermarks and labels that some PDFs print on the slides
WM = re.compile(r'@[A-Za-z][\w]*|QID\s*:\s*\w+|JOIN\s+DAILY\s*@?\s*\d+\s*(?:AM|PM)?(?:\s*&\s*\d+\s*(?:AM|PM)?)?', re.I)
STOP_EXPL = re.compile(r'^\s*(QUESTION\s+OF\s+THE\s+DAY|QID\s*:|JOIN\s+DAILY|Q\s*[\.\-\u2013:]\s*\S)', re.I)


def scrub_q(t):
    """question text without watermark, the 'Q.' label and stray single letters"""
    t = WM.sub(' ', t)
    t = re.sub(r'\s+', ' ', t).strip()
    t = re.sub(r'^(Q\s*\.?\s*\d*\s*[\.\):\-\u2013]|Q\s+(?=[A-Z])|\d{1,3}\s*[\.\)])\s*', '', t)
    t = re.sub(r'^Question\s*\d{1,3}\s*[\.\):\-\u2013]?\s*(?=[A-Z])', '', t)
    t = re.sub(r'\s+Q$', '', t)
    # a few words after the question mark are leftovers of the Hindi line (an acronym, a year): drop them
    m = re.search(r'\?', t)
    if m:
        rest = t[m.end():].strip()
        if rest and len(rest) <= 40 and '?' not in rest and rest[0] not in '([' and not re.match(r'(?i)(statement|choose|select|options?|a\)|note)', rest):
            t = t[:m.end()]
    return t.strip()


def scrub_expl(t):
    """explanation paragraph without watermark / 'Explanation' label; '' if it is not an explanation"""
    t = WM.sub(' ', t)
    t = re.sub(r'\s+', ' ', t).strip()
    t = re.sub(r'^(Explanation|Answer)\s*[:\-\u2013]?\s*', '', t, flags=re.I).strip()
    if STOP_EXPL.match(t):
        return ''
    if t.endswith('?') and len(t) > 25:      # a question from the next slide, not an explanation
        return ''
    return t


def useful_expl(items, q, opts):
    """False for explanation text that is only a heading/fragment or has nothing to do with the question"""
    txt = ' '.join(items).strip()
    if len(txt) < 30:
        return False
    stop = set('which what following with from that this were have been bank india indian under about their after during'.split())
    toks = lambda x: {w for w in re.findall(r'[a-z0-9]+', x.lower().replace(',', '')) if len(w) > 3 or w.isdigit()} - stop
    if toks(txt) & (toks(q) | toks(' '.join(opts))):
        return True
    # no word in common with the question: keep only if it reads like a full explanation
    return len(txt) >= 160 and txt[:1].isupper()


def qsame(a, b):
    import difflib
    na, nb = norm(a), norm(b)
    n = min(len(na), len(nb), 80)
    if n < 12:
        return False
    return na[:n] == nb[:n] or difflib.SequenceMatcher(None, na[:n], nb[:n]).ratio() >= 0.88


def option_seq(L, rx, gappy=False):
    seq = []
    want = "A"
    for i, l in enumerate(L):
        m = rx.match(l["t"])
        if not m:
            continue
        k = m.group(1).upper()
        if l.get('ocr') and not gappy and seq and len(seq) == ord(want) - 65 and k < want:
            k = want                      # OCR read the marker wrongly, e.g. "(d)" as "(a)"
        if gappy:
            if (not seq and k <= "C") or (seq and k > seq[-1][1]):
                seq.append((i, k, m.group(2)))
        elif k == want:
            seq.append((i, want, m.group(2)))
            want = chr(ord(want) + 1)
    return seq


def parse_page(page, gappy=False):
    r = _parse_page(page, gappy)
    if r is None:
        r = _parse_page(page, gappy, relaxed=True)
    return r


def _parse_page(page, gappy=False, relaxed=False):
    L0, ticks = page_lines(page, relaxed=relaxed)
    L = [l for l in L0 if not JUNK.search(l["t"]) and not re.match(r'\s*Topic\s*:', l["t"])
         and not (l is L0[0] and re.fullmatch(r'[A-Za-z&,/\- ]{2,40}\s*\|\s*\S.*', l["t"]) and DEV.search(l["t"]))]   # "Topic: Banking & RBI | ..." / "Energy | ..." header
    need = 1 if gappy else 4
    seq = option_seq(L, OPT, gappy)
    if len(seq) < need:
        s2 = option_seq(L, OPT_SP, gappy)
        if len(s2) >= need:
            seq = s2
    if len(seq) < need:
        return None
    first = seq[0][0]
    qlines = [l["t"] for l in L[:first]]
    # English line(s) followed by a separate Hindi line: stop at the Hindi line, so its Latin leftovers
    # (a year or a number written inside the Hindi sentence) do not end up after the English question
    for n, t in enumerate(qlines):
        if n and DEV.search(t) and not re.search(r'\s/\s|\s/$|^/', t) and not any(DEV.search(x) for x in qlines[:n]):
            qlines = qlines[:n]
            break
    qtext = cut_hi(" ".join(qlines))
    qtext = re.sub(r'(?<=[?:])\s+\d[\d,\.]{0,5}$', '', qtext)
    qtext = scrub_q(qtext)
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



def _margin_scores(page, opts):
    from PIL import Image
    import colorsys
    zoom = 2.0
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
    img = Image.frombytes('RGB', [pix.width, pix.height], pix.samples)
    px = img.load()
    W, H = img.size
    ys = [(o['bb'][1] + o['bb'][3]) / 2 for o in opts]
    scores = []
    for i, o in enumerate(opts):
        up = (ys[i] - ys[i - 1]) / 2 if i > 0 else (ys[i + 1] - ys[i]) / 2
        dn = (ys[i + 1] - ys[i]) / 2 if i + 1 < len(ys) else up
        y0, y1 = int((ys[i] - up) * zoom), int((ys[i] + dn) * zoom)
        x0, x1 = int(max(o['bb'][0] - 70, 0) * zoom), int((o['bb'][0] + 14) * zoom)
        cnt = 0
        for y in range(max(y0, 0), min(y1, H)):
            for x in range(max(x0, 0), min(x1, W)):
                r, g, bl = px[x, y]
                h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, bl / 255)
                if s > 0.5 and v > 0.25:
                    cnt += 1
        scores.append(cnt)
    return scores


def margin_ink_answer(page, opts, base_page=None, base_opts=None):
    """Answer marked by hand: a pen 'Ans' / tick in the left margin of ONE option row. On a two-slide question the ink that
    already exists on the plain question slide (base_page) is subtracted. Returns the letter, or None if there is no clear winner."""
    if len(opts) < 3:
        return None
    scores = _margin_scores(page, opts)
    if base_page is not None and base_opts and len(base_opts) == len(opts):
        base = _margin_scores(base_page, base_opts)
        scores = [max(s - t, 0) for s, t in zip(scores, base)]
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    top, second = scores[order[0]], scores[order[1]]
    if top >= 10 and top >= 1.6 * max(second, 1):
        return opts[order[0]]['k']
    return None


def green_row_answer(page, opts):
    """Testbook slides: the right option's row is filled dark green (white rows for the others). Exactly one row must match."""
    hit = set()
    for d in page.get_drawings():
        f = d.get("fill")
        rc = d["rect"]
        if f is None or len(f) < 3 or rc.width < 150 or not 20 <= rc.height <= 90:
            continue
        r, g, b = f[:3]
        if not (g > r + 0.2 and g > b + 0.05 and g < 0.7):
            continue
        for o in opts:
            cy = (o["bb"][1] + o["bb"][3]) / 2
            if rc.y0 - 2 <= cy <= rc.y1 + 2 and rc.x0 - 5 <= o["bb"][0] <= rc.x1:
                hit.add(o["k"])
    return hit.pop() if len(hit) == 1 else None


def detect_answer(qp, ap, qpage, apage):
    ao = ap["opts"]
    qo = qp["opts"]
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
    g = green_row_answer(apage, ao)
    if g:
        return g, "green"
    m = margin_ink_answer(apage, ao, None if qp is ap else qpage, None if qp is ap else qo)
    if m:
        return m, "pen"
    if qp is ap:
        return None, "none"          # single slide with no pen mark and no style difference: nothing reliable to go on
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
    ocr_only = []
    for i in idxs:
        L, _ = page_lines(doc[i])
        L = [l for l in L if not JUNK.search(l["t"])]
        L.sort(key=lambda l: (round(l["y"]), l["x"]))
        prev = None
        cur = None
        for l in L:
            if l.get("weak"):
                continue
            t = l["t"]
            if DEV.search(t):
                t = cut_hi(t)
                if not t:
                    continue
                # Latin leftover of a Hindi translation line that is just the end of the English line above it
                if prev is not None and norm(t) and norm(t) in norm(prev["t"]):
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
                ocr_only.append(bool(l.get('ocr')))
            else:
                cur.append(t)
                ocr_only[-1] = ocr_only[-1] and bool(l.get('ocr'))
            prev = l
    out = []
    for p, was_ocr in zip(paras, ocr_only):
        s = tidy(" ".join(p))
        if STOP_EXPL.match(s):
            break                      # what follows belongs to the next question / an ad, not to this explanation
        s = re.sub(r'^[•●▪◦\-–—*]\s*', '', s)
        s = scrub_expl(s)
        # text read by OCR must look like a sentence/bullet; infographic fragments ("35 lakh v") are dropped
        if was_ocr and not (len(s.split()) >= 3 and s[-1:] in '.!?:'):
            continue
        if len(s) > 2:
            out.append(s)
    return out


def parse_pdf(path):
    doc = fitz.open(path)
    n_ocr = run_ocr(path, doc)
    if n_ocr:
        print(f'  OCR read {n_ocr} image-only slides')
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
            # hand-written marks (a tick, an arrow) can end up appended to an option on one of the two slides: keep the cleaner text
            other = {o['k']: o['t'] for o in ap['opts']}
            otexts = []
            for o in pp['opts']:
                a_t = other.get(o['k'])
                keep = o['t']
                if a_t and len(o['t']) > len(a_t) and o['t'].startswith(a_t):
                    tail = o['t'][len(a_t):]
                    if re.fullmatch(r'\s*(?:[Vv\u221a\u2713/\\xX]|[\u2192\-\u2013\u2014>]+.*|\W+)\s*', tail):
                        keep = a_t            # the extra tail is a hand-written tick/arrow/note
                otexts.append(keep)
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
        qs.append(dict(q=pp["q"], o=(otexts if same else [o["t"] for o in pp["opts"]]), a=ans, how=how, pg=i + 1, ex=ex, _doc=doc,
                       ocr=any((doc.name, k) in OCR for k in [i, last]),
                       tail=(ap["tail"] if same else [])))
        i = last + 1
    for q in qs:
        tl=q.pop("tail")
        ex_pages = list(q["ex"])
        tl = [x for x in (scrub_expl(tidy(" ".join(tl))),) if x] if tl else []
        q["e"] = tl + explanation(doc, q.pop("ex"))
        if q["e"] and not q["ocr"]:
            q["ocr"] = any(l.get("ocr") and not l.get("weak") and not JUNK.search(l["t"])
                           for k in ex_pages for l in page_lines(doc[k])[0])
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


def tag_in_folder(sub, title):
    """type label for PDFs in a sub-folder: the folder name, but the big 'current affairs' folder is split by exam / kind"""
    if sub.lower() != 'current affairs':
        return sub.title().replace('Gk', 'GK')
    t = title.lower()
    rules = [('ibps clerk', 'IBPS Clerk'), ('ibps po', 'IBPS PO'), ('rrb po', 'RRB PO'), ('rrb clerk', 'RRB Clerk'), ('rrb 1000', 'RRB Clerk'),
             ('sbi clerk', 'SBI Clerk'), ('sbi po', 'SBI PO'), ('sbi marathon', 'SBI Clerk'), ('sbi', 'Banking & Financial CA'),
             ('ga revision', 'GA Revision'), ('ga marathon', 'GA Revision'), ('ca quiz', 'CA Quiz'), ('static', 'Static GK'),
             ('scheme', 'Govt Schemes'), ('national', 'National & International News'), ('banking', 'Banking & Financial CA'),
             ('nicl', 'Insurance / Other Exams'), ('rbi', 'Banking & Financial CA')]
    for k, v in rules:
        if k in t:
            return v
    return 'Current Affairs'


def qid(q):
    return hashlib.sha1(norm(q).encode()).hexdigest()[:10]


def clean_expl(items):
    out = []
    # an answer slide opens with a header such as "(B) 5.50%" or "Tata Power floating solar (E) Ocean Sun":
    # turn it into "Correct answer: 5.50%" / "Tata Power floating solar: Ocean Sun"
    m = items and re.fullmatch(r'(?:(?P<t>[^()]{0,80}?)\s)?\([A-E]\)\s*(?P<a>\S.{0,90})', items[0].strip())
    if m:
        topic = re.sub(r'\s*\|.*$', '', m.group('t') or '').strip()
        items = [(f"{topic}: {m.group('a')}" if topic else f"Correct answer: {m.group('a')}")] + list(items[1:])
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
    files = sorted(glob.glob(os.path.join(a.src, '**', '*.pdf'), recursive=True))
    # the same PDF saved twice under different names (e.g. "x (1).pdf") must not become two tests:
    # keep the copy that is already a published test, otherwise the first one
    by_hash = collections.defaultdict(list)
    for f in files:
        h = hashlib.sha1()
        with open(f, 'rb') as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b''):
                h.update(chunk)
        by_hash[h.hexdigest()].append(f)
    drop = set()
    for group in by_hash.values():
        if len(group) > 1:
            keep = next((g for g in group if slug(os.path.basename(g)) in old), group[0])
            for g in group:
                if g != keep:
                    drop.add(g)
                    print(f"{title_of(os.path.basename(g))[:62]:62} skipped: identical to '{os.path.basename(keep)}'")
    for f in files:
        if f in drop:
            continue
        name = os.path.basename(f)
        sub = os.path.relpath(os.path.dirname(f), a.src)
        folder_tag = None if sub == '.' else tag_in_folder(sub, title_of(name))   # PDFs in a sub-folder (e.g. 'static gk') get that folder as their type
        try:
            qs, doc = parse_pdf(f)
        except Exception as e:          # one unreadable PDF must not stop the whole build
            print(f"{title_of(name)[:62]:62} skipped: could not be read ({type(e).__name__}: {e})")
            continue
        seen = set(); rows = []; dropped = collections.Counter()
        for q in qs:
            for prefix, letter in overrides.get(slug(name), {}).items():
                if q['q'].lower().startswith(prefix.lower()):
                    q['a'] = letter           # manual correction wins, and can also supply a missing key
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
            q['o'] = [re.sub(r'^\(?%s\s*[\)\.]\s+' % chr(65 + k), '', o) if k else o for k, o in enumerate(q['o'])]
            ex = clean_expl(q['e'])
            if not useful_expl(ex, q['q'], q['o']):
                ex = []                   # fragment / unrelated text: an AI explanation is used instead
            row = dict(id=qid(q['q']), q=q['q'], o=q['o'], a=ai, e=ex)
            if q.get('ocr'):
                row['ocr'] = 1      # text was read from an image (OCR): numbers may need a check
            rows.append(row)
        # a question whose text was cleaned up since it was first published keeps its old id (so attempt history still matches)
        op = os.path.join(out, 'tests', slug(name) + '.json')
        if os.path.exists(op) and old.get(slug(name), {}).get('title', title_of(name)) == title_of(name):
            oldq = json.load(open(op, encoding='utf-8'))['questions']
            used = set()
            for r in rows:
                nq = norm(r['q'])
                na = norm(r['o'][r['a']])
                hit = []
                for oq in oldq:
                    oqn = norm(oq['q'])
                    if oq['id'] == r['id']:
                        hit = [oq]; break
                    if len(nq) >= 20 and len(oqn) >= 20 and (nq in oqn or oqn in nq):
                        oa = norm(oq['o'][oq['a']]) if oq['a'] < len(oq['o']) else ''
                        if oa and na and (oa in na or na in oa):
                            hit.append(oq)
                if len(hit) == 1 and hit[0]['id'] not in used:
                    r['id'] = hit[0]['id']
                    used.add(r['id'])
        # two different questions can share a hash only if text is identical; make ids unique anyway
        ids = collections.Counter(r['id'] for r in rows)
        for r in rows:
            if ids[r['id']] > 1:
                r['id'] = hashlib.sha1((r['id'] + '|'.join(r['o'])).encode()).hexdigest()[:10]
        title = title_of(name)
        if not rows:
            print(f"{title[:62]:62}  skipped: no questions found (probably notes or an infographic, not a question paper)")
            continue
        built.append(dict(tid=slug(name), title=title, rows=rows, dropped=dropped, tag=folder_tag))
        pdf_expl = sum(1 for r in rows if r['e'])
        extra = f"  (skipped: {dict(dropped)})" if dropped else ''
        print(f"{title[:62]:62} {len(rows):4} questions, {pdf_expl:4} explained in PDF{extra}")

    # two different PDFs can give the same id (e.g. "RRB PO-6" and "RRB PO - 6"): the one already published keeps it, the others get -2, -3 ...
    groups = collections.defaultdict(list)
    for b in built:
        groups[b['tid']].append(b)
    for tid, g in groups.items():
        if len(g) > 1:
            owner = next((b for b in g if old.get(tid, {}).get('title') == b['title']), g[0])
            n = 1
            for b in g:
                if b is not owner:
                    n += 1
                    b['tid'] = f"{tid}-{n}"
                    print(f"note: '{b['title']}' has the same name as another PDF; its test id is {b['tid']}")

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
        index.append(dict(id=b['tid'], title=b['title'], tag=b.get('tag') or tag_of(b['title']), count=len(b['rows']),
                          withExpl=sum(1 for r in b['rows'] if r['e']), withAi=sum(1 for r in b['rows'] if r.get('ai')), withOcr=sum(1 for r in b['rows'] if r.get('ocr')),
                          file=f"data/tests/{b['tid']}.json", added=old.get(b['tid'], {}).get('added', today)))
    index.sort(key=lambda t: t['title'].lower())
    json.dump(index, open(idx_path, 'w'), ensure_ascii=False, indent=1)
    print(f"\nWrote {len(index)} tests, {sum(t['count'] for t in index)} questions -> {out}")


if __name__ == '__main__':
    main()
