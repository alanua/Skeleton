#include "web_portal.h"

#include <Preferences.h>
#include <WiFi.h>
#include <esp_system.h>

namespace {
const char kPage[] PROGMEM = R"HTML(<!doctype html><html lang="uk"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>EXO Coffee</title>
<style>body{font:16px system-ui;margin:auto;max-width:70rem;padding:1rem;background:#111;color:#eee}section{background:#1d1d1d;margin:1rem 0;padding:1rem;border-radius:.7rem}input,button,select{font:inherit;padding:.55rem;margin:.25rem;max-width:100%}code{overflow-wrap:anywhere}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(18rem,1fr));gap:1rem}.muted{color:#aaa}.bad{color:#ffb4a9}</style>
<h1>EXO Coffee — лише спостереження</h1><p id="conn" class="muted">З'єднання…</p>
<section id="auth"><h2>Локальний вхід</h2><input id="token" type="password" maxlength="64" autocomplete="one-time-code" placeholder="Одноразовий ключ"><button id="login">Увійти</button></section>
<main hidden id="main"><section><h2>Мережа і режим</h2><div id="status"></div><p class="muted">Паролі, ключі та ідентифікатори тут не показуються.</p></section>
<section id="setup" hidden><h2>Налаштування Wi‑Fi</h2><button id="scan">Знайти мережі</button><select id="ssids"></select><input id="ssid" maxlength="32" placeholder="SSID"><input id="pass" type="password" maxlength="64" autocomplete="current-password" placeholder="Пароль Wi‑Fi"><button id="save">Перевірити й зберегти</button><p id="setupmsg"></p></section>
<div class="grid"><section><h2>Канал A (RX)</h2><div id="a"></div></section><section><h2>Канал B (RX)</h2><div id="b"></div></section></div></main>
<script>'use strict';let csrf='';const $=id=>document.getElementById(id);function put(id,v){$(id).textContent=v}async function api(path,opt={}){opt.credentials='same-origin';const r=await fetch(path,opt);if(!r.ok)throw Error(await r.text());return r.json()}$('login').onclick=async()=>{try{let x=await api('/api/login',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:new URLSearchParams({token:$('token').value})});csrf=x.csrf;$('auth').hidden=true;$('main').hidden=false;poll()}catch(e){put('conn','Вхід відхилено')}};function rows(id,x){const root=$(id);root.replaceChildren();let p=document.createElement('p');p.textContent=`пакети ${x.packets}, байти ${x.bytes}, втрати ${x.losses}`;root.append(p);for(const r of x.recent){let q=document.createElement('p'),c=document.createElement('code');q.textContent=`${r.time_us} мкс · #${r.seq} · ${r.synthetic?'СИНТЕТИКА · ':''}`;c.textContent=r.hex;q.append(c);root.append(q)}if(!x.recent.length){p=document.createElement('p');p.className='bad';p.textContent='Даних ще немає';root.append(p)}}async function poll(){try{const x=await api('/api/snapshot');put('conn','Локальне з’єднання активне');put('status',`${x.network}; режим ${x.mode}; захоплення ${x.capture_enabled?'увімкнено':'вимкнено'}; розрив: ${x.discontinuity}; покоління ${x.generation}`);$('setup').hidden=!x.setup;rows('a',x.a);rows('b',x.b)}catch(e){put('conn','Немає зв’язку або сесія завершена')}setTimeout(poll,1500)}$('scan').onclick=async()=>{try{let x=await api('/api/scan',{method:'POST',headers:{'X-CSRF-Token':csrf}});$('ssids').replaceChildren();for(const s of x.ssids){let o=document.createElement('option');o.textContent=s;o.value=s;$('ssids').append(o)}}catch(e){put('setupmsg','Сканування недоступне')}};$('ssids').onchange=()=>{$('ssid').value=$('ssids').value};$('save').onclick=async()=>{try{let x=await api('/api/config',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded','X-CSRF-Token':csrf},body:new URLSearchParams({ssid:$('ssid').value,password:$('pass').value})});$('pass').value='';put('setupmsg',x.status)}catch(e){$('pass').value='';put('setupmsg','Відхилено або завеликий запит')}};</script></html>)HTML";

void jsonString(Print &out, const char *value) {
  out.print('"');
  for (const unsigned char *p = reinterpret_cast<const unsigned char *>(value); *p; ++p) {
    if (*p == '"' || *p == '\\') { out.print('\\'); out.print(static_cast<char>(*p)); }
    else if (*p >= 0x20 && *p < 0x7f) out.print(static_cast<char>(*p));
    else out.print('?');
  }
  out.print('"');
}
}  // namespace

String WebPortal::randomToken(size_t bytes) {
  static const char hex[] = "0123456789abcdef";
  String value;
  value.reserve(bytes * 2);
  for (size_t i = 0; i < bytes; ++i) { const uint8_t b = esp_random(); value += hex[b >> 4]; value += hex[b & 15]; }
  return value;
}

void WebPortal::begin(bool provisioned) {
  provisioned_ = provisioned;
  Preferences transport;
  if (transport.begin("exo-transport", true)) { provisioned_ = transport.getBool("valid", provisioned_); transport.end(); }
  Preferences prefs;
  if (!prefs.begin("exo-portal", false)) return;
  const bool request = prefs.getBool("setup_request", false);
  prefs.putBool("setup_request", false);  // Consume the physical USB-local authorization.
  prefs.getString("setup_pass", setupPassword_, sizeof(setupPassword_));
  prefs.getString("setup_token", setupToken_, sizeof(setupToken_));
  prefs.remove("setup_pass");
  prefs.remove("setup_token");
  prefs.end();
  if (request && strlen(setupPassword_) >= 16 && strlen(setupToken_) >= 16) startSetup();
}

void WebPortal::startSetup() {
  WiFi.mode(provisioned_ ? WIFI_AP_STA : WIFI_AP);
  if (!WiFi.softAP("EXO-Coffee-Setup", setupPassword_, 1, true, 1)) return;
  String s = randomToken(16), c = randomToken(16);
  s.toCharArray(session_, sizeof(session_)); c.toCharArray(csrf_, sizeof(csrf_));
  routes(); server_.begin(); setupActive_ = true; setupDeadline_ = millis() + kSetupLifetimeMs;
}

void WebPortal::routes() {
  static const char *headers[] = {"Cookie", "Content-Length", "X-CSRF-Token"};
  server_.collectHeaders(headers, 3);
  server_.on("/", HTTP_GET, [this] { page(); });
  server_.on("/api/login", HTTP_POST, [this] { login(); });
  server_.on("/api/snapshot", HTTP_GET, [this] { snapshot(); });
  server_.on("/api/scan", HTTP_POST, [this] { scan(); });
  server_.on("/api/config", HTTP_POST, [this] { configure(); });
  server_.onNotFound([this] { sendJsonError(404, "not_found"); });
}

void WebPortal::stopSetup(const char *reason) {
  setupActive_ = false; pendingVerification_ = false; server_.stop(); WiFi.scanDelete(); WiFi.softAPdisconnect(true);
  setupPassword_[0] = setupToken_[0] = session_[0] = csrf_[0] = '\0';
  std::snprintf(discontinuity_, sizeof(discontinuity_), "%s", reason);
  if (provisioned_) WiFi.mode(WIFI_STA); else WiFi.mode(WIFI_OFF);
}

bool WebPortal::authenticated(bool write) {
  if (!setupActive_) return false;
  const String cookie = server_.header("Cookie");
  if (cookie.indexOf(String("exo_session=") + session_) < 0) return false;
  return !write || server_.header("X-CSRF-Token") == csrf_;
}

void WebPortal::page() { server_.send_P(200, "text/html; charset=utf-8", kPage); }

void WebPortal::login() {
  if (!setupActive_ || server_.header("Content-Length").toInt() > 256 || !server_.hasArg("token") ||
      server_.arg("token") != setupToken_) { sendJsonError(403, "denied"); return; }
  server_.sendHeader("Set-Cookie", String("exo_session=") + session_ + "; HttpOnly; SameSite=Strict; Path=/");
  server_.send(200, "application/json", String("{\"csrf\":\"") + csrf_ + "\"}");
}

void WebPortal::snapshot() {
  if (!authenticated(false)) { sendJsonError(401, "auth_required"); return; }
  String body; body.reserve(7000);
  body += "{\"network\":\""; body += WiFi.status() == WL_CONNECTED ? "STA connected" : "STA disconnected";
  body += "\",\"mode\":\"setup AP isolated\",\"setup\":true,\"capture_enabled\":";
  body += captureEnabled_ ? "true" : "false"; body += ",\"generation\":"; body += generation_;
  body += ",\"discontinuity\":"; String safe(discontinuity_); safe.replace("\\", "_"); safe.replace("\"", "_"); body += '"' + safe + '"';
  for (int ch = 0; ch < 2; ++ch) {
    body += ch ? ",\"b\":{" : ",\"a\":{"; body += "\"packets\":"; body += String(packets_[ch]);
    body += ",\"bytes\":"; body += String(bytes_[ch]); body += ",\"losses\":"; body += losses_[ch]; body += ",\"recent\":[";
    for (size_t n = 0; n < counts_[ch]; ++n) {
      const size_t pos = (heads_[ch] + kHistory - counts_[ch] + n) % kHistory; const PortalCapture &r = records_[ch][pos];
      if (n) body += ','; body += "{\"seq\":"; body += String(r.sequence); body += ",\"time_us\":"; body += String(r.timeUs);
      body += ",\"synthetic\":"; body += r.synthetic ? "true" : "false"; body += ",\"hex\":\"";
      static const char h[] = "0123456789ABCDEF"; for (uint16_t i = 0; i < r.length; ++i) { body += h[r.bytes[i] >> 4]; body += h[r.bytes[i] & 15]; }
      body += "\"}";
    } body += "]}";
  } body += '}'; server_.send(200, "application/json", body);
}

void WebPortal::scan() {
  if (!authenticated(true)) { sendJsonError(403, "denied"); return; }
  const int state = WiFi.scanComplete();
  if (state == WIFI_SCAN_RUNNING) { server_.send(202, "application/json", "{\"ssids\":[],\"pending\":true}"); return; }
  const uint32_t now = millis();
  if (state < 0) {
    if (now - lastScan_ < 10000) { sendJsonError(429, "rate_limited"); return; }
    lastScan_ = now; WiFi.scanNetworks(true, true, false, 150, 0);
    server_.send(202, "application/json", "{\"ssids\":[],\"pending\":true}"); return;
  }
  const int count = state; String body = "{\"ssids\":[";
  for (int i = 0; i < count && i < 20; ++i) { if (i) body += ','; String ssid = WiFi.SSID(i); ssid.replace("\\", "_"); ssid.replace("\"", "_"); body += '"' + ssid + '"'; }
  WiFi.scanDelete(); body += "]}"; server_.send(200, "application/json", body);
}

void WebPortal::configure() {
  if (!authenticated(true) || server_.header("Content-Length").toInt() > 512 || pendingVerification_ ||
      !server_.hasArg("ssid") || !server_.hasArg("password")) { sendJsonError(403, "denied"); return; }
  const String ssid = server_.arg("ssid"), password = server_.arg("password");
  if (!ssid.length() || ssid.length() > 32 || password.length() > 64) { sendJsonError(400, "invalid_size"); return; }
  ssid.toCharArray(pendingSsid_, sizeof(pendingSsid_)); password.toCharArray(pendingPassword_, sizeof(pendingPassword_));
  WiFi.begin(pendingSsid_, pendingPassword_); pendingVerification_ = true; verifyDeadline_ = millis() + 20000;
  server_.send(202, "application/json", "{\"status\":\"Перевірка з’єднання…\"}");
}

void WebPortal::service() {
  if (!setupActive_) return; server_.handleClient(); const uint32_t now = millis();
  if (pendingVerification_ && WiFi.status() == WL_CONNECTED) {
    Preferences prefs; if (prefs.begin("exo-transport", false)) { prefs.putString("ssid", pendingSsid_); prefs.putString("password", pendingPassword_); prefs.end(); }
    memset(pendingPassword_, 0, sizeof(pendingPassword_)); provisioned_ = true; stopSetup("setup_success"); return;
  }
  if (pendingVerification_ && static_cast<int32_t>(now - verifyDeadline_) >= 0) { WiFi.disconnect(false, false); memset(pendingPassword_, 0, sizeof(pendingPassword_)); pendingVerification_ = false; }
  if (static_cast<int32_t>(now - setupDeadline_) >= 0) stopSetup("setup_timeout");
}

void WebPortal::observe(const PortalCapture &capture) {
  const int ch = capture.channel == 'B' ? 1 : 0; records_[ch][heads_[ch]] = capture; heads_[ch] = (heads_[ch] + 1) % kHistory;
  if (counts_[ch] < kHistory) ++counts_[ch]; ++packets_[ch]; bytes_[ch] += capture.length; losses_[ch] = capture.lost;
}

void WebPortal::discontinuity(const char *reason, uint32_t generation) { std::snprintf(discontinuity_, sizeof(discontinuity_), "%s", reason); generation_ = generation; }
void WebPortal::sendJsonError(int code, const char *message) { String body = "{\"error\":"; body += '"' + String(message) + '"'; body += '}'; server_.send(code, "application/json", body); }
