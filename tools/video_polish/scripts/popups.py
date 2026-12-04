"""Pop-up stills: when the narrator names a concrete thing ("the lighthouse"), the main object of that scene pops out as a
sticker (cut from the scene's own art, white outline + shadow) or, when it can't be cut out cleanly, as a framed spotlight zoom.
No new images are generated. Used only in scenes without an editorial."""
import math, re
import numpy as np, cv2

DET = {'the', 'a', 'an', 'this', 'that', 'these', 'those', 'his', 'her', 'its', 'their', 'your', 'my', 'our'}
SKIP = set('first second third fourth fifth last next final only about there their which would could should other these those because before after being really think thing things people something anything nothing everything someone every always never often still while where whose without within between through during another around against future moment reason matter point story world years times today tomorrow yesterday answer question idea way part kind sort lot bit rest end side'.split())
BADSUF = ('ly', 'ed', 'ing', 'ous', 'ive', 'ful', 'less', 'ness', 'tion', 'sion', 'ment', 'ity', 'ism', 'ize', 'ise')


def candidates(words, t_lo, t_hi):
    """words: [{word,start,end}] -> [(t0, t1, word)] concrete-noun cues: a content word right after a determiner (the/a/his...),
    or a lowercase content word the narrator keeps coming back to (>= 2 mentions)."""
    out = []; raw = [w['word'].strip() for w in words]; clean = [re.sub(r'[^A-Za-z]', '', r_) for r_ in raw]
    from collections import Counter
    freq = Counter(c.lower() for c in clean if len(c) >= 6 and c.islower() and c not in SKIP and not c.endswith(BADSUF))
    for i in range(len(words)):
        w = clean[i]; p = clean[i-1].lower() if i else ''
        if len(w) < 5 or not w.islower() or w in SKIP or w.endswith(BADSUF) or not (t_lo <= words[i]['start'] <= t_hi): continue
        if i and raw[i-1].endswith(('.', '!', '?')) and p in DET: continue
        if p in DET or freq.get(w, 0) >= 2: out.append((words[i]['start'], words[i]['end'], w))
    return out


