"""Editorial callout renderer with four selectable styles (all text is upper-case; premultiplied BGR + alpha out).

  v1  Handwritten + underline   hand-drawn marker lettering with a wobbly underline that draws on          (the original look)
  v2  Highlighter marker        bold marker caps on a yellow highlighter swipe that wipes in
  v3  Sticker pop               chunky comic caps, thick black outline + shadow, springy pop-in
  v4  Label tape                clean condensed caps on a dark label with an accent bar, slides in

Usage: ed = Editorial(text, style, font_px, max_w, ink, accent, angle, seed); ed.box = visual (w, h) used for placement;
       ed.render(local_t, duration) -> (rgb_premultiplied (h,w,3) BGR 0..1, alpha (h,w)); canvas size is ed.w x ed.h (centred on the box).
"""
import numpy as np, math, random, os, cv2
from PIL import Image, ImageDraw, ImageFont, ImageFilter
HERE = os.path.dirname(os.path.abspath(__file__)); FONT_DIR = os.path.normpath(os.path.join(HERE, '..', 'fonts'))
STYLES = {'v1': 'Handwritten + underline', 'v2': 'Highlighter marker', 'v3': 'Sticker pop', 'v4': 'Label tape'}
STYLE_FONT = {'v1': None, 'v2': 'PermanentMarker-Regular.ttf', 'v3': 'Bangers-Regular.ttf', 'v4': 'BebasNeue-Regular.ttf'}
V1_FONTS = ['C:/Windows/Fonts/Inkfree.ttf', 'C:/Windows/Fonts/segoepr.ttf', 'C:/Windows/Fonts/LHANDW.TTF', '/System/Library/Fonts/Noteworthy.ttc', os.path.join(FONT_DIR, 'Caveat.ttf')]
def find_font(style='v1', user=None):
    """user override applies to v1 only (the other styles are defined by their bundled font)."""
    if style == 'v1':
        for f in ([user] if user else [])+V1_FONTS:
            if f and os.path.exists(f): return f
        raise SystemExit('No handwriting font found; pass --font path/to/handwritten.ttf')
    p = os.path.join(FONT_DIR, STYLE_FONT[style])
    if not os.path.exists(p): raise SystemExit(f'Missing bundled font {p}')
    return p
def ease(t): t = max(0.0, min(1.0, t)); return 1-(1-t)**2.2
def _wrap(text, f, max_w, force=False):
    """one line if it fits (unless force), else the most balanced two-line split."""
    words = text.split()
    if len(words) < 2 or (not force and f.getlength(text) <= max_w): return [text]
    best = None
    for i in range(1, len(words)):
        a, b = ' '.join(words[:i]), ' '.join(words[i:]); w = max(f.getlength(a), f.getlength(b))
        if best is None or w < best[0]: best = (w, [a, b])
    return best[1]
def _text_mask(lines, f, lead=1.08, stroke=0):
    """L mask with centred lines; returns (mask, tw, th, line_height)."""
    bbs = [f.getbbox(l, stroke_width=stroke) for l in lines]; lh = int(f.size*lead); tw = max(b[2]-b[0] for b in bbs)
    asc = min(b[1] for b in bbs); th = lh*(len(lines)-1)+max(b[3] for b in bbs)-asc
    m = Image.new('L', (tw+stroke*2+4, th+stroke*2+4), 0); d = ImageDraw.Draw(m)
    for i, l in enumerate(lines):
        x = (tw-(bbs[i][2]-bbs[i][0]))/2-bbs[i][0]+stroke+2; y = i*lh-asc+stroke+2
        d.text((x, y), l, font=f, fill=255, stroke_width=stroke, stroke_fill=255)
    return m, tw, th, lh
def _arr(im): return np.asarray(im, np.float32)/255.0
def _shift(a, dx, dy):
    out = np.zeros_like(a); h, w = a.shape; out[dy:, dx:] = a[:h-dy if dy else h, :w-dx if dx else w]; return out
