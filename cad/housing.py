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
import csv
import functools
import math
import socket
from pathlib import Path

from build123d import (
    Box, Cylinder, Compound, Color, Location, Plane, Pos, Rot, RectangleRounded,
    Circle, Rectangle, Align, Axis, GeomType, Polygon, revolve, loft, SlotOverall, fillet, RegularPolygon,
    Cone, Text, FontStyle, Wire, Face, Ellipse, Vector, scale as bd_scale, Plane as _Plane, mirror, extrude, export_step, export_stl, ExportDXF, Unit, section,
)

import params as P
import hardware as HW
import pcb_step as PS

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
    return footprint(P.TT_X0, P.TT_X1, z0, z1)


def key_footprint(z0, z1):
    return footprint(P.KEY_XA, P.KEY_XB, z0, z1)


def bush_pocket(x, y):
    """키 유닛 립의 부싱 자리: 부싱 외경 + 에폭시 틈. 그 위로 핀 끝 여유 구멍.
    부싱은 결합 상태(턴테이블 핀에 끼운 채)에서 에폭시로 맞춤 접착한다 → 출력 위치 오차와 과구속이 없다."""
    z_top = P.BUSH_Z0 + P.BUSH_L + 0.2
    return [cyl(x, y, P.BUSH_OD + 2 * P.BUSH_GLUE, P.Z_BASE - 1, z_top),
            cyl(x, y, P.KEY_PIN_TIP_D, z_top - 0.01, P.Z_BASE + P.PIN_LEN - P.PIN_SEAT + 0.5),
            lead_in(x, y, P.BUSH_OD + 2 * P.BUSH_GLUE, P.Z_BASE, +1)]


M3_NUT_HEX = RegularPolygon(P.M3_NUT_AF / 1.7320508, 6)   # M3 너트(맞변 5.5) + 여유, 너트와 같은 방향


def nut_pocket_from_top(x, y, z_floor):
    """M3 육각 너트 포켓: 케이스 윗면(스킨 밑)에서 떨어뜨려 넣는다. 아래에서 올라오는 나사가 너트를
    포켓 바닥 쪽으로 당기므로 체결된다. 육각(맞변 M3_NUT_AF)이 너트가 돌지 않게 잡는다."""
    return Pos(x, y, z_floor) * extrude(M3_NUT_HEX, P.Z_CASE + 1 - z_floor)


# 너트 바닥 높이 (아래에서 올라오는 나사의 너트)
TT_BASE_NUT_Z = P.Z_CASE - 5.8          # 턴테이블 ② 밑판 나사
KEY_NUT_Z = P.Z_LEDGE0 - 2.1            # 키 유닛 ② 밑판 나사·결합 볼트 (보스 안)
TOP_INSERT_Z1 = P.TOP_INSERT_Z0 + P.TOP_INSERT[1]   # ① M4 인서트 윗면 (밑에서 넣은 구멍 천장) 23.2
HUB_NUT_Z = P.Z_BASE + P.HUB_FLANGE_T - 2.6         # 받침 기둥 플랜지 너트 포켓 바닥


def step_ring(x0, x1, cut=False, clr=P.STEP_CLR, floor=P.STEP_FLOOR, square_right=False):
    """밑판 ↔ 상부 케이스 단차 끼움: 케이스 둘레 아래로 STEP_W 폭 치마가 STEP_H만큼 내려와 밑판 둘레
    단차에 끼인다. 옆면 분할선이 단차 뒤로 숨는다.
    cut=True: 밑판에서 파낼 단차 (끼움 틈 clr·floor 포함)."""
    if cut:
        return (footprint(x0, x1, P.Z_BASE - P.STEP_H - floor, P.Z_BASE + 1, square_right=square_right)
                - footprint(x0, x1, P.Z_BASE - P.STEP_H - 1, P.Z_BASE + 2, inset=P.STEP_W + clr))
    return (footprint(x0, x1, P.Z_BASE - P.STEP_H, P.Z_BASE + 0.01)
            - footprint(x0, x1, P.Z_BASE - P.STEP_H - 1, P.Z_BASE + 1, inset=P.STEP_W))


def step_lead_in(x0, x1, c=P.LEAD_IN, clr=P.STEP_CLR):
    """밑판 단차의 솟은 가장자리 윗모서리 45° 모따기 (케이스 치마가 미끄러져 들어가게)."""
    inset = P.STEP_W + clr
    def outline(z, grow):
        sk = Pos((x0 + x1) / 2, P.YC, z) * RectangleRounded(x1 - x0 - 2 * grow, P.DEPTH - 2 * grow, P.CORNER_R - grow)
        return sk
    keep = loft([outline(P.Z_BASE - c, inset), outline(P.Z_BASE + 0.01, inset + c + 0.01)])
    return footprint(x0, x1, P.Z_BASE - c, P.Z_BASE + 0.01, inset=inset - 0.01) - keep


def engraving(text, cx, cy, size):
    """바닥 각인: 아래에서 읽히도록 좌우를 뒤집어 바닥면에서 ENGRAVE_DEPTH만큼 판다."""
    t = extrude(Text(text, font_size=size, font="Arial", font_style=FontStyle.BOLD), P.ENGRAVE_DEPTH + 1)
    t = mirror(t, about=_Plane.YZ)
    return Pos(cx, cy, -1) * t




def lead_in(x, y, d, z_face, dirn, c=P.LEAD_IN):
    """원형 구멍 입구 45° 모따기. dirn=+1: 아래 면에서 위로 열린 구멍, -1: 위 면에서 아래로."""
    if dirn > 0:
        return Pos(x, y, z_face - 0.01) * Cone(d / 2 + c + 0.01, d / 2, c + 0.01, align=MIN)
    return Pos(x, y, z_face - c) * Cone(d / 2, d / 2 + c + 0.01, c + 0.01, align=MIN)


def hex_lead_in(x, y, z_face, c=P.LEAD_IN):
    """위에서 넣는 너트 포켓 입구 모따기."""
    r = P.M3_NUT_AF / 1.7320508
    return loft([Pos(x, y, z_face - c) * RegularPolygon(r, 6), Pos(x, y, z_face + 0.01) * RegularPolygon(r + c * 1.155, 6)])


def reveal_ring(x0, x1, floor=P.STEP_FLOOR):
    """밑판·케이스 분할선 바로 아래, 밑판 바깥면에 두르는 의도된 홈 (출력 오차로 면이 어긋나도 선처럼 보임)."""
    z1 = P.Z_BASE - P.STEP_H - floor + 0.01
    z0 = z1 - P.REVEAL[1]
    return footprint(x0, x1, z0, z1) - footprint(x0, x1, z0 - 1, z1 + 1, inset=P.REVEAL[0])


# 볼트 끝이 인서트에 6 이상 물리는 가장 짧은 표준 길이 (머리는 와셔 위)
TOP_BOLT_L = HW.pick_length(P.Z_TOP + P.TOP_WASHER[1] - (TOP_INSERT_Z1 - 6.0), (6, 8, 10, 12, 16, 20, 25))


def top_bolt_tools_case(x0, x1):
    """① 상판 볼트: 케이스 관통 + 밑에서 접착하는 M4 황동 인서트 구멍 (볼트가 인서트를 천장으로 당긴다).
    너트와 달리 상판을 풀어도 빠지지 않는다 (유닛을 떼어 놓은 상태의 키 유닛 립 모서리 포함)."""
    out = []
    for x, y in corner_points(x0, x1):
        out += [cyl(x, y, P.TOP_BOLT_HOLE, P.Z_BASE - 1, P.Z_CASE + 1),
                cyl(x, y, P.TOP_INSERT_HOLE, P.Z_BASE - 1, TOP_INSERT_Z1),
                lead_in(x, y, P.TOP_INSERT_HOLE, P.Z_BASE, +1)]
    return out


def shelf_screws():
    """받침 선반 고정: 바닥에서 M3, 선반 밑면 황동 인서트로 (안쪽 구멍 r106 ~ LED 홈 r114 사이)."""
    return at45(110.0)


def hub_screws():
    """받침 기둥 고정: 바닥에서 M3, 기둥 플랜지 윗면 육각 포켓의 너트로."""
    return at45((P.HUB_OD + 12) / 2)


def cyl(cx, cy, dia, z0, z1):
    return Pos(cx, cy, z0) * Cylinder(dia / 2, z1 - z0, align=MIN)


def tube(cx, cy, od, id_, z0, z1):
    return cyl(cx, cy, od, z0, z1) - cyl(cx, cy, id_, z0 - 1, z1 + 1)


def cbore_hole_from_bottom(x, y, depth, hole=P.M3_HOLE, cb_d=P.M3_CSK_D, face=P.BOTTOM_CB):
    """바닥에서 박는 M3 렌치볼트 구멍: 카운터보어(바닥 → face) + 관통."""
    return [cyl(x, y, hole, -1, depth + 1),
            cyl(x, y, cb_d, -1, face)]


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


KEY_XC = (P.KEY_X0 + P.KEY_X1) / 2   # 키 유닛 중심 (§3.2 대칭 기준, 이음선 틈과 무관)


# ================================================================ 이음부 공통 위치
def joint_features(x):
    """턱/립 중심 x에서 정렬 핀·자석·결합 볼트·포고 위치."""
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
def thumb_slot(x, y):
    """결합 볼트 장공 (Y 방향)."""
    w, l = P.THUMB_SLOT
    return Pos(x, y, -1) * extrude(SlotOverall(l, w, rotation=90), P.Z_BASE + 2)


