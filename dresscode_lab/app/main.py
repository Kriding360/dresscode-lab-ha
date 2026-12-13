"""Dresscode Lab - backend dell'add-on Home Assistant.

Lo stesso codice gira in due modi:
- come add-on (pannello Guardaroba, dati in /data e /media/dresscode)
- come "worker" su un PC/mini PC più potente: espone /worker/cutout e
  l'add-on sul Raspberry gli delega il ritaglio (opzione remote_worker_url).
"""
import asyncio
import io
import json
import os
import sqlite3
import time
import uuid
from pathlib import Path

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps

import engine

DATA = Path(os.environ.get("DL_DATA", "/data"))
MEDIA = Path(os.environ.get("DL_MEDIA", "/media/dresscode"))
STATIC = Path(__file__).parent / "static"
DATA.mkdir(parents=True, exist_ok=True)
MEDIA.mkdir(parents=True, exist_ok=True)


def options() -> dict:
    p = DATA / "options.json"
    try:
        return json.loads(p.read_text())
    except Exception:
        return {"weather_entity": "weather.forecast_casa", "engine": "auto", "remote_worker_url": ""}


OPT = options()
ENGINE = engine.Engine(OPT.get("engine", "auto"), OPT.get("remote_worker_url") or "")
def supervisor_token():
    # s6-overlay v3 (immagini base di HA) può non passare le variabili del container al CMD: le tiene in questi file
    t = os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HASSIO_TOKEN")
    for f in ("/run/s6/container_environment/SUPERVISOR_TOKEN", "/var/run/s6/container_environment/SUPERVISOR_TOKEN"):
        if not t and os.path.exists(f):
            t = open(f).read().strip()
    print("Token di Home Assistant: " + ("trovato" if t else "MANCANTE, niente meteo né sensore"), flush=True)
    return t


TOKEN = supervisor_token()
HA = "http://supervisor/core/api"

# ---------- database ----------
db = sqlite3.connect(DATA / "dresscode.db", check_same_thread=False)
db.row_factory = sqlite3.Row
db.executescript(
    """
CREATE TABLE IF NOT EXISTS items(
  id TEXT PRIMARY KEY, owner TEXT, name TEXT, kind TEXT, slot TEXT, cat TEXT,
  season TEXT DEFAULT 'tutto', color TEXT, front TEXT, back TEXT, original TEXT,
  favorite INTEGER DEFAULT 0, worn INTEGER DEFAULT 0, status TEXT DEFAULT 'ready',
  created REAL);
CREATE TABLE IF NOT EXISTS looks(
  id TEXT PRIMARY KEY, owner TEXT, name TEXT, tags TEXT, slots TEXT,
  favorite INTEGER DEFAULT 0, created REAL);
CREATE TABLE IF NOT EXISTS prefs(owner TEXT PRIMARY KEY, data TEXT);
"""
)
# migrazioni: solo colonne nuove, mai cancellare dati
_cols = {r[1] for r in db.execute("PRAGMA table_info(items)")}
if "part" not in _cols:   # 0.2.0: "" capo da solo, "upper"/"lower"/"full" capo indossato
    db.execute("ALTER TABLE items ADD COLUMN part TEXT DEFAULT ''")
    db.commit()

KINDS = {  # tipo -> (slot nel camerino, categoria armadio)
    "cappotto": ("outer", "capispalla"), "giacca": ("outer", "capispalla"), "giubbotto": ("outer", "capispalla"),
    "felpa": ("top", "felpe"), "maglione": ("top", "maglie"), "tshirt": ("top", "maglie"),
    "camicia": ("top", "maglie"), "polo": ("top", "maglie"),
    "pantaloni": ("bottom", "pantaloni"), "jeans": ("bottom", "pantaloni"), "bermuda": ("bottom", "pantaloni"),
    "gonna": ("bottom", "pantaloni"),
    "sneakers": ("shoes", "scarpe"), "stivali": ("shoes", "scarpe"), "scarpe": ("shoes", "scarpe"),
    "berretto": ("hat", "accessori"), "cappello": ("hat", "accessori"), "sciarpa": ("neck", "accessori"),
    "borsa": ("acc", "accessori"), "occhiali": ("acc", "accessori"), "orologio": ("acc", "accessori"),
    "cintura": ("acc", "accessori"),
}

