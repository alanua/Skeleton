import importlib.util, json, os, subprocess, unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("metro_server", ROOT / "server.py")
SERVER = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(SERVER)
PAYLOAD = {"current": {"time": "2026-12-14T10:00", "temperature_2m": 4.2, "apparent_temperature": 1.1, "relative_humidity_2m": 81, "precipitation_probability": 40, "cloud_cover": 72, "weather_code": 61, "wind_speed_10m": 18.4, "wind_direction_10m": 44}, "daily": {"sunrise": ["2026-12-14T08:03"], "sunset": ["2026-12-14T15:52"]}, "hourly": {"time": ["2026-12-14T10:00", "2026-12-14T11:00", "2026-12-14T12:00", "2026-12-14T13:00", "2026-12-14T14:00", "2026-12-14T15:00"], "temperature_2m": [4, 5, 6, 6, 5, 4]}}
class Response:
    def __init__(self, value): self.value = json.dumps(value).encode()
    def __enter__(self): return self
    def __exit__(self, *_args): return False
    def read(self, _limit): return self.value
class BytesResponse:
    def __init__(self, value): self.value = value
    def __enter__(self): return self
    def __exit__(self, *_args): return False
    def read(self, _limit): return self.value

def rss(title="Headline", link="https://example.test/story?utm_source=x", description="Short description", stamp="Sun, 14 Dec 2026 10:00:00 GMT"):
    return ('<?xml version="1.0"?><rss version="2.0"><channel><item><title>%s</title><link>%s</link><description><![CDATA[%s]]></description><pubDate>%s</pubDate></item></channel></rss>' % (title, link.replace("&", "&amp;"), description, stamp)).encode()

def rdf(title="RDF headline", link="https://example.test/rdf", description="RDF description"):
    return ('<?xml version="1.0"?><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/"><item rdf:about="%s"><title>%s</title><link>%s</link><description>%s</description><dc:date>2026-12-14T09:00:00Z</dc:date></item></rdf:RDF>' % (link, title, link, description)).encode()
