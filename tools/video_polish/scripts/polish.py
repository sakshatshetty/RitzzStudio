#!/usr/bin/env python3
"""Analyse an MP4, add handwritten editorials (numbers and places only) placed away from faces/diagrams/captions,
add sound effects where needed, and apply a colour grade with a gradient overlay.

usage: python polish.py in.mp4 out.mp4 [--preset warm_cinematic] [--places extra_places.txt] [--exclude "Rama Raya,Sadasiva"] [--sfx-dir DIR]
       [--no-editorial] [--no-sfx] [--no-grade] [--analyze-only] [--start S --duration D] [--words words.json] [--strength 1.0] [--font path.ttf] [--workdir DIR]"""
import argparse, json, os, sys, subprocess, re, random, time
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import events as EV, layout as LY, handwriting as HW, sfx as SF, grade as GR, subtitles as SB, annotations as AN, overlays as OV
ap = argparse.ArgumentParser(); ap.add_argument('inp'); ap.add_argument('out'); ap.add_argument('--preset', default='warm_cinematic', choices=list(GR.PRESETS))
ap.add_argument('--places'); ap.add_argument('--exclude', default=''); ap.add_argument('--sfx-dir'); ap.add_argument('--no-editorial', action='store_true'); ap.add_argument('--no-sfx', action='store_true')
ap.add_argument('--no-grade', action='store_true'); ap.add_argument('--analyze-only', action='store_true'); ap.add_argument('--start', type=float, default=0); ap.add_argument('--duration', type=float)
ap.add_argument('--words'); ap.add_argument('--strength', type=float, default=1.0); ap.add_argument('--font'); ap.add_argument('--workdir'); ap.add_argument('--min-gap', type=float, default=1.2)
ap.add_argument('--font-frac', type=float, default=0.16, help='editorial font height as a fraction of video height'); ap.add_argument('--key-gap', type=float, default=8.0, help='min seconds between an other-information editorial and any other editorial'); ap.add_argument('--no-key', action='store_true', help='numbers and places only'); ap.add_argument('--keywords', help='file with extra key phrases (one per line) that deserve a callout'); ap.add_argument('--no-clicks', action='store_true', help='no click sound on image changes'); ap.add_argument('--click-prob', type=float, default=0.3, help='chance that an image change gets a click (random subset)'); ap.add_argument('--grain', type=float, default=0.5, help='film grain amount 0..1 (0 = off)'); ap.add_argument('--crf', type=int, default=20); ap.add_argument('--max-mbps', type=float, help='video bitrate ceiling (default scales with resolution: 8 Mbps at 1080p)'); ap.add_argument('--subtitles', default='off', choices=['off', 'auto', 'on'], help='burn in English subtitles (auto = skip if captions are already burned in)'); ap.add_argument('--sub-font'); ap.add_argument('--srt-only', action='store_true', help='write the .srt but do not burn subtitles'); ap.add_argument('--fix', default='', help='misheard words: "Humpy=Hampi,Talikot=Talikota"'); ap.add_argument('--events', help='use/edit an existing events.json (skip detection and placement)')
ap.add_argument('--click-every', default='3,4', help='mouse click on every Nth image change, N random in this range'); ap.add_argument('--scene-every', default='3', help='no run of this many consecutive scenes may be without an editorial'); ap.add_argument('--editorial-style', default='v1', choices=['v1', 'v2', 'v3', 'v4'], help='v1 handwritten+underline, v2 highlighter marker, v3 sticker pop, v4 label tape'); ap.add_argument('--subtitle-style', default='v1', choices=['v1', 'v2', 'v3', 'v4'], help='v1 classic, v2 karaoke (spoken word in yellow), v3 pop (3 words, caps), v4 cinematic (gold serif, words fade in)'); ap.add_argument('--target-mbps', type=float, default=0.0, help='encode at this average video bitrate (Mbps at 1080p, scaled by resolution) instead of CRF; use 10 when the file goes to the upload workflow (needs 8-12 Mbps)'); ap.add_argument('--no-lists', action='store_true', help='do not add one editorial per list item'); ap.add_argument('--annotations', help='annotations.json from the image review: per-scene editorials, arrows and pop-up zooms (see ANNOTATION_GUIDE.md)'); ap.add_argument('--editorials', choices=['auto', 'phrases', 'from-file', 'merge'], help='with --annotations: from-file = only the editorials in the file; merge (default) = those in the file first, then automatic ones for numbers/places it missed; auto = ignore the editorials in the file'); ap.add_argument('--scene-offset', type=int, default=0, help='number of scenes before the processed range (use with --start when testing a slice)'); ap.add_argument('--no-questions', action='store_true', help='do not show the questions the narration asks'); ap.add_argument('--generic-lists', action='store_true', help='also treat any comma-separated run of phrases as a list (puppy video, wedding photo, beach trip); noisy on narration with long sentences'); ap.add_argument('--loose-keys', action='store_true', help='also use single capitalised words and recurring filler words as callouts and coverage fillers (noisy)'); ap.add_argument('--script', help='storyboard json (or text) with the real narration: misheard names and words are corrected from it, timestamps unchanged'); ap.add_argument('--plan', help='synced_video_plan.json from the V2 project: exact scene start/duration, used for the image changes and for mapping annotations scene ids (no cut detection)'); ap.add_argument('--overlay-secs', type=float, default=2.4, help='how long an arrow / pop-up zoom stays')
a = ap.parse_args()
work = a.workdir or os.path.splitext(a.out)[0]+'_work'; os.makedirs(work, exist_ok=True)
def sh(cmd): return subprocess.run(cmd, check=True, capture_output=True, text=True)
cap = cv2.VideoCapture(a.inp); W = int(cap.get(3)); H = int(cap.get(4)); fps = cap.get(5) or 24.0; nfr = int(cap.get(7)); full = nfr/fps
start = a.start; dur = min(a.duration or full-start, full-start)
print(f'video {W}x{H} @ {fps:.2f} fps, {full:.1f}s; processing {start:.1f}..{start+dur:.1f}s')
# ---------- 1. words ----------
wf = a.words or os.path.join(work, 'words.json')
if not os.path.exists(wf):
    from faster_whisper import WhisperModel
    wav = os.path.join(work, 'audio16k.wav'); sh(['ffmpeg', '-y', '-v', 'error', '-i', a.inp, '-vn', '-ac', '1', '-ar', '16000', '-f', 'wav', wav])
    au = np.frombuffer(sh_raw := subprocess.check_output(['ffmpeg', '-v', 'error', '-i', wav, '-f', 's16le', '-ac', '1', '-ar', '16000', '-']), np.int16).astype(np.float32)/32768
    m = WhisperModel('base.en', device='cpu', compute_type='int8'); segs, _ = m.transcribe(au, word_timestamps=True, language='en')
    json.dump([dict(word=w.word.strip(), start=round(w.start, 2), end=round(w.end, 2)) for s in segs for w in s.words], open(wf, 'w'))
