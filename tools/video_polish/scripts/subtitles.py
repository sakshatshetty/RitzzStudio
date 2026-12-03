"""English subtitles from word timestamps: chunking, SRT export, burned-in rendering, and burned-caption detection."""
import numpy as np, os, re, cv2
from PIL import Image, ImageDraw, ImageFont, ImageFilter
FONTS = ['C:/Windows/Fonts/arialbd.ttf', 'C:/Windows/Fonts/segoeuib.ttf', '/System/Library/Fonts/Helvetica.ttc', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf']
FONT_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'fonts'))
STYLES = {'v1': 'Classic: white bold, soft shadow, chunk at a time', 'v2': 'Karaoke: white with the spoken word in yellow', 'v3': 'Pop: big caps, 3 words at a time, spoken word pops in neon green', 'v4': 'Cinematic: gold serif, words fade in as spoken'}
def font_path(user=None):
    for f in ([user] if user else [])+FONTS:
        if f and os.path.exists(f): return f
    raise SystemExit('No subtitle font found; pass --sub-font')
def chunk(words, max_words=10, max_chars=68, gap=0.7):
    """words: [{'word','start','end'}] -> [{'t0','t1','text'}]"""
    out = []; cur = []
    def flush():
        if not cur: return
        txt = re.sub(r'\s+([,.;:!?])', r'\1', ' '.join(w['word'] for w in cur)).strip()
        out.append(dict(t0=max(0, cur[0]['start']-0.05), t1=cur[-1]['end']+0.25, text=txt, words=[dict(w) for w in cur])); cur.clear()
    for k, w in enumerate(words):
        if cur and w['start']-cur[-1]['end'] > gap: flush()
        cur.append(w); txt = ' '.join(x['word'] for x in cur)
        end_sent = w['word'].rstrip().endswith(('.', '?', '!')) and len(cur) >= 4
        soft = w['word'].rstrip().endswith((',', ';', ':')) and (len(cur) >= 7 or len(txt) > max_chars*0.8)
        near_end = any(words[k+j]['word'].rstrip().endswith(('.', '?', '!')) for j in range(1, 3) if k+j < len(words)) and len(cur) < max_words+2 and len(txt) < max_chars+14
        if end_sent or soft or ((len(cur) >= max_words or len(txt) >= max_chars) and not near_end): flush()
    flush()
    for i in range(len(out)-1): out[i]['t1'] = min(out[i]['t1'], out[i+1]['t0']-0.02)
    return [c for c in out if c['t1']-c['t0'] > 0.25]