def tt_base():
    """(a) 밑판 + 턱(ledge) 25mm. 결합 볼트 카운터보어, 핀·자석 자리, 패드 보드 홈."""
    # 밑판 + 턱 한 장: 바깥쪽 두 모서리만 R, 연결 쪽(턱 끝)은 직각
    b = footprint(P.TT_X0, P.SEAM_X + P.LEDGE - P.LEDGE_TIP_GAP, 0, P.Z_BASE, square_right=True)
    b = b.fillet(P.BOTTOM_EDGE_R, b.faces().sort_by(Axis.Z)[0].edges())   # 바닥 바깥 모서리 R
    b = b - step_ring(P.TT_X0, P.TT_X1, cut=True, square_right=True)                # 상부 케이스 치마가 끼는 단차
    b = b - step_lead_in(P.TT_X0, P.TT_X1) - reveal_ring(P.TT_X0, P.TT_X1)
    b = b - engraving("HebuIIDXPico  TT", -50.0, 195.0, 8.0)
    j = joint_features(P.JOINT_X)
    tools = []
    for x, y in j["thumbs"]:
        tools += [cyl(x, y, P.THUMB_HOLE, -1, P.Z_BASE + 1), cyl(x, y, P.THUMB_CB_D, -1, P.THUMB_CB_H)]
    tools.append(thumb_slot(*j["thumbs"][1]))
    for x, y in j["pins"]:                                     # 다웰핀 접착 (깊이 10)
        tools.append(cyl(x, y, P.PIN_SEAT_HOLE, P.Z_BASE - P.PIN_SEAT - 0.2, P.Z_BASE + 1))
        tools.append(lead_in(x, y, P.PIN_SEAT_HOLE, P.Z_BASE, -1))
    for x, y in j["magnets"]:
        tools.append(cyl(x, y, P.MAGNET_HOLE, P.Z_BASE - P.MAGNET_DEPTH, P.Z_BASE + 1))
        tools.append(lead_in(x, y, P.MAGNET_HOLE, P.Z_BASE, -1))
        tools.append(magnet_mark(x + 9.0, y))                  # 극성 각인 'N' (턴테이블 쪽 자석은 모두 N이 위)
    for x, y in pad_screws():                                  # 패드 보드 M2 태핑
        tools.append(cyl(x, y, P.M2_TAP, P.Z_BASE - P.PAD_BOARD[2] - 6.0, P.Z_BASE))
    pw, pd, pt = P.PAD_BOARD
    # 밑면 수평 JST-SH 두 개와 미리 꽂은 플러그를 함께 내려놓는다. M2 자리와 바깥쪽 지지면 유지.
    tools.append(box(P.SEAM_X - 12, P.JOINT_X + 0.8, P.YC - 8, P.YC + 8,
                     P.Z_BASE - pt - 3.6, P.Z_BASE + 1))
    tools.append(box(P.JOINT_X - pw / 2 - 0.2, P.JOINT_X + pw / 2 + 0.2,
                     P.YC - pd / 2 - 0.2, P.YC + pd / 2 + 0.2, P.Z_BASE - pt, P.Z_BASE + 1))
    # ② 밑판 나사
    for x, y in TT_BASE_SCREWS:
        tools += cbore_hole_from_bottom(x, y, P.Z_BASE, P.TT_BASE_HOLE, P.TT_BASE_CB)
    for x, y in hub_screws():                              # 받침 기둥 고정 볼트
        tools += cbore_hole_from_bottom(x, y, P.Z_BASE, P.TT_BASE_HOLE, P.TT_BASE_CB)
    for x, y in shelf_screws():                            # 받침 선반 볼트: 카운터보어를 깊게 (M3×16 통일)
        tools += cbore_hole_from_bottom(x, y, P.Z_BASE, P.TT_BASE_HOLE, P.TT_BASE_CB, P.SHELF_CB)
    tools += [cyl(x, y, P.FOOT_D + 0.4, -1, P.FOOT_POCKET) for x, y in TT_FEET]   # 발 홈
    return cut(b, tools)


def magnet_mark(x, y, text="N"):
    """턱 윗면 자석 옆 극성 각인 (위에서 읽힘)."""
    return Pos(x, y, P.Z_BASE - P.MAGNET_MARK) * extrude(Text(text, font_size=4.0), P.MAGNET_MARK + 1)


def pad_screws():
    return [(P.JOINT_X, P.YC - P.PAD_SCREW_DY), (P.JOINT_X, P.YC + P.PAD_SCREW_DY)]


TT_BASE_SCREWS = [(-125, 18), (-125, P.DEPTH - 18), (135, 18), (135, P.DEPTH - 18),     # ② 11개: 둘레 + 가운데
                  (-138, P.YC), (-60, 14), (-60, P.DEPTH - 14), (60, 14), (60, P.DEPTH - 14),
                  (135, P.YC - 30), (135, P.YC + 30)]


def tt_case():
    """(b) 턴테이블 유닛 상부 케이스: 측벽 + 윗판(3.2) + 보스. 이음선(x=150)까지."""
    x0, x1 = P.TT_X0, P.TT_X1
    outer = tt_footprint(P.Z_BASE, P.Z_CASE)
    outer = outer.chamfer(P.CASE_TOP_CH, None, outer.faces().sort_by(Axis.Z)[-1].edges())   # 상판 밑 그림자 선
    outer = outer + step_ring(x0, x1)                             # + 밑판 단차에 끼는 치마
    inner = box(x0 + P.WALL, x1 - P.WALL, P.WALL, P.DEPTH - P.WALL, P.Z_BASE - 1, P.Z_PLATE)
    c = outer - inner
    adds = [cyl(x, y, P.CORNER_BOSS_D, P.Z_BASE, P.Z_CASE) for x, y in corner_points(x0, x1)]
    adds += [cyl(x, y, P.BASE_BOSS_D, P.Z_BASE, P.Z_CASE) for x, y in TT_BASE_SCREWS]
    if P.FILL_INTERIOR:       # 내부 채움 (내구성): 아래 tools로 부품·배선 자리만 비운다
        adds.append(footprint(x0, x1, P.Z_BASE, P.Z_PLATE + 0.5, inset=1.0))      # 외곽 R을 따라감 (직각 상자는 모서리 밖으로 나옴)
    else:                     # 가로·세로 리브 (휨 방지, §3.6)
        for y in (P.YC - 80, P.YC + 80):
            adds.append(box(x0 + P.WALL, x1 - P.WALL, y - 1.5, y + 1.5, P.Z_RIB0, P.Z_PLATE))
        for x in (-95.0, 95.0):
            adds.append(box(x - 1.5, x + 1.5, P.WALL, P.DEPTH - P.WALL, P.Z_RIB0, P.Z_PLATE))
    c = fuse(c, adds)
    tools = [cyl(0, P.YC, P.HUB_HOLE, 0, P.Z_CASE + 1)]                # 받침 기둥 통과 (기둥 중심을 잡음)
    tools.append(tube(0, P.YC, P.RING_OD + 2 * P.SHELF_KEY_CLR, P.RING_OD - 2 * P.SHELF_KEY_W - 2 * P.SHELF_KEY_CLR,
                      P.Z_CASE - P.SHELF_KEY_H - 0.2, P.Z_CASE + 1))      # 받침 위치 잡기 턱이 끼는 홈
    if P.FILL_INTERIOR:
        hub_r = P.HUB_FLANGE_D / 2 + 1.0
        tools.append(cyl(0, P.YC, 2 * hub_r, P.Z_BASE - 1, P.Z_BASE + P.HUB_FLANGE_T + 1.0))   # 기둥 플랜지 + 너트 자리
        # 배선 통로: 허브 → 이음선(턱 위 패드 보드), 끝 벽 밑을 지나 턱의 케이블 홈으로
        tools.append(box(hub_r - 4, x1 + 1, P.YC - P.CABLE_W / 2, P.YC + P.CABLE_W / 2,
                         P.Z_BASE - P.STEP_H - 1, P.Z_BASE + P.CABLE_H))      # 치마 밑까지 열어 턱으로 내려감
        tools.append(cyl(119.0, P.YC, P.LED_WIRE_HOLE, P.Z_BASE - 1, P.Z_CASE + 1))   # 받침 LED 홈으로 가는 선 (커넥터 통과)
    tools += top_bolt_tools_case(x0, x1)                                # ① 상판 볼트 + M4 너트
    for x, y in TT_BASE_SCREWS:                                         # ② 나사 + 위에서 넣는 너트
        tools.append(cyl(x, y, P.M3_HOLE, P.Z_BASE - 1, TT_BASE_NUT_Z + 0.01))
        tools.append(nut_pocket_from_top(x, y, TT_BASE_NUT_Z))
        tools.append(hex_lead_in(x, y, P.Z_CASE))
    for x, y in shelf_screws():                                         # 받침 선반 나사 관통
        tools.append(cyl(x, y, P.TT_BASE_HOLE, P.Z_BASE - 1, P.Z_CASE + 1))
    for x, y in hub_screws():                                           # 받침 기둥 볼트 끝 여유 (M3×16)
        tools.append(cyl(x, y, P.M3_HOLE, P.Z_BASE, P.BOTTOM_CB + P.BOLT_M3_SOCKET + 0.3))   # 천장 1.2
    return cut(c, tools)


def shelf_profile():
    """받침 단면 (r, z): 원작 Jumbo 베이스 단면을 Ø260 바닥·우리 높이에 맞춤."""
    rd = P.DISC_D / 2
    r_wall = rd + P.DISC_GAP_R                      # 안쪽 벽 111
    r_floor_in = r_wall - P.RECESS_FLOOR_W          # 107
    r_hole = r_floor_in - P.RECESS_CHAMFER          # 106
    z_floor = P.Z_DISC - P.DISC_T - P.RECESS_FLOOR_GAP
    r_out = P.RING_OD / 2                           # 127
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
    key = tube(0, P.YC, P.RING_OD, P.RING_OD - 2 * P.SHELF_KEY_W, P.Z_CASE - P.SHELF_KEY_H, P.Z_CASE + 0.01)
    shelf = shelf.fuse(key)                         # 밑면 바깥 위치 잡기 턱 (케이스 홈에 끼워 동심)
    led_groove = tube(0, P.YC, 2 * 124.0, 2 * 114.0, P.Z_CASE - 1, P.Z_CASE + 6.0)
    inserts = [cyl(x, y, P.TT_INSERT_HOLE, P.Z_CASE - 1, P.Z_CASE + 7.0) for x, y in shelf_screws()]   # M3 황동 인서트
    return cut(shelf - led_groove, inserts)


