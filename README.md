# MaFl Status

Ein schlankes Status-Dashboard und echte umbrelOS-Homescreen-Widgets für Crafty, Minecraft und Playit. Die Anwendung verwendet FastAPI sowie statisches HTML, CSS und JavaScript – ohne Frontend-Framework, CDN, Docker-Socket oder Arcane-Abhängigkeit zur Laufzeit. Externe Dienste werden ausschließlich gelesen; nur MaFl Status' eigene Verbindungseinstellungen können über einen geschützten Bereich gespeichert werden.

## Funktionen

- **Crafty:** HTTP-Erreichbarkeit der internen WebUI.
- **Playit WebUI:** HTTP-Erreichbarkeit über den veröffentlichten Umbrel-App-Gateway.
- **Minecraft LAN:** echter Java-Edition-Server-List-Ping mit Spielerzahl, Maximalzahl, Version und Latenz.
- **Playit-Tunnel:** separater Server-List-Ping auf die ausdrücklich konfigurierte öffentliche Tunneladresse. Ein erfolgreicher LAN-Ping wird niemals als Tunnelnachweis verwendet.
- **Weitere Ziele:** bis zu acht zusätzliche, fest konfigurierte HTTP-Endpunkte im Dashboard.
- **umbrelOS-Widgets:** kombiniertes `four-stats`-Widget, Crafty-Metriken als `four-stats` und Playit-Status als `three-stats`.
- **Crafty-Metriken:** laufende und insgesamt zugängliche Server, Spielerzahl sowie CPU- und RAM-Nutzung des Crafty-Hosts über die offizielle Read-only-API.
- **Playit-Status:** getrennte Anzeige für Crafty, Agent-Verbindung und öffentlichen Tunnel. Ohne sicheren Agent-Status bleibt die Agent-Verbindung ausdrücklich `Unbekannt`.
- **Einstellungen:** geschützter Bereich für alle Verbindungspunkte, zusätzliche Ziele, Timeouts und Abrufintervalle.
- **Mobile Oberfläche:** responsive Karten, Gesamtstatus, manuelle Aktualisierung und konfigurierbares Polling.

Alle Netzwerkprüfungen haben kurze Gesamt-Timeouts und Größenlimits. Öffentliche Antworten enthalten keine Ziel-URLs, Zugangsdaten, Cookies, Spielernamen, MOTDs oder Favicons.

## Projektstruktur

| Pfad | Aufgabe |
| --- | --- |
| `app/config.py` | Strikte Umgebungskonfiguration und feste Ziele |
| `app/settings_store.py` | Authentifizierte MaFl-only-Persistenz und Secret-Redaction |
| `app/models.py` | Öffentliche Statusmodelle |
| `app/checks/` | Begrenzte HTTP-, Crafty-API- und Minecraft-Protokollprüfungen |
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
| `unknown` | Kein Ziel konfiguriert; insbesondere null konfigurierte öffentliche Tunnel. |

HTTP `2xx`, `3xx`, `401` und `403` belegen die Erreichbarkeit des HTTP-Dienstes. Redirects werden **nicht** verfolgt. Der Playit-HTTP-Check prüft weder den Agent-Login noch die Tunnelverbindung; dafür existiert der unabhängige Tunnel-Ping.

## Konfiguration

Standardziele stammen aus der Umgebung beim Anwendungsstart. Der geschützte Bereich **Einstellungen** erlaubt zusätzlich, MaFl Status' eigene Verbindungen in `/data/settings.json` zu speichern. Diese gespeicherten Werte haben Vorrang vor den Umgebungsdefaults und werden beim Speichern sofort aktiv. Status- und Widget-Requests können keine Ziele auswählen oder verändern.

