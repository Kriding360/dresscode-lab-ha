"""Motore di digitalizzazione dei capi.

Sceglie da solo quanto spingere in base alla macchina:
- light   -> Raspberry Pi 4: modello u2netp (veloce, ~5 MB), foto a 1280 px
- quality -> mini PC / PC: modello BiRefNet lite (bordi molto più puliti), foto a 2048 px
- remote  -> se è impostato remote_worker_url, il ritaglio lo fa un altro computer
             che esegue lo stesso container in modalità worker.
"""
import io
import os

# modelli scaricati in /data (persistente): con s6-overlay le ENV del Dockerfile non arrivano al programma,
# e in /root/.u2net verrebbero riscaricati (170 MB per i vestiti) a ogni aggiornamento
if os.path.isdir("/data") and not os.environ.get("U2NET_HOME", "").startswith("/data"):
    os.environ["U2NET_HOME"] = "/data/models"

import httpx
import numpy as np
from PIL import Image, ImageChops, ImageFilter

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
        self._cloth_session = None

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

    def _cloth(self):
        """Modello che separa i vestiti dalla persona (sopra / sotto / abito intero), ~170 MB.
        Usato a 512x512 invece di 768x768 e senza "arena" di memoria: picco ~440 MB invece di ~1,9 GB
        (a 768 il Raspberry con Home Assistant finiva la RAM e il sistema chiudeva l'add-on)."""
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.enable_cpu_mem_arena = False
        so.enable_mem_pattern = False
        so.intra_op_num_threads = min(4, os.cpu_count() or 2)
        return ort.InferenceSession(str(cloth_model()), so, providers=["CPUExecutionProvider"])

    # ---- API usata dalla coda ----
    def cutout(self, raw: bytes, part: str = ""):
        """part: "" = capo fotografato da solo (steso o appeso); "upper"/"lower"/"full" = capo indossato da una persona."""
        if self.remote:
            r = httpx.post(f"{self.remote}/worker/cutout", files={"photo": ("p.jpg", raw, "image/jpeg")},
                           data={"part": part}, timeout=180)
            r.raise_for_status()
            return r.content, r.headers.get("X-Dominant-Color", "#888888")
        return self.cutout_local(raw, part)

    def cutout_local(self, raw: bytes, part: str = ""):
        from rembg import remove
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        out = None
        if part in WORN_PARTS:
            out = self._worn(im, part)
        if out is None:   # capo da solo, oppure il modello dei vestiti non ha trovato niente
            out = remove(im, session=self._get(), post_process_mask=True)
        out = tidy(out)
        buf = io.BytesIO()
        out.save(buf, "PNG", optimize=False)
        return buf.getvalue(), dominant(out)

    def _worn(self, im: Image.Image, part: str):
        """Ritaglia SOLO il capo indossato.
        1) trova la persona col ritaglio normale e la inquadra (il modello dei vestiti funziona solo se la persona
           riempie la foto); 2) legge le probabilità delle classi (1 sopra, 2 sotto, 3 abito intero) e le ingrandisce
           in modo morbido (rembg ingrandisce l'indice di classe e crea false righe tra una classe e l'altra)."""
        import numpy as np
        from rembg import remove
        W, H = im.size
        person = remove(im, session=self._get(), only_mask=True)
        box = person.point(lambda v: 255 if v > 127 else 0).getbbox()
        if box and (box[2] - box[0]) * (box[3] - box[1]) > W * H * 0.03:
            px, py = int((box[2] - box[0]) * 0.06) + 8, int((box[3] - box[1]) * 0.04) + 8
            box = (max(0, box[0] - px), max(0, box[1] - py), min(W, box[2] + px), min(H, box[3] + py))
        else:
            box = (0, 0, W, H)
        crop = im.crop(box)
        sess = self._cloth()   # caricato ogni volta e poi liberato: non tiene 180 MB occupati quando non serve
        try:
            x = np.asarray(crop.resize((CLOTH_SIZE, CLOTH_SIZE), Image.Resampling.LANCZOS), np.float32)
            x = x / max(float(x.max()), 1e-6)
            x = (x - (0.485, 0.456, 0.406)) / (0.229, 0.224, 0.225)
            z = sess.run(None, {sess.get_inputs()[0].name: x.transpose(2, 0, 1)[None].astype(np.float32)})[0][0]
        finally:
            del sess
        e = np.exp(z - z.max(0, keepdims=True))
        p = e / e.sum(0, keepdims=True)
        cls = {"upper": (1, 3), "lower": (2,), "full": (1, 2, 3)}[part]
        prob = sum(p[c] for c in cls)
        mc = Image.fromarray((np.clip(prob, 0, 1) * 255).astype(np.uint8), "L").resize(crop.size, Image.Resampling.BILINEAR)
        # dentro la persona soltanto: niente pezzi di divano o di sfondo scambiati per stoffa
        mc = ImageChops.multiply(mc, person.crop(box).point(lambda v: 255 if v > 60 else 0))
        mc = mc.point(lambda v: 255 if v > 127 else 0)
        if not mc.getbbox():
            return None
        # chiusura dei buchi piccoli e bordo sfumato di un pixel
        mc = mc.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5)).filter(ImageFilter.GaussianBlur(1.2))
        m = Image.new("L", im.size, 0)
        m.paste(mc, box[:2])
        out = im.convert("RGBA")
        out.putalpha(m)
        return out


