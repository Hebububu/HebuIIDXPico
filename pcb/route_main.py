"""메인 PCB 배선 (KiCad 동봉 Python으로 실행). gen_layout.py main 이 만든 무배선 보드에서 시작한다.

1. 묶음 배선을 먼저 정해 둔다 (잠금: Freerouting이 건드리지 않음). RP2040 둘레는 pcb/mcu.py.
   - 보조 키 4개 (밑면): 칩 왼쪽 비아 → 위로 → y 226~227에서 좌우로 → 각 소켓.
   - 메인 키 7개: SW2·4 사이에 4개, SW4·6 사이에 3개. KEY2·6만 윗면을 거친다.
   - 보조키 LED 사슬은 밑면 직결.
   - 포트 A·B (윗면): 칩 앞 차선 → 좌우 → 포트 회로 위 (y 166~168)까지.
2. +5V: In2 면. +5V 패드마다 비아 (잠금).
3. 나머지 (포트 회로 안, LED 사슬, USB, 탭트, 3V3, DET_B, 디커플링): Freerouting.
   +5V는 면으로 이어지므로 DSN 넷 목록에서 빼서 Freerouting이 선을 만들지 않게 한다.
4. GND 팬아웃·스티칭 비아, 내층 면, 면 채우기.

사용: "%LOCALAPPDATA%\\Programs\\KiCad\\10.0\\bin\\python.exe" pcb/route_main.py [freerouting-cli.exe] [패스 수]
"""
import collections
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pcbnew

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import copper  # noqa: E402
import mcu  # noqa: E402
import power  # noqa: E402
from gen_layout import INNER_PLANES, add_ground_planes, rot180  # noqa: E402

PCB = HERE / "main" / "HebuIIDXPico_main.kicad_pcb"
FREEROUTING = Path(os.path.expandvars(r"%LOCALAPPDATA%\freerouting\cli-2.6.0\extracted\freerouting-cli.exe"))
KY0 = 300.0
F, B = pcbnew.F_Cu, pcbnew.B_Cu
SIG_W = 0.2


def V(x, y):
    return pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(KY0 - y))


class Out:
    def __init__(self, board):
        self.b = board
        self.items = []

    def net(self, name):
        n = self.b.FindNet(name)
        if n is None or n.GetNetCode() <= 0:
            raise SystemExit(f"넷 없음: {name}")
        return n

    def track(self, name, layer, pts, w=SIG_W):
        net = self.net(name)
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if abs(x0 - x1) < 1e-6 and abs(y0 - y1) < 1e-6:
                continue
            t = pcbnew.PCB_TRACK(self.b)
            t.SetStart(V(x0, y0))
            t.SetEnd(V(x1, y1))
            t.SetWidth(pcbnew.FromMM(w))
            t.SetLayer(layer)
            t.SetNet(net)
            t.SetLocked(True)
            self.b.Add(t)
            self.items.append(t)

    def via(self, name, p, size=0.6, drill=0.3):
        v = pcbnew.PCB_VIA(self.b)
        v.SetPosition(V(*p))
        v.SetWidth(pcbnew.FromMM(size))
        v.SetDrill(pcbnew.FromMM(drill))
        v.SetNet(self.net(name))
        v.SetLocked(True)
        self.b.Add(v)
        self.items.append(v)


def path(pts, chamfers):
    """꼭짓점 목록 → 꺾이는 곳마다 45° 모따기 (chamfers: 꼭짓점마다 길이, 또는 한 값)."""
    def toward(a, b_, d):
        L = math.hypot(b_[0] - a[0], b_[1] - a[1])
        return (a[0] + (b_[0] - a[0]) * d / L, a[1] + (b_[1] - a[1]) * d / L)
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        c = chamfers[i - 1] if isinstance(chamfers, (list, tuple)) else chamfers
        out += [toward(pts[i], pts[i - 1], c), toward(pts[i], pts[i + 1], c)] if c > 0 else [pts[i]]
    out.append(pts[-1])
    return out


# ------------------------------------------------------------------ 1. 묶음
SOCKET = {"/KEY1": (205.72, 78.79), "/KEY3": (247.22, 78.79), "/KEY5": (288.72, 78.79), "/KEY7": (330.22, 78.79),
          "/KEY2": (226.47, 134.29), "/KEY4": (267.97, 134.29), "/KEY6": (309.47, 134.29),
          "/AUX1": (205.72, 248.49), "/AUX2": (247.22, 248.49), "/AUX3": (288.72, 248.49), "/AUX4": (330.22, 248.49)}


def drop_x(net):
    return SOCKET[net][0] + 0.43                     # 스태빌 구멍 A를 피해 내려가는 축


def main_keys(o):
    """왼쪽 네 선은 SW2·4 사이, 오른쪽 세 선은 SW4·6 사이로 내려간다."""
    for i, tx in enumerate((247.5, 249.5, 251.5, 253.5, 293, 294, 295), 1):
        net = f"/KEY{i}"
        ux, vy = mcu.KEY_VIA[net]
        # 45도 대각선의 수직 간격도 3W 이상 확보
        bend = 183 + (4 - i if i <= 4 else i - 5) * 0.15
        pts = [(ux, KY0 - vy), (ux, bend), (tx, bend - abs(tx - ux))]
        sx, sy = SOCKET[net]
        dx = drop_x(net)
        # 스태빌 구멍을 지나고 소켓 중앙선으로 복귀
        tail = [(dx, sy + 2.43), (sx, sy + 2), (sx, sy)]
        if i in (2, 6):
            # 홀수 키 세로선을 건너는 두 곳만 윗면을 사용한다.
            lane = 147 if i == 2 else 145
            o.track(net, B, pts + [(tx, lane)])
            o.via(net, (tx, lane))
            o.track(net, F, [(tx, lane), (dx, lane)])
            o.via(net, (dx, lane))
            o.track(net, B, [(dx, lane)] + tail)
        else:
            lane = {1: 92, 3: 91, 4: 146, 5: 90, 7: 89}[i]
            o.track(net, B, path(pts + [(tx, lane), (dx, lane), tail[0]], [0, 0, 0.6, 1]) + tail[1:])


