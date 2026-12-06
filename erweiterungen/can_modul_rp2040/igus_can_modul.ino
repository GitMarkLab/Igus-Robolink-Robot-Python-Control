// igus robolink DCi: universelles CAN-Modul (CPRCANv2) auf einem RP2040
// =====================================================================
// EINE Firmware-Datei (igus_can_modul.uf2), alle Einstellungen in config.txt (im Flash, LittleFS).
// config.txt per USB-Seriell (115200) einspielen:  python3 igus_modul.py /dev/ttyACM0 config.txt
// oder in einem Terminal:  "getconfig" (zeigt Datei), "putconfig" + Inhalt + Zeile "END" (speichert + Neustart),
// "status", "reboot", "defaults" (Werkseinstellung).
//
// Betriebsarten (mode=):
//   dio   : zusaetzliches DIO-Modul (7 Ausgaenge, 6 Eingaenge), z. B. can_id=0x80
//   achse : simulierte Achse (Gelenkmodul), z. B. can_id=0x60. Folgt der Sollposition
//           (optional mit Geschwindigkeitsgrenze) und meldet sie als Istposition zurueck.
//
// Protokoll (mitgeschnitten am Original, 2026-12-06):
//   Steuerung -> ID     : 14 VV P3 P2 P1 P0 CNT DOUT   (alle 20 ms; DIO: VV=00, P=0)
//                         01 06 Reset, 01 09 Enable, 01 0A Disable
//   Modul     -> ID+1   : ERR P3 P2 P1 P0 CNT XX DIN    (DIO: P=0; Eingangsbits in Byte 7)
//                         echte Achse z. B.: 04 00 00 06 1D 90 0E 80  (Pos = Tics, Byte6 ~Strom, Byte7 0x80)
//   echte Achsen senden zusaetzlich auf ID+3: 12 00 00 00 00 00 00 XX (Status, hier nicht nachgebildet)
//                         ERR: 0x0C nach Einschalten, 0x04 Reset/Disable, 0x00 enabled
// Board: rp2040:rp2040:rpipico, flash=2097152_262144 (256 KB Dateisystem)
// Bibliotheken: ACAN2040 (can2040), LittleFS (im Arduino-Pico-Core)

#include <ACAN2040.h>
#include <LittleFS.h>

#define FW_VERSION "2026-12-06"

// ---------------- Konfiguration (Standardwerte, werden von config.txt ueberschrieben) ----
struct Config {
  String mode = "dio";
  uint32_t can_id = 0x80;
  int can_tx = 5, can_rx = 4;
  int out_pins[8] = {6, 7, 8, 9, 10, 11, 12, -1};
  int n_out = 7;
  int in_pins[8] = {16, 17, 18, 19, 20, 21, -1, -1};
  int n_in = 6;
  bool in_active_low = true;
  int din_byte = 7;
  uint32_t watchdog_ms = 200;
  bool outputs_only_enabled = false;   // Ausgaenge nur schalten, wenn Modul enabled
  // Achse
  int32_t axis_start_pos = 0;          // Istposition nach dem Einschalten (Tics)
  int32_t axis_max_step = 0;           // max. Tics pro Zyklus (0 = folgt sofort)
  int axis_reply_byte6 = 0x0E;         // Byte 6 der Antwort (echte Achse: 0x0C..0x0E, vermutl. Strom)
  int axis_reply_byte7 = 0x80;         // Byte 7 der Antwort (echte Achse: 0x80), Eingaenge werden dazu-ODER-t
} cfg;

