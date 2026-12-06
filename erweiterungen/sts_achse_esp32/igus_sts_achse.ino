// igus robolink DCi: externe Achse E1 (CPRCANv2, CAN-ID 0x60) mit Feetech-STS-Servo auf ESP32
// ===========================================================================================
// Hardware A (ermittelt 2026-12-06): ESP32 DevKit, Servo-Halbduplex ueber 74LS241 + Pegelwandler:
//   UART2 TX = GPIO17, RX = GPIO16, DIR = GPIO23 (HIGH = Senden). Servo ID 1, 1 Mbit/s.
// Hardware B: Waveshare-Servoadapter im UART-Modus (Jumper auf UART), kein DIR -> mit -DS_DIR=-1 bauen:
//   Aufbau 2026-12-06 (NodeMCU ESP-32S): Adapter-TX -> P17, Adapter-RX -> P16 -> bauen mit
//   -DS_DIR=-1 -DS_TX=16 -DS_RX=17  (ESP sendet auf GPIO16, empfaengt auf GPIO17)
//   CAN: SN65HVD230, CTX = GPIO5, CRX = GPIO4, 10 kOhm CTX -> 3V3.
// Protokoll (gemessen am Original):
//   Steuerung -> 0x60 : 14 VV P3 P2 P1 P0 CNT DOUT  (Soll in Tics, alle 20 ms)
//                       01 06 Reset, 01 09 Enable, 01 0A Disable
//   Achse     -> 0x61 : ERR P3 P2 P1 P0 CNT B6 B7    (Ist in Tics; B6 ~ Last, B7 = 0x80)
// Umrechnung: Tics = Servoschritte - SERVO_MITTE  (Projekt: GearScale 11.378 -> 1 Tic = 1 Schritt = 0,088 Grad)
// Sicherheit: Drehmoment nur nach Enable; aus bei Disable/Reset/Watchdog (200 ms ohne Befehl).
// Seriell (115200): "status", "torque0" (Drehmoment aus), "scan".

#include "driver/twai.h"

// ---------------- Einstellungen ----------------
const uint16_t CAN_ID = 0x60;
const gpio_num_t CAN_TX = GPIO_NUM_5, CAN_RX = GPIO_NUM_4;
#ifndef S_TX
#define S_TX 17
#endif
#ifndef S_RX
#define S_RX 16
#endif
#ifndef S_DIR
#define S_DIR 23                           // -1 = kein Richtungspin (z. B. Waveshare-Servoadapter im UART-Modus)
#endif
const bool DIR_SEND = HIGH;
const uint8_t SERVO_ID = 1;
const long SERVO_BAUD = 1000000;
const int SERVO_MITTE = 2048;              // E1 = 0 Grad
const int SERVO_MIN = 100, SERVO_MAX = 3996; // Schritte, ca. +-170 Grad um die Mitte
const uint16_t SERVO_SPEED = 0;            // 0 = max. (Bahn kommt von der Steuerung)
const uint8_t SERVO_ACC = 0;
const uint32_t WATCHDOG_MS = 200;

// STS-Register
const uint8_t REG_TORQUE = 0x28, REG_ACC = 0x29, REG_GOAL = 0x2A, REG_PRESENT = 0x38;

// ---------------- Servo-Bus ----------------
uint8_t lastSent[16]; int lastSentN = 0;
void sendPkt(const uint8_t *p, int n) {
  while (Serial2.available()) Serial2.read();
  memcpy(lastSent, p, n); lastSentN = n;
  if (S_DIR >= 0) digitalWrite(S_DIR, DIR_SEND);
  Serial2.write(p, n); Serial2.flush();
  if (S_DIR >= 0) digitalWrite(S_DIR, !DIR_SEND);
}
int readReply(uint8_t *b, int maxn, uint32_t tmo_us = 2500) {
  int n = 0; uint32_t t0 = micros();
  while (micros() - t0 < tmo_us && n < maxn) if (Serial2.available()) { b[n++] = Serial2.read(); t0 = micros(); }
  if (n >= lastSentN && memcmp(b, lastSent, lastSentN) == 0) {   // eigenes Echo (Adapter ohne Richtungsumschaltung)
    memmove(b, b + lastSentN, n - lastSentN); n -= lastSentN;
  }
  for (int i = 0; i + 5 <= n; i++)                       // Antwort FF FF ID LEN ERR ...
    if (b[i] == 0xFF && b[i+1] == 0xFF && b[i+2] == SERVO_ID && i + 4 + b[i+3] <= n) {
      if (i) memmove(b, b + i, n - i);
      return n - i;
    }
  return 0;
}
uint8_t chk(const uint8_t *p, int n) { uint8_t s = 0; for (int i = 2; i < n; i++) s += p[i]; return ~s; }

