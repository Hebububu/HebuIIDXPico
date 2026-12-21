"""PCB 배치 생성 (KiCad 동봉 Python으로 실행: pcbnew API).

위치는 하우징(cad/params.py, cad/housing.py)에서 가져온다. 좌표계:
  전역(하우징): X 왼쪽→오른쪽, Y 앞(0)→뒤(285), 단위 mm, Y가 위로
  KiCad: kx = X, ky = 300 - Y (Y 반전)

윗면(F.Cu)에는 RP2040 회로 (배치는 pcb/mcu.py), USB-C, MX 스위치(사용자가 꽂음)만 온다: 하우징 케이스가 PCB 위 0.5부터 꽉 차 있다.
나머지 SMD 부품(핫스왑 소켓, 키 LED, 포고, 수동 부품, IC, 탭트)은 모두 밑면(B.Cu, 소켓 간격 3mm 안).

사용: "%LOCALAPPDATA%\\Programs\\KiCad\\10.0\\bin\\python.exe" pcb/gen_layout.py [main|tt_pad|tt_sensor]
      → pcb/<board>/<project>.kicad_pcb (배선 없음, GND 면 포함)
      main-retrim → 기존 메인 보드의 배선을 유지하며 외곽과 GND 면 갱신
"""
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "cad"))
import mcu
import power                             # noqa: E402  (RP2040 회로 배치·배선)
import params as P                     # noqa: E402  (하우징 치수)
from sexpr import find, find_all, parse  # noqa: E402

KICAD = Path(os.path.expandvars(r"%LOCALAPPDATA%\Programs\KiCad\10.0"))
KICAD_CLI = KICAD / "bin" / "kicad-cli.exe"
STOCK_FP = KICAD / "share" / "kicad" / "footprints"
OWN_FP = HERE / "lib" / "HebuIIDXPico.pretty"

KY0 = 300.0


def kxy(x, y):
    return pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(KY0 - y))


def mm(v):
    return pcbnew.ToMM(v)


# ------------------------------------------------------------------ 하우징에서 가져오는 위치
YC = P.YC
KEY_XC = (P.KEY_X0 + P.KEY_X1) / 2                       # 273, 키 유닛 중심 (포트 B = 포트 A를 여기서 180°)


def rot180(x, y):
    return 2 * KEY_XC - x, 2 * YC - y


def sw_xy(x, y, dx, dy):
    a = math.radians(P.SWITCH_ROT)
    return x + dx * math.cos(a) - dy * math.sin(a), y + dx * math.sin(a) + dy * math.cos(a)


def joint(x):
    return dict(pins=[(x, YC - P.PIN_DY), (x, YC + P.PIN_DY)],
                magnets=[(x, YC - P.MAGNET_DY), (x, YC + P.MAGNET_DY)],
                thumbs=[(x, YC - P.THUMB_DY), (x, YC + P.THUMB_DY)])


KEY_BASE_SCREWS = [(183.0, 40.0), (183.0, YC), (183.0, P.DEPTH - 40), (363.0, 40.0), (363.0, YC),
                   (363.0, P.DEPTH - 40), (230.0, 20.0), (320.0, 20.0), (230.0, 190.0), (320.0, 190.0),
                   (215.0, 270.0), (331.0, 270.0)]
# ↑ PCB 구멍·외곽 기준 (2026-12-18 배선본). 하우징은 2026-12-19에 ② 자리를 옮겼고 이 구멍을 다음과 같이 쓴다:
#   (183 / 363, YC) ③ PCB 볼트, (230 / 320, 190) 밑판 위치 기준 기둥, (215 / 331, 270) 틀 보스 위치 기준
KEY_PCB_SCREWS = [(P.PANEL_X0 + px, P.MAIN_KEYS[0][1]) for px in P.BLACK_PX] + \
                 [(P.PANEL_X0 + px, P.AUX_KEYS[0][1]) for px in P.BLACK_PX]


PCB_CLAMP_SCREWS = [(183.0, YC), (363.0, YC)]     # 포고 옆 PCB 볼트 (Ø3.4)


def corner_points(x0, x1, inset=P.TOP_SCREW_INSET):
    return [(x0 + inset, inset), (x1 - inset, inset), (x0 + inset, P.DEPTH - inset), (x1 - inset, P.DEPTH - inset)]


# 피듀셜 (x, y, 밑면): 면마다 비대칭 세 점. 키·버스 차선·포트 회로를 피한 빈자리 (route_main.py가 장애물로 본다)
FIDUCIALS = [(195.0, 66.0, False), (351.0, 66.0, False), (195.0, 232.0, False),
             (195.0, 60.0, True), (351.0, 60.0, True), (345.0, 226.0, True)]

# 나사 보스(x=183, 363)와 0.5 mm 간격을 두고 양쪽 측면을 직선으로 유지.
BODY_X0 = 183.0 + P.BASE_BOSS_D / 2 + 0.5
MAIN_Y0, MAIN_Y1 = 53.0, P.DEPTH - P.WALL - 0.5


