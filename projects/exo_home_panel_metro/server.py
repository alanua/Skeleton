#!/usr/bin/env python3
"""Same-origin static server and normalized Open-Meteo weather adapter."""
import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent
API_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_SECONDS, CACHE_TTL_SECONDS, STALE_TTL_SECONDS = 7, 600, 3600
NEWS_TIMEOUT_SECONDS, NEWS_CACHE_TTL_SECONDS, MAX_FEED_BYTES = 7, 600, 1024 * 1024
MAX_ITEMS_PER_FEED, MAX_TITLE_CHARS, MAX_DESCRIPTION_CHARS = 40, 240, 280
FEEDS = (
    ("Україна", "Українська правда", "https://www.pravda.com.ua/rss/view_mainnews/", "uk"),
    ("Німеччина", "DW", "https://rss.dw.com/rdf/rss-en-ger", "en"),
    ("Київ", "LIGA.net", "https://news.liga.net/ua/capital/rss.xml", "uk"),
    ("Технології", "LIGA.Tech", "https://tech.liga.net/ua/all/rss.xml", "uk"),
    ("Технології", "DW Science", "https://rss.dw.com/xml/rss_en_science", "en"),
    ("Технології", "WIRED", "https://www.wired.com/feed/rss", "en"),
    ("Культура", "РБК-Україна", "https://www.rbc.ua/static/rss/ukrnet.culture.ukr.rss.xml", "uk"),
)
NEWS_CATEGORIES = ("Україна", "Німеччина", "Київ", "Технології", "Культура")
_SPACE = re.compile(r"\s+")
_TAG = re.compile(r"<[^>]*>")
_TRACKING = re.compile(r"^(utm_[a-z]+|fbclid|gclid)$", re.I)
WMO = {
    0: ("Ясно", "clear"), 1: ("Переважно ясно", "clear"), 2: ("Мінлива хмарність", "cloudy"), 3: ("Хмарно", "cloudy"),
    45: ("Туман", "fog"), 48: ("Туман", "fog"), 51: ("Мряка", "rain"), 53: ("Мряка", "rain"), 55: ("Сильна мряка", "rain"),
    56: ("Крижана мряка", "rain"), 57: ("Крижана мряка", "rain"), 61: ("Дощ", "rain"), 63: ("Дощ", "rain"),
    65: ("Сильний дощ", "rain"), 66: ("Крижаний дощ", "rain"), 67: ("Крижаний дощ", "rain"),
    71: ("Сніг", "snow"), 73: ("Сніг", "snow"), 75: ("Сильний сніг", "snow"), 77: ("Сніг", "snow"),
    80: ("Злива", "rain"), 81: ("Злива", "rain"), 82: ("Сильна злива", "rain"), 85: ("Снігова злива", "snow"),
    86: ("Снігова злива", "snow"), 95: ("Гроза", "storm"), 96: ("Гроза з градом", "storm"), 99: ("Гроза з градом", "storm")}

def _required_number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)): raise ValueError("missing or malformed " + name)
    return value

def _optional_number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None

def _time(value):
    return value[11:16] if isinstance(value, str) and len(value) >= 16 else None

def _direction(degrees):
    if not isinstance(degrees, (int, float)): return None
    labels = ["Пн", "Пн-Сх", "Сх", "Пд-Сх", "Пд", "Пд-Зх", "Зх", "Пн-Зх"]
    return labels[int((degrees + 22.5) % 360 / 45)]

def normalize(payload, fetched_at=None):
    current = payload.get("current") if isinstance(payload, dict) else None
    daily = payload.get("daily") if isinstance(payload, dict) else None
    hourly = payload.get("hourly") if isinstance(payload, dict) else None
    if not isinstance(current, dict) or not isinstance(daily, dict) or not isinstance(hourly, dict): raise ValueError("missing weather sections")
    temperature = _required_number(current.get("temperature_2m"), "temperature")
    code = current.get("weather_code")
    if not isinstance(code, int): raise ValueError("missing or malformed weather code")
    times, temps = hourly.get("time"), hourly.get("temperature_2m")
    if not isinstance(times, list) or not isinstance(temps, list): raise ValueError("missing hourly forecast")
    future = []
    for stamp, value in zip(times, temps):
        if isinstance(stamp, str) and stamp > current.get("time", "") and isinstance(value, (int, float)): future.append("%s %s°" % (_time(stamp), round(value)))
        if len(future) == 5: break
    label, icon = WMO.get(code, ("Невідомий стан", "cloudy"))
    sunrise, sunset = daily.get("sunrise", []), daily.get("sunset", [])
    return {"timestamp": fetched_at or int(time.time()), "provenance": "Open-Meteo", "stale": False, "weather": {
        "temperature_c": temperature, "apparent_temperature_c": _optional_number(current.get("apparent_temperature")),
        "humidity_percent": _optional_number(current.get("relative_humidity_2m")),
        "precipitation_probability_percent": _optional_number(current.get("precipitation_probability")),
        "cloud_cover_percent": _optional_number(current.get("cloud_cover")), "wind_speed_kmh": _optional_number(current.get("wind_speed_10m")),
        "wind_direction": _direction(current.get("wind_direction_10m")), "condition_code": code, "condition_label": label, "icon": icon,
        "sunrise_local": _time(sunrise[0]) if isinstance(sunrise, list) and sunrise else None,
        "sunset_local": _time(sunset[0]) if isinstance(sunset, list) and sunset else None,
        "moon_phase": None, "next_five_hourly": future}}

