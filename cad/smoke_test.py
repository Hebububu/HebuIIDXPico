"""환경 점검용 스모크 테스트.

MX 스위치 1개 + 회전된 2U 스태빌라이저 클리어런스를 가진 1.5mm 플레이트 조각을 만들어
STEP / STL / DXF로 내보낸다. OCP 뷰어(브라우저)가 켜져 있으면 화면에도 띄운다.

실행: uv run cad/smoke_test.py
"""
from pathlib import Path

from build123d import (
    Box, Rectangle, Locations, Mode, BuildPart, BuildSketch, extrude,
    export_step, export_stl, ExportDXF, Unit, Plane, section,
)

OUT = Path(__file__).resolve().parent.parent / "out" / "smoke"
OUT.mkdir(parents=True, exist_ok=True)

PLATE_T = 1.5        # MX 플레이트 두께
SW_CUT = 14.0        # MX 스위치 구멍
STAB_Y = 11.938      # 2U 스태빌라이저 간격(키 중심 기준 ±), Y축 방향(원작과 같은 세로 배치)
STAB_CUT = (7.0, 15.4)  # 스태빌라이저 하우징 클리어런스(대략값, 실물 도면으로 확인 필요)

with BuildPart() as plate:
    Box(30, 46, PLATE_T)
    with BuildSketch(Plane.XY.offset(-PLATE_T / 2)):
        Rectangle(SW_CUT, SW_CUT)
        with Locations((0, STAB_Y), (0, -STAB_Y)):
            Rectangle(*STAB_CUT[::-1])
    extrude(amount=PLATE_T, mode=Mode.SUBTRACT)

part = plate.part
export_step(part, str(OUT / "smoke_plate.step"))
export_stl(part, str(OUT / "smoke_plate.stl"))

dxf = ExportDXF(unit=Unit.MM)
dxf.add_shape(section(part, Plane.XY))
dxf.write(str(OUT / "smoke_plate.dxf"))

print("volume mm^3:", round(part.volume, 1))
print("written:", *(p.name for p in sorted(OUT.glob("smoke_plate.*"))))

import socket

def viewer_running(port: int = 3939) -> bool:
    with socket.socket() as s:
        s.settimeout(0.2)
        return s.connect_ex(("127.0.0.1", port)) == 0

if viewer_running():
    from ocp_viewer import show
    show(part)
    print("ocp_viewer: shown (http://127.0.0.1:3939/viewer)")
else:
    print("OCP 뷰어가 꺼져 있음 (건너뜀). 켜려면: uv run python -m ocp_viewer")
