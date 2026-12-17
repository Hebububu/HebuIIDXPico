"""HebuIIDXPico 하우징 모델 (HARDWARES.md §3, §4 기준, build123d).

턴테이블 유닛 + 키 유닛, 반턱 겹침 이음, 밑판/PCB/상부 케이스/스킨/아크릴 상판 층 구조.
치수는 cad/params.py (대부분 '예시' 값).

실행:
  uv run python cad/housing.py              # 1P 결합 상태, 내보내기 + 뷰어 표시
  uv run python cad/housing.py --2p         # 2P 배치 (턴테이블 유닛 180° 회전, 오른쪽)
  uv run python cad/housing.py --explode    # 층별 분해도
  uv run python cad/housing.py --no-export  # 파일 내보내기 생략

출력: out/housing/*.step (부품별 + 조립), *.stl (8001 레진 출력 부품), *.dxf (아크릴 상판 레이저 컷)
"""
from __future__ import annotations

import argparse
import math
import socket
from pathlib import Path

from build123d import (
    Box, Cylinder, Compound, Color, Location, Plane, Pos, Rot, RectangleRounded,
    Circle, Rectangle, Align, Axis, GeomType, Polygon, revolve, loft, SlotOverall, fillet, extrude, export_step, export_stl, ExportDXF, Unit, section,
)

import params as P

OUT = Path(__file__).resolve().parent.parent / "out" / "housing"
MIN = (Align.CENTER, Align.CENTER, Align.MIN)


# ================================================================ 기본 도형
def box(x0, x1, y0, y1, z0, z1):
    return Pos((x0 + x1) / 2, (y0 + y1) / 2, z0) * Box(x1 - x0, y1 - y0, z1 - z0, align=MIN)


def rbox(cx, cy, w, d, r, z0, z1):
    """평면 모서리 R이 있는 직육면체."""
    return Pos(cx, cy, z0) * extrude(RectangleRounded(w, d, r), z1 - z0)


def frustum(cx, cy, w0, d0, r0, z0, w1, d1, r1, z1):
    """z0의 둥근 사각형 → z1의 둥근 사각형으로 이어지는 경사 덩어리 (경사깎음 공구)."""
    return loft([Pos(cx, cy, z0) * RectangleRounded(w0, d0, r0),
                 Pos(cx, cy, z1) * RectangleRounded(w1, d1, r1)])


def footprint(x0, x1, z0, z1, inset=0.0, square_right=False):
    """유닛 평면 윤곽: 네 모서리 R. square_right=True면 오른쪽(+X) 두 모서리는 직각
    (턴테이블 밑판: 턱이 키 유닛 밑으로 들어가는 연결 쪽)."""
    cx = (x0 + x1) / 2
    sk = Pos(cx, P.YC) * Rectangle(x1 - x0 - 2 * inset, P.DEPTH - 2 * inset)
    verts = sk.vertices().filter_by(lambda v: v.X < cx) if square_right else sk.vertices()
    sk = fillet(verts, radius=P.CORNER_R - inset)
    return Pos(0, 0, z0) * extrude(sk, z1 - z0)


def tt_footprint(z0, z1):
    return footprint(P.TT_X0, P.SEAM_X, z0, z1)


def key_footprint(z0, z1):
    return footprint(P.KEY_X0, P.KEY_X1, z0, z1)


def stadium(cx, cy, l, w, z0, z1):
    """스타디움(양 끝 반원) 기둥, 긴 축 = X."""
    return Pos(cx, cy, z0) * extrude(SlotOverall(l, w), z1 - z0)


def pin_hole(cx, cy, z0, z1, free=False, clear=0.02):
    """정렬 핀 구멍: 기준 쪽은 핀에 딱 맞는 스타디움, 자유 쪽은 Y로 PIN_SLOT 더 긴 장공."""
    l, w = P.PIN_L + clear, P.PIN_W + clear
    if not free:
        return stadium(cx, cy, l, w, z0, z1)
    return rbox(cx, cy, l, w + P.PIN_SLOT, w / 2, z0, z1)


def nut_pocket_from_below(x, y, z_top):
    """M3 육각 너트 포켓 (밑에서 넣음, 밑판을 덮기 전)."""
    return Pos(x, y, P.Z_BASE - 1) * extrude(RectangleRounded(5.8, 5.8, 0.5), z_top - P.Z_BASE + 1)


def cyl(cx, cy, dia, z0, z1):
    return Pos(cx, cy, z0) * Cylinder(dia / 2, z1 - z0, align=MIN)


def tube(cx, cy, od, id_, z0, z1):
    return cyl(cx, cy, od, z0, z1) - cyl(cx, cy, id_, z0 - 1, z1 + 1)


def csk_hole_from_top(x, y, z_top, depth):
    """위에서 박는 M3 접시머리 구멍 (단순화: 카운터보어 근사)."""
    return [cyl(x, y, P.M3_HOLE, z_top - depth - 1, z_top + 1),
            cyl(x, y, P.M3_CSK_D, z_top - P.M3_CSK_H, z_top + 1)]


def csk_hole_from_bottom(x, y, depth):
    return [cyl(x, y, P.M3_HOLE, -1, depth + 1),
            cyl(x, y, P.M3_CSK_D, -1, P.M3_CSK_H)]


def cut(shape, tools):
    tools = [t for t in tools if t is not None]
    return shape.cut(*tools) if tools else shape


def fuse(shape, tools):
    return shape.fuse(*tools) if tools else shape


def corner_points(x0, x1, inset=P.TOP_SCREW_INSET):
    return [(x0 + inset, inset), (x1 - inset, inset),
            (x0 + inset, P.DEPTH - inset), (x1 - inset, P.DEPTH - inset)]


def mirror_joint(points, x_center):
    """§3.2: 반대쪽 립 = 키 유닛 중심 기준 180° 회전 복사."""
    return [(2 * x_center - x, P.DEPTH - y) for x, y in points]