bool writeReg(uint8_t reg, const uint8_t *data, int len, bool wantReply = true) {
  uint8_t p[16] = {0xFF, 0xFF, SERVO_ID, (uint8_t)(len + 3), 0x03, reg};
  memcpy(p + 6, data, len); p[6 + len] = chk(p, 6 + len);
  sendPkt(p, 7 + len);
  if (!wantReply) return true;
  uint8_t b[16]; return readReply(b, 16) > 0;
}
struct ServoState { bool ok; int pos, speed, load, volt, temp; uint8_t err; } sv = {};
uint32_t servoFails = 0;

bool readState() {
  uint8_t p[8] = {0xFF, 0xFF, SERVO_ID, 4, 0x02, REG_PRESENT, 8, 0}; p[7] = chk(p, 7);
  sendPkt(p, 8);
  uint8_t b[24]; int n = readReply(b, 24);
  if (n < 14 || b[3] != 10) { sv.ok = false; servoFails++; return false; }
  const uint8_t *d = b + 5;
  auto s16 = [](int v) { return (v & 0x8000) ? -(v & 0x7FFF) : v; };   // STS: Bit 15 = Vorzeichen
  sv.err = b[4]; sv.pos = s16(d[0] | d[1] << 8); sv.speed = s16(d[2] | d[3] << 8);
  sv.load = s16(d[4] | d[5] << 8); sv.volt = d[6]; sv.temp = d[7]; sv.ok = true;
  return true;
}
void torque(bool on) { uint8_t v = on; writeReg(REG_TORQUE, &v, 1); }
void goal(int pos) {
  uint8_t d[6] = {(uint8_t)pos, (uint8_t)(pos >> 8), 0, 0, (uint8_t)SERVO_SPEED, (uint8_t)(SERVO_SPEED >> 8)};
  writeReg(REG_GOAL, d, 6);              // Antwort abwarten, sonst kollidiert sie mit dem naechsten Paket
}

// ---------------- Zustand ----------------
uint8_t err = 0x0C;            // nach Einschalten wie echte Achse
bool enabled = false, torqueOn = false;
uint32_t lastCmd = 0, rxCount = 0, txFail = 0;
int32_t target = 0, lastGoal = INT32_MIN;

uint8_t igusError() {
  uint8_t e = enabled ? 0x00 : 0x04;           // 0x04 = Motor nicht freigegeben
  if (!sv.ok) e |= 0x08;                       // Kommunikation (Servo antwortet nicht)
  if (sv.ok && (sv.err & 0x04)) e |= 0x01;     // Servo-Uebertemperatur -> TEMP
  if (sv.ok && (sv.err & 0x20)) e |= 0x40;     // Servo-Ueberlast -> Ueberstrom
  return e;
}

void canReply(uint8_t cnt) {
  twai_message_t m = {};
  m.identifier = CAN_ID + 1; m.data_length_code = 8;
  int32_t ist = sv.ok ? sv.pos - SERVO_MITTE : target;
  m.data[0] = err == 0x0C ? 0x0C : igusError();
  m.data[1] = ist >> 24; m.data[2] = ist >> 16; m.data[3] = ist >> 8; m.data[4] = ist;
  m.data[5] = cnt;
  int l = abs(sv.load) / 8; m.data[6] = l > 255 ? 255 : l;       // Last 0..1000 -> 0..125
  m.data[7] = 0x80;
  if (twai_transmit(&m, pdMS_TO_TICKS(2)) != ESP_OK) txFail++;
}

