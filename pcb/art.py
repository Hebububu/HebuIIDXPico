"""메인 PCB 아트 (KiCad 동봉 Python으로 실행). route_main.py로 배선한 보드에 덧입힌다 (배선은 건드리지 않음).

앞면 (A안, 검은 마스크 + ENIG 금): 왼쪽 턴테이블에서 번져 나오는 원반 홈 + beatmania IIDX 로고 + 크레딧과 # 칸, 그 아래 To. 칸
  로고는 pcb/art_local/beatmania_iidx_logo.json (git 제외, 공개 저장소에 올리지 않음). 없으면 로고 없이.
뒷면: 깃허브 QR (금) + 실크 (제목·제작자·주소·기판 번호 칸·라이선스·상표·펌웨어·포고 배열·적층·JLC 번호 자리)

금 아트 = GND 동박 구역(F/B.Cu, 금보다 0.15 넓게) + 같은 모양의 마스크 개방. 그 자리의 GND 비아는 뺀다.
다시 실행하면 앞서 넣은 아트(그룹 'ART')를 지우고 새로 넣는다.

실크 글자는 모두 세리프 (Arvo Bold, pcb/lib/fonts) 도형이다 (text_geom.py): KiCad 글꼴 설치가 필요 없다.

사용: "%LOCALAPPDATA%\\Programs\\KiCad\\10.0\\bin\\python.exe" pcb/art.py [tt_pad tt_sensor]
      (이름 없이 = 메인 PCB 아트, 이름을 주면 그 보드의 부품 번호만 세리프로)
"""
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pcbnew

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from mcu import PARTS as MCU_PARTS  # noqa: E402
PCB = Path(os.environ.get("ART_PCB", HERE / "main" / "HebuIIDXPico_main.kicad_pcb"))      # ART_PCB: 사본에서 미리보기
NAME = "main_v2" if "main_v2" in PCB.name else "main"
LOGO = HERE / "art_local" / "beatmania_iidx_logo.json"
KY0 = 300.0
MM = pcbnew.FromMM


def V(x, y):
    return pcbnew.VECTOR2I(MM(x), MM(KY0 - y))


# ------------------------------------------------------------------ 보드 형상 덤프 (y 위쪽 +)
RETURN_R = 2.5      # 신호 비아에서 이 거리 안의 GND 비아 = 귀환 비아 (copper.stitch_returns와 같은 기준)


def protected_vias(b):
    """층을 바꾸는 신호(GND·+5V 외 넷) 비아 가까이의 GND 비아: 아트가 지우지도 덮지도 않는다.
    (2026-12-18 Codex: 아트 자리 비아를 지우며 KEY_LED_D7 등의 귀환 비아가 1.2 → 10.7mm로 멀어졌음)"""
    vias = [t for t in b.GetTracks() if t.GetClass() == "PCB_VIA"]
    sig = [t.GetPosition() for t in vias if t.GetNetname() not in ("GND", "+5V")]
    out = set()
    for t in vias:
        if t.GetNetname() != "GND":
            continue
        q = t.GetPosition()
        if t.IsLocked() or any((q.x - s.x) ** 2 + (q.y - s.y) ** 2 <= MM(RETURN_R) ** 2 for s in sig):
            out.add(t.m_Uuid.AsString())
    return out


