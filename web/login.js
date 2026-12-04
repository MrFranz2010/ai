(() => {
  "use strict";

  const form = document.querySelector("#login-form");
  const title = document.querySelector("#login-title");
  const lead = document.querySelector("#login-lead");
  const note = document.querySelector("#login-note");
  const username = document.querySelector("#login-username");
  const usernameLabel = document.querySelector("#login-username-label");
  const password = document.querySelector("#login-password");
  const passwordLabel = document.querySelector("#login-password-label");
  const confirm = document.querySelector("#login-password-confirm");
  const confirmLabel = document.querySelector("#login-confirm-label");
  const submit = document.querySelector("#login-submit");
  const status = document.querySelector("#login-status");
  let setupMode = new URLSearchParams(window.location.search).get("setup") === "1";

  function safeNext() {
    const value = new URLSearchParams(window.location.search).get("next") || "/";
    return value.startsWith("/") && !value.startsWith("//") ? value : "/";
  }

  function renderSetup() {
    setupMode = true;
    document.title = "Crea la password · NOKK";
    title.textContent = "Crea la password";
    lead.textContent = "Primo accesso: scegli la password che proteggerà NOKK. Da ora in poi servirà per entrare.";
    passwordLabel.textContent = "Nuova password";
    password.autocomplete = "new-password";
    confirm.hidden = false;
    confirmLabel.hidden = false;
    usernameLabel.hidden = true;
    username.hidden = true;
    submit.textContent = "Imposta la password";
    note.textContent = "Almeno 8 caratteri. La password è salvata solo come hash sul dispositivo; potrai cambiarla da Impostazioni → Sicurezza.";
    status.textContent = "";
  }

  function renderLogin() {
    setupMode = false;
    document.title = "Accedi · NOKK";
    title.textContent = "Accedi";
    lead.textContent = "Questa installazione è protetta: inserisci nome utente e password per entrare.";
    passwordLabel.textContent = "Password";
    password.autocomplete = "current-password";
    confirm.hidden = true;
    confirmLabel.hidden = true;
    usernameLabel.hidden = false;
    username.hidden = false;
    submit.textContent = "Entra";
    note.textContent = "La password si cambia da Impostazioni → Sicurezza.";
    status.textContent = "";
  }

  // Lo stato del server decide se creare la password o accedere.
  fetch("/api/session", { headers: { Accept: "application/json" } })
    .then((response) => (response.ok ? response.json() : null))
    .then((session) => {
      if (!session) return;
      if (session.username) username.value = session.username;
      if (session.setup_required) renderSetup();
      else renderLogin();
    })
    .catch(() => {
      if (setupMode) renderSetup();
    });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (setupMode && password.value !== confirm.value) {
      status.textContent = "Le due password non coincidono.";
      confirm.focus();
      return;
    }
    submit.disabled = true;
    status.textContent = setupMode ? "Salvataggio della password…" : "Verifica in corso…";
    try {
      const response = await fetch(setupMode ? "/api/setup" : "/api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(
          setupMode
            ? { password: password.value }
            : { username: username.value.trim(), password: password.value }
        ),
      });
      const result = await response.json().catch(() => ({}));
      if (response.ok) {
        status.textContent = setupMode ? "Password impostata, entro…" : "Accesso riuscito, entro…";
        window.location.replace(setupMode ? "/" : safeNext());
        return;
      }
      status.textContent = result.error || "Operazione non riuscita.";
      password.value = "";
      if (setupMode) confirm.value = "";
      password.focus();
    } catch {
      status.textContent = "NOKK non raggiungibile: controlla la connessione e riprova.";
    } finally {
      submit.disabled = false;
    }
  });
})();
