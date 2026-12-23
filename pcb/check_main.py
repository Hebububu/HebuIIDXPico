"""메인 PCB 검사 (KiCad 동봉 Python): 옛 보드와 바뀌면 안 되는 위치 비교 + RP2040 핀 대조 + 배선 요약.

사용: python.exe pcb/check_main.py <기준 .kicad_pcb> [핀 대조표 .md]
배선은 pcbnew API로 읽는다: (locked yes) 배선도 모두 포함된다.
"""
import collections
import math
import sys
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).parent))
import mcu  # noqa: E402
import power  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
F, B = pcbnew.F_Cu, pcbnew.B_Cu
mm = pcbnew.ToMM
new = pcbnew.LoadBoard(str(Path(__file__).parent / "main_v2" / "HebuIIDXPico_main_v2.kicad_pcb"))
old = pcbnew.LoadBoard(sys.argv[1])
fails = []


def ok(cond, text):
    print(("  통과  " if cond else "✗ 실패  ") + text)
    if not cond:
        fails.append(text)


def key(fp):
    p = fp.GetPosition()
    return round(mm(p.x), 4), round(mm(p.y), 4), round(fp.GetOrientationDegrees(), 2) % 360, fp.IsFlipped()


print("1. 위치 (기준 보드와 비교)")
A = {f.GetReference(): f for f in old.GetFootprints()}
N = {f.GetReference(): f for f in new.GetFootprints()}
gone = sorted(set(A) - set(N))
added = sorted(set(N) - set(A))
ok(not gone, f"빠진 부품 {gone or '없음'}")
series = {"R9": ("KEY_LED_D7", "KEY_LED_LONG"), "R19": ("TT_LED_A_IN", "TT_LED_A_LINE"),
          "R39": ("TT_LED_B_IN", "TT_LED_B_LINE")}
ok(set(added) == (set(mcu.PARTS) - {"U1"}) | set(series) | {"C65", "C66"} | set(power.PARTS), f"RP2040 회로, LED 직렬 저항, 기준면 전환 커패시터, 전원 입력 보호 추가 ({len(added)}개)")
want = {"J1": {"2": "VBUS", "11": "VBUS"}, "C1": {"1": "+5V"}, "C67": {"1": "VBUS", "2": "GND"},
        "U6": {"1": "VBUS_SS", "2": "VBUS_EN", "3": "VBUS", "4": "VBUS", "5": "+5V", "7": "VBUS_ILM", "8": "GND", "9": "GND"},
        "R41": {"1": "VBUS", "2": "VBUS_EN"}, "R42": {"1": "VBUS_EN", "2": "GND"}, "R43": {"1": "VBUS_ILM", "2": "GND"},
        "C68": {"1": "VBUS_SS", "2": "GND"}, "C21": {"1": "DET_A_F", "2": "+3V3"}, "C41": {"1": "DET_B_F", "2": "+3V3"},
        "D12": {"1": "DET_A", "2": "DET_A_F"}, "D13": {"1": "DET_B", "2": "DET_B_F"},
        "R44": {"1": "DET_A_F", "2": "DET_A_IN"}, "R45": {"1": "DET_B_F", "2": "DET_B_IN"}, "U11": {"2": "DET_A_IN"}, "U21": {"2": "DET_B_IN"}}
bad = [(r, n, w) for r, d in want.items() for n, w in d.items()
       if any(p.GetNetname().lstrip("/") != w for p in N[r].Pads() if p.GetNumber() == n) or not N[r].FindPadByNumber(n)]
ok(not bad, f"USB eFuse·포트 기본 꺼짐 회로의 핀과 넷 {bad or ''}")
on_vbus = sorted(f"{r}.{p.GetNumber()}" for r, f in N.items() for p in f.Pads() if p.GetNetname() == "/VBUS")
ok(on_vbus == ["C67.1", "J1.11", "J1.2", "R41.1", "U6.3", "U6.4"], f"VBUS에 직접 붙은 부품 {on_vbus}")
for ref, pair in series.items():
    ok(ref in N and N[ref].GetValue() == "33" and N[ref].IsFlipped() and
       tuple(N[ref].FindPadByNumber(i).GetNetname().lstrip("/") for i in ("1", "2")) == pair,
       f"{ref} 33 Ω 밑면 {pair}")
