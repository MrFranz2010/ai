# Chiedi a NOKK — versione Rust

Prototipo della finestra «Chiedi a NOKK» scritto in Rust con `egui`/`eframe`,
tenuto fuori dal dock Python e fuori dal ramo `nokk-dock`.

**Stato:** la finestra parla con il dock Python tramite il ponte
`nokk_dock/ask_bridge.py` (`--bridge`): domande, stati, testo parziale, risposte
ed errori passano in JSON Lines su stdin/stdout. Senza ponte la finestra mostra
il contenuto passato da `--answer`, utile solo per guardarne l'aspetto.

![Finestra «Chiedi a NOKK» in Rust](screenshot.png)

## Perché

Il pannello attuale è Tk: ogni bordo, chip e angolo è un rettangolo disegnato a
pixel interi, quindi la barra sembra «pixelata» e le schede restano squadrate.
Con `egui` forme, bordi e testo passano da un renderer con antialiasing e gli
angoli arrotondati sono veri: la finestra non ha barra del titolo, lo sfondo è
trasparente e il pannello ci sta dentro con raggio 22 px.

## Requisiti

- toolchain Rust (testato con `rustc` 1.100, `eframe` 0.37);
- Linux: X11 con OpenGL (va bene anche il software, `LIBGL_ALWAYS_SOFTWARE=1`);
- Windows/macOS: nessuna libreria a parte quelle di sistema, ma il binario va
  compilato sulla macchina di destinazione (vedi sotto).

## Compilazione e avvio

```bash
cd dock-rs
cargo run --release
```

Il binario finisce in `target/release/dock-rs` (su Windows `dock-rs.exe`).
`cargo build --release` produce solo il binario, senza aprirlo: è il comando da
usare quando lo si vuole distribuire insieme al dock Python.

## Configurazione

### Argomenti della riga di comando

