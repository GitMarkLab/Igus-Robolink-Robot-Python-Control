# Zusätzliches DIO-Modul für die igus robolink DCi (ESP32 + CAN)

Stand 2026-12-06. Protokoll vom Original-DIO-Modul (CAN-ID 0x70 = 112) mitgeschnitten.

## CPRCANv2, DIO-Modul (500 kbit/s, Zyklus 20 ms)

| Richtung | ID | Daten | Bedeutung |
|---|---|---|---|
| Steuerung → Modul | BASE | `14 00 00 00 00 00 CNT DOUT` | zyklisch; DOUT Bit0..6 = 7 Ausgänge |
| Modul → Steuerung | BASE+1 | `ERR 00 00 00 00 CNT 00 00` | sofortige Antwort, CNT gespiegelt |
| Steuerung → Modul | BASE | `01 06` / `01 09` / `01 0A` / `01 CC` | Reset / Enable / Disable / Abfrage (DIO antwortet nicht) |

ERR-Bits: 0x04 = motor not enabled, 0x08 = comm watchdog. Nach Einschalten 0x0C, nach Reset 0x04, nach Enable 0x00.
Eingangsbits in der Antwort: **noch nicht gemessen** (Firmware nimmt Byte 2 an).

## Nummerierung in RobotControl
`CONFIG GetDIOModules` → `MODULE 112 7 7 20 20 MODULE 128 7 7 30 30`:
jedes Modul hat 7 DOut/7 DIn; Modul 1 = DOut/DIn 20–26, Modul 2 = 30–36 (CRI-Nummern).

## Anmelden des zweiten Moduls
- per CRI: `CRISTART 1 CONFIG SetDIOModules 112 128 0 0 0 0 0 0 0 0 CRIEND`
- RobotControl schreibt das sofort in die Projektdatei (`<DIOModule ID=.../>`).
- Zurück: `CONFIG SetDIOModules 112 0 0 0 0 0 0 0 0 0`

Test 2026-12-06 ohne Hardware: `vdio.py 0x80 40` auf dem igus-Pi antwortete als Modul 0x80, RobotControl
meldete „Adding DIO module with CAN ID 0x80“, DOut 30 setzte Bit0 beim virtuellen Modul. Danach zurück auf nur 112;
Projektdatei identisch mit dem Backup vom 2026-12-01.

## Firmware `igus_dio.ino` (ESP32, arduino-cli esp32:esp32 3.3.12)
- CAN: TX GPIO5, RX GPIO4 → SN65HVD230 (3,3 V), CAN-H/CAN-L an den igus-Bus (Abschluss beachten).
- Ausgänge GPIO 16,17,18,19,21,22,23 → MOSFET/ULN → 24 V Last.
- Eingänge GPIO 32,33,25,26,27,14 (max. 3,3 V! Optokoppler oder Teiler von 24 V).
- Watchdog: 200 ms keine Befehle → alle Ausgänge aus.
- Kompilieren: `~/arduino/arduino-cli compile --fqbn esp32:esp32:esp32 ~/arduino/igus_dio`

## Stand 2026-12-06: RP2040 läuft als zweites DIO-Modul (0x80)
- Eingangsbits gemessen: **Antwort-Byte 7**, Bit0 = DIn 30 (GP16 an GND → RobotControl DIn 30). Beide Firmwares stehen jetzt auf DIN_BYTE = 7.
- Ausgänge: DOut 30..36 → Bit0..6 von Byte 7 im Befehl → RP2040 GP6..GP12 (ESP32: GPIO16..23).
- RP2040-Firmware: igus_dio_rp2040.ino / .uf2 (ACAN2040). Über USB-Seriell (115200): "b1".."b7" = Byte-Position, "t" = Testmuster.
- Projektdatei enthält jetzt `<DIOModule ID="112"/>` und `<DIOModule ID="128"/>` (Sicherung ~/RL-DCi-5S-M.prj.bak-20261206 auf dem igus-Pi).
- Achtung: Beim Flashen/Reset zieht das RP2040 den TX-Pin auf Low → SN65HVD230 sendet dauerhaft dominant → Steuerung geht BUS-OFF. Abhilfe: 10 kΩ von GP5/CTX nach 3V3, oder vor dem Flashen CANH/CANL abklemmen. Danach igus-Pi neu starten (RobotControl nimmt den Bus nach "ip link … restart" nicht wieder auf).
