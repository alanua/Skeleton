from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "android/home/app/src/main/java/com/skeleton/home/CoffeeFamilyDomain.kt"
TEST = ROOT / "android/home/app/src/test/java/com/skeleton/home/CoffeeFamilyDomainTest.kt"


def test_family_domain_is_pure_and_scoped():
    code = ENGINE.read_text(encoding="utf-8")
    assert not re.search(r"^import\s+(android|java\.io|java\.net|okhttp)", code, re.M)
    for symbol in ("Product", "Pack", "transition", "refill", "Observation", "confirmed", "favorites"):
        assert re.search(r"\b" + symbol + r"\b", code)


def test_repeat_purchase_and_history_have_jvm_cases():
    code = TEST.read_text(encoding="utf-8")
    cases = (
        "sharedPackRestoresSeparateConfirmedRecipesAfterRepurchase",
        "packageIntensityDoesNotInventRoastAndGtinIsChecked",
        "staleSwitchDuplicatePackAndReopenAreRejected",
        "refillKeepsPackAndMixedCannotMasqueradeAsExact",
        "unratedSimulationAndUnconfirmedAreDistinct",
        "duplicateObservationAndBadRatingDoNotChangeHistory",
        "favoritesGroupAcrossRepeatPacksAndShowDeterministicTies",
        "bestDrinkCanDifferFromBestBeanAndDrinkPair",
    )
    for name in cases:
        assert "@Test fun " + name in code