class WeatherAdapter:
    def __init__(self, opener=urlopen, clock=time.time):
        self.opener, self.clock, self._cache, self._lock = opener, clock, None, threading.Lock()
    def _fetch(self):
        latitude, longitude = os.environ.get("EXO_LATITUDE"), os.environ.get("EXO_LONGITUDE")
        if not latitude or not longitude: raise RuntimeError("EXO_LATITUDE and EXO_LONGITUDE are required")
        params = {"latitude": latitude, "longitude": longitude, "timezone": "auto", "forecast_days": 2,
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation_probability,cloud_cover,weather_code,wind_speed_10m,wind_direction_10m",
            "hourly": "temperature_2m", "daily": "sunrise,sunset"}
        with self.opener(API_URL + "?" + urlencode(params), timeout=TIMEOUT_SECONDS) as response: raw = response.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024: raise ValueError("provider response too large")
        return normalize(json.loads(raw.decode("utf-8")), int(self.clock()))
    def get(self):
        now = self.clock()
        with self._lock:
            if self._cache and now - self._cache[0] <= CACHE_TTL_SECONDS: return self._cache[1]
            try:
                result = self._fetch(); self._cache = (now, result); return result
            except Exception:
                if self._cache and now - self._cache[0] <= STALE_TTL_SECONDS:
                    stale = json.loads(json.dumps(self._cache[1])); stale["stale"] = True; return stale
                raise

def _text(value, limit):
    value = _SPACE.sub(" ", _TAG.sub(" ", value or "")).strip()
    return value[:limit].rstrip()

def _child_text(node, names):
    for child in list(node):
        if child.tag.rsplit("}", 1)[-1].lower() in names and child.text:
            return child.text
    return ""

def _canonical_link(link):
    try:
        parts = urlsplit(_text(link, 2048))
        if parts.scheme not in ("http", "https") or not parts.netloc: return ""
        query = "&".join(piece for piece in parts.query.split("&") if piece and not _TRACKING.match(piece.split("=", 1)[0]))
        path = parts.path.rstrip("/") or "/"
        return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, query, ""))
    except ValueError:
        return ""

def _timestamp(value):
    value = _text(value, 128)
    if not value: return None
    try:
        from email.utils import parsedate_to_datetime
        parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is None: parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except (TypeError, ValueError, OverflowError):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None: parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        except ValueError:
            return None

def parse_feed(raw, feed, fetched_at):
    if not isinstance(raw, bytes) or len(raw) > MAX_FEED_BYTES: raise ValueError("feed response too large")
    head = raw[:4096].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in head: raise ValueError("DTD and entities are not allowed")
    try: root = ElementTree.fromstring(raw)
    except ElementTree.ParseError as error: raise ValueError("malformed feed XML") from error
    category, source, _url, language = feed
    items = []
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1].lower() != "item": continue
        title = _text(_child_text(node, ("title",)), MAX_TITLE_CHARS)
        link = _canonical_link(_child_text(node, ("link",)))
        if not title or not link: continue
        description = _text(_child_text(node, ("description", "encoded", "summary")), MAX_DESCRIPTION_CHARS)
        published = _timestamp(_child_text(node, ("pubdate", "date", "published", "updated")))
        items.append({"title": title, "description": description, "link": link, "published_at": published,
            "category": category, "source": source, "language": language, "translated": False,
            "feed_fetched_at": fetched_at})
        if len(items) >= MAX_ITEMS_PER_FEED: break
    if not items: raise ValueError("feed contains no valid items")
    return items

