"""Turn raw request data into analytics dimensions.

  - country      : IP -> ISO country code via a local DB-IP Lite database (IP is not stored)
  - device/browser/os : parsed from the User-Agent string with simple, readable rules
  - traffic source    : direct / search / social / referral from referrer + UTM tags
  - bot detection     : known crawler/automation User-Agents are dropped

IP geolocation by DB-IP.com (https://db-ip.com), licensed CC BY 4.0.
"""
from __future__ import annotations

import ipaddress
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import maxminddb

from app.config import BACKEND_DIR

log = logging.getLogger("zlens.enrichment")

GEO_DB_PATH = BACKEND_DIR / "data" / "dbip-country-lite.mmdb"

# --------------------------------------------------------------------------- country


@lru_cache(maxsize=1)
def _geo_reader(path: Path = GEO_DB_PATH) -> maxminddb.Reader | None:
    try:
        return maxminddb.open_database(str(path))
    except (FileNotFoundError, maxminddb.InvalidDatabaseError):
        log.warning("GeoIP database not found at %s; countries will show as Unknown", path)
        return None


def country_from_ip(ip: str | None) -> str | None:
    """Return an ISO-3166 alpha-2 code, or None (shown as 'Unknown'). Never guesses."""
    if not ip:
        return None
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return None
    if addr.is_private or addr.is_loopback or addr.is_reserved or addr.is_link_local:
        return None
    reader = _geo_reader()
    if reader is None:
        return None
    try:
        record = reader.get(str(addr))
    except ValueError:
        return None
    code = (record or {}).get("country", {}).get("iso_code") if isinstance(record, dict) else None
    return code if isinstance(code, str) and len(code) == 2 else None


# --------------------------------------------------------------------------- bots

_BOT_RE = re.compile(
    r"bot|crawl|spider|slurp|scrape|fetch|monitor|uptime|pingdom|lighthouse|headless|"
    r"phantomjs|puppeteer|playwright|selenium|python-requests|python-urllib|httpx|aiohttp|"
    r"curl/|wget/|go-http-client|java/|okhttp|axios/|node-fetch|facebookexternalhit|"
    r"embedly|preview|whatsapp/|telegrambot|discordbot|bingpreview",
    re.IGNORECASE,
)


def is_bot(user_agent: str | None) -> bool:
    return not user_agent or bool(_BOT_RE.search(user_agent))


# --------------------------------------------------------------------------- user agent


@dataclass(frozen=True)
class ClientInfo:
    device: str  # desktop | mobile | tablet | unknown
    browser: str
    os: str


# Order matters: many browsers include "Chrome" and "Safari" in their UA string,
# so the more specific ones are checked first.
_BROWSERS: list[tuple[str, re.Pattern[str]]] = [
    ("Edge", re.compile(r"Edg(e|A|iOS)?/", re.I)),
    ("Opera", re.compile(r"OPR/|Opera|OPT/", re.I)),
    ("Samsung Internet", re.compile(r"SamsungBrowser/", re.I)),
    ("Yandex", re.compile(r"YaBrowser/", re.I)),
    ("UC Browser", re.compile(r"UCBrowser/", re.I)),
    ("Firefox", re.compile(r"Firefox/|FxiOS/", re.I)),
    ("Chrome", re.compile(r"Chrome/|CriOS/", re.I)),
    ("Safari", re.compile(r"Version/[\d.]+.*Safari/", re.I)),
    ("Internet Explorer", re.compile(r"MSIE |Trident/", re.I)),
]

_OSES: list[tuple[str, re.Pattern[str]]] = [
    ("iOS", re.compile(r"iPhone|iPod", re.I)),
    ("iPadOS", re.compile(r"iPad", re.I)),
    ("Android", re.compile(r"Android", re.I)),
    ("ChromeOS", re.compile(r"CrOS", re.I)),
    ("Windows", re.compile(r"Windows", re.I)),
    ("macOS", re.compile(r"Mac OS X|Macintosh", re.I)),
    ("Linux", re.compile(r"Linux", re.I)),
]


def parse_user_agent(user_agent: str | None, screen_width: int | None = None) -> ClientInfo:
    ua = user_agent or ""
    browser = next((name for name, rx in _BROWSERS if rx.search(ua)), "Unknown")
    os_name = next((name for name, rx in _OSES if rx.search(ua)), "Unknown")

    if re.search(r"iPad|Tablet|PlayBook|Silk|Kindle", ua, re.I) or (
        os_name == "Android" and not re.search(r"Mobile", ua, re.I)
    ):
        device = "tablet"
    elif re.search(r"Mobi|iPhone|iPod|Windows Phone|Opera Mini", ua, re.I):
        device = "mobile"
    elif os_name in {"Windows", "macOS", "Linux", "ChromeOS"}:
        # Known limitation: iPadOS 13+ Safari sends a Mac UA, so it is counted as desktop.
        device = "desktop"
    else:
        device = "unknown"

    # Fall back to screen width when the UA was not conclusive.
    if device == "unknown" and screen_width:
        device = "mobile" if screen_width < 768 else "tablet" if screen_width < 1024 else "desktop"
    return ClientInfo(device=device, browser=browser, os=os_name)


