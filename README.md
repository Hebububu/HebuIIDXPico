# HebuIIDXPico - Arcade-Size IIDX Controller

<img src="docs/images/main.jpg" width="90%">

Based on [whowechina/iidx_pico](https://github.com/whowechina/iidx_pico).

> **Status: prototype not ordered yet.** Nothing here has been tested on real hardware. All images are renders.

## Features
* Arcade dimensions, with keycaps and bezels matched to the Sanwa OBSA-45UK.
* 11 hot-swap MX switches.
* Separate turntable and key units, swappable between 1P and 2P.
* RP2040 directly on a black 4-layer PCB.
* Clear acrylic top and translucent resin housing.
* RGB on every button and around the turntable.
* About 546 x 285 mm.

<img src="docs/images/top.jpg" width="90%">

## Main PCB
<img src="docs/images/board_front.jpg" width="49%"> <img src="docs/images/board_back.jpg" width="49%">
<img src="docs/images/board_mcu.jpg" width="70%">

## Key Unit
<img src="docs/images/keys.jpg" width="70%">

## Turntable Unit
220 mm disc, two 6705-2RS bearings, and a TMAG5273 Hall angle sensor.

<img src="docs/images/turntable.jpg" width="70%">

## Joint
The units connect through 2x8 pogo pins and lock with two bolts from below.

<img src="docs/images/joint.jpg" width="49%"> <img src="docs/images/joint_section.jpg" width="49%">

## How to Build
Check the open issues in the [order guide](docs/JLC_BATCH.md) before ordering.

* **PCB** (1.6 mm, ENIG): `pcb/main_v2` (4-layer), `pcb/tt_sensor` and `pcb/tt_pad` (2-layer).
* **Housing and keycaps**: JLC3DP 8001 resin (SLA).
* **Button frames**: black PA12 (MJF).
* **Top plates**: 5 mm clear acrylic (CNC).
* **Disc**: 3 mm black ABS (CNC).
* **Other parts and assembly**: see [HARDWARES.md](HARDWARES.md).
* **Firmware**: not ready yet. It will be adapted from the original; see [TODOS.md](TODOS.md).

## Source Files
* `pcb`: KiCad 10 projects. `pcb/main` is the old routing; do not order it.
* `cad`: build123d housing model and Blender render scripts. Run with [uv](https://docs.astral.sh/uv/).
* `docs`: order guide and design reviews. Most documents are in Korean.

```powershell
uv run python cad/housing.py
uv run --with manifold3d python cad/check_housing.py
python pcb/export_review.py --open
```

## Thanks
* [iidx_pico](https://github.com/whowechina/iidx_pico) by whowechina
* [kiswitch](https://github.com/kiswitch/kiswitch) for switch and stabilizer models
* [Poly Haven](https://polyhaven.com/) for the render lighting
* Arvo font ([OFL](pcb/lib/fonts/OFL-Arvo.txt))

## License
The original project is [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), and those terms apply to everything derived from it: credit the author, no commercial use.

beatmania IIDX is a trademark of Konami. This is a fan project, not affiliated with Konami.
