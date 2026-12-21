"use strict";

const MAX_TUNNELS = 16;

const view = {
  dashboard: document.querySelector(".dashboard"),
  settings: document.querySelector("#settings-view"),
  showDashboard: document.querySelector("#show-dashboard"),
  showSettings: document.querySelector("#show-settings"),
  form: document.querySelector("#settings-form"),
  fields: document.querySelector("#settings-fields"),
  unlockForm: document.querySelector("#settings-unlock-form"),
  unlock: document.querySelector("#settings-unlock"),
  key: document.querySelector("#settings-key"),
  notice: document.querySelector("#settings-notice"),
  save: document.querySelector("#settings-save"),
  token: document.querySelector("#crafty-token"),
  tokenState: document.querySelector("#crafty-token-state"),
  clearToken: document.querySelector("#clear-crafty-token"),
  tunnelRows: document.querySelector("#tunnel-rows"),
  addTunnel: document.querySelector("#add-tunnel"),
};

function setView(settingsActive) {
  view.dashboard.hidden = settingsActive;
  view.settings.hidden = !settingsActive;
  view.showDashboard.classList.toggle("active", !settingsActive);
  view.showSettings.classList.toggle("active", settingsActive);
  view.showDashboard.removeAttribute("aria-current");
  view.showSettings.removeAttribute("aria-current");
  if (settingsActive) {
    view.showSettings.setAttribute("aria-current", "page");
    view.key.focus();
  } else {
    view.showDashboard.setAttribute("aria-current", "page");
    view.key.value = "";
    view.token.value = "";
    view.fields.disabled = true;
    view.notice.hidden = true;
    renderTunnelRows([]);
  }
}

function settingsMessage(message, isError = false) {
  view.notice.textContent = message;
  view.notice.classList.toggle("error", isError);
  view.notice.hidden = false;
}

function tunnelRow(host = "", port = "") {
  const row = document.createElement("div");
  row.className = "tunnel-row";
  const hostInput = document.createElement("input");
  hostInput.type = "text";
  hostInput.className = "tunnel-host";
  hostInput.placeholder = "Öffentlicher Host";
  hostInput.spellcheck = false;
  hostInput.autocomplete = "off";
  hostInput.value = host;
  hostInput.setAttribute("aria-label", "Öffentlicher Tunnel-Host");
  const portInput = document.createElement("input");
  portInput.type = "number";
  portInput.className = "tunnel-port";
  portInput.placeholder = "25565";
  portInput.min = "1";
  portInput.max = "65535";
  portInput.step = "1";
  portInput.value = port;
  portInput.setAttribute("aria-label", "Öffentlicher Tunnel-Port");
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "tunnel-remove";
  remove.textContent = "Entfernen";
  remove.setAttribute("aria-label", "Tunnel entfernen");
  remove.addEventListener("click", () => row.remove());
  row.append(hostInput, portInput, remove);
  return row;
}

function renderTunnelRows(tunnels) {
  view.tunnelRows.replaceChildren(
    ...tunnels.map((tunnel) => tunnelRow(tunnel.host, tunnel.port)),
  );
}

function readTunnelRows() {
  const tunnels = [];
  for (const row of view.tunnelRows.querySelectorAll(".tunnel-row")) {
    const host = row.querySelector(".tunnel-host").value.trim();
    const port = row.querySelector(".tunnel-port").value.trim();
    if (!host && !port) continue;
    tunnels.push({ host, port });
  }
  return tunnels;
}

function validateTunnels(tunnels) {
  if (tunnels.length > MAX_TUNNELS) {
    return `Maximal ${MAX_TUNNELS} Tunnel sind möglich.`;
  }
  const seen = new Set();
  for (const [index, tunnel] of tunnels.entries()) {
    const label = `Tunnel ${index + 1}`;
    if (!tunnel.host) return `${label}: Es fehlt der öffentliche Host.`;
    if (tunnel.host.startsWith("tcp://") || tunnel.host.includes("//")) {
      return `${label}: Bitte nur den Hostnamen ohne Protokoll eintragen.`;
    }
    if (/[\s/]/.test(tunnel.host)) {
      return `${label}: Der Host darf keine Leerzeichen oder Pfade enthalten.`;
    }
    if (!tunnel.port || !/^\d+$/.test(tunnel.port)) {
      return `${label}: Es fehlt der öffentliche Port.`;
    }
    const port = Number(tunnel.port);
    if (port < 1 || port > 65535) {
      return `${label}: Der Port muss zwischen 1 und 65535 liegen.`;
    }
    const identity = `${tunnel.host.toLowerCase()}:${port}`;
    if (seen.has(identity)) return `${label}: Dieser Tunnel ist bereits eingetragen.`;
    seen.add(identity);
  }
  return null;
}

