<p align="center">
  <a href="README.md">🇬🇧 English</a> | <strong>🇩🇪 Deutsch</strong>
</p>

# xSpider

Ein robuster, multithreaded Web-Spider in Python mit intelligentem Proxy-Management, Latenz-Scoring, automatischem Hintergrund-Re-Check, HTML-Tag-/Regex-Suche und zweizeiliger Live-Terminal-UI.

![Python](https://img.shields.io/badge/Python-3.8%2B-blue)
![License](https://img.shields.io/badge/License-MIT-green)
![Status](https://img.shields.io/badge/CLI-Interactive%20%26%20Args-0B3D24)

---

## Highlights

* **Multi-Proxy-Engine mit Latenz-Scoring (EMA):** Bevorzugt automatisch die schnellsten funktionierenden Proxies, verteilt parallele Worker intelligent per In-Flight-Gewichtung und schickt defekte Proxies in einen exponentiellen Cooldown.
* **Paralleler Start (`[START-RACE]`):** Alle Worker testen beim Start gleichzeitig unterschiedliche Proxies gegen die Start-URL – kein vorzeitiger Abbruch durch einzelne tote Proxies.
* **Automatischer Proxy-Re-Check:** Prüft im laufenden Betrieb alle 60 Sekunden im Hintergrund, ob zuvor ausgefallene Proxies wieder erreichbar sind, und lädt neu ergänzte Einträge aus der Proxy-Datei live nach.
* **Flexible Suche (Text, HTML-Tags `<>` & Regex):** Durchsucht standardmäßig nur sichtbaren Text (ohne `<script>`/`<style>`-Fehlalarme). Enthält ein Suchbegriff `<` oder `>`, wird automatisch der komplette HTML-Quellcode durchsucht.
* **Keep-Alive & Stealth:** Wiederverwendung offener Verbindungen pro Worker (`requests.Session`), konsistente Browser-Profile pro Proxy und optionaler Zufalls-Jitter.
* **Live-Statuszeile (2-zeilig, Zsh- & TrueColor-kompatibel):** Zeigt Fortschritt, Timer, Treffer, Proxy-Health und die letzten 5 Proxy-IPs samt Live-Status (`✓`, `✗`, `…`) ohne Flackern.
* **Kompletter Export:** Speichert Treffer live als `.txt` und `.csv` (Excel-kompatibel) sowie strukturiert als `.json` inkl. Seitentitel, Fundort (`text`/`html`), Trefferanzahl und Text-Snippet. Funktionierende Proxies werden nach Geschwindigkeit sortiert in `gute_proxies.txt` gesichert.

---

## Schnellstart

### 1. Repository klonen & Abhängigkeiten installieren

```bash
git clone [https://github.com/](https://github.com/)<DEIN-USERNAME>/proxy-spider.git
cd proxy-spider
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Proxy-Liste anlegen

```bash
cp proxies.example.txt proxies.txt
# Anschließend echte Proxies in proxies.txt eintragen
```

### 3. Starten

**Interaktiv (fragt URL und Suchbegriff ab):**
```bash
python spider.py
```

**Direkt per CLI:**
```bash
# Mehrere Begriffe im sichtbaren Text suchen
python spider.py -u [https://example.com](https://example.com) -k "kontakt, impressum" -w 8 -t 120 -m 200

# HTML-Tags suchen (erkennt '<'/'>' automatisch als HTML-Quellcode-Suche)
python spider.py -u [https://example.com](https://example.com) -k "<iframe, <form" -t 180

# Zweiter Lauf direkt mit den gespeicherten schnellen Proxies
python spider.py -p gute_proxies.txt -u [https://example.com](https://example.com) -k "suchwort" -w 10 -t 300
```

---

## Wichtigste CLI-Parameter

| Flag | Standard | Beschreibung |
| :--- | :--- | :--- |
| `-u`, `--url` | Interaktiv | Start-URL (Protokoll `https://` wird bei Bedarf ergänzt) |
| `-k`, `--keyword` | Interaktiv | Suchwort(e), kommagetrennt; leer = nur crawlen |
| `--scope` | `auto` | Suchbereich: `auto`, `text`, `html`, `both` |
| `--html` | Aus | Erzwingt Quellcode-Suche inkl. Tags & Attributen |
| `--regex` | Aus | Interpretiert `-k` als regulären Ausdruck |
| `-p`, `--proxies` | `proxies.txt` | Eingabedatei mit Proxies |
| `--good-proxies` | `gute_proxies.txt` | Exportdatei für funktionierende, sortierte Proxies |
| `--recheck-interval` | `60` | Intervall (Sek.) für Hintergrund-Proxy-Check (`0` = aus) |
| `-w`, `--workers` | `5` | Anzahl paralleler Worker-Threads |
| `-t`, `--time` | `60` | Maximale Laufzeit in Sekunden |
| `-m`, `--max-urls` | `100` | Maximale Anzahl erfolgreich besuchter URLs |
| `-r`, `--retries` | `3` | Max. Proxy-Wechsel pro regulärer URL |
| `-o`, `--output` | `gefundene_urls` | Basisname für `.txt`, `.csv` und `.json` |
| `--format` | `all` | Ausgabeformat: `all`, `txt`, `csv`, `json` |

Alle Optionen, interne Konfigurationswerte, Proxy-Formate und Praxisbeispiele findest du im ausführlichen **[Handbuch (`MANUAL.md`)](MANUAL.md)**.

---

## Beispiel-Ausgabe

```text
Starte Spider auf [https://example.com/](https://example.com/)
Proxies: 40 (proxies.txt, Re-Check: alle 60s) | Worker: 8 | Parser: lxml | Ziel: example.com
Suche (Text | HTML-Quellcode inkl. Tags <>): <form
----------------------------------------------------------------------
[PROBE] [https://example.com/contact](https://example.com/contact)
  Proxy #1: socks5h://203.0.113.10:1080
  [TREFFER x2 | html] [https://example.com/contact](https://example.com/contact)
    Snippet: …<div class="box"><form action="/send" method="post">…
  [OK] 14 neue Links | 342ms via 203.0.113.10

 [STATUS] Besucht: 28/100 | 42s/300s | OK: 28 | TREFFER: 3 | ERR: 1 | Proxies: 14/40 OK | Fehler: ConnectTimeout
 [PROXIES] Letzte 5 IPs: 203.0.113.10✓ | 198.51.100.7… | 192.0.2.44✓ | 198.51.100.19✗ | 203.0.113.10✓
```

---

## Rechtlicher Hinweis

Dieses Tool ist ausschließlich für eigene Websites, Testumgebungen, Forschung und ausdrücklich autorisierte Ziele gedacht. Bitte respektiere `robots.txt`, Nutzungsbedingungen und Server-Ressourcen fremder Betreiber.

## Lizenz

Veröffentlicht unter der [MIT-Lizenz](LICENSE).
