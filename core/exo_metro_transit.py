"""Read-only VBB transit projection for the EXO Metro home panel.

Route names, stop identifiers and household timing rules are runtime input.  This
module deliberately contains no private defaults and has no Home Assistant write
surface.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import threading
import time
from typing import Any, Callable, Mapping
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


VBB_BASE_URL = "https://v6.vbb.transport.rest"
PROVIDER = {"id": "vbb-transport-rest-v6", "label": "VBB", "url": VBB_BASE_URL}
SAME_ORIGIN_PATH = "/panel-data/transit.json"
CACHE_SECONDS = 60


class TransitConfigError(ValueError):
    pass


class TransitUnavailable(RuntimeError):
    pass


def _nonempty(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TransitConfigError("%s must be a non-empty string" % name)
    return value.strip()


def validate_config(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Validate the complete private routing contract; never fill route facts."""
    if not isinstance(raw, Mapping):
        raise TransitConfigError("transit config must be an object")
    origin = raw.get("origin")
    if not isinstance(origin, Mapping) or not (origin.get("stop_id") or origin.get("stop_query")):
        raise TransitConfigError("origin.stop_id or origin.stop_query is required")
    walk = raw.get("home_walk")
    if not isinstance(walk, Mapping):
        raise TransitConfigError("home_walk is required")
    walk_minutes = walk.get("minutes")
    if isinstance(walk_minutes, bool) or not isinstance(walk_minutes, int) or walk_minutes < 0:
        raise TransitConfigError("home_walk.minutes must be a non-negative integer")
    _nonempty(walk.get("label"), "home_walk.label")
    destinations = raw.get("destinations")
    if not isinstance(destinations, list) or not destinations:
        raise TransitConfigError("destinations must be a non-empty list")
    normalized_destinations = []
    seen = set()
    for index, destination in enumerate(destinations):
        if not isinstance(destination, Mapping):
            raise TransitConfigError("destination must be an object")
        key = _nonempty(destination.get("key"), "destinations[%d].key" % index)
        if key in seen:
            raise TransitConfigError("destination keys must be unique")
        seen.add(key)
        _nonempty(destination.get("label"), "destinations[%d].label" % index)
        if not (destination.get("stop_id") or destination.get("stop_query")):
            raise TransitConfigError("destination stop_id or stop_query is required")
        windows = destination.get("arrival_windows")
        if not isinstance(windows, list) or not windows:
            raise TransitConfigError("destination arrival_windows are required")
        for window in windows:
            _parse_clock(_nonempty(window, "arrival window"))
        normalized_destinations.append(dict(destination))
    calendar = raw.get("calendar")
    if not isinstance(calendar, Mapping):
        raise TransitConfigError("calendar is required")
    weekdays = calendar.get("weekdays")
    exceptions = calendar.get("exceptions")
    if not isinstance(weekdays, list) or any(type(day) is not int or day < 0 or day > 6 for day in weekdays):
        raise TransitConfigError("calendar.weekdays must contain integers 0..6")
    if not isinstance(exceptions, Mapping) or any(type(value) is not bool for value in exceptions.values()):
        raise TransitConfigError("calendar.exceptions must be an object of ISO dates to booleans")
    for date_text in exceptions:
        try:
            datetime.strptime(date_text, "%Y-%m-%d")
        except ValueError as exc:
            raise TransitConfigError("invalid calendar exception date") from exc
    if type(raw.get("prefer_tram")) is not bool:
        raise TransitConfigError("prefer_tram must be boolean")
    result = dict(raw)
    result["origin"] = dict(origin)
    result["home_walk"] = dict(walk)
    result["destinations"] = normalized_destinations
    result["calendar"] = {"weekdays": list(weekdays), "exceptions": dict(exceptions)}
    return result


def _parse_clock(value: str) -> tuple[int, int]:
    try:
        parsed = datetime.strptime(value, "%H:%M")
    except ValueError as exc:
        raise TransitConfigError("arrival windows must use HH:MM") from exc
    return parsed.hour, parsed.minute


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _epoch_ms(value: datetime) -> int:
    return int(value.timestamp() * 1000)


class VbbClient:
    def __init__(self, *, timeout_seconds: float = 4.0, opener: Callable[..., Any] = urlopen) -> None:
        if timeout_seconds <= 0 or timeout_seconds > 15:
            raise ValueError("timeout_seconds must be in (0, 15]")
        self.timeout_seconds = timeout_seconds
        self._opener = opener

    def get(self, path: str, params: Mapping[str, Any]) -> Any:
        url = VBB_BASE_URL + path + "?" + urlencode(params)
        request = Request(url, headers={"Accept": "application/json", "User-Agent": "Skeleton-EXO-Metro/1"})
        try:
            response = self._opener(request, timeout=self.timeout_seconds)
            data = response.read()
            if len(data) > 2_000_000:
                raise TransitUnavailable("VBB response exceeded size limit")
            return json.loads(data.decode("utf-8"))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            raise TransitUnavailable("VBB request failed") from exc

    def resolve_stop(self, spec: Mapping[str, Any]) -> str:
        if spec.get("stop_id"):
            return _nonempty(spec["stop_id"], "stop_id")
        results = self.get("/locations", {"query": spec["stop_query"], "results": 1, "stops": "true", "addresses": "false", "poi": "false", "pretty": "false"})
        if not isinstance(results, list) or not results or not results[0].get("id"):
            raise TransitUnavailable("configured stop could not be resolved")
        return str(results[0]["id"])

    def departures(self, stop_id: str, now: datetime) -> Mapping[str, Any]:
        return self.get("/stops/%s/departures" % quote(stop_id, safe=""), {"when": now.isoformat(), "duration": 90, "results": 12, "remarks": "true", "language": "en", "pretty": "false"})

    def journeys(self, origin: str, destination: str, arrival: datetime) -> Mapping[str, Any]:
        return self.get("/journeys", {"from": origin, "to": destination, "arrival": arrival.isoformat(), "results": 3, "stopovers": "false", "remarks": "true", "startWithWalking": "false", "pretty": "false"})


