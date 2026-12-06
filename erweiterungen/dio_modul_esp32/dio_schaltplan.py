# Schaltplan ESP32-DIO-Modul fuer igus CAN (schemdraw)
# python3 dio_schaltplan.py OUT.png
import sys  # braucht schemdraw (pip install schemdraw)
import schemdraw, schemdraw.elements as e
schemdraw.config(fontsize=11)
out = sys.argv[1] if len(sys.argv) > 1 else "dio_schaltplan.png"
BOARDS = {
 "esp32":    dict(name="ESP32 DevKit", tx="GPIO5 (TX)", rx="GPIO4 (RX)", v33="3V3", vin="VIN 5 V",
                  outs="GPIO 16, 17, 18, 19, 21, 22, 23", ins="GPIO 32, 33, 25, 26, 27, 14", xcvr="SN65HVD230-Modul (3,3 V!)", note=""),
 "espduino": dict(name="ESPDuino-32 (Uno-Format)", tx="D10 = GPIO5 (TX)", rx="A1 = GPIO4 (RX)", v33="3V3", vin="5V-Pin",
                  outs="D5=16, D4=17, D13=18, D12=19, D11=23, D2=26, D6=27", ins="A3=34, A2=35, A4=36, A5=39, D3=25, D7=14",
                  xcvr="SN65HVD230-Modul (3,3 V!)", note="GPIO34-39 haben keinen internen Pullup → 10 kΩ extern Pflicht"),
 "rp2040":   dict(name="RP2040 (Pico)", tx="GP5 (TX, PIO)", rx="GP4 (RX, PIO)", v33="3V3(OUT) Pin 36", vin="VSYS Pin 39",
                  outs="GP6, GP7, GP8, GP9, GP10, GP11, GP12", ins="GP16, GP17, GP18, GP19, GP20, GP21",
                  xcvr="SN65HVD230-Modul (3,3 V!)", note="CAN per Software (can2040, PIO) – kein CAN-Controller im Chip"),
 "bluepill": dict(name="Blue Pill (STM32F103C8)", tx="PB9 (CAN TX)", rx="PB8 (CAN RX)", v33="3.3", vin="5V",
                  outs="PA0, PA1, PA2, PA3, PA4, PA5, PA6", ins="PB12, PB13, PB14, PB15, PB10, PB11",
                  xcvr="SN65HVD230-Modul (3,3 V!)", note="CAN remap auf PB8/PB9; USB und CAN gehen nicht gleichzeitig → flashen per ST-Link/Serial"),
}
B = BOARDS[sys.argv[2] if len(sys.argv) > 2 else "esp32"]

def P(name, side, slot, anchor):
    return e.IcPin(name, side=side, slot=slot, anchorname=anchor)

