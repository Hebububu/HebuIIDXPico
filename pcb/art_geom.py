"""PCB 아트 형상 계산 (uv Python + shapely/qrcode). pcb/art.py가 부른다.

입력: 보드 형상 덤프 JSON (art.py), 출력: 금 아트(앞·뒤)와 실크 글자 배치 JSON.
 - 앞면 (A안): 왼쪽 턴테이블에서 번져 나오는 원반 홈 + 로고 (pcb/art_local/, git 제외: 없으면 로고 없이)
   + 7건반 아이콘과 "Designed & Built by / Hebu" | "#", 그 아래 "To."와 쓰는 밑줄 + Ø7.6 구멍 둘레 금 링 (2026-12-20)
 - 뒷면: 깃허브 QR (금)
금 아트는 '다른 넷 동박·패드·구멍·부품 자리·판 외곽에서 떨어진 GND 영역' 안으로 잘라 낸다.
좌표: mm, y 위쪽 + (하우징 좌표, KiCad y = 300 − y).

사용: uv run --with shapely --with qrcode --with matplotlib python pcb/art_geom.py <dump.json> <out.json> [logo.json]
"""
import json
import math
import sys

import qrcode
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box, mapping, shape
from shapely.ops import unary_union

from text_geom import text

CLR = 0.5          # 금 ↔ 다른 넷 동박·구멍
EDGE = 2.8         # 금 ↔ 판 외곽 (흰 테두리 BORDER 안쪽에서 끝난다)
GITHUB = "https://github.com/Hebububu/HebuIIDXPico"


def allowed_region(D, side):
    """side 'F' / 'B': 금 아트를 둘 수 있는 영역."""
    rings = [Polygon(e) for e in D["edges"] if len(e) > 2]
    outer = max(rings, key=lambda p: p.area)
    cut = [r for r in rings if r is not outer]
    board = outer.difference(unary_union(cut)) if cut else outer
    keep = [outer.exterior.buffer(EDGE)] + [c.buffer(CLR) for c in cut]
    lay = side + ".Cu"
    for net, layer, x1, y1, x2, y2, w in D["tracks"]:
        if layer == lay and net != "GND":
            keep.append(LineString([(x1, y1), (x2, y2)]).buffer(w / 2 + CLR))
    for ref, num, net, ln, pts in D["pads"]:
        if side in ln and len(pts) > 2:
            # 피듀셜은 조립기 카메라가 찾도록 둘레 3mm를 비운다
            keep.append(Polygon(pts).buffer(3.0 if ref.startswith("FID") else CLR))
    for x, y, d, net in D["holes"]:
        keep.append(Point(x, y).buffer(d / 2 + CLR))
    for net, x, y, s, prot in D["vias"]:
        if net != "GND" or prot:                  # 보호된 GND 귀환 비아도 피한다 (art.py protected_vias)
            keep.append(Point(x, y).buffer(s / 2 + CLR))
    for ref, ln, pts in D["courtyards"]:      # 부품 자리 (그 면의 부품 + 윗면 Pico·USB-C)
        if ln == side and len(pts) > 2:
            keep.append(Polygon(pts).buffer(0.3))
    if side == "F":                           # RP2040 회로 자리 (예전 Pico 코트야드 + 0.3, pcb/mcu.py ART_KEEP): 금 아트의 모양을 그대로 둔다
        keep.append(box(246.585, 300 - 121.415, 299.415, 300 - 98.585))
    return board.difference(unary_union(keep))


MIN_FEATURE = 0.2   # 노출 금·검은 마스크 틈 최소 폭 (JLC 검은 마스크 다리 0.13에 여유)


def clean(g, ok):
    """잘라 낸 아트를 만들 수 있게 다듬는다 (2026-12-18 Codex: 로고 마스크 틈 0.13 미만 21곳, 작은 조각·뾰족한 끝).
    닫기(좁은 검은 틈 메움) → 허용 영역 → 열기(가는 금 조각·끝 제거) → 아주 작은 조각 버림."""
    r = MIN_FEATURE / 2
    g = g.intersection(ok).buffer(-r).buffer(r)               # 열기: 가는 금 조각·끝 제거
    g = g.buffer(r).buffer(-r).intersection(ok)               # 닫기 (마지막): 좁은 검은 마스크 틈 메움
    parts = [p for p in getattr(g, "geoms", [g]) if p.geom_type == "Polygon" and p.area >= 0.05]
    return unary_union(parts)


def arc(cx, cy, r, a0, a1, w, n=360):
    pts = [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * k / n)),
            cy + r * math.sin(math.radians(a0 + (a1 - a0) * k / n))) for k in range(n + 1)]
    return LineString(pts).buffer(w / 2, cap_style=2)


