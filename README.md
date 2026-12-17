# MaFl Status

Ein schlankes, ausschließlich lesendes Status-Dashboard und ein echtes umbrelOS-Homescreen-Widget für Crafty, Minecraft und Playit. Die Anwendung verwendet FastAPI sowie statisches HTML, CSS und JavaScript – ohne Frontend-Framework, CDN, Docker-Socket oder Arcane-Abhängigkeit zur Laufzeit.

## Funktionen

- **Crafty:** HTTP-Erreichbarkeit der internen WebUI.
- **Playit WebUI:** HTTP-Erreichbarkeit über den veröffentlichten Umbrel-App-Gateway.
- **Minecraft LAN:** echter Java-Edition-Server-List-Ping mit Spielerzahl, Maximalzahl, Version und Latenz.
- **Playit-Tunnel:** separater Server-List-Ping auf die ausdrücklich konfigurierte öffentliche Tunneladresse. Ein erfolgreicher LAN-Ping wird niemals als Tunnelnachweis verwendet.
- **Weitere Ziele:** bis zu acht zusätzliche, fest konfigurierte HTTP-Endpunkte im Dashboard.
- **umbrelOS-Widget:** offizieller `four-stats`-Typ mit genau vier Anzeigewerten.
- **Mobile Oberfläche:** responsive Karten, Gesamtstatus, manuelle Aktualisierung und konfigurierbares Polling.

Alle Netzwerkprüfungen haben kurze Gesamt-Timeouts und Größenlimits. Öffentliche Antworten enthalten keine Ziel-URLs, Zugangsdaten, Cookies, Spielernamen, MOTDs oder Favicons.

## Projektstruktur

| Pfad | Aufgabe |
| --- | --- |
| `app/config.py` | Strikte Umgebungskonfiguration und feste Ziele |
| `app/models.py` | Öffentliche Statusmodelle |
| `app/checks/` | Begrenzte HTTP- und Minecraft-Protokollprüfungen |
| `app/monitor.py` | Parallele Checks, Cache und Statusaggregation |
| `app/widgets.py` | Exakte Umbrel-Widget-Serialisierung |
| `app/main.py` | Read-only-FastAPI-Routen und statische Dateien |
| `static/` | Dependency-free Dashboard |
| `tests/` | Fixtures und Loopback-Simulationsdienste |
| `Dockerfile` | Isolierter Test-Stage und Non-root-Runtime |
| `.github/workflows/` | CI und Multi-Arch-GHCR-Release |

## Statusbedeutung

| Status | Bedeutung |
| --- | --- |
| `online` | Der jeweilige direkte Check war erfolgreich. |
| `offline` | Verbindung, Timeout, Protokoll oder HTTP-Status war nicht erfolgreich. |
| `degraded` | Mindestens ein konfigurierter Dienst ist offline oder eingeschränkt, aber nicht alle. |
| `unknown` | Kein Ziel konfiguriert; aktuell insbesondere ein nicht gesetzter öffentlicher Tunnel. |

HTTP `2xx`, `3xx`, `401` und `403` belegen die Erreichbarkeit des HTTP-Dienstes. Redirects werden **nicht** verfolgt. Der Playit-HTTP-Check prüft weder den Agent-Login noch die Tunnelverbindung; dafür existiert der unabhängige Tunnel-Ping.

## Konfiguration

Die Ziele stammen ausschließlich aus der Umgebung beim Anwendungsstart. API- und Widget-Requests können keine Ziele auswählen oder verändern. `.env.example` enthält nur nicht-sensitive Beispielwerte; reale Tunneladressen und lokale Einstellungen gehören in `.env` oder die späteren Umbrel-App-Einstellungen und niemals in Git.

| Variable | Standard | Regeln / Bedeutung |
| --- | --- | --- |
| `CRAFTY_URL` | `https://crafty_server_1:8443` | HTTP(S), Host/Port, kein Pfad oder Credentials |
| `PLAYIT_URL` | `http://host.docker.internal:18888` | Gateway-Route der Playit-WebUI |
| `MINECRAFT_HOST` | `crafty_server_1` | Minecraft-Java-Host im gemeinsamen Umbrel-Netz |
| `MINECRAFT_PORT` | `25565` | TCP-Port `1–65535` |
| `PLAYIT_TUNNEL_HOST` | leer | Öffentlicher Tunnel-Host; leer bedeutet `unknown` |
| `PLAYIT_TUNNEL_PORT` | `25565` | Öffentlicher Tunnel-TCP-Port |
| `EXTRA_HTTP_TARGETS` | leer | Bis zu acht Ziele, Format siehe unten |
| `HTTP_TIMEOUT_SECONDS` | `3` | Gesamt-Timeout `0,1–30 s` |
| `PROTOCOL_TIMEOUT_SECONDS` | `4` | Gesamt-Timeout `0,1–30 s` |
| `CACHE_SECONDS` | `10` | Cache `0–300 s`; `0` deaktiviert ihn |
| `WIDGET_REFRESH_SECONDS` | `30` | Widget- und Dashboard-Polling `5–3600 s` |
| `VERIFY_TLS` | `false` | Strikte Boolean-Werte; `true` für vertrauenswürdige Zertifikate |
| `HTTP_MAX_BYTES` | `65536` | Rohdatenlimit `1024–1048576` Bytes |
| `PROTOCOL_MAX_BYTES` | `1048576` | Paketlimit `1024–2097152` Bytes |

