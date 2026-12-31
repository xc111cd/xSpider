import argparse
import csv
import datetime
import hashlib
import json
import os
import queue
import random
import re
import shutil
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qsl, urldefrag, urlencode, urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter

# --- PARSER DETECTION (LXML PREFERRED) ---
try:
    import lxml  # noqa: F401
    BS_PARSER = "lxml"
except ImportError:
    BS_PARSER = "html.parser"

# --- TERMINAL COLORS ---
C_DARK_BLUE = "\033[38;5;24m"
C_LIGHT_BLUE = "\033[36m"
C_GREEN = "\033[32m"
C_RED = "\033[31m"
C_ORANGE = "\033[38;5;208m"
C_RESET = "\033[0m"

# Status bar colors (TrueColor with 256-color fallback)
USE_TRUECOLOR = os.environ.get("COLORTERM", "").lower() in ("truecolor", "24bit")
if USE_TRUECOLOR:
    # Line 1: Bold #E2F7E8 on #0B3D24 (~11:1 contrast, WCAG AAA)
    C_STATUS_BAR_1 = "\033[1;38;2;226;247;232;48;2;11;61;36m"
    # Line 2: #C5E8D0 on #072A19 (~10:1 contrast)
    C_STATUS_BAR_2 = "\033[38;2;197;232;208;48;2;7;42;25m"
else:
    # 256-color fallback
    C_STATUS_BAR_1 = "\033[1;38;5;194;48;5;22m"
    C_STATUS_BAR_2 = "\033[38;5;157;48;5;22m"

# --- BROWSER PROFILES FOR CONSISTENT PER-PROXY USER-AGENT ROTATION ---
# Note: No "Connection: close" header so requests.Session keeps connections alive
BROWSER_PROFILES = [
    {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Upgrade-Insecure-Requests": "1",
    },
    {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "en-GB,en;q=0.9,en-US;q=0.8",
        "Upgrade-Insecure-Requests": "1",
    },
    {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:136.0) Gecko/20100101 Firefox/136.0",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.7",
        "Upgrade-Insecure-Requests": "1",
    },
    {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.7; rv:136.0) Gecko/20100101 Firefox/136.0",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.8",
        "Upgrade-Insecure-Requests": "1",
    },
    {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36 Edg/134.0.0.0",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Upgrade-Insecure-Requests": "1",
    },
    {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Upgrade-Insecure-Requests": "1",
    },
    {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_7_4) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.3 Safari/605.1.15",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Upgrade-Insecure-Requests": "1",
    },
]

SKIP_EXTENSIONS = (
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico", ".bmp", ".avif",
    ".pdf", ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2",
    ".mp3", ".mp4", ".avi", ".mov", ".wmv", ".webm", ".ogg", ".wav",
    ".css", ".js", ".mjs", ".json", ".xml", ".rss", ".atom",
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".ics",
)

TRACKING_PARAMS = {
    "fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "yclid",
    "mc_cid", "mc_eid", "igshid", "si", "ref", "ref_src", "ref_url",
    "source", "spm", "mkt_tok", "_ga", "_gl", "_hsenc", "_hsmi", "trk",
}

PERMANENT_HTTP_ERRORS = {400, 404, 405, 410, 451}
DEFAULT_START_URL = "https://example.com/"


class HttpStatusError(Exception):
    def __init__(self, status_code):
        self.status_code = status_code
        super().__init__(f"HTTP {status_code}")


