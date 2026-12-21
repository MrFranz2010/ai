# NOKK — assistente AI locale

NOKK è un'app web Python per chattare con le API di OpenAI, Anthropic,
Google Gemini, Mistral AI, Groq, DeepSeek, xAI (Grok) o OpenRouter, senza
Ollama o Node.js. Con il provider **API compatibile OpenAI** puoi collegare
anche altri servizi, come Together AI, Fireworks o un server LM Studio: basta
indicare l'indirizzo di base dell'API (per esempio `https://api.together.xyz/v1`)
e il nome del modello. Gli endpoint remoti richiedono `https://`; `http://`
è accettato solo per `localhost`, così il backend non può raggiungere altri
host della rete.

## Hosting online (Render + Supabase)

Questo branch può essere distribuito su Render. In quel caso configurazione,
procedure, calendario, Telegram e cronologia chat sono salvati nella tabella
privata `app_state` di Supabase e sopravvivono ai riavvii, invece di usare i
file JSON locali. Imposta `SUPABASE_URL` e `SUPABASE_SERVICE_ROLE_KEY` come
variabili segrete del servizio, esegui [`supabase/schema.sql`](supabase/schema.sql)
e segui [`RENDER_DEPLOY.md`](RENDER_DEPLOY.md). Non esporre la service role key
nel browser o nel repository.

## Memoria a lungo termine condivisa

Oltre alla memoria personale (`memories.json`), NOKK ha una memoria a lungo
termine condivisa fra tutte le chat e tutti i client (web, NOKK Mobile, NOKK
CLI, dock). Ogni ricordo ha un identificativo, un testo e la data di creazione;
la data di modifica cambia quando il ricordo viene aggiornato. L'archivio è
`shared_memory.json` accanto a `config.json` (per ogni utente, nella sua cartella
`users/<nome>`). Sull'hosting lo stesso file passa dallo storage Supabase già
usato per gli altri dati, senza cambiare rotte o campi.

I ricordi vengono aggiunti al prompt di sistema di ogni chat entro una quota del
budget esistente `context_token_budget` (al massimo 800 token, con i ricordi più
recenti per primi). L'assistente li gestisce con gli strumenti `save_memory`,
`update_memory`, `forget_memory` e `list_memories`, per esempio quando l'utente
dice «ricorda che...» o esprime una preferenza stabile. I duplicati vengono
ignorati e i segreti (password, chiavi API, token) vengono rifiutati.

API, con le stesse regole di accesso delle altre rotte `/api` (permesso
`memory`):

- `GET /api/memories` elenca i ricordi.
- `POST /api/memories` con `{"action": "save", "text": "..."}` aggiunge un
  ricordo.
- `POST /api/memories` con `{"action": "update", "id": "...", "text": "..."}`
  oppure `PUT /api/memories` con `id` e `text` modificano un ricordo.
- `DELETE /api/memories?id=...` (o `POST` con `{"action": "delete", "id": "..."}`)
  elimina un ricordo.

In **Impostazioni → Memoria** puoi vedere, aggiungere, modificare ed eliminare i
ricordi.

## Ricerca Google

L'assistente usa lo strumento `web_search`, che restituisce titolo, URL ed
estratto dei risultati. **Non serve alcuna chiave a pagamento**: senza
configurazione usa DuckDuckGo tramite la sua pagina HTML pubblica e, se
DuckDuckGo non risponde o chiede una verifica anti-bot, ripiega su Yahoo e
poi su Bing.

Sono supportati anche provider opzionali con piano gratuito senza carta:

- **Exa**: imposta `EXA_API_KEY` (crediti gratuiti iniziali e mensili).
- **Tavily**: imposta `TAVILY_API_KEY` (circa 1.000 ricerche al mese).

L'ordine è Exa, Tavily, DuckDuckGo, Yahoo, Bing e infine Serper se la vecchia
`SERPER_API_KEY` è ancora presente. Serper non è più obbligatorio e non viene
usato se non configurato. Se nessun motore risponde, NOKK ripiega sulle voci di
Wikipedia, segnalando che non si tratta di notizie aggiornate.

Le chiavi restano solo lato server e non vengono salvate in Supabase, nel
repository o nella cronologia chat. Le query vengono inviate al provider scelto:
non inserire dati riservati. DuckDuckGo può temporaneamente bloccare le
richieste automatizzate: in quel caso NOKK prova automaticamente con Yahoo e
poi con Bing, scartando i risultati di Bing che non riguardano la query,
mentre Exa o Tavily restano i provider più affidabili.