app = FastAPI(title="Dresscode Lab")
queue: asyncio.Queue = asyncio.Queue()


def owner(req: Request) -> str:
    return req.headers.get("X-Remote-User-Id", "locale")


def row(r: sqlite3.Row) -> dict:
    return dict(r)


# ---------- coda dei ritagli ----------
async def worker():
    loop = asyncio.get_running_loop()
    while True:
        item_id, side, raw, part = await queue.get()
        try:
            png, color = await loop.run_in_executor(None, ENGINE.cutout, raw, part)
            # nome nuovo a ogni ritaglio: le immagini hanno una cache lunga, un ritaglio rifatto deve comparire subito
            for old in list(MEDIA.glob(f"{item_id}_{side}*.png")) + list(MEDIA.glob(f"{item_id}_{side}*_t.webp")):
                old.unlink(missing_ok=True)
            name = f"{item_id}_{side}{int(time.time())}.png"
            (MEDIA / name).write_bytes(png)                       # piatto: texture del 3D nella scheda
            vol = await loop.run_in_executor(None, engine.volume, Image.open(io.BytesIO(png)).convert("RGBA"))
            vol.save(MEDIA / name.replace(".png", "_v.png"))       # con volume: camerino
            thumb = vol.copy()
            thumb.thumbnail((360, 360))
            thumb.save(MEDIA / name.replace(".png", "_t.webp"), "WEBP", quality=82)   # con volume: grucce
            col = "front" if side == "front" else "back"
            db.execute(f"UPDATE items SET {col}=?, color=COALESCE(color,?), status='ready' WHERE id=?", (name, color, item_id))
            db.commit()
        except Exception as e:  # il capo resta visibile con l'errore, non si perde la foto
            db.execute("UPDATE items SET status=? WHERE id=?", (f"errore: {e}", item_id))
            db.commit()
        finally:
            queue.task_done()
            await publish_sensors()


async def resume_queue():
    """La coda è in memoria: dopo un riavvio i capi rimasti "in coda" ripartono dalle foto originali.
    Se un capo era già stato ripreso una volta (l'add-on si è fermato di nuovo su di lui) si usa il ritaglio normale."""
    for r in db.execute("SELECT id, original, part, status FROM items WHERE status LIKE 'in coda%'").fetchall():
        orig = MEDIA / (r["original"] or "")
        if not r["original"] or not orig.exists():
            db.execute("UPDATE items SET status='errore: foto originale mancante' WHERE id=?", (r["id"],))
            continue
        again = r["status"] == "in coda · ripreso"
        part = "" if again else (r["part"] or "")
        db.execute("UPDATE items SET status=?, part=? WHERE id=?", ("in coda · senza modello vestiti" if again else "in coda · ripreso", part, r["id"]))
        await queue.put((r["id"], "front", orig.read_bytes(), part))
        back = MEDIA / f"{r['id']}_origback.jpg"
        if back.exists():
            await queue.put((r["id"], "back", back.read_bytes(), part))
        print(f"Ripreso il ritaglio di {r['id']}" + (" (ritaglio normale)" if again else ""), flush=True)
    db.commit()


@app.on_event("startup")
async def startup():
    await resume_queue()
    asyncio.create_task(worker())
    asyncio.create_task(publish_sensors())
    asyncio.get_running_loop().run_in_executor(None, ENGINE.warmup)