class NewsAdapter:
    def __init__(self, opener=urlopen, clock=time.time, translator=None, feeds=FEEDS):
        self.opener, self.clock, self.translator, self.feeds = opener, clock, translator, feeds
        self._cache, self._lock = {}, threading.Lock()
    def _fetch_feed(self, feed):
        request = Request(feed[2], headers={"User-Agent": "EXO-Metro-News/2.0", "Accept": "application/rss+xml, application/xml, text/xml"})
        with self.opener(request, timeout=NEWS_TIMEOUT_SECONDS) as response: raw = response.read(MAX_FEED_BYTES + 1)
        if len(raw) > MAX_FEED_BYTES: raise ValueError("feed response too large")
        fetched_at = int(self.clock())
        return parse_feed(raw, feed, fetched_at), fetched_at
    def _feed_items(self, feed, now):
        key = feed[2]; cached = self._cache.get(key)
        if cached and now - cached[0] <= NEWS_CACHE_TTL_SECONDS: return cached[1], False, None
        try:
            items, fetched_at = self._fetch_feed(feed); self._cache[key] = (fetched_at, items)
            return items, False, None
        except Exception as error:
            if cached: return cached[1], True, str(error)
            return [], False, str(error)
    def _translate(self, item):
        if item["language"] != "en" or not self.translator: return item
        try:
            translated = self.translator(item["title"], item["description"], item["source"])
            title = _text(translated.get("title") if isinstance(translated, dict) else "", MAX_TITLE_CHARS)
            description = _text(translated.get("description") if isinstance(translated, dict) else "", MAX_DESCRIPTION_CHARS)
            if not title: return item
            result = dict(item); result.update({"title": title, "description": description, "language": "uk", "translated": True})
            return result
        except Exception:
            return item
    def get(self, category):
        if category not in NEWS_CATEGORIES: raise ValueError("unknown news category")
        now = self.clock(); collected, failures, stale = [], [], False
        with self._lock:
            for feed in self.feeds:
                if feed[0] != category: continue
                items, is_stale, error = self._feed_items(feed, now)
                collected.extend(items); stale = stale or is_stale
                if error: failures.append({"source": feed[1], "error": error, "cached": bool(items)})
        unique, seen_links, seen_titles = [], set(), set()
        collected.sort(key=lambda item: item["published_at"] or "", reverse=True)
        for item in collected:
            title_key = _SPACE.sub(" ", item["title"]).strip().casefold()
            if item["link"] in seen_links or title_key in seen_titles: continue
            seen_links.add(item["link"]); seen_titles.add(title_key); unique.append(self._translate(item))
            if len(unique) == 3: break
        freshest = max((item["feed_fetched_at"] for item in collected), default=None)
        return {"category": category, "categories": list(NEWS_CATEGORIES), "items": unique, "fetched_at": freshest,
            "stale": stale, "partial": bool(failures), "failures": failures}

def configured_translator(opener=urlopen):
    endpoint = os.environ.get("EXO_TRANSLATION_ADAPTER_URL", "").strip()
    if not endpoint: return None
    parsed = urlsplit(endpoint)
    if parsed.scheme not in ("http", "https") or not parsed.netloc: raise ValueError("invalid EXO_TRANSLATION_ADAPTER_URL")
    def translate(title, description, source):
        payload = json.dumps({"source_language": "en", "target_language": "uk", "title": title,
            "description": description, "source": source}, ensure_ascii=False).encode("utf-8")
        request = Request(endpoint, data=payload, headers={"Content-Type": "application/json", "Accept": "application/json"}, method="POST")
        with opener(request, timeout=NEWS_TIMEOUT_SECONDS) as response: raw = response.read(64 * 1024 + 1)
        if len(raw) > 64 * 1024: raise ValueError("translation response too large")
        result = json.loads(raw.decode("utf-8"))
        if not isinstance(result, dict): raise ValueError("malformed translation response")
        return result
    return translate

ADAPTER = WeatherAdapter()
NEWS_ADAPTER = NewsAdapter(translator=configured_translator())
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs): super().__init__(*args, directory=str(ROOT), **kwargs)
    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path not in ("/api/weather", "/api/news"): return super().do_GET()
        try:
            if path == "/api/weather": result = ADAPTER.get()
            else:
                category = parse_qs(query).get("category", [NEWS_CATEGORIES[0]])[0]
                result = NEWS_ADAPTER.get(category)
            body, status = json.dumps(result, ensure_ascii=False).encode(), 200
        except Exception as error:
            kind = "weather" if path == "/api/weather" else "news"
            body, status = json.dumps({"error": kind + "_unavailable", "detail": str(error)}).encode(), 503
        self.send_response(status); self.send_header("Content-Type", "application/json; charset=utf-8"); self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

def main():
    host, port = os.environ.get("EXO_BIND", "0.0.0.0"), int(os.environ.get("EXO_PORT", "8080"))
    print("EXO Metro listening on http://%s:%s" % (host, port)); ThreadingHTTPServer((host, port), Handler).serve_forever()
if __name__ == "__main__": main()