## Google Calendar

Puoi collegare il tuo Google Calendar e lasciare che l'assistente legga,
crei o elimini eventi con lo strumento `google_calendar`.

1. In Google Cloud Console crea un progetto e abilita la **Google Calendar API**.
2. Crea un client OAuth di tipo **Applicazione web**.
3. Apri **Impostazioni → Google Calendar** in NOKK, copia l'URI di
   reindirizzamento mostrato (nel deploy hosted è l'indirizzo Render del
   servizio seguito da `/oauth/google/callback`) e incollalo tra gli URI
   autorizzati del client.
4. Salva client ID, client secret e ID del calendario, premi **Collega Google
   Calendar** e autorizza l'accesso: NOKK chiede solo `calendar.events`.

Client ID, client secret e token di aggiornamento restano lato server: il
secret non viene mai restituito all'interfaccia e `google_calendar.json` è
salvato nella tabella privata `app_state` su Supabase, insieme al resto della
configurazione, quindi non finisce nel repository né nella cronologia chat. Se
preferisci, fornisci le credenziali con `GOOGLE_CLIENT_ID` e
`GOOGLE_CLIENT_SECRET` e imposta l'URI con `GOOGLE_OAUTH_REDIRECT_URI`. Per un
calendario diverso da quello principale indica il suo ID nelle impostazioni;
**Disconnetti** rimuove il token salvato.

## Avvio

1. Installa Python 3.10 o successivo.
2. Installa la dipendenza per leggere i PDF: `python -m pip install -r requirements.txt`.
3. Apri un terminale in questa cartella ed esegui `python app.py`.
4. Apri <http://127.0.0.1:8000> nel browser.
5. In **Impostazioni**, scegli il provider, il modello e inserisci una chiave
   API ottenuta dal provider. Puoi anche impostare le istruzioni permanenti
   dell'assistente: vengono salvate in locale e incluse in ogni richiesta.

Per usare OpenRouter, crea una chiave su <https://openrouter.ai/keys> e scegli
**OpenRouter · modelli gratuiti automatici**. Il router `openrouter/free`
seleziona automaticamente un modello gratuito disponibile. L'app non usa
modelli a pagamento con questa opzione; i modelli gratuiti possono comunque
avere limiti di richiesta, disponibilità o tempi di attesa. OpenRouter inoltra
i messaggi al provider del modello scelto: evita di inviare dati sensibili.
La selezione automatica avviene a ogni richiesta; non garantisce un nuovo
tentativo se una richiesta fallisce dopo essere stata instradata.

Dettagli sul [router gratuito di OpenRouter](https://openrouter.ai/docs/guides/routing/routers/free-router.md).

Per gli altri provider, il nome del modello deve essere disponibile per la tua
chiave e il tuo account; il loro uso può comportare costi.

La configurazione, inclusa la chiave API, viene salvata in `config.json` nella
cartella di configurazione dell'utente:

- Linux: `~/.config/assistente-ai/config.json` (o `$XDG_CONFIG_HOME/assistente-ai/config.json`)
- Windows: `%APPDATA%\assistente-ai\config.json`

Puoi specificare un altro percorso impostando `AI_CONFIG_FILE` prima di avviare
l'applicazione. Su Linux il file viene creato con permessi `600` (solo il tuo
utente può leggerlo o modificarlo). Su Windows eredita i permessi della
cartella del profilo utente. La chiave è salvata in chiaro: non condividere il
file, non inserirlo nel controllo versione e non rendere il server accessibile
a Internet. `/api/config` non restituisce mai la chiave al browser.
Il token Telegram viene salvato separatamente in `telegram.json`, accanto alla
configurazione, con le stesse protezioni locali.

## Plugin di Claude Code

NOKK può leggere i plugin di Claude Code e usarne skill, comandi e agenti
durante una chat. I plugin si indicano nel file di configurazione, nella
chiave `claude_plugins`, con i percorsi assoluti delle cartelle:

```json
{
  "claude_plugins": [
    "/home/tuo-utente/.claude/plugins/miei-plugin"
  ]
}
```

Ogni cartella è un plugin se contiene `.claude-plugin/plugin.json`; se invece
è la cartella che raccoglie più plugin, NOKK legge quelli al suo interno.
Vengono usati:

- `skills/<nome>/SKILL.md`, con `name` e `description` nel frontmatter;
- `commands/**/*.md`, con il nome ricavato dal percorso;
- `agents/*.md`;
- i server MCP dichiarati in `.mcp.json`, avviati come quelli di
  `mcp_servers` (i nomi già configurati hanno la precedenza).

