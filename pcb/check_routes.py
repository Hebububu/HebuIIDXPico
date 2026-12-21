"""KiCad 10 보드 배선의 기하 검사. python pcb/check_routes.py [보드 ...]
DRC와 별도로 패드 종단, 일반 코너, 스위치 묶음의 우회와 층 전환을 검사한다.
꺾인 선을 이어서 잰 누적 근접 길이, 층 전환 옆 GND 비아, 포고 신호의 TVS 통과, 외곽 규칙 표기도 검사한다.
"""
import cmath
import itertools
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

from sexpr import parse


def fields(obj, key):
    return [x for x in obj if isinstance(x, list) and x[0] == key]


def get(obj, key, default=()):
    return next((x[1:] for x in fields(obj, key)), default)


def xy(values):
    return complex(*map(float, values[:2]))


def point(z):
    return complex(round(z.real, 5), round(z.imag, 5))


def parallel_errors(tracks, sensor):
    """5 mm 이상 평행한 선분의 3W 간격과 센서 양면의 근접 평행 구간을 검사한다."""
    pairs = [{"/USB_DP", "/USB_DN"}, {"/MCU_DP", "/MCU_DN"}]
    for (n, layer, a, b, w), (m, other, c, d, u) in itertools.combinations(tracks, 2):
        power_n, power_m = n.startswith(("+", "/+")), m.startswith(("+", "/+"))
        if power_n and power_m:
            continue
        if n == m or {n, m} in pairs or (layer != other and (not sensor or power_n or power_m)):
            continue
        direction = (b - a) / abs(b - a)
        p, q = (c - a) / direction, (d - a) / direction
        if abs(p.imag - q.imag) > 1e-5 or abs(p.imag) >= 3 * max(w, u) - 1e-5:
            continue
        start, end = sorted((p.real, q.real))
        overlap = min(abs(b - a), end) - max(0, start)
        if overlap >= 5 - 1e-5:
            rule = "3W" if layer == other else "opposite layers"
            yield f"{rule} {n} {m} {layer}/{other} pitch {abs(p.imag):.4f} mm, parallel {overlap:.2f} mm"


COUPLED_MAX = 8.0        # 핀 인출부에서 남는 누적 근접 길이의 상한 (mm)
RETURN_MAX = 2.5         # 층 전환 비아에서 가장 가까운 GND 비아 (copper.stitch_returns와 같은 값)


def coupled(tracks):
    """넷 쌍마다 3W 안에서 평행한 길이를 선분을 가리지 않고 모두 더한다. 전원과 차동쌍은 뺀다."""
    skip = [{"/USB_DP", "/USB_DN"}, {"/MCU_DP", "/MCU_DN"}]
    total = defaultdict(float)
    for (n, layer, a, b, w), (m, other, c, d, u) in itertools.combinations(tracks, 2):
        if n == m or layer != other or {n, m} in skip or n.startswith(("+", "/+")) or m.startswith(("+", "/+")):
            continue
        direction = (b - a) / abs(b - a)
        p, q = (c - a) / direction, (d - a) / direction
        if abs(p.imag - q.imag) > 0.02 or abs(p.imag) >= 3 * max(w, u) - 1e-3:
            continue
        start, end = sorted((p.real, q.real))
        total[tuple(sorted((n, m)))] += max(0, min(abs(b - a), end) - max(0, start))
    return {k: v for k, v in total.items() if v >= 5}


def tvs_bypass(pads, tracks, vias):
    """TVS 패드를 끊었을 때도 포고와 직렬 저항이 이어지면 TVS가 가지 끝에 달린 것이다."""
    for port, tvs in (("A", "U13"), ("B", "U23")):
        for net in (f"/P_{s}_{port}" for s in ("SDA", "SCL", "LED")):
            areas = [(ref, layer, c, max(half.real, half.imag)) for (n, layer), v in pads.items() if n == net
                     for c, half, _, ref, _ in v]
            graph = defaultdict(set)
            for n, layer, a, b, _ in tracks:
                if n != net:
                    continue
                ends = []
                for z in (a, b):
                    hit = [r for r, l, c, h in areas if l in (layer, "*.Cu") and abs(z - c) <= h]
                    ends.append(("pad " + hit[0],) if hit else ("via" if z in vias[net] else layer, z))
                graph[ends[0]].add(ends[1])
                graph[ends[1]].add(ends[0])
            seen = {k for k in graph if k[0].startswith("pad J")}
            if not seen or ("pad " + tvs,) not in graph:
                yield f"{net} TVS route not found"
                continue
            todo = list(seen)
            while todo:
                for k in graph[todo.pop()] - seen - {("pad " + tvs,)}:
                    seen.add(k)
                    todo.append(k)
            if any(k[0].startswith("pad R") for k in seen):
                yield f"{net} bypasses {tvs}"


