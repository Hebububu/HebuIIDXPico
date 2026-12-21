"""사용자 풋프린트 생성: lib/HebuIIDXPico.pretty

- SW_MX_Hotswap_1U / SW_MX_Hotswap_2U_Stab
    MX 5핀 스위치 구멍(가운데 Ø4, 옆 다리 Ø1.7, 핀 Ø3.0 NPTH) + 핫스왑 소켓 패드(CPG151101S11, C41430893)
    (+ 2U PCB 마운트 스태빌 구멍). **PCB 밑면(B.Cu)에 뒤집어 놓는다**: 라이브러리 형태는 윗면에서 본 모양을
    좌우로 뒤집은 것이고, 밑면에 놓으면 KiCad가 X를 뒤집어 원래 MX 배치가 된다.
    원점 = 스위치 중심. 뒤집어 놓은 뒤(위에서 본) 좌표: 스위치 핀 (2.54, -5.08) · (-3.81, -2.54),
    LED 창 쪽 = +Y (KiCad 아래), 스태빌 축 = X. cad/params.py의 MX_PINS·STAB_HOLE_*와 같다
    (params는 Y가 위로, 여기는 Y가 아래로).
- Pogo_SMD_D2.0: 포고 핀 BWCD-L3.5W2.0H1.0 (C2826547) 패드 Ø2.2. 밑면에 놓는다.
- Pogo_THT_MillMax_0906: 스루홀 포고 (C20770803). 밑면에서 꽂고 윗면에서 납땜한다.
- PogoTarget_2x8_P2.54: 턴테이블 패드 보드의 포고 대상 패드 2×8 (Ø2.0, 페이스트 없음, 경질 금도금 지정).
    핀 번호 = (열-1)*2 + 줄. 열 1~8은 -Y → +Y(전역 앞 → 뒤를 KiCad Y 반전으로), 줄 1~2는 -X → +X.

사용: python pcb/gen_footprints.py
"""
import uuid
from pathlib import Path

from sexpr import Q, dump

OUT = Path(__file__).parent / "lib" / "HebuIIDXPico.pretty"
MODELS = "${KIPRJMOD}/../lib/HebuIIDXPico.3dshapes/"   # pcb/gen_3dmodels.py
VERSION = 20260206

# ---- MX 스위치 (위에서 본 좌표, Y 아래). 출처: KiCad SW_Cherry_MX_1.00u_PCB / 2.00u_PCB (원점을 스위치 중심으로)
MX_PINS = [(2.54, -5.08), (-3.81, -2.54)]       # 핀 1, 2 → 소켓 패드 1, 2
MX_PEGS = [(-5.08, 0.0), (5.08, 0.0)]
MX_CENTER_D, MX_PEG_D, MX_PIN_D = 4.0, 1.7, 3.0
STAB_DX = 11.938                                 # Cherry 0.94" / 2 (cad/params.py STAB_DY와 같음)
STAB_HOLES = [(-7.0, 3.05), (8.24, 4.0)]         # (Y 오프셋, 지름)
LED_XY = (0.0, 5.08)                             # MX LED 창 (역실장 LED를 놓을 자리, 참고선만)
# ---- 핫스왑 소켓 CPG151101S11-16: EasyEDA 풋프린트(C41430893)에서 구멍 → 패드 거리 3.55, 패드 2.5 × 2.55
SOCKET_PAD_DX = 3.55
SOCKET_PAD = (2.5, 2.55)
SOCKET_BODY = (-6.4, 4.9, -7.6, -0.3)            # cad/params.py SOCKET_BOX (Y 반전)


def uid(*k):
    return Q(str(uuid.uuid5(uuid.NAMESPACE_URL, "hebu/fp/" + "/".join(map(str, k)))))


def font(size=1.0, thick=0.15):
    return ["effects", ["font", ["size", size, size], ["thickness", thick]]]


