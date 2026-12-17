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
    Circle, Rectangle, Align, Axis, GeomType, Polygon, revolve, loft, SlotOverall, fillet, RegularPolygon,
    Cone, Text, Plane as _Plane, mirror, extrude, export_step, export_stl, ExportDXF, Unit, section,
)

import params as P
import hardware as HW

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


M3_NUT_HEX = RegularPolygon(5.7 / 1.7320508, 6)   # M3 너트(맞변 5.5) + 0.2 여유, 너트와 같은 방향


def nut_pocket_from_top(x, y, z_floor):
    """M3 육각 너트 포켓: 케이스 윗면(스킨 밑)에서 떨어뜨려 넣는다. 아래에서 올라오는 나사가 너트를
    포켓 바닥 쪽으로 당기므로 체결된다. 육각(맞변 5.7)이 너트가 돌지 않게 잡는다."""
    return Pos(x, y, z_floor) * extrude(M3_NUT_HEX, P.Z_CASE + 1 - z_floor)


# 너트 바닥 높이 (아래에서 올라오는 나사의 너트)
TT_BASE_NUT_Z = P.Z_CASE - 5.8          # 턴테이블 ② 밑판 나사
KEY_NUT_Z = P.Z_LEDGE0 - 2.1            # 키 유닛 ② 밑판 나사·손나사 (보스 안)
TOP_NUT_Z1 = P.Z_CASE - 6.4             # ① 상판 나사 너트 윗면 (밑에서 넣은 포켓 천장)


def step_ring(x0, x1, cut=False):
    """밑판 ↔ 상부 케이스 단차 끼움: 케이스 둘레 아래로 STEP_W 폭 치마가 STEP_H만큼 내려와 밑판 둘레
    단차에 끼인다. 옆 힘을 둘레 전체가 받고 옆면 분할선이 단차 뒤로 숨는다.
    cut=True: 밑판에서 파낼 단차 (끼움 틈 포함)."""
    if cut:
        return (footprint(x0, x1, P.Z_BASE - P.STEP_H - 0.2, P.Z_BASE + 1)
                - footprint(x0, x1, P.Z_BASE - P.STEP_H - 1, P.Z_BASE + 2, inset=P.STEP_W + P.STEP_CLR))
    return (footprint(x0, x1, P.Z_BASE - P.STEP_H, P.Z_BASE + 0.01)
            - footprint(x0, x1, P.Z_BASE - P.STEP_H - 1, P.Z_BASE + 1, inset=P.STEP_W))


def step_lead_in(x0, x1, c=P.LEAD_IN):
    """밑판 단차의 솟은 가장자리 윗모서리를 c × c로 따내 케이스 치마가 미끄러져 들어가게 한다."""
    inset = P.STEP_W + P.STEP_CLR
    return (footprint(x0, x1, P.Z_BASE - c, P.Z_BASE + 1, inset=inset - 0.01)
            - footprint(x0, x1, P.Z_BASE - c - 1, P.Z_BASE + 2, inset=inset + c))


def pin_lead_in(x, y, z_face, dirn, free=False, c=P.LEAD_IN):
    """스타디움 핀 구멍 입구 모따기."""
    l, w = P.PIN_L + 0.02, P.PIN_W + 0.02 + (P.PIN_SLOT if free else 0)
    def sl(z, grow):
        return Pos(x, y, z) * (RectangleRounded(l + 2 * grow, w + 2 * grow, w / 2 + grow - 0.01) if free
                               else SlotOverall(l + 2 * grow, w + 2 * grow))
    if dirn > 0:
        return loft([sl(z_face - 0.01, c + 0.01), sl(z_face + c, 0)])
    return loft([sl(z_face - c, 0), sl(z_face + 0.01, c + 0.01)])


def usb_entry_chamfer():
    """USB-C 구멍 바깥 입구 모따기 (뒤쪽 벽 바깥면에서 USB_CH만큼)."""
    uw, _, uh = P.USB_C
    zc = P.Z_PCB1 - 0.4 + (uh + 1.0) / 2
    def rr(y, grow):
        pl = _Plane(origin=(P.USB_X, y, zc), x_dir=(1, 0, 0), z_dir=(0, 1, 0))
        return pl * RectangleRounded(uw + 0.8 + 2 * grow, uh + 1.0 + 2 * grow, 1.2 + grow)
    return loft([rr(P.DEPTH - P.USB_CH, 0), rr(P.DEPTH + 0.01, P.USB_CH + 0.01)])


def engraving(text, cx, cy, size):
    """바닥 각인: 아래에서 읽히도록 좌우를 뒤집어 바닥면에서 ENGRAVE_DEPTH만큼 판다."""
    t = extrude(Text(text, font_size=size), P.ENGRAVE_DEPTH + 1)
    t = mirror(t, about=_Plane.YZ)
    return Pos(cx, cy, -1) * t




def lead_in(x, y, d, z_face, dirn, c=P.LEAD_IN):
    """원형 구멍 입구 45° 모따기. dirn=+1: 아래 면에서 위로 열린 구멍, -1: 위 면에서 아래로."""
    if dirn > 0:
        return Pos(x, y, z_face - 0.01) * Cone(d / 2 + c + 0.01, d / 2, c + 0.01, align=MIN)
    return Pos(x, y, z_face - c) * Cone(d / 2, d / 2 + c + 0.01, c + 0.01, align=MIN)


def hex_lead_in(x, y, z_face, c=P.LEAD_IN):
    """위에서 넣는 너트 포켓 입구 모따기."""
    r = 5.7 / 1.7320508
    return loft([Pos(x, y, z_face - c) * RegularPolygon(r, 6), Pos(x, y, z_face + 0.01) * RegularPolygon(r + c * 1.155, 6)])


def reveal_ring(x0, x1):
    """밑판·케이스 분할선 바로 아래, 밑판 바깥면에 두르는 의도된 홈 (출력 오차로 면이 어긋나도 선처럼 보임)."""
    z1 = P.Z_BASE - P.STEP_H - 0.2 + 0.01
    z0 = z1 - P.REVEAL[1]
    return footprint(x0, x1, z0, z1) - footprint(x0, x1, z0 - 1, z1 + 1, inset=P.REVEAL[0])


