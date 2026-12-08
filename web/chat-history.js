(() => {
  const newChatButton = document.querySelector("#new-chat");
  const historyPanel = document.createElement("section");
  historyPanel.className = "chat-history-panel";
  historyPanel.setAttribute("aria-label", "Conversazioni salvate");
  const historyHeading = document.createElement("div");
  historyHeading.className = "chat-history-heading";
  historyHeading.textContent = "CONVERSAZIONI";
  const historyExport = document.createElement("button");
  historyExport.type = "button";
  historyExport.className = "chat-history-export";
  historyExport.textContent = "Esporta";
  historyExport.title = "Esporta tutte le chat in Markdown";
  historyHeading.append(historyExport);
  const historySearch = document.createElement("input");
  historySearch.type = "search";
  historySearch.className = "chat-history-search";
  historySearch.placeholder = "Cerca nelle chat…";
  historySearch.setAttribute("aria-label", "Cerca nelle conversazioni");
  const historyList = document.createElement("div");
  historyList.className = "chat-history-list";
  const saveStatus = document.createElement("div");
  saveStatus.className = "chat-save-status";
  saveStatus.setAttribute("role", "status");
  const saveRetry = document.createElement("button");
  saveRetry.type = "button";
  saveRetry.className = "chat-save-retry";
  saveRetry.textContent = "Riprova";
  saveRetry.hidden = true;
  historyPanel.append(historyHeading, historySearch, historyList, saveStatus);
  newChatButton.after(historyPanel);

  let chats = [];
  let activeChatId = null;
  let isLoadingChat = false;
  let saveTimer = null;
  let saveFailure = false;
  let chatQuery = "";

  function setSaveState(kind) {
    saveFailure = kind === "error";
    saveStatus.textContent = kind === "saving"
      ? "Salvataggio…"
      : kind === "error"
        ? "Non salvata su disco"
        : kind === "saved"
          ? "Salvata"
          : "";
    saveStatus.dataset.state = kind;
    saveRetry.hidden = kind !== "error";
  }

  function chatMeta() {
    try { return JSON.parse(window.localStorage.getItem("nokk-chat-meta") || "{}"); }
    catch { return {}; }
  }

  function chatMetaFor(id) { return chatMeta()[id] || {}; }

  // Ogni conversazione ricorda il bot che l'ha aperta: è il legame che rende
  // separate le chat dei diversi bot, anche se restano nella stessa cronologia.
  function chatBotId(id) { return chatMetaFor(id).bot_id || ""; }

  function chatBot(id) {
    const botId = chatBotId(id);
    return botId ? window.NOKKBots?.byId?.(botId) || null : null;
  }

  function setChatMeta(id, patch) {
    const all = chatMeta();
    all[id] = { ...(all[id] || {}), ...patch };
    try { window.localStorage.setItem("nokk-chat-meta", JSON.stringify(all)); } catch {}
  }

  function togglePin(id) {
    const chat = chats.find((item) => item.id === id);
    if (!chat) return;
    chat.pinned = !chat.pinned;
    setChatMeta(id, { pinned: chat.pinned });
    renderChats();
    saveChat(chat).catch((error) => {
      setSaveState("error");
      console.error("Impossibile fissare la chat:", error);
    });
  }

  async function renameChat(chat) {
    if (state().sending) return;
    const current = chat.title || "Nuova chat";
    const title = window.prompt("Nuovo nome della chat", current);
    if (title === null) return;
    const clean = title.trim().replace(/\s+/g, " ").slice(0, 80);
    if (!clean || clean === current) return;
    chat.title = clean;
    if (chat.id === activeChatId) state().pageTitle.textContent = clean;
    renderChats();
    try { await saveChat(chat); }
    catch (error) { window.alert(error.message); }
  }

  function state() {
    return { conversation, welcome, input, pageTitle, messages, sending, addMessage, resizeComposer };
  }

  function newChatRecord() {
    return { id: crypto.randomUUID().replaceAll("-", ""), title: "Nuova chat", updated_at: Date.now(), messages: [] };
  }

  function renderChats() {
    historyList.replaceChildren();
    historyPanel.classList.toggle("has-chats", chats.length > 0);
    const query = chatQuery.trim().toLocaleLowerCase("it");
    const pinned = chatMeta();
    const ordered = [...chats].sort((left, right) => (
      Number(Boolean(right.pinned ?? pinned[right.id]?.pinned))
      - Number(Boolean(left.pinned ?? pinned[left.id]?.pinned))
      || right.updated_at - left.updated_at
    ));
    const visible = query
      ? ordered.filter((chat) => {
          if ((chat.title || "").toLocaleLowerCase("it").includes(query)) return true;
          return (chat.messages || []).some((message) =>
            (message.content || "").toLocaleLowerCase("it").includes(query)
          );
        })
      : ordered;
    if (!visible.length) {
      const empty = document.createElement("p");
      empty.className = "chat-history-empty";
      empty.textContent = query ? "Nessuna chat corrisponde alla ricerca" : "Nessuna chat salvata";
      historyList.append(empty);
      return;
    }
    for (const chat of visible) {
      const row = document.createElement("div");
      row.className = "chat-history-row";
      const open = document.createElement("button");
      open.type = "button";
      open.className = "chat-history-open";
      open.classList.toggle("active", chat.id === activeChatId);
      const bot = chatBot(chat.id);
      const chatTitle = chat.title || "Nuova chat";
      open.textContent = bot ? `${bot.emoji || "🤖"} ${chatTitle}` : chatTitle;
      open.title = bot ? `${chatTitle} · bot ${bot.name}` : chatTitle;
      open.disabled = state().sending;
      open.addEventListener("click", () => openChat(chat.id));
      const rename = document.createElement("button");
      rename.type = "button";
      rename.className = "chat-history-delete chat-history-rename";
      rename.textContent = "✎";
      rename.title = `Rinomina ${chat.title || "Nuova chat"}`;
      rename.setAttribute("aria-label", rename.title);
      rename.disabled = state().sending;
      rename.addEventListener("click", () => { void renameChat(chat); });
      const pinnedChat = Boolean(chat.pinned ?? chatMetaFor(chat.id).pinned);
      const pin = document.createElement("button");
      pin.type = "button";
      pin.className = "chat-history-delete chat-history-pin";
      pin.textContent = pinnedChat ? "★" : "☆";
      pin.title = pinnedChat ? "Togli dai fissati" : "Fissa in alto";
      pin.setAttribute("aria-label", pin.title);
      pin.disabled = state().sending;
      pin.addEventListener("click", () => togglePin(chat.id));
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "chat-history-delete";
      remove.textContent = "×";
      remove.title = `Elimina ${chat.title || "Nuova chat"}`;
      remove.setAttribute("aria-label", remove.title);
      remove.disabled = state().sending;
      remove.addEventListener("click", () => deleteChat(chat.id));
      row.append(open, rename, pin, remove);
      historyList.append(row);
      if (query) {
        const message = (chat.messages || []).find((item) =>
          (item.content || "").toLocaleLowerCase("it").includes(query)
        );
        if (message) {
          const at = (message.content || "").toLocaleLowerCase("it").indexOf(query);
          const start = Math.max(0, at - 35);
          const snippet = document.createElement("p");
          snippet.className = "chat-history-snippet";
          snippet.textContent = `${start > 0 ? "…" : ""}${message.content.slice(start, start + 90)}${message.content.length > start + 90 ? "…" : ""}`;
          historyList.append(snippet);
        }
      }
    }
  }

  function downloadText(filename, content, mimeType) {
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function exportChats() {
    const lines = [];
    for (const chat of chats) {
      lines.push(`# ${chat.title || "Nuova chat"}`, "");
      for (const message of chat.messages || []) {
        lines.push(`**${message.role === "user" ? "Utente" : "NOKK"}:** ${message.content}`, "");
      }
      lines.push("---", "");
    }
    downloadText("nokk-chat.md", lines.join("\n"), "text/markdown;charset=utf-8");
  }

  historySearch.addEventListener("input", () => {
    chatQuery = historySearch.value;
    renderChats();
  });
  historyExport.addEventListener("click", exportChats);

  function syncActive(touch = true) {
    const chat = chats.find((item) => item.id === activeChatId);
    if (!chat) return;
    chat.messages = state().messages
      .filter((message) => ["user", "assistant"].includes(message.role))
      .map((message) => ({
        role: message.role,
        content: message.content,
        ...(message.artifacts?.length ? { artifacts: message.artifacts } : {}),
        ...(message.attachments?.length ? {
          attachments: message.attachments.map((attachment) => ({
            name: attachment.name,
            kind: attachment.kind,
            ...(attachment.mime_type || attachment.type
              ? { mime_type: attachment.mime_type || attachment.type }
              : {}),
          })),
        } : {}),
      }));
    if (touch) chat.updated_at = Date.now();
    const firstUser = chat.messages.find((message) => message.role === "user");
    const firstReply = chat.messages.find((message) => message.role === "assistant");
    if (
      firstUser
      && (!chat.title || chat.title === "Nuova chat" || isGenericChatTitle(chat.title))
    ) {
      chat.title = summarizeChatTitle(
        firstUser.content,
        firstReply ? firstReply.content : "",
      );
    }
    renderChats();
  }

  async function saveChat(chat = chats.find((item) => item.id === activeChatId)) {
    if (!chat) return;
    setSaveState("saving");
    try {
      const response = await fetch("/api/chats", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "save", chat }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Salvataggio chat non riuscito.");
      chats = result.chats || chats;
      setSaveState("saved");
      renderChats();
    } catch (error) {
      setSaveState("error");
      throw error;
    }
  }

  saveRetry.addEventListener("click", () => {
    setSaveState("saving");
    saveChat().catch((error) => console.error("Nuovo tentativo non riuscito:", error));
  });

  function saveSoon() {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(async () => {
      if (isLoadingChat) return;
      syncActive();
      try { await saveChat(); }
      catch (error) { console.error("Impossibile salvare la conversazione:", error); }
    }, 350);
  }

  function showChat(chat) {
    isLoadingChat = true;
    const current = state();
    if (window.nokkConversation) {
      window.nokkConversation.load(chat.messages || []);
    } else {
      current.messages.splice(0, current.messages.length);
      current.conversation.replaceChildren(current.welcome);
    }
    current.pageTitle.textContent = chat.messages.length ? (chat.title || "Conversazione") : "Una nuova conversazione";
    activeChatId = chat.id;
    isLoadingChat = false;
    window.NOKKBots?.select?.(chatBotId(chat.id), { restore: true });
    renderChats();
  }

  function openChat(id) {
    if (state().sending || id === activeChatId) return;
    syncActive(false);
    const chat = chats.find((item) => item.id === id);
    if (chat) showChat(chat);
  }

  function openChatFromSearch(id, query) {
    if (state().sending) return;
    const chat = chats.find((item) => item.id === id);
    if (!chat) return;
    if (id !== activeChatId) {
      syncActive(false);
      showChat(chat);
    }
    // Aspetta che loadConversation abbia creato le righe nella chat.
    window.setTimeout(() => {
      window.nokkConversation?.highlight?.(query);
    }, 80);
  }

  window.nokkOpenChatFromSearch = openChatFromSearch;

  // Cambiando bot si passa alla sua conversazione più recente, oppure se ne
  // apre una nuova già legata a quel bot.
  document.addEventListener("nokk-bot-selected", (event) => {
    if (state().sending) return;
    const botId = event.detail?.id || "";
    syncActive(false);
    const target = chats
      .filter((chat) => chatBotId(chat.id) === botId)
      .sort((left, right) => right.updated_at - left.updated_at)[0];
    if (target) {
      showChat(target);
      return;
    }
    createChat();
  });

  async function createChat() {
    if (state().sending) return;
    syncActive(false);
    const active = chats.find((chat) => chat.id === activeChatId);
    if (active && !active.messages.length) {
      showChat(active);
      return;
    }
    const chat = newChatRecord();
    chats.unshift(chat);
    setChatMeta(chat.id, { bot_id: window.NOKKBots?.selected?.() || "" });
    showChat(chat);
  }

  async function deleteChat(id) {
    if (state().sending) return;
    const chat = chats.find((item) => item.id === id);
    if (!chat || !confirm(`Eliminare la chat “${chat.title || "Nuova chat"}”?`)) return;
    try {
      const response = await fetch("/api/chats", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "delete", id }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Eliminazione chat non riuscita.");
      chats = result.chats || [];
      if (activeChatId === id) {
        if (!chats.length) chats.push(newChatRecord());
        showChat(chats[0]);
      } else renderChats();
    } catch (error) { alert(error.message); }
  }

  async function initialize() {
    try {
      const response = await fetch("/api/chats");
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Cronologia chat non disponibile.");
      const saved = Array.isArray(result.chats) ? result.chats : [];
      // Le vecchie chat vuote non servono e affollavano solo la cronologia.
      const empty = saved.filter((chat) => !(chat.messages || []).length);
      chats = saved.filter((chat) => (chat.messages || []).length);
      for (const chat of empty) {
        await fetch("/api/chats", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "delete", id: chat.id }),
        }).catch(() => {});
      }
      if (!chats.length) chats = [newChatRecord()];
      chats.sort((a, b) => b.updated_at - a.updated_at);
      showChat(chats[0]);
    } catch (error) {
      historyList.textContent = "Cronologia chat non disponibile";
      console.error("Impossibile caricare le conversazioni:", error);
    }
  }

  // Capture before the default new-chat handler clears the current messages.
  newChatButton.addEventListener("click", (event) => {
    event.stopImmediatePropagation();
    void createChat();
  }, true);
  document.querySelector("#chat-form").addEventListener("submit", () => {
    if (isLoadingChat) return;
    setTimeout(() => {
      syncActive();
      saveSoon();
      const waitForReply = async () => {
        while (state().sending) await new Promise((resolve) => setTimeout(resolve, 200));
        syncActive();
        try { await saveChat(); }
        catch (error) { console.error("Impossibile salvare la risposta:", error); }
      };
      void waitForReply();
    }, 0);
  });

  const originalFetch = window.fetch.bind(window);
  window.fetch = (resource, options = {}) => {
    if (String(resource).split("?")[0] === "/api/chat" && options.body) {
      try {
        const body = JSON.parse(options.body);
        if (Array.isArray(body.messages) && body.messages.length > 200) {
          body.messages = body.messages.slice(-200);
          options = { ...options, body: JSON.stringify(body) };
        }
      } catch (error) { console.warn("Contesto chat non limitato:", error); }
    }
    return originalFetch(resource, options);
  };

  // Quando torni sulla pagina rilegge la cronologia: le chat scritte dal
  // telefono compaiono senza ricaricare. La chat aperta non viene toccata.
  let refreshingHistory = false;

  async function refreshHistory() {
    if (refreshingHistory || isLoadingChat || state().sending) return;
    if (document.visibilityState !== "visible") return;
    refreshingHistory = true;
    try {
      const response = await fetch("/api/chats");
      if (!response.ok) return;
      const result = await response.json();
      const saved = (Array.isArray(result.chats) ? result.chats : [])
        .filter((chat) => (chat.messages || []).length);
      if (!saved.length) return;
      const current = chats.find((chat) => chat.id === activeChatId);
      const next = saved.map((remoteChat) => {
        if (!current || remoteChat.id !== current.id) return remoteChat;
        return {
          ...remoteChat,
          messages: current.messages,
          title: current.title && current.title !== "Nuova chat"
            ? current.title
            : remoteChat.title,
        };
      });
      if (current && !next.some((chat) => chat.id === current.id)) next.push(current);
      chats = next.sort((left, right) => right.updated_at - left.updated_at);
      renderChats();
    } catch (error) {
      console.warn("Cronologia chat non aggiornata:", error);
    } finally {
      refreshingHistory = false;
    }
  }

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") void refreshHistory();
  });
  window.addEventListener("focus", () => { void refreshHistory(); });

  void initialize();
})();
