"""시험 출력 조각 (8001 레진): 본 출력 전에 끼움 공차를 맞춘다.

A (밑판 쪽, 100 × 72 × 12): 왼쪽부터 작은 값 → 큰 값 3단계
  1줄 (앞)  M3 황동 인서트 구멍 Ø3.9 / 4.0 / 4.1 (깊이 6)          → 받침 선반·기둥 인서트 (현재 4.0)
  2줄       ① 상판 M4 황동 인서트 구멍 Ø5.8 / 5.9 / 6.0 (깊이 8) + M4 관통 4.5 → TOP_INSERT_HOLE (현재 5.9)
  3줄       M3 너트 포켓 맞변 5.6 / 5.7 / 5.8 (깊이 3) + M3 관통 3.4 → M3_NUT_HEX (현재 5.7)
  4줄       M2 태핑 구멍 Ø1.6 / 1.8 / 2.0 (패드 보드 나사) → M2_TAP (현재 1.8)
            + 다웰핀 압입 구멍 Ø5.9 / 6.0 / 6.1 (깊이 10)  → PIN_SEAT_HOLE (현재 6.0)
  5줄 (뒤)  이음 자석 포켓 Ø10.0 / 10.2 / 10.4 (깊이 2)   → 자석 포켓 (현재 10.2)
  뒤쪽 긴 변: 단차 (케이스 치마가 끼는 자리, STEP_W + STEP_CLR)
C (스위치 플레이트, 100 × 30 × 1.5 + 둘레 테): MX 스위치 구멍 13.9 / 14.0 / 14.1 → SW_HOLE (현재 14.0)
  실제 스위치를 끼워 걸쇠가 딸깍 물리고 흔들리지 않는 값을 고른다
B (케이스 쪽, 100 × 24 × 8): 긴 변 아래 치마 (A의 단차에 끼움)
  + MX 십자 소켓 보스 3개 4.10×1.20 / 4.15×1.25 / 4.20×1.30 → MX_CROSS (현재 4.15 × 1.25)
모든 구멍 입구에 LEAD_IN 모따기. 크기 순서를 알 수 있게 각 줄 왼쪽 끝 옆면에 점 표시(작은 쪽)를 판다.

실행: uv run python cad/fit_test.py → out/housing/fit_test_a/b/c.stl (+ STEP)
"""
from __future__ import annotations

import math
from pathlib import Path

from build123d import Pos, RegularPolygon, extrude, export_step, export_stl

import housing as H
import params as P

OUT = Path(__file__).resolve().parent.parent / "out" / "housing"


def coupon_a():
    L, W, T = 100.0, 72.0, 12.0
    a = H.box(0, L, 0, W, 0, T)
    tools = []
    xs = (20.0, 50.0, 80.0)
    for x, d in zip(xs, (3.9, 4.0, 4.1)):                       # M3 인서트
        tools += [H.cyl(x, 8, d, T - 6, T + 1), H.lead_in(x, 8, d, T, -1)]
    for x, d in zip(xs, (5.8, 5.9, 6.0)):                       # M4 인서트 + M4 관통
        tools += [H.cyl(x, 21, d, T - 8, T + 1), H.lead_in(x, 21, d, T, -1),
                  H.cyl(x, 21, P.TOP_BOLT_HOLE, -1, T + 1)]
    for x, s in zip(xs, (5.6, 5.7, 5.8)):                       # 너트 포켓 + M3 관통
        tools += [Pos(x, 35, T - 3) * extrude(RegularPolygon(s / math.sqrt(3), 6), 4),
                  H.cyl(x, 35, P.M3_HOLE, -1, T + 1)]
    for x, d in zip((8.0, 18.0, 28.0), (1.6, 1.8, 2.0)):        # M2 태핑
        tools.append(H.cyl(x, 48, d, T - 6, T + 1))
    for x, d in zip((50.0, 68.0, 86.0), (5.9, 6.0, 6.1)):       # 다웰핀 압입
        tools += [H.cyl(x, 48, d, T - P.PIN_SEAT, T + 1), H.lead_in(x, 48, d, T, -1)]
    for x, d in zip(xs, (10.0, 10.2, 10.4)):                    # 이음 자석 포켓
        tools += [H.cyl(x, 61, d, T - P.MAGNET_T, T + 1), H.lead_in(x, 61, d, T, -1)]
    sw = P.STEP_W + P.STEP_CLR                                  # 뒤쪽 긴 변 단차
    tools.append(H.box(-1, L + 1, W - sw, W + 1, T - P.STEP_H - 0.2, T + 1))
    tools += [H.cyl(-0.2, y, 2.0, T - 3, T - 1) for y in (8, 21, 35, 48, 61)]   # 작은 쪽 표시 (왼쪽 옆면 점)
    return H.cut(a, tools)


def coupon_b():
    L, D, T = 100.0, 24.0, 8.0
    b = H.box(0, L, 0, D, 0, T)
    b = b.fuse(H.box(0, L, D - P.STEP_W, D, -P.STEP_H, 0))      # 치마 (A의 단차에 끼움)
    tools = []
    for x, (ca, cb) in zip((20.0, 50.0, 80.0), ((4.10, 1.20), (4.15, 1.25), (4.20, 1.30))):
        boss = H.cyl(x, 9, P.CAP_BOSS_D, T, T + 4.4)
        b = b.fuse(boss)
        tools.append(H.cross(x, 9, ca, cb, T - 1, T + 4.5))
    tools.append(H.cyl(-0.2, 9, 2.0, 2, 4))                    # 작은 쪽 표시
    return H.cut(b, tools)


def coupon_c():
    """스위치 플레이트 조각: 케이스의 스위치 턱과 같은 1.5 두께, 둘레에 테(강성)."""
    L, D, T = 100.0, 30.0, P.PLATE_T
    c = H.box(0, L, 0, D, 0, T)
    c = c.fuse(H.box(0, L, 0, D, -3.0, 0) - H.box(2, L - 2, 2, D - 2, -4, 0.01))   # 아래 테 2 × 3
    tools = [H.box(x - s / 2, x + s / 2, D / 2 - s / 2, D / 2 + s / 2, -5, T + 1)
             for x, s in zip((20.0, 50.0, 80.0), (13.9, 14.0, 14.1))]
    tools.append(H.cyl(-0.2, D / 2, 1.5, -2.5, -0.5))          # 작은 쪽 표시
    return H.cut(c, tools)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, part in (("fit_test_a", coupon_a()), ("fit_test_b", coupon_b()), ("fit_test_c", coupon_c())):
        assert part.is_valid, name
        export_stl(part, str(OUT / f"{name}.stl"))
        export_step(part, str(OUT / f"{name}.step"))
        bb = part.bounding_box()
        print(f"{name}: {bb.size.X:.0f} x {bb.size.Y:.0f} x {bb.size.Z:.1f} mm, {part.volume / 1000:.1f} cm³")


if __name__ == "__main__":
    main()
