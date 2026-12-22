# Installare e avviare NOKK

NOKK è composto da un server (sul PC) e da alcuni client: l'app web nel browser,
NOKK Dock sul desktop, NOKK Mobile su Android e NOKK CLI/TUI nel terminale.
Il server è lo stesso per tutti: una volta acceso, ogni client si collega a lui.

## 1. Cosa serve

- Un PC con Windows, Linux o macOS.
- Python 3.10 o successivo.
- Un browser aggiornato.
- Per il telefono: Android, l'APK di NOKK Mobile e lo stesso Wi-Fi del PC
  (oppure un indirizzo raggiungibile da fuori).

## 2. Server sul PC

### Installazione

```bash
git clone https://github.com/MrFranz2010/ai.git
cd ai
python -m pip install -r requirements.txt
```

### Avvio

```bash
python linux_start.py
```

Il server ascolta su `127.0.0.1:8000`. Apri <http://127.0.0.1:8000> nel browser.

La porta si cambia con la variabile d'ambiente `PORT`:

```bash
PORT=8080 python linux_start.py
```

Altri comandi utili:

- fermare il server: `Ctrl+C` nella finestra del terminale;
- aggiornare: si ferma il server, `git pull`, si riavvia. All'avvio NOKK fa da
  solo un fast-forward se ci sono aggiornamenti e non ci sono modifiche locali;
  si disattiva con `NOKK_AUTO_UPDATE=0`;
- controllare che risponda: `curl http://127.0.0.1:8000/api/health`.

### Impostazioni da fare la prima volta

Apri **Impostazioni** (ingranaggio in alto a destra) e imposta almeno:

1. **Connessione AI**: provider, modello e chiave API. Senza questo la chat non
   risponde.
2. **Dati e notifiche**: la città del meteo (se è vuota NOKK usa Roma) e se
   vuoi il riepilogo del giorno all'avvio.
3. **Google Calendar** (facoltativo): client ID, client secret e calendario, poi
   **Collega Google Calendar**. Serve per gli impegni nel riepilogo e nel
   calendario di NOKK.
4. **Sicurezza**: una password. Serve appena apri NOKK da un altro dispositivo.

I dati restano in file JSON accanto a `config.json` (chat, ricordi, riepilogo,
attività). Le chiavi API non finiscono mai nel browser né nel repository.

### Aprire NOKK dal telefono o da un altro PC

Di base NOKK ascolta solo su `127.0.0.1`, quindi lo vede solo il PC stesso. Per
gli altri dispositivi:

1. In **Impostazioni → Sicurezza** imposta una password.
2. Avvia il server su tutte le interfacce:
   `NOKK_HOST=0.0.0.0 python linux_start.py`.
   Senza password NOKK resta comunque su `127.0.0.1`.
3. Dal telefono apri `http://IP-DEL-PC:8000` e accedi con utente `nokk` e la
   password scelta.

Se il telefono non si collega: controlla che sia sullo stesso Wi-Fi e che il
firewall del PC permetta la porta 8000.

## 3. NOKK Dock (avvio automatico su Windows)