void setup() {
  Serial.begin(115200);
  if (S_DIR >= 0) { pinMode(S_DIR, OUTPUT); digitalWrite(S_DIR, !DIR_SEND); }
  Serial2.begin(SERVO_BAUD, SERIAL_8N1, S_RX, S_TX);
  delay(50);
  torque(false); torqueOn = false;
  uint8_t acc = SERVO_ACC; writeReg(REG_ACC, &acc, 1);
  readState();
  target = sv.ok ? sv.pos - SERVO_MITTE : 0;

  twai_general_config_t g = TWAI_GENERAL_CONFIG_DEFAULT(CAN_TX, CAN_RX, TWAI_MODE_NORMAL);
  twai_timing_config_t t = TWAI_TIMING_CONFIG_500KBITS();
  twai_filter_config_t f = {.acceptance_code = (uint32_t)CAN_ID << 21, .acceptance_mask = ~(0x7FFu << 21), .single_filter = true};
  bool ok = twai_driver_install(&g, &t, &f) == ESP_OK && twai_start() == ESP_OK;
  Serial.printf("igus STS-Achse 0x%03X: CAN %s, Servo %s (Pos %d, %.1f V)\n", CAN_ID, ok ? "ok" : "FEHLER",
                sv.ok ? "ok" : "antwortet nicht", sv.pos, sv.volt / 10.0);
}

void printStatus() {
  Serial.printf("rx %lu  en %d  torque %d  SOLL %ld  IST %d  Last %d  %.1f V  %d C  ServoErr %02X  igusErr %02X  servoFails %lu  txFail %lu\n",
                rxCount, enabled, torqueOn, (long)target, sv.pos - SERVO_MITTE, sv.load, sv.volt / 10.0, sv.temp, sv.err,
                err == 0x0C ? 0x0C : igusError(), servoFails, txFail);
}

void loop() {
  twai_message_t m;
  if (twai_receive(&m, pdMS_TO_TICKS(5)) == ESP_OK && m.identifier == CAN_ID && !m.rtr) {
    rxCount++; lastCmd = millis();
    if (m.data_length_code >= 8 && m.data[0] == 0x14) {
      target = (int32_t)((uint32_t)m.data[2] << 24 | (uint32_t)m.data[3] << 16 | (uint32_t)m.data[4] << 8 | m.data[5]);
      if (enabled && torqueOn) {
        int g = constrain(target + SERVO_MITTE, SERVO_MIN, SERVO_MAX);
        if (g != lastGoal) { goal(g); lastGoal = g; }
      }
      readState();
      canReply(m.data[6]);
    } else if (m.data_length_code >= 2 && m.data[0] == 0x01) {
      switch (m.data[1]) {
        case 0x06: err = 0x04; enabled = false; torque(false); torqueOn = false; break;          // Reset
        case 0x09:                                                                              // Enable
          readState();
          if (sv.ok) { goal(sv.pos); lastGoal = INT32_MIN; }   // genau am Ist-Ort festhalten (kein Ruck)
          torque(true); torqueOn = true; enabled = true; err = 0x00; break;
        case 0x0A: err = 0x04; enabled = false; torque(false); torqueOn = false; break;          // Disable
      }
      Serial.printf("CMD 01 %02X -> enabled %d\n", m.data[1], enabled);
    }
  }
  if (lastCmd && millis() - lastCmd > WATCHDOG_MS) {
    lastCmd = 0; enabled = false; err = 0x0C;
    torque(false); torqueOn = false;
    Serial.println("Watchdog: keine Steuerung -> Drehmoment aus");
  }
  if (Serial.available()) {
    String c = Serial.readStringUntil('\n'); c.trim();
    if (c == "torque0") { torque(false); torqueOn = false; enabled = false; }
    else if (c == "scan") { readState(); }
    printStatus();
  }
  static uint32_t lastPrint = 0, lastPoll = 0;
  if (!lastCmd && millis() - lastPoll > 200) { lastPoll = millis(); readState(); }   // ohne CAN trotzdem Servo beobachten
  if (millis() - lastPrint > 2000) { lastPrint = millis(); printStatus(); }
}
