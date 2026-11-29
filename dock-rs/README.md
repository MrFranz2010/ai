# Chiedi a NOKK — dock in Rust

La finestra «Chiedi a NOKK» scritta in Rust con `egui`/`eframe`, senza Python:
legge `dock.json`, chiama l'API di NOKK e disegna tutto da sola.

Su questo ramo c'è solo questa versione: il dock Python/Tk vive su `nokk-dock`
e non viene mescolato qui.

**Stato:** la richiesta funziona per intero — configurazione, `POST /api/v1/chat`,
job in polling, risposta, errori leggibili. Mancano ancora la barra del dock
(notch, schede) e la cattura dello schermo.

![Finestra «Chiedi a NOKK» in Rust](screenshot.png)

## Perché Rust

Tk disegna bordi, chip e angoli a pixel interi: la barra sembrava «pixelata» e
il pannello restava squadrato. Con `egui` forme, bordi e testo passano da un
renderer con antialiasing, gli angoli sono arrotondati davvero e la finestra non
ha barra del titolo: lo sfondo è trasparente e dentro ci sta il pannello con
raggio 22.

## Requisiti

- toolchain Rust (`rustc` 1.100, `eframe` 0.37, `ureq` 3.5);
- Linux con X11 e OpenGL (va bene anche software: `LIBGL_ALWAYS_SOFTWARE=1`);
- Windows/macOS: solo librerie di sistema, ma il binario va compilato lì.

## Compilazione e avvio

```bash
cd dock-rs
cargo build --release          # binario in target/release/dock-rs (.exe su Windows)
./target/release/dock-rs
```

Opzioni della riga di comando:

| Argomento | Valore | Effetto |
| --- | --- | --- |
| `--question` | testo | precompila il campo della barra |
| `--image` | percorso di un'immagine | allega lo screenshot (PNG, JPEG, WebP, GIF) |
| `--ask` | — | invia subito la domanda iniziale all'avvio |
| `--config` | percorso | usa un `dock.json` diverso da quello di sistema |
| `--opaque` | — | finestra senza trasparenza: serve su server senza compositor (Xvfb) |

Esempio: `cargo run --release -- --image shot.png --question "Che vedi?" --ask`

## Configurazione

I segreti restano fuori dal repository: le impostazioni si leggono dal file di
configurazione del dock.

| Sistema | Percorso |
| --- | --- |
| Linux | `$XDG_CONFIG_HOME/nokk/dock.json` (di solito `~/.config/nokk/dock.json`) |
| Windows | `%APPDATA%\nokk\dock.json` |
| override | variabile `NOKK_DOCK_CONFIG`, oppure `--config /percorso/file.json` |

Del file si leggono solo quattro valori della sezione `nokk`; il resto (tema,
widget, dock) è ignorato perché riguarda la barra, non questa finestra:

```json
{
  "nokk": {
    "base_url": "http://127.0.0.1:8000",
    "api_key": "nokk_…",
    "mode": "",
    "timeout": 240
  }
}
```

| Chiave | Default | Uso |
| --- | --- | --- |
| `base_url` | `http://127.0.0.1:8000` | indirizzo di NOKK (slash finali tolti) |
| `api_key` | vuoto | header `X-API-Key`; senza chiave la finestra lo dice e non invia |
| `mode` | vuoto | modalità passata nel payload (`codice`, `studio`, `analista`) |
| `timeout` | `240` | secondi massimi di attesa per l'intera richiesta (30–900) |

Se il file manca o è corrotto si usano i default e la finestra mostra «Chiave API
mancante» nel footer. La chiave non finisce mai nei log.

## Come funziona la richiesta

1. `POST {base_url}/api/v1/chat` con `{"messages": […], "mode": …}` e l'header
   `X-API-Key`; la cronologia (ultimi 6 scambi) precede la nuova domanda, e
   l'allegato viaggia come `attachments: [{kind, name, mime_type, data(base64)}]`.
2. Se la risposta contiene `reply` si mostra subito; se contiene `job_id` si
   interroga `GET {base_url}/api/v1/jobs/{id}` ogni 700 ms.
3. Durante il polling `partial_reply` aggiorna il testo parziale sotto «NOKK»;
   `complete` mostra la risposta, `failed`/`cancelled`/`awaiting_approval`
   diventano messaggi leggibili.
4. Ogni errore HTTP è tradotto come nel dock Python: 401 «Chiave API non
   valida…», 429 «Troppe richieste…», 5xx errore interno.

La rete gira su un thread: l'interfaccia riceve gli aggiornamenti per canale e
resta reattiva mentre NOKK pensa.

## Cosa manca

- la barra/notch con le schede (musica, meteo, ora, appunti) — qui c'è solo la
  finestra di richiesta;
- la cattura dello schermo: per ora un allegato si passa con `--image`;
- i colori sono fissi nel preset «nokk» (`Palette::nokk()` in `src/main.rs`):
  non seguono ancora `theme.*` di `dock.json`;
- il pacchetto `.exe`: richiede `cargo build --release` su Windows.

## Struttura

| File | Contenuto |
| --- | --- |
| `src/main.rs` | finestra egui: barra, allegati, conversazione, footer, chip |
| `src/api.rs` | lettura di `dock.json`, client HTTP, polling dei job, traduzione errori |

## Test

```bash
cargo test
```

Otto test coprono la parte senza interfaccia: lettura del file di
configurazione, risposta diretta senza job, polling fino a `complete` con
`X-API-Key` e cronologia, 401 tradotto, chiave mancante, allegato in base64,
cronologia nell'ordine giusto, default quando il file non c'è. Girano contro un
server HTTP usa-e-getta su `127.0.0.1`, quindi non serve né rete né NOKK.

La finestra si verifica guardandola: `cargo run --release -- --ask` con un
`dock.json` valido.
