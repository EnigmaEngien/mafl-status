"use strict";

const CORE_IDS = new Set(["crafty", "playit", "minecraft", "tunnel"]);
const STATUS_LABELS = {
  online: "Online",
  offline: "Offline",
  degraded: "Eingeschränkt",
  unknown: "Unbekannt",
};
const OVERALL_LABELS = {
  online: "Alle Systeme online",
  offline: "Systeme offline",
  degraded: "Teilausfall erkannt",
  unknown: "Status unbekannt",
};
const ERROR_LABELS = {
  timeout: "Zeitüberschreitung beim Check",
  "connection failed": "Verbindung fehlgeschlagen",
  "response too large": "Antwort überschreitet das Größenlimit",
  "invalid server response": "Ungültige Minecraft-Antwort",
  "not configured": "Öffentliche Tunneladresse nicht konfiguriert",
};

const elements = {
  overall: document.querySelector("#overall"),
  overallText: document.querySelector("#overall-text"),
  updated: document.querySelector("#updated"),
  refresh: document.querySelector("#refresh"),
  services: document.querySelector("#services"),
  extras: document.querySelector("#extras"),
  extrasSection: document.querySelector("#extras-section"),
  notice: document.querySelector("#notice"),
};

let timer = null;
let inFlight = null;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function serviceMetric(service) {
  const minecraft = service.minecraft;
  if (service.status === "online" && minecraft?.players_online !== null && minecraft?.players_online !== undefined) {
    return {
      value: `${minecraft.players_online} / ${minecraft.players_max}`,
      label: "Spieler online",
      detail: minecraft.version || "Minecraft Java",
    };
  }
  if (service.status === "online") {
    return {
      value: service.latency_ms === null ? "Erreichbar" : `${service.latency_ms} ms`,
      label: service.latency_ms === null ? "" : "Antwortzeit",
      detail: service.id === "tunnel" ? "Öffentlicher End-to-End-Check" : "HTTP-Erreichbarkeit",
    };
  }
  if (service.status === "unknown") {
    return { value: "Nicht konfiguriert", label: "", detail: "Kein Check ausgeführt" };
  }
  return { value: "Nicht erreichbar", label: "", detail: "Der letzte Check war nicht erfolgreich" };
}

function createServiceCard(service) {
  const card = element("article", `service-card ${service.status}`);
  card.setAttribute("aria-label", `${service.name}: ${STATUS_LABELS[service.status] || service.status}`);
  const top = element("div", "card-top");
  const nameGroup = element("div", "service-name");
  const iconText = { crafty: "C", playit: "P", minecraft: "M", tunnel: "↗" }[service.id] || "·";
  nameGroup.append(element("span", "service-icon", iconText));
  const heading = element("h3", undefined, service.name);
  heading.title = service.name;
  nameGroup.append(heading);
  const state = element("div", "service-state");
  state.append(element("span", "status-dot"));
  state.append(document.createTextNode(STATUS_LABELS[service.status] || "Unbekannt"));
  top.append(nameGroup, state);
  card.append(top);

  const metric = serviceMetric(service);
  const value = element("div", "metric", metric.value);
  if (metric.label) value.append(document.createTextNode(" "), element("small", undefined, metric.label));
  card.append(value, element("p", "card-detail", metric.detail));
  if (service.error) {
    const errorText = ERROR_LABELS[service.error] || service.error;
    card.append(element("p", "card-error", errorText));
  }
  return card;
}

function render(snapshot) {
  elements.overall.className = `overall ${snapshot.status}`;
  elements.overallText.textContent = OVERALL_LABELS[snapshot.status] || "Status unbekannt";
  const services = snapshot.services.filter((service) => CORE_IDS.has(service.id));
  const extras = snapshot.services.filter((service) => !CORE_IDS.has(service.id));
  elements.services.replaceChildren(...services.map(createServiceCard));
  elements.services.setAttribute("aria-busy", "false");
  elements.extras.replaceChildren(...extras.map(createServiceCard));
  elements.extrasSection.hidden = extras.length === 0;
  const checkedAt = new Date(snapshot.checked_at);
  elements.updated.textContent = `Zuletzt geprüft: ${checkedAt.toLocaleTimeString("de-DE")} · automatisch alle ${snapshot.refresh_after_seconds} s`;
}

function schedule(seconds) {
  window.clearTimeout(timer);
  timer = window.setTimeout(() => loadStatus(), Math.max(5, seconds) * 1000);
}

async function loadStatus() {
  if (inFlight) return inFlight;
  elements.refresh.disabled = true;
  elements.refresh.classList.add("loading");
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 15000);
  inFlight = (async () => {
    try {
      const response = await fetch("/api/status", {
        headers: { Accept: "application/json" },
        cache: "no-store",
        signal: controller.signal,
      });
      if (!response.ok) throw new Error("status request failed");
      const snapshot = await response.json();
      render(snapshot);
      elements.notice.hidden = true;
      schedule(snapshot.refresh_after_seconds);
    } catch (_error) {
      elements.notice.textContent = "Der Status konnte nicht aktualisiert werden. Die nächste automatische Abfrage folgt in 15 Sekunden.";
      elements.notice.hidden = false;
      elements.updated.textContent = "Aktualisierung fehlgeschlagen";
      schedule(15);
    } finally {
      window.clearTimeout(timeout);
      inFlight = null;
      elements.refresh.disabled = false;
      elements.refresh.classList.remove("loading");
    }
  })();
  return inFlight;
}

elements.refresh.addEventListener("click", loadStatus);
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    window.clearTimeout(timer);
  } else {
    loadStatus();
  }
});
loadStatus();
