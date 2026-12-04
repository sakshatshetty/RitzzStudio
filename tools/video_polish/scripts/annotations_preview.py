"""Contact sheet of annotations.json drawn on the scene images, for a quick human check.
usage: python annotations_preview.py annotations.json images_dir out.png [--cols 4] [--width 480]"""
import argparse, glob, json, os, re, sys
import cv2, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import annotations as AN

ap = argparse.ArgumentParser(); ap.add_argument('ann'); ap.add_argument('images'); ap.add_argument('out'); ap.add_argument('--cols', type=int, default=4); ap.add_argument('--width', type=int, default=480)
a = ap.parse_args(); data = AN.load(a.ann); tiles = []
for sid, ent in sorted(data['scenes'].items()):
    items = ent.get('items', [])
    if not items and not ent.get('faces'): continue
    hits = [p for p in glob.glob(os.path.join(a.images, sid+'.*')) if p.lower().endswith(('.png', '.jpg', '.jpeg'))]
    if not hits: print('missing image for', sid); continue
    img = cv2.imread(hits[0]); s = a.width/img.shape[1]; img = cv2.resize(img, None, fx=s, fy=s); h, w = img.shape[:2]
    for (fl, ft, fr_, fb) in ent.get('faces', []): cv2.rectangle(img, (int(fl*w), int(ft*h)), (int(fr_*w), int(fb*h)), (0, 200, 0), 2)     # green = keep text off
    for it in items:
        t = it['type']
        if t == 'arrow':
            tx, ty = int(it['target'][0]*w), int(it['target'][1]*h)
            vx, vy = {'left': (-1, 0), 'right': (1, 0), 'top': (0, -1), 'bottom': (0, 1), 'top-left': (-1, -1), 'top-right': (1, -1), 'bottom-left': (-1, 1), 'bottom-right': (1, 1)}.get(it.get('from'), (-1, 1))
            n = np.hypot(vx, vy); tail = (int(tx+vx/n*h*0.22), int(ty+vy/n*h*0.22))
            cv2.arrowedLine(img, tail, (tx, ty), (255, 255, 255), 6, cv2.LINE_AA, tipLength=0.3); cv2.arrowedLine(img, tail, (tx, ty), (42, 64, 200), 3, cv2.LINE_AA, tipLength=0.3)
            cv2.circle(img, (tx, ty), 4, (0, 255, 255), -1, cv2.LINE_AA)
        elif t == 'popup':
            r = it['region']; p0 = (int(r[0]*w), int(r[1]*h)); p1 = (int(r[2]*w), int(r[3]*h))
            cv2.rectangle(img, p0, p1, (255, 255, 255), 4); cv2.rectangle(img, p0, p1, (200, 120, 0), 2)
        else:
            zx, zy = AN.ZONES.get(it.get('zone'), (0.5, 0.18)); txt = it['text'].upper(); (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
            x0 = int(min(max(4, zx*w-tw/2), w-tw-4)); y0 = int(zy*h)
            cv2.rectangle(img, (x0-4, y0-th-4), (x0+tw+4, y0+6), (30, 30, 30), -1); cv2.putText(img, txt, (x0, y0), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2, cv2.LINE_AA)
    cap = np.full((26, w, 3), 245, np.uint8); labels = (", ".join(f"{i['type']}:{i['phrase']}" for i in items) or "faces only")[:70]
    cv2.putText(cap, f'{sid}  {labels}', (4, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (20, 20, 20), 1, cv2.LINE_AA); tiles.append(np.vstack([cap, img]))
if not tiles: print('no annotated scenes'); sys.exit(0)
hh = max(t.shape[0] for t in tiles); ww = tiles[0].shape[1]; rows = []
tiles = [np.vstack([t, np.full((hh-t.shape[0], ww, 3), 245, np.uint8)]) if t.shape[0] < hh else t for t in tiles]
while len(tiles) % a.cols: tiles.append(np.full_like(tiles[0], 245))
for i in range(0, len(tiles), a.cols): rows.append(np.hstack(tiles[i:i+a.cols]))
cv2.imwrite(a.out, np.vstack(rows)); print(f'wrote {a.out} ({len(tiles)} tiles)')
