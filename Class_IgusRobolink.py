"""igus robolink (RL-DCi-5S-M and others) via the CRI interface of Commonplace Robotics (TCP port 3920).

Same public API as before (connect, enable, ReferenceAllJoints, move, moveo, approach_start, ...), but rebuilt:

* one socket per instance (no global), a reader thread with a receive buffer (messages split across TCP packets
  are put back together) and a heartbeat thread that sends ALIVEJOG every HEARTBEAT_S (CRI: 20-500 ms, max ~1 s)
* STATUS / LOGMSG / INFO / EXEC* messages are parsed by keyword, not by message length, so other firmware
  versions or extra fields don't silently shift the values
* every wait has a timeout and raises RobotError / TimeoutError instead of hanging in a busy loop
* referencing waits for the real answer of "GetReferencingInfo" (all joints referenced), not for a fixed 30 s
* commands are answered by CMDACK / CMDERROR; send_cmd() can wait for that answer

CRI reference: https://wiki.cpr-robots.com/images/8/81/CPR_RobotInterfaceCRI_V17.pdf
"""
import re
import socket
import threading
import time

CRI_PORT = 3920
HEARTBEAT_S = 0.1

# joint error bits (CRI V17, "ERROR")
JOINT_ERROR_BITS = {0x01: "TEMP (Uebertemperatur)", 0x02: "ESTOP/LowV (Versorgung zu niedrig)",
                    0x04: "MNE (Motor nicht freigegeben)", 0x08: "COM (Kommunikation)", 0x10: "POS (Schleppfehler)",
                    0x20: "ENC (Encoder)", 0x40: "OC (Ueberstrom)", 0x80: "DRV (Treiberfehler)"}


class RobotError(Exception):
    """CMDERROR, EXECERROR or an error state reported by the controller."""


def decode_joint_error(code):
    """0x05 -> ['TEMP (Uebertemperatur)', 'MNE (Motor nicht freigegeben)']; codes > 0xFF (e.g. 512 = joint not
    present / not connected) are returned as 'code N'"""
    if code > 0xFF:
        return ["code %d (Achse nicht verbunden?)" % code]
    return [txt for bit, txt in JOINT_ERROR_BITS.items() if code & bit]


def _after(parts, key, n, conv=float):
    """values following keyword KEY in a split message, or None"""
    try:
        i = parts.index(key)
        return [conv(v) for v in parts[i + 1:i + 1 + n]]
    except (ValueError, IndexError):
        return None


