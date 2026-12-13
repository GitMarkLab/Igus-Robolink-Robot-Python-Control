# igus CAN module (RP2040) – one firmware, configured by a file

State 2026-12. Runs on the igus robolink DCi (CPRCANv2, 500 kbit/s) as a **DIO module** or a **simulated axis**.

**Quick start as I/O module:** flash `igus_can_modul.ino.uf2` onto a Raspberry Pi Pico – out of the box it is an
additional DIO module with CAN ID 0x80 (DOut/DIn 30–36). Wire an SN65HVD230 (see *Caution* below) and register
the module in RobotControl. A config file is only needed for other IDs or the axis mode.

![Wiring of the Pico as I/O module](pico_io_module.png)

(Generated with `pico_io_schematic.py`, needs schemdraw.)

## Files
| File | Purpose |
|---|---|
| `igus_can_modul.ino.uf2` | Firmware (flash once: hold BOOT, plug in USB, drop the file onto the RPI-RP2 drive) |
| `config_vorlage.txt` | Commented template with all settings |
| `config_dio_0x80.txt`, `config_achse_0x60.txt` | Ready-made configurations (DIO module 0x80, axis 0x60) |
| `igus_modul.py` | Upload / read the configuration (needs pyserial) |
| `igus_can_modul.ino` | Source (arduino-pico 6.4, ACAN2040, LittleFS; FQBN `rp2040:rp2040:rpipico:flash=2097152_65536`) |

## Configuration
```
python3 igus_modul.py /dev/ttyACM0 config_vorlage.txt   # upload, the module restarts
python3 igus_modul.py /dev/ttyACM0                      # status + current config.txt
python3 igus_modul.py /dev/ttyACM0 --defaults           # factory settings (DIO 0x80)
```
Windows: `COM5` instead of `/dev/ttyACM0`. Or in a serial terminal (115200): `status`, `getconfig`, `putconfig` + text + a line `END`, `defaults`, `reboot`.

## Counterpart in RobotControl (`Data/Projects/robolink/RL-DCi-5S-M.prj` on the controller, back it up first)
- DIO: `<DIOModule ID="128"/>` → DOut/DIn 30–36 (iRC shows 31–37)
- Axis: `<ExternalAxis Type="" Kinematic="Independent" Number="0" ID="96" MotionMode="Position" GearScale="22.222" Min="-720" Max="720" VelMax="90" Acc="900" AccInc="3000" DirectionAngleToY="0" lz0="0" Dir="1" Offset="0"/>`
  → log: "External Joint 0: CAN ID 0x60". Template from the iRC example projects (REBEL-6DOF-01-7thAxis.prj and others).
- Then restart RobotControl / the controller.

## Protocol (measured)
- Controller → ID: `14 VV P3 P2 P1 P0 CNT DOUT` every 20 ms (axis VV=0x80, P = setpoint in tics; DIO VV=0, DOUT bit0..6)
- Module → ID+1: `ERR P3 P2 P1 P0 CNT B6 B7` (real axis e.g. `04 00 00 06 1D 90 0E 80`; DIO: inputs in B7)
- `01 06` reset (ERR 04), `01 09` enable (ERR 00), `01 0A` disable (ERR 04); after power-up ERR 0C
- Real axes additionally send `12 00 00 00 00 00 00 XX` on ID+3 (not emulated, not needed)

## Caution
While flashing (bootloader) the RP2040 briefly pulls its TX pin low → bus dominant → controller BUS-OFF.
Fix: **10 kΩ from CTX (GP5) to 3V3**, or disconnect CANH/CANL before flashing. Afterwards restart the controller.
A normal module restart (e.g. after a new config) does not disturb the bus.