L'assistente vede l'elenco di skill, comandi e agenti nella sua istruzione di
sistema e ne legge il contenuto con lo strumento `claude_plugin` quando è
pertinente. Hook e marketplace dei plugin non vengono eseguiti e i plugin non
aggiungono permessi: restano validi i limiti del terminale e delle conferme.
Un plugin invalido viene saltato senza bloccare la chat.

I comandi dei plugin compaiono anche nella chat come `/nome`, con la descrizione
nel menu che si apre digitando la barra. Se il nome è già usato da un comando
integrato vince quello integrato; per evitare ambiguità puoi scrivere
`/plugin:nome`. L'invio espande le istruzioni del comando nel messaggio e la
risposta arriva come normale turno di chat, con gli argomenti indicati dopo il
comando.

### Come integrare un plugin

1. **Procura la cartella del plugin.** Va bene un plugin scaricato da un
   marketplace o da un repository, oppure una cartella di plugin già usata da
   Claude Code (per esempio sotto `~/.claude/plugins/`). Con git:

   ```bash
   mkdir -p plugins
   git clone https://github.com/esempio/mio-plugin.git plugins/mio-plugin
   ```

   Se il repository contiene più plugin, puoi indicare la cartella che li
   racchiude: NOKK legge quelli che hanno il manifest.

2. **Controlla la struttura.** Un plugin valido ha il manifest e almeno uno
   tra skill, comandi, agenti o server MCP:

   ```text
   mio-plugin/
   ├── .claude-plugin/plugin.json
   ├── skills/riassumi/SKILL.md
   ├── commands/review/pr.md
   ├── agents/helper.md
   └── .mcp.json
   ```

   In `plugin.json` servono almeno `name` e `description`; in ogni `SKILL.md`
   servono `name` e `description` nel frontmatter, perché è la descrizione che
   l'assistente usa per capire quando leggere la skill:

   ```markdown
   ---
   name: riassumi
   description: Riassume un documento lungo in punti chiave.
   ---

   Leggi il documento indicato e restituisci al massimo dieci punti.
   ```

3. **Includi i plugin nel deploy.** Su un'istanza hosted il filesystem è
   effimero: la cartella dei plugin deve stare nell'immagine (per esempio
   `plugins/` nella radice del repository, copiata dal `Dockerfile`) oppure in
   un volume persistente montato sul servizio. Il percorso che finisce in
   configurazione è quello assoluto dentro il container, non quello del tuo
   computer.

4. **Aggiungi il percorso alla configurazione.** La configurazione hosted vive
   nella riga `app_state` su Supabase, quindi `claude_plugins` si salva con una
   richiesta autenticata a `POST /api/config` (provider, modello e le altre
   chiavi restano quelli già salvati):

   ```bash
   curl -X POST https://tuo-dominio/api/config \
     -H 'Content-Type: application/json' \
     -b 'nokk_session=...' \
     -d '{"claude_plugins": ["/app/plugins/mio-plugin"]}'
   ```

   I percorsi relativi vengono rifiutati e le cartelle devono esistere: se il
   deploy cambia, ripeti il salvataggio con il percorso nuovo.

5. **Verifica che NOKK lo legga.** Nei log del servizio un plugin invalido
   compare come `Plugin Claude Code: ...`; poi chiedi in chat per esempio
   «elenca i plugin configurati» oppure «usa la skill riassumi su questo testo»:
   l'assistente chiama `claude_plugin` e segue il contenuto.

Se qualcosa non compare: un percorso relativo o inesistente blocca solo quella
voce con un avviso, un manifest mancante o illeggibile fa saltare il plugin, un
server MCP con lo stesso nome di uno in `mcp_servers` viene ignorato, e oltre
200 elementi tra skill, comandi e agenti i successivi non vengono letti.

### Store integrato

In **Impostazioni → Plugin** c'è uno store che installa i plugin dai
marketplace di Claude Code. Si aggiunge una sorgente (l'indirizzo di un
repository con `.claude-plugin/marketplace.json`, per esempio
`https://github.com/anthropics/claude-plugins-official`, oppure il percorso di
una cartella locale), si preme **Aggiorna elenco** e accanto a ogni plugin
compare **Installa**.

