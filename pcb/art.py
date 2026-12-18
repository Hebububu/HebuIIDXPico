"""메인 PCB 아트 (KiCad 동봉 Python으로 실행). route_main.py로 배선한 보드에 덧입힌다 (배선은 건드리지 않음).

앞면 (A안, 검은 마스크 + ENIG 금): 왼쪽 턴테이블에서 번져 나오는 원반 홈 + beatmania IIDX 로고
  로고는 pcb/art_local/beatmania_iidx_logo.json (git 제외, 공개 저장소에 올리지 않음). 없으면 로고 없이.
뒷면: 깃허브 QR (금) + 실크 (제목·제작자·주소·기판 번호 칸·라이선스·상표·펌웨어·포고 배열·적층·JLC 번호 자리)

금 아트 = GND 동박 구역(F/B.Cu, 금보다 0.15 넓게) + 같은 모양의 마스크 개방. 그 자리의 GND 비아는 뺀다.
다시 실행하면 앞서 넣은 아트(그룹 'ART')를 지우고 새로 넣는다.

사용: "%LOCALAPPDATA%\\Programs\\KiCad\\10.0\\bin\\python.exe" pcb/art.py
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pcbnew

HERE = Path(__file__).parent
PCB = HERE / "main" / "HebuIIDXPico_main.kicad_pcb"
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


def contains(geo_ps, pos, margin):
    return geo_ps.Collide(pcbnew.VECTOR2I(pos), MM(margin))


class Art:
    def __init__(self, board):
        self.b = board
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
        # gr_poly 하나는 외곽선 하나만 담는다: 구멍을 갈라 붙인(fracture) 조각마다 따로 만든다
        ps = polyset(gold_geo, fracture=True)
        for i in range(ps.OutlineCount()):
            one = pcbnew.SHAPE_POLY_SET()
            one.AddOutline(ps.Outline(i))
            s = pcbnew.PCB_SHAPE(self.b, pcbnew.SHAPE_T_POLY)
            s.SetLayer(mask)
            s.SetFilled(True)
            s.SetWidth(0)
            s.SetPolyShape(one)
            self.add(s)

    def text(self, s, x, y, h=1.0, th=0.15, layer=pcbnew.B_SilkS):
        t = pcbnew.PCB_TEXT(self.b)
        t.SetText(s)
        t.SetLayer(layer)
        t.SetTextSize(pcbnew.VECTOR2I(MM(h), MM(h)))
        t.SetTextThickness(MM(th))
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
        t.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
        t.SetMirrored(layer in (pcbnew.B_SilkS, pcbnew.B_Cu))   # 밑에서 바로 읽힘
        t.SetPosition(V(x, y))
        return self.add(t)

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


def hide_fields(board):
    """부품 필드 중 참조 번호만 실크에 남긴다 (LCSC 번호 등이 밑면에 'C14663'처럼 찍히던 것)."""
    n = 0
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        # 나사 구멍·피듀셜 번호(투명 케이스로 보임)와 택트 번호(BOOTSEL/GPIO 이름 실크가 대신함)도 숨긴다
        hide_ref = ref.startswith(("H", "FID")) or ref in ("SW12", "SW13", "SW14")
        for f in fp.GetFields():
            if (not f.IsReference() or hide_ref) and f.IsVisible():
                f.SetVisible(False)
                n += 1
    return n


def remove_old(board):
    for g in list(board.Groups()):
        if g.GetName() == "ART":
            items = list(g.GetItems())
            for it in items:                     # 그룹에서 먼저 빼고 지운다 (그룹이 지운 항목을 가리키면 죽음)
                g.RemoveItem(it)
            for it in items:
                board.Delete(it)
            board.Delete(g)


# ------------------------------------------------------------------ 뒷면 실크 (밑에서 볼 때 바로 읽힘, 좌표는 윗면 기준)
def back_silk(a, qr):
    """밑면 실크. 밑에서 보면 좌우가 뒤집히므로 '왼쪽에 놓일 것'은 윗면 좌표의 큰 x 쪽에 둔다."""
    # 위 왼쪽 띠 (x 221~262, 부품 없음): 'To.' + 이름 쓸 자리 (페인트마커). 밑에서 보면 띠의 오른쪽 끝
    a.text("To.", 257.0, 274.0, h=2.5, th=0.35)
    a.line(223.0, 262.0, 254.0, 262.0, w=0.3)                    # 이름 밑줄 (위 13mm 빈 공간)
    # 위 오른쪽 띠 (x 289~327, J1·C1/C2 오른쪽): 제목·제작자·주소·기판 번호
    cx = 308.0
    a.text("HebuIIDXPico", cx, 277.0, h=3.0, th=0.45)
    a.text("KEY UNIT MAIN BOARD  -  REV A  -  2026.12", cx, 273.3, h=1.0)
    a.text("Designed by Hebububu", cx, 270.0, h=1.2, th=0.18)
    a.text("github.com/Hebububu/HebuIIDXPico", cx, 267.4, h=1.0)
    a.text("No. #", cx + 9.0, 262.0, h=1.6, th=0.25)              # 밑에서 '[No. #] [칸]'
    a.rect(cx - 10.5, 260.4, cx + 5.5, 263.6)                    # 기판 번호 쓰는 칸 (흰 실크)
    # Pico 밑 왼쪽 (x 236~268): 라이선스·상표 + JLC 주문 번호 자리
    lx = 252.0
    for i, (s, h) in enumerate([("LICENSE", 1.2), ("Based on iidx_pico by whowechina", 1.0),
                                ("github.com/whowechina/iidx_pico", 1.0), ("CC BY-NC 4.0", 1.0),
                                ("Non-commercial use only. Not for sale.", 1.0), ("", 1.0),
                                ("beatmania IIDX is a trademark of", 1.0), ("Konami Amusement. Fan-made,", 1.0),
                                ("not affiliated with Konami.", 1.0)]):
        if s:
            a.text(s, lx, 198.0 - i * 2.4, h=h, th=0.18 if h > 1.0 else 0.15)
    # 택트 이름 (밑판 누름 구멍과 같은 자리)
    for name, x in (("BOOTSEL", 316.0), ("GPIO1", 308.0), ("GPIO0", 300.0)):
        a.text(name, x, 203.6, h=1.0)
    # Pico 밑 오른쪽: QR (금, art_geom) + 아래 펌웨어·포고·적층
    qx, qy, qs = qr
    rx = qx + qs / 2
    a.text("SOURCE / DOCS", rx, qy - 3.6, h=1.0)                  # QR 여백(4칸 = 2mm) 아래
    for i, s in enumerate(["FIRMWARE: hold BOOTSEL, plug USB,", "copy .uf2 to RPI-RP2",
                           "POGO 1-8: GND LED GND SCL", "SDA DET 5V 5V",
                           "4L 1.6 JLC04161H-7628 ENIG"]):
        a.text(s, rx, qy - 6.2 - i * 2.2, h=1.0)


def main():
    board = pcbnew.LoadBoard(str(PCB))
    remove_old(board)
    print("숨긴 부품 필드:", hide_fields(board))
    D = dump(board)
    with tempfile.TemporaryDirectory() as td:
        dj, oj = Path(td) / "dump.json", Path(td) / "art.json"
        dj.write_text(json.dumps(D), encoding="utf-8")
        cmd = ["uv", "run", "--quiet", "--with", "shapely", "--with", "qrcode", "python",
               str(HERE / "art_geom.py"), str(dj), str(oj)] + ([str(LOGO)] if LOGO.exists() else [])
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(r.stdout.strip())
        if r.returncode:
            raise SystemExit(r.stderr.strip()[-800:])
        out = json.loads(oj.read_text(encoding="utf-8"))
    if not LOGO.exists():
        print("로고 파일 없음 (pcb/art_local/beatmania_iidx_logo.json): 로고 없이 진행")

    a = Art(board)
    a.gold(out["front_copper"], out["front_gold"], pcbnew.F_Cu, pcbnew.F_Mask)
    a.gold(out["back_copper"], out["back_gold"], pcbnew.B_Cu, pcbnew.B_Mask)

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
    board.BuildConnectivity()                    # 지운 비아·옛 아트를 연결 정보에서 빼야 채우기가 안전
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(str(PCB), board)
    sys.path.insert(0, str(HERE))
    from gen_layout import write_stackup        # 검은 마스크·ENIG·흰 실크 + JLC04161H-7628 (렌더 색, 제작 메모)
    write_stackup(PCB)
    print(f"아트: 앞면 금 {info['front_area']:.0f} mm², 뒷면 QR {info['qr_size']:.1f} mm, 뺀 GND 비아 {removed}")


if __name__ == "__main__":
    main()
