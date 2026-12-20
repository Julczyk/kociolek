(() => {
  "use strict";

  const state = { date: utcDate(), config: null, blocks: [], editing: false, selectedId: null, zoom: 1 };
  const $ = (selector) => document.querySelector(selector);

  function utcDate() {
    return new Date().toISOString().slice(0, 10);
  }
  function zulu(total) { return clock(total).replace(":", "") + "Z"; }
  function minutes(value) { const [hour, minute] = value.split(":").map(Number); return hour * 60 + minute; }
  function clock(total) { return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`; }
  function escapeHtml(value) { return String(value).replace(/[&<>'"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" }[c])); }
  function showMessage(text, error = false) { const element = $("#message"); element.textContent = text || ""; element.classList.toggle("error", error); if (text) window.setTimeout(() => { if (element.textContent === text) element.textContent = ""; }, 4500); }
  async function api(url, options = {}) {
    const response = await fetch(url, { headers: { "Content-Type": "application/json", ...(options.headers || {}) }, ...options });
    const data = await response.json().catch(() => ({}));
    if (response.status === 401 && state.editing) {
      setMode(false);
      $("#block-dialog").close();
      showMessage("Sesja wygasła. Włącz edycję ponownie.", true);
    }
    if (!response.ok) throw new Error(data.error || `Błąd HTTP ${response.status}`);
    return data;
  }

  let requestId = 0;
  async function loadBlocks(date = state.date) {
    const id = ++requestId;
    state.pendingDate = date;
    try {
      const [config, data] = await Promise.all([
        api("/api/config"),
        api(`/api/blocks?date=${encodeURIComponent(date)}`)
      ]);
      if (id !== requestId) return;
      state.config = config;
      $("#sync-error").hidden = true;
      state.date = date;
      state.pendingDate = null;
      state.blocks = data.blocks;
      render();
    } catch (error) {
      if (id !== requestId) return;
      state.pendingDate = null;
      updateDateControls();
      $("#sync-error").hidden = false;
      $("#sync-error").textContent = `Nie odświeżono harmonogramu. Dane mogą być nieaktualne. ${error.message}`;
    }
  }
  function updateDateControls() {
    $("#today-button").disabled = state.date === utcDate();
    $("#date-picker").value = state.date;
    const caption = $("#date-caption");
    if (caption.dateTime !== state.date) {
      caption.dateTime = state.date;
      const date = new Date(`${state.date}T12:00:00Z`);
      caption.textContent = new Intl.DateTimeFormat("pl-PL", {
        weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC"
      }).format(date);
    }
  }
  function defaultColorForTrack(track) {
    const preferred = state.config.default_colors?.[track];
    return state.config.colors.includes(preferred) ? preferred : state.config.colors[0];
  }
  function colorLabel(color) {
    const names = { "#2563eb": "Niebieski", "#059669": "Zielony", "#d97706": "Pomarańczowy", "#7c3aed": "Fioletowy", "#db2777": "Różowy", "#0891b2": "Błękitny" };
    return names[color.toLowerCase()] || "Dostępny kolor";
  }
  function renderColorPicker(locked) {
    const colors = locked ? [...state.config.colors, state.config.lock_color] : state.config.colors;
    const picker = $("#block-color-picker");
    picker.innerHTML = colors.map((color) => {
      const isLock = color === state.config.lock_color;
      const label = isLock ? "Czerwony — tylko blokada" : colorLabel(color);
      return `<button type="button" class="color-choice${isLock ? " color-choice-lock" : ""}" data-color="${escapeHtml(color)}" aria-label="${label}" title="${label}"><span style="background:${escapeHtml(color)}"></span></button>`;
    }).join("");
    picker.querySelectorAll(".color-choice").forEach((button) => {
      button.classList.toggle("selected", button.dataset.color === $("#block-color").value);
    });
  }
  function setBlockColor(color) {
    $("#block-color").value = color;
    $("#block-color-picker").querySelectorAll(".color-choice").forEach((button) => {
      button.classList.toggle("selected", button.dataset.color === color);
    });
  }
  function updateFields(resetColor = false) {
    const category = $("#category").value;
    const locked = category === "lock";
    const track = locked ? $("#block-track").value : category;
    const partial = locked && track !== "global";
    $("#title-label").textContent = locked ? "Nazwa" : "Callsign";
    $("#aircraft-field").hidden = locked;
    $("#aircraft").disabled = locked || !state.editing;
    $("#color-field").hidden = locked;
    $("#track-field").hidden = !locked;
    $("#width-field").hidden = !partial;
    $("#width").disabled = !partial || !state.editing;
    $("#width").max = state.config.capacity[track] || 1;
    if (locked) setBlockColor(state.config.lock_color);
    else if (resetColor) setBlockColor(defaultColorForTrack(track));
    renderColorPicker(locked);
    $("#block-color-picker").querySelectorAll("button").forEach(button => button.disabled = !state.editing);
  }
  function setMode(editing) {
    state.editing = editing;
    if (!$("#settings").hidden) fillSettings();
    const badge = $("#mode-badge"); badge.textContent = editing ? "EDYCJA" : "WYŚWIETLANIE"; badge.className = `mode-badge ${editing ? "mode-edit" : "mode-display"}`;
    $("#mode-button").textContent = editing ? "Wyłącz edycję" : "Włącz edycję";
    render();
  }
  function canAddOnTimeline() {
    return state.editing && state.config?.add_on_timeline_click === true;
  }
  function render() {
    updateDateControls();
    if (!state.config) return;
    const openingStart = minutes(state.config.opening_hours.start), openingEnd = minutes(state.config.opening_hours.end);
    $("#opening-label").textContent = `Otwarte ${state.config.opening_hours.start}Z–${state.config.opening_hours.end}Z`;
    $("#capacity-label").textContent = `IFR ${state.config.capacity.ifr} miejsca · VFR ${state.config.capacity.vfr} miejsca`;
    const timeline = $("#timeline");
    const clickable = canAddOnTimeline();
    $("#add-block").hidden = !state.editing;
    $(".hint").hidden = !clickable;
    timeline.classList.toggle("can-add-blocks", clickable);
    const offset = timeline.scrollLeft;
    const now = new Date(); const today = utcDate();
    const nowLine = state.date === today ? `<div class="now-line" style="left:${((now.getUTCHours() * 60 + now.getUTCMinutes()) / 1440) * 100}%"></div>` : "";
    timeline.innerHTML = `<div class="timeline-inner" style="--zoom:${state.zoom}"><div class="time-ruler"></div>${trackMarkup("ifr", openingStart, openingEnd)}${trackMarkup("vfr", openingStart, openingEnd)}<div class="clock-area">${nowLine}</div></div>`;
    updateScale();
    timeline.scrollLeft = offset;
  }
  function trackMarkup(track, openingStart, openingEnd) {
    const blocks = state.blocks.filter((block) => block.track === track || block.track === "global");
    const capacity = Math.max(state.config.capacity[track], ...blocks.map(block => (block.lanes?.at(-1) ?? 0) + 1));
    const laneHeight = 132.75 * 0.85;
    const eventInset = 9 * 0.85;
    const globalLocks = blocks.filter((block) => block.track === "global");
    const lockRanges = globalLocks.map((block) => {
      const left = (minutes(block.start) / 1440) * 100, width = ((minutes(block.end) - minutes(block.start)) / 1440) * 100;
      return `<div class="global-lock-range" style="left:${left}%;width:${width}%" title="${escapeHtml(block.title)}"></div>`;
    }).join("");
    const events = blocks.map((block) => {
      const left = (minutes(block.start) / 1440) * 100, width = ((minutes(block.end) - minutes(block.start)) / 1440) * 100;
      const groups = [];
      for (const lane of block.lanes || [0]) {
        const last = groups.at(-1);
        if (last && last.lane + last.size === lane) last.size++;
        else groups.push({lane, size: 1});
      }
      const description = escapeHtml(`${block.title} · ${block.start}Z–${block.end}Z`);
      return groups.map(({lane, size}) => `<button class="event ${block.locked ? "event-lock" : ""}"
        data-block-id="${block.id}" title="${description}" aria-label="${description}"
        style="left:${left}%;width:${width}%;top:${eventInset + lane * laneHeight}px;height:${size * laneHeight - 2 * eventInset}px;background:${escapeHtml(block.color)}">
        <span class="event-title">${escapeHtml(block.title)}</span></button>`).join("");
    }).join("");
    const label = track.toUpperCase();
    return `<div class="track track-${track}" role="group" aria-label="${label}" style="--lane-height:${laneHeight}px;--track-height:${capacity * laneHeight}px"><div class="track-area" style="--opening-start:${(openingStart / 1440) * 100}%;--opening-end:${(openingEnd / 1440) * 100}%"><span class="track-watermark" aria-hidden="true">${label}</span>${lockRanges}<div class="slot-hit" data-track="${track}"></div>${events}</div></div>`;
  }
  function defaultBlockEnd(start) {
    return clock(Math.min(minutes(start) + 60, minutes(state.config.opening_hours.end)));
  }
  function timeWheel(selector, steps, label, onChange = () => {}) {
    const element = $(selector);
    let values = [];
    let options = [];
    let index = 0;
    function renderOptions(current) {
      // Older migrated blocks may contain a time outside the quarter-hour grid.
      values = steps.includes(current) ? steps : [...steps, current].sort((a, b) => a - b);
      options = values.map(value => {
        const option = document.createElement("span");
        option.className = "time-wheel-option";
        option.setAttribute("aria-hidden", "true");
        option.textContent = label(value);
        return option;
      });
      index = 0;
      element.replaceChildren(...options);
      element.setAttribute("aria-valuemin", values[0]);
      element.setAttribute("aria-valuemax", values.at(-1));
    }
    renderOptions(steps[0]);
    const rowHeight = () => options[0].offsetHeight;
    const canChange = () => element.getAttribute("aria-disabled") !== "true";
    function select(next, notify) {
      const changed = index !== next;
      options[index].classList.remove("selected");
      index = next;
      options[index].classList.add("selected");
      element.setAttribute("aria-valuenow", values[index]);
      element.setAttribute("aria-valuetext", label(values[index]));
      if (notify && changed) onChange();
    }
    function move(next, notify) {
      const target = Math.min(values.length - 1, Math.max(0, next));
      element.scrollTop = target * rowHeight();
      select(target, notify);
    }
    element.addEventListener("scroll", () => {
      if (!canChange() || !rowHeight()) return;
      const next = Math.min(values.length - 1, Math.max(0, Math.round(element.scrollTop / rowHeight())));
      if (next !== index) select(next, true);
    });
    element.addEventListener("wheel", event => {
      if (!canChange() || !event.deltaY || event.ctrlKey || event.metaKey) return;
      event.preventDefault();
      const direction = Math.sign(event.deltaY);
      const target = values[index] + direction * 30;
      const next = direction > 0
        ? values.findIndex(value => value >= target)
        : values.findLastIndex(value => value <= target);
      move(next === -1 && direction > 0 ? values.length - 1 : next, true);
    }, {passive: false});
    element.addEventListener("click", event => {
      const next = options.indexOf(event.target);
      if (canChange() && next !== -1) move(next, true);
    });
    element.addEventListener("keydown", event => {
      if (!canChange()) return;
      const targets = {ArrowUp: index - 1, ArrowDown: index + 1, Home: 0, End: values.length - 1};
      if (!Object.hasOwn(targets, event.key)) return;
      event.preventDefault();
      move(targets[event.key], true);
    });
    return {
      get value() { return values[index]; },
      set(value, readonly) {
        if (readonly !== undefined) {
          if (values !== steps || !steps.includes(value)) renderOptions(value);
          element.setAttribute("aria-disabled", String(readonly));
          element.tabIndex = readonly ? -1 : 0;
        }
        if (!values.includes(value)) renderOptions(value);
        move(values.indexOf(value), false);
      }
    };
  }
  function updateBlockEnd() {
    endTime.set(minutes(defaultBlockEnd(clock(startTime.value))));
  }
  function openBlockForm(block = null, track = "ifr", start = "06:00") {
    if (!state.config || (!state.editing && !block)) return;
    if (state.pendingDate && state.pendingDate !== state.date) return;
    if (!block && (minutes(start) < minutes(state.config.opening_hours.start) ||
                   minutes(start) >= minutes(state.config.opening_hours.end))) {
      showMessage("Wybierz kwadrans w godzinach otwarcia.", true);
      return;
    }
    const readonly = !state.editing;
    $("#block-form button[type=submit]").hidden = readonly;
    $("#block-form .dialog-actions [data-close]").textContent = readonly ? "Zamknij" : "Anuluj";
    state.selectedId = block ? block.id : null;
    $("#block-dialog-title").textContent = readonly ? "Szczegóły bloku" : block ? "Edytuj blok" : "Nowy blok";
    state.version = block?.updated_at;
    $("#category").value = block?.locked ? "lock" : block?.track || track;
    $("#aircraft").value = block?.aircraft_type || "";
    $("#width").value = block?.width || 1;
    $("#block-title").value = block?.title || "";
    $("#block-track").value = block?.track || track;
    $("#block-color").value = block?.color || defaultColorForTrack(track);
    $("#block-notes").value = block?.notes || "";
    $("#block-form .form-grid").querySelectorAll("input, select, textarea, button").forEach(field => {
      field.disabled = readonly;
    });
    updateFields();
    $("#delete-block").style.visibility = block && !readonly ? "visible" : "hidden";
    $("#block-form-error").textContent = "";
    $("#block-dialog").showModal();
    startTime.set(minutes(block?.start || start), readonly);
    endTime.set(minutes(block?.end || defaultBlockEnd(start)), readonly);
  }
  async function saveBlock(event) {
    event.preventDefault();
    if (!state.editing || state.saving) return;
    const category = $("#category").value;
    const locked = category === "lock";
    const payload = {
      date: state.date, title: $("#block-title").value, updated_at: state.version,
      track: locked ? $("#block-track").value : category, locked,
      width: $("#width").disabled ? 1 : Number($("#width").value),
      aircraft_type: $("#aircraft").value, color: $("#block-color").value,
      start: clock(startTime.value), end: clock(endTime.value), notes: $("#block-notes").value
    };
    const error = $("#block-form-error"); error.textContent = "";
    state.saving = true;
    try { await api(state.selectedId ? `/api/blocks/${state.selectedId}` : "/api/blocks", { method: state.selectedId ? "PUT" : "POST", body: JSON.stringify(payload) }); $("#block-dialog").close(); showMessage(state.selectedId ? "Blok zaktualizowany." : "Blok dodany."); await loadBlocks(); }
    catch (exception) { error.textContent = exception.message; }
    finally { state.saving = false; }
  }
  async function deleteBlock() {
    if (!state.editing || !state.selectedId || $("#confirm-delete").returnValue !== "yes") return;
    try { await api(`/api/blocks/${state.selectedId}`, { method: "DELETE", headers: { "If-Match": state.version } }); $("#block-dialog").close(); showMessage("Blok usunięty."); await loadBlocks(); }
    catch (exception) { $("#block-form-error").textContent = exception.message; }
  }
  async function toggleMode() {
    if (!state.config) return;
    if (state.editing) {
      try { await api("/api/session", { method: "DELETE" }); setMode(false); }
      catch (error) { showMessage("Wylogowanie nie powiodło się. Spróbuj ponownie.", true); }
      return;
    }
    $("#login-error").textContent = "";
    $("#pin").value = "";
    $("#login").showModal();
  }
  async function login(event) {
    event.preventDefault();
    try {
      await api("/api/session", {method:"POST", body:JSON.stringify({pin:$("#pin").value})});
      $("#login").close();
      setMode(true);
    } catch (error) { $("#login-error").textContent = error.message; }
    finally { $("#pin").value = ""; }
  }
  function fillSettings() {
    $("#settings-form").querySelectorAll("select, input").forEach(el => el.disabled = !state.editing);
    $("#settings-form button[type=submit]").hidden = !state.editing;
    $("#opening-start").value = state.config.opening_hours.start; $("#opening-end").value = state.config.opening_hours.end;
    $("#capacity-ifr").value = state.config.capacity.ifr; $("#capacity-vfr").value = state.config.capacity.vfr;
    $("#add-on-timeline-click").checked = state.config.add_on_timeline_click === true;
    state.initialSettings = readSettings();
    $("#settings-form-error").textContent = "";
  }
  function showSettings(visible) {
    if (!state.config) return;
    $("#calendar").hidden = visible;
    $("#settings").hidden = !visible;
    $(".date-controls").hidden = visible;
    $("#settings-button").setAttribute("aria-expanded", String(visible));
    if (visible) {
      fillSettings();
      $("#settings-title").focus();
    } else {
      render();
      $("#settings-button").focus();
    }
  }
  function readSettings() {
    return {
      opening_hours: { start: $("#opening-start").value, end: $("#opening-end").value },
      capacity: { ifr: Number($("#capacity-ifr").value), vfr: Number($("#capacity-vfr").value) },
      add_on_timeline_click: $("#add-on-timeline-click").checked
    };
  }
  async function saveSettings(event) {
    event.preventDefault();
    const submit = $("#settings-form button[type=submit]");
    if (!state.editing || submit.disabled) return;
    // Preserve changes made on another workstation to untouched settings.
    const payload = readSettings();
    for (const key of Object.keys(payload)) {
      if (JSON.stringify(payload[key]) === JSON.stringify(state.initialSettings[key])) delete payload[key];
    }
    if (!Object.keys(payload).length) {
      showSettings(false);
      return;
    }
    submit.disabled = true;
    try {
      state.config = await api("/api/config", { method: "PUT", body: JSON.stringify(payload) });
      showSettings(false);
      showMessage("Ustawienia zapisane.");
      await loadBlocks();
    } catch (exception) {
      $("#settings-form-error").textContent = exception.message;
    } finally {
      submit.disabled = false;
    }
  }
  function updateScale() {
    const ruler = $(".time-ruler");
    if (!ruler || !ruler.clientWidth) return;
    const pxHour = ruler.clientWidth / 24;
    let label = ruler.querySelector(".time-label");
    if (!label) {
      label = document.createElement("span");
      label.className = "time-label";
      label.textContent = zulu(0);
      ruler.append(label);
    }
    // Leave at least one label's width of whitespace between neighboring labels.
    const minLabelSpacing = 2 * label.getBoundingClientRect().width;
    const step = [15, 30, 60, 120, 240].find(minutes => pxHour * minutes / 60 >= minLabelSpacing) ?? 240;
    const grid = pxHour >= 480 ? 1 : pxHour >= 120 ? 5 : 15;
    $(".timeline-inner").style.setProperty("--division", grid / 1440 * 100 + "%");
    if (ruler.dataset.step !== String(step)) {
      ruler.dataset.step = step;
      ruler.innerHTML = Array.from({length: 1440 / step + 1}, (_, i) =>
        `<span class="time-label" style="left:${i * step / 1440 * 100}%">${zulu(i * step)}</span>`
      ).join("");
    }
    $("#scale").value = Math.round(state.zoom * 100) + "%";
  }

  function wireZoom() {
    const view = $("#timeline");
    function zoom(value, anchor = view.clientWidth / 2) {
      const inner = $(".timeline-inner");
      if (!inner || !view.clientWidth) return;
      const ruler = $(".time-ruler");
      const fraction = (view.scrollLeft + anchor - ruler.offsetLeft) / ruler.clientWidth;
      state.zoom = Math.max(1, Math.min(16, value));
      inner.style.setProperty("--zoom", state.zoom);
      updateScale();
      view.scrollLeft = fraction * ruler.clientWidth + ruler.offsetLeft - anchor;
    }
    $("#zoom-in").onclick = () => zoom(state.zoom * 1.4);
    $("#zoom-out").onclick = () => zoom(state.zoom / 1.4);
    $("#fit").onclick = () => { zoom(1); view.scrollLeft = 0; };
    for (const [id, direction] of [["earlier", -1], ["later", 1]]) {
      $("#" + id).onclick = () => view.scrollBy({left: direction * view.clientWidth / 2, behavior: "smooth"});
    }
    view.addEventListener("wheel", event => {
      if (!(event.shiftKey || event.ctrlKey || event.metaKey)) return;
      event.preventDefault();
      const delta = (event.deltaY || event.deltaX) * (event.deltaMode ? 16 : 1);
      zoom(state.zoom * Math.exp(-delta / 450), event.clientX - view.getBoundingClientRect().left);
    }, {passive: false});
    let pinch;
    function distance(a, b) { return Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY); }
    view.addEventListener("touchstart", event => {
      if (event.touches.length === 2) {
        pinch = {zoom: state.zoom, distance: distance(...event.touches) || 1};
      }
    }, {passive: true});
    view.addEventListener("touchmove", event => {
      if (!pinch || event.touches.length !== 2) return;
      event.preventDefault();
      const [a, b] = event.touches;
      zoom(pinch.zoom * distance(a, b) / pinch.distance,
           (a.clientX + b.clientX) / 2 - view.getBoundingClientRect().left);
    }, {passive: false});
    view.addEventListener("touchend", () => { pinch = null; });
    window.addEventListener("resize", updateScale);
  }

  function wire() {
    $("#add-block").addEventListener("click", () => openBlockForm(null, "ifr", state.config.opening_hours.start));
    $("#today-button").addEventListener("click", () => loadBlocks(utcDate()));
    $("#previous-day").addEventListener("click", () => { const date = new Date(`${state.pendingDate || state.date}T12:00:00Z`); date.setUTCDate(date.getUTCDate() - 1); loadBlocks(date.toISOString().slice(0, 10)); });
    $("#next-day").addEventListener("click", () => { const date = new Date(`${state.pendingDate || state.date}T12:00:00Z`); date.setUTCDate(date.getUTCDate() + 1); loadBlocks(date.toISOString().slice(0, 10)); });
    $("#date-picker").addEventListener("change", (event) => { loadBlocks(event.target.value || state.date); });
    $("#mode-button").addEventListener("click", toggleMode);
    $("#settings-button").addEventListener("click", () => showSettings($("#settings").hidden));
    $("#block-form").addEventListener("submit", saveBlock); $("#delete-block").addEventListener("click", () => {
      $("#confirm-delete").returnValue = "no";
      $("#confirm-delete").showModal();
    });
    $("#confirm-delete").addEventListener("close", deleteBlock);
    $("#login-form").addEventListener("submit", login);
    $("#back").addEventListener("click", () => showSettings(false));
    $("#settings-form").addEventListener("submit", saveSettings);
    $("#category").onchange = () => updateFields(true);
    $("#block-track").onchange = () => { $("#width").value = 1; updateFields(); };
    $("#block-color-picker").onclick = event => {
      const choice = event.target.closest(".color-choice");
      if (choice && state.editing && $("#category").value !== "lock") setBlockColor(choice.dataset.color);
    };
    for (let i = 0; i < 96; i++) {
      const start = i * 15;
      const end = start + 15;
      $("#opening-start").add(new Option(zulu(start), clock(start)));
      $("#opening-end").add(new Option(zulu(end), clock(end)));
    }
    wireZoom();
    document.addEventListener("click", (event) => {
      const close = event.target.closest("[data-close]");
      if (close) $(`#${close.dataset.close}`).close();
    });
    $("#timeline").addEventListener("click", (event) => {
      const block = event.target.closest(".event");
      if (block) {
        const selected = state.blocks.find(item => item.id === Number(block.dataset.blockId));
        if (selected) openBlockForm(selected);
        return;
      }
      const slot = event.target.closest(".slot-hit");
      if (!slot || !canAddOnTimeline()) return;
      const rect = slot.getBoundingClientRect();
      const quarter = Math.floor((event.clientX - rect.left) / rect.width * 96);
      const minute = Math.max(0, Math.min(95, quarter)) * 15;
      openBlockForm(null, slot.dataset.track, clock(minute));
    });
  }
  async function start() {
    setMode(false);
    wire();
    await loadBlocks();
    let today = utcDate();
    function refresh() {
      if (document.hidden || state.pendingDate) return;
      const next = utcDate();
      const follow = state.date === today && !$("#block-dialog").open;
      today = next;
      loadBlocks(follow ? today : state.date);
    }
    window.setInterval(refresh, 30000);
    document.addEventListener("visibilitychange", refresh);
  }
  const startSteps = Array.from({length: 96}, (_, index) => index * 15);
  const wheelTime = value => clock(value).replace(":", "");
  const startTime = timeWheel("#block-start", startSteps, wheelTime, updateBlockEnd);
  const endTime = timeWheel("#block-end", startSteps.map(value => value + 15), wheelTime);
  start();
})();