KEY_XC = (P.KEY_X0 + P.KEY_X1) / 2


# ================================================================ 이음부 공통 위치
def joint_features(x):
    """턱/립 중심 x에서 정렬 핀·자석·손나사·포고 위치."""
    yc = P.YC
    return dict(
        pins=[(x, yc - P.PIN_DY), (x, yc + P.PIN_DY)],
        magnets=[(x, yc - P.MAGNET_DY), (x, yc + P.MAGNET_DY)],
        thumbs=[(x, yc - P.THUMB_DY), (x, yc + P.THUMB_DY)],
        pogos=[(x + (r - 0.5) * P.POGO_PITCH, yc + (c - 3.5) * P.POGO_PITCH)
               for r in range(P.POGO_ROWS) for c in range(P.POGO_COLS)],
    )


JOINT_A = joint_features(P.JOINT_X)                  # 키 유닛 왼쪽 끝 (포트 A)
JOINT_B = joint_features(2 * KEY_XC - P.JOINT_X)     # 오른쪽 끝 (포트 B)


# ================================================================ 턴테이블 유닛
def tt_base():
    """(a) 밑판 + 턱(ledge) 25mm. 손나사 카운터보어, 핀·자석 자리, 패드 보드 홈."""
    # 밑판 + 턱 한 장: 바깥쪽 두 모서리만 R, 연결 쪽(턱 끝)은 직각
    b = footprint(P.TT_X0, P.SEAM_X + P.LEDGE, 0, P.Z_BASE, square_right=True)
    j = joint_features(P.JOINT_X)
    tools = []
    for x, y in j["thumbs"]:
        tools += [cyl(x, y, P.THUMB_HOLE, -1, 4), cyl(x, y, P.THUMB_CB_D, -1, P.THUMB_CB_H)]
    for x, y in j["pins"]:
        tools.append(pin_hole(x, y, 0.8, 4))
    for x, y in j["magnets"]:
        tools.append(cyl(x, y, P.MAGNET_D + 0.2, P.Z_BASE - P.MAGNET_T, 4))
    pw, pd, pt = P.PAD_BOARD
    tools.append(box(P.SEAM_X - 12, P.JOINT_X, P.YC - 4, P.YC + 4, P.Z_BASE - pt, 4))   # 패드 보드 케이블 홈
    tools.append(box(P.JOINT_X - pw / 2 - 0.2, P.JOINT_X + pw / 2 + 0.2,
                     P.YC - pd / 2 - 0.2, P.YC + pd / 2 + 0.2, P.Z_BASE - pt, 4))
    # ② 밑판 나사
    for x, y in TT_BASE_SCREWS:
        tools += csk_hole_from_bottom(x, y, P.Z_BASE)
    return cut(b, tools)


TT_BASE_SCREWS = [(-125, 18), (-125, P.DEPTH - 18), (135, 18), (135, P.DEPTH - 18)]


def tt_case():
    """(b) 턴테이블 유닛 상부 케이스: 측벽 + 윗판(3.2) + 보스. 이음선(x=150)까지."""
    x0, x1 = P.TT_X0, P.SEAM_X
    w = x1 - x0
    outer = tt_footprint(P.Z_BASE, P.Z_CASE)
    inner = box(x0 + P.WALL, x1 - P.WALL, P.WALL, P.DEPTH - P.WALL, P.Z_BASE - 1, P.Z_PLATE)
    c = outer - inner
    adds = [cyl(x, y, P.CORNER_BOSS_D, P.Z_BASE, P.Z_CASE) for x, y in corner_points(x0, x1)]
    adds += [cyl(x, y, P.BASE_BOSS_D, P.Z_BASE, P.Z_CASE) for x, y in TT_BASE_SCREWS]
    if P.FILL_INTERIOR:       # 내부 채움 (내구성): 아래 tools로 부품·배선 자리만 비운다
        adds.append(box(x0 + 1, x1 - 1, 1, P.DEPTH - 1, P.Z_BASE, P.Z_PLATE + 0.5))
    else:                     # 가로·세로 리브 (휨 방지, §3.6)
        for y in (P.YC - 80, P.YC + 80):
            adds.append(box(x0 + P.WALL, x1 - P.WALL, y - 1.5, y + 1.5, P.Z_RIB0, P.Z_PLATE))
        for x in (-95.0, 95.0):
            adds.append(box(x - 1.5, x + 1.5, P.WALL, P.DEPTH - P.WALL, P.Z_RIB0, P.Z_PLATE))
    c = fuse(c, adds)
    tools = [cyl(0, P.YC, P.HUB_OD + 0.4, 0, P.Z_CASE + 1)]          # 베어링 하우징 통과
    if P.FILL_INTERIOR:
        hub_r = (P.HUB_OD + 20) / 2 + 1.0
        tools.append(cyl(0, P.YC, 2 * hub_r, P.Z_BASE - 1, P.Z_BASE + 3.5))       # 하우징 플랜지 자리
        # 배선 통로: 허브 → 이음선(턱 위 패드 보드), 끝 벽 밑을 지나 턱의 케이블 홈으로
        tools.append(box(hub_r - 4, x1 + 1, P.YC - P.CABLE_W / 2, P.YC + P.CABLE_W / 2,
                         P.Z_BASE - 1, P.Z_BASE + P.CABLE_H))
        tools.append(cyl(119.0, P.YC, 6.0, P.Z_BASE - 1, P.Z_CASE + 1))           # 받침 LED 홈으로 가는 선
    for x, y in corner_points(x0, x1):                                  # ① 상판 나사 + 너트 포켓
        tools.append(cyl(x, y, P.M3_HOLE, P.Z_BASE, P.Z_CASE + 1))
        tools.append(nut_pocket_from_below(x, y, P.Z_CASE - 6.4))
    for x, y in TT_BASE_SCREWS:                                         # ② 보스 너트
        tools.append(cyl(x, y, P.M3_HOLE, P.Z_BASE - 1, P.Z_CASE - 3))
    return cut(c, tools)