TOP_BOLT_L = HW.pick_length(P.Z_TOP - (TOP_NUT_Z1 - HW.NUT[P.TOP_BOLT_D][1]), (6, 8, 10, 12, 16, 20, 25))


def top_bolt_tools_case(x0, x1):
    """① 상판 볼트: 케이스 관통 + 밑에서 넣는 M4 너트 포켓 (볼트가 너트를 포켓 천장으로 당긴다)."""
    out = []
    for x, y in corner_points(x0, x1):
        out += [cyl(x, y, P.TOP_BOLT_HOLE, P.Z_BASE - 1, P.Z_CASE + 1),
                Pos(x, y, P.Z_BASE - 1) * extrude(RegularPolygon(P.TOP_NUT_HEX / 1.7320508, 6), TOP_NUT_Z1 - P.Z_BASE + 1)]
    return out


def shelf_screws():
    """받침 선반 고정: 바닥에서 M3, 선반 밑면 황동 인서트로 (안쪽 구멍 r106 ~ LED 홈 r114 사이)."""
    return at45(110.0)


def hub_screws():
    """받침 기둥 고정: 바닥에서 M3, 기둥 플랜지 위 너트로."""
    return at45((P.HUB_OD + 12) / 2)


def nut_pocket_from_below(x, y, z_top):
    """M3 육각 너트 포켓 (밑에서 넣음, 밑판을 덮기 전). 위에서 박는 나사가 너트를 천장으로 당긴다."""
    return Pos(x, y, P.Z_BASE - 1) * extrude(M3_NUT_HEX, z_top - P.Z_BASE + 1)


def cyl(cx, cy, dia, z0, z1):
    return Pos(cx, cy, z0) * Cylinder(dia / 2, z1 - z0, align=MIN)


def tube(cx, cy, od, id_, z0, z1):
    return cyl(cx, cy, od, z0, z1) - cyl(cx, cy, id_, z0 - 1, z1 + 1)


def csk_hole_from_top(x, y, z_top, depth):
    """위에서 박는 M3 접시머리 구멍 (단순화: 카운터보어 근사)."""
    return [cyl(x, y, P.M3_HOLE, z_top - depth - 1, z_top + 1),
            cyl(x, y, P.M3_CSK_D, z_top - P.M3_CSK_H, z_top + 1)]


def csk_hole_from_bottom(x, y, depth):
    """바닥에서 박는 M3 렌치볼트 구멍: 카운터보어(Ø6.5, 바닥 → BOTTOM_CB) + 관통."""
    return [cyl(x, y, P.M3_HOLE, -1, depth + 1),
            cyl(x, y, P.M3_CSK_D, -1, P.BOTTOM_CB)]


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
    b = b.fillet(P.BOTTOM_EDGE_R, b.faces().sort_by(Axis.Z)[0].edges())   # 바닥 바깥 모서리 R
    b = b - step_ring(P.TT_X0, P.SEAM_X, cut=True)               # 상부 케이스 치마가 끼는 단차
    b = b - step_lead_in(P.TT_X0, P.SEAM_X) - reveal_ring(P.TT_X0, P.SEAM_X)
    b = b - engraving("HebuIIDXPico  TT", -50.0, 195.0, 8.0)
    j = joint_features(P.JOINT_X)
    tools = []
    for x, y in j["thumbs"]:
        tools += [cyl(x, y, P.THUMB_HOLE, -1, P.Z_BASE + 1), cyl(x, y, P.THUMB_CB_D, -1, P.THUMB_CB_H)]
    for x, y in j["pins"]:
        tools.append(pin_hole(x, y, P.Z_BASE - P.PIN_SEAT - 0.2, P.Z_BASE + 1))
        tools.append(pin_lead_in(x, y, P.Z_BASE, -1))
    for x, y in j["magnets"]:
        tools.append(cyl(x, y, P.MAGNET_D + 0.2, P.Z_BASE - P.MAGNET_T, P.Z_BASE + 1))
        tools.append(lead_in(x, y, P.MAGNET_D + 0.2, P.Z_BASE, -1))
    pw, pd, pt = P.PAD_BOARD
    tools.append(box(P.SEAM_X - 12, P.JOINT_X, P.YC - 4, P.YC + 4, P.Z_BASE - pt, P.Z_BASE + 1))   # 패드 보드 케이블 홈
    tools.append(box(P.JOINT_X - pw / 2 - 0.2, P.JOINT_X + pw / 2 + 0.2,
                     P.YC - pd / 2 - 0.2, P.YC + pd / 2 + 0.2, P.Z_BASE - pt, P.Z_BASE + 1))
    # ② 밑판 나사
    for x, y in TT_BASE_SCREWS:
        tools += csk_hole_from_bottom(x, y, P.Z_BASE)
    for x, y in hub_screws():                              # 받침 기둥 고정 볼트
        tools += csk_hole_from_bottom(x, y, P.Z_BASE)
    for x, y in shelf_screws():                            # 받침 선반 볼트: 카운터보어를 깊게 (M3×16 통일)
        tools += [cyl(x, y, P.M3_HOLE, -1, P.Z_BASE + 1), cyl(x, y, P.M3_CSK_D, -1, P.SHELF_CB)]
    tools += [cyl(x, y, P.FOOT_D + 0.4, -1, P.FOOT_POCKET) for x, y in TT_FEET]   # 발 홈
    return cut(b, tools)


TT_BASE_SCREWS = [(-125, 18), (-125, P.DEPTH - 18), (135, 18), (135, P.DEPTH - 18),     # ② 11개: 둘레 + 가운데
                  (-120, P.YC + 25), (-60, 14), (-60, P.DEPTH - 14), (60, 14), (60, P.DEPTH - 14),
                  (135, P.YC - 30), (135, P.YC + 30)]


