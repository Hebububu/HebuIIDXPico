"""전원 입력 보호와 포트 기본 꺼짐 회로의 배치·배선. gen_layout.py(배치), route_main.py(배선), 부분 수정에서 같이 쓴다.

좌표는 KiCad 좌표 (mm, y 아래로), 모두 밑면.
- USB VBUS → U6 (TPS259531, 천천히 켜짐·과전압 5.7 V 클램프·약 2 A 제한) → +5V 면. VBUS에 바로 붙는 용량은 C67 1 µF뿐이다.
- DET 필터 C21·C41은 +3V3 기준, D12·D13이 붙어 있는 포트의 DET_F를 바로 내린다: 켤 때 빈 포트는 꺼진 채로 시작한다.
"""
import pcbnew

F, B = pcbnew.F_Cu, pcbnew.B_Cu
KY0 = 300.0

PARTS = {   # ref: (x, y, 회전)
    "U6": (282.2, 33.2, 0),
    "C67": (280.35, 31.2, 0),                               # VBUS 입력 1 µF
    "R41": (279.0, 35.0, 270), "R42": (279.825, 38.0, 0),    # EN/UVLO 100k / 47k
    "C68": (282.2, 36.2, 0),                                  # dVdt 100 nF
    "R43": (285.3, 33.7, 0),                                  # ILM 1k
    "R44": (192.7, 142.5, 0), "R45": (353.3, 172.5, 180),   # 인버터 입력 직렬 10k (0402)
    "D12": (187.5, 142.5, 90), "D13": (358.5, 172.5, 270),
}


def pad(o, ref, num):
    p = o.b.FindFootprintByReference(ref).FindPadByNumber(num).GetPosition()
    return pcbnew.ToMM(p.x), pcbnew.ToMM(p.y)


def _tools(o):
    q = lambda p: (p[0], KY0 - p[1])
    return (lambda net, pts, w=0.2, layer=B: o.track(net, layer, [q(p) for p in pts], w),
            lambda net, *pts: [o.via(net, q(p)) for p in pts])


def usb_input(o):
    """J1 2·11번 → 윗면에서 USB 쌍을 건너 합침 → 비아 3개 → U6 → C1과 +5V 면."""
    t, v = _tools(o)
    t("/VBUS", [(270.55, 25.695), (270.55, 30.0)], 0.4, F)
    t("/VBUS", [(270.55, 30.0), (271.55, 31.0), (278.05, 31.0), (278.35, 31.3), (278.35, 33.0)], 0.8, F)
    t("/VBUS", [(275.45, 25.695), (275.45, 28.9)], 0.4, F)
    v("/VBUS", (275.45, 28.9), (275.45, 30.9))
    t("/VBUS", [(275.45, 28.9), (275.45, 30.9)], 0.6)
    v("/VBUS", (278.35, 31.3), (278.35, 32.15), (278.35, 33.0))
    t("/VBUS", [(278.35, 31.3), (278.35, 33.0)], 0.8)
    in3, in4 = pad(o, "U6", "3"), pad(o, "U6", "4")
    y = (in3[1] + in4[1]) / 2
    t("/VBUS", [(278.35, y), (280.75, y)], 0.8)
    for p in (in3, in4):
        t("/VBUS", [(280.75, p[1]), p], 0.25)
    c = pad(o, "C67", "1")
    t("/VBUS", [c, (c[0], y)], 0.5)
    r = pad(o, "R41", "1")
    t("/VBUS", [r, (r[0], y)], 0.3)
    # 출력
    out = pad(o, "U6", "5")
    c1 = pad(o, "C1", "1")
    t("+5V", [out, (283.5, out[1]), (283.75, out[1] - 0.25)], 0.25)
    t("+5V", [(283.75, out[1] - 0.25), (283.75, 30.12), (283.0, 30.12), c1], 0.8)
    t("+5V", [(283.75, 30.12), (285.4, 30.12)], 0.8)
    t("+5V", [(283.75, 31.2), (285.4, 31.2)], 0.8)
    v("+5V", (283.0, 30.12), (284.6, 30.12), (285.4, 30.12), (284.6, 31.2), (285.4, 31.2))
    # EN, dVdt, ILM
    en, dv, ilm, gnd = (pad(o, "U6", n) for n in "2178")
    t("/VBUS_EN", [en, (280.55, en[1]), (280.25, en[1] + 0.3), (280.25, 34.9), (279.325, 35.825), pad(o, "R41", "2"), pad(o, "R42", "1")])
    t("/VBUS_SS", [dv, (dv[0], pad(o, "C68", "1")[1] - 0.2), pad(o, "C68", "1")])
    t("/VBUS_ILM", [ilm, (pad(o, "R43", "1")[0] - 0.3, ilm[1]), pad(o, "R43", "1")])
    # GND: 열 패드는 아래로 빼서 비아로 (패드 안 비아를 두지 않는다)
    ep = pad(o, "U6", "9")
    t("GND", [ep, (ep[0], 34.75)], 0.6)
    t("GND", [gnd, (gnd[0], 34.6), (283.0, 34.75)], 0.25)
    t("GND", [(ep[0], 34.75), (283.0, 34.75)], 0.6)
    v("GND", (ep[0], 34.75), (283.0, 34.75))
    for ref, num, p in (("C67", "2", (281.125, 30.0)), ("R42", "2", (281.6, 38.0)), ("C68", "2", (284.0, 36.2)), ("R43", "2", (287.2, 33.7))):
        t("GND", [pad(o, ref, num), p], 0.4)
        v("GND", p)


