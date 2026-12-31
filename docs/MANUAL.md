> **🇬🇧 English** | [🇩🇪 Deutsch](MANUAL.de.md) · [← Back to README](../README.md)

# xSpider – Complete User & Technical Manual

This manual covers architecture, installation, CLI arguments, search modes, proxy formats, internal configuration, output schemas, and troubleshooting for `spider.py`.

---

## Table of Contents

1. [Requirements & Installation](#1-requirements--installation)
2. [Architecture & Core Mechanics](#2-architecture--core-mechanics)
3. [Input Modes & Full CLI Reference](#3-input-modes--full-cli-reference)
4. [Search Engine: Visible Text, HTML Tags & Regex](#4-search-engine-visible-text-html-tags--regex)
5. [Proxy Management & File Formats](#5-proxy-management--file-formats)
6. [Internal Configuration](#6-internal-configuration)
7. [Terminal UI & Log Reference](#7-terminal-ui--log-reference)
8. [Export Formats (TXT, CSV, JSON)](#8-export-formats-txt-csv-json)
9. [Practical Recipes](#9-practical-recipes)
10. [Troubleshooting](#10-troubleshooting)

---

## 1. Requirements & Installation

* **Python:** 3.8 or higher
* **Terminal:** Any ANSI-compatible terminal (`zsh`, `bash`, iTerm2, Windows Terminal). TrueColor (`COLORTERM=truecolor` or `24bit`) is detected automatically, with a high-contrast 256-color fallback.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Dependencies
* **`requests[socks]`**: HTTP client with `PySocks` support for `socks5h://` and `socks4a://` (resolves DNS through the proxy rather than locally).
* **`beautifulsoup4`**: HTML parsing for link extraction, page titles, and visible-text extraction.
* **`lxml`**: Fast C-based HTML parser. If unavailable, `spider.py` automatically falls back to Python's built-in `html.parser`.

---

## 2. Architecture & Core Mechanics

### 2.1 Parallel Seed Launch (`[START-RACE]`)
Standard single-threaded seed requests often fail if the first randomly chosen proxies are dead. At startup, `spider.py` schedules the seed URL across `min(workers, total_proxies)` workers in parallel, guaranteeing a unique proxy per worker. As long as `visited == 0`, the spider will keep trying untested proxies until the seed page succeeds or the entire pool is exhausted.

### 2.2 `ProxyManager`: EMA Latency Scoring, In-Flight Balancing & Cooldowns
Every proxy is tracked independently in a thread-safe pool:

1. **Healthy Proxies First (Latency Score):** Each successful request updates an exponential moving average (EMA) of response latency ($\text{EMA}_{new} = 0.35 \cdot t_{current} + 0.65 \cdot \text{EMA}_{old}$). Candidate proxies are ranked by:
   $$\text{Score} = \text{EMA}_{ms} + (\text{in\_flight} \times 400\,\text{ms})$$
   Fast proxies carry the bulk of traffic while the in-flight penalty distributes parallel workers smoothly across multiple fast nodes.
2. **Untested Proxies:** Selected randomly whenever no unused healthy proxy is available for a given URL.
3. **Failure Cooldowns:**
   * **Soft failures** (`HTTP 403`, `429`, `5xx`): Exponential cooldown starting at `10s`, capped at `180s`.
   * **Hard failures** (timeouts, connection/SSL/proxy errors): Exponential cooldown starting at `25s`, capped at `180s`.
   * **Permanent HTTP errors** (`HTTP 400, 404, 405, 410, 451`): The proxy is marked **healthy** (it delivered the response) and the URL is finalized without wasting retries.
4. **No Duplicate Proxy per URL & Memory Hygiene:** Each URL maintains a set of already-attempted proxies (`url_tried_proxies`) so no URL ever hits the same proxy twice. Once a URL succeeds or fails permanently, its history entry is evicted to keep RAM usage low on large crawls.

### 2.3 Periodic Background Proxy Re-Check
Every `--recheck-interval` seconds (default: `60s`), a daemon thread wakes up in the background:
* Re-reads your proxy file to hot-load any newly appended proxies.
* Probes all currently inactive/cooled-down proxies in parallel (`--recheck-workers`, default `10`) against the seed URL using `stream=True` (verifying HTTP 200 headers only).
* Any recovered proxy immediately re-enters the active pool with a fresh latency measurement.
* Because all probe threads are daemons observing `stop_event`, shutdown on `Ctrl+C`, time limits, or URL limits is never blocked by hanging sockets.

### 2.4 URL Normalization & Crawl Hygiene
Before enqueueing discovered links, `normalize_url()`:
* Stays strictly within the target domain (`www.` is normalized; external redirects are detected and skipped).
* Strips URL fragments (`#section`), default ports (`:80`, `:443`), and trailing slashes (`/about/` → `/about`).
* Removes common tracking parameters (`utm_*`, `fbclid`, `gclid`, `mc_cid`, `ref`, etc.) and sorts remaining query parameters deterministically.
* Skips non-HTML assets and binary files (`.jpg`, `.png`, `.pdf`, `.zip`, `.css`, `.js`, `.mp4`, etc.).

---

## 3. Input Modes & Full CLI Reference

### Interactive Mode
Running `python spider.py` without `-u` or `-k` prompts for the missing inputs:
1. **Target URL:** Press `Enter` to use `DEFAULT_START_URL`, or type a domain/URL (`https://` is prepended automatically if omitted).
2. **Keywords:** Enter comma-separated terms (e.g., `pricing, enterprise`), HTML tags (e.g., `<iframe, <form`), or press `Enter` to crawl and benchmark proxies without searching.

### Complete CLI Arguments (`python spider.py --help`)

| Short | Long | Type | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `-u` | `--url` | `str` | Interactive | Seed URL to start crawling from. |
| `-k` | `--keyword` | `str` | Interactive | Comma-separated keyword(s) (OR match, case-insensitive). Pass `-k ""` to crawl without searching. |
| – | `--regex` | Flag | `False` | Interpret `-k` as a Python regular expression (`re.IGNORECASE`). |
| – | `--scope` | Choice | `auto` | Search target: `auto`, `text`, `html`, or `both`. |
| – | `--html` | Flag | `False` | Shorthand for `--scope html` (overrides `--scope`). |
| `-p` | `--proxies` | `str` | `proxies.txt` | Path to the input proxy list file. |
| – | `--good-proxies` | `str` | `good_proxies.txt` | Output file for working proxies sorted by average latency. |
| – | `--recheck-interval` | `int` | `60` | Seconds between background proxy re-checks (`0` disables re-checking). |
| – | `--recheck-workers` | `int` | `10` | Parallel threads used during each proxy re-check pass. |
| `-w` | `--workers` | `int` | `5` | Number of concurrent spider worker threads (minimum `1`). |
| `-t` | `--time` | `int` | `60` | Maximum crawl duration in seconds (minimum `5`). |
| `-m` | `--max-urls` | `int` | `100` | Maximum number of successfully visited URLs (minimum `1`). |
| `-r` | `--retries` | `int` | `3` | Maximum proxy retries per regular URL (`3` = up to 4 proxies). |
| `-o` | `--output` | `str` | `found_urls` | Base filename for hit exports (extensions are appended automatically). |
| – | `--format` | Choice | `all` | Export format: `all` (`.txt`, `.csv`, `.json`), `txt`, `csv`, or `json`. |
| – | `--no-jitter` | Flag | `False` | Disable randomized per-worker jitter (`0.1–0.4s`) between requests. |

---

## 4. Search Engine: Visible Text, HTML Tags & Regex

### Search Scopes (`--scope` / `--html`)
* **`auto` (default):**
  * If `-k` contains `<` or `>`, the spider automatically searches the **raw HTML source** (`html`).
  * Otherwise, it strips `<script>`, `<style>`, `<noscript>`, `<template>`, and `<svg>` elements and searches **visible page text only** (`text`).
* **`text`:** Visible text only—prevents false positives from CSS classes, inline scripts, or JSON-LD blocks.
* **`html` (or `--html`):** Full raw HTML source—ideal for tags (`<form`, `<iframe`), attributes (`data-api`), CMS signatures (`wp-content`), or HTML comments (`<!--`).
* **`both`:** Searches both visible text and raw HTML. The exported `found_in` field indicates whether matches occurred in `text`, `html`, or `text+html`.

### Shell Quoting Tips (`zsh` / `bash`)
Always wrap patterns containing `<`, `>`, `*`, `?`, or `|` in **single quotes (`'...'`)** so your shell does not interpret them as redirections or globs:

```bash
# Search for HTML tags
python spider.py -u [https://example.com](https://example.com) -k '<iframe, <form'

# Regex for password inputs in raw HTML
python spider.py -u [https://example.com](https://example.com) --html --regex -k '<input[^>]+type=["'\'']password["'\'']'

# Regex for email addresses in visible text
python spider.py -u [https://example.com](https://example.com) --scope text --regex -k '[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}'
```

---

## 5. Proxy Management & File Formats

### Supported Proxy File Formats (`-p`)
Blank lines and `#` comments (full-line or inline) are ignored, and duplicates are removed automatically. `socks5` is upgraded internally to `socks5h` and `socks4` to `socks4a`.

```text
# 1. Proxychains format (with or without authentication)
socks5 203.0.113.10 1080
socks5 198.51.100.20 10808 username password
http 192.0.2.30 8080

# 2. Standard proxy URL format
socks5h://203.0.113.11:1080
[http://user:pass@192.0.2.31:8080](http://user:pass@192.0.2.31:8080)

# 3. Shorthand host:port format (treated as socks5h://)
203.0.113.12:1080
```

### Live Proxy Hot-Reloading
Appending new proxies to your input proxy file while the spider is running automatically imports and tests them on the next `--recheck-interval` cycle.

### Reusing `good_proxies.txt`
At the end of every run, all proxies with `ok > 0` are exported in latency-sorted order:
```text
socks5 203.0.113.10 1080  # 284ms ok=12 fail=0
socks5 198.51.100.7 10808  # 612ms ok=5 fail=1
```
Pass `-p good_proxies.txt` on your next run to skip dead proxies immediately.

---

## 6. Internal Configuration

Low-level network and crawl safeguards are defined in the `config` dictionary inside `main()` and top-level constants in `spider.py`:

| Key / Constant | Default | Purpose |
| :--- | :--- | :--- |
| `DEFAULT_START_URL` | `https://example.com/` | Fallback URL when pressing Enter in interactive mode. |
| `connect_timeout` | `5.0` s | Maximum time allowed for proxy handshake + TLS negotiation. |
| `read_timeout` | `8.0` s | Maximum wait time between streamed response chunks. |
| `max_request_seconds` | `15.0` s | Hard wall-clock deadline per request (aborts slow trickle proxies). |
| `max_body_bytes` | `2 * 1024 * 1024` | Caps downloads at 2 MB per page to protect memory. |
| `max_seen_urls` | `max(2000, max_urls * 20)` | Upper bound on queued unique URLs. |
| `jitter_min` / `jitter_max` | `0.1` s / `0.4` s | Randomized post-request delay per worker (disabled via `--no-jitter`). |
| `BROWSER_PROFILES` | 7 profiles | Chrome, Firefox, Edge, and Safari header sets deterministically mapped per proxy. |
| `SKIP_EXTENSIONS` | Images, PDFs, media, assets | File extensions excluded from crawling. |
| `TRACKING_PARAMS` | `utm_*`, `fbclid`, `gclid`, … | Query parameters stripped during URL normalization. |

---

## 7. Terminal UI & Log Reference

### 2-Line Status Bar
* **Line 1:** `Visited` (`visited/max_urls`), elapsed time (`s/max_seconds`), `OK`, `HITS`, `ERR`, healthy `Proxies` (`OK/Total`), optional `[CHK]` indicator during an active background re-check, and `Last Err`.
* **Line 2:** The last 5 proxy IPs used (newest on the left) with live status glyphs:
  * `…` – Request currently in flight
  * `✓` – Request succeeded
  * `✗` – Request failed, timed out, or aborted

### Log Prefixes
| Prefix | Meaning |
| :--- | :--- |
| `[PROBE]` | Worker initiated a request through the displayed proxy. |
| `[PROBE] [START-RACE]` | Parallel startup race against the seed URL. |
| `[HIT xN \| scope]` | Pattern matched `N` times, showing match scope (`text`, `html`, `text+html`) and context snippet. |
| `[OK]` | Page fetched successfully, showing newly queued links and latency in ms. |
| `[REDIRECT]` | Cross-domain redirect detected and skipped. |
| `[RETRY]` | Transient failure → switching to an untried proxy for the same URL. |
| `[FAIL]` | Permanent HTTP error (`404`, etc.) or retry/proxy budget exhausted. |
| `[PROXY-CHECK]` | Background proxy re-checker status update. |

---

## 8. Export Formats (TXT, CSV, JSON)

With `--format all` (default) and `-o found_urls`:

1. **`found_urls.txt`** *(written live)*: One matching final URL per line.
2. **`found_urls.csv`** *(written live, UTF-8 with BOM for Excel)*:
   Columns: `url`, `title`, `found_in`, `matches_count`, `matched_terms`, `snippet`, `proxy_ip`, `latency_ms`, `timestamp`
3. **`found_urls.json`** *(written on completion/interrupt)*:

```json
[
  {
    "url": "[https://example.com/contact](https://example.com/contact)",
    "final_url": "[https://example.com/contact](https://example.com/contact)",
    "title": "Contact – Example",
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

## 9. Practical Recipes

```bash
# 1. Long crawl (10 minutes) with automatic 60-second proxy recovery
python spider.py -u [https://example.com](https://example.com) -k "keyword" -w 8 -t 600 -m 1000 --recheck-interval 60

# 2. Pre-filter a raw proxy list against a target without searching
python spider.py -u [https://example.com](https://example.com) -k "" -w 10 -t 45 -m 15 --good-proxies fast_proxies.txt

# 3. High-speed run with pre-filtered proxies and CSV-only output
python spider.py -p fast_proxies.txt -u [https://example.com](https://example.com) -k "term1, term2" -w 12 -t 300 --no-jitter --format csv -o report

# 4. HTML source audit for forms, iframes, or API endpoints
python spider.py -u [https://example.com](https://example.com) --html --regex -k '(/api/v[0-9]|<form|<iframe)' -o audit_report
```

---

## 10. Troubleshooting

| Issue | Likely Cause | Fix |
| :--- | :--- | :--- |
| `Error: 'PySocks' is not installed` | Missing SOCKS dependency | Run `pip install "requests[socks]"` |
| `All proxies failed on the start URL` | Dead proxies or target WAF blocking proxy IPs (`HTTP 403`) | Check error types in the log (`ConnectTimeout` vs. `HTTP 403`); refresh proxies or raise `connect_timeout` |
| Only 1–2 proxies remain active over time | Unstable free/public proxies | Increase `-t` (e.g., `300`) so the background re-check can recover proxies, or set `--recheck-interval 30` |
| Status bar wraps onto extra lines | Narrow terminal window during manual resize | Widen the terminal window slightly; width recalculates automatically on the next refresh |
| `zsh: no matches found` on tags/regex | Shell interprets `<`, `>`, `*`, or `?` | Wrap the query in single quotes: `-k '<form'` |

---
END
