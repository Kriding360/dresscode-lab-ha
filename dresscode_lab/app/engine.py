"""Motore di digitalizzazione dei capi.

Sceglie da solo quanto spingere in base alla macchina:
- light   -> Raspberry Pi 4: modello u2netp (veloce, ~5 MB), foto a 1280 px
- quality -> mini PC / PC: modello BiRefNet lite (bordi molto più puliti), foto a 2048 px
- remote  -> se è impostato remote_worker_url, il ritaglio lo fa un altro computer
             che esegue lo stesso container in modalità worker.
"""
import io
import os

import httpx
from PIL import Image

MODELS = {"light": "u2netp", "quality": "birefnet-general-lite"}


def ram_gb() -> float:
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal"):
                    return int(line.split()[1]) / 1024 / 1024
    except Exception:
        pass
    return 4.0


class Engine:
    def __init__(self, mode: str = "auto", remote: str = ""):
        self.remote = remote.rstrip("/")
        cpus = os.cpu_count() or 4
        if mode == "auto":
            mode = "quality" if (ram_gb() >= 12 and cpus >= 6) else "light"
        self.mode = mode
        self.model = MODELS[mode]
        self.max_side = 2048 if mode == "quality" else 1280
        self._session = None

    def describe(self) -> dict:
        return {"mode": "remote" if self.remote else self.mode, "model": self.model,
                "remote": self.remote or None, "cpus": os.cpu_count(), "ram_gb": round(ram_gb(), 1)}

    def warmup(self):
        if not self.remote:
            try:
                self._get()
            except Exception:
                pass

    def _get(self):
        if self._session is None:
            from rembg import new_session  # import lento: solo quando serve
            self._session = new_session(self.model)
        return self._session

    # ---- API usata dalla coda ----
    def cutout(self, raw: bytes):
        if self.remote:
            r = httpx.post(f"{self.remote}/worker/cutout", files={"photo": ("p.jpg", raw, "image/jpeg")}, timeout=120)
            r.raise_for_status()
            return r.content, r.headers.get("X-Dominant-Color", "#888888")
        return self.cutout_local(raw)

    def cutout_local(self, raw: bytes):
        from rembg import remove
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        out = remove(im, session=self._get(), post_process_mask=True)
        out = tidy(out)
        buf = io.BytesIO()
        out.save(buf, "PNG", optimize=False)
        return buf.getvalue(), dominant(out)


def tidy(im: Image.Image) -> Image.Image:
    """Ritaglia attorno al capo e lascia un margine uniforme: tutti i capi
    finiscono centrati allo stesso modo sulle grucce e nel camerino."""
    a = im.getchannel("A").point(lambda v: 255 if v > 24 else 0)
    box = a.getbbox()
    if not box:
        return im
    im = im.crop(box)
    w, h = im.size
    pad = int(max(w, h) * 0.04)
    canvas = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    canvas.paste(im, (pad, pad), im)
    return canvas


def dominant(im: Image.Image) -> str:
    small = im.copy()
    small.thumbnail((64, 64))
    px = [p[:3] for p in small.getdata() if p[3] > 200]
    if not px:
        return "#888888"
    q = Image.new("RGB", (len(px), 1))
    q.putdata(px)
    q = q.quantize(colors=4)
    pal = q.getpalette()
    counts = sorted(q.getcolors(), reverse=True)
    i = counts[0][1]
    r, g, b = pal[i * 3:i * 3 + 3]
    return f"#{r:02x}{g:02x}{b:02x}"
