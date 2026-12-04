"""Animated overlays driven by annotations.json: an arrow that draws itself toward a target, and a pop-up zoom card.
Both render(local_t, duration) -> (rgb_premultiplied BGR 0..1, alpha) on a fixed canvas (w, h)."""
import math
import numpy as np, cv2

DIRS = {'left': (-1, 0), 'right': (1, 0), 'top': (0, -1), 'bottom': (0, 1), 'top-left': (-0.7071, -0.7071), 'top-right': (0.7071, -0.7071),
        'bottom-left': (-0.7071, 0.7071), 'bottom-right': (0.7071, 0.7071)}
ACCENT = (42, 64, 200)   # BGR red, same as the editorial underline


def _ease(x): x = min(1.0, max(0.0, x)); return 1-(1-x)**3


def choose_direction(mask, tip, length, W, H, avoid=(), prefer=None, margin=0.03):
    """pick the side the arrow comes from. mask: importance mask at work res (True = do not cover); tip in video px.
    Returns (name, (dx, dy)) or None. `prefer` is tried first when it fits (inside the frame, clear of `avoid` boxes)."""
    mh, mw = mask.shape; s = mw/float(W); order = ([prefer] if prefer in DIRS else []) + [d for d in DIRS if d != prefer]; best = None
    for name in order:
        dx, dy = DIRS[name]; tx, ty = tip[0]+dx*length, tip[1]+dy*length
        if not (W*margin <= tx <= W*(1-margin) and H*margin <= ty <= H*(1-0.23)): continue          # tail inside frame, above the caption band
        bx0, bx1 = min(tip[0], tx)-length*0.2, max(tip[0], tx)+length*0.2; by0, by1 = min(tip[1], ty)-length*0.2, max(tip[1], ty)+length*0.2
        if any(bx0 < a1 and bx1 > a0 and by0 < b1 and by1 > b0 for (a0, b0, a1, b1) in avoid): continue
        pts = [(tip[0]+dx*length*f, tip[1]+dy*length*f) for f in np.linspace(0.35, 1.0, 12)]
        cover = np.mean([bool(mask[min(mh-1, max(0, int(py*s))), min(mw-1, max(0, int(px*s)))]) for px, py in pts])
        score = cover+(0 if name == prefer else 0.08)
        if name == prefer and cover < 0.75: return name, DIRS[name]
        if best is None or score < best[0]: best = (score, name)
    return (best[1], DIRS[best[1]]) if best else None


class Arrow:
    """Curved arrow that draws itself from the tail to the tip, adds its head with a small pop, holds, then fades."""
    def __init__(self, tip, direction, length, H, color=ACCENT, curve=0.16, seed=0):
        dx, dy = direction; self.sw = max(6, int(H*0.012)); self.ow = max(3, int(self.sw*0.45)); gap = H*0.012
        ux, uy = -dx, -dy                                    # unit vector from tail to tip
        tipx, tipy = tip[0]+dx*gap, tip[1]+dy*gap            # stop a little short of the target
        p0 = np.array([tipx+dx*length, tipy+dy*length]); p2 = np.array([tipx, tipy]); mid = (p0+p2)/2
        nx, ny = -uy, ux; sgn = 1 if (seed % 2 == 0) else -1; p1 = mid+np.array([nx, ny])*length*curve*sgn
        self.head = max(self.sw*3.2, H*0.04); self.color = color
        ts = np.linspace(0, 1, 60); self.pts = np.array([(1-t)**2*p0+2*(1-t)*t*p1+t*t*p2 for t in ts])
        pad = int(self.head*1.2+self.ow*3); lo = self.pts.min(0)-pad; hi = self.pts.max(0)+pad
        self.x0, self.y0 = int(lo[0]), int(lo[1]); self.w, self.h = int(hi[0]-lo[0]), int(hi[1]-lo[1])
        self.local = self.pts-np.array([self.x0, self.y0])
        seg = np.diff(self.pts, axis=0); self.cum = np.concatenate([[0], np.cumsum(np.hypot(seg[:, 0], seg[:, 1]))])

    def _draw(self, upto, head_scale, ss=3):
        w, h = self.w*ss, self.h*ss; col = np.zeros((h, w, 3), np.float32); al = np.zeros((h, w), np.float32)
        n = max(2, int(upto*(len(self.local)-1))+1); pl = (self.local[:n]*ss).astype(np.int32).reshape(-1, 1, 2)
        layers = []
        for th, c in ((self.sw+2*self.ow, (1.0, 1.0, 1.0)), (self.sw, tuple(v/255.0 for v in self.color))):
            m = np.zeros((h, w), np.uint8); cv2.polylines(m, [pl], False, 255, int(th*ss), cv2.LINE_AA)
            if head_scale > 0:
                tip = self.local[-1]; back = self.local[max(0, len(self.local)-8)]; v = tip-back; v = v/(np.hypot(*v)+1e-9); nv = np.array([-v[1], v[0]])
                L = self.head*head_scale; grow = (th-self.sw)/2.0
                tri = np.array([tip+v*grow*1.6, tip-v*L+nv*L*0.62, tip-v*L*0.72, tip-v*L-nv*L*0.62])*ss
                cv2.fillConvexPoly(m, tri.astype(np.int32), 255, cv2.LINE_AA)
            layers.append((m.astype(np.float32)/255.0, c))
        for m, c in layers:
            col = col*(1-m[..., None])+np.array(c[::1], np.float32)*m[..., None]*1.0; al = al+m*(1-al)
        # premultiplied BGR colour; layers[0] is white outline, layers[1] colour: compose in that order
        return cv2.resize(col, (self.w, self.h), interpolation=cv2.INTER_AREA), cv2.resize(al, (self.w, self.h), interpolation=cv2.INTER_AREA)

    def render(self, lt, dur):
        draw = 0.55; p = _ease(lt/draw); hs = _ease((lt-draw*0.85)/0.18)
        hs = hs*(1+0.18*math.sin(min(1.0, (lt-draw*0.85)/0.18)*math.pi)) if hs > 0 else 0.0
        out = max(0.0, (lt-(dur-0.25))/0.25); col, al = self._draw(p, hs)
        sh = cv2.GaussianBlur(cv2.warpAffine(al, np.float32([[1, 0, 2], [0, 1, 4]]), (self.w, self.h)), (0, 0), 4)*0.35
        total = np.clip(al+sh*(1-al), 0, 1); f = 1-out
        return col*f, total*f