L'installazione scarica il marketplace con git nella cache `plugins/.marketplaces`
e copia la cartella del plugin in `plugins/<nome>`, aggiungendola a
`claude_plugins`: skill, comandi e agenti sono disponibili dalla chat successiva.
**Rimuovi** cancella la cartella e toglie il plugin dalla configurazione.
Su un'istanza hosted il filesystem è effimero: la cartella `plugins/` sopravvive
solo fino al redeploy, quindi per tenere un plugin copia la sua cartella
nell'immagine (o in un volume persistente) e installalo di nuovo dopo il deploy.
I percorsi delle sorgenti restano nella chiave `plugin_sources` della
configurazione:

```json
{
  "plugin_sources": ["https://github.com/anthropics/claude-plugins-official"]
}
```

Sono supportate le sorgenti dei plugin che indicano una cartella relativa al
marketplace (`./plugins/nome`), un repository GitHub, un URL git o un
`git-subdir`. Le sorgenti `npm` e i comandi non vengono eseguiti: in quel caso
lo store risponde che il tipo non è supportato. L'indirizzo del marketplace
deve essere `https://` (o `http://`) senza credenziali, oppure una cartella
assoluta; `plugins/` è ignorato da git e non finisce negli aggiornamenti.

Installare un plugin significa eseguire codice: i suoi server MCP partono con
i permessi di NOKK e le sue istruzioni entrano nel prompt dell'assistente.
Aggiungi solo marketplace fidati. Un plugin installato a mano resta valido
anche senza lo store; lo store mostra solo quelli che ha installato lui.

Lo store ricorda da quale marketplace ha preso ogni plugin in
`plugins/.installed.json`. Quando il marketplace dichiara una versione diversa
da quella installata, accanto al plugin compare **Aggiorna** (e in alto
**Aggiorna N plugin**): la cartella viene sostituita con la nuova versione e,
se il nuovo manifest non è valido, resta quella precedente. I plugin
installati a mano non hanno un marketplace di origine, quindi vanno aggiornati
sostituendo la cartella.

Il terminale della pagina web agisce sulla macchina che ospita NOKK. Un client
che esegue i comandi sul proprio computer può inviare `terminal_enabled: false`
e `local_terminal: true` nella richiesta di chat: il server toglie il tool
terminale e lascia che sia il client a proporre ed eseguire i comandi locali.
La configurazione salvata del server non viene modificata.

Il terminale della pagina web agisce sulla macchina che ospita NOKK. Un client
che esegue i comandi sul proprio computer può inviare `terminal_enabled: false`
e `local_terminal: true` nella richiesta di chat: il server toglie il tool
terminale e lascia che sia il client a proporre ed eseguire i comandi locali.
La configurazione salvata del server non viene modificata.

## Comandi con `/` nella chat

Digitando `/` compare l'elenco dei comandi, filtrabile man mano che scrivi;
Tab o Invio completano il nome, le frecce scorrono, Esc chiude. Quelli
integrati sono:

- `/promemoria <testo>`, `/compiti`, `/meteo`;
- `/codice`, `/studio`, `/analista`, che impostano la modalità della chat;
- `/riassumi`, `/azioni`, `/copia`, `/esporta`, che lavorano sulla conversazione;
- `/nuova`, che apre una conversazione vuota, e `/aiuto`, che elenca i comandi
  disponibili, compresi quelli dei plugin.

Il testo dopo il comando è l'argomento: per esempio `/codice sistemami il test`
attiva la modalità e invia subito la richiesta. Un comando sconosciuto viene
inviato come messaggio normale.

### Come integrare un plugin

1. **Procura la cartella del plugin.** Va bene un plugin scaricato da un
   marketplace o da un repository, oppure una cartella di plugin già usata da
   Claude Code (per esempio sotto `~/.claude/plugins/`). Con git:

   ```bash
   mkdir -p ~/plugins
   git clone https://github.com/esempio/mio-plugin.git ~/plugins/mio-plugin
   ```

   Se il repository contiene più plugin, puoi indicare la cartella che li
   racchiude: NOKK legge quelli che hanno il manifest.

2. **Controlla la struttura.** Un plugin valido ha il manifest e almeno uno
   tra skill, comandi, agenti o server MCP:

   ```text
   mio-plugin/
   ├── .claude-plugin/plugin.json
   ├── skills/riassumi/SKILL.md
   ├── commands/review/pr.md
   ├── agents/helper.md
   └── .mcp.json
   ```

   In `plugin.json` servono almeno `name` e `description`; in ogni `SKILL.md`
   servono `name` e `description` nel frontmatter, perché è la descrizione che
   l'assistente usa per capire quando leggere la skill:

   ```markdown
   ---
   name: riassumi
   description: Riassume un documento lungo in punti chiave.
   ---

   Leggi il documento indicato e restituisci al massimo dieci punti.
   ```

