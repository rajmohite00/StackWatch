"""SSRF-guarded website route discovery for bulk monitor setup."""

from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from app.core.errors import ValidationFailedError
from app.core.http_client import safe_target_client
from app.core.netguard import resolve_and_check

_MAX_REDIRECTS = 3
_MAX_DISCOVERY_BYTES = 524_288  # 512 KB
_MAX_SITEMAP_INDEX_FETCHES = 2
_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.IGNORECASE)
_ASSET_EXTENSIONS = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".svg",
        ".webp",
        ".avif",
        ".ico",
        ".css",
        ".js",
        ".mjs",
        ".cjs",
        ".woff",
        ".woff2",
        ".ttf",
        ".eot",
        ".otf",
        ".map",
        ".pdf",
        ".zip",
        ".gz",
        ".tar",
        ".mp4",
        ".webm",
        ".mp3",
        ".wav",
        ".xml",
    }
)


@dataclass(frozen=True, slots=True)
class DiscoveredCandidate:
    """Single website URL candidate discovered during scan."""

    name: str
    url: str
    path: str
    source: str
    already_monitored: bool


class _LinkExtractor(HTMLParser):
    """Lightweight HTML parser collecting anchor href attributes."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        for key, value in attrs:
            if key.lower() == "href" and value:
                self.hrefs.append(value.strip())
                break


def canonicalize_url(raw_url: str) -> str:
    """Normalize scheme/host casing, strip fragment, and trim redundant trailing slash."""
    parts = urlsplit(raw_url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port = parts.port
    default_port = (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    netloc = host if (port is None or default_port) else f"{host}:{port}"
    path = parts.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    return urlunsplit((scheme, netloc, path, parts.query, ""))


def _is_ignored_path(path: str) -> bool:
    lower = path.lower()
    if lower.startswith("/_next/") or lower.startswith("/static/"):
        return True
    dot_idx = lower.rfind(".")
    slash_idx = lower.rfind("/")
    if dot_idx > slash_idx:
        ext = lower[dot_idx:]
        if ext in _ASSET_EXTENSIONS:
            return True
    return False


def derive_monitor_name(url: str) -> str:
    """Generate a readable default monitor name (<= 80 chars) from a URL path."""
    parts = urlsplit(url)
    path = (parts.path or "/").strip("/")
    if not path:
        return f"{parts.hostname or 'Home'} Home"[:80] if parts.query else "Home"
    cleaned = re.sub(r"[-_/]+", " ", path).strip()
    title = " ".join(word.capitalize() for word in cleaned.split()) or "Page"
    return title[:80]


def _read_capped_text(resp: httpx.Response) -> str:
    buf = bytearray()
    for chunk in resp.iter_bytes():
        remaining = _MAX_DISCOVERY_BYTES - len(buf)
        if remaining <= 0:
            break
        buf.extend(chunk[:remaining])
    encoding = resp.encoding or "utf-8"
    return bytes(buf).decode(encoding, errors="replace")


def _safe_fetch_text(
    url: str,
    *,
    allow_private: bool,
    user_agent: str,
    timeout_s: float = 6.0,
) -> tuple[str, str, str]:
    """Fetch text from URL using SSRF-guarded pinned-IP client and redirect revalidation."""
    current_url = url.strip()
    headers = {
        "User-Agent": user_agent,
        "Accept": "text/html,application/xhtml+xml,application/xml,*/*",
    }
    for hop in range(_MAX_REDIRECTS + 1):
        resolved = resolve_and_check(current_url, allow_private=allow_private)
        with (
            safe_target_client(resolved, timeout_s=timeout_s) as client,
            client.stream("GET", current_url, headers=headers) as resp,
        ):
            if resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get("Location")
                if not location or hop >= _MAX_REDIRECTS:
                    raise ValidationFailedError(
                        message="Too many redirects while scanning target website."
                    )
                current_url = urljoin(current_url, location)
                continue
            if resp.status_code >= 400:
                raise ValidationFailedError(
                    message=f"Target website returned HTTP {resp.status_code} during scan."
                )
            content_type = (resp.headers.get("Content-Type") or "").lower()
            text = _read_capped_text(resp)
            return current_url, content_type, text

    raise ValidationFailedError(message="Unable to scan target website.")


def extract_html_urls(
    html_text: str,
    *,
    base_url: str,
    origin_scheme: str,
    origin_netloc: str,
) -> list[str]:
    """Extract same-origin HTTP(S) page URLs from anchor tags in HTML."""
    parser = _LinkExtractor()
    parser.feed(html_text)
    parser.close()

    found: list[str] = []
    for raw_href in parser.hrefs:
        lower_href = raw_href.lower()
        if (
            not raw_href
            or raw_href.startswith("#")
            or lower_href.startswith(("mailto:", "tel:", "javascript:", "data:"))
        ):
            continue
        absolute = urljoin(base_url, raw_href)
        parts = urlsplit(absolute)
        if parts.scheme.lower() not in ("http", "https"):
            continue
        normalized = canonicalize_url(absolute)
        norm_parts = urlsplit(normalized)
        if norm_parts.scheme != origin_scheme or norm_parts.netloc != origin_netloc:
            continue
        if _is_ignored_path(norm_parts.path or "/"):
            continue
        found.append(normalized)
    return found


def extract_sitemap_urls(
    xml_text: str,
    *,
    origin_scheme: str,
    origin_netloc: str,
) -> tuple[list[str], list[str]]:
    """Extract same-origin page URLs and nested sitemap URLs from sitemap XML."""
    page_urls: list[str] = []
    nested_sitemaps: list[str] = []
    for raw_loc in _LOC_RE.findall(xml_text):
        parts = urlsplit(raw_loc.strip())
        if parts.scheme.lower() not in ("http", "https"):
            continue
        normalized = canonicalize_url(raw_loc.strip())
        norm_parts = urlsplit(normalized)
        if norm_parts.scheme != origin_scheme or norm_parts.netloc != origin_netloc:
            continue
        if (norm_parts.path or "").lower().endswith(".xml"):
            nested_sitemaps.append(normalized)
            continue
        if _is_ignored_path(norm_parts.path or "/"):
            continue
        page_urls.append(normalized)
    return page_urls, nested_sitemaps


def discover_monitor_candidates(
    seed_url: str,
    *,
    existing_urls: set[str],
    max_pages: int,
    allow_private: bool,
    user_agent: str,
) -> tuple[str, str, list[DiscoveredCandidate]]:
    """Scan a target website's landing page and sitemap for monitorable page URLs."""
    # Always validate seed URL upfront so BlockedTargetError propagates immediately.
    resolve_and_check(seed_url.strip(), allow_private=allow_private)

    try:
        final_url, content_type, body_text = _safe_fetch_text(
            seed_url.strip(),
            allow_private=allow_private,
            user_agent=user_agent,
        )
    except (httpx.HTTPError, OSError) as exc:
        raise ValidationFailedError(
            message=f"Could not connect to target URL while scanning: {exc}"
        ) from exc

    canonical_final = canonicalize_url(final_url)
    origin_parts = urlsplit(canonical_final)
    origin_scheme = origin_parts.scheme
    origin_netloc = origin_parts.netloc
    root_url = urlunsplit((origin_scheme, origin_netloc, "/", "", ""))

    canonical_existing = {canonicalize_url(u) for u in existing_urls if u.strip()}

    ordered: dict[str, str] = {canonical_final: "seed"}
    ordered.setdefault(root_url, "root")

    if "html" in content_type or not content_type:
        for link in extract_html_urls(
            body_text,
            base_url=canonical_final,
            origin_scheme=origin_scheme,
            origin_netloc=origin_netloc,
        ):
            ordered.setdefault(link, "html")
            if len(ordered) >= max_pages * 2:
                break

    sitemap_hits = 0
    sitemap_root = urlunsplit((origin_scheme, origin_netloc, "/sitemap.xml", "", ""))
    try:
        _surl, _sct, sitemap_xml = _safe_fetch_text(
            sitemap_root,
            allow_private=allow_private,
            user_agent=user_agent,
            timeout_s=4.0,
        )
        pages, nested = extract_sitemap_urls(
            sitemap_xml,
            origin_scheme=origin_scheme,
            origin_netloc=origin_netloc,
        )
        for p in pages:
            ordered.setdefault(p, "sitemap")
            sitemap_hits += 1
        for child_map in nested[:_MAX_SITEMAP_INDEX_FETCHES]:
            if len(ordered) >= max_pages:
                break
            try:
                _cu, _cct, child_xml = _safe_fetch_text(
                    child_map,
                    allow_private=allow_private,
                    user_agent=user_agent,
                    timeout_s=4.0,
                )
                child_pages, _ = extract_sitemap_urls(
                    child_xml,
                    origin_scheme=origin_scheme,
                    origin_netloc=origin_netloc,
                )
                for p in child_pages:
                    ordered.setdefault(p, "sitemap")
                    sitemap_hits += 1
            except (ValidationFailedError, httpx.HTTPError, OSError):
                continue
    except (ValidationFailedError, httpx.HTTPError, OSError):
        pass

    candidates: list[DiscoveredCandidate] = []
    for url_item, source in list(ordered.items())[:max_pages]:
        item_parts = urlsplit(url_item)
        path_display = item_parts.path or "/"
        if item_parts.query:
            path_display = f"{path_display}?{item_parts.query}"
        candidates.append(
            DiscoveredCandidate(
                name=derive_monitor_name(url_item),
                url=url_item,
                path=path_display,
                source=source,
                already_monitored=url_item in canonical_existing,
            )
        )

    summary = f"Discovered {len(candidates)} page(s) from HTML links" + (
        f" and sitemap ({sitemap_hits} sitemap URLs)." if sitemap_hits else "."
    )
    return canonical_final, summary, candidates
