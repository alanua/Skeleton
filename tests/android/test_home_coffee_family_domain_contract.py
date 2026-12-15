from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DOMAIN = ROOT / "android/home/app/src/main/java/com/skeleton/home/CoffeeFamilyDomain.kt"
TEST = ROOT / "android/home/app/src/test/java/com/skeleton/home/CoffeeFamilyDomainTest.kt"
DOC = ROOT / "docs/home_edge/EXO_COFFEE_FAMILY_DOMAIN.md"


def test_five_mandatory_behaviors_have_named_independent_unit_tests() -> None:
    source = DOMAIN.read_text(encoding="utf-8")
    tests = TEST.read_text(encoding="utf-8")
    names = {
        "addMember": "addMemberRejectsDuplicateAndPreservesExistingFamily",
        "recordRating": "recordRatingValidatesReferencesRangeAndCaffeinePolicy",
        "recommendForMember": "recommendForMemberUsesOnlyThatMembersHistory",
        "recommendForFamily": "recommendForFamilyCountsOneLatestVotePerMemberAndBreaksTiesById",
        "advanceTurn": "advanceTurnRotatesDeterministicallyAndRecoversStaleCursor",
    }
    for behavior, test in names.items():
        assert f"fun {behavior}(" in source
        assert f"fun {test}(" in tests


def test_domain_is_pure_local_and_not_a_generic_one_cup_feedback_adapter() -> None:
    source = DOMAIN.read_text(encoding="utf-8")
    forbidden = ("android.", "HomeApi", "http://", "https://", "Bluetooth", "Socket", "CoffeeBrewFeedback", "fun adapt(")
    for token in forbidden:
        assert token not in source
    assert "data class Family(" in source
    assert "data class Rating(" in source
    assert "participatingMemberIds" in source


def test_requirement_to_test_mapping_names_every_numbered_behavior() -> None:
    doc = DOC.read_text(encoding="utf-8")
    tests = TEST.read_text(encoding="utf-8")
    for number in range(1, 6):
        assert f"| {number} |" in doc
    for name in (
        "addMemberRejectsDuplicateAndPreservesExistingFamily",
        "recordRatingValidatesReferencesRangeAndCaffeinePolicy",
        "recommendForMemberUsesOnlyThatMembersHistory",
        "recommendForFamilyCountsOneLatestVotePerMemberAndBreaksTiesById",
        "advanceTurnRotatesDeterministicallyAndRecoversStaleCursor",
    ):
        assert name in doc
        assert name in tests
