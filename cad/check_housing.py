"""하우징 형상 검사: 주문 전에 반드시 통과해야 한다 (is_valid·watertight로는 떠 있는 조각을 찾지 못한다).

 1. 출력·가공 부품마다 솔리드 1개, 유닛 외곽(모서리 R) 밖으로 나온 곳 없음
 2. 부품끼리 간섭 0, 정해 둔 최소 틈
 3. 키를 끝까지 눌렀을 때 간섭 0, 걸쇠 걸림·변형률, 나사 끝·물림
교차 부피·틈은 삼각형 메시(manifold3d)로 계산한다: 맞닿은 면의 오차를 빼려고 0.3 mm³까지는 겹침으로 보지 않는다.
실행: uv run --with manifold3d python cad/check_housing.py      (실패가 있으면 종료 코드 1)
 4. 턴테이블·이음부 검사. 뒤에 1 / 2 / 3 / 4를 붙이면 해당 항목만 검사한다.
"""
from __future__ import annotations

import sys

import numpy as np
from build123d import Location
from manifold3d import Error, Manifold, Mesh

import housing as H
import params as P

fails = []
sys.stdout.reconfigure(encoding="utf-8")     # 파일로 돌릴 때 cp949로 깨지지 않게


def ok(cond, text):
    print(("  통과  " if cond else "✗ 실패  ") + text)
    if not cond:
        fails.append(text)


TOL = 0.3           # mm³
_cache = {}


def mesh(shape):
    """build123d 모양 → Manifold 목록 (솔리드마다 하나). 닫히지 않은 구매 부품 모델은 볼록 껍질로 대신한다."""
    if id(shape) not in _cache:
        out = []
        for s in shape.solids():
            v, f = s.tessellate(0.02, 0.2)
            pts = np.array([(p.X, p.Y, p.Z) for p in v])
            _, first, idx = np.unique(np.round(pts, 4), axis=0, return_index=True, return_inverse=True)   # 면마다 따로인 꼭짓점 합치기
            tri = idx.reshape(-1)[np.array(f)]
            tri = tri[(tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])]
            pts = pts[first].astype(np.float32)
            m = Manifold(Mesh(vert_properties=np.ascontiguousarray(pts), tri_verts=np.ascontiguousarray(tri.astype(np.uint32))))
            if m.status() != Error.NoError or m.volume() <= 0:
                _cache['hull'] = _cache.get('hull', 0) + 1
                m = Manifold.hull_points(pts)
            out.append(m)
        _cache[id(shape)] = (shape, out)
    return _cache[id(shape)][1]


def _apart(a, b, gap=0.0):
    p, q = a.bounding_box(), b.bounding_box()
    return any(p[k] >= q[k + 3] + gap or q[k] >= p[k + 3] + gap for k in range(3))


def vol(a, b):
    return sum((m ^ n).volume() for m in mesh(a) for n in mesh(b) if not _apart(m, n))


def dist(a, b, reach=20.0):
    return min([m.min_gap(n, reach) for m in mesh(a) for n in mesh(b) if not _apart(m, n, reach)], default=reach)


def outside(shape, x0, x1, square_right=False):
    r = shape - H.footprint(x0, x1, -10, 100, square_right=square_right)
    return sum(s.volume for s in r.solids()) if r else 0.0


def build():
    base, case, filler = H.key_base(), H.key_case(), H.key_end_filler()
    main_b = [H.button(x, y) for x, y in P.MAIN_KEYS]
    aux_b = [H.button(x, y, False) for x, y in P.AUX_KEYS]
    buttons = main_b + aux_b
    top = H.top_plate(P.KEY_XA, P.KEY_XB, H.key_top_holes(P.Z_CASE - 1, P.Z_TOP + 1), P.KEY_TOP_BOLT_HOLE)
    sheet = H.skin(P.KEY_XA, P.KEY_XB, H.key_top_holes(P.Z_CASE - 1, P.Z_TOP + 1, skin_sheet=True))
    return base, case, filler, main_b, buttons, top, sheet