def main_outline_points():
    """왼쪽 반쪽을 키 유닛 중심선에 반사한다. 몸통과 탭의 경사면은 모두 45°."""
    x, y0, y1 = BODY_X0, MAIN_Y0, MAIN_Y1
    tip = P.KEY_XA + P.WALL + 0.5
    # 다웰핀 보스 사이로 들어가는 끝에서 포트 회로까지 두 단계로 넓힌다.
    wing = [(tip, 12.9), (tip + 3, 15.9), (166.0, 15.9),
            (175.1, 25), (x - 8, 25), (x, 33)]
    left = [(x + 8, y0), (x, y0 + 8)]
    left += [(px, YC - dy) for px, dy in reversed(wing)]
    left += [(px, YC + dy) for px, dy in wing]
    left += [(x, y1 - 8), (x + 8, y1)]
    # 모든 꺾임은 45°. 접점 사이의 R2 원호를 6등분하면 현과 원의 차이는 0.005 mm 미만.
    radius = 2.0
    offset = radius * math.tan(math.pi / 8)
    rounded = []
    path = [(KEY_XC, y0), *left, (KEY_XC, y1)]
    for a, b, c in zip(path, path[1:], path[2:]):
        heading = math.atan2(b[1] - a[1], b[0] - a[0])
        turn = math.remainder(math.atan2(c[1] - b[1], c[0] - b[0]) - heading, 2 * math.pi)
        r = math.copysign(radius, turn)
        cx = b[0] - offset * math.cos(heading) - r * math.sin(heading)
        cy = b[1] - offset * math.sin(heading) + r * math.cos(heading)
        for i in range(7):
            angle = heading + turn * i / 6
            rounded.append(kxy(cx + r * math.sin(angle), cy - r * math.cos(angle)))
    # KiCad의 정수 좌표로 변환한 후 반사해 양쪽의 반올림 차이를 없앤다.
    span = pcbnew.FromMM(2 * KEY_XC)
    return rounded + [pcbnew.VECTOR2I(span - p.x, p.y) for p in reversed(rounded)]


# ------------------------------------------------------------------ 넷리스트
def netlist(sch):
    out = sch.with_suffix(".net")
    subprocess.run([str(KICAD_CLI), "sch", "export", "netlist", "--format", "kicadsexpr", "-o", str(out), str(sch)],
                   check=True, capture_output=True)
    d = parse(out.read_text(encoding="utf-8"))
    out.unlink()
    comps = {}
    for c in find_all(find(d, "components"), "comp"):
        ref = find(c, "ref")[1]
        fields = {}
        f = find(c, "fields")
        if f:
            for x in find_all(f, "field"):
                fields[find(x, "name")[1]] = x[2] if len(x) > 2 else ""
        props = {find(p, "name")[1]: (find(p, "value") or [None, ""])[1] for p in find_all(c, "property")}
        comps[ref] = dict(value=find(c, "value")[1], footprint=find(c, "footprint")[1],
                          uuid=find(c, "tstamps")[1], fields=fields,
                          dnp="dnp" in props, exclude_bom="exclude_from_bom" in props)
    nets = {}
    for n in find_all(find(d, "nets"), "net"):
        name = find(n, "name")[1]
        for node in find_all(n, "node"):
            nets[(find(node, "ref")[1], find(node, "pin")[1])] = name
    return comps, nets


def load_fp(fpid):
    lib, name = fpid.split(":")
    path = OWN_FP if lib == "HebuIIDXPico" else STOCK_FP / f"{lib}.pretty"
    fp = pcbnew.FootprintLoad(str(path), name)
    if fp is None:
        raise SystemExit(f"풋프린트 없음: {fpid}")
    fp.SetFPID(pcbnew.LIB_ID(lib, name))
    models = fp.Models()                # 기본 라이브러리에 파일이 없는 모델 → 우리 모델 (pcb/gen_3dmodels.py)
    for i in range(len(models)):        # for 문은 SWIG 사본을 돌려준다: 번호로 접근해야 바뀐다
        own = OWN_FP.parent / "HebuIIDXPico.3dshapes" / Path(models[i].m_Filename).name
        if lib != "HebuIIDXPico" and own.exists():
            models[i].m_Filename = "${KIPRJMOD}/../lib/HebuIIDXPico.3dshapes/" + own.name
    return fp