def _ts(t): h = int(t//3600); m = int(t % 3600//60); s = t % 60; return f'{h:02d}:{m:02d}:{int(s):02d},{int(round((s-int(s))*1000)):03d}'
def write_srt(chunks, path, offset=0.0):
    with open(path, 'w', encoding='utf8') as f:
        for i, c in enumerate(chunks, 1): f.write(f"{i}\n{_ts(max(0, c['t0']-offset))} --> {_ts(max(0, c['t1']-offset))}\n{c['text']}\n\n")
class Subs:
    """Pre-rendered caption cards: clean white bold text with a soft shadow over a subtle black-to-transparent bottom gradient (no box)."""
    def __init__(self, chunks, W, H, font=None, size_frac=0.050, bottom_frac=0.06):
        self.W, self.H = W, H; fp = font_path(font); self.items = []; px = max(14, int(H*size_frac)); f = ImageFont.truetype(fp, px)
        maxw = int(W*0.80)
        for c in chunks:
            lines = []; cur = ''
            for w in c['text'].split():
                t = (cur+' '+w).strip()
                if f.getlength(t) > maxw and cur: lines.append(cur); cur = w
                else: cur = t
            if cur: lines.append(cur)
            if len(lines) > 2:   # rebalance to 2 lines
                half = len(c['text'].split())//2; ws = c['text'].split(); lines = [' '.join(ws[:half]), ' '.join(ws[half:])]
            lh = int(px*1.28); tw = int(max(f.getlength(l) for l in lines)); pad = int(px*0.45)
            w_, h_ = tw+pad*2, lh*len(lines)+int(pad*0.8)
            from PIL import ImageFilter
            sh = max(2, int(px*0.06)); P = sh*4; im = Image.new('RGBA', (w_+2*P, h_+2*P), (0, 0, 0, 0)); shadow = Image.new('RGBA', im.size, (0, 0, 0, 0)); ds = ImageDraw.Draw(shadow); d = ImageDraw.Draw(im)
            for i, l in enumerate(lines):
                xy = (P+w_//2-f.getlength(l)/2, P+int(pad*0.35)+i*lh)
                ds.text((xy[0], xy[1]+sh), l, font=f, fill=(0, 0, 0, 255), stroke_width=sh, stroke_fill=(0, 0, 0, 255)); d.text(xy, l, font=f, fill=(255, 255, 255, 255))
            shadow = shadow.filter(ImageFilter.GaussianBlur(sh*1.2)); sa = np.asarray(shadow, np.float32)[..., 3]/255.0; sa = np.clip(sa*1.6, 0, 1)
            ta = np.asarray(im, np.float32)[..., 3]/255.0; al = ta+sa*(1-ta)             # shadow + text coverage
            rgb = np.asarray(im, np.float32)[..., 2::-1]/255.0                           # text colour (white) where text, black elsewhere
            rgb = rgb*(ta/np.maximum(al, 1e-4))[..., None]
            x = (W-w_)//2-P; y = H-int(H*bottom_frac)-h_-P; self.items.append((c['t0'], c['t1'], rgb.copy(), al, x, y))
        self.top = min([it[5] for it in self.items], default=H)
        gh = int(H*0.30); self.gy = H-gh; ramp = np.linspace(0, 1, gh)**1.6; self.grad = (ramp*0.48)[:, None, None].astype(np.float32)
        iv = []
        for t0, t1, *_ in self.items:
            if iv and t0-iv[-1][1] < 0.7: iv[-1][1] = t1
            else: iv.append([t0, t1])
        self.iv = iv
    def apply(self, fr, t):
        g = 0.0
        for a0, a1 in self.iv:
            if a0-0.15 <= t <= a1+0.15: g = min(1.0, (t-(a0-0.15))/0.15, ((a1+0.15)-t)/0.15); break
        if g > 0:
            reg = fr[self.gy:].astype(np.float32); fr[self.gy:] = (reg*(1-self.grad*g)).astype(np.uint8)
        for (t0, t1, rgb, al, x, y) in self.items:
            if t0 <= t < t1:
                a = al*min(1.0, (t-t0)/0.08, (t1-t)/0.08); h, w = al.shape; x0 = max(0, x); x1 = min(self.W, x+w); a = a[:, x0-x:x1-x]; r = rgb[:, x0-x:x1-x]
                reg = fr[y:y+h, x0:x1].astype(np.float32)/255.0
                fr[y:y+h, x0:x1] = np.clip((r*a[..., None]+reg*(1-a[..., None]))*255, 0, 255).astype(np.uint8)
                break
def has_burned_captions(cap, W, H, times, thresh=0.4):
    """True if most speech-time frames already show a dark caption strip with white text in the bottom band."""
    hit = 0; n = 0
    for t in times:
        cap.set(cv2.CAP_PROP_POS_MSEC, t*1000); ok, fr = cap.read()
        if not ok: continue
        n += 1; band = fr[int(H*0.78):int(H*0.97)]; g = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY); dark = (g < 70).astype(np.uint8)
        dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, np.ones((5, 25), np.uint8)); cnt, lab, st, _ = cv2.connectedComponentsWithStats(dark)
        for i in range(1, cnt):
            x, y, w, h, area = st[i]
            if w > W*0.12 and H*0.025 < h < H*0.12 and area > 0.5*w*h:
                white = (g[y:y+h, x:x+w] > 225).mean()
                if 0.03 < white < 0.5: hit += 1; break
    return n > 0 and hit/n >= thresh


