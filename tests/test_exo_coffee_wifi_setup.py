from pathlib import Path
import re


ROOT = Path(__file__).parents[1]
FW = ROOT / "firmware" / "exo_coffee_sniffer"
MAIN = (FW / "src" / "main.cpp").read_text()
PORTAL_H = (FW / "src" / "web_portal.h").read_text()
PORTAL = (FW / "src" / "web_portal.cpp").read_text()
TRANSPORT_H = (FW / "src" / "transport.h").read_text()
TRANSPORT = (FW / "src" / "transport.cpp").read_text()
README = (FW / "README.md").read_text()


def test_portal_is_one_wifi_only_screen_and_fails_closed():
    assert 'lang="uk"' in PORTAL
    assert "Підключити" in PORTAL
    assert 'type="password"' in PORTAL
    assert '<form id="join" method="post" action="/api/config">' in PORTAL
    assert '<button id="submit" disabled>' in PORTAL
    assert "csrf=x.body.csrf;$('submit').disabled=false;scan()" in PORTAL
    assert "if(!csrf)return" in PORTAL
    assert "history.replaceState" in PORTAL
    assert "/api/login" in PORTAL
    assert not re.search(r"<h2>.*(?:вхід|login)", PORTAL, re.IGNORECASE)
    for forbidden in ("dashboard", "help", "settings", "cdn", "https://"):
        assert forbidden not in PORTAL.lower()


def test_only_wifi_lifecycle_routes_exist():
    routes = set(re.findall(r'server_\.on\("([^\"]+)"', PORTAL))
    assert routes == {"/", "/api/login", "/api/scan", "/api/config", "/api/result"}
    assert "/api/snapshot" not in PORTAL + PORTAL_H
    assert "setTimeout(scan,500)" in PORTAL
    assert "scanTries++>=12" in PORTAL
    assert "resultTimer=setTimeout(result" in PORTAL
    assert "kVerifyLifetimeMs" in PORTAL_H
    assert "kResultLifetimeMs" in PORTAL_H


def test_capture_data_and_hooks_are_absent_from_http():
    combined = PORTAL + PORTAL_H
    for forbidden in (
        "PortalCapture", "observe(", "discontinuity(", "setCaptureEnabled",
        "captureEnabled_", "records_", "packets_", "losses_", '"hex":',
        "time_us", "generation_",
    ):
        assert forbidden not in combined
    for forbidden in ("portal.observe", "portal.discontinuity", "portal.setCaptureEnabled"):
        assert forbidden not in MAIN


def test_submit_verifies_network_and_preserves_previous_config():
    assert "WiFi.disconnect(false, false)" in PORTAL
    assert "WiFi.SSID() == pendingSsid_" in PORTAL
    assert "saveVerifiedWifi()" in PORTAL
    assert "loadSavedWifi(previous)" in PORTAL
    assert 'prefs.putBool("valid", false)' in PORTAL
    assert "restoreStation()" in PORTAL
    assert "resultSuccess_" in PORTAL


def test_local_setup_protections_exact_cookie_and_no_cache():
    assert 'softAP("EXO-Coffee-Setup", setupPassword_, 1, true, 1)' in PORTAL
    assert 'prefs.putBool("setup_request", false)' in PORTAL
    assert 'prefs.remove("setup_pass")' in PORTAL
    assert 'prefs.remove("setup_token")' in PORTAL
    assert "setupToken_[0] = '\\0'" in PORTAL
    assert "server_.client().localIP() == WiFi.softAPIP()" in PORTAL
    assert "cookie.substring(start, trimmedEnd) == expected" in PORTAL
    assert "cookie.indexOf(String(\"exo_session=\")" not in PORTAL
    assert "SameSite=Strict" in PORTAL
    assert "HttpOnly" in PORTAL
    assert "X-CSRF-Token" in PORTAL
    assert "Cache-Control" in PORTAL and "no-store" in PORTAL
    assert "kSetupLifetimeMs = 5 * 60 * 1000" in PORTAL_H
    assert "WiFi.softAPdisconnect(true)" in PORTAL


def test_http_listener_is_bound_only_to_the_fixed_setup_ap_address():
    assert "WebServer server_{IPAddress(192, 168, 4, 1), 80};" in PORTAL_H
    assert "WiFi.softAPIP() != IPAddress(192, 168, 4, 1)" in PORTAL
    mismatch = PORTAL.split("WiFi.softAPIP() != IPAddress(192, 168, 4, 1)", 1)[1]
    assert mismatch.index("WiFi.softAPdisconnect(true)") < mismatch.index("server_.begin()")


