# Schaltplan: ESP32 als igus-Zusatzachse (CPRCANv2) mit Feetech-STS-Servo
# python3 sts_achse_schaltplan.py OUT.png
import sys  # braucht schemdraw (pip install schemdraw)
import schemdraw, schemdraw.elements as e
schemdraw.config(fontsize=11)
out = sys.argv[1] if len(sys.argv) > 1 else "sts_achse_schaltplan.png"

def P(name, side, slot, anchor):
    return e.IcPin(name, side=side, slot=slot, anchorname=anchor)

with schemdraw.Drawing(file=out, dpi=150, show=False) as d:
    d += e.Label().at((0, 11.6)).label("ESP32 + STS-Servo als externe igus-Achse E1 (CAN-ID 0x60)", fontsize=16, halign="left")
    d += e.Label().at((0, 10.9)).label("ESP32 DevKit oder ESPDuino-32 (Uno-Format: D10=GPIO5, A1=GPIO4, D5=GPIO16, D4=GPIO17, D13=GPIO18)",
                                       fontsize=10, halign="left")

    def net(at, direction, name, length=1.2):
        """kurze Leitung + Netzname; gleiche Namen sind verbunden"""
        d.add(e.Line().at(at).length(length).theta(0 if direction == "right" else 180))
        d.add(e.Dot(open=False, radius=0.06))
        d.add(e.Label().at(d.here).label(name, "right" if direction == "right" else "left", fontsize=11, color="#0b5394"))

    # ---------------- ESP32 ----------------
    rp = ["3V3", "GPIO5  CAN-TX", "GPIO4  CAN-RX", "GPIO17 UART2-TX", "GPIO18 TX-EN", "GPIO16 UART2-RX", "GND"]
    an = ["V33", "CTX", "CRX", "STX", "TXEN", "SRX", "GNDR"]
    pins = [P(n, "right", "%d/7" % (7 - i), a) for i, (n, a) in enumerate(zip(rp, an))]
    pins += [P("5V / VIN", "left", "6/7", "VIN"), P("GND", "left", "2/7", "GNDL")]
    esp = e.Ic(pins=pins, size=(6.0, 8.4), pinspacing=1.1).at((2.2, 0.6)).right()
    d += esp
    d += e.Label().at((5.2, 9.4)).label("ESP32", fontsize=15)
    d += e.Line().at(esp.VIN).left(1.0); d += e.Dot(open=True).label("+5 V (USB oder\nStep-Down 24→5 V)", "left", fontsize=10)
    d += e.Line().at(esp.GNDL).left(0.8); d += e.Ground()
    net(esp.V33, "right", "3V3"); net(esp.CTX, "right", "CAN_TX"); net(esp.CRX, "right", "CAN_RX")
    net(esp.STX, "right", "S_TX"); net(esp.TXEN, "right", "S_EN"); net(esp.SRX, "right", "S_RX")
    d += e.Line().at(esp.GNDR).right(0.8); d += e.Ground()

    # ---------------- CAN-Transceiver ----------------
    tr = e.Ic(pins=[P("3V3", "left", "4/4", "V33"), P("CTX", "left", "3/4", "D"), P("CRX", "left", "2/4", "R"),
                    P("GND", "left", "1/4", "G"), P("CANH", "right", "3/4", "H"), P("CANL", "right", "2/4", "L")],
              size=(3.2, 3.6), pinspacing=0.9).at((16.5, 6.0)).right()
    d += tr
    d += e.Label().at((18.1, 10.1)).label("SN65HVD230-Modul", fontsize=13)
    net(tr.V33, "left", "3V3"); net(tr.R, "left", "CAN_RX")
    d += e.Line().at(tr.D).left(3.0); ctx = d.here; d += e.Dot()
    d += e.Line().left(0.9); d += e.Dot(radius=0.06)
    d += e.Label().at(d.here).label("CAN_TX", "left", fontsize=11, color="#0b5394")
    d += e.Resistor().at(ctx).up(1.8).label("10 kΩ", "top"); d += e.Vdd().label("3V3")
    d += e.Line().at(tr.G).left(0.7); d += e.Ground()
    d += e.Line().at(tr.H).right(1.6); d += e.Dot(open=True).label("CAN-H", "right")
    d += e.Line().at(tr.L).right(1.6); d += e.Dot(open=True).label("CAN-L", "right")
    d += e.Label().at((21.8, 5.6)).label("igus-Bus 500 kbit/s\nGND mit igus-Masse verbinden\n120 Ω auf dem Modul entfernen\n10 kΩ: Bus bleibt beim\nFlashen/Reset ruhig", fontsize=10, halign="left")

    # ---------------- Halbduplex-Puffer 74LVC125 ----------------
    bf = e.Ic(pins=[P("1A", "left", "6/6", "A1"), P("1OE (low = an)", "left", "5/6", "OE1"),
                    P("2Y", "left", "3/6", "Y2"), P("2OE", "left", "2/6", "OE2"), P("GND", "left", "1/6", "G"),
                    P("VCC", "right", "6/6", "VCC"), P("1Y", "right", "4/6", "Y1"), P("2A", "right", "2/6", "A2")],
              size=(3.6, 4.6), pinspacing=0.8).at((16.5, -0.6)).right()
    d += bf
    d += e.Label().at((18.3, 4.5)).label("SN74LVC125A  (VCC 3,3 V, Eingänge 5-V-fest)", fontsize=11)
    net(bf.A1, "left", "S_TX"); net(bf.OE1, "left", "S_EN"); net(bf.Y2, "left", "S_RX")
    d += e.Line().at(bf.OE2).left(0.6); d += e.Ground()
    d += e.Line().at(bf.G).left(0.6); d += e.Ground()
    d += e.Line().at(bf.VCC).right(0.6); d += e.Vdd().label("3V3")
    d += e.Line().at(bf.VCC).right(1.4); d += e.Capacitor().down(0.7).label("100 nF", "bottom", fontsize=9); d += e.Ground()
    d += e.Line().at(bf.Y1).right(3.6); dat = d.here; d += e.Dot()
    d += e.Line().at(bf.A2).right(3.6); d += e.Line().toy(dat[1])
    d += e.Resistor().at(dat).up(1.7).label("10 kΩ", "bottom"); d += e.Vdd().label("3V3")
    d += e.Line().at(dat).right(2.2); d += e.Dot(open=True).label("DATA", "right")

    # ---------------- Servo ----------------
    d += e.Label().at((23.2, -2.2)).label("Feetech STS3215 (3-pol.):\nDATA  an DATA\nV+     6–8,4 V Servo-Netzteil\n          (12-V-Typen: 12 V)\nGND   gemeinsam mit ESP-GND", fontsize=10, halign="left")
    d += e.Label().at((0.2, -1.8)).label("Gleiche blaue Namen = verbunden.", fontsize=10, halign="left", color="#0b5394")

    # ---------------- Hinweise ----------------
    d += e.Label().at((0, -6.4)).label(
        "So funktioniert die Servoleitung (Halbduplex, 1 Mbit/s, eine Leitung für Senden und Empfangen):\n"
        "• Senden: GPIO18 auf LOW → Puffer 1 legt UART2-TX auf DATA; nach dem letzten Byte GPIO18 auf HIGH (Puffer 1 hochohmig).\n"
        "• Empfangen: Puffer 2 ist immer an (2OE an GND) → DATA geht dauernd auf RX; das eigene Echo beim Senden verwirft die Firmware.\n"
        "• Der 74LVC125 läuft mit 3,3 V, seine Eingänge vertragen 5 V – egal, ob der Servo die Leitung auf 3,3 oder 5 V zieht.\n"
        "• Puffer 3 und 4 unbenutzt: 3OE/4OE an 3V3, 3A/4A an GND. 100 nF zwischen VCC und GND direkt am IC.\n"
        "Fertige Alternative statt 74LVC125: Waveshare „Bus Servo Adapter (A)“ im UART-Modus (TX/RX/GND an GPIO17/16/GND, kein TX-EN nötig)\n"
        "oder ein zweites Waveshare „Serial Bus Servo Driver Board“ (ESP32 + Servoanschluss schon drauf, nur noch CAN-Modul anschließen).\n"
        "In RobotControl: <ExternalAxis … ID=\"96\" GearScale=\"11.378\" …/> → 1 igus-Tic = 1 Servoschritt (4096 pro Umdrehung).",
        fontsize=10, halign="left")
print("ok", out)