3. **Aggiungi il percorso alla configurazione.** In `config.json` (accanto a
   NOKK) inserisci il percorso **assoluto** in `claude_plugins`:

   ```json
   {
     "claude_plugins": ["/home/tuo-utente/plugins/mio-plugin"]
   }
   ```

   I percorsi relativi vengono rifiutati e le cartelle devono esistere. Se
   modifichi il file a mano, riavvia NOKK: la configurazione viene letta
   all'avvio, e le altre impostazioni salvate dalla pagina Impostazioni non
   cancellano `claude_plugins`.

4. **Verifica che NOKK lo legga.** Da terminale, nella cartella di NOKK:

   ```bash
   python - <<'EOF'
   from claude_plugins import load_claude_plugins
   catalogo = load_claude_plugins(["/home/tuo-utente/plugins/mio-plugin"])
   print(catalogo.list())
   print(catalogo.warnings)
   EOF
   ```

   L'elenco deve contenere le voci `skill:`, `command:` e `agent:`. Poi chiedi
   in chat per esempio «elenca i plugin configurati» oppure «usa la skill
   riassumi su questo testo»: l'assistente chiama `claude_plugin` e segue il
   contenuto.

Se qualcosa non compare: un percorso relativo o inesistente blocca solo quella
voce con un avviso, un manifest mancante o illeggibile fa saltare il plugin
(il motivo appare nei log come `Plugin Claude Code: ...`), un server MCP con lo
stesso nome di uno in `mcp_servers` viene ignorato, e oltre 200 elementi tra
skill, comandi e agenti i successivi non vengono letti.

### Store integrato

In **Impostazioni → Plugin** c'è uno store che installa i plugin dai
marketplace di Claude Code. Si aggiunge una sorgente (l'indirizzo di un
repository con `.claude-plugin/marketplace.json`, per esempio
`https://github.com/anthropics/claude-plugins-official`, oppure il percorso di
una cartella locale), si preme **Aggiorna elenco** e accanto a ogni plugin
compare **Installa**.

L'installazione scarica il marketplace con git nella cache `plugins/.marketplaces`
e copia la cartella del plugin in `plugins/<nome>`, aggiungendola a
`claude_plugins`: skill, comandi e agenti sono disponibili dalla chat successiva.
**Rimuovi** cancella la cartella e toglie il plugin dalla configurazione.
I percorsi delle sorgenti restano nella chiave `plugin_sources` della
configurazione:

```json
{
  "plugin_sources": ["https://github.com/anthropics/claude-plugins-official"]
}
```

Sono supportate le sorgenti dei plugin che indicano una cartella relativa al
marketplace (`./plugins/nome`), un repository GitHub, un URL git o un
`git-subdir`. Le sorgenti `npm` e i comandi non vengono eseguiti: in quel caso
lo store risponde che il tipo non è supportato. L'indirizzo del marketplace
deve essere `https://` (o `http://`) senza credenziali, oppure una cartella
assoluta; `plugins/` è ignorato da git e non finisce negli aggiornamenti.

Installare un plugin significa eseguire codice: i suoi server MCP partono con
i permessi di NOKK e le sue istruzioni entrano nel prompt dell'assistente.
Aggiungi solo marketplace fidati. Un plugin installato a mano resta valido
anche senza lo store; lo store mostra solo quelli che ha installato lui.

Lo store ricorda da quale marketplace ha preso ogni plugin in
`plugins/.installed.json`. Quando il marketplace dichiara una versione diversa
da quella installata, accanto al plugin compare **Aggiorna** (e in alto
**Aggiorna N plugin**): la cartella viene sostituita con la nuova versione e,
se il nuovo manifest non è valido, resta quella precedente. I plugin
installati a mano non hanno un marketplace di origine, quindi vanno aggiornati
sostituendo la cartella.

Il terminale della pagina web agisce sulla macchina che ospita NOKK. Un client
che esegue i comandi sul proprio computer può inviare `terminal_enabled: false`
e `local_terminal: true` nella richiesta di chat: il server toglie il tool
terminale e lascia che sia il client a proporre ed eseguire i comandi locali.
La configurazione salvata del server non viene modificata.

## Terminale, file e approvazione

Il terminale dell'assistente lavora con la cartella di lavoro configurata come
punto di partenza, non come prigione: i comandi girano con i permessi dell'utente
che avvia NOKK e possono leggere e scrivere qualsiasi percorso a cui quell'utente
ha accesso. L'impostazione **Approvazione dei comandi** ha tre modalità:

