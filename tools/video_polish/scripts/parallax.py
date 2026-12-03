"""Parallax for still scenes: a soft depth map (near = 1, far = 0) lets near parts drift further than far parts while the camera slowly moves.
Flat illustrations (stickman on a plain background): the figure/objects are 'near', the background 'far'.
Photographic / painterly scenes: detail and the lower part of the picture count as nearer than smooth areas and the top.
No models, no extra installs: OpenCV + numpy only. The burned-in caption band is kept still."""
import cv2, numpy as np
import layout as LY

class Scene:
    def __init__(self, frame, seed=0, strength=1.0, caption_frac=0.20):
        H, W = frame.shape[:2]; self.H, self.W = H, W; self.cap_y = int(H*(1-caption_frac))
        m = LY.importance(frame, work_w=320, caption_frac=0.0); busy = bool(LY.importance.busy)
        sm = cv2.resize(m.astype(np.float32), (W//4, H//4), interpolation=cv2.INTER_LINEAR)
        if not busy:   # flat art: content (figures, objects) near, plain background far
            d = cv2.GaussianBlur(sm, (0, 0), max(3, W/4/60)); d = np.clip(d*1.3, 0, 1)
        else:          # photo / painting: detail near, low part near, smooth top far
            g = cv2.cvtColor(cv2.resize(frame, (W//4, H//4)), cv2.COLOR_BGR2GRAY).astype(np.float32)
            gx = cv2.Sobel(g, cv2.CV_32F, 1, 0); gy = cv2.Sobel(g, cv2.CV_32F, 0, 1); det = cv2.GaussianBlur(np.hypot(gx, gy), (0, 0), W/4/18)
            det = det/(np.percentile(det, 95)+1e-6); yy = np.linspace(0, 1, H//4, dtype=np.float32)[:, None]*np.ones((1, W//4), np.float32)
            d = np.clip(0.55*np.clip(det, 0, 1)+0.45*yy, 0, 1); d = cv2.GaussianBlur(d, (0, 0), W/4/40)
        d = (d-d.min())/(d.max()-d.min()+1e-6); self.d = cv2.resize(d, (W, H), interpolation=cv2.INTER_CUBIC)-0.5   # centred: far < 0 < near
        rng = np.random.RandomState(seed); self.sx = rng.choice([-1, 1]); self.zoom_in = bool(rng.randint(2)); self.sy = rng.choice([-1, 1])
        self.amp = 0.016*strength; self.zoom = 0.045*strength
        self.xs, self.ys = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
        band = np.clip((np.arange(H)-(self.cap_y-int(H*0.05)))/max(1, int(H*0.05)), 0, 1)[:, None, None]; self.band = band.astype(np.float32)   # 0 above, 1 in captions

    def render(self, frame, u):
        """u in 0..1 across the scene -> frame with camera drift + depth-dependent shift."""
        H, W = self.H, self.W; e = u*u*(3-2*u); z = 1+self.zoom*(e if self.zoom_in else 1-e); k = (2*e-1)*self.sx
        cx, cy = W/2, H/2
        mx = cx+(self.xs-cx)/z - self.amp*W*k*self.d*2; my = cy+(self.ys-cy)/z - self.amp*H*0.5*(2*e-1)*self.sy*self.d*2
        out = cv2.remap(frame, mx.astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        return (out.astype(np.float32)*(1-self.band)+frame.astype(np.float32)*self.band).astype(np.uint8)

def is_still(frames, thr=5.0):
    """True when the scene does not already move (first / middle / last frames nearly identical)."""
    a = [cv2.GaussianBlur(cv2.cvtColor(cv2.resize(f, (160, 90)), cv2.COLOR_BGR2GRAY), (0, 0), 1).astype(np.float32) for f in frames]
    return max(float(np.abs(a[0]-b).mean()) for b in a[1:]) < thr
