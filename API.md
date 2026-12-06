# NOKK API v1

L'API è disattivata per impostazione predefinita. Attivala da **Impostazioni → API** e
crea una chiave: viene mostrata una sola volta. Ogni richiesta usa
`X-API-Key: nokk_...` oppure `Authorization: Bearer nokk_...`.

Base locale: `http://127.0.0.1:8765/api/v1`. Il limite è di 60 richieste al minuto
per chiave. Gli errori sono JSON con `error`.

## Lettura

| Metodo | Percorso | Risposta |
| --- | --- | --- |
| GET | `/health` | stato del servizio, senza chiave |
| GET | `/planner` | `{"events": [], "tasks": []}` |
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
