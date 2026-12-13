import json
import plistlib
from pathlib import Path


ROOT = Path(__file__).parents[1]
PANEL = ROOT / "ios" / "exo-home-panel"


def test_fixture_and_plist_are_offline_and_armv7_bounded():
    fixture = (PANEL / "Resources" / "Panel" / "index.html").read_text()
    assert "http://" not in fixture
    assert "https://" not in fixture
    assert "fixture-startup" in fixture

    with (PANEL / "Resources" / "Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    assert info["UIRequiredDeviceCapabilities"] == ["armv7"]
    assert info["UILaunchStoryboardName"] == "LaunchScreen"


def test_policy_contract_is_bounded_and_contains_no_executor():
    contract = json.loads((PANEL / "Contracts" / "panel-policy-v1.json").read_text())
    actions = set(contract["properties"]["action"]["enum"])
    assert contract["properties"]["version"] == {"const": 1}
    assert actions == {
        "read_state",
        "set_brightness",
        "set_awake",
        "display_off",
        "display_on",
        "reload_assets",
    }
    value = contract["properties"]["parameters"]["properties"]["value"]
    assert value["minimum"] == 0.02
    assert value["maximum"] == 1.0
    assert contract["properties"]["request_id"]["maxLength"] == 64


def test_native_source_restores_policy_and_rejects_remote_navigation():
    policy = (PANEL / "Source" / "EXOPanelPolicy.m").read_text()
    controller = (PANEL / "Source" / "EXOPanelViewController.m").read_text()
    delegate = (PANEL / "Source" / "EXOAppDelegate.m").read_text()

    assert "originalBrightness" in policy
    assert "originalIdleTimerDisabled" in policy
    assert "restoreSystemPolicy" in delegate
    assert "url.isFileURL" in controller
    assert "SecRandomCopyBytes" in controller
    assert "nonPersistentDataStore" in controller
    assert "loadFileURL" in controller
    assert "physical_display_power" in policy