Für `GET` und `POST /api/settings` ist der Header `X-MaFl-Settings-Key` mit einem einzigartigen `MAFL_SETTINGS_KEY` von mindestens 32 Zeichen erforderlich. Ohne sicheren Schlüssel bleibt die Einstellungs-API deaktiviert. Der Schlüssel wird nicht im Browser gespeichert und nach dem Speichern aus dem Formular entfernt. Die Einstellungen können nur MaFl Status' eigene Datei verändern, niemals Crafty-, Playit-, Umbrel- oder Docker-Ressourcen.

### Öffentliche Playit-Tunnel

`POST /api/settings` akzeptiert `playit_tunnels` als geordnetes JSON-Array mit 0 bis 16 Einträgen der Form `{"host": "…", "port": 25565}`. Ein leeres Array löscht alle Tunnel. Hosts werden wie in der Umgebung normalisiert (Kleinbuchstaben, abschließende Punkte entfernt); Duplikate nach Normalisierung, unbekannte Felder und mehr als 16 Einträge werden abgelehnt. Alte Payloads mit nur `playit_tunnel_host` und `playit_tunnel_port` werden weiterhin akzeptiert und in null oder einen Tunnel umgewandelt; ist `playit_tunnels` vorhanden, ist es maßgeblich. `GET` behält die Legacy-Felder als Spiegel des ersten Tunnels für ältere Clients bei; die neue Oberfläche verwendet ausschließlich das Array.

Gespeicherte Dateien der Version 1 bleiben lesbar und werden nur im Speicher migriert; ein Neustart schreibt sie nicht um. Erst der nächste Benutzer-Speichervorgang persistiert Version 2 mit kanonischem `PLAYIT_TUNNELS`-JSON. Nicht verwandte Einstellungen, Crafty-Token-Verhalten, `0600`-Berechtigungen, atomarer Ersatz, Symlink-Schutz, Strukturvalidierung und Größenlimits bleiben unverändert.

`.env.example` enthält nur nicht-sensitive Beispielwerte; reale Tunneladressen, Tokens und Schlüssel gehören in `.env`, die geschützte Einstellungsseite oder die späteren Umbrel-App-Einstellungen und niemals in Git.

| Variable | Standard | Regeln / Bedeutung |
| --- | --- | --- |
| `CRAFTY_URL` | `https://crafty_server_1:8443` | HTTP(S), Host/Port, kein Pfad oder Credentials |
| `CRAFTY_API_TOKEN` | leer | Optionales Crafty-User-API-Token für Metriken; wird nie zurückgegeben |
| `PLAYIT_URL` | `http://host.docker.internal:18888` | Gateway-Route der Playit-WebUI |
| `MINECRAFT_HOST` | `crafty_server_1` | Minecraft-Java-Host im gemeinsamen Umbrel-Netz |
| `MINECRAFT_PORT` | `25565` | TCP-Port `1–65535` |
| `PLAYIT_TUNNELS` | `[]` | Kanonische Tunnel-Liste als JSON-Array `[{'host':'…','port':25565}]`; maximal 16 Einträge, 16 KiB, nur `host` und `port` |
| `PLAYIT_TUNNEL_HOST` | leer | Veraltet: einzelner Tunnel-Host; wird nur gelesen, wenn `PLAYIT_TUNNELS` fehlt oder leer ist |
| `PLAYIT_TUNNEL_PORT` | `25565` | Veraltet: TCP-Port des einzelnen Legacy-Tunnels |
| `EXTRA_HTTP_TARGETS` | leer | Bis zu acht Ziele, Format siehe unten |
| `HTTP_TIMEOUT_SECONDS` | `3` | Gesamt-Timeout `0,1–30 s` |
| `PROTOCOL_TIMEOUT_SECONDS` | `4` | Gesamt-Timeout `0,1–30 s` |
| `CACHE_SECONDS` | `10` | Cache `0–300 s`; `0` deaktiviert ihn |
| `WIDGET_REFRESH_SECONDS` | `30` | Widget- und Dashboard-Polling `5–3600 s` |
| `VERIFY_TLS` | `false` | Strikte Boolean-Werte; `true` für vertrauenswürdige Zertifikate |
| `HTTP_MAX_BYTES` | `65536` | Rohdatenlimit `1024–1048576` Bytes |
| `PROTOCOL_MAX_BYTES` | `1048576` | Paketlimit `1024–2097152` Bytes |
| `MAFL_SETTINGS_KEY` | leer | Pflicht für Einstellungs-API; einzigartig, mindestens 32 Zeichen |
| `MAFL_SETTINGS_FILE` | `/data/settings.json` | Eigene, atomar geschriebene Konfigurationsdatei mit Modus `0600` |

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