def check_pad_connectors(base, case):
    def clear(label, a, b):
        v = vol(a, b)
        ok(v < TOL, f"{label} 겹침 {v:.3f} mm³")

    pad = dict(H.tt_pad_board())
    ok("패드 보드 JST-SH" in pad, "패드 보드 JST-SH 모델")
    for label, part in pad.items():
        clear(label + "/턱", part, base)
    for plug in H.pad_plugs():
        clear("JST-SH 플러그/턱", plug, base)
        clear("JST-SH 플러그/케이스", plug, case)


def check_parts():
    base, case, filler, _, _, top, sheet = build()
    bm, ba = H.button(0, 0), H.button(0, 0, False)
    tt_base, tt_case = H.tt_base(), H.tt_case()
    check_pad_connectors(tt_base, tt_case)

    print("1. 한 덩어리 · 외곽")
    for name, s in (("키 밑판", base), ("키 틀", case), ("빈 끝 받침", filler), ("버튼 메인", bm), ("버튼 보조", ba), ("키 상판", top),
                    ("투명 시트", sheet), ("턴테이블 밑판", tt_base), ("턴테이블 케이스", tt_case), ("받침 선반", H.tt_ring()), ("받침 기둥", H.tt_hub()),
                    ("키캡", H.keycap(0, 0, *P.CAP, stabs=True)), ("보조 키캡", H.keycap(0, 0, P.AUX_CAP, P.AUX_CAP))):
        ok(len(s.solids()) == 1 and s.is_valid, f"{name}: 솔리드 {len(s.solids())}개, {s.volume / 1000:.1f} cm³")
    for name, s, x0, x1 in (("키 밑판", base, P.KEY_XA, P.KEY_XB), ("키 틀", case, P.KEY_XA, P.KEY_XB), ("키 상판", top, P.KEY_XA, P.KEY_XB),
                            ("턴테이블 케이스", tt_case, P.TT_X0, P.TT_X1)):
        ok(outside(s, x0, x1) < 0.01, f"{name}: 외곽 밖 {outside(s, x0, x1):.2f} mm³")


def pogo_lift():
    """포트 하나의 포고 반력(최소·보통·최대)과 날개 들뜸. 백업 패드가 없는 나쁜 경우로 본다.
    PCB를 ③ 볼트(183, YC)에서 안쪽 판(다음 받침까지 35)으로 이어진 외팔보로 계산: FR-4 22 GPa, 날개 폭 32, 안쪽 폭 100."""
    a, t, e = 183.0 - P.JOINT_X, P.PCB_T * 0.9, 22000.0
    i1, i2 = 32 * t ** 3 / 12, 100 * t ** 3 / 12
    k_pcb = 1 / (a ** 3 / (3 * e * i1) + a * 35 / (3 * e * i2) * a)          # N/mm
    n, g_n = 16, 9.80665e-3
    k_pin = n * (60 - 15) / 0.495 * g_n              # 도면: 초기 15 gf, 중간 행정(0.495) 60 gf. 들리면 핀이 풀려 힘도 준다
    force = [n * g * g_n for g in (40, 60, 80)]
    lift = [f / (k_pcb + k_pin) for f in force]      # 평형: F − k_pin·δ = k_pcb·δ
    pin = [(f - k_pin * d) / n / g_n for f, d in zip(force, lift)]
    return force, lift, 0.48 - max(lift), min(pin)


