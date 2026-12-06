#!/usr/bin/env python3
"""igus CAN-Modul (RP2040): Konfiguration lesen/schreiben ueber USB-Seriell.

  python3 igus_modul.py PORT                 Status + aktuelle config.txt anzeigen
  python3 igus_modul.py PORT config.txt      config.txt einspielen (Modul startet neu)
  python3 igus_modul.py PORT --defaults      Werkseinstellung

PORT: Linux /dev/ttyACM0, Windows COM5 usw. Braucht pyserial (pip install pyserial).
"""
import sys, time
import serial

if len(sys.argv) < 2:
    print(__doc__); sys.exit(1)
port = sys.argv[1]
s = serial.Serial(port, 115200, timeout=1)
time.sleep(0.3); s.reset_input_buffer()

def show(seconds):
    end = time.time() + seconds
    while time.time() < end:
        try:
            l = s.readline().decode(errors="replace").rstrip()
        except serial.SerialException:      # Modul startet neu -> USB kurz weg
            return
        if l: print(l)

if len(sys.argv) == 2:
    s.write(b"status\n"); show(1.5)
    s.write(b"getconfig\n"); show(1.5)
elif sys.argv[2] == "--defaults":
    s.write(b"defaults\n"); show(1.0)
else:
    txt = open(sys.argv[2], encoding="utf-8").read().replace("\r\n", "\n")
    if any(l.strip() == "END" for l in txt.split("\n")):
        sys.exit("Die Datei darf keine Zeile 'END' enthalten.")
    s.write(b"putconfig\n"); time.sleep(0.1)
    for line in txt.split("\n"):
        s.write((line + "\n").encode()); time.sleep(0.005)
    s.write(b"END\n")
    show(1.5)
    print("(Modul startet neu)")
