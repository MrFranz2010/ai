(() => {
  const STORAGE_KEY = "nokk-saved-prompts-v1";
  const MAX_PROMPTS = 30;
  const input = document.querySelector("#message-input");
  const toggle = document.querySelector("#prompt-library-toggle");
  const panel = document.querySelector("#prompt-library");
  const list = document.querySelector("#prompt-library-list");
  const status = document.querySelector("#prompt-library-status");
  const saveButton = document.querySelector("#prompt-library-save");
  const closeButton = document.querySelector("#prompt-library-close");
  if (!input || !toggle || !panel || !list || !status || !saveButton || !closeButton) return;

  function readPrompts() {
    try {
      const parsed = JSON.parse(window.localStorage.getItem(STORAGE_KEY) || "[]");
      if (!Array.isArray(parsed)) return [];
      return parsed.filter((item) => item && typeof item.text === "string" && item.text.trim());
    } catch {
      return [];
    }
  }

  function writePrompts(prompts) {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(prompts));
      return true;
    } catch {
      status.textContent = "Impossibile salvare i prompt: memoria del browser non disponibile.";
      return false;
    }
  }

  function setPanel(open) {
    panel.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    if (open) {
      renderPrompts();
      status.textContent = "";
      saveButton.focus();
    }
  }

  function insertPrompt(text) {
    input.value = text;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.focus();
    setPanel(false);
  }

  function renderPrompts() {
    const prompts = readPrompts();
    list.replaceChildren();
    if (!prompts.length) {
      const empty = document.createElement("li");
      empty.className = "prompt-library-empty";
      empty.textContent = "Nessun prompt salvato. Scrivi una bozza e premi «Salva bozza».";
      list.append(empty);
      return;
    }
    for (const prompt of prompts) {
      const item = document.createElement("li");
      item.className = "prompt-library-item";
      const use = document.createElement("button");
      use.type = "button";
      use.className = "prompt-library-use";
      use.title = prompt.text;
      const name = document.createElement("strong");
      name.textContent = prompt.name || "Senza nome";
      const preview = document.createElement("span");
      preview.textContent = prompt.text.length > 100 ? `${prompt.text.slice(0, 100)}…` : prompt.text;
      use.append(name, preview);
      use.addEventListener("click", () => insertPrompt(prompt.text));
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "prompt-library-delete";
      remove.setAttribute("aria-label", `Elimina il prompt ${prompt.name || "senza nome"}`);
      remove.textContent = "×";
      remove.addEventListener("click", () => {
        if (!window.confirm(`Eliminare il prompt “${prompt.name || "Senza nome"}”?`)) return;
        writePrompts(readPrompts().filter((entry) => entry.id !== prompt.id));
        renderPrompts();
        status.textContent = "Prompt eliminato.";
      });
      item.append(use, remove);
      list.append(item);
    }
  }

  toggle.addEventListener("click", () => setPanel(panel.hidden));
  closeButton.addEventListener("click", () => setPanel(false));

  saveButton.addEventListener("click", () => {
    const text = input.value.trim();
    if (!text) {
      status.textContent = "Scrivi prima una bozza nel messaggio.";
      input.focus();
      return;
    }
    const prompts = readPrompts();
    if (prompts.length >= MAX_PROMPTS) {
      status.textContent = `Hai raggiunto il limite di ${MAX_PROMPTS} prompt salvati. Eliminane uno per continuare.`;
      return;
    }
    const suggested = text.split("\n", 1)[0].slice(0, 40);
    const name = window.prompt("Nome del prompt", suggested);
    if (name === null) return;
    const cleanName = name.trim().slice(0, 60) || `Prompt ${prompts.length + 1}`;
    const entry = {
      id: window.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`,
      name: cleanName,
      text,
    };
    if (!writePrompts([...prompts, entry])) return;
    renderPrompts();
    status.textContent = `Prompt “${cleanName}” salvato.`;
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !panel.hidden) {
      setPanel(false);
      toggle.focus();
    }
  });
})();
