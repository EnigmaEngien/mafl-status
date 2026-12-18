"use strict";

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
  }
}

function settingsMessage(message, isError = false) {
  view.notice.textContent = message;
  view.notice.classList.toggle("error", isError);
  view.notice.hidden = false;
}

async function settingsRequest(method, payload) {
  const key = view.key.value;
  if (!key) throw new Error("Bitte zuerst den MaFl-Einstellungsschlüssel eingeben.");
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
  view.save.disabled = true;
  view.notice.hidden = true;
  const payload = {};
  for (const field of view.form.elements) {
    if (!field.name) continue;
    if (field.type === "checkbox") payload[field.name] = field.checked;
    else if (field.type === "number") payload[field.name] = Number(field.value);
    else payload[field.name] = field.value;
  }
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

view.showDashboard.addEventListener("click", () => setView(false));
view.showSettings.addEventListener("click", () => setView(true));
