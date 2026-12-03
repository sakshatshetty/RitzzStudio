"""words -> editorial events (numbers and places only)."""
import re, json, os, random
ONES = {w: i for i, w in enumerate('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split())}
TENS = {w: 10*i for i, w in enumerate('zero ten twenty thirty forty fifty sixty seventy eighty ninety'.split()) if i >= 2}
ORD = {'first': 1, 'second': 2, 'third': 3, 'fourth': 4, 'fifth': 5, 'sixth': 6, 'seventh': 7, 'eighth': 8, 'ninth': 9, 'tenth': 10, 'eleventh': 11, 'twelfth': 12, 'thirteenth': 13, 'fourteenth': 14, 'fifteenth': 15, 'sixteenth': 16, 'seventeenth': 17, 'eighteenth': 18, 'nineteenth': 19, 'twentieth': 20, 'twenty-first': 21}
MULT = {'hundred': 100, 'thousand': 1000, 'million': 1000000, 'billion': 1000000000}
UNITS = {'months', 'month', 'years', 'year', 'days', 'day', 'weeks', 'percent', 'miles', 'kilometres', 'kilometers', 'km', 'soldiers', 'elephants', 'ships', 'cities', 'kingdoms', 'structures', 'centuries', 'century', 'decades'}
FEATURE = {'river', 'hills', 'hill', 'valley', 'sea', 'coast', 'fort', 'island', 'islands', 'mountains', 'plateau', 'doab', 'ocean', 'gulf', 'bay', 'desert', 'basin', 'ghats', 'strait'}
AFTER = {'region', 'city', 'capital', 'kingdom', 'empire', 'coast', 'valley', 'district', 'territory', 'province', 'port'}
CUE = {'in', 'near', 'at', 'from', 'to', 'across', 'around', 'into', 'through', 'toward', 'towards', 'of', 'between', 'beyond', 'outside', 'inside', 'within'}
NOTPLACE = set('i the a an he she it they we you this that these those his her their our my january february march april may june july august september october november december monday tuesday wednesday thursday friday saturday sunday god lord king queen emperor sultan prince raya rama sadasiva krishnadevaraya harihara bukka tirumala domingo paes cesare federici colin mackenzie mark lycett kathleen morrison unesco british portuguese venetian indian dutch aravidu nayaka'.split())
def clean(w): return re.sub(r"[^\w\-'.,]", '', w).strip('.,')
def plain(w): return re.sub(r"[^a-z0-9\-]", '', w.lower())

def parse_num_words(toks):
    """toks: list of lowercase words starting at an index. returns (value, consumed, kind) or None. Handles years like 'fifteen sixty-five', 'eighteen hundred', 'fifteen oh nine'."""
    def sub(t):  # 'sixty-five' -> 65
        if t in ONES: return ONES[t]
        if t in TENS: return TENS[t]
        if '-' in t:
            a, b = t.split('-', 1)
            if a in TENS and b in ONES and 1 <= ONES[b] <= 9: return TENS[a]+ONES[b]
        return None
    n = len(toks)
    a = sub(toks[0]) if n else None
    if a is None: return None
    # year pattern: 10..20 + (hundred | oh X | two-digit)
    if 10 <= a <= 20 and n > 1:
        if toks[1] == 'hundred': return (a*100, 2, 'year' if a >= 10 else 'num')
        if toks[1] in ('oh', 'o') and n > 2 and sub(toks[2]) in range(1, 10): return (a*100+sub(toks[2]), 3, 'year')
        b = sub(toks[1])
        if b is not None and 10 <= b <= 99 and a >= 14 : return (a*100+b, 2, 'year')
        if b is not None and b >= 20 and a >= 14: return (a*100+b, 2, 'year')
    v = a; used = 1
    if a in TENS.values() and n > used and toks[used] in ONES and 1 <= ONES[toks[used]] <= 9: v += ONES[toks[used]]; used += 1
    if n > used and toks[used] in MULT:
        v *= MULT[toks[used]]; used += 1
        if n > used and toks[used] in ('and',) : pass
    return (v, used, 'num')

def fmt(v, kind):
    return str(v) if kind == 'year' else f'{v:,}'

def extract(words, places_extra=(), exclude=(), min_gap=3.5, seed_file=None):
    toks = [(clean(w['word'] if isinstance(w, dict) else w[0]), (w['start'] if isinstance(w, dict) else w[1]), (w['end'] if isinstance(w, dict) else w[2])) for w in words]
    low = [plain(t[0]) for t in toks]
    raw = [(w['word'] if isinstance(w, dict) else w[0]).strip() for w in words]
    endp = lambda k: raw[k].endswith(('.', ',', '!', '?', ';', ':'))
    gaz = set()
    sf = seed_file or os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'places_seed.txt')
    if os.path.exists(sf): gaz |= {l.strip().lower() for l in open(sf, encoding='utf8') if l.strip()}
    gaz |= {p.lower() for p in places_extra}; ex = {e.lower() for e in exclude}
    ev = []; i = 0
    while i < len(toks):
        w = toks[i][0]; lw = low[i]
        # ---- numbers ----
        m = re.fullmatch(r'\d[\d,\.]*\d|\d', w.replace('%', ''))
        om = re.fullmatch(r'(\d+)(st|nd|rd|th)', lw)
        if m or om:
            txt = w if m else lw; j = i+1; kind = 'year' if re.fullmatch(r'1[0-9]{3}|20[0-2][0-9]', txt) else 'num'
            nxt = low[j] if j < len(toks) else ''
            if nxt in ('hundred', 'thousand', 'million') : txt += ' ' + nxt; j += 1
            if nxt in UNITS or (j < len(toks) and low[j] in UNITS): 
                if low[j] if j < len(toks) else False: txt += ' ' + low[j]; j += 1
            elif w.endswith('%') or nxt == 'percent': txt = txt.rstrip('%')+'%'; 
            val = None
            try: val = float(txt.split()[0].replace(',', '').rstrip('%').rstrip('stndrh'))
            except Exception: pass
            if om and nxt not in ('century', 'centuries'): i = j; continue
            if om: txt = lw+' century'; j = i+2
            elif (val is not None and val < 100 and kind == 'num' and ' ' not in txt and '%' not in txt): i = j; continue
            ev.append(dict(kind='number', text=txt, t0=toks[i][1], t1=toks[min(j, len(toks))-1][2])); i = j; continue
        if lw in ORD and lw not in ('first', 'second', 'third') and i+1 < len(toks) and low[i+1] in ('century', 'centuries'):
            ev.append(dict(kind='number', text=f'{ORD[lw]}{"th" if ORD[lw] not in (1,2,3) else ""} century', t0=toks[i][1], t1=toks[i+1][2])); i += 2; continue
        r = parse_num_words(low[i:i+4])
        if r:
            v, used, kind = r; j = i+used
            if kind == 'year' and low[i+1] == 'hundred' and (low[i-1] if i else '') not in ('in', 'by', 'around', 'from', 'to', 'until', 'since', 'of', 'till', 'circa'): kind = 'num'
            nxt = low[j] if j < len(toks) else ''
            txt = fmt(v, kind)
            if nxt in UNITS and kind == 'num': txt += ' '+nxt; j += 1
            if (v >= 10 or kind == 'year' or ' ' in txt) and not (v < 10 and ' ' not in txt):
                if kind == 'num' and v < 100 and ' ' not in txt: i = j; continue
                ev.append(dict(kind='number', text=txt, t0=toks[i][1], t1=toks[j-1][2])); i = j; continue
            i = max(j, i+1); continue
        i += 1
    # ---- places ----
    i = 0
    while i < len(toks):
        w = toks[i][0]
        if not w or not w[0].isupper() or low[i] in NOTPLACE and low[i] not in gaz:
            i += 1; continue
        # sentence start?
        prev = toks[i-1][0] if i else ''
        sent_start = (i == 0) or prev.endswith(('.', '!', '?')) or (words[i-1].get('word', '') if isinstance(words[i-1], dict) else words[i-1][0]).strip().endswith(('.', '!', '?'))
        j = i
        while j+1 < len(toks) and not endp(j) and toks[j+1][0] and toks[j+1][0][0].isupper() and low[j+1] not in NOTPLACE: j += 1
        phrase = ' '.join(plain(t) for t in low[i:j+1]).strip()
        phrase_t = ' '.join(t[0] for t in toks[i:j+1])
        ph_l = phrase.lower().replace('-', ' ')
        nxt = low[j+1] if j+1 < len(toks) else ''
        prv = low[i-1] if i else ''
        # allow "of the City" etc: skip
        is_gaz = ph_l in gaz or any(p in gaz for p in ph_l.split() if len(p) > 4 and p in gaz)
        is_feat = nxt in FEATURE or low[j] in FEATURE
        cue = (prv in CUE and not sent_start) or (nxt in AFTER) or (prv in ('river',) )
        ok = is_gaz or is_feat or (cue and len(ph_l) > 3)
        if ok and ph_l not in ex and not any(e in ph_l for e in ex):
            end = j
            if nxt in FEATURE and j+1 < len(toks) and not endp(j): end = j+1; phrase_t += ' ' + toks[j+1][0]
            ev.append(dict(kind='place', text=phrase_t.strip(' .,'), t0=toks[i][1], t1=toks[end][2]))
        i = j+1
    ev.sort(key=lambda e: e['t0'])
    # dedupe: repeated place within 40s; enforce min gap
    out = []; lastp = {}
    for e in ev:
        if e['kind'] == 'place':
            k = e['text'].lower()
            if k in lastp and e['t0']-lastp[k] < 40: continue
            lastp[k] = e['t0']
        if out and e['t0']-out[-1]['t0'] < min_gap: continue
        out.append(e)
    return out


START_STOP = set('the this that these those in on at it he she they we but and so yet its his her their there today later when what why how some many one another then as after before during while from with for by to of is was were are be an a however because if or not no all each every most also even still just only now once since until though although whether which who whom whose'.split())
CONNECT = {'of', 'the', 'de', 'da', 'del', 'and'}
def extract_keys(words, places_extra=(), exclude=(), keywords=()):
    """Other important information worth a callout: people, events, organisations, named things (proper nouns that are not places or numbers),
    plus any words/phrases in `keywords`. Returns candidates (the caller enforces spacing)."""
    toks = [(clean(w['word']), w['start'], w['end']) for w in words]; raw = [w['word'].strip() for w in words]
    low = [plain(t[0]) for t in toks]; gaz = set(); sf = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'places_seed.txt')
    if os.path.exists(sf): gaz |= {l.strip().lower() for l in open(sf, encoding='utf8') if l.strip()}
    gaz |= {p.lower() for p in places_extra}; ex = {e.lower() for e in exclude}; kws = [k.lower() for k in keywords]
    endp = lambda k: raw[k].endswith(('.', ',', '!', '?', ';', ':'))
    out = []; i = 0; seen = {}
    months = {'january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'}
    while i < len(toks):
        w = toks[i][0]
        if not w or not w[0].isupper() or low[i] in START_STOP or low[i] in months: i += 1; continue
        sent_start = i == 0 or raw[i-1].endswith(('.', '!', '?'))
        j = i
        while j+1 < len(toks) and not endp(j):
            nx = toks[j+1][0]
            if nx and nx[0].isupper() and low[j+1] not in START_STOP and low[j+1] not in months: j += 1
            elif low[j+1] in CONNECT and j+2 < len(toks) and toks[j+2][0] and toks[j+2][0][0].isupper() and not endp(j+1): j += 2
            else: break
        words_in = [t[0] for t in toks[i:j+1]]; phrase = ' '.join(words_in); pl = phrase.lower()
        acronym = len(words_in) == 1 and len(phrase) >= 3 and phrase.isupper()
        multi = len(words_in) >= 2
        single_ok = len(words_in) == 1 and len(phrase) >= 6 and not sent_start
        is_place = pl in gaz or any(p in gaz for p in pl.split()) or low[j] in FEATURE
        if (multi or acronym or single_ok) and not is_place and not any(e in pl for e in ex):
            k = pl
            if k not in seen or toks[i][1]-seen[k] > 90:
                out.append(dict(kind='key', text=phrase, t0=toks[i][1], t1=toks[j][2])); seen[k] = toks[i][1]
        i = j+1
    if kws:
        txt = [plain(t[0]) for t in toks]
        for kw in kws:
            parts = [plain(p) for p in kw.split()]
            for i in range(len(txt)-len(parts)+1):
                if txt[i:i+len(parts)] == parts: out.append(dict(kind='key', text=kw if kw != kw.lower() else ' '.join(toks[i+m][0] for m in range(len(parts))), t0=toks[i][1], t1=toks[i+len(parts)-1][2]))
    out.sort(key=lambda e: e['t0']); return out

