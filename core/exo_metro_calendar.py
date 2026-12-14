from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from threading import Lock
from time import monotonic
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from adapters.home_assistant_calendar import (
    HomeAssistantCalendarAdapter,
    HomeAssistantCalendarError,
)


BERLIN = ZoneInfo("Europe/Berlin")


class DeviceSessionVerifier(Protocol):
    def __call__(self, session_cookie: str, peer_host: str) -> bool: ...


@dataclass(frozen=True, slots=True)
class _CacheEntry:
    stored_at: float
    events: tuple[Mapping[str, object], ...]


class ExoMetroCalendarService:
    """Five-day, device-authenticated calendar projection with bounded cache."""

    def __init__(
        self,
        adapter: HomeAssistantCalendarAdapter | None,
        *,
        cache_seconds: int = 180,
        clock: Callable[[], float] = monotonic,
        today: Callable[[], date] | None = None,
    ) -> None:
        if not 120 <= cache_seconds <= 300:
            raise ValueError("cache_seconds must be between 120 and 300")
        self._adapter = adapter
        self._cache_seconds = cache_seconds
        self._clock = clock
        self._today = today or (lambda: datetime.now(BERLIN).date())
        self._cache: dict[str, _CacheEntry] = {}
        self._lock = Lock()

    def read(self, day_offset: int) -> dict[str, object]:
        if not isinstance(day_offset, int) or isinstance(day_offset, bool) or not 0 <= day_offset < 5:
            raise ValueError("day_offset must be 0..4")
        selected_day = self._today() + timedelta(days=day_offset)
        day_key = selected_day.isoformat()
        if self._adapter is None:
            return _response(day_key, configured=False, stale=False, events=())
        now = self._clock()
        with self._lock:
            cached = self._cache.get(day_key)
            if cached is not None and now - cached.stored_at < self._cache_seconds:
                return _response(day_key, configured=True, stale=False, events=cached.events)
        try:
            events = tuple(item.to_public_mapping() for item in self._adapter.events_for_day(selected_day))
        except HomeAssistantCalendarError as exc:
            if exc.reason_code == "CALENDAR_NOT_CONFIGURED":
                return _response(day_key, configured=False, stale=False, events=())
            with self._lock:
                cached = self._cache.get(day_key)
            if cached is not None:
                return _response(day_key, configured=True, stale=True, events=cached.events)
            return _response(
                day_key, configured=True, stale=True, events=(), available=False
            )
        with self._lock:
            self._cache[day_key] = _CacheEntry(now, events)
        return _response(day_key, configured=True, stale=False, events=events)


def _response(
    day: str,
    *,
    configured: bool,
    stale: bool,
    events: tuple[Mapping[str, object], ...],
    available: bool = True,
) -> dict[str, object]:
    return {
        "schema": "exo.metro.calendar_day.v1",
        "day": day,
        "timezone": "Europe/Berlin",
        "configured": configured,
        "available": available,
        "stale": stale,
        "events": list(events),
    }


def build_calendar_router(
    service: ExoMetroCalendarService,
    verify_device_session: DeviceSessionVerifier,
):
    """Build the local FastAPI route without embedding credentials in the UI."""
    from fastapi import APIRouter, Cookie, HTTPException, Query, Request, Response

    router = APIRouter()

    @router.get("/api/exo/metro/calendar", include_in_schema=False)
    def calendar_day(
        request: Request,
        response: Response,
        day: int = Query(default=0, ge=0, le=4),
        exo_device_session: str | None = Cookie(default=None),
    ) -> dict[str, object]:
        peer = request.client.host if request.client is not None else ""
        if (
            not exo_device_session
            or not peer
            or not verify_device_session(exo_device_session, peer)
        ):
            raise HTTPException(status_code=401, detail="device session required")
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return service.read(day)

    return router