const char *DEFAULT_CONFIG =
  "# igus CAN-Modul (RP2040) - Konfiguration\r\n"
  "# Einspielen: python3 igus_modul.py /dev/ttyACM0 config.txt (Modul startet danach neu)\r\n"
  "# Zahlen dezimal oder hex (0x..). Pins = GPIO-Nummern (GPn). -1 = nicht benutzt.\r\n"
  "\r\n"
  "# Betriebsart: dio = DIO-Modul, achse = simulierte Achse\r\n"
  "mode=dio\r\n"
  "\r\n"
  "# CAN-ID (Steuerung sendet an diese ID, Antwort kommt auf ID+1)\r\n"
  "# Original-DIO = 0x70, Achsen = 0x10..0x50; frei z. B. 0x80 (DIO) oder 0x60 (Achse)\r\n"
  "can_id=0x80\r\n"
  "\r\n"
  "# Transceiver SN65HVD230: CTX an can_tx, CRX an can_rx\r\n"
  "can_tx=5\r\n"
  "can_rx=4\r\n"
  "\r\n"
  "# DIO: Ausgaenge (Bit0..6 = DOut n..n+6) und Eingaenge (Bit0..5 = DIn n..n+5)\r\n"
  "out_pins=6,7,8,9,10,11,12\r\n"
  "in_pins=16,17,18,19,20,21\r\n"
  "# 1 = Eingang aktiv, wenn Pin auf GND gezogen wird (Optokoppler/Taster gegen GND)\r\n"
  "in_active_low=1\r\n"
  "# Byte der Antwort mit den Eingangsbits (gemessen: 7)\r\n"
  "din_byte=7\r\n"
  "# 1 = Ausgaenge nur schalten, wenn das Modul freigegeben (enabled) ist\r\n"
  "outputs_only_enabled=0\r\n"
  "\r\n"
  "# Keine Nachricht von der Steuerung fuer so viele ms -> Ausgaenge aus\r\n"
  "watchdog_ms=200\r\n"
  "\r\n"
  "# Achse: Startposition (Tics) und max. Tics pro 20-ms-Zyklus (0 = folgt sofort)\r\n"
  "axis_start_pos=0\r\n"
  "axis_max_step=0\r\n"
  "# Antwort-Bytes 6/7 wie bei der echten Achse (gemessen: 0x0E / 0x80)\r\n"
  "axis_reply_byte6=0x0E\r\n"
  "axis_reply_byte7=0x80\r\n";

// ---------------- Hilfsfunktionen -----------------------------------------------------
long parseNum(String s) { s.trim(); return strtol(s.c_str(), nullptr, 0); }

int parseList(String s, int *dst, int maxn) {
  int n = 0;
  s.trim();
  while (s.length() && n < maxn) {
    int c = s.indexOf(',');
    String part = c < 0 ? s : s.substring(0, c);
    int v = parseNum(part);
    if (v >= 0) dst[n++] = v;
    if (c < 0) break;
    s = s.substring(c + 1);
  }
  for (int i = n; i < maxn; i++) dst[i] = -1;
  return n;
}

String cfgLog;

void applyLine(String line) {
  int h = line.indexOf('#'); if (h >= 0) line = line.substring(0, h);
  line.trim(); if (!line.length()) return;
  int eq = line.indexOf('='); if (eq < 0) return;
  String k = line.substring(0, eq), v = line.substring(eq + 1);
  k.trim(); k.toLowerCase(); v.trim();
  if (k == "mode") { v.toLowerCase(); cfg.mode = v; }
  else if (k == "can_id") cfg.can_id = parseNum(v);
  else if (k == "can_tx") cfg.can_tx = parseNum(v);
  else if (k == "can_rx") cfg.can_rx = parseNum(v);
  else if (k == "out_pins") cfg.n_out = parseList(v, cfg.out_pins, 7);
  else if (k == "in_pins") cfg.n_in = parseList(v, cfg.in_pins, 8);
  else if (k == "in_active_low") cfg.in_active_low = parseNum(v);
  else if (k == "din_byte") cfg.din_byte = constrain(parseNum(v), 1, 7);
  else if (k == "watchdog_ms") cfg.watchdog_ms = parseNum(v);
  else if (k == "outputs_only_enabled") cfg.outputs_only_enabled = parseNum(v);
  else if (k == "axis_start_pos") cfg.axis_start_pos = parseNum(v);
  else if (k == "axis_max_step") cfg.axis_max_step = parseNum(v);
  else if (k == "axis_reply_byte6") cfg.axis_reply_byte6 = parseNum(v);
  else if (k == "axis_reply_byte7") cfg.axis_reply_byte7 = parseNum(v);
  else { cfgLog += "unbekannt: " + k + "\n"; return; }
  cfgLog += k + "=" + v + "\n";
}

bool fsOk = false;