`VERIFY_TLS=false` ist für Craftys übliches selbstsigniertes internes Zertifikat vorgesehen. Für andere HTTPS-Ziele sollte ein vertrauenswürdiges Zertifikat verwendet und die Prüfung aktiviert werden.

### Weitere HTTP-Ziele

Kommagetrennte Einträge in der Form `id=Anzeigename|http://host:port`:

```dotenv
EXTRA_HTTP_TARGETS=nas=Speicher|http://nas_server_1:5000,router=Router|https://192.168.1.1
```

IDs bestehen aus bis zu 32 kleinen ASCII-Buchstaben, Ziffern und Bindestrichen, müssen eindeutig sein und dürfen die Kern-IDs nicht ersetzen. Namen sind auf 64 druckbare Zeichen begrenzt. URLs dürfen keine Pfade, Queries, Fragmente oder Zugangsdaten enthalten. Zusätzliche Ziele beeinflussen Dashboard und Gesamtstatus, nicht die vier Kernfelder des Umbrel-Widgets.

### Netzwerkvoraussetzungen

Die Standard-DNS-Namen setzen das gemeinsame Umbrel-App-Netz voraus. Die vorhandene Playit-App bindet ihre ungeschützte WebUI an Host-Loopback und veröffentlicht den authentifizierten Umbrel-Gateway auf Port `18888`. Deshalb wird dieser Gateway geprüft, nicht direkt der Loopback-Dienst.

Linux-Container benötigen für den Host-Gateway-Namen eine explizite Zuordnung:

```yaml
extra_hosts:
  - "host.docker.internal:host-gateway"
```

`compose.dev.yml` enthält diese Zuordnung bereits. Die spätere Store-Compose muss sie ebenfalls enthalten. Host-Netzwerk, Docker-Socket-Mounts und produktive Daten-Mounts sind nicht erforderlich.

## Lokale Entwicklung und Tests

Vorausgesetzt werden Python 3.13, pip und optional Node.js für die JavaScript-Syntaxprüfung. Die Tests verwenden ausschließlich synthetische Fixtures und Loopback-Dienste; sie benötigen weder Crafty noch Playit oder produktive Daten.

```bash
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes -r requirements-dev.txt
python -m compileall -q app tests
python -m pytest
node --check static/app.js
```

Der Docker-Test-Stage führt die Python-Tests isoliert aus, ohne Pakete in die Host-Laufzeit zu installieren:

```bash
docker build --target test -t mafl-status:test .
```

Die Lockfiles enthalten transitive Versionen und Paket-Hashes. Nach einer bewussten Aktualisierung der `.in`-Dateien werden sie mit `uv` reproduzierbar neu erzeugt:

```bash
uv pip compile requirements.in --generate-hashes --no-annotate --universal --python-version 3.13 -o requirements.txt
uv pip compile requirements-dev.in --generate-hashes --no-annotate --universal --python-version 3.13 -o requirements-dev.txt
```

## Container und lokaler Start

```bash
docker build -t mafl-status:local .
docker compose -f compose.dev.yml up --build
```

Das Dashboard ist dann lokal unter `http://127.0.0.1:8000` erreichbar. Ohne passende Testziele melden die Checks erwartungsgemäß `offline` beziehungsweise `unknown`; dies ist kein Nachweis einer Umbrel-Integration. Der Runtime-Container läuft als UID/GID `10001`, ohne Linux-Capabilities, mit schreibgeschütztem Root-Dateisystem und kleinem `tmpfs` in der Entwicklungs-Compose.

Nur das Prozess-Startkommando für eine bereits eingerichtete lokale Python-Umgebung:

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## HTTP-Schnittstellen

| Endpunkt | Verhalten |
| --- | --- |
| `GET /api/health` | Kleiner Prozess-Healthcheck; löst keine Ziel-Checks aus. |
| `GET /api/status` | Vollständiger Status-Snapshot für das Dashboard. |
| `GET /widgets/status` | Eng begrenztes `four-stats`-JSON für `umbreld`. |
| `GET /` | Statisches Dashboard. |

Nur `GET` und `HEAD` sind erlaubt. Query-Parameter auf JSON-Endpunkten werden abgelehnt. OpenAPI-/Docs-Oberflächen sind deaktiviert. Die Anwendung besitzt keine Steuerungs-, Upload- oder Mutation-Endpunkte.

## Umbrel-Homescreen-Widget

