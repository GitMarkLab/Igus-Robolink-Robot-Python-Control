# virtual CPRCANv2 DIO module on can0 (for testing), usage: python3 vdio.py BASE SECONDS
import socket, struct, sys, time
BASE = int(sys.argv[1], 0); DUR = float(sys.argv[2])
s = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
s.setsockopt(socket.SOL_CAN_RAW, socket.CAN_RAW_FILTER, struct.pack("=II", BASE, 0x7FF))
s.bind(("can0",)); s.settimeout(0.5)
err, n, end, last = 0x0C, 0, time.time() + DUR, None
while time.time() < end:
    try: f = s.recv(16)
    except socket.timeout: continue
    cid, dlc, d = struct.unpack("=IB3x8s", f)
    if d[0] == 0x14:
        n += 1
        s.send(struct.pack("=IB3x8s", BASE + 1, 8, bytes([err, 0, 0, 0, 0, d[6], 0, 0])))
        if d[7] != last: print("DOUT %02X" % d[7], flush=True); last = d[7]
    elif d[0] == 0x01:
        err = {0x06: 4, 0x09: 0, 0x0A: 4}.get(d[1], err); print("CMD 01 %02X err %02X" % (d[1], err), flush=True)
print("cycles answered", n)
