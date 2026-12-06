# igus CAN-Modul (RP2040) – eine Firmware, Konfiguration per Datei

Stand 2026-12-06. Läuft am igus robolink DCi (CPRCANv2, 500 kbit/s) als **DIO-Modul** oder **simulierte Achse**.

## Dateien
| Datei | Zweck |
|---|---|
| `igus_can_modul.ino.uf2` | Firmware (einmalig flashen: BOOT halten, USB anstecken, Datei auf Laufwerk RPI-RP2 ziehen) |
| `config_vorlage.txt` | kommentierte Vorlage mit allen Einstellungen |
| `config_dio_0x80.txt`, `config_achse_0x60.txt` | fertige Konfigurationen |
| `igus_modul.py` | Konfiguration einspielen / auslesen (braucht pyserial) |
| `igus_can_modul.ino` | Quelltext (arduino-pico 6.4, ACAN2040, LittleFS; FQBN `rp2040:rp2040:rpipico:flash=2097152_65536`) |

## Konfigurieren
```
python3 igus_modul.py /dev/ttyACM0 config_vorlage.txt   # einspielen, Modul startet neu
python3 igus_modul.py /dev/ttyACM0                      # Status + aktuelle config.txt
python3 igus_modul.py /dev/ttyACM0 --defaults           # Werkseinstellung (DIO 0x80)
```
Windows: `COM5` statt `/dev/ttyACM0`. Alternativ im seriellen Terminal (115200): `status`, `getconfig`, `putconfig` + Text + Zeile `END`, `defaults`, `reboot`.

## Gegenstück in RobotControl (`~/RobotControl/Data/Projects/robolink/RL-DCi-5S-M.prj` auf dem igus-Pi)
- DIO: `<DIOModule ID="128"/>` → DOut/DIn 30–36 (iRC zeigt 31–37)
- Achse: `<ExternalAxis Type="" Kinematic="Independent" Number="0" ID="96" MotionMode="Position" GearScale="22.222" Min="-720" Max="720" VelMax="90" Acc="900" AccInc="3000" DirectionAngleToY="0" lz0="0" Dir="1" Offset="0"/>`
  → Log: „External Joint 0: CAN ID 0x60“. Vorlage stammt aus iRC-Beispielprojekten (REBEL-6DOF-01-7thAxis.prj u. a.).
- Danach RobotControl/igus-Pi neu starten. Sicherungen: `~/RL-DCi-5S-M.prj.bak-20261206*`.

## Protokoll (gemessen)
- Steuerung → ID: `14 VV P3 P2 P1 P0 CNT DOUT` alle 20 ms (Achse VV=0x80, P = Soll in Tics; DIO VV=0, DOUT Bit0..6)
- Modul → ID+1: `ERR P3 P2 P1 P0 CNT B6 B7` (echte Achse z. B. `04 00 00 06 1D 90 0E 80`; DIO: Eingänge in B7)
- `01 06` Reset (ERR 04), `01 09` Enable (ERR 00), `01 0A` Disable (ERR 04); nach Einschalten ERR 0C
- echte Achsen senden zusätzlich auf ID+3 `12 00 00 00 00 00 00 XX` (nicht nachgebildet, nicht nötig)

## Achtung
Beim Flashen (Bootloader) zieht der RP2040 den TX-Pin kurz auf Low → Bus dominant → Steuerung BUS-OFF.
Abhilfe: **10 kΩ von CTX (GP5) nach 3V3**, oder vor dem Flashen CANH/CANL abklemmen. Danach igus-Pi neu starten.
Ein normaler Neustart des Moduls (z. B. nach neuer config) stört den Bus nicht.
