# NOKK Mobile (Android)

App Android nativa per NOKK e i suoi bot. Vive solo su questo ramo
(`nokk-mobile`) e parla con lo stesso backend delle due varianti web: desktop
(`main`) e hosting (`copilot/supabase-config-storage`).

## Cosa fa

- **Chat**: messaggi con risposta in streaming (interrogazione del job, come la
  web app) e scelta del provider già configurato su NOKK.
- **Bot**: elenco dei bot del server con ricerca, badge (avvio automatico,
  comandi, ricordi) e le stesse azioni del pannello web: usa, modifica,
  esegui adesso, duplica ed elimina. I modelli (`templates`) creano un bot
  già impostato. Il modulo completo copre nome, icona, ruolo, strumenti,
  avvio automatico con orario e giorni, richiesta programmata, memoria e
  webhook; tutto viene salvato con `POST /api/bots` e compare anche sul
  computer. Ogni scheda mostra l'ultimo controllo e ha il pulsante di
  condivisione del bot come JSON (`ACTION_SEND`). Da Impostazioni puoi
  aggiungere il browser Playwright ai bot (`POST /api/mcp`).
- **Pipeline**: avvio di una pipeline tra tre bot (idee → sviluppo →
  revisione → report), scelta dell'idea, avanzamento con indicatore a
  passi, lettura di sviluppo/revisione/report ed eliminazione. Lo stato si
  aggiorna ogni 6 secondi, come nel pannello web.
- **Piano personale**: sezione *Piano* con attività (scadenza, spunta,
  eliminazione) e calendario (eventi con data e ora), letti e salvati su
  `/api/planner`: gli stessi del pannello web.
- **Più chat**: ogni conversazione ha titolo e cronologia propria e resta
  salvata sul telefono; l'elenco si apre da *Chat → icona elenco*, con nuova
  chat ed eliminazione.
- **Widget**: quattro widget Glance. `NOKK · chat rapida` mostra l'ultima
  risposta con i pulsanti Apri chat / Bot; `NOKK · bot` elenca i primi bot
  con le scorciatoie Apri bot e Nuovo bot; `NOKK · pipeline` mostra topic e
  stato della pipeline più recente; `NOKK · chiedi` è una barra di ricerca
  che apre l'app con la casella di scrittura già attiva. Si aggiornano quando
  l'app cambia i dati.
- **Permessi**: all'avvio l'app legge `/api/session` e mostra solo le sezioni
  consentite (chat, piano, bot); un server che non conosce un permesso resta
  compatibile e non nasconde nulla.
- **Connessione AI**: da *Impostazioni → Connessione AI* cambi provider e
  modello, l'indirizzo API (endpoint compatibili OpenAI e Ollama) e la chiave,
  come dal pannello web. Il pulsante *Verifica* controlla chiave e indirizzo e
  propone l'elenco modelli del provider. Le chiavi restano sul server: il
  telefono non le riceve mai indietro.
- **Tema**: *Segui sfondo* prende i colori dello sfondo del telefono
  (Material You, Android 12+), gli altri sono palette fisse: Nokk (viola e
  turchese, scuro), Ametista, Oceano, Foresta e Sabbia (chiaro). Si sceglie da
  Impostazioni, resta salvato e cambia anche le icone di sistema.
- **Impostazioni** a schede: account e server, tema, connessione AI, bot,
  widget, condivisione, approvazioni e uscita.
- **Condivisione dal telefono**: *Condividi → NOKK* da qualsiasi app (testo e
  link) e *NOKK* nel menu del testo selezionato (`ACTION_PROCESS_TEXT`).
  Il testo arriva già scritto nella chat, non viene inviato da solo.
- **Scorciatoie**: pressione prolungata sull'icona per *Nuova chat*, *Bot* e
  *Pipeline*.
- **Deep link**: `nokk://chat?text=...`, `nokk://bots`, `nokk://bots?new=1`,
  `nokk://pipeline`.
- **Sessione**: login con nome utente e password; sul telefono resta solo il
  cookie di sessione, mai la password.

## Aggiornamenti

L'app si aggiorna da sola, senza Play Store: all'avvio (al massimo una volta
al giorno) legge l'ultima release del canale configurato, confronta la versione
con quella installata e mostra un avviso in alto con le note. Il pulsante
*Aggiorna* scarica l'APK, verifica dimensione e SHA-256 dichiarati e apre
l'installer di sistema; i dati e la sessione restano.

- **Canale predefinito**: l'ultima release GitHub del progetto
  (`https://api.github.com/repos/MrFranz2010/ai/releases/latest`). Si cambia da
  *Impostazioni → Aggiornamenti app → Cambia canale*; va bene qualsiasi JSON
  con la stessa forma (`tag_name`, `assets[].browser_download_url`).