def tt_case():
    """(b) 턴테이블 유닛 상부 케이스: 측벽 + 윗판(3.2) + 보스. 이음선(x=150)까지."""
    x0, x1 = P.TT_X0, P.SEAM_X
    w = x1 - x0
    outer = tt_footprint(P.Z_BASE, P.Z_CASE)
    outer = outer.chamfer(P.CASE_TOP_CH, None, outer.faces().sort_by(Axis.Z)[-1].edges())   # 상판 밑 그림자 선
    outer = outer + step_ring(P.TT_X0, P.SEAM_X)                  # + 밑판 단차에 끼는 치마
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
        tools.append(cyl(0, P.YC, 2 * hub_r, P.Z_BASE - 1, P.Z_BASE + 6.0))       # 기둥 플랜지 + 너트 자리
        # 배선 통로: 허브 → 이음선(턱 위 패드 보드), 끝 벽 밑을 지나 턱의 케이블 홈으로
        tools.append(box(hub_r - 4, x1 + 1, P.YC - P.CABLE_W / 2, P.YC + P.CABLE_W / 2,
                         P.Z_BASE - P.STEP_H - 1, P.Z_BASE + P.CABLE_H))      # 치마 밑까지 열어 턱으로 내려감
        tools.append(cyl(119.0, P.YC, 6.0, P.Z_BASE - 1, P.Z_CASE + 1))           # 받침 LED 홈으로 가는 선
    tools += top_bolt_tools_case(x0, x1)                                # ① 상판 볼트 + M4 너트
    for x, y in TT_BASE_SCREWS:                                         # ② 나사 + 위에서 넣는 너트
        tools.append(cyl(x, y, P.M3_HOLE, P.Z_BASE - 1, TT_BASE_NUT_Z + 0.01))
        tools.append(nut_pocket_from_top(x, y, TT_BASE_NUT_Z))
        tools.append(hex_lead_in(x, y, P.Z_CASE))
    for x, y in shelf_screws():                                         # 받침 선반 나사 관통
        tools.append(cyl(x, y, P.M3_HOLE, P.Z_BASE - 1, P.Z_CASE + 1))
    for x, y in hub_screws():                                           # 받침 기둥 볼트 끝 여유 (M3×16)
        tools.append(cyl(x, y, P.M3_HOLE, P.Z_BASE, P.BOTTOM_CB + P.BOLT_M3_SOCKET + 1))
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
    inserts = [cyl(x, y, 4.0, P.Z_CASE - 1, P.Z_CASE + 7.0) for x, y in shelf_screws()]   # M3 황동 인서트
    return cut(shelf - led_groove, inserts)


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
    tools = []      # 가운데 M2.5는 쓰지 않음: 원반 M3 ×4가 원반·원반 시트·자석 시트를 함께 조인다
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
                  Pos(x, y, zr(0.0) - 1) * extrude(M3_NUT_HEX, 6.13)]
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
    tools += [cyl(x, y, P.M3_HOLE, zr(7.2) - 12 - 1, z_top) for x, y in at45(P.SEAT_SCREW_R)]   # M3×12 볼트 끝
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
    return [stadium(x, y, P.PIN_L, P.PIN_W, P.Z_BASE - P.PIN_SEAT, P.Z_PCB1 + 2.5) for x, y in JOINT_A["pins"]]


def tt_magnets():
    return [cyl(x, y, P.MAGNET_D, P.Z_BASE - P.MAGNET_T, P.Z_BASE) for x, y in JOINT_A["magnets"]]


# ================================================================ 키 유닛
KEY_BASE_SCREWS = [(183.0, 40.0), (183.0, P.YC), (183.0, P.DEPTH - 40),                 # ② 11개
                   (363.0, 40.0), (363.0, P.YC), (363.0, P.DEPTH - 40),
                   (230.0, 20.0), (320.0, 20.0), (230.0, 190.0), (320.0, 190.0), (215.0, 270.0)]
KEY_PCB_SCREWS = [(P.PANEL_X0 + px, P.MAIN_KEYS[0][1]) for px in P.BLACK_PX] + \
                 [(P.PANEL_X0 + px, P.AUX_KEYS[0][1]) for px in P.BLACK_PX]


def key_base():
    """(a) 키 유닛 밑판: 양 끝 립 아래 25mm는 비운다 (턱이 들어올 자리)."""
    x0, x1 = P.KEY_X0 + P.LEDGE, P.KEY_X1 - P.LEDGE
    b = box(x0, x1, 0, P.DEPTH, 0, P.Z_BASE)
    b = b.fillet(P.BOTTOM_EDGE_R, b.edges().filter_by(Axis.X).filter_by(lambda e: e.center().Z < 0.1))   # 앞·뒤 바닥 모서리 R
    only = box(x0 - 1, x1 + 1, -1, P.DEPTH + 1, -50, 50)
    b = b - ((step_ring(P.KEY_X0, P.KEY_X1, cut=True) + step_lead_in(P.KEY_X0, P.KEY_X1)
              + reveal_ring(P.KEY_X0, P.KEY_X1)) & only)
    posts = [cyl(*sw_xy(x, y, dx, dy), P.SOCKET_POST_D, P.Z_BASE - 0.01, P.Z_PCB0 - 0.1)   # 소켓 받침 기둥
             for x, y in P.MAIN_KEYS + P.AUX_KEYS for dx, dy in P.SOCKET_POSTS]
    b = b.fuse(*posts)
    b = b - engraving("HebuIIDXPico", 276.0, 112.0, 10.0)
    b = b - engraving("based on iidx_pico by whowechina  CC BY-NC", 276.0, 92.0, 4.0)
    tools = []
    for x, y in KEY_BASE_SCREWS:
        tools += csk_hole_from_bottom(x, y, P.Z_BASE)
    for x in (236.0, 246.0):                       # 탭트 스위치(GPIO 0/1) 누름 구멍
        tools.append(cyl(x, 268.0, 4.0, -1, P.Z_BASE + 1))
    tools += [cyl(x, y, P.FOOT_D + 0.4, -1, P.FOOT_POCKET) for x, y in KEY_FEET]   # 발 홈
    return cut(b, tools)