fixes = {k.strip().lower(): v.strip() for k, v in (p.split('=', 1) for p in a.fix.split(',') if '=' in p)}
words = json.load(open(wf))
def _norm(x): return re.sub(r'[^\w]', '', x).lower()
for k, v in fixes.items():   # single words or multi-word phrases ("Vijay Nagar=Vijayanagara")
    key = [_norm(p) for p in k.split()]; i = 0
    while i <= len(words)-len(key):
        if [_norm(w['word']) for w in words[i:i+len(key)]] == key:
            punct = re.sub(r'[\w\s]', '', words[i+len(key)-1]['word']); words[i]['word'] = v+punct; words[i]['end'] = words[i+len(key)-1]['end']; del words[i+1:i+len(key)]
        i += 1
i = 0
while i < len(words)-1:    # speech recognisers sometimes split '1,100' into '1' ',100'
    if re.fullmatch(r'\d+', words[i]['word'].strip(' ,.')) and re.match(r'^,\d{3}', words[i+1]['word'].strip()):
        words[i]['word'] = words[i]['word'].strip()+words[i+1]['word'].strip(); words[i]['end'] = words[i+1]['end']; del words[i+1]
    else: i += 1
proper = None
if a.script and os.path.exists(a.script):
    import scriptfix as SX
    _sw = SX.script_words(a.script); words, nfix = SX.correct(words, _sw); proper = SX.proper_words(_sw); print(f'script: {nfix} misheard words corrected from {a.script}')