def turntable_groove(avoid):
    """왼쪽 턴테이블 유닛 쪽 중심의 원반 홈 (가는 홈 묶음 + 넓은 틈, 바깥 굵은 테)."""
    cx, cy = 118.0, 142.5
    g, r = [], 74.0
    while r < 128.0:
        g.append(arc(cx, cy, r, -62, 62, 0.35))
        r += 1.6 if int((r - 74) / 9) % 2 == 0 else 2.6
    g.append(arc(cx, cy, 131.0, -55, 55, 1.4))
    return unary_union(g).difference(avoid)


def name_fields():
    """앞면 오른쪽 금박 (2026-12-20): 7건반 아이콘 + 'Designed & Built by / Hebu' | # 쓰는 칸, 그 아래 To. 와 쓰는 밑줄 (페인트마커).
    Hebu의 바닥선은 로고 바닥선 (y 212.5), 작은 윗줄은 로고의 윗줄 문구와 같은 높이. 건반은 이 기판의 버튼 배열 (흰 4 + 검은 3).
    자리: USB 배선 (x 280) 오른쪽, 틀의 창 안. #은 크레딧 오른쪽에 세로 구분선을 두고 크레딧 높이 (y 212.5~221.5) 가운데, 줄 끝은 To. 줄과 같은 x."""
    g, right = [], 0.0
    for s, h, x, base in (("Hebu", 5.6, 294.5, 212.5), ("Designed & Built by", 1.7, 294.5, 219.8)):
        shape_, w = text(s, h)
        g.append(affinity.translate(shape_, x, base + h / 2))
        right = max(right, x + w)
    kx, ky = 283.2, 212.6
    g += [box(kx + 2.0 * i, ky, kx + 2.0 * i + 1.5, ky + 4.1) for i in range(4)]
    g += [box(kx + 1.0 + 2.0 * i, ky + 4.8, kx + 2.5 + 2.0 * i, ky + 8.9) for i in range(3)]
    bar = right + 2.2
    g.append(box(bar, 212.5, bar + 0.4, 221.5))
    x1, h, line = 350.5, 4.6, 0.6
    for s, x0, base in (("To.", 304.5, 199.5), ("#", bar + 2.4, 214.7)):
        shape_, w = text(s, h)
        g += [affinity.translate(shape_, x0, base + h / 2), box(x0 + w + 2.0, base, x1, base + line)]
    return unary_union(g)


DATUM_HOLES = ((230.0, 190.0), (320.0, 190.0), (215.0, 270.0), (331.0, 270.0))     # Ø7.6 위치 기준 구멍 (cad KEY_*_DATUM)


def datum_rings(grow=0.0):
    """Ø7.6 구멍 둘레의 금 링 (폭 1.6, 구멍에서 0.5). 안쪽 벽은 도금하지 않는다: Ø7.3 기둥이 끼워지는 치수를 지킨다.
    Ø3.2 나사 구멍 6개의 링은 풋프린트 (MountingHole_3.2mm_M3_GoldRing)의 도금 패드가 만든다."""
    return unary_union([Point(x, y).buffer(5.9 + grow, 64).difference(Point(x, y).buffer(4.3, 64) if not grow else Point(0, 0).buffer(0))
                        for x, y in DATUM_HOLES])


BORDER = (2.0, 0.2)      # 흰 실크 테두리: 외곽에서 선 가운데까지, 폭 (JLC 최소 0.15). 0.6 안쪽은 판 모서리와 구분이 안 됐다. 금 아트(EDGE)까지 0.7 남는다


def border(D, side):
    """판 외곽을 따라가는 흰 실크 테두리 (2026-12-20). 패드 0.3, USB-C 자리에서는 끊는다."""
    outer = max((Polygon(e) for e in D["edges"] if len(e) > 2), key=lambda p: p.area)
    d, w = BORDER
    keep = [Polygon(p).buffer(0.3 + w / 2) for ref, num, net, ln, p in D["pads"] if side in ln and len(p) > 2]
    keep += [Polygon(p).buffer(w / 2) for ref, ln, p in D["courtyards"] if ln == side and len(p) > 2]
    g = outer.buffer(-d).exterior.simplify(0.01).difference(unary_union(keep))
    # 선분으로 그린다 (판만 한 다각형 하나로 넣으면 DRC가 몇 분씩 걸린다). 1mm보다 짧은 토막은 버린다
    return [list(p.coords) for p in getattr(g, "geoms", [g]) if p.length > 1.0]