# ------------------------------------------------------------------ 보드 만들기
class Builder:
    def __init__(self, sch):
        self.board = pcbnew.BOARD()
        self.comps, self.pin_nets = netlist(sch)
        self.nets = {}
        for name in sorted(set(self.pin_nets.values())):
            ni = pcbnew.NETINFO_ITEM(self.board, name)
            self.board.Add(ni)
            self.nets[name] = ni
        self.fps = {}
        self.placed = set()
        self.pad_board_zones = []

    def place(self, ref, x, y, rot=0.0, back=False):
        c = self.comps[ref]
        fp = load_fp(c["footprint"])
        fp.SetReference(ref)
        fp.SetValue(c["value"])
        for k, v in c["fields"].items():
            if k not in ("Footprint", "Value", "Reference"):
                fp.SetField(k, v)
        if "Description" not in c["fields"]:
            fp.SetField("Description", "")
        fp.SetPath(pcbnew.KIID_PATH(f"/{c['uuid']}"))
        fp.SetDNP(c["dnp"])
        fp.SetExcludedFromBOM(c["exclude_bom"])
        self.board.Add(fp)
        if back:
            fp.SetLayerAndFlip(pcbnew.B_Cu)
        fp.SetPosition(kxy(x, y))
        fp.SetOrientationDegrees(rot)
        jlc_silk(fp)
        for f in fp.GetFields():            # 실크에는 참조 번호만 (LCSC 등 필드는 숨김)
            if not f.IsReference():
                f.SetVisible(False)
        for pad in fp.Pads():
            net = self.pin_nets.get((ref, pad.GetNumber()))
            if net:
                pad.SetNet(self.nets[net])
        self.fps[ref] = fp
        self.placed.add(ref)
        return fp

    def pad_xy(self, ref, num=None, npth_index=None):
        """패드의 전역 좌표 (검증용)."""
        fp = self.fps[ref]
        pads = [p for p in fp.Pads() if (num is None or p.GetNumber() == num)]
        p = pads[npth_index or 0]
        v = p.GetPosition()
        return round(mm(v.x), 3), round(KY0 - mm(v.y), 3)

    # ---- 외곽·구멍
    def main_outline(self):
        poly = pcbnew.SHAPE_POLY_SET()
        poly.NewOutline()
        for point in main_outline_points():
            poly.Append(point)
        err = pcbnew.FromMM(0.005)
        rnd = pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS
        inner = []
        for x, y, d in main_holes():
            c = kxy(x, y)
            grown = pcbnew.SHAPE_POLY_SET(poly)
            grown.Inflate(pcbnew.FromMM(d / 2), rnd, err)
            if not grown.Contains(c):
                continue                                  # 판 밖
            shrunk = pcbnew.SHAPE_POLY_SET(poly)
            shrunk.Inflate(-pcbnew.FromMM(d / 2), rnd, err)
            if shrunk.Contains(c):
                inner.append((x, y, d))
                continue
            raise SystemExit(f"메인 PCB 외곽이 하우징과 간섭: ({x}, {y}), Ø{d}")
        self._draw_outline(poly, inner)

    def _draw_outline(self, poly, inner):
        if poly.OutlineCount() != 1:
            raise SystemExit(f"외곽이 {poly.OutlineCount()}조각으로 나뉨")
        ol = poly.Outline(0)
        pts = [ol.CPoint(i) for i in range(ol.PointCount())]
        for a, b in zip(pts, pts[1:] + pts[:1]):
            seg = pcbnew.PCB_SHAPE(self.board, pcbnew.SHAPE_T_SEGMENT)
            seg.SetStart(a)
            seg.SetEnd(b)
            seg.SetLayer(pcbnew.Edge_Cuts)
            seg.SetWidth(pcbnew.FromMM(0.1))
            self.board.Add(seg)
        for x, y, d in inner:
            c = pcbnew.PCB_SHAPE(self.board, pcbnew.SHAPE_T_CIRCLE)
            c.SetCenter(kxy(x, y))
            c.SetEnd(kxy(x + d / 2, y))
            c.SetLayer(pcbnew.Edge_Cuts)
            c.SetWidth(pcbnew.FromMM(0.1))
            self.board.Add(c)
        self.outline_poly_set = poly

    def outline(self, x0, y0, x1, y1, holes=(), notch_margin=2.5, r=1.0):
        """사각 외곽 − 하우징 보스 자리. 가장자리에 가까운 원은 바깥까지 터서 홈으로."""
        poly = pcbnew.SHAPE_POLY_SET()
        poly.NewOutline()
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            poly.Append(kxy(x, y))
        inner = []
        cut = pcbnew.SHAPE_POLY_SET()
        for (x, y, d) in holes:
            rr = d / 2
            dist = min(x - rr - x0, x1 - x - rr, y - rr - y0, y1 - y - rr)
            if dist >= notch_margin:
                inner.append((x, y, d))
                continue
            if x + rr < x0 or x - rr > x1 or y + rr < y0 or y - rr > y1:
                continue
            # 원 + 가장 가까운 가장자리까지 띠
            c = pcbnew.SHAPE_POLY_SET()
            c.NewOutline()
            for i in range(72):
                a = 2 * math.pi * i / 72
                c.Append(kxy(x + rr * math.cos(a), y + rr * math.sin(a)))
            cut.BooleanAdd(c)
            side = min((x - x0, "L"), (x1 - x, "R"), (y - y0, "B"), (y1 - y, "T"))[1]
            bx = {"L": (x0 - 1, x), "R": (x, x1 + 1), "B": (x - rr, x + rr), "T": (x - rr, x + rr)}[side]
            by = {"L": (y - rr, y + rr), "R": (y - rr, y + rr), "B": (y0 - 1, y), "T": (y, y1 + 1)}[side]
            s = pcbnew.SHAPE_POLY_SET()
            s.NewOutline()
            for px, py in ((bx[0], by[0]), (bx[1], by[0]), (bx[1], by[1]), (bx[0], by[1])):
                s.Append(kxy(px, py))
            cut.BooleanAdd(s)
        poly.BooleanSubtract(cut)
        poly.Fracture()
        poly.Unfracture()
        self._draw_outline(poly, inner)

    def solid_gnd_pads(self):
        """작은 보드: GND 패드를 면에 통째로 연결 (열 스포크가 1개만 남는 곳이 생김)."""
        for fp in self.fps.values():
            for pad in fp.Pads():
                if pad.GetNetname() == "GND":
                    pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)

    def gnd_zones(self, layers=(pcbnew.F_Cu, pcbnew.B_Cu)):
        for layer in layers:
            z = pcbnew.ZONE(self.board)
            z.SetLayer(layer)
            z.SetNet(self.nets["GND"])
            z.SetIsRuleArea(False)
            ol = self.outline_poly_set.Outline(0)
            z.Outline().NewOutline()
            for i in range(ol.PointCount()):
                z.Outline().Append(ol.CPoint(i))
            z.SetLocalClearance(pcbnew.FromMM(0.3))
            z.SetMinThickness(pcbnew.FromMM(0.25))
            z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
            z.SetThermalReliefGap(pcbnew.FromMM(0.3))
            z.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.4))
            z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
            self.board.Add(z)

    def keepout(self, x0, y0, x1, y1, layer, name, tracks=False, footprints=True):
        z = pcbnew.ZONE(self.board)
        z.SetIsRuleArea(True)
        z.SetLayer(layer)
        z.SetZoneName(name)
        z.SetDoNotAllowFootprints(footprints)
        z.SetDoNotAllowTracks(tracks)
        z.SetDoNotAllowVias(tracks)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowZoneFills(False)
        z.Outline().NewOutline()
        for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            z.Outline().Append(kxy(px, py))
        self.board.Add(z)

    def fiducials(self):
        """회로도에 없는 판 전용 부품 (BOM·좌표 파일 제외). 비대칭 세 귀퉁이."""
        for i, (x, y, back) in enumerate(FIDUCIALS):
            fp = load_fp("Fiducial:Fiducial_1mm_Mask2mm")
            fp.SetReference(f"FID{i + 1}")
            fp.SetValue("Fiducial")
            fp.SetBoardOnly(True)
            fp.SetExcludedFromBOM(True)
            fp.SetExcludedFromPosFiles(True)
            self.board.Add(fp)
            if back:
                fp.SetLayerAndFlip(pcbnew.B_Cu)
            fp.SetPosition(kxy(x, y))

    def rect_marker(self, x0, y0, x1, y1, layer):
        r = pcbnew.PCB_SHAPE(self.board, pcbnew.SHAPE_T_RECT)
        r.SetStart(kxy(x0, y1))
        r.SetEnd(kxy(x1, y0))
        r.SetLayer(layer)
        r.SetWidth(pcbnew.FromMM(0.15))
        self.board.Add(r)

    def check_pad_board_zones(self):
        bad = []
        for ref, fp in self.fps.items():
            if not fp.IsFlipped() or ref.startswith("J1") or ref.startswith("J2"):
                continue
            bb = fp.GetCourtyard(pcbnew.B_CrtYd).BBox()
            x0, x1 = mm(bb.GetX()), mm(bb.GetRight())
            y0, y1 = KY0 - mm(bb.GetBottom()), KY0 - mm(bb.GetY())
            for zx0, zy0, zx1, zy1 in self.pad_board_zones:
                if x0 < zx1 and x1 > zx0 and y0 < zy1 and y1 > zy0:
                    bad.append(ref)
        if bad:
            raise SystemExit(f"패드 보드 위에 밑면 부품: {bad}")

    def finish(self, path, title):
        missing = set(self.comps) - self.placed
        if missing:
            raise SystemExit(f"배치 안 된 부품: {sorted(missing)}")
        ds = self.board.GetDesignSettings()
        ds.m_CopperEdgeClearance = pcbnew.FromMM(0.3)
        tb = self.board.GetTitleBlock()
        tb.SetTitle(title)
        tb.SetCompany("HebuIIDXPico (based on iidx_pico by whowechina, CC BY-NC)")
        tb.SetDate("2026-12-17")
        self.board.SetFileName(str(path))
        pcbnew.SaveBoard(str(path), self.board)


