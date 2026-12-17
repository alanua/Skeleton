#include "web_portal.h"

#include <Preferences.h>
#include <WiFi.h>
#include <esp_system.h>

#include "transport.h"

namespace {
const char kPage[] PROGMEM = R"HTML(<!doctype html><html lang="uk"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Підключення Wi‑Fi</title>
<style>*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:20px;background:#f4f1eb;color:#201b17;font:16px system-ui}main{width:min(100%,420px);background:#fff;padding:24px;border-radius:20px;box-shadow:0 12px 35px #24170d1c}h1{font-size:1.55rem;margin:0 0 20px}label{display:block;margin:14px 0 6px}input,select,button{width:100%;min-height:48px;border:1px solid #b9b1a8;border-radius:10px;padding:11px;font:inherit;background:#fff}button{margin-top:20px;border:0;background:#6c3e20;color:#fff;font-weight:700}button:disabled{opacity:.55}#message{min-height:24px;margin:14px 0 0}.bad{color:#a1271b}.good{color:#176b3a}</style>
<main><h1>Підключення до Wi‑Fi</h1><form id="join" method="post" action="/api/config"><label for="networks">Знайдені мережі</label><select id="networks"><option value="">Введіть назву мережі</option></select><label for="ssid">Назва мережі</label><input id="ssid" name="ssid" maxlength="32" required autocomplete="off"><label for="password">Пароль Wi‑Fi</label><input id="password" name="password" type="password" maxlength="64" autocomplete="current-password"><button id="submit" disabled>Підключити</button><p id="message" role="status" aria-live="polite"></p></form></main>
<script>'use strict';const $=id=>document.getElementById(id);let csrf='',scanTries=0,resultTimer;function message(text,kind=''){$('message').textContent=text;$('message').className=kind}async function request(path,options={}){options.credentials='same-origin';options.cache='no-store';const response=await fetch(path,options);let body={};try{body=await response.json()}catch(e){}if(!response.ok&&response.status!==202)throw Error(body.error||'request_failed');return{response,body}}async function scan(){if(scanTries++>=12)return;try{const x=await request('/api/scan',{method:'POST',headers:{'X-CSRF-Token':csrf}});if(x.response.status===202){setTimeout(scan,500);return}const current=$('networks').firstElementChild;$('networks').replaceChildren(current);for(const name of x.body.ssids){const option=document.createElement('option');option.value=name;option.textContent=name;$('networks').append(option)}}catch(e){}}async function result(){try{const x=await request('/api/result');if(x.response.status===202){resultTimer=setTimeout(result,500);return}if(x.body.status==='success'){message('Підключено','good');$('password').value='';return}message('Не вдалося підключитися. Перевірте дані й повторіть.','bad')}catch(e){message('Не вдалося підключитися. Спробуйте ще раз.','bad')}$('password').value='';$('submit').disabled=false}async function authorize(){const token=decodeURIComponent(location.hash.slice(1));history.replaceState(null,'',location.pathname);if(!token){message('Немає дозволу на налаштування.','bad');return}try{const x=await request('/api/login',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:new URLSearchParams({token})});csrf=x.body.csrf;$('submit').disabled=false;scan()}catch(e){message('Дозвіл недійсний або вже використаний.','bad')}}$('networks').onchange=()=>{if($('networks').value)$('ssid').value=$('networks').value};$('join').onsubmit=async event=>{event.preventDefault();if(!csrf)return;clearTimeout(resultTimer);$('submit').disabled=true;message('Підключення…');try{await request('/api/config',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded','X-CSRF-Token':csrf},body:new URLSearchParams({ssid:$('ssid').value,password:$('password').value})});resultTimer=setTimeout(result,400)}catch(e){message('Не вдалося почати підключення.','bad');$('password').value='';$('submit').disabled=false}};authorize();</script></html>)HTML";

void appendJsonString(String &out, const String &value) {
  out += '"';
  for (size_t i = 0; i < value.length(); ++i) {
    const unsigned char c = value[i];
    if (c == '"' || c == '\\') { out += '\\'; out += static_cast<char>(c); }
    else if (c >= 0x20) out += static_cast<char>(c);
  }
  out += '"';
}
}  // namespace

String WebPortal::randomToken(size_t bytes) {
  static const char hex[] = "0123456789abcdef";
  String value;
  value.reserve(bytes * 2);
  for (size_t i = 0; i < bytes; ++i) { const uint8_t b = esp_random(); value += hex[b >> 4]; value += hex[b & 15]; }
  return value;
}

void WebPortal::begin() {
  Preferences prefs;
  if (!prefs.begin("exo-portal", false)) return;
  const bool request = prefs.getBool("setup_request", false);
  prefs.putBool("setup_request", false);
  prefs.getString("setup_pass", setupPassword_, sizeof(setupPassword_));
  prefs.getString("setup_token", setupToken_, sizeof(setupToken_));
  prefs.remove("setup_pass");
  prefs.remove("setup_token");
  prefs.end();
  if (request && strlen(setupPassword_) >= 16 && strlen(setupToken_) >= 16) startSetup();
}

void WebPortal::startSetup() {
  WiFi.mode(WIFI_AP_STA);
  if (!WiFi.softAP("EXO-Coffee-Setup", setupPassword_, 1, true, 1)) return;
  if (WiFi.softAPIP() != IPAddress(192, 168, 4, 1)) {
    WiFi.softAPdisconnect(true);
    return;
  }
  String session = randomToken(16), csrf = randomToken(16);
  session.toCharArray(session_, sizeof(session_));
  csrf.toCharArray(csrf_, sizeof(csrf_));
  routes();
  server_.begin();
  setupActive_ = true;
  setupDeadline_ = millis() + kSetupLifetimeMs;
}

void WebPortal::routes() {
  static const char *headers[] = {"Cookie", "Content-Length", "X-CSRF-Token"};
  server_.collectHeaders(headers, 3);
  server_.on("/", HTTP_GET, [this] { page(); });
  server_.on("/api/login", HTTP_POST, [this] { login(); });
  server_.on("/api/scan", HTTP_POST, [this] { scan(); });
  server_.on("/api/config", HTTP_POST, [this] { configure(); });
  server_.on("/api/result", HTTP_GET, [this] { result(); });
  server_.onNotFound([this] { sendJsonError(404, "not_found"); });
}

bool WebPortal::requestFromSetupAp() {
  return setupActive_ && server_.client().localIP() == WiFi.softAPIP();
}

void WebPortal::addSecurityHeaders() {
  server_.sendHeader("Cache-Control", "no-store, max-age=0");
  server_.sendHeader("Pragma", "no-cache");
  server_.sendHeader("X-Content-Type-Options", "nosniff");
  server_.sendHeader("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'");
}

bool WebPortal::hasSessionCookie(const String &cookie) const {
  const String expected = String("exo_session=") + session_;
  int start = 0;
  while (start < static_cast<int>(cookie.length())) {
    while (start < static_cast<int>(cookie.length()) && (cookie[start] == ' ' || cookie[start] == ';')) ++start;
    int end = cookie.indexOf(';', start);
    if (end < 0) end = cookie.length();
    int trimmedEnd = end;
    while (trimmedEnd > start && cookie[trimmedEnd - 1] == ' ') --trimmedEnd;
    if (cookie.substring(start, trimmedEnd) == expected) return true;
    start = end + 1;
  }
  return false;
}

bool WebPortal::authenticated(bool write) {
  if (!requestFromSetupAp() || !hasSessionCookie(server_.header("Cookie"))) return false;
  return !write || server_.header("X-CSRF-Token") == csrf_;
}

void WebPortal::page() {
  if (!requestFromSetupAp()) { sendJsonError(403, "ap_only"); return; }
  addSecurityHeaders();
  server_.send_P(200, "text/html; charset=utf-8", kPage);
}

void WebPortal::login() {
  if (!requestFromSetupAp() || server_.header("Content-Length").toInt() > 256 ||
      !server_.hasArg("token") || !setupToken_[0] || server_.arg("token") != setupToken_) {
    sendJsonError(403, "denied"); return;
  }
  setupToken_[0] = '\0';
  addSecurityHeaders();
  server_.sendHeader("Set-Cookie", String("exo_session=") + session_ + "; HttpOnly; SameSite=Strict; Path=/");
  server_.send(200, "application/json", String("{\"csrf\":\"") + csrf_ + "\"}");
}

void WebPortal::scan() {
  if (!authenticated(true)) { sendJsonError(403, "denied"); return; }
  const uint32_t now = millis();
  int state = WiFi.scanComplete();
  if (state == WIFI_SCAN_RUNNING) {
    if (now - scanStartedMs_ < 8000) { addSecurityHeaders(); server_.send(202, "application/json", "{\"pending\":true}"); return; }
    WiFi.scanDelete();
    state = WIFI_SCAN_FAILED;
  }
  if (state < 0) {
    if (static_cast<int32_t>(now - nextScanAllowedMs_) < 0) { sendJsonError(429, "rate_limited"); return; }
    scanStartedMs_ = now;
    nextScanAllowedMs_ = now + 10000;
    WiFi.scanNetworks(true, true, false, 150, 0);
    addSecurityHeaders(); server_.send(202, "application/json", "{\"pending\":true}"); return;
  }
  String body = "{\"ssids\":[";
  bool first = true;
  for (int i = 0; i < state && i < 20; ++i) {
    const String ssid = WiFi.SSID(i);
    if (!ssid.length()) continue;
    if (!first) body += ',';
    appendJsonString(body, ssid);
    first = false;
  }
  WiFi.scanDelete();
  body += "]}";
  addSecurityHeaders(); server_.send(200, "application/json", body);
}

void WebPortal::configure() {
  if (!authenticated(true) || server_.header("Content-Length").toInt() > 512 ||
      pendingVerification_ || !server_.hasArg("ssid") || !server_.hasArg("password")) {
    sendJsonError(403, "denied"); return;
  }
  const String ssid = server_.arg("ssid"), password = server_.arg("password");
  if (!ssid.length() || ssid.length() > 32 || password.length() > 64) { sendJsonError(400, "invalid_size"); return; }
  ssid.toCharArray(pendingSsid_, sizeof(pendingSsid_));
  password.toCharArray(pendingPassword_, sizeof(pendingPassword_));
  resultReady_ = false;
  resultSuccess_ = false;
  WiFi.scanDelete();
  WiFi.disconnect(false, false);
  WiFi.mode(WIFI_AP_STA);
  WiFi.begin(pendingSsid_, pendingPassword_);
  pendingVerification_ = true;
  verifyDeadline_ = millis() + kVerifyLifetimeMs;
  addSecurityHeaders(); server_.send(202, "application/json", "{\"status\":\"connecting\"}");
}

void WebPortal::result() {
  if (!authenticated(false)) { sendJsonError(401, "auth_required"); return; }
  addSecurityHeaders();
  if (!resultReady_) { server_.send(202, "application/json", "{\"status\":\"connecting\"}"); return; }
  server_.send(200, "application/json", resultSuccess_ ? "{\"status\":\"success\"}" : "{\"status\":\"failure\"}");
}

bool WebPortal::saveVerifiedWifi() {
  WifiConfig previous{};
  const bool hadPrevious = loadSavedWifi(previous);
  Preferences prefs;
  if (!prefs.begin("exo-wifi", false)) return false;
  prefs.putBool("valid", false);
  const bool ssidWritten = prefs.putString("ssid", pendingSsid_) == strlen(pendingSsid_);
  bool passwordWritten = true;
  if (pendingPassword_[0]) passwordWritten = prefs.putString("password", pendingPassword_) == strlen(pendingPassword_);
  else prefs.remove("password");
  const bool committed = ssidWritten && passwordWritten && prefs.putBool("valid", true) == 1;
  prefs.end();
  WifiConfig check{};
  if (committed && loadSavedWifi(check) && strcmp(check.ssid, pendingSsid_) == 0 &&
      strcmp(check.password, pendingPassword_) == 0) return true;
  if (prefs.begin("exo-wifi", false)) {
    prefs.putBool("valid", false);
    if (hadPrevious) {
      prefs.putString("ssid", previous.ssid);
      if (previous.password[0]) prefs.putString("password", previous.password); else prefs.remove("password");
      prefs.putBool("valid", true);
    }
    prefs.end();
  }
  return false;
}

void WebPortal::restoreStation() {
  WifiConfig saved{};
  WiFi.disconnect(false, false);
  WiFi.mode(WIFI_AP_STA);
  if (loadSavedWifi(saved)) WiFi.begin(saved.ssid, saved.password);
}

void WebPortal::service() {
  if (!setupActive_) return;
  server_.handleClient();
  const uint32_t now = millis();
  if (pendingVerification_ && WiFi.status() == WL_CONNECTED && WiFi.SSID() == pendingSsid_) {
    pendingVerification_ = false;
    resultReady_ = true;
    resultSuccess_ = saveVerifiedWifi();
    memset(pendingPassword_, 0, sizeof(pendingPassword_));
    if (resultSuccess_) resultDeadline_ = now + kResultLifetimeMs;
    else restoreStation();
  } else if (pendingVerification_ && static_cast<int32_t>(now - verifyDeadline_) >= 0) {
    pendingVerification_ = false;
    resultReady_ = true;
    resultSuccess_ = false;
    memset(pendingPassword_, 0, sizeof(pendingPassword_));
    restoreStation();
  }
  if (resultReady_ && resultSuccess_ && static_cast<int32_t>(now - resultDeadline_) >= 0) { stopSetup(); return; }
  if (static_cast<int32_t>(now - setupDeadline_) >= 0) stopSetup();
}

void WebPortal::stopSetup() {
  setupActive_ = false;
  pendingVerification_ = false;
  server_.stop();
  WiFi.scanDelete();
  WiFi.softAPdisconnect(true);
  memset(setupPassword_, 0, sizeof(setupPassword_));
  memset(setupToken_, 0, sizeof(setupToken_));
  memset(session_, 0, sizeof(session_));
  memset(csrf_, 0, sizeof(csrf_));
  memset(pendingPassword_, 0, sizeof(pendingPassword_));
  WifiConfig saved{};
  if (loadSavedWifi(saved)) { WiFi.mode(WIFI_STA); WiFi.begin(saved.ssid, saved.password); }
  else WiFi.mode(WIFI_OFF);
}

void WebPortal::sendJsonError(int code, const char *message) {
  addSecurityHeaders();
  String body = "{\"error\":\""; body += message; body += "\"}";
  server_.send(code, "application/json", body);
}
