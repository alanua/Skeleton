from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "android/home/app/src/main/java/com/skeleton/home/CoffeeAdaptationEngine.kt"
TEST = ROOT / "android/home/app/src/test/java/com/skeleton/home/CoffeeAdaptationEngineTest.kt"


def test_engine_is_independent_pure_and_bounded() -> None:
    source = ENGINE.read_text(encoding="utf-8")

    assert "internal object CoffeeAdaptationEngine" in source
    assert "fun adapt(" in source
    assert "Exactly one variable is changed" in source
    assert "isFinite()" in source
    assert "coerceIn(MIN_COFFEE_GRAMS, MAX_COFFEE_GRAMS)" in source
    assert "coerceIn(MIN_WATER_GRAMS, MAX_WATER_GRAMS)" in source
    assert "coerceIn(MIN_TEMPERATURE_C, MAX_TEMPERATURE_C)" in source
    assert "coerceIn(MIN_GRIND_STEP, MAX_GRIND_STEP)" in source

    forbidden = [
        "android.", "HomeApi", "http://", "https://", "SharedPreferences",
        "Coroutine", "Timer", "Bluetooth", "Socket", "File(", "UUID",
    ]
    for token in forbidden:
        assert token not in source


def test_all_feedback_paths_and_edge_cases_have_focused_unit_evidence() -> None:
    source = ENGINE.read_text(encoding="utf-8")
    tests = TEST.read_text(encoding="utf-8")

    feedback = ["BALANCED", "SOUR", "BITTER", "WEAK", "STRONG", "TOO_COLD", "TOO_HOT"]
    for value in feedback:
        assert f"CoffeeBrewFeedback.{value}" in source
        assert f"CoffeeBrewFeedback.{value}" in tests

    assert "invalidFloatingPointInputFailsClosed" in tests
    assert "limitsClampAndDoNotClaimAChangeAtLimit" in tests
    assert "equalInputAlwaysProducesEqualOutput" in tests