void loadConfig() {
  fsOk = LittleFS.begin();                    // formatiert beim ersten Mal automatisch
  if (!fsOk) { cfgLog += "LittleFS FEHLER, Standardwerte\n"; return; }
  if (!LittleFS.exists("/config.txt")) {
    File f = LittleFS.open("/config.txt", "w");
    if (f) { f.print(DEFAULT_CONFIG); f.close(); cfgLog += "config.txt neu angelegt\n"; }
  }
  File f = LittleFS.open("/config.txt", "r");
  if (!f) { cfgLog += "config.txt nicht lesbar\n"; return; }
  while (f.available()) applyLine(f.readStringUntil('\n'));
  f.close();
}

void printConfigFile() {
  File f = LittleFS.open("/config.txt", "r");
  Serial.println("---- config.txt ----");
  if (f) { while (f.available()) Serial.write(f.read()); f.close(); }
  Serial.println("\n---- END ----");
}

// ---------------- CAN ----------------------------------------------------------------
void canCallback(struct can2040 *cd, uint32_t notify, struct can2040_msg *msg);
ACAN2040 *can = nullptr;
volatile uint8_t qHead = 0, qTail = 0;
can2040_msg q[16];
volatile uint32_t rxAll = 0, errIrq = 0;
uint32_t myId = 0x80;

void canCallback(struct can2040 *cd, uint32_t notify, struct can2040_msg *msg) {
  if (notify == CAN2040_NOTIFY_RX) {
    rxAll++;
    if (msg->id == myId) {
      uint8_t n = (qHead + 1) & 15;
      if (n != qTail) { q[qHead] = *msg; qHead = n; }
    }
  } else if (notify == CAN2040_NOTIFY_ERROR) errIrq++;
}

// ---------------- Zustand ------------------------------------------------------------
bool isAxis = false;
uint8_t err = 0x0C, dout = 0;
uint32_t lastCmd = 0, rxCount = 0, txFail = 0;
int32_t axisPos = 0, axisTarget = 0;
uint8_t lastVel = 0;

void setOutputs(uint8_t bits) {
  for (int i = 0; i < cfg.n_out; i++) digitalWrite(cfg.out_pins[i], (bits >> i) & 1);
}
uint8_t readInputs() {
  uint8_t b = 0;
  for (int i = 0; i < cfg.n_in; i++) {
    bool lvl = digitalRead(cfg.in_pins[i]);
    if (lvl != cfg.in_active_low) b |= 1 << i;
  }
  return b;
}

void reply(uint8_t cnt) {
  can2040_msg m = {};
  m.id = myId + 1; m.dlc = 8;
  m.data[0] = err;
  if (isAxis) {
    m.data[1] = axisPos >> 24; m.data[2] = axisPos >> 16; m.data[3] = axisPos >> 8; m.data[4] = axisPos;
    m.data[6] = cfg.axis_reply_byte6;
    m.data[7] = cfg.axis_reply_byte7;
  }
  m.data[5] = cnt;
  m.data[cfg.din_byte] |= readInputs();
  if (!can->ok_to_send() || !can->send_message(&m)) txFail++;
}

void setup() {
  // CAN-TX sofort auf rezessiv (High), sonst zieht der Pin-Reset-Zustand den Bus auf dominant
  pinMode(5, OUTPUT); digitalWrite(5, HIGH);
  Serial.begin(115200);
  loadConfig();
  if (cfg.can_tx != 5) { pinMode(5, INPUT); pinMode(cfg.can_tx, OUTPUT); digitalWrite(cfg.can_tx, HIGH); }
  isAxis = cfg.mode.startsWith("achse") || cfg.mode.startsWith("axis");
  myId = cfg.can_id;
  axisPos = axisTarget = cfg.axis_start_pos;
  for (int i = 0; i < cfg.n_out; i++) { pinMode(cfg.out_pins[i], OUTPUT); digitalWrite(cfg.out_pins[i], LOW); }
  for (int i = 0; i < cfg.n_in; i++) pinMode(cfg.in_pins[i], cfg.in_active_low ? INPUT_PULLUP : INPUT_PULLDOWN);

  can = new ACAN2040(0, cfg.can_tx, cfg.can_rx, 500000, F_CPU, canCallback);
  can->begin();
}

