// igus robolink DCi: zusaetzliches DIO-Modul (CPRCANv2) auf einem ESP32
// ---------------------------------------------------------------------
// Protokoll (mitgeschnitten am Original-DIO 0x70, 2026-12-06):
//   Steuerung -> BASE   : 14 00 00 00 00 00 CNT DOUT   (alle 20 ms, DOUT Bit0..6 = DOut n..n+6)
//                         01 06 = Reset, 01 09 = Enable, 01 0A = Disable, 01 CC = Abfrage (keine Antwort)
//   Modul     -> BASE+1 : ERR 00 00 00 00 CNT 00 00      (sofort, CNT gespiegelt)
//                         ERR: 0x0C nach Einschalten, 0x04 nach Reset/Disable, 0x00 enabled
//   Eingangsbits stehen in Antwort-Byte 7 (Bit0 = erster DIn), gemessen 2026-12-06.
// In der Projektdatei (RL-DCi-5S-M.prj) wird das Modul mit <DIOModule ID="..."/> eingetragen
// bzw. per CRI: CONFIG SetDIOModules 112 <BASE> ...
//
// Hardware: ESP32 + SN65HVD230 (3,3 V). CAN 500 kbit/s. Ausgaenge ueber MOSFET/ULN auf 24 V,
// Eingaenge ueber Optokoppler/Spannungsteiler (max 3,3 V an den GPIOs!).

#include "driver/twai.h"

// ---- Einstellungen ---------------------------------------------------------
const uint16_t BASE = 0x80;          // CAN-ID des Moduls (Original-DIO = 0x70 = 112). 0x80 = 128
const gpio_num_t CAN_TX = GPIO_NUM_5;
const gpio_num_t CAN_RX = GPIO_NUM_4;
// #define ESPDUINO32            // fuer ESPDuino-32 (Uno-Format) einkommentieren
#ifdef ESPDUINO32
const int OUT_PINS[7] = {16, 17, 18, 19, 23, 26, 27};   // D5 D4 D13 D12 D11 D2 D6
const int IN_PINS[6]  = {34, 35, 36, 39, 25, 14};       // A3 A2 A4 A5 D3 D7 (34-39: externer 10k Pullup!)
#else
const int OUT_PINS[7] = {16, 17, 18, 19, 21, 22, 23};   // DOut-Bits 0..6
const int IN_PINS[6]  = {32, 33, 25, 26, 27, 14};       // DIn-Bits 0..5 (Optokoppler, aktiv low)
#endif
const int DIN_BYTE = 7;              // gemessen 2026-12-06 (RP2040-Test): Eingangsbits in Antwort-Byte 7
const uint32_t WATCHDOG_MS = 200;    // keine Befehle -> Ausgaenge aus
// ---------------------------------------------------------------------------

uint8_t err = 0x0C;
uint8_t dout = 0;
uint32_t lastCmd = 0, rxCount = 0;

void setOutputs(uint8_t bits) {
  for (int i = 0; i < 7; i++) digitalWrite(OUT_PINS[i], (bits >> i) & 1);
}

uint8_t readInputs() {
  uint8_t b = 0;
  for (int i = 0; i < 6; i++) if (!digitalRead(IN_PINS[i])) b |= 1 << i;   // PC817 zieht nach GND = aktiv
  return b;
}

void reply(uint8_t cnt) {
  twai_message_t m = {};
  m.identifier = BASE + 1;
  m.data_length_code = 8;
  m.data[0] = err;
  m.data[DIN_BYTE] = readInputs();
  m.data[5] = cnt;
  twai_transmit(&m, pdMS_TO_TICKS(2));
}

void setup() {
  Serial.begin(115200);
  for (int p : OUT_PINS) { pinMode(p, OUTPUT); digitalWrite(p, LOW); }
  for (int p : IN_PINS) pinMode(p, (p >= 34) ? INPUT : INPUT_PULLUP);   // GPIO34-39: kein interner Pullup -> externer 10k nach 3V3 Pflicht

  twai_general_config_t g = TWAI_GENERAL_CONFIG_DEFAULT(CAN_TX, CAN_RX, TWAI_MODE_NORMAL);
  twai_timing_config_t t = TWAI_TIMING_CONFIG_500KBITS();
  // nur Nachrichten an BASE annehmen (11-Bit-ID steht in den oberen Bits)
  twai_filter_config_t f = {.acceptance_code = (uint32_t)BASE << 21,
                            .acceptance_mask = ~(0x7FFu << 21),
                            .single_filter = true};
  if (twai_driver_install(&g, &t, &f) != ESP_OK || twai_start() != ESP_OK) {
    Serial.println("CAN start FEHLER");
  } else {
    Serial.printf("igus DIO-Modul bereit, CAN-ID 0x%03X\n", BASE);
  }
}

void loop() {
  twai_message_t m;
  if (twai_receive(&m, pdMS_TO_TICKS(10)) == ESP_OK && m.identifier == BASE && !m.rtr) {
    rxCount++;
    lastCmd = millis();
    if (m.data_length_code >= 8 && m.data[0] == 0x14) {          // zyklischer Befehl
      dout = m.data[7] & 0x7F;
      // Ausgaenge nur schalten, wenn enabled (wie das Original? -> noch pruefen)
      setOutputs(dout);
      reply(m.data[6]);
    } else if (m.data_length_code >= 2 && m.data[0] == 0x01) {   // Steuerbefehle
      switch (m.data[1]) {
        case 0x06: err = 0x04; break;   // Reset
        case 0x09: err = 0x00; break;   // Enable
        case 0x0A: err = 0x04; break;   // Disable
        default: break;                 // 0xCC u. a.: keine Antwort
      }
      Serial.printf("CMD 01 %02X -> ERR %02X\n", m.data[1], err);
    }
  }
  if (lastCmd && millis() - lastCmd > WATCHDOG_MS) {   // Steuerung weg -> sicher aus
    setOutputs(0);
    lastCmd = 0;
    err = 0x0C;
    Serial.println("Timeout: Ausgaenge aus");
  }
  static uint32_t lastPrint = 0;
  if (millis() - lastPrint > 2000) {
    lastPrint = millis();
    Serial.printf("rx %lu  DOUT %02X  DIN %02X  ERR %02X\n", rxCount, dout, readInputs(), err);
  }
}
