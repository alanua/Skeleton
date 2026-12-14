"""Bounded, server-side adapter for the public Suspilne news feed.

The Metro client should request the same-origin JSON produced by this adapter;
it must never fetch or parse the publisher feed in the browser.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import html
from html.parser import HTMLParser
import socket
import threading
import time
from typing import Callable, Mapping
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


SUSPILNE_FEED_URL = "https://suspilne.media/rss/all.rss"
DEFAULT_TIMEOUT_SECONDS = 4.0
DEFAULT_MAX_BYTES = 512 * 1024
DEFAULT_CACHE_SECONDS = 300
DEFAULT_STALE_SECONDS = 3600


class FeedError(RuntimeError):
    """The upstream response cannot safely be used as a news feed."""


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        raise FeedError("feed redirects are not accepted")


def _publisher_url(value: str) -> str | None:
    try:
        parsed = urllib.parse.urlsplit(value.strip())
    except ValueError:
        return None
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme != "https" or not (host == "suspilne.media" or host.endswith(".suspilne.media")):
        return None
    return urllib.parse.urlunsplit(("https", parsed.netloc, parsed.path or "/", parsed.query, ""))


def _short_text(value: str, limit: int = 240) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(html.unescape(value or ""))
    except Exception:
        return ""
    text = " ".join("".join(parser.parts).split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _date(value: str) -> datetime | None:
    value = value.strip()
    if not value:
        return None
    try:
        result = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        try:
            result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)


def _child_text(element: ET.Element, names: tuple[str, ...]) -> str:
    for child in element:
        if child.tag.rsplit("}", 1)[-1].lower() in names and child.text:
            return child.text.strip()
    return ""


def parse_feed(document: bytes) -> list[dict[str, str]]:
    """Validate RSS/Atom XML and return at most three newest unique items."""
    if not document or b"<!DOCTYPE" in document.upper() or b"<!ENTITY" in document.upper():
        raise FeedError("feed is empty or contains forbidden XML declarations")
    try:
        root = ET.fromstring(document)
    except ET.ParseError as exc:
        raise FeedError("feed is not valid XML") from exc
    kind = root.tag.rsplit("}", 1)[-1].lower()
    if kind not in {"rss", "feed"}:
        raise FeedError("document is neither RSS nor Atom")
    entries = [node for node in root.iter() if node.tag.rsplit("}", 1)[-1].lower() in {"item", "entry"}]
    parsed: list[tuple[datetime, int, dict[str, str]]] = []
    seen: set[str] = set()
    for index, entry in enumerate(entries):
        title = _short_text(_child_text(entry, ("title",)), 180)
        description = _short_text(_child_text(entry, ("description", "summary", "content")))
        category = _short_text(_child_text(entry, ("category",)), 80) or "Новини"
        if category == "Новини":
            for child in entry:
                if child.tag.rsplit("}", 1)[-1].lower() == "category" and child.attrib.get("term"):
                    category = _short_text(child.attrib["term"], 80) or category
                    break
        link = _child_text(entry, ("link",))
        if not link:
            for child in entry:
                if child.tag.rsplit("}", 1)[-1].lower() == "link" and child.attrib.get("href"):
                    link = child.attrib["href"]
                    break
        link = _publisher_url(link) or ""
        published = _date(_child_text(entry, ("pubdate", "published", "updated", "date")))
        identity = link or _child_text(entry, ("guid", "id"))
        if not title or not link or not identity or identity in seen:
            continue
        seen.add(identity)
        stamp = published or datetime.min.replace(tzinfo=timezone.utc)
        parsed.append((stamp, index, {
            "title": title,
            "description": description,
            "category": category,
            "url": link,
            "published_at": published.isoformat().replace("+00:00", "Z") if published else "",
        }))
    parsed.sort(key=lambda row: (row[0], -row[1]), reverse=True)
    return [row[2] for row in parsed[:3]]


def fetch_feed(
    url: str = SUSPILNE_FEED_URL,
    *,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> bytes:
    """Fetch one fixed HTTPS publisher URL with time and size bounds."""
    if url != SUSPILNE_FEED_URL:
        raise FeedError("unexpected feed URL")
    request = urllib.request.Request(url, headers={
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9",
        "User-Agent": "Skeleton-Suspilne-Feed/1.0",
    })
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(request, timeout=timeout_seconds) as response:
            if getattr(response, "status", 200) != 200:
                raise FeedError("feed returned a non-success status")
            content_type = response.headers.get_content_type().lower()
            if content_type not in {"application/rss+xml", "application/atom+xml", "application/xml", "text/xml"}:
                raise FeedError("feed returned a non-XML content type")
            data = response.read(max_bytes + 1)
    except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
        raise FeedError("feed is unavailable") from exc
    if len(data) > max_bytes:
        raise FeedError("feed exceeds the response size limit")
    return data


@dataclass(frozen=True)
class _CacheEntry:
    items: tuple[Mapping[str, str], ...]
    fetched_at: float


class SuspilneNewsAdapter:
    """Thread-safe cache and freshness policy around the feed parser."""

    def __init__(
        self,
        *,
        fetcher: Callable[[], bytes] = fetch_feed,
        clock: Callable[[], float] = time.time,
        cache_seconds: int = DEFAULT_CACHE_SECONDS,
        stale_seconds: int = DEFAULT_STALE_SECONDS,
    ) -> None:
        self._fetcher = fetcher
        self._clock = clock
        self._cache_seconds = cache_seconds
        self._stale_seconds = stale_seconds
        self._cache: _CacheEntry | None = None
        self._lock = threading.Lock()

    def latest(self) -> dict[str, object]:
        """Return a JSON-serializable same-origin response for the Metro tile."""
        with self._lock:
            now = self._clock()
            if self._cache and now - self._cache.fetched_at < self._cache_seconds:
                return self._response("cached", self._cache, now)
            try:
                items = tuple(parse_feed(self._fetcher()))
                if not items:
                    raise FeedError("feed contains no usable publisher items")
                self._cache = _CacheEntry(items, now)
                return self._response("fresh", self._cache, now)
            except (FeedError, urllib.error.URLError, TimeoutError, socket.timeout, OSError):
                if self._cache and now - self._cache.fetched_at <= self._stale_seconds:
                    return self._response("stale", self._cache, now)
                return {
                    "source": "Суспільне Новини",
                    "source_url": "https://suspilne.media/",
                    "status": "unavailable",
                    "items": [],
                    "fetched_at": None,
                    "age_seconds": None,
                    "fresh_for_seconds": self._cache_seconds,
                }

    def _response(self, status: str, entry: _CacheEntry, now: float) -> dict[str, object]:
        return {
            "source": "Суспільне Новини",
            "source_url": "https://suspilne.media/",
            "status": status,
            "items": [dict(item) for item in entry.items],
            "fetched_at": datetime.fromtimestamp(entry.fetched_at, timezone.utc).isoformat().replace("+00:00", "Z"),
            "age_seconds": max(0, int(now - entry.fetched_at)),
            "fresh_for_seconds": self._cache_seconds,
        }
