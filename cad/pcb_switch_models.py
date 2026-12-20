"""블렌더 장면에 얹을 MX 스위치와 2U 스태빌라이저 메시를 만든다.

  .venv/Scripts/python cad/pcb_switch_models.py    (out/blender/models_dl/sw.stp, stab.stp 필요)

원본: https://github.com/kiswitch/kiswitch library/3dmodels/3d-library.3dshapes/ 의
SW_Cherry_MX_PCB.stp → sw.stp, Stabilizer_Cherry_MX_2.00u.stp → stab.stp
좌표: 풋프린트 원점, +Y가 위, z 0 = PCB 윗면. 스태빌은 스냅식이라 PCB 밑 걸쇠를 자르고 나사식 부속을 더한다.
"""
from pathlib import Path

from build123d import Box, Cylinder, Location, export_stl, import_step

ROOT = Path(__file__).resolve().parent.parent
SRC, OUT = ROOT / "out/blender/models_dl", ROOT / "out/blender/parts"
PCB_T = 1.6
OUT.mkdir(parents=True, exist_ok=True)


def save(name, shape):
    fine = (0.03, 0.45) if "spring" in name else (0.008, 0.15)
    export_stl(shape, str(OUT / f"{name}.stl"), tolerance=fine[0], angular_tolerance=fine[1])
    print(name, round(shape.volume, 1))


sw = import_step(SRC / "sw.stp").solids()
for i, name in enumerate(("sw_bottom", "sw_top", "sw_stem", "sw_leaf", "sw_contact", "sw_spring", "sw_damper")):
    save(name, sw[i])

st = import_step(SRC / "stab.stp").solids()
save("stab_wire", st[0])
for k, (stem, house) in enumerate(((1, 2), (3, 4))):
    x = 11.938 if k == 0 else -11.938
    # 나사 구멍 쪽(+7)은 PCB 윗면 아래를 자르고, 반대쪽 기둥은 PCB 밑면 높이까지만 남긴다
    h = st[house] - Location((x, 7, -PCB_T - 5 + 1.0)) * Box(12, 6, 10) - Location((x, -8.24, -PCB_T - 5)) * Box(12, 8, 10)
    save(f"stab_stem_{k}", st[stem])
    save(f"stab_housing_{k}", h)
    washer = Location((x, 7, -PCB_T - 0.125)) * (Cylinder(2.6, 0.25) - Cylinder(1.1, 1))
    head = Location((x, 7, -PCB_T - 0.25 - 0.65)) * Cylinder(1.9, 1.3)
    cross = [Location((x, 7, -PCB_T - 1.55)) * b for b in (Box(2.1, 0.5, 1.5), Box(0.5, 2.1, 1.5))]
    head = head - cross[0] - cross[1]
    shank = Location((x, 7, -0.3)) * Cylinder(0.98, 3.2)
    save(f"stab_washer_{k}", washer)
    save(f"stab_screw_{k}", head + shank)