def prop(name, value, x, y, layer, hide=False, key=""):
    p = ["property", Q(name), Q(value), ["at", x, y, 0], ["layer", Q(layer)]]
    if hide:
        p.append(["hide", "yes"])
    p += [["uuid", uid(key, name)], font()]
    return p


def line(a, b, layer, w=0.12, key=""):
    return ["fp_line", ["start", *a], ["end", *b], ["stroke", ["width", w], ["type", "solid"]],
            ["layer", Q(layer)], ["uuid", uid(key, "l", layer, a, b)]]


def rect(a, b, layer, w=0.05, key=""):
    return ["fp_rect", ["start", *a], ["end", *b], ["stroke", ["width", w], ["type", "solid"]],
            ["fill", "no"], ["layer", Q(layer)], ["uuid", uid(key, "r", layer, a, b)]]


def circle(c, r, layer, w=0.1, key=""):
    return ["fp_circle", ["center", *c], ["end", c[0] + r, c[1]], ["stroke", ["width", w], ["type", "solid"]],
            ["fill", "no"], ["layer", Q(layer)], ["uuid", uid(key, "c", layer, c, r)]]


def text(s, xy, layer, size=0.8, key=""):
    return ["fp_text", "user", Q(s), ["at", *xy, 0], ["layer", Q(layer)], ["uuid", uid(key, "t", s, xy)],
            font(size, 0.12)]


def npth(xy, d, key=""):
    return ["pad", Q(""), "np_thru_hole", "circle", ["at", *xy], ["size", d, d], ["drill", d],
            ["layers", Q("*.Cu"), Q("*.Mask")], ["uuid", uid(key, "h", xy)]]


def smd(num, xy, size, shape="rect", paste=True, key=""):
    layers = [Q("F.Cu"), Q("F.Mask")] + ([Q("F.Paste")] if paste else [])
    p = ["pad", Q(num), "smd", shape, ["at", *xy], ["size", *size], ["layers", *layers]]
    if shape == "roundrect":
        p.append(["roundrect_rratio", 0.15])
    p.append(["uuid", uid(key, "p", num, xy)])
    return p


def footprint(name, descr, tags, items, attr="smd", ref_xy=(0, -9), val_xy=(0, 9), model=None):
    fp = ["footprint", Q(name), ["version", VERSION], ["generator", Q("hebu_gen_footprints")],
          ["generator_version", Q("1.0")], ["layer", Q("F.Cu")], ["descr", Q(descr)], ["tags", Q(tags)],
          prop("Reference", "REF**", *ref_xy, "F.SilkS", key=name),
          prop("Value", name, *val_xy, "F.Fab", key=name),
          prop("Datasheet", "", 0, 0, "F.Fab", hide=True, key=name),
          prop("Description", descr, 0, 0, "F.Fab", hide=True, key=name),
          ["attr", attr]] + items
    if model:
        fp.append(["model", Q(model), ["offset", ["xyz", 0, 0, 0]], ["scale", ["xyz", 1, 1, 1]],
                   ["rotate", ["xyz", 0, 0, 0]]])
    fp.append(["embedded_fonts", "no"])
    (OUT / f"{name}.kicad_mod").write_text(dump(fp) + "\n", encoding="utf-8")
    print(name)


def mirror(xy):
    """라이브러리 형태 = 위에서 본 모양의 좌우 반전 (밑면에 놓으면 다시 뒤집힘)."""
    return (round(-xy[0], 4), xy[1])


