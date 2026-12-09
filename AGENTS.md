# Istruzioni per chi lavora su questo repository

NOKK esiste in due varianti volutamente separate, una per il desktop/locale e una
per l'hosting web. Non sono due copie dello stesso ramo: hanno entrypoint,
persistenza, dipendenze e file di deploy diversi.

Il client da terminale, il dock e l'app Android **non sono più in questo
repository**: vivono in repository separati, con la propria storia e la propria
documentazione. Vedi la sezione «Altri programmi NOKK» più avanti.

## I due rami dell'app web

I rami di questo repository sono **due in tutto** e sono elencati qui sotto:
sono le due varianti dell'app web. Qualsiasi altro ramo è un residuo da
rimuovere, non un posto dove lavorare.

| Ramo | Variante | Entrypoint | Persistenza |
| --- | --- | --- | --- |
| `main` | desktop / locale | `linux_start.py` | file JSON locali (`config.json`, `workflows.json`, `chats.json`, `memories.json`) |
| `copilot/supabase-config-storage` | hosting web (Render/Fly) | `render_start.py`, `fly_start.py` | tabella privata `app_state` su Supabase tramite `supabase_store.py` |

Differenze da tenere presenti:

- Il ramo desktop contiene `linux_start.py`, `web/chat-history.css`, gli strumenti
  di auto-modifica con pull request e non ha artefatti di deploy (`Dockerfile`,
  `render.yaml`, `fly.toml`, `.devcontainer`, `FLY_DEPLOY.md`, `RENDER_DEPLOY.md`),
  rimossi deliberatamente.
- Il ramo web contiene `Dockerfile`, `render.yaml`, `fly.toml`, `render_start.py`,
  `supabase_store.py`, `supabase/schema.sql` e le migrazioni, e ha `supabase` tra
  le dipendenze. La logica di persistenza vive lì, non in `app.py`.
- `web/chat-history.js` è implementato in modo diverso nei due rami: lato client
  sul desktop, lato backend/Supabase sull'hosting. Non è un file "condiviso".
- Anche i fix recenti sono stati reimplementati in parallelo e non condivisi
  (per esempio il modello selezionato per provider).

## Altri programmi NOKK: repository separati

Questi programmi hanno un repository proprio. Non aggiungere i loro file a
questo repository e non usare questo repository per le loro modifiche.

| Programma | Repository | Contenuto |
| --- | --- | --- |
| NOKK Terminal (CLI e TUI) | `nokk-cli` | `nokk_cli.py`, `nokk_tui.py`, `nokk-ink/`, test e documentazione del terminale |
| NOKK Mobile (Android) | `nokk-mobile` | progetto Gradle, app Compose, widget, firma e workflow della APK |
| NOKK Dock | `nokk-dock` | `dock-rs/`, `dock_start.py`, test e requisiti del dock |

Indirizzi: <https://github.com/MrFranz2010/nokk-cli>,
<https://github.com/MrFranz2010/nokk-mobile>,
<https://github.com/MrFranz2010/nokk-dock>.

Regole:

- Una modifica al terminale va solo su `nokk-cli`; una modifica all'app Android
  solo su `nokk-mobile`; una modifica al dock solo su `nokk-dock`.
- Questi tre repository non si fondono con questo, in nessuna direzione, e non
  richiedono i due commit desktop/hosting.
- I tre programmi restano client del server NOKK: stesse rotte HTTP, stessi
  payload JSON e stessi nomi di campo dell'app web. Un cambiamento di API si
  applica qui e poi, con commit separati, nei repository che lo usano.

## Regola principale: i rami non si fondono mai

Non eseguire **mai** merge, rebase, cherry-pick o pull request che uniscano
`main` e `copilot/supabase-config-storage`, in nessuna direzione. Non usare
`git merge` per "allineare" i rami e non risolvere a mano un merge tra loro.

Si lavora **direttamente** sul ramo di destinazione, aggiornato dal remoto:
`main` per il desktop e `copilot/supabase-config-storage` per l'hosting. Non
esistono rami di lavoro, di prova o "dedicati a una richiesta", né in locale né
sul remoto. Non cambiare ramo dentro un worktree già aperto da altri.

## Due commit separati, stesso comportamento

Ogni richiesta che modifica l'app web si consegna **due volte**, con **due
commit distinti**, uno per ramo. Nessun commit unico contenente entrambe le
versioni, nessun commit "condiviso" spostato con git.

Fanno eccezione le richieste che riguardano i programmi separati (terminale,
app Android, dock): si fanno nei loro repository, come descritto sopra.