# ------------------------------------------------------------------ 메인 PCB
GROUND_PLANES = (pcbnew.In1_Cu,)
# 내층: In1 = GND (윗면 신호선 기준면), In2 = +5V (키 LED·버퍼·포트 부하 스위치 전원을 비아로 바로 받음).
# +5V를 면으로 돌려 외층에는 신호만 남긴다 (키 신호 버스가 전원선을 건너지 않게).
INNER_PLANES = {pcbnew.In1_Cu: "GND", pcbnew.In2_Cu: "+5V"}


def inner_outline(outer):
    """내층은 외곽에서 0.55 mm 물린다. 보스·스위치 구멍은 면 채우기에서 제외된다."""
    inner = pcbnew.SHAPE_POLY_SET(outer)
    inner.Inflate(-pcbnew.FromMM(0.55), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS,
                  pcbnew.FromMM(0.005))
    if inner.OutlineCount() != 1:
        raise ValueError("내층 GND 외곽 분리")
    return inner


def add_ground_planes(board):
    """2층 메인 보드의 외층과 관통 비아를 유지하고 내층 두 장(In1 GND, In2 +5V)을 추가한다."""
    if board.GetCopperLayerCount() != 2:
        raise ValueError("2층 보드에서만 내층 추가 가능")
    front = next(z for z in board.Zones() if z.GetLayer() == pcbnew.F_Cu
                 and not z.GetIsRuleArea() and z.GetNetname() == "GND")
    board.SetCopperLayerCount(4)
    inner = inner_outline(front.Outline())
    for layer, net in INNER_PLANES.items():
        board.SetLayerType(layer, pcbnew.LT_POWER)
        zone = pcbnew.ZONE(board)
        zone.SetLayer(layer)
        zone.SetNet(board.FindNet(net))
        zone.Outline().AddOutline(inner.Outline(0))
        zone.SetLocalClearance(pcbnew.FromMM(0.3))
        zone.SetMinThickness(pcbnew.FromMM(0.25))
        zone.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        zone.SetThermalReliefGap(pcbnew.FromMM(0.3))          # 포고 GND 핀 (패드별 서멀 릴리프)
        zone.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.4))
        zone.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        board.Add(zone)
    mcu.add_island(board)                                     # In2 가운데의 +3V3 섬
    mcu.add_xtal_ground(board)                                # 크리스털 둘레 윗면 GND


# 포트 A 회로 배치 (전역 좌표, 밑면). 포트 B는 이것을 키 유닛 중심 기준 180° 돌린 자리.
# 패드 보드(12×32, 턱 홈) 위는 포고 외 부품 금지 → x 155.5~169.5, y 125.5~159.5
PORT_A = {   # ref: (x, y, rot)
    "U13": (171.8, 142.5, 0),     # ESD SRV05-4: 포고 바로 옆 (패드 보드 금지 구역 x 169.5 + 몸통 반폭). 핀 1·3 = SCL·SDA (포고 줄과 같은 높이)
    "R12": (177.8, 145.4, 0), "R13": (177.8, 139.6, 0),               # I2C 직렬 47Ω
    # 바이패스 커패시터는 전원 핀 옆 1~1.5mm (TI SLVA959 §5.3.1): 커패시터 1번 패드(전원)가 IC 전원 핀을 본다
    "U10": (176.0, 131.0, 90), "C20": (179.25, 132.14, 0), "R14": (176.0, 126.0, 0),  # TT LED 버퍼, 33Ω
    "U12": (175.5, 154.5, 270), "C23": (174.55, 158.3, 90), "R18": (180.5, 152.0, 0),  # 부하 스위치, C23 = OUT 옆
    "C24": (174.55, 150.9, 270),                                                      # 부하 스위치 VIN 입력 1µF
    "R15": (191.0, 150.0, 0), "R16": (191.0, 153.0, 0), "R17": (191.0, 156.0, 0),     # DET
    "C21": (191.0, 159.0, 0), "U11": (196.0, 157.0, 0), "C22": (199.55, 156.05, 0),
    "R10": (191.0, 136.0, 0), "R11": (191.0, 133.0, 0),               # I2C 풀업 4.7k
}


