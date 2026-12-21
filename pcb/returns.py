"""보조 보드의 GND 귀환 비아: 앞뒤 GND 면을 전류가 드나드는 패드와 층 전환 비아 바로 옆에서 잇는다.

격자 스티칭(copper.stitch)은 작은 보드에 비아를 2개밖에 두지 못한다. 자리는 다른 넷과 0.25 이상, 판 끝과 0.6 이상 떨어진 곳이다.
사용: "%LOCALAPPDATA%\\Programs\\KiCad\\10.0\\bin\\python.exe" pcb/returns.py tt_pad tt_sensor   (이미 있는 비아는 건너뜀)
"""
import math
import sys
from pathlib import Path

import pcbnew

VIAS = {
    "tt_pad": [
        (162.5, 159.75),                                      # J3.3 (링 GND) ↔ J1.5·6
        (162.9, 152.5),                                       # J2.4 (센서 GND) ↔ J1.11·12
        (160.9, 167.9), (164.1, 167.9),                       # J1.1, J1.2
        (165.2, 160.7), (165.2, 153.1),                       # J1.6, J1.12
        (157.8, 157.9), (158.1, 152.4), (166.1, 162.1),       # SCL, SDA, LED 층 전환
        (159.6, 150.9), (157.8, 165.0), (157.8, 149.5),       # 커넥터 고정 패드 쪽
        (166.5, 150.0), (166.5, 157.5),
    ],
    "tt_sensor": [
        (-7.8, 153.6), (-3.6, 157.6), (-7.6, 151.4),          # LDO U2.1, 입력 C4.2, 출력 C5.2
        (-2.4, 157.3), (-1.1, 159.3), (2.5, 156.3),           # U1.2, U1.3, C1.2
        (1.1, 164.4), (0.8, 155.4),                           # SCL, SDA 층 전환
        (7.6, 155.0), (7.6, 151.0),                           # C2.2, C3.2
        (2.4, 167.8), (-1.6, 163.9), (-10.0, 162.0), (0.0, 148.5),
    ],
}


def apply(board, name):
    from copper import add_via
    have = [t.GetPosition() for t in board.GetTracks() if t.GetClass() == "PCB_VIA" and t.GetNetname() == "GND"]
    n = 0
    for x, y in VIAS.get(name, ()):
        q = pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))
        if all(math.hypot(q.x - p.x, q.y - p.y) > 1000 for p in have):
            add_via(board, q, board.FindNet("GND")).SetLocked(True)
            n += 1
    return n


if __name__ == "__main__":
    for name in sys.argv[1:]:
        path = Path(__file__).parent / name / f"HebuIIDXPico_{name}.kicad_pcb"
        board = pcbnew.LoadBoard(str(path))
        n = apply(board, name)
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        pcbnew.SaveBoard(str(path), board)
        print(f"{name}: GND 귀환 비아 {n}개 추가")