def key_end_filler(at_right=True):
    """쓰지 않는 쪽 립 밑을 채우는 받침 (HARDWARES.md 미정 사항, 제안)."""
    j = JOINT_B if at_right else JOINT_A
    x0 = P.KEY_X1 - P.LEDGE if at_right else P.KEY_X0
    f = key_footprint(0, P.Z_BASE) & box(x0 + 0.2, x0 + P.LEDGE - 0.2, -1, P.DEPTH + 1, -1, P.Z_BASE + 1)
    inner_x = x0 + 0.2 if at_right else x0 + P.LEDGE - 0.2          # 키 밑판과 맞닿는 안쪽 끝은 그대로
    bottom = f.faces().sort_by(Axis.Z)[0]
    f = f.fillet(P.BOTTOM_EDGE_R, [e for e in bottom.edges() if abs(e.center().X - inner_x) > 0.05])
    tools = []
    for x, y in j["thumbs"]:
        tools += [cyl(x, y, P.THUMB_HOLE, -1, P.Z_BASE + 1), cyl(x, y, P.THUMB_CB_D, -1, P.THUMB_CB_H)]
    for x, y in j["pins"]:
        tools.append(pin_hole(x, y, P.Z_BASE - P.PIN_SEAT - 0.2, P.Z_BASE + 1))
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
    outer = outer.chamfer(P.CASE_TOP_CH, None, outer.faces().sort_by(Axis.Z)[-1].edges())   # 상판 밑 그림자 선
    outer = outer + (step_ring(P.KEY_X0, P.KEY_X1)        # 치마: 키 밑판이 있는 앞·뒤 변만
             & box(P.KEY_X0 + P.LEDGE + 0.2, P.KEY_X1 - P.LEDGE - 0.2, -1, P.DEPTH + 1, -50, 50))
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
    tools += top_bolt_tools_case(x0, x1)            # ① 상판 볼트 + M4 너트
    for x, y in KEY_BASE_SCREWS:                    # ② 나사 + 위에서 넣는 너트
        tools.append(cyl(x, y, P.M3_HOLE, P.Z_BASE - 1, KEY_NUT_Z + 0.01))
        tools.append(nut_pocket_from_top(x, y, KEY_NUT_Z))
        tools.append(hex_lead_in(x, y, P.Z_CASE))
    for x, y in KEY_PCB_SCREWS:                     # ③ PCB 볼트 + 위에서 넣는 너트
        tools.append(cyl(x, y, P.M3_HOLE, P.Z_PCB1 - 1, KEY_NUT_Z + 0.01))
        tools.append(nut_pocket_from_top(x, y, KEY_NUT_Z))
        tools.append(hex_lead_in(x, y, P.Z_CASE))
    for j, slot_side in ((JOINT_A, +1), (JOINT_B, -1)):
        for x, y in j["thumbs"]:                    # 손나사 → 위에서 넣는 너트
            tools.append(cyl(x, y, P.THUMB_HOLE, P.Z_BASE - 1, KEY_NUT_Z + 0.01))
            tools.append(nut_pocket_from_top(x, y, KEY_NUT_Z))
            tools.append(hex_lead_in(x, y, P.Z_CASE))
        for x, y in j["pins"]:                      # 한쪽 스타디움 딱 맞음, 한쪽 Y 장공 (과구속 방지)
            free = (y - P.YC) * slot_side > 0
            tools.append(pin_hole(x, y, P.Z_BASE - 1, P.Z_PCB1 + 3.0, free=free))
            tools.append(pin_lead_in(x, y, P.Z_BASE, +1, free=free))
        for x, y in j["magnets"]:
            tools.append(cyl(x, y, P.MAGNET_D + 0.2, P.Z_BASE - 1, P.Z_BASE + P.MAGNET_T))
            tools.append(lead_in(x, y, P.MAGNET_D + 0.2, P.Z_BASE, +1))
    # USB-C (뒤쪽 벽, 바깥 입구 모따기), Pico 위 포켓
    ux, (uw, _, uh) = P.USB_X, P.USB_C
    tools.append(rbox(ux, P.DEPTH - P.WALL / 2, uw + 0.8, P.WALL + 2, 1.2,
                      P.Z_PCB1 - 0.4, P.Z_PCB1 + uh + 0.6))
    tools.append(usb_entry_chamfer())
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
        tools.append(cyl(x, y, P.M3_HOLE, P.Z_PCB0 - 1, P.Z_PCB1 + 1))
    for x, y in corner_points(P.KEY_X0, P.KEY_X1):      # ① 상판 볼트 보스가 지나가는 자리
        tools.append(cyl(x, y, P.CORNER_BOSS_D + 0.6, P.Z_PCB0 - 1, P.Z_PCB1 + 1))
    for j in (JOINT_A, JOINT_B):
        for x, y in j["thumbs"]:
            tools.append(cyl(x, y, 10.6, P.Z_PCB0 - 1, P.Z_PCB1 + 1))
        for x, y in j["pins"]:
            tools.append(stadium(x, y, P.PIN_L + 5.6, P.PIN_W + 5.6, P.Z_PCB0 - 1, P.Z_PCB1 + 1))
        for x, y in j["magnets"]:
            tools.append(cyl(x, y, P.MAGNET_D + 3.6, P.Z_PCB0 - 1, P.Z_PCB1 + 1))
    for x, y in P.MAIN_KEYS + P.AUX_KEYS:        # MX 5핀: 가운데 기둥 + 옆 다리 2 + 핫스왑 핀 2
        tools.append(cyl(x, y, P.MX_CENTER_POST, P.Z_PCB0 - 1, P.Z_PCB1 + 1))
        tools += [cyl(*sw_xy(x, y, dx, dy), P.MX_PEG_HOLE, P.Z_PCB0 - 1, P.Z_PCB1 + 1) for dx, dy in P.MX_PEGS]
        tools += [cyl(*sw_xy(x, y, dx, dy), P.MX_PIN_HOLE, P.Z_PCB0 - 1, P.Z_PCB1 + 1) for dx, dy in P.MX_PINS]
    for x, y in P.MAIN_KEYS:                     # 스태빌 구멍
        for s in (-1, 1):                         # 2U 스태빌: 구멍 2개 (Ø3.05 / Ø4.0)
            for off, d in (P.STAB_HOLE_A, P.STAB_HOLE_B):
                tools.append(cyl(x + off, y + s * P.STAB_DY, d, P.Z_PCB0 - 1, P.Z_PCB1 + 1))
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
        sockets.append(socket_body(x, y, P.Z_PCB0 - 1.8, P.Z_PCB0)                 # 실제 소켓은 가운데 기둥을 비켜 감
                       - cyl(x, y, P.MX_CENTER_POST + 0.4, P.Z_PCB0 - 3, P.Z_PCB0 + 1)
                       - Compound([cyl(*sw_xy(x, y, dx, dy), P.MX_PEG_HOLE + 0.4, P.Z_PCB0 - 3, P.Z_PCB0 + 1)
                                   for dx, dy in P.MX_PEGS]))
    parts.append(("핫스왑 소켓", Compound(sockets)))
    pogos = []
    for j in (JOINT_A, JOINT_B):
        for x, y in j["pogos"]:
            pogos.append(cyl(x, y, 1.6, P.Z_BASE, P.Z_PCB0))
    parts.append(("포고 2x8 ×2", Compound(pogos)))
    return parts


