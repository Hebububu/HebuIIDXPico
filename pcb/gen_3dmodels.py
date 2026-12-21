"""사용자 3D 모델 생성: lib/HebuIIDXPico.3dshapes

KiCad 모델 좌표: 풋프린트 원점, X 오른쪽, Y 위 (풋프린트 Y의 반대), Z = 판 윗면에서 위로.
밑면(B.Cu)에 놓는 풋프린트는 KiCad가 모델을 Y축으로 180° 돌려 판 밑면에 붙인다.
그래서 밑면 부품도 "윗면에 놓였을 때" 모양으로 만든다.

- SW_Hotswap_Kailh_MX_B.step: 원작 iidx_pico의 SW_Hotswap_Kailh_MX.stp (위에서 본 실제 배치, 판 밑에 매달림)를
    라이브러리 좌표(좌우 반전된 풋프린트, 밑면 배치)로 옮긴 것. Y축 180° 회전 = X·Z 반전.
- Pogo_SMD_D2.0.step: BWCD-L3.5W2.0H1.0 (몸통 Ø2.0, 자유 길이 3.5, 행정 1.0). 결합 상태(3.0으로 눌림)로 그린다.
- SW_Push_1P1T_XKB_TS-1187A.step: 5.1 × 5.1 × 1.5 SMD 택트 (KiCad 10 기본 라이브러리에 모델 파일이 없다).

사용: uv run python pcb/gen_3dmodels.py [모델 이름]
"""
import sys
from pathlib import Path

from build123d import Align, Axis, Box, Compound, Cylinder, Location, Pos, Sphere, export_step, import_step

HERE = Path(__file__).parent
OUT = HERE / "lib" / "HebuIIDXPico.3dshapes"
ORIGINAL_HOTSWAP = OUT / "SW_Hotswap_Kailh_MX.step"


def hotswap_b():
    src = import_step(ORIGINAL_HOTSWAP)
    # 원본은 판 윗면 = 0, 판 두께 1.6: 몸체는 -3.6 ~ -1.6 (판 밑 2.0), 위쪽 돌기 -1.6 ~ -0.38은 PCB 구멍 안
    solids = [s.moved(Location((0, 0, 1.6))).rotate(Axis.Y, 180) for s in src.solids()]
    return Compound(children=solids, label="SW_Hotswap_Kailh_MX_B")


UP = (Align.CENTER, Align.CENTER, Align.MIN)     # 바닥 = z0


def pogo():
    barrel = Pos(0, 0, 0.1) * Cylinder(1.0, 1.9, align=UP)                 # 몸통 Ø2.0 (패드 위 0.1 납)
    flange = Cylinder(1.1, 0.3, align=UP)                                    # 밑 플랜지 (패드 Ø2.2 안)
    plunger = Pos(0, 0, 2.0) * Cylinder(0.6, 0.5, align=UP)                # 플런저 Ø1.2, 눌린 상태
    tip = (Pos(0, 0, 2.5) * Sphere(0.6)) - (Pos(0, 0, 3.0) * Box(2, 2, 1, align=UP)) \
        - (Pos(0, 0, 1.5) * Box(2, 2, 1, align=UP))                        # 끝 = 3.0
    return Compound(children=[barrel.fuse(flange), plunger.fuse(tip)], label="Pogo_SMD_D2.0")


def pogo_tht():
    """Mill-Max 0906-0 (도면): 플랜지 Ø1.829×0.406, 널링 Ø1.626, 몸통 Ø1.499 (밑면에서 2.489까지), 플런저 Ø1.067.
    자유 높이 3.480을 결합 상태 3.00으로 눌러 그린다. 꼬리 Ø0.432 × 1.753은 판(1.6)을 지나 0.153 나온다."""
    z = 0.0
    s = Cylinder(0.9145, 0.406, align=UP).fuse(Pos(0, 0, 0.406) * Cylinder(0.813, 0.711, align=UP),
                                                Pos(0, 0, 1.0) * Cylinder(0.7495, 1.489, align=UP))
    r = 1.067 / 2
    plunger = Pos(0, 0, 2.4) * Cylinder(r, 3.0 - r - 2.4, align=UP) if 3.0 - r > 2.4 else None
    ball = (Pos(0, 0, 3.0 - r) * Sphere(r)) - (Pos(0, 0, -1.0) * Box(3, 3, 3.3, align=UP))
    tail = Pos(0, 0, -1.753) * Cylinder(0.216, 1.8, align=UP)
    return s.fuse(*[q for q in (plunger, ball, tail) if q is not None])


def tact():
    body = Box(5.1, 5.1, 0.8, align=UP)
    cap = Pos(0, 0, 0.8) * Box(3.6, 3.6, 0.2, align=UP)
    act = Pos(0, 0, 1.0) * Cylinder(1.25, 0.5, align=UP)
    leads = [Pos(sx * 3.0, sy * 1.875, 0) * Box(1.0, 0.6, 0.2, align=UP)
             for sx in (-1, 1) for sy in (-1, 1)]
    return Compound(children=[body.fuse(cap), act, *leads], label="SW_Push_1P1T_XKB_TS-1187A")


WSON8 = "Texas_DSG0008A_WSON-8-1EP_2x2mm_P0.5mm_EP0.9x1.6mm"     # KiCad 풋프린트가 가리키는 이름 (모델 파일이 기본 라이브러리에 없다)


def wson8():
    """TPS259531DSG 외형 2 × 2 × 0.8 (최대 높이)."""
    return Box(2.0, 2.0, 0.8, align=UP)


if __name__ == "__main__":
    only = sys.argv[1:]                           # 이름을 주면 그 모델만
    for name, shape in (("SW_Hotswap_Kailh_MX_B", hotswap_b()), ("Pogo_SMD_D2.0", pogo()), ("Pogo_THT_MillMax_0906", pogo_tht()),
                        ("SW_Push_1P1T_XKB_TS-1187A", tact()), (WSON8, wson8())):
        if only and name not in only:
            continue
        export_step(shape, OUT / f"{name}.step")
        bb = shape.bounding_box()
        print(f"{name:28s} x {bb.min.X:6.2f}..{bb.max.X:6.2f}  y {bb.min.Y:6.2f}..{bb.max.Y:6.2f}"
              f"  z {bb.min.Z:5.2f}..{bb.max.Z:5.2f}")