def tt_led_ring():
    """받침 밑면 홈 안의 LED 링 (투명 받침 전체로 빛이 번짐)."""
    return tube(0, P.YC, 2 * 123.5, 2 * 120.5, P.Z_CASE, P.Z_CASE + 5.0)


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
        (16.05, zr(0.2)), (18.05, zr(0.2)), (18.05, zr(4.0)), (27.0, zr(4.0)), (27.0, zr(9.4)),      # 원작 24.05: 나사 머리 홈이 옆으로 터져 넓힘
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
             ]                                                                      # 원작의 가운데 M2.5 자리는 쓰지 않으므로 메움
    for x, y in at45(P.DISC_SCREW_R):                                                # 원반 M3 + 너트
        tools += [cyl(x, y, 3.6, zr(0.0) - 1, zr(6.0) + 1),
                  Pos(x, y, zr(0.0) - 1) * Rot(0, 0, 15) * extrude(M3_NUT_HEX, 5.5)]     # 평평한 면이 자석 쪽 (벽 1.65), 천장 1.5
    return cut(m, tools)


def tt_magnet():
    return cyl(0, P.YC, 5.0, zr(0.4), zr(2.4))


def tt_hub():
    """받침 기둥 (우리 추가): 밑판에서 베어링 시트까지. 시트 돌기 자리, 센서 보드 선반, 배선 구멍."""
    z_top = zr(4.0)                    # 베어링 시트 플랜지 밑면
    z_spig = zr(0.2)                   # 시트 돌기 밑면 = 선반
    z_board = zr(0.4) - P.SENSOR_GAP - P.SENSOR_BOARD[2]   # 자석 하면에서 SENSOR_GAP 아래에 보드 윗면
    h = fuse(cyl(0, P.YC, P.HUB_OD, P.Z_BASE, z_top), [cyl(0, P.YC, P.HUB_FLANGE_D, P.Z_BASE, P.Z_BASE + P.HUB_FLANGE_T)])
    tools = [cyl(0, P.YC, 36.4, z_spig, z_top + 1),          # 시트 돌기 Ø36.1
             box(-11.8, 11.8, P.YC - 11.8, P.YC + 11.8, z_board, z_spig + 0.01),     # 센서 보드 23×23 (대각 32.5)
             box(-5, 5, P.YC - 18, P.YC, P.Z_BASE - 1, z_spig + 0.01),  # JST-SH 플러그
             cyl(0, P.YC, 26.0, P.Z_BASE - 1, z_board + 0.01),   # 보드 모서리가 걸리는 선반 아래 배선 공간
             box(0, P.HUB_OD, P.YC - P.CABLE_W / 2, P.YC + P.CABLE_W / 2, P.Z_BASE - 1, P.Z_BASE + P.CABLE_H)]
    tools += [cyl(x, y, P.TT_INSERT_HOLE, z_top - 6, z_top + 1) for x, y in at45(P.SEAT_SCREW_R)]   # M3 접착 인서트
    tools += [cyl(x, y, P.M3_HOLE, zr(7.2) - 12 - 1, z_top) for x, y in at45(P.SEAT_SCREW_R)]   # M3×12 볼트 끝
    for x, y in hub_screws():                                       # 밑판 고정 M3: 관통 + 윗면 너트 육각 포켓 (회전 방지)
        tools.append(cyl(x, y, P.M3_HOLE, P.Z_BASE - 1, P.Z_BASE + P.HUB_FLANGE_T + 1))
        tools.append(Pos(x, y, HUB_NUT_Z) * extrude(M3_NUT_HEX, P.Z_BASE + P.HUB_FLANGE_T + 1 - HUB_NUT_Z))
    return cut(h, tools)


def tt_disc():
    """Ø220 원반 (3mm CNC 아크릴). 바깥 모서리 위·아래 C0.8, M3 ×4 (R7.4)."""
    d = cyl(0, P.YC, P.DISC_D, P.Z_DISC - P.DISC_T, P.Z_DISC)
    d = d.chamfer(P.DISC_EDGE_C, None, d.edges().filter_by(GeomType.CIRCLE))
    return cut(d, [cyl(x, y, 3.2, P.Z_DISC - P.DISC_T - 1, P.Z_DISC + 1) for x, y in at45(P.DISC_SCREW_R)])


def tt_sensor_board():
    """TMAG5273 센서 보드 (pcb/tt_sensor): 판 윗면 = 자석 하면에서 SENSOR_GAP 아래."""
    z1 = zr(0.4) - P.SENSOR_GAP
    return PS.board("tt_sensor", z1 - P.SENSOR_BOARD[2], {}, "센서 보드 부품")


def tt_pad_board():
    """포고 대상 패드 보드 (pcb/tt_pad): 턱 홈, 윗면 = 밑판 윗면. 밑면 JST-SH 2개."""
    return PS.board("tt_pad", P.Z_BASE - P.PAD_BOARD[2], {}, "패드 보드 JST-SH")




def dowel(x, y, z0):
    """ISO 8734 다웰핀 (양 끝 모따기 0.5)."""
    d = cyl(x, y, P.PIN_D, z0, z0 + P.PIN_LEN)
    return d.chamfer(0.5, None, d.edges().filter_by(GeomType.CIRCLE))


def tt_pins():
    return [dowel(x, y, P.Z_BASE - P.PIN_SEAT) for x, y in JOINT_A["pins"]]


def tt_ledge_cover():
    """분리 보관용 턱 덮개 (8001): 다웰핀·패드를 덮고 턱의 자석에 붙는다. 조립에는 쓰지 않는다."""
    x0, x1 = P.SEAM_X + 0.4, P.SEAM_X + P.LEDGE - P.LEDGE_TIP_GAP
    y0, y1 = P.YC - P.MAGNET_DY - 8.0, P.YC + P.MAGNET_DY + 8.0
    z1 = P.Z_BASE + P.PIN_LEN - P.PIN_SEAT + 2.0
    c = rbox((x0 + x1) / 2, P.YC, x1 - x0, y1 - y0, 3.0, P.Z_BASE, z1)
    c = c.fillet(1.0, c.faces().sort_by(Axis.Z)[-1].edges())
    tools = [cyl(x, y, P.PIN_D + 0.6, P.Z_BASE - 1, z1 - 2.0 + 0.5) for x, y in JOINT_A["pins"]]
    tools.append(box(x0 - 1, x1 + 1, P.YC - P.PAD_BOARD[1] / 2 - 4, P.YC + P.PAD_BOARD[1] / 2 + 4,
                     P.Z_BASE - 1, P.Z_BASE + 2.0))                     # 패드·M2 머리에 닿지 않게
    tools += [cyl(x, y, P.MAGNET_HOLE, P.Z_BASE - 1, P.Z_BASE + P.MAGNET_DEPTH) for x, y in JOINT_A["magnets"]]
    return cut(c, tools)


def tt_magnets():
    return [cyl(x, y, P.MAGNET_D, P.Z_BASE - P.MAGNET_T, P.Z_BASE) for x, y in JOINT_A["magnets"]]


# ================================================================ 키 유닛
# ② 12개: 밑판 ↔ 틀. 키 유닛 중심 x 273 기준 좌우 대칭, 모두 틀의 테두리 안 (창 밖)
KEY_BASE_SCREWS = [(183.0, 40.0), (183.0, 105.0), (183.0, 180.0), (183.0, P.DEPTH - 40),
                   (363.0, 40.0), (363.0, 105.0), (363.0, 180.0), (363.0, P.DEPTH - 40),
                   (230.0, 20.0), (320.0, 20.0), *P.KEY_CASE_DATUM]
# ③ 4개: 밑판 ↔ PCB. 힘을 받는 곳만: 포고 옆 2 (포고 반력), USB-C 쪽 2 (케이블 꽂고 빼는 힘).
# 나머지는 나사가 필요 없다: 버튼 몸통이 PCB 윗면에 앉고 걸쇠로 상판 밑에 걸려 있어 PCB를 위에서 막고, 밑은 소켓 받침이 받친다.
# 모두 PCB에 이미 있는 Ø3.4 구멍이다 (H1~H3, H5는 비워 둔다).
KEY_PCB_SCREWS = [(183.0, P.YC), (363.0, P.YC)] + [(P.PANEL_X0 + px, P.AUX_KEYS[0][1]) for px in (P.BLACK_PX[0], P.BLACK_PX[2])]


def datum_post(points, i, z0, z1):
    """PCB Ø7.6 구멍에 끼우는 위치 기준: 0 = 원형, 1 = X로 좁힌 타원 (방향만 잡음)."""
    x, y = points[i]
    sk = Circle(P.DATUM_D / 2) if i == 0 else Ellipse(P.DATUM_SLIM / 2, P.DATUM_D / 2)
    return Pos(x, y, z0) * extrude(sk, z1 - z0)


def pogo_pad_boxes():
    """포고 백업 탄성 패드: 포트마다 납땜 줄 양옆으로 하나씩."""
    pw, pl = P.POGO_PAD_STRIP
    xs = [sum(x for x, _ in j["pogos"]) / len(j["pogos"]) + s * P.POGO_PAD_DX for j in (JOINT_A, JOINT_B) for s in (-1, 1)]
    return [box(c - pw / 2, c + pw / 2, P.YC - pl / 2, P.YC + pl / 2, P.Z_PCB1, P.Z_PCB1 + P.POGO_PAD_GAP) for c in xs]


