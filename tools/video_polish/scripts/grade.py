"""Colour grade + gradient overlay presets (ffmpeg filter graphs)."""
import numpy as np
from PIL import Image
PRESETS = {
 'warm_cinematic': dict(chain="curves=all='0/0.035 0.25/0.22 0.5/0.5 0.75/0.8 1/0.975',colorbalance=rs=0.02:bs=-0.03:rm=0.05:gm=0.01:bm=-0.04:rh=0.06:gh=0.02:bh=-0.05,eq=saturation=1.08:contrast=1.05",
                        grad=('#ffb36b', '#27425f'), angle='diag', opacity=0.30, vignette=True, grain=5),
 'teal_orange': dict(chain="curves=all='0/0.02 0.3/0.27 0.7/0.76 1/0.98',colorbalance=rs=-0.05:gs=0.01:bs=0.08:rm=0.0:bm=0.02:rh=0.08:gh=0.02:bh=-0.08,eq=saturation=1.12:contrast=1.07",
                     grad=('#1e8a9a', '#ff9a4d'), angle='diag', opacity=0.34, vignette=True, grain=5),
 'vintage_history': dict(chain="curves=all='0/0.07 0.3/0.3 0.7/0.76 1/0.95',colorbalance=rs=0.04:bs=-0.06:rm=0.06:gm=0.02:bm=-0.07:rh=0.07:bh=-0.08,eq=saturation=0.82:contrast=1.04",
                         grad=('#e0a44c', '#4a2f1d'), angle='vert', opacity=0.34, vignette=True, grain=9),
 'cool_documentary': dict(chain="curves=all='0/0.03 0.5/0.5 1/0.97',colorbalance=rs=-0.03:bs=0.05:rm=-0.02:bm=0.04:rh=0.0:bh=0.03,eq=saturation=0.95:contrast=1.06",
                           grad=('#7fb4d6', '#14263d'), angle='vert', opacity=0.3, vignette=True, grain=4),
 'natural_pop': dict(chain="curves=all='0/0.02 0.5/0.52 1/0.98',eq=saturation=1.1:contrast=1.04",
                      grad=('#ffd9a0', '#5d7fa6'), angle='diag', opacity=0.22, vignette=True, grain=3),
}
def _rgb(h): h = h.lstrip('#'); return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))
def gradient_png(path, w, h, c0, c1, angle='diag'):
    x = np.linspace(0, 1, w)[None, :]; y = np.linspace(0, 1, h)[:, None]
    t = (x*0.55+y*0.45) if angle == 'diag' else y+0*x
    a = np.array(_rgb(c0), np.float32); b = np.array(_rgb(c1), np.float32)
    img = (a[None, None, :]*(1-t[..., None])+b[None, None, :]*t[..., None]).astype(np.uint8); Image.fromarray(img).save(path)
def filter_graph(preset, strength=1.0, grain=0):
    p = PRESETS[preset]; op = max(0, min(1, p['opacity']*strength)); gr = p['grain'] if grain is None else grain
    parts = ["[0:v]format=gbrp," + p['chain'] + "[g]", "[1:v]format=gbrp[gr]", f"[g][gr]blend=all_mode=softlight:all_opacity={op:.3f}[b]"]
    tail = "[b]" + ("vignette=PI/6," if p['vignette'] else "") + (f"noise=alls={gr}:allf=t," if gr else "") + "format=yuv420p[v]"
    return ';'.join(parts+[tail])