AUX_LED = [f"/KEY_LED_D{i}" for i in (8, 9, 10)]


def aux_led(o):
    """보조키의 DOUT → 다음 DIN. 세 구간 모두 밑면, 비아 없음."""
    for i, net in enumerate(AUX_LED):
        x = 216.63 + 41.5 * i
        o.track(net, B, [(x, 239.675), (x + 1, 239.675), (x + 12.675, 251.35),
                         (x + 34.575, 251.35), (x + 40, 245.925), (x + 40, 245.125)])


def aux_keys(o):
    """AUX1·2는 위로 올라가 왼쪽, AUX3·4는 오른쪽. 안쪽 선이 아래 차선. 소켓 패드가 밑면이라 끝 비아가 없다."""
    for net, lane in (("/AUX1", 226.0), ("/AUX2", 227.0), ("/AUX3", 227.0), ("/AUX4", 226.0)):
        px, vy = mcu.AUX_VIA[net]
        sx, sy = SOCKET[net]
        up = sx - 2.12                               # 소켓 핀 구멍(Ø3) 왼쪽으로 올라감
        top = sy + 2.3
        o.track(net, B, path([(px, KY0 - vy), (px, lane), (up, lane), (up, top), (sx, top), (sx, sy)],
                             [1.0, 1.0, 1.0, 0.54]))


# USB D+/D−: 결합 차동 쌍 (TI SPRAAR7 §2.3·3.2, SLLA414 §2.1). JLC04161H-7628 적층 (겉층 ↔ In1 프리프레그
# 0.2104mm, εr 4.4) 겉층 결합 마이크로스트립 폭 0.30 / 간격 0.20 → IPC-2141 근사 Zdiff ≈ 90Ω.
# 윗면(F)으로 27Ω(R4·R5)까지: 바로 아래가 In1 GND 면. J1에서 D−가 패드 줄을 못 빠져나와 한 번 밑면을 지나므로
# 두 선 모두 비아 2개씩 (같은 수). Freerouting에는 넘기지 않는다 (strip_nets, 금지 영역 +0.3 = 다른 선과 0.5).
USB_W, USB_GAP = 0.30, 0.20
USB_NECK = 0.15                                      # J1 0.5mm 피치 패드 사이 (Freerouting이 쓰던 탈출과 같음)


def offset_path(pts, d):
    """꺾은선을 진행 방향 왼쪽으로 d만큼 평행 이동 (꼭짓점은 마이터)."""
    def unit(a, b_):
        L = math.hypot(b_[0] - a[0], b_[1] - a[1])
        return ((b_[0] - a[0]) / L, (b_[1] - a[1]) / L)
    out = []
    for i, p_ in enumerate(pts):
        ns = []
        if i > 0:
            u = unit(pts[i - 1], p_)
            ns.append((-u[1], u[0]))
        if i < len(pts) - 1:
            u = unit(p_, pts[i + 1])
            ns.append((-u[1], u[0]))
        nx, ny = sum(n[0] for n in ns), sum(n[1] for n in ns)
        L = math.hypot(nx, ny)
        k = d / (L / len(ns)) if len(ns) == 2 else d
        out.append((p_[0] + nx / L * k, p_[1] + ny / L * k))
    return out


def track_len(pts):
    return sum(math.hypot(b_[0] - a[0], b_[1] - a[1]) for a, b_ in zip(pts, pts[1:]))


