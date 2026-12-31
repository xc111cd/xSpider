> [🇬🇧 English](MANUAL.md) | **🇩🇪 Deutsch** · [← Zurück zur README](../README.de.md)

# xSpider – Vollständiges Handbuch

Dieses Handbuch beschreibt Aufbau, Konfiguration, alle Kommandozeilen-Optionen, Suchmodi, Proxy-Dateiformate, Ausgabeformate und Fehlerbehebung von `spider.py`.

---

## Inhaltsverzeichnis

1. [Systemanforderungen & Installation](#1-systemanforderungen--installation)
2. [Architektur & Funktionsweise](#2-architektur--funktionsweise)
3. [Eingabemodi & vollständige CLI-Referenz](#3-eingabemodi--vollständige-cli-referenz)
4. [Such-Engine: Text, HTML-Tags & Regex](#4-such-engine-text-html-tags--regex)
5. [Proxy-Management & Dateiformate](#5-proxy-management--dateiformate)
6. [Interne Konfiguration im Code](#6-interne-konfiguration-im-code)
7. [Terminal-UI & Log-Legende](#7-terminal-ui--log-legende)
8. [Ausgabeformate (TXT, CSV, JSON)](#8-ausgabeformate-txt-csv-json)
9. [Praxis-Rezepte](#9-praxis-rezepte)
10. [Troubleshooting](#10-troubleshooting)

---

## 1. Systemanforderungen & Installation

* **Python:** 3.8 oder neuer
* **Terminal:** Linux/macOS (`zsh`, `bash`) oder Windows Terminal mit ANSI-Unterstützung
* **Farben:** TrueColor (`COLORTERM=truecolor` oder `24bit`) wird automatisch erkannt; andernfalls greift ein kontrastreicher 256-Farben-Fallback.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Rolle der Abhängigkeiten
* **`requests[socks]`**: HTTP-Client inkl. `PySocks` für `socks5h://` und `socks4a://` (DNS-Auflösung läuft über den Proxy, nicht lokal).
* **`beautifulsoup4`**: DOM-Analyse für Link-Extraktion, Seitentitel und Textbereinigung.
* **`lxml`**: Schneller C-basierter HTML-Parser. Ist `lxml` nicht installiert, fällt `spider.py` automatisch und ohne Fehler auf Pythons `html.parser` zurück.

---

## 2. Architektur & Funktionsweise

### 2.1 Paralleler Start (`[START-RACE]`)
Bei klassischen Web-Spidern hängt der gesamte Crawl, wenn der erste Proxy für die Start-URL tot ist. `spider.py` legt die Start-URL beim Start parallel auf `min(workers, anzahl_proxies)` Worker. Jeder Worker zieht garantiert einen **anderen** Proxy. Solange noch keine Seite erfolgreich abgerufen wurde (`visited == 0`), testet der Spider notfalls **alle** Proxies im Pool, bis der Einstieg gelingt.

### 2.2 `ProxyManager`: Latenz-Scoring, In-Flight & Cooldown
Jeder Proxy besitzt einen eigenen Zustand:
1. **Gesunde Proxies zuerst (Latenz-Score):** Bei jedem Erfolg wird ein exponentiell gleitender Durchschnitt der Antwortzeit berechnet ($\text{EMA}_{neu} = 0{,}35 \cdot t_{aktuell} + 0{,}65 \cdot \text{EMA}_{alt}$). Die Sortierung kombiniert Latenz und aktuelle Auslastung:
   $$\text{Score} = \text{EMA}_{ms} + (\text{in\_flight} \times 400\,\text{ms})$$
   Dadurch tragen schnelle Proxies die Hauptlast, ohne dass alle Worker gleichzeitig denselben Proxy überlasten.
2. **Ungetestete Proxies:** Werden zufällig herangezogen, sobald kein freier gesunder Proxy für die jeweilige URL verfügbar ist.
3. **Cooldown bei Fehlern:**
   * **Soft-Fehler** (`HTTP 403`, `429`, `5xx`): Cooldown startet bei `10 s` und verdoppelt sich bei Folgefehlern bis max. `180 s`.
   * **Hard-Fehler** (Timeout, ProxyError, SSL, Verbindungsabbruch): Cooldown startet bei `25 s` bis max. `180 s`.
   * **Dauerhafte Seitenfehler** (`HTTP 400, 404, 405, 410, 451`): Der Proxy wird als **funktionierend** gewertet und die URL ohne unnötige Retries abgeschlossen.
4. **Kein doppelter Proxy pro URL:** Pro URL wird gespeichert, welche Proxies bereits versucht wurden (`url_tried_proxies`). Sobald die URL erfolgreich oder endgültig gescheitert ist, wird dieser Eintrag zur RAM-Schonung sofort gelöscht.

### 2.3 Automatischer Hintergrund-Re-Check
Alle `--recheck-interval` Sekunden (Standard: `60 s`) startet ein Daemon-Thread im Hintergrund:
* Liest die Proxy-Datei erneut ein (neu hinzugefügte Zeilen werden live in den Pool aufgenommen).
* Prüft alle aktuell inaktiven bzw. ausgefallenen Proxies parallel mit `--recheck-workers` Threads (Standard: `10`) gegen die Start-URL (`stream=True`, prüft nur Status `200`).
* Reaktivierte Proxies stehen sofort mit frisch gemessener Latenz wieder allen Spider-Workern zur Verfügung.
* Beim Beenden (`Ctrl+C`, Zeitlimit oder URL-Limit) blockieren die Daemon-Threads das Programmende nicht.

### 2.4 URL-Normalisierung & Crawl-Hygiene
Vor dem Einreihen in die Queue bereinigt `normalize_url()` jeden Link:
* Bleibt strikt innerhalb der Zieldomain (`www.` wird normalisiert, Subdomains anderer Ziele und externe Redirects werden übersprungen).
* Entfernt `#`-Anker, Standard-Ports (`:80`/`:443`) und Trailing-Slashes (`/seite/` → `/seite`).
* Entfernt Tracking-Parameter (`utm_*`, `fbclid`, `gclid`, `mc_cid`, `ref` usw.) und sortiert verbleibende Query-Parameter.
* Überspringt Binär- und Asset-Dateien (`.jpg`, `.png`, `.pdf`, `.zip`, `.css`, `.js`, `.mp4` usw.).

---

## 3. Eingabemodi & vollständige CLI-Referenz

### Interaktiver Modus
Ohne `-u` oder `-k` fragt `spider.py` fehlende Werte direkt im Terminal ab:
1. **Start-URL:** Leere Eingabe (`Enter`) nutzt `DEFAULT_START_URL`. Eingaben ohne Schema (z. B. `example.org`) erhalten automatisch `https://`.
2. **Suchwort(e):** Kommagetrennt (z. B. `preis, angebot`), HTML-Tags (z. B. `<iframe, <form`) oder leer lassen (reiner Crawl + Proxy-Test).

### Alle CLI-Argumente (`python spider.py --help`)

| Kurz | Lang | Typ | Standard | Beschreibung |
| :--- | :--- | :--- | :--- | :--- |
| `-u` | `--url` | `str` | Interaktiv | Start-URL für den Crawl. |
| `-k` | `--keyword` | `str` | Interaktiv | Suchbegriff(e), kommagetrennt (ODER-Suche, Case-insensitive). `-k ""` crawlt ohne Suche. |
| – | `--regex` | Flag | `False` | Behandelt `-k` als Python-Regex (`re.IGNORECASE`). |
| – | `--scope` | Choice | `auto` | Suchbereich: `auto`, `text`, `html`, `both`. |
| – | `--html` | Flag | `False` | Kurzform für `--scope html` (überschreibt `--scope`). |
| `-p` | `--proxies` | `str` | `proxies.txt` | Pfad zur Eingabedatei mit Proxies. |
| – | `--good-proxies` | `str` | `gute_proxies.txt` | Ausgabedatei für alle Proxies mit `ok > 0`, sortiert nach Latenz. |
| – | `--recheck-interval` | `int` | `60` | Sekunden zwischen Hintergrund-Proxy-Checks (`0` deaktiviert den Re-Check). |
| – | `--recheck-workers` | `int` | `10` | Anzahl paralleler Prüf-Threads beim Re-Check. |
| `-w` | `--workers` | `int` | `5` | Anzahl paralleler Spider-Worker (min. `1`). |
| `-t` | `--time` | `int` | `60` | Maximale Gesamtlaufzeit in Sekunden (min. `5`). |
| `-m` | `--max-urls` | `int` | `100` | Maximale Anzahl erfolgreich besuchter Seiten (min. `1`). |
| `-r` | `--retries` | `int` | `3` | Maximale Proxy-Wechsel pro normaler URL (`3` = bis zu 4 Proxies). |
| `-o` | `--output` | `str` | `gefundene_urls` | Basis-Dateiname für Exporte (ohne Endung). |
| – | `--format` | Choice | `all` | Exportformat: `all` (`.txt`, `.csv`, `.json`), `txt`, `csv`, `json`. |
| – | `--no-jitter` | Flag | `False` | Schaltet den Zufalls-Jitter (`0.1–0.4 s`) zwischen Requests ab. |

---

## 4. Such-Engine: Text, HTML-Tags & Regex

### Suchbereiche (`--scope` / `--html`)
* **`auto` (Standard):**
  * Enthält `-k` ein `<` oder `>`, durchsucht der Spider automatisch den **rohen HTML-Quellcode** (`html`).
  * Andernfalls entfernt er `<script>`, `<style>`, `<noscript>`, `<template>` und `<svg>` und durchsucht nur den **sichtbaren Text** (`text`).
* **`text`:** Nur sichtbarer Text – verhindert Fehlalarme durch CSS-Klassen, JSON-LD oder JavaScript.
* **`html` (oder `--html`):** Kompletter HTML-Quellcode – ideal für Tags (`<form`, `<iframe`), Attribute (`data-token`), CMS-Spuren (`wp-content`) oder Kommentare (`<!--`).
* **`both`:** Durchsucht sichtbaren Text **und** HTML-Quellcode. Im Export zeigt das Feld `found_in`, ob der Fund in `text`, `html` oder `text+html` lag.

### Hinweise zum Quoting in `zsh` / `bash`
Zeichen wie `<`, `>`, `*`, `?` oder `|` haben in der Shell eine Sonderfunktion. Setze Suchbegriffe mit solchen Zeichen immer in **einfache Anführungszeichen (`'...'`)**:

```bash
# HTML-Tags (mit einfachen Anführungszeichen sicher in zsh)
python spider.py -u [https://example.com](https://example.com) -k '<iframe, <form'

# Regex für Passwort-Felder
python spider.py -u [https://example.com](https://example.com) --html --regex -k '<input[^>]+type=["'\'']password["'\'']'

# Regex für E-Mail-Adressen im sichtbaren Text
python spider.py -u [https://example.com](https://example.com) --scope text --regex -k '[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}'
```

---

## 5. Proxy-Management & Dateiformate

### Unterstützte Formate in der Proxy-Datei (`-p`)
Leerzeilen sowie `#`-Kommentare (am Zeilenanfang oder hinter einem Eintrag) werden ignoriert, Duplikate automatisch entfernt. `socks5` wird intern auf `socks5h` und `socks4` auf `socks4a` umgeschaltet.

```text
# 1. Proxychains-Format (ohne oder mit Authentifizierung)
socks5 203.0.113.10 1080
socks5 198.51.100.20 10808 user passwort
http 192.0.2.30 8080

# 2. Direktes URL-Format
socks5h://203.0.113.11:1080
[http://user:pass@192.0.2.31:8080](http://user:pass@192.0.2.31:8080)

# 3. Kurzformat (wird automatisch als socks5h:// gelesen)
203.0.113.12:1080
```

### Live-Nachladen während des Laufs
Wenn du während eines laufenden Crawls neue Proxies an deine Proxy-Datei anhängst und speicherst, liest der Hintergrund-Re-Checker sie beim nächsten Intervall automatisch ein und prüft sie sofort mit.

### Weiterverwendung von `gute_proxies.txt`
Am Ende jedes Laufs werden alle erfolgreichen Proxies sortiert nach Antwortzeit gespeichert:
```text
socks5 203.0.113.10 1080  # 284ms ok=12 fail=0
socks5 198.51.100.7 10808  # 612ms ok=5 fail=1
```
Diese Datei ist 100 % kompatibel zum Loader und kann direkt beim nächsten Aufruf mit `-p gute_proxies.txt` übergeben werden.

---

## 6. Interne Konfiguration im Code

Parameter für das Low-Level-Netzwerkverhalten liegen direkt im `config`-Dictionary in `main()` bzw. als Konstanten am Kopf von `spider.py`:

| Schlüssel / Konstante | Standard | Wirkung |
| :--- | :--- | :--- |
| `DEFAULT_START_URL` | `https://example.com/` | Fallback bei leerer URL-Eingabe. |
| `connect_timeout` | `5.0` s | Max. Zeit für Proxy-Verbindung + TLS-Handshake. |
| `read_timeout` | `8.0` s | Max. Pause zwischen zwei Daten-Chunks. |
| `max_request_seconds` | `15.0` s | Hartes Gesamtlimit pro Request (stoppt tröpfelnde Proxies). |
| `max_body_bytes` | `2 * 1024 * 1024` | Max. 2 MB Download pro Seite (schützt RAM). |
| `max_seen_urls` | `max(2000, max_urls * 20)` | Obergrenze der Link-Queue. |
| `jitter_min` / `jitter_max` | `0.1` s / `0.4` s | Zufällige Pause nach erfolgreichem Request pro Worker. |
| `BROWSER_PROFILES` | 7 Profile | Header-Sets (Chrome, Firefox, Edge, Safari), deterministisch per Proxy-Hash gebunden. |
| `SKIP_EXTENSIONS` | Bilder, PDFs, Media, Assets | Dateiendungen, die nicht gecrawlt werden. |
| `TRACKING_PARAMS` | `utm_*`, `fbclid`, `gclid`, … | Query-Parameter, die beim Normalisieren entfernt werden. |

---

## 7. Terminal-UI & Log-Legende

### Zweizeiliger Statusbalken
* **Zeile 1:** `Besucht` (`visited/max_urls`), Laufzeit (`s/max_seconds`), `OK`, `TREFFER`, `ERR`, aktive `Proxies` (`OK/Gesamt`), optional `[CHK]` während eines laufenden Hintergrund-Re-Checks, sowie letzter Fehlertyp.
* **Zeile 2:** Die letzten 5 verwendeten Proxy-IPs (neueste links) mit Live-Symbol:
  * `…` – Request läuft gerade
  * `✓` – Request erfolgreich
  * `✗` – Request fehlgeschlagen / Timeout / abgebrochen

### Log-Tags
| Tag | Bedeutung |
| :--- | :--- |
| `[PROBE]` | Worker startet Abruf einer URL über den angezeigten Proxy. |
| `[PROBE] [START-RACE]` | Paralleler Start-Wettlauf mehrerer Proxies gegen die Start-URL. |
| `[TREFFER xN \| scope]` | Suchmuster `N`-mal gefunden inkl. Fundort (`text`, `html`, `text+html`) und Snippet. |
| `[OK]` | Seite erfolgreich geladen, Anzahl neuer Links und gemessene Latenz in ms. |
| `[REDIRECT]` | Weiterleitung auf fremde Domain erkannt und übersprungen. |
| `[RETRY]` | Temporärer Fehler → automatischer Wechsel auf einen noch ungetesteten Proxy. |
| `[FAIL]` | URL dauerhaft gescheitert (`HTTP 404` o. ä. oder Retry-/Proxy-Limit erreicht). |
| `[PROXY-CHECK]` | Statusmeldung des periodischen Hintergrund-Re-Checkers. |

---

## 8. Ausgabeformate (TXT, CSV, JSON)

Bei `--format all` (Standard) und `-o gefundene_urls` entstehen drei Dateien:

1. **`gefundene_urls.txt`** *(live geschrieben)*: Eine Treffer-URL pro Zeile.
2. **`gefundene_urls.csv`** *(live geschrieben, UTF-8 mit BOM für Excel)*:
   Spalten: `url`, `title`, `found_in`, `matches_count`, `matched_terms`, `snippet`, `proxy_ip`, `latency_ms`, `timestamp`
3. **`gefundene_urls.json`** *(am Laufende geschrieben)*:

```json
[
  {
    "url": "[https://example.com/contact](https://example.com/contact)",
    "final_url": "[https://example.com/contact](https://example.com/contact)",
    "title": "Kontakt – Example",
    "found_in": "html",
    "matches_count": 2,
    "matched_terms": ["<form"],
    "snippet": "…<div class=\"box\"><form action=\"/send\" method=\"post\">…",
    "proxy_ip": "203.0.113.10",
    "latency_ms": 342,
    "timestamp": "2026-12-31T20:45:12"
  }
]
```

---

## 9. Praxis-Rezepte

```bash
# 1. Langer Crawl (10 Minuten) mit automatischem Proxy-Re-Check jede Minute
python spider.py -u [https://example.com](https://example.com) -k "suchwort" -w 8 -t 600 -m 1000 --recheck-interval 60

# 2. Proxy-Liste einmalig gegen ein Ziel vorfiltern (ohne Suchwort)
python spider.py -u [https://example.com](https://example.com) -k "" -w 10 -t 45 -m 15 --good-proxies schnelle_proxies.txt

# 3. High-Speed-Lauf mit vorgefilterten Proxies und reinem CSV-Export
python spider.py -p schnelle_proxies.txt -u [https://example.com](https://example.com) -k "wort1, wort2" -w 12 -t 300 --no-jitter --format csv -o bericht

# 4. Quellcode-Audit nach Skripten, Formularen oder API-Endpunkten
python spider.py -u [https://example.com](https://example.com) --html --regex -k '(/api/v[0-9]|<form|<iframe)' -o audit_report
```

---

## 10. Troubleshooting

| Symptom | Ursache | Lösung |
| :--- | :--- | :--- |
| `Fehler: 'PySocks' ist nicht installiert` | `PySocks` fehlt für SOCKS4/5 | `pip install "requests[socks]"` ausführen |
| `Alle Proxies an der Start-URL gescheitert` | Alle Proxies tot, zu langsam oder Ziel blockt Proxy-IPs (`HTTP 403`) | Log auf Fehlertyp prüfen (`ConnectTimeout` vs. `HTTP 403`); frische Proxies testen oder `connect_timeout` im Code erhöhen |
| Nur 1–2 Proxies bleiben aktiv | Öffentliche Proxies schwanken stark | Längeres `-t` (z. B. `300`) nutzen, damit der 60s-Re-Check greift, oder `--recheck-interval 30` setzen |
| Statuszeile bricht unsauber um | Sehr schmales Terminalfenster beim Resizing | Terminal kurz breiter ziehen; Zeilenbreite wird bei jedem Refresh automatisch angepasst |
| `zsh: no matches found` bei Regex/Tags | Shell interpretiert `<`, `>`, `*` oder `?` | Suchbegriff in einfache Anführungszeichen setzen: `-k '<form'` |

---
ENDE