def check_fit():
    base, case, filler, main_b, buttons, top, sheet = build()
    print("2. 간섭 · 틈")
    pcb = dict(H.key_pcb_parts())
    plate = pcb["판"]
    top_parts = [pcb[k] for k in ("RP2040 회로", "USB-C")]
    under = [v for k, v in pcb.items() if k in ("핫스왑 소켓", "키 LED SK6812MINI-E ×11", "택트 스위치 ×3", "PCB 밑면 수동 부품·IC", "포고 2x8 ×2")]
    hard = {}
    for name, shape, *_ in H.key_hardware():
        hard[name] = shape
    pairs = [("틀 ↔ 밑판", case, base), ("틀 ↔ PCB", case, plate), ("밑판 ↔ PCB", base, plate), ("틀 ↔ 상판", case, top),
             ("빈 끝 받침 ↔ 밑판", filler, base), ("빈 끝 받침 ↔ 틀", filler, case)]
    for n, a, b in pairs:
        ok(vol(a, b) < TOL, f"{n}: 겹침 {vol(a, b):.2f} mm³")
    for label, solids in (("틀", case), ("밑판", base)):
        v = sum(vol(solids, p) for p in under + top_parts)
        ok(v < TOL, f"{label} ↔ PCB 부품: 겹침 {v:.2f} mm³")
    for n, others in (("PCB", [plate]), ("상판", [top]), ("투명 시트", [sheet]), ("틀", [case]), ("밑판", [base]), ("RP2040 회로·USB-C", top_parts)):
        v = max(vol(b, o) for b in buttons for o in others)
        ok(v < TOL, f"버튼 ×11 ↔ {n}: 겹침 {v:.2f} mm³")
    ok(all(dist(buttons[i], buttons[j]) > 1 for i in range(11) for j in range(i)), "버튼끼리 1mm 이상")
    for n in [k for k in hard if k.startswith(("②", "③", "①"))]:
        for label, group in (("버튼", buttons), ("PCB 부품", under + top_parts)):
            v = sum(vol(hard[n], s) for s in group)
            ok(v < TOL, f"{n} ↔ {label}: 겹침 {v:.2f} mm³")
        body = {"틀": case, "밑판": base, "PCB": plate, "상판": top}
        bad = {k: round(vol(hard[n], s), 2) for k, s in body.items() if vol(hard[n], s) > TOL}
        ok(not bad or n.startswith("① 인서트") is True and set(bad) <= {"틀"}, f"{n} ↔ 몸체: 겹침 {bad or 0}")
    gap = min(dist(case, b) for b in buttons)
    ok(gap >= 1.5, f"틀의 창 ↔ 버튼(걸쇠 포함) 최소 {gap:.2f}")
    win = H.key_window(P.Z_CASE - 1, P.Z_CASE)
    wall = min(dist(H.nut_pocket_from_top(x, y, H.KEY_NUT_Z), win) for x, y in H.KEY_BASE_SCREWS)
    ok(wall >= 1.5, f"틀의 창 ↔ ② 너트 포켓 벽 최소 {wall:.2f}")
    posts = [H.cyl(x, y, P.KEY_PCB_POST_D, P.Z_BASE, P.Z_PCB0) for x, y in H.KEY_PCB_SCREWS]
    d = min(dist(p, u) for p in posts for u in under)
    ok(d >= 0.8, f"③ 받침 ↔ PCB 밑면 부품 최소 {d:.2f}")

    for label, (x, y), b in (("메인", P.MAIN_KEYS[0], main_b[0]),):
        worst = max(vol(b.moved(Location((0, 0, dz))), s) for dz in (0.0, 0.5, 1.5, 3.0, 6.0) for s in H.stab_housings(x, y))
        ok(worst < TOL, f"{label} 버튼을 내리는 길 ↔ 스태빌: 겹침 {worst:.2f} mm³ (와이어·나사는 모델에 없음)")
    # 포고 윗면 납땜 (꼬리 0.153 + 공차)
    solder, pads = H.pogo_solder(), H.pogo_pad_boxes()
    d = min(dist(s, p) for s in solder for p in pads)
    ok(d >= 0.5, f"포고 납땜 ↔ 백업 탄성 패드 최소 {d:.2f}")
    d = min(dist(case, s) for s in solder)
    ok(d >= 0.5, f"포고 납땜 ↔ 틀 최소 {d:.2f}")
    ok(all(vol(p, case) < TOL for p in pads) and min(dist(p, case) for p in pads) < 0.02, "백업 탄성 패드가 틀 받침면에 닿음")
    f, lift, left, pin = pogo_lift()
    ok(left >= 0.2 and pin >= 25, f"포고 반력 {f[0]:.1f}/{f[1]:.1f}/{f[2]:.1f} N → 날개 들뜸 {lift[0]:.2f}/{lift[1]:.2f}/{lift[2]:.2f} (백업 패드 없이), 남는 압축 최소 {left:.2f}, 핀 힘 최소 {pin:.0f} gf")
    # 정비: 틀을 수직으로 들 때 PCB 부품에 걸리지 않는가
    worst = max(vol(case.moved(Location((0, 0, dz))), s) for dz in (2.0, 4.0, 8.0) for s in top_parts + [plate])
    ok(worst < TOL, f"틀을 들어 올리는 길 ↔ PCB·RP2040 회로·USB-C: 겹침 {worst:.2f} mm³")