- **Chiedi conferma per ogni comando** (predefinita): il comando resta in attesa
  finché non lo approvi dalla chat.
- **Automatico solo per letture consentite**: `pwd`, `ls` e la lettura dei file
  passano da soli, tutto il resto aspetta la conferma.
- **Nessun limite**: ogni comando parte subito, senza conferme, e vale per la
  lettura e la scrittura dei file. È la modalità per sviluppare davvero: clonare
  repository, installare pacchetti, compilare e avviare applicazioni.

Le tre modalità hanno gli stessi tempi: un comando può restare attivo fino a
cinque minuti e restituisce fino a 60.000 caratteri di output. Per server e build
più lunghi conviene avviarli in background con l'output su un file
(`nohup ./avvia.sh > app.log 2>&1 &`) e leggere il log: la chat non aspetta un
processo che resta aperto. Con “Nessun limite” l'assistente può usare `git clone`,
`pip install`, `npm install`, `apt-get install -y` quando l'utente ha i permessi,
creare progetti, compilare e avviare server. Le installazioni di sistema possono
richiedere `sudo`, che in una sessione non interattiva fallisce se chiede la
password: in quel caso installa i pacchetti necessari all'utente o chiedi di
farlo a mano.

“Nessun limite” toglie la rete di sicurezza: qualsiasi istruzione, anche quella
contenuta in un file o in una pagina letta dall'assistente, può diventare un
comando eseguito. Attivala solo su una macchina tua e con contenuti di cui ti
fidi; la diagnostica la segnala come avviso.

## Diagnostica

In **Impostazioni → Aggiornamenti → Diagnostica** c'è un controllo rapido che
non fa chiamate di rete e non avvia server. Riassume, con stato ok / avviso /
errore:

- commit e branch installati, o l'assenza del repository git;
- presenza e permessi di `config.json`;
- provider e modello configurati, con la chiave API presente;
- password di accesso attiva o no;
- cartella di lavoro esistente e scrivibile;
- server MCP configurati e stato del terminale;
- plugin configurati, con gli avvisi dei manifest rotti, e plugin dello store;
- spazio libero su disco.

Lo stesso risultato è disponibile da `GET /api/doctor`, protetto dalla sessione
come le altre API. Non controlla la raggiungibilità del provider né gli
aggiornamenti: per quelli ci sono il pulsante “Controlla” e la prova di
connessione.

## Consapevolezza operativa

NOKK riceve nel system prompt una descrizione del proprio stato: identità di
assistente software, provider e modello in uso, modalità, numero di attività
attive, terminale e strumenti disponibili. La descrizione include anche i limiti:
NOKK non ha sensi, non percepisce file o rete senza uno strumento e non deve
dichiarare azioni non confermate. Non vengono esposte chiavi API o altri segreti.

NOKK non modifica calendario o attività come effetto collaterale: i comandi da
terminale, le operazioni sui file e le richieste di codice non possono creare
eventi. La modifica richiede una richiesta esplicita dell'utente nell'ultimo
messaggio; in caso contrario il tool viene rifiutato senza salvare nulla. NOKK
non riprova lo stesso tool: chiede cosa intende oppure passa agli strumenti del
codice. Le richieste sul software NOKK, sul codice o sul repository non
espongono al modello calendario, attività o planner, anche dopo un semplice
“continua”.

## Aggiornamenti

L'hosting non esegue aggiornamenti Git a runtime: il codice viene aggiornato
solo con un nuovo deploy del repository, così un riavvio o un deploy non
modificano file mentre il servizio è in esecuzione. La variante desktop può
controllare il branch e applicare fast-forward sicuri all'avvio con
`NOKK_AUTO_UPDATE=0` come opt-out.

## Attività persistenti

I metadati delle richieste vengono salvati in `jobs.json` nella tabella privata
`app_state` di Supabase e sopravvivono ai riavvii. Se applichi lo schema su un
database esistente, esegui anche
[`supabase/migrations/2026-11-16_jobs_key.sql`](supabase/migrations/2026-11-16_jobs_key.sql).
Al riavvio le attività rimaste in corso vengono chiuse come fallite.

Gli errori transitori del provider (`408`, `425`, `429`, `5xx`, timeout e
connessione interrotta) vengono ritentati fino a tre volte con attesa crescente.
Gli errori di autenticazione, modello o richiesta non vengono ritentati.