class Editorial:
    def __init__(self, text, style='v1', font_px=120, max_w=None, ink=(42, 26, 16), accent=(200, 64, 42), angle=0.0, seed=0, font_path=None, wrap=False):
        self.style = style; self.text = text.upper(); r = random.Random(seed); self.ink = ink; self.accent = accent
        fp = find_font(style, font_path); ss = 3 if style == 'v1' else 2; max_w = max_w or 10**6
        px = float(font_px); budget = max_w*(0.86 if style in ('v2', 'v4') else 0.96)
        while True:
            f = ImageFont.truetype(fp, int(px*ss)); lines = _wrap(self.text, f, budget*ss, wrap)
            if max(f.getlength(l) for l in lines)/ss <= budget or px <= font_px*0.45: break
            px *= 0.94
        self.px = px; getattr(self, '_build_'+style)(lines, f, px, ss, r)
        if abs(angle) > 0.01:
            def rot(a): return np.asarray(Image.fromarray((np.clip(a, 0, 1)*255).astype(np.uint8)).rotate(angle, resample=Image.BICUBIC, expand=True), np.float32)/255.0
            self.layers = {k: rot(v) for k, v in self.layers.items()}
        self.h, self.w = next(iter(self.layers.values())).shape
    # ---------- v1: handwritten + underline ----------
    def _build_v1(self, lines, f, px, ss, r):
        m, tw, th, lh = _text_mask(lines, f, stroke=max(1, int(px*0.022*ss))); pad = int(px*0.25*ss); W = m.width+pad*2; H = m.height+int(px*0.55*ss)+pad
        t = Image.new('L', (W, H), 0); t.paste(m, (pad, pad))
        u = Image.new('L', (W, H), 0); ud = ImageDraw.Draw(u); y0 = pad+m.height+px*0.14*ss; x0 = pad*0.4; x1 = W-pad*0.3; pts = []; n = 40
        for i in range(n+1):
            p = i/n; pts.append((x0+(x1-x0)*p, y0+math.sin(p*5.5+r.random())*px*0.02*ss-p*px*0.05*ss+r.uniform(-1, 1)*ss*0.6))
        lw = max(3, int(px*0.075*ss)); ud.line(pts, fill=255, width=lw, joint='curve')
        for (x, y) in (pts[0], pts[-1]): ud.ellipse((x-lw/2, y-lw/2, x+lw/2, y+lw/2), fill=255)
        ud.line([(x0+(x1-x0)*(0.12+0.8*i/20), y0+px*0.07*ss+math.sin(i*0.7)*ss*0.8-i*0.1*ss) for i in range(21)], fill=255, width=max(2, int(lw*0.6)), joint='curve')
        sz = (W//ss, H//ss); tt = t.resize(sz, Image.LANCZOS); uu = u.resize(sz, Image.LANCZOS)
        halo = tt.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(3))
        self.layers = {'t': _arr(tt), 'u': _arr(uu), 'halo': _arr(halo)}; self.box = (int(tw/ss*1.1), int(px*1.35+(len(lines)-1)*lh/ss))
    # ---------- v2: highlighter marker ----------
    def _build_v2(self, lines, f, px, ss, r):
        m, tw, th, lh = _text_mask(lines, f); padx = int(px*0.32*ss); pady = int(px*0.20*ss); W = m.width+padx*2; H = m.height+pady*2
        t = Image.new('L', (W, H), 0); t.paste(m, (padx, pady))
        hl = Image.new('L', (W, H), 0); hd = ImageDraw.Draw(hl); rad = int(px*0.12*ss)
        hd.rounded_rectangle((int(padx*0.35), int(pady*0.45), W-int(padx*0.25), H-int(pady*0.35)), radius=rad, fill=255)
        for k in range(3):   # ragged marker edge
            yy = r.randint(int(H*0.15), int(H*0.85)); hd.ellipse((W-padx*0.55, yy-rad, W-padx*0.05, yy+rad), fill=255)
        sz = (W//ss, H//ss); self.layers = {'t': _arr(t.resize(sz, Image.LANCZOS)), 'hl': _arr(hl.resize(sz, Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.8)))}
        self.box = (sz[0], sz[1])
    # ---------- v3: sticker pop ----------
    def _build_v3(self, lines, f, px, ss, r):
        sw = max(3, int(px*0.085*ss)); m, tw, th, lh = _text_mask(lines, f, lead=1.0, stroke=sw); core, *_ = _text_mask(lines, f, lead=1.0)
        pad = int(px*0.30*ss); W = m.width+pad*2; H = m.height+pad*2; out = Image.new('L', (W, H), 0); out.paste(m, (pad, pad)); inn = Image.new('L', (W, H), 0); inn.paste(core, (pad+sw, pad+sw))
        sh = out.filter(ImageFilter.GaussianBlur(px*0.05*ss)); shn = _shift(_arr(sh), int(px*0.04*ss), int(px*0.07*ss))
        sz = (W//ss, H//ss); self.layers = {'out': _arr(out.resize(sz, Image.LANCZOS)), 'in': _arr(inn.resize(sz, Image.LANCZOS)), 'sh': cv2.resize(shn, sz, interpolation=cv2.INTER_AREA)}
        self.box = (int(sz[0]*0.86), int(sz[1]*0.86))
    # ---------- v4: label tape ----------
    def _build_v4(self, lines, f, px, ss, r):
        m, tw, th, lh = _text_mask(lines, f, lead=1.0); padx = int(px*0.42*ss); pady = int(px*0.26*ss); bar = int(px*0.16*ss); M = int(px*0.18*ss)
        W = m.width+padx*2+bar+M*2; H = m.height+pady*2+M*2
        t = Image.new('L', (W, H), 0); t.paste(m, (M+bar+padx, M+pady)); lab = Image.new('L', (W, H), 0); ld = ImageDraw.Draw(lab)
        ld.rounded_rectangle((M, M, W-M, H-M), radius=int(px*0.10*ss), fill=255)
        barm = Image.new('L', (W, H), 0); bd = ImageDraw.Draw(barm); bd.rounded_rectangle((M, M, M+bar+int(px*0.06*ss), H-M), radius=int(px*0.10*ss), fill=255)
        shn = _shift(_arr(lab.filter(ImageFilter.GaussianBlur(px*0.07*ss))), 0, int(px*0.05*ss))
        sz = (W//ss, H//ss); self.layers = {'t': _arr(t.resize(sz, Image.LANCZOS)), 'lab': _arr(lab.resize(sz, Image.LANCZOS)), 'bar': _arr(barm.resize(sz, Image.LANCZOS)), 'sh': cv2.resize(shn, sz, interpolation=cv2.INTER_AREA)}
        self.box = (int((W-M*2)/ss), int((H-M*2)/ss))
    # ---------- render ----------
    def render(self, lt, dur, fade=0.3):
        fo = min(1, max(0, (dur-lt)/fade)); fi = min(1, lt/0.08); rgb, a = getattr(self, '_render_'+self.style)(lt)
        return rgb, a*min(fo, fi)
    @staticmethod
    def _wipe(p, w, soft=14):
        col = np.arange(w, dtype=np.float32)[None, :]; edge = p*(w+soft)-soft; return np.clip((edge-col)/soft+1, 0, 1)*(p > 0)
    @staticmethod
    def _comp(parts, shape):
        """parts: [(alpha, (R, G, B))] painted in order -> premultiplied BGR + alpha."""
        rgb = np.zeros(shape+(3,), np.float32); a = np.zeros(shape, np.float32)
        for aa, c in parts:
            aa = np.clip(aa, 0, 1); c = np.array(c[::-1], np.float32)/255.0; rgb = c*aa[..., None]+rgb*(1-aa[..., None]); a = aa+a*(1-aa)
        return rgb, a
    def _render_v1(self, lt, t_write=0.55, t_ul=0.35):
        L = self.layers; w = self.w; mt = self._wipe(ease(min(1, lt/t_write)), w); mu = self._wipe(ease(min(1, max(0, (lt-t_write*0.85)/t_ul))), w)
        halo_col = (13, 13, 13) if sum(self.ink) > 380 else (255, 255, 255); halo = np.clip(L['halo']*np.maximum(mt, 0)*0.55, 0, 1)
        return self._comp([(halo, halo_col), (L['t']*mt, self.ink), (L['u']*mu, self.accent)], (self.h, w))
    def _render_v2(self, lt):
        L = self.layers; w = self.w; mh = self._wipe(ease(min(1, lt/0.30)), w, soft=24); mt = self._wipe(ease(min(1, max(0, (lt-0.12)/0.40))), w)
        return self._comp([(L['hl']*mh*0.92, (255, 224, 74)), (L['t']*mt, (22, 18, 14))], (self.h, w))
    def _render_v3(self, lt):
        L = self.layers; p = min(1, lt/0.34); s = 0.55+0.45*(1-(1-p)**3)+0.10*math.sin(p*math.pi)*(1-p*0.4)
        M = cv2.getRotationMatrix2D((self.w/2, self.h/2), 0, s); sh, out, inn = [cv2.warpAffine(L[k], M, (self.w, self.h), flags=cv2.INTER_LINEAR) for k in ('sh', 'out', 'in')]
        face = (255, 232, 60) if sum(map(ord, self.text)) % 2 else (255, 255, 255)
        return self._comp([(sh*0.55, (0, 0, 0)), (out, (12, 10, 10)), (inn, face)], (self.h, self.w))
    def _render_v4(self, lt):
        L = self.layers; p = ease(min(1, lt/0.35)); dx = int((1-p)*self.w*0.12); sl = (lambda a: np.pad(a, ((0, 0), (0, dx)))[:, dx:]) if dx else (lambda a: a)
        wt = self._wipe(ease(min(1, max(0, (lt-0.15)/0.45))), self.w)
        return self._comp([(sl(L['sh'])*0.5*p, (0, 0, 0)), (sl(L['lab'])*0.93*p, (20, 22, 28)), (sl(L['bar'])*p, self.accent), (sl(L['t'])*wt, (255, 255, 255))], (self.h, self.w))