@dataclass
class _CacheEntry:
    value: dict[str, Any]
    expires_mono: float


class TransitAdapter:
    """Build a truthful panel projection from HA or the public VBB API."""

    def __init__(self, config: Mapping[str, Any], *, client: VbbClient | None = None,
                 ha_reader: Callable[[str], Mapping[str, Any] | None] | None = None,
                 clock: Callable[[], datetime] | None = None,
                 monotonic: Callable[[], float] = time.monotonic) -> None:
        self.config = validate_config(config)
        self.client = client or VbbClient()
        self.ha_reader = ha_reader
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.monotonic = monotonic
        self._cache: _CacheEntry | None = None
        self._lock = threading.Lock()

    def read(self) -> dict[str, Any]:
        now = self.clock()
        mono = self.monotonic()
        with self._lock:
            if self._cache and mono < self._cache.expires_mono:
                return _with_cache_state(self._cache.value, now, True, False)
            try:
                value = self._read_uncached(now)
                self._cache = _CacheEntry(value, mono + CACHE_SECONDS)
                return _with_cache_state(value, now, False, False)
            except Exception as exc:
                if self._cache:
                    return _with_cache_state(self._cache.value, now, True, True, str(exc))
                return unavailable_projection(now, str(exc))

    def _read_uncached(self, now: datetime) -> dict[str, Any]:
        read_path = self.config.get("ha_read_path")
        if read_path and self.ha_reader:
            model = self.ha_reader(_nonempty(read_path, "ha_read_path"))
            if model is not None:
                return _validate_ha_projection(model, now)
        return self._read_vbb(now)

    def _read_vbb(self, now: datetime) -> dict[str, Any]:
        origin = self.client.resolve_stop(self.config["origin"])
        departures_payload = self.client.departures(origin, now)
        departures = [_departure(item, now) for item in departures_payload.get("departures", []) if not item.get("cancelled")]
        departures = [item for item in departures if item is not None and item["departureAt"] >= _epoch_ms(now)]
        routes = []
        active = _calendar_active(self.config["calendar"], now)
        if active:
            for destination in self.config["destinations"]:
                destination_id = self.client.resolve_stop(destination)
                for window in destination["arrival_windows"]:
                    arrival = _window_datetime(now, window)
                    if arrival < now:
                        continue
                    payload = self.client.journeys(origin, destination_id, arrival)
                    for journey in payload.get("journeys", []):
                        route = _journey(journey, destination, self.config["home_walk"], now)
                        if route is not None:
                            routes.append(route)
        routes.sort(key=lambda route: (0 if self.config["prefer_tram"] and route["hasTram"] else 1, route["arrivalAt"]))
        observed_seconds = departures_payload.get("realtimeDataUpdatedAt")
        observed_at = int(observed_seconds * 1000) if isinstance(observed_seconds, (int, float)) else _epoch_ms(now)
        return {"schemaVersion": 1, "available": True, "source": "vbb", "synthetic": False,
                "observedAt": observed_at, "provider": PROVIDER, "departures": departures,
                "routes": routes, "calendarActive": active}

    def handle_same_origin(self, method: str, path: str) -> tuple[int, dict[str, str], bytes]:
        if method != "GET" or path != SAME_ORIGIN_PATH:
            payload = {"available": False, "reason": "not_found"}
            status = 404
        else:
            payload = self.read()
            status = 200 if payload["available"] else 503
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return status, {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"}, body


def _calendar_active(calendar: Mapping[str, Any], now: datetime) -> bool:
    date_key = now.date().isoformat()
    if date_key in calendar["exceptions"]:
        return calendar["exceptions"][date_key]
    return now.weekday() in calendar["weekdays"]


def _window_datetime(now: datetime, value: str) -> datetime:
    hour, minute = _parse_clock(value)
    return now.replace(hour=hour, minute=minute, second=0, microsecond=0)


def _departure(item: Mapping[str, Any], now: datetime) -> dict[str, Any] | None:
    actual = _parse_time(item.get("when"))
    planned = _parse_time(item.get("plannedWhen"))
    chosen = actual or planned
    line = item.get("line") or {}
    if chosen is None or not line.get("name") or not item.get("direction"):
        return None
    delay = item.get("delay") if isinstance(item.get("delay"), int) else None
    return {"kind": "departure", "line": str(line["name"]), "destination": str(item["direction"]),
            "product": line.get("product") or "unknown", "badge": _badge(line.get("product")),
            "departureAt": _epoch_ms(chosen), "plannedDepartureAt": _epoch_ms(planned) if planned else None,
            "timing": "realtime" if actual is not None and delay is not None else "planned",
            "delaySeconds": delay, "platform": item.get("platform"),
            "plannedPlatform": item.get("plannedPlatform")}


def _journey(journey: Mapping[str, Any], destination: Mapping[str, Any], walk: Mapping[str, Any], now: datetime) -> dict[str, Any] | None:
    raw_legs = journey.get("legs")
    if not isinstance(raw_legs, list) or not raw_legs:
        return None
    legs = []
    previous_arrival = None
    cancelled = False
    for raw in raw_legs:
        if raw.get("cancelled"):
            cancelled = True
            break
        departure = _parse_time(raw.get("departure")) or _parse_time(raw.get("plannedDeparture"))
        arrival = _parse_time(raw.get("arrival")) or _parse_time(raw.get("plannedArrival"))
        if departure is None or arrival is None:
            return None
        line = raw.get("line") or {}
        walking = bool(raw.get("walking")) or not line
        transfer = max(0, int((departure - previous_arrival).total_seconds())) if previous_arrival else None
        legs.append({"kind": "walk" if walking else "transit", "line": None if walking else line.get("name"),
                     "product": "walking" if walking else (line.get("product") or "unknown"),
                     "badge": None if walking else _badge(line.get("product")), "departureAt": _epoch_ms(departure),
                     "arrivalAt": _epoch_ms(arrival), "transferSecondsBefore": transfer,
                     "timing": "realtime" if raw.get("departure") and (raw.get("departureDelay") is not None or raw.get("arrivalDelay") is not None) else "planned",
                     "departureDelaySeconds": raw.get("departureDelay"), "arrivalDelaySeconds": raw.get("arrivalDelay"),
                     "departurePlatform": raw.get("departurePlatform"), "plannedDeparturePlatform": raw.get("plannedDeparturePlatform")})
        previous_arrival = arrival
    if cancelled or not legs:
        return None
    first_departure = datetime.fromtimestamp(legs[0]["departureAt"] / 1000, tz=now.tzinfo)
    walk_departure = first_departure - timedelta(minutes=walk["minutes"])
    home_leg = {"kind": "walk", "label": walk["label"], "line": None, "product": "walking", "badge": None,
                "departureAt": _epoch_ms(walk_departure), "arrivalAt": legs[0]["departureAt"],
                "durationSeconds": walk["minutes"] * 60, "transferSecondsBefore": None, "timing": "configured"}
    legs.insert(0, home_leg)
    arrival_at = legs[-1]["arrivalAt"]
    if arrival_at < _epoch_ms(now):
        return None
    return {"kind": "door_to_door_route", "destinationKey": destination["key"], "destination": destination["label"],
            "departureAt": home_leg["departureAt"], "arrivalAt": arrival_at, "durationSeconds": int((arrival_at - home_leg["departureAt"]) / 1000),
            "hasTram": any(leg["product"] == "tram" for leg in legs), "legs": legs}


def _badge(product: Any) -> dict[str, str]:
    colors = {"suburban": "green", "subway": "blue", "tram": "red", "bus": "purple",
              "regional": "red", "express": "white", "ferry": "blue"}
    return {"group": "rail" if product in ("suburban", "subway", "regional", "express") else (product if product in ("tram", "bus") else "other"),
            "color": colors.get(product, "gray")}


def _with_cache_state(value: Mapping[str, Any], now: datetime, cache_hit: bool, stale: bool, reason: str | None = None) -> dict[str, Any]:
    result = dict(value)
    result["servedAt"] = _epoch_ms(now)
    result["cache"] = {"ttlSeconds": CACHE_SECONDS, "hit": cache_hit, "stale": stale}
    if reason:
        result["staleReason"] = reason
    return result


def unavailable_projection(now: datetime, reason: str) -> dict[str, Any]:
    return {"schemaVersion": 1, "available": False, "source": "unavailable", "synthetic": False,
            "observedAt": None, "servedAt": _epoch_ms(now), "provider": PROVIDER,
            "departures": [], "routes": [], "calendarActive": None,
            "cache": {"ttlSeconds": CACHE_SECONDS, "hit": False, "stale": False}, "reason": reason}


def _validate_ha_projection(model: Mapping[str, Any], now: datetime) -> dict[str, Any]:
    if not isinstance(model, Mapping) or model.get("available") is not True:
        raise TransitUnavailable("HA transit read model unavailable")
    if not isinstance(model.get("departures"), list) or not isinstance(model.get("routes"), list) or not isinstance(model.get("observedAt"), int):
        raise TransitUnavailable("HA transit read model incomplete")
    result = dict(model)
    result.update({"schemaVersion": 1, "source": "home-assistant-read-path", "synthetic": False,
                   "provider": model.get("provider") or PROVIDER})
    return result