# --------------------------------------------------------------------------- traffic source

SEARCH_ENGINES = (
    "google.", "bing.com", "duckduckgo.com", "search.yahoo.", "yahoo.com", "yandex.",
    "baidu.com", "ecosia.org", "search.brave.com", "startpage.com", "naver.com", "seznam.cz",
)
SOCIAL_NETWORKS = (
    "facebook.com", "fb.com", "fb.me", "instagram.com", "t.co", "twitter.com", "x.com",
    "linkedin.com", "lnkd.in", "youtube.com", "youtu.be", "reddit.com", "pinterest.",
    "tiktok.com", "whatsapp.com", "wa.me", "telegram.org", "t.me", "quora.com",
    "threads.net", "snapchat.com", "discord.com", "news.ycombinator.com", "medium.com",
)
_SEARCH_UTM = {"cpc", "ppc", "paid", "paidsearch", "search", "organic", "sem"}
_SOCIAL_UTM = {"social", "social-network", "social-media", "sm", "paid_social", "paidsocial"}


def _domain_matches(host: str, patterns: tuple[str, ...]) -> bool:
    for p in patterns:
        if p.endswith("."):  # e.g. "google." matches google.com, google.co.in, www.google.de
            if host.startswith(p) or f".{p}" in f".{host}":
                return True
        elif host == p or host.endswith("." + p):
            return True
    return False


def _strip_www(host: str) -> str:
    return host[4:] if host.startswith("www.") else host


def is_same_site(host: str | None, site_domain: str) -> bool:
    """True if `host` is the site's domain or one of its subdomains (ignoring www)."""
    if not host:
        return False
    host = _strip_www(host.lower())
    return host == site_domain or host.endswith("." + site_domain)


@dataclass(frozen=True)
class SourceInfo:
    source: str  # direct | search | social | referral
    referrer_domain: str | None


def classify_source(
    referrer: str | None, site_domain: str, page_host: str | None,
    utm_source: str | None = None, utm_medium: str | None = None,
) -> SourceInfo:
    ref_host = (urlsplit(referrer).hostname or "").lower() if referrer else ""
    ref_host = _strip_www(ref_host)
    internal = bool(ref_host) and (
        is_same_site(ref_host, site_domain) or (page_host and _strip_www(page_host.lower()) == ref_host)
    )
    ref_domain = ref_host if ref_host and not internal else None

    # 1. Explicit campaign tags win.
    medium = (utm_medium or "").strip().lower()
    src = (utm_source or "").strip().lower()
    if medium or src:
        if medium in _SEARCH_UTM or _domain_matches(src, SEARCH_ENGINES) or src in {"google", "bing", "duckduckgo", "yahoo"}:
            return SourceInfo("search", ref_domain)
        if medium in _SOCIAL_UTM or _domain_matches(src, SOCIAL_NETWORKS) or src in {
            "facebook", "instagram", "twitter", "x", "linkedin", "youtube", "reddit", "tiktok", "whatsapp",
        }:
            return SourceInfo("social", ref_domain)
        return SourceInfo("referral", ref_domain or src or None)

    # 2. No referrer, or navigation inside the same site -> direct.
    if not ref_domain:
        return SourceInfo("direct", None)
    # 3./4. Known search engines and social networks.
    if _domain_matches(ref_domain, SEARCH_ENGINES):
        return SourceInfo("search", ref_domain)
    if _domain_matches(ref_domain, SOCIAL_NETWORKS):
        return SourceInfo("social", ref_domain)
    # 5. Any other website linking to us.
    return SourceInfo("referral", ref_domain)


# --------------------------------------------------------------------------- URL parsing


@dataclass(frozen=True)
class PageInfo:
    host: str | None
    path: str
    utm_source: str | None
    utm_medium: str | None
    utm_campaign: str | None


def parse_page_url(url: str) -> PageInfo:
    """Keep only the path. Query strings are dropped (they can contain emails, tokens...)
    after extracting UTM campaign tags. Hash routes like '#/pricing' are kept for SPAs."""
    parts = urlsplit(url)
    path = parts.path or "/"
    if parts.fragment.startswith("/"):
        path = path.rstrip("/") + "/#" + parts.fragment
    if len(path) > 1 and path.endswith("/") and "#" not in path:
        path = path.rstrip("/")  # "/pricing/" and "/pricing" are the same page
    qs = parse_qs(parts.query)

    def first(key: str) -> str | None:
        vals = qs.get(key)
        return vals[0][:255] if vals and vals[0] else None

    return PageInfo(
        host=(parts.hostname or None),
        path=path[:2048],
        utm_source=first("utm_source"),
        utm_medium=first("utm_medium"),
        utm_campaign=first("utm_campaign"),
    )