def pogo_solder():
    """포고 32개의 윗면 꼬리 + 납땜 (패드 Ø1.2, 꼬리 끝까지 채운 것으로 본다. 꼬리·PCB 두께 공차 0.31 포함)."""
    return [cyl(x, y, P.POGO_SOLDER_D, P.Z_PCB1, P.Z_PCB1 + P.POGO_TAIL + 0.31) for j in (JOINT_A, JOINT_B) for x, y in j["pogos"]]


def pogo_backup_xs():
    """포고 백업 패드의 x 범위: 포트 A, 포트 B (키 유닛 중심 기준 180°)."""
    a0, a1 = P.POGO_BACKUP_X
    xc2 = P.KEY_X0 + P.KEY_X1
    return [(a0, a1), (xc2 - a1, xc2 - a0)]


def key_base():
    """(a) 키 유닛 밑판: 양 끝 립 아래 25mm는 비운다 (턱이 들어올 자리). PCB를 직접 붙잡는다 (③ 받침 + 위치 기준 기둥)."""
    x0, x1 = P.KEY_X0 + P.LEDGE, P.KEY_X1 - P.LEDGE
    b = box(x0, x1, 0, P.DEPTH, 0, P.Z_BASE)
    b = b.fillet(P.BOTTOM_EDGE_R, b.edges().filter_by(Axis.X).filter_by(lambda e: e.center().Z < 0.1))   # 앞·뒤 바닥 모서리 R
    only = box(x0 - 1, x1 + 1, -1, P.DEPTH + 1, -50, 50)
    clr, floor = P.KEY_STEP_CLR, P.KEY_STEP_FLOOR
    b = b - ((step_ring(P.KEY_XA, P.KEY_XB, cut=True, clr=clr, floor=floor) + step_lead_in(P.KEY_XA, P.KEY_XB, clr=clr)
              + reveal_ring(P.KEY_XA, P.KEY_XB, floor=floor)) & only)
    z = P.Z_BASE - 0.01
    posts = [cyl(*sw_xy(x, y, dx, dy), P.SOCKET_POST_D, z, P.Z_PCB0 - P.SOCKET_POST_GAP)   # 소켓 받침 기둥 (+ PORON 패드)
             for x, y in P.MAIN_KEYS + P.AUX_KEYS for dx, dy in P.SOCKET_POSTS]
    posts += [cyl(x, y, P.KEY_PCB_POST_D, z, P.Z_PCB0) for x, y in KEY_PCB_SCREWS]         # ③ PCB 받침
    posts += [datum_post(P.KEY_BASE_DATUM, i, z, P.Z_CASE) for i in (0, 1)]                # 위치 기준 + 상판 받침
    b = b.fuse(*posts)
    b = b - engraving("HebuIIDXPico", 276.0, 112.0, 10.0)
    for text, y in (("based on iidx_pico by whowechina", 95.0), ("CC BY-NC 4.0", 85.0)):
        b = b - engraving(text, 276.0, y, 6.5)
    tools = []
    for x, y in KEY_BASE_SCREWS:
        tools += cbore_hole_from_bottom(x, y, P.Z_BASE, P.KEY_BASE_HOLE, P.KEY_BASE_CB_D)
    for x, y in KEY_PCB_SCREWS:
        tools += cbore_hole_from_bottom(x, y, P.Z_PCB0, P.KEY_BASE_HOLE, P.KEY_BASE_CB_D, face=P.KEY_PCB_CB)
    for _, x, y in P.TACTS:                        # 탭트 스위치 누름 구멍 (BOOTSEL, GPIO1, GPIO0)
        tools.append(cyl(x, y, P.TACT_HOLE, -1, P.Z_BASE + 1))
    tools += [cyl(x, y, P.FOOT_D + 0.4, -1, P.FOOT_POCKET) for x, y in KEY_FEET]   # 발 홈
    return cut(b, tools)


def key_end_filler(at_right=True):
    """쓰지 않는 쪽 립 밑을 채우는 받침 (HARDWARES.md 미정 사항, 제안)."""
    j = JOINT_B if at_right else JOINT_A
    x0 = P.KEY_X1 - P.LEDGE if at_right else P.KEY_X0
    g0, g1 = (P.KEY_FILLER_GAP, 0.2) if at_right else (0.2, P.KEY_FILLER_GAP)     # 밑판 쪽 틈은 레진 오차만큼 크게
    f = key_footprint(0, P.Z_BASE) & box(x0 + g0, x0 + P.LEDGE - g1, -1, P.DEPTH + 1, -1, P.Z_BASE + 1)
    inner_x = x0 + g0 if at_right else x0 + P.LEDGE - g1            # 키 밑판과 맞닿는 안쪽 끝은 그대로
    bottom = f.faces().sort_by(Axis.Z)[0]
    f = f.fillet(P.BOTTOM_EDGE_R, [e for e in bottom.edges() if abs(e.center().X - inner_x) > 0.05])
    cx = sum(x for x, _ in j["pogos"]) / len(j["pogos"])
    tools = [box(cx - 4, cx + 4, P.YC - 12, P.YC + 12, P.Z_BASE - 1.5, P.Z_BASE + 1)]
    for i, (x, y) in enumerate(j["thumbs"]):
        tools += [cyl(x, y, P.THUMB_HOLE, -1, P.Z_BASE + 1), cyl(x, y, P.THUMB_CB_D, -1, P.THUMB_CB_H)]
        if i:
            tools.append(thumb_slot(x, y))
    return cut(f, tools)


def _latch(s, xw, y0, y1):
    """걸쇠 돌기: 아래는 삽입 경사, 위는 수평 유지면 (상판 밑에 걸림). s = ±1, xw = 몸통 바깥면."""
    z1, out = P.Z_SKIN - P.LATCH_GAP_Z, P.LATCH_OUT
    pts = [(-0.3, P.Z_PLATE), (0.1, P.Z_PLATE), (out, z1 - 0.5), (out, z1), (-0.3, z1)]
    wire = Wire.make_polygon([Vector(xw + s * a, y0, z) for a, z in pts], close=True)
    return extrude(Face(wire), amount=y1 - y0, dir=(0, 1, 0))


def button(x, y, main=True):
    """버튼 유닛 (MJF PA12 검정): 산와 OBSA-45UK 테두리 + 상판을 지나 PCB 윗면에 앉는 몸통 + MX 스위치 턱 1.5 + 걸쇠 2개."""
    (bw, bd), (ww, wd) = (P.BEZEL, P.WELL) if main else ((P.AUX_BEZEL,) * 2, (P.AUX_WELL,) * 2)
    T, g = P.BTN_WALL, P.LATCH_SLOT
    ow, od = ww + 2 * T, wd + 2 * T
    z_fl = P.Z_TOP + P.BTN_FLANGE_GAP                         # 테두리 밑면
    cw, ch = P.BEZEL_OUT_CH
    z1 = P.Z_BEZEL - ch
    b = rbox(x, y, bw, bd, P.BEZEL_R, z_fl, z1)
    b = b.fuse(frustum(x, y, bw, bd, P.BEZEL_R, z1, bw - 2 * cw, bd - 2 * cw, 0.5, P.Z_BEZEL),
               rbox(x, y, ow, od, P.WELL_R + T, P.Z_PCB1, z_fl + 0.01))
    iw, ih = P.BEZEL_IN_CH
    tools = [rbox(x, y, ww, wd, P.WELL_R, P.Z_PLATE, P.Z_BEZEL + 1),                     # 키캡 우물
             rbox(x, y, ww, wd, P.WELL_R, P.Z_PCB1 - 1, P.Z_LEDGE0),                     # 스위치·스태빌 자리
             frustum(x, y, ww, wd, P.WELL_R, P.Z_BEZEL - ih, ww + 2 * iw, wd + 2 * iw, P.WELL_R + iw, P.Z_BEZEL + 0.01),
             box(x - P.SW_HOLE / 2, x + P.SW_HOLE / 2, y - P.SW_HOLE / 2, y + P.SW_HOLE / 2, P.Z_LEDGE0 - 1, P.Z_PLATE + 1)]
    if main:                                                                             # 2U 스태빌라이저
        sw, sd = P.STAB_CUT
        tools += [box(x - sw / 2, x + sw / 2, y + s * P.STAB_DY - sd / 2, y + s * P.STAB_DY + sd / 2,
                      P.Z_LEDGE0 - 1, P.Z_PLATE + 1) for s in (-1, 1)]
    root, tip, lw = P.LATCH_ARM["main" if main else "aux"]
    za, zb = P.Z_PLATE, z_fl - g - 0.1                        # 팔 높이 범위 (위 틈 + 테두리 밑 0.1)
    for s in (-1, 1):
        a, c = sorted((x + s * (ww / 2 - 0.01), x + s * (ow / 2 + 0.01)))
        tools += [box(a, c, y + root, y + tip + g, za - g, za), box(a, c, y + root, y + tip + g, zb, zb + g),
                  box(a, c, y + tip, y + tip + g, za - g, zb + g)]
        tools += [Pos(x + s * (ww + T) / 2, y + root, z) * Rot(0, 90, 0) * Cylinder(g / 2 + 0.1, T + 0.1)   # 뿌리 쪽 끝은 둥글게
                  for z in (za - g / 2, zb + g / 2)]
        a, c = sorted((x + s * (ww / 2 - 1.9), x + s * (ww / 2 + 0.01)))
        tools.append(box(a, c, y + root, y + tip + g, za - 0.35, za + 0.01))                   # 팔이 안으로 휠 때 턱에 닿지 않게
    b = cut(b, tools)
    return b.fuse(*[_latch(s, x + s * ow / 2, y + tip - 0.4 - lw, y + tip - 0.4) for s in (-1, 1)])