`GET /api/v1/jobs` restituisce attività recenti, provider, modello, durata,
tentativi e ultimo errore.

## Cosa fa e cosa non fa ancora

- La pagina web permette di configurare provider e modello e mantenere una
  conversazione finché la pagina resta aperta.
- La barra di ricerca centrale apre le applicazioni e le azioni di NOKK
  (Ctrl+K su Windows/Linux, Cmd+K su macOS). Chat, calendario, attività,
  procedure, impostazioni e stato della macchina sono raggiungibili dal menu;
  le finestre possono essere spostate, ridotte a icona, ripristinate e
  ingrandite.
- Calendario e attività vengono salvati in `planner.json` nella cartella di
  configurazione locale. Il calendario gestisce appuntamenti con data, ora e
  note; le attività possono avere una scadenza ed essere completate, con
  ricerca e filtri per attività da fare, scadute e completate. NOKK può leggere
  e modificare calendario, attività e procedure tramite strumenti AI. I dati
  vengono inviati al provider solo quando una richiesta richiede l'uso di
  queste sezioni.
- Lo stato della macchina mostra sistema operativo, versione Python, processori
  disponibili, memoria, spazio disco e tempo dall'avvio. Non mostra hostname,
  nome utente o percorsi personali.
- L'interfaccia NOKK usa il tema scuro per impostazione predefinita; il pulsante
  nella barra superiore alterna tema scuro e chiaro e ricorda la scelta nel
  browser.
- Puoi allegare fino a 22 file per messaggio, con un massimo di 20 immagini,
  4 MB per file e 40 MB in totale: testo,
  codice, PDF, DOCX e immagini PNG, JPEG, WEBP o GIF. Il testo dei documenti
  viene estratto localmente; i PDF scansionati richiedono OCR e non sono
  supportati. Le immagini vengono inviate al provider e richiedono un modello
  con supporto visivo. I file non vengono salvati dall'app, ma il loro
  contenuto e la conversazione vengono inviati al provider scelto; evita
  documenti sensibili e controlla le condizioni del provider.
- Le impostazioni sono divise in sezioni richiudibili: connessione,
  personalità, voce, strumenti e Telegram.
- L'assistente può consultare anche lo stato macchina e le impostazioni non
  sensibili. Chiavi API, token Telegram e istruzioni personalizzate non vengono
  esposti agli strumenti AI. Lo stato macchina è disponibile in sola lettura.
- Puoi salvare fino a 30 procedure con istruzioni riutilizzabili. Avviarle
  inserisce il testo nella chat senza inviarlo automaticamente: puoi rivederlo,
  modificarlo e inviarlo tu. Le procedure sono salvate in `workflows.json`
  accanto alla configurazione.
- Nelle impostazioni puoi personalizzare il prompt di sistema dell'assistente
  (fino a 10.000 caratteri); lasciandolo vuoto vengono usate le istruzioni
  predefinite dell'applicazione.
- La chat offre dettatura STT, wake word configurabile e lettura TTS delle
  risposte. La wake word va attivata con il relativo pulsante a ogni apertura
  della pagina; mentre è attiva, resta in ascolto dopo i comandi e prova a
  riavviarsi circa 300 ms dopo un'interruzione del browser. Se il browser non
  riesce ad avviare il microfono, i tentativi aumentano gradualmente fino a
  2 secondi. Anche quando cambi scheda, il browser o il sistema operativo
  possono sospendere il microfono: il riconoscimento non è garantito a pagina
  chiusa o quando il browser lo limita. La voce dettata resta nel compositore
  e non viene inviata da sola. STT usa il riconoscimento vocale integrato nel browser: a seconda
  del browser, l'audio può essere elaborato da un servizio online. TTS usa le
  voci del browser. Queste funzioni richiedono un browser compatibile e, per il
  microfono, il relativo permesso.
- Il pannello dei messaggi scorre indipendentemente dal resto della pagina;
  barra laterale e compositore restano fermi.
- Le risposte dell'assistente supportano Markdown comune: titoli, enfasi,
  liste, citazioni, link, tabelle e blocchi di codice. L'HTML ricevuto dal
  modello non viene eseguito.
- Il backend invia i messaggi direttamente al provider selezionato. La chiave
  API non viene salvata dal browser né inclusa nella cronologia.
- L'uso del terminale è disattivato inizialmente. Se lo abiliti nelle
  impostazioni, l'assistente può proporre comandi nella cartella di lavoro
  selezionata: in modalità standard devi approvare ogni comando mostrando
  anteprima, cartella e output. I comandi approvati girano con i permessi del
  tuo utente e **non** sono confinati alla cartella di lavoro; controllali prima
  di approvarli.
