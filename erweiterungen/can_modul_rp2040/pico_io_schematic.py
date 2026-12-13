# Wiring of a Raspberry Pi Pico as additional igus DIO module (firmware igus_can_modul.ino.uf2, default config).
# python3 pico_io_schematic.py [OUT.png]      needs schemdraw (pip install schemdraw) + matplotlib
import sys
import schemdraw, schemdraw.elements as e

schemdraw.config(fontsize=11)
out = sys.argv[1] if len(sys.argv) > 1 else "pico_io_module.png"


def P(name, side, slot, anchor):
    return e.IcPin(name, side=side, slot=slot, anchorname=anchor)


with schemdraw.Drawing(file=out, dpi=150, show=False) as d:
    d += e.Label().at((0, 9.2)).label("Raspberry Pi Pico as additional igus DIO module (CAN ID 0x80, DOut/DIn 30–36)",
                                      fontsize=15, halign="left")

    # --- CAN part -----------------------------------------------------------
    pico = e.Ic(pins=[P("3V3(OUT) pin 36", "right", "1/5", "V33"), P("GP5 (CAN TX)", "right", "2/5", "TX"),
                      P("GP4 (CAN RX)", "right", "3/5", "RX"), P("GND", "right", "4/5", "GNDR"),
                      P("VSYS pin 39", "left", "2/5", "VIN"), P("GND", "left", "4/5", "GNDL")],
                size=(6.2, 6.5), pinspacing=1.3).at((2.5, 1)).right()
    d += pico
    d += e.Label().at((5.6, 7.9)).label("Raspberry Pi Pico (RP2040)", fontsize=14)
    tr = e.Ic(pins=[P("3V3", "left", "1/5", "V33"), P("D / CTX", "left", "2/5", "D"),
                    P("R / CRX", "left", "3/5", "R"), P("GND", "left", "4/5", "GNDT"),
                    P("CANH", "right", "2/5", "CANH"), P("CANL", "right", "3/5", "CANL"),
                    P("Rs / S", "right", "5/5", "RS")],
              size=(4, 6.5), pinspacing=1.3).at((12.5, 1)).right()
    d += tr
    d += e.Label().at((14.5, 7.9)).label("SN65HVD230 module (3.3 V!)", fontsize=14)
    for a, b in (("V33", "V33"), ("TX", "D"), ("RX", "R"), ("GNDR", "GNDT")):
        d += e.Line().at(getattr(pico, a)).to(getattr(tr, b))

    # 10 k pull-up CTX -> 3V3: keeps the bus recessive while the Pico boots / is flashed
    x = (pico.TX[0] + tr.D[0]) / 2
    d += e.Dot().at((x, pico.TX[1]))
    d += e.Resistor().at((x, pico.TX[1])).to((x, pico.V33[1])).label("10 kΩ", "right", fontsize=10)
    d += e.Dot().at((x, pico.V33[1]))
    d += e.Label().at((x, 0.2)).label("10 kΩ pull-up CTX → 3V3 is required: without it the Pico\ndrives the bus dominant while booting/flashing → controller BUS-OFF",
                                      halign="center", fontsize=9)

    d += e.Line().at(tr.CANH).right(2.2); d += e.Dot(open=True).label("CAN-H", "right")
    d += e.Line().at(tr.CANL).right(2.2); d += e.Dot(open=True).label("CAN-L", "right")
    d += e.Line().at(tr.RS).right(0.8); d += e.Ground()
    d += e.Label().at((17.3, 0.6)).label("igus CAN bus, 500 kbit/s\nconnect CAN GND to GND\nremove the 120 Ω jumper on the\nmodule (bus already has 2×120 Ω)",
                                         halign="left", fontsize=10)
    d += e.Line().at(pico.VIN).left(1.2); d += e.Dot(open=True).label("+5 V from step-down\n(e.g. MP1584: 24 V → 5 V)", "left", fontsize=10)
    d += e.Line().at(pico.GNDL).left(0.8); d += e.Ground()

    # --- Output -------------------------------------------------------------
    d += e.Label().at((0.5, -1.2)).label("Output, 7×:\nGP6, GP7, GP8, GP9, GP10, GP11, GP12 = DOut 30–36", halign="left", fontsize=12)
    d += e.Vdd().at((5.5, -2.8)).label("+24 V")
    d += e.Line().at((5.5, -2.8)).down(0.4)
    top = d.here
    d += e.Inductor2().down(2)
    d += e.Label().at((6.1, -4.4)).label("load\n(valve, relay)", halign="left", fontsize=10)
    drn = d.here
    d += e.Line().at(top).left(1.6)
    d += e.Diode().down(2).reverse()
    d += e.Label().at((2.3, -4.4)).label("1N4007\nflyback", halign="left", fontsize=10)
    d += e.Line().right(1.6)
    d += e.Line().at(drn).down(0.5)
    q = e.NFet().down().anchor("drain")
    d += q
    d += e.Label().at((q.drain[0] + 0.9, q.gate[1])).label("N-MOSFET (logic level)\nAO3400 / IRLZ44N", halign="left", fontsize=10)
    d += e.Ground().at(q.source)
    d += e.Line().at(q.gate).left(0.6)
    gn = d.here
    d += e.Resistor().left(2.4).label("220 Ω")
    d += e.Dot(open=True).label("GPIO", "left")
    d += e.Resistor().at(gn).down(1.8).label("10 kΩ", "left")
    d += e.Ground()

    # --- Input --------------------------------------------------------------
    d += e.Label().at((10.5, -1.2)).label("Input, 6×:\nGP16, GP17, GP18, GP19, GP20, GP21 = DIn 30–35", halign="left", fontsize=12)
    oc = e.Optocoupler().at((13.5, -5.2)).right().label("PC817", "bottom", ofst=0.3)
    d += oc
    d += e.Line().at(oc.anode).left(0.6)
    d += e.Resistor().left(2.2).label("2.2 kΩ")
    d += e.Dot(open=True).label("24 V signal", "left")
    d += e.Line().at(oc.cathode).left(0.6)
    d += e.Line().down(0.6); d += e.Ground().label("GND 24 V", "left", ofst=0.3)
    d += e.Line().at(oc.collector).right(1.4)
    c = d.here
    d += e.Line().right(0.8); d += e.Dot(open=True).label("GPIO", "right")
    d += e.Resistor().at(c).up(1.8).label("10 kΩ", "left"); d += e.Vdd().label("3V3")
    d += e.Line().at(oc.emitter).right(1.4); d += e.Line().down(0.6); d += e.Ground()
    d += e.Label().at((10.5, -8.6)).label("input active = GPIO LOW (firmware reads inverted)\nCAN in software (can2040, PIO) – the RP2040 has no CAN controller",
                                          halign="left", fontsize=10)
print("ok", out)