def shelf_profile():
    """받침 단면 (r, z): 원작 Jumbo 베이스 단면을 Ø260 바닥·우리 높이에 맞춤."""
    rd = P.DISC_D / 2
    r_wall = rd + P.DISC_GAP_R                      # 안쪽 벽 111
    r_floor_in = r_wall - P.RECESS_FLOOR_W          # 107
    r_hole = r_floor_in - P.RECESS_CHAMFER          # 106
    z_floor = P.Z_DISC - P.DISC_T - P.RECESS_FLOOR_GAP
    r_out = P.RING_OD / 2                           # 130
    z_slope0 = P.Z_TOP + P.SHELF_FOOT_H             # 경사 시작 20.1
    r_top = r_out - (P.Z_RING - z_slope0) / math.tan(math.radians(P.SHELF_SLOPE_DEG))
    assert r_top > r_wall + 0.5, f"받침 윗면 폭 부족: r_top {r_top:.1f} ≤ 안쪽 벽 {r_wall:.1f}"
    return [
        (r_hole, P.Z_CASE),
        (r_out, P.Z_CASE),
        (r_out, z_slope0),                          # 수직 → 45° 경사 시작
        (r_top, P.Z_RING),                          # 경사 끝 = 윗면 바깥
        (r_wall, P.Z_RING),                         # 윗면 테두리
        (r_wall, z_floor),                          # 원반 자리 안쪽 벽
        (r_floor_in, z_floor),                      # 안 바닥
        (r_hole, z_floor - P.RECESS_CHAMFER),       # 모따기
    ]


def tt_ring():
    """원반 둘레 받침 선반 (8001 투명, (b) 윗면에 고정). 밑면에 LED 홈."""
    face = Plane.XZ * Polygon(*shelf_profile(), align=None)
    shelf = Pos(0, P.YC, 0) * revolve(face, Axis.Z)
    led_groove = tube(0, P.YC, 2 * 124.0, 2 * 114.0, P.Z_CASE - 1, P.Z_CASE + 6.0)
    return shelf - led_groove


def tt_led_ring():
    """받침 밑면 홈 안의 LED 링 (투명 받침 전체로 빛이 번짐)."""
    return tube(0, P.YC, 2 * 121.0, 2 * 117.0, P.Z_CASE, P.Z_CASE + 1.6)


# ---- 회전부 (원작 Jumbo 2B). 원작 좌표 z는 원반 밑면 = 10 → 우리 좌표로 옮겨 쓴다
def zr(z_orig):
    return P.Z_DISC - P.DISC_T + (z_orig - 10.0)


def at45(r):
    return [(r * c, P.YC + r * s) for c, s in ((0.7071, 0.7071), (-0.7071, 0.7071),
                                                (-0.7071, -0.7071), (0.7071, -0.7071))]


def revolve_profile(pts):
    face = Plane.XZ * Polygon(*pts, align=None)
    return Pos(0, P.YC, 0) * revolve(face, Axis.Z)


def tt_bearing_seat():
    """베어링 시트 (원작 Turntable 2B - Bearing Seat.stl): 6705 ×2 바깥 링을 잡고 받침 기둥에 M3 ×4."""
    b = revolve_profile([
        (16.05, zr(0.2)), (18.05, zr(0.2)), (18.05, zr(4.0)), (24.05, zr(4.0)), (24.05, zr(9.4)),
        (15.35, zr(9.4)), (14.55, zr(8.6)), (14.55, zr(8.0)), (16.05, zr(8.0))])
    tools = []
    for x, y in at45(P.SEAT_SCREW_R):
        tools += [cyl(x, y, 3.2, zr(4.0) - 1, zr(9.4) + 1), cyl(x, y, 6.0, zr(7.2), zr(9.4) + 1)]
    return cut(b, tools)


def tt_bearings():
    return [tube(0, P.YC, P.BEARING_OD, P.BEARING_ID, zr(0) + i * P.BEARING_W, zr(0) + (i + 1) * P.BEARING_W)
            for i in range(2)]


def tt_disc_seat():
    """원반 시트 (원작 Turntable 2B - Disc Seat.stl): Ø30 플랜지 + Ø24.8 축, 위 베어링 안쪽 링에 얹힘."""
    d = revolve_profile([
        (0, zr(6.0)), (12.4, zr(6.0)), (12.4, zr(8.0)), (13.4, zr(8.0)), (15.0, zr(9.6)),
        (15.0, zr(10.0)), (0, zr(10.0))])
    tools = [cyl(0, P.YC, 2.7, zr(6.0) - 1, zr(10.0) + 1)]                       # M2.5 (시트·베어링 조임)
    tools += [cyl(x, y, 3.2, zr(6.0) - 1, zr(10.0) + 1) for x, y in at45(P.DISC_SCREW_R)]   # 원반 M3
    return cut(d, tools)


def tt_magnet_seat():
    """자석 시트 (원작 Turntable 2B - Magnet Seat.stl): 아래 베어링 안쪽 링을 밑에서 잡고 자석을 품음."""
    m = revolve_profile([
        (0, zr(0.0)), (11.0, zr(0.0)), (12.0, zr(-1.0)), (13.4, zr(-1.0)), (13.4, zr(-0.3)),
        (12.9, zr(0.2)), (12.4, zr(0.2)), (12.4, zr(6.0)), (0, zr(6.0))])
    tools = [cyl(0, P.YC, 5.6, zr(0.0) - 1, zr(2.4)),                                # 자석 5×2
             cyl(0, P.YC, 4.6, zr(2.4) - 0.01, zr(4.2)),                             # M2.5 너트
             cyl(0, P.YC, 2.7, zr(4.2) - 0.01, zr(6.0) + 1)]
    for x, y in at45(P.DISC_SCREW_R):                                                # 원반 M3 + 너트
        tools += [cyl(x, y, 3.6, zr(0.0) - 1, zr(6.0) + 1),
                  Pos(x, y, zr(0.0) - 1) * extrude(RectangleRounded(5.6, 5.6, 0.5), 6.13)]
    return cut(m, tools)