class ProxyManager:
    """Thread-safe proxy pool with EMA latency scoring, live reloading, and re-check support."""

    def __init__(self, proxies):
        self._lock = threading.Lock()
        self._proxies = []
        self._state = {}
        self._rechecking = False
        self.add_proxies(proxies)

    def _create_state(self, proxy):
        idx = int(hashlib.md5(proxy.encode("utf-8")).hexdigest(), 16) % len(BROWSER_PROFILES)
        return {
            "ok": 0,
            "consec_fail": 0,
            "total_fail": 0,
            "cooldown_until": 0.0,
            "last_used": 0.0,
            "in_flight": 0,
            "ema_ms": None,
            "profile": BROWSER_PROFILES[idx],
        }

    def add_proxies(self, proxies):
        """Adds new unique proxies and returns the number of added entries."""
        added = 0
        with self._lock:
            for p in proxies:
                if p not in self._state:
                    self._proxies.append(p)
                    self._state[p] = self._create_state(p)
                    added += 1
        return added

    def total_count(self):
        with self._lock:
            return len(self._proxies)

    def healthy_count(self):
        with self._lock:
            return sum(
                1 for s in self._state.values()
                if s["ok"] > 0 and s["consec_fail"] == 0
            )

    def set_rechecking(self, active):
        with self._lock:
            self._rechecking = active

    def is_rechecking(self):
        with self._lock:
            return self._rechecking

    def get_proxies_to_recheck(self):
        """Returns all currently unhealthy and idle proxies for background re-checking."""
        with self._lock:
            return [
                p for p in self._proxies
                if not (self._state[p]["ok"] > 0 and self._state[p]["consec_fail"] == 0)
                and self._state[p]["in_flight"] == 0
            ]

    def has_untried(self, exclude):
        with self._lock:
            return any(p not in exclude for p in self._proxies)

    def get_headers(self, proxy):
        with self._lock:
            s = self._state.get(proxy)
            return dict(s["profile"]) if s else dict(BROWSER_PROFILES[0])

    def acquire(self, exclude, allow_cooldown=False):
        now = time.monotonic()
        with self._lock:
            candidates = [p for p in self._proxies if p not in exclude]
            if not candidates:
                return None

            healthy = [
                p for p in candidates
                if self._state[p]["ok"] > 0
                and self._state[p]["consec_fail"] == 0
                and self._state[p]["cooldown_until"] <= now
            ]
            if healthy:
                def latency_score(p):
                    s = self._state[p]
                    base_ms = s["ema_ms"] if s["ema_ms"] is not None else 5000.0
                    return (base_ms + s["in_flight"] * 400.0, s["last_used"])

                healthy.sort(key=latency_score)
                chosen = healthy[0]
            else:
                untested = [
                    p for p in candidates
                    if self._state[p]["ok"] == 0 and self._state[p]["total_fail"] == 0
                ]
                if untested:
                    chosen = random.choice(untested)
                else:
                    recovered = [
                        p for p in candidates
                        if self._state[p]["cooldown_until"] <= now
                    ]
                    if recovered:
                        recovered.sort(
                            key=lambda p: (
                                self._state[p]["consec_fail"],
                                self._state[p]["ema_ms"] if self._state[p]["ema_ms"] is not None else 99999.0,
                                self._state[p]["last_used"],
                            )
                        )
                        chosen = recovered[0]
                    elif allow_cooldown:
                        candidates.sort(
                            key=lambda p: (
                                self._state[p]["consec_fail"],
                                self._state[p]["cooldown_until"],
                            )
                        )
                        chosen = candidates[0]
                    else:
                        return None

            self._state[chosen]["last_used"] = now
            self._state[chosen]["in_flight"] += 1
            return chosen

    def release(self, proxy):
        with self._lock:
            if proxy in self._state:
                self._state[proxy]["in_flight"] = max(0, self._state[proxy]["in_flight"] - 1)

    def mark_success(self, proxy, latency_ms=None):
        with self._lock:
            if proxy in self._state:
                s = self._state[proxy]
                s["ok"] += 1
                s["consec_fail"] = 0
                s["cooldown_until"] = 0.0
                if latency_ms is not None:
                    if s["ema_ms"] is None:
                        s["ema_ms"] = latency_ms
                    else:
                        s["ema_ms"] = 0.35 * latency_ms + 0.65 * s["ema_ms"]

    def mark_failure(self, proxy, soft=False):
        now = time.monotonic()
        with self._lock:
            if proxy in self._state:
                s = self._state[proxy]
                s["consec_fail"] += 1
                s["total_fail"] += 1
                base = 10.0 if soft else 25.0
                cooldown = min(180.0, base * (2 ** (s["consec_fail"] - 1)))
                s["cooldown_until"] = now + cooldown

    def mark_recheck_failed(self, proxy, next_interval=60.0):
        """Extends cooldown until the next re-check without inflating crawl failure stats."""
        now = time.monotonic()
        with self._lock:
            if proxy in self._state:
                s = self._state[proxy]
                if s["consec_fail"] == 0:
                    s["consec_fail"] = 1
                s["cooldown_until"] = now + max(15.0, float(next_interval))

    def get_good_proxies_sorted(self):
        with self._lock:
            good = [
                (p, s["ema_ms"] if s["ema_ms"] is not None else 9999.0, s["ok"], s["total_fail"])
                for p, s in self._state.items()
                if s["ok"] > 0
            ]
        good.sort(key=lambda item: (item[1], -item[2]))
        return good