def button_hole_size(main=True):
    """상판 구멍 (폭, 깊이)."""
    w, d = P.WELL if main else (P.AUX_WELL,) * 2
    k = 2 * (P.BTN_WALL + P.BTN_HOLE_CLR)
    return w + k, d + k


def key_window(z0, z1):
    """틀의 창: 버튼 줄마다 테두리 + KEY_WIN_MARGIN. 검은 줄(3개)은 흰 줄(4개)보다 안으로 들어온다."""
    m = P.KEY_WIN_MARGIN
    white = [k for k in P.MAIN_KEYS if k[1] == min(y for _, y in P.MAIN_KEYS)]
    black = [k for k in P.MAIN_KEYS if k not in white]
    def half(keys, w):                             # 줄의 반폭 (키 유닛 중심 기준)
        return max(abs(x - KEY_XC) for x, _ in keys) + w / 2 + m
    bw, bd = P.BEZEL
    y0 = white[0][1] - bd / 2 - m
    ya = (white[0][1] + black[0][1]) / 2           # 흰 줄과 검은 줄 테두리 사이 가운데
    yb = black[0][1] + bd / 2 + m
    y1 = P.AUX_KEYS[0][1] + P.AUX_BEZEL / 2 + m
    hw, hb = half(white, bw), half(black, bw)
    pts = [(hw, y0), (hw, ya), (hb, ya), (hb, yb), (hw, yb), (hw, y1)]
    pts = [(KEY_XC + x, y) for x, y in pts] + [(KEY_XC - x, y) for x, y in reversed(pts)]
    sk = Face(Wire.make_polygon([Vector(x, y, 0) for x, y in pts], close=True))
    inner = [v for v in sk.vertices() if min(abs(v.Y - ya), abs(v.Y - yb)) < 0.01]
    sk = sk.fillet_2d(P.KEY_WIN_STEP_R, inner)
    outer = [v for v in sk.vertices() if min(abs(v.Y - y0), abs(v.Y - y1)) < 0.01]
    sk = sk.fillet_2d(P.KEY_WIN_R, outer)
    return Pos(0, 0, z0) * extrude(sk, z1 - z0, dir=(0, 0, 1))


def key_case():
    """(b) 키 유닛 상부 케이스 = 가운데가 뚫린 틀 (8001). 버튼·스위치는 버튼 유닛이, PCB는 밑판이 잡는다."""
    x0, x1 = P.KEY_XA, P.KEY_XB
    outer = key_footprint(P.Z_BASE, P.Z_CASE)
    outer = outer.chamfer(P.CASE_TOP_CH, None, outer.faces().sort_by(Axis.Z)[-1].edges())   # 상판 밑 그림자 선
    outer = outer + (step_ring(x0, x1)                    # 치마: 키 밑판이 있는 앞·뒤 변만
             & box(P.KEY_X0 + P.LEDGE + 0.2, P.KEY_X1 - P.LEDGE - 0.2, -1, P.DEPTH + 1, -50, 50))
    c = outer - footprint(x0, x1, P.Z_BASE - 1, P.Z_LEDGE0, inset=P.KEY_WALL)
    z_fill = P.Z_PCB1 + P.KEY_FILL_GAP
    adds = [footprint(x0, x1, z_fill, P.Z_LEDGE0 + 0.5, inset=1.0)]          # 내부 채움: 외곽 R을 따라감
    # 보스: ① 상판 나사(모서리), ② 밑판 나사 (둘은 PCB 위치 기준 겸용), 이음부 결합 볼트·정렬 핀·자석
    adds += [cyl(x, y, P.CORNER_BOSS_D, P.Z_BASE, P.Z_CASE) for x, y in corner_points(x0, x1)]
    adds += [cyl(x, y, P.KEY_BOSS_D, P.Z_BASE, P.Z_LEDGE0) for x, y in KEY_BASE_SCREWS if (x, y) not in P.KEY_CASE_DATUM]
    adds += [datum_post(P.KEY_CASE_DATUM, i, P.Z_BASE, P.Z_LEDGE0) for i in (0, 1)]
    adds += [box(*xs, P.YC - P.POGO_BACKUP_HALF_Y, P.YC + P.POGO_BACKUP_HALF_Y, P.Z_PCB1 + P.POGO_PAD_GAP, z_fill + 0.5)
             for xs in pogo_backup_xs()]                     # 포고 백업 (탄성 패드를 끼움)
    for j in (JOINT_A, JOINT_B):
        adds += [cyl(x, y, 10.0, P.Z_BASE, P.Z_LEDGE0) for x, y in j["thumbs"]]
        adds += [cyl(x, y, P.PIN_BOSS_D, P.Z_BASE, P.Z_LEDGE0) for x, y in j["pins"]]
        adds += [cyl(x, y, P.KEY_MAGNET_BOSS_D, P.Z_BASE, P.Z_LEDGE0) for x, y in j["magnets"]]
    c = fuse(c, adds)

    ub = pcb_bbox("USB-C")  # USB-C 몸체 자리 (KiCad 모델 + 여유)
    k = P.KEY_USB_CLR
    tools = [key_window(P.Z_BASE - 1, P.Z_CASE + 1),                         # 창
             box(ub.min.X - k, ub.max.X + k, ub.min.Y - k, P.DEPTH, P.Z_PCB1 - 0.5, ub.max.Z + 0.5)]
    tools += top_bolt_tools_case(x0, x1)            # ① 상판 볼트 + M4 인서트
    for x, y in KEY_BASE_SCREWS:                    # ② 나사 + 위에서 넣는 너트
        tools.append(cyl(x, y, P.M3_HOLE, P.Z_BASE - 1, KEY_NUT_Z + 0.01))
        tools.append(nut_pocket_from_top(x, y, KEY_NUT_Z))
        tools.append(hex_lead_in(x, y, P.Z_CASE))
    z_nut = P.Z_PCB0 + P.PCB_T + P.KEY_PCB_WASHER[1] + 2.4
    tools += [cyl(x, y, P.KEY_PCB_WASHER[0] + 2.0, P.Z_PCB1 - 0.1, z_nut + 0.8) for x, y in KEY_PCB_SCREWS]   # ③ 너트 자리 (포고 옆 둘)
    for j in (JOINT_A, JOINT_B):                     # 포고 꼬리·납땜 자리
        cx = sum(x for x, _ in j["pogos"]) / len(j["pogos"])
        w, l, h = P.POGO_POCKET
        tools.append(box(cx - w / 2, cx + w / 2, P.YC - l / 2, P.YC + l / 2, P.Z_PCB1 - 0.1, P.Z_PCB1 + h))
    for j in (JOINT_A, JOINT_B):
        for x, y in j["thumbs"]:                    # 결합 볼트 → 위에서 넣는 너트
            tools.append(cyl(x, y, P.THUMB_HOLE, P.Z_BASE - 1, KEY_NUT_Z + 0.01))
            tools.append(nut_pocket_from_top(x, y, KEY_NUT_Z))
            tools.append(hex_lead_in(x, y, P.Z_CASE))
        for x, y in j["pins"]:                      # 부싱 자리 (맞춤 접착)
            tools += bush_pocket(x, y)
        for x, y in j["magnets"]:
            tools.append(cyl(x, y, P.MAGNET_HOLE, P.Z_BASE - 1, P.Z_BASE + P.MAGNET_DEPTH))
            tools.append(lead_in(x, y, P.MAGNET_HOLE, P.Z_BASE, +1))
    w, zt, r = P.KEY_USB_WIN                         # USB-C 개구부 (뒤쪽 벽, 밑이 열린 문 모양)
    pl = _Plane(origin=(P.USB_X, P.DEPTH + 1, 0), x_dir=(-1, 0, 0), z_dir=(0, 1, 0))
    door = fillet([v for v in (Pos(0, (zt + P.Z_BASE) / 2) * Rectangle(w, zt - P.Z_BASE)).vertices() if v.Y > zt - 0.1], r)
    tools.append(extrude(pl * door, -(P.KEY_WALL + 3)))
    return cut(c, tools)


KEY_PCB_GROUPS = {"HRO_TYPE-C": "USB-C", "SW_Hotswap": "핫스왑 소켓", "Pogo_THT": "포고 2x8 ×2",
                  "LED_SK6812": "키 LED SK6812MINI-E ×11", "SW_Push": "택트 스위치 ×3"}


@functools.cache
def key_pcb_parts():
    """메인 PCB (pcb/main_v2): 판 + 부품 무리 [(이름, 모양)]. 판 밑면 = Z_PCB0."""
    return PS.board("main", P.Z_PCB0, KEY_PCB_GROUPS, "PCB 밑면 수동 부품·IC", top_other="RP2040 회로")


def pcb_bbox(name):
    return dict(key_pcb_parts())[name].bounding_box(optimal=False)


def pcb_bottom_parts():
    """메인 PCB 밑면 부품 하나하나의 외곽 상자 (소켓·LED·수동 부품·IC·택트·포고)."""
    out = []
    for name, shape in key_pcb_parts():
        if name in ("판", "동박", "마스크", "실크"):
            continue
        for c in shape.children:
            b = c.bounding_box(optimal=False)
            if b.min.Z < P.Z_PCB0 - 0.05:
                out.append(b)
    return out




def cross(x, y, a, b, z0, z1):
    """MX 십자 (가로·세로 팔 길이 a, 두께 b)."""
    return box(x - a / 2, x + a / 2, y - b / 2, y + b / 2, z0, z1).fuse(
        box(x - b / 2, x + b / 2, y - a / 2, y + a / 2, z0, z1))


def sw_xy(x, y, dx, dy):
    """스위치 중심 (x, y) 기준 오프셋을 SWITCH_ROT만큼 돌린 전역 좌표."""
    a = math.radians(P.SWITCH_ROT)
    return x + dx * math.cos(a) - dy * math.sin(a), y + dx * math.sin(a) + dy * math.cos(a)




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


