"""Find a safe spot for each editorial: avoid faces, diagram/important visuals, burned-in captions, frame edges."""
import cv2, numpy as np
_casc = None
def _cascades():
    global _casc
    if _casc is None:
        try:
            base = cv2.data.haarcascades; _casc = [cv2.CascadeClassifier(base+n) for n in ('haarcascade_frontalface_default.xml', 'haarcascade_profileface.xml')]
        except Exception:
            _casc = []   # this OpenCV build has no cascade detector; object/edge mask still protects drawn faces, people and diagrams
            print('note: OpenCV cascades unavailable; relying on the visual-importance mask for faces')
    return _casc

def importance(frame, work_w=320, caption_frac=0.23, faces_only=False, boxes=()):
    """frame: BGR uint8 -> bool mask at work res (True = do not cover). Sets importance.busy for full-bleed illustrated/photographic frames
    (little flat background): there the mask is texture-based so text can sit on calm areas (sea, sky, sand, table) but never on detail."""
    h, w = frame.shape[:2]; ww = work_w; hh = int(round(h*ww/w))
    if faces_only:      # text may sit anywhere except on a face: reviewed face boxes (fractions of the frame) + detected faces + the caption band
        m = np.zeros((hh, ww), bool); importance.busy = False
        for (l, t, r, b) in boxes: m[max(0, int(t*hh)):min(hh, int(np.ceil(b*hh))), max(0, int(l*ww)):min(ww, int(np.ceil(r*ww)))] = True
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY); sc = ww/w
        for c in _cascades():
            try:
                for (x, y, fw, fh) in c.detectMultiScale(gray, 1.15, 5, minSize=(int(w*0.04), int(w*0.04))):
                    p = int(fw*0.2); m[max(0, int((y-p)*sc)):min(hh, int((y+fh+p)*sc)), max(0, int((x-p)*sc)):min(ww, int((x+fw+p)*sc))] = True
            except Exception: pass
        m[int(hh*(1-caption_frac)):, :] = True; return m
    sm = cv2.resize(frame, (ww, hh), interpolation=cv2.INTER_AREA)
    g = cv2.GaussianBlur(cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY), (0, 0), 1.2); ed = (cv2.Canny(g, 28, 90) > 0).astype(np.float32)
    dens = cv2.boxFilter(ed, -1, (max(5, ww//12), max(5, ww//12)))
    flat = float((dens < 0.03).mean()); importance.busy = flat < 0.45
    if importance.busy:
        thr = max(0.05, float(np.percentile(dens, 58))); m = dens > thr
        m = cv2.dilate(m.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    else:
        lab = cv2.cvtColor(cv2.GaussianBlur(sm, (0, 0), 1.0), cv2.COLOR_BGR2LAB).astype(np.float32)
        q = (lab//8).astype(np.int32); key = q[..., 0]*10000+q[..., 1]*100+q[..., 2]; vals, cnt = np.unique(key, return_counts=True); mode = vals[cnt.argmax()]
        bgc = lab[key == mode].mean(0); de = np.linalg.norm(lab-bgc, axis=2); bgfrac = float((de < 9).mean())
        if bgfrac >= 0.22: m1 = de > 13         # a plain background colour (flat illustrations): anything that is not background is content
        else: big = cv2.GaussianBlur(lab, (0, 0), ww*0.22); m1 = np.linalg.norm(lab-big, axis=2) > 14   # no dominant background: local contrast
        k = max(3, ww//28); m2 = cv2.morphologyEx(cv2.dilate(ed.astype(np.uint8), np.ones((k, k), np.uint8)), cv2.MORPH_CLOSE, np.ones((k*2+1, k*2+1), np.uint8)) > 0
        m = cv2.morphologyEx((m1 | m2).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY); sc = ww/w
    for c in _cascades():
        try:
            for (x, y, fw, fh) in c.detectMultiScale(gray, 1.15, 5, minSize=(int(w*0.04), int(w*0.04))):
                p = int(fw*0.35); x0 = max(0, int((x-p)*sc)); y0 = max(0, int((y-p)*sc)); x1 = min(ww, int((x+fw+p)*sc)); y1 = min(hh, int((y+fh+p)*sc)); m[y0:y1, x0:x1] = True
        except Exception: pass
    m[int(hh*(1-caption_frac)):, :] = True   # caption band / subtitle zone
    return m

def window_mask(frames, **kw):      # kw: faces_only=True, boxes=[(l,t,r,b)...] fractions
    ms = []; busy = 0
    for f in frames: ms.append(importance(f, **kw)); busy += bool(importance.busy)
    window_mask.busy = busy > len(frames)/2
    return np.logical_or.reduce(ms) if ms else None

def text_box_size(text, font_px, font_path, pad=0.35):
    from PIL import ImageFont
    f = ImageFont.truetype(font_path, int(font_px)); b = f.getbbox(text); w = b[2]-b[0]; h = b[3]-b[1]
    return int(w*(1+pad*0.3)), int(max(h, font_px*0.9)*1.0+font_px*0.45)   # includes room for underline

def place(mask, box_w, box_h, W, H, margin=0.04, step=3, avoid=(), max_overlap=0.012, prefer=(0.5, 0.18)):
    """mask is at work res; box in video px. returns (x,y,overlap) in video px or None. avoid = list of (x0,y0,x1,y1) already used (video px)."""
    mh, mw = mask.shape; s = mw/W; bw = max(2, int(box_w*s)); bh = max(2, int(box_h*s))
    if bw >= mw*0.9 or bh >= mh*0.5: return None
    ii = cv2.integral(mask.astype(np.uint8)); best = None
    mx = int(W*margin*s); my = int(H*margin*s)
    for y in range(my, mh-bh-my, step):
        for x in range(mx, mw-bw-mx, step):
            ov = (ii[y+bh, x+bw]-ii[y, x+bw]-ii[y+bh, x]+ii[y, x])/float(bw*bh)
            if ov > max_overlap: continue
            cx = (x+bw/2)/mw; cy = (y+bh/2)/mh
            bad = 0
            for (a0, b0, a1, b1) in avoid:
                if x < a1*s and x+bw > a0*s and y < b1*s and y+bh > b0*s: bad = 1; break
            if bad: continue
            # closeness to the preferred anchor (upper middle) + breathing room around the box
            pad = int(bw*0.12); x0 = max(0, x-pad); y0 = max(0, y-pad); x1 = min(mw, x+bw+pad); y1 = min(mh, y+bh+pad)
            ring = (ii[y1, x1]-ii[y0, x1]-ii[y1, x0]+ii[y0, x0])/float(max(1, (x1-x0)*(y1-y0)))
            cost = ov*100+ring*2+abs(cx-prefer[0])*0.6+abs(cy-prefer[1])*0.5
            if best is None or cost < best[0]: best = (cost, x, y, ov)
    if best is None: return None
    return int(best[1]/s), int(best[2]/s), float(best[3])
