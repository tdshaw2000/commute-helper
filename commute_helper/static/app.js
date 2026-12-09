// Commute dashboard: polls the server's JSON endpoints and renders with textContent only.
// Upstream text (RTT, TfL) is untrusted, so it never goes through innerHTML.
"use strict";

(function () {
  const TRAIN_INTERVAL = 30_000;
  const TUBE_INTERVAL = 60_000;
  const STALE_TICK = 5_000;
  const REQUEST_TIMEOUT = 15_000;
  const OVERRIDE_KEY = "commute.override";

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
    const box = el("span", "plat " + train.platformState, train.platform || "–");
    cell.append(box);
    const words =
      train.platformState === "confirmed"
        ? "Platform " + train.platform + ", confirmed"
        : train.platformState === "unconfirmed"
          ? "Platform " + train.platform + ", not yet confirmed"
          : "Platform unknown";
    box.setAttribute("aria-hidden", "true");
    cell.append(el("span", "visually-hidden", words));
    if (train.platformChangedFrom) cell.append(el("span", "plat-note", "was " + train.platformChangedFrom));
    else if (train.platformState === "unconfirmed") cell.append(el("span", "plat-note", "not confirmed"));
    return cell;
  }

  function statusLine(train) {
    const line = el("span", "status");
    if (train.bus) line.append(el("span", "flag", "Bus"));
    if (train.altered) line.append(el("span", "flag bad", train.altered));
    if (train.notCallingDestination && !train.altered) line.append(el("span", "flag bad", "Not calling"));
    if (train.cancelled) {
      line.append(el("span", "cancelled", "Cancelled"));
    } else if (train.status === "On time") {
      line.append(el("span", "ontime", "On time"));
    } else if (train.status === "No report") {
      line.append(el("span", "", "No report"));
    } else {
      line.append(el("span", train.delayMinutes > 0 ? "late" : "", "Exp " + train.expected + " · " + train.status));
    }
    return line;
  }

  function renderDetails(container, train) {
    container.textContent = "";
    for (const reason of train.reasons || []) container.append(el("p", "reason", reason));
    const data = state.details.get(train.id);
    if (!train.id) {
      container.append(el("p", "", "Calling points unavailable"));
    } else if (!data || data.loading) {
      container.append(el("p", "", "Loading calling points…"));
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
        row.append(el("td", "t", expected));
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
    const button = el("button", "train" + (train.cancelled ? " cancelled" : ""));
    button.type = "button";
    button.dataset.key = key;
    const expanded = state.expanded.has(key);
    button.setAttribute("aria-expanded", String(expanded));
    const detailsId = "details-" + index;
    button.setAttribute("aria-controls", detailsId);
    button.append(el("span", "time", train.scheduled));
    button.append(platformCell(train));
    button.append(el("span", "dest", train.destination));
    button.append(statusLine(train));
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
    if (!data) return;
    if (!data.good) {
      message.textContent = data.error || "Tube status is unavailable";
      message.classList.add("error");
    } else {
      for (const line of data.good) {
        const item = el("li");
        item.append(chip(line, true));
        item.append(el("span", "visually-hidden", ", Good Service"));
        good.append(item);
      }
      data.disrupted.forEach((line, index) => {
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

  async function refreshTube() {
    try {
      const data = await getJSON("/api/tube");
      if (data.good || !state.tube) state.tube = data;
      else state.tube = Object.assign({}, state.tube, { stale: true, error: data.error });
    } catch (_) {
      if (!state.tube) state.tube = { good: null, error: "Tube status is unavailable (no connection)" };
    }
    renderTube();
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
    if (document.hidden) stop();
    else start();
  });
  document.addEventListener("DOMContentLoaded", () => {
    $("toggle").addEventListener("click", toggleDirection);
    if (!document.hidden) start();
  });
})();