def tt_magnet():
    return cyl(0, P.YC, 5.0, zr(0.4), zr(2.4))


def tt_hub():
    """받침 기둥 (우리 추가): 밑판에서 베어링 시트까지. 시트 돌기 자리, 센서 보드 선반, 배선 구멍."""
    z_top = zr(4.0)                    # 베어링 시트 플랜지 밑면
    z_spig = zr(0.2)                   # 시트 돌기 밑면 = 선반
    z_board = zr(-1.0) - 0.6 - P.SENSOR_BOARD[2]   # 자석 시트 밑 0.6 아래에 보드 윗면
    h = fuse(cyl(0, P.YC, P.HUB_OD, P.Z_BASE, z_top), [cyl(0, P.YC, P.HUB_OD + 20, P.Z_BASE, P.Z_BASE + 3)])
    tools = [cyl(0, P.YC, 36.4, z_spig, z_top + 1),          # 시트 돌기 Ø36.1
             cyl(0, P.YC, 34.0, z_board, z_spig + 0.01),     # 센서 보드 23×23 (대각 32.5)
             cyl(0, P.YC, 28.0, P.Z_BASE - 1, z_board + 0.01),   # 보드 모서리가 걸리는 선반 아래 배선 공간
             box(0, P.HUB_OD, P.YC - P.CABLE_W / 2, P.YC + P.CABLE_W / 2, P.Z_BASE - 1, P.Z_BASE + P.CABLE_H)]
    tools += [cyl(x, y, 4.0, z_top - 6, z_top + 1) for x, y in at45(P.SEAT_SCREW_R)]   # M3 압입 인서트
    for x, y in at45((P.HUB_OD + 12) / 2):                                              # 밑판 고정 M3
        tools.append(cyl(x, y, 3.4, P.Z_BASE - 1, P.Z_BASE + 4))
    return cut(h, tools)


def tt_disc():
    """Ø220 원반 (3mm 검정 아크릴). 바깥 모서리 위·아래 C0.8, M3 ×4 (원작 Jumbo 원반과 같은 배치)."""
    d = cyl(0, P.YC, P.DISC_D, P.Z_DISC - P.DISC_T, P.Z_DISC)
    d = d.chamfer(P.DISC_EDGE_C, None, d.edges().filter_by(GeomType.CIRCLE))
    return cut(d, [cyl(x, y, 3.2, P.Z_DISC - P.DISC_T - 1, P.Z_DISC + 1) for x, y in at45(P.DISC_SCREW_R)])


def tt_sensor_board():
    w, d, t = P.SENSOR_BOARD
    z1 = zr(-1.0) - 0.6
    return box(-w / 2, w / 2, P.YC - d / 2, P.YC + d / 2, z1 - t, z1)


def tt_pad_board():
    pw, pd, pt = P.PAD_BOARD
    return box(P.JOINT_X - pw / 2, P.JOINT_X + pw / 2, P.YC - pd / 2, P.YC + pd / 2,
               P.Z_BASE - pt, P.Z_BASE)


def tt_pins():
    return [stadium(x, y, P.PIN_L, P.PIN_W, 1.0, P.Z_PCB1 + 2.5) for x, y in JOINT_A["pins"]]


def tt_magnets():
    return [cyl(x, y, P.MAGNET_D, P.Z_BASE - P.MAGNET_T, P.Z_BASE) for x, y in JOINT_A["magnets"]]


# ================================================================ 키 유닛
KEY_BASE_SCREWS = [(172.0, 40.0), (172.0, P.YC), (172.0, P.DEPTH - 40),
                   (374.0, 40.0), (374.0, P.YC), (374.0, P.DEPTH - 40)]
KEY_PCB_SCREWS = [(P.PANEL_X0 + px, P.MAIN_KEYS[0][1]) for px in P.BLACK_PX] + \
                 [(P.PANEL_X0 + px, P.AUX_KEYS[0][1]) for px in P.BLACK_PX]


def key_base():
    """(a) 키 유닛 밑판: 양 끝 립 아래 25mm는 비운다 (턱이 들어올 자리)."""
    x0, x1 = P.KEY_X0 + P.LEDGE, P.KEY_X1 - P.LEDGE
    b = box(x0, x1, 0, P.DEPTH, 0, P.Z_BASE)
    tools = []
    for x, y in KEY_BASE_SCREWS:
        tools += csk_hole_from_bottom(x, y, P.Z_BASE)
    for x in (236.0, 246.0):                       # 탭트 스위치(GPIO 0/1) 누름 구멍
        tools.append(cyl(x, 268.0, 4.0, -1, 4))
    return cut(b, tools)


def key_end_filler(at_right=True):
    """쓰지 않는 쪽 립 밑을 채우는 받침 (HARDWARES.md 미정 사항, 제안)."""
    j = JOINT_B if at_right else JOINT_A
    x0 = P.KEY_X1 - P.LEDGE if at_right else P.KEY_X0
    f = key_footprint(0, P.Z_BASE) & box(x0 + 0.2, x0 + P.LEDGE - 0.2, -1, P.DEPTH + 1, -1, 4)
    tools = []
    for x, y in j["thumbs"]:
        tools += [cyl(x, y, P.THUMB_HOLE, -1, 4), cyl(x, y, P.THUMB_CB_D, -1, P.THUMB_CB_H)]
    for x, y in j["pins"]:
        tools.append(pin_hole(x, y, 0.8, 4))
    return cut(f, tools)


