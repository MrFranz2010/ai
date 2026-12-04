(() => {
  "use strict";

  const form = document.querySelector("#login-form");
  const username = document.querySelector("#login-username");
  const password = document.querySelector("#login-password");
  const submit = document.querySelector("#login-submit");
  const status = document.querySelector("#login-status");

  function safeNext() {
    const value = new URLSearchParams(window.location.search).get("next") || "/";
    return value.startsWith("/") && !value.startsWith("//") ? value : "/";
  }

  // Senza password attiva la pagina di accesso non serve: torna alla chat.
  fetch("/api/session", { headers: { Accept: "application/json" } })
    .then((response) => (response.ok ? response.json() : null))
    .then((session) => {
      if (session && !session.enabled) window.location.replace("/");
      else if (session && session.username) username.value = session.username;
    })
    .catch(() => {});

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    submit.disabled = true;
    status.textContent = "Verifica in corso…";
    try {
      const response = await fetch("/api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: username.value.trim(),
          password: password.value,
        }),
      });
      const result = await response.json().catch(() => ({}));
      if (response.ok) {
        status.textContent = "Accesso riuscito, entro…";
        window.location.replace(safeNext());
        return;
      }
      status.textContent = result.error || "Accesso non riuscito.";
      password.value = "";
      password.focus();
    } catch {
      status.textContent = "NOKK non raggiungibile: controlla la connessione e riprova.";
    } finally {
      submit.disabled = false;
    }
  });
})();
