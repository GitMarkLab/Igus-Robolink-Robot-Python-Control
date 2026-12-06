# STS-Servo als externe igus-Achse E1 (2026-12-06)

- ESP32 (NodeMCU ESP-32S) + Waveshare-Servoadapter (Jumper UART): ESP sendet auf GPIO16, empfängt auf GPIO17 (Adapter-TX→P17, Adapter-RX→P16), GND.
  CAN: SN65HVD230 CTX→P5, CRX→P4, 3V3, GND, **10 kΩ CTX→3V3** (seitdem kein BUS-OFF mehr beim Flashen).
- Firmware `igus_sts_achse.ino`, gebaut mit `-DS_DIR=-1 -DS_TX=16 -DS_RX=17` → `igus_sts_achse_adapter_ohneDIR.bin`.
- Projekt: `<ExternalAxis … ID="96" GearScale="11.378" Min="-170" Max="170" …/>` → 1 Tic = 1 Servoschritt; E1 0° = Servomitte.
- Drehmoment nur nach Enable; aus bei Disable/Reset/200 ms ohne CAN. Servo-Überlast/-Übertemperatur → Achsfehler.

## Per CRI (Python) fahren – gemessen
- E1: `CMD Move RelativeJoint 0 0 0 0 0 0 <dE1> 0 0 <vel%>` (E1 = 1. Zusatzfeld) bzw. `Move Joint … <E1> 0 0 <vel%>`.
- **Achtung:** `Move Cart …` setzt E1 auf 0, egal was in den Zusatzfeldern steht (getestet). Für kombinierte Bewegungen erst kartesisch, dann E1 per Joint-Befehl.
- In STATUS steht E1 an 6. Stelle von POSJOINTCURRENT (A6-Platz beim 5-Achser).
- Demo: `e1_cri_demo.py` (läuft auf einem PC im Roboter-Netz 192.168.3.x, iRC vorher trennen – solange iRC verbunden ist, ignoriert die Steuerung andere CRI-Clients).