# ---------- Home Assistant ----------
async def ha_get(path: str):
    if not TOKEN:
        return None
    async with httpx.AsyncClient(timeout=5) as c:
        try:
            r = await c.get(f"{HA}{path}", headers={"Authorization": f"Bearer {TOKEN}"})
        except Exception as e:
            print(f"Home Assistant non raggiungibile ({path}): {e}", flush=True)
            return None
        if r.status_code != 200:
            print(f"Home Assistant {path}: HTTP {r.status_code}", flush=True)
            return None
        return r.json()


async def publish_sensors():
    if not TOKEN:
        return
    n = db.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            await c.post(f"{HA}/states/sensor.dresscode_capi_totali",
                         headers={"Authorization": f"Bearer {TOKEN}"},
                         json={"state": n, "attributes": {"friendly_name": "Dresscode capi", "icon": "mdi:hanger"}})
    except Exception:
        pass


@app.get("/api/context")
async def context(req: Request):
    st = await ha_get(f"/states/{OPT.get('weather_entity')}")
    weather = None
    if st:
        a = st.get("attributes", {})
        weather = {"condition": st.get("state"), "temp": a.get("temperature"), "unit": a.get("temperature_unit", "°C")}
    return {
        "user": req.headers.get("X-Remote-User-Display-Name") or req.headers.get("X-Remote-User-Name") or "",
        "weather": weather,
        "engine": ENGINE.describe(),
        "queue": queue.qsize(),
    }


# ---------- capi ----------
@app.get("/api/items")
def list_items(req: Request):
    rows = db.execute("SELECT * FROM items WHERE owner=? ORDER BY created DESC", (owner(req),)).fetchall()
    return [row(r) for r in rows]


def read_image(data: bytes) -> bytes:
    """Raddrizza secondo EXIF e ridimensiona: il Raspberry ringrazia."""
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    im.thumbnail((ENGINE.max_side, ENGINE.max_side))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=92)
    return out.getvalue()


def worn_part(kind: str, worn: str) -> str:
    """Capo indossato: quale parte del corpo ritagliare. "" = capo fotografato da solo."""
    if worn not in ("1", "true", "si"):
        return ""
    slot = KINDS.get(kind, ("top", "maglie"))[0]
    return {"top": "upper", "outer": "upper", "bottom": "lower"}.get(slot, "")