def dump(b):
    mm = pcbnew.ToMM
    D = {"pads": [], "holes": [], "edges": [], "tracks": [], "vias": [], "courtyards": []}
    for fp in b.GetFootprints():
        for p in fp.Pads():
            for ln, L in (("F", pcbnew.F_Cu), ("B", pcbnew.B_Cu)):
                if p.IsOnLayer(L):
                    ps = p.GetEffectivePolygon(L)
                    o = ps.Outline(0)
                    D["pads"].append([fp.GetReference(), p.GetNumber(), p.GetNetname(), ln,
                                      [(mm(o.CPoint(k).x), KY0 - mm(o.CPoint(k).y)) for k in range(o.PointCount())]])
            if p.HasHole():
                q = p.GetPosition()
                D["holes"].append([mm(q.x), KY0 - mm(q.y), mm(max(p.GetDrillSize().x, p.GetDrillSize().y)),
                                   p.GetNetname()])
        fp.BuildCourtyardCaches()
        for ln, L in (("F", pcbnew.F_CrtYd), ("B", pcbnew.B_CrtYd)):
            cy = fp.GetCourtyard(L)
            for i in range(cy.OutlineCount()):
                o = cy.Outline(i)
                D["courtyards"].append([fp.GetReference(), ln,
                                        [(mm(o.CPoint(k).x), KY0 - mm(o.CPoint(k).y)) for k in range(o.PointCount())]])
    ps = pcbnew.SHAPE_POLY_SET()
    b.GetBoardPolygonOutlines(ps, False)
    for i in range(ps.OutlineCount()):
        o = ps.Outline(i)
        D["edges"].append([(mm(o.CPoint(k).x), KY0 - mm(o.CPoint(k).y)) for k in range(o.PointCount())])
        for h in range(ps.HoleCount(i)):
            hh = ps.Hole(i, h)
            D["edges"].append([(mm(hh.CPoint(k).x), KY0 - mm(hh.CPoint(k).y)) for k in range(hh.PointCount())])
    prot = protected_vias(b)
    for t in b.GetTracks():
        if t.GetClass() == "PCB_VIA":
            q = t.GetPosition()
            D["vias"].append([t.GetNetname(), mm(q.x), KY0 - mm(q.y), mm(t.GetWidth(pcbnew.F_Cu)),
                              t.m_Uuid.AsString() in prot])
        else:
            s, e = t.GetStart(), t.GetEnd()
            D["tracks"].append([t.GetNetname(), b.GetLayerName(t.GetLayer()), mm(s.x), KY0 - mm(s.y),
                                mm(e.x), KY0 - mm(e.y), mm(t.GetWidth())])
    return D


# ------------------------------------------------------------------ geojson → KiCad 다각형
def polyset(geo, fracture=False):
    ps = pcbnew.SHAPE_POLY_SET()
    polys = geo["coordinates"] if geo["type"] == "MultiPolygon" else [geo["coordinates"]] if geo["type"] == "Polygon" else []
    for rings in polys:
        o = ps.NewOutline()
        for x, y in rings[0][:-1]:
            ps.Append(MM(x), MM(KY0 - y), o)
        for hole in rings[1:]:
            h = ps.NewHole(o)
            for x, y in hole[:-1]:
                ps.Append(MM(x), MM(KY0 - y), o, h)
    if fracture:
        ps.Fracture()
    return ps


