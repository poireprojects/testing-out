# Carpet guard (draft)

A water turret that spots a cat on the carpet and gives it a short squirt: body, never the face, with a
cooldown between squirts, an hourly cap, and no firing while a person or dog is in view. It starts in
dry-run mode, which only logs and saves a photo.

**Status: draft. The hardware isn't chosen yet.** The code currently assumes a Raspberry Pi, a USB webcam, a
PCA9685 servo board with a pan/tilt bracket, and a 12V pump switched by a relay. Parts list, wiring guide
and tests come once the hardware is settled.

- `cat_turret/`: detection (YOLO), carpet zone, aiming, safety rules, hardware, main loop
- `tools/draw_zone.py`: click the carpet's corners on the camera image
- `tools/calibrate.py`: steer the nozzle, test-squirt, click where the water landed, then fit