def usb(o):
    j = KY0 - 25.695                                   # J1 신호 패드 줄 (y 274.305)
    dn1, dp1 = (273.65, KY0 - 27.85), (272.75, KY0 - 27.85)
    # J1 탈출: D− 5·7번은 패드 위(가장자리 쪽)에서, D+ 6·8번은 패드 아래에서 잇는다
    dn_f = [[(272.75, j), (272.75, KY0 - 24.82), (272.9, KY0 - 24.67), (273.6, KY0 - 24.67), (273.75, KY0 - 24.82), (273.75, j)],
            [(273.75, j), (273.75, KY0 - 27.75), dn1]]
    dp_f = [[(273.25, j), (273.25, KY0 - 26.72), (272.4, KY0 - 26.72), (272.25, KY0 - 26.57), (272.25, j)],
            [(273.25, KY0 - 26.72), (273.25, KY0 - 27.35), dp1]]
    for net, segs in (("/USB_DN", dn_f), ("/USB_DP", dp_f)):
        for s in segs:
            o.track(net, F, s, w=USB_NECK)
    o.via("/USB_DN", dn1)
    o.via("/USB_DP", dp1)
    # 밑면 구간에 ESD (U3 SRV05-4, gen_layout): 선마다 두 I/O 패드를 곧게 지나간다 (D+ 1·6, D− 3·4).
    # 클램프가 신호 길 위에 있어 가지(스텁)가 없다 (TI SLVA680 §2.2 흐름 통과). GND 핀 2·+5V 핀 5는 두 선 사이로 비아.
    u3 = {q.GetNumber(): q.GetPosition() for q in o.b.FindFootprintByReference("U3").Pads()}
    xy = {k: (pcbnew.ToMM(v.x), KY0 - pcbnew.ToMM(v.y)) for k, v in u3.items()}
    xp, xn = xy["1"][0], xy["3"][0]                   # D+ 서쪽 (272.45), D− 동쪽 (274.35)
    assert abs(xy["6"][0] - xp) < 1e-3 and abs(xy["4"][0] - xn) < 1e-3 and xp < xn, xy
    y_bot = min(xy["4"][1], xy["6"][1])
    dp2, dn2 = (xp, y_bot - 2.45), (xn, y_bot - 2.45)  # 쌍 비아 (윗면으로), +5V 비아에서 0.6 이상
    w_b = USB_W
    dp_b = [dp1, (xp, dp1[1] - abs(dp1[0] - xp)), dp2]
    dn_b = [dn1, (xn, dn1[1] - abs(dn1[0] - xn)), dn2]
    o.track("/USB_DP", B, dp_b, w=w_b)
    o.track("/USB_DN", B, dn_b, w=w_b)
    o.via("/USB_DN", dn2)
    o.via("/USB_DP", dp2)
    xg, yg = xy["2"]
    o.track("GND", B, [(xg, yg), (xg, yg + 1.6)], w=0.4)
    o.via("GND", (xg, yg + 1.6))
    xv, yv = xy["5"]
    o.track("+5V", B, [(xv, yv), (xv, yv - 1.6)], w=0.4)
    o.via("+5V", (xv, yv - 1.6))
    # 윗면 쌍: 가운데 선 → 양쪽 ±(폭+간격)/2. 진행 방향 왼쪽 = D−(동쪽), 오른쪽 = D+(서쪽) = 칩의 핀 순서
    h = (USB_W + USB_GAP) / 2
    cx0 = (xp + xn) / 2
    y0 = dp2[1] - (xn - xp) / 2 + h                   # 쌍 비아에서 45°로 모여 간격 0.5
    # x 280: H5 나사 구멍(273.05, 242.4, Ø3.2)과 AUX3 스위치 구멍(왼쪽 끝 287.2) 사이 가운데
    ex, ey = mcu.q(mcu.USB_END)
    center = [(cx0, y0), (cx0, y0 - 1.5), (280.0, y0 - 1.5 - (280.0 - cx0)),
              (280.0, ey + 0.35 + (280.0 - ex)), (ex, ey + 0.35), (ex, ey)]
    dn_off, dp_off = offset_path(center, h), offset_path(center, -h)
    dn_end = [(274.72, ey - 0.23), (274.72, KY0 - 101.09)]               # R5
    dp_end = [(273.76, ey - 0.23), (273.76, KY0 - 101.09)]               # R4
    # 길이 맞춤 (TI SPRAAR7 §3.3): J1 5·6번부터 양쪽 길이를 계산한다. 대칭 인출 시 보정 없음
    # x 280 직선 구간 위쪽, 어긋남이 생기는 커넥터 쪽에 가깝게
    leg_dn = dn_f[-1][:-1] + dn_b + dn_off + dn_end
    leg_dp = [(273.25, j)] + dp_f[-1][:-1] + dp_b + dp_off + dp_end
    diff = track_len(leg_dn) - track_len(leg_dp)
    a, f, gap = 1.0, 0.6, 1.0
    gain = 2 * a * (math.sqrt(2) - 1)
    n = round(abs(diff) / gain)
    if n:
        a = abs(diff) / (2 * n * (math.sqrt(2) - 1))
        gain = abs(diff) / n
    x = dp_off[2][0] if diff > 0 else dn_off[2][0]
    side = -1 if diff > 0 else 1                      # 바깥쪽으로: D+는 서쪽, D−는 동쪽
    bumps = []
    ytop = dp_off[2][1] - 2.0
    for k in range(n):
        yb = ytop - k * (2 * a + f + gap)
        bumps += [(x, yb), (x + side * a, yb - a), (x + side * a, yb - a - f), (x, yb - 2 * a - f)]
    assert not bumps or bumps[-1][1] > 214.0, "혹이 x 280 직선 구간을 넘음"
    if diff > 0:
        dp_off = dp_off[:3] + bumps + dp_off[3:]
    else:
        dn_off = dn_off[:3] + bumps + dn_off[3:]
    dn = [dn2] + dn_off + dn_end
    dp = [dp2] + dp_off + dp_end
    o.track("/USB_DN", F, dn, w=USB_W)
    o.track("/USB_DP", F, dp, w=USB_W)
    # 복귀 비아 옆 양면 GND 연결. 기준면 사이의 바이패스는 C2가 맡는다.
    for x in (xp - 1.1, xn + 1.1):
        o.via("GND", (x, dp2[1]))
    # CC1은 패드 직후부터 D−와 간격을 벌린다.
    o.track("/CC1", F, [(274.25, j), (274.25, KY0 - 26.55), (274.5, KY0 - 26.8), (274.5, 270.65), (274.95, 270.2), (276.6, 270.2)])
    o.via("/CC1", (276.6, 270.2))
    o.track("/CC1", B, [(276.6, 270.2), (278.0, 270.175)])          # R1 1번 패드
    print(f"USB 쌍: 길이 차 {diff:+.2f}mm → 혹 {n}개 (남는 차 {abs(diff) - n * gain:.2f}mm)")


