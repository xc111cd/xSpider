<p align="center">
  <strong>🇬🇧 English</strong> | <a href="README.de.md">🇩🇪 Deutsch</a>
</p>

# xSpider

A resilient, multithreaded Python web spider featuring intelligent SOCKS5/HTTP proxy management, EMA latency scoring, automatic background proxy re-checking, visible-text/HTML-tag/regex search, and a flicker-free 2-line live terminal UI.

![Python](https://img.shields.io/badge/Python-3.8%2B-blue)
![License](https://img.shields.io/badge/License-MIT-green)
![Interface](https://img.shields.io/badge/CLI-Interactive%20%26%20Args-0B3D24)

---

## Key Features

* **Latency-Scored Proxy Pool (EMA):** Tracks an exponential moving average of response times per proxy and prioritizes the fastest healthy proxies while using in-flight weighting to prevent single-proxy bottlenecks.
* **Parallel Startup (`[START-RACE]`):** All workers simultaneously race different proxies against the seed URL at launch—preventing early aborts when the first few proxies in a list are dead.
* **Automatic Background Proxy Re-Checking:** Periodically re-tests inactive or timed-out proxies in daemon threads (default: every 60 seconds) without blocking active crawl workers, and live-reloads newly added entries from your proxy file.
* **Smart Search Engine (Text, HTML Tags `<>` & Regex):** Searches visible page text by default (stripping `<script>`, `<style>`, `<noscript>`, `<template>`, and `<svg>` to avoid false positives). Automatically switches to raw HTML source search whenever your query contains `<` or `>`.
* **Keep-Alive & Stealth:** Reuses connections per worker via `requests.Session`, assigns a consistent browser header profile (Chrome, Firefox, Edge, Safari) to each proxy, and supports randomized per-request jitter.
* **2-Line Live Terminal UI:** Flicker-free, Zsh/Bash/TrueColor-compatible status bar (with 256-color fallback) displaying crawl progress, elapsed time, hit count, healthy proxy ratio, and the last 5 proxy IPs with live status indicators (`✓`, `✗`, `…`).
* **Structured Exports & Proxy Saving:** Writes hits live to `.txt` and Excel-ready `.csv`, exports full metadata to `.json` (title, match count, matched terms, scope, snippet, proxy IP, latency), and saves working proxies sorted by speed to `good_proxies.txt`.

---

## Quick Start

### 1. Clone & Install Dependencies

```bash
git clone [https://github.com/](https://github.com/)<YOUR-USERNAME>/proxy-spider.git
cd proxy-spider
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure Your Proxy List

```bash
cp proxies.example.txt proxies.txt
# Add your SOCKS5 / SOCKS4 / HTTP proxies to proxies.txt
```

### 3. Run the Spider

**Interactive mode (prompts for URL and keywords):**
```bash
python spider.py
```

**CLI mode:**
```bash
# Search visible text for multiple keywords
python spider.py -u [https://example.com](https://example.com) -k "contact, pricing" -w 8 -t 120 -m 200

# Search raw HTML tags (automatically detects '<' / '>')
python spider.py -u [https://example.com](https://example.com) -k '<iframe, <form' -t 180

# Subsequent run using the previously saved fast proxies
python spider.py -p good_proxies.txt -u [https://example.com](https://example.com) -k "keyword" -w 10 -t 300
```

---

## CLI Options Overview

| Flag | Default | Description |
| :--- | :--- | :--- |
| `-u`, `--url` | Interactive | Seed URL (`https://` is added automatically if omitted) |
| `-k`, `--keyword` | Interactive | Comma-separated keyword(s); leave empty to crawl only |
| `--scope` | `auto` | Search scope: `auto`, `text`, `html`, `both` |
| `--html` | Off | Shorthand for `--scope html` (search raw HTML source) |
| `--regex` | Off | Treat `-k` as a regular expression (case-insensitive) |
| `-p`, `--proxies` | `proxies.txt` | Input proxy list file |
| `--good-proxies` | `good_proxies.txt` | Output file for working proxies sorted by latency |
| `--recheck-interval` | `60` | Background proxy re-check interval in seconds (`0` = off) |
| `--recheck-workers` | `10` | Parallel threads used during background proxy re-checks |
| `-w`, `--workers` | `5` | Number of parallel spider worker threads |
| `-t`, `--time` | `60` | Maximum runtime in seconds |
| `-m`, `--max-urls` | `100` | Maximum number of successfully visited URLs |
| `-r`, `--retries` | `3` | Maximum proxy retries per regular URL |
| `-o`, `--output` | `found_urls` | Output base filename (without extension) |
| `--format` | `all` | Export format: `all`, `txt`, `csv`, `json` |
| `--no-jitter` | Off | Disable randomized delay (`0.1–0.4s`) between requests |

For architecture details, internal configuration, proxy formats, and practical recipes, see the full **[User & Technical Manual (`MANUAL.md`)](MANUAL.md)**.

---

## Example Output

```text
Starting Spider on [https://example.com/](https://example.com/)
Proxies: 40 (proxies.txt, Re-Check: every 60s) | Workers: 8 | Parser: lxml | Target: example.com
Search (Text | HTML source incl. tags <>): <form
----------------------------------------------------------------------
[PROBE] [https://example.com/contact](https://example.com/contact)
  Proxy #1: socks5h://203.0.113.10:1080
  [HIT x2 | html] [https://example.com/contact](https://example.com/contact)
    Snippet: …<div class="box"><form action="/send" method="post">…
  [OK] 14 new links | 342ms via 203.0.113.10

 [STATUS] Visited: 28/100 | 42s/300s | OK: 28 | HITS: 3 | ERR: 1 | Proxies: 14/40 OK | Last Err: ConnectTimeout
 [PROXIES] Last 5 IPs: 203.0.113.10✓ | 198.51.100.7… | 192.0.2.44✓ | 198.51.100.19✗ | 203.0.113.10✓
```

---

## Disclaimer

This tool is intended strictly for testing your own websites, authorized targets, and educational or research purposes. Always respect `robots.txt`, terms of service, and target server capacity.

## License

Released under the [MIT License](LICENSE).

---
END
