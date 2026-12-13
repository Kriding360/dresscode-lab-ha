# Changelog

## 0.2.6
- Aperto dalla scarpiera, la categoria Scarpe si vede anche sul telefono (la fila delle categorie scorre da sola); con lo scaffale vuoto spiega come aggiungere le scarpe.

## 0.2.5
- Scarpe su uno scaffale di legno sotto le grucce, in piedi come in una scarpiera vera (non più appese); nella categoria Scarpe si vede solo lo scaffale.
- Toccando la scarpiera nella planimetria di Casa Kiosk il Guardaroba si apre direttamente sulle scarpe; toccando un armadio si apre su tutti i capi.

## 0.2.4
- Si adatta a ogni schermo: sul telefono intestazione e schede più piccole, il camerino prende l'altezza che resta (la figura intera sta in una schermata), su Echo Show e tablet resta grande.
- Dentro la plancia di Casa Kiosk: scorrere col dito sulla parte alta (titolo, ora, meteo, titoli delle sezioni) passa alla scheda successiva o precedente della plancia; sui capi e nel camerino lo scorrere continua a cambiare i vestiti.

## 0.2.3
- Camerino: un capo ancora in ritaglio all'apertura della pagina restava fuori anche quando era pronto ("Sopra: digitalizza un capo" con la felpa nell'armadio).
- Meteo: di notte col cielo sereno la luna invece del sole.

## 0.2.2
- Via la mascotte (gruccia con il sorriso) e il fumetto "Buongiorno… / Armadio vuoto" in cima: al loro posto il titolo Guardaroba, sobrio, con ora e meteo. Icona del meteo senza gruccia.

## 0.2.1
- **Capo indossato sul Raspberry**: il modello dei vestiti girava a 768 px e usava fino a 1,9 GB di RAM, il sistema chiudeva l'add-on ("Killed"). Ora gira a 512 px senza riserva di memoria: picco ~450 MB, stesso risultato. Il modello viene convertito una volta sola al primo uso.
- Dopo un riavvio i capi rimasti "in coda" ripartono da soli dalle foto originali (se l'add-on si ferma due volte sullo stesso capo, si usa il ritaglio normale).
- I modelli di ritaglio restano in `/data/models` anche dopo un aggiornamento (prima venivano riscaricati ogni volta, 170 MB per quello dei vestiti) e sono esclusi dai backup.

## 0.2.0
- **Capo in 3D**: la scheda del capo mostra un oggetto 3D "gonfiato" dalla sagoma (davanti = foto, dietro = retro), da girare col dito; doppio tocco per davanti/dietro. Funziona anche su Echo Show e tablet economici; senza WebGL resta la vista a due facce.
- **Volume ovunque**: ogni ritaglio riceve rilievo, luci e ombre sul server: grucce e camerino sembrano in 3D senza pesare sul dispositivo (i capi già fatti lo prendono con "Rifai il ritaglio").
- **Eliminare un capo**: basta un tocco sul capo (prima serviva tenerlo premuto, e su Android non funzionava), poi "Elimina questo capo" con conferma.
- **Capo indossato**: in Atelier "Nella foto il capo è: Indossato da me" ritaglia solo il capo (sopra o sotto) e lascia fuori la persona. Nella scheda: "Era indossato: tieni solo il capo" rifà il ritaglio dalla foto originale.
- Armadio fitto con i capi sovrapposti come su un'asta; Atelier con la maglia ologramma e i passaggi "tolgo lo sfondo → gonfio la sagoma → appendo".
- Compatibilità con i browser meno recenti (Echo Show 8): colori senza `light-dark()`/`color-mix()`, modalità leggera automatica sui dispositivi lenti. Categorie dell'armadio non più accavallate sul telefono.

## 0.1.1
- Meteo e sensore "Dresscode capi": il token di Home Assistant ora si trova anche quando l'immagine base non lo passa al programma; nel registro si vede se c'è e gli eventuali errori di collegamento.
- Il sensore `sensor.dresscode_capi_totali` compare subito all'avvio.

## 0.1.0
- Prima versione: armadio a grucce, camerino con swipe, Atelier per digitalizzare con ritaglio automatico dello sfondo, retro e vista 3D, look salvati, meteo di Home Assistant, motore adattivo Raspberry / mini PC / computer esterno.