def merge_keys(evs, keys, key_gap=8.0, max_density=20.0):
    """Add key-information callouts only where they stay >= key_gap seconds from every other editorial and from each other (and at most one per max_density s)."""
    res = list(evs); added = []
    for k in keys:
        near = [abs(k['t0']-e['t0']) for e in res]
        if near and min(near) < key_gap: continue
        if added and k['t0']-added[-1]['t0'] < max_density: continue
        res.append(k); added.append(k)
    res.sort(key=lambda e: e['t0']); return res


LIST_SKIP = START_STOP | {'etc', 'both', 'such', 'like', 'including', 'among', 'about', 'over', 'under', 'into', 'than', 'more', 'less', 'very', 'had', 'has', 'have', 'did', 'does', 'do', 'can', 'could', 'would', 'will', 'may', 'might', 'must', 'should', 'not'}
def extract_lists(words, exclude=(), max_items=6):
    """Sentences that LIST things ('walls, roads, tanks and fields') -> one editorial per item, timed to when the item is narrated."""
    ex = {e.lower() for e in exclude}; out = []; n = len(words); i = 0
    raw = [w['word'].strip() for w in words]; low = [plain(clean(r)) for r in raw]
    while i < n:
        j = i
        while j < n and not raw[j].endswith(('.', '!', '?', ';', ':')): j += 1
        sent = list(range(i, min(j+1, n))); i = j+1
        # split into segments at commas and at and/or
        segs = []; cur = []
        for k in sent:
            if low[k] in ('and', 'or') and cur: segs.append(cur); cur = []; continue
            cur.append(k)
            if raw[k].endswith(','): segs.append(cur); cur = []
        if cur: segs.append(cur)
        # find the longest run of >=3 short segments
        best = []; run = []
        for sg in segs:
            core = [k for k in sg if low[k] and low[k] not in LIST_SKIP and len(low[k]) >= 3]
            if sg and len(sg) <= 3 and core and not any(low[k].endswith('ly') for k in sg): run.append(sg)
            else:
                if len(run) > len(best): best = run
                run = []
        if len(run) > len(best): best = run
        if len(best) < 3: continue
        items = []
        for idx, sg in enumerate(best):
            ks = [k for k in sg if low[k] and low[k] not in LIST_SKIP and len(low[k]) >= 3]
            if idx == 0: ks = ks[-1:] if not (len(ks) >= 2 and clean(raw[ks[-2]])[:1].isupper()) else ks[-2:]   # lead-in words: keep only the item itself
            elif idx == len(best)-1 and len(ks) > 2: ks = ks[:2]
            else: ks = ks[:2]
            if not ks: continue
            txt = ' '.join(clean(raw[k]) for k in ks).strip(' .,')
            if txt and len(ks) <= 2 and not any(low[k].endswith(('ed', 'ing')) and idx != 0 for k in ks) and not any(e in txt.lower() for e in ex): items.append(dict(kind='key', text=txt, t0=words[ks[0]]['start'], t1=words[ks[-1]]['end'], list=True))
        if len(items) >= 3: out += items[:max_items]
    return out