def bezel(x, y, w, d):
    """베젤 외곽 (상판 위 3.5): 바깥 45° 경사가 테두리 폭 대부분을 차지 (산와 OBSA-45UK)."""
    cw, ch = P.BEZEL_OUT_CH
    z1 = P.Z_BEZEL - ch
    foot = rbox(x, y, w, d, P.BEZEL_R, P.Z_CASE, z1)
    slope = frustum(x, y, w, d, P.BEZEL_R, z1, w - 2 * cw, d - 2 * cw, 0.5, P.Z_BEZEL)
    return foot.fuse(slope)


def bezel_chamfer_tool(x, y, ww, wd):
    """베젤 안쪽 윗모서리 경사깎음 (산와 OBSA-45UK처럼 창 쪽으로 기울어진 면)."""
    cw, ch = P.BEZEL_IN_CH
    return frustum(x, y, ww, wd, P.WELL_R, P.Z_BEZEL - ch,
                   ww + 2 * cw, wd + 2 * cw, P.WELL_R + cw, P.Z_BEZEL + 0.01)


def key_case():
    """(b) 키 유닛 상부 케이스 = 스위치 플레이트 + 측벽 + 베젤 일체 (8001)."""
    x0, x1 = P.KEY_X0, P.KEY_X1
    outer = key_footprint(P.Z_BASE, P.Z_CASE)
    inner = box(x0 + P.WALL, x1 - P.WALL, P.WALL, P.DEPTH - P.WALL, P.Z_BASE - 1, P.Z_LEDGE0)
    c = outer - inner

    adds = []
    # 키 우물 둘레 리브 (4mm, PCB 위 0.5까지)
    for x, y in P.MAIN_KEYS:
        adds.append(rbox(x, y, *P.BEZEL, P.BEZEL_R, P.Z_RIB0, P.Z_LEDGE0)
                    - rbox(x, y, *P.WELL, P.WELL_R, P.Z_RIB0 - 1, P.Z_LEDGE0 + 1))
    for x, y in P.AUX_KEYS:
        adds.append(rbox(x, y, P.AUX_BEZEL, P.AUX_BEZEL, P.BEZEL_R, P.Z_RIB0, P.Z_LEDGE0)
                    - rbox(x, y, P.AUX_WELL, P.AUX_WELL, P.WELL_R, P.Z_RIB0 - 1, P.Z_LEDGE0 + 1))
    # 베젤 (상판 위 3.5): (b)와 일체, 스킨·상판 구멍을 통과
    for x, y in P.MAIN_KEYS:
        adds.append(bezel(x, y, *P.BEZEL))
    for x, y in P.AUX_KEYS:
        adds.append(bezel(x, y, P.AUX_BEZEL, P.AUX_BEZEL))
    if P.FILL_INTERIOR:       # 내부 채움: PCB 위 0.5 ~ 플레이트 밑 (PCB 윗면 부품은 스위치·LED·Pico·USB-C만)
        adds.append(box(x0 + 1, x1 - 1, 1, P.DEPTH - 1, P.Z_RIB0, P.Z_LEDGE0 + 0.5))
    # 보스: ① 상판 나사(모서리), ② 밑판 나사, ③ PCB 나사, 이음부 손나사·정렬 핀·자석
    adds += [cyl(x, y, P.CORNER_BOSS_D, P.Z_BASE, P.Z_CASE) for x, y in corner_points(x0, x1)]
    adds += [cyl(x, y, P.BASE_BOSS_D, P.Z_BASE, P.Z_LEDGE0) for x, y in KEY_BASE_SCREWS]
    adds += [cyl(x, y, P.PCB_BOSS_D, P.Z_PCB1, P.Z_LEDGE0) for x, y in KEY_PCB_SCREWS]
    for j in (JOINT_A, JOINT_B):
        adds += [cyl(x, y, 10.0, P.Z_BASE, P.Z_LEDGE0) for x, y in j["thumbs"]]
        adds += [stadium(x, y, P.PIN_L + 5, P.PIN_W + 5, P.Z_BASE, P.Z_LEDGE0) for x, y in j["pins"]]
        adds += [cyl(x, y, P.MAGNET_D + 3, P.Z_BASE, P.Z_PCB0) for x, y in j["magnets"]]
    c = fuse(c, adds)

    tools = []
    if P.FILL_INTERIOR:       # 키 밑 스위치·스태빌 자리 (리브 안쪽과 같은 크기)
        tools += [rbox(x, y, *P.WELL, P.WELL_R, P.Z_RIB0 - 1, P.Z_LEDGE0) for x, y in P.MAIN_KEYS]
        tools += [rbox(x, y, P.AUX_WELL, P.AUX_WELL, P.WELL_R, P.Z_RIB0 - 1, P.Z_LEDGE0)
                  for x, y in P.AUX_KEYS]
        uw, ud, uh = P.USB_C   # USB-C 몸체 자리
        tools.append(box(P.USB_X - uw / 2 - 0.5, P.USB_X + uw / 2 + 0.5, P.DEPTH - P.WALL - ud,
                         P.DEPTH, P.Z_PCB1 - 0.5, P.Z_PCB1 + uh + 0.5))
    for x, y in P.MAIN_KEYS:
        tools.append(rbox(x, y, *P.WELL, P.WELL_R, P.Z_PLATE, P.Z_BEZEL + 1))     # 키캡 우물
        tools.append(bezel_chamfer_tool(x, y, *P.WELL))
        tools.append(box(x - P.SW_HOLE / 2, x + P.SW_HOLE / 2,
                         y - P.SW_HOLE / 2, y + P.SW_HOLE / 2, P.Z_LEDGE0 - 1, P.Z_PLATE + 1))
        for s in (-1, 1):                                                       # 2U 스태빌라이저
            sw, sd = P.STAB_CUT
            yy = y + s * P.STAB_DY
            tools.append(box(x - sw / 2, x + sw / 2, yy - sd / 2, yy + sd / 2,
                             P.Z_LEDGE0 - 1, P.Z_PLATE + 1))
    for x, y in P.AUX_KEYS:
        tools.append(rbox(x, y, P.AUX_WELL, P.AUX_WELL, P.WELL_R, P.Z_PLATE, P.Z_BEZEL + 1))
        tools.append(bezel_chamfer_tool(x, y, P.AUX_WELL, P.AUX_WELL))
        tools.append(box(x - P.SW_HOLE / 2, x + P.SW_HOLE / 2,
                         y - P.SW_HOLE / 2, y + P.SW_HOLE / 2, P.Z_LEDGE0 - 1, P.Z_PLATE + 1))
    for x, y in corner_points(x0, x1):
        tools.append(cyl(x, y, P.M3_HOLE, P.Z_BASE - 1, P.Z_CASE + 1))
        tools.append(nut_pocket_from_below(x, y, P.Z_CASE - 6.4))
    for x, y in KEY_BASE_SCREWS:
        tools.append(cyl(x, y, P.M3_HOLE, P.Z_BASE - 1, P.Z_LEDGE0 - 1))
    for x, y in KEY_PCB_SCREWS:
        tools.append(cyl(x, y, 1.8, P.Z_PCB1 - 1, P.Z_LEDGE0 - 1))
    for j, slot_side in ((JOINT_A, +1), (JOINT_B, -1)):
        for x, y in j["thumbs"]:                    # 손나사 → 보스 안 육각 너트
            tools.append(cyl(x, y, P.THUMB_HOLE, P.Z_BASE - 1, P.Z_LEDGE0 - 1.5))
            tools.append(Pos(x, y, P.Z_PCB1 + 0.5) * extrude(RectangleRounded(5.8, 5.8, 0.5), 2.6))
        for x, y in j["pins"]:                      # 한쪽 스타디움 딱 맞음, 한쪽 Y 장공 (과구속 방지)
            free = (y - P.YC) * slot_side > 0
            tools.append(pin_hole(x, y, P.Z_BASE - 1, P.Z_PCB1 + 3.0, free=free))
        for x, y in j["magnets"]:
            tools.append(cyl(x, y, P.MAGNET_D + 0.2, P.Z_BASE - 1, P.Z_BASE + P.MAGNET_T))
    # USB-C (뒤쪽 벽), Pico 위 포켓
    ux, (uw, _, uh) = P.USB_X, P.USB_C
    tools.append(rbox(ux, P.DEPTH - P.WALL / 2, uw + 0.8, P.WALL + 2, 1.2,
                      P.Z_PCB1 - 0.4, P.Z_PCB1 + uh + 0.6))
    px, py = P.PICO_XY
    tools.append(box(px - P.PICO[0] / 2 - 1, px + P.PICO[0] / 2 + 1,
                     py - P.PICO[1] / 2 - 1, py + P.PICO[1] / 2 + 1, P.Z_BASE, P.Z_PLATE))
    return cut(c, tools)