def port_off(o):
    """D12·D13, R44·R45와 C21·C41의 +3V3."""
    t, v = _tools(o)
    for d, c, r in (("D12", "C21", "R17"), ("D13", "C41", "R37")):
        t(f"/DET_{'A' if d == 'D12' else 'B'}_F", [pad(o, d, "2"), pad(o, c, "1")])
        t(f"/DET_{'A' if d == 'D12' else 'B'}", [pad(o, d, "1"), pad(o, r, "1")])
    for r, f, u, side in (("R44", "R17", "U11", 1), ("R45", "R37", "U21", -1)):
        n = "A" if side == 1 else "B"
        a, b, f, u = pad(o, r, "1"), pad(o, r, "2"), pad(o, f, "2"), pad(o, u, "2")
        t(f"/DET_{n}_F", [f, (f[0], a[1] + side * abs(a[0] - f[0])), a])
        y = u[1] - side * 0.12
        t(f"/DET_{n}_IN", [b, (b[0] + side * abs(y - b[1]), y), (u[0] - side * 0.12, y), u])
    c = pad(o, "C21", "2")
    t("+3V3", [c, (192.1, c[1]), (192.6, c[1] + 0.5)])
    v("+3V3", (192.6, c[1] + 0.5))
    t("+3V3", [(192.6, c[1] + 0.5), (192.6, 146.325), (193.83, 147.555)], 0.2, F)
    v("+3V3", (193.83, 147.555))
    c = pad(o, "C41", "2")
    x, y = pad(o, "C42", "1")
    t("+3V3", [c, (c[0] - 0.4, 174.4), (x + 0.3, 174.4), (x, 174.1), (x, y)])
    g = pad(o, "U21", "3")                       # 포트 B 인버터 GND: C41의 +3V3 배선이 둘레 GND를 끊으므로 바로 비아로
    t("GND", [g, (g[0] + 0.45, g[1] + 0.45), (g[0] + 1.06, g[1] + 0.45)], 0.25)
    v("GND", (g[0] + 1.06, g[1] + 0.45))


def clear_ground(board):
    """새 부품의 패드와 겹치는 GND 비아·선을 지우고, U6 자체 패드 간격(0.2)을 허용한다."""
    board.FindFootprintByReference("U6").SetLocalClearance(pcbnew.FromMM(0.2))
    n = 0
    pads = [p for ref in PARTS for p in board.FindFootprintByReference(ref).Pads()]
    for t in list(board.GetTracks()):
        via = t.GetClass() == "PCB_VIA"
        if t.GetNetname() == "GND" and (via or t.GetLayer() == B) and any(
                (via or p.GetNetname() != "GND") and p.GetEffectiveShape(B).Collide(t.GetEffectiveShape(B), pcbnew.FromMM(0.25)) for p in pads):
            board.Delete(t)
            n += 1
    return n