def cross(x, y, a, b, z0, z1):
    """MX 십자 (가로·세로 팔 길이 a, 두께 b)."""
    return box(x - a / 2, x + a / 2, y - b / 2, y + b / 2, z0, z1).fuse(
        box(x - b / 2, x + b / 2, y - a / 2, y + a / 2, z0, z1))


def sw_xy(x, y, dx, dy):
    """스위치 중심 (x, y) 기준 오프셋을 SWITCH_ROT만큼 돌린 전역 좌표."""
    a = math.radians(P.SWITCH_ROT)
    return x + dx * math.cos(a) - dy * math.sin(a), y + dx * math.sin(a) + dy * math.cos(a)


def socket_body(x, y, z0, z1, grow=0.0):
    """핫스왑 소켓 몸체 (회전 반영)."""
    x0, x1, y0, y1 = P.SOCKET_BOX
    c = sw_xy(x, y, (x0 + x1) / 2, (y0 + y1) / 2)
    w, d = x1 - x0 + 2 * grow, y1 - y0 + 2 * grow
    if round(P.SWITCH_ROT) % 180 == 90:
        w, d = d, w
    return box(c[0] - w / 2, c[0] + w / 2, c[1] - d / 2, c[1] + d / 2, z0, z1)


def mx_switch(x, y, travel=0.0):
    """MX 스위치 외형 (근사). 윗하우징에 슬라이더 통로(Ø7)가 있어 키캡 보스가 눌릴 때 들어간다.
    travel: 눌린 양 (스템·슬라이더만 내려감)."""
    zt = P.Z_PLATE + P.MX_HOUSING_TOP
    bottom = box(x - 6.9, x + 6.9, y - 6.9, y + 6.9, P.Z_PCB1, P.Z_LEDGE0)
    top = (rbox(x, y, 15.6, 15.6, 1.0, P.Z_PLATE, zt)
           .fuse(box(x - 7.0, x + 7.0, y - 7.0, y + 7.0, P.Z_LEDGE0, P.Z_PLATE)))
    top = top - cyl(x, y, 7.0, zt - 4.8, zt + 1)
    stem = cross(x, y, 4.0, 1.1, zt - 4.6 - travel, zt + P.MX_STEM_PROTRUDE - travel)
    zb = P.Z_PCB1 - 3.3                                    # 다리·핀 끝 (하우징 밑에서 3.3)
    legs = [cyl(x, y, P.MX_CENTER_POST - 0.1, zb + 0.3, P.Z_PCB1)]
    legs += [cyl(*sw_xy(x, y, dx, dy), P.MX_PEG_HOLE - 0.1, zb + 0.3, P.Z_PCB1) for dx, dy in P.MX_PEGS]
    legs += [cyl(*sw_xy(x, y, dx, dy), 1.5, zb, P.Z_PCB1) for dx, dy in P.MX_PINS]
    return bottom.fuse(top, stem, *legs)


def stab_housings(x, y):
    """2U PCB 마운트 스태빌 하우징 외형 (근사): 플레이트 아래 몸통은 두 구멍(−7.0 / +8.24) 사이를 잇고,
    플레이트 위로는 표준 컷아웃 12.3 × 6.65 크기로 솟는다. 구멍에 박히는 돌기 포함."""
    (oa, da), (ob, db) = P.STAB_HOLE_A, P.STAB_HOLE_B
    mid = (oa + ob) / 2
    out = []
    for s in (-1, 1):
        cy = y + s * P.STAB_DY
        body = box(x + oa - da / 2 - 0.3, x + ob + db / 2 + 0.3, cy - 3.3, cy + 3.3, P.Z_PCB1, P.Z_LEDGE0 - 0.1)
        top = box(x + mid - 6.15, x + mid + 6.15, cy - 3.2, cy + 3.2, P.Z_LEDGE0 - 0.1, P.Z_PLATE + 4.0)
        top = top - cyl(x, cy, 6.4, P.Z_PLATE + 4.0 - 4.6, P.Z_PLATE + 5.0)       # 스템 통로
        pegs = [cyl(x + oa, cy, da - 0.15, P.Z_PCB0, P.Z_PCB1), cyl(x + ob, cy, db - 0.15, P.Z_PCB0, P.Z_PCB1)]
        out.append(body.fuse(top, *pegs))
    return out


def stab_stems(x, y, travel=0.0):
    """스태빌 스템 (십자, 스위치 스템과 같은 높이)."""
    top = P.Z_PLATE + P.MX_HOUSING_TOP + P.MX_STEM_PROTRUDE - travel
    return [cross(x, y + s * P.STAB_DY, 4.0, 1.1, P.Z_PLATE + 0.5 - travel, top) for s in (-1, 1)]


def keycap(x, y, w, d, stabs=False):
    """키캡 (8001, LED 투과): 산와 OBSA-45UK 외형 + MX 십자 소켓.
    - 윗면 테두리 경사 CAP_TOP_CH, 치마 두께 CAP_WALL, 천장 CAP_ROOF
    - 스템 보스: 천장 밑에서 스위치 하우징 윗면(놓은 상태)까지. 소켓은 스템보다 CAP_STEM_GAP 깊다
    - stabs=True: 2U 스태빌 보스 2개 (키 세로축 ±STAB_DY)
    - 보스와 벽을 잇는 리브는 두지 않는다: 끝까지 눌렀을 때 스위치·스태빌 하우징에 닿기 때문"""
    cw, ch = P.CAP_TOP_CH
    roof0 = P.Z_CAP - P.CAP_ROOF
    boss0 = P.Z_PLATE + P.MX_HOUSING_TOP            # 보스 밑 = 스템 십자 시작 (놓은 상태)
    body = rbox(x, y, w, d, P.CAP_R, P.Z_CAP0, P.Z_CAP - ch)
    top = frustum(x, y, w, d, P.CAP_R, P.Z_CAP - ch,
                  w - 2 * cw, d - 2 * cw, max(P.CAP_R - cw, 0.3), P.Z_CAP)
    cap = body.fuse(top) - rbox(x, y, w - 2 * P.CAP_WALL, d - 2 * P.CAP_WALL, max(P.CAP_R - P.CAP_WALL, 0.3),
                                P.Z_CAP0 - 1, roof0)
    centers = [(x, y)] + ([(x, y + s * P.STAB_DY) for s in (-1, 1)] if stabs else [])
    bosses = [cyl(cx, cy, P.CAP_BOSS_D, boss0, roof0 + 0.01) for cx, cy in centers]
    cap = cap.fuse(*bosses)
    sockets = [cross(cx, cy, *P.MX_CROSS, boss0 - 1, roof0) for cx, cy in centers]
    return cut(cap, sockets)


