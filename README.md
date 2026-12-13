# igus robolink – Python control via CRI

Python class to control an igus robolink robot through the CRI interface of Commonplace Robotics
(TCP port 3920), plus a REST API, a SpaceMouse jog tool and home-made CAN extensions (extra I/O module,
external axis). Tested with an RL-DCi-5S-M (RobotControl V980-14).

![igus robolink DCi](dci.PNG)

| File / folder | What |
|---|---|
| `Class_IgusRobolink.py` | The robot class (CRI client) |
| `RestApi.py`, `RestApi_slim.py`, `*.openapi` | Flask REST API and OpenAPI specs (e.g. for GPT actions) |
| `spacemouse_jog.py` | Jog the robot with a 3Dconnexion SpaceMouse |
| `tests/` | Tests against a fake CRI server, no robot needed |
| `erweiterungen/` | Extensions on the controller's CAN bus: extra DIO module, external axis (STS servo) |
| `*.ipynb` | Example notebooks |

## Features
- Connect: one socket per robot, a receive thread with buffering (messages split across TCP packets are
  reassembled) and an automatic ALIVEJOG heartbeat every 100 ms.
- Status parsed by keyword (joints, cartesian position, joint error codes, e-stop, kinematic state) and
  readable joint errors: `robot.errors()` → `{1: ['TEMP ...', 'MNE ...'], ...}`
- `enable()` = Reset + Enable; checks that the motors really get enabled, otherwise `RobotError`.
- Referencing that waits for the controller's answer (`GetReferencingInfo`): `ReferenceAllJoints()`,
  `ReferenceSingleJoint(n)`, `ReferenceJointsCustomSequence([4, 2, 3, 1, 5])`, `is_referenced()`.
- Cartesian moves in the base frame (`move`) or in a user frame (`moveo`, offset via `Set_Offset(...)`).
  They block until `EXECEND` / "MoveTo done". After the timeout the motion is stopped (`CMD Move Stop`) and a
  `TimeoutError` is raised.
- Approach / jog in X, Y, Z (`approach_start('z', -5)` … `approach_stop()`); `stop()` stops everything.
- Digital outputs (`enable_dout(pin)`, magnet on DOUT 24).
- REST API (`RestApi.py`, `RestApi_slim.py`, Flask) for remote control, e.g. GPT actions.

```python
from Class_IgusRobolink import IgusRobolink

robot = IgusRobolink("192.168.3.11")
robot.connect()
if not robot.is_referenced():
    robot.ReferenceAllJoints()          # raises RobotError if the motors cannot be enabled
else:
    robot.SetFlag_ReferenceAllJoints(True)
robot.move(250, 0, 260, -180, 0, 180, speed=20)
robot.disconnect()                      # disables the motors
```

Quick read-only check (connects, prints joints / position / errors / referencing, disconnects without
disabling): `python3 Class_IgusRobolink.py 192.168.3.11`

## Changes compared with the first version
- `ReferenceSingleJoint(n)` now counts joints **from 1**. CRI itself counts from 0, so the old code
  referenced the *next* joint (`ReferenceSingleJoint(1)` sent `A1` = joint 2).
- No busy-wait loops any more; every wait has a timeout.
- `disconnect()` no longer reconnects by itself.
- `move_pos()` passed `self` twice (all values were shifted by one). Fixed.
- `Set_Limit()` stores numbers instead of strings and rejects unknown names.
- `move()` without referencing raises `RobotError` instead of only printing a message.

## REST API safety
Anyone who can reach the API can move the robot. Run it only on `localhost` or in the LAN. If it is
reachable from outside (ngrok), set a token:

```bash
export IGUS_API_TOKEN=$(python3 -c "import secrets; print(secrets.token_hex(16))")
python3 RestApi_slim.py
curl -X POST -H "X-Api-Token: $IGUS_API_TOKEN" http://localhost:5000/connect
```

`POST /stop` stops the robot. `IGUS_IP` sets the robot address (default 192.168.3.11).

## SpaceMouse jog
`python3 spacemouse_jog.py 192.168.3.11` jogs the robot with a 3Dconnexion SpaceNavigator (Linux joystick API,
no extra modules). Left button = arm / disarm, right button = stop, both buttons held 3 s = reference all
joints. Releasing the puck stops the motion; `--test` only prints the axes. See the docstring for options.

## Tests
`python3 tests/test_robolink.py` runs against a small fake CRI server (`tests/mock_cri.py`), no robot needed.

## Joint error codes (CRI V17)
| Bit | Value | Meaning |
|-----|-------|---------|
| 1 | 0x01 | TEMP – overtemperature |
| 2 | 0x02 | EStop/LowV – supply too low |
| 3 | 0x04 | MNE – motor not enabled |
| 4 | 0x08 | COM – communication watchdog |
| 5 | 0x10 | POS – position lag |
| 6 | 0x20 | ENC – encoder error |
| 7 | 0x40 | OC – overcurrent |
| 8 | 0x80 | DRV – driver error |

## Troubleshooting
- **All joints report TEMP + MNE (0x05) and nothing moves:** the motors have no power. Typical causes: the
  e-stop is pressed, or the 2-pin "motor bridge" (Motorbrücke) on the support module is open (pin 1 24 V out
  ↔ pin 2 motor in must be bridged or go through your safety circuit). An e-stop shows up like this, not as
  an ESTOP flag.
- **After an e-stop:** joint 3 has no brake and can sag → reference again before moving.
- **Joint 3 reports a short POS (position lag) during referencing:** seen on every run, the controller
  continues; the class tolerates it.
- **Commands are ignored:** while iRC is connected, the controller ignores other CRI clients.

## Further links
https://wiki.cpr-robots.com/images/8/81/CPR_RobotInterfaceCRI_V17.pdf

## Extensions (extra I/O module and external axis)
Home-made DIO module and external axis (STS servo) on the controller's CAN bus, with the recorded CAN
protocol: see [`erweiterungen/`](erweiterungen/README.md).

## Feedback
I would be very happy to know if you use the lib and what you do with it – just write to me!
