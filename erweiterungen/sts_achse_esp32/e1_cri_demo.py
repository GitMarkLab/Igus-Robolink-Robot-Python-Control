"""igus + externe Achse E1 per CRI: X +10/-20 mm, dann E1 +10/-20 Grad, jeweils zurueck. 20 mm/s."""
import socket, time, re, threading, sys
IP = "192.168.3.11"
s = socket.create_connection((IP, 3920), timeout=3); s.settimeout(0.2)
cnt = [1]; lock = threading.Lock(); buf = [b""]; st = {}; msgs = []
def send(body):
    with lock:
        s.sendall(("CRISTART %d %s CRIEND" % (cnt[0], body)).encode()); cnt[0] = cnt[0] % 9999 + 1
def reader():
    while True:
        try: d = s.recv(65536)
        except socket.timeout: continue
        except OSError: return
        if not d: return
        buf[0] += d
        while b"CRIEND" in buf[0]:
            m, buf[0] = buf[0].split(b"CRIEND", 1)
            t = m.decode(errors="replace").split()
            if len(t) < 3: continue
            if t[2] == "STATUS":
                def after(k, n):
                    i = t.index(k); return [float(v) for v in t[i+1:i+1+n]]
                st["cart"] = after("POSCARTROBOT", 6); st["jc"] = after("POSJOINTCURRENT", 9)
                st["js"] = after("POSJOINTSETPOINT", 9); st["err"] = t[t.index("ERROR")+1]
            elif t[2] in ("CMDERROR", "EXECERROR", "MESSAGE") or (t[2] == "CMDACK" and False):
                msgs.append(" ".join(t[2:])); print("  <", " ".join(t[2:])[:160], flush=True)
def alive():
    while True:
        send("ALIVEJOG 0 0 0 0 0 0 0 0 0"); time.sleep(0.1)
threading.Thread(target=reader, daemon=True).start(); threading.Thread(target=alive, daemon=True).start()
time.sleep(1.0)
x0, y0, z0, a0, b0, c0 = st["cart"]; e0 = st["jc"][5]
print("Start: X %.1f Y %.1f Z %.1f  A %.1f B %.1f C %.1f  E1 %.2f  (%s)" % (x0, y0, z0, a0, b0, c0, e0, st["err"]), flush=True)

def move(x, e, label):
    send("CMD Move Cart %.2f %.2f %.2f %.2f %.2f %.2f %.2f %.2f %.2f 20 #base" % (x, y0, z0, a0, b0, c0, e, e, e))   # E1 in alle 3 Zusatzfelder
    t0 = time.time()
    while time.time() - t0 < 30:
        time.sleep(0.2)
        cx, ce = st["cart"][0], st["jc"][5]
        if abs(cx - x) < 0.3 and abs(ce - e) < 0.3 and all(abs(a - b) < 0.05 for a, b in zip(st["js"][:6], st["jc"][:6])):
            print("  %-16s X %.1f  E1 %.2f  ok (%.1f s)" % (label, cx, ce, time.time() - t0), flush=True); return True
    print("  %-16s TIMEOUT: X %.1f E1 %.2f err %s" % (label, st["cart"][0], st["jc"][5], st["err"]), flush=True); return False

def e1rel(d, label):
    tgt = st["jc"][5] + d
    send("CMD Move RelativeJoint 0 0 0 0 0 0 %.2f 0 0 10" % d)     # E1 = 1. Zusatzfeld (7. Wert), 10 %
    t0 = time.time()
    while time.time() - t0 < 30:
        time.sleep(0.2)
        if abs(st["jc"][5] - tgt) < 0.3 and abs(st["js"][5] - st["jc"][5]) < 0.15:
            print("  %-16s E1 %.2f  X %.1f  ok (%.1f s)" % (label, st["jc"][5], st["cart"][0], time.time() - t0), flush=True); return True
    print("  %-16s TIMEOUT: E1 %.2f (Soll %.2f) err %s" % (label, st["jc"][5], tgt, st["err"]), flush=True); return False

send("CMD Reset"); time.sleep(0.8); send("CMD Enable"); time.sleep(1.5)
print("nach Enable:", st["err"], flush=True)
ok = e1rel(-20, "E1 -20")
if ok: ok = e1rel(10, "E1 zurueck auf 0")

send("CMD Disable"); time.sleep(0.5)
print("Ende: X %.1f E1 %.2f  (%s) -> Motoren aus" % (st["cart"][0], st["jc"][5], st["err"]), flush=True)
s.close()
