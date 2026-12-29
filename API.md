# NOKK API v1

L'API è disattivata per impostazione predefinita. Attivala da **Impostazioni → API** e
crea una chiave: viene mostrata una sola volta. Ogni richiesta usa
`X-API-Key: nokk_...` oppure `Authorization: Bearer nokk_...`.

Base locale: `http://127.0.0.1:8765/api/v1`. Il limite è di 60 richieste al minuto
per chiave. Gli errori sono JSON con `error`.

### Scegliere il modello

La pagina web usa `GET /api/models` per vedere il modello in uso e l'elenco dei
modelli disponibili (`current`, `models`, `source`, `suggested`, `first_start`,
`tip`). L'elenco arriva da <https://nokk.dpdns.org/api/models> (variabile
`NOKK_MODELS_URL` per cambiarlo) e, se il sito non risponde, da Ollama locale.

`POST /api/models` con `{"model": "gemma4:e2b-8k"}` salva il modello scelto
nella configurazione del server: vale subito per NOKK e per la pagina web. Se il
modello non è disponibile risponde `400` con un messaggio in italiano e il
modello precedente resta attivo.

## Lettura

| Metodo | Percorso | Risposta |
| --- | --- | --- |
| GET | `/health` | stato del servizio, senza chiave |
| GET | `/planner` | `{"events": [], "tasks": []}` |
| GET | `/calendar/events?from=YYYY-MM-DD&to=YYYY-MM-DD` | `{"events": [{"id", "title", "start", "end", "location", "all_day"}]}` |
| GET | `/tasks` | `{"tasks": [{"id", "title", "done", "due", "priority", "updated_at"}]}` |
| GET | `/workflows` | elenco delle procedure |
| GET | `/memory` | fatti personali salvati |
| GET | `/usage` | token consumati oggi e limite |
| GET | `/briefing` | testo del briefing di oggi |
| GET | `/jobs` | attività chat recenti |
| GET | `/jobs/{id}` | stato e risposta di una chat |

```bash
curl -H "X-API-Key: $NOKK_API_KEY" http://127.0.0.1:8765/api/v1/planner
curl -H "X-API-Key: $NOKK_API_KEY" http://127.0.0.1:8765/api/v1/briefing
```

## Scrittura

| Metodo | Percorso | Corpo |
| --- | --- | --- |
| POST | `/chat` | `{"messages": [{"role": "user", "content": "Ciao"}]}` |
| POST | `/reminders` | configurazione promemoria |
| POST | `/planner` | `{"events": [], "tasks": []}` (sostituisce il planner) |
| POST | `/calendar/events` | `{"title", "start", "end", "location", "all_day"}` → `{"message", "id"}` |
| POST | `/tasks` | `{"title", "due", "priority"}` → `{"id", "updated_at"}` |
| PATCH | `/tasks/{id}` | `{"title", "done", "due", "priority", "updated_at"}` |
| PATCH | `/calendar/events/{id}` | `{"title", "start", "end", "location", "all_day"}` |
| DELETE | `/tasks/{id}` | elimina la task |
| DELETE | `/calendar/events/{id}` | elimina l'evento |
| POST | `/workflows` | oggetto procedura accettato dall'editor |
| POST | `/memory` | `{"action": "add", "fact": "..."}` o `forget` |
| POST | `/attachments` | `{"name": "file.pdf", "data": "<base64>"}` |
| POST | `/jobs/{id}/approval` | approvazione di un'azione |
| POST | `/jobs/{id}/cancel` | annullamento di una chat |

```bash
curl -X POST http://127.0.0.1:8765/api/v1/chat \
  -H "X-API-Key: $NOKK_API_KEY" -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Cosa ho domani?"}]}'

curl -X POST http://127.0.0.1:8765/api/v1/memory \
  -H "X-API-Key: $NOKK_API_KEY" -H "Content-Type: application/json" \
  -d '{"action":"add","fact":"Preferisco studiare la mattina"}'
```

`/chat` risponde subito con `{"job": "...", "status": "running"}`; interroga
`/jobs/{id}` finché `status` diventa `done` o `failed`. Gli allegati PDF/DOCX
restituiscono `{"text": "..."}` e devono essere più piccoli di 4 MB.