def run_uv(script, data, *pkgs, extra=()):
    """형상 계산 스크립트(shapely)를 uv Python으로 돌린다: data(JSON) → 결과(JSON)."""
    with tempfile.TemporaryDirectory() as td:
        i, o = Path(td) / "in.json", Path(td) / "out.json"
        i.write_text(json.dumps(data), encoding="utf-8")
        cmd = ["uv", "run", "--quiet"] + [x for p in ("shapely", *pkgs) for x in ("--with", p)]
        r = subprocess.run(cmd + ["python", str(HERE / script), str(i), str(o), *extra],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.stdout.strip():
            print(r.stdout.strip())
        if r.returncode:
            raise SystemExit(r.stderr.strip()[-800:])
        return json.loads(o.read_text(encoding="utf-8"))


def contains(geo_ps, pos, margin):
    return geo_ps.Collide(pcbnew.VECTOR2I(pos), MM(margin))


class Art:
    def __init__(self, board):
        self.b = board
        self.texts = []
        self.group = pcbnew.PCB_GROUP(board)
        self.group.SetName("ART")
        board.Add(self.group)

    def add(self, item):
        self.b.Add(item)
        self.group.AddItem(item)
        return item

    def gold(self, copper_geo, gold_geo, cu, mask):
        if not gold_geo["coordinates"]:
            return
        z = pcbnew.ZONE(self.b)
        z.SetLayer(cu)
        z.SetNet(self.b.FindNet("GND"))
        z.SetZoneName("ART")
        z.SetAssignedPriority(10)
        z.SetMinThickness(MM(0.1))
        z.SetLocalClearance(MM(0.3))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_NEVER)   # 겉면 GND 붓기와 겹쳐 이어진다
        outline = polyset(copper_geo)
        z.SetOutline(outline)
        outline.thisown = False                  # SetOutline은 포인터를 가져간다: 파이썬이 지우면 죽음
        self.add(z)
        self.polys(gold_geo, mask)

    def polys(self, geo, layer):
        # gr_poly 하나는 외곽선 하나만 담는다: 구멍을 갈라 붙인(fracture) 조각마다 따로 만든다
        ps = polyset(geo, fracture=True)
        for i in range(ps.OutlineCount()):
            one = pcbnew.SHAPE_POLY_SET()
            one.AddOutline(ps.Outline(i))
            s = pcbnew.PCB_SHAPE(self.b, pcbnew.SHAPE_T_POLY)
            s.SetLayer(layer)
            s.SetFilled(True)
            s.SetWidth(0)
            s.SetPolyShape(one)
            self.add(s)

    def text(self, s, x, y, h=1.2, layer=pcbnew.B_SilkS, angle=0.0):
        """세리프 글자 (Arvo Bold, 가운데 정렬). flush_text()에서 한꺼번에 도형으로 바꾼다. h = 대문자 높이."""
        self.texts.append((s, x, y, h, layer, angle))

    def flush_text(self):
        uniq = sorted({(s, h) for s, _, _, h, _, _ in self.texts})
        geo = dict(zip(uniq, run_uv("text_geom.py", uniq, "matplotlib")))
        for s, x, y, h, layer, angle in self.texts:
            g, w = geo[(s, h)]
            mir = -1 if layer == pcbnew.B_SilkS else 1               # 뒷면은 밑에서 바로 읽히게 뒤집음
            c, n = math.cos(math.radians(angle)), math.sin(math.radians(angle))
            def move(q):
                u, v = mir * (q[0] - w / 2), q[1]
                return (x + u * c - v * n, y + u * n + v * c)
            polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
            self.polys({"type": "MultiPolygon", "coordinates": [[[move(q) for q in r] for r in p] for p in polys]},
                       layer)
        self.texts.clear()

    def line(self, x0, y0, x1, y1, w=0.15, layer=pcbnew.B_SilkS):
        s = pcbnew.PCB_SHAPE(self.b, pcbnew.SHAPE_T_SEGMENT)
        s.SetLayer(layer)
        s.SetStart(V(x0, y0))
        s.SetEnd(V(x1, y1))
        s.SetWidth(MM(w))
        return self.add(s)

    def rect(self, x0, y0, x1, y1, layer=pcbnew.B_SilkS, filled=True):
        r = pcbnew.PCB_SHAPE(self.b, pcbnew.SHAPE_T_RECT)
        r.SetLayer(layer)
        r.SetStart(V(x0, y1))
        r.SetEnd(V(x1, y0))
        r.SetFilled(filled)
        r.SetWidth(MM(0.15))
        return self.add(r)


HIDE_REF = ("H", "FID")                       # 나사 구멍·피듀셜 (투명 케이스로 보임)
HIDE_REFS = {"main": ("SW12", "SW13", "SW14", "R44", "R45", *MCU_PARTS)}   # 택트·시험 패드: 이름 실크가 대신함. RP2040 회로: 0402라 번호가 서로 겹친다
# 나사 구멍·핀 번호와 LED 직렬 저항을 피하는 실크 오프셋 (mm)
REF_SHIFT = {"tt_pad": {"J1": (2.5, 0.0)}, "main": {"D1": (2.15, 1.4), "R39": (0, 2.95), "C66": (-1.6, 0),
                                                       "R1": (-3.2, 0), "C67": (0, 3.0), "R41": (0, -2.9), "C68": (2.0, 0), "D12": (-3.9, 0), "D13": (3.9, 0)}}