class PanelTests(unittest.TestCase):
    def test_valid_normalization_and_unavailable_moon(self):
        result = SERVER.normalize(PAYLOAD, 123); weather = result["weather"]
        self.assertEqual((result["timestamp"], result["provenance"]), (123, "Open-Meteo"))
        self.assertEqual((weather["icon"], weather["wind_direction"]), ("rain", "Пн-Сх"))
        self.assertEqual(len(weather["next_five_hourly"]), 5); self.assertIsNone(weather["moon_phase"])
    def test_missing_and_malformed_fail_closed(self):
        with self.assertRaises(ValueError): SERVER.normalize({})
        broken = json.loads(json.dumps(PAYLOAD)); broken["current"]["temperature_2m"] = "warm"
        with self.assertRaises(ValueError): SERVER.normalize(broken)
    def test_timeout_without_cache_is_not_fabricated(self):
        adapter = SERVER.WeatherAdapter(lambda *_a, **_k: (_ for _ in ()).throw(TimeoutError()), lambda: 100)
        with patch.dict(os.environ, {"EXO_LATITUDE": "1", "EXO_LONGITUDE": "2"}):
            with self.assertRaises(TimeoutError): adapter.get()
    def test_cache_hit_and_stale_fallback(self):
        now = [100.0]; calls = []
        def opener(_url, timeout=None): calls.append(timeout); return Response(PAYLOAD)
        adapter = SERVER.WeatherAdapter(opener, lambda: now[0])
        with patch.dict(os.environ, {"EXO_LATITUDE": "1", "EXO_LONGITUDE": "2"}):
            first = adapter.get(); now[0] += 1; self.assertIs(first, adapter.get())
            now[0] += SERVER.CACHE_TTL_SECONDS + 1
            adapter.opener = lambda *_a, **_k: (_ for _ in ()).throw(TimeoutError())
            stale = adapter.get()
        self.assertEqual(len(calls), 1); self.assertTrue(stale["stale"])
    def test_es5_xhr_bindings_and_frozen_dark_theme(self):
        html = (ROOT / "index.html").read_text(); app = (ROOT / "app.js").read_text()
        subprocess.run(["node", "--check", str(ROOT / "app.js")], check=True)
        for token in ("const ", "let ", "=>", "fetch(", "type=\"module\""): self.assertNotIn(token, app)
        for node in ("weather-temp", "weather-apparent", "weather-sunrise", "weather-sunset", "weather-humidity", "weather-pop", "weather-cloud", "weather-wind", "weather-direction", "weather-hourly", "weather-icon"):
            self.assertIn('id="' + node + '"', html); self.assertIn('"' + node + '"', app)
        self.assertIn("XMLHttpRequest", app); self.assertIn('class="screen dark"', html)
        self.assertNotIn("theme-toggle", html); self.assertGreaterEqual(html.count("disabled"), 10)
    def test_reference_css_and_geometry_retained(self):
        reference = (ROOT / "reference/EXO_Home_Panel_Metro.html").read_text()
        integrated = (ROOT / "index.html").read_text()
        self.assertIn("Metro v0.5", reference); self.assertIn("width:768px;height:1024px", integrated)
        self.assertEqual(reference.split("</style></head>")[0], integrated.split(".weather-status")[0])
    def test_all_seven_configured_feed_shapes_and_namespaces(self):
        self.assertEqual(len(SERVER.FEEDS), 7)
        for index, feed in enumerate(SERVER.FEEDS):
            raw = rdf("Item %s" % index) if index == 1 else rss("Item %s" % index, "https://example.test/%s" % index)
            item = SERVER.parse_feed(raw, feed, 77)[0]
            self.assertEqual((item["category"], item["source"], item["language"], item["feed_fetched_at"]), (feed[0], feed[1], feed[3], 77))
            self.assertEqual(item["published_at"], "2026-12-14T09:00:00Z" if index == 1 else "2026-12-14T10:00:00Z")
    def test_xml_bounds_malformed_and_unsafe_markup(self):
        with self.assertRaises(ValueError): SERVER.parse_feed(b"<rss><item>", SERVER.FEEDS[0], 1)
        with self.assertRaises(ValueError): SERVER.parse_feed(b'<!DOCTYPE rss [<!ENTITY x "bad">]><rss/>', SERVER.FEEDS[0], 1)
        with self.assertRaises(ValueError): SERVER.parse_feed(b"x" * (SERVER.MAX_FEED_BYTES + 1), SERVER.FEEDS[0], 1)
        item = SERVER.parse_feed(rss("  Safe   title ", description="<b>Short</b>   text"), SERVER.FEEDS[0], 1)[0]
        self.assertEqual(item["title"], "Safe title"); self.assertEqual(item["description"], "Short text")
        self.assertEqual(item["link"], "https://example.test/story")
    def test_news_timeout_isolated_cache_preserved_and_deduplicated(self):
        now = [100.0]; calls = []
        tech = tuple(feed for feed in SERVER.FEEDS if feed[0] == "Технології")
        def opener(request, timeout=None):
            calls.append((request.full_url, timeout))
            if "science" in request.full_url: raise TimeoutError("slow")
            return BytesResponse(rss("Same Headline", "https://example.test/same?utm_medium=rss"))
        adapter = SERVER.NewsAdapter(opener, lambda: now[0], feeds=tech)
        first = adapter.get("Технології")
        self.assertEqual(len(first["items"]), 1); self.assertTrue(first["partial"])
        self.assertEqual(len(calls), 3); self.assertEqual(calls[0][1], SERVER.NEWS_TIMEOUT_SECONDS)
        now[0] += 1; adapter.get("Технології"); self.assertEqual(len(calls), 4)  # only the failed feed retries
        now[0] += SERVER.NEWS_CACHE_TTL_SECONDS + 1
        adapter.opener = lambda *_a, **_k: (_ for _ in ()).throw(TimeoutError("offline"))
        stale = adapter.get("Технології")
        self.assertEqual(len(stale["items"]), 1); self.assertTrue(stale["stale"]); self.assertTrue(stale["partial"])
    def test_category_selection_and_translation_truthfulness(self):
        feed = ("Німеччина", "DW", "https://example.test/dw", "en")
        translated = SERVER.NewsAdapter(lambda *_a, **_k: BytesResponse(rdf()), lambda: 5,
            translator=lambda title, description, source: {"title": "Український заголовок", "description": "Опис"}, feeds=(feed,)).get("Німеччина")["items"][0]
        self.assertTrue(translated["translated"]); self.assertEqual((translated["language"], translated["title"]), ("uk", "Український заголовок"))
        original = SERVER.NewsAdapter(lambda *_a, **_k: BytesResponse(rdf()), lambda: 5,
            translator=lambda *_args: (_ for _ in ()).throw(RuntimeError("failed")), feeds=(feed,)).get("Німеччина")["items"][0]
        self.assertFalse(original["translated"]); self.assertEqual((original["language"], original["title"]), ("en", "RDF headline"))
        with self.assertRaises(ValueError): SERVER.NewsAdapter(feeds=()).get("Не категорія")
    def test_news_es5_same_origin_text_bindings(self):
        html = (ROOT / "index.html").read_text(); app = (ROOT / "app.js").read_text()
        self.assertIn('id="news-items"', html); self.assertIn('id="news-status"', html)
        self.assertIn('"/api/news?category="', app); self.assertIn("textContent", app); self.assertNotIn("fetch(", app)
        self.assertIn("оригінал англійською", app); self.assertIn("перекладено українською", app)
if __name__ == "__main__": unittest.main()