with schemdraw.Drawing(file=out, dpi=150, show=False) as d:
    d += e.Label().at((0, 8.2)).label(B["name"] + " als zusätzliches igus-DIO-Modul (CAN-ID 0x80)", fontsize=15, halign="left")

    # --- CAN-Teil -----------------------------------------------------------
    esp = e.Ic(pins=[P(B["v33"], "right", "1/5", "V33"), P(B["tx"], "right", "2/5", "TX"),
                     P(B["rx"], "right", "3/5", "RX"), P("GND", "right", "4/5", "GNDR"),
                     P(B["vin"], "left", "2/5", "VIN"), P("GND", "left", "4/5", "GNDL")],
               size=(6.2, 5), pinspacing=1).at((2.5, 1)).right()
    d += esp
    d += e.Label().at((5.6, 6.4)).label(B["name"], fontsize=14)
    tr = e.Ic(pins=[P("3V3", "left", "1/5", "V33"), P("D / CTX", "left", "2/5", "D"),
                    P("R / CRX", "left", "3/5", "R"), P("GND", "left", "4/5", "GNDT"),
                    P("CANH", "right", "2/5", "CANH"), P("CANL", "right", "3/5", "CANL"),
                    P("Rs / S", "right", "5/5", "RS")],
              size=(4, 5), pinspacing=1).at((11.5, 1)).right()
    d += tr
    d += e.Label().at((13.5, 6.4)).label(B["xcvr"], fontsize=14)
    for a, b in (("V33", "V33"), ("TX", "D"), ("RX", "R"), ("GNDR", "GNDT")):
        d += e.Line().at(getattr(esp, a)).to(getattr(tr, b))
    d += e.Line().at(tr.CANH).right(2.2); d += e.Dot(open=True).label("CAN-H", "right")
    d += e.Line().at(tr.CANL).right(2.2); d += e.Dot(open=True).label("CAN-L", "right")
    d += e.Line().at(tr.RS).right(0.8); d += e.Ground()
    d += e.Label().at((16.3, 0.6)).label("igus CAN-Bus, 500 kbit/s\nCAN-GND mit GND verbinden\n120-Ω-Jumper am Modul\nentfernen (Bus hat schon 2×120 Ω)", halign="left", fontsize=10)
    d += e.Line().at(esp.VIN).left(1.2); d += e.Dot(open=True).label("+5 V vom Step-Down\n(MP1584: 24 V → 5 V)", "left", fontsize=10)
    d += e.Line().at(esp.GNDL).left(0.8); d += e.Ground()

    # --- Ausgang ------------------------------------------------------------
    d += e.Label().at((0.5, -1.2)).label("Ausgang, 7×:\n" + B["outs"], halign="left", fontsize=12)
    d += e.Vdd().at((5.5, -2.8)).label("+24 V")
    d += e.Line().at((5.5, -2.8)).down(0.4)
    top = d.here
    d += e.Inductor2().down(2)
    d += e.Label().at((6.1, -4.4)).label("Last\n(Ventil, Relais)", halign="left", fontsize=10)
    drn = d.here
    d += e.Line().at(top).left(1.6)
    d += e.Diode().down(2).reverse()
    d += e.Label().at((2.3, -4.4)).label("1N4007\nFreilauf", halign="left", fontsize=10)
    d += e.Line().right(1.6)
    d += e.Line().at(drn).down(0.5)
    q = e.NFet().down().anchor("drain")
    d += q
    d += e.Label().at((q.drain[0] + 0.9, q.gate[1])).label("N-MOSFET\nAO3400 / IRLZ44N", halign="left", fontsize=10)
    d += e.Ground().at(q.source)
    d += e.Line().at(q.gate).left(0.6)
    gn = d.here
    d += e.Resistor().left(2.4).label("220 Ω")
    d += e.Dot(open=True).label("GPIO", "left")
    d += e.Resistor().at(gn).down(1.8).label("10 kΩ", "left")
    d += e.Ground()

    # --- Eingang ------------------------------------------------------------
    d += e.Label().at((10.5, -1.2)).label("Eingang, 6×:\n" + B["ins"], halign="left", fontsize=12)
    oc = e.Optocoupler().at((13.5, -5.2)).right().label("PC817", "bottom", ofst=0.3)
    d += oc
    d += e.Line().at(oc.anode).left(0.6)
    d += e.Resistor().left(2.2).label("2,2 kΩ")
    d += e.Dot(open=True).label("24-V-Signal", "left")
    d += e.Line().at(oc.cathode).left(0.6)
    d += e.Line().down(0.6); d += e.Ground().label("GND 24 V", "left", ofst=0.3)
    d += e.Line().at(oc.collector).right(1.4)
    c = d.here
    d += e.Line().right(0.8); d += e.Dot(open=True).label("GPIO", "right")
    d += e.Resistor().at(c).up(1.8).label("10 kΩ", "left"); d += e.Vdd().label("3V3")
    d += e.Line().at(oc.emitter).right(1.4); d += e.Line().down(0.6); d += e.Ground()
    d += e.Label().at((10.5, -8.6)).label("Eingang aktiv = GPIO LOW (Firmware liest invertiert)" + ("\n" + B["note"] if B["note"] else ""), halign="left", fontsize=10)
print("ok", out)