HIDE_REFS["main_v2"] = HIDE_REFS["main"]
# v2: 번호가 옆 부품·패드·비아 구멍·다른 번호에 걸리지 않는 자리. 포고는 두 줄의 바깥쪽에 핀과 나란히 놓는다
REF_SHIFT["main_v2"] = {
    **REF_SHIFT["main"], **{f"D{i}": (0.1, 0) for i in range(2, 12)}, "C66": (0, 0),
    **{f"J{100 * u + i}": (-2.7 if (i % 2 == 1) == (u == 1) else 2.7, 2.3) for u in (1, 2) for i in range(1, 17)},
    "C2": (-0.1, -0.3), "C4": (-0.3, 0), "C21": (-0.5, 0.1), "C24": (-0.5, 0), "C41": (0.4, -0.1),
    "C44": (0.5, 0.1), "C67": (0.3, 3.3), "D1": (1.45, 2.4), "J1": (-0.2, 0.1), "R1": (-3.2, 0.1),
    "U6": (0.5, 3.9), "U10": (-1.1, 3.2), "U13": (0.2, 0), "U20": (-1, 2.3), "U22": (0.1, 0.2),
    "U23": (-0.2, 0),
}
# v2: 서로 맞닿는 0402 외곽선은 실크에서 뺀다 (번호도 없는 RP2040 회로 부품)
OUTLINE_OFF = {"main_v2": ("R4", "R5", "R6", "C50", "C52", "C53", "C54", "C55", "C59", "C62")}
SILK = (pcbnew.F_SilkS, pcbnew.B_SilkS)


def serif_refs(a, name):
    """부품 번호를 세리프 도형으로 바꾼다. 필드는 모두 숨기고(자리는 그대로 남음) 그 자리에 그린다.
    LCSC 번호 같은 다른 필드는 실크에 남기지 않는다."""
    n = 0
    for fp in a.b.GetFootprints():
        ref = fp.GetReference()
        for f in fp.GetFields():
            f.SetVisible(False)
        f = fp.Reference()
        if f.GetLayer() not in SILK or ref.startswith(HIDE_REF) or ref in HIDE_REFS.get(name, ()):
            continue
        q = f.GetPosition()
        dx, dy = REF_SHIFT.get(name, {}).get(ref, (0.0, 0.0))
        a.text(ref, pcbnew.ToMM(q.x) + dx, KY0 - pcbnew.ToMM(q.y) + dy, h=1.0, layer=f.GetLayer(),
               angle=f.GetDrawRotation().AsDegrees())
        n += 1
        # 풋프린트에 그려진 핀 번호(패드 보드 J1 '1'·'8'): 원본은 Fab 층으로 옮겨 두고 세리프로 그린다
        for g in fp.GraphicalItems():
            if g.GetClass() == "PCB_TEXT" and g.GetText().isdigit():
                front = not fp.IsFlipped()
                g.SetLayer(pcbnew.F_Fab if front else pcbnew.B_Fab)
                q = g.GetPosition()
                a.text(g.GetText(), pcbnew.ToMM(q.x), KY0 - pcbnew.ToMM(q.y), h=1.0, layer=SILK[0 if front else 1],
                       angle=g.GetDrawRotation().AsDegrees())
    return n


def clear_silk_vias(a):
    """실크에 구멍이 걸리는 스티칭 GND 비아를 가장 가까운 빈자리로 옮긴다 (신호·귀환·잠근 비아는 그대로)."""
    from copper import Space
    b, r = a.b, MM(0.3 / 2 + 0.1)
    sp, prot, gnd = Space(b, ("U1", "J1")), protected_vias(b), b.FindNet("GND")
    silk = [d.GetEffectiveShape(d.GetLayer()) for d in b.GetDrawings() if d.GetLayer() in SILK]
    moved = []
    for t in list(b.GetTracks()):
        if t.GetClass() != "PCB_VIA" or t.GetNetname() != "GND" or t.IsLocked() or t.m_Uuid.AsString() in prot:
            continue
        p = pcbnew.VECTOR2I(t.GetPosition())
        if not any(s.Collide(p, r) for s in silk):
            continue
        ends = [u for u in b.GetTracks() if u.GetClass() != "PCB_VIA" and u.GetNetname() == "GND" and p in (u.GetStart(), u.GetEnd())]
        if ends:                                             # 패드에서 나온 선의 끝: 옮기면 끊긴다
            continue
        t.SetPosition(pcbnew.VECTOR2I(0, 0))
        spots = sorted((dx * dx + dy * dy, dx, dy) for dx in range(-20, 21) for dy in range(-20, 21))
        for _, dx, dy in spots:
            q = pcbnew.VECTOR2I(p.x + MM(dx * 0.1), p.y + MM(dy * 0.1))
            if not any(s.Collide(q, r) for s in silk) and sp.via_ok(q, MM(0.3), gnd, MM(0.35)):
                t.SetPosition(q)
                moved.append((round(pcbnew.ToMM(p.x), 2), round(pcbnew.ToMM(p.y), 2), dx / 10, dy / 10))
                break
        else:
            t.SetPosition(p)
            print("  옮길 자리가 없는 비아", pcbnew.ToMM(p.x), pcbnew.ToMM(p.y))
    return moved


