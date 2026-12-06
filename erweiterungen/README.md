# Erweiterungen für die igus robolink DCi (CPRCANv2)

Eigenbau-Module am internen CAN-Bus der Steuerung (500 kbit/s, Zyklus 20 ms), Stand 2026-12-06.
Getestet mit RobotControl V980-14-002-3 (Embedded, Raspberry Pi) und iRC V14.

| Ordner | Was | Status |
|---|---|---|
| `dio_modul_esp32/` | Zusätzliches DIO-Modul (7 Ausgänge, 6 Eingänge) auf ESP32, Schaltpläne für ESP32/ESPDuino/RP2040/Blue Pill, `vdio.py` = virtuelles Modul per SocketCAN | ESP32-Firmware kompiliert; Protokoll mit virtuellem Modul + RP2040 am echten Bus verifiziert |
| `can_modul_rp2040/` | **Eine** Firmware (UF2) für RP2040: DIO-Modul *oder* simulierte Achse, Einstellung per `config.txt` (`igus_modul.py`) | am echten Bus getestet (DIO 0x80, Achse 0x60) |
| `sts_achse_esp32/` | Externe Achse E1 mit Feetech-STS-Servo (ESP32 + CAN + Servoadapter) | am echten Roboter gefahren (iRC und CRI) |

## Protokoll (am Original mitgeschnitten)
- Steuerung → ID: `14 VV P3 P2 P1 P0 CNT DOUT` alle 20 ms (Achse: VV=0x80, P = Soll in Tics; DIO: VV=0, DOUT Bit0..6)
- Modul → ID+1: `ERR P3 P2 P1 P0 CNT B6 B7` (Achse z. B. `04 00 00 06 1D 90 0E 80`; DIO: Eingänge in B7)
- `01 06` Reset (ERR 0x04), `01 09` Enable (ERR 0x00), `01 0A` Disable (ERR 0x04); nach dem Einschalten ERR 0x0C
- ERR-Bits: 0x01 Übertemperatur, 0x02 Unterspannung/Not-Aus, 0x04 Motor nicht freigegeben, 0x08 Kommunikation, 0x10 Schleppfehler, 0x20 Encoder, 0x40 Überstrom, 0x80 Treiber
- Echte Achsen senden zusätzlich auf ID+3 `12 00 00 00 00 00 00 XX` (Status, wird nicht benötigt)
- Referenzieren einer Zusatzachse: Befehlsablauf noch nicht mitgeschnitten (Servo mit Absolutgeber braucht keine Referenzfahrt)

## In RobotControl eintragen (`Data/Projects/robolink/RL-DCi-5S-M.prj` auf der Steuerung)
- DIO: `<DIOModule ID="128"/>` (oder per CRI `CONFIG SetDIOModules 112 128 0 0 0 0 0 0 0 0`, wird sofort in die .prj geschrieben) → DOut/DIn 30–36 (iRC zählt 31–37)
- Achse: `<ExternalAxis Type="" Kinematic="Independent" Number="0" ID="96" MotionMode="Position" GearScale="11.378" Min="-170" Max="170" VelMax="90" Acc="900" AccInc="3000" DirectionAngleToY="0" lz0="0" Dir="1" Offset="0"/>`
  (Vorlage aus den iRC-Beispielprojekten, z. B. `REBEL-6DOF-01-7thAxis.prj`). Bis zu 3 Zusatzachsen (E1–E3).
- Danach RobotControl bzw. Steuerung neu starten. Log: „External Joint 0: CAN ID 0x60 - GearScale …“.

## Per CRI fahren
- E1: `CMD Move RelativeJoint 0 0 0 0 0 0 <dE1> 0 0 <vel%>` (E1 = erstes Zusatzfeld) bzw. `CMD Move Joint …`
- **Achtung:** `CMD Move Cart …` setzt beim 5-Achser E1 auf 0, egal was in den Zusatzfeldern steht → erst kartesisch, dann E1 per Joint-Befehl.
- In `STATUS … POSJOINTCURRENT` steht E1 an 6. Stelle (A6-Platz beim 5-Achser).
- Solange iRC verbunden ist, ignoriert die Steuerung Befehle anderer CRI-Clients.

## Hardware-Hinweise
- Transceiver SN65HVD230 (3,3 V). **10 kΩ von CTX nach 3V3**, sonst zieht der Mikrocontroller beim Flashen/Reset den Bus dominant → Steuerung geht BUS-OFF (MCP2515 ohne Auto-Restart, nur Neustart hilft).
- 120-Ω-Abschluss auf dem Transceiver-Modul entfernen, CAN-GND mit der Steuerungsmasse verbinden.
