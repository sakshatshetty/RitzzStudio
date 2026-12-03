"""Sound effects: generated (numpy) or picked from a user library. Only added where needed."""
import numpy as np, os, random, subprocess, wave, glob, re
SR = 44100
def _env(n, a=0.01, r=0.3):
    e = np.ones(n); na = max(1, int(SR*a)); nr = max(1, int(SR*r)); e[:na] = np.linspace(0, 1, na); e[-nr:] = np.linspace(1, 0, nr) if nr < n else e[-nr:]; return e
def _bp(x, lo, hi):
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1/SR); X[(f < lo) | (f > hi)] = 0; return np.fft.irfft(X, len(x))
def scribble(seed=0):
    r = np.random.RandomState(seed); n = int(SR*0.55); t = np.arange(n)/SR; x = _bp(r.randn(n), 2200, 7500)
    am = 0.55+0.45*np.sign(np.sin(2*np.pi*(11+r.rand()*3)*t)); x = x*am*np.linspace(1, 0.5, n); x *= _env(n, 0.02, 0.15)
    tick = np.zeros(n); k = int(SR*0.5); tick[k:k+int(SR*0.02)] = _bp(r.randn(int(SR*0.02)), 900, 4000)*3; x = x+tick[:n]
    return 0.5*x/np.abs(x).max()
def whoosh(seed=0):
    r = np.random.RandomState(seed); n = int(SR*0.8); x = r.randn(n); out = np.zeros(n); seg = 2048
    for i in range(0, n, seg):
        p = i/n; lo = 200+2500*np.sin(np.pi*p)**1.2; hi = 900+6500*np.sin(np.pi*p)**1.2
        out[i:i+seg] = _bp(x[i:i+seg], lo, hi) if len(x[i:i+seg]) > 8 else 0
    out *= np.sin(np.pi*np.linspace(0, 1, n))**1.6; return 0.7*out/np.abs(out).max()
def hit(seed=0):
    n = int(SR*0.7); t = np.arange(n)/SR; f = 62*np.exp(-t*3.2)+32; ph = 2*np.pi*np.cumsum(f)/SR
    x = np.sin(ph)*np.exp(-t*5.5); x += 0.25*_bp(np.random.RandomState(seed).randn(n), 120, 900)*np.exp(-t*18); return 0.8*x/np.abs(x).max()
def click(seed=0):
    """Mouse click: a crisp 'down' transient, then a softer 'up' about 70 ms later."""
    r = np.random.RandomState(seed); n = int(SR*0.16); out = np.zeros(n)
    for off, g, fq in ((0.0, 1.0, 2100+r.rand()*250), (0.07+r.rand()*0.01, 0.5, 1600+r.rand()*200)):
        m = int(SR*0.045); t = np.arange(m)/SR; i = int(off*SR)
        out[i:i+m] += g*(0.55*np.sin(2*np.pi*fq*t)*np.exp(-t*130)+0.9*_bp(r.randn(m), 1800, 7500)*np.exp(-t*210))
    return 0.7*out/np.abs(out).max()
def pop(seed=0):
    r = np.random.RandomState(seed); n = int(SR*0.16); t = np.arange(n)/SR; f = 520+520*np.exp(-t*38)+r.rand()*80
    x = np.sin(2*np.pi*np.cumsum(f)/SR)*np.exp(-t*30); x += 0.15*_bp(r.randn(n), 800, 3500)*np.exp(-t*60); return 0.8*x/np.abs(x).max()
def swish(seed=0):
    r = np.random.RandomState(seed); n = int(SR*0.32); x = r.randn(n); out = np.zeros(n); seg = 1024
    for i in range(0, n, seg):
        p = i/n; out[i:i+seg] = _bp(x[i:i+seg], 1500+3500*p, 4500+5500*p) if len(x[i:i+seg]) > 8 else 0
    out *= np.sin(np.pi*np.linspace(0, 1, n))**1.3; return 0.55*out/np.abs(out).max()
def tick(seed=0):
    r = np.random.RandomState(seed); n = int(SR*0.3); out = np.zeros(n)
    for k in range(3):
        i = int(SR*(0.0+0.075*k+r.rand()*0.01)); m = int(SR*0.025); t = np.arange(m)/SR; out[i:i+m] += (_bp(r.randn(m), 1800, 6500)*np.exp(-t*170)+0.5*np.sin(2*np.pi*(1400+r.rand()*400)*t)*np.exp(-t*150))
    return 0.6*out/np.abs(out).max()
