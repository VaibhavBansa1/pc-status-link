// PC Status Link, ESP8266 side.
//  - Wakes the PC with a Wake-on-LAN packet.
//  - Relays phone commands (Blynk) to the PC agent and PC status to Blynk.
// The PC agent calls POST /sync every 2 seconds. Both directions are signed
// with HMAC-SHA256 using LINK_SECRET.
#include "settings.h"
#include <Arduino.h>
#include <Crypto.h>
#include <ESP8266WebServer.h>
#include <ESP8266WiFi.h>
#include <WiFiUdp.h>
#include <BlynkSimpleEsp8266.h>

#define PIN_STATUS V10
#define PIN_CPU    V11
#define PIN_RAM    V12
#define PIN_CMD    V13

const unsigned long PC_TIMEOUT = 15000;            // no sync for this long = PC off
const unsigned long COMMAND_TTL = 10000;           // undelivered commands expire
const unsigned long REPORT_EVERY = 15UL * 60000UL; // Blynk free plan has a message limit
const int CMD_REFRESH = 6;

ESP8266WebServer server(80);
WiFiUDP udp;

uint64_t lastSeq = 0;
unsigned long lastSync = 0, commandAt = 0, lastReport = 0;
bool pcOn = false, reportNow = true;
int pendingCommand = 0;
int cpu = 0, ram = 0;
String note;

String sign(const String &text) {
  String hex = experimental::crypto::SHA256::hmac(text, LINK_SECRET, strlen(LINK_SECRET), 32);
  hex.toLowerCase();  // the library returns uppercase, Python uses lowercase
  return hex;
}

bool sameText(const String &a, const String &b) {
  if (a.length() != b.length()) return false;
  uint8_t diff = 0;
  for (size_t i = 0; i < a.length(); i++) diff |= a[i] ^ b[i];
  return diff == 0;
}

void wakePc() {
  const uint8_t mac[6] = {PC_MAC};
  uint8_t packet[102];
  memset(packet, 0xFF, 6);
  for (int i = 6; i < 102; i++) packet[i] = mac[i % 6];
  for (int i = 0; i < 3; i++) {
    udp.beginPacket(WiFi.broadcastIP(), 9);
    udp.write(packet, sizeof(packet));
    udp.endPacket();
    delay(50);
  }
  Serial.println("Wake-on-LAN sent");
  note = pcOn ? "" : "wake sent";
  reportNow = true;
}

// Body: seq|cpu|ram|note|signature   Reply: command|signature
void handleSync() {
  const String body = server.arg("plain");
  const int cut = body.lastIndexOf('|');
  if (body.length() > 200 || cut < 0 || !sameText(body.substring(cut + 1), sign(body.substring(0, cut)))) {
    server.send(403, "text/plain", "bad signature");
    return;
  }
  const int a = body.indexOf('|'), b = body.indexOf('|', a + 1), c = body.indexOf('|', b + 1);
  if (b < 0 || c < 0 || c >= cut) {
    server.send(400, "text/plain", "bad format");
    return;
  }
  const String seqText = body.substring(0, a);
  const uint64_t seq = strtoull(seqText.c_str(), nullptr, 10);
  if (seq <= lastSeq) {  // an old message sent again
    server.send(409, "text/plain", "old message");
    return;
  }
  lastSeq = seq;
  lastSync = millis();
  cpu = body.substring(a + 1, b).toInt();
  ram = body.substring(b + 1, c).toInt();
  const String newNote = body.substring(c + 1, cut);
  if (newNote.length()) {
    note = newNote;
    reportNow = true;
  }
  if (!pcOn) {
    pcOn = true;
    if (!newNote.length()) note = "";
    reportNow = true;
  }
  const String command(pendingCommand);
  pendingCommand = 0;
  server.send(200, "text/plain", command + "|" + sign(seqText + "|" + command));
}

BLYNK_WRITE(PIN_CMD) {
  const int code = param.asInt();
  if (code < 1 || code > 6) return;
  Blynk.virtualWrite(PIN_CMD, 0);
  if (code == CMD_REFRESH) {
    reportNow = true;
  } else if (!pcOn) {
    note = "command ignored";
    reportNow = true;
  } else {
    pendingCommand = code;
    commandAt = millis();
  }
}

// The existing power button, whichever virtual pin it uses.
BLYNK_WRITE_DEFAULT() {
  if (request.pin < PIN_STATUS || request.pin > PIN_CMD) {
    if (param.asInt() == 1) wakePc();
  }
}

void report() {
  String text = pcOn ? "PC on" : "PC off";
  if (note.length()) text += ": " + note;
  Blynk.virtualWrite(PIN_STATUS, text);
  Blynk.virtualWrite(PIN_CPU, pcOn ? cpu : 0);
  Blynk.virtualWrite(PIN_RAM, pcOn ? ram : 0);
  reportNow = false;
  lastReport = millis();
}

void setup() {
  Serial.begin(115200);
  WiFi.mode(WIFI_STA);
  WiFi.persistent(false);
  WiFi.setAutoReconnect(true);
  WiFi.config(IPAddress(ESP_IP), IPAddress(ROUTER_IP), IPAddress(SUBNET), IPAddress(ROUTER_IP));
  WiFi.begin(WIFI_NAME, WIFI_PASSWORD);
  udp.begin(4009);
  server.on("/sync", HTTP_POST, handleSync);
  server.begin();
  Blynk.config(BLYNK_AUTH_TOKEN, BLYNK_SERVER, 80);
}

void loop() {
  server.handleClient();
  if (WiFi.status() == WL_CONNECTED) Blynk.run();

  const unsigned long now = millis();
  if (pcOn && now - lastSync > PC_TIMEOUT) {
    pcOn = false;
    note = "";
    pendingCommand = 0;
    reportNow = true;
  }
  if (pendingCommand && now - commandAt > COMMAND_TTL) pendingCommand = 0;
  if (Blynk.connected() && (reportNow || (pcOn && now - lastReport > REPORT_EVERY))) report();
}