def keycap(x, y, w, d, stabs=False, *, variant="short"):
    """키캡 (8001, LED 투과): 산와 OBSA-45UK 외형 + MX 십자 소켓.
    - 윗면: 짧은 변(X) 단면이 볼록한 호 (CAP_CROWN_R, 긴 변으로는 곧음), 옆면 수직, 윗모서리 CAP_TOP_CH
    - 행정: 치마 끝이 턱 위 정지 패드(stop_pads)에 닿아 멈춘다 (CAP_TRAVEL)
    - 치마 두께 CAP_WALL, 천장 CAP_ROOF (호 때문에 가장 얇은 곳 0.85)
    - 스템 보스: 천장 밑에서 스위치 하우징 윗면(놓은 상태)까지. 소켓은 스템보다 CAP_STEM_GAP 깊다
    - stabs=True: 2U 스태빌 보스 2개 (키 세로축 ±STAB_DY)
    - 보스와 벽을 잇는 리브는 두지 않는다: 끝까지 눌렀을 때 스위치·스태빌 하우징에 닿기 때문"""
    travel, _ = P.CAP_TRAVEL[variant]
    skirt_z = P.Z_PLATE + P.STOP_PAD_T + travel
    roof0 = P.Z_CAP - P.CAP_ROOF
    r, zc = P.CAP_CROWN_R, P.Z_CAP - P.CAP_CROWN_R
    def arc(radius):                                # 긴 변(Y) 방향으로 누운 원기둥: 윗면·천장 밑면의 호
        return Pos(x, y, zc) * Rot(90, 0, 0) * Cylinder(radius, 4 * d)
    boss0 = P.Z_PLATE + P.MX_HOUSING_TOP            # 보스 밑 = 스템 십자 시작 (놓은 상태)
    body = rbox(x, y, w, d, P.CAP_R, skirt_z, P.Z_CAP + 1) & arc(r)
    z_edge = zc + math.sqrt(r * r - (w / 2) ** 2)   # 옆 끝의 윗면 높이
    body = body.chamfer(P.CAP_TOP_CH, None, body.edges().filter_by(lambda e: e.bounding_box().min.Z > z_edge - 0.05))
    inner = rbox(x, y, w - 2 * P.CAP_WALL, d - 2 * P.CAP_WALL, max(P.CAP_R - P.CAP_WALL, 0.3), skirt_z - 1, roof0)
    flat = inner & box(x - P.CAP_FLAT_X, x + P.CAP_FLAT_X, y - d, y + d, skirt_z - 2, roof0)
    cap = body - (inner & arc(r - P.CAP_ROOF)) - flat
    centers = [(x, y)] + ([(x, y + s * P.STAB_DY) for s in (-1, 1)] if stabs else [])
    bosses = [cyl(cx, cy, P.CAP_BOSS_D, boss0, roof0 + 0.01) for cx, cy in centers]
    cap = cap.fuse(*bosses)
    sockets = [cross(cx, cy, *P.MX_CROSS, boss0 - 1, boss0 + P.MX_STEM_PROTRUDE + P.CAP_STEM_GAP) for cx, cy in centers]
    return cut(cap, sockets)


def stop_pads(x, y, main=True):
    """행정 정지 패드: 버튼 우물의 앞뒤 끝 턱 위에 붙이는 얇은 띠 2개. 키캡 치마의 짧은 변이 닿는다."""
    d = P.WELL[1] if main else P.AUX_WELL
    half = P.STOP_PAD_L["main" if main else "aux"] / 2
    out = []
    for s in (-1, 1):
        a, b = sorted((y + s * (d / 2 - 0.2), y + s * (d / 2 - 0.2 - P.STOP_PAD_W)))
        out.append(box(x - half, x + half, a, b, P.Z_PLATE, P.Z_PLATE + P.STOP_PAD_T))
    return out


def top_plate(x0, x1, holes, bolt_hole=P.TOP_BOLT_HOLE):
    """(c) 투명 아크릴 상판 (CNC): 윗면 45° 모따기, 모서리 ① 상판 볼트 4점 (ISO 7380-1 M4 버튼머리)."""
    t = footprint(x0, x1, P.Z_SKIN, P.Z_TOP)
    # 윗면 바깥 테두리 45° 모따기 (구멍을 뚫기 전이라 윗면 모서리 = 바깥 테두리뿐)
    t = t.chamfer(P.TOP_EDGE_CH, None, t.faces().sort_by(Axis.Z).last.edges())
    tools = list(holes)
    tools += [cyl(x, y, bolt_hole, P.Z_SKIN - 1, P.Z_TOP + 1) for x, y in corner_points(x0, x1)]   # ① 상판 볼트
    return cut(t, tools)


def skin(x0, x1, holes, bolt_hole=P.TOP_BOLT_HOLE + 0.5):
    s = footprint(x0, x1, P.Z_CASE, P.Z_SKIN, inset=0.5)
    tools = list(holes)
    tools += [cyl(x, y, bolt_hole, P.Z_CASE - 1, P.Z_SKIN + 1) for x, y in corner_points(x0, x1)]
    return cut(s, tools)


def key_top_holes(z0, z1, skin_sheet=False):
    """버튼 몸통이 지나가는 구멍. 스킨은 상판 밑의 걸쇠(±X)를 피해 폭만 더 넓게 (테두리가 덮는다)."""
    out = []
    for keys, main in ((P.MAIN_KEYS, True), (P.AUX_KEYS, False)):
        w, d = button_hole_size(main)
        if skin_sheet:
            w = w - 2 * P.BTN_HOLE_CLR + 2 * (P.LATCH_OUT + 0.6)
        out += [rbox(x, y, w, d, P.BTN_HOLE_R, z0, z1) for x, y in keys]
    return out


def tt_top_holes(z0, z1):
    return [cyl(0, P.YC, P.TT_TOP_HOLE, z0, z1)]


# ================================================================ 조립
# (이름, 형상, 색 RGB, 투명도, 레진 출력 여부, 층)
CLEAR = (0.80, 0.90, 0.95)
RESIN = (0.70, 0.85, 0.92)
BUTTON = (0.07, 0.07, 0.08)


PCB_COLORS = {"판": (0.06, 0.06, 0.07), "동박": (0.85, 0.65, 0.2), "마스크": (0.035, 0.035, 0.04), "실크": (0.95, 0.95, 0.93), "RP2040 회로": (0.06, 0.06, 0.07), "USB-C": (0.8, 0.8, 0.82),
              "핫스왑 소켓": (0.92, 0.92, 0.9), "포고 2x8 ×2": (0.9, 0.7, 0.2), "키 LED SK6812MINI-E ×11": (0.97, 0.97, 0.95),
              "택트 스위치 ×3": (0.15, 0.15, 0.17)}
PCB_KINDS = {"핫스왑 소켓": "hw:MX 핫스왑 소켓 (Kailh CPG151101S11)|11", "포고 2x8 ×2": "hw:포고 핀 2.54 (SMD, 경질 금도금)|32"}


def pcb_parts(groups, rename, layer, board_rgb=None):
    """pcb_step.board() 결과 → 부품 목록 항목. 판은 rename으로 이름을 바꾼다."""
    out = []
    for name, shape in groups:
        rgb = board_rgb if (name == "판" and board_rgb) else PCB_COLORS.get(name, (0.3, 0.3, 0.33))
        out.append((rename.get(name, name), shape, rgb, 1.0, PCB_KINDS.get(name), layer))
    return out


