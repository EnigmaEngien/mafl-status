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
const SERVICE_ICONS = {
  crafty: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M9 21V9"/>',
  playit: '<path d="M4.9 19.1C1 15.2 1 8.8 4.9 4.9M7.8 16.2c-2.3-2.3-2.3-6.1 0-8.5M16.2 7.8c2.3 2.3 2.3 6.2 0 8.5M19.1 4.9C23 8.8 23 15.2 19.1 19.1M12 12h.01"/>',
  minecraft: '<path d="m21 8-9-5-9 5 9 5 9-5Z"/><path d="m3 8 9 5 9-5M3 8v8l9 5 9-5V8M12 13v8"/>',
  tunnel: '<circle cx="6" cy="19" r="3"/><circle cx="18" cy="5" r="3"/><path d="M9 19h5.5a3.5 3.5 0 0 0 0-7h-5a3.5 3.5 0 0 1 0-7H15"/>',
  default: '<circle cx="12" cy="12" r="9"/><path d="M12 8v4l2 2"/>',
};

const elements = {
  overall: document.querySelector("#overall"),
  overallText: document.querySelector("#overall-text"),
  overallDetail: document.querySelector("#overall-detail"),
  updated: document.querySelector("#updated"),
  refresh: document.querySelector("#refresh"),
  coreCount: document.querySelector("#core-count"),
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

function serviceIcon(id) {
  const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  icon.setAttribute("class", "service-icon");
  icon.setAttribute("viewBox", "0 0 24 24");
  icon.setAttribute("aria-hidden", "true");
  icon.innerHTML = SERVICE_ICONS[id] || SERVICE_ICONS.default;
  return icon;
}

function serviceMetric(service) {
  const minecraft = service.minecraft;
  if (service.status === "online" && minecraft?.players_online !== null && minecraft?.players_online !== undefined) {
    return {
      value: `${minecraft.players_online} / ${minecraft.players_max}`,
      label: "Spieler online",
      detail: `Server List Ping · ${minecraft.version || "Minecraft Java"}`,
    };
  }
  if (service.status === "online") {
    return {
      value: service.latency_ms === null ? "Erreichbar" : `${service.latency_ms}`,
      unit: service.latency_ms === null ? "" : "ms",
      label: service.latency_ms === null ? "Direkter Check" : "Antwortzeit",
      detail: service.id === "tunnel" ? "End-to-End über Playit" : "HTTP-Erreichbarkeit",
      textual: service.latency_ms === null,
    };
  }

  const detail = service.id === "tunnel"
    ? "End-to-End über Playit"
    : service.id === "minecraft"
      ? "Minecraft Server List Ping"
      : "HTTP-Erreichbarkeit";
  if (service.status === "unknown") {
    return { value: "—", label: "Nicht konfiguriert", detail: "Kein Check ausgeführt" };
  }
  return {
    value: "Nicht erreichbar",
    label: "Letzter Check fehlgeschlagen",
    detail,
    textual: true,
  };
}

function createServiceCard(service) {
  const card = element("article", `service-card ${service.status}`);
  card.setAttribute("aria-label", `${service.name}: ${STATUS_LABELS[service.status] || service.status}`);

  const nameGroup = element("div", "service-name");
  nameGroup.append(serviceIcon(service.id));
  const heading = element("h3", undefined, service.name);
  heading.title = service.name;
  nameGroup.append(heading);

  const metric = serviceMetric(service);
  const reading = element("div", "service-reading");
  const value = element("div", `metric${metric.textual ? " textual" : ""}`, metric.value);
  if (metric.unit) value.append(element("small", undefined, metric.unit));
  reading.append(value, element("p", "metric-label", metric.label));

  const evidence = element("div", "service-evidence");
  evidence.append(element("p", "card-detail", metric.detail));
  if (service.error) {
    const errorText = ERROR_LABELS[service.error] || service.error;
    evidence.append(element("p", "card-error", errorText));
  }

  const state = element("div", "service-state");
  const dot = element("span", "status-dot");
  dot.setAttribute("aria-hidden", "true");
  state.append(dot, document.createTextNode(STATUS_LABELS[service.status] || "Unbekannt"));

  card.append(nameGroup, reading, evidence, state);
  return card;
}

function renderOverall(snapshot) {
  elements.overall.className = `overall ${snapshot.status}`;
  elements.overallText.textContent = OVERALL_LABELS[snapshot.status] || "Status unbekannt";
  const total = snapshot.services.length;
  const online = snapshot.services.filter((service) => service.status === "online").length;
  elements.overallDetail.textContent = total === 0
    ? "Keine Checks konfiguriert"
    : `${online} / ${total} online`;
}

function render(snapshot) {
  renderOverall(snapshot);
  const services = snapshot.services.filter((service) => CORE_IDS.has(service.id));
  const extras = snapshot.services.filter((service) => !CORE_IDS.has(service.id));
  elements.services.replaceChildren(...services.map(createServiceCard));
  elements.services.setAttribute("aria-busy", "false");
  elements.coreCount.textContent = `${services.length} Systeme`;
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