def remove_old(board):
    for g in list(board.Groups()):
        if g.GetName() == "ART":
            items = list(g.GetItems())
            for it in items:                     # 그룹에서 먼저 빼고 지운다 (그룹이 지운 항목을 가리키면 죽음)
                g.RemoveItem(it)
            for it in items:
                board.Delete(it)
            board.Delete(g)


# ------------------------------------------------------------------ 실크 글 (좌표는 윗면 기준)
def back_silk(a, qr):
    """밑면 실크. 밑에서 보면 좌우가 뒤집히므로 '왼쪽에 놓일 것'은 윗면 좌표의 큰 x 쪽에 둔다."""
    # 위 띠 한쪽 (x 221~262, 부품 없음): 'To.' + 이름 쓸 자리 (페인트마커)
    a.text("To.", 257.0, 274.0, h=2.8)
    a.line(223.0, 262.0, 254.0, 262.0, w=0.3)                    # 이름 밑줄 (위 13mm 빈 공간)
    # 위 띠 다른 쪽 (x 289~327, J1·C1/C2 옆): 제목·제작자·주소·기판 번호
    cx = 308.0
    a.text("HebuIIDXPico", cx, 274.0, h=3.2)
    a.text("KEY UNIT MAIN BOARD - REV A - 2026.12", cx, 270.2, h=1.1)
    a.text("Designed by Hebububu", cx, 267.2, h=1.5)
    a.text("github.com/Hebububu/HebuIIDXPico", cx, 264.4, h=1.2)
    a.text("No. #", cx + 9.5, 259.0, h=2.0)                       # 밑에서 '[No. #] [칸]'
    a.rect(cx - 10.5, 257.4, cx + 5.0, 260.6)                    # 기판 번호 쓰는 칸 (흰 실크)
    # Pico 옆 빈 곳 (밑에서 볼 때 오른쪽, x 198~228): 라이선스·상표 → QR (금, art_geom) → 펌웨어·포고·적층을 한 줄로 쌓는다
    qx, qy, qs = qr
    rx = qx + qs / 2
    y = qy + qs + 23.2                                           # 마지막 줄이 QR 금 테두리 위 1.6mm
    for s, h, step in [("LICENSE", 1.5, 2.4), ("Based on iidx_pico by whowechina", 1.2, 2.2),
                       ("github.com/whowechina/iidx_pico", 1.2, 2.2), ("CC BY-NC 4.0", 1.2, 2.2),
                       ("Non-commercial use only.", 1.2, 2.2), ("Not for sale.", 1.2, 3.4),
                       ("beatmania IIDX is a trademark of", 1.2, 2.2), ("Konami Amusement. Fan-made,", 1.2, 2.2),
                       ("not affiliated with Konami.", 1.2, 0.0)]:
        a.text(s, rx, y, h=h)
        y -= step
    a.text("SOURCE / DOCS", rx, qy - 3.6, h=1.2)                  # QR 여백(4칸 = 2mm) 아래
    for i, s in enumerate(["FIRMWARE:", "hold BOOTSEL, plug USB", "copy .uf2 to RPI-RP2",
                           "POGO 1-8: GND LED GND SCL", "SDA DET 5V 5V",
                           "4L 1.6 JLC04161H-7628 ENIG"]):
        a.text(s, rx, qy - 6.2 - i * 2.2, h=1.2)
    # 택트 이름 (밑판 누름 구멍과 같은 자리)
    for name, x in (("BOOTSEL", 316.0), ("GPIO1", 308.0), ("GPIO0", 300.0)):
        a.text(name, x, 203.6, h=1.2)