def build_turntable_unit():
    z0, z1 = P.Z_CASE - 1, P.Z_TOP + 1
    return [
        ("(a) 밑판 + 턱", tt_base(), RESIN, 0.55, "stl:tt_base", 0),
        ("(b) 상부 케이스", tt_case(), RESIN, 0.55, "stl:tt_case", 2),
        ("받침 선반 Ø254", tt_ring(), RESIN, 0.6, "stl:tt_ring", 4),
        ("LED 링", tt_led_ring(), (1.0, 0.35, 0.8), 1.0, None, 4),
        ("받침 기둥", tt_hub(), RESIN, 0.6, "stl:tt_hub", 1),
        ("베어링 시트 (원작 2B)", tt_bearing_seat(), RESIN, 0.6, "stl:tt_bearing_seat", 2),
        ("6705-2RS 25×32×4 ×2", Compound(tt_bearings()), (0.6, 0.6, 0.65), 1.0, "hw:베어링 6705-2RS 25×32×4|2", 3),
        ("자석 시트 (원작 2B)", tt_magnet_seat(), RESIN, 0.6, "stl:tt_magnet_seat", 3),
        ("자석 5×2", tt_magnet(), (0.4, 0.4, 0.45), 1.0, "hw:센서 자석 Ø5×2 (직경 방향 착자)|1", 3),
        ("원반 시트 (원작 2B)", tt_disc_seat(), RESIN, 0.6, "stl:tt_disc_seat", 5),
        ("원반 Ø220 (CNC 아크릴)", tt_disc(), (0.08, 0.08, 0.1), 1.0, "dxf:tt_disc", 6),
    ] + pcb_parts(tt_sensor_board(), {"판": "센서 보드 TMAG5273", "동박": "센서 보드 동박"}, 1) \
      + pcb_parts(tt_pad_board(), {"판": "패드 보드 2x8", "동박": "패드 보드 동박 (포고 대상 패드)"}, 0, board_rgb=(0.85, 0.65, 0.15)) + [
        ("정렬 다웰핀 Ø6×20 ×2", Compound(tt_pins()), (0.75, 0.75, 0.8), 1.0, "hw:정렬 핀 Ø6×20 g6 (경화 연삭, H7 부싱과 틈 있음)|2", 0),
        ("자석 ×2", Compound(tt_magnets()), (0.4, 0.4, 0.45), 1.0, "hw:이음 자석 Ø10×2 (네오디뮴)|2", 0),
        ("스킨 (턴테이블)", skin(P.TT_X0, P.TT_X1, tt_top_holes(z0, z1)), (0.95, 0.5, 0.15), 0.35, "dxf:tt_skin", 3),
        ("(c) 아크릴 상판", top_plate(P.TT_X0, P.TT_X1, tt_top_holes(z0, z1)), CLEAR, 0.25, "dxf:tt_top_acrylic", 4),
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
    ]
    parts += pcb_parts(key_pcb_parts(), {"판": "메인 PCB 1.6", "동박": "메인 PCB 동박 (배선·패드·비아·금 아트)",
                                         "마스크": "메인 PCB 솔더마스크 (검정)", "실크": "메인 PCB 실크 (흰색)"}, 1)
    parts += [
        ("MX 스위치 ×11", Compound(switches), (0.25, 0.25, 0.3), 1.0, "hw:MX 스피드 리니어 스위치 (입력 1.6 이하, 예: Cherry MX2A Speed Silver 1.2/3.4)|11", 2),
        ("2U 스태빌 ×7", Compound(stabs), (0.2, 0.2, 0.2), 1.0, "hw:MX 2U PCB 마운트 스태빌라이저|7", 2),
        ("(b) 상부 케이스 (틀)", key_case(), RESIN, 0.55, "stl:key_case", 2),
        ("투명 시트 또는 스킨 (키)", skin(P.KEY_XA, P.KEY_XB, key_top_holes(z0, z1, skin_sheet=True), P.KEY_TOP_BOLT_HOLE + 0.5), CLEAR, 0.12, "dxf:key_skin", 3),
        ("(c) 아크릴 상판", top_plate(P.KEY_XA, P.KEY_XB, key_top_holes(z0, z1), P.KEY_TOP_BOLT_HOLE), CLEAR, 0.25, "dxf:key_top_acrylic", 4),
        ("버튼 유닛 ×11 (PA12 검정)", Compound([button(x, y) for x, y in P.MAIN_KEYS] + [button(x, y, False) for x, y in P.AUX_KEYS]),
         BUTTON, 1.0, None, 5),          # 낱개 파일은 export()에서 button_main / button_aux
        *[hw(f"행정 정지 패드 ({label})", [p for x, y in keys for p in stop_pads(x, y, m)], (0.15, 0.15, 0.15),
             f"실리콘 시트 띠 {P.STOP_PAD_L[k]:g}×{P.STOP_PAD_W:g}×{P.STOP_PAD_T:g} (점착층 포함 두께)", 5)
          for label, k, keys, m in (("메인", "main", P.MAIN_KEYS, True), ("보조", "aux", P.AUX_KEYS, False))],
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
    """PCB 밑 흡음 폼: 키 밑판 위. PCB 밑면 부품(KiCad 모델 외곽 + 0.8)·스위치 다리·받침 기둥·나사·스태빌·보스 자리를 따냄."""
    f = box(P.KEY_X0 + P.LEDGE + 1, P.KEY_X1 - P.LEDGE - 1, P.WALL + 0.5, P.DEPTH - P.WALL - 0.5,
            P.Z_BASE, P.Z_BASE + P.FOAM_T)
    z0, z1 = P.Z_BASE - 1, P.Z_BASE + P.FOAM_T + 1
    tools = []
    cuts = [(b.min.X - 0.8, b.max.X + 0.8, b.min.Y - 0.8, b.max.Y + 0.8) for b in pcb_bottom_parts()]
    tools += [box(*r, z0, z1) for r in cuts]
    for i, a in enumerate(cuts):                     # 따냄 사이가 1.5보다 가늘면 합친다 (재단할 때 찢어짐)
        for b in cuts[i + 1:]:
            lo, hi = [max(a[k], b[k]) for k in (0, 2)], [min(a[k], b[k]) for k in (1, 3)]      # 겹치는 구간. lo > hi면 틈
            gx, gy = lo[0] - hi[0], lo[1] - hi[1]
            if 0 < gx < 1.5 and gy < 0:
                tools.append(box(hi[0], lo[0], lo[1], hi[1], z0, z1))
            elif 0 < gy < 1.5 and gx < 0:
                tools.append(box(lo[0], hi[0], hi[1], lo[1], z0, z1))
    for x, y in P.MAIN_KEYS + P.AUX_KEYS:            # 스위치 다리, 소켓 받침 기둥
        tools.append(cyl(x, y, P.MX_CENTER_POST + 1.0, z0, z1))
        tools += [cyl(*sw_xy(x, y, dx, dy), P.MX_PEG_HOLE + 1.0, z0, z1) for dx, dy in P.MX_PEGS]
        tools += [cyl(*sw_xy(x, y, dx, dy), P.SOCKET_POST_D + 0.6, z0, z1) for dx, dy in P.SOCKET_POSTS]
    tools += [cyl(x, y, P.KEY_PCB_POST_D + 1.0, z0, z1) for x, y in KEY_PCB_SCREWS]                  # ③ 받침
    tools += [cyl(x, y, P.BASE_BOSS_D + 1.6, z0, z1) for x, y in KEY_BASE_SCREWS + list(P.KEY_BASE_DATUM)]   # ② 보스, 위치 기준 기둥
    for x, y in P.MAIN_KEYS:                                                                          # 스태빌 돌기
        for s in (-1, 1):
            for off, d in (P.STAB_HOLE_A, P.STAB_HOLE_B):
                tools.append(cyl(x + off, y + s * P.STAB_DY, d + 3.0, z0, z1))
    return max(cut(f, tools).solids(), key=lambda q: q.volume)      # 따냄 사이에 떨어져 남은 조각은 버린다


def pad_plugs():
    """보드 가장자리 밖 플러그와 전선 출구의 여유 공간."""
    return [box(P.SEAM_X + 1, P.JOINT_X - P.PAD_BOARD[0] / 2,
                P.YC + dy - 3, P.YC + dy + 3, P.Z_BASE - P.PAD_BOARD[2] - 3, P.Z_BASE - P.PAD_BOARD[2])
            for dy in P.PAD_JST_DY.values()]


def tt_hardware():
    wire_z = P.Z_BASE - P.PAD_BOARD[2] - 1.5
    ribbon = [box(10.0, 147.0, P.YC - 4, P.YC + 4, P.Z_BASE + 0.2, P.Z_BASE + 1.0),          # 기둥 → 끝 벽
              box(140.0, 147.0, P.YC - 4, P.YC + 4, wire_z - 0.4, P.Z_BASE + 1.0),          # 턱 홈으로 내려감
              box(140.0, P.SEAM_X + 1, P.YC - 5.5, P.YC + 5.5, wire_z - 0.4, wire_z + 0.4),
              cyl(119.0, P.YC, 2.0, P.Z_BASE + 1.0, P.Z_CASE)]                                # LED 링 선
    connectors = pad_plugs() + [box(-2.5, 2.5, P.YC - 12.0, P.YC - 7.7, P.Z_BASE + 0.5, P.Z_BASE + 3.4),     # 센서 보드 쪽 SH 4핀 (기둥 안 배선 공간)
                  box(116.5, 121.5, P.YC - 2.15, P.YC + 2.15, P.Z_CASE + 1.8, P.Z_CASE + 4.7)]  # LED 링 쪽 SH 3핀 (받침 홈 안, 링 위)
    return [
        *top_bolt_hardware(P.TT_X0, P.TT_X1),
        bottom_bolts(f"② 밑판 나사 ×{len(TT_BASE_SCREWS)}", TT_BASE_SCREWS, TT_BASE_NUT_Z + 2.4),
        hw("② 너트 M3 (턴테이블)", [HW.nut(x, y, TT_BASE_NUT_Z, 3.0) for x, y in TT_BASE_SCREWS], HW.NUTC, "M3 육각 너트", 2),
        bottom_bolts("받침 선반 나사 ×4", shelf_screws(), P.Z_CASE + 2.5, face=P.SHELF_CB),
        hw("받침 선반 인서트 ×4", [HW.insert(x, y, P.Z_CASE) for x, y in shelf_screws()],
           HW.BRASS, "M3 황동 인서트 Ø4.2×5 (접착)", 4),
        bottom_bolts("받침 기둥 나사 ×4", hub_screws(), HUB_NUT_Z + 2.4),
        hw("받침 기둥 너트 M3 ×4", [HW.nut(x, y, HUB_NUT_Z, 3.0) for x, y in hub_screws()], HW.NUTC, "M3 육각 너트", 1),
        hw("받침 기둥 인서트 ×4", [HW.insert(x, y, zr(4.0) - 5.0) for x, y in at45(P.SEAT_SCREW_R)],
           HW.BRASS, "M3 황동 인서트 Ø4.2×5 (접착)", 1),
        hw("베어링 시트 나사 ×4", [HW.screw(x, y, zr(7.2), 3.0, P.BOLT_M3_BUTTON[1], "button", -1) for x, y in at45(P.SEAT_SCREW_R)],
           HW.STEEL, f"M3×{P.BOLT_M3_BUTTON[1]} 버튼머리 (ISO 7380)", 2),
        hw("원반 나사 M3×12 버튼 ×4", [HW.screw(x, y, P.Z_DISC, 3.0, P.BOLT_M3_BUTTON[1], "button", -1) for x, y in at45(P.DISC_SCREW_R)],
           HW.STEEL, "M3×12 버튼머리 (ISO 7380)", 6),
        hw("원반 너트 M3 ×4", [HW.nut(x, y, zr(4.5) - 2.4, 3.0) for x, y in at45(P.DISC_SCREW_R)], HW.NUTC, "M3 육각 너트", 3),
        hw("실리콘 발 ×4 (턴테이블)", [HW.disc_magnet(x, y, P.FOOT_POCKET - P.FOOT_T, P.FOOT_D, P.FOOT_T) for x, y in TT_FEET],
           HW.RUBBER, "실리콘 미끄럼 방지 발 Ø12×2", 0),
        hw("7선 리본 케이블 (센서 4 + LED 3)", ribbon, HW.WIRE, "양단 JST-SH 1:1 리본 하네스 세트 (4핀 200mm + 3핀 100mm)", 1, count=1),
        hw("JST-SH 커넥터 (센서 4P · LED 3P)", connectors, (0.92, 0.92, 0.85),
           "JST-SH 플러그 (하네스 포함, 별도 구매 불필요)", 1, count=1),
        hw("패드 보드 나사 M2 ×2", [HW.screw(x, y, P.Z_BASE, 2.0, 6, "pan", -1) for x, y in pad_screws()],
           HW.STEEL, "M2×6 냄비머리 태핑 (ISO 7045)", 0),
    ]


def top_bolt_hardware(x0, x1):
    """① 상판 볼트 + 나일론 와셔 + M4 황동 인서트 (유닛 하나, 모서리 4점)."""
    pts = corner_points(x0, x1)
    wd, wt = P.TOP_WASHER
    od, il = P.TOP_INSERT
    return [
        hw("① 상판 볼트 ×4", [HW.screw(x, y, P.Z_TOP + wt, P.TOP_BOLT_D, TOP_BOLT_L, "button", -1) for x, y in pts],
           HW.STEEL, f"M4×{TOP_BOLT_L} 버튼머리 육각 렌치볼트 (ISO 7380-1)", 5),
        hw("① 나일론 와셔 ×4", [tube(x, y, wd, P.TOP_BOLT_D + 0.3, P.Z_TOP, P.Z_TOP + wt) for x, y in pts],
           (0.95, 0.95, 0.9), f"M4 나일론 와셔 Ø{wd:g}×{wt:g}", 5),
        hw("① 인서트 M4 ×4", [HW.insert(x, y, P.TOP_INSERT_Z0, L=il, od=od, idia=3.4) for x, y in pts],
           HW.BRASS, f"M4 황동 인서트 Ø{od:g}×{il:g} (접착)", 2),
    ]


def key_hardware(join_port="A"):
    """join_port: 턴테이블 유닛이 붙는 쪽 (1P = A). 반대쪽은 빈 끝 받침을 결합 볼트로 고정."""
    jp, fp = (JOINT_A, JOINT_B) if join_port == "A" else (JOINT_B, JOINT_A)
    thumb_face = P.THUMB_CB_H
    tl = HW.pick_length(KEY_NUT_Z + 2.4 - thumb_face, (6, 8, 10, 12, 16, 20, 25))   # DIN 653 길이
    posts = [sw_xy(x, y, dx, dy) for x, y in P.MAIN_KEYS + P.AUX_KEYS for dx, dy in P.SOCKET_POSTS]
    wd, wt = P.KEY_PCB_WASHER
    n3 = len(KEY_PCB_SCREWS)
    pw, pl = P.POGO_PAD_STRIP
    return [
        *top_bolt_hardware(P.KEY_XA, P.KEY_XB),
        hw("정렬 핀 부싱 ×4", [tube(x, y, P.BUSH_OD, P.BUSH_ID, P.BUSH_Z0, P.BUSH_Z0 + P.BUSH_L)
                             for x, y in JOINT_A["pins"] + JOINT_B["pins"]],
           HW.STEEL, f"비함유 황동 플레인 부싱 Ø{P.BUSH_ID:g} H7 × Ø{P.BUSH_OD:g} × {P.BUSH_L:g} (결합 상태에서 에폭시 맞춤 접착)", 2),
        hw("소켓 받침 PORON 패드", [cyl(x, y, P.SOCKET_POST_D, P.Z_PCB0 - P.SOCKET_POST_GAP, P.Z_PCB0) for x, y in posts],
           (0.93, 0.90, 0.70), f"PORON 점 패드 Ø{P.SOCKET_POST_D:g}×{P.SOCKET_PAD_T:g} (점착)", 0),
        bottom_bolts(f"② 밑판 나사 ×{len(KEY_BASE_SCREWS)}", KEY_BASE_SCREWS, KEY_NUT_Z + 2.4),
        hw("② 너트 M3 (키)", [HW.nut(x, y, KEY_NUT_Z, 3.0) for x, y in KEY_BASE_SCREWS], HW.NUTC, "M3 육각 너트", 2),
        bottom_bolts(f"③ PCB 볼트 ×{n3}", KEY_PCB_SCREWS, P.Z_PCB1 + wt + 2.4, face=P.KEY_PCB_CB),
        hw(f"③ 나일론 와셔 ×{n3}", [tube(x, y, wd, 3.2, P.Z_PCB1, P.Z_PCB1 + wt) for x, y in KEY_PCB_SCREWS],
           (0.95, 0.95, 0.9), f"M3 나일론 와셔 Ø{wd:g}×{wt:g}", 1),
        hw(f"③ 너트 M3 ×{n3}", [HW.nut(x, y, P.Z_PCB1 + wt, 3.0) for x, y in KEY_PCB_SCREWS], HW.NUTC, "M3 육각 너트", 1),
        hw("포고 백업 탄성 패드 ×4", pogo_pad_boxes(), (0.93, 0.90, 0.70),
           f"탄성 패드 {pw:g}×{pl:g}×{P.POGO_PAD_T:g} (PORON, 한쪽 면만 점착)", 1),
        hw("결합 볼트 너트 M3 ×4", [HW.nut(x, y, KEY_NUT_Z, 3.0) for x, y in JOINT_A["thumbs"] + JOINT_B["thumbs"]],
           HW.NUTC, "M3 육각 너트", 2),
        hw("이음 자석 ×4 (키 유닛)", [HW.disc_magnet(x, y, P.Z_BASE, P.MAGNET_D, P.MAGNET_T)
                                  for x, y in JOINT_A["magnets"] + JOINT_B["magnets"]],
           HW.MAGNET, "이음 자석 Ø10×2 (네오디뮴)", 2),
        hw("빈 끝 받침 결합 볼트 ×2", [HW.screw(x, y, thumb_face, 3.0, tl, "socket", +1) for x, y in fp["thumbs"]],
           HW.STEEL, f"M3×{tl} 렌치볼트 (ISO 4762)", 0),
        hw("결합 결합 볼트 ×2", [HW.screw(x, y, thumb_face, 3.0, tl, "socket", +1) for x, y in jp["thumbs"]],
           HW.STEEL, f"M3×{tl} 렌치볼트 (ISO 4762)", 0),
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


def export_keycaps():
    """낱개 주문용. 기존 파일명은 Short 형상을 유지한다."""
    OUT.mkdir(parents=True, exist_ok=True)
    for variant in P.CAP_TRAVEL:
        for name, size in (("main", P.CAP), ("aux", (P.AUX_CAP, P.AUX_CAP))):
            part = keycap(0, 0, *size, stabs=name == "main", variant=variant)
            base = f"keycap_{name}"
            names = [f"{base}_{variant}"]
            if variant == "short":
                names.append(base)
            for fname in names:
                export_step(part, str(OUT / f"{fname}.step"))
                export_stl(part, str(OUT / f"{fname}.stl"), tolerance=0.005, angular_tolerance=0.04)


def export(units):
    OUT.mkdir(parents=True, exist_ok=True)
    everything = []
    for unit_name, parts in units:
        for name, placed, rgb, alpha, kind, layer, raw in parts:
            everything.append(placed)
            if not kind or kind.startswith("hw:"):
                continue
            fmt, fname = kind.split(":")          # 파일명은 ASCII (export_stl이 한글 경로를 깨뜨림)
            if fmt == "dxf" and fname in ("tt_top_acrylic", "tt_skin") and P.ACRYLIC_SCALE != 1.0:   # 턴테이블 상판·스킨: 케이스 실측 비율로 XY만 보정
                c = raw.bounding_box().center()
                raw = Pos(c.X, c.Y, c.Z) * bd_scale(Pos(-c.X, -c.Y, -c.Z) * raw, by=(P.ACRYLIC_SCALE, P.ACRYLIC_SCALE, 1.0))
            export_step(raw, str(OUT / f"{fname}.step"))
            if fmt == "stl":
                export_stl(raw, str(OUT / f"{fname}.stl"))
            elif fmt == "dxf":
                bb = raw.bounding_box()
                zm = (bb.min.Z + bb.max.Z) / 2
                dxf = ExportDXF(unit=Unit.MM)
                dxf.add_shape(Pos(0, 0, -zm) * section(raw, Plane.XY.offset(zm)))
                dxf.write(str(OUT / f"{fname}_{bb.size.Z:g}mm.dxf"))
    for fname, part in (("button_main", button(0, 0)), ("button_aux", button(0, 0, False))):   # 낱개 출력 파일 (7개 / 4개 주문)
        export_step(part, str(OUT / f"{fname}.step"))
        export_stl(part, str(OUT / f"{fname}.stl"), tolerance=0.02, angular_tolerance=0.1)
    export_keycaps()
    foam = ExportDXF(unit=Unit.MM)                # PCB 밑 흡음 폼 재단용
    foam.add_shape(Pos(0, 0, -P.Z_BASE - 1) * section(key_foam(), Plane.XY.offset(P.Z_BASE + 1)))
    foam.write(str(OUT / f"key_foam_{P.FOAM_T:g}mm.dxf"))
    cover = tt_ledge_cover()                      # 분리 보관용 (조립에는 없음)
    export_step(cover, str(OUT / "tt_ledge_cover.step"))
    export_stl(cover, str(OUT / "tt_ledge_cover.stl"))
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
        with open(OUT / "hardware_bom.csv", "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["수량", "규격"])
            writer.writerows((n, spec) for spec, n in bom.items())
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