def key_pcb():
    x0, x1 = P.KEY_X0 + P.WALL + 0.5, P.KEY_X1 - P.WALL - 0.5
    pcb = box(x0, x1, P.WALL + 0.5, P.DEPTH - P.WALL - 0.5, P.Z_PCB0, P.Z_PCB1)
    tools = []
    for x, y in KEY_BASE_SCREWS:
        tools.append(cyl(x, y, P.BASE_BOSS_D + 0.6, P.Z_PCB0 - 1, P.Z_PCB1 + 1))
    for x, y in KEY_PCB_SCREWS:
        tools.append(cyl(x, y, 2.2, P.Z_PCB0 - 1, P.Z_PCB1 + 1))
    for x, y in corner_points(P.KEY_X0, P.KEY_X1):      # ① 상판 나사 보스가 지나가는 자리
        tools.append(cyl(x, y, P.CORNER_BOSS_D + 0.6, P.Z_PCB0 - 1, P.Z_PCB1 + 1))
    for j in (JOINT_A, JOINT_B):
        for x, y in j["thumbs"]:
            tools.append(cyl(x, y, 10.6, P.Z_PCB0 - 1, P.Z_PCB1 + 1))
        for x, y in j["pins"]:
            tools.append(stadium(x, y, P.PIN_L + 5.6, P.PIN_W + 5.6, P.Z_PCB0 - 1, P.Z_PCB1 + 1))
        for x, y in j["magnets"]:
            tools.append(cyl(x, y, P.MAGNET_D + 3.6, P.Z_PCB0 - 1, P.Z_PCB1 + 1))
    for x, y in P.MAIN_KEYS:                     # MX 핫스왑 기본 구멍 + 스태빌 구멍
        tools.append(cyl(x, y, 4.0, P.Z_PCB0 - 1, P.Z_PCB1 + 1))
        for s in (-1, 1):
            tools.append(cyl(x, y + s * P.STAB_DY, 4.0, P.Z_PCB0 - 1, P.Z_PCB1 + 1))
    for x, y in P.AUX_KEYS:
        tools.append(cyl(x, y, 4.0, P.Z_PCB0 - 1, P.Z_PCB1 + 1))
    return cut(pcb, tools)


def key_electronics():
    parts = []
    px, py = P.PICO_XY
    parts.append(("Pico", box(px - P.PICO[0] / 2, px + P.PICO[0] / 2, py - P.PICO[1] / 2,
                               py + P.PICO[1] / 2, P.Z_PCB1, P.Z_PCB1 + P.PICO[2] + 1.0)))
    uw, ud, uh = P.USB_C
    parts.append(("USB-C", box(P.USB_X - uw / 2, P.USB_X + uw / 2, P.DEPTH - P.WALL - ud + 0.5,
                                P.DEPTH - P.WALL + 0.5, P.Z_PCB1, P.Z_PCB1 + uh)))
    sockets = []
    for x, y in P.MAIN_KEYS + P.AUX_KEYS:        # 핫스왑 소켓 (PCB 밑면)
        sockets.append(box(x - 5.5, x + 5.5, y - 6.5, y - 0.5, P.Z_PCB0 - 1.8, P.Z_PCB0))
    parts.append(("핫스왑 소켓", Compound(sockets)))
    pogos = []
    for j in (JOINT_A, JOINT_B):
        for x, y in j["pogos"]:
            pogos.append(cyl(x, y, 1.6, P.Z_BASE, P.Z_PCB0))
    parts.append(("포고 2x8 ×2", Compound(pogos)))
    return parts