- **Pubblicare una versione**: alza `versionCode` e `versionName` in
  `app/build.gradle.kts`, poi crea un tag `mobile-vX.Y` e pushalo. Il workflow
  `android` compila e pubblica la release con l'APK allegato; le note vengono da
  `mobile/release-notes.md` se presente. Ogni versione passa sempre da GitHub
  Releases, mai da un file nel repository.
- Su Android 8+ la prima installazione manuale richiede di consentire a NOKK
  l'installazione di app: l'app apre da sola la schermata giusta.

## Firma e aggiornamenti

Tutti gli APK — costruiti in locale o dalla CI — sono firmati con la stessa
chiave, `signing/nokk-release.jks` (alias `nokk`, password `nokk-mobile`). La
chiave è nel repository di proposito: senza una firma stabile Android rifiuta
l'aggiornamento sopra l'app installata con l'errore “pacchetto in conflitto con
un pacchetto esistente”, e l'aggiornamento automatico dall'app non potrebbe
funzionare. Non è una chiave segreta: serve solo a rendere ripetibile la firma
di un'app installata a mano.

Se in passato hai installato una versione firmata con la vecchia chiave di
debug (1.3 o precedenti), disinstallala una volta sola: dalla 1.4 in poi gli
aggiornamenti vanno sopra senza toccare dati e sessione.

## Requisiti

- Android 8.0 (API 26) o successivo.
- Server NOKK raggiungibile dal telefono: stessa rete locale
  (`http://192.168.x.x:8000`) oppure un indirizzo HTTPS pubblico.
- Per compilare: JDK 17 e Android SDK 35 (Android Studio li installa da solo).

## Build

```bash
cd mobile
./gradlew assembleDebug
```

APK: `mobile/app/build/outputs/apk/debug/app-debug.apk` (`assembleRelease` per
quello pubblicato, `mobile/app/build/outputs/apk/release/app-release.apk`).

Installazione sul telefono collegato in USB:

```bash
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

In alternativa copia l'APK sul telefono e aprilo (serve consentire
l'installazione da origini sconosciute). L'APK di debug è firmato con la chiave
di debug: va bene per uso personale, non per il Play Store.

## Primo avvio

1. Apri NOKK Mobile.
2. Indirizzo del server, per esempio `http://192.168.1.10:8000`.
3. Nome utente e password impostati su NOKK.
4. Se il server usa HTTPS con certificato valido, scrivi `https://...`.

## Interfaccia

Temi chiari e scuri con superfici a schede e angoli arrotondati (il tema
predefinito segue lo sfondo del telefono); chat con fumetti distinti per NOKK
e l'utente e casella di scrittura sempre sopra la tastiera; schermata Bot con
ricerca, schede con azioni, modelli e pannello Pipeline; impostazioni
raggruppate per argomento.

L'app mobile copre le stesse operazioni del pannello web dei bot: creare,
modificare, eliminare, duplicare ed eseguire un bot, usarlo in chat e gestire
le pipeline. Restano sul computer solo le azioni che richiedono il terminale
o l'approvazione di un comando.

## Struttura

- `app/src/main/java/com/nokk/mobile/data/` — preferenze, client HTTP
  (`/api/login`, `/api/bots`, `/api/chat` + `/api/jobs/{id}`) e aggiornamenti
  (`Updater.kt`).
- `.github/workflows/android.yml` — test, build e pubblicazione dell'APK sui
  tag `mobile-v*`.
- `app/src/main/java/com/nokk/mobile/ui/` — schermate Compose.
- `app/src/main/java/com/nokk/mobile/widget/` — widget Glance (chat rapida,
  bot, pipeline).
- `app/src/main/res/xml/` — scorciatoie, widget e politica di rete.

## Limiti noti

- I comandi che richiedono approvazione si fermano: l'approvazione resta sul
  computer, l'app mostra il motivo. Non c'è ancora un pulsante di approvazione.
- Le notifiche restano quelle Web Push della PWA: l'app nativa non ha un
  servizio push proprio (servirebbe FCM con un progetto Firebase).
- Il traffico in chiaro è consentito per l'uso in rete locale. Fuori casa usa
  HTTPS (per esempio tramite il deploy hosting).
- `nokk-mobile` non viene unito agli altri rami: prende solo le API esistenti.
- L'aggiornamento installa l'APK firmato con la chiave di debug: va bene per uso
  personale. Per distribuire ad altri serve una chiave di release stabile,
  altrimenti Android rifiuta l'installazione sopra la versione precedente.