moved = [r for r in A if r in N and r != "U1" and key(A[r])[:2] + key(A[r])[3:] != key(N[r])[:2] + key(N[r])[3:]]
usb_positions = {"U3": (273.4, 32.6), "C2": (276.1, 33.2)}
ok(set(moved) == set(usb_positions) and all(key(N[r])[:2] == xy and N[r].IsFlipped()
   for r, xy in usb_positions.items()), f"U1 외 위치 변경은 USB 보호소자와 커패시터만 허용 {moved}")
turned = [r for r in A if r in N and r != "U1" and not r.startswith(("J1", "J2")) and key(A[r])[2] != key(N[r])[2]]
ok(not turned, f"회전 같음 {turned or ''}")
pogo = [r for r in N if len(r) == 4 and r[:2] in ("J1", "J2")]
ok(len(pogo) == 32 and all(next(iter(A[r].Pads())).GetPosition() == next(iter(N[r].Pads())).GetPosition()
                           and next(iter(A[r].Pads())).GetNetname() == next(iter(N[r].Pads())).GetNetname() for r in pogo),
   "포고 32개 중심과 넷 같음")


def edges(b):
    out = collections.Counter()
    for d in b.GetDrawings():
        if d.GetLayer() == pcbnew.Edge_Cuts:
            out[(d.GetShape(), *sorted([(d.GetStart().x, d.GetStart().y), (d.GetEnd().x, d.GetEnd().y)]))] += 1
    return out


ok(edges(old) == edges(new), f"기판 외곽·구멍 같음 ({sum(edges(new).values())}개 도형)")


def holes(b):
    return collections.Counter((p.GetPosition().x, p.GetPosition().y, p.GetDrillSize().x) for f in b.GetFootprints()
                               for p in f.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH)


ok(holes(old) == holes(new), f"스위치·스태빌·나사 구멍 같음 ({sum(holes(new).values())}개)")


def art(b, layer):
    ps = pcbnew.SHAPE_POLY_SET()
    for d in b.GetDrawings():
        if d.GetLayer() == layer and d.GetShape() == pcbnew.SHAPE_T_POLY:
            ps.BooleanAdd(pcbnew.SHAPE_POLY_SET(d.GetPolyShape()))
    return ps


for name, layer in (("앞면", pcbnew.F_Mask), ("뒷면", pcbnew.B_Mask)):
    a, n = art(old, layer), art(new, layer)
    sa, sn = a.Area() / 1e12, n.Area() / 1e12
    both = pcbnew.SHAPE_POLY_SET(a)
    both.BooleanIntersection(n)
    print(f"        {name} 금 아트: 전 {sa:.0f} mm², 후 {sn:.0f} mm², 겹치는 부분 {both.Area() / 1e12 / sa * 100:.1f}%"
          " (나머지는 홈 무늬가 비켜 가는 배선·비아 자리)")

print("2. RP2040 핀 (RP2040 데이터시트 §5.5.2 Table 636~642)")
PINS = {1: "IOVDD", 10: "IOVDD", 22: "IOVDD", 33: "IOVDD", 42: "IOVDD", 49: "IOVDD", 23: "DVDD", 50: "DVDD", 44: "VREG_VIN",
        45: "VREG_VOUT", 48: "USB_VDD", 43: "ADC_AVDD", 57: "GND", 19: "TESTEN", 20: "XIN", 21: "XOUT", 24: "SWCLK", 25: "SWD",
        26: "RUN", 46: "USB_DM", 47: "USB_DP", 51: "QSPI_SD3", 52: "QSPI_SCLK", 53: "QSPI_SD0", 54: "QSPI_SD2", 55: "QSPI_SD1", 56: "QSPI_SS"}
GPIO = [2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 15, 16, 17, 18, 27, 28, 29, 30, 31, 32, 34, 35, 36, 37, 38, 39, 40, 41]
PINS |= {p: f"GPIO{g}" for g, p in enumerate(GPIO)}
# 문서(HARDWARES.md §6)의 GPIO 배치
WANT = dict(zip([f"GPIO{g}" for g in (0, 1, 8, 7, 6, 5, 4, 3, 2, 12, 11, 10, 9, 13, 14, 15, 16, 17, 22, 26, 27, 28)],
                "BTN_T2 BTN_T1 KEY1 KEY2 KEY3 KEY4 KEY5 KEY6 KEY7 AUX1 AUX2 AUX3 AUX4 KEY_LED_IN DET_A_SENSE DET_B_SENSE "
                "SDA_A SCL_A TT_LED_A_IN SDA_B SCL_B TT_LED_B_IN".split()))