# TVS를 지난 SCL·SDA: 패드에서 세로로 나와 비아 → 윗면 → 직렬 저항 앞 비아 (y 위로)
TVS_EXIT = {"A": {"SDA": [(170.6625, 144.55), (173.2559, 144.55), (175.5998, 146.8939)],
                  "SCL": [(170.6625, 140.45), (171.9457, 141.7332), (176.1692, 141.7332), (176.432, 141.4704)]},
            "B": {"SDA": [(375.3375, 140.45), (375.3375, 138.7225), (376.2669, 137.7931)],
                  "SCL": [(375.3375, 144.55), (374.5575, 143.77), (370.324, 143.77), (370.025, 143.471)]}}


def tvs_exit(o, port, end_via=True):
    """포고에서 바로 갈라져 나가면 TVS가 7 mm 가지 끝에 남는다 → 패드를 지난 뒤에 층을 바꾼다."""
    for sig, pts in TVS_EXIT[port].items():
        net, up = f"/P_{sig}_{port}", 1.1 if pts[0][1] > 142.5 else -1.1
        o.track(net, B, [(pts[0][0], pts[0][1] - up), pts[0]])
        o.via(net, pts[0])
        o.track(net, F, pts)
        if end_via:
            o.via(net, pts[-1])


def tvs(o):
    """포고 → SRV05-4 패드까지 밑면 직선 (비아·분기 없이 먼저 클램프, TI SLVA680 §2). 포트 B는 180° 복사.
    TVS 핀: 1 SCL · 3 SDA (왼쪽 열, 포고 줄과 같은 높이), 6 LED (아래서) · 4 DET (위에서), 2 GND · 5 +5V."""
    cx, cy = 171.8, 142.5                            # gen_layout PORT_A["U13"]
    lx, rx = cx - 1.1375, cx + 1.1375
    pogo_x = (161.23, 163.77)
    routes = [("SCL", "P_SCL", [(pogo_x[0], 141.23), (169.95, 141.23), (lx, cy - 0.95)]),
              ("SDA", "P_SDA", [(pogo_x[0], 143.77), (169.95, 143.77), (lx, cy + 0.95)]),
              ("LED", "P_LED", path([(pogo_x[0], 136.15), (rx, 136.15), (rx, cy - 0.95)], 1.0)),
              ("DET", "DET", path([(pogo_x[0], 146.31), (rx, 146.31), (rx, cy + 0.95)], 1.0))]
    # TVS를 지난 뒤의 길도 잠근다 (Freerouting이 포고→TVS 선 중간에서 갈라 TVS를 가지로 남기지 않게,
    # 2026-12-18 Codex 재검토): LED = 6번 패드 → 오른쪽 → 아래 R14 2번 패드(밑에서), DET = 4번 패드 → 오른쪽
    # → R15·R16·R17 1번 패드 (x 190.175 세로로 차례로 지남). SCL·SDA는 왼쪽 열: 패드에서 위·아래로 나와 비아 (아래).
    routes += [("LED", "P_LED", path([(rx, cy - 0.95), (174.0, cy - 0.95), (174.0, 124.8), (176.825, 124.8),
                                      (176.825, 126.0)], [0.5, 0.5, 0.5])),
               # DET: PCB 조임 나사 구멍 (183, 142.5, Ø3.4, gen_layout.PCB_CLAMP_SCREWS) 위로 45°로 비켜 감
               ("DET", "DET", path([(rx, cy + 0.95), (180.0, cy + 0.95), (183.47, cy + 0.95 + 3.47),
                                    (190.175, cy + 0.95 + 3.47), (190.175, 156.0)], [0, 0, 0.6]))]
    for port in ("A", "B"):
        f = (lambda q: q) if port == "A" else (lambda q: rot180(*q))
        for _, net, pts in routes:
            o.track(f"/{net}_{port}", B, [f(q) for q in pts])
        tvs_exit(o, port)
        o.track("GND", B, [f((lx, cy)), f((lx - 1.06, cy))], w=0.4)
        o.via("GND", f((lx - 1.06, cy)))
        o.track("+5V", B, [f((rx, cy)), f((rx + 1.16, cy))], w=0.4)
        o.via("+5V", f((rx + 1.16, cy)))


def drop_dangling(board):
    """끝이 아무것에도 닿지 않은 신호 선의 꼬리를 없앤다 (Freerouting이 잠근 묶음의 끝이 아닌 중간에 이어
    남은 부분). 선분 위에 다른 연결점(T자 선 끝·비아·패드)이 있으면 가장 가까운 연결점까지 줄이고,
    없으면 선분을 지운다. 반복."""
    trimmed = 0
    while True:
        items = [t for t in board.GetTracks() if t.GetNetname() not in ("GND", "+5V")]
        pads = collections.defaultdict(list)
        for fp in board.GetFootprints():
            for p in fp.Pads():
                pads[p.GetNetname()].append(p)

        def covered(t, q):                          # 끝점 q가 다른 것과 닿는가 (KiCad 연결 판정처럼 겹침 포함)
            n = t.GetNetname()
            if any(o is not t and o.GetNetname() == n and o.IsOnLayer(t.GetLayer()) and o.HitTest(q) for o in items):
                return True
            return any(p.IsOnLayer(t.GetLayer()) and p.HitTest(q) for p in pads[n])

        changed = False
        for t in items:
            if t.GetClass() == "PCB_VIA":
                continue
            a, b_ = t.GetStart(), t.GetEnd()
            free = [q for q in (a, b_) if not covered(t, q)]
            if not free:
                continue
            q = free[0]
            other = b_ if q == a else a
            # 이 선분 위의 연결점: 같은 넷 다른 선의 끝, 비아 중심, 패드 중심
            n = t.GetNetname()
            pts = []
            for o in items:
                if o is t or o.GetNetname() != n:
                    continue
                if o.GetClass() == "PCB_VIA":
                    pts.append(o.GetPosition())
                elif o.GetLayer() == t.GetLayer():
                    pts += [o.GetStart(), o.GetEnd()]
            pts += [p.GetPosition() for p in pads[n] if p.IsOnLayer(t.GetLayer())]
            on = [c for c in pts if t.HitTest(c) and c != q and len(free) == 1]
            if on:
                c = min(on, key=lambda c: (c.x - q.x) ** 2 + (c.y - q.y) ** 2)
                if q == a:
                    t.SetStart(c)
                else:
                    t.SetEnd(c)
                if t.GetStart() == t.GetEnd():
                    board.Delete(t)
            else:
                board.Delete(t)
            trimmed += 1
            changed = True
            break                                    # 목록이 바뀌었으니 처음부터
        if not changed:
            return trimmed