def check_travel():
    print("3. 키 행정 · 걸쇠 · 나사")
    for label, (x, y), m in (("메인", P.MAIN_KEYS[0], True), ("보조", P.AUX_KEYS[0], False)):
        b = H.button(x, y, m)
        for variant, (stroke, limit) in P.CAP_TRAVEL.items():
            down = Location((0, 0, -stroke))
            cap = H.keycap(x, y, *(P.CAP if m else (P.AUX_CAP, P.AUX_CAP)), stabs=m, variant=variant)
            ok(cap.is_valid and len(cap.solids()) == 1 and abs(cap.bounding_box().max.Z - P.Z_BEZEL - 2.4) < 1e-5, f"{label} {variant} 단일 솔리드, 돌출 2.4")
            sw = H.mx_switch(x, y, travel=stroke)
            others = [b, sw] + (H.stab_housings(x, y) if m else [])
            low = cap.moved(down)
            v = sum(vol(low, o) for o in others)
            gap = dist(cap, b)
            ok(v < TOL and gap > 0.5, f"{label} {variant} 키캡: 끝까지 눌러 겹침 {v:.2f}, 버튼과 틈 {gap:.2f}")
            pads = H.stop_pads(x, y, m)
            travel = min(dist(cap, p) for p in pads)
            ok(abs(travel - stroke) < 0.02 and all(vol(low, p) < TOL for p in pads), f"{label} {variant} 키캡: 패드에 닿기까지 {travel:.2f} (행정)")
            ok(sum(vol(p, o) for p in pads for o in [b] + others[1:]) < TOL, f"{label} {variant} 정지 패드 ↔ 버튼·스위치·스태빌: 겹침 없음")
            bare = stroke + P.STOP_PAD_T                    # 패드를 떼거나 완전히 눌린 경우: 치마가 턱에 닿는다
            sw2 = H.mx_switch(x, y, travel=bare)
            v = sum(vol(cap.moved(Location((0, 0, -bare))), o) for o in [b, sw2] + others[2:])
            ok(v < TOL, f"{label} {variant} 키캡: 패드 없이 {bare:.1f} 눌러 겹침 {v:.2f}")
            ok(travel - limit >= 0.3, f"{label} {variant} 입력 여유 {travel - limit:.2f}")
            ok(vol(b, sw) < 25, f"{label} 스위치 ↔ 버튼 턱 겹침 {vol(b, sw):.1f} mm³ (걸쇠 물림)")
        root, tip, lw = P.LATCH_ARM["main" if m else "aux"]
        arm, hold = tip - 0.4 - lw / 2 - root, P.LATCH_OUT - P.BTN_HOLE_CLR
        strain = 150 * P.BTN_WALL * hold / (arm - lw / 2) ** 2
        ok(hold >= 0.8 and strain < 2.0, f"{label} 걸쇠: 걸림 {hold:.1f}, 변형률 {strain:.1f}% (PA12 파단 20%)")
    ok(abs(P.Z_CAP - P.Z_BEZEL - P.CAP_ABOVE_BEZEL) < 1e-6 and abs(P.Z_TOP - 31.8) < 1e-6, f"키캡 돌출 {P.Z_CAP - P.Z_BEZEL:.1f}, 상판 윗면 {P.Z_TOP:.1f}")
    tip3, nut3 = P.KEY_PCB_CB + P.BOLT_M3_SOCKET, P.Z_PCB1 + P.KEY_PCB_WASHER[1] + 2.4
    ok(nut3 - 0.01 <= tip3 < P.Z_CASE, f"③ 볼트 끝 {tip3:.1f} (너트 윗면 {nut3:.1f}, 상판 시트 {P.Z_CASE:.1f})")
    stack = P.PCB_T * 0.10 + 0.2                 # PCB 두께 +10%, 밑판 받침 높이 오차
    ok(P.LATCH_GAP_Z > stack, f"걸쇠 수직 여유 {P.LATCH_GAP_Z} > PCB·받침 오차 {stack:.2f}")
    z_under_head = P.Z_BASE - P.KEY_PCB_CB
    ok(z_under_head > 3, f"③ 머리 위 밑판 두께 {z_under_head:.1f}")