def ping(seed=0):
    n = int(SR*0.55); t = np.arange(n)/SR; x = np.sin(2*np.pi*1320*t)*np.exp(-t*9)+0.45*np.sin(2*np.pi*1980*t)*np.exp(-t*12); x *= np.minimum(1, t/0.004); return 0.5*x/np.abs(x).max()
KINDS = {'scribble': scribble, 'pop': pop, 'swish': swish, 'tick': tick, 'ping': ping, 'click': click, 'whoosh': whoosh, 'hit': hit}
EDITORIAL_KINDS = ['scribble', 'pop', 'swish', 'tick', 'ping']; EDITORIAL_WEIGHTS = [3, 3, 2, 2, 1]
GAIN_DB = {'scribble': 0, 'pop': -2, 'swish': -5, 'tick': -3, 'ping': -6, 'click': -6}
KEYS = {'click': r'mouse|click', 'scribble': r'pencil|scribble|write|pen', 'pop': r'pop|bubble|blip|pluck|bloop', 'swish': r'swish|swoosh|slide|swipe|text|transition', 'tick': r'tick|type|keyboard|typewriter|clack|key', 'ping': r'ping|ding|bell|chime|notif|sparkle|glint', 'whoosh': r'whoosh|swoosh|swipe|transition', 'hit': r'(deep|solid|intense)?[ _]*hit|impact|boom|thud'}
def _load(path):
    raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', path, '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-']); return np.frombuffer(raw, np.float32).astype(np.float64)
def library(sfx_dir):
    files = [f for f in glob.glob(os.path.join(sfx_dir, '**', '*'), recursive=True) if f.lower().endswith(('.wav', '.mp3', '.ogg', '.flac', '.m4a'))]
    out = {}
    for k, rx in KEYS.items():
        c = [f for f in files if re.search(rx, os.path.basename(f), re.I) and (k == 'hit' or not re.search(r'hit', os.path.basename(f), re.I))]
        if k == 'whoosh': c = [f for f in c if 'whoosh' in f.lower() or 'swoosh' in f.lower()] or c
        c = [f for f in c if os.path.getsize(f) < 3_000_000]; out[k] = c
    return out
def plan(editorials, cuts, duration, clicks=True, click_every=(3, 4), seed=1):
    """Sound effects ONLY for (a) editorials / text pop-ups: a randomly varied text-transition sound (pencil scribble, pop, swish, typewriter tick, ping),
    and (b) image changes: a mouse click, but not on every cut: only on every 3rd-4th scene change."""
    rnd = random.Random(seed); ev = []; prev = None
    for e in editorials:
        choices = [(k, w) for k, w in zip(EDITORIAL_KINDS, EDITORIAL_WEIGHTS) if k != prev]; k = rnd.choices([c[0] for c in choices], [c[1] for c in choices])[0]
        ev.append((max(0, e['t0']-0.05), k)); prev = k
    if clicks:
        nxt = rnd.randint(*click_every); n = 0
        for c in sorted(cuts):
            if c < 0.3 or c > duration-0.2: continue
            n += 1
            if n >= nxt: ev.append((max(0, c-0.02), 'click')); n = 0; nxt = rnd.randint(*click_every)
    return sorted(ev)
def build(events, duration, out_wav, sfx_dir=None, gain_db=-14, seed=1, click_db=-6):
    lib = library(sfx_dir) if sfx_dir else {}; rnd = random.Random(seed); n = int(duration*SR)+SR; mix = np.zeros(n)
    for t, k in events:
        cands = lib.get(k)
        if cands:
            try: s = _load(rnd.choice(cands)); s = s[:int(SR*(0.25 if k == 'click' else 0.9))]; s = s/(np.abs(s).max()+1e-9)*0.7; s *= _env(len(s), 0.005, 0.08)
            except Exception: s = KINDS[k](rnd.randint(0, 99))
        else: s = KINDS[k](rnd.randint(0, 99))
        s = s*10**(GAIN_DB.get(k, 0)/20)
        i = int(t*SR); mix[i:i+len(s)] += s[:max(0, n-i)]
    mix *= 10**(gain_db/20)
    st = np.stack([mix, mix], 1); pcm = (np.clip(st, -1, 1)*32767).astype('<i2')
    w = wave.open(out_wav, 'wb'); w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes()); w.close()