def jlc_silk(fp):
    """JLC 실크 최소: 선 0.15, 글자 높이 1.0 / 획 0.15. 기본 풋프린트의 0.12 선은 0.15로 굵히고,
    1.0보다 작은 글자(Pico 핀 이름 0.6 등)는 인쇄되지 않을 수 있어 Fab 층으로 옮긴다."""
    silk = {pcbnew.F_SilkS: pcbnew.F_Fab, pcbnew.B_SilkS: pcbnew.B_Fab}
    for g in fp.GraphicalItems():
        if g.GetLayer() not in silk:
            continue
        if isinstance(g, pcbnew.PCB_TEXT):
            if g.GetTextHeight() < pcbnew.FromMM(0.99):
                g.SetLayer(silk[g.GetLayer()])
            elif g.GetTextThickness() < pcbnew.FromMM(0.15):
                g.SetTextThickness(pcbnew.FromMM(0.15))
        elif hasattr(g, "GetWidth") and 0 < g.GetWidth() < pcbnew.FromMM(0.15):
            g.SetWidth(pcbnew.FromMM(0.15))


def port_b_ref(ref):
    """포트 A 부품 번호 → 포트 B (gen_schematic.py: R·C +20, U +10)."""
    return ref[0] + str(int(ref[1:]) + {"R": 20, "C": 20, "U": 10}[ref[0]])


def main_board():
    sch = HERE / "main" / "HebuIIDXPico_main.kicad_sch"
    b = Builder(sch)

    # ---- 외곽·하우징 구멍
    b.main_outline()

    # ---- 키: 소켓(밑면) + LED(밑면) + LED 커패시터
    keys = P.MAIN_KEYS + P.AUX_KEYS
    for i, (x, y) in enumerate(keys):
        # 밑면 풋프린트는 KiCad 회전 방향이 반대로 보여 +180 (verify_main이 하우징 구멍과 비교)
        b.place(f"SW{i + 1}", x, y, rot=P.SWITCH_ROT + 180, back=True)
        lx, ly = sw_xy(x, y, 0.0, -5.08)                  # MX LED 창 (스위치 좌표 Y 위 기준 -5.08)
        b.place(f"D{i + 1}", lx, ly, rot=P.SWITCH_ROT, back=True)
        b.place(f"C{5 + i}", lx, ly - 5.4, rot=0, back=True)

    # ---- MCU / USB (윗면), 탭트(밑면)
    px, py = P.PICO_XY
    for ref, (x, y, r) in mcu.PARTS.items():              # RP2040 회로: 칩 글자가 앞에서 똑바로
        b.place(ref, x, KY0 - y, rot=r)
    b.place("J1", P.USB_X, P.DEPTH - P.WALL, rot=180)     # USB-C 입이 뒤쪽 벽으로
    b.place("R1", P.USB_X + 5.0, 271.0, rot=90, back=True)  # CC1
    b.place("R2", P.USB_X - 5.0, 271.0, rot=90, back=True)  # CC2
    b.place("C1", P.USB_X + 10.0, 273.0, rot=90, back=True)
    b.place("C2", P.USB_X + 3.1, 266.8, rot=90, back=True)
    b.place("U3", P.USB_X + 0.4, 267.4, rot=270, back=True)  # USB ESD: D+/D−가 밑면 구간에서 패드를 곧게 지나감
    b.place("C3", 302.0, py - 14.0, rot=90, back=True)       # +3V3: MCU 회로 오른쪽 아래
    tact_ref = {"BOOTSEL": "SW14", "GPIO1": "SW12", "GPIO0": "SW13"}
    for name, x, y in P.TACTS:
        b.place(tact_ref[name], x, y, rot=0, back=True)
    # 키 LED 버퍼: Pico GPIO13 근처
    b.place("U2", 252.0, py + 16.0, rot=0, back=True)       # 핀 17(GPIO13) 위
    b.place("C4", 255.55, py + 15.05, rot=0, back=True)     # 바이패스: 1번 패드가 U2 5번(+5V) 옆 1.6mm (코트야드 맞닿음)
    b.place("R3", 247.0, py + 16.0, rot=90, back=True)

    b.place("R9", 219.2, 71.4, rot=90, back=True)
    b.place("R19", 281.8, 189.4, back=True)
    b.place("R39", 281.8, 192.05, back=True)
    # 긴 LED 선이 In1 GND 기준에서 In2 +5V 기준으로 바뀌는 비아 옆의 바이패스
    b.place("C65", 208.5, KY0 - 213.54, rot=180, back=True)   # KEY_LED_LONG
    b.place("C66", 201.2, KY0 - 127.7, rot=270, back=True)    # TT_LED_A_LINE

    for ref, (x, y, r) in power.PARTS.items():            # USB 입력 eFuse, 포트 기본 꺼짐 다이오드
        b.place(ref, x, KY0 - y, rot=r, back=True)

    # ---- 포트 A / B
    for ref, (x, y, r) in PORT_A.items():
        b.place(ref, x, y, rot=r, back=True)
        bx, by = rot180(x, y)
        b.place(port_b_ref(ref), bx, by, rot=r + 180, back=True)
    for c in range(8):
        for r in range(2):
            n = c * 2 + r + 1
            x, y = P.JOINT_X + (r - 0.5) * P.POGO_PITCH, YC + (c - 3.5) * P.POGO_PITCH
            b.place(f"J{100 + n}", x, y, back=True)
            bx, by = rot180(x, y)
            b.place(f"J{200 + n}", bx, by, back=True)
    for ref, fp in b.fps.items():                  # 스루홀 포고: GND 핀은 서멀 릴리프 (면이 열을 빼앗아 납이 덜 차는 것을 막음)
        if ref[:2] in ("J1", "J2") and len(ref) == 4:
            for pad in fp.Pads():
                pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_THERMAL if pad.GetNetname() == "GND"
                                           else pcbnew.ZONE_CONNECTION_FULL)

    for ref in ("U10", "U20"):                     # 버퍼 GND: 배선 사이에 끼어 스포크가 1개만 남는다 → 통째로
        for pad in b.fps[ref].Pads():
            if pad.GetNumber() == "3":
                pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)

    # ---- 피듀셜 (JLCPCB 양면 Standard PCBA: 면마다 3개, 1mm 구리 + 2mm 마스크, 판 가장자리에서 3.35 이상)
    b.fiducials()

    # ---- ③ PCB 볼트 구멍
    for i, (x, y) in enumerate(KEY_PCB_SCREWS):
        b.place(f"H{i + 1}", x, y)

    # ---- 패드 보드(12×32, 턱 홈) 위: 밑면에는 포고만 (M2 머리·케이블 납땜이 올라옴). 도면에 표시 + 검사
    for jx in (P.JOINT_X, 2 * KEY_XC - P.JOINT_X):
        w, d = P.PAD_BOARD[0] / 2 + 1, P.PAD_BOARD[1] / 2 + 1
        b.rect_marker(jx - w, YC - d, jx + w, YC + d, pcbnew.B_Fab)
        b.pad_board_zones.append((jx - w, YC - d, jx + w, YC + d))
    b.fps["J1"].SetLocalClearance(pcbnew.FromMM(0.15))   # USB-C 풋프린트 자체 패드 간격 0.175
    for pad in b.fps["J1"].Pads():                          # USB-C 쉘: 면에 통째로 (기구 접지, 열 스포크 부족)
        if pad.GetNumber() == "13":
            pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)

    import copper
    done, fail = copper.gnd_fanout(b.board, avoid_fps=("U1", "J1"), skip_refs=mcu.PARTS)
    print(f"GND 팬아웃 비아: {done} (실패 {fail})")
    b.gnd_zones()
    add_ground_planes(b.board)
    verify_main(b)
    b.check_pad_board_zones()
    out = HERE / "main" / "HebuIIDXPico_main.kicad_pcb"
    b.finish(out, "HebuIIDXPico 키 유닛 메인 PCB")
    return out


