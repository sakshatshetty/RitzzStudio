"""Correct the speech recogniser's words with the real narration (storyboard narrations), keeping the recogniser's timestamps.
Names and unusual words are what whisper gets wrong ('Gavilan' -> 'Góvíja'); the script has them spelled right."""
import difflib, json, re


def _norm(w): return re.sub(r'[^a-z0-9]', '', w.lower())


def script_words(path):
    """all 'narration' strings of a storyboard json (any nesting) or the whole text of a plain file, as a word list in order."""
    txt = open(path, encoding='utf8').read(); out = []
    try:
        def walk(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    if k == 'narration' and isinstance(v, str): out.append(v)
                    else: walk(v)
            elif isinstance(o, list):
                for v in o: walk(v)
        walk(json.loads(txt))
    except ValueError:
        out = [txt]
    return ' '.join(out).split()


def correct(words, script, min_ratio=0.55):
    """words: [{word,start,end}] (modified in place and returned); script: word list. Only replaces words that differ, 1:1 or n:1 blocks of similar spelling."""
    sw = [(w, _norm(w)) for w in script]; sw = [(w, n) for w, n in sw if n]
    ww = [(k, _norm(w['word'])) for k, w in enumerate(words)]; ww = [(k, n) for k, n in ww if n]
    sm = difflib.SequenceMatcher(None, [n for _, n in ww], [n for _, n in sw], autojunk=False); changes = 0; drop = []
    for op, i0, i1, j0, j1 in sm.get_opcodes():
        if op != 'replace': continue
        a = ''.join(n for _, n in ww[i0:i1]); b = ''.join(n for _, n in sw[j0:j1])
        if (i1-i0, j1-j0) not in ((1, 1), (2, 1), (3, 1)) and (i1-i0) != (j1-j0): continue
        if re.search(r'\d', a) or re.search(r'\d', b) or difflib.SequenceMatcher(None, a, b).ratio() < min_ratio: continue
        if i1-i0 == j1-j0:
            for q in range(i1-i0): _put(words[ww[i0+q][0]], sw[j0+q][0])
        else:
            first, last = ww[i0][0], ww[i1-1][0]; _put(words[first], sw[j0][0]); words[first]['end'] = words[last]['end']; drop += [k for k, _ in ww[i0+1:i1]]
        changes += 1
    for k in sorted(drop, reverse=True): del words[k]
    return words, changes


def _put(w, s):
    lead = re.match(r'^\W*', w['word']).group(0); trail = re.search(r'\W*$', w['word']).group(0)    # keep the recogniser's punctuation
    w['word'] = lead+re.sub(r'^\W+|\W+$', '', s)+trail


def proper_words(script):
    """normalised words the script writes with a capital letter in the middle of a sentence (names, places): the only words a callout may call a name."""
    out = set()
    for i, w in enumerate(script):
        c = re.sub(r"^\W+|\W+$", '', w)
        if not c[:1].isupper() or i == 0 or script[i-1].rstrip('"”’)').endswith(('.', '!', '?', ':')): continue
        out.add(_norm(re.sub(r"'s$", '', c)))
    return out
