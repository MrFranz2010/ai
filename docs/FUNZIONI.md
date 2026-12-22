# Cosa sa fare NOKK oggi

Elenco pratico delle funzioni attive. Per ognuna: a cosa serve e cosa deve
esserci perché funzioni.

## Base

| Funzione | Cosa fa | Cosa serve |
| --- | --- | --- |
| Chat web | Conversazione con l'assistente dal browser, con cronologia delle chat. | Server acceso e una chiave API configurata. |
| Memoria personale | Ricordi su di te e sulle tue preferenze, usati in ogni chat. | Niente: i ricordi stanno in `memories.json`. |
| Memoria condivisa | Ricordi uguali per web, telefono, dock e CLI. | Niente; sull'hosting passano da Supabase. |
| Riepilogo del giorno | Messaggio breve con saluto, meteo, impegni di oggi e domani e i commit GitHub di oggi. Il server lo rifà ogni ora e al cambio di giorno; la scheda in cima alla chat si aggiorna da sola. | Interruttore attivo in Impostazioni; la città del meteo; facoltativi: Google Calendar e `GITHUB_TOKEN`. |
| Modalità e comandi `/` | `/codice`, `/studio`, `/analista` cambiano il modo di rispondere; `/meteo`, `/promemoria`, `/nuova`, `/aiuto`, `/esporta` sono scorciatoie. | Niente. |
| Ricerca web | Cerca sul web e legge i risultati, senza chiave a pagamento (DuckDuckGo, poi Yahoo e Bing). | Connessione a internet. Facoltative le chiavi Exa e Tavily. |
| Provider a scelta | OpenAI, Anthropic, Gemini, Mistral, Groq, DeepSeek, xAI, OpenRouter o un endpoint compatibile OpenAI (Ollama, LM Studio, Together…). | La chiave API del provider scelto e il nome del modello. |
| Terminale con approvazione | L'assistente propone comandi; tu li approvi dalla chat, dalla web o dal telefono. | Impostazione dell'approvazione e attesa massima. |
| Approvazione dal telefono | Il telefono riceve un avviso push quando un comando aspetta il via libera. | App NOKK Mobile con il token push e Firebase configurato sul server. |

## Calendario, tempo e promemoria

| Funzione | Cosa fa | Cosa serve |
| --- | --- | --- |
| Google Calendar | Legge, crea ed elimina eventi, e riassume gli impegni. | Client ID, client secret e calendario collegato in Impostazioni. |
| Calendario nella chat web | Vista degli eventi dentro NOKK, con importazione da file. | Almeno un calendario collegato o importato. |
| Meteo | Meteo della città configurata, anche nella chat con `/meteo`. | La città in Impostazioni → Dati e notifiche. |
| Promemoria e attività | Promemoria e attività ripetute, con ricerca nella chat con `Ctrl+K`. | Niente. |

## Voce e telefono

| Funzione | Cosa fa | Cosa serve |
| --- | --- | --- |
| Voce con «hey nokk» | Ascolto della parola di sveglia, poi la richiesta a voce e la risposta letta. | Permesso microfono, cuffie collegate, parola impostata. |
| NOKK Mobile | Chat, bot, pipeline, widget e approvazioni dal telefono, anche con l'app chiusa. | APK installata, indirizzo del server e password. |
| Risposta offline sul telefono | L'app risponde senza server con un modello locale. | Download del modello locale (circa 547 MB). |

## Vista del mondo

| Funzione | Cosa fa | Cosa serve |
| --- | --- | --- |
| Occhio di dio | Immagini da Wikimedia, aerei in volo entro 60 km da una città, mappa webcam. | Niente per immagini e aerei; `WINDY_WEBCAMS_KEY` per l'elenco delle webcam. |
| God's Eye View | Globo 3D con aerei, navi, satelliti e telecamere, dentro il hub. | L'app God's Eye View avviata sulla stessa macchina di NOKK. |
| Hub | Modalità chiosco: push-to-talk, orologio, meteo, promemoria, attività. | Niente, si apre da `/hub`. |

## Sci, mappe e sport

| Funzione | Cosa fa | Cosa serve |
| --- | --- | --- |
| Sci con mappa e sessione | Mappa delle piste, sessione di sci con tracciamento e riepilogo. | Server accessibile dal telefono e posizione attiva. |

## Lavoro e automazione

| Funzione | Cosa fa | Cosa serve |
| --- | --- | --- |
| Procedure (workflow) | Attività ripetute salvate e rieseguite con un clic o da sole. | Niente. |
| Bot e pipeline | Bot e pipeline di più passaggi richiamabili dal telefono. | Niente. |
| Plugin di Claude Code | Skill, comandi e agenti dei plugin, anche dallo store integrato. | Il percorso del plugin o una sorgente marketplace. |
| Server MCP | Strumenti esterni avviati in locale via MCP. | Il comando del server MCP e i suoi argomenti. |
| Auto-modifica del codice | L'assistente legge il repository e propone modifiche con pull request. | `GITHUB_TOKEN` con permesso su contenuto e pull request. |
| Telegram | Avvisi e conversazione dal bot Telegram. | Token del bot e chat autorizzate. |
| Aggiornamenti automatici | All'avvio NOKK applica gli aggiornamenti con fast-forward, senza merge. | Il repository git del progetto; `NOKK_AUTO_UPDATE=0` per fermarli. |
| Diagnostica | Controllo rapido di configurazione, permessi, provider, plugin e spazio disco. | Niente. |

## Programmi separati

NOKK Terminal (CLI/TUI), NOKK Mobile e NOKK Dock hanno il proprio repository e
si aggiornano da soli: stesse rotte HTTP e stessi dati del server, così tutti
vedono la stessa chat, la stessa memoria e lo stesso riepilogo.
