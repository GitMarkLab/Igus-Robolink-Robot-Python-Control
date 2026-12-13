# STS servo as external igus axis E1

- ESP32 (NodeMCU ESP-32S) + Waveshare servo adapter (jumper set to UART): the ESP sends on GPIO16 and receives on GPIO17
  (adapter TX → P17, adapter RX → P16), GND.
  CAN: SN65HVD230 CTX → P5, CRX → P4, 3V3, GND, **10 kΩ CTX → 3V3** (no BUS-OFF while flashing since then).
- Firmware `igus_sts_achse.ino`, built with `-DS_DIR=-1 -DS_TX=16 -DS_RX=17`.
- Project file: `<ExternalAxis … ID="96" GearScale="11.378" Min="-170" Max="170" …/>` → 1 tic = 1 servo step; E1 0° = servo centre.
- Torque only after enable; off on disable / reset / 200 ms without CAN. Servo overload / overtemperature → axis error.

## Moving via CRI (Python) – measured
- E1: `CMD Move RelativeJoint 0 0 0 0 0 0 <dE1> 0 0 <vel%>` (E1 = first extra field) or `Move Joint … <E1> 0 0 <vel%>`.
- **Caution:** `Move Cart …` sets E1 to 0, whatever is in the extra fields (tested). For combined moves go cartesian first, then E1 with a joint command.
- In STATUS, E1 is the 6th value of POSJOINTCURRENT (the A6 slot of the 5-axis robot).
- Demo: `e1_cri_demo.py` (runs on a PC in the robot network 192.168.3.x; disconnect iRC first – while iRC is connected the controller ignores other CRI clients).
