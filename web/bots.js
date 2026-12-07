/* Bot NOKK: scelta del bot attivo e gestione dei bot salvati sul server. */
(() => {
  const STORAGE_KEY = "nokk-bot-v1";
  const DAYS = [
    ["Lun", 0], ["Mar", 1], ["Mer", 2], ["Gio", 3],
    ["Ven", 4], ["Sab", 5], ["Dom", 6],
  ];
  const form = document.querySelector("#chat-form");
  const actions = document.querySelector(".composer-actions");
  const attachmentList = document.querySelector("#attachment-list");
  if (!form || !actions) return;

  let bots = [];
  let templates = [];
  let selectedId = readSelected();
  let panel = null;
  let statusLine = null;
  let listView = null;
  let editorView = null;
  let chip = null;
  let refreshTimer = null;
  let pipelineView = null;
  let pipelines = [];
  let pipelineTimer = null;
  let searchTerm = "";
  let toolbarCount = null;

  function readSelected() {
    try {
      return window.localStorage.getItem(STORAGE_KEY) || "";
    } catch {
      return "";
    }
  }

  function writeSelected(id) {
    selectedId = id || "";
    try {
      if (selectedId) window.localStorage.setItem(STORAGE_KEY, selectedId);
      else window.localStorage.removeItem(STORAGE_KEY);
    } catch {
      /* la scelta resta valida per questa pagina */
    }
  }

  function activeBot() {
    return bots.find((bot) => bot.id === selectedId) || null;
  }

  function make(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function say(text) {
    if (statusLine) statusLine.textContent = text || "";
  }

  async function request(url, options) {
    const response = await fetch(url, options);
    let data = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }
    if (!response.ok) {
      throw new Error((data && data.error) || "Richiesta non riuscita.");
    }
    return data || {};
  }

  function applyPayload(data) {
    if (Array.isArray(data.bots)) bots = data.bots;
    if (Array.isArray(data.templates)) templates = data.templates;
    if (selectedId && !activeBot()) writeSelected("");
    updateChip();
  }

  async function refresh() {
    try {
      applyPayload(await request("/api/bots"));
      if (panel && !panel.hidden) renderList();
    } catch (error) {
      say(error.message);
    }
  }

  function updateChip() {
    if (!chip) return;
    const bot = activeBot();
    chip.textContent = bot ? `${bot.emoji} ${bot.name}` : "🤖 Bot";
    chip.classList.toggle("bots-toggle-active", Boolean(bot));
    chip.title = bot
      ? `Bot attivo: ${bot.name}. Tocca per cambiarlo.`
      : "Scegli un bot per questa conversazione";
  }

  function scheduleLabel(bot) {
    const schedule = bot.schedule || {};
    if (!schedule.enabled) return "Nessun avvio automatico";
    const days = schedule.days || [];
    const when = days.length
      ? days.map((day) => (DAYS.find((item) => item[1] === day) || ["?", ""])[0]).join(" ")
      : "Tutti i giorni";
    return `${when} alle ${schedule.time}`;
  }

  function relativeTime(value) {
    const moment = value ? new Date(value) : null;
    if (!moment || Number.isNaN(moment.getTime())) return "mai";
    const seconds = Math.round((Date.now() - moment.getTime()) / 1000);
    if (seconds < 60) return "adesso";
    if (seconds < 3600) return `${Math.round(seconds / 60)} min fa`;
    if (seconds < 86400) return `${Math.round(seconds / 3600)} h fa`;
    return `${Math.round(seconds / 86400)} g fa`;
  }

  function botSearch(bot) {
    return [bot.name, bot.emoji, bot.role, scheduleLabel(bot)]
      .join(" ")
      .toLowerCase();
  }

  function copyText(text, done) {
    const finish = () => say(done);
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(finish).catch(() => say("Copia non riuscita."));
      return;
    }
    say("Copia non supportata da questo browser.");
  }

  function botCard(bot) {
    const card = make("div", "bots-card");
    card.classList.toggle("bots-card-active", bot.id === selectedId);
    const main = make("button", "bots-card-main");
    main.type = "button";
    main.title = `Usa ${bot.name} in questa conversazione`;
    main.addEventListener("click", () => selectBot(bot.id));

    const avatar = make("span", "bots-avatar", bot.emoji || "🤖");
    const body = make("span", "bots-card-body");
    const nameRow = make("span", "bots-card-name");
    nameRow.append(make("strong", "", bot.name));
    if (bot.id === selectedId) {
      nameRow.append(make("span", "bots-badge bots-badge-active", "Attivo"));
    }
    if ((bot.schedule || {}).enabled) {
      nameRow.append(make("span", "bots-badge", "Auto"));
    }
    if ((bot.tools || {}).terminal) {
      nameRow.append(make("span", "bots-badge bots-badge-warn", "Comandi"));
    }
    body.append(nameRow);
    body.append(make("span", "bots-card-meta", scheduleLabel(bot)));
    const runs = bot.runs || [];
    if (runs.length) {
      const last = runs[runs.length - 1];
      body.append(make(
        "span",
        `bots-card-run ${last.status === "ok" ? "" : "bots-run-error"}`,
        `Ultimo controllo ${relativeTime(last.at)}`,
      ));
    }
    main.append(avatar, body);

    const actions = make("div", "bots-card-actions");
    const edit = make("button", "bots-card-action", "✎ Modifica");
    edit.type = "button";
    edit.addEventListener("click", () => openEditor(bot));
    const run = make("button", "bots-card-action", "▶ Esegui");
    run.type = "button";
    run.title = "Avvia il bot adesso";
    run.addEventListener("click", () => runBot(bot));
    const duplicate = make("button", "bots-card-action", "⧉ Duplica");
    duplicate.type = "button";
    duplicate.title = "Crea una copia di questo bot";
    duplicate.addEventListener("click", () => duplicateBot(bot));
    actions.append(edit, run, duplicate);
    card.append(main, actions);
    return card;
  }

  async function duplicateBot(bot) {
    if (!bot) return;
    const copy = { ...bot, runs: [], name: `${String(bot.name).slice(0, 52)} (copia)` };
    delete copy.id;
    try {
      applyPayload(await request("/api/bots", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "save", bot: copy }),
      }));
      renderList();
      say(`Bot duplicato come «${copy.name}».`);
    } catch (error) {
      say(error.message);
    }
  }

  function selectBot(id) {
    writeSelected(id);
    updateChip();
    renderList();
    say(activeBot() ? `Bot attivo: ${activeBot().name}.` : "Chat senza bot.");
    closePanel();
    document.dispatchEvent(new CustomEvent("nokk-bot-selected", { detail: { id: id || "" } }));
  }

  function selectFromHistory(id) {
    const value = typeof id === "string" ? id : "";
    writeSelected(value);
    updateChip();
    if (panel && !panel.hidden) renderList();
  }

  function openPanel() {
    if (!panel) buildPanel();
    panel.hidden = false;
    chip.setAttribute("aria-expanded", "true");
    renderList();
    refresh();
  }

  function closePanel() {
    if (!panel) return;
    panel.hidden = true;
    chip.setAttribute("aria-expanded", "false");
  }

  function buildPanel() {
    panel = make("div", "bots-panel");
    panel.hidden = true;
    const heading = make("div", "bots-heading");
    heading.append(make("strong", "", "Bot NOKK"));
    const headingActions = make("div", "bots-heading-actions");
    const pipelinesButton = make("button", "bots-action", "🧩 Pipeline");
    pipelinesButton.type = "button";
    pipelinesButton.title = "Idee, sviluppo e revisione in fila tra tre bot";
    pipelinesButton.addEventListener("click", openPipelines);
    const close = make("button", "bots-action", "×");
    close.type = "button";
    close.setAttribute("aria-label", "Chiudi i bot");
    close.addEventListener("click", closePanel);
    headingActions.append(pipelinesButton, close);
    heading.append(headingActions);
    statusLine = make("p", "bots-status");
    statusLine.setAttribute("role", "status");
    listView = make("div", "bots-list");
    editorView = make("div", "bots-editor");
    editorView.hidden = true;
    pipelineView = make("div", "bots-pipelines");
    pipelineView.hidden = true;
    const toolbar = make("div", "bots-toolbar");
    const search = document.createElement("input");
    search.type = "search";
    search.className = "bots-search";
    search.placeholder = "Cerca un bot per nome o compito";
    search.setAttribute("aria-label", "Cerca un bot");
    search.addEventListener("input", () => {
      searchTerm = search.value;
      renderList();
    });
    toolbarCount = make("span", "bots-count", "0 bot");
    toolbar.append(search, toolbarCount);
    panel.append(
      heading,
      make(
        "p",
        "bots-help",
        "Un bot ha un compito stabile, una memoria propria e può controllare le cose da solo a un orario fisso.",
      ),
      statusLine,
      toolbar,
      listView,
      editorView,
      pipelineView,
    );
    form.insertBefore(panel, attachmentList || form.querySelector("#message-input"));
  }

  function renderList() {
    if (!listView) return;
    listView.replaceChildren();
    editorView.hidden = true;

    const term = searchTerm.trim().toLowerCase();
    const visible = term
      ? bots.filter((bot) => botSearch(bot).includes(term))
      : bots;
    if (toolbarCount) {
      toolbarCount.textContent = bots.length === 1 ? "1 bot" : `${bots.length} bot`;
    }

    const none = make("button", "bots-row bots-row-normal", "💬  Nessun bot · chat normale");
    none.type = "button";
    none.classList.toggle("bots-row-active", !activeBot());
    none.addEventListener("click", () => selectBot(""));
    listView.append(none);

    for (const bot of visible) {
      listView.append(botCard(bot));
    }
    if (bots.length && !visible.length) {
      listView.append(make(
        "p", "bots-empty", `Nessun bot per «${searchTerm.trim()}».`,
      ));
    }

    const create = make("button", "bots-create", "+ Nuovo bot");
    create.type = "button";
    create.addEventListener("click", () => openEditor(null));
    listView.append(create);

    if (templates.length) {
      listView.append(make("p", "bots-label", "Parti da un modello"));
      const chips = make("div", "bots-templates");
      for (const template of templates) {
        const chipButton = make(
          "button", "bots-template", `${template.emoji} ${template.name}`,
        );
        chipButton.type = "button";
        chipButton.addEventListener("click", () => openEditor(null, template));
        chips.append(chipButton);
      }
      listView.append(chips);
    }

    const browserButton = make(
      "button", "bots-create", "🌐 Abilita browser ai bot (Playwright MCP)",
    );
    browserButton.type = "button";
    browserButton.title =
      "Aggiunge il server MCP Playwright, così i bot possono aprire e "
      + "controllare pagine web. Serve Node e il permesso Plugin.";
    browserButton.addEventListener("click", async () => {
      if (!window.confirm(
        "Aggiungere il server MCP Playwright? I bot potranno aprire e "
        + "controllare pagine web con un browser. Serve Node e il permesso Plugin.",
      )) return;
      try {
        await request("/api/mcp", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            action: "add",
            name: "playwright",
            command: "npx",
            args: ["-y", "@playwright/mcp@latest"],
            enabled: true,
          }),
        });
        say("Browser aggiunto: i bot lo useranno dalla prossima richiesta.");
      } catch (error) {
        say(`Browser non aggiunto: ${error.message}`);
      }
    });
    listView.append(browserButton);

    if (activeBot()) {
      const runs = activeBot().runs || [];
      listView.append(make("p", "bots-label", "Attività del bot attivo"));
      if (!runs.length) {
        listView.append(make("p", "bots-empty", "Il bot non è ancora partito."));
      } else {
        const runList = make("ul", "bots-runs");
        for (const run of runs.slice(-3).reverse()) {
          const item = make("li", `bots-run ${run.status === "ok" ? "" : "bots-run-error"}`);
          item.append(make(
            "span", "bots-run-time",
            `${relativeTime(run.at)} · ${String(run.at || "").replace("T", " ").slice(0, 16)}`,
          ));
          item.append(make("span", "bots-run-text", run.text || ""));
          runList.append(item);
        }
        listView.append(runList);
      }
      const runNow = make("button", "bots-create", "▶ Esegui ora");
      runNow.type = "button";
      runNow.addEventListener("click", () => runBot(activeBot()));
      listView.append(runNow);
    }

    const shareRow = make("div", "bots-share");
    const exportButton = make("button", "bots-create", "Esporta JSON");
    exportButton.type = "button";
    exportButton.addEventListener("click", () => exportBot(activeBot()));
    const importButton = make("label", "bots-create bots-import", "Importa JSON");
    const importInput = document.createElement("input");
    importInput.type = "file";
    importInput.accept = "application/json,.json";
    importInput.hidden = true;
    importInput.addEventListener("change", () => importBot(importInput));
    importButton.append(importInput);
    shareRow.append(exportButton, importButton);
    listView.append(shareRow);
  }

  function pipelineStatus(pipeline) {
    const labels = {
      ideas_running: "idee in corso",
      choosing: "in attesa della scelta",
      build_running: "sviluppo in corso",
      review_running: "revisione in corso",
      done: "completata",
      error: "errore",
    };
    return labels[pipeline.status] || pipeline.status || "";
  }

  function ideasOf(pipeline) {
    return String((pipeline.stages || {}).ideas || "")
      .split("\n")
      .map((line) => line.match(/^\s*(\d{1,2})[.)]\s+(.+)$/))
      .filter(Boolean)
      .map((match) => ({ number: Number(match[1]), text: match[2].trim() }));
  }

  async function loadPipelines() {
    try {
      const data = await request("/api/bot-pipelines");
      pipelines = Array.isArray(data.pipelines) ? data.pipelines : [];
      if (pipelineView && !pipelineView.hidden) renderPipelines();
    } catch (error) {
      say(error.message);
    }
  }

  function openPipelines() {
    if (!panel) buildPanel();
    panel.hidden = false;
    chip.setAttribute("aria-expanded", "true");
    listView.hidden = true;
    if (editorView) editorView.hidden = true;
    pipelineView.hidden = false;
    renderPipelines();
    loadPipelines();
    window.clearInterval(pipelineTimer);
    pipelineTimer = window.setInterval(loadPipelines, 6000);
  }

  function closePipelines() {
    window.clearInterval(pipelineTimer);
    pipelineTimer = null;
    if (pipelineView) pipelineView.hidden = true;
    listView.hidden = false;
    renderList();
  }

  function renderPipelines() {
    if (!pipelineView) return;
    pipelineView.replaceChildren();
    const back = make("button", "bots-back", "← Bot");
    back.type = "button";
    back.addEventListener("click", closePipelines);
    pipelineView.append(back);
    pipelineView.append(make(
      "p", "bots-help",
      "Tre bot in fila: uno propone le idee, uno sviluppa quella che scegli, "
      + "l'ultimo controlla il lavoro e scrive il report finale.",
    ));

    const create = make("div", "bots-pipeline-form");
    const topic = document.createElement("input");
    topic.className = "bots-input";
    topic.placeholder = "Cosa vuoi aggiungere a NOKK?";
    topic.maxLength = 400;
    const selects = {};
    for (const [key, label] of [
      ["idea", "Bot delle idee"],
      ["build", "Bot dello sviluppo"],
      ["review", "Bot della revisione"],
    ]) {
      const select = document.createElement("select");
      select.className = "bots-input";
      for (const bot of bots) {
        const option = document.createElement("option");
        option.value = bot.id;
        option.textContent = `${bot.emoji || "🤖"} ${bot.name}`;
        select.append(option);
      }
      const field = make("label", "bots-pipeline-field");
      field.append(make("span", "", label), select);
      create.append(field);
      selects[key] = select;
    }
    if (bots.length >= 3) {
      selects.idea.value = bots[0].id;
      selects.build.value = bots[1].id;
      selects.review.value = bots[2].id;
    }
    const commandRow = make("label", "bots-pipeline-check");
    const commandBox = document.createElement("input");
    commandBox.type = "checkbox";
    commandRow.append(
      commandBox,
      make("span", "", "Consenti comandi a sviluppo e revisione (auto-approvati)"),
    );
    const start = make("button", "bots-save", "Avvia pipeline");
    start.type = "button";
    start.disabled = bots.length < 3;
    start.addEventListener("click", async () => {
      if (!topic.value.trim()) {
        say("Scrivi su cosa deve lavorare la pipeline.");
        return;
      }
      start.disabled = true;
      try {
        await request("/api/bot-pipelines", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            action: "create",
            topic: topic.value.trim(),
            idea_bot: selects.idea.value,
            build_bot: selects.build.value,
            review_bot: selects.review.value,
            allow_terminal: commandBox.checked,
          }),
        });
        topic.value = "";
        say("Pipeline avviata: le idee arrivano qui e su Telegram.");
        await loadPipelines();
      } catch (error) {
        say(error.message);
      } finally {
        start.disabled = false;
      }
    });
    create.append(topic, commandRow, start);
    pipelineView.append(create);
    if (bots.length < 3) {
      pipelineView.append(make(
        "p", "bots-empty",
        "Servono tre bot diversi per avviare una pipeline.",
      ));
    }

    if (!pipelines.length) {
      pipelineView.append(make("p", "bots-empty", "Nessuna pipeline: avviane una qui sopra."));
      return;
    }
    for (const pipeline of [...pipelines].reverse()) {
      pipelineView.append(renderPipeline(pipeline));
    }
  }

  function renderPipeline(pipeline) {
    const names = pipeline.names || {};
    const card = make("div", "bots-pipeline");
    const head = make("div", "bots-pipeline-head");
    head.append(make("strong", "", pipeline.topic || "Pipeline"));
    head.append(make(
      "span", `bots-pipeline-status status-${pipeline.status || ""}`,
      pipelineStatus(pipeline),
    ));
    card.append(head);
    card.append(pipelineSteps(pipeline));
    card.append(make(
      "p", "bots-hint",
      `${names.idea || "Bot"} → ${names.build || "Bot"} → ${names.review || "Bot"}`
      + ` · aggiornata ${relativeTime(pipeline.updated_at || pipeline.created_at)}`,
    ));
    if (pipeline.error) card.append(make("p", "bots-run-error", pipeline.error));
    if (pipeline.choice) {
      card.append(make("p", "bots-hint", `Idea scelta: ${pipeline.choice}`));
    }

    const ideas = ideasOf(pipeline);
    if (ideas.length) {
      const list = make("div", "bots-ideas");
      for (const idea of ideas) {
        const row = make("div", "bots-idea-row");
        row.append(make("span", "bots-idea-text", `${idea.number}. ${idea.text}`));
        if (pipeline.status === "choosing") {
          const choose = make("button", "bots-choose", "Scegli");
          choose.type = "button";
          choose.addEventListener("click", () => chooseIdea(pipeline, idea.number));
          row.append(choose);
        }
        list.append(row);
      }
      card.append(list);
    } else if ((pipeline.stages || {}).ideas) {
      const details = document.createElement("details");
      details.append(make("summary", "", "Idee"));
      details.append(make("pre", "bots-pipeline-text", pipeline.stages.ideas));
      card.append(details);
    }

    for (const stage of ["build", "review"]) {
      const text = (pipeline.stages || {})[stage];
      if (!text) continue;
      const details = document.createElement("details");
      details.append(make("summary", "", stage === "build" ? "Sviluppo" : "Revisione"));
      details.append(make("pre", "bots-pipeline-text", text));
      card.append(details);
    }
    if (pipeline.report) {
      const details = document.createElement("details");
      details.open = true;
      details.append(make("summary", "", "Report finale"));
      details.append(make("pre", "bots-pipeline-text", pipeline.report));
      card.append(details);
    }
    const reportActions = make("div", "bots-card-actions");
    if (pipeline.report) {
      const copyReport = make("button", "bots-card-action", "⧉ Copia report");
      copyReport.type = "button";
      copyReport.addEventListener("click", () => copyText(pipeline.report, "Report copiato."));
      reportActions.append(copyReport);
    }
    const remove = make("button", "bots-delete", "Elimina");
    remove.type = "button";
    reportActions.append(remove);
    card.append(reportActions);
    remove.addEventListener("click", async () => {
      if (!window.confirm(`Eliminare la pipeline «${pipeline.topic}»?`)) return;
      try {
        await request("/api/bot-pipelines", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "delete", id: pipeline.id }),
        });
        await loadPipelines();
      } catch (error) {
        say(error.message);
      }
    });
    return card;
  }

  function pipelineSteps(pipeline) {
    const positions = {
      ideas_running: 0,
      choosing: 0,
      build_running: 1,
      review_running: 2,
      done: 3,
    };
    const labels = ["Idee", "Sviluppo", "Revisione", "Report"];
    const current = positions[pipeline.status];
    const row = make("div", "bots-steps");
    labels.forEach((label, position) => {
      const step = make("span", "bots-step");
      if (current !== undefined && position < current) step.classList.add("bots-step-done");
      if (current === position) step.classList.add("bots-step-current");
      step.append(make("span", "bots-step-dot", current !== undefined && position < current ? "✓" : String(position + 1)));
      step.append(make("span", "bots-step-label", label));
      row.append(step);
    });
    return row;
  }

  async function chooseIdea(pipeline, number) {
    try {
      await request("/api/bot-pipelines", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "choose", id: pipeline.id, choice: String(number) }),
      });
      say(`Idea ${number} scelta: ${(pipeline.names || {}).build || "il bot"} sta lavorando.`);
      await loadPipelines();
    } catch (error) {
      say(error.message);
    }
  }

  function exportBot(bot) {
    if (!bot) {
      say("Seleziona un bot da esportare.");
      return;
    }
    const copy = { ...bot, id: undefined, runs: [], schedule: { ...(bot.schedule || {}) } };
    delete copy.id;
    delete copy.runs;
    const blob = new Blob([JSON.stringify(copy, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `nokk-bot-${String(bot.name || "bot").toLowerCase().replace(/\s+/g, "-")}.json`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    say("Bot esportato: puoi condividerlo con un'altra persona che usa NOKK.");
  }

  async function importBot(input) {
    const file = input.files && input.files[0];
    input.value = "";
    if (!file) return;
    try {
      const parsed = JSON.parse(await file.text());
      if (!parsed || typeof parsed !== "object") throw new Error("File non valido.");
      const bot = {
        ...parsed,
        id: undefined,
        runs: [],
        name: `${String(parsed.name || "Bot").slice(0, 50)} (importato)`,
      };
      delete bot.id;
      applyPayload(await request("/api/bots", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "save", bot }),
      }));
      renderList();
      say("Bot importato.");
    } catch (error) {
      say(`Importazione non riuscita: ${error.message}`);
    }
  }

  function field(labelText, input) {
    const wrapper = make("label", "bots-field");
    wrapper.append(make("span", "", labelText), input);
    return wrapper;
  }

  function openEditor(bot, template) {
    if (!editorView) return;
    listView.hidden = true;
    editorView.hidden = false;
    editorView.replaceChildren();

    const source = bot || template || {};
    const title = make("p", "bots-label", bot ? `Modifica ${bot.name}` : "Nuovo bot");
    editorView.append(title);

    const name = document.createElement("input");
    name.type = "text";
    name.maxLength = 60;
    name.value = source.name || "";
    name.placeholder = "Es. Ricercatore";

    const emoji = document.createElement("input");
    emoji.type = "text";
    emoji.maxLength = 8;
    emoji.value = source.emoji || "🤖";
    emoji.className = "bots-emoji";

    const role = document.createElement("textarea");
    role.rows = 4;
    role.maxLength = 4000;
    role.value = source.role || "";
    role.placeholder = "Cosa deve fare questo bot, con quale tono e quali limiti.";

    const tools = source.tools || {};
    const terminal = document.createElement("input");
    terminal.type = "checkbox";
    terminal.checked = Boolean(tools.terminal);
    const terminalLabel = make("label", "bots-check");
    terminalLabel.append(terminal, make("span", "", "Può usare il terminale (solo su richiesta)"));
    const appTools = document.createElement("input");
    appTools.type = "checkbox";
    appTools.checked = tools.app_tools !== false;
    const appToolsLabel = make("label", "bots-check");
    appToolsLabel.append(appTools, make("span", "", "Può usare calendario, attività e ricerca"));

    const schedule = source.schedule || {};
    const enabled = document.createElement("input");
    enabled.type = "checkbox";
    enabled.checked = Boolean(schedule.enabled);
    const enabledLabel = make("label", "bots-check");
    enabledLabel.append(enabled, make("span", "", "Si avvia da solo"));

    const time = document.createElement("input");
    time.type = "time";
    time.value = schedule.time || "08:00";

    const dayBoxes = [];
    const dayWrap = make("div", "bots-days");
    for (const [label, value] of DAYS) {
      const dayLabel = make("label", "bots-day");
      const box = document.createElement("input");
      box.type = "checkbox";
      box.value = String(value);
      box.checked = (schedule.days || []).includes(value);
      dayLabel.append(box, make("span", "", label));
      dayBoxes.push(box);
      dayWrap.append(dayLabel);
    }
    dayWrap.append(make("span", "bots-hint", "Nessun giorno = tutti i giorni"));

    const schedulePrompt = document.createElement("textarea");
    schedulePrompt.rows = 3;
    schedulePrompt.maxLength = 2000;
    schedulePrompt.value = (schedule.prompt || source.schedule_prompt || "");
    schedulePrompt.placeholder = "Cosa deve fare quando parte da solo, per esempio: «Controlla le attività di oggi».";

    const memory = document.createElement("textarea");
    memory.rows = 3;
    memory.placeholder = "Una voce per riga: preferenze, obiettivi, contesto stabile.";
    memory.value = (source.memory || []).join("\n");

    const webhook = document.createElement("input");
    webhook.type = "url";
    webhook.maxLength = 500;
    webhook.value = source.notify_webhook || "";
    webhook.placeholder = "https://hooks.slack.com/services/…";

    const save = make("button", "bots-save", bot ? "Salva modifiche" : "Crea bot");
    save.type = "button";
    const cancel = make("button", "bots-action", "Annulla");
    cancel.type = "button";
    cancel.addEventListener("click", () => {
      listView.hidden = false;
      editorView.hidden = true;
      renderList();
    });

    const actionsRow = make("div", "bots-form-actions");
    actionsRow.append(save, cancel);

    if (bot) {
      const remove = make("button", "bots-delete", "Elimina");
      remove.type = "button";
      remove.addEventListener("click", () => deleteBot(bot));
      actionsRow.append(remove);
    }

    save.addEventListener("click", async () => {
      const payload = {
        action: "save",
        bot: {
          id: bot ? bot.id : undefined,
          name: name.value.trim(),
          emoji: emoji.value.trim() || "🤖",
          role: role.value,
          tools: { terminal: terminal.checked, app_tools: appTools.checked },
          schedule: {
            enabled: enabled.checked,
            time: time.value || "08:00",
            days: dayBoxes.filter((box) => box.checked).map((box) => Number(box.value)),
            prompt: schedulePrompt.value,
            last_run: schedule.last_run || null,
          },
          memory: memory.value.split("\n").map((line) => line.trim()).filter(Boolean),
          notify_webhook: webhook.value.trim(),
        },
      };
      if (!payload.bot.name) {
        say("Dai un nome al bot.");
        name.focus();
        return;
      }
      save.disabled = true;
      try {
        applyPayload(await request("/api/bots", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }));
        const saved = bots.find((item) => item.name === payload.bot.name);
        say(bot ? "Bot aggiornato." : "Bot creato.");
        if (saved && !bot) writeSelected(saved.id);
        updateChip();
        listView.hidden = false;
        renderList();
      } catch (error) {
        say(error.message);
      } finally {
        save.disabled = false;
      }
    });

    editorView.append(
      field("Nome", name),
      field("Icona", emoji),
      field("Compito e istruzioni", role),
      make("p", "bots-label", "Strumenti"),
      terminalLabel,
      appToolsLabel,
      make("p", "bots-label", "Avvio automatico"),
      enabledLabel,
      field("Ora", time),
      dayWrap,
      field("Cosa fa quando parte da solo", schedulePrompt),
      make("p", "bots-label", "Memoria"),
      field("Voci salvate", memory),
      field("Webhook Slack/Teams/Discord (opzionale)", webhook),
      make(
        "p", "bots-hint",
        "Il risultato dei controlli viene inviato al webhook. Incolla l'indirizzo del webhook in ingresso del canale.",
      ),
      actionsRow,
    );
    name.focus();
  }

  async function runBot(bot) {
    if (!bot) return;
    say(`Avvio di ${bot.name}…`);
    try {
      await request("/api/bots", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "run", id: bot.id }),
      });
      say("Esecuzione avviata. Il risultato compare tra poco negli ultimi controlli.");
      window.clearTimeout(refreshTimer);
      refreshTimer = window.setTimeout(refresh, 4000);
      window.setTimeout(refresh, 12000);
    } catch (error) {
      say(error.message);
    }
  }

  async function deleteBot(bot) {
    if (!window.confirm(`Eliminare il bot “${bot.name}”? La sua memoria andrà persa.`)) return;
    try {
      applyPayload(await request("/api/bots", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "delete", id: bot.id }),
      }));
      if (selectedId === bot.id) writeSelected("");
      updateChip();
      listView.hidden = false;
      renderList();
      say("Bot eliminato.");
    } catch (error) {
      say(error.message);
    }
  }

  chip = make("button", "voice-button bots-toggle");
  chip.type = "button";
  chip.textContent = "🤖 Bot";
  chip.setAttribute("aria-expanded", "false");
  chip.title = "Scegli un bot per questa conversazione";
  chip.addEventListener("click", () => {
    if (panel && !panel.hidden) closePanel();
    else openPanel();
  });
  actions.insertBefore(chip, actions.firstChild);

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && panel && !panel.hidden) {
      closePanel();
      chip.focus();
    }
  });

  window.NOKKBots = {
    payload() {
      return activeBot() ? { bot_id: selectedId } : {};
    },
    selected() {
      return selectedId;
    },
    byId(id) {
      return bots.find((bot) => bot.id === id) || null;
    },
    open() {
      openPanel();
    },
    select(id, options) {
      selectFromHistory(id);
      if (options && options.restore) return;
      document.dispatchEvent(
        new CustomEvent("nokk-bot-selected", { detail: { id: selectedId } }),
      );
    },
    refresh,
    openPipelines() {
      openPipelines();
    },
  };

  refresh();
})();
