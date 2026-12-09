// Commute dashboard: polls the server's JSON endpoints and renders with textContent only.
// Upstream text (RTT, TfL) is untrusted, so it never goes through innerHTML.
"use strict";

(function () {
  const TRAIN_INTERVAL = 30_000;
  const TUBE_INTERVAL = 60_000;
  const STALE_TICK = 5_000;
  const REQUEST_TIMEOUT = 15_000;
  const OVERRIDE_KEY = "commute.override";
  const LINES_KEY = "commute.tubeLines";

  const $ = (id) => document.getElementById(id);
  const state = {
    trains: null, // last good departures response
    trainsReceivedAt: 0,
    tube: null,
    expanded: new Set(), // train ids
    details: new Map(), // train id -> calling points response or {loading} / {error}
    expandedLines: new Set(),
    timers: [],
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  async function getJSON(url) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT);
    try {
      const response = await fetch(url, { signal: controller.signal, cache: "no-store" });
      if (!response.ok) throw new Error("HTTP " + response.status);
      return await response.json();
    } finally {
      clearTimeout(timer);
    }
  }

  // ---- direction override (per device, until the next automatic change) ----

  function readOverride() {
    try {
      const value = JSON.parse(localStorage.getItem(OVERRIDE_KEY) || "null");
      if (!value || typeof value.direction !== "string" || typeof value.expiresAt !== "string") return null;
      if (Date.now() >= Date.parse(value.expiresAt)) {
        localStorage.removeItem(OVERRIDE_KEY);
        return null;
      }
      return value;
    } catch (_) {
      return null;
    }
  }

  function writeOverride(value) {
    try {
      if (value) localStorage.setItem(OVERRIDE_KEY, JSON.stringify(value));
      else localStorage.removeItem(OVERRIDE_KEY);
    } catch (_) {
      /* storage unavailable: the override lasts for this page only */
    }
  }

  // ---- chosen Tube lines (per device; the server's default set when none saved) ----

  function readTubeConfig() {
    try {
      const config = JSON.parse($("tube-config").textContent);
      if (Array.isArray(config.lines) && Array.isArray(config.defaults)) return config;
    } catch (_) {
      /* fall through */
    }
    return { lines: [], defaults: [] };
  }

  const tubeConfig = readTubeConfig();
  const knownLines = new Set(tubeConfig.lines.map((line) => line.id));

  // null = no saved choice; [] = a real choice of no lines.
  function loadChoice() {
    try {
      const value = JSON.parse(localStorage.getItem(LINES_KEY));
      if (!Array.isArray(value) || !value.every((id) => typeof id === "string")) return null;
      return value.filter((id) => knownLines.has(id));
    } catch (_) {
      return null;
    }
  }

  let lineChoice = loadChoice();

  function saveChoice(ids) {
    lineChoice = ids;
    try {
      if (ids) localStorage.setItem(LINES_KEY, JSON.stringify(ids));
      else localStorage.removeItem(LINES_KEY);
    } catch (_) {
      /* storage unavailable: the choice lasts for this page only */
    }
  }

  function activeLines() {
    return new Set(lineChoice || tubeConfig.defaults);
  }

  function tubeURL() {
    return lineChoice ? "/api/tube?lines=" + encodeURIComponent(lineChoice.join(",")) : "/api/tube";
  }

  // ---- staleness ----

  function ageText(seconds) {
    if (seconds < 60) return "<1 min old";
    return Math.floor(seconds / 60) + " min old";
  }

  function markFreshness(target, data, interval) {
    target.textContent = "";
    target.classList.remove("stale");
    if (!data || !data.fetchedAt) return;
    const ageSeconds = Math.max(0, (Date.now() - Date.parse(data.fetchedAt)) / 1000);
    const stale = data.stale || ageSeconds * 1000 > 2 * interval;
    if (stale) {
      target.textContent = "Stale · " + ageText(ageSeconds);
      target.classList.add("stale");
    } else {
      target.textContent = "Updated " + data.updated;
    }
  }

  function refreshStaleMarks() {
    markFreshness($("trains-updated"), state.trains, TRAIN_INTERVAL);
    markFreshness($("tube-updated"), state.tube, TUBE_INTERVAL);
  }

  // ---- trains ----

  function platformCell(train) {
    const cell = el("span", "platform");
    const box = el("span", "plat " + train.platformState, train.platform || "-");
    box.setAttribute("aria-hidden", "true");
    cell.append(box);
    const words =
      train.platformState === "confirmed"
        ? "Platform " + train.platform + ", confirmed"
        : train.platformState === "unconfirmed"
          ? "Platform " + train.platform + ", not yet confirmed"
          : "Platform unknown";
    cell.append(el("span", "visually-hidden", words));
    return cell;
  }

  // The agreed short name is what the board shows; a screen reader hears the full name.
  function destinationCell(train) {
    const cell = el("span", "dest");
    const short = train.destinationShort || train.destination;
    if (short === train.destination) {
      cell.textContent = short;
    } else {
      const visible = el("span", "short", short);
      visible.setAttribute("aria-hidden", "true");
      cell.append(visible, el("span", "visually-hidden", train.destination));
    }
    return cell;
  }

  function statusText(train) {
    if (train.cancelled) return "Cancelled";
    if (train.status === "On time" || train.status === "No report") return train.status;
    return "Exp " + train.expected;
  }

  // Further facts go on the line beneath, separated by two spaces (the font has no middle dot).
  function noteText(train) {
    const parts = [];
    if (train.bus) parts.push("Bus");
    if (train.altered) parts.push(train.altered);
    else if (train.notCallingDestination) parts.push("Not calling");
    if (!train.cancelled && train.status !== "On time" && train.status !== "No report") {
      parts.push(train.status);
    }
    if (train.platformChangedFrom) parts.push("Platform was " + train.platformChangedFrom);
    for (const reason of train.reasons || []) parts.push(reason);
    return parts.join("  ");
  }

  function renderDetails(container, train) {
    container.textContent = "";
    const data = state.details.get(train.id);
    if (!train.id) {
      container.append(el("p", "", "Calling points unavailable"));
    } else if (!data || data.loading) {
      container.append(el("p", "", "Loading calling points..."));
    } else if (!data.callingPoints) {
      container.append(el("p", "", data.error || "Calling points unavailable"));
    } else {
      const table = el("table");
      const body = el("tbody");
      for (const point of data.callingPoints) {
        const row = el("tr");
        row.append(el("td", "t", point.scheduled));
        let expected = "";
        if (point.cancelled) expected = "Cancelled";
        else if (point.noReport) expected = "";
        else if (point.expected && point.expected !== point.scheduled) expected = "Exp " + point.expected;
        row.append(el("td", "t e", expected));
        row.append(el("td", "", point.name));
        body.append(row);
      }
      table.append(body);
      container.append(table);
    }
  }

  async function loadDetails(train) {
    state.details.set(train.id, { loading: true });
    renderTrains();
    let data;
    try {
      data = await getJSON("/api/calling-points/" + encodeURIComponent(train.id));
    } catch (_) {
      data = { callingPoints: null, error: "Calling points unavailable" };
    }
    state.details.set(train.id, data);
    renderTrains();
  }

  function trainRow(train, index) {
    const key = train.id || "row-" + index;
    const item = el("li");
    const button = el("button", "train");
    button.type = "button";
    button.dataset.key = key;
    const expanded = state.expanded.has(key);
    button.setAttribute("aria-expanded", String(expanded));
    const detailsId = "details-" + index;
    button.setAttribute("aria-controls", detailsId);
    button.append(el("span", "time", train.scheduled));
    button.append(destinationCell(train));
    button.append(platformCell(train));
    button.append(el("span", "status", statusText(train)));
    const note = noteText(train);
    if (note) button.append(el("span", "note", note));
    button.addEventListener("click", () => {
      if (state.expanded.has(key)) {
        state.expanded.delete(key);
        renderTrains();
      } else {
        state.expanded.add(key);
        if (train.id) loadDetails(train);
        else renderTrains();
      }
    });
    const details = el("div", "details");
    details.id = detailsId;
    details.hidden = !expanded;
    if (expanded) renderDetails(details, train);
    item.append(button, details);
    return item;
  }

  function renderTrains() {
    const data = state.trains;
    const focusedKey = document.activeElement && document.activeElement.dataset
      ? document.activeElement.dataset.key
      : undefined;
    const list = $("train-list");
    const message = $("trains-message");
    list.textContent = "";
    message.classList.remove("error");
    if (!data) return;
    $("trains-warning").hidden = !data.degraded;
    if (!data.trains) {
      message.textContent = data.error || "Train times are unavailable";
      message.classList.add("error");
    } else if (data.trains.length === 0) {
      message.textContent = "No trains in the next 2 hours";
    } else {
      message.textContent = "";
      data.trains.forEach((train, index) => list.append(trainRow(train, index)));
    }
    if (focusedKey) {
      const again = list.querySelector('[data-key="' + CSS.escape(focusedKey) + '"]');
      if (again) again.focus();
    }
    renderDirection();
    refreshStaleMarks();
  }

  function renderDirection() {
    const data = state.trains;
    if (!data) return;
    const override = readOverride();
    $("dir-label").textContent = data.directionLabel;
    const toggle = $("toggle");
    toggle.disabled = false;
    toggle.textContent = "⇄ Switch";
    toggle.setAttribute("aria-label", "Switch direction");
    $("dir-note").textContent = override
      ? "Chosen manually · back to automatic at " + data.nextChangeLabel
      : "Automatic · switches at " + data.nextChangeLabel;
  }

  let trainsSeq = 0;

  async function refreshTrains() {
    const seq = ++trainsSeq;
    let override = readOverride();
    if (override && state.trains && override.direction === state.trains.automaticDirection) {
      writeOverride(null); // the time-based rule now gives the same direction
      override = null;
    }
    const url = "/api/departures" + (override ? "?direction=" + encodeURIComponent(override.direction) : "");
    try {
      const data = await getJSON(url);
      if (seq !== trainsSeq) return; // a newer request (e.g. a direction switch) has replaced this one
      // Keep showing the last good trains if the server has none to give.
      if (data.trains || !state.trains || state.trains.direction !== data.direction) {
        state.trains = data;
      } else {
        state.trains = Object.assign({}, state.trains, { stale: true, error: data.error });
      }
    } catch (_) {
      if (seq !== trainsSeq) return;
      if (!state.trains) {
        state.trains = { trains: null, error: "Train times are unavailable (no connection)" };
      }
    }
    renderTrains();
  }

  function toggleDirection() {
    const data = state.trains;
    if (!data || !data.direction) return;
    if (readOverride()) {
      writeOverride(null);
    } else {
      writeOverride({ direction: data.otherDirection, expiresAt: data.nextChange });
    }
    state.expanded.clear();
    $("toggle").disabled = true;
    refreshTrains();
  }

  // ---- tube ----

  function chip(line, withTick) {
    const node = el("span", "chip", (withTick ? "✓ " : "") + line.name);
    node.style.backgroundColor = line.colour;
    node.style.color = line.textColour;
    return node;
  }

  function renderTube() {
    const data = state.tube;
    const good = $("tube-good");
    const disrupted = $("tube-disrupted");
    const message = $("tube-message");
    good.textContent = "";
    disrupted.textContent = "";
    message.textContent = "";
    message.classList.remove("error");
    const active = activeLines();
    if (active.size === 0) {
      message.textContent = "No lines chosen";
      refreshStaleMarks();
      return;
    }
    if (!data) return;
    if (!data.good) {
      message.textContent = data.error || "Tube status is unavailable";
      message.classList.add("error");
    } else {
      // Filter here too, so an unticked line goes at once, before the server's reply.
      for (const line of data.good.filter((l) => active.has(l.id))) {
        const item = el("li");
        item.append(chip(line, true));
        item.append(el("span", "visually-hidden", ", Good Service"));
        good.append(item);
      }
      data.disrupted.filter((l) => active.has(l.id)).forEach((line, index) => {
        const item = el("li");
        const button = el("button", "line-button");
        button.type = "button";
        button.dataset.key = "line-" + line.id;
        const open = state.expandedLines.has(line.id);
        button.setAttribute("aria-expanded", String(open));
        button.setAttribute("aria-controls", "reason-" + index);
        button.append(chip(line, false));
        button.append(el("span", "line-status", line.statuses.map((s) => s.description).join(" · ")));
        button.addEventListener("click", () => {
          if (state.expandedLines.has(line.id)) state.expandedLines.delete(line.id);
          else state.expandedLines.add(line.id);
          renderTube();
          const again = disrupted.querySelector('[data-key="line-' + CSS.escape(line.id) + '"]');
          if (again) again.focus();
        });
        const reasons = el("div", "line-reason");
        reasons.id = "reason-" + index;
        reasons.hidden = !open;
        const texts = [...new Set(line.statuses.map((s) => s.reason).filter(Boolean))];
        for (const text of texts.length ? texts : ["No further details from TfL"]) reasons.append(el("p", "", text));
        item.append(button, reasons);
        disrupted.append(item);
      });
    }
    refreshStaleMarks();
  }

  let tubeSeq = 0;

  async function refreshTube() {
    const seq = ++tubeSeq;
    try {
      const data = await getJSON(tubeURL());
      if (seq !== tubeSeq) return; // the chosen lines changed while this was in flight
      if (data.good || !state.tube) state.tube = data;
      else state.tube = Object.assign({}, state.tube, { stale: true, error: data.error });
    } catch (_) {
      if (seq !== tubeSeq) return;
      if (!state.tube) state.tube = { good: null, error: "Tube status is unavailable (no connection)" };
    }
    renderTube();
  }

  // ---- line picker ----

  function pickerBoxes() {
    return [...$("tube-picker-lines").querySelectorAll("input[type=checkbox]")];
  }

  function syncPicker() {
    const active = activeLines();
    for (const box of pickerBoxes()) box.checked = active.has(box.value);
  }

  function linesChanged() {
    renderTube();
    refreshTube();
  }

  function buildPicker() {
    const list = $("tube-picker-lines");
    list.textContent = "";
    for (const line of tubeConfig.lines) {
      const label = el("label", "pick");
      const box = el("input");
      box.type = "checkbox";
      box.value = line.id;
      box.addEventListener("change", () => {
        saveChoice(pickerBoxes().filter((b) => b.checked).map((b) => b.value));
        linesChanged();
      });
      label.append(box, chip(line, false));
      list.append(label);
    }
    syncPicker();
  }

  function setPickerOpen(open) {
    const button = $("lines-button");
    $("tube-picker").hidden = !open;
    button.textContent = open ? "Done" : "Lines";
    button.setAttribute("aria-expanded", String(open));
    if (open) {
      syncPicker();
      const first = pickerBoxes()[0];
      if (first) first.focus();
    } else {
      button.focus();
    }
  }

  function resetLines() {
    saveChoice(null);
    syncPicker();
    linesChanged();
  }

  // ---- board clock: the device's own time shown in London time, never the data's ----

  const LONDON_TIME = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/London",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  });
  let clockTimer = null;

  function stopClock() {
    clearTimeout(clockTimer);
    clockTimer = null;
  }

  function tickClock() {
    stopClock();
    $("board-clock").textContent = LONDON_TIME.format(new Date());
    clockTimer = setTimeout(tickClock, 1000 - (Date.now() % 1000)); // the next whole second
  }

  // ---- scheduling: poll only while visible ----

  function stop() {
    state.timers.forEach(clearInterval);
    state.timers = [];
  }

  function start() {
    stop();
    refreshTrains();
    refreshTube();
    state.timers.push(setInterval(refreshTrains, TRAIN_INTERVAL));
    state.timers.push(setInterval(refreshTube, TUBE_INTERVAL));
    state.timers.push(setInterval(refreshStaleMarks, STALE_TICK));
  }

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      stop();
      stopClock();
    } else {
      tickClock();
      start();
    }
  });
  document.addEventListener("DOMContentLoaded", () => {
    $("toggle").addEventListener("click", toggleDirection);
    buildPicker();
    $("lines-button").addEventListener("click", () => setPickerOpen($("tube-picker").hidden));
    $("lines-reset").addEventListener("click", resetLines);
    if (!document.hidden) {
      tickClock();
      start();
    }
  });
})();