words = [w for w in words if start-1 <= w['start'] <= start+dur+1]
# ---------- 1b. subtitles ----------
subs = None; srt_path = os.path.splitext(a.out)[0]+'.srt'
if a.subtitles != 'off' or a.srt_only:
    chunks = SB.chunk([w for w in words if start <= w['start'] <= start+dur]); SB.write_srt(chunks, srt_path, start); print(f'subtitles: {len(chunks)} captions -> {srt_path}')
    already = False
    if a.subtitles == 'auto':
        tm = [(w['start']+w['end'])/2 for w in words if start <= w['start'] <= start+dur][::max(1, len(words)//25)][:25]; already = SB.has_burned_captions(cap, W, H, tm)
        print('  burned-in captions already present: skipping burn-in' if already else '  no burned-in captions detected: burning in')
    if not a.srt_only and not already: subs = SB.make_subs(a.subtitle_style, chunks, [w for w in words if start <= w['start'] <= start+dur], W, H, a.sub_font)
# ---------- 1c. scene cuts (image changes) ----------
cf = os.path.join(work, 'cuts.json'); plan_scenes = None
if a.plan:
    plan = json.load(open(a.plan)); pclips = plan['clips']; plan_scenes = {c_['scene_id']: (c_['start_seconds'], c_['start_seconds']+c_['duration_seconds']) for c_ in pclips}
    if abs(plan['total_duration_seconds']-full) > 3.0: sys.exit(f"plan length {plan['total_duration_seconds']:.1f}s does not match the video ({full:.1f}s); this is not the plan of this video.")
    if abs(plan['total_duration_seconds']-full) > 1.0: print(f"warning: plan length {plan['total_duration_seconds']:.1f}s vs video {full:.1f}s")
    cuts = sorted(c_['start_seconds'] for c_ in pclips[1:]); print(f'using the V2 plan: {len(pclips)} scenes')
elif os.path.exists(cf) and not a.start and not a.duration: cuts = json.load(open(cf))
else:
    r = subprocess.run(['ffmpeg', '-v', 'info', '-ss', str(start), '-t', str(dur), '-i', a.inp, '-vf', "scale=320:-2,select='gt(scene,0.30)',metadata=print:file=-", '-an', '-f', 'null', '-'], capture_output=True, text=True)
    cuts = [float(m)+start for m in re.findall(r'pts_time:([\d.]+)', r.stdout+r.stderr)]; (json.dump(cuts, open(cf, 'w')) if not a.start and not a.duration else None)   # only cache cuts from a full-video run
print(f'scenes: {len(cuts)+1} (image changes: {len(cuts)})' + (' [from the plan]' if plan_scenes else ' [detected]'))
# ---------- 1d. annotations (editorials / arrows / pop-ups decided by the image review) ----------
file_ev = []; ann_over = []; ann_skipped = []; ann_approx = []; emode = 'auto'; face_scenes = []   # face_scenes: (t0, t1, [face boxes]) for scenes whose faces the review listed
if a.annotations:
    ann = AN.load(a.annotations); emode = a.editorials or 'from-file'      # default: every editorial comes from the review (annotations.json); the narration analysis below is only used with --editorials auto|merge; scn_all = EV.scene_bounds(cuts, start, start+dur)
    if plan_scenes and ann.get('scene_count') not in (None, len(plan_scenes)):
        sys.exit(f"annotations expect {ann['scene_count']} scenes but the plan has {len(plan_scenes)}.")
    if not plan_scenes and ann.get('scene_count') is not None and not a.start and not a.scene_offset and ann['scene_count'] != len(scn_all):
        sys.exit(f"annotations expect {ann['scene_count']} scenes but the video has {len(scn_all)} (image changes detected: {len(cuts)}). Fix scene_count or the cuts before polishing.")
    for sid, ent in sorted(ann['scenes'].items()):
        faces_ = ent.get('faces')
        if plan_scenes:
            if sid not in plan_scenes: ann_skipped.append((sid, 'scene', '', 'scene id is not in the plan')); continue
            q0, q1 = plan_scenes[sid]
            if q1 <= start or q0 >= start+dur: continue
            q0 = max(q0, start); q1 = min(q1, start+dur)
        else:
            k = int(sid.split('_')[1])-1-a.scene_offset
            if not 0 <= k < len(scn_all): continue
            q0, q1 = scn_all[k]
        if faces_ is not None: face_scenes.append((q0, q1, faces_))
        for it in ent.get('items', []):
            m_ = AN.find_phrase(words, it['phrase'], q0, q1)
            if not m_ and it['type'] == 'editorial': m_ = (q0+0.1, q0+0.9); ann_approx.append((sid, it['phrase']))      # words not matched: still shown, at the start of its scene
            if not m_: ann_skipped.append((sid, it['type'], it['phrase'], 'phrase not heard in this scene')); continue
            if it['type'] == 'editorial':      # older files: editorials are normally added automatically by polish
                if emode == 'phrases' and (len(AN.toks(it['text'])) < 2 or it.get('kind') in ('number', 'place', 'name', 'list')): continue      # one words and things polish finds itself
                if emode != 'auto': file_ev.append(dict(kind=it.get('kind', 'key'), text=it['text'], t0=m_[0], t1=m_[1], score=11, zone=it.get('zone'), sid=sid))
            else: ann_over.append(dict(it, t0=m_[0], t1=m_[1], q0=q0, q1=q1, sid=sid))
    print(f'annotations: {len(file_ev)} editorials, {len(ann_over)} arrows/pop-ups resolved; {len(ann_skipped)} items skipped (phrase not heard)')
    for x_ in ann_skipped[:20]: print('  SKIPPED', *x_)
    for x_ in ann_approx: print('  TIMING APPROXIMATE (words not matched; shown at scene start)', *x_)
# ---------- 2. events + safe placement ----------
ef = os.path.join(work, 'events.json'); placed = []; skipped = []; EDSTYLE = a.editorial_style
def mk_editorial(rec, i=0, wrap=None):
    return HW.Editorial(rec['text'], rec.get('style', 'v1'), rec['font_px'], rec['max_w'], tuple(rec['ink']), tuple(rec['under']), rec['angle'], seed=rec.get('seed', i), font_path=a.font, wrap=rec.get('wrap', False) if wrap is None else wrap)
if a.events: placed = json.load(open(a.events))['placed']
elif not a.no_editorial:
    extra = [l.strip() for l in open(a.places, encoding='utf8')] if a.places else []; exl = [x.strip() for x in a.exclude.split(',') if x.strip()]
    def keep(e):      # a place/name must be a real proper noun: seen capitalised mid-sentence in the script (when we have it), and never a lone generic word like 'Sea' or 'River'
        if e['kind'] not in ('place', 'key'): return True
        ws = [EV.plain(x) for x in re.split(r"[\s]+", re.sub(r"'s", '', e['text'])) if EV.plain(x)]
        if len(ws) == 1 and (ws[0] in EV.FEATURE or ws[0] in EV.AFTER or ws[0].endswith(('ian', 'ean', 'ese', 'ish', 'ans'))): return False      # lone generic word or a demonym (Chilean, British)
        return proper is None or all(x in proper or x in ('and', 'or', 'of', 'the', 'de', 'del', 'la', 'los', 'las') for x in ws)
    evs = [e for e in EV.merge_dates(words, EV.extract(words, extra, exl, a.min_gap)) if start <= e['t0'] <= start+dur and keep(e)]
    for e in evs: e['score'] = 10 if e['kind'] == 'number' else 8
    if not a.no_lists:
        coord = [c for c in EV.extract_coordinated(words, EV.merge_dates(words, EV.extract(words, extra, exl, 0.0, dedupe=False))+EV.extract_keys(words, extra, exl), exl) if start <= c['t0'] <= start+dur and keep(c)]
        hit = lambda c: any(c['t0'] < k['t1']+0.3 and c['t1'] > k['t0']-0.3 for k in coord)       # an and/or list item replaces whatever else landed on the same words
        evs = [e for e in evs if not hit(e)]
        lst = [l for l in (EV.extract_lists(words, exl)+EV.extract_name_groups(words, extra, exl) if a.generic_lists else []) if start <= l['t0'] <= start+dur and not hit(l) and not any(abs(l['t0']-e['t0']) < 0.5 for e in evs)]
        evs = sorted(evs+lst+coord, key=lambda e: e['t0']); print(f'list items: {len(lst)+len(coord)} ({len(coord)} from and/or lists)')
    kwl = [l.strip() for l in open(a.keywords, encoding='utf8') if l.strip()] if a.keywords else []
    pool = [] if a.no_key else [k for k in EV.extract_keys(words, extra, exl, kwl) if keep(k) and (' ' in k['text'] or k['text'].isupper() or a.loose_keys)]    # names of 2+ words and acronyms; one capitalised word alone is too often a demonym or a heading
    for c in pool: c['score'] = 6
    if not a.no_key and a.loose_keys: pool += [c for c in EV.extract_important(words, extra, exl) if start <= c['t0'] <= start+dur]      # filler words: only with --loose-keys
    if not a.no_lists: pool = [c for c in pool if not hit(c)]
    if not a.no_key:      # people, organisations and named things of 2+ words always get a callout; a place already inside such a name gives way to it
        taken = lambda c: any(c['t0'] < e['t1']+0.05 and c['t1'] > e['t0']-0.05 and e['kind'] == 'number' for e in evs)
        nm = [c for c in pool if ' ' in c['text'] and not c['text'].isupper() and start <= c['t0'] <= start+dur and not taken(c) and not (not a.no_lists and hit(c))]
        for c in nm: evs = [e for e in evs if not (e['kind'] == 'place' and e['t0'] >= c['t0']-0.05 and e['t1'] <= c['t1']+0.05)]; c['score'] = 8
        evs = sorted(evs+nm, key=lambda e: e['t0']); print(f'names: {len(nm)}')
    if not a.no_key and not a.no_questions:      # every question the narration asks is shown while it is asked
        qs = [q for q in EV.extract_questions(words) if start <= q['t0'] <= start+dur]
        evs = sorted([e for e in evs if not (e['kind'] != 'number' and any(q['t0']-0.05 <= e['t0'] and e['t1'] <= q['t1']+0.05 for q in qs))]+qs, key=lambda e: e['t0']); print(f'questions: {len(qs)}')
    EV.punctuate(evs, words); EV.punctuate(pool, words)
    if a.annotations and emode != 'auto':
        near = lambda c: any(abs(c['t0']-f['t0']) < 1.2 or c['text'].lower() == f['text'].lower().rstrip('?!.') for f in file_ev)
        if emode == 'from-file': evs = []; pool = []
        else: evs = [e for e in evs if not near(e)]; pool = [c for c in pool if not near(c)]
        evs = file_ev+evs
    scenes = EV.scene_bounds(cuts, start, start+dur); cut_arr = np.array(sorted(cuts)); fpx0 = H*a.font_frac; used = []
    def try_place(e):
        """place one editorial inside its own scene (never crossing an image change). It is never skipped: the box shrinks, then may share space with other
        callouts, and only a face is protected. Returns a record."""
        k = int(np.searchsorted(cut_arr, e['t0']+0.05)); scene_end = float(cut_arr[k]) if k < len(cut_arr) else start+dur
        scene_start = float(cut_arr[k-1]) if k > 0 else start
        scene_end = min(scene_end, start+dur); t0 = max(start, e['t0']-0.03); t1 = min(scene_end-0.03, max(e['t1']+1.4, t0+2.2), t0+4.0) if 'show_until' not in e else min(scene_end-0.03, max(e['show_until'], t0+0.8))
        if t1-t0 < 0.4: t0 = max(scene_start, t1-0.4)            # spoken in the last instants of a scene: shown for what is left of it (written fast), never carried onto the next image
        t1 = max(t1, t0+0.15)
        frames = []
        for tt in np.linspace(t0, max(t0, t1-0.05), 4):
            cap.set(cv2.CAP_PROP_POS_MSEC, tt*1000); ok, fr = cap.read()
            if ok: frames.append(fr)
        if not frames: cap.set(cv2.CAP_PROP_POS_MSEC, t0*1000); ok, fr = cap.read(); frames = [fr] if ok else [np.zeros((H, W, 3), np.uint8)]
        fs = next((f_ for (q0_, q1_, f_) in face_scenes if q0_-0.05 <= e['t0'] < q1_), None)
        if fs is None and emode == 'from-file' and a.annotations: fs = []        # reviewed scene without a faces entry: no faces to protect
        mask = LY.window_mask(frames, faces_only=True, boxes=fs) if fs is not None else LY.window_mask(frames)
        avoid_all = [bx for (u0, u1, bx, _r) in used if u0 < t1 and u1 > t0+0.2]
        pos = None; ed = None
        for av in (avoid_all, []):          # first keep clear of other callouts on screen, then (last resort) share space with them
            for tol in (0.0, 0.012, 0.03, 0.08, 0.2):
                for sc, wrap in ((1.0, False), (0.86, False), (0.86, True), (0.74, False), (0.74, True), (0.63, True), (0.54, True), (0.46, True), (0.38, True)):
                    if wrap and ' ' not in e['text'].strip(): continue
                    ed = mk_editorial(dict(text=e['text'], style=EDSTYLE, font_px=fpx0*sc, max_w=int(W*0.62), ink=(255, 255, 255), under=(255, 179, 71), angle=0.0, seed=0), wrap=wrap)
                    bw, bh = ed.box; pos = LY.place(mask, bw*1.12, bh*1.12, W, H, avoid=av, max_overlap=tol, prefer=AN.ZONES.get(e.get('zone'), (0.5, 0.18)))
                    if pos: break
                if pos: break
            if pos: break
        if not pos:                          # nothing fits without touching a face: put it at the preferred anchor anyway
            sc, wrap = 0.38, (' ' in e['text'].strip()); ed = mk_editorial(dict(text=e['text'], style=EDSTYLE, font_px=fpx0*sc, max_w=int(W*0.62), ink=(255, 255, 255), under=(255, 179, 71), angle=0.0, seed=0), wrap=wrap)
            bw, bh = ed.box; zx, zy = AN.ZONES.get(e.get('zone'), (0.5, 0.18)); pos = (int(min(max(W*0.03, zx*W-bw/2), W-bw-W*0.03)), int(min(max(H*0.03, zy*H-bh/2), H*0.77-bh)), 1.0)
        x, y, ov = pos
        lum = float(np.mean([cv2.cvtColor(f[y:y+bh, x:x+bw], cv2.COLOR_BGR2GRAY).mean() for f in frames if f[y:y+bh, x:x+bw].size] or [128]))/255
        dark_bg = lum < 0.45; ink = (255, 244, 220) if dark_bg else (42, 26, 16); under = (255, 179, 71) if dark_bg else (200, 64, 42)
        ang = random.Random(hash(e['text']) & 0xffff).uniform(-2.2, 2.2) if EDSTYLE != 'v4' else random.Random(hash(e['text']) & 0xffff).uniform(-1.2, 1.2)
        rec = dict(kind=e['kind'], text=e['text'].upper(), style=EDSTYLE, t0=round(t0, 2), t1=round(t1, 2), x=x, y=y, w=bw, h=bh, font_px=round(fpx0*sc, 1), wrap=bool(wrap), max_w=int(W*0.62), ink=ink, under=under, angle=round(ang, 2), overlap=round(ov, 4), seed=len(placed), list=bool(e.get('list')))
        for k_, (u0, u1, bx, r_) in enumerate(used):          # an earlier callout still fading out when this one starts: end it now
            if u0 < t0 < u1 and u1-t0 <= 0.4 and t0-u0 >= 0.5: used[k_] = (u0, t0, bx, r_); r_['t1'] = round(t0, 2)
        used.append((t0, t1, (x, y, x+int(bw*1.12), y+int(bh*1.12)), rec)); return rec
    for e in evs:
        r = try_place(e)
        if r: placed.append(r)
        else: skipped.append(dict(e, reason='no safe space (faces/diagram/caption) or too close to an image change'))
    # coverage: no run of `--scene-every` consecutive scenes may be without an editorial
    gap = int(a.scene_every.split(',')[0]); tries = 0
    while not a.no_key and emode != 'from-file' and tries < 6:
        tries += 1; need = EV.uncovered_runs(scenes, [p['t0'] for p in placed], gap)
        if not need: break
        progressed = False
        for k in need:
            s0, s1 = scenes[k]
            for kk in (k, k-1, k-2):          # the scene that closed the run first, then the ones before it
                if kk < 0: continue
                q0, q1 = scenes[kk]; cands = sorted([c for c in pool if q0 <= c['t0'] < q1-0.9 and c.get('score', 0) >= 3 and not any(abs(c['t0']-p['t0']) < 1.2 and c['text'].upper() == p['text'] for p in placed)], key=lambda c: -c.get('score', 0))
                done = False
                for c in cands[:6]:
                    r = try_place(c)
                    if r: placed.append(r); done = progressed = True; break
                if done: break
        if not progressed: break
    placed.sort(key=lambda r: r['t0']); left = EV.uncovered_runs(scenes, [p['t0'] for p in placed], gap)
    json.dump(dict(placed=placed, skipped=skipped), open(ef, 'w'), indent=1)
    print(f'scenes: {len(scenes)}; editorials placed: {len(placed)} (style {EDSTYLE}); skipped: {len(skipped)}; runs of {gap}+ scenes still without one: {len(left)}  -> {ef}')
    for p in placed[:80]: print(f"  {p['t0']:7.1f}s  {p['kind']:6s} {p['text']}")
    for s_ in skipped[:40]: print(f"  SKIPPED {s_['t0']:.1f}s {s_['text']}: {s_['reason']}")
# ---------- 2b. arrows and pop-up zooms from the annotations ----------
overlays = []
if a.events and os.path.exists(a.events): overlays = json.load(open(a.events)).get('overlays', [])
elif ann_over:
    def active_boxes(t0_, t1_):
        return [(p['x'], p['y'], p['x']+int(p['w']*1.12), p['y']+int(p['h']*1.12)) for p in placed if p['t0'] < t1_ and p['t1'] > t0_]+[tuple(o['bbox']) for o in overlays if o['t0'] < t1_ and o['t1'] > t0_]
    for o in sorted(ann_over, key=lambda o: o['t0']):
        t0 = max(start, o['t0']-0.05); t1 = min(o['q1']-0.1, t0+a.overlay_secs)
        if t1-t0 < 0.8: ann_skipped.append((o['sid'], o['type'], o['phrase'], 'too close to the next image change')); continue
        frames = []
        for tt in np.linspace(t0, max(t0, t1-0.05), 4):
            cap.set(cv2.CAP_PROP_POS_MSEC, tt*1000); ok, fr = cap.read()
            if ok: frames.append(fr)
        if not frames: continue
        mask = LY.window_mask(frames); avoid = active_boxes(t0, t1)
        if o['type'] == 'arrow':
            tip = (o['target'][0]*W, o['target'][1]*H); length = H*0.22; ch_ = OV.choose_direction(mask, tip, length, W, H, avoid, prefer=o.get('from'))
            if not ch_: ann_skipped.append((o['sid'], 'arrow', o['phrase'], 'no clear side for the arrow')); continue
            ar = OV.Arrow(tip, ch_[1], length, H, seed=len(overlays)); overlays.append(dict(kind='arrow', text=o['phrase'].upper(), sid=o['sid'], t0=round(t0, 2), t1=round(t1, 2), tip=[round(tip[0], 1), round(tip[1], 1)], dir=ch_[0], length=round(length, 1), seed=len(overlays), bbox=[ar.x0, ar.y0, ar.x0+ar.w, ar.y0+ar.h]))
        else:
            rg = o['region']; bx = [int(rg[0]*W), int(rg[1]*H), max(8, int((rg[2]-rg[0])*W)), max(8, int((rg[3]-rg[1])*H))]
            if min(H*0.34/bx[3], W*0.40/bx[2]) < 1.3: ann_skipped.append((o['sid'], 'popup', o['phrase'], 'region is already large on screen')); continue
            src_t = round(t0+0.3, 2); cap.set(cv2.CAP_PROP_POS_MSEC, src_t*1000); ok, fr0 = cap.read()
            if not ok: continue
            pos = None
            for fh in (0.34, 0.28, 0.22):          # a smaller card when the picture is crowded
                if min(H*fh/bx[3], W*fh*1.18/bx[2]) < 1.3: break
                card = OV.ZoomCard(fr0, tuple(bx), max_h_frac=fh, max_w_frac=fh*1.18); cw_, ch2 = card.box
                for tol in (0.012, 0.03, 0.06, 0.12):
                    pos = LY.place(mask, cw_*1.12, ch2*1.12, W, H, avoid=avoid, max_overlap=tol)
                    if pos: break
                if pos: break
            if not pos: ann_skipped.append((o['sid'], 'popup', o['phrase'], 'no safe space')); continue
            overlays.append(dict(kind='popup', text=o['phrase'].upper(), sid=o['sid'], t0=round(t0, 2), t1=round(t1, 2), src_t=src_t, box=bx, frac=fh, cx=int(pos[0]-(card.w-cw_)//2), cy=int(pos[1]-(card.h-ch2)//2), angle=round(random.Random(hash(o['phrase']) & 0xffff).uniform(-3, 3), 2), bbox=[pos[0], pos[1], pos[0]+int(cw_*1.12), pos[1]+int(ch2*1.12)]))
    print(f"overlays: {sum(o['kind'] == 'arrow' for o in overlays)} arrows, {sum(o['kind'] == 'popup' for o in overlays)} pop-up zooms; skipped annotation items: {len(ann_skipped)}")
    for o in overlays: print(f"  {o['t0']:7.1f}s  {o['kind']:5s} {o['sid']} {o['text']}")
    for x_ in ann_skipped[-20:]: print('  SKIPPED', *x_)
    d_ = json.load(open(ef)) if os.path.exists(ef) else dict(placed=placed, skipped=skipped)
    d_['overlays'] = overlays; json.dump(d_, open(ef, 'w'), indent=1)
if a.analyze_only: sys.exit()
# ---------- 3. sfx ----------
audio_in = a.inp; mixwav = None
if not a.no_sfx:
    evs_sfx = SF.plan([dict(p) for p in placed+overlays], cuts, start+dur, clicks=not a.no_clicks, click_every=tuple(int(x) for x in a.click_every.split(',')[:1]+a.click_every.split(',')[-1:])); evs_sfx = [(t-start, k) for t, k in evs_sfx if start <= t <= start+dur]
    mixwav = os.path.join(work, 'sfx.wav'); SF.build(evs_sfx, dur, mixwav, a.sfx_dir)
    from collections import Counter; print('sfx:', len(evs_sfx), 'events', dict(Counter(k for _, k in evs_sfx)), f'(mouse click every {a.click_every} image changes, of {len(cuts)})')
# ---------- 4. render ----------
objs = [(mk_editorial(p, i), p) for i, p in enumerate(placed)]
ovs = []
for o in overlays:
    if o['kind'] == 'arrow': ovs.append((OV.Arrow(tuple(o['tip']), OV.DIRS[o['dir']], o['length'], H, seed=o.get('seed', 0)), o, None, None))
    else:
        cap.set(cv2.CAP_PROP_POS_MSEC, o['src_t']*1000); ok, fr0 = cap.read()
        if ok: c_ = OV.ZoomCard(fr0, tuple(o['box']), max_h_frac=o.get('frac', 0.34), max_w_frac=o.get('frac', 0.34)*1.18, angle=o.get('angle', 2.5)); ovs.append((c_, o, o['cx'], o['cy']))
def blit(fr, rgb, al, x, y):
    h_, w_ = al.shape; x0 = max(0, x); y0 = max(0, y); x1 = min(W, x+w_); y1 = min(H, y+h_)
    if x1 <= x0 or y1 <= y0: return
    ar = al[y0-y:y1-y, x0-x:x1-x][..., None]; rr = rgb[y0-y:y1-y, x0-x:x1-x]; reg = fr[y0:y1, x0:x1].astype(np.float32)/255.0
    fr[y0:y1, x0:x1] = np.clip((rr+reg*(1-ar))*255, 0, 255).astype(np.uint8)
cmd = ['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}', '-r', f'{fps}', '-i', '-']
gp = os.path.join(work, 'gradient.png'); fg = None
if not a.no_grade:
    P = GR.PRESETS[a.preset]; GR.gradient_png(gp, W, H, *P['grad'], angle=P['angle']); cmd += ['-loop', '1', '-framerate', f'{fps}', '-i', gp]; fg = GR.filter_graph(a.preset, a.strength)
cmd += ['-ss', str(start), '-t', str(dur), '-i', a.inp]; ai = 2 if fg else 1
if mixwav: cmd += ['-i', mixwav]
if mixwav: cmd += ['-filter_complex', (fg+';' if fg else '[0:v]format=yuv420p[v];')+f"[{ai}:a]aresample=44100,aformat=channel_layouts=stereo[o];[{ai+1}:a]aformat=channel_layouts=stereo[s];[o][s]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.97[a]"]
elif fg: cmd += ['-filter_complex', fg+f";[{ai}:a]anull[a]"]
else: cmd += ['-filter_complex', f"[0:v]format=yuv420p[v];[{ai}:a]anull[a]"]
vmap = '[v]'
mbps = a.max_mbps or max(2.0, 8.0*W*H/(1920*1080))
if a.target_mbps: tm = a.target_mbps*W*H/(1920*1080); rate = ['-b:v', f'{tm:.2f}M', '-minrate', f'{tm*0.85:.2f}M', '-maxrate', f'{tm*1.2:.2f}M', '-bufsize', f'{tm*2.4:.2f}M']
else: rate = ['-crf', str(a.crf), '-maxrate', f'{mbps:.1f}M', '-bufsize', f'{mbps*2:.1f}M']
cmd += ['-map', vmap, '-map', '[a]', '-c:v', 'libx264']+rate+[ '-preset', 'medium', '-movflags', '+faststart', '-c:a', 'aac', '-b:a', '192k', '-shortest', a.out]
grain_tex = None
if a.grain > 0:
    rg = np.random.RandomState(7); grain_tex = []
    for _ in range(4):
        n_ = rg.randn(H, W).astype(np.float32); n_ = cv2.GaussianBlur(n_, (0, 0), 0.9); n_ = n_/n_.std()
        grain_tex.append((n_*(3.2*a.grain))[..., None])   # +-~3 levels at grain 1.0, soft (low spatial frequency => cheap to encode)
grain_every = max(1, int(round(fps/8)))
pr = subprocess.Popen(cmd, stdin=subprocess.PIPE); cap.set(cv2.CAP_PROP_POS_MSEC, start*1000); n = int(dur*fps); t_wall = time.time()
for i in range(n):
    ok, fr = cap.read()
    if not ok: break
    t = start+i/fps
    if subs: subs.apply(fr, t)
    for ed, p in objs:
        if p['t0'] <= t < p['t1']:
            d_ = p['t1']-p['t0']; k_ = max(1.0, 1.5/d_)      # a short window (spoken near a cut): the write-on is played faster so it is complete before the cut
            rgb, al = ed.render((t-p['t0'])*k_, d_*k_); x = p['x']-int((ed.w-p['w'])/2); y = p['y']-int((ed.h-p['h'])/2)
            x0 = max(0, x); y0 = max(0, y); x1 = min(W, x+ed.w); y1 = min(H, y+ed.h)
            if x1 <= x0 or y1 <= y0: continue
            ar = al[y0-y:y1-y, x0-x:x1-x][..., None]; rr = rgb[y0-y:y1-y, x0-x:x1-x]
            reg = fr[y0:y1, x0:x1].astype(np.float32)/255.0; fr[y0:y1, x0:x1] = np.clip((rr+reg*(1-ar))*255, 0, 255).astype(np.uint8)
    for ov_, o, cx_, cy_ in ovs:
        if o['t0'] <= t < o['t1']:
            rgb, al = ov_.render(t-o['t0'], o['t1']-o['t0']); blit(fr, rgb, al, ov_.x0 if cx_ is None else cx_, ov_.y0 if cy_ is None else cy_)
    if grain_tex is not None: fr = np.clip(fr.astype(np.float32)+grain_tex[(i//grain_every) % 4], 0, 255).astype(np.uint8)
    pr.stdin.write(fr.tobytes())
    if i % 600 == 0 and i: print(f'  {i}/{n} frames ({time.time()-t_wall:.0f}s)', flush=True)
pr.stdin.close(); pr.wait(); print('wrote', a.out)