# ------------------------------------------------------------------ 턴테이블 패드 보드 (12 × 32, 턱 홈)
def tt_pad_board():
    """JST-SH 두 개는 밑면, 입구는 턴테이블 쪽(-X)."""
    b = Builder(HERE / "tt_pad" / "HebuIIDXPico_tt_pad.kicad_sch")
    x, y = P.JOINT_X, YC
    w, d = P.PAD_BOARD[0], P.PAD_BOARD[1]
    b.outline(x - w / 2, y - d / 2, x + w / 2, y + d / 2)
    b.place("J1", x, y)
    for ref, dy in P.PAD_JST_DY.items():
        b.place(ref, x - w / 2 + 3.2, y + dy, rot=90, back=True)
    b.place("H1", x, y - P.PAD_SCREW_DY)
    b.place("H2", x, y + P.PAD_SCREW_DY)
    b.solid_gnd_pads()
    b.gnd_zones()
    out = HERE / "tt_pad" / "HebuIIDXPico_tt_pad.kicad_pcb"
    b.finish(out, "HebuIIDXPico 턴테이블 패드 보드")
    return out


# ------------------------------------------------------------------ 턴테이블 센서 보드 (23 × 23, 받침 기둥 선반)
def tt_sensor_board():
    """윗면: TMAG5273 (중심 = 회전축) + 100nF. 밑면: LDO, 47µF ×2, 1µF ×2, JST-SH 4핀 (앞쪽 가장자리에서 +Y 축 중심 방향으로 열림)."""
    b = Builder(HERE / "tt_sensor" / "HebuIIDXPico_tt_sensor.kicad_sch")
    x, y = 0.0, YC
    h = P.SENSOR_BOARD[0] / 2
    b.outline(x - h, y - h, x + h, y + h)
    b.place("U1", x, y)
    b.place("C1", x + 3.5, y, rot=90)
    b.place("J1", x, y - h + 3.2, back=True)
    b.place("R1", x - 6.78, y - 3.2, rot=90, back=True)    # 100Ω 1206: 47µF 충전 전류 제한
    b.place("U2", x - 6.0, y + 3.0, rot=270, back=True)
    b.place("C4", x - 5.4, y - 0.1, back=True)     # LDO 입력 1µF
    b.place("C5", x - 5.825, y + 6.1, rot=180, back=True)     # LDO 출력 1µF
    b.place("C2", x + 5.0, y + 2.5, back=True)     # 47µF
    b.place("C3", x + 5.0, y + 6.5, back=True)
    b.solid_gnd_pads()
    b.gnd_zones()
    out = HERE / "tt_sensor" / "HebuIIDXPico_tt_sensor.kicad_pcb"
    b.finish(out, "HebuIIDXPico 턴테이블 센서 보드")
    return out