`compose.dev.yml` enthält diese Zuordnung bereits. Die spätere Store-Compose muss sie ebenfalls enthalten. Host-Netzwerk, Docker-Socket-Mounts und fremde produktive Daten-Mounts sind nicht erforderlich. Für die Einstellungen wird ausschließlich ein eigenes beschreibbares MaFl-Datenvolume auf `/data` benötigt; das restliche Root-Dateisystem bleibt schreibgeschützt.

## Lokale Entwicklung und Tests

Vorausgesetzt werden Python 3.13, pip und optional Node.js für die JavaScript-Syntaxprüfung. Die Tests verwenden ausschließlich synthetische Fixtures und Loopback-Dienste; sie benötigen weder Crafty noch Playit oder produktive Daten.

```bash
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes -r requirements-dev.txt
python -m compileall -q app tests
python -m pytest
node --check static/app.js
node --check static/settings.js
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
| `GET /widgets/status` | Kombiniertes `four-stats`-JSON für `umbreld`. |
| `GET /widgets/crafty` | Crafty-Metriken als `four-stats`. |
| `GET /widgets/playit` | Playit-Status als `three-stats`. |
| `GET /api/settings` | Verbindungspunkte nur mit `X-MaFl-Settings-Key`; Tokens werden nie zurückgegeben. |
| `POST /api/settings` | Speichert ausschließlich MaFl Status' eigene Einstellungen mit demselben Schlüssel. |
| `GET /` | Statisches Dashboard. |

Status und Widgets erlauben nur `GET` und `HEAD`. Ausschließlich `/api/settings` akzeptiert zusätzlich einen authentifizierten `POST` mit JSON. Query-Parameter auf JSON-Endpunkten werden abgelehnt. OpenAPI-/Docs-Oberflächen sind deaktiviert. Die Anwendung besitzt keine Steuerungs-, Upload- oder externen Mutation-Endpunkte.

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
    {"title": "Minecraft", "text": "Online", "subtext": "LAN"},
    {"title": "Playit", "text": "Online", "subtext": "WebUI"},
    {"title": "Tunnels", "text": "Online", "subtext": "End-to-End"}
  ]
}
```

`Crafty`, `Minecraft` und `Playit` spiegeln jeweils den direkten eigenen Check als binären Erreichbarkeitswert. `Tunnels` ist `Online`, sobald mindestens einer der konfigurierten öffentlichen Tunnel antwortet; ohne konfigurierte Tunnel ist es `Offline`. Spielerzahlen erscheinen bewusst nicht in diesem Widget.

Quellen:

- [Offizielle Widget-Regeln](https://github.com/getumbrel/umbrel-apps/blob/master/.agents/skills/umbrel-package-app/SKILL.md#widgets)
- [umbreld `getWidgetData()`](https://github.com/getumbrel/umbrel/blob/4ce7ac3076ef35852a868f8c2cf065e6ddcebff8/packages/umbreld/source/modules/apps/app.ts#L2808-L2843)
- [Offizielle Widget-Typdefinitionen](https://github.com/getumbrel/umbrel/blob/4ce7ac3076ef35852a868f8c2cf065e6ddcebff8/packages/ui/src/modules/widgets/shared/constants.ts#L5-L152)
- [Offizielles Mempool-Manifest](https://github.com/getumbrel/umbrel-apps/blob/master/mempool/umbrel-app.yml)

### Crafty-Metriken und Playit-Status

Das Crafty-Widget unter `/widgets/crafty` verwendet `GET /api/v2/servers`, `GET /api/v2/servers/{id}/stats` und `GET /api/v2/crafty/stats`. Ein spezielles Crafty-Benutzerkonto mit Zugriff nur auf die gewünschten Server genügt; ein Admin-Token ist nicht erforderlich. Server- und Spielerwerte beziehen sich ausschließlich auf die für dieses Konto sichtbaren Server. CPU und RAM sind als Werte des **Crafty-Hosts** gekennzeichnet, nicht als Summe der Minecraft-Prozesse. Spielerlisten, Servernamen, interne Pfade und Konfigurationen werden nicht übernommen. Ohne Token oder bei unvollständigen Werten zeigt das Widget `—` beziehungsweise `Unbekannt`.

Das Playit-Widget unter `/widgets/playit` zeigt drei getrennte Werte: `Crafty` (direkter Crafty-HTTP-Status), `Tunnels` als Verhältnis `<online>/<gesamt>` über alle konfigurierten öffentlichen Tunnelchecks, zum Beispiel `2/3`, und `Playit` (direkter Playit-WebUI-HTTP-Check, nicht Tunnel- oder LAN-Erreichbarkeit). Ohne konfigurierte Tunnel zeigt es `0/0`. Die installierte Playit-WebUI stellt keinen sicheren Agent-Verbindungsstatus bereit; ihr `/config`-Endpunkt wird wegen des enthaltenen Agent-Secrets grundsätzlich nicht abgefragt, und `playit_agent` wird von keinem Widget verwendet. Jeder Tunnel wird als eigener unabhängiger Minecraft-Java-Statuscheck über seine öffentliche Adresse geprüft; aus LAN-, WebUI- oder anderen Tunnelergebnissen wird nie auf einen Tunnel geschlossen.

Für die spätere Store-Integration werden zusätzlich diese Widgets deklariert:

```yaml
  - id: crafty
    type: four-stats
    refresh: '30s'
    endpoint: 'server:8000/widgets/crafty'
    link: ''
    example:
      type: four-stats
      link: ''
      items:
        - {title: 'Server', text: '2/3', subtext: 'läuft'}
        - {title: 'Spieler', text: '5', subtext: 'online'}
        - {title: 'CPU', text: '12.3 %', subtext: 'Host (Crafty)'}
        - {title: 'RAM', text: '56.0 %', subtext: '2.2 GB / 4.0 GB'}
  - id: playit
    type: three-stats
    refresh: '30s'
    endpoint: 'server:8000/widgets/playit'
    link: ''
    example:
      type: three-stats
      link: ''
      items:
        - {icon: 'server', text: 'Online', subtext: 'Crafty'}
        - {icon: 'link', text: 'Unbekannt', subtext: 'Tunnel verbunden'}
        - {icon: 'globe', text: 'Online', subtext: 'Online'}
```

Alle drei Widgets können bei Bedarf gleichzeitig angeboten werden; umbrelOS erlaubt pro Konto bis zu drei aktivierte Widgets.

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
- Nur MaFl Status' eigene Verbindungseinstellungen können nach Authentifizierung in das eigene Datenvolume geschrieben werden.
- Keine Admin-Passwörter, Playit-Agent-Secrets, Tokens oder Session-Cookies in Quellcode, Beispielen, Logs, Tests oder Antworten. Reale Tokens werden ausschließlich serverseitig in der eigenen geschützten Konfiguration verarbeitet.
- Keine Request-gesteuerten Ziele und keine Redirect-Verfolgung.
- Der Widget-Endpunkt ist bewusst klein und nicht sensitiv; das gemeinsame Docker-Netz gilt nicht als Vertrauensgrenze.
- Die Umbrel-Anmeldung für das Dashboard bleibt aktiviert. Der App-Port ersetzt keine Authentifizierung und soll nicht öffentlich freigegeben werden.
