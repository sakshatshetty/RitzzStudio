#!/usr/bin/env python3
"""Analyse an MP4, add handwritten editorials (numbers and places only) placed away from faces/diagrams/captions,
add sound effects where needed, and apply a colour grade with a gradient overlay.

usage: python polish.py in.mp4 out.mp4 [--preset warm_cinematic] [--places extra_places.txt] [--exclude "Rama Raya,Sadasiva"] [--sfx-dir DIR]
       [--no-editorial] [--no-sfx] [--no-grade] [--analyze-only] [--start S --duration D] [--words words.json] [--strength 1.0] [--font path.ttf] [--workdir DIR]"""
import argparse, json, os, sys, subprocess, re, random, time
import numpy as np, cv2
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import events as EV, layout as LY, handwriting as HW, sfx as SF, grade as GR, subtitles as SB
ap = argparse.ArgumentParser(); ap.add_argument('inp'); ap.add_argument('out'); ap.add_argument('--preset', default='warm_cinematic', choices=list(GR.PRESETS))
ap.add_argument('--places'); ap.add_argument('--exclude', default=''); ap.add_argument('--sfx-dir'); ap.add_argument('--no-editorial', action='store_true'); ap.add_argument('--no-sfx', action='store_true')
ap.add_argument('--no-grade', action='store_true'); ap.add_argument('--analyze-only', action='store_true'); ap.add_argument('--start', type=float, default=0); ap.add_argument('--duration', type=float)
ap.add_argument('--words'); ap.add_argument('--strength', type=float, default=1.0); ap.add_argument('--font'); ap.add_argument('--workdir'); ap.add_argument('--min-gap', type=float, default=3.5)
ap.add_argument('--font-frac', type=float, default=0.11, help='editorial font height as a fraction of video height'); ap.add_argument('--key-gap', type=float, default=8.0, help='min seconds between an other-information editorial and any other editorial'); ap.add_argument('--no-key', action='store_true', help='numbers and places only'); ap.add_argument('--keywords', help='file with extra key phrases (one per line) that deserve a callout'); ap.add_argument('--no-clicks', action='store_true', help='no click sound on image changes'); ap.add_argument('--click-prob', type=float, default=0.3, help='chance that an image change gets a click (random subset)'); ap.add_argument('--grain', type=float, default=0.5, help='film grain amount 0..1 (0 = off)'); ap.add_argument('--crf', type=int, default=20); ap.add_argument('--max-mbps', type=float, help='video bitrate ceiling (default scales with resolution: 8 Mbps at 1080p)'); ap.add_argument('--subtitles', default='off', choices=['off', 'auto', 'on'], help='burn in English subtitles (auto = skip if captions are already burned in)'); ap.add_argument('--sub-font'); ap.add_argument('--srt-only', action='store_true', help='write the .srt but do not burn subtitles'); ap.add_argument('--fix', default='', help='misheard words: "Humpy=Hampi,Talikot=Talikota"'); ap.add_argument('--events', help='use/edit an existing events.json (skip detection and placement)')
ap.add_argument('--click-every', default='3,4', help='mouse click on every Nth image change, N random in this range'); ap.add_argument('--scene-every', default='3,4', help='add an editorial when this many consecutive scenes have none (random in range)'); ap.add_argument('--no-lists', action='store_true', help='do not add one editorial per list item')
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
words = [w for w in words if start-1 <= w['start'] <= start+dur+1]
# ---------- 1b. subtitles ----------
subs = None; srt_path = os.path.splitext(a.out)[0]+'.srt'
if a.subtitles != 'off' or a.srt_only:
    chunks = SB.chunk([w for w in words if start <= w['start'] <= start+dur]); SB.write_srt(chunks, srt_path, start); print(f'subtitles: {len(chunks)} captions -> {srt_path}')
    already = False
    if a.subtitles == 'auto':
        tm = [(w['start']+w['end'])/2 for w in words if start <= w['start'] <= start+dur][::max(1, len(words)//25)][:25]; already = SB.has_burned_captions(cap, W, H, tm)
        print('  burned-in captions already present: skipping burn-in' if already else '  no burned-in captions detected: burning in')
    if not a.srt_only and not already: subs = SB.Subs(chunks, W, H, a.sub_font)
# ---------- 1c. scene cuts (image changes) ----------
cf = os.path.join(work, 'cuts.json')
if os.path.exists(cf) and not a.start and not a.duration: cuts = json.load(open(cf))
else:
    r = subprocess.run(['ffmpeg', '-v', 'info', '-ss', str(start), '-t', str(dur), '-i', a.inp, '-vf', "scale=320:-2,select='gt(scene,0.30)',metadata=print:file=-", '-an', '-f', 'null', '-'], capture_output=True, text=True)
    cuts = [float(m)+start for m in re.findall(r'pts_time:([\d.]+)', r.stdout+r.stderr)]; json.dump(cuts, open(cf, 'w'))
print(f'scenes: {len(cuts)+1} (image changes: {len(cuts)})')
# ---------- 2. events + safe placement ----------
ef = os.path.join(work, 'events.json'); placed = []; skipped = []
if a.events: placed = json.load(open(a.events))['placed']
elif not a.no_editorial:
    extra = [l.strip() for l in open(a.places, encoding='utf8')] if a.places else []
    evs = [e for e in EV.extract(words, extra, [x.strip() for x in a.exclude.split(',') if x.strip()], a.min_gap)]
    exl = [x.strip() for x in a.exclude.split(',') if x.strip()]
    if not a.no_lists:
        lst = EV.extract_lists(words, exl); lst = [l for l in lst if start <= l['t0'] <= start+dur and not any(abs(l['t0']-e['t0']) < 0.6 for e in evs)]
        evs = sorted(evs+lst, key=lambda e: e['t0']); print(f'list items added: {len(lst)}')
    if not a.no_key:
        kwl = [l.strip() for l in open(a.keywords, encoding='utf8') if l.strip()] if a.keywords else []
        cands = EV.extract_keys(words, extra, exl, kwl)
        for c in cands: c['score'] = 3
        cands += EV.extract_important(words, extra, exl)
        ev_n = tuple(int(x) for x in a.scene_every.split(',')); ev_n = (ev_n[0], ev_n[-1])
        evs, added = EV.scene_fill(evs, [c for c in cands if start <= c['t0'] <= start+dur], cuts, start, start+dur, ev_n); print(f'scene-fill callouts added: {added} (one per every {ev_n[0]}-{ev_n[1]} scenes without an editorial)')
    font = HW.find_font(a.font); fpx = H*a.font_frac; used = []   # (t0,t1,box)
    for e in evs:
        t0 = max(start, e['t0']-0.1); t1 = min(start+dur, max(e['t1']+1.5, t0+2.0), t0+(3.0 if e.get('list') else 4.2))
        if t1-t0 < 1.0: continue
        frames = []
        for tt in np.linspace(t0, t1, 6):
            cap.set(cv2.CAP_PROP_POS_MSEC, tt*1000); ok, fr = cap.read()
            if ok: frames.append(fr)
        if not frames: continue
        mask = LY.window_mask(frames); done = None
        for sc in (1.0, 0.88, 0.76):
            bw, bh = LY.text_box_size(e['text'], fpx*sc, font)
            avoid = [b for (u0, u1, b) in used if u0 < t1 and u1 > t0]
            pos = LY.place(mask, bw*1.12, bh*1.12, W, H, avoid=avoid, max_overlap=0.012)
            if pos: done = (sc, bw, bh, pos); break
        if not done: skipped.append(dict(e, reason='no safe space (faces/diagram/caption)')); continue
        sc, bw, bh, (x, y, ov) = done
        lum = float(np.mean([cv2.cvtColor(f[y:y+bh, x:x+bw], cv2.COLOR_BGR2GRAY).mean() for f in frames if f[y:y+bh, x:x+bw].size]))/255
        dark_bg = lum < 0.45; ink = (255, 244, 220) if dark_bg else (42, 26, 16); under = (255, 179, 71) if dark_bg else (200, 64, 42)
        ang = random.Random(hash(e['text']) & 0xffff).uniform(-2.2, 2.2)
        rec = dict(kind=e['kind'], text=e['text'], t0=round(t0, 2), t1=round(t1, 2), x=x, y=y, w=bw, h=bh, font_px=round(fpx*sc, 1), ink=ink, under=under, angle=round(ang, 2), overlap=round(ov, 4))
        placed.append(rec); used.append((t0, t1, (x, y, x+int(bw*1.12), y+int(bh*1.12))))
    json.dump(dict(placed=placed, skipped=skipped), open(ef, 'w'), indent=1)
    print(f'editorials placed: {len(placed)}  skipped: {len(skipped)}  -> {ef}')
    for p in placed[:60]: print(f"  {p['t0']:7.1f}s  {p['kind']:6s} {p['text']}")
    for s in skipped: print(f"  SKIPPED {s['t0']:.1f}s {s['text']}: {s['reason']}")
if a.analyze_only: sys.exit()
# ---------- 3. sfx ----------
audio_in = a.inp; mixwav = None
if not a.no_sfx:
    evs_sfx = SF.plan([dict(p) for p in placed], cuts, start+dur, clicks=not a.no_clicks, click_every=tuple(int(x) for x in a.click_every.split(',')[:1]+a.click_every.split(',')[-1:])); evs_sfx = [(t-start, k) for t, k in evs_sfx if start <= t <= start+dur]
    mixwav = os.path.join(work, 'sfx.wav'); SF.build(evs_sfx, dur, mixwav, a.sfx_dir)
    from collections import Counter; print('sfx:', len(evs_sfx), 'events', dict(Counter(k for _, k in evs_sfx)), f'(mouse click every {a.click_every} image changes, of {len(cuts)})')
# ---------- 4. render ----------
objs = [(HW.Editorial(p['text'], HW.find_font(a.font), p['font_px'], tuple(p['ink']), tuple(p['under']), p['angle'], seed=i), p) for i, p in enumerate(placed)]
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
mbps = a.max_mbps or max(2.0, 8.0*W*H/(1920*1080)); cmd += ['-map', vmap, '-map', '[a]', '-c:v', 'libx264', '-crf', str(a.crf), '-maxrate', f'{mbps:.1f}M', '-bufsize', f'{mbps*2:.1f}M', '-preset', 'medium', '-movflags', '+faststart', '-c:a', 'aac', '-b:a', '192k', '-shortest', a.out]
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
            rgb, al = ed.render(t-p['t0'], p['t1']-p['t0']); x = p['x']-int((ed.w-p['w'])/2); y = p['y']-int((ed.h-p['h'])/2)
            x0 = max(0, x); y0 = max(0, y); x1 = min(W, x+ed.w); y1 = min(H, y+ed.h)
            if x1 <= x0 or y1 <= y0: continue
            ar = al[y0-y:y1-y, x0-x:x1-x][..., None]; rr = rgb[y0-y:y1-y, x0-x:x1-x]
            reg = fr[y0:y1, x0:x1].astype(np.float32)/255.0; fr[y0:y1, x0:x1] = np.clip((rr+reg*(1-ar))*255, 0, 255).astype(np.uint8)
    if grain_tex is not None: fr = np.clip(fr.astype(np.float32)+grain_tex[(i//grain_every) % 4], 0, 255).astype(np.uint8)
    pr.stdin.write(fr.tobytes())
    if i % 600 == 0 and i: print(f'  {i}/{n} frames ({time.time()-t_wall:.0f}s)', flush=True)
pr.stdin.close(); pr.wait(); print('wrote', a.out)