void printStatus() {
  if (isAxis)
    Serial.printf("igus %s 0x%03X  busRx %lu  rx %lu  SOLL %ld  IST %ld  VV %02X  DOUT %02X  DIN %02X  ERR %02X  txFail %lu  canErr %lu\n",
                  cfg.mode.c_str(), myId, rxAll, rxCount, (long)axisTarget, (long)axisPos, lastVel, dout, readInputs(), err, txFail, errIrq);
  else
    Serial.printf("igus %s 0x%03X  busRx %lu  rx %lu  DOUT %02X  DIN %02X  ERR %02X  txFail %lu  canErr %lu\n",
                  cfg.mode.c_str(), myId, rxAll, rxCount, dout, readInputs(), err, txFail, errIrq);
}

// Befehle ueber USB-Seriell. Achtung: Flash-Schreiben stoppt kurz alles (auch CAN) -> danach Neustart.
void handleSerial() {
  String c = Serial.readStringUntil('\n'); c.trim();
  if (c == "status") { Serial.print("Firmware " FW_VERSION "\n"); Serial.print(cfgLog); printStatus(); }
  else if (c == "getconfig") printConfigFile();
  else if (c == "reboot") rp2040.reboot();
  else if (c == "defaults") {
    File f = LittleFS.open("/config.txt", "w"); if (f) { f.print(DEFAULT_CONFIG); f.close(); }
    Serial.println("OK Werkseinstellung, Neustart"); delay(100); rp2040.reboot();
  } else if (c == "putconfig") {
    String txt; uint32_t t0 = millis();
    Serial.setTimeout(3000);
    while (millis() - t0 < 30000) {
      String l = Serial.readStringUntil('\n');
      String lt = l; lt.trim();
      if (lt == "END") break;
      txt += l; if (!l.endsWith("\r")) txt += "\r"; txt += "\n";
      t0 = millis();
    }
    Serial.setTimeout(1000);
    File f = LittleFS.open("/config.txt", "w");
    if (f) { f.print(txt); f.close(); Serial.printf("OK %u Bytes gespeichert, Neustart\n", txt.length()); }
    else Serial.println("FEHLER beim Speichern");
    delay(100); rp2040.reboot();
  } else if (c.length()) Serial.println("Befehle: status, getconfig, putconfig ... END, defaults, reboot");
}

void loop() {
  while (qTail != qHead) {
    can2040_msg m = q[qTail]; qTail = (qTail + 1) & 15;
    rxCount++; lastCmd = millis();
    if (m.dlc >= 8 && m.data[0] == 0x14) {
      dout = m.data[7] & 0x7F;
      if (!cfg.outputs_only_enabled || err == 0) setOutputs(dout); else setOutputs(0);
      if (isAxis) {
        lastVel = m.data[1];
        axisTarget = (int32_t)((uint32_t)m.data[2] << 24 | (uint32_t)m.data[3] << 16 | (uint32_t)m.data[4] << 8 | m.data[5]);
        int32_t d = axisTarget - axisPos;
        if (cfg.axis_max_step > 0) d = constrain(d, -cfg.axis_max_step, cfg.axis_max_step);
        axisPos += d;
      }
      reply(m.data[6]);
    } else if (m.dlc >= 2 && m.data[0] == 0x01) {
      if (m.data[1] == 0x06 || m.data[1] == 0x0A) err = 0x04;
      else if (m.data[1] == 0x09) err = 0x00;
      Serial.printf("CMD 01 %02X -> ERR %02X\n", m.data[1], err);
    } else {                                   // unbekannte Befehle protokollieren (zum Lernen)
      Serial.printf("? ID %03X [%d]", m.id, m.dlc);
      for (int i = 0; i < m.dlc && i < 8; i++) Serial.printf(" %02X", m.data[i]);
      Serial.println();
    }
  }
  if (lastCmd && millis() - lastCmd > cfg.watchdog_ms) {
    setOutputs(0); lastCmd = 0; err = 0x0C; Serial.println("Timeout: Ausgaenge aus");
  }
  if (Serial.available()) handleSerial();
  static uint32_t lastPrint = 0;
  if (millis() - lastPrint > 2000) { lastPrint = millis(); printStatus(); }
}
