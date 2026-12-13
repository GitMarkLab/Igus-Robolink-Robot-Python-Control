# Extensions for the igus robolink DCi (CPRCANv2)

Home-made modules on the controller's internal CAN bus (500 kbit/s, 20 ms cycle), state 2026-12.
Tested with RobotControl V980-14-002-3 (embedded, Raspberry Pi) and iRC V14.

| Folder | What | Status |
|---|---|---|
| `dio_modul_esp32/` | Additional DIO module (7 outputs, 6 inputs) on an ESP32, wiring diagrams for ESP32 / ESPDuino / RP2040 / Blue Pill, `vdio.py` = virtual module via SocketCAN | ESP32 firmware compiles; protocol verified with the virtual module and an RP2040 on the real bus |
| `can_modul_rp2040/` | **One** firmware (UF2) for the RP2040 / Raspberry Pi Pico: DIO module *or* simulated axis, selected by `config.txt` (`igus_modul.py`). Flashed as is it is a DIO module 0x80. | tested on the real bus (DIO 0x80, axis 0x60) |
| `sts_achse_esp32/` | External axis E1 with a Feetech STS servo (ESP32 + CAN + servo adapter) | moved on the real robot (iRC and CRI) |

## Protocol (recorded from the original modules)
- Controller → ID: `14 VV P3 P2 P1 P0 CNT DOUT` every 20 ms (axis: VV=0x80, P = setpoint in tics; DIO: VV=0, DOUT bit0..6)
- Module → ID+1: `ERR P3 P2 P1 P0 CNT B6 B7` (axis e.g. `04 00 00 06 1D 90 0E 80`; DIO: inputs in B7)
- `01 06` reset (ERR 0x04), `01 09` enable (ERR 0x00), `01 0A` disable (ERR 0x04); after power-up ERR 0x0C
- ERR bits: 0x01 overtemperature, 0x02 undervoltage / e-stop, 0x04 motor not enabled, 0x08 communication, 0x10 position lag, 0x20 encoder, 0x40 overcurrent, 0x80 driver
- Real axes additionally send `12 00 00 00 00 00 00 XX` on ID+3 (status, not needed)
- Referencing an external axis: command sequence not recorded yet (a servo with an absolute encoder does not need a reference run)

## Registering a module in RobotControl (`Data/Projects/robolink/RL-DCi-5S-M.prj` on the controller)
- Back up the project file before editing it.
- DIO: `<DIOModule ID="128"/>` (or via CRI `CONFIG SetDIOModules 112 128 0 0 0 0 0 0 0 0`, which is written to the .prj immediately) → DOut/DIn 30–36 (iRC counts 31–37)
- Axis: `<ExternalAxis Type="" Kinematic="Independent" Number="0" ID="96" MotionMode="Position" GearScale="11.378" Min="-170" Max="170" VelMax="90" Acc="900" AccInc="3000" DirectionAngleToY="0" lz0="0" Dir="1" Offset="0"/>`
  (template from the iRC example projects, e.g. `REBEL-6DOF-01-7thAxis.prj`). Up to 3 external axes (E1–E3).
- Then restart RobotControl or the controller. Log: "External Joint 0: CAN ID 0x60 - GearScale …".

## Moving via CRI
- E1: `CMD Move RelativeJoint 0 0 0 0 0 0 <dE1> 0 0 <vel%>` (E1 = first extra field) or `CMD Move Joint …`
- **Caution:** on the 5-axis robot `CMD Move Cart …` sets E1 to 0, whatever is in the extra fields → move cartesian first, then E1 with a joint command.
- In `STATUS … POSJOINTCURRENT`, E1 is the 6th value (the A6 slot of the 5-axis robot).
- While iRC is connected, the controller ignores commands from other CRI clients.

## Hardware notes
- Transceiver SN65HVD230 (3.3 V). **10 kΩ from CTX to 3V3**, otherwise the microcontroller pulls the bus dominant while flashing/resetting → the controller goes BUS-OFF (MCP2515 without auto-restart, only a reboot helps).
- Remove the 120 Ω termination on the transceiver module and connect CAN GND to the controller ground.