class IgusRobolink:
    def __init__(self, ip, robot_type='robolink_dci', port=CRI_PORT, n_joints=5, verbose=False):
        self.robot_type = robot_type
        self.ip = ip
        self.port = port
        self.n_joints = n_joints
        self.verbose = verbose
        self.server_address = (ip, port)
        self.connected = False
        self._sock = None
        self._send_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._changed = threading.Condition(self._state_lock)
        self._running = threading.Event()
        self._threads = []
        self._cnt = 0
        self._acks = {}                  # cnt -> (ok, text)
        self._exec_done = 0              # counts EXECEND (or "MoveTo done" if the firmware sends no EXECEND)
        self._have_execend = False
        self._exec_error = None
        self._refinfo = None
        self.log = []                    # last LOGMSG lines (max 200)
        self.status = {
            'Status': False,
            'Enabled': False,
            'PositionReached': False,
            'ReferenceAllReached': False,
            'MotionType': "",
            'Message': "",
            'CRI_Status': "",
            'GlobalPosition': '',
            'RelativePosition': '',
            'Error': '',
            'JointErrors': [],
            'Joints': [],
            'EStop': None,
            'KinState': None,
            'GlobalSpeed': '',
            'MotionStatus': '',
            'ApproachSpeedX': 0.0,
            'ApproachSpeedY': 0.0,
            'ApproachSpeedZ': 0.0,
            'ApproachSpeedA': 0.0,           # rotations (jog), used by jog()
            'ApproachSpeedB': 0.0,
            'ApproachSpeedC': 0.0,
        }
        self.robot_position = {'x': 250.00, 'y': 0.0, 'z': 250.00, 'rx': -180.00, 'ry': 0.00, 'rz': 180.00, 'speed': 0}
        self.robot_limits = {'z_min': 115.00, 'z_max': 300.00, 'x_min': 130.00, 'x_max': 300.00,
                             'y_min': 115.00, 'y_max': 300.00}
        self.robot_offset = {'x': 420.00, 'y': -240.00, 'z': 115.00, 'rx': 180.00, 'ry': 0.00, 'rz': -180.00}
        self.previous_status = {}

    # ------------------------------------------------------------------ connection
    def connect(self, timeout=5.0):
        """open the TCP connection, start reader + heartbeat, wait for the first STATUS message"""
        if self.connected:
            return True
        self._sock = socket.create_connection(self.server_address, timeout=timeout)
        self._sock.settimeout(0.5)
        self._running.set()
        self._threads = [threading.Thread(target=self._reader, daemon=True, name="cri-reader"),
                         threading.Thread(target=self._heartbeat, daemon=True, name="cri-heartbeat")]
        for t in self._threads:
            t.start()
        self.connected = True
        if not self._wait(lambda: self.status['Joints'], timeout):
            self.disconnect()
            raise TimeoutError("keine STATUS-Nachricht vom Roboter")
        print(f"Connected to {self.ip} using {self.robot_type}")
        return True

    def reconnect(self):
        self.disconnect(disable=False)
        return self.connect()

    def disconnect(self, disable=True):
        """disable the motors (default) and close the connection; does NOT reconnect"""
        if not self.connected:
            return
        if disable:
            try:
                self.disable()
            except Exception as e:
                print("disable on disconnect failed:", e)
        self._running.clear()
        try:
            self._sock.close()
        except OSError:
            pass
        for t in self._threads:
            if t is not threading.current_thread():
                t.join(timeout=2)
        self.connected = False
        print("Disconnected from robot")

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *exc):
        self.disconnect()

    # ------------------------------------------------------------------ low level
    def _raw_send(self, body):
        with self._send_lock:
            self._cnt = self._cnt % 9999 + 1
            cnt = self._cnt
            self._sock.sendall(("CRISTART %d %s CRIEND" % (cnt, body)).encode())
        return cnt

    def send_cmd(self, cmd, wait=True, timeout=3.0):
        """send 'CMD <cmd>'; with wait=True wait for CMDACK (returns) or CMDERROR (raises RobotError)"""
        if not self.connected:
            raise RobotError("nicht verbunden")
        cnt = self._raw_send("CMD " + cmd)
        if self.verbose:
            print("->", cmd)
        if not wait:
            return cnt
        if not self._wait(lambda: cnt in self._acks, timeout):
            raise TimeoutError("keine Antwort auf CMD %s" % cmd)
        with self._state_lock:
            ok, text = self._acks.pop(cnt)
        if not ok:
            raise RobotError("CMD %s abgelehnt: %s" % (cmd, text))
        return cnt

    def _heartbeat(self):
        while self._running.is_set():
            s = self.status
            try:
                self._raw_send("ALIVEJOG %.1f %.1f %.1f %.1f %.1f %.1f 0.0 0.0 0.0" % (
                    s['ApproachSpeedX'], s['ApproachSpeedY'], s['ApproachSpeedZ'],
                    s['ApproachSpeedA'], s['ApproachSpeedB'], s['ApproachSpeedC']))
            except OSError:
                break
            time.sleep(HEARTBEAT_S)

    def _reader(self):
        buf = ""
        while self._running.is_set():
            try:
                data = self._sock.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            if not data:
                break
            buf += data.decode(errors="replace")
            while "CRIEND" in buf:
                msg, buf = buf.split("CRIEND", 1)
                start = msg.find("CRISTART")
                if start >= 0:
                    self.pars_msg(msg[start:])
        if self._running.is_set():                      # connection lost, not closed by us
            with self._changed:
                self.connected = False
                self.status['Message'] = "Verbindung zum Roboter verloren"
                self._changed.notify_all()
            print("Lost connection to robot")

    def _wait(self, cond, timeout):
        end = time.time() + timeout
        with self._changed:
            while not cond():
                left = end - time.time()
                if left <= 0 or (not self.connected and not self._running.is_set()):
                    return False
                self._changed.wait(min(left, 0.2))
            return True

    # ------------------------------------------------------------------ parsing
    def pars_msg(self, msg):
        """parse one message (str, 'CRISTART ... ' without CRIEND); also accepts bytes for compatibility"""
        if isinstance(msg, bytes):
            msg = msg.decode(errors="replace")
        p = msg.split()
        if len(p) < 3:
            return
        kind = p[2]
        with self._changed:
            if kind == "STATUS":
                self._parse_status(p)
            elif kind == "CMDACK" and len(p) > 3:
                self._acks[int(p[3])] = (True, "")
            elif kind == "CMDERROR" and len(p) > 3:
                self._acks[int(p[3])] = (False, " ".join(p[4:]))
            elif kind == "INFO" and len(p) > 3 and p[3] == "ReferencingInfo":
                # firmware V14 omits the space before "Mandatory" ("... 0 0Mandatory 1"), so parse with regex
                m_all = re.search(r"ReferencingInfo\s+(\d+)", msg)
                m_j = re.search(r"Joints((?:\s+\d+)+)", msg)
                m_m = re.search(r"Mandatory\s+(\d+)", msg)
                self._refinfo = {"all": int(m_all.group(1)) if m_all else 0,
                                 "joints": [int(v) for v in m_j.group(1).split()][:12] if m_j else [],
                                 "mandatory": int(m_m.group(1)) if m_m else None}
            elif kind == "EXECEND" or ("MoveTo done" in msg and not self._have_execend):
                # V980-14 sends both EXECEND and a LOGMSG "MoveTo done" per move; counting both made the
                # next move() return immediately. Once EXECEND has been seen, only EXECEND counts.
                if kind == "EXECEND":
                    self._have_execend = True
                self._exec_done += 1
                self.status['PositionReached'] = True
            elif kind == "EXECERROR":
                self._exec_error = " ".join(p[3:])
            elif kind == "LOGMSG":
                text = " ".join(p[4:])
                self.log = (self.log + [text])[-200:]
                m = re.search(r"Status:\s*([^,\s]+),?\s*(\S+)", text)
                if m:
                    self.status['Error'], self.status['MotionStatus'] = m.group(1), m.group(2)
                if "CRIServerManager" in text and "as" in p:
                    self.status['CRI_Status'] = p[-1]
                if self.verbose and p[3] not in ("INFO", "DEBUG"):
                    print("  <", text)
            self._changed.notify_all()

    def _parse_status(self, p):
        s = self.status
        joints = _after(p, "POSJOINTCURRENT", self.n_joints)
        cart = _after(p, "POSCARTROBOT", 6)
        if joints:
            s['Joints'] = joints
        if cart:
            s['GlobalPosition'] = " ".join("%.2f" % v for v in cart)
            x, y, z, rx, ry, rz = cart
            o = self.robot_offset
            # inverse of moveo(): x_robot = -y_rel + ox, y_robot = x_rel + oy
            s['RelativePosition'] = " ".join("%.2f" % v for v in (
                y - o['y'], -(x - o['x']), z - o['z'], rx - o['rx'], ry - o['ry'], rz - o['rz']))
        if "ERROR" in p:
            i = p.index("ERROR")
            s['Error'] = p[i + 1]
            codes = [int(v) for v in p[i + 2:i + 2 + self.n_joints]]
            s['JointErrors'] = codes
        s['EStop'] = (_after(p, "ESTOP", 1, int) or [None])[0]
        s['KinState'] = (_after(p, "KINSTATE", 1, int) or [None])[0]
        sp = _after(p, "CARTSPEED", 1)
        if sp:
            s['GlobalSpeed'] = str(sp[0])
        mode = _after(p, "MODE", 1, str)
        if mode:
            s['MotionType'] = mode[0]
        s['Enabled'] = bool(s['JointErrors']) and not any(c & 0x04 for c in s['JointErrors'])
        s['Status'] = True

    # ------------------------------------------------------------------ status helpers
    def get_status(self, req='all'):
        with self._state_lock:
            return dict(self.status) if req == 'all' else self.status[req]

    def errors(self):
        """human readable joint errors, e.g. {1: ['TEMP ...', 'MNE ...'], ...} (joint numbers from 1)"""
        return {i + 1: decode_joint_error(c) for i, c in enumerate(self.status['JointErrors']) if c}

    def print_status(self):
        if self.has_status_changed():
            print(", ".join("%s: %s" % kv for kv in self.status.items()))
            self.update_previous_status()

    def has_status_changed(self):
        return self.status != self.previous_status

    def update_previous_status(self):
        self.previous_status = dict(self.status)

    # ------------------------------------------------------------------ basic commands
    def enable(self, timeout=5.0):
        """Reset + Enable; raises RobotError if the joints stay 'motor not enabled'"""
        self.send_cmd("Reset")
        time.sleep(0.5)
        self.send_cmd("Enable")
        if not self._wait(lambda: self.status['Enabled'], timeout):
            raise RobotError("Motoren nicht freigegeben: %s" % (self.errors() or self.status['Error']))
        return True

    def reset(self):
        return self.send_cmd("Reset")

    def disable(self):
        return self.send_cmd("Disable")

    def stop(self):
        """stop a running CMD Move motion and all jog/approach motion"""
        self.approach_stop()
        return self.send_cmd("Move Stop")

    def enable_dout(self, pin):
        return self.send_cmd("DOUT %d true" % pin)

    def disable_dout(self, pin):
        return self.send_cmd("DOUT %d false" % pin)

    def enable_magnet(self):
        return self.enable_dout(24)

    def disable_magnet(self):
        return self.disable_dout(24)

    def set_ros_true(self):
        return self.send_cmd("SetROSActive true")

    def motion_type(self, _type="cartesian"):
        """jog motion type: 'joint' or 'cartesian' (base frame)"""
        self.send_cmd("MotionTypeJoint" if _type == "joint" else "MotionTypeCartBase")
        self.status['MotionType'] = _type

    # ------------------------------------------------------------------ referencing
    def get_reference_info(self, timeout=3.0):
        """{'all': bits, 'joints': [bits x12], 'mandatory': 0/1}; bit 1 = referenced, bit 2 = referencing"""
        with self._state_lock:
            self._refinfo = None
        self.send_cmd("GetReferencingInfo", wait=False)
        if not self._wait(lambda: self._refinfo is not None, timeout):
            raise TimeoutError("keine ReferencingInfo")
        return self._refinfo

    def is_referenced(self):
        return bool(self.get_reference_info()["all"] & 1)

    def ReferenceAllJoints(self, timeout=120.0):
        """enable, start 'reference all' and wait until the controller reports all joints referenced"""
        self.status['ReferenceAllReached'] = False
        self.enable()
        self.send_cmd("ReferenceAllJoints")
        self._wait_referenced(lambda info: info["all"] & 1, timeout)
        # the controller references the joints one after the other and goes on even if a joint reports
        # a short position lag after its switch (seen on joint 3, V980-14); clear it with Reset + Enable
        if any(c & ~0x04 for c in self.status['JointErrors']):
            self.enable()
        self.status['ReferenceAllReached'] = True
        print("Reached")
        return True

    def ReferenceSingleJoint(self, Index, Type="A", timeout=60.0):
        """reference one joint. Index counts from 1 (joint 1 = base), CRI itself counts from 0."""
        self.enable()
        self.send_cmd("ReferenceSingleJoint %s%d" % (Type, Index - 1))
        if Type == "A":
            self._wait_referenced(lambda info: info["joints"][Index - 1] & 1, timeout)
        return True

    def ReferenceJointsCustomSequence(self, sequence=(1, 2, 3, 4, 5), timeout=60.0):
        """reference joints one after the other, e.g. [4, 2, 3, 1, 5] (joint numbers from 1)"""
        self.status['ReferenceAllReached'] = False
        for axis in sequence:
            print("Reference axis A%d" % axis)
            self.ReferenceSingleJoint(axis, timeout=timeout)
        self.status['ReferenceAllReached'] = self.is_referenced()
        return self.status['ReferenceAllReached']

    def _wait_referenced(self, done, timeout, stall=20.0):
        """wait until done(info). Joint errors alone do not abort (the controller keeps sequencing through
        them), but if errors persist and no further joint gets referenced for `stall` s, give up."""
        end = time.time() + timeout
        time.sleep(1.0)
        last_count, last_progress = -1, time.time()
        while time.time() < end:
            info = self.get_reference_info()
            if done(info):
                return info
            count = sum(j & 1 for j in info["joints"])
            if count != last_count:
                last_count, last_progress = count, time.time()
            bad = [c for c in self.status['JointErrors'] if c & ~0x04]     # anything but MNE
            if bad and time.time() - last_progress > stall:
                raise RobotError("Referenzieren haengt: %s" % self.errors())
            time.sleep(1.0)
        raise TimeoutError("Referenzieren nicht fertig nach %.0f s (%s)" % (timeout, self.errors()))

    def SetFlag_ReferenceAllJoints(self, flag):
        self.status['ReferenceAllReached'] = flag

    def SetFlag_PositionReached(self):
        self.status['PositionReached'] = True

    # ------------------------------------------------------------------ motion
    def move_pos(self, pos):
        return self.move(pos['x'], pos['y'], pos['z'], pos['rx'], pos['ry'], pos['rz'], pos.get('speed', 20))

    def Set_Offset(self, **offset):
        """Set_Offset(x=420, y=-240, ...) changes the user frame used by moveo(); without args prints it"""
        self.robot_offset.update({k: float(v) for k, v in offset.items()})
        print(f" current parameter {self.robot_offset}")
        return self.robot_offset

    def moveo(self, x=0, y=0, z=0, rx=0, ry=0, rz=0, speed=0, timeout=60.0):
        """move in the user frame (robot_offset; x/y swapped and rotated as before)"""
        o = self.robot_offset
        return self.move(-1 * y + o['x'], x + o['y'], z + o['z'], rx + o['rx'], ry + o['ry'], rz + o['rz'],
                         speed, timeout=timeout)

    def move(self, x=240.00, y=0, z=240, rx=-180, ry=0, rz=180, speed=20, timeout=60.0):
        """cartesian move (base frame, mm/s). Blocks until reached; RobotError / TimeoutError otherwise."""
        if not self.status['ReferenceAllReached']:
            self.status['Message'] = "Bitte erst alle Achsen referenzieren"
            raise RobotError(self.status['Message'])
        z = self.eval_limit(z, self.robot_limits['z_min'], self.robot_limits['z_max'])
        with self._state_lock:
            self.status['PositionReached'] = False
            done0, self._exec_error = self._exec_done, None
        self.send_cmd("Move Cart %s %s %s %s %s %s 0 0 0 %s #base" % (x, y, z, rx, ry, rz, speed))
        target = (float(x), float(y), float(z))

        def at_target():
            try:
                pos = [float(v) for v in self.status['GlobalPosition'].split()[:3]]
            except (KeyError, ValueError, AttributeError):
                return True                       # no position known: trust the done message
            return max(abs(a - b) for a, b in zip(pos, target)) < 1.0

        # done message AND position at target (guards against a late done message of the previous move)
        ok = self._wait(lambda: (self._exec_done > done0 and at_target()) or self._exec_error or not self.connected,
                        timeout)
        if self._exec_error:
            raise RobotError("Bewegung abgebrochen: %s" % self._exec_error)
        if not ok:
            try:
                self.stop()
            finally:
                raise TimeoutError("Position nach %.0f s nicht erreicht, Bewegung gestoppt" % timeout)
        if not self.connected:
            raise RobotError("Verbindung waehrend der Bewegung verloren")
        print("done")
        return True

    def eval_limit(self, value, limit_min, limit_max):
        value, limit_min, limit_max = float(value), float(limit_min), float(limit_max)
        if value >= limit_max:
            print(f"limit MAX reached value: {value} Limit max: {limit_max}")
            return limit_max
        if value <= limit_min:
            print(f"limit MIN reached value: {value} Limit min: {limit_min}")
            return limit_min
        return value

    def Set_Limit(self, id='', val=130.00):
        if id:
            if id not in self.robot_limits:
                raise KeyError("unbekanntes Limit %s (%s)" % (id, ", ".join(self.robot_limits)))
            self.robot_limits[id] = float(val)

    # ------------------------------------------------------------------ approach (jog) motion
    def approach_start(self, vector, speed):
        """jog in X/Y/Z with SPEED percent (-100..100) until approach_stop(); needs motion_type('cartesian')"""
        if not -100 <= float(speed) <= 100:
            raise ValueError("speed -100..100")
        self.status["ApproachSpeed" + vector.upper()] = float(speed)

    def approach_stop(self):
        for k in "XYZABC":
            self.status["ApproachSpeed" + k] = 0.0

    def jog(self, x=0.0, y=0.0, z=0.0, a=0.0, b=0.0, c=0.0):
        """set all six jog values at once (percent -100..100, sent by the heartbeat until changed or
        approach_stop()); needs enable() and motion_type('cartesian') or ('joint')"""
        for k, v in zip("XYZABC", (x, y, z, a, b, c)):
            self.status["ApproachSpeed" + k] = max(-100.0, min(100.0, float(v)))

    def heartbeat_robot_speed(self, x=0, y=0, z=0, rx=0, ry=0, rz=0, log=False):
        """single ALIVEJOG with explicit jog values (the heartbeat thread sends zeros/approach speeds anyway)"""
        self._raw_send("ALIVEJOG %s %s %s %s %s %s 0.0 0.0 0.0" % (x, y, z, rx, ry, rz))


if __name__ == "__main__":
    import sys
    ip = sys.argv[1] if len(sys.argv) > 1 else "192.168.3.11"
    r = IgusRobolink(ip)                      # read only: connect, print state, disconnect without Disable
    r.connect()
    try:
        time.sleep(1.0)
        print("Gelenke:", r.status['Joints'])
        print("Position:", r.status['GlobalPosition'])
        print("Fehler:", r.status['Error'], r.errors())
        print("Referenz:", r.get_reference_info())
    finally:
        r.disconnect(disable=False)