def inspect(path):
    # KiCad가 저장한 최상위 항목만 읽는다. 아트와 채움 폴리곤은 제외.
    parts = re.findall(r"^\t\((?:segment|via|footprint|arc)\s.*?^\t\)", path.read_text(encoding="utf8"), re.M | re.S)
    pads = defaultdict(list)
    adj = defaultdict(list)
    vias = defaultdict(set)
    lengths = defaultdict(float)
    signals = []
    every = []
    errors = []
    for raw in parts:
        obj = parse(raw.strip())
        if obj[0] == "footprint":
            at = get(obj, "at")
            rot = cmath.exp(-1j * math.radians(float(at[2]) if len(at) > 2 else 0))
            ref = next(x[2] for x in fields(obj, "property") if x[1] == "Reference")
            for pad in fields(obj, "pad"):
                net = get(pad, "net")
                if not net:
                    continue
                pos = get(pad, "at")
                center = point(xy(at) + rot * xy(pos))
                angle = math.radians(float(pos[2]) if len(pos) > 2 else 0)
                for layer in get(pad, "layers"):
                    if layer.endswith(".Cu"):
                        pads[net[0], layer].append((center, xy(get(pad, "size")) / 2, angle, ref, pad[1]))
            continue
        net = get(obj, "net")[0]
        if obj[0] == "via":
            vias[net].add(point(xy(get(obj, "at"))))
            continue
        if obj[0] == "arc":
            errors.append(f"{net} arc requires manual review")
            continue
        layer = get(obj, "layer")[0]
        a, b = (point(xy(get(obj, tag))) for tag in ("start", "end"))
        adj[net, layer, a].append(b)
        adj[net, layer, b].append(a)
        lengths[net] += abs(b - a)
        if net.startswith("/"):
            every.append((net, layer, a, b, float(get(obj, "width")[0])))
        # 긴 전원선과 신호의 평행 구간도 검사한다. GND 및 전원끼리의 비교는 제외한다.
        if net.startswith(("/", "+")) and abs(b - a) >= 5 - 1e-5:
            signals.append((net, layer, a, b, float(get(obj, "width")[0])))

    errors.extend(parallel_errors(signals, path.stem.endswith("_tt_sensor")))
    for (net, layer, vertex), ends in adj.items():
        if vertex in vias[net]:
            continue
        # 패드 안에서 중심으로 이어지는 중간점과 실제 종단을 구분한다.
        for c, half, angle, ref, pin in pads[net, layer] + pads[net, "*.Cu"]:
            delta = (vertex - c) * cmath.exp(1j * angle)
            if abs(delta.real) <= half.real and abs(delta.imag) <= half.imag:
                if len(ends) == 1 and abs(delta) > 0.00001:
                    errors.append(f"{net} {ref}.{pin} offset {abs(delta):.5f} mm")
                break
        else:
            if len(ends) == 2:
                a, b = ends
                if vertex in ends or abs(cmath.phase((a - vertex) / (b - vertex))) < math.radians(91):
                    errors.append(f"{net} {layer} sharp bend at {vertex}")
    main = path.stem.endswith("_main")
    for pair, length in sorted(coupled(every).items(), key=lambda x: -x[1]):
        print(f"  누적 근접 {pair[0]} {pair[1]} {length:.2f} mm")
        if length > COUPLED_MAX:
            errors.append(f"{pair} coupled {length:.2f} mm")
    ground = list(vias["GND"]) + [c for (n, l), v in pads.items() if n == "GND" and l == "*.Cu" for c, *_ in v]
    fast = ("/USB_", "/SDA", "/SCL", "/TT_LED", "/KEY_LED", "/P_")
    for net in [n for n in vias if n.startswith(fast)]:
        for z in vias[net]:
            gap = min((abs(z - g) for g in ground), default=99)
            if gap > RETURN_MAX:
                errors.append(f"{net} via {z} GND via {gap:.2f} mm away")
    rules = path.with_suffix(".kicad_dru")
    if not rules.exists() or re.search(r"\(min [\d.]+\)|Parent\.Reference", rules.read_text(encoding="utf8")):
        errors.append("kicad_dru missing, or has a rule KiCad ignores (no unit / Parent.Reference)")
    if main:
        errors.extend(tvs_bypass(pads, every, vias))
        for i in range(1, 12):
            net = f"/KEY{i}" if i <= 7 else f"/AUX{i - 7}"
            count = 3 if i in (2, 6) else 1
            socket = [c for c, _, _, ref, pin in pads[net, "B.Cu"] if ref == f"SW{i}" and pin == "1"]
            if len(socket) != 1 or len(adj[net, "B.Cu", socket[0]]) != 1:
                errors.append(f"{net} SW{i}.1 center")
            if len(vias[net]) != count:
                errors.append(f"{net} expected {count} vias")
            print(f"  {net:6} {lengths[net]:7.2f} mm  {len(vias[net])} vias")
            if i <= 7:
                # 같은 통로에서 뒤바뀜과 반대편을 거쳐 오는 우회를 함께 검출한다.
                lane = (247.5, 249.5, 251.5, 253.5, 293, 294, 295)[i - 1]
                if not any(n == net and l == "B.Cu" and abs(a.real - lane) < 0.001
                           and any(abs(a.real - b.real) < 0.001 and min(a.imag, b.imag) < 152 < max(a.imag, b.imag)
                                   for b in ends) for (n, l, a), ends in adj.items()):
                    errors.append(f"{net} missing vertical lane x={lane}")
        led = [f"/KEY_LED_D{i}" for i in (8, 9, 10)]
        if any(vias[n] or not lengths[n] for n in led) or any(n in led and l != "B.Cu" for n, l, _ in adj):
            errors.append("AUX LED layer change or missing route")
        if max(lengths[n] for n in led) - min(lengths[n] for n in led) > 0.01:
            errors.append("AUX LED lengths differ")
    if not adj or not any(pads.values()):
        errors.append("no tracks or pads parsed")
    print(f"{path.name}: {len(errors)} issues", *errors, sep="\n")
    return len(errors)


if __name__ == "__main__":
    boards = list(map(Path, sys.argv[1:])) or sorted(Path(__file__).parent.glob("*/*.kicad_pcb"))
    sys.exit(int(not boards or sum(map(inspect, boards)) > 0))