WORN_PARTS = ("upper", "lower", "full")
CLOTH_SIZE = 512


def _varint(b, i):
    r = sh = 0
    while True:
        c = b[i]
        i += 1
        r |= (c & 0x7F) << sh
        sh += 7
        if c < 0x80:
            return r, i


def _fields(b, start, end):
    """Campi di un messaggio protobuf: (numero, inizio, fine) del contenuto (solo quelli a lunghezza)."""
    i = start
    while i < end:
        key, i = _varint(b, i)
        wt = key & 7
        if wt == 0:
            _, i = _varint(b, i)
        elif wt == 1:
            i += 8
        elif wt == 5:
            i += 4
        elif wt == 2:
            n, i = _varint(b, i)
            yield key >> 3, i, i + n
            i += n
        else:
            raise ValueError("protobuf inatteso")


def cloth_model():
    """Il modello dei vestiti con altezza e larghezza libere (l'originale accetta solo 768x768).
    Conversione fatta una volta: nei dim 2 e 3 di ingresso e uscita "dim_value 768" (08 80 06) diventa
    "dim_param h/w" (12 01 68): stessi byte, quindi nessuna lunghezza da ricalcolare. Niente pacchetto onnx."""
    home = os.environ.get("U2NET_HOME") or os.path.expanduser("~/.u2net")
    out = os.path.join(home, "u2net_cloth_seg_dyn.onnx")
    if os.path.exists(out):
        return out
    from rembg.sessions.u2net_cloth_seg import Unet2ClothSession
    src = Unet2ClothSession.download_models()
    b = bytearray(open(src, "rb").read())
    done = 0
    for f, gs, ge in _fields(b, 0, len(b)):
        if f != 7:                      # ModelProto.graph
            continue
        for g, vs, ve in _fields(b, gs, ge):
            if g not in (11, 12):       # GraphProto.input / output
                continue
            for t, ts, te in _fields(b, vs, ve):
                if t != 2:              # ValueInfoProto.type
                    continue
                for tt, tts, tte in _fields(b, ts, te):
                    if tt != 1:         # TypeProto.tensor_type
                        continue
                    for sh, ss, se in _fields(b, tts, tte):
                        if sh != 2:     # Tensor.shape
                            continue
                        dims = [(ds, de) for d, ds, de in _fields(b, ss, se) if d == 1]
                        for k, letter in ((2, b"h"), (3, b"w")):
                            if len(dims) == 4 and bytes(b[dims[k][0]:dims[k][1]]) == b"\x08\x80\x06":
                                b[dims[k][0]:dims[k][1]] = b"\x12\x01" + letter
                                done += 1
    if done < 4:
        raise RuntimeError(f"modello dei vestiti inatteso ({done} dimensioni convertite)")
    with open(out + ".tmp", "wb") as fh:
        fh.write(b)
    os.replace(out + ".tmp", out)
    os.remove(src)                       # l'originale non serve più: 176 MB in meno
    print("Modello dei vestiti pronto (dimensione libera, 512 px)", flush=True)
    return out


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


def volume(im: Image.Image) -> Image.Image:
    """Dà volume al capo ritagliato ("gonfia la sagoma"): rilievo calcolato dalla distanza dal bordo, luce dall'alto a
    sinistra, un filo di riflesso. Fatto una volta sul server: armadio e camerino sembrano 3D anche su Echo Show."""
    try:
        import cv2
        import numpy as np
        a = np.array(im.getchannel("A"))
        m = (a > 127).astype(np.uint8)
        if m.sum() < 100:
            return im
        d = cv2.distanceTransform(m, cv2.DIST_L2, 5)
        r = max(3.0, float(d.max()) * 0.55)
        u = np.clip(d / r, 0, 1)
        h = np.sqrt(1 - (1 - u) ** 2) * r * 0.55
        h = cv2.GaussianBlur(h.astype(np.float32), (0, 0), 1.6)
        gy, gx = np.gradient(h)
        n = np.dstack([-gx, -gy, np.ones_like(h)])
        n /= np.linalg.norm(n, axis=2, keepdims=True)
        light = np.array([-0.35, -0.55, 0.85], np.float32)
        light /= np.linalg.norm(light)
        half = light + np.array([0, 0, 1], np.float32)
        half /= np.linalg.norm(half)
        diff = np.clip((n * light).sum(2), 0, 1)
        k = 0.64 + 0.48 * diff                      # al centro (piatto) circa 1: i colori restano quelli veri
        spec = np.clip((n * half).sum(2), 0, 1) ** 32 * 0.10
        rgb = np.array(im.convert("RGB"), np.float32)
        out = np.clip(rgb * k[..., None] + 255 * spec[..., None], 0, 255).astype(np.uint8)
        res = Image.fromarray(out, "RGB").convert("RGBA")
        res.putalpha(im.getchannel("A"))
        return res
    except Exception as e:   # mai bloccare un capo per l'effetto
        print(f"volume non applicato: {e}", flush=True)
        return im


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