def top_plate(x0, x1, holes):
    """(c) 투명 아크릴 상판 (CNC): 윗면 45° 모따기, 모서리 ① 상판 볼트 4점 (ISO 7380-1 M4 버튼머리)."""
    t = footprint(x0, x1, P.Z_SKIN, P.Z_TOP)
    # 윗면 바깥 테두리 45° 모따기 (구멍을 뚫기 전이라 윗면 모서리 = 바깥 테두리뿐)
    t = t.chamfer(P.TOP_EDGE_CH, None, t.faces().sort_by(Axis.Z).last.edges())
    tools = list(holes)
    tools += [cyl(x, y, P.TOP_BOLT_HOLE, P.Z_SKIN - 1, P.Z_TOP + 1) for x, y in corner_points(x0, x1)]   # ① 상판 볼트
    return cut(t, tools)


def skin(x0, x1, holes):
    s = footprint(x0, x1, P.Z_CASE, P.Z_SKIN, inset=0.5)
    tools = list(holes)
    tools += [cyl(x, y, P.TOP_BOLT_HOLE + 0.5, P.Z_CASE - 1, P.Z_SKIN + 1) for x, y in corner_points(x0, x1)]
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
        ("6705-2RS 25×32×4 ×2", Compound(tt_bearings()), (0.6, 0.6, 0.65), 1.0, "hw:베어링 6705-2RS 25×32×4|2", 3),
        ("자석 시트 (원작 2B)", tt_magnet_seat(), RESIN, 0.6, "stl:tt_magnet_seat", 3),
        ("자석 5×2", tt_magnet(), (0.4, 0.4, 0.45), 1.0, "hw:센서 자석 Ø5×2 (직경 방향 착자)|1", 3),
        ("원반 시트 (원작 2B)", tt_disc_seat(), RESIN, 0.6, "stl:tt_disc_seat", 5),
        ("원반 Ø220 (검정 아크릴)", tt_disc(), (0.08, 0.08, 0.1), 1.0, "dxf:tt_disc", 6),
        ("센서 보드 AS5600", tt_sensor_board(), (0.1, 0.45, 0.2), 1.0, None, 1),
        ("패드 보드 2x8", tt_pad_board(), (0.85, 0.65, 0.15), 1.0, None, 0),
        ("정렬 핀 스타디움 4×10 ×2", Compound(tt_pins()), (0.75, 0.75, 0.8), 1.0, "hw:정렬 핀 스타디움 4×10 (경화강, 가공)|2", 0),
        ("자석 ×2", Compound(tt_magnets()), (0.4, 0.4, 0.45), 1.0, "hw:이음 자석 Ø10×2 (네오디뮴)|2", 0),
        ("스킨 (턴테이블)", skin(P.TT_X0, P.SEAM_X, tt_top_holes(z0, z1)), (0.95, 0.5, 0.15), 0.35, None, 3),
        ("(c) 아크릴 상판", top_plate(P.TT_X0, P.SEAM_X, tt_top_holes(z0, z1)), CLEAR, 0.25, "dxf:tt_top_acrylic", 4),
    ] + tt_hardware()


def build_key_unit(filler_right=True):
    z0, z1 = P.Z_CASE - 1, P.Z_TOP + 1
    switches = [mx_switch(x, y) for x, y in P.MAIN_KEYS + P.AUX_KEYS]
    stabs = [s for x, y in P.MAIN_KEYS for s in stab_housings(x, y) + stab_stems(x, y)]
    caps = [keycap(x, y, *P.CAP, stabs=True) for x, y in P.MAIN_KEYS]
    aux_caps = [keycap(x, y, P.AUX_CAP, P.AUX_CAP) for x, y in P.AUX_KEYS]
    parts = [
        ("(a) 밑판", key_base(), RESIN, 0.55, "stl:key_base", 0),
        ("빈 끝 받침 (제안)", key_end_filler(filler_right), (0.95, 0.75, 0.3), 0.7, "stl:key_end_filler", 0),
        ("메인 PCB 1.6", key_pcb(), (0.1, 0.45, 0.2), 0.9, None, 1),
    ]
    elec_kind = {"핫스왑 소켓": "hw:MX 핫스왑 소켓 (Kailh)|11", "포고 2x8 ×2": "hw:포고 핀 2.54 (SMD, 경질 금도금)|32"}
    parts += [(n, s, (0.35, 0.35, 0.4), 1.0, elec_kind.get(n), 1) for n, s in key_electronics()]
    parts += [
        ("MX 스위치 ×11", Compound(switches), (0.25, 0.25, 0.3), 1.0, "hw:MX 스위치|11", 2),
        ("2U 스태빌 ×7", Compound(stabs), (0.2, 0.2, 0.2), 1.0, "hw:MX 2U PCB 마운트 스태빌라이저|7", 2),
        ("(b) 상부 케이스 + 베젤", key_case(), RESIN, 0.55, "stl:key_case", 2),
        ("스킨 (키)", skin(P.KEY_X0, P.KEY_X1, key_top_holes(z0, z1)), (0.95, 0.5, 0.15), 0.35, None, 3),
        ("(c) 아크릴 상판", top_plate(P.KEY_X0, P.KEY_X1, key_top_holes(z0, z1)), CLEAR, 0.25, "dxf:key_top_acrylic", 4),
        ("키캡 ×7 (8001)", Compound(caps), (0.97, 0.97, 0.97), 0.9, "stl:keycaps_main", 5),
        ("보조 키캡 ×4", Compound(aux_caps), (0.9, 0.3, 0.3), 0.9, "stl:keycaps_aux", 5),
    ]
    return parts + key_hardware(join_port="A" if filler_right else "B")