- La modalità automatica esegue senza richiesta solo `pwd`, `ls`, `cat`,
  `head`/`tail` su file locali non sensibili della cartella e fino a 100 KB.
  Non abilita scrittura o composizione di comandi. Gli altri comandi richiedono
  comunque conferma. I comandi manuali hanno un timeout di 30 secondi e
  l'output mostrato è limitato.
- Il terminale supporta richieste di funzione dei provider OpenAI, Anthropic,
  Google e OpenRouter; il modello e il provider devono supportare l'uso degli
  strumenti.
- Puoi collegare un bot Telegram dalle impostazioni. Il token viene verificato
  con `getMe` e salvato solo nel file locale `telegram.json`; non viene mai
  restituito all'interfaccia o all'assistente. Il processo locale usa il
  long-polling Telegram, senza webhook o porte Internet in ingresso. Genera un
  codice temporaneo e invia `/pair CODICE` al bot in una chat privata per
  autorizzarla; le chat non associate e i gruppi vengono ignorati. Per
  proteggere il computer, le chat Telegram non possono usare il terminale.
  Messaggi e contesto della chat autorizzata vengono inoltrati al provider AI
  configurato; disconnettere il bot rimuove token e chat autorizzate.
- Puoi collegare Google Calendar dalle impostazioni con un client OAuth
  personale; credenziali e token restano lato server (in `app_state` su
  Supabase) e l'assistente può leggere, creare o eliminare eventi con lo
  strumento `google_calendar`.
- Non esegue ancora codice generato come skill né si auto-modifica.
- La cronologia delle conversazioni è disponibile nel deploy online e viene
  salvata in Supabase; con `python app.py` in locale la pagina non mostra il
  pannello delle chat salvate. La configurazione resta salvata tra i riavvii.

La creazione e l'attivazione di skill generate sono una fase successiva.

## Server MCP esterni

NOKK può avviare server MCP locali via stdio e usarne i tool durante una chat.
I server si configurano nel file di configurazione, nella chiave `mcp_servers`:

```json
{
  "mcp_servers": [
    {
      "name": "filesystem",
      "command": "npx",
      "args": [
        "-y",
        "@modelcontextprotocol/server-filesystem",
        "/home/tuo-utente/progetti"
      ],
      "enabled": true
    }
  ]
}
```

I tool vengono esposti al modello come `mcp_<server>_<tool>`; NOKK scopre la
lista all'avvio di ogni richiesta e inoltra le chiamate allo stesso processo.
`env` può aggiungere variabili d'ambiente, mentre quelle del server non
necessarie non vengono ereditate. Un server che non parte viene saltato senza
bloccare la chat.

In **Impostazioni → Strumenti → Server MCP** puoi fare la stessa cosa senza
modificare il file: aggiungi nome, comando, argomenti (con le virgolette per i
percorsi che contengono spazi) e variabili d'ambiente una per riga
(`CHIAVE=valore`). Ogni server ha **Prova**, che lo avvia una volta e mostra i
tool trovati, e **Rimuovi**. I valori delle variabili d'ambiente non tornano
mai al browser: la pagina vede solo i loro nomi.

Il comando del server esegue codice sulla macchina di NOKK: configura solo
server fidati e limita gli argomenti alla cartella che vuoi rendere accessibile.
Le chiamate MCP non passano dalla conferma dei comandi del terminale, quindi il
contenuto a cui il server può accedere dipende dai suoi permessi.

## Altri programmi NOKK

NOKK ha anche tre programmi separati, ognuno con il proprio repository:

- **NOKK Terminal** (`nokk_cli.py`, `nokk_tui.py`): client da terminale per il
  server NOKK locale o hosting — <https://github.com/MrFranz2010/nokk-cli>.
- **NOKK Mobile** (Android): app per il telefono, con chat, bot, pipeline, piano
  e widget — <https://github.com/MrFranz2010/nokk-mobile>. Le APK sono nella
  sezione Releases di quel repository.
- **NOKK Dock**: dock da scrivania per il computer —
  <https://github.com/MrFranz2010/nokk-dock>.

Questi programmi non stanno in questo repository: si installano e si aggiornano
dal loro repository. Parlano con lo stesso server NOKK, quindi basta indicare
l'indirizzo del server e la password, se è attiva.

## Test

Esegui `python -m unittest discover -s tests`.
