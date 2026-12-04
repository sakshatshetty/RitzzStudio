"""words -> editorial events (numbers and places only)."""
import re, json, os, random
ONES = {w: i for i, w in enumerate('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split())}
TENS = {w: 10*i for i, w in enumerate('zero ten twenty thirty forty fifty sixty seventy eighty ninety'.split()) if i >= 2}
ORD = {'first': 1, 'second': 2, 'third': 3, 'fourth': 4, 'fifth': 5, 'sixth': 6, 'seventh': 7, 'eighth': 8, 'ninth': 9, 'tenth': 10, 'eleventh': 11, 'twelfth': 12, 'thirteenth': 13, 'fourteenth': 14, 'fifteenth': 15, 'sixteenth': 16, 'seventeenth': 17, 'eighteenth': 18, 'nineteenth': 19, 'twentieth': 20, 'twenty-first': 21}
MULT = {'hundred': 100, 'thousand': 1000, 'million': 1000000, 'billion': 1000000000}
UNITS = {'months', 'month', 'years', 'year', 'days', 'day', 'weeks', 'percent', 'miles', 'kilometres', 'kilometers', 'km', 'soldiers', 'elephants', 'ships', 'cities', 'kingdoms', 'structures', 'centuries', 'century', 'decades', 'dollars', 'rupees', 'euros', 'pounds', 'cents', 'hours', 'minutes', 'seconds', 'times', 'degrees', 'people', 'percent'}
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

def extract(words, places_extra=(), exclude=(), min_gap=3.5, seed_file=None, dedupe=True):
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
            if nxt == 'percent': txt = txt.rstrip('%')+'%'; j += 1
            elif nxt in UNITS or (j < len(toks) and low[j] in UNITS): 
                if low[j] if j < len(toks) else False: txt += ' ' + low[j]; j += 1
            elif raw[i].rstrip('.,!?;:').endswith('%'): txt = txt.rstrip('%')+'%'
            if re.match(r'^[\W]*[$₹€£]', raw[i]): txt = re.match(r'^[\W]*([$₹€£])', raw[i]).group(1) + txt
            val = None
            try: val = float(txt.split()[0].replace(',', '').rstrip('%').rstrip('stndrh'))
            except Exception: pass
            if om and nxt not in ('century', 'centuries'): i = j; continue
            if om: txt = lw+' century'; j = i+2
            ev.append(dict(kind='number', text=txt, t0=toks[i][1], t1=toks[min(j, len(toks))-1][2])); i = j; continue
        if lw in ORD and lw not in ('first', 'second', 'third') and i+1 < len(toks) and low[i+1] in ('century', 'centuries'):
            ev.append(dict(kind='number', text=f'{ORD[lw]}{"th" if ORD[lw] not in (1,2,3) else ""} century', t0=toks[i][1], t1=toks[i+1][2])); i += 2; continue
        r = parse_num_words(low[i:i+4])
        if r:
            v, used, kind = r; j = i+used
            if kind == 'year' and low[i+1] == 'hundred' and (low[i-1] if i else '') not in ('in', 'by', 'around', 'from', 'to', 'until', 'since', 'of', 'till', 'circa'): kind = 'num'
            nxt = low[j] if j < len(toks) else ''
            txt = fmt(v, kind)
            if nxt == 'percent' and kind == 'num': txt += '%'; j += 1
            elif nxt in UNITS and kind == 'num': txt += ' '+nxt; j += 1
            # decimals: 'three point five'
            if kind == 'num' and j+1 < len(toks) and low[j] == 'point' and low[j+1] in ONES and ONES[low[j+1]] <= 9:
                txt = f'{v}.{ONES[low[j+1]]}'; j += 2
                while j < len(toks) and low[j] in ONES and ONES[low[j]] <= 9 and not endp(j-1): txt += str(ONES[low[j]]); j += 1
            if j < len(toks) and low[j] == 'percent' and kind == 'num': txt += '%'; j += 1
            if not (v == 1 and ' ' not in txt and kind == 'num'):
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
            if dedupe and k in lastp and e['t0']-lastp[k] < 40: continue
            lastp[k] = e['t0']
        if out:
            gap = e['t0']-out[-1]['t0']
            if e['kind'] == 'number' and out[-1]['kind'] != 'number' and gap < min_gap: out.pop()  # numbers win over places
            elif gap < (min(2.0, min_gap) if e['kind'] == 'number' and out[-1]['kind'] == 'number' else min_gap): continue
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
        words_in = [t[0] for t in toks[i:j+1]]
        if len(words_in) > 1 and words_in[0].lower().endswith(("'s", "’s")): words_in = words_in[1:]       # "Bolivia's Hugo Banzer" -> "Hugo Banzer"
        phrase = ' '.join(words_in); pl = phrase.lower()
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


LIST_SKIP = START_STOP | {'etc', 'both', 'such', 'like', 'including', 'among', 'about', 'over', 'under', 'into', 'than', 'more', 'less', 'very', 'had', 'has', 'have', 'did', 'does', 'do', 'can', 'could', 'would', 'will', 'may', 'might', 'must', 'should', 'not', 'your', 'our', 'my', 'you', 'we', 'i', 'them', 'us', 'also', 'then', 'both', 'either', 'neither', 'past', 'across', 'around', 'near', 'out', 'up', 'down', 'off', 'about'}
DETERMINERS = {'a', 'an', 'the', 'some', 'many', 'more', 'their', 'his', 'her', 'our', 'your', 'my', 'its', 'these', 'those', 'this', 'that'}
def _lead_tail(ks, low, raw):
    """last content word(s) of a long lead-in segment: two words only when they follow a determiner ('past a puppy video' -> puppy video),
    otherwise one ('They looked at feedback' -> feedback; 'learn from what you click' -> click)."""
    if len(ks) >= 2 and ks[-1]-ks[-2] == 1 and ks[-2] > 0 and (low[ks[-2]-1] in DETERMINERS or clean(raw[ks[-2]])[:1].isupper()) and not low[ks[-2]].endswith(('ed', 'ing')): return ks[-2:]
    return ks[-1:]
def extract_lists(words, exclude=(), max_items=8):
    """Sentences that LIST things ('puppy video, wedding photo, and a beach trip'; 'funny, kind, and generous') -> one editorial per item,
    timed to when the item is narrated, so every item of a list pops up."""
    ex = {e.lower() for e in exclude}; out = []; n = len(words); i = 0
    raw = [w['word'].strip() for w in words]; low = [plain(clean(r)) for r in raw]
    while i < n:
        j = i
        while j < n and not raw[j].endswith(('.', '!', '?', ';', ':')): j += 1
        sent = list(range(i, min(j+1, n))); i = j+1
        segs = []; cur = []
        for k in sent:
            if low[k] in ('and', 'or') and cur: segs.append(cur); cur = []; continue
            cur.append(k)
            if raw[k].endswith(','): segs.append(cur); cur = []
        if cur: segs.append(cur)
        core = lambda sg: [k for k in sg if low[k] and low[k] not in LIST_SKIP and len(low[k]) >= 3]
        # a list = >=3 consecutive segments; the first may be a long lead-in, the rest are short noun phrases
        best = []
        for a in range(len(segs)):
            if not core(segs[a]): continue
            run = [segs[a]]
            for b in range(a+1, len(segs)):
                sg = segs[b]
                if core(sg) and (len(sg) <= 4 or b == len(segs)-1) and not any(low[k].endswith('ly') for k in sg[:2]): run.append(sg)
                else: break
            if len(run) > len(best): best = run
        if len(best) < 3 or sum(1 for sg in best[:-1] if raw[sg[-1]].endswith(',')) < 2: continue
        items = []
        for idx, sg in enumerate(best):
            ks = core(sg)
            if idx == 0: ks = _lead_tail(ks, low, raw) if len(sg) > 3 else ks[:3]
            elif idx == len(best)-1:      # last item: leading content words up to the first connector ('generous for the entire evening' -> generous)
                lead = []
                for k in sg:
                    if low[k] in LIST_SKIP and lead: break
                    if low[k] and low[k] not in LIST_SKIP: lead.append(k)
                ks = lead[:3] if not any(low[k].endswith(('ly', 'ed', 'ing')) and k != lead[0] for k in lead) else lead[:1]
            else: ks = ks[:3]
            if not ks: continue
            txt = ' '.join(clean(raw[k]) for k in ks).strip(' .,')
            if txt and not any(e in txt.lower() for e in ex): items.append(dict(kind='key', text=txt, t0=words[ks[0]]['start'], t1=words[ks[-1]]['end'], list=True, score=5))
        if len(items) >= 3:
            items = items[:max_items]
            for q, it in enumerate(items): it['show_until'] = (items[q+1]['t0']-0.02) if q+1 < len(items) else it['t1']+1.4   # each item stays only until the next one is spoken
            out += items
    return out

IMPORTANT_STOP = LIST_SKIP | set("""something everything anything important different possible together actually although another because between historians historical certainly
basically eventually remember otherwise imagine think pause again explains creates behaves describes decide cannot close comment answer wonderful uncomfortable confusing terrible sometimes probably especially exactly honestly literally really simply maybe perhaps
better worse through without within before after really should always never often usually generally definitely entirely completely absolutely nothing someone anyone everyone
keeps keep inside outside single whole right happens happen first second third forces force drive drives gives given takes taken makes made comes came goes going
getting started starts start works work means mean tells told asks asked shows shown looks looked seems seem begins begin needs need wants want turns turned becomes become
whatever whenever wherever however therefore meanwhile instead whether either neither already almost enough rather quite several certain particular specific example another""".split())
def _content(l): return len(l) >= 6 and l not in IMPORTANT_STOP and not l.endswith(('ly', 'ing', 'ed')) or (len(l) >= 8 and l not in IMPORTANT_STOP and not l.endswith('ly'))

ADJ_SUF = ('able', 'ible', 'ful', 'ous', 'ive', 'ish', 'less', 'ic', 'al')
ADJ_SET = {'good', 'bad', 'great', 'big', 'small', 'new', 'old', 'real', 'hard', 'easy', 'long', 'short', 'high', 'low', 'dark', 'bright', 'hidden', 'secret', 'main', 'key', 'biggest', 'best', 'worst', 'early', 'late', 'simple', 'free', 'true', 'false', 'wrong', 'right', 'strong', 'weak', 'tiny', 'huge', 'rich', 'poor', 'young', 'final', 'last', 'next', 'major'}
def _is_adj(l): return l in ADJ_SET or (len(l) >= 5 and l.endswith(ADJ_SUF) and l not in ('animal', 'capital', 'material', 'hospital', 'festival', 'journal', 'special'))
def _expand(i, raw, low):
    """grow one chosen word into the phrase that carries the point: 'things' -> 'good things', 'uncomfortable' -> 'uncomfortable part'. Returns (start, end) word indexes."""
    punct = ('.', ',', '!', '?', ';', ':')
    ok = lambda k: 0 <= k < len(low) and low[k].isalpha() and len(low[k]) >= 3 and low[k] not in LIST_SKIP and not low[k].endswith(('ly', 'ed'))
    s = e = i
    if i > 0 and not raw[i-1].endswith(punct) and ok(i-1) and not clean(raw[i-1])[:1].isupper() and not low[i].endswith(('ed', 'ing', 'ly')): s = i-1
    if s == i and _is_adj(low[i]) and not raw[i].endswith(punct) and ok(i+1) and not _is_adj(low[i+1]): e = i+1
    return s, e
def extract_important(words, places_extra=(), exclude=()):
    """Pool of important words: capitalised names, abbreviations, and the script's recurring key terms (words said 2+ times), ranked by value.
    Used to fill scenes that would otherwise have no editorial."""
    gaz = set(); sf = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'places_seed.txt')
    if os.path.exists(sf): gaz |= {l.strip().lower() for l in open(sf, encoding='utf8') if l.strip()}
    gaz |= {p.lower() for p in places_extra}; ex = {e.lower() for e in exclude}; out = []
    raw = [w['word'].strip() for w in words]; low = [plain(clean(r)) for r in raw]
    from collections import Counter
    freq = Counter(l for l in low if _content(l))
    months = {'january', 'february', 'march', 'april', 'june', 'july', 'august', 'september', 'october', 'november', 'december'}
    for i, w in enumerate(words):
        t = clean(raw[i]); l = low[i]
        if not t or len(l) < 3 or any(e in l for e in ex): continue
        sent_start = i == 0 or raw[i-1].endswith(('.', '!', '?'))
        if _is_adj(l) and l.isalpha() and not raw[i].endswith((',', '.', '!', '?', ';', ':')) and i+1 < len(low):
            a, b = _expand(i, raw, low)
            if b > a and a == i:
                out.append(dict(kind='key', text=' '.join(clean(raw[k]) for k in range(a, b+1)).strip(' .,'), t0=words[a]['start'], t1=words[b]['end'], score=2.6)); continue
        if l in IMPORTANT_STOP: continue
        if t.isupper() and len(t) >= 3 and l not in gaz: out.append(dict(kind='key', text=t.strip(' .,'), t0=w['start'], t1=w['end'], score=4)); continue
        if t[0].isupper() and not sent_start and l not in months and len(l) >= 4 and not (i+1 < len(raw) and clean(raw[i+1])[:1].isupper() and not raw[i].endswith((',', '.'))) and not (i > 0 and clean(raw[i-1])[:1].isupper() and not raw[i-1].endswith((',', '.', '!', '?'))): out.append(dict(kind='key', text=t.strip(' .,'), t0=w['start'], t1=w['end'], score=3.5)); continue
        if len(l) >= 4 and l.isalpha() and l not in IMPORTANT_STOP and not _content(l) and not l.endswith(('ly', 'ing', 'ed')) and not sent_start:
            a, b = _expand(i, raw, low)
            if b > a or a < i: out.append(dict(kind='key', text=' '.join(clean(raw[k]) for k in range(a, b+1)).strip(' .,'), t0=words[a]['start'], t1=words[b]['end'], score=0.1))
            continue   # a lone filler word never makes sense on screen: phrases only   # last-resort filler (only used to keep the 3-scene rule)
        if _content(l) and not sent_start:
            a, b = _expand(i, raw, low)
            if b == a and (l.endswith(('ed', 'ing')) or (freq[l] < 2 and len(l) < 9)): continue   # no lone verbs / one-off words
            ph = ' '.join(clean(raw[k]) for k in range(a, b+1)).strip(' .,'); ta, tb = words[a]['start'], words[b]['end']
            if freq[l] >= 2 or len(l) >= 9: out.append(dict(kind='key', text=ph, t0=ta, t1=tb, score=1.0+min(freq[l], 6)*0.5+(0.5 if len(l) >= 9 else 0)+(0.4 if b > a else 0)))
            else: out.append(dict(kind='key', text=ph, t0=ta, t1=tb, score=0.4+(0.4 if b > a else 0)))   # last-resort filler so no 3 scenes in a row go without an editorial
    return out

def scene_bounds(cuts, t0, t1):
    b = [t0]+[c for c in sorted(cuts) if t0 < c < t1]+[t1]; return list(zip(b[:-1], b[1:]))
def uncovered_runs(scenes, covered_t, min_gap=3):
    """scene indices where a run of `min_gap` consecutive scenes has no editorial; returns the scene to fill for each run (the min_gap-th one)."""
    has = [any(s0 <= t < s1 for t in covered_t) for s0, s1 in scenes]; need = []; run = 0
    for k, h in enumerate(has):
        run = 0 if h else run+1
        if run >= min_gap: need.append(k); run = 0
    return need


def extract_name_groups(words, places_extra=(), exclude=()):
    """Sentences naming 2+ different people/proper-noun phrases ('Steve Jobs and Tim Cook'): every full name pops up as it is spoken and stays until the next is spoken."""
    keys = []
    for k in extract_keys(words, places_extra, exclude):
        parts = [p for p in re.split(r'\s+(?:and|or)\s+', k['text']) if ' ' in p]
        if len(parts) < 2 and ' ' not in k['text']: continue
        if ' and ' in k['text'] or ' or ' in k['text']:
            ws = [w for w in words if k['t0']-0.01 <= w['start'] <= k['t1']+0.01]; cur = []; groups = []
            for w in ws:
                if plain(clean(w['word'])) in ('and', 'or'): groups.append(cur); cur = []
                else: cur.append(w)
            groups.append(cur)
            for g in groups:
                if len(g) >= 2: keys.append(dict(kind='key', text=' '.join(clean(w['word']) for w in g), t0=g[0]['start'], t1=g[-1]['end']))
        else: keys.append(k)
    ends = [i for i, w in enumerate(words) if w['word'].strip().endswith(('.', '!', '?'))]
    def sid(t):
        n = 0
        for i in ends:
            if words[i]['end'] < t: n += 1
        return n
    out = []; by = {}
    for k in keys: by.setdefault(sid(k['t0']), []).append(k)
    for g in by.values():
        seen = set(); g = [k for k in g if not (k['text'].lower() in seen or seen.add(k['text'].lower()))]
        if len(g) < 2: continue
        for q, k in enumerate(g):
            k = dict(k, list=True, score=7); k['show_until'] = (g[q+1]['t0']-0.02) if q+1 < len(g) else k['t1']+1.6; out.append(k)
    return out


def extract_coordinated(words, ents, exclude=()):
    """'and' / 'or' lists of two or more numbers, or of places and names ('Bolivia and Peru', '4 or 5 hours', 'Chile, Peru and Bolivia'):
    every item gets its own editorial, popping up as it is spoken. ents = extract() / extract_keys() results.
    Items spoken close together stay up together; items spoken apart replace each other. Returns the list items (list=True)."""
    raw = [w['word'].strip() for w in words]; low = [plain(clean(r)) for r in raw]; ex = {e.lower() for e in exclude}
    def span(e):
        i0 = next((k for k, w in enumerate(words) if abs(w['start']-e['t0']) < 0.021), None); i1 = next((k for k, w in enumerate(words) if abs(w['end']-e['t1']) < 0.021 and (i0 is None or k >= i0)), None)
        return None if i0 is None or i1 is None else (i0, i1)
    cls = lambda e: 'num' if e['kind'] == 'number' else 'name'
    sp = [(e, span(e)) for e in ents if not any(x in e['text'].lower() for x in ex)]; sp = [(e, s) for e, s in sp if s]
    # a phrase that already contains the whole coordination ('Bolivia and Peru') is replaced by its parts
    parts = []
    for e, s in sp:
        if e['kind'] == 'key' and any(low[k] in ('and', 'or') for k in range(s[0], s[1]+1)):
            grp = []
            for k in list(range(s[0], s[1]+1))+[None]:
                if k is None or low[k] in ('and', 'or') or (grp and raw[grp[-1]].endswith(',')):
                    if grp: parts.append((dict(kind='key', text=' '.join(clean(raw[g]) for g in grp).strip(' .,'), t0=words[grp[0]]['start'], t1=words[grp[-1]]['end']), (grp[0], grp[-1])))
                    grp = []
                    if k is None or low[k] in ('and', 'or'): continue
                grp.append(k)
        else: parts.append((e, s))
    sp = [(e, s) for e, s in parts if not any(low[k] in ('and', 'or') for k in range(s[0], s[1]+1))]
    sp.sort(key=lambda p: (p[1][0], -p[1][1])); chains = []; cur = []
    for e, s in sp:
        if cur and s[0] > cur[-1][1][1]:
            pe, ps = cur[-1]; between = range(ps[1]+1, s[0])
            conn = any(low[k] in ('and', 'or', 'nor', 'plus') for k in between)
            joined = cls(pe) == cls(e) and len(between) <= 2 and not any(raw[k].endswith(('.', '!', '?', ';', ':')) for k in range(ps[1], s[0]))                 and all(low[k] in ('and', 'or', 'nor', 'plus') or raw[k].endswith(',') for k in between) and (conn or raw[ps[1]].endswith(','))
            if joined: cur.append((e, s)); continue
        if cur and s[0] <= cur[-1][1][1]: continue          # overlaps the previous item
        if len(cur) >= 2: chains.append(cur)
        cur = [(e, s)]
    if len(cur) >= 2: chains.append(cur)
    out = []
    for ch in chains:
        items = [dict(e, list=True, score=7) for e, _ in ch]; end = items[-1]['t1']
        for q, it in enumerate(items):
            nxt = items[q+1]['t0'] if q+1 < len(items) else None
            it['show_until'] = (nxt-0.02) if nxt is not None and nxt-it['t0'] >= 1.2 else end+1.6      # spoken apart: replaced by the next; spoken together: stay up together
        out += items
    return out


MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december']
def merge_dates(words, evs):
    """'March 23, 1879' / 'February 1878' / 'April 5' become ONE editorial; the separate number editorials inside the date are dropped."""
    raw = [w['word'].strip() for w in words]; out = list(evs); dates = []
    for i, r in enumerate(raw):
        m = plain(clean(r))
        if m not in MONTHS or not clean(r)[:1].isupper() or i+1 >= len(raw): continue
        k = i+1; day = year = None
        d = re.fullmatch(r'(\d{1,2})(?:st|nd|rd|th)?', plain(clean(raw[k])))
        if d and 1 <= int(d.group(1)) <= 31: day = int(d.group(1)); k += 1
        y = re.fullmatch(r'(1[0-9]{3}|20[0-9]{2})', plain(clean(raw[k]))) if k < len(raw) else None
        if y: year = y.group(1); k += 1
        if day is None and year is None: continue
        txt = clean(r).capitalize()+(f' {day}' if day else '')+((', ' if day else ' ')+year if year else '')
        dates.append(dict(kind='number', text=txt, t0=words[i]['start'], t1=words[k-1]['end']))
    if not dates: return evs
    out = [e for e in out if not any(e['t0'] < d['t1']+0.05 and e['t1'] > d['t0']-0.05 for d in dates)]
    return sorted(out+dates, key=lambda e: e['t0'])


QLEAD = {'so', 'and', 'but', 'now', 'then', 'well', 'okay', 'yet', 'still', 'or'}
def extract_questions(words, min_words=4, max_words=14):
    """Every question the narration asks ('Why does a country with no sea keep a navy?') as one editorial, shown while it is asked.
    Leading fillers ('So', 'And') are dropped; very short or very long questions are left out."""
    out = []; n = len(words); i = 0; raw = [w['word'].strip() for w in words]
    while i < n:
        j = i
        while j < n and not raw[j].endswith(('.', '!', '?', ';', ':')): j += 1
        if j < n and raw[j].endswith('?'):
            k = i
            while k < j and plain(clean(raw[k])) in QLEAD: k += 1
            ws = [clean(raw[m]) for m in range(k, j+1)]
            if min_words <= len(ws) <= max_words:
                out.append(dict(kind='key', text=(lambda t: t[:1].upper()+t[1:])(' '.join(ws).strip(' .,'))+'?', t0=words[k]['start'], t1=words[j]['end'], score=9, question=True))
        i = j+1
    return out


def punctuate(items, words):
    """add the narration's own punctuation: a callout inside a question ends with '?', one that ends an exclamation with '!' (numbers and places are left alone)."""
    raw = [w['word'].strip() for w in words]; n = len(raw)
    for e in items:
        if e.get('kind') in ('number', 'place') or e['text'][-1:] in '?!': continue
        k = max((i for i, w in enumerate(words) if w['start'] <= e['t1']+0.01), default=0)
        j = k
        while j < n and not raw[j].endswith(('.', '!', '?', ';', ':')): j += 1
        end = raw[j][-1:] if j < n else ''
        if end == '?': e['text'] += '?'
        elif end == '!' and j-k <= 1: e['text'] += '!'
    return items