WANT |= {"IOVDD": "+3V3", "DVDD": "+1V1", "VREG_VIN": "+3V3", "VREG_VOUT": "+1V1", "USB_VDD": "+3V3", "ADC_AVDD": "+3V3", "GND": "GND",
         "TESTEN": "GND", "XIN": "XIN", "XOUT": "XOUT", "SWCLK": "SWCLK", "SWD": "SWDIO", "RUN": "RUN", "USB_DM": "MCU_DN",
         "USB_DP": "MCU_DP", **{f"QSPI_{s}": f"QSPI_{s}" for s in ("SD0", "SD1", "SD2", "SD3", "SCLK", "SS")}}
nets = {}
for p in N["U1"].Pads():
    if p.GetNumber():
        nets[int(p.GetNumber())] = p.GetNetname().lstrip("/")
rows, bad = [], []
for n in range(1, 58):
    got = nets.get(n, "(없음)")
    want = WANT.get(PINS[n])
    good = got == want if want else got.startswith("unconnected-")
    rows.append((n, PINS[n], want or "비움", got if want else "비움" if good else got, good))
    if not good:
        bad.append(rows[-1])
ok(len(nets) == 57 and not bad, f"56핀 + 바닥 패드 모두 원문·GPIO 배치와 일치 {bad or ''}")
old_gp = {f"GPIO{g}": A["U1"].FindPadByNumber(q).GetNetname().lstrip("/") for g, q in
          zip(range(23), "1 2 4 5 6 7 9 10 11 12 14 15 16 17 19 20 21 22 24 25 26 27 29".split())} if A["U1"].FindPadByNumber("40") else {}
old_gp |= {f"GPIO{g}": A["U1"].FindPadByNumber(q).GetNetname().lstrip("/") for g, q in ((26, "31"), (27, "32"), (28, "34"))} if old_gp else {}
if old_gp:
    diff = {g: v for g, v in old_gp.items() if WANT.get(g, "unconnected") not in v}
    ok(not diff, f"GPIO 번호가 Pico 보드와 같음 ({len(old_gp)}개) {diff or ''}")
if len(sys.argv) > 2:
    text = ["# RP2040 핀 대조표", "", "`pcb/check_main.py`가 보드에서 읽어 만든 표다. 핀 이름은 RP2040 데이터시트 §5.5.2 (Table 636~642), "
            "넷은 HARDWARES.md §6의 GPIO 배치와 Raspberry Pi 'Hardware design with RP2040' 최소 설계를 기준으로 했다.", "",
            "| 핀 | 데이터시트 이름 | 있어야 할 넷 | 보드의 넷 | 결과 |", "|---:|---|---|---|---|"]
    text += [f"| {a} | {b} | {c} | {d} | {'일치' if e else '**다름**'} |" for a, b, c, d, e in rows]
    Path(sys.argv[2]).write_text("\n".join(text) + "\n", encoding="utf-8")

print("3. 배선")
tr = collections.defaultdict(list)
for t in new.GetTracks():
    tr[t.GetNetname()].append(t)
print(f"        선분 {sum(t.GetClass() != 'PCB_VIA' for v in tr.values() for t in v)}, 비아 {sum(t.GetClass() == 'PCB_VIA' for v in tr.values() for t in v)}, "
      f"잠금 {sum(t.IsLocked() for v in tr.values() for t in v)}")


def length(net, layer=None):
    return sum(mm(t.GetLength()) for t in tr[net] if t.GetClass() != "PCB_VIA" and (layer is None or t.GetLayer() == layer))


wide = {n: sorted({round(mm(t.GetWidth()), 2) for t in tr[n] if t.GetClass() != "PCB_VIA" and mm(t.GetLength()) > 3}) for n in ("/USB_DP", "/USB_DN")}
fp_, fn_ = ([t for t in tr[n] if t.GetClass() != "PCB_VIA" and t.GetLayer() == F and round(mm(t.GetWidth()), 2) == 0.3] for n in ("/USB_DP", "/USB_DN"))
gap = min(t.GetEffectiveShape(F).GetClearance(u.GetEffectiveShape(F)) for t in fp_ for u in fn_)
print(f"        USB D+ {length('/USB_DP'):.2f} (+칩 쪽 {length('/MCU_DP'):.2f}), D− {length('/USB_DN'):.2f} (+{length('/MCU_DN'):.2f}) mm, "
      f"긴 구간 폭 {wide}, 최소 간격 {mm(gap):.3f}")