def qr(data, x0, y0, module):
    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=0)
    q.add_data(data)
    q.make(fit=True)
    m = q.get_matrix()
    n = len(m)
    cells = [box(x0 + c * module, y0 + (n - 1 - r) * module, x0 + (c + 1) * module, y0 + (n - r) * module)
             for r in range(n) for c in range(n) if m[r][c]]
    return unary_union(cells).buffer(0.01, join_style=2).buffer(-0.01, join_style=2), n * module


def main():
    D = json.load(open(sys.argv[1], encoding="utf-8"))
    out = {}
    front_ok, back_ok = allowed_region(D, "F"), allowed_region(D, "B")

    # ---- 앞면 A안
    logo = None
    if len(sys.argv) > 3:
        logo = affinity.translate(shape(json.load(open(sys.argv[3]))), 197.0, 212.5)
        lost = logo.difference(front_ok).area
        if lost > 0.01:
            raise SystemExit(f"로고가 금지 영역에 {lost:.2f} mm² 걸림: 자리를 옮기세요")
    fields = name_fields()
    lost = fields.difference(front_ok).area
    if lost > 0.01:
        raise SystemExit(f"앞면 오른쪽 금박이 금지 영역에 {lost:.2f} mm² 걸림: 자리를 옮기세요")
    avoid = datum_rings(0.8).union(box(*logo.bounds).buffer(1.2) if logo is not None else Point(0, 0).buffer(0))
    front = clean(unary_union([turntable_groove(avoid), fields, datum_rings()] + ([logo] if logo is not None else [])), front_ok)

    # ---- 뒷면: 깃허브 QR (금). 밑에서 볼 때 바로 읽히게 좌우 뒤집어 둔다
    module = 0.5
    code, size = qr(GITHUB, 0.0, 0.0, module)
    # Pico 옆 밑면 (부품 없는 곳, KEY_LED_D7 배선 x 202.56과 보스 구멍 (230, 190) 사이). USB-C·C1/C2 옆은 땜납이 금(GND)으로 번질 위험
    qx, qy = 205.6, 179.0
    code = affinity.translate(affinity.scale(code, -1, 1, origin=(size / 2, 0)), qx, qy)
    # 표준 극성 (밝은 바탕 + 어두운 점): 금 사각형에서 점을 검게 뺀다. 반전 QR은 일부 카메라가 못 읽는다
    quiet = box(qx - 4 * module, qy - 4 * module, qx + size + 4 * module, qy + size + 4 * module)   # 표준 여백 4칸
    lost = quiet.difference(back_ok).area
    if lost > 0.01:
        raise SystemExit(f"QR이 금지 영역에 {lost:.2f} mm² 걸림")
    # 넓은 노출 금은 다른 넷 패드에서 2mm, 부품 자리에서 1mm 이상 (리플로 때 땜납 번짐 방지)
    near_pad = min((quiet.distance(Polygon(p)) for r, n, net, ln, p in D["pads"]
                    if "B" in ln and net != "GND" and len(p) > 2), default=99)
    near_crt = min((quiet.distance(Polygon(p)) for r, ln, p in D["courtyards"] if ln == "B" and len(p) > 2),
                   default=99)
    if near_pad < 2.0 or near_crt < 1.0:
        raise SystemExit(f"QR이 부품에 가까움: 패드 {near_pad:.2f} mm, 부품 자리 {near_crt:.2f} mm")
    print(f"QR 둘레: 가장 가까운 다른 넷 패드 {near_pad:.1f} mm, 부품 자리 {near_crt:.1f} mm")
    back = quiet.difference(code)

    # 동박은 금보다 0.15 넓게 (마스크가 어긋나도 맨 FR-4가 드러나지 않게). 허용 영역 여유 0.5 안이라 간격은 0.35 이상
    out["front_gold"] = mapping(front)
    out["back_gold"] = mapping(back)
    out["front_copper"] = mapping(front.buffer(0.15, join_style=2))
    out["back_copper"] = mapping(back.buffer(0.15, join_style=2))
    out["border"] = {s: border(D, s) for s in "FB"}
    out["border_w"] = BORDER[1]
    out["back_quiet"] = mapping(quiet)              # QR 둘레 비움 (실크·비아 금지)
    out["info"] = {"front_area": front.area, "back_area": back.area, "qr_size": size, "qr": [qx, qy],
                   "logo": logo is not None}
    json.dump(out, open(sys.argv[2], "w"))
    print(f"앞면 금 {front.area:.0f} mm² (로고 {'있음' if logo is not None else '없음'}), 뒷면 QR {size:.1f} mm")


if __name__ == "__main__":
    main()