def assert_no_via_in_pad(board):
    """납땜 패드 안의 비아 (via-in-pad) 금지: 구멍이 패드에 닿으면 멈춘다 (2026-12-18 Codex 지적)."""
    bad = []
    pads = [(fp.GetReference(), p) for fp in board.GetFootprints() for p in fp.Pads()
            if p.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH]
    for v in board.GetTracks():
        if v.GetClass() != "PCB_VIA":
            continue
        c = pcbnew.SHAPE_CIRCLE(v.GetPosition(), v.GetDrillValue() // 2)
        for ref, p in pads:
            if ref == "U1" and p.GetNumber() == "57" and v.GetNetname() == "GND":
                continue                             # RP2040 바닥 패드의 접지 비아만 예외 (pcb/mcu.py)
            if any(p.IsOnLayer(L) and p.GetEffectiveShape(L).Collide(c, 0) for L in (F, B)):
                bad.append(f"{ref}.{p.GetNumber()} ({pcbnew.ToMM(v.GetPosition().x):.2f}, "
                           f"{pcbnew.ToMM(v.GetPosition().y):.2f})")
    if bad:
        raise SystemExit("패드 안 비아: " + ", ".join(bad))


# ------------------------------------------------------------------ 3. Freerouting
KO_PAD = 50   # um: 금지 영역은 신호 간격(0.2)만 받는다. Power 간격(0.25)과의 차이만큼 키운다


def strip_nets(dsn, names, pad=None, circles=(), block=None):
    """DSN 넷 목록·클래스에서 넷을 뺀다 (면·붓기로 이어지는 넷, 미리 그린 넷: Freerouting이 선을 만들지 않게).
    배선(wiring)에 남은 그 넷의 비아·선은 금지 영역으로 남는다. pad: 넷별 금지 영역 여유 (um, 기본 KO_PAD)."""
    text = dsn.read_text(encoding="utf-8")
    names = set(names)
    pad = pad or {}

    def block_end(s, i):
        d = 0
        for j in range(i, len(s)):
            if s[j] == "(":
                d += 1
            elif s[j] == ")":
                d -= 1
                if d == 0:
                    return j + 1
        raise ValueError("괄호 짝 없음")

    out, i = [], 0
    for m in re.finditer(r"\((net|class) ", text):
        if m.start() < i:
            continue
        j = block_end(text, m.start())
        blk = text[m.start():j]
        if m.group(1) == "net":
            name = blk[5:].split(None, 1)[0].strip('"')
            if "(pins" in blk and name in names:
                out.append(text[i:m.start()])
                i = j
            continue
        head, sep, rest = blk.partition("(circuit")
        toks = head[7:].split()                    # 첫 토큰 = 클래스 이름
        kept = [toks[0]] + [x for x in toks[1:] if x.strip('"') not in names]
        out.append(text[i:m.start()])
        out.append("" if len(kept) == 1 else "(class " + " ".join(kept) + "\n      " + sep + rest)
        i = j
    out.append(text[i:])
    text = "".join(out)

    # 그 넷의 배선(팬아웃 비아·짧은 선)은 배선에서 빼고 금지 영역으로 바꾼다.
    # 배선에 남겨 두면 Freerouting이 넷을 되살려 면 없이 이으려다 끝나지 않는다.
    pat = "|".join(re.escape(n) for n in names)
    keep_out = []
    sizes = {m.group(1): int(m.group(2)) for m in re.finditer(r'\(padstack "(Via[^"]*)"\s*\(shape \(circle \S+ (\d+)', text)}
    def via_ko(m):
        r, x, y = sizes[m.group(1)] / 2 + pad.get(m.group(4), KO_PAD), float(m.group(2)), float(m.group(3))
        pts = " ".join(f"{x + r * math.cos(math.radians(22.5 + 45 * k)) / math.cos(math.radians(22.5)):.0f} "
                       f"{y + r * math.sin(math.radians(22.5 + 45 * k)) / math.cos(math.radians(22.5)):.0f}"
                       for k in range(9))
        keep_out.append(f'    (keepout "" (polygon signal 0  {pts}))\n')
        return ""
    def wire_ko(m):
        lay, w = m.group(1), float(m.group(2)) + 2 * pad.get(m.group(4), KO_PAD)
        xy = [float(v) for v in m.group(3).split()]
        for (x1, y1), (x2, y2) in zip(zip(xy[::2], xy[1::2]), zip(xy[2::2], xy[3::2])):
            L = math.hypot(x2 - x1, y2 - y1) or 1.0
            nx, ny = -(y2 - y1) / L * w / 2, (x2 - x1) / L * w / 2
            ex, ey = (x2 - x1) / L * w / 2, (y2 - y1) / L * w / 2
            c = [(x1 - ex + nx, y1 - ey + ny), (x2 + ex + nx, y2 + ey + ny),
                 (x2 + ex - nx, y2 + ey - ny), (x1 - ex - nx, y1 - ey - ny), (x1 - ex + nx, y1 - ey + ny)]
            keep_out.append(f'    (keepout "" (polygon {lay} 0  ' + " ".join(f"{a:.0f} {b:.0f}" for a, b in c) + "))\n")
        return ""
    text = re.sub(r'\s*\(via "(Via[^"]*)"\s+(-?[\d.]+) (-?[\d.]+) \(net "?(' + pat + r')"?\)[^\n]*', via_ko, text)
    text = re.sub(r'\s*\(wire \(path (\S+) ([\d.]+)\s+([-\d. ]+)\)\(net "?(' + pat + r')"?\)[^\n]*', wire_ko, text)
    for x, y, r in circles:
        pts = " ".join(f"{x + r * math.cos(math.pi * k / 8):.0f} {y + r * math.sin(math.pi * k / 8):.0f}" for k in range(17))
        keep_out.append(f'    (keepout "" (polygon signal 0  {pts}))\n')
    if block:
        x0, y0, x1, y1 = (v * 1000 for v in block)
        pts = f"{x0:.0f} {-y0:.0f} {x1:.0f} {-y0:.0f} {x1:.0f} {-y1:.0f} {x0:.0f} {-y1:.0f} {x0:.0f} {-y0:.0f}"
        keep_out.append(f'    (keepout "" (polygon signal 0  {pts}))\n')
    for lay, x0, y0, x1, y1 in ART_BLOCKS:
        a, b_ = (y0 - KY0) * 1000, (y1 - KY0) * 1000
        pts = f"{x0 * 1000:.0f} {a:.0f} {x1 * 1000:.0f} {a:.0f} {x1 * 1000:.0f} {b_:.0f} {x0 * 1000:.0f} {b_:.0f} {x0 * 1000:.0f} {a:.0f}"
        keep_out.append(f'    (keepout "" (polygon {lay} 0  {pts}))\n')
    p = text.index("\n  (placement")
    s = text.rindex(")", 0, p)
    text = text[:s] + "".join(keep_out) + "  " + text[s:]
    # 뺀 넷의 패드는 클래스 없이 기본 규칙을 받는다: 기본 간격을 Power 클래스(0.25)에 맞춘다
    text = re.sub(r"(\(structure.*?\(rule\s*\(width \d+\)\s*\(clearance )200\)", r"\g<1>250)", text, count=1, flags=re.S)
    dsn.write_text(text, encoding="utf-8")
    print(f"DSN: {', '.join(names)} 배선 {len(keep_out)}개를 금지 영역으로")


FR_LOG = Path(os.path.expandvars(r"%LOCALAPPDATA%\freerouting\logs\freerouting.log"))
FR_EXPECT_S = 30       # 예상 시간: 30패스 15~50초 (2026-12 측정, 신호 넷만). 시간 제한 = 예상 × FR_LIMIT_X
FR_LIMIT_X = 4
FR_STALL_S = 60        # 진행 표시(패스·남은 수·INFO 줄)가 이만큼 그대로면 멈춘 것으로 본다
FR_TRIES = 1           # 되풀이해도 같은 자리에서 막힌다 (2026-12-21): 막힌 넷을 보고 배치·묶음을 고친다


def fr_status():
    """Freerouting 로그 끝부분 → 진행도 (마지막 패스, 남은 연결, INFO 줄 수, 자주 실패한 넷)."""
    if not FR_LOG.exists():
        return {"pass": 0, "left": None, "info": 0, "fails": [], "done": False}
    with open(FR_LOG, "rb") as f:
        f.seek(max(0, FR_LOG.stat().st_size - (4 << 20)))
        tail = f.read().decode("utf-8", "replace")
    ps = re.findall(r"Pass #(\d+)\D[^\n]*?\((\d+) items remaining", tail)
    fails = collections.Counter(re.findall(r"Failed to route \S+ on net '([^']*)'", tail))
    return {"pass": int(ps[-1][0]) if ps else 0, "left": int(ps[-1][1]) if ps else None,
            "info": tail.count(" INFO "), "fails": fails.most_common(5),
            "done": "finished with state: COMPLETED" in tail}


def run_freerouting(fr, dsn, ses, passes, stripped):
    """예상 시간 × FR_LIMIT_X 안에 끝나지 않거나 FR_STALL_S 동안 진행이 없으면 끊고,
    진행도·실패 넷을 보고한 뒤 패스를 줄이고 시간을 늘려 다시 돈다 (최대 FR_TRIES번)."""
    limit = max(60, FR_EXPECT_S * FR_LIMIT_X * passes / 30)
    for attempt in range(1, FR_TRIES + 1):
        FR_LOG.unlink(missing_ok=True)             # DEBUG 로그가 수백 MB로 쌓인다
        ses.unlink(missing_ok=True)
        print(f"Freerouting {attempt}/{FR_TRIES}: {passes}패스, 예상 {FR_EXPECT_S * passes / 30:.0f}초, 제한 {limit:.0f}초")
        p = subprocess.Popen([str(fr), "-de", str(dsn), "-do", str(ses), "-mp", str(passes), "-l", "en"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        t0 = last_t = time.time()
        last, why = None, None
        while p.poll() is None:
            time.sleep(5)
            st = fr_status()
            key = (st["pass"], st["left"], st["info"])
            if key != last:
                last, last_t = key, time.time()
            if time.time() - t0 > limit:
                why = "시간 초과"
            elif time.time() - last_t > FR_STALL_S:
                why = f"{FR_STALL_S}초째 진행 없음"
            if why:
                p.kill()
                p.wait()
                break
        st = fr_status()
        if not why and ses.exists():
            print(f"  완료 {time.time() - t0:.0f}초 (패스 {st['pass']}, 남은 연결 {st['left']})")
            return
        print(f"  중단: {why or 'SES 없음'} {time.time() - t0:.0f}초 — 패스 {st['pass']}, "
              f"남은 연결 {st['left']}, 자주 실패한 넷 {st['fails']}")
        bad = [n for n, _ in st["fails"] if n in stripped]
        if bad:                                    # 뺀 넷을 잇고 있다 = DSN 문제: 다시 돌려도 같다
            raise SystemExit(f"면으로 잇는 넷 {bad}을 Freerouting이 배선하고 있음: strip_nets 확인")
        passes, limit = max(5, passes // 2), limit * 2
    raise SystemExit(f"Freerouting {FR_TRIES}번 모두 실패 (로그: {FR_LOG})")


# 금 아트 자리 (하우징 좌표 x0, y0, x1, y1): 로고, 크레딧·# 칸, To. 칸 (윗면), QR (밑면). art_geom.py와 맞춘다
ART_BLOCKS = [("F.Cu", 196.0, 211.5, 269.5, 230.5), ("F.Cu", 282.4, 211.7, 351.3, 222.4), ("F.Cu", 303.7, 198.7, 351.3, 205.0),
              ("B.Cu", 202.8, 176.2, 225.0, 198.5)]


def clip_block(board):
    """사본에서 RP2040 회로(mcu.BLOCK)를 들어낸다: 부품과 안쪽 배선을 지우고, 경계를 지나는 배선은 경계에서 자른다.
    QFN 패드 간격(0.2)이 DSN 기본 간격(0.25)보다 좁아, 남겨 두면 Freerouting이 칩에 닿는 넷을 모두 실패로 본다."""
    x0, y0, x1, y1 = (pcbnew.FromMM(v) for v in mcu.BLOCK)

    def inside(p):
        return x0 < p.x < x1 and y0 < p.y < y1

    for ref in mcu.PARTS:
        if ref not in mcu.LDO_SIDE and inside(board.FindFootprintByReference(ref).GetPosition()):
            board.Delete(board.FindFootprintByReference(ref))
    for t in list(board.GetTracks()):
        if t.GetClass() == "PCB_VIA":
            if inside(t.GetPosition()):
                board.Delete(t)
            continue
        a, b_ = t.GetStart(), t.GetEnd()
        ia, ib = inside(a), inside(b_)
        if ia and ib:
            board.Delete(t)
        elif ia or ib:
            p, o = (a, b_) if ia else (b_, a)          # p를 경계 0.15 밖으로 옮긴다
            m = pcbnew.FromMM(0.15)
            ks = [((lim - p.x) / (o.x - p.x)) for lim in (x0 - m, x1 + m) if o.x != p.x] + \
                 [((lim - p.y) / (o.y - p.y)) for lim in (y0 - m, y1 + m) if o.y != p.y]
            f = min((k for k in ks if k > 0), default=2.0)
            if f >= 1:
                board.Delete(t)
                continue
            q = pcbnew.VECTOR2I(int(p.x + (o.x - p.x) * f), int(p.y + (o.y - p.y) * f))
            (t.SetStart if ia else t.SetEnd)(q)


def freeroute(board, fr, passes):
    """사본에서 배선하고, 새로 생긴 선·비아만 board로 옮긴다 (잠근 묶음은 그대로)."""
    tmp = PCB.with_suffix(".route.kicad_pcb")
    dsn, ses = PCB.with_suffix(".dsn"), PCB.with_suffix(".ses")
    for z in list(board.Zones()):                  # 외층만 넘긴다 (내층 면에 신호선이 생기지 않게)
        if z.GetLayer() in INNER_PLANES:
            board.Delete(z)
    board.SetCopperLayerCount(2)
    pcbnew.SaveBoard(str(tmp), board)
    work = pcbnew.LoadBoard(str(tmp))
    clip_block(work)
    circles = []                                   # M3 금 링 패드: 풋프린트 간격 0.5가 DSN에 실리지 않는다
    for fp in work.GetFootprints():
        if re.fullmatch(r"H\d", fp.GetReference()):
            q = fp.GetPosition()
            r = max(p.GetSize().x for p in fp.Pads()) / 2 + pcbnew.FromMM(0.35)
            circles.append((q.x / 1000, -q.y / 1000, r / 1000 / math.cos(math.pi / 16)))
    if not pcbnew.ExportSpecctraDSN(work, str(dsn)):
        raise SystemExit("DSN 내보내기 실패")
    # +5V = In2 면, GND = 붓기·In1 면·팬아웃 비아, USB = 잠근 차동 쌍 (다른 선과 0.5 이상: 금지 영역 +0.3)
    # 끝까지 손으로 이은 넷도 뺀다 (Freerouting이 끝난 넷을 다시 이으려다 시간 초과)
    hand = ["+5V", "GND", "/VBUS", "/VBUS_EN", "/VBUS_SS", "/VBUS_ILM", "/USB_DP", "/USB_DN", "/CC1"] + mcu.LOCAL_NETS + list(SOCKET) + AUX_LED
    strip_nets(dsn, hand, pad={"/USB_DP": 300, "/USB_DN": 300}, circles=circles, block=mcu.BLOCK)
    run_freerouting(fr, dsn, ses, int(passes), stripped=hand)
    if not pcbnew.ImportSpecctraSES(work, str(ses)):
        raise SystemExit("SES 가져오기 실패")
    old = collections.defaultdict(list)
    for t in board.GetTracks():
        old[t.GetNetname()].append(t)
    added = 0
    for t in work.GetTracks():
        name = t.GetNetname()
        if name in hand:
            continue
        via = t.GetClass() == "PCB_VIA"
        pts = [t.GetPosition()] if via else [t.GetStart(), t.GetEnd()]
        if any((o.GetClass() == "PCB_VIA" if via else o.IsOnLayer(t.GetLayer())) and all(o.HitTest(p) for p in pts)
               for o in old[name]):
            continue                               # 이미 있는 묶음 (자른 조각 포함)
        n = pcbnew.PCB_VIA(board) if via else pcbnew.PCB_TRACK(board)
        if via:
            n.SetPosition(pts[0])
            n.SetWidth(t.GetWidth(F))
            n.SetDrill(t.GetDrillValue())
        else:
            n.SetStart(pts[0])
            n.SetEnd(pts[1])
            n.SetWidth(t.GetWidth())
            n.SetLayer(t.GetLayer())
        n.SetNet(board.FindNet(name))
        board.Add(n)
        added += 1
    print("Freerouting이 더한 선·비아:", added)
    for f in (dsn, ses, tmp, tmp.with_suffix(".kicad_prl"), tmp.with_suffix(".kicad_pro")):
        f.unlink(missing_ok=True)


# ------------------------------------------------------------------ 정리
def drop_colliding(board, news):
    """gen_layout의 GND 팬아웃 중 묶음과 부딪히는 것을 지운다 (나중에 다시 팬아웃)."""
    removed = 0
    for t in list(board.GetTracks()):
        if t.IsLocked() or t.GetNetname() != "GND":
            continue
        layers = (F, B) if t.GetClass() == "PCB_VIA" else (t.GetLayer(),)
        for n in news:
            nl = (F, B) if n.GetClass() == "PCB_VIA" else (n.GetLayer(),)
            if any(L in nl and t.GetEffectiveShape(L).Collide(n.GetEffectiveShape(L), pcbnew.FromMM(0.25))
                   for L in layers):
                board.Delete(t)
                removed += 1
                break
    vias = [t.GetPosition() for t in board.GetTracks() if t.GetClass() == "PCB_VIA" and t.GetNetname() == "GND"]
    for t in list(board.GetTracks()):              # 비아를 잃은 팬아웃 선
        if t.GetClass() != "PCB_VIA" and t.GetNetname() == "GND" and not t.IsLocked() \
                and not any(t.GetEnd() == v or t.GetStart() == v for v in vias):
            board.Delete(t)
            removed += 1
    return removed


def main():
    fr = Path(sys.argv[1]) if len(sys.argv) > 1 else FREEROUTING
    passes = sys.argv[2] if len(sys.argv) > 2 else "40"
    board = pcbnew.LoadBoard(str(PCB))
    if any(t.GetNetname() != "GND" for t in board.GetTracks()):
        raise SystemExit("이미 배선된 보드: gen_layout.py main 으로 무배선 보드부터 만드세요.")
    o = Out(board)
    main_keys(o)
    aux_keys(o)
    aux_led(o)
    mcu.route(o)
    mcu.ports(o)
    power.clear_ground(board)
    power.usb_input(o)                       # J1 VBUS → eFuse → +5V 면 (팬아웃이 J1을 피하므로 따로 둔다)
    power.port_off(o)
    usb(o)
    tvs(o)
    print("묶음:", sum(1 for t in o.items if t.GetClass() != "PCB_VIA"), "선분,",
          sum(1 for t in o.items if t.GetClass() == "PCB_VIA"), "비아")
    print("부딪혀 지운 GND 팬아웃:", drop_colliding(board, o.items))
    before = {t.m_Uuid.AsString() for t in board.GetTracks()}
    done, fail = copper.gnd_fanout(board, "+5V", avoid_fps=("U1", "J1"), skip_connected=True, width=0.5)
    for t in board.GetTracks():                    # GetTracks 순서는 추가 순이 아니다: 새 항목만 골라 잠근다
        if t.m_Uuid.AsString() not in before:
            t.SetLocked(True)
    print(f"+5V 비아: {done} (실패 {fail})")
    freeroute(board, fr, passes)
    print("남는 꼬리 정리 (줄이거나 지움):", drop_dangling(board))
    add_ground_planes(board)
    done, fail = copper.gnd_fanout(board, "GND", avoid_fps=("U1", "J1"), skip_connected=True)
    others = [t for t in board.GetTracks() if t.GetNetname() != "GND"]
    print(f"GND 팬아웃 추가: {done} (실패 {fail}), 다른 넷과 부딪혀 지움 {drop_colliding(board, others)}")
    print("GND 스티칭 비아:", copper.stitch(board, pitch=10.0, avoid_fps=("U1", "J1")))
    print("신호 귀환용 GND 비아:", copper.stitch_returns(board))
    assert_no_via_in_pad(board)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(str(PCB), board)
    print("배선:", sum(1 for t in board.GetTracks() if t.GetClass() == "PCB_TRACK"), "선분,",
          sum(1 for t in board.GetTracks() if t.GetClass() == "PCB_VIA"), "비아")


if __name__ == "__main__":
    main()
