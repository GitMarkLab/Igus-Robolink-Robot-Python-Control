#!/usr/bin/env python3
"""Jog the igus robolink with a 3Dconnexion SpaceNavigator (SpaceMouse) via CRI.

Usage: python3 spacemouse_jog.py [ROBOT_IP] [--dev /dev/input/js0] [--max 30] [--rot] [--test]

  --test   only print the SpaceMouse axes/buttons (no robot connection)
  --max N  jog speed at full deflection in percent of the controller jog velocity (default 20 = 20 mm/s)
  --rot    also jog the orientation (puck twist/tilt); default is translation only (X/Y/Z + twist = C)

Buttons:
  left   : arm / disarm. Arming = Reset + Enable + cartesian jog mode (base frame). Disarm = jog 0 + Disable.
  right  : stop immediately (jog 0) and disarm.
  both buttons held 3 s : reference all joints (the robot moves to its reference switches!)

The puck springs back to zero when released, so letting go stops the motion. If the SpaceMouse is unplugged
or no axis event arrives for a while during motion, the jog is set to 0. Jog only works when referenced.
Uses the Linux joystick API (/dev/input/js0, no extra Python modules).
"""
import argparse
import os
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

JS_EVENT = struct.Struct("IhBB")          # time(ms), value, type, number
JS_BUTTON, JS_AXIS, JS_INIT = 0x01, 0x02, 0x80
DEADBAND = 0.10                           # fraction of full scale
# SpaceNavigator axis -> robot jog axis and sign, measured 2026-11-30: forward = js1-, left = js0-, up = js2-, ccw twist = js5-.
# puck pushed away from the user = robot +X, pushed left = +Y, pulled up = +Z, twisted ccw = +C.
MAP = {0: ("y", -1), 1: ("x", -1), 2: ("z", -1), 3: ("b", -1), 4: ("a", -1), 5: ("c", -1)}


def scale(v, maxpct):
    f = max(-1.0, min(1.0, v / 32767.0 * 2.5))     # the puck rarely reaches full scale; 40 % deflection = max
    if abs(f) < DEADBAND:
        return 0.0
    f = (abs(f) - DEADBAND) / (1 - DEADBAND) * (1 if f > 0 else -1)
    return round(f * abs(f) * maxpct, 1)             # quadratic: fine control near zero


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ip", nargs="?", default=os.environ.get("IGUS_IP", "192.168.3.11"))
    ap.add_argument("--dev", default="/dev/input/js0")
    ap.add_argument("--max", type=float, default=20.0)
    ap.add_argument("--rot", action="store_true")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()

    fd = os.open(a.dev, os.O_RDONLY | os.O_NONBLOCK)
    axes, buttons = [0] * 6, [0, 0]
    robot, armed = None, False
    both_since = None

    if not a.test:
        from Class_IgusRobolink import IgusRobolink, RobotError
        robot = IgusRobolink(a.ip)
        robot.connect()
        time.sleep(1.0)
        print("verbunden, referenziert:", robot.is_referenced(), flush=True)

    def disarm(reason):
        nonlocal armed
        if robot:
            robot.approach_stop()
            if armed:
                try:
                    robot.send_cmd("Disable")
                except Exception as e:
                    print("disable:", e, flush=True)
        armed = False
        print("AUS (%s)" % reason, flush=True)

    def arm():
        nonlocal armed
        if not robot.is_referenced():
            print("nicht referenziert -> beide Tasten 3 s halten", flush=True)
            return
        try:
            robot.SetFlag_ReferenceAllJoints(True)
            robot.enable()
            robot.motion_type("cartesian")
            armed = True
            print("AN: Jog aktiv (max %.0f %%)" % a.max, flush=True)
        except Exception as e:
            print("enable fehlgeschlagen:", e, flush=True)
            disarm("Fehler")

    last_axis = time.time()
    try:
        while True:
            try:
                data = os.read(fd, JS_EVENT.size * 32)
            except BlockingIOError:
                data = b""
            except OSError:
                print("SpaceMouse getrennt", flush=True)
                disarm("SpaceMouse getrennt")
                return
            for i in range(0, len(data) - JS_EVENT.size + 1, JS_EVENT.size):
                _, value, typ, num = JS_EVENT.unpack_from(data, i)
                init = typ & JS_INIT
                typ &= ~JS_INIT
                if typ == JS_AXIS and num < 6:
                    axes[num] = value
                    last_axis = time.time()
                elif typ == JS_BUTTON and num < 2:
                    pressed = bool(value) and not buttons[num] and not init
                    buttons[num] = value
                    if a.test:
                        print("Taste", num, value, flush=True)
                    elif pressed and num == 1:
                        disarm("rechte Taste")
                    elif pressed and num == 0 and not buttons[1]:
                        disarm("linke Taste") if armed else arm()
            if a.test:
                if data:
                    print(" ".join("%6d" % v for v in axes), flush=True)
                time.sleep(0.02)
                continue

            # both buttons 3 s -> reference all
            if buttons[0] and buttons[1]:
                both_since = both_since or time.time()
                if time.time() - both_since > 3.0:
                    print("Referenzfahrt ...", flush=True)
                    robot.approach_stop()
                    try:
                        robot.ReferenceAllJoints()
                        print("referenziert", flush=True)
                        robot.motion_type("cartesian")
                        armed = True
                    except Exception as e:
                        print("Referenzfahrt fehlgeschlagen:", e, flush=True)
                        disarm("Fehler")
                    both_since = None
                    buttons = [0, 0]
            else:
                both_since = None

            if not robot.connected:
                print("Verbindung zum Robot verloren", flush=True)
                return
            if armed:
                bad = [c for c in robot.status['JointErrors'] if c & ~0x04] if robot.status['JointErrors'] else []
                if bad:
                    print("Achsfehler:", robot.errors(), flush=True)
                    disarm("Achsfehler (Not-Aus?)")
                    continue
                v = {"x": 0.0, "y": 0.0, "z": 0.0, "a": 0.0, "b": 0.0, "c": 0.0}
                # crosstalk filter: pushing forward also gives ~15 % sideways and some tilt. Only axes with at
                # least 40 % of the strongest deflection count.
                used = [n for n, (ax, _) in MAP.items() if a.rot or ax not in ("a", "b")]
                peak = max(abs(axes[n]) for n in used)
                for n in used:
                    if abs(axes[n]) >= 0.4 * peak:
                        ax, sign = MAP[n]
                        v[ax] = sign * scale(axes[n], a.max)
                if any(v.values()) and time.time() - last_axis > 3.0:
                    v = dict.fromkeys(v, 0.0)        # puck held still exactly? the driver repeats; be safe
                robot.jog(**v)
            time.sleep(0.02)
    except KeyboardInterrupt:
        pass
    finally:
        if robot:
            disarm("Ende")
            robot.disconnect(disable=True)


if __name__ == "__main__":
    main()