def _background(lab, quant=8):
    q = (lab//quant).astype(np.int32); key = q[..., 0]*10000+q[..., 1]*100+q[..., 2]
    vals, cnt = np.unique(key, return_counts=True); mode = vals[cnt.argmax()]
    return lab[key == mode].mean(0)


def find_object(frame, work_w=640, caption_frac=0.23):
    """frame BGR -> ('cut', mask_bool_cropped, (x,y,w,h)) | ('zoom', None, (x,y,w,h)) | None. Boxes are in full-res px."""
    H, W = frame.shape[:2]; ww = work_w; hh = int(round(H*ww/W)); sc = W/ww
    sm = cv2.resize(frame, (ww, hh), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(cv2.GaussianBlur(sm, (0, 0), 1.0), cv2.COLOR_BGR2LAB).astype(np.float32)
    bg = _background(lab); de = np.linalg.norm(lab-bg, axis=2); bgfrac = float((de < 9).mean())
    usable = np.ones((hh, ww), bool); usable[int(hh*(1-caption_frac)):, :] = False
    if bgfrac >= 0.22:                      # flat illustration: the object is whatever is not background colour
        m = ((de > 13) & usable).astype(np.uint8)
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        k = max(5, ww//70); m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        ff = (1-m).astype(np.uint8); fm = np.zeros((hh+2, ww+2), np.uint8); cv2.floodFill(ff, fm, (0, 0), 2)
        m = (m | (ff == 1)).astype(np.uint8)                       # fill holes (enclosed background inside the object)
        n, lbl, stats, cen = cv2.connectedComponentsWithStats(m, connectivity=8); best = None
        for c in range(1, n):
            x, y, w, h, area = stats[c]; fr = area/float(ww*hh)
            if not (0.012 <= fr <= 0.22) or w > ww*0.6 or h > hh*0.6: continue
            cx, cy = cen[c]; central = 1-min(1, math.hypot((cx/ww-0.5)*1.2, (cy/hh-0.45)))
            sol = area/float(max(1, w*h)); score = fr*(0.4+central)*(0.5+sol)
            if best is None or score > best[0]: best = (score, c, x, y, w, h)
        if best:
            _, c, x, y, w, h = best; pad = 3
            x0 = max(0, x-pad); y0 = max(0, y-pad); x1 = min(ww, x+w+pad); y1 = min(hh, y+h+pad)
            fx0, fy0, fx1, fy1 = int(x0*sc), int(y0*sc), int(x1*sc), int(y1*sc)
            mk = cv2.resize(((lbl == c)[y0:y1, x0:x1]).astype(np.uint8)*255, (fx1-fx0, fy1-fy0), interpolation=cv2.INTER_LINEAR)
            return 'cut', mk > 127, (fx0, fy0, fx1-fx0, fy1-fy0)
    # busy / photographic / nothing separable: spotlight the most salient blob (colour/contrast that stands out from its surroundings)
    big = cv2.GaussianBlur(lab, (0, 0), ww*0.18); sal = np.linalg.norm(lab-big, axis=2); sal[~usable] = 0
    m = (sal > max(10.0, float(np.percentile(sal[usable], 82)))).astype(np.uint8)
    k = max(7, ww//45); m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n, lbl, stats, cen = cv2.connectedComponentsWithStats(m, connectivity=8); best = None
    for c in range(1, n):
        x, y, w, h, area = stats[c]; fr = w*h/float(ww*hh)
        if not (0.012 <= fr <= 0.22) or w > ww*0.6 or h > hh*0.6: continue
        cx, cy = cen[c]; central = 1-min(1, math.hypot((cx/ww-0.5)*1.2, (cy/hh-0.45)))
        score = math.sqrt(area)*(0.4+central)
        if best is None or score > best[0]: best = (score, x, y, w, h)
    if not best: return None
    _, x, y, w, h = best; px_, py_ = int(w*0.12), int(h*0.12)
    w2 = max(w+2*px_, int(ww*0.20)); h2 = max(h+2*py_, int(hh*0.20)); x0 = int(np.clip(x+w/2-w2/2, 0, ww-w2)); y0 = int(np.clip(y+h/2-h2/2, 0, hh-h2))
    return 'zoom', None, (int(x0*sc), int(y0*sc), int(w2*sc), int(h2*sc))


class Popup:
    """Fixed canvas (w,h); render(local_t, duration) -> (rgb premultiplied BGR 0..1, alpha): pop-in overshoot, small tilt, shrink-out."""
    def __init__(self, frame, kind, mask, box, max_h_frac=0.34, max_w_frac=0.40, angle=2.5):
        H, W = frame.shape[:2]; x, y, w, h = box; crop = frame[y:y+h, x:x+w].copy()
        s = min(H*max_h_frac/h, W*max_w_frac/w, 1.6 if kind == 'cut' else 1.0)
        nw, nh = max(8, int(w*s)), max(8, int(h*s)); crop = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)
        ow = max(5, int(H*0.008)); self.kind = kind
        if kind == 'cut':
            m = cv2.resize(mask.astype(np.uint8)*255, (nw, nh), interpolation=cv2.INTER_LINEAR)
            m = cv2.GaussianBlur(m, (0, 0), 1.0).astype(np.float32)/255
        else:
            m = np.zeros((nh, nw), np.uint8); r = int(min(nw, nh)*0.08); cv2.rectangle(m, (r, 0), (nw-r, nh), 255, -1); cv2.rectangle(m, (0, r), (nw, nh-r), 255, -1)
            for cx, cy in ((r, r), (nw-r-1, r), (r, nh-r-1), (nw-r-1, nh-r-1)): cv2.circle(m, (cx, cy), r, 255, -1)
            m = cv2.GaussianBlur(m, (0, 0), 0.8).astype(np.float32)/255; ow = max(ow, int(H*0.010))
        pad = ow*3+int(max(nw, nh)*0.20); cw, ch = nw+pad*2, nh+pad*2
        A = np.zeros((ch, cw), np.float32); A[pad:pad+nh, pad:pad+nw] = m
        C = np.zeros((ch, cw, 3), np.float32); C[pad:pad+nh, pad:pad+nw] = crop.astype(np.float32)/255
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ow*2+1, ow*2+1))
        a_out = np.clip(cv2.GaussianBlur(cv2.dilate((A > 0.5).astype(np.uint8), k).astype(np.float32), (0, 0), 1.0), 0, 1)
        rgb = C*A[..., None]+(a_out*(1-A))[..., None]; alpha = A+a_out*(1-A)       # object, then white outline ring
        M = np.float32([[1, 0, ow*0.7], [0, 1, ow*1.1]]); sh = cv2.GaussianBlur(cv2.warpAffine(a_out, M, (cw, ch)), (0, 0), max(3, ow*1.6))*0.42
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