## Bacheche (task di gruppo, stile Trello)

File dati: `boards.json` accanto a `config.json`. Accesso tramite gettone
personale della bacheca (header `X-Board-Token`) oppure chiave API (amministratore
server). Le rotte di ingresso sono pubbliche.

| Metodo | Percorso | Descrizione |
| --- | --- | --- |
| POST | `/boards` | crea bacheca `{name, creator}` → `{board, token, invite_code}` |
| POST | `/boards/join` | ingresso con codice `{code, name}` → `{board_id, token}` |
| GET | `/boards` | elenco bacheche (solo chiave API) |
| GET | `/boards/{id}` | dettaglio bacheca (liste, card, membri) |
| PATCH | `/boards/{id}` | rinomina `{name}` (admin bacheca) |
| DELETE | `/boards/{id}` | elimina bacheca (admin bacheca) |
| GET | `/boards/{id}/invite` | codice invito (admin) |
| POST | `/boards/{id}/invite/regenerate` | rigenera codice invito (admin) |
| GET | `/boards/{id}/members` | elenco membri |
| PATCH | `/boards/{id}/members/{id}` | cambia ruolo `{role}` (admin) |
| DELETE | `/boards/{id}/members/{id}` | rimuove membro (admin) |
| GET | `/boards/{id}/lists` | elenco liste |
| POST | `/boards/{id}/lists` | crea lista `{name}` (admin) |
| POST | `/boards/{id}/lists/reorder` | riordina `{order: [id,...]}` (admin) |
| PATCH | `/lists/{id}` | rinomina/posizione `{name, position}` |
| DELETE | `/lists/{id}` | elimina lista (admin) |
| GET | `/lists/{id}` | dettaglio lista |
| GET | `/boards/{id}/cards` | ricerca/filtri `?member=&label=&due=&q=` |
| POST | `/lists/{id}/cards` | crea card `{title, description, label, color, due, assignee, ...}` |
| POST | `/lists/{id}/cards/reorder` | riordina `{order}` |
| GET | `/cards/{id}` | dettaglio card |
| PATCH | `/cards/{id}` | modifica/sposta `{title, description, list_id, position, done, ...}` |
| DELETE | `/cards/{id}` | elimina card |
| POST | `/cards/{id}/move` | sposta `{list_id, position}` |
| GET | `/cards/{id}/comments` | elenco commenti |
| POST | `/cards/{id}/comments` | aggiunge commento `{text, author}` |
| DELETE | `/cards/{id}/comments/{id}` | elimina commento (autore o admin) |
| GET | `/cards/{id}/checklist` | voci checklist |
| POST | `/cards/{id}/checklist` | aggiunge voce `{text}` |
| PATCH | `/cards/{id}/checklist/{id}` | aggiorna `{text, done}` |
| DELETE | `/cards/{id}/checklist/{id}` | elimina voce |
| GET | `/boards/{id}/my-cards?member=&view=todo|today|overdue` | card assegnate a me |
| GET | `/boards/{id}/activity?limit=50` | attività recente |

`GET /jobs/{id}` non consuma il limite di richieste della chiave API: il client
può chiedere lo stato ogni 700 ms senza prendere 429 prima della fine del job.

## Sentinelle (sessione web)

Le sentinelle si gestiscono con la sessione dell'app web, non con la chiave API:
`GET /api/sentinels` restituisce elenco, stato e limiti; `POST /api/sentinels`
accetta `{"action": "add"}`, `remove`, `toggle` o `check`. Gli stessi comandi
sono disponibili sul bot Telegram con `/sentinelle` e `/sentinella`.

Il campo `kind` vale `price` per le sentinelle dei prezzi (predefinito sugli
indirizzi Amazon) e `value` per le altre. Con `price` la sentinella salva il
prezzo in `price_cents`, avvisa solo quando scende e non tocca il prezzo salvato
se la pagina è bloccata o senza prezzo.

Il controllo del desktop non fa parte del server: vive nella dock.