def check_turntable():
    print("4. 턴테이블·이음부")
    base, case, hub, ring = H.tt_base(), H.tt_case(), H.tt_hub(), H.tt_ring()
    seat, rotor, disc, magnet = H.tt_bearing_seat(), H.tt_magnet_seat(), H.tt_disc(), H.tt_magnet()
    for name, part in (("베어링 시트", seat), ("원반 시트", H.tt_disc_seat()), ("자석 시트", rotor),
                       ("원반", disc), ("턱 덮개", H.tt_ledge_cover())):
        ok(part.is_valid and len(part.solids()) == 1, name)
    def clear(label, a, b):
        v = vol(a, b)
        ok(v < TOL, f"{label} 겹침 {v:.3f} mm³")
    for label, a, b in (("밑판/케이스", base, case), ("기둥/케이스", hub, case),
                        ("기둥/시트", hub, seat), ("선반/케이스", ring, case),
                        ("LED/선반", H.tt_led_ring(), ring), ("자석/시트", magnet, rotor)):
        clear(label, a, b)
    gap = dist(disc, ring)
    ok(gap >= 0.98, f"원반/선반 최소 틈 {gap:.2f} mm")
    for label, part in H.tt_sensor_board():
        clear(label + "/기둥", part, hub)
        clear(label + "/회전체", part, rotor)
        gap = dist(magnet, part)
        ok(gap >= 2.3, f"자석/{label} 틈 {gap:.2f} mm")
    ok(P.SENSOR_GAP >= 4 and P.SEAT_SCREW_R - 18.2 - P.TT_INSERT_HOLE / 2 >= 2,
       "센서 기준 간격 및 기둥 인서트 내벽")
    for pts, face in ((H.TT_BASE_SCREWS, P.BOTTOM_CB), (H.shelf_screws(), P.SHELF_CB),
                      (H.hub_screws(), P.BOTTOM_CB)):
        shift = max(np.hypot(x, y - P.YC) for x, y in pts) * 0.003
        ok(shift <= min((P.TT_BASE_HOLE - 3) / 2, (P.TT_BASE_CB - 5.5) / 2),
           f"밑판 {len(pts)}개 볼트 배율차 0.3% 편차 {shift:.3f} mm")
        for x, y in pts:
            for tool in H.cbore_hole_from_bottom(x, y, P.Z_BASE, 4.38, 7.48, face):
                ok(vol(base, tool) < TOL, f"밑판 ({x:.1f}, {y:.1f}) 구멍")
    clear("7선 통로", base, H.box(P.SEAM_X - 10, P.JOINT_X, P.YC - 5.9, P.YC + 5.9,
                                  P.Z_BASE - 1.5, P.Z_BASE))
    for right, joint in ((False, H.JOINT_A), (True, H.JOINT_B)):
        filler = H.key_end_filler(right)
        ok(all(vol(filler, H.cyl(x, y, 2, P.Z_BASE - 1, P.Z_BASE + 1)) < TOL
               for x, y in joint["pogos"]), f"빈 끝 받침 포고 여유 1 mm (오른쪽={right})")


def main():
    checks = {"1": check_parts, "2": check_fit, "3": check_travel, "4": check_turntable}
    for k in sys.argv[1:] or checks:
        checks[k]()
    print(f"  (볼록 껍질로 대신한 솔리드 {_cache.get('hull', 0)}개)")
    print(f"\n실패 {len(fails)}건" if fails else "\n모두 통과")
    sys.exit(bool(fails))


if __name__ == "__main__":
    main()
