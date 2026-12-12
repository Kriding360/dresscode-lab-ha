# Ponte Casa Kiosk ↔ Dresscode Lab

Casa Kiosk è installato su ogni dispositivo di casa. Quando apre il pannello Guardaroba di Home Assistant, mette a disposizione la fotocamera nativa: così la scansione live funziona sempre, anche se Home Assistant è aperto in http.

## Cosa deve aggiungere Casa Kiosk (Android, WebView)

1. Un'interfaccia JavaScript registrata come `CasaKiosk`:
   ```kotlin
   webView.addJavascriptInterface(DresscodeBridge(activity, webView), "CasaKiosk")
   ```
2. Il metodo `capture(json: String)` con `@JavascriptInterface`. Riceve:
   ```json
   {"mode":"garment","side":"front|back","guide":"top|outer|bottom|shoes|hat|neck|acc","guidePath":"M30 8 …"}
   ```
3. Apre una schermata CameraX a tutto schermo con:
   - la sagoma `guidePath` disegnata sopra l'anteprima (viewBox 0 0 100 100, linea tratteggiata turchese `#36f0d0`);
   - scatto con il pulsante a schermo, i **tasti volume** e il **telecomando Bluetooth** (arriva come tasto volume o `KEYCODE_MEDIA_PLAY_PAUSE`/`KEYCODE_ENTER`);
   - timer di 3 secondi facoltativo per quando il telefono è sul cavalletto;
   - scelta fotocamera posteriore/frontale;
   - risoluzione massima disponibile, poi ridimensionata a 2048 px sul lato lungo, JPEG qualità 92.
4. Restituisce la foto alla pagina:
   ```kotlin
   webView.evaluateJavascript("window.dresscodeOnCapture('$base64', {side:'$side'})", null)
   ```
   Se l'utente annulla: `window.dresscodeOnCapture(null, {cancelled:true})`.
5. Permesso `CAMERA` chiesto solo al primo uso.

Il pannello riconosce Casa Kiosk da solo (`window.CasaKiosk.capture` esiste) e cambia il testo del pulsante "Scansione live".

## Fasi successive (stesso ponte)

- `captureVideo(json)`: video di 5–8 secondi girando attorno al capo o al capo che ruota su sé stesso → il server estrae i fotogrammi migliori (davanti, lato, dietro) per la vista 3D vera. Da fare quando c'è il mini PC.
- `capturePose(json)`: foto di sé con la postura preferita (sagoma della persona) → il server separa sopra, sotto e scarpe in un colpo solo.
- `haptic()` e suono di scatto.