ok(abs(mm(gap) - 0.2) < 0.002, "USB 쌍 간격 0.20 (폭 0.30과 함께 약 90Ω)")
for net in ("/USB_DP", "/USB_DN"):
    ys = sorted(round(mm(t.GetPosition().y), 4) for t in tr[net] if t.GetClass() == "PCB_VIA")
    ok(ys == [27.85, 36.1875] and length(net, B) < 9, f"{net} 동시 층 전환, 밑면 {length(net, B):.3f} mm")
for src, line in series.values():
    ok(0 < length("/" + src) < 5 and length("/" + line) > 100, f"{src} 구동단부터 저항까지 {length('/' + src):.3f} mm")
for n in ("/QSPI_SCLK", "/QSPI_SD0", "/QSPI_SD1", "/QSPI_SD2", "/QSPI_SD3", "/QSPI_SS", "/XIN", "/XOUT", "/XTAL_R"):
    ok(all(t.GetClass() != "PCB_VIA" and t.GetLayer() == F for t in tr[n]), f"{n} 한 층, 비아 0, {length(n):.1f} mm")
box = [pcbnew.FromMM(v) for v in mcu.AREA]
off = [r for r in mcu.PARTS if any(not (box[0] <= q.x <= box[2] and box[1] <= q.y <= box[3]) for p in N[r].Pads()
                                   for q in (p.GetBoundingBox().GetOrigin(), p.GetBoundingBox().GetEnd()))]
