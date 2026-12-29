const API = "/api/v1";
const LS_USER = "nokk_board_user";
const LS_BOARDS = "nokk_board_list";

let state = {
  user: localStorage.getItem(LS_USER) || "",
  boards: loadBoards(),
  currentBoardId: null,
  currentToken: null,
  isAdmin: false,
  members: [],
  lists: [],
  cards: [],
  filters: { q: "", member: "", label: "", due: "" },
  dragCardId: null,
};

function loadBoards() {
  try { return JSON.parse(localStorage.getItem(LS_BOARDS) || "[]"); } catch (e) { return []; }
}
function saveBoards() { localStorage.setItem(LS_BOARDS, JSON.stringify(state.boards)); }

function $(id) { return document.getElementById(id); }
function show(el, v) { if (typeof el === "string") el = $(el); if (el) el.hidden = !v; }
function escapeHtml(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c])); }

async function api(path, opts) {
  opts = opts || {};
  const headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
  if (opts.token) headers["X-Board-Token"] = opts.token;
  const res = await fetch(API + path, {
    method: opts.method || "GET",
    headers,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  let data = null;
  try { data = await res.json(); } catch (e) { data = null; }
  if (!res.ok) {
    const err = (data && data.error) ? data.error : ("Errore " + res.status);
    throw new Error(err);
  }
  return data;
}

function inviteCodeFromUrl() {
  const params = new URLSearchParams(location.search);
  let code = params.get("invito") || params.get("invite") || params.get("code");
  if (!code && location.hash) {
    const h = new URLSearchParams(location.hash.replace(/^#/, ""));
    code = h.get("invito") || h.get("invite") || h.get("code");
  }
  return code;
}

// ---------- Entry screen ----------
function initEntry() {
  const code = inviteCodeFromUrl();
  $("usernameInput").value = state.user;
  if (code) {
    show("joinWrap", true);
    $("inviteCodeShown").textContent = code;
    state._pendingInvite = code;
    show("boardsListWrap", false);
  } else {
    if (state.user) renderBoardsList();
    show("boardsListWrap", !!state.user);
  }
  show("newBoardWrap", false);
}

function renderBoardsList() {
  const ul = $("boardsList");
  ul.innerHTML = "";
  if (!state.boards.length) {
    ul.innerHTML = '<li class="muted">Nessuna bacheca. Creane una nuova.</li>';
    return;
  }
  state.boards.forEach(b => {
    const li = document.createElement("li");
    li.textContent = b.name || b.id;
    li.addEventListener("click", () => openBoard(b.id, b.token));
    ul.appendChild(li);
  });
}

$("btnSaveUser").addEventListener("click", () => {
  const v = $("usernameInput").value.trim();
  if (!v) { showEntryError("Inserisci un nome utente."); return; }
  state.user = v;
  localStorage.setItem(LS_USER, v);
  showEntryError("");
  if (!state._pendingInvite) {
    show("boardsListWrap", true);
    renderBoardsList();
  }
});

$("btnNewBoard").addEventListener("click", () => {
  show("newBoardWrap", true);
});
$("btnCancelNewBoard").addEventListener("click", () => {
  show("newBoardWrap", false);
});
$("btnCreateBoard").addEventListener("click", async () => {
  const name = $("newBoardName").value.trim();
  if (!name) { showEntryError("Nome bacheca obbligatorio."); return; }
  try {
    const data = await api("/boards", { method: "POST", body: { name, creator: state.user || "Creatore" } });
    state.boards.push({ id: data.board.id, name: data.board.name, token: data.token });
    saveBoards();
    show("newBoardWrap", false);
    renderBoardsList();
    openBoard(data.board.id, data.token);
  } catch (e) {
    showEntryError(e.message);
  }
});

$("btnJoin").addEventListener("click", async () => {
  const code = state._pendingInvite;
  const name = $("joinNameInput").value.trim() || state.user;
  if (!name) { $("joinError").textContent = "Inserisci un nome."; show("joinError", true); return; }
  try {
    const data = await api("/boards/join", { method: "POST", body: { code, name } });
    state.user = name;
    localStorage.setItem(LS_USER, name);
    // avoid duplicates
    state.boards = state.boards.filter(b => b.id !== data.board_id);
    state.boards.push({ id: data.board_id, name: data.board.name, token: data.token });
    saveBoards();
    openBoard(data.board_id, data.token);
  } catch (e) {
    $("joinError").textContent = e.message;
    show("joinError", true);
  }
});

function showEntryError(msg) {
  const el = $("entryError");
  if (!msg) { show(el, false); return; }
  el.textContent = msg;
  show(el, true);
}

// ---------- Board screen ----------
async function openBoard(boardId, token) {
  state.currentBoardId = boardId;
  state.currentToken = token;
  // update local name cache
  const b = state.boards.find(x => x.id === boardId);
  if (b) b.token = token;
  saveBoards();
  show("screenEntry", false);
  show("screenBoard", true);
  $("boardTitle").textContent = "Caricamento…";
  try {
    await loadBoard();
  } catch (e) {
    alert("Impossibile aprire la bacheca: " + e.message);
    backToEntry();
  }
}

async function loadBoard() {
  const data = await api("/boards/" + state.currentBoardId, { token: state.currentToken });
  const board = data.board;
  state.isAdmin = false;
  // determine admin via members? We'll set after fetching members? Use board members
  const me = board.members.find(m => {
    // we don't have member id; match by token not possible client-side; assume admin if can rename? We'll probe via invite button visibility later.
    return false;
  });
  $("boardTitle").textContent = board.name;
  state.members = board.members || [];
  state.lists = (board.lists || []).slice().sort((a,b)=>a.position-b.position);
  state.cards = board.cards || [];
  // admin detection: try fetching invite (admin only) silently
  try {
    await api("/boards/" + state.currentBoardId + "/invite", { token: state.currentToken });
    state.isAdmin = true;
  } catch (e) {
    state.isAdmin = false;
  }
  $("btnBoardMenu").hidden = !state.isAdmin;
  $("btnInvite").hidden = false;
  renderColumns();
  populateFilters();
}

function backToEntry() {
  state.currentBoardId = null;
  state.currentToken = null;
  show("screenBoard", false);
  show("screenEntry", true);
  renderBoardsList();
  show("boardsListWrap", true);
}

function populateFilters() {
  const mSel = $("filterMember");
  mSel.innerHTML = '<option value="">Tutti i membri</option>';
  state.members.forEach(m => {
    const o = document.createElement("option");
    o.value = m.name;
    o.textContent = m.name;
    mSel.appendChild(o);
  });
  const lSel = $("filterLabel");
  lSel.innerHTML = '<option value="">Tutte le etichette</option>';
  const labels = Array.from(new Set(state.cards.map(c=>c.label).filter(Boolean)));
  labels.forEach(l => {
    const o = document.createElement("option");
    o.value = l;
    o.textContent = l;
    lSel.appendChild(o);
  });
}

function renderColumns() {
  const container = $("columns");
  container.innerHTML = "";
  const filtered = applyFilters(state.cards);
  const byList = {};
  state.lists.forEach(l => { byList[l.id] = []; });
  filtered.forEach(c => { if (byList[c.list_id]) byList[c.list_id].push(c); });
  state.lists.forEach(list => {
    const col = document.createElement("div");
    col.className = "column";
    col.dataset.listId = list.id;
    const head = document.createElement("div");
    head.className = "column-head";
    head.innerHTML = `<span>${escapeHtml(list.name)}</span>`;
    if (state.isAdmin) {
      const ren = document.createElement("button");
      ren.className = "btn";
      ren.textContent = "✎";
      ren.addEventListener("click", () => renameList(list.id, list.name));
      head.appendChild(ren);
    }
    col.appendChild(head);
    const body = document.createElement("div");
    body.className = "column-body";
    body.dataset.listId = list.id;
    const cards = (byList[list.id] || []).slice().sort((a,b)=>a.position-b.position);
    cards.forEach(c => body.appendChild(renderCard(c)));
    // drop handlers
    body.addEventListener("dragover", e => { e.preventDefault(); });
    body.addEventListener("drop", e => {
      e.preventDefault();
      if (state.dragCardId) {
        const targetList = body.dataset.listId;
        // position = end
        moveCard(state.dragCardId, targetList, null);
      }
    });
    col.appendChild(body);
    const addBtn = document.createElement("button");
    addBtn.className = "add-card";
    addBtn.textContent = "+ Aggiungi card";
    addBtn.addEventListener("click", () => quickAddCard(list.id));
    col.appendChild(addBtn);
    container.appendChild(col);
  });
  // add list button (admin)
  if (state.isAdmin) {
    const addList = document.createElement("button");
    addList.className = "add-list";
    addList.textContent = "+ Nuova lista";
    addList.addEventListener("click", addListPrompt);
    container.appendChild(addList);
  }
}

function renderCard(c) {
  const div = document.createElement("div");
  div.className = "card";
  div.draggable = true;
  div.dataset.cardId = c.id;
  let meta = [];
  if (c.label) meta.push(`<span class="label-dot" style="background:${escapeHtml(c.color||'#888')}"></span>${escapeHtml(c.label)}`);
  if (c.due) meta.push(escapeHtml(c.due.slice(0,10)));
  if (c.assignee) meta.push("@" + escapeHtml(c.assignee));
  div.innerHTML = `<div class="title">${escapeHtml(c.title)}</div><div class="meta">${meta.join(" ")}</div>`;
  div.addEventListener("click", () => openCard(c.id));
  div.addEventListener("dragstart", e => {
    state.dragCardId = c.id;
    e.dataTransfer.effectAllowed = "move";
  });
  div.addEventListener("dragend", () => { state.dragCardId = null; });
  // touch drag simple: long press not implemented; rely on move via detail? We'll add touchmove basic
  return div;
}

function applyFilters(cards) {
  const f = state.filters;
  return cards.filter(c => {
    if (f.q && !JSON.stringify(c).toLowerCase().includes(f.q.toLowerCase())) return false;
    if (f.member && (c.assignee || "").toLowerCase() !== f.member.toLowerCase()) return false;
    if (f.label && (c.label || "").toLowerCase() !== f.label.toLowerCase()) return false;
    if (f.due === "today") {
      const t = new Date().toISOString().slice(0,10);
      if ((c.due || "").slice(0,10) !== t) return false;
    } else if (f.due === "overdue") {
      const t = new Date().toISOString().slice(0,10);
      if (c.done) return false;
      if (!(c.due) || (c.due).slice(0,10) >= t) return false;
    } else if (f.due === "upcoming") {
      const t = new Date().toISOString().slice(0,10);
      if (!(c.due) || (c.due).slice(0,10) <= t) return false;
    }
    return true;
  });
}

// ---------- Card detail ----------
let currentCardId = null;
async function openCard(cardId) {
  currentCardId = cardId;
  const data = await api("/cards/" + cardId, { token: state.currentToken });
  const c = data.card;
  $("cardTitle").value = c.title || "";
  $("cardDesc").value = c.description || "";
  $("cardLabel").value = c.label || "";
  $("cardColor").value = c.color || "";
  $("cardDue").value = (c.due || "").slice(0,10);
  $("cardDone").checked = !!c.done;
  // assignee select
  const sel = $("cardAssignee");
  sel.innerHTML = '<option value="">—</option>';
  state.members.forEach(m => {
    const o = document.createElement("option");
    o.value = m.name;
    o.textContent = m.name;
    if (m.name === c.assignee) o.selected = true;
    sel.appendChild(o);
  });
  renderChecklist(c.checklist || []);
  renderComments(c.comments || []);
  show("cardModal", true);
}

function renderChecklist(items) {
  const ul = $("checklist");
  ul.innerHTML = "";
  const done = items.filter(i=>i.done).length;
  const total = items.length;
  $("checkProgressText").textContent = total ? `(${done}/${total})` : "";
  const pct = total ? (done/total*100) : 0;
  $("checkProgressBar").querySelector(".progress-fill").style.width = pct + "%";
  items.slice().sort((a,b)=>a.position-b.position).forEach(it => {
    const li = document.createElement("li");
    li.innerHTML = `<label><input type="checkbox" ${it.done?"checked":""} data-id="${it.id}"> ${escapeHtml(it.text)}</label>
      <button class="btn" data-del="${it.id}" type="button">✕</button>`;
    li.querySelector("input").addEventListener("change", async (e) => {
      await api("/cards/" + currentCardId + "/checklist/" + it.id, { method: "PATCH", token: state.currentToken, body: { done: e.target.checked } });
    });
    li.querySelector("button").addEventListener("click", async () => {
      await api("/cards/" + currentCardId + "/checklist/" + it.id, { method: "DELETE", token: state.currentToken });
      openCard(currentCardId);
    });
    ul.appendChild(li);
  });
}

function renderComments(items) {
  const ul = $("comments");
  ul.innerHTML = "";
  items.forEach(cm => {
    const li = document.createElement("li");
    li.innerHTML = `<div class="comment-author">${escapeHtml(cm.author)} · ${new Date(cm.created_at*1000).toLocaleString("it-IT")}</div><div>${escapeHtml(cm.text)}</div>`;
    ul.appendChild(li);
  });
}

$("btnCloseCard").addEventListener("click", () => { show("cardModal", false); currentCardId = null; });
$("btnSaveCard").addEventListener("click", async () => {
  if (!currentCardId) return;
  try {
    await api("/cards/" + currentCardId, {
      method: "PATCH",
      token: state.currentToken,
      body: {
        title: $("cardTitle").value.trim(),
        description: $("cardDesc").value,
        label: $("cardLabel").value.trim() || null,
        color: $("cardColor").value.trim() || null,
        due: $("cardDue").value || null,
        assignee: $("cardAssignee").value || null,
        done: $("cardDone").checked,
      }
    });
    await loadBoard();
    show("cardModal", false);
  } catch (e) {
    $("cardError").textContent = e.message; show("cardError", true);
  }
});
$("btnDeleteCard").addEventListener("click", async () => {
  if (!currentCardId) return;
  if (!confirm("Eliminare questa card?")) return;
  try {
    await api("/cards/" + currentCardId, { method: "DELETE", token: state.currentToken });
    await loadBoard();
    show("cardModal", false);
    currentCardId = null;
  } catch (e) {
    $("cardError").textContent = e.message; show("cardError", true);
  }
});
$("btnAddCheckItem").addEventListener("click", async () => {
  const t = $("newCheckItem").value.trim();
  if (!t) return;
  try {
    await api("/cards/" + currentCardId + "/checklist", { method: "POST", token: state.currentToken, body: { text: t } });
    $("newCheckItem").value = "";
    openCard(currentCardId);
  } catch (e) { $("cardError").textContent = e.message; show("cardError", true); }
});
$("btnAddComment").addEventListener("click", async () => {
  const t = $("newComment").value.trim();
  if (!t) return;
  try {
    await api("/cards/" + currentCardId + "/comments", { method: "POST", token: state.currentToken, body: { text: t, author: state.user } });
    $("newComment").value = "";
    openCard(currentCardId);
  } catch (e) { $("cardError").textContent = e.message; show("cardError", true); }
});

// ---------- Filters ----------
$("btnSearch").addEventListener("click", () => {
  show("filtersBar", $("filtersBar").hidden);
});
$("btnApplyFilter").addEventListener("click", () => {
  state.filters.q = $("filterText").value.trim();
  state.filters.member = $("filterMember").value;
  state.filters.label = $("filterLabel").value;
  state.filters.due = $("filterDue").value;
  renderColumns();
});
$("btnClearFilter").addEventListener("click", () => {
  state.filters = { q: "", member: "", label: "", due: "" };
  $("filterText").value = "";
  $("filterMember").value = "";
  $("filterLabel").value = "";
  $("filterDue").value = "";
  renderColumns();
});

// ---------- Invite ----------
$("btnInvite").addEventListener("click", async () => {
  try {
    const data = await api("/boards/" + state.currentBoardId + "/invite", { token: state.currentToken });
    $("inviteLink").value = location.origin + "/boards?invito=" + encodeURIComponent(data.invite_code);
    show("inviteModal", true);
  } catch (e) {
    alert(e.message);
  }
});
$("btnCloseInvite").addEventListener("click", () => show("inviteModal", false));
$("btnCopyInvite").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText($("inviteLink").value); alert("Link copiato."); } catch (e) { $("inviteLink").select(); }
});
$("btnRegenInvite").addEventListener("click", async () => {
  if (!confirm("Rigenerare il codice? Il vecchio link smette di funzionare.")) return;
  try {
    const data = await api("/boards/" + state.currentBoardId + "/invite/regenerate", { method: "POST", token: state.currentToken, body: {} });
    $("inviteLink").value = location.origin + "/boards?invito=" + encodeURIComponent(data.invite_code);
  } catch (e) {
    $("inviteError").textContent = e.message; show("inviteError", true);
  }
});

// ---------- Board admin menu ----------
$("btnBoardMenu").addEventListener("click", async () => {
  try {
    const data = await api("/boards/" + state.currentBoardId, { token: state.currentToken });
    const board = data.board;
    $("boardNameInput").value = board.name;
    const ul = $("membersList");
    ul.innerHTML = "";
    (board.members || []).forEach(m => {
      const li = document.createElement("li");
      li.innerHTML = `<span>${escapeHtml(m.name)} (${escapeHtml(m.role)})</span>`;
      if (state.isAdmin && m.role !== "admin") {
        const mkAdmin = document.createElement("button");
        mkAdmin.className = "btn";
        mkAdmin.textContent = "Promuovi";
        mkAdmin.addEventListener("click", async () => {
          await api("/boards/" + state.currentBoardId + "/members/" + m.id, { method: "PATCH", token: state.currentToken, body: { role: "admin" } });
          $("btnBoardMenu").click();
        });
        li.appendChild(mkAdmin);
      }
      if (state.isAdmin) {
        const rm = document.createElement("button");
        rm.className = "btn danger";
        rm.textContent = "Rimuovi";
        rm.addEventListener("click", async () => {
          if (!confirm("Rimuovere " + m.name + "?")) return;
          await api("/boards/" + state.currentBoardId + "/members/" + m.id, { method: "DELETE", token: state.currentToken });
          $("btnBoardMenu").click();
        });
        li.appendChild(rm);
      }
      ul.appendChild(li);
    });
    show("boardModal", true);
  } catch (e) {
    alert(e.message);
  }
});
$("btnCloseBoard").addEventListener("click", () => show("boardModal", false));
$("btnRenameBoard").addEventListener("click", async () => {
  const name = $("boardNameInput").value.trim();
  if (!name) return;
  try {
    await api("/boards/" + state.currentBoardId, { method: "PATCH", token: state.currentToken, body: { name } });
    $("boardTitle").textContent = name;
    const b = state.boards.find(x => x.id === state.currentBoardId);
    if (b) { b.name = name; saveBoards(); }
  } catch (e) {
    $("boardError").textContent = e.message; show("boardError", true);
  }
});
$("btnDeleteBoard").addEventListener("click", async () => {
  if (!confirm("Eliminare la bacheca?")) return;
  try {
    await api("/boards/" + state.currentBoardId, { method: "DELETE", token: state.currentToken });
    state.boards = state.boards.filter(b => b.id !== state.currentBoardId);
    saveBoards();
    show("boardModal", false);
    backToEntry();
  } catch (e) {
    $("boardError").textContent = e.message; show("boardError", true);
  }
});

// ---------- List helpers ----------
async function renameList(listId, currentName) {
  const name = prompt("Nuovo nome lista:", currentName);
  if (!name) return;
  try {
    await api("/lists/" + listId, { method: "PATCH", token: state.currentToken, body: { name } });
    await loadBoard();
  } catch (e) { alert(e.message); }
}
async function addListPrompt() {
  const name = prompt("Nome nuova lista:");
  if (!name) return;
  try {
    await api("/boards/" + state.currentBoardId + "/lists", { method: "POST", token: state.currentToken, body: { name } });
    await loadBoard();
  } catch (e) { alert(e.message); }
}
async function quickAddCard(listId) {
  const title = prompt("Titolo card:");
  if (!title) return;
  try {
    await api("/lists/" + listId + "/cards", { method: "POST", token: state.currentToken, body: { title } });
    await loadBoard();
  } catch (e) { alert(e.message); }
}
async function moveCard(cardId, listId, position) {
  try {
    await api("/cards/" + cardId + "/move", { method: "POST", token: state.currentToken, body: { list_id: listId, position: position } });
    await loadBoard();
  } catch (e) { alert(e.message); }
}

// touch drag: simple long-press not implemented; provide fallback move via prompt on long press
document.addEventListener("touchstart", (e) => {
  const card = e.target.closest && e.target.closest(".card");
  if (!card) return;
  card._touchTimer = setTimeout(() => {
    const listId = prompt("Sposta in lista (id):");
    if (listId) moveCard(card.dataset.cardId, listId, null);
  }, 600);
}, { passive: true });
document.addEventListener("touchend", (e) => {
  const card = e.target.closest && e.target.closest(".card");
  if (card && card._touchTimer) clearTimeout(card._touchTimer);
}, { passive: true });

// ---------- Boot ----------
function showFatal(msg) {
  document.body.innerHTML = '<div style="padding:20px;color:#e05a5a">' + escapeHtml(msg) + '</div>';
}

async function boot() {
  try {
    initEntry();
    // if pending invite, nothing else
  } catch (e) {
    showFatal("Errore di avvio: " + e.message);
  }
}
boot();