IMPORTANT_STOP = LIST_SKIP | set('something everything anything important different possible together actually although another because between historians historical certainly basically eventually remember'.split())
def extract_important(words, places_extra=(), exclude=()):
    """Fallback pool of 'important words' (capitalised names, long distinctive words) used to fill scenes that have no editorial."""
    gaz = set(); sf = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'places_seed.txt')
    if os.path.exists(sf): gaz |= {l.strip().lower() for l in open(sf, encoding='utf8') if l.strip()}
    gaz |= {p.lower() for p in places_extra}; ex = {e.lower() for e in exclude}; out = []
    raw = [w['word'].strip() for w in words]
    for i, w in enumerate(words):
        t = clean(raw[i]); l = plain(t)
        if not t or len(l) < 4 or l in IMPORTANT_STOP or l in gaz or any(e in l for e in ex): continue
        sent_start = i == 0 or raw[i-1].endswith(('.', '!', '?'))
        if (t[0].isupper() and not sent_start and l not in ('january', 'february', 'march', 'april', 'june', 'july', 'august', 'september', 'october', 'november', 'december')) or len(l) >= 9:
            out.append(dict(kind='key', text=t.strip(' .,'), t0=w['start'], t1=w['end'], score=2 if t[0].isupper() else 1))
    return out

def scene_fill(base, cands, cuts, t0, t1, every=(3, 4), seed=3, min_dist=1.5):
    """Walk the scenes (image changes). A scene that already has an editorial gets nothing new. After every 3-4 scenes with none, add one
    from `cands` (best-scoring candidate inside that scene)."""
    rnd = random.Random(seed); b = [t0]+[c for c in sorted(cuts) if t0 < c < t1]+[t1]; res = list(base); since = 0; target = rnd.randint(*every); added = 0
    for s0, s1 in zip(b[:-1], b[1:]):
        if any(s0 <= e['t0'] < s1 for e in res): since = 0; target = rnd.randint(*every); continue
        since += 1
        if since < target: continue
        c = [x for x in cands if s0 <= x['t0'] < s1-0.4 and all(abs(x['t0']-e['t0']) > min_dist for e in res)]
        if c:
            best = max(c, key=lambda x: (x.get('score', 3 if x['kind'] == 'key' else 2), -x['t0'])); res.append(best); added += 1; since = 0; target = rnd.randint(*every)
    res.sort(key=lambda e: e['t0']); return res, added