1. Su `main`, aggiornato dal remoto, implementa e committa: è il commit desktop
   della modifica.
2. Su `copilot/supabase-config-storage`, aggiornato dal remoto, implementa la
   stessa funzionalità adattandola al suo entrypoint e al suo storage, e
   committa con un messaggio separato.
3. Verifica ogni ramo sul proprio codice, con il proprio comando di avvio e la
   propria suite di test.

I due commit sono separati, ma **ciò che viene costruito deve restare
compatibile con entrambi i rami**. In pratica:

- Stesse rotte HTTP, stessi payload JSON, stessi codici di stato e stessi nomi di
  campo: il frontend in `web/` deve funzionare identico contro il backend desktop
  e contro quello hosted.
- Stesse chiavi di configurazione e di stato. Una nuova impostazione va letta e
  scritta con lo stesso nome sia nei file JSON locali sia nella riga `app_state`
  di Supabase, così una configurazione resta valida in entrambe le varianti.
- Stessa semantica per gli strumenti dell'assistente (ricerca web, formattazione
  messaggi, provider, memoria utente): un fix di comportamento va replicato con
  lo stesso risultato, non solo con lo stesso nome di funzione.
- Nessuna dipendenza o API usata su un ramo che renda il codice dell'altro ramo
  non funzionante: le differenze ammesse riguardano solo persistenza, entrypoint e
  file di deploy.
- I test devono passare su entrambi i rami e verificare lo stesso comportamento.
  Se un test è già divergente, aggiornalo in modo che descriva la stessa regola di
  business nelle due varianti.

Prima di chiudere una modifica, controlla che: il comportamento è identico sui due
rami, entrambe le suite di test passano, i due commit sono separati e nessun merge
è stato creato.

## File che sembrano condivisi ma non lo sono

`README.md`, `.gitignore`, `app.py`, `web/app.js`, `web/index.html`,
`web/style.css`, `web/chat-history.js`, `tests/test_app.py` e
`tests/test_providers.py` esistono su entrambi i rami ma sono già divergenti.
Prima di modificarne uno, controlla il contenuto del ramo di destinazione: non
applicare una patch pensata per l'altro ramo senza adattarla.

Lo stesso vale per questo file: `AGENTS.md` è versionato su entrambi i rami e ogni
sua modifica richiede due commit separati, senza merge.

## Solo due rami, nient'altro

Il repository ha **solo** questi due rami. Non crearne altri, né in locale né
sul remoto: niente rami di lavoro, di prova o intestati a una singola richiesta.

| Ramo | Contenuto | Che cosa ci va |
| --- | --- | --- |
| `main` | app desktop/locale (variante desktop dell'app web) | modifiche a `app.py`, `web/`, ai test desktop |
| `copilot/supabase-config-storage` | hosting web su Supabase | le stesse modifiche, adattate a `render_start.py`/`fly_start.py` e allo storage Supabase |

Regole:

- Ogni modifica si applica **direttamente** sul ramo che le compete, scelto tra
  questi due: mai su un ramo temporaneo da unire poi.
- Una modifica all'app web va su `main` **e** su
  `copilot/supabase-config-storage`, con **due commit separati** (vedi sopra).
- Prima di lavorare, aggiorna il ramo dal remoto (`git pull --ff-only`) e lavora
  lì. Non cambiare ramo dentro un worktree aperto da altri.
- Se compare un ramo oltre a questi due, è un residuo: segnalalo e rimuovilo
  invece di lavorarci.
- Le regole di consegna restano quelle: nessun ramo si fonde con un altro, in
  nessuna direzione.

## Segreti e configurazione

Non inserire chiavi API, token o password nel repository, nei test o nei file di
stato. `config.json` e `workflows.json` sono già ignorati da git.

- Desktop: la configurazione resta nei file JSON locali accanto all'app.
- Hosting: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `APP_USERNAME` e
  `APP_PASSWORD` vanno impostati come variabili d'ambiente o segreti del servizio,
  mai nel codice. La service role key non deve mai raggiungere il browser.

## Avvio e test

Desktop:

```bash
python -m pip install -r requirements.txt
python linux_start.py
python -m unittest discover -s tests
```

Hosting (in locale, con `python app.py` la persistenza Supabase non è attiva):

```bash
python -m pip install -r requirements.txt
python render_start.py   # solo per il deploy hosted
python -m unittest discover -s tests
```

In questo ambiente cloud non c'è browser e non è possibile completare un deploy
interattivo: segnala i passaggi di hosting che richiedono l'accesso dell'utente
invece di simularli.
