# Dresscode Lab — istruzioni per Claude Code

Guardaroba intelligente come **add-on di Home Assistant** (pannello "Guardaroba" nella barra laterale), usato da tablet e telefoni con **Casa Kiosk**.
Lingua dell'interfaccia e delle spiegazioni all'utente: italiano, passo passo.

## Stato attuale (v0.1.0, già funzionante)

- `dresscode_lab/app/main.py`: FastAPI. Capi, look, preferenze per utente HA (header di ingress), meteo da HA, sensore `sensor.dresscode_capi_totali`, immagini in `/media/dresscode`, database in `/data`.
- `dresscode_lab/app/engine.py`: ritaglio dello sfondo con `rembg`. Si adatta alla macchina: `light` (u2netp, Raspberry Pi 4) o `quality` (BiRefNet lite, mini PC con ≥12 GB e ≥6 core). Con `remote_worker_url` delega a un altro computer che esegue lo stesso container (`/worker/cutout`).
- `dresscode_lab/app/static/index.html`: interfaccia stile reel. Armadio a grucce con le foto ritagliate, camerino con look componibile e swipe per slot, Atelier neon per digitalizzare (Casa Kiosk → fotocamera live in https → foto dal sistema → galleria multipla), retro facoltativo, scheda del capo con vista 3D a due facce ruotabile, look salvati, impostazioni.
- Verificato in locale: caricamento, ritaglio reale con u2netp, miniature, colore dominante, interfaccia su tablet 1280×800 e telefono 390×844 senza errori.

## 0.2.x (13/12/2026, installata sul Pi e verificata)

- Scheda del capo con mesh WebGL gonfiata dalla sagoma (modulo V3 in index.html), volume/luci lato server (`engine.volume` → `_v.png`), tocco sul capo = scheda (elimina, modifica, rifai ritaglio).
- Capo indossato (`part` upper/lower/full): `_worn` inquadra la persona con u2netp e usa `u2net_cloth_seg` a **512 px** (convertito una volta in `/data/models/u2net_cloth_seg_dyn.onnx` patchando i byte delle dimensioni; a 768 px il Pi andava in OOM "Killed"). Modelli in `/data/models` (U2NET_HOME forzato in engine.py: s6 non passa le ENV), esclusi dai backup.
- Coda in memoria: `resume_queue` all'avvio riprende i capi "in coda" (seconda volta → ritaglio normale).
- Test in locale con Python 3.12 (winget) e venv nello scratchpad; i download di rembg da Python falliscono per SSL: scaricare i modelli con curl e usare U2NET_HOME.

## Vincoli

- Raspberry Pi 4, **nessun SSH**: tutto si installa dall'interfaccia HA. L'add-on viene compilato **sul dispositivo** dal Dockerfile (niente immagini precompilate per ora). La prima installazione sul Pi richiede 15–30 minuti.
- Frontend con soli percorsi relativi (`api/...`, `img/...`): sotto ingress i percorsi assoluti si rompono.
- In futuro Home Assistant passerà a un **mini PC x86**: tutto deve funzionare su `amd64` senza modifiche, e il motore `auto` deve scegliere da solo `quality`.

## Prossimi passi, in ordine

1. ✅ (13/12/2026) Repository pubblico https://github.com/Kriding360/dresscode-lab-ha, add-on installato sul Pi (slug `e7674bff_dresscode_lab`), nella barra laterale, meteo `weather.forecast_casa`. 0.1.1: token del Supervisor letto anche da `/run/s6/container_environment` (con 0.1.0 il meteo arrivava vuoto). Testo originale: **Pubblicazione**: creare il repository GitHub `dresscode-lab-ha` (pubblico o privato con token) dall'account dell'utente, sostituire `TUO-UTENTE` in `repository.yaml` e `config.yaml`, push. Poi guidare l'utente: Impostazioni → Componenti aggiuntivi → Store → ⋮ → Repository → incolla URL → installa "Dresscode Lab" → Avvia → "Mostra nella barra laterale". Nella Configurazione impostare l'entità meteo reale.
2. ✅ (13/12/2026) Casa Kiosk 0.40.1: `CasaKiosk.capture(json)` → `CaptureActivity` con sagoma, volume/telecomando, timer 3 s, risoluzione massima → `Dresscode.kt` (2048 px, JPEG 92, EXIF) → `dresscodeOnCapture` cercata in tutti i frame (il pannello è un iframe di ingress). Non ancora provato su un dispositivo. Testo originale: **Casa Kiosk**: implementare `KIOSK-BRIDGE.md` nel progetto Casa Kiosk (CameraX, sagoma, tasti volume/telecomando, timer, callback `dresscodeOnCapture`).
3. **Qualità del ritaglio**: dopo il ritaglio, ammorbidire i bordi (alpha matting leggero solo in `quality`), e una schermata "ritocca" con pennello cancella/ripristina sul capo.
4. **Categoria automatica**: classificatore leggero (CLIP ViT-B/32 ONNX) che propone tipo e stagione. Su Pi solo se sotto 3 secondi a capo, altrimenti solo in `quality`/worker.
5. **Profilo** (dalla vecchia app Android): prima configurazione con sesso (filtra le voci esclusive), gusti e palette, armocromia (fotocamera + luci diverse, saltabile), temi Aurora/Notte/Arcade/Studio.
6. **Assistente**: servizio/endpoint `suggest` lato server, notifica del mattino con l'outfit, frase vocale "Jarvis, cosa mi metto oggi?" (intent personalizzato che chiama l'API).
7. **Mini PC (motore `quality`)**:
   - 3D vero: da `captureVideo` di Casa Kiosk estrarre 8–16 fotogrammi, ritagliarli e mostrare il capo ruotabile a 360° (sequenza di immagini, leggera anche sul tablet);
   - mappa di profondità (Depth Anything small) per dare volume ai capi nel camerino (rilievo con WebGL);
   - scansione della persona in posa: segmentazione sopra/sotto/scarpe in un'unica foto;
   - suggerimenti con il modello locale dell'assistente vocale.

## Regole di lavoro

- Ogni modifica: aumentare `version` in `config.yaml`, aggiornare `CHANGELOG.md`, spiegare all'utente come aggiornare dall'interfaccia (Componenti aggiuntivi → Dresscode Lab → Aggiorna; se non compare: Store → ⋮ → Verifica aggiornamenti).
- Mai rompere i dati salvati: migrazioni SQLite con `ALTER TABLE` in avvio, mai cancellare `/media/dresscode`.
- Target touch ≥ 44 px, funzionare su tablet 10" orizzontale e telefono verticale, tema chiaro/scuro.
- Test locale: `DL_DATA=/tmp/d DL_MEDIA=/tmp/m python -m uvicorn main:app --port 8099` dalla cartella `app`.