# ================================================================ 체결 부품·부속
TT_FEET = [(-115.0, 30.0), (-115.0, P.DEPTH - 30), (105.0, 30.0), (105.0, P.DEPTH - 30)]
KEY_FEET = [(205.0, 30.0), (205.0, P.DEPTH - 30), (345.0, 30.0), (345.0, P.DEPTH - 30)]


def hw(name, shapes, color, spec, layer, count=None):
    shapes = list(shapes)
    return (name, Compound(shapes), color, 1.0, f"hw:{spec}|{count or len(shapes)}", layer)


def bottom_bolts(name, points, z_need, face=None):
    """바닥 카운터보어에서 박는 M3 렌치볼트 (모두 BOLT_M3_SOCKET 한 길이).
    face: 머리가 닿는 면 높이 (기본 BOTTOM_CB). z_need: 볼트 끝이 닿아야 하는 높이 (너트 윗면·인서트 물림)."""
    face = P.BOTTOM_CB if face is None else face
    L = P.BOLT_M3_SOCKET
    assert face + L >= z_need - 1e-6, f"{name}: M3×{L}로 닿지 않음 ({face + L:.1f} < {z_need:.1f})"
    return hw(name, [HW.screw(x, y, face, 3.0, L, "socket", +1) for x, y in points],
              HW.STEEL, f"M3×{L} 렌치볼트 (ISO 4762)", 0)


def key_foam():
    """PCB 밑 흡음 폼: 키 밑판 위, 소켓·나사·스태빌·탭트 스위치·보스 자리를 따냄."""
    f = box(P.KEY_X0 + P.LEDGE + 1, P.KEY_X1 - P.LEDGE - 1, P.WALL + 0.5, P.DEPTH - P.WALL - 0.5,
            P.Z_BASE, P.Z_BASE + P.FOAM_T)
    z0, z1 = P.Z_BASE - 1, P.Z_BASE + P.FOAM_T + 1
    tools = []
    for x, y in P.MAIN_KEYS + P.AUX_KEYS:            # 핫스왑 소켓, 스위치 다리, 소켓 받침 기둥
        tools.append(socket_body(x, y, z0, z1, grow=0.8))
        tools.append(cyl(x, y, P.MX_CENTER_POST + 1.0, z0, z1))
        tools += [cyl(*sw_xy(x, y, dx, dy), P.MX_PEG_HOLE + 1.0, z0, z1) for dx, dy in P.MX_PEGS]
        tools += [cyl(*sw_xy(x, y, dx, dy), P.SOCKET_POST_D + 0.6, z0, z1) for dx, dy in P.SOCKET_POSTS]
    tools += [cyl(x, y, 7.0, z0, z1) for x, y in KEY_PCB_SCREWS]                                     # ③ 볼트 머리
    tools += [cyl(x, y, P.BASE_BOSS_D + 1.6, z0, z1) for x, y in KEY_BASE_SCREWS]                    # ② 보스
    for x, y in P.MAIN_KEYS:                                                                          # 스태빌 돌기
        for s in (-1, 1):
            for off, d in (P.STAB_HOLE_A, P.STAB_HOLE_B):
                tools.append(cyl(x + off, y + s * P.STAB_DY, d + 3.0, z0, z1))
    tools += [cyl(x, 268.0, 8.0, z0, z1) for x in (236.0, 246.0)]                                     # 탭트 스위치
    return cut(f, tools)


def tt_hardware():
    ribbon = [box(10.0, 147.0, P.YC - 4, P.YC + 4, P.Z_BASE + 0.2, P.Z_BASE + 1.0),          # 기둥 → 끝 벽
              box(140.0, 147.0, P.YC - 4, P.YC + 4, P.Z_BASE - 1.5, P.Z_BASE + 1.0),          # 턱 홈으로 내려감
              box(140.0, P.JOINT_X - P.PAD_BOARD[0] / 2, P.YC - 4, P.YC + 4, P.Z_BASE - 1.5, P.Z_BASE - 0.7),
              cyl(119.0, P.YC, 2.0, P.Z_BASE + 1.0, P.Z_CASE)]                                # LED 링 선
    return [
        hw("① 상판 볼트 ×4", [HW.screw(x, y, P.Z_TOP, P.TOP_BOLT_D, TOP_BOLT_L, "button", -1)
                             for x, y in corner_points(P.TT_X0, P.SEAM_X)],
           HW.STEEL, f"M4×{TOP_BOLT_L} 버튼머리 육각 렌치볼트 (ISO 7380-1)", 5),
        hw("① 너트 M4 ×4", [HW.nut(x, y, TOP_NUT_Z1 - HW.NUT[P.TOP_BOLT_D][1], P.TOP_BOLT_D)
                           for x, y in corner_points(P.TT_X0, P.SEAM_X)], HW.NUTC, "M4 육각 너트", 2),
        bottom_bolts(f"② 밑판 나사 ×{len(TT_BASE_SCREWS)}", TT_BASE_SCREWS, TT_BASE_NUT_Z + 2.4),
        hw("② 너트 M3 (턴테이블)", [HW.nut(x, y, TT_BASE_NUT_Z, 3.0) for x, y in TT_BASE_SCREWS], HW.NUTC, "M3 육각 너트", 2),
        bottom_bolts("받침 선반 나사 ×4", shelf_screws(), P.Z_CASE + 2.5, face=P.SHELF_CB),
        hw("받침 선반 인서트 ×4", [HW.insert(x, y, P.Z_CASE) for x, y in shelf_screws()],
           HW.BRASS, "M3 황동 인서트 Ø4.2×5 (압입·접착)", 4),
        bottom_bolts("받침 기둥 나사 ×4", hub_screws(), P.Z_BASE + 3.0 + 2.4),
        hw("받침 기둥 너트 M3 ×4", [HW.nut(x, y, P.Z_BASE + 3.0, 3.0) for x, y in hub_screws()], HW.NUTC, "M3 육각 너트", 1),
        hw("받침 기둥 인서트 ×4", [HW.insert(x, y, zr(4.0) - 5.0) for x, y in at45(P.SEAT_SCREW_R)],
           HW.BRASS, "M3 황동 인서트 Ø4.2×5 (압입·접착)", 1),
        hw("베어링 시트 나사 ×4", [HW.screw(x, y, zr(7.2), 3.0, P.BOLT_M3_BUTTON[1], "button", -1) for x, y in at45(P.SEAT_SCREW_R)],
           HW.STEEL, f"M3×{P.BOLT_M3_BUTTON[1]} 버튼머리 (ISO 7380)", 2),
        hw("원반 나사 M3×12 버튼 ×4", [HW.screw(x, y, P.Z_DISC, 3.0, P.BOLT_M3_BUTTON[1], "button", -1) for x, y in at45(P.DISC_SCREW_R)],
           HW.STEEL, "M3×12 버튼머리 (ISO 7380)", 6),
        hw("원반 너트 M3 ×4", [HW.nut(x, y, zr(5.13) - 2.4, 3.0) for x, y in at45(P.DISC_SCREW_R)], HW.NUTC, "M3 육각 너트", 3),
        hw("실리콘 발 ×4 (턴테이블)", [HW.disc_magnet(x, y, P.FOOT_POCKET - P.FOOT_T, P.FOOT_D, P.FOOT_T) for x, y in TT_FEET],
           HW.RUBBER, "실리콘 미끄럼 방지 발 Ø12×2", 0),
        hw("7선 리본 케이블 (센서 4 + LED 3)", ribbon, HW.WIRE, "7선 리본 케이블 (실리콘 28AWG, 약 0.2m)", 1, count=1),
    ]