def small_board(name):
    """패드·센서 보드: 부품 번호만 세리프로 (금 아트 없음)."""
    path = HERE / name / f"HebuIIDXPico_{name}.kicad_pcb"
    board = pcbnew.LoadBoard(str(path))
    remove_old(board)
    a = Art(board)
    n = serif_refs(a, name)
    a.flush_text()
    pcbnew.SaveBoard(str(path), board)
    print(f"{name}: 세리프 부품 번호 {n}개")


def main():
    board = pcbnew.LoadBoard(str(PCB))
    remove_old(board)
    out = run_uv("art_geom.py", dump(board), "qrcode", "matplotlib", extra=[str(LOGO)] if LOGO.exists() else [])
    if not LOGO.exists():
        print("로고 파일 없음 (pcb/art_local/beatmania_iidx_logo.json): 로고 없이 진행")

    a = Art(board)
    a.gold(out["front_copper"], out["front_gold"], pcbnew.F_Cu, pcbnew.F_Mask)
    a.gold(out["back_copper"], out["back_gold"], pcbnew.B_Cu, pcbnew.B_Mask)

    for side, layer in (("F", pcbnew.F_SilkS), ("B", pcbnew.B_SilkS)):      # 외곽 흰 테두리
        for pts in out["border"][side]:
            for p, q in zip(pts, pts[1:]):
                a.line(*p, *q, w=out["border_w"], layer=layer)

    # 금 위·QR 둘레의 GND 비아는 뺀다 (금에 구멍이 보이지 않게). 내층 GND 면이 이어 주므로 전기적 영향 없음
    keep_out = [polyset(out["front_copper"]), polyset(out["back_copper"]), polyset(out["back_quiet"])]
    removed = 0
    prot = protected_vias(board)
    for t in list(board.GetTracks()):
        if (t.GetClass() == "PCB_VIA" and t.GetNetname() == "GND" and not t.IsLocked()
                and t.m_Uuid.AsString() not in prot):
            if any(contains(k, t.GetPosition(), 0.35) for k in keep_out):
                board.Delete(t)
                removed += 1
    info = out["info"]
    back_silk(a, (info["qr"][0], info["qr"][1], info["qr_size"]))
    print("세리프 부품 번호:", serif_refs(a, NAME))
    for ref in OUTLINE_OFF.get(NAME, ()):
        fp = board.FindFootprintByReference(ref)
        for g in list(fp.GraphicalItems()):
            if g.GetLayer() in SILK:
                g.SetLayer(pcbnew.B_Fab if fp.IsFlipped() else pcbnew.F_Fab)
    for name, ref, dx in (("CK", "TP1", -0.2), ("IO", "TP2", 0.0), ("RUN", "TP3", 0.7), ("GND", "TP4", -0.9 if NAME == "main_v2" else 0.0)):      # 윗면 시험 패드 (SWD, RUN)
        a.text(name, MCU_PARTS[ref][0] + dx, KY0 - MCU_PARTS[ref][1] - 1.6, h=1.0, layer=pcbnew.F_SilkS)
    a.flush_text()
    if NAME == "main_v2":
        print("실크를 비켜 옮긴 GND 비아:", clear_silk_vias(a))
    board.BuildConnectivity()                    # 지운 비아·옛 아트를 연결 정보에서 빼야 채우기가 안전
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(str(PCB), board)
    sys.path.insert(0, str(HERE))
    from gen_layout import write_stackup        # 검은 마스크·ENIG·흰 실크 + JLC04161H-7628 (렌더 색, 제작 메모)
    write_stackup(PCB)
    print(f"아트: 앞면 금 {info['front_area']:.0f} mm², 뒷면 QR {info['qr_size']:.1f} mm, 뺀 GND 비아 {removed}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        for board_name in sys.argv[1:]:
            small_board(board_name)
    else:
        main()