async function settingsRequest(method, payload) {
  const key = view.key.value;
  if (!key) throw new Error("Bitte zuerst den Einstellungsschlüssel eingeben.");
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 15000);
  try {
    const response = await fetch("/api/settings", {
      method,
      headers: {
        Accept: "application/json",
        "X-MaFl-Settings-Key": key,
        ...(payload ? { "Content-Type": "application/json" } : {}),
      },
      body: payload ? JSON.stringify(payload) : undefined,
      cache: "no-store",
      signal: controller.signal,
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(result.detail || "Die Einstellungen konnten nicht geladen werden.");
    }
    return result;
  } finally {
    window.clearTimeout(timeout);
  }
}

function fillSettings(settings) {
  for (const [name, value] of Object.entries(settings)) {
    const field = view.form.elements.namedItem(name);
    if (!field) continue;
    if (field.type === "checkbox") field.checked = Boolean(value);
    else field.value = value ?? "";
  }
  renderTunnelRows(Array.isArray(settings.playit_tunnels) ? settings.playit_tunnels : []);
  view.token.value = "";
  view.clearToken.checked = false;
  view.tokenState.textContent = settings.crafty_token_configured
    ? `Token konfiguriert (${settings.crafty_token_source === "environment" ? "Umgebung" : "gespeicherte Einstellungen"}).`
    : "Noch kein Crafty-Token konfiguriert; die Metriken bleiben unbekannt.";
  view.fields.disabled = false;
}

view.unlockForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  view.unlock.disabled = true;
  view.notice.hidden = true;
  try {
    const settings = await settingsRequest("GET");
    fillSettings(settings);
    settingsMessage("Verbindungen geladen. Du kannst sie jetzt bearbeiten und speichern.");
  } catch (error) {
    view.fields.disabled = true;
    settingsMessage(error.message || "Die Einstellungen konnten nicht geladen werden.", true);
  } finally {
    view.unlock.disabled = false;
  }
});

view.form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const tunnels = readTunnelRows();
  const tunnelError = validateTunnels(tunnels);
  if (tunnelError) {
    settingsMessage(tunnelError, true);
    return;
  }
  view.save.disabled = true;
  view.notice.hidden = true;
  const payload = {};
  for (const field of view.form.elements) {
    if (!field.name) continue;
    if (field.type === "checkbox") payload[field.name] = field.checked;
    else if (field.type === "number") payload[field.name] = Number(field.value);
    else payload[field.name] = field.value;
  }
  payload.playit_tunnels = tunnels.map((tunnel) => ({
    host: tunnel.host,
    port: Number(tunnel.port),
  }));
  payload.crafty_api_token = view.token.value || null;
  try {
    const settings = await settingsRequest("POST", payload);
    fillSettings(settings);
    view.fields.disabled = true;
    view.key.value = "";
    view.token.value = "";
    settingsMessage("Einstellungen gespeichert. Zum erneuten Bearbeiten den Schlüssel erneut eingeben.");
  } catch (error) {
    settingsMessage(error.message || "Die Einstellungen konnten nicht gespeichert werden.", true);
  } finally {
    view.save.disabled = false;
  }
});

view.addTunnel.addEventListener("click", () => {
  if (view.tunnelRows.querySelectorAll(".tunnel-row").length >= MAX_TUNNELS) {
    settingsMessage(`Maximal ${MAX_TUNNELS} Tunnel sind möglich.`, true);
    return;
  }
  view.tunnelRows.append(tunnelRow());
});

view.showDashboard.addEventListener("click", () => setView(false));
view.showSettings.addEventListener("click", () => setView(true));