def load_proxychains_proxies(filename, allow_fallback=True):
    proxies = []
    try:
        with open(filename, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.split("#", 1)[0].strip()
                if not line:
                    continue

                if "://" in line:
                    token = line.split()[0]
                    if token.startswith("socks5://"):
                        token = token.replace("socks5://", "socks5h://", 1)
                    elif token.startswith("socks4://"):
                        token = token.replace("socks4://", "socks4a://", 1)
                    proxies.append(token)
                    continue

                parts = line.split()
                if len(parts) == 1 and ":" in parts[0]:
                    host, port = parts[0].rsplit(":", 1)
                    if port.isdigit():
                        proxies.append(f"socks5h://{host}:{port}")
                    continue

                if len(parts) >= 3 and parts[2].isdigit():
                    proto = parts[0].lower()
                    host, port = parts[1], parts[2]
                    if "socks5" in proto:
                        scheme = "socks5h"
                    elif "socks4" in proto:
                        scheme = "socks4a"
                    elif proto in ("http", "https"):
                        scheme = proto
                    else:
                        continue

                    if len(parts) >= 5:
                        user, pwd = parts[3], parts[4]
                        proxies.append(f"{scheme}://{user}:{pwd}@{host}:{port}")
                    else:
                        proxies.append(f"{scheme}://{host}:{port}")
    except FileNotFoundError:
        return ["socks5h://127.0.0.1:8080"] if allow_fallback else []

    return list(dict.fromkeys(proxies))


def save_good_proxies(filename, good_proxies):
    if not good_proxies:
        return 0

    lines = [
        f"# Automatically saved working proxies ({datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')})",
        "# Sorted by average response latency (ms)",
    ]
    for proxy_url, avg_ms, ok_cnt, fail_cnt in good_proxies:
        parsed = urlparse(proxy_url)
        scheme = parsed.scheme.lower()
        proto = "socks5" if "socks5" in scheme else ("socks4" if "socks4" in scheme else scheme)
        host = parsed.hostname or ""
        port = parsed.port
        if host and port:
            if parsed.username and parsed.password:
                entry = f"{proto} {host} {port} {parsed.username} {parsed.password}"
            else:
                entry = f"{proto} {host} {port}"
        else:
            entry = proxy_url
        lines.append(f"{entry}  # {int(round(avg_ms))}ms ok={ok_cnt} fail={fail_cnt}")

    with open(filename, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return len(good_proxies)


def extract_proxy_ip(proxy_url):
    try:
        parsed = urlparse(proxy_url)
        if parsed.hostname:
            return parsed.hostname
    except Exception:
        pass
    return proxy_url


def normalize_domain(url_or_host):
    try:
        netloc = urlparse(url_or_host).netloc.lower() if "://" in url_or_host else url_or_host.lower()
        netloc = netloc.split("@")[-1].split(":")[0]
        return netloc[4:] if netloc.startswith("www.") else netloc
    except Exception:
        return ""


def normalize_url(base_url, href, target_domain):
    if not href:
        return None
    href = href.strip()
    if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
        return None

    try:
        joined = urljoin(base_url, href)
        clean, _ = urldefrag(joined)
        parsed = urlparse(clean)
        scheme = parsed.scheme.lower()
        if scheme not in ("http", "https"):
            return None

        netloc = parsed.netloc.lower()
        if not netloc or normalize_domain(netloc) != target_domain:
            return None

        if (scheme == "http" and netloc.endswith(":80")) or (scheme == "https" and netloc.endswith(":443")):
            netloc = netloc.rsplit(":", 1)[0]

        path = parsed.path or "/"
        if path != "/" and path.endswith("/"):
            path = path.rstrip("/")

        if path.lower().endswith(SKIP_EXTENSIONS):
            return None

        filtered_params = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
        ]
        filtered_params.sort()
        clean_query = urlencode(filtered_params, doseq=True)

        return urlunparse((scheme, netloc, path, "", clean_query, ""))
    except Exception:
        return None


def compile_search_pattern(keyword_raw, use_regex=False):
    if not keyword_raw:
        return None
    if use_regex:
        return re.compile(keyword_raw, re.IGNORECASE)
    terms = [t.strip() for t in keyword_raw.split(",") if t.strip()]
    if not terms:
        return None
    terms.sort(key=len, reverse=True)
    return re.compile("|".join(re.escape(t) for t in terms), re.IGNORECASE)


def resolve_search_scope(scope_arg, force_html, keyword_raw):
    if force_html:
        return "html"
    if scope_arg == "auto":
        if keyword_raw and ("<" in keyword_raw or ">" in keyword_raw):
            return "html"
        return "text"
    return scope_arg


def extract_snippet(text, start_idx, end_idx, radius=40):
    left = max(0, start_idx - radius)
    right = min(len(text), end_idx + radius)
    snippet = text[left:right].strip()
    snippet = re.sub(r"\s+", " ", snippet)
    if left > 0:
        snippet = "…" + snippet
    if right < len(text):
        snippet = snippet + "…"
    return snippet


# --- BACKGROUND PROXY RE-CHECKER (NON-BLOCKING DAEMON) ---

def proxy_recheck_loop(proxy_mgr, proxy_file, test_url, config, stop_event, log_queue):
    """Periodically re-tests unhealthy proxies in parallel in the background."""
    interval = config["recheck_interval"]
    max_parallel = max(1, config["recheck_workers"])
    connect_t = min(4.0, config["connect_timeout"])
    read_t = min(5.0, config["read_timeout"])

    while not stop_event.wait(interval):
        if stop_event.is_set():
            break

        # Reload proxy file to pick up any newly added entries
        fresh_list = load_proxychains_proxies(proxy_file, allow_fallback=False)
        newly_added = proxy_mgr.add_proxies(fresh_list) if fresh_list else 0

        to_check = proxy_mgr.get_proxies_to_recheck()
        if not to_check:
            if newly_added == 0:
                log_queue.put(
                    f"{C_LIGHT_BLUE}[PROXY-CHECK]{C_RESET} "
                    f"All {proxy_mgr.healthy_count()}/{proxy_mgr.total_count()} proxies are healthy."
                )
            continue

        proxy_mgr.set_rechecking(True)
        t_start = time.monotonic()
        add_note = f" (+{newly_added} new from file)" if newly_added else ""
        log_queue.put(
            f"{C_LIGHT_BLUE}[PROXY-CHECK]{C_RESET} "
            f"Testing {len(to_check)} inactive proxies in background{add_note}..."
        )

        sem = threading.Semaphore(max_parallel)
        check_lock = threading.Lock()
        counters = {"reactivated": 0, "still_bad": 0}
        threads = []

        def probe_one(proxy_url):
            try:
                if stop_event.is_set():
                    return
                headers = proxy_mgr.get_headers(proxy_url)
                t0 = time.monotonic()
                with requests.get(
                    test_url,
                    proxies={"http": proxy_url, "https": proxy_url},
                    headers=headers,
                    timeout=(connect_t, read_t),
                    stream=True,
                    allow_redirects=True,
                ) as resp:
                    if resp.status_code == 200 and not stop_event.is_set():
                        latency_ms = (time.monotonic() - t0) * 1000.0
                        proxy_mgr.mark_success(proxy_url, latency_ms=latency_ms)
                        with check_lock:
                            counters["reactivated"] += 1
                    elif not stop_event.is_set():
                        proxy_mgr.mark_recheck_failed(proxy_url, next_interval=interval)
                        with check_lock:
                            counters["still_bad"] += 1
            except Exception:
                if not stop_event.is_set():
                    proxy_mgr.mark_recheck_failed(proxy_url, next_interval=interval)
                    with check_lock:
                        counters["still_bad"] += 1
            finally:
                sem.release()

        try:
            for proxy_url in to_check:
                if stop_event.is_set():
                    break
                while not sem.acquire(timeout=0.2):
                    if stop_event.is_set():
                        break
                if stop_event.is_set():
                    break
                t = threading.Thread(target=probe_one, args=(proxy_url,), daemon=True)
                t.start()
                threads.append(t)

            for t in threads:
                while t.is_alive() and not stop_event.is_set():
                    t.join(timeout=0.2)
        finally:
            proxy_mgr.set_rechecking(False)

        if not stop_event.is_set():
            dur = time.monotonic() - t_start
            re_cnt = counters["reactivated"]
            color = C_GREEN if re_cnt > 0 else C_ORANGE
            log_queue.put(
                f"{C_LIGHT_BLUE}[PROXY-CHECK]{C_RESET} Done in {dur:.1f}s: "
                f"{color}+{re_cnt} recovered{C_RESET} | "
                f"Active: {proxy_mgr.healthy_count()}/{proxy_mgr.total_count()}"
            )


# --- TERMINAL ENGINE (2-LINE, DARK GREEN, FLICKER-FREE) ---

def _fit_bar(text, style, cols):
    max_len = max(1, cols - 1)
    if len(text) > max_len:
        text = text[: max(1, max_len - 1)] + "…" if max_len > 1 else text[:1]
    else:
        text = text.ljust(max_len)
    return f"{style}{text}{C_RESET}"


def get_status_lines(stats, config, elapsed, visited, recent_proxies, proxy_mgr, lock):
    with lock:
        v_count = len(visited)
        s_count = stats["success"]
        f_count = stats["failed"]
        hit_count = stats["hits"]
        err = stats["last_error"]
        last_entries = [f"{e['ip']}{e['status']}" for e in recent_proxies]

    ok_proxies = proxy_mgr.healthy_count()
    total_proxies = proxy_mgr.total_count()
    chk_tag = " [CHK]" if proxy_mgr.is_rechecking() else ""
    cols = shutil.get_terminal_size(fallback=(100, 20)).columns

    text_1 = (
        f" [STATUS] Visited: {v_count}/{config['max_urls']} | "
        f"{elapsed}s/{config['max_seconds']}s | "
        f"OK: {s_count} | HITS: {hit_count} | ERR: {f_count} | "
        f"Proxies: {ok_proxies}/{total_proxies} OK{chk_tag} | Last Err: {err} "
    )

    ips_display = " | ".join(last_entries) if last_entries else "None yet"
    text_2 = f" [PROXIES] Last 5 IPs: {ips_display} "

    return (
        _fit_bar(text_1, C_STATUS_BAR_1, cols),
        _fit_bar(text_2, C_STATUS_BAR_2, cols),
    )


def flush_logs_and_status(
    log_queue, stats, config, elapsed, visited, recent_proxies, proxy_mgr, lock, ui_state
):
    messages = []
    while True:
        try:
            messages.append(log_queue.get_nowait())
        except queue.Empty:
            break

    line1, line2 = get_status_lines(
        stats, config, elapsed, visited, recent_proxies, proxy_mgr, lock
    )

    prefix = "\033[1A\r\033[J" if ui_state["drawn"] else ""

    if messages:
        block = "\n".join(messages)
        sys.stdout.write(f"{prefix}{block}\n{line1}\n{line2}")
    else:
        sys.stdout.write(f"{prefix}{line1}\n{line2}")

    sys.stdout.flush()
    ui_state["drawn"] = True


# --- SPIDER ENGINE ---

def fetch_url_safe(session, url, proxy, headers, config, stop_event):
    proxy_dict = {"http": proxy, "https": proxy}
    t0 = time.monotonic()
    deadline = t0 + config["max_request_seconds"]

    with session.get(
        url,
        proxies=proxy_dict,
        headers=headers,
        timeout=(config["connect_timeout"], config["read_timeout"]),
        stream=True,
        allow_redirects=True,
    ) as response:
        if response.status_code != 200:
            raise HttpStatusError(response.status_code)

        content_type = response.headers.get("Content-Type", "").lower()
        final_url = response.url
        if not any(t in content_type for t in ("text/", "html", "xml", "xhtml")) and content_type:
            latency_ms = (time.monotonic() - t0) * 1000.0
            return final_url, content_type, None, None, latency_ms

        chunks = []
        total_bytes = 0
        for chunk in response.iter_content(chunk_size=16384):
            if stop_event.is_set():
                raise InterruptedError("Aborted")
            if time.monotonic() > deadline:
                raise TimeoutError("RequestDeadline")
            if chunk:
                chunks.append(chunk)
                total_bytes += len(chunk)
                if total_bytes >= config["max_body_bytes"]:
                    break

        latency_ms = (time.monotonic() - t0) * 1000.0
        raw_body = b"".join(chunks)
        encoding = response.encoding or response.apparent_encoding or "utf-8"
        return final_url, content_type, raw_body, encoding, latency_ms


def record_hit(hit_data, results, lock, output_paths):
    with lock:
        results.append(hit_data)
        if output_paths.get("txt"):
            with open(output_paths["txt"], "a", encoding="utf-8") as f:
                f.write(hit_data["final_url"] + "\n")
        if output_paths.get("csv"):
            with open(output_paths["csv"], "a", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow([
                    hit_data["final_url"],
                    hit_data["title"],
                    hit_data["found_in"],
                    hit_data["matches_count"],
                    ", ".join(hit_data["matched_terms"]),
                    hit_data["snippet"],
                    hit_data["proxy_ip"],
                    hit_data["latency_ms"],
                    hit_data["timestamp"],
                ])


def spider_worker(
    q,
    search_pattern,
    visited,
    seen,
    failed_urls,
    url_tried_proxies,
    pending_per_url,
    recent_proxies,
    results,
    task_counter,
    lock,
    output_paths,
    stop_event,
    config,
    proxy_mgr,
    stats,
    log_queue,
):
    def enqueue_task(target_url, retry_count, is_seed=False):
        with lock:
            task_counter["active"] += 1
            pending_per_url[target_url] = pending_per_url.get(target_url, 0) + 1
            q.put((target_url, retry_count, is_seed))

    session = requests.Session()
    adapter = HTTPAdapter(pool_connections=16, pool_maxsize=16, max_retries=0)
    session.mount("http://", adapter)
    session.mount("https://", adapter)

    try:
        while not stop_event.is_set():
            try:
                task = q.get(timeout=0.25)
            except queue.Empty:
                continue

            if task is None:
                q.task_done()
                break

            url, retry_count, is_seed = task

            try:
                if stop_event.is_set():
                    continue

                elapsed = time.monotonic() - config["start_monotonic"]
                if elapsed >= config["max_seconds"]:
                    with lock:
                        stats["stop_reason"] = f"Time limit reached ({config['max_seconds']}s)"
                    stop_event.set()
                    continue

                proxy_entry = None
                with lock:
                    if url in visited or len(visited) >= config["max_urls"]:
                        continue

                    tried = url_tried_proxies.setdefault(url, set())
                    current_proxy = proxy_mgr.acquire(exclude=tried, allow_cooldown=not is_seed)

                    if current_proxy is None:
                        if (
                            pending_per_url.get(url, 0) == 1
                            and url not in visited
                            and url not in failed_urls
                        ):
                            failed_urls.add(url)
                            stats["failed"] += 1
                            stats["last_error"] = "No proxies left"
                            log_queue.put(
                                f"  {C_RED}[FAIL]{C_RESET} All {len(tried)} tested proxies "
                                f"failed on {url}"
                            )
                        continue

                    tried.add(current_proxy)
                    attempt_num = len(tried)
                    proxy_ip = extract_proxy_ip(current_proxy)
                    proxy_entry = {"ip": proxy_ip, "status": "…"}
                    recent_proxies.appendleft(proxy_entry)

                headers = proxy_mgr.get_headers(current_proxy)
                seed_tag = " [START-RACE]" if is_seed else ""
                log_queue.put(
                    f"{C_DARK_BLUE}[PROBE]{C_RESET}{seed_tag} {url}\n"
                    f"  {C_LIGHT_BLUE}Proxy #{attempt_num}: {current_proxy}{C_RESET}"
                )

                try:
                    final_url, content_type, raw_body, encoding, latency_ms = fetch_url_safe(
                        session, url, current_proxy, headers, config, stop_event
                    )

                    proxy_mgr.mark_success(current_proxy, latency_ms=latency_ms)
                    with lock:
                        proxy_entry["status"] = "✓"

                    norm_final = normalize_url(final_url, final_url, config["target_domain"])

                    with lock:
                        if url in visited or len(visited) >= config["max_urls"]:
                            continue

                        if norm_final and norm_final in visited:
                            visited.add(url)
                            continue

                        visited.add(url)
                        if norm_final:
                            visited.add(norm_final)
                            seen.add(norm_final)

                        stats["success"] += 1
                        reached_limit = len(visited) >= config["max_urls"]
                        if reached_limit:
                            stats["stop_reason"] = f"URL limit reached ({config['max_urls']})"

                    if not norm_final:
                        log_queue.put(
                            f"  {C_ORANGE}[REDIRECT]{C_RESET} External domain skipped -> {final_url}"
                        )
                    elif raw_body is not None:
                        html_text = raw_body.decode(encoding, errors="replace")
                        soup = BeautifulSoup(html_text, BS_PARSER)

                        links_found = 0
                        for a_tag in soup.find_all("a", href=True):
                            full_url = normalize_url(norm_final, a_tag["href"], config["target_domain"])
                            if not full_url:
                                continue
                            with lock:
                                if (
                                    full_url not in seen
                                    and len(seen) < config["max_seen_urls"]
                                    and not stop_event.is_set()
                                ):
                                    seen.add(full_url)
                                    task_counter["active"] += 1
                                    pending_per_url[full_url] = pending_per_url.get(full_url, 0) + 1
                                    q.put((full_url, 0, False))
                                    links_found += 1

                        title_text = ""
                        if soup.title and soup.title.string:
                            title_text = re.sub(r"\s+", " ", soup.title.string).strip()

                        if search_pattern is not None:
                            scope = config["search_scope"]
                            text_matches = []
                            html_matches = []
                            visible_text = ""

                            if scope in ("text", "both"):
                                for tag in soup(["script", "style", "noscript", "template", "svg"]):
                                    tag.decompose()
                                visible_text = soup.get_text(" ", strip=True)
                                text_matches = list(search_pattern.finditer(visible_text))

                            if scope in ("html", "both"):
                                html_matches = list(search_pattern.finditer(html_text))

                            if text_matches or html_matches:
                                if text_matches and html_matches:
                                    found_in = "text+html"
                                    primary_matches = text_matches
                                    primary_source = visible_text
                                    snippet_radius = 40
                                elif html_matches:
                                    found_in = "html"
                                    primary_matches = html_matches
                                    primary_source = html_text
                                    snippet_radius = 55
                                else:
                                    found_in = "text"
                                    primary_matches = text_matches
                                    primary_source = visible_text
                                    snippet_radius = 40

                                first_match = primary_matches[0]
                                all_matches = text_matches + html_matches
                                matched_terms = sorted({m.group(0).lower() for m in all_matches})
                                matches_count = max(len(text_matches), len(html_matches))
                                snippet = extract_snippet(
                                    primary_source,
                                    first_match.start(),
                                    first_match.end(),
                                    radius=snippet_radius,
                                )

                                hit_data = {
                                    "url": url,
                                    "final_url": norm_final,
                                    "title": title_text,
                                    "found_in": found_in,
                                    "matches_count": matches_count,
                                    "matched_terms": matched_terms,
                                    "snippet": snippet,
                                    "proxy_ip": proxy_ip,
                                    "latency_ms": int(round(latency_ms)),
                                    "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
                                }
                                with lock:
                                    stats["hits"] += 1
                                record_hit(hit_data, results, lock, output_paths)
                                log_queue.put(
                                    f"  {C_GREEN}[HIT x{matches_count} | {found_in}]{C_RESET} {norm_final}\n"
                                    f"    {C_LIGHT_BLUE}Snippet:{C_RESET} {snippet}"
                                )

                        log_queue.put(
                            f"  {C_GREEN}[OK]{C_RESET} {links_found} new links | "
                            f"{int(round(latency_ms))}ms via {proxy_ip}"
                        )
                    else:
                        log_queue.put(
                            f"  {C_GREEN}[OK]{C_RESET} Skipped ({content_type}) | "
                            f"{int(round(latency_ms))}ms"
                        )

                    if reached_limit:
                        stop_event.set()
                    elif not is_seed and config["jitter_max"] > 0:
                        stop_event.wait(random.uniform(config["jitter_min"], config["jitter_max"]))

                except InterruptedError:
                    with lock:
                        if proxy_entry:
                            proxy_entry["status"] = "✗"
                    continue

                except HttpStatusError as e:
                    err_name = f"HTTP {e.status_code}"
                    if e.status_code in PERMANENT_HTTP_ERRORS:
                        proxy_mgr.mark_success(current_proxy)
                        with lock:
                            proxy_entry["status"] = "✓"
                            if url not in visited and url not in failed_urls:
                                failed_urls.add(url)
                                stats["failed"] += 1
                                stats["last_error"] = err_name
                        log_queue.put(f"  {C_RED}[FAIL]{C_RESET} {err_name} (permanent) on {url}")
                    else:
                        proxy_mgr.mark_failure(current_proxy, soft=True)
                        with lock:
                            proxy_entry["status"] = "✗"
                        _handle_retry_or_fail(
                            url, retry_count, is_seed, err_name,
                            visited, failed_urls, url_tried_proxies, pending_per_url,
                            lock, stop_event, config, proxy_mgr, stats, log_queue, enqueue_task
                        )

                except Exception as e:
                    err_name = type(e).__name__
                    proxy_mgr.mark_failure(current_proxy, soft=False)
                    with lock:
                        if proxy_entry:
                            proxy_entry["status"] = "✗"
                    _handle_retry_or_fail(
                        url, retry_count, is_seed, err_name,
                        visited, failed_urls, url_tried_proxies, pending_per_url,
                        lock, stop_event, config, proxy_mgr, stats, log_queue, enqueue_task
                    )

                finally:
                    proxy_mgr.release(current_proxy)

            except Exception as fatal_err:
                log_queue.put(f"  {C_RED}[WORKER-ERR]{C_RESET} {type(fatal_err).__name__}: {fatal_err}")

            finally:
                with lock:
                    task_counter["active"] = max(0, task_counter["active"] - 1)
                    rem = max(0, pending_per_url.get(url, 0) - 1)
                    if rem == 0:
                        pending_per_url.pop(url, None)
                        if url in visited or url in failed_urls:
                            url_tried_proxies.pop(url, None)
                    else:
                        pending_per_url[url] = rem
                q.task_done()
    finally:
        session.close()


def _handle_retry_or_fail(
    url,
    retry_count,
    is_seed,
    err_name,
    visited,
    failed_urls,
    url_tried_proxies,
    pending_per_url,
    lock,
    stop_event,
    config,
    proxy_mgr,
    stats,
    log_queue,
    enqueue_task,
):
    with lock:
        if url in visited or stop_event.is_set():
            return

        tried = url_tried_proxies.get(url, set())
        has_more_proxies = proxy_mgr.has_untried(tried)

        can_retry = has_more_proxies and (
            is_seed or len(visited) == 0 or retry_count < config["max_retries"]
        )

        if can_retry:
            max_label = (
                f"{len(tried)}/{proxy_mgr.total_count()} proxies"
                if (is_seed or len(visited) == 0)
                else f"{retry_count + 1}/{config['max_retries']}"
            )
            log_queue.put(
                f"  {C_RED}[RETRY]{C_RESET} "
                f"{C_ORANGE}Switching proxy ({max_label}){C_RESET} "
                f"after {err_name} on {url}"
            )
            stats["last_error"] = err_name
            should_enqueue = True
            is_final_fail = False
        else:
            should_enqueue = False
            is_final_fail = (
                pending_per_url.get(url, 0) == 1
                and url not in failed_urls
            )
            if is_final_fail:
                failed_urls.add(url)
                stats["failed"] += 1
                stats["last_error"] = err_name
                tried_count = len(tried)

    if should_enqueue:
        enqueue_task(url, retry_count + 1, is_seed)
    elif is_final_fail:
        log_queue.put(
            f"  {C_RED}[FAIL]{C_RESET} After {tried_count} different proxies: "
            f"{err_name} on {url}"
        )


def parse_args():
    parser = argparse.ArgumentParser(
        description="Multithreaded Proxy Spider with EMA latency scoring, background re-checking, and tag/regex search"
    )
    parser.add_argument(
        "-u", "--url", default=None,
        help=f"Seed URL (interactive prompt if omitted; Enter defaults to {DEFAULT_START_URL})"
    )
    parser.add_argument(
        "-k", "--keyword", default=None,
        help="Comma-separated keyword(s) (e.g., 'contact, pricing' or '<iframe, <form'); interactive if omitted"
    )
    parser.add_argument("--regex", action="store_true", help="Interpret keyword as a regular expression")
    parser.add_argument(
        "--scope", choices=("auto", "text", "html", "both"), default="auto",
        help="Search scope: auto (switches to HTML if '<' or '>' is present), text, html, both"
    )
    parser.add_argument(
        "--html", action="store_true",
        help="Shorthand for '--scope html': search raw HTML source including tags and attributes"
    )
    parser.add_argument("-p", "--proxies", default="proxies.txt", help="Path to proxy list file (default: proxies.txt)")
    parser.add_argument("--good-proxies", default="good_proxies.txt", help="Output file for working proxies")
    parser.add_argument(
        "--recheck-interval", type=int, default=60,
        help="Re-check inactive proxies in background every X seconds (default: 60, 0 = disabled)"
    )
    parser.add_argument(
        "--recheck-workers", type=int, default=10,
        help="Parallel threads for background proxy re-checking (default: 10)"
    )
    parser.add_argument("-w", "--workers", type=int, default=5, help="Parallel spider workers (default: 5)")
    parser.add_argument("-t", "--time", type=int, default=60, help="Maximum runtime in seconds (default: 60)")
    parser.add_argument("-m", "--max-urls", type=int, default=100, help="Maximum URLs to visit (default: 100)")
    parser.add_argument("-r", "--retries", type=int, default=3, help="Max proxy retries per URL (default: 3)")
    parser.add_argument(
        "-o", "--output", default="found_urls",
        help="Output base filename without extension (default: found_urls)"
    )
    parser.add_argument(
        "--format", choices=("all", "txt", "csv", "json"), default="all",
        help="Export format for matches (default: all -> .txt, .csv, .json)"
    )
    parser.add_argument("--no-jitter", action="store_true", help="Disable randomized jitter (0.1-0.4s)")
    return parser.parse_args()


def main():
    args = parse_args()

    try:
        if args.url is None:
            raw_url = input(f"Target URL to crawl [Enter = {DEFAULT_START_URL}]: ").strip()
            if not raw_url:
                raw_url = DEFAULT_START_URL
        else:
            raw_url = args.url.strip()

        if raw_url and not raw_url.startswith(("http://", "https://")):
            raw_url = "https://" + raw_url

        target_domain = normalize_domain(raw_url)
        start_url = normalize_url(raw_url, raw_url, target_domain) if target_domain else None
        if not start_url:
            print(f"{C_RED}Error: Invalid start URL '{raw_url}'{C_RESET}")
            return

        if args.keyword is None:
            keyword_raw = input(
                "Keyword(s) (comma-separated; <> auto-enables HTML search, empty = crawl only): "
            ).strip()
        else:
            keyword_raw = args.keyword.strip()
    except (KeyboardInterrupt, EOFError):
        print("\nAborted.")
        return

    try:
        search_pattern = compile_search_pattern(keyword_raw, use_regex=args.regex)
    except re.error as e:
        print(f"{C_RED}Invalid regex pattern: {e}{C_RESET}")
        return

    effective_scope = resolve_search_scope(args.scope, args.html, keyword_raw)

    proxies = load_proxychains_proxies(args.proxies)
    if not proxies:
        print(f"{C_RED}Error: No proxies found in '{args.proxies}'!{C_RESET}")
        return

    if any(p.startswith(("socks4", "socks5")) for p in proxies):
        try:
            import socks  # noqa: F401
        except ImportError:
            print(f"{C_RED}Error: 'PySocks' is not installed (required for socks5h/socks4a).{C_RESET}")
            print('Install it with: pip install "requests[socks]"')
            return

    num_workers = max(1, args.workers)
    base_out = os.path.splitext(args.output)[0]
    output_paths = {
        "txt": f"{base_out}.txt" if args.format in ("all", "txt") else None,
        "csv": f"{base_out}.csv" if args.format in ("all", "csv") else None,
        "json": f"{base_out}.json" if args.format in ("all", "json") else None,
    }

    if output_paths["txt"]:
        with open(output_paths["txt"], "w", encoding="utf-8"):
            pass
    if output_paths["csv"]:
        with open(output_paths["csv"], "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                "url", "title", "found_in", "matches_count", "matched_terms",
                "snippet", "proxy_ip", "latency_ms", "timestamp"
            ])

    config = {
        "max_urls": max(1, args.max_urls),
        "max_seen_urls": max(2000, args.max_urls * 20),
        "max_seconds": max(5, args.time),
        "target_domain": target_domain,
        "start_monotonic": time.monotonic(),
        "max_retries": max(0, args.retries),
        "connect_timeout": 5.0,
        "read_timeout": 8.0,
        "max_request_seconds": 15.0,
        "max_body_bytes": 2 * 1024 * 1024,
        "jitter_min": 0.0 if args.no_jitter else 0.1,
        "jitter_max": 0.0 if args.no_jitter else 0.4,
        "search_scope": effective_scope,
        "recheck_interval": max(0, args.recheck_interval),
        "recheck_workers": max(1, args.recheck_workers),
    }

    proxy_mgr = ProxyManager(proxies)
    q = queue.Queue()
    visited = set()
    seen = {start_url}
    failed_urls = set()
    url_tried_proxies = {}
    pending_per_url = {}
    recent_proxies = deque(maxlen=5)
    results = []
    task_counter = {"active": 0}
    lock = threading.Lock()
    stop_event = threading.Event()
    stats = {
        "success": 0,
        "failed": 0,
        "hits": 0,
        "last_error": "None",
        "stop_reason": "Completed normally",
    }
    log_queue = queue.Queue()
    ui_state = {"drawn": False}

    seed_parallelism = min(num_workers, proxy_mgr.total_count())
    for _ in range(seed_parallelism):
        task_counter["active"] += 1
        pending_per_url[start_url] = pending_per_url.get(start_url, 0) + 1
        q.put((start_url, 0, True))

    mode_label = "Regex" if args.regex else "Text"
    scope_labels = {
        "text": "Visible text",
        "html": "HTML source incl. tags <>",
        "both": "Visible text + HTML source",
    }
    recheck_label = f"every {config['recheck_interval']}s" if config["recheck_interval"] > 0 else "Off"
    print(f"\nStarting Spider on {start_url}")
    print(
        f"Proxies: {proxy_mgr.total_count()} ({args.proxies}, Re-Check: {recheck_label}) | "
        f"Workers: {num_workers} | Parser: {BS_PARSER} | Target: {target_domain}"
    )
    if keyword_raw:
        print(f"Search ({mode_label} | {scope_labels[effective_scope]}): {keyword_raw}")
    else:
        print(f"{C_ORANGE}Note: No keyword provided — crawling only.{C_RESET}")
    print("-" * 70)

    flush_logs_and_status(
        log_queue, stats, config, 0, visited, recent_proxies, proxy_mgr, lock, ui_state
    )

    if config["recheck_interval"] > 0:
        recheck_thread = threading.Thread(
            target=proxy_recheck_loop,
            args=(proxy_mgr, args.proxies, start_url, config, stop_event, log_queue),
            daemon=True,
        )
        recheck_thread.start()

    executor = ThreadPoolExecutor(max_workers=num_workers)
    try:
        for _ in range(num_workers):
            executor.submit(
                spider_worker,
                q,
                search_pattern,
                visited,
                seen,
                failed_urls,
                url_tried_proxies,
                pending_per_url,
                recent_proxies,
                results,
                task_counter,
                lock,
                output_paths,
                stop_event,
                config,
                proxy_mgr,
                stats,
                log_queue,
            )

        while not stop_event.is_set():
            elapsed = int(time.monotonic() - config["start_monotonic"])

            flush_logs_and_status(
                log_queue, stats, config, elapsed, visited, recent_proxies, proxy_mgr, lock, ui_state
            )

            if elapsed >= config["max_seconds"]:
                with lock:
                    stats["stop_reason"] = f"Time limit reached ({config['max_seconds']}s)"
                stop_event.set()
                break

            with lock:
                all_done = task_counter["active"] == 0 and q.empty()

            if all_done:
                with lock:
                    if len(visited) == 0:
                        stats["stop_reason"] = "All proxies failed on the start URL"
                    else:
                        stats["stop_reason"] = "All queued URLs processed"
                stop_event.set()
                break

            time.sleep(0.2)

    except KeyboardInterrupt:
        with lock:
            stats["stop_reason"] = "Aborted by user (Ctrl+C)"
        stop_event.set()
        sys.stdout.write(f"\n{C_ORANGE}Interrupt received — shutting down active workers...{C_RESET}\n")
        sys.stdout.flush()
        ui_state["drawn"] = False

    finally:
        stop_event.set()
        for _ in range(num_workers):
            q.put(None)
        executor.shutdown(wait=True, cancel_futures=True)

    if output_paths["json"]:
        with open(output_paths["json"], "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)

    good_proxies = proxy_mgr.get_good_proxies_sorted()
    saved_good = save_good_proxies(args.good_proxies, good_proxies)

    elapsed = int(time.monotonic() - config["start_monotonic"])
    flush_logs_and_status(
        log_queue, stats, config, elapsed, visited, recent_proxies, proxy_mgr, lock, ui_state
    )

    exported_files = [p for p in output_paths.values() if p]
    print("\n" + "-" * 70)
    print(f"STOP: {stats['stop_reason']}")
    print(
        f"Runtime: {elapsed}s | Working Proxies: {saved_good}/{proxy_mgr.total_count()}"
        + (f" -> '{args.good_proxies}'" if saved_good else "")
    )
    print(f"Hits: {stats['hits']} | Exported: {', '.join(exported_files)}")
    print(f"Visited URLs: {len(visited)} | OK: {stats['success']} | ERR: {stats['failed']}")
    print("-" * 70)


if __name__ == "__main__":
    main()
