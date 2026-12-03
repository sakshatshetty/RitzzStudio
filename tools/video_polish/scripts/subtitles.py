"""English subtitles from word timestamps: chunking, SRT export, burned-in rendering, and burned-caption detection."""
import numpy as np, os, re, cv2
from PIL import Image, ImageDraw, ImageFont
FONTS = ['C:/Windows/Fonts/arialbd.ttf', 'C:/Windows/Fonts/segoeuib.ttf', '/System/Library/Fonts/Helvetica.ttc', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf']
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
        out.append(dict(t0=max(0, cur[0]['start']-0.05), t1=cur[-1]['end']+0.25, text=txt)); cur.clear()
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
    def __init__(self, chunks, W, H, font=None, size_frac=0.044, bottom_frac=0.06):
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
        gh = int(H*0.30); self.gy = H-gh; ramp = np.linspace(0, 1, gh)**1.6; self.grad = (ramp*0.62)[:, None, None].astype(np.float32)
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
