#!/usr/bin/env python3
"""Same-origin static server and normalized Open-Meteo weather adapter."""
import json
import os
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
API_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_SECONDS, CACHE_TTL_SECONDS, STALE_TTL_SECONDS = 7, 600, 3600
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

ADAPTER = WeatherAdapter()
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs): super().__init__(*args, directory=str(ROOT), **kwargs)
    def do_GET(self):
        if self.path.split("?", 1)[0] != "/api/weather": return super().do_GET()
        try: body, status = json.dumps(ADAPTER.get(), ensure_ascii=False).encode(), 200
        except Exception as error: body, status = json.dumps({"error": "weather_unavailable", "detail": str(error)}).encode(), 503
        self.send_response(status); self.send_header("Content-Type", "application/json; charset=utf-8"); self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

def main():
    host, port = os.environ.get("EXO_BIND", "0.0.0.0"), int(os.environ.get("EXO_PORT", "8080"))
    print("EXO Metro listening on http://%s:%s" % (host, port)); ThreadingHTTPServer((host, port), Handler).serve_forever()
if __name__ == "__main__": main()