ok(not off, f"RP2040 회로 부품이 51 × 21 영역 안 {off or ''}")
vip = [t for t in tr["GND"] if t.GetClass() == "PCB_VIA" and N["U1"].FindPadByNumber("57").HitTest(t.GetPosition())]
paste = [p for p in N["U1"].Pads() if not p.GetNumber() and p.IsOnLayer(pcbnew.F_Paste)]
wet = [v for v in vip for p in paste if p.GetEffectiveShape(pcbnew.F_Paste).Collide(pcbnew.SHAPE_CIRCLE(v.GetPosition(), v.GetDrillValue() // 2), 0)]
ok(len(vip) == 5 and len(paste) == 4 and not wet, "바닥 패드 GND 비아 5개, 구멍이 페이스트 창 4개와 겹치지 않음")
# 크리스털 쉴드: 몸체·부하 커패시터 밑 네 층에 GND만, 울타리 비아가 모두 있음
can = N["Y1"].GetCourtyard(F).BBox()
ok(length("/XIN") < 6.5 and mm(N["U1"].FindPadByNumber("22").GetPosition().y - N["C59"].FindPadByNumber("1").GetPosition().y) > -3.5,
   f"XIN {length('/XIN'):.1f} mm, C59가 22번 핀 옆")
intr = {(t.GetNetname(), new.GetLayerName(t.GetLayer())) for n, v in tr.items() if n not in ("GND", "/XIN", "/XTAL_R") for t in v
        if any(t.IsOnLayer(L) and t.GetEffectiveShape(L).Collide(pcbnew.SHAPE_RECT(can.GetPosition(), can.GetWidth(), can.GetHeight()), 0) for L in (F, B))}
ok(not intr, f"크리스털 밑에 다른 신호 없음 {intr or ''}")
c = N["Y1"].GetPosition()
for L in (pcbnew.In1_Cu, pcbnew.In2_Cu, B):
    ok(any(z.IsOnLayer(L) and z.GetNetname() == "GND" and z.GetFilledPolysList(L).Contains(c) for z in new.Zones()),
       f"크리스털 밑 {new.GetLayerName(L)} = GND")
have = {(round(mm(t.GetPosition().x), 2), round(mm(t.GetPosition().y), 2)) for t in tr["GND"] if t.GetClass() == "PCB_VIA"}
ok(all((round(x, 2), round(y, 2)) in have for x, y in mcu.XTAL_FENCE + mcu.XTAL_INNER), f"크리스털 링 GND 비아 {len(mcu.XTAL_FENCE)}개 + 안쪽 {len(mcu.XTAL_INNER)}개")
gap = max(math.dist(a, b) for a, b in zip(mcu.XTAL_FENCE, mcu.XTAL_FENCE[1:]))
ok(gap < 0.9, f"링 비아 간격 최대 {gap:.2f} mm (칩 쪽 입구만 빼고 이어짐)")
hole = pcbnew.SHAPE_POLY_SET()                       # 링 안쪽: 윗면 면 채우기가 없어야 한다
hole.NewOutline()
for x, y in ((267.95, 116.15), (273.2, 116.15), (273.2, 120.2), (267.95, 120.2)):
    hole.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
inside = pcbnew.SHAPE_POLY_SET()
for z in new.Zones():
    if not z.GetIsRuleArea() and z.IsOnLayer(F):
        q = pcbnew.SHAPE_POLY_SET(z.GetFilledPolysList(F))
        q.BooleanIntersection(hole)
        inside.BooleanAdd(q)
ok(inside.Area() == 0, "링 안쪽 윗면에 GND 면 없음")
# 크리스털 GND 섬: 목(칩 밑)을 자르면 섬과 바깥이 층마다 떨어져 있어야 한다. 틈을 건너는 배선은 XIN·XOUT과 가드 선뿐
isl, out_pt = pcbnew.VECTOR2I(*(pcbnew.FromMM(v) for v in (270.58, 118.22))), pcbnew.VECTOR2I(*(pcbnew.FromMM(v) for v in (274.9, 118.7)))
neck = pcbnew.SHAPE_POLY_SET()
neck.NewOutline()
for x, y in ((271.4, 112.5), (273.4, 112.5), (273.4, 113.3), (271.4, 113.3)):
    neck.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
for L in (F, pcbnew.In1_Cu, pcbnew.In2_Cu, B):
    ps = pcbnew.SHAPE_POLY_SET()
    for z in new.Zones():
        if not z.GetIsRuleArea() and z.GetNetname() == "GND" and z.IsOnLayer(L):
            ps.BooleanAdd(z.GetFilledPolysList(L))
    for t in tr["GND"]:
        if t.IsOnLayer(L):
            t.TransformShapeToPolygon(ps, L, 0, 1000, pcbnew.ERROR_INSIDE)
    ps.Simplify()
    if L == pcbnew.In1_Cu:
        ok(any(ps.Contains(isl, k) and ps.Contains(out_pt, k) for k in range(ps.OutlineCount())), "In1: 섬과 바깥이 목으로 이어짐")
    ps.BooleanSubtract(neck)
    at = pcbnew.VECTOR2I(*(pcbnew.FromMM(v) for v in mcu.XTAL_FENCE[-1])) if L == F else isl      # 윗면은 링만 있다
    k = [k for k in range(ps.OutlineCount()) if ps.Contains(at, k)]
    ok(len(k) == 1 and all(ps.Contains(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)), k[0]) for x, y in mcu.XTAL_FENCE)
       and not any(ps.Contains(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)), k[0]) for x, y in mcu.XTAL_OUTSIDE),
       f"{new.GetLayerName(L)}: 목 밖에서는 크리스털 GND 섬과 바깥 GND가 떨어짐")
moat = pcbnew.SHAPE_POLY_SET()
moat.NewOutline()
for x, y in mcu.XTAL_MOAT:
    moat.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
cross = {t.GetNetname() for v in tr.values() for t in v if t.GetClass() != "PCB_VIA" and t.GetLayer() == F and moat.Collide(t.GetEffectiveShape(F), 0)}
ok(not cross, f"윗면 배선이 틈을 건너지 않음 {cross or ''}")
z = [z for z in new.Zones() if z.GetLayer() == pcbnew.In1_Cu and not z.GetIsRuleArea() and z.GetNetname() == "GND"]
ok(len(z) == 1 and z[0].GetFilledPolysList(pcbnew.In1_Cu).OutlineCount() == 1, "In1 GND 면이 한 조각")
relief = [r for r in pogo if N[r].FindPadByNumber("1").GetNetname() == "GND"
          and N[r].FindPadByNumber("1").GetLocalZoneConnection() == pcbnew.ZONE_CONNECTION_THERMAL]
ok(len(relief) == 8, f"포고 GND 핀 서멀 릴리프 {len(relief)}개")
print(f"\n실패 {len(fails)}건" if fails else "\n모두 통과")
sys.exit(bool(fails))
