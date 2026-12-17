"""체결 부품 (나사·너트·인서트·자석·발) 형상. 치수는 ISO 규격 대표값 (단위 mm).

screw(): z_face = 머리가 닿는 면(접시머리는 표면과 같은 높이),
         dirn = +1 아래에서 위로 박음 / -1 위에서 아래로 박음, L = 호칭 길이
         (접시머리는 머리 포함, 그 밖은 머리 밑 길이)
"""
from __future__ import annotations

import math

from build123d import Align, Compound, Cone, Cylinder, Pos, RegularPolygon, extrude

MIN = (Align.CENTER, Align.CENTER, Align.MIN)

# (머리 지름 dk, 머리 높이 k)
HEAD = {
    ("csk", 3.0): (6.0, 1.7),        # ISO 10642 / DIN 965 접시머리
    ("button", 3.0): (5.7, 1.65),    # ISO 7380 버튼 머리
    ("cheese", 2.5): (4.5, 1.6),     # ISO 1207 둥근 납작머리
    ("pan", 2.0): (3.8, 1.3),        # ISO 7045 냄비머리 (태핑)
    ("thumb", 3.0): (12.0, 2.5),     # DIN 653 낮은 널링 손나사
    ("socket", 3.0): (5.5, 3.0),     # ISO 4762 렌치볼트
}
# (맞변 거리 s, 높이 m)
NUT = {3.0: (5.5, 2.4), 2.5: (5.0, 2.0), 2.0: (4.0, 1.6)}


def screw(x, y, z_face, d, L, head, dirn):
    dk, k = HEAD[(head, d)]
    if dirn > 0:
        shank = Pos(x, y, z_face) * Cylinder(d / 2, L, align=MIN)
        if head == "csk":
            h = Pos(x, y, z_face) * Cone(dk / 2, d / 2, k, align=MIN)
        else:
            h = Pos(x, y, z_face - k) * Cylinder(dk / 2, k, align=MIN)
    else:
        shank = Pos(x, y, z_face - L) * Cylinder(d / 2, L, align=MIN)
        if head == "csk":
            h = Pos(x, y, z_face - k) * Cone(d / 2, dk / 2, k, align=MIN)
        else:
            h = Pos(x, y, z_face) * Cylinder(dk / 2, k, align=MIN)
    return shank.fuse(h)


M3_LENGTHS = (6, 8, 10, 12, 14, 16, 18, 20, 22, 25, 30, 35, 40)


def pick_length(required, lengths=M3_LENGTHS):
    """필요한 길이 이상인 가장 짧은 표준 길이."""
    for L in lengths:
        if L >= required - 1e-6:
            return L
    raise ValueError(f"표준 길이 없음: {required:.1f}")


def nut(x, y, z0, d):
    s, m = NUT[d]
    body = Pos(x, y, z0) * extrude(RegularPolygon(s / math.sqrt(3), 6), m)
    return body - (Pos(x, y, z0 - 1) * Cylinder(d / 2, m + 2, align=MIN))


def insert(x, y, z0, L=5.0, od=4.2, idia=2.6):
    """M3 압입(접착) 황동 인서트."""
    return (Pos(x, y, z0) * Cylinder(od / 2, L, align=MIN)) - (Pos(x, y, z0 - 1) * Cylinder(idia / 2, L + 2, align=MIN))


def disc_magnet(x, y, z0, dia, t):
    return Pos(x, y, z0) * Cylinder(dia / 2, t, align=MIN)


def group(shapes):
    return Compound(list(shapes))


STEEL = (0.74, 0.75, 0.78)
NUTC = (0.58, 0.59, 0.62)
BRASS = (0.86, 0.70, 0.30)
MAGNET = (0.40, 0.40, 0.46)
RUBBER = (0.10, 0.10, 0.11)
WIRE = (0.30, 0.30, 0.33)