def mx_switch(x, y):
    bottom = box(x - 6.9, x + 6.9, y - 6.9, y + 6.9, P.Z_PCB1, P.Z_LEDGE0)
    top = (rbox(x, y, 15.6, 15.6, 1.0, P.Z_PLATE, P.Z_PLATE + 6.6)
           .fuse(box(x - 7.0, x + 7.0, y - 7.0, y + 7.0, P.Z_LEDGE0, P.Z_PLATE)))
    stem = box(x - 2.0, x + 2.0, y - 2.0, y + 2.0, P.Z_PLATE + 6.6, P.Z_CAP - 1.3)
    return bottom.fuse(top, stem)


def stab_housings(x, y):
    return [box(x - 3.2, x + 3.2, y + s * P.STAB_DY - 2.8, y + s * P.STAB_DY + 2.8,
                P.Z_PCB1, P.Z_PLATE + 2.0) for s in (-1, 1)]


def keycap(x, y, w, d):
    """키캡: 윗면 테두리 경사깎음 (산와 OBSA-45UK 투명 플런저처럼)."""
    cw, ch = P.CAP_TOP_CH
    body = rbox(x, y, w, d, P.CAP_R, P.Z_CAP0, P.Z_CAP - ch)
    top = frustum(x, y, w, d, P.CAP_R, P.Z_CAP - ch,
                  w - 2 * cw, d - 2 * cw, max(P.CAP_R - cw, 0.3), P.Z_CAP)
    hollow = rbox(x, y, w - 3.0, d - 3.0, 0.5, P.Z_CAP0 - 1, P.Z_CAP - 1.3)
    return body.fuse(top) - hollow


def top_plate(x0, x1, holes):
    """(c) 투명 아크릴 3mm 상판 (레이저 컷), 모서리 ① M3 접시나사 4개."""
    t = footprint(x0, x1, P.Z_SKIN, P.Z_TOP)
    # 윗면 바깥 테두리 45° 모따기 (구멍을 뚫기 전이라 윗면 모서리 = 바깥 테두리뿐)
    t = t.chamfer(P.TOP_EDGE_CH, None, t.faces().sort_by(Axis.Z).last.edges())
    tools = list(holes)
    for x, y in corner_points(x0, x1):
        tools += csk_hole_from_top(x, y, P.Z_TOP, P.TOP_T)
    return cut(t, tools)


def skin(x0, x1, holes):
    s = footprint(x0, x1, P.Z_CASE, P.Z_SKIN, inset=0.5)
    tools = list(holes)
    tools += [cyl(x, y, P.M3_HOLE + 0.6, P.Z_CASE - 1, P.Z_SKIN + 1) for x, y in corner_points(x0, x1)]
    return cut(s, tools)


def key_top_holes(z0, z1):
    h = [rbox(x, y, *P.TOP_HOLE, P.TOP_HOLE_R, z0, z1) for x, y in P.MAIN_KEYS]
    h += [rbox(x, y, P.AUX_TOP_HOLE, P.AUX_TOP_HOLE, P.TOP_HOLE_R, z0, z1) for x, y in P.AUX_KEYS]
    return h


def tt_top_holes(z0, z1):
    return [cyl(0, P.YC, P.TT_TOP_HOLE, z0, z1)]


# ================================================================ 조립
# (이름, 형상, 색 RGB, 투명도, 레진 출력 여부, 층)
CLEAR = (0.80, 0.90, 0.95)
RESIN = (0.70, 0.85, 0.92)


def build_turntable_unit():
    z0, z1 = P.Z_CASE - 1, P.Z_TOP + 1
    return [
        ("(a) 밑판 + 턱", tt_base(), RESIN, 0.55, "stl:tt_base", 0),
        ("(b) 상부 케이스", tt_case(), RESIN, 0.55, "stl:tt_case", 2),
        ("받침 선반 Ø260", tt_ring(), RESIN, 0.6, "stl:tt_ring", 4),
        ("LED 링", tt_led_ring(), (1.0, 0.35, 0.8), 1.0, None, 4),
        ("받침 기둥", tt_hub(), RESIN, 0.6, "stl:tt_hub", 1),
        ("베어링 시트 (원작 2B)", tt_bearing_seat(), RESIN, 0.6, "stl:tt_bearing_seat", 2),
        ("6705-2RS 25×32×4 ×2", Compound(tt_bearings()), (0.6, 0.6, 0.65), 1.0, None, 3),
        ("자석 시트 (원작 2B)", tt_magnet_seat(), RESIN, 0.6, "stl:tt_magnet_seat", 3),
        ("자석 5×2", tt_magnet(), (0.4, 0.4, 0.45), 1.0, None, 3),
        ("원반 시트 (원작 2B)", tt_disc_seat(), RESIN, 0.6, "stl:tt_disc_seat", 5),
        ("원반 Ø220 (검정 아크릴)", tt_disc(), (0.08, 0.08, 0.1), 1.0, "dxf:tt_disc", 6),
        ("센서 보드 AS5600", tt_sensor_board(), (0.1, 0.45, 0.2), 1.0, None, 1),
        ("패드 보드 2x8", tt_pad_board(), (0.85, 0.65, 0.15), 1.0, None, 0),
        ("정렬 핀 스타디움 4×10 ×2", Compound(tt_pins()), (0.75, 0.75, 0.8), 1.0, None, 0),
        ("자석 ×2", Compound(tt_magnets()), (0.4, 0.4, 0.45), 1.0, None, 0),
        ("스킨 (턴테이블)", skin(P.TT_X0, P.SEAM_X, tt_top_holes(z0, z1)), (0.95, 0.5, 0.15), 0.35, None, 3),
        ("(c) 아크릴 상판", top_plate(P.TT_X0, P.SEAM_X, tt_top_holes(z0, z1)), CLEAR, 0.25, "dxf:tt_top_acrylic", 4),
    ]