class ZoomCard:
    """Framed zoom of a region of the scene that pops in near it: pop-in overshoot, small tilt, shrink-out. White frame + soft shadow."""
    def __init__(self, frame, box, max_h_frac=0.34, max_w_frac=0.40, angle=2.5):
        H, W = frame.shape[:2]; x, y, w, h = box; crop = frame[y:y+h, x:x+w].copy()
        self.scale = min(H*max_h_frac/h, W*max_w_frac/w); s = self.scale
        nw, nh = max(8, int(w*s)), max(8, int(h*s)); crop = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)
        ow = max(6, int(H*0.010)); m = np.zeros((nh, nw), np.uint8); r = int(min(nw, nh)*0.08)
        cv2.rectangle(m, (r, 0), (nw-r, nh), 255, -1); cv2.rectangle(m, (0, r), (nw, nh-r), 255, -1)
        for cx, cy in ((r, r), (nw-r-1, r), (r, nh-r-1), (nw-r-1, nh-r-1)): cv2.circle(m, (cx, cy), r, 255, -1)
        m = cv2.GaussianBlur(m, (0, 0), 0.8).astype(np.float32)/255
        pad = ow*3+int(max(nw, nh)*0.20); cw, ch = nw+pad*2, nh+pad*2
        A = np.zeros((ch, cw), np.float32); A[pad:pad+nh, pad:pad+nw] = m
        C = np.zeros((ch, cw, 3), np.float32); C[pad:pad+nh, pad:pad+nw] = crop.astype(np.float32)/255
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ow*2+1, ow*2+1))
        a_out = np.clip(cv2.GaussianBlur(cv2.dilate((A > 0.5).astype(np.uint8), k).astype(np.float32), (0, 0), 1.0), 0, 1)
        rgb = C*A[..., None]+(a_out*(1-A))[..., None]; alpha = A+a_out*(1-A)
        sh = cv2.GaussianBlur(cv2.warpAffine(a_out, np.float32([[1, 0, ow*0.7], [0, 1, ow*1.1]]), (cw, ch)), (0, 0), max(3, ow*1.6))*0.42
        self.rgb = rgb; self.alpha = alpha+sh*(1-alpha); self.w, self.h = cw, ch; self.box = (nw+ow*2, nh+ow*2); self.angle = angle

    def render(self, lt, dur):
        p = min(1.0, lt/0.34); s = 0.55+0.45*(1-(1-p)**3)+0.10*math.sin(p*math.pi)*(1-p*0.4)
        out = max(0.0, (lt-(dur-0.28))/0.28)
        if out > 0: s *= 1-0.45*out*out
        ang = self.angle*(1-p)**2*2+self.angle*0.35*math.sin(lt*1.3)*p
        M = cv2.getRotationMatrix2D((self.w/2, self.h/2), ang, s)
        rgb = cv2.warpAffine(self.rgb, M, (self.w, self.h), flags=cv2.INTER_LINEAR); al = cv2.warpAffine(self.alpha, M, (self.w, self.h), flags=cv2.INTER_LINEAR)
        f = 1-out
        return rgb*f, np.clip(al, 0, 1)*f
