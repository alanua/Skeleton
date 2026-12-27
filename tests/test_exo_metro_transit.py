import json
from datetime import datetime, timezone
from unittest import TestCase

from core.exo_metro_transit import TransitAdapter, TransitConfigError


NOW = datetime(2026, 12, 14, 7, 0, tzinfo=timezone.utc)  # Monday


def config():
    return {"origin": {"stop_id": "origin"}, "home_walk": {"minutes": 5, "label": "Home to stop"},
            "destinations": [{"key": "work", "label": "Work", "stop_id": "work-stop", "arrival_windows": ["09:00"]}],
            "calendar": {"weekdays": [0, 1, 2, 3, 4], "exceptions": {}}, "prefer_tram": True}


class FakeClient:
    fail = False
    def resolve_stop(self, spec): return spec["stop_id"]
    def departures(self, stop_id, now):
        if self.fail: raise RuntimeError("offline")
        return {"realtimeDataUpdatedAt": 1797231600, "departures": [
            {"line": {"name": "M4", "product": "tram"}, "direction": "Center", "when": "2026-12-14T07:05:00+00:00", "plannedWhen": "2026-12-14T07:03:00+00:00", "delay": 120, "platform": "2", "plannedPlatform": "1"},
            {"line": {"name": "M4", "product": "tram"}, "direction": "Cancelled", "when": "2026-12-14T07:06:00+00:00", "cancelled": True},
            {"line": {"name": "200", "product": "bus"}, "direction": "Past", "plannedWhen": "2026-12-14T06:59:00+00:00"}]}
    def journeys(self, origin, destination, arrival):
        return {"journeys": [{"legs": [
            {"departure": "2026-12-14T07:30:00+00:00", "arrival": "2026-12-14T07:40:00+00:00", "departureDelay": None, "arrivalDelay": None, "line": {"name": "M4", "product": "tram"}},
            {"departure": "2026-12-14T07:47:00+00:00", "arrival": "2026-12-14T08:20:00+00:00", "departureDelay": 60, "arrivalDelay": 60, "line": {"name": "S1", "product": "suburban"}}]},
            {"legs": [{"cancelled": True}]}]}


class TransitTests(TestCase):
    def test_departures_are_future_filtered_truthful_and_not_routes(self):
        result = TransitAdapter(config(), client=FakeClient(), clock=lambda: NOW).read()
        self.assertTrue(result["available"])
        self.assertEqual([item["destination"] for item in result["departures"]], ["Center"])
        departure = result["departures"][0]
        self.assertEqual((departure["timing"], departure["delaySeconds"], departure["platform"], departure["plannedPlatform"]), ("realtime", 120, "2", "1"))
        self.assertEqual(departure["badge"], {"group": "tram", "color": "red"})
        self.assertEqual(result["routes"][0]["kind"], "door_to_door_route")

    def test_walk_is_separate_transfer_gap_is_real_and_cancelled_route_removed(self):
        route = TransitAdapter(config(), client=FakeClient(), clock=lambda: NOW).read()["routes"][0]
        self.assertEqual([leg["kind"] for leg in route["legs"]], ["walk", "transit", "transit"])
        self.assertEqual(route["legs"][0]["durationSeconds"], 300)
        self.assertEqual(route["legs"][2]["transferSecondsBefore"], 420)
        self.assertEqual(len(route["legs"]), 3)

    def test_missing_realtime_is_planned(self):
        result = TransitAdapter(config(), client=FakeClient(), clock=lambda: NOW).read()
        self.assertEqual(result["routes"][0]["legs"][1]["timing"], "planned")
        self.assertEqual(result["routes"][0]["legs"][2]["timing"], "realtime")

    def test_cache_for_sixty_seconds_and_stale_fallback_has_timestamps(self):
        ticks = iter([0, 30, 61])
        client = FakeClient()
        adapter = TransitAdapter(config(), client=client, clock=lambda: NOW, monotonic=lambda: next(ticks))
        first = adapter.read(); second = adapter.read(); client.fail = True; stale = adapter.read()
        self.assertFalse(first["cache"]["hit"])
        self.assertTrue(second["cache"]["hit"])
        self.assertTrue(stale["cache"]["stale"])
        self.assertIsInstance(stale["observedAt"], int)
        self.assertIsInstance(stale["servedAt"], int)

    def test_calendar_exception_suppresses_routes_without_inventing_state(self):
        value = config(); value["calendar"]["exceptions"] = {"2026-12-14": False}
        result = TransitAdapter(value, client=FakeClient(), clock=lambda: NOW).read()
        self.assertFalse(result["calendarActive"])
        self.assertEqual(result["routes"], [])
        self.assertTrue(result["departures"])

    def test_incomplete_private_config_is_unavailable_not_guessed(self):
        value = config(); del value["destinations"][0]["arrival_windows"]
        with self.assertRaises(TransitConfigError): TransitAdapter(value, client=FakeClient())
        value = config(); del value["calendar"]
        with self.assertRaises(TransitConfigError): TransitAdapter(value, client=FakeClient())

    def test_ha_registered_read_path_wins_and_same_origin_handler(self):
        value = config(); value["ha_read_path"] = "sensor.private_transit_projection"
        seen = []
        def reader(path):
            seen.append(path)
            return {"available": True, "observedAt": 1, "departures": [], "routes": [], "calendarActive": True}
        adapter = TransitAdapter(value, client=FakeClient(), ha_reader=reader, clock=lambda: NOW)
        status, headers, body = adapter.handle_same_origin("GET", "/panel-data/transit.json")
        self.assertEqual((status, seen), (200, ["sensor.private_transit_projection"]))
        self.assertEqual(json.loads(body)["source"], "home-assistant-read-path")
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_no_current_data_is_truthfully_unavailable(self):
        client = FakeClient(); client.fail = True
        result = TransitAdapter(config(), client=client, clock=lambda: NOW).read()
        self.assertFalse(result["available"])
        self.assertEqual((result["departures"], result["routes"], result["observedAt"]), ([], [], None))
