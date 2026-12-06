# NOKK Mobile (Android)

App Android nativa per NOKK e i suoi bot. Vive solo su questo ramo
(`nokk-mobile`) e parla con lo stesso backend delle due varianti web: desktop
(`main`) e hosting (`copilot/supabase-config-storage`).

## Cosa fa

- **Chat**: messaggi con risposta in streaming (interrogazione del job, come la
  web app) e scelta del provider già configurato su NOKK.
- **Bot**: elenco dei bot del server, con ruolo e memoria; la conversazione
  usa `bot_id`, quindi risponde il bot selezionato. Da qui puoi anche
  **creare un bot** (nome, icona, cosa deve fare, permesso comandi): viene
  salvato sul server con `POST /api/bots` e compare anche sul computer.
- **Widget** `NOKK · chat rapida`: ultima risposta e pulsanti Apri chat / Bot,
  con angoli arrotondati. Si aggiorna quando l'app riceve una risposta.
- **Impostazioni** a schede: account e server, bot, widget, condivisione,
  approvazioni e uscita.
- **Condivisione dal telefono**: *Condividi → NOKK* da qualsiasi app (testo e
  link) e *NOKK* nel menu del testo selezionato (`ACTION_PROCESS_TEXT`).
  Il testo arriva già scritto nella chat, non viene inviato da solo.
- **Scorciatoie**: pressione prolungata sull'icona per *Nuova chat* e *Bot*.
- **Deep link**: `nokk://chat?text=...`, `nokk://bots`.
- **Sessione**: login con nome utente e password; sul telefono resta solo il
  cookie di sessione, mai la password.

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

APK: `mobile/app/build/outputs/apk/debug/app-debug.apk`.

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

Tema scuro con superfici a schede e angoli arrotondati; chat con fumetti
Distinti per NOKK e l'utente, schermata Bot con creazione guidata e
impostazioni raggruppate per argomento.

## Struttura

- `app/src/main/java/com/nokk/mobile/data/` — preferenze e client HTTP
  (`/api/login`, `/api/bots`, `/api/chat` + `/api/jobs/{id}`).
- `app/src/main/java/com/nokk/mobile/ui/` — schermate Compose.
- `app/src/main/java/com/nokk/mobile/widget/` — widget Glance.
- `app/src/main/res/xml/` — scorciatoie, widget e politica di rete.

## Limiti noti

- I comandi che richiedono approvazione si fermano: l'approvazione resta sul
  computer, l'app mostra il motivo. Non c'è ancora un pulsante di approvazione.
- Le notifiche restano quelle Web Push della PWA: l'app nativa non ha un
  servizio push proprio (servirebbe FCM con un progetto Firebase).
- Il traffico in chiaro è consentito per l'uso in rete locale. Fuori casa usa
  HTTPS (per esempio tramite il deploy hosting).
- `nokk-mobile` non viene unito agli altri rami: prende solo le API esistenti.