def retrim_main():
    """배선은 그대로 두고 외곽만 main_outline_points()로 바꾼다: 판 외곽선, GND 면 외곽, 판 밖 GND 비아."""
    pcb = HERE / "main" / "HebuIIDXPico_main.kicad_pcb"
    b = Builder.__new__(Builder)
    b.board = pcbnew.LoadBoard(str(pcb))
    drawings = list(b.board.GetDrawings())
    for d in drawings:
        if d.GetLayer() == pcbnew.Edge_Cuts:
            b.board.Delete(d)
    b.main_outline()
    poly = b.outline_poly_set
    inside = pcbnew.SHAPE_POLY_SET(poly)
    inside.Inflate(-pcbnew.FromMM(0.6), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, pcbnew.FromMM(0.005))
    removed, bad = 0, []
    for t in list(b.board.GetTracks()):
        pts = [t.GetPosition()] if t.GetClass() == "PCB_VIA" else [t.GetStart(), t.GetEnd()]
        if all(inside.Contains(q) for q in pts):
            continue
        if t.GetNetname() == "GND" and t.GetClass() == "PCB_VIA":
            b.board.Delete(t)
            removed += 1
        else:
            bad.append((t.GetNetname(), [(round(mm(q.x), 2), round(KY0 - mm(q.y), 2)) for q in pts]))
    if bad:
        raise SystemExit(f"새 외곽 밖 배선: {bad[:10]}")
    inner = inner_outline(poly)
    for z in b.board.Zones():
        if z.GetIsRuleArea() or z.GetNetname() not in ("GND", "+5V"):
            continue
        z.Outline().RemoveAllContours()
        z.Outline().AddOutline((inner if z.GetLayer() in INNER_PLANES else poly).Outline(0))
    pcbnew.ZONE_FILLER(b.board).Fill(b.board.Zones())
    pcbnew.SaveBoard(str(pcb), b.board)
    print(f"외곽 교체, 판 밖 GND 비아 {removed}개 삭제")
    return pcb


def main_holes():
    holes = []
    for x, y in KEY_BASE_SCREWS:      # ② 보스가 지나가는 자리. PCB 조임 자리는 볼트만 지나감 (밑판 기둥 ↔ 케이스 보스 사이에 낌)
        holes.append((x, y, P.M3_HOLE if (x, y) in PCB_CLAMP_SCREWS else P.BASE_BOSS_D + 0.6))
    for x, y in corner_points(P.KEY_XA, P.KEY_XB):
        holes.append((x, y, P.CORNER_BOSS_D + 0.6))
    for jx in (P.JOINT_X, 2 * KEY_XC - P.JOINT_X):
        j = joint(jx)
        holes += [(x, y, 10.6) for x, y in j["thumbs"]]
        holes += [(x, y, P.PIN_BOSS_D + 0.6) for x, y in j["pins"]]
        holes += [(x, y, P.MAGNET_D + 3.6) for x, y in j["magnets"]]
    return holes


def verify_main(b):
    """하우징 모델과 구멍 위치 비교 (스위치 핀·스태빌·포고)."""
    errs = []
    for i, (x, y) in enumerate(P.MAIN_KEYS + P.AUX_KEYS):
        fp = b.fps[f"SW{i + 1}"]
        holes = sorted((round(mm(p.GetPosition().x), 2), round(KY0 - mm(p.GetPosition().y), 2), round(mm(p.GetDrillSize().x), 2))
                       for p in fp.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH)
        want = [(x, y, P.MX_CENTER_POST)]
        want += [(*sw_xy(x, y, dx, dy), P.MX_PEG_HOLE) for dx, dy in P.MX_PEGS]
        want += [(*sw_xy(x, y, dx, dy), P.MX_PIN_HOLE) for dx, dy in P.MX_PINS]
        if i < 7:
            want += [(x + off, y + s * P.STAB_DY, d) for s in (-1, 1) for off, d in (P.STAB_HOLE_A, P.STAB_HOLE_B)]
        want = sorted((round(a, 2), round(c, 2), round(d, 2)) for a, c, d in want)
        if holes != want:
            errs.append(f"SW{i + 1}: {holes} != {want}")
    if errs:
        raise SystemExit("하우징과 구멍 위치가 다름:\n" + "\n".join(errs))
    print("검증: 스위치·스태빌 구멍 = 하우징 모델")


# JLC04161H-7628 (JLC 4층 1.6mm 기본 적층) + 주문 색: 검은 마스크, 흰 실크, ENIG.
# USB 차동 쌍(route_main USB_W/GAP) 계산 근거. 3D 보기·렌더도 이 색을 쓴다.
STACKUP = """		(stackup
			(layer "F.SilkS" (type "Top Silk Screen") (color "White"))
			(layer "F.Paste" (type "Top Solder Paste"))
			(layer "F.Mask" (type "Top Solder Mask") (color "Black") (thickness 0.01))
			(layer "F.Cu" (type "copper") (thickness 0.035))
			(layer "dielectric 1" (type "prepreg") (color "FR4 natural") (thickness 0.2104) (material "7628") (epsilon_r 4.4) (loss_tangent 0.02))
			(layer "In1.Cu" (type "copper") (thickness 0.0152))
			(layer "dielectric 2" (type "core") (color "FR4 natural") (thickness 1.065) (material "FR4") (epsilon_r 4.6) (loss_tangent 0.02))
			(layer "In2.Cu" (type "copper") (thickness 0.0152))
			(layer "dielectric 3" (type "prepreg") (color "FR4 natural") (thickness 0.2104) (material "7628") (epsilon_r 4.4) (loss_tangent 0.02))
			(layer "B.Cu" (type "copper") (thickness 0.035))
			(layer "B.Mask" (type "Bottom Solder Mask") (color "Black") (thickness 0.01))
			(layer "B.Paste" (type "Bottom Solder Paste"))
			(layer "B.SilkS" (type "Bottom Silk Screen") (color "White"))
			(copper_finish "ENIG")
			(dielectric_constraints no)
		)
"""


def write_stackup(pcb_path):
    """보드 파일 setup에 적층을 넣는다 (KiCad 파이썬 바인딩은 적층을 못 다룸). 이미 있으면 바꾼다."""
    text = Path(pcb_path).read_text(encoding="utf-8")
    s = text.find("\t\t(stackup")
    if s >= 0:
        depth, i = 0, s
        while True:
            if text[i] == "(":
                depth += 1
            elif text[i] == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        text = text[:s] + text[i + 2:]
    k = text.index("\t(setup\n") + len("\t(setup\n")
    Path(pcb_path).write_text(text[:k] + STACKUP + text[k:], encoding="utf-8")


