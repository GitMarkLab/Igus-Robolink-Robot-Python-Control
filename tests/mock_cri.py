"""Tiny fake CRI server for tests (no robot needed): answers CMD with CMDACK, sends STATUS every 50 ms,
simulates enable, referencing (2 s) and Move Cart (reaches the target after 0.5 s, then EXECEND).
Options: fail_enable=True -> joints stay MNE (error 5) like a robot without motor power."""
import socket
import threading
import time


class MockCRI:
    def __init__(self, fail_enable=False, split_packets=True):
        self.fail_enable = fail_enable
        self.split = split_packets
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.enabled = False
        self.ref = [0] * 5
        self.cart = [283.2, 0.0, 271.7, 180.0, 0.0, 180.0]
        self.cmds = []
        self.alive = 0
        self.cnt = 0
        self.lock = threading.Lock()
        threading.Thread(target=self._serve, daemon=True).start()

    def _send(self, c, body):
        with self.lock:
            self.cnt += 1
            raw = ("CRISTART %d %s CRIEND\n" % (self.cnt, body)).encode()
            if self.split and len(raw) > 40:                      # deliberately split TCP writes
                c.sendall(raw[:23]); time.sleep(0.002); c.sendall(raw[23:])
            else:
                c.sendall(raw)

    def _status(self):
        err = 0 if self.enabled else (5 if self.fail_enable else 4)
        name = "NoError" if err == 0 else ("TEMP_MNE" if err == 5 else "MNE")
        joints = " ".join(["10.00"] * 5 + ["0.00"] * 11)
        return ("STATUS MODE joint POSJOINTSETPOINT %s POSJOINTCURRENT %s POSCARTROBOT %s POSCARTPLATTFORM 0.0 0.0 0.0 "
                "OVERRIDE 100.0 DIN 0 DOUT 0 ESTOP 3 SUPPLY 0 CURRENTALL 0 CURRENTJOINTS %s ERROR %s %s KINSTATE %d "
                "OPMODE -1 CARTSPEED 0.0 GSIG 00" % (joints, joints, " ".join("%.1f" % v for v in self.cart),
                                                     " ".join(["0"] * 16), name, " ".join([str(err)] * 5 + ["512"] * 11),
                                                     0 if self.enabled else 99))

    def _serve(self):
        c, _ = self.srv.accept()
        self.conn = c
        threading.Thread(target=self._ticker, args=(c,), daemon=True).start()
        buf = ""
        while True:
            try:
                d = c.recv(4096)
            except OSError:
                return
            if not d:
                return
            buf += d.decode()
            while "CRIEND" in buf:
                m, buf = buf.split("CRIEND", 1)
                p = m.split()
                if len(p) < 3:
                    continue
                if p[2] == "ALIVEJOG":
                    self.alive += 1
                elif p[2] == "CMD":
                    self._cmd(c, int(p[1]), p[3:])

    def _cmd(self, c, cnt, a):
        self.cmds.append(" ".join(a))
        if a[0] == "GetReferencingInfo":
            all_bits = 1 if all(r == 1 for r in self.ref) else (2 if 2 in self.ref else 0)
            self._send(c, "INFO ReferencingInfo %d Joints %s 0 0 0 0 0 0 0 Mandatory 1 RefWithProg 0 0" % (
                all_bits, " ".join(map(str, self.ref))))
            return
        if a[0] == "Enable" and not self.fail_enable:
            self.enabled = True
        if a[0] == "Disable":
            self.enabled = False
        if a[0] == "ReferenceAllJoints":
            if not self.enabled:
                self._send(c, "LOGMSG ERROR 1 CPRCANv2: Can not reference joint with ID 0x10, error code 5")
            else:
                self.ref = [2] * 5
                threading.Timer(2.0, lambda: setattr(self, "ref", [1] * 5)).start()
        if a[0] == "Move" and a[1] == "Cart":
            target = [float(v) for v in a[2:8]]
            def reach():
                self.cart = target
                self._send(c, "EXECEND 0 0 CRI MoveTo done")
            threading.Timer(0.5, reach).start()
        self._send(c, "CMDACK %d" % cnt)

    def _ticker(self, c):
        while True:
            try:
                self._send(c, self._status())
            except OSError:
                return
            time.sleep(0.05)