# ======================= word-by-word styles (v2 karaoke, v3 pop, v4 cinematic) =======================
def pop_groups(words, max_words=3, max_chars=22, gap=0.6):
    """short groups for the pop style: <=3 words, broken at punctuation and pauses."""
    out = []; cur = []
    def flush():
        if cur: out.append(dict(t0=max(0, cur[0]['start']-0.04), t1=cur[-1]['end']+0.30, words=[dict(w) for w in cur])); cur.clear()
    for w in words:
        if cur and (w['start']-cur[-1]['end'] > gap or len(cur) >= max_words or len(' '.join(x['word'] for x in cur+[w])) > max_chars): flush()
        cur.append(w)
        if w['word'].rstrip().endswith(('.', '?', '!', ',', ';', ':')): flush()
    flush()
    for i in range(len(out)-1): out[i]['t1'] = min(out[i]['t1'], out[i+1]['t0']-0.01)
    return [g for g in out if g['t1']-g['t0'] > 0.2]
class WordSubs:
    """Words appear/highlight exactly as they are spoken. style v2 karaoke / v3 pop / v4 cinematic. Same apply(frame, t) interface as Subs."""
    CFG = {'v2': dict(font='Poppins-Bold.ttf', size=0.050, upper=False, hi=(255, 214, 10), base=(255, 255, 255), stroke=0.10, reveal=False, lines=2, maxw=0.80),
           'v3': dict(font='Anton-Regular.ttf', size=0.092, upper=True, hi=(120, 255, 60), base=(255, 255, 255), stroke=0.12, reveal=True, lines=1, maxw=0.90),
           'v4': dict(font='DMSerifDisplay-Regular.ttf', size=0.056, upper=False, hi=(255, 214, 140), base=(255, 214, 140), stroke=0.07, reveal=True, lines=2, maxw=0.80)}
    def __init__(self, style, chunks, words, W, H, bottom_frac=0.07):
        self.style = style; c = self.CFG[style]; self.c = c; self.W, self.H = W, H; self.bottom = int(H*bottom_frac)
        self.px = max(16, int(H*c['size'])); fp = os.path.join(FONT_DIR, c['font'])
        if not os.path.exists(fp): raise SystemExit(f'Missing bundled subtitle font {fp}')
        self.fp = fp; self.font = ImageFont.truetype(fp, self.px); self.sw = max(2, int(self.px*c['stroke']))
        groups = pop_groups(words) if style == 'v3' else chunks
        self.groups = []
        for g in groups:
            ws = [dict(word=(w['word'].strip().upper() if c['upper'] else w['word'].strip()), start=w['start'], end=w['end']) for w in g['words'] if w['word'].strip()]
            if ws: self.groups.append(self._layout(g['t0'], g['t1'], ws))
        self.cache = {}; self.fonts = {}
        iv = []
        for g in self.groups:
            if iv and g['t0']-iv[-1][1] < 0.7: iv[-1][1] = g['t1']
            else: iv.append([g['t0'], g['t1']])
        self.iv = iv; gh = int(H*0.30); self.gy = H-gh; self.grad = (np.linspace(0, 1, gh)**1.6*0.42)[:, None, None].astype(np.float32)
    def _layout(self, t0, t1, ws):
        f = self.font; sp = f.getlength(' '); maxw = self.W*self.c['maxw']; lines = [[]]; cur = 0.0
        for w in ws:
            wl = f.getlength(w['word'])
            if lines[-1] and cur+sp+wl > maxw and len(lines) < self.c['lines']+1: lines.append([]); cur = 0.0
            cur += (sp if lines[-1] else 0)+wl; lines[-1].append(w)
        if len(lines) > self.c['lines']:   # rebalance to the allowed number of lines
            half = (len(ws)+1)//2; lines = [ws[:half], ws[half:]]
        lh = int(self.px*1.25); items = []; pad = self.sw*2+6; wmax = 0
        for li, ln in enumerate(lines):
            tw = sum(f.getlength(w['word']) for w in ln)+sp*(len(ln)-1); wmax = max(wmax, tw); x = 0.0
            for w in ln: items.append(dict(w, x=x, line=li, tw=tw, wl=f.getlength(w['word']))); x += f.getlength(w['word'])+sp
        for it in items: it['x'] += (wmax-it['tw'])/2
        return dict(t0=t0, t1=t1, items=items, w=int(wmax)+pad*2, h=lh*len(lines)+pad*2, lh=lh, pad=pad, id=len(self.groups))
    def _fnt(self, scale):
        k = round(scale, 2)
        if k not in self.fonts: self.fonts[k] = ImageFont.truetype(self.fp, max(8, int(self.px*k)))
        return self.fonts[k]
    def _render(self, g, k, phase):
        """premultiplied BGR + alpha for the group with words 0..k visible (or all for karaoke), word k highlighted/animated."""
        c = self.c; im = Image.new('RGBA', (g['w'], g['h']), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        for i, it in enumerate(g['items']):
            if c['reveal'] and i > k: continue
            cur = i == k; col = c['hi'] if (cur and self.style != 'v4') else c['base']
            x = g['pad']+it['x']; y = g['pad']+it['line']*g['lh']
            if self.style == 'v3' and cur:      # pop: scale 0.6 -> 1.12 -> 1.0
                s = [0.62, 0.85, 1.12, 1.06, 1.0][phase]; f = self._fnt(s); wl = f.getlength(it['word']); xx = x+(it['wl']-wl)/2; yy = y+(self.px-f.size)*0.55
                d.text((xx, yy), it['word'], font=f, fill=col+(255,), stroke_width=self.sw, stroke_fill=(0, 0, 0, 255))
            else:
                a = 255
                if self.style == 'v4' and cur: a = [90, 150, 205, 240, 255][phase]
                d.text((x, y), it['word'], font=self.font, fill=col+(a,), stroke_width=self.sw, stroke_fill=(0, 0, 0, a))
        # soft drop shadow under the text for readability
        al = np.asarray(im, np.float32)[..., 3]/255.0; sh = Image.fromarray((al*255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(self.sw*1.4)); sa0 = np.asarray(sh, np.float32)/255.0*0.75; sha = np.zeros_like(sa0); sha[self.sw:] = sa0[:-self.sw]
        arr = np.asarray(im, np.float32)/255.0; ta = arr[..., 3]; rgb = arr[..., 2::-1]*1.0
        a_out = ta+sha*(1-ta); prem = rgb*ta[..., None]   # shadow is black, so premultiplied colour is just the text
        return prem, a_out
    def apply(self, fr, t):
        gv = 0.0
        for a0, a1 in self.iv:
            if a0-0.15 <= t <= a1+0.15: gv = min(1.0, (t-(a0-0.15))/0.15, ((a1+0.15)-t)/0.15); break
        if gv > 0: reg = fr[self.gy:].astype(np.float32); fr[self.gy:] = (reg*(1-self.grad*gv)).astype(np.uint8)
        for g in self.groups:
            if not (g['t0'] <= t < g['t1']): continue
            k = -1
            for i, it in enumerate(g['items']):
                if t >= it['start']-0.03: k = i
            k = max(k, 0); it = g['items'][k]; el = t-(it['start']-0.03)
            phase = min(4, int(el/0.16*5)) if self.style in ('v3', 'v4') else 4
            key = (g['id'], k, phase)
            if key not in self.cache:
                if len(self.cache) > 4000: self.cache.clear()
                self.cache[key] = self._render(g, k, phase)
            prem, al = self.cache[key]; h, w = al.shape; x = (self.W-w)//2; y = self.H-self.bottom-h
            fade = min(1.0, (t-g['t0'])/0.06, (g['t1']-t)/0.10); a = al*fade
            reg = fr[y:y+h, x:x+w].astype(np.float32)/255.0; fr[y:y+h, x:x+w] = np.clip((prem*fade+reg*(1-a[..., None]))*255, 0, 255).astype(np.uint8)
            break
def make_subs(style, chunks, words, W, H, sub_font=None):
    return Subs(chunks, W, H, sub_font) if style == 'v1' else WordSubs(style, chunks, words, W, H)
