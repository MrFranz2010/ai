# Chiedi a NOKK — versione Rust

Prototipo della finestra «Chiedi a NOKK» scritto in Rust con `egui`/`eframe`,
per capire se vale la pena spostare il pannello fuori da Tk.

## Perché

Il pannello attuale è Tk: ogni bordo, chip e angolo è un rettangolo disegnato a
pixel interi, quindi la barra sembra «pixelata» e le schede restano squadrate.
Con `egui` forme, bordi e testo passano da un renderer con antialiasing e gli
angoli arrotondati sono veri: la finestra non ha barra del titolo, lo sfondo è
trasparente e il pannello ci sta dentro con raggio 22 px.

## Anteprima

![Finestra «Chiedi a NOKK» in Rust](screenshot.png)

## Avvio

```bash
cd dock-rs
cargo run --release
```

Opzioni (tutte facoltative, senza si vede un contenuto di esempio):

```bash
cargo run --release -- \
  --image screenshot.png \
  --question "Riassumi cosa mostra lo screenshot" \
  --answer "…" \
  --status "Risposta pronta · 12:04" \
  --opaque
```

`--opaque` disegna la finestra senza trasparenza: serve su server senza
compositor (Xvfb, alcuni window manager) dove non esiste un visual ARGB.

## Cosa c'è

- barra in stile launcher: lente, campo unico, chip «Invia» e «×»;
- card dell'allegato con miniatura arrotondata, formato, dimensioni e «Rimuovi»;
- conversazione con etichette «Tu»/«NOKK» e la domanda in un blocco arrotondato;
- footer con stato e «Copia risposta»;
- `Esc` chiude, il pannello si trascina afferrandolo.

## Cosa manca per sostituire il pannello Python

1. **Il giro verso l'API.** Ora `Invia` aggiunge allo storico una risposta finta:
   la chiamata vera la fa `nokk_dock/client.py`. Per usarlo davvero serve un
   canale fra i due: il dock Python avvia il binario passando domanda e allegato,
   il binario restituisce la risposta su stdout (JSON) e il Python continua a
   gestire client, limiti e cronologia.
2. **Il binario.** Rust è un linguaggio compilato: perché il dock lo usi su
   Windows bisogna compilare lì (`cargo build --release`) oppure distribuire un
   `.exe`. La versione Tk resta il ripiego quando il binario non c'è.
3. **Il tema.** Qui i colori sono fissi nel preset «nokk»; per seguire le
   impostazioni del dock vanno passati come argomenti o file di configurazione.