def key_hardware(join_port="A"):
    """join_port: 턴테이블 유닛이 붙는 쪽 (1P = A). 반대쪽은 빈 끝 받침을 손나사로 고정."""
    jp, fp = (JOINT_A, JOINT_B) if join_port == "A" else (JOINT_B, JOINT_A)
    thumb_face = P.THUMB_CB_H
    tl = HW.pick_length(KEY_NUT_Z + 2.4 - thumb_face, (6, 8, 10, 12, 16, 20, 25))   # DIN 653 길이
    return [
        hw("① 상판 볼트 ×4", [HW.screw(x, y, P.Z_TOP, P.TOP_BOLT_D, TOP_BOLT_L, "button", -1)
                             for x, y in corner_points(P.KEY_X0, P.KEY_X1)],
           HW.STEEL, f"M4×{TOP_BOLT_L} 버튼머리 육각 렌치볼트 (ISO 7380-1)", 5),
        hw("① 너트 M4 ×4", [HW.nut(x, y, TOP_NUT_Z1 - HW.NUT[P.TOP_BOLT_D][1], P.TOP_BOLT_D)
                           for x, y in corner_points(P.KEY_X0, P.KEY_X1)], HW.NUTC, "M4 육각 너트", 2),
        bottom_bolts(f"② 밑판 나사 ×{len(KEY_BASE_SCREWS)}", KEY_BASE_SCREWS, KEY_NUT_Z + 2.4),
        hw("② 너트 M3 (키)", [HW.nut(x, y, KEY_NUT_Z, 3.0) for x, y in KEY_BASE_SCREWS], HW.NUTC, "M3 육각 너트", 2),
        hw("③ PCB 볼트 ×6", [HW.screw(x, y, P.Z_PCB0, 3.0, P.BOLT_M3_BUTTON[0], "button", +1) for x, y in KEY_PCB_SCREWS],
           HW.STEEL, f"M3×{P.BOLT_M3_BUTTON[0]} 버튼머리 (ISO 7380)", 1),
        hw("③ 너트 M3 ×6", [HW.nut(x, y, KEY_NUT_Z, 3.0) for x, y in KEY_PCB_SCREWS], HW.NUTC, "M3 육각 너트", 2),
        hw("손나사 너트 M3 ×4", [HW.nut(x, y, KEY_NUT_Z, 3.0) for x, y in JOINT_A["thumbs"] + JOINT_B["thumbs"]],
           HW.NUTC, "M3 육각 너트", 2),
        hw("이음 자석 ×4 (키 유닛)", [HW.disc_magnet(x, y, P.Z_BASE, P.MAGNET_D, P.MAGNET_T)
                                  for x, y in JOINT_A["magnets"] + JOINT_B["magnets"]],
           HW.MAGNET, "이음 자석 Ø10×2 (네오디뮴)", 2),
        hw("빈 끝 받침 손나사 ×2", [HW.screw(x, y, thumb_face, 3.0, tl, "thumb", +1) for x, y in fp["thumbs"]],
           HW.STEEL, f"M3×{tl} 낮은 널링 손나사 (DIN 653)", 0),
        hw("결합 손나사 ×2", [HW.screw(x, y, thumb_face, 3.0, tl, "thumb", +1) for x, y in jp["thumbs"]],
           HW.STEEL, f"M3×{tl} 낮은 널링 손나사 (DIN 653)", 0),
        hw("PCB 밑 흡음 폼", [key_foam()], (0.93, 0.90, 0.70), "PCB 밑 흡음 폼 3mm (PORON 등, 레이저 컷)", 0, count=1),
        hw("실리콘 발 ×4 (키)", [HW.disc_magnet(x, y, P.FOOT_POCKET - P.FOOT_T, P.FOOT_D, P.FOOT_T) for x, y in KEY_FEET],
           HW.RUBBER, "실리콘 미끄럼 방지 발 Ø12×2", 0),
    ]


def hardware_bom(units):
    """체결 부품·구매 부품 목록: {규격: 개수}."""
    bom = {}
    for _, parts in units:
        for name, _placed, _rgb, _alpha, kind, _layer, _raw in parts:
            if kind and kind.startswith("hw:"):
                spec, n = kind[3:].rsplit("|", 1)
                bom[spec] = bom.get(spec, 0) + int(n)
    return dict(sorted(bom.items()))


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
            if not kind or kind.startswith("hw:"):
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
                dxf.write(str(OUT / f"{fname}_{bb.size.Z:g}mm.dxf"))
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

    bom = hardware_bom(units)
    print("\n체결 부품·구매 부품 목록 (BOM)")
    for spec, n in bom.items():
        print(f"  {n:3d}  {spec}")
    if not a.no_export:
        export(units)
        OUT.mkdir(parents=True, exist_ok=True)
        with open(OUT / "hardware_bom.csv", "w", encoding="utf-8-sig") as f:
            f.write("수량,규격\n" + "".join(f"{n},{spec}\n" for spec, n in bom.items()))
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
