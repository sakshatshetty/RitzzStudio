"""Handwritten text + hand-drawn underline with draw-on animation (RGBA numpy, premultiplied-free)."""
import numpy as np, math, random, os
from PIL import Image, ImageDraw, ImageFont, ImageFilter
FONTS = ['C:/Windows/Fonts/Inkfree.ttf', 'C:/Windows/Fonts/segoepr.ttf', 'C:/Windows/Fonts/LHANDW.TTF', '/System/Library/Fonts/Noteworthy.ttc', '/usr/share/fonts/truetype/comic.ttf']
def find_font(user=None):
    for f in ([user] if user else [])+FONTS:
        if f and os.path.exists(f): return f
    raise SystemExit('No handwriting font found; pass --font path/to/handwritten.ttf')
class Editorial:
    def __init__(self, text, font_path, font_px, ink, under, angle=0.0, seed=0, ss=3):
        r = random.Random(seed); self.angle = angle
        f = ImageFont.truetype(font_path, int(font_px*ss)); b = f.getbbox(text); tw = b[2]-b[0]; th = b[3]-b[1]
        pad = int(font_px*0.25*ss); W = tw+pad*2; H = int(th+font_px*0.55*ss)+pad
        t = Image.new('L', (W, H), 0); d = ImageDraw.Draw(t); d.text((pad-b[0], pad-b[1]), text, font=f, fill=255)
        # hand-drawn underline: slightly rising wobbly stroke, small overshoot
        u = Image.new('L', (W, H), 0); ud = ImageDraw.Draw(u); y0 = pad+th+font_px*0.18*ss; x0 = pad*0.4; x1 = W-pad*0.3
        pts = []; n = 40
        for i in range(n+1):
            p = i/n; x = x0+(x1-x0)*p; y = y0+math.sin(p*5.5+r.random())*font_px*0.02*ss-p*font_px*0.05*ss+r.uniform(-1, 1)*ss*0.6; pts.append((x, y))
        lw = max(3, int(font_px*0.075*ss)); ud.line(pts, fill=255, width=lw, joint='curve')
        for (x, y) in (pts[0], pts[-1]): ud.ellipse((x-lw/2, y-lw/2, x+lw/2, y+lw/2), fill=255)
        # second short stroke for the "scribbled" feel
        pts2 = [(x0+(x1-x0)*(0.12+0.8*i/20), y0+font_px*0.07*ss+math.sin(i*0.7)*ss*0.8-i*0.1*ss) for i in range(21)]
        ud.line(pts2, fill=255, width=max(2, int(lw*0.6)), joint='curve')
        self.size0 = (W//ss, H//ss)
        self.t = t.resize((W//ss, H//ss), Image.LANCZOS); self.u = u.resize((W//ss, H//ss), Image.LANCZOS)
        self.ink = ink; self.under = under
        halo = Image.eval(self.t, lambda v: v).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(3)); self.halo = np.asarray(halo, np.float32)/255.0
        self.ta = np.asarray(self.t, np.float32)/255.0; self.ua = np.asarray(self.u, np.float32)/255.0
        if abs(angle) > 0.01:
            def rot(a): return np.asarray(Image.fromarray((a*255).astype(np.uint8)).rotate(angle, resample=Image.BICUBIC, expand=True), np.float32)/255.0
            self.ta, self.ua, self.halo = rot(self.ta), rot(self.ua), rot(self.halo)
        self.h, self.w = self.ta.shape
    def render(self, lt, dur, t_write=0.55, t_ul=0.35, fade=0.3):
        """returns (alpha_color RGBA float array HxWx4 with rgb in 0..1 BGR order?) -> we return (rgb(h,w,3 BGR), a(h,w))"""
        pw = min(1, max(0, lt/t_write)); pu = min(1, max(0, (lt-t_write*0.85)/t_ul)); fo = min(1, max(0, (dur-lt)/fade)); fi = min(1, lt/0.08+0.0)
        w = self.w; col = np.arange(w, dtype=np.float32)[None, :]
        def reveal(p, soft=14): edge = p*(w+soft)-soft; return np.clip((edge-col)/soft+1, 0, 1)*(p > 0)
        mt = reveal(ease(pw)); mu = reveal(ease(pu))
        a_t = self.ta*mt; a_u = self.ua*mu; halo = self.halo*np.maximum(mt, 0)
        bgr_i = np.array(self.ink[::-1], np.float32)/255.0; bgr_u = np.array(self.under[::-1], np.float32)/255.0
        halo_col = np.array([0.05, 0.05, 0.05] if sum(self.ink) > 380 else [1, 1, 1], np.float32)
        rgb = np.zeros((self.h, w, 3), np.float32); a = np.zeros((self.h, w), np.float32)
        # halo (soft, opposite luminance) -> text -> underline
        ah = np.clip(halo*0.55, 0, 1); rgb = halo_col*ah[..., None]; a = ah.copy()
        for (aa, c) in ((a_t, bgr_i), (a_u, bgr_u)):
            aa = np.clip(aa, 0, 1); rgb = c*aa[..., None]+rgb*(1-aa[..., None]); a = aa+a*(1-aa)
        return rgb, a*min(fo, fi)
def ease(t): t = max(0.0, min(1.0, t)); return 1-(1-t)**2.2
