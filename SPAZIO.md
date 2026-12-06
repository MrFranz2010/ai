# Spazio NOKK

Lo spazio personale raccoglie ciò che serve per studiare e lavorare con NOKK:
note, concentrazione, abitudini, diario, priorità, countdown, prompt, piano di
studio e gestione dei bot. Lo stato vive in `workspace.json` (sul desktop) e
nella stessa riga `app_state` (sull'hosting), quindi si ritrova identico da
telefono, web e Telegram.

Tutto è raggiungibile in tre modi:

- **API** `GET /api/workspace` per lo stato completo, `POST /api/workspace` con
  `{"action": "..."}` per modificarlo (permesso `chat`).
- **Telegram**: i comandi elencati sotto, disponibili su tutte le chat collegate.
- **Codice**: `nokk_workspace.py`, condiviso dai due rami web.

## Funzioni

### Note
- Creare, modificare ed eliminare note (`note_save`, `note_delete`).
- Tag fino a 10 per nota, con filtro per tag.
- Note fissate in cima (`pinned`).
- Ricerca nel titolo, nel testo e nei tag.

### Concentrazione
- Avviare una sessione con etichetta (`focus_start`) e fermarla (`focus_stop`).
- Minuti totali di oggi e degli ultimi 7 giorni, numero di sessioni e serie di
  giorni consecutivi.
- Una sola sessione attiva alla volta, così il conteggio resta corretto.

### Abitudini
- Creare e cancellare abitudini (`habit_save`, `habit_delete`).
- Spuntare o togliere il giorno corrente (`habit_toggle`), anche per nome.
- Serie corrente e griglia degli ultimi 7 giorni.

### Diario e umore
- Una voce con umore 1–5 e testo (`journal_save`), cancellabile.
- Media dell'umore sugli ultimi 7 giorni.

### Priorità
- Fino a 3 priorità per il giorno (`priorities_set`), separabili con `;`.
- Restano legate alla data: domani si riparte da zero.

### Countdown
- Eventi con data (`countdown_save`): esami, scadenze, consegne.
- Giorni mancanti calcolati ogni volta, ordinati dal più vicino.

### Prompt
- Libreria di prompt riutilizzabili con titolo, testo e tag.

### Ricerca
- Una sola ricerca attraversa note, diario, prompt e countdown, con estratto.

### Studio
- **Scadenziario**: attività aperte ordinate per urgenza, con etichette
  «oggi», «domani», «tra N giorni», «in ritardo di N giorni».
- **Piano di studio**: distribuisce le attività aperte sui prossimi 7 giorni,
  due per giorno, saltando quelle già completate.
- **Revisione settimanale**: minuti di focus, spunte delle abitudini, miglior
  serie, attività completate e aperte, umore medio, note e diario.
- **Digest giornaliero**: priorità, scadenze imminenti, abitudini fatte,
  focus di oggi e countdown più vicini.

### Dati
- **Backup** (`backup`): esporta spazio e attività in un unico JSON.
- **Spazio su disco** (`storage`): dimensione dei file di stato, dal più grande.

### Bot
- Aggiungere un ricordo alla memoria di un bot, con controllo dei duplicati.
- Rimuovere un ricordo per testo o per numero.
- Duplicare un bot con tutti i suoi permessi e la memoria.
- Esportare un bot in JSON senza identificativi e reimportarlo su un altro
  server, con la stessa validazione della creazione.

### Notifiche
- Notifica push di prova (`push_test`) per verificare che il telefono le riceva.

## API

`GET /api/workspace` restituisce note, abitudini (con serie e settimana),
diario, priorità di oggi, countdown, prompt, stato del focus, scadenze, piano
di studio, revisione, digest e spazio su disco.

`POST /api/workspace` accetta:

| Azione | Campi |
| --- | --- |
| `note_save` | `id?`, `title`, `body`, `tags`, `pinned` |
| `note_delete` | `id` |
| `focus_start` | `label` |
| `focus_stop` | — |
| `habit_save` | `id?`, `name` |
| `habit_delete` | `id` |
| `habit_toggle` | `id` |
| `journal_save` | `mood` (1–5), `text` |
| `journal_delete` | `id` |
| `priorities_set` | `items` (lista o stringa con `;`) |
| `countdown_save` | `id?`, `title`, `date` (`AAAA-MM-GG`) |
| `countdown_delete` | `id` |
| `prompt_save` | `id?`, `title`, `text`, `tags` |
| `prompt_delete` | `id` |
| `search` | `query` (almeno 2 caratteri) |
| `bot_memory_add` | `id`, `fact` |
| `bot_memory_remove` | `id`, `fact` (testo o numero) |
| `bot_clone` | `id` |
| `bot_export` | `id` |
| `bot_import` | `bot` |
| `push_test` | — |

La risposta contiene `ok`, `action`, `result` e lo `workspace` aggiornato, così
il client non deve ricaricare tutto.

## Comandi Telegram

| Comando | Cosa fa |
| --- | --- |
| `/nota Testo #tag` | Salva una nota rapida |
| `/note` | Ultime note |
| `/cerca parola` | Cerca in note, diario, prompt e countdown |
| `/focus [etichetta]` | Avvia il focus, oppure lo ferma |
| `/abitudini` | Elenco con spunte e serie |
| `/abitudini nuovo Nome` | Crea un'abitudine |
| `/fatto nome` | Spunta o toglie l'abitudine oggi |
| `/umore 4 testo` | Salva umore e diario di oggi |
| `/diario` | Ultime voci del diario |
| `/priorità a; b; c` | Imposta le priorità di oggi |
| `/scadenze` | Attività aperte per urgenza |
| `/review` | Revisione degli ultimi 7 giorni |
| `/digest` | Riepilogo di oggi |
| `/conta Esame \| 2026-12-20` | Aggiunge un countdown |
| `/conta-lista` | Countdown salvati |
| `/prompt Titolo \| Testo` | Salva un prompt |
| `/prompt-lista` | Prompt salvati |

I comandi che non appartengono allo spazio (per esempio `/briefing`) restano
alla chat normale.