NOKK Dock è il programma separato del repository
[nokk-dock](https://github.com/MrFranz2010/nokk-dock). Resta sulla scrivania del
PC e parla con il server NOKK.

1. Scarica o clona <https://github.com/MrFranz2010/nokk-dock>.
2. Installa i requisiti del dock come scritto nel suo README
   (`python -m pip install -r requirements.txt` se il dock usa Python).
3. Avvialo una volta a mano (`python dock_start.py`) e inserisci l'indirizzo del
   server e la password, se è attiva. Se funziona, chiudilo.
4. Per l'avvio automatico su Windows: premi `Win+R`, scrivi `shell:startup` e
   premi Invio. Nella cartella che si apre metti un collegamento a
   `dock_start.py` (tasto destro sul file → *Crea collegamento*, poi sposta il
   collegamento lì).
5. Riavvia il PC e controlla che il dock compaia da solo.

Il server deve essere acceso prima del dock: se il dock parte per primo, si
collega appena il server risponde. Per avere anche il server all'avvio, metti
nella stessa cartella `shell:startup` un collegamento a `linux_start.py`.

## 4. NOKK Mobile su Android

L'app Android è nel repository separato
[nokk-mobile](https://github.com/MrFranz2010/nokk-mobile).

### Installare l'APK

1. Apri <https://github.com/MrFranz2010/nokk-mobile/releases>.
2. Scarica l'APK dell'ultima versione sul telefono.
3. Aprilo: Android chiede di permettere l'installazione da questa origine
   («Installa app sconosciute»). Concedi il permesso solo per il browser o il
   file manager che stai usando.
4. Tocca **Installa** e poi **Apri**.

### Collegarla al server

1. Accendi il server sul PC (vedi sopra) e metti una password in
   **Impostazioni → Sicurezza**.
2. Nell'app inserisci l'indirizzo del server, per esempio
   `http://192.168.1.20:8000`, insieme a utente e password.
3. Se l'app lo chiede, accetta il permesso per il microfono e le notifiche.

L'indirizzo `127.0.0.1` funziona solo sul PC: dal telefono serve l'IP del PC
sulla rete locale.

### Cuffie Bluetooth

1. Accoppia le cuffie nelle impostazioni Android (**Bluetooth** → cuffie →
   *Accoppia*).
2. Nell'app scegli le cuffie come uscita audio, se il telefono non lo fa da solo.
3. Se l'audio esce dallo speaker: controlla che le cuffie siano collegate e
   selezionate come uscita audio del telefono.

### «hey nokk»

«hey nokk» è la parola per svegliare l'assistente senza toccare il telefono.

1. Attiva l'ascolto della parola nell'app o nella chat web (pulsante del
   microfono / parola di sveglia).
2. Concedi il permesso del microfono e, se serve, escludi l'app
   dall'ottimizzazione della batteria: altrimenti Android chiude l'ascolto
   quando lo schermo è spento.
3. Dì «hey nokk» e poi la richiesta, per esempio «hey nokk, che tempo fa?».

La parola si cambia in **Impostazioni → Voce** (`wake_phrase`).

### Risposta offline e modello locale

NOKK Mobile può rispondere anche senza server, grazie a un modello locale sul
telefono:

1. Nell'app apri le impostazioni del modello locale e avvia il download
   (circa **547 MB**). Fallo in Wi-Fi.
2. A download finito, attiva la modalità locale.

Cosa cambia: le risposte offline sono più semplici e non hanno i dati del
server (calendario, commit, memoria, ricerca web). Con il server raggiungibile
l'app torna a usarlo e le funzioni complete riprendono.

## 5. NOKK CLI e TUI

Il terminale è nel repository separato
[nokk-cli](https://github.com/MrFranz2010/nokk-cli).

```bash
git clone https://github.com/MrFranz2010/nokk-cli.git
cd nokk-cli
python -m pip install -r requirements.txt
python nokk_cli.py      # comandi uno alla volta
python nokk_tui.py      # interfaccia a schermo intero
```

Al primo avvio indichi l'indirizzo del server (predefinito
`http://127.0.0.1:8000`) e la password, se è attiva.

## 6. Problemi comuni

| Problema | Cosa fare |
| --- | --- |
| La porta 8000 è occupata | Avvia con un'altra porta: `PORT=8080 python linux_start.py` |
| Il telefono non si collega | Metti la password, avvia con `NOKK_HOST=0.0.0.0`, controlla IP e firewall |
| La chat dice che manca la chiave API | Impostazioni → Connessione AI: provider, modello, chiave |
| Il riepilogo del giorno non compare | Impostazioni → Dati e notifiche: interruttore attivo e città del meteo |
| Gli impegni non compaiono nel riepilogo | Collega Google Calendar in Impostazioni → Google Calendar |
| Nessun commit nel riepilogo | Serve `GITHUB_TOKEN` nell'ambiente (o il profilo GitHub pubblico con commit di oggi) |
| L'APK non si installa | Consenti l'installazione da origini sconosciute, solo per quel browser |
| «hey nokk» non risponde | Permesso microfono, cuffie/auricolare collegati, app esclusa dall'ottimizzazione batteria |
