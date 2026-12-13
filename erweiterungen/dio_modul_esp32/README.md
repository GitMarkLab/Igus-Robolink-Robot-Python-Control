# Additional DIO module for the igus robolink DCi (ESP32 + CAN)

State 2026-12. Protocol recorded from the original DIO module (CAN ID 0x70 = 112).

## CPRCANv2, DIO module (500 kbit/s, 20 ms cycle)

| Direction | ID | Data | Meaning |
|---|---|---|---|
| Controller → module | BASE | `14 00 00 00 00 00 CNT DOUT` | cyclic; DOUT bit0..6 = 7 outputs |
| Module → controller | BASE+1 | `ERR 00 00 00 00 CNT 00 IN` | immediate answer, CNT mirrored, inputs in byte 7 |
| Controller → module | BASE | `01 06` / `01 09` / `01 0A` / `01 CC` | reset / enable / disable / query (DIO does not answer) |

ERR bits: 0x04 = motor not enabled, 0x08 = comm watchdog. After power-up 0x0C, after reset 0x04, after enable 0x00.
Inputs: **answer byte 7**, bit0 = DIn 30 (measured with an RP2040 module: GP16 to GND → RobotControl DIn 30).
Outputs: DOut 30..36 → bit0..6 of byte 7 in the command (ESP32 GPIO16..23, RP2040 GP6..GP12).

## Numbering in RobotControl
`CONFIG GetDIOModules` → `MODULE 112 7 7 20 20 MODULE 128 7 7 30 30`:
each module has 7 DOut / 7 DIn; module 1 = DOut/DIn 20–26, module 2 = 30–36 (CRI numbers).

## Registering the second module
- via CRI: `CRISTART 1 CONFIG SetDIOModules 112 128 0 0 0 0 0 0 0 0 CRIEND`
- RobotControl writes this into the project file immediately (`<DIOModule ID=.../>`).
- Undo: `CONFIG SetDIOModules 112 0 0 0 0 0 0 0 0 0`

Test without hardware: `vdio.py 0x80 40` on the controller answered as module 0x80, RobotControl
reported "Adding DIO module with CAN ID 0x80", DOut 30 set bit0 on the virtual module.

## Firmware `igus_dio.ino` (ESP32, arduino-cli core esp32:esp32 3.3.12)
- CAN: TX GPIO5, RX GPIO4 → SN65HVD230 (3.3 V), CAN-H/CAN-L to the igus bus (mind the termination).
- Outputs GPIO 16,17,18,19,21,22,23 → MOSFET/ULN → 24 V load.
- Inputs GPIO 32,33,25,26,27,14 (max. 3.3 V! use an optocoupler or a divider from 24 V).
- Watchdog: no commands for 200 ms → all outputs off.
- Build: `arduino-cli compile --fqbn esp32:esp32:esp32 igus_dio`

## Caution
While flashing/resetting, the microcontroller pulls the TX pin low → the SN65HVD230 drives the bus dominant →
the controller goes BUS-OFF. Fix: 10 kΩ from CTX to 3V3, or disconnect CANH/CANL before flashing. Afterwards
restart the controller (RobotControl does not take the bus back after `ip link … restart`).