def mx_hotswap(name, stab):
    k = name
    items = []
    # 스위치 구멍
    items.append(npth((0, 0), MX_CENTER_D, k))
    items += [npth(mirror(p), MX_PEG_D, k) for p in MX_PEGS]
    items += [npth(mirror(p), MX_PIN_D, k) for p in MX_PINS]
    # 소켓 패드: 핀 1은 +X(위에서 본)쪽 바깥, 핀 2는 -X쪽 바깥
    p1 = (MX_PINS[0][0] + SOCKET_PAD_DX, MX_PINS[0][1])
    p2 = (MX_PINS[1][0] - SOCKET_PAD_DX, MX_PINS[1][1])
    items.append(smd("1", mirror(p1), SOCKET_PAD, key=k))
    items.append(smd("2", mirror(p2), SOCKET_PAD, key=k))
    # 스태빌
    if stab:
        for sx in (-STAB_DX, STAB_DX):
            for dy, d in STAB_HOLES:
                items.append(npth((sx, dy), d, k))
    # 소켓 몸체 (Fab, 실크): 위에서 본 x0..x1을 반전
    bx0, bx1, by0, by1 = SOCKET_BODY
    a, b = mirror((bx1, by0)), mirror((bx0, by1))
    items.append(rect(a, b, "F.Fab", 0.1, k))
    # 스위치 외형 14×14 (참고), LED 창 자리
    items.append(rect((-7, -7), (7, 7), "Dwgs.User", 0.1, k))
    items.append(rect((LED_XY[0] - 1.6, LED_XY[1] - 1.4), (LED_XY[0] + 1.6, LED_XY[1] + 1.4), "Dwgs.User", 0.05, k))
    items.append(text("LED", (LED_XY[0], LED_XY[1] + 2.4), "Dwgs.User", 0.6, k))
    # 코트야드: 소켓 패드 + 몸체
    xs = [mirror(p1)[0] + SOCKET_PAD[0] / 2, mirror(p2)[0] - SOCKET_PAD[0] / 2, a[0], b[0]]
    cx0, cx1 = min(xs) - 0.25, max(xs) + 0.25
    items.append(rect((round(cx0, 3), by0 - 0.5), (round(cx1, 3), by1 + 0.5), "F.CrtYd", 0.05, k))
    items.append(text("SW", (0, -2.2), "F.Fab", 0.8, k))
    descr = ("MX 5-pin PCB-mount switch with Kailh-type hotswap socket CPG151101S11 (place on B.Cu)"
             + (", 2U PCB-mount stabilizer holes" if stab else ""))
    footprint(name, descr, "MX hotswap Kailh" + (" stabilizer 2U" if stab else ""), items,
              ref_xy=(0, -9.5), val_xy=(0, 10.5) if stab else (0, 9), model=MODELS + "SW_Hotswap_Kailh_MX_B.step")


def pogo():
    k = "pogo"
    items = [smd("1", (0, 0), (2.2, 2.2), "circle", key=k),
             circle((0, 0), 1.0, "F.Fab", 0.1, k),
             circle((0, 0), 1.2, "F.CrtYd", 0.05, k)]       # 2.54 간격으로 2×8 배열이 되게 (몸체 Ø2.0)
    footprint("Pogo_SMD_D2.0", "SMD spring pogo pin, body D2.0, pad D2.2 (BWCD-L3.5W2.0H1.0, place on B.Cu)",
              "pogo pin spring", items, ref_xy=(0, -2.3), val_xy=(0, 2.3), model=MODELS + "Pogo_SMD_D2.0.step")


