"""annotations.json: per-scene editorials, arrows and pop-ups decided by a reviewer (Claude Code) from the finished images.

    {"version": 1, "scene_count": 120,
     "scenes": {"scene_012": {"faces": [[0.55, 0.10, 0.70, 0.34]], "items": [
        {"type": "arrow", "phrase": "the harbour", "target": [0.62, 0.48], "from": "left", "note": "lighthouse on the cliff"},
        {"type": "popup", "phrase": "brass key", "region": [0.14, 0.52, 0.30, 0.66], "note": "key in the hand"}]}}}

Positions are fractions of the image (0..1). `phrase` is the spoken words that trigger the item (matched in that scene's
narration timestamps). `faces` lists the face boxes in the scene: polish may put editorials anywhere in that scene except on them
(a scene with no faces gets `"faces": []`). A scene holds at most ONE arrow or pop-up. Editorials in the file are only the idea phrases and questions
(2+ words, e.g. "Why keep a navy?", "No coastline"); polish finds numbers, dates, places, names and list items itself.

CLI:  python annotations.py validate annotations.json --brief brief.txt        (or --storyboard storyboard.json)
"""
import json, re, sys, argparse

ZONES = {'top-left': (0.2, 0.18), 'top-center': (0.5, 0.18), 'top-right': (0.8, 0.18), 'left': (0.18, 0.45), 'right': (0.82, 0.45),
         'center': (0.5, 0.40), 'bottom-left': (0.2, 0.62), 'bottom-right': (0.8, 0.62)}
FROM = {'left', 'right', 'top', 'bottom', 'top-left', 'top-right', 'bottom-left', 'bottom-right'}
KINDS = {'number', 'place', 'name', 'key', 'list'}


def norm(w): return re.sub(r"[^a-z0-9']", '', w.lower())
def toks(s): return [t for t in (norm(x) for x in re.split(r'[\s\-/]+', s)) if t]


def load(path):
    with open(path, encoding='utf8') as f: return json.load(f)


def storyboard_from_brief(path):
    text = open(path, encoding='utf8').read(); m = re.search(r'^#Storyboard\s*$', text, re.I | re.M)
    if not m: raise ValueError(f'{path}: no #Storyboard section')
    return json.loads(text[m.end():].strip())


def narration_map(storyboard):
    return {s['scene_id']: s.get('narration', '') for s in storyboard['scenes']}