| Argomento | Valore | Effetto |
| --- | --- | --- |
| `--image` | percorso di un PNG/JPEG | mostra la card dell'allegato con miniatura e dimensioni; formato, peso e `larghezza×altezza` vengono letti dal file |
| `--question` | testo | precompila il campo della barra |
| `--answer` | testo | risposta da mostrare nella conversazione (vuoto = nessuno scambio, resta l'intro) |
| `--status` | testo | riga di stato nel footer |
| `--bridge` | — | attiva il dialogo JSON Lines con il dock Python (vedi [Bridge con Python](#bridge-con-python)) |
| `--opaque` | — | disegna la finestra senza trasparenza: serve su server senza compositor (Xvfb, alcuni window manager) dove non esiste un visual ARGB |

Esempio:

```bash
cargo run --release -- \
  --image /tmp/screenshot.png \
  --question "Riassumi cosa mostra lo screenshot" \
  --answer "…" \
  --status "Risposta pronta · 12:04"
```

### Tema e colori

Oggi i colori sono fissi nel preset «nokk» (`Palette::nokk()` in
`src/main.rs`), che ricalca il preset omonimo di `nokk_dock/theme.py`:

| Campo Rust | `theme.*` del dock | Valore attuale |
| --- | --- | --- |
| `panel` | `panel` | `#08080a` |
| `soft` | `panel_soft` (derivato) | `#131316` |
| `border` | `border` | `#242429` |
| `text` | `text` | `#f5f5f7` |
| `muted` | `muted` | `#8a8a90` |
| `accent` | `accent` | `#ffffff` |
| `on_accent` | `on_accent` (derivato) | `#08080a` |

Per seguire le impostazioni del dock serviranno argomenti tipo
`--preset`, `--accent`, `--radius` (o un `--theme file.json`), da leggere dal
`dock.json` che il Python conosce già. **Non è ancora implementato:** i colori
non sono configurabili da fuori.

### Finestra

- dimensione iniziale 740×620, minima 560×420;
- nessuna decorazione; si trascina afferrando un punto vuoto del pannello;
- `Esc` chiude;
- raggi: pannello 22, barra 15, card 14, chip 9;
- con la trasparenza attiva lo sfondo è `Rgba::TRANSPARENT`, quindi gli angoli
  sono davvero arrotondati; senza compositor usare `--opaque`.

La scala/DPI del dock (`theme.scale`) non è ancora applicata: qui le misure sono
in punti logici e il fattore di scala lo gestisce il sistema.

## Bridge con Python

L'idea è tenere in Rust **solo il disegno**, e in Python tutto il resto: la
chiamata all'API, la cattura dello schermo, la cronologia, la chiave, i log.
Così il binario resta senza segreti e senza rete.

| Compito | Dove |
| --- | --- |
| client HTTP `POST /api/v1/chat` e polling dei job | Python — `nokk_dock/client.py` |
| cattura dello schermo e riduzione dell'immagine | Python — `nokk_dock/capture.py` |
| cronologia della conversazione | Python — `AskPanel.history` |
| `api_key`, `base_url`, tema, scorciatoie | Python — `dock.json` |
| disegno della finestra, campo di testo, chip, scroll | Rust — questo crate |

### Protocollo (implementato)

1. Il Python avvia il binario con `--bridge` e gli argomenti iniziali
   (`--image`, `--question`, `--status`, eventuale `--opaque`) e tiene aperti
   `stdin` e `stdout`.
2. Da lì in poi si scambiano **una riga JSON per messaggio** (JSON Lines), il
   binario scrive su `stdout` e legge da `stdin`:

| Direzione | Messaggio | Significato |
| --- | --- | --- |
| Python → Rust | `{"type":"ask","text":"…","history":[…]}` | l'utente ha premuto Invia |
| Python → Rust | `{"type":"status","text":"NOKK sta pensando…"}` | aggiorna il footer |
| Python → Rust | `{"type":"partial","text":"…"}` | testo parziale durante lo streaming |
| Python → Rust | `{"type":"close"}` | chiudi la finestra |
| Rust → Python | `{"type":"ready"}` | finestra disegnata, si può mandare |
| Rust → Python | `{"type":"ask","text":"…"}` | richiesta dell'utente (Invia o Invio) |
| Rust → Python | `{"type":"closed"}` | finestra chiusa, il processo sta per uscire |

3. Il Python risponde con `status` + `reply`/`error`; il binario non conosce né
   l'API né la chiave.
4. Chiusura: `closed` o morte del processo chiudono il thread di lettura; se il
   binario non parte o esce subito, si apre il pannello Tk come oggi.

Gli allegati viaggiano come **percorso** (`--image /tmp/nokk/ask-1234.png`), non
in base64: il file è già in cache per la miniatura e lo stream resta piccolo.
Il file lo cancella il Python quando la finestra si chiude.

### Dove si innesta

Il punto di ingresso è già isolato: `NokkDock.open_ask()` in
`nokk_dock/app.py` costruisce `AskPanel`. Basta che provi prima il bridge:

```python
# nokk_dock/app.py (bozza)
def open_ask(self, image=None, question=None):
    self.show_dock()
    bridge = AskBridge.try_open(self, image=image, question=question)
    if bridge is not None:
        return bridge          # finestra Rust, con il resto in Python
    try:
        return AskPanel(self, image=image, question=question)   # ripiego Tk
    except Exception as error:
        self._panel_error("Chiedi a NOKK", error)
        return None
```

Il modulo nuovo (`nokk_dock/ask_bridge.py`, non ancora scritto) avrebbe un
compito stretto:

```python
class AskBridge:
    """Avvia la finestra Rust e le fa da spalla: rete e allegati restano qui."""

    @classmethod
    def try_open(cls, app, image=None, question=None):
        binary = locate_binary(app.config)      # config ask.binary o PATH
        if binary is None:
            return None                         # nessun binario → Tk
        process = subprocess.Popen(
            [binary, "--question", question or ""],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            env={**os.environ, "NOKK_DOCK_ASK": "1"},
        )
        return cls(app, process, image)
```

e, sul thread di lettura, tradurrebbe `ask` in `self.app.client.ask(...)`,
mandando `status`/`partial` mentre aspetta e `reply`/`error` alla fine — la
stessa logica che oggi sta in `AskPanel._worker` e `AskPanel._pump`.

### Configurazione del bridge (in `dock.json`)

```json
"ask": {
  "prompt": "Guarda lo screenshot del mio schermo e dimmi cosa vedi…",
  "backend": "auto",
  "binary": ""
}
```

- `backend`: `auto` (Rust se il binario c'è, altrimenti Tk), `tk`, `rust`;
- `binary`: percorso esplicito; vuoto = `target/release/dock-rs` accanto al
  dock, poi `PATH`;
- il resto della sezione `ask` resta com'è (`prompt` è già usato dal pannello
  Tk come domanda predefinita quando c'è uno screenshot).

Le due chiavi sono validate in `nokk_dock/settings.py`: un `backend` diverso da
`auto`/`rust`/`tk` fa fallire la configurazione con un messaggio chiaro, e
`binary` accetta un percorso assoluto o relativo.

Con `NOKK_DOCK_ASK_OPAQUE=1` il ponte passa `--opaque` alla finestra.

## Stato

| Pezzo | Stato |
| --- | --- |
| disegno della finestra, chip, card allegato, conversazione | fatto |
| argomenti `--image`, `--question`, `--answer`, `--status`, `--opaque` | fatto |
| protocollo JSON su stdin/stdout (`ready`, `ask`, `status`, `partial`, `reply`, `error`, `closed`) | fatto |
| `nokk_dock/ask_bridge.py` + chiavi `ask.backend`/`ask.binary` | fatto |
| ripiego automatico sul pannello Tk se il binario manca | fatto |
| tema configurabile da fuori | da fare |
| pacchetto Windows (`.exe`) | da fare, richiede `cargo build --release` su Windows |

## Test locale

```bash
cd dock-rs
cargo build --release
# senza server grafico vero, con Xvfb:
xvfb-run -a ./target/release/dock-rs --opaque
```

La finestra si verifica guardandola. Il ponte invece ha una suite:
`python -m unittest discover -s tests -p "test_dock*.py"` copre scelta del
backend, ricerca del binario, allegato in cache e messaggi del protocollo.