def pogo_tht():
    """Mill-Max 0906-0-15-20-76-14-11-0 (제조사 도면): 꼬리 Ø0.432 × 1.753, 플랜지 Ø1.829 × 0.406, 권장 구멍 최소 Ø0.508.
    밑면(B)에 놓는다: 라이브러리 윗면 = 플랜지가 앉는 면 (패드 Ø2.0: 플랜지가 이웃 배선 위에 걸치지 않게 같은 넷이 다 받친다),
    반대 면 = 납땜 면 (패드 Ø1.2). 도금 구멍 Ø0.6."""
    k = "pogo0906"
    pad = ["pad", Q("1"), "thru_hole", "circle", ["at", 0, 0], ["size", 2.0, 2.0], ["drill", 0.6],
           ["layers", Q("*.Cu"), Q("*.Mask")], ["remove_unused_layers", "no"],
           ["padstack", ["mode", "front_inner_back"],
            ["layer", Q("Inner"), ["shape", "circle"], ["size", 1.2, 1.2]],
            ["layer", Q("B.Cu"), ["shape", "circle"], ["size", 1.2, 1.2]]],
           ["uuid", uid(k, "p", "1", (0, 0))]]
    items = [pad, circle((0, 0), 0.915, "F.Fab", 0.1, k), circle((0, 0), 1.2, "F.CrtYd", 0.05, k)]
    footprint("Pogo_THT_MillMax_0906", "Mill-Max 0906-0-15-20-76-14-11-0 spring pin, flange D1.83, tail D0.43, PTH 0.6 (place on B.Cu)",
              "pogo pin spring Mill-Max", items, attr="through_hole", ref_xy=(0, -2.3), val_xy=(0, 2.3),
              model=MODELS + "Pogo_THT_MillMax_0906.step")


def pogo_target():
    k = "target"
    items = []
    for c in range(1, 9):
        for r in (1, 2):
            n = (c - 1) * 2 + r
            xy = (round((r - 1.5) * 2.54, 4), round(-(c - 4.5) * 2.54, 4))
            items.append(smd(str(n), xy, (2.0, 2.0), "circle", paste=False, key=k))
    x0, x1, y0, y1 = -1.27 - 1.25, 1.27 + 1.25, -3.5 * 2.54 - 1.25, 3.5 * 2.54 + 1.25   # 패드 바깥 + 0.25
    items.append(rect((x0, y0), (x1, y1), "F.CrtYd", 0.05, k))
    items.append(rect((x0, y0), (x1, y1), "F.Fab", 0.1, k))
    # 1번 패드 표시 (열 1 = +Y 끝), 열 번호
    items.append(line((x0 - 0.4, 3.5 * 2.54 - 0.8), (x0 - 0.4, 3.5 * 2.54 + 0.8), "F.SilkS", 0.15, k))
    items.append(text("1", (x0 - 1.2, 3.5 * 2.54), "F.SilkS", 0.8, k))
    items.append(text("8", (x0 - 1.2, -3.5 * 2.54), "F.SilkS", 0.8, k))
    footprint("PogoTarget_2x8_P2.54",
              "Pogo target pads 2x8, pitch 2.54, D2.0, no paste (hard gold). Pin = (column-1)*2 + row",
              "pogo target pad", items, ref_xy=(0, -12), val_xy=(0, 12))


def wire_pads(n):
    """케이블 직접 납땜용 SMD 패드 (윗면). 관통 패드는 밑면 납이 홈 바닥에 닿아 보드가 뜨므로 쓰지 않는다."""
    name = f"WirePads_SMD_1x{n:02d}_P2.0"
    k = name
    items = []
    for i in range(n):
        y = round((i - (n - 1) / 2) * 2.0, 3)
        items.append(smd(str(i + 1), (0, y), (2.0, 1.3), "roundrect", paste=True, key=k))
    h = (n - 1) * 1.0 + 0.9
    items.append(rect((-1.25, -h - 0.25), (1.25, h + 0.25), "F.CrtYd", 0.05, k))
    items.append(line((0.0, -h - 0.5), (0.8, -h - 0.5), "F.SilkS", 0.15, k))     # 1번 표시
    footprint(name, f"Solder pads for {n} wires (SMD, top side), pitch 2.0", "wire solder pad", items,
              ref_xy=(0, -h - 1.2), val_xy=(0, h + 1.2))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    mx_hotswap("SW_MX_Hotswap_1U", stab=False)
    mx_hotswap("SW_MX_Hotswap_2U_Stab", stab=True)
    pogo()
    pogo_tht()
    pogo_target()
    wire_pads(4)
    wire_pads(3)