def write_project_rules(pro, power_nets):
    """넷 클래스: 전원 0.8mm, GND 0.5mm, 기본 0.25mm.
    최소값은 JLCPCB 일반 FR-4 (1 oz) 능력표 기준에 여유를 둔 값 (2026-11 확인):
      선폭·간격 0.127 (JLC 4층 0.09, 2층 0.10) · 비아 0.3 / 0.6 (추가 요금 없는 0.3 / 0.45 이상) · 비아 고리 0.15
      구멍 ↔ 구리 0.28 (PTH ↔ 선 0.28, 비아 0.20) · 구멍 ↔ 구멍 0.45 (패드 구멍) · 판 가장자리 0.3 (JLC 0.2)
      실크 글자 높이 1.0 · 획 0.15"""
    data = json.loads(pro.read_text(encoding="utf-8")) if pro.exists() else {}
    data.setdefault("meta", {"filename": pro.name, "version": 3})
    data["net_settings"] = {
        "classes": [
            {"name": "Default", "clearance": 0.2, "track_width": 0.2, "via_diameter": 0.6, "via_drill": 0.3,
             "microvia_diameter": 0.3, "microvia_drill": 0.1, "diff_pair_width": 0.2, "diff_pair_gap": 0.25,
             "diff_pair_via_gap": 0.25, "wire_width": 6, "bus_width": 12, "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)",
             "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": 2147483647},
            {"name": "Power", "clearance": 0.25, "track_width": 0.8, "via_diameter": 0.8, "via_drill": 0.4,
             "microvia_diameter": 0.3, "microvia_drill": 0.1, "diff_pair_width": 0.2, "diff_pair_gap": 0.25,
             "diff_pair_via_gap": 0.25, "wire_width": 6, "bus_width": 12, "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)",
             "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": 0},
            {"name": "GND", "clearance": 0.2, "track_width": 0.5, "via_diameter": 0.8, "via_drill": 0.4,
             "microvia_diameter": 0.3, "microvia_drill": 0.1, "diff_pair_width": 0.2, "diff_pair_gap": 0.25,
             "diff_pair_via_gap": 0.25, "wire_width": 6, "bus_width": 12, "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)",
             "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": 1},
        ],
        "meta": {"version": 4},
        "netclass_assignments": None,
        "netclass_patterns": [{"netclass": "Power", "pattern": n} for n in power_nets] +
                             [{"netclass": "GND", "pattern": "GND"}],
    }
    data.setdefault("board", {})["design_settings"] = {
        "rules": {"min_copper_edge_clearance": 0.2, "min_clearance": 0.127, "min_track_width": 0.127,
                  "min_via_diameter": 0.45, "min_via_annular_width": 0.15, "min_through_hole_diameter": 0.3,
                  "min_hole_clearance": 0.28, "min_hole_to_hole": 0.45, "min_silk_clearance": 0.15,
                  "min_text_height": 1.0, "min_text_thickness": 0.15, "solder_mask_to_copper_clearance": 0.0},
        "rule_severities": {"silk_overlap": "warning", "silk_over_copper": "warning", "silk_edge_clearance": "ignore"},
        "defaults": {"copper_line_width": 0.2, "copper_text_size_h": 1.5, "copper_text_size_v": 1.5,
                     "copper_text_thickness": 0.3, "silk_line_width": 0.15, "silk_text_size_h": 1.0,
                     "silk_text_size_v": 1.0, "silk_text_thickness": 0.15, "board_outline_line_width": 0.1,
                     "fab_line_width": 0.1, "fab_text_size_h": 1.0, "fab_text_size_v": 1.0,
                     "fab_text_thickness": 0.15, "other_line_width": 0.1, "courtyard_line_width": 0.05,
                     "pads": {"drill": 0.8, "height": 1.6, "width": 1.6}, "zones": {"min_clearance": 0.3}},
    }
    pro.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    # 판 가장자리 0.3 (역실장 LED만 0.2: KiCad 기본 풋프린트의 패드가 자기 구멍에서 0.25)
    # 내층 0.5: M3 볼트 구멍의 가공 오차로 GND와 +5V 면이 함께 드러나 볼트로 이어지는 것을 막는다.
    # 값에 mm가 없거나 A.Parent.Reference로 고르면 KiCad 10이 오류 없이 규칙을 무시한다 (2026-12-21 확인).
    pro.with_suffix(".kicad_dru").write_text(
        '(version 1)\n'
        '(rule "edge 0.3"\n\t(constraint edge_clearance (min 0.3mm)))\n'
        '(rule "inner plane edge 0.5"\n\t(condition "A.Layer == \'In1.Cu\' || A.Layer == \'In2.Cu\' || B.Layer == \'In1.Cu\' || B.Layer == \'In2.Cu\'")\n\t(constraint edge_clearance (min 0.5mm)))\n'
        '(rule "reverse-mount LED cutout"\n'
        '\t(condition "A.memberOfFootprint(\'D*\') || B.memberOfFootprint(\'D*\')")\n'
        '\t(constraint edge_clearance (min 0.2mm)))\n', encoding="utf-8")


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "main"
    if which == "main":
        out = main_board()
        write_project_rules(out.with_suffix(".kicad_pro"), ["+5V", "/VBUS", "+5V_TT_A", "+5V_TT_B", "/+5V_TT_A", "/+5V_TT_B"])
        write_stackup(out)
    elif which == "main-retrim":
        out = retrim_main()
    elif which == "tt_pad":
        out = tt_pad_board()
        write_project_rules(out.with_suffix(".kicad_pro"), ["/+5V_TT"])
    elif which == "tt_sensor":
        out = tt_sensor_board()
        write_project_rules(out.with_suffix(".kicad_pro"), ["/+5V_TT", "/+5V_S", "+3V3"])
    print(out)