@app.post("/api/items")
async def add_item(req: Request, photo: UploadFile = File(...), name: str = Form("Nuovo capo"),
                   kind: str = Form("tshirt"), season: str = Form("tutto"), worn: str = Form("0")):
    raw = read_image(await photo.read())
    iid = uuid.uuid4().hex[:12]
    orig = f"{iid}_orig.jpg"
    (MEDIA / orig).write_bytes(raw)
    slot, cat = KINDS.get(kind, ("top", "maglie"))
    part = worn_part(kind, worn)
    db.execute("INSERT INTO items(id,owner,name,kind,slot,cat,season,original,status,created,part) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (iid, owner(req), name, kind, slot, cat, season, orig, "in coda", time.time(), part))
    db.commit()
    await queue.put((iid, "front", raw, part))
    return {"id": iid, "position": queue.qsize()}


@app.post("/api/items/{iid}/back")
async def add_back(iid: str, photo: UploadFile = File(...)):
    r = db.execute("SELECT part FROM items WHERE id=?", (iid,)).fetchone()
    if not r:
        raise HTTPException(404)
    raw = read_image(await photo.read())
    (MEDIA / f"{iid}_origback.jpg").write_bytes(raw)
    db.execute("UPDATE items SET status='in coda' WHERE id=?", (iid,))
    db.commit()
    await queue.put((iid, "back", raw, r["part"] or ""))
    return {"ok": True}


@app.post("/api/items/{iid}/recut")
async def recut(iid: str, req: Request):
    """Rifà il ritaglio dalle foto originali, per esempio "era indossato: tieni solo il capo"."""
    r = db.execute("SELECT kind, original FROM items WHERE id=?", (iid,)).fetchone()
    if not r or not r["original"] or not (MEDIA / r["original"]).exists():
        raise HTTPException(404, "foto originale non trovata")
    body = await req.json()
    part = worn_part(r["kind"], "1" if body.get("worn") else "0")
    db.execute("UPDATE items SET part=?, status='in coda' WHERE id=?", (part, iid))
    db.commit()
    await queue.put((iid, "front", (MEDIA / r["original"]).read_bytes(), part))
    back = MEDIA / f"{iid}_origback.jpg"
    if back.exists():
        await queue.put((iid, "back", back.read_bytes(), part))
    return {"ok": True, "part": part, "position": queue.qsize()}


@app.get("/api/items/{iid}")
def get_item(iid: str):
    r = db.execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone()
    if not r:
        raise HTTPException(404)
    return row(r)


@app.patch("/api/items/{iid}")
async def edit_item(iid: str, req: Request):
    body = await req.json()
    allowed = {k: v for k, v in body.items() if k in {"name", "kind", "season", "favorite", "worn"}}
    if "kind" in allowed:
        allowed["slot"], allowed["cat"] = KINDS.get(allowed["kind"], ("top", "maglie"))
    if allowed:
        sets = ",".join(f"{k}=?" for k in allowed)
        db.execute(f"UPDATE items SET {sets} WHERE id=?", (*allowed.values(), iid))
        db.commit()
    return get_item(iid)


@app.delete("/api/items/{iid}")
async def del_item(iid: str):
    db.execute("DELETE FROM items WHERE id=?", (iid,))
    db.commit()
    for f in MEDIA.glob(f"{iid}_*"):
        f.unlink(missing_ok=True)
    await publish_sensors()
    return {"ok": True}


# ---------- look ----------
@app.get("/api/looks")
def list_looks(req: Request):
    rows = db.execute("SELECT * FROM looks WHERE owner=? ORDER BY created DESC", (owner(req),)).fetchall()
    return [{**row(r), "slots": json.loads(r["slots"])} for r in rows]


@app.post("/api/looks")
async def add_look(req: Request):
    b = await req.json()
    lid = uuid.uuid4().hex[:12]
    db.execute("INSERT INTO looks VALUES(?,?,?,?,?,0,?)",
               (lid, owner(req), b.get("name") or "Look", b.get("tags", ""), json.dumps(b.get("slots", {})), time.time()))
    for iid in b.get("slots", {}).values():
        if iid:
            db.execute("UPDATE items SET worn=worn+1 WHERE id=?", (iid,))
    db.commit()
    return {"id": lid}


@app.delete("/api/looks/{lid}")
def del_look(lid: str):
    db.execute("DELETE FROM looks WHERE id=?", (lid,))
    db.commit()
    return {"ok": True}


# ---------- preferenze per utente ----------
@app.get("/api/prefs")
def get_prefs(req: Request):
    r = db.execute("SELECT data FROM prefs WHERE owner=?", (owner(req),)).fetchone()
    return json.loads(r["data"]) if r else {}


@app.put("/api/prefs")
async def put_prefs(req: Request):
    db.execute("INSERT OR REPLACE INTO prefs VALUES(?,?)", (owner(req), json.dumps(await req.json())))
    db.commit()
    return {"ok": True}


# ---------- file immagine ----------
@app.get("/img/{name}")
def img(name: str):
    p = (MEDIA / name).resolve()
    if MEDIA.resolve() not in p.parents or not p.exists():
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "max-age=31536000, immutable"})


# ---------- modalità worker (PC / mini PC) ----------
@app.post("/worker/cutout")
async def worker_cutout(photo: UploadFile = File(...), part: str = Form("")):
    loop = asyncio.get_running_loop()
    png, color = await loop.run_in_executor(None, ENGINE.cutout_local, await photo.read(), part)
    return Response(png, media_type="image/png", headers={"X-Dominant-Color": color})


@app.get("/worker/info")
def worker_info():
    return ENGINE.describe()


# ---------- interfaccia ----------
@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=STATIC), name="static")