def build_key_unit(filler_right=True):
    z0, z1 = P.Z_CASE - 1, P.Z_TOP + 1
    switches = [mx_switch(x, y) for x, y in P.MAIN_KEYS + P.AUX_KEYS]
    stabs = [s for x, y in P.MAIN_KEYS for s in stab_housings(x, y)]
    caps = [keycap(x, y, *P.CAP) for x, y in P.MAIN_KEYS]
    aux_caps = [keycap(x, y, P.AUX_CAP, P.AUX_CAP) for x, y in P.AUX_KEYS]
    parts = [
        ("(a) 밑판", key_base(), RESIN, 0.55, "stl:key_base", 0),
        ("빈 끝 받침 (제안)", key_end_filler(filler_right), (0.95, 0.75, 0.3), 0.7, "stl:key_end_filler", 0),
        ("메인 PCB 1.6", key_pcb(), (0.1, 0.45, 0.2), 0.9, None, 1),
    ]
    parts += [(n, s, (0.35, 0.35, 0.4), 1.0, None, 1) for n, s in key_electronics()]
    parts += [
        ("MX 스위치 ×11", Compound(switches), (0.25, 0.25, 0.3), 1.0, None, 2),
        ("2U 스태빌 ×7", Compound(stabs), (0.2, 0.2, 0.2), 1.0, None, 2),
        ("(b) 상부 케이스 + 베젤", key_case(), RESIN, 0.55, "stl:key_case", 2),
        ("스킨 (키)", skin(P.KEY_X0, P.KEY_X1, key_top_holes(z0, z1)), (0.95, 0.5, 0.15), 0.35, None, 3),
        ("(c) 아크릴 상판", top_plate(P.KEY_X0, P.KEY_X1, key_top_holes(z0, z1)), CLEAR, 0.25, "dxf:key_top_acrylic", 4),
        ("키캡 ×7 (8001)", Compound(caps), (0.97, 0.97, 0.97), 0.9, "stl:keycaps_main", 5),
        ("보조 키캡 ×4", Compound(aux_caps), (0.9, 0.3, 0.3), 0.9, "stl:keycaps_aux", 5),
    ]
    return parts


EXPLODE_STEP = 25.0


def place(parts, loc: Location, explode: bool):
    out = []
    for name, shape, rgb, alpha, kind, layer in parts:
        s = shape
        if explode:
            s = Pos(0, 0, layer * EXPLODE_STEP) * s
        out.append((name, loc * s, rgb, alpha, kind, layer, shape))
    return out


def export(units):
    OUT.mkdir(parents=True, exist_ok=True)
    everything = []
    for unit_name, parts in units:
        for name, placed, rgb, alpha, kind, layer, raw in parts:
            everything.append(placed)
            if not kind:
                continue
            fmt, fname = kind.split(":")          # 파일명은 ASCII (export_stl이 한글 경로를 깨뜨림)
            export_step(raw, str(OUT / f"{fname}.step"))
            if fmt == "stl":
                export_stl(raw, str(OUT / f"{fname}.stl"))
            elif fmt == "dxf":
                bb = raw.bounding_box()
                zm = (bb.min.Z + bb.max.Z) / 2
                dxf = ExportDXF(unit=Unit.MM)
                dxf.add_shape(Pos(0, 0, -zm) * section(raw, Plane.XY.offset(zm)))
                dxf.write(str(OUT / f"{fname}_3mm.dxf"))
    export_step(Compound(everything), str(OUT / "assembly.step"))


def viewer_running(port=3939):
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--2p", dest="two_p", action="store_true")
    ap.add_argument("--explode", action="store_true")
    ap.add_argument("--no-export", action="store_true")
    a = ap.parse_args()

    tt_loc = Location((0, 0, 0))
    if a.two_p:   # 수직축 180° 회전, 키 유닛 오른쪽 끝(포트 B)에 결합
        tt_loc = Pos(P.KEY_X1 + P.SEAM_X, P.DEPTH, 0) * Rot(0, 0, 180)
    units = [
        ("턴테이블 유닛", place(build_turntable_unit(), tt_loc, a.explode)),
        ("키 유닛", place(build_key_unit(filler_right=not a.two_p), Location((0, 0, 0)), a.explode)),
    ]

    for unit_name, parts in units:
        for name, placed, *_ in parts:
            bb = placed.bounding_box()
            print(f"{unit_name:8s} {name:24s} {bb.size.X:7.1f} x {bb.size.Y:6.1f} x {bb.size.Z:5.1f}"
                  f"   z {bb.min.Z:5.1f}..{bb.max.Z:5.1f}")

    if not a.no_export:
        export(units)
        print("written:", OUT)

    if viewer_running():
        from ocp_viewer import show
        groups = []
        for unit_name, parts in units:
            children = []
            for name, placed, rgb, alpha, *_ in parts:
                placed.label = name
                placed.color = Color(*rgb, alpha)
                children.append(placed)
            groups.append(Compound(children=children, label=unit_name))
        title = "2P" if a.two_p else "1P"
        show(Compound(children=groups, label=f"HebuIIDXPico {title}" + (" 분해도" if a.explode else "")),
             reset_camera="reset", up="Z")
        print("ocp_viewer: http://127.0.0.1:3939/viewer")
    else:
        print("뷰어 꺼짐: uv run python -m ocp_viewer")


if __name__ == "__main__":
    main()