def validate(data, narrations=None):
    """returns (errors, warnings). narrations: {scene_id: narration text} enables the text/phrase checks."""
    errs, warns = [], []
    if data.get('version') != 1: errs.append('version must be 1')
    sc = data.get('scenes')
    if not isinstance(sc, dict): return errs+['scenes must be an object keyed by scene id'], warns
    for sid, ent in sc.items():
        if not re.fullmatch(r'scene_\d{3}', sid): errs.append(f'{sid}: scene id must look like scene_012'); continue
        if narrations is not None and sid not in narrations: errs.append(f'{sid}: not in the storyboard'); continue
        items = ent.get('items', []) if isinstance(ent, dict) else None
        if not isinstance(items, list): errs.append(f'{sid}: items must be a list'); continue
        fc = ent.get('faces', [])
        if not isinstance(fc, list) or not all(_box(b) for b in fc): errs.append(f'{sid}: faces must be a list of [left, top, right, bottom] boxes between 0 and 1')
        nar = toks(narrations.get(sid, '')) if narrations is not None else None
        types = [i.get('type') for i in items if isinstance(i, dict)]
        if 'arrow' in types and 'popup' in types: errs.append(f'{sid}: a scene may have an arrow or a pop-up, not both')
        if types.count('arrow') > 1 or types.count('popup') > 1: errs.append(f'{sid}: at most one arrow/pop-up per scene')
        for n, it in enumerate(items):
            w = f'{sid} item {n+1}'
            if not isinstance(it, dict): errs.append(f'{w}: must be an object'); continue
            t = it.get('type'); ph = it.get('phrase')
            if t not in ('editorial', 'arrow', 'popup'): errs.append(f'{w}: type must be editorial, arrow or popup'); continue
            if not isinstance(ph, str) or not toks(ph): errs.append(f'{w}: phrase is required (the spoken words that trigger it)')
            elif nar is not None and not _contains(nar, toks(ph)): errs.append(f'{w}: phrase "{ph}" is not in the scene narration')
            if t == 'editorial':
                if len(toks(it.get('text') or '')) < 2 or it.get('kind') in ('number', 'place', 'name', 'list'): warns.append(f'{w}: polish finds numbers, dates, places, names and list items itself and ignores one-word editorials; keep only idea phrases and questions here')
                tx = it.get('text')
                if not isinstance(tx, str) or not tx.strip(): errs.append(f'{w}: text is required'); continue
                if len(tx) > 48: errs.append(f'{w}: text is too long (max 48 characters)')
                if it.get('zone') and it['zone'] not in ZONES: errs.append(f'{w}: zone must be one of {sorted(ZONES)}')
                if it.get('kind') and it['kind'] not in KINDS: errs.append(f'{w}: kind must be one of {sorted(KINDS)}')
                if nar is not None:
                    bad = [x for x in toks(tx) if not re.search(r'\d', x) and x not in set(nar)]
                    if bad: errs.append(f'{w}: text words not in the scene narration: {bad}')
            elif t == 'arrow':
                tg = it.get('target')
                if not _pt(tg): errs.append(f'{w}: target must be [x, y] between 0 and 1')
                if it.get('from') and it['from'] not in FROM: errs.append(f'{w}: from must be one of {sorted(FROM)}')
            else:
                rg = it.get('region')
                if not (isinstance(rg, list) and len(rg) == 4 and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in rg) and rg[0] < rg[2] and rg[1] < rg[3]):
                    errs.append(f'{w}: region must be [left, top, right, bottom] between 0 and 1')
                elif (rg[3]-rg[1]) > 0.26 or (rg[2]-rg[0]) > 0.30: warns.append(f'{w}: region is too big to zoom (height {rg[3]-rg[1]:.2f}, width {rg[2]-rg[0]:.2f}); polish skips pop-ups taller than 0.26 or wider than 0.30 of the image, aim for height 0.20 or less')
            if t in ('arrow', 'popup') and not it.get('note'): warns.append(f'{w}: add a note describing what is being pointed at')
    return errs, warns


def _box(b): return isinstance(b, list) and len(b) == 4 and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in b) and b[0] < b[2] and b[1] < b[3]
def _pt(p): return isinstance(p, list) and len(p) == 2 and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in p)


def _contains(nar, ph):
    return any(nar[i:i+len(ph)] == ph for i in range(len(nar)-len(ph)+1))


def find_phrase(words, phrase, t0, t1):
    """words: [{word,start,end}] -> (start, end) of the first match of phrase inside [t0, t1), else None."""
    ph = toks(phrase); ws = [(norm(w['word']), w) for w in words if t0-0.05 <= w['start'] < t1]
    ws = [(n, w) for n, w in ws if n]
    for i in range(len(ws)-len(ph)+1):
        if [n for n, _ in ws[i:i+len(ph)]] == ph: return ws[i][1]['start'], ws[i+len(ph)-1][1]['end']
    return None


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('cmd', choices=['validate']); ap.add_argument('file'); ap.add_argument('--brief'); ap.add_argument('--storyboard'); ap.add_argument('--plan', help='synced_video_plan.json: every scene id must be a clip in it')
    a = ap.parse_args(); data = load(a.file); nm = None; sb = None
    if a.brief: sb = storyboard_from_brief(a.brief)
    elif a.storyboard: sb = load(a.storyboard)
    if sb:
        nm = narration_map(sb)
        if data.get('scene_count') not in (None, len(sb['scenes'])): print(f"error: scene_count {data.get('scene_count')} != storyboard scenes {len(sb['scenes'])}")
    e, w = validate(data, nm)
    if a.plan:
        ids = {c['scene_id'] for c in load(a.plan)['clips']}; e += [f'{k}: not a scene in the plan' for k in data.get('scenes', {}) if k not in ids]
        if data.get('scene_count') not in (None, len(ids)): e.append(f"scene_count {data.get('scene_count')} != plan scenes {len(ids)}")
    for x in w: print('warning:', x)
    for x in e: print('error:', x)
    n = sum(len(v.get('items', [])) for v in data.get('scenes', {}).values() if isinstance(v, dict))
    print(f"{'INVALID' if e else 'OK'}: {len(data.get('scenes', {}))} scenes, {n} items, {len(e)} errors, {len(w)} warnings")
    sys.exit(1 if e else 0)
