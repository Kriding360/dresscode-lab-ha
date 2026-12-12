# Dresscode Lab

Digitalizza i tuoi capi con la fotocamera, li trovi appesi nell'armadio e componi i look con uno swipe.

## Configurazione

- **weather_entity**: l'entità meteo di casa (es. `weather.forecast_casa`). Serve per avvisi e suggerimenti.
- **engine**: `auto` sceglie da solo. `light` è per il Raspberry, `quality` per un mini PC o un PC potente.
- **remote_worker_url**: facoltativo. Indirizzo di un computer che esegue lo stesso container e fa il ritaglio al posto del Raspberry (es. `http://192.168.1.50:8099`).

## Fotocamera

- Con **Casa Kiosk**: scansione live sempre disponibile.
- Nel browser o nell'app di Home Assistant: la scansione live funziona solo con indirizzo **https**. Altrimenti si usa "Scatta una foto", che apre la fotocamera del dispositivo.

## Consigli per le foto

- Il risultato migliore: capo **da solo**, steso sul letto o appeso a una gruccia, su uno sfondo uniforme.
- Se lo indossi, in Atelier scegli **Indossato da me**: viene ritagliato solo il capo (maglie, giacche, pantaloni). La prima volta il Raspberry scarica il modello dei vestiti (~170 MB).
- Il **retro** rende il 3D completo: senza retro il dietro è il davanti specchiato e più scuro.

## Dove sono i dati

Database in `/data` e immagini in `/media/dresscode`: sono inclusi nei backup di Home Assistant.
