(() => {
  "use strict";

  const state = { date: localDate(), config: null, blocks: [], editing: false, selectedId: null };
  const $ = (selector) => document.querySelector(selector);

  function localDate() {
    const now = new Date();
    const offset = now.getTimezoneOffset() * 60000;
    return new Date(now.getTime() - offset).toISOString().slice(0, 10);
  }
  function minutes(value) { const [hour, minute] = value.split(":").map(Number); return hour * 60 + minute; }
  function clock(total) { return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`; }
  function escapeHtml(value) { return String(value).replace(/[&<>'"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" }[c])); }
  function showMessage(text, error = false) { const element = $("#message"); element.textContent = text || ""; element.classList.toggle("error", error); if (text) window.setTimeout(() => { if (element.textContent === text) element.textContent = ""; }, 4500); }
  async function api(url, options = {}) {
    const response = await fetch(url, { headers: { "Content-Type": "application/json", ...(options.headers || {}) }, ...options });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `Błąd HTTP ${response.status}`);
    return data;
  }

  async function loadConfig() { state.config = await api("/api/config"); }
  async function loadBlocks() { const data = await api(`/api/blocks?date=${encodeURIComponent(state.date)}`); state.blocks = data.blocks; render(); }
  function updateDateControls() {
    $("#date-picker").value = state.date;
    const date = new Date(`${state.date}T12:00:00`);
    $("#date-caption").textContent = new Intl.DateTimeFormat("pl-PL", { weekday: "long", day: "numeric", month: "long", year: "numeric" }).format(date);
    $("#page-title").textContent = `Oś czasu — ${new Intl.DateTimeFormat("pl-PL", { day: "numeric", month: "long" }).format(date)}`;
  }
  function setMode(editing) {
    state.editing = editing;
    const badge = $("#mode-badge"); badge.textContent = editing ? "EDYCJA" : "WYŚWIETLANIE"; badge.className = `mode-badge ${editing ? "mode-edit" : "mode-display"}`;
    $("#mode-button").textContent = editing ? "Wyłącz edycję" : "Włącz edycję";
    $(".hint").textContent = editing ? "Kliknij wolne miejsce, aby dodać blok. Kliknij blok, aby go zmienić." : "Tryb wyświetlania — nawigacja po dniach jest dostępna, edycja jest zablokowana.";
    render();
  }
  function render() {
    updateDateControls();
    if (!state.config) return;
    const openingStart = minutes(state.config.opening_hours.start), openingEnd = minutes(state.config.opening_hours.end);
    $("#opening-label").textContent = `Otwarte ${state.config.opening_hours.start}–${state.config.opening_hours.end}`;
    $("#capacity-label").textContent = `IFR ${state.config.capacity.ifr} miejsca · VFR ${state.config.capacity.vfr} miejsca`;
    const timeline = $("#timeline");
    const timeLabels = Array.from({ length: 25 }, (_, hour) => `<span class="time-label" style="left:${(hour / 24) * 100}%">${String(hour).padStart(2, "0")}:00</span>`).join("");
    const now = new Date(); const today = localDate();
    const nowLine = state.date === today ? `<div class="now-line" style="left:${((now.getHours() * 60 + now.getMinutes()) / 1440) * 100}%"></div>` : "";
    timeline.innerHTML = `<div class="timeline-inner"><div class="time-ruler">${timeLabels}</div>${trackMarkup("ifr", "IFR Approaches", openingStart, openingEnd)}${trackMarkup("vfr", "VFR Traffic Patterns", openingStart, openingEnd)}${nowLine}</div>`;
    window.setTimeout(() => { if (state.date === localDate()) render(); }, 30000);
  }
  function trackMarkup(track, label, openingStart, openingEnd) {
    const blocks = state.blocks.filter((block) => block.track === track || block.track === "global");
    const capacity = state.config.capacity[track];
    const events = blocks.map((block) => {
      const left = (minutes(block.start) / 1440) * 100, width = ((minutes(block.end) - minutes(block.start)) / 1440) * 100;
      const top = block.track === "global" ? 9 : 9 + block.lane * 59;
      const lock = block.locked || block.track === "global";
      return `<button class="event ${lock ? "event-lock" : ""}" data-block-id="${block.id}" title="${escapeHtml(block.title)} — ${block.start}–${block.end}${block.notes ? ` — ${escapeHtml(block.notes)}` : ""}" style="left:${left}%;width:${width}%;top:${top}px;background:${escapeHtml(lock ? "#dc2626" : block.color)}"><span class="event-title">${escapeHtml(block.title)}</span><span class="event-time">${block.start}–${block.end}</span></button>`;
    }).join("");
    return `<div class="track"><div class="track-label">${label}</div><div class="track-area" style="--opening-start:${(openingStart / 1440) * 100}%;--opening-end:${(openingEnd / 1440) * 100}%"><div class="slot-hit" data-track="${track}"></div>${events}</div></div>`;
  }
  function openBlockForm(block = null, track = "ifr", start = "06:00") {
    if (!state.editing) return;
    state.selectedId = block ? block.id : null;
    $("#block-dialog-title").textContent = block ? "Edytuj blok" : "Nowy blok";
    $("#block-title").value = block?.title || "";
    $("#block-track").value = block?.track === "global" ? "ifr" : (block?.track || track);
    $("#block-color").value = block?.color || state.config.colors[0];
    $("#block-start").value = block?.start || start;
    $("#block-end").value = block?.end || clock(Math.min(minutes(start) + 60, minutes(state.config.opening_hours.end)));
    $("#block-locked").checked = Boolean(block?.locked || block?.track === "global");
    $("#block-track").disabled = $("#block-locked").checked;
    $("#block-notes").value = block?.notes || "";
    $("#delete-block").style.visibility = block ? "visible" : "hidden";
    $("#block-form-error").textContent = "";
    $("#block-dialog").showModal();
  }
  async function saveBlock(event) {
    event.preventDefault();
    const payload = { date: state.date, title: $("#block-title").value, track: $("#block-track").value, color: $("#block-color").value, start: $("#block-start").value, end: $("#block-end").value, locked: $("#block-locked").checked, notes: $("#block-notes").value };
    const error = $("#block-form-error"); error.textContent = "";
    try { await api(state.selectedId ? `/api/blocks/${state.selectedId}` : "/api/blocks", { method: state.selectedId ? "PUT" : "POST", body: JSON.stringify(payload) }); $("#block-dialog").close(); showMessage(state.selectedId ? "Blok zaktualizowany." : "Blok dodany."); await loadBlocks(); }
    catch (exception) { error.textContent = exception.message; }
  }
  async function deleteBlock() {
    if (!state.selectedId || !window.confirm("Usunąć ten blok?")) return;
    try { await api(`/api/blocks/${state.selectedId}`, { method: "DELETE" }); $("#block-dialog").close(); showMessage("Blok usunięty."); await loadBlocks(); }
    catch (exception) { $("#block-form-error").textContent = exception.message; }
  }
  async function toggleMode() {
    if (state.editing) { await api("/api/session", { method: "DELETE" }); setMode(false); return; }
    const pin = window.prompt("Podaj PIN trybu edycji:"); if (pin === null) return;
    try { await api("/api/session", { method: "POST", body: JSON.stringify({ pin }) }); setMode(true); showMessage("Tryb edycji jest aktywny."); }
    catch (exception) { showMessage(exception.message, true); }
  }
  function openSettings() {
    if (!state.editing) { showMessage("Włącz tryb edycji, aby zmieniać opcje.", true); return; }
    $("#opening-start").value = state.config.opening_hours.start; $("#opening-end").value = state.config.opening_hours.end;
    $("#capacity-ifr").value = state.config.capacity.ifr; $("#capacity-vfr").value = state.config.capacity.vfr; $("#settings-form-error").textContent = ""; $("#settings-dialog").showModal();
  }
  async function saveSettings(event) {
    event.preventDefault();
    try { state.config = await api("/api/config", { method: "PUT", body: JSON.stringify({ opening_hours: { start: $("#opening-start").value, end: $("#opening-end").value }, capacity: { ifr: Number($("#capacity-ifr").value), vfr: Number($("#capacity-vfr").value) } }) }); $("#settings-dialog").close(); showMessage("Opcje zapisane."); await loadBlocks(); }
    catch (exception) { $("#settings-form-error").textContent = exception.message; }
  }
  function wire() {
    $("#today-button").addEventListener("click", () => { state.date = localDate(); loadBlocks(); });
    $("#previous-day").addEventListener("click", () => { const date = new Date(`${state.date}T12:00:00`); date.setDate(date.getDate() - 1); state.date = date.toISOString().slice(0, 10); loadBlocks(); });
    $("#next-day").addEventListener("click", () => { const date = new Date(`${state.date}T12:00:00`); date.setDate(date.getDate() + 1); state.date = date.toISOString().slice(0, 10); loadBlocks(); });
    $("#date-picker").addEventListener("change", (event) => { state.date = event.target.value; loadBlocks(); });
    $("#mode-button").addEventListener("click", toggleMode); $("#settings-button").addEventListener("click", openSettings);
    $("#block-form").addEventListener("submit", saveBlock); $("#delete-block").addEventListener("click", deleteBlock); $("#settings-form").addEventListener("submit", saveSettings);
    $("#block-locked").addEventListener("change", (event) => { $("#block-track").disabled = event.target.checked; });
    document.addEventListener("click", (event) => { const close = event.target.closest("[data-close]"); if (close) $(`#${close.dataset.close}`).close(); const block = event.target.closest(".event"); if (block) openBlockForm(state.blocks.find((item) => item.id === Number(block.dataset.blockId))); const slot = event.target.closest(".slot-hit"); if (slot) { const rect = slot.parentElement.getBoundingClientRect(); const minute = Math.max(0, Math.min(1425, Math.round(((event.clientX - rect.left) / rect.width * 1440) / 15) * 15)); openBlockForm(null, slot.dataset.track, clock(minute)); } });
  }
  async function start() {
    wire();
    try { await loadConfig(); state.config.colors.forEach((color) => { const option = document.createElement("option"); option.value = color; option.textContent = color; option.style.color = color; $("#block-color").append(option); }); setMode(false); await loadBlocks(); }
    catch (exception) { showMessage(`Nie można wczytać aplikacji: ${exception.message}`, true); }
  }
  start();
})();