Der Vertrag wurde gegen die offiziellen umbrelOS-2.1-Quellen und die offizielle App-Paketierungsanleitung geprüft. `umbreld` ruft den Compose-Service direkt ab, nicht über den Browser und nicht über `app_proxy`. Deshalb benötigt der interne Widget-Endpunkt keine Browser-Session und keine `PROXY_AUTH_WHITELIST`-Ausnahme. Er liefert ausschließlich nicht-sensitive Daten.

Live-Antwort von `/widgets/status`:

```json
{
  "type": "four-stats",
  "refresh": "30s",
  "link": "",
  "items": [
    {"title": "Crafty", "text": "Online", "subtext": "WebUI"},
    {"title": "Minecraft", "text": "3/20", "subtext": "Spieler online"},
    {"title": "Playit", "text": "Online", "subtext": "WebUI"},
    {"title": "Tunnel", "text": "Online", "subtext": "End-to-End"}
  ]
}
```

Quellen:

- [Offizielle Widget-Regeln](https://github.com/getumbrel/umbrel-apps/blob/master/.agents/skills/umbrel-package-app/SKILL.md#widgets)
- [umbreld `getWidgetData()`](https://github.com/getumbrel/umbrel/blob/4ce7ac3076ef35852a868f8c2cf065e6ddcebff8/packages/umbreld/source/modules/apps/app.ts#L2808-L2843)
- [Offizielle Widget-Typdefinitionen](https://github.com/getumbrel/umbrel/blob/4ce7ac3076ef35852a868f8c2cf065e6ddcebff8/packages/ui/src/modules/widgets/shared/constants.ts#L5-L152)
- [Offizielles Mempool-Manifest](https://github.com/getumbrel/umbrel-apps/blob/master/mempool/umbrel-app.yml)

## CI und GHCR-Veröffentlichung

`CI` installiert die Hash-Lockfiles, kompiliert Python, führt alle isolierten Tests aus und prüft die JavaScript-Syntax. Der Release-Workflow ruft diese CI zuerst auf und baut anschließend mit Buildx für:

- `linux/amd64`
- `linux/arm64`

Das Ziel ist `ghcr.io/enigmaengien/mafl-status`. Pushes auf `main` erzeugen `latest` und einen SHA-Tag. Tags der Form `v1.2.3` erzeugen zusätzlich die Semver-Tags `1.2.3`, `1.2` und `1`. Provenance und SBOM werden vom Build erzeugt. Der Workflow verwendet ausschließlich den automatischen `GITHUB_TOKEN`; weitere Registry-Secrets sind nicht erforderlich.

```bash
git tag v1.0.0
git push origin v1.0.0
```

Ein Release ist erst nach erfolgreichem Abschluss des tatsächlich ausgeführten GitHub-Workflows veröffentlicht.

## Spätere Integration in MaFls-store

Das separate Repository `MaFls-store` enthält ausschließlich das Umbrel-Paket `mafl-status`: Manifest, Compose und Icon. Anwendungscode, Tests und Docker-Builds gehören nicht dorthin.

Widget-Auszug für das spätere Manifest:

```yaml
widgets:
  - id: status
    type: four-stats
    refresh: '30s'
    endpoint: 'server:8000/widgets/status'
    link: ''
    example:
      type: four-stats
      link: ''
      items:
        - {title: 'Crafty', text: 'Online', subtext: 'WebUI'}
        - {title: 'Minecraft', text: '3/20', subtext: 'Spieler online'}
        - {title: 'Playit', text: 'Online', subtext: 'WebUI'}
        - {title: 'Tunnel', text: 'Online', subtext: 'End-to-End'}
```

Der Endpoint enthält absichtlich **kein** `http://`; `server` ist der Compose-Service-Name. Der FastAPI-Prozess lauscht intern auf `0.0.0.0:8000`. Der App-Proxy zeigt auf `APP_PORT=8000`; die standardmäßig aktive Umbrel-Anmeldung bleibt unverändert. Ein öffentlicher `ports:`-Eintrag ist für Dashboard oder Widget nicht erforderlich.

Vor der Store-Integration müssen das GHCR-Multi-Arch-Image, die Host-Gateway-Konfiguration, ein kollisionsfreier App-Port und eine tatsächliche Installation auf umbrelOS separat verifiziert werden. Das Store-Repository wird nur nach ausdrücklichem Auftrag geändert.

## Sicherheitsgrenzen

- Keine Start-, Stopp-, Restart-, Update-, Lösch- oder Schreiboperationen gegen Crafty, Playit, Umbrel, Arcane oder Docker durch MaFl Status.
- Keine Admin-Passwörter, Playit-Agent-Secrets, Tokens oder Session-Cookies in Konfiguration, Logs, Tests oder Antworten.
- Keine Request-gesteuerten Ziele und keine Redirect-Verfolgung.
- Der Widget-Endpunkt ist bewusst klein und nicht sensitiv; das gemeinsame Docker-Netz gilt nicht als Vertrauensgrenze.
- Die Umbrel-Anmeldung für das Dashboard bleibt aktiviert. Der App-Port ersetzt keine Authentifizierung und soll nicht öffentlich freigegeben werden.