def test_nvs_string_reads_accept_exact_fit_and_reject_invalid_boundaries():
    helper = TRANSPORT.split("bool readPreferenceString", 1)[1].split("}  // namespace", 1)[0]
    assert "prefs.isKey(key)" in helper
    assert "if (!prefs.isKey(key)) return !required;" in helper
    assert "length > capacity" in helper
    assert "out[length - 1] != '\\0'" in helper
    assert "strnlen(out, capacity)" in helper
    assert "payloadLength + 1 == length" in helper
    assert "!required || payloadLength > 0" in helper

    def accepted(payload_length, capacity, *, present=True, reported=None,
                 terminated=True, required=True):
        if not present:
            return not required
        length = payload_length + 1 if reported is None else reported
        return (length > 0 and length <= capacity and terminated and
                payload_length + 1 == length and (not required or payload_length > 0))

    assert accepted(1, 33)
    assert accepted(31, 33)
    assert accepted(32, 33)
    assert not accepted(33, 33)
    assert accepted(1, 65, required=False)
    assert accepted(64, 65, required=False)
    assert not accepted(65, 65, required=False)
    assert not accepted(0, 33)
    assert not accepted(3, 33, present=False)
    assert accepted(0, 65, present=False, required=False)
    assert not accepted(8, 65, reported=0, required=False)
    assert not accepted(8, 65, terminated=False, required=False)


def test_wifi_join_on_boot_is_independent_from_transport_credentials():
    assert 'prefs.begin("exo-wifi"' in TRANSPORT
    assert 'prefs.begin("exo-transport"' in TRANSPORT
    load_wifi = TRANSPORT.split("bool loadSavedWifi", 1)[1].split("CaptureTransport::CaptureTransport", 1)[0]
    assert "host" not in load_wifi
    assert "credential" not in load_wifi
    assert "trust" not in load_wifi
    wifi_begin = TRANSPORT.index("if (hasWifi)")
    usb_return = TRANSPORT.index("if (mode_ == TransportMode::USB || !hasWifi || !hasTransport)")
    assert wifi_begin < usb_return
    assert "select(ActiveTransport::USB" in TRANSPORT
    assert "Serial.write" in TRANSPORT
    assert "WiFiClientSecure" in TRANSPORT_H
    assert "WiFi.persistent(false)" in MAIN


def test_bounded_usb_and_tls_writes_handle_platform_constraints():
    assert "Serial.setTxBufferSize(2048)" in MAIN
    assert MAIN.index("Serial.setTxBufferSize(2048)") < MAIN.index("Serial.begin")
    assert "client_.availableForWrite()" not in TRANSPORT
    assert "tlsWriteOffset_ += written" in TRANSPORT
    assert "reinterpret_cast<const uint8_t *>(line) + tlsWriteOffset_" in TRANSPORT


def test_dual_rx_only_capture_and_pin_safety_remain():
    assert "UART_NUM_1" in MAIN and "UART_NUM_2" in MAIN
    assert "UART_PIN_NO_CHANGE, rx, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE" in MAIN
    assert "UART_SCLK_APB" in MAIN
    assert "UART_SCLK_DEFAULT" not in MAIN
    assert "Define both capture RX pins or neither" in MAIN
    assert "Capture RX pins must differ" in MAIN
    assert "Capture pin is outside the conservative RX-only allow-list" in MAIN
    assert "SNIFFER_CAPTURE_ENABLED 0" in MAIN
    allowlist = re.search(r"#define VALID_RX\(pin\) (.+)", MAIN).group(1)
    assert "38" not in allowlist and "47" not in allowlist
    assert "direction" in MAIN and "RX" in MAIN
    assert "setCaptureEnabled" not in MAIN
    loss_line = next(line for line in MAIN.splitlines() if "LOSS" in line and "snprintf" in line)
    assert "SNIFFER_SYNTHETIC_DIAGNOSTIC" in loss_line


def test_readme_documents_exact_entry_and_limitations():
    assert "http://192.168.4.1/#<one-time-browser-token>" in README
    assert "one-client WPA2" in README
    assert "no visible login panel" in README.lower()
    assert "no captive DNS" in README
    assert "Flash/NVS encryption is not enabled" in README
    assert "No UART bytes" in README
