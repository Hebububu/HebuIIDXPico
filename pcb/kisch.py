"""회로 정의(부품 + 핀별 넷) → KiCad 스키매틱(.kicad_sch) 생성기.

배선 대신 핀마다 짧은 선 + 넷 레이블(전원은 전원 심볼)을 붙인다. 부품은 기능 블록 단위로
격자에 배치한다. 연결되지 않은 핀에는 no-connect 표시, 전원 입력만 있고 구동원이 없는 전원 넷에는
PWR_FLAG를 자동으로 붙인다.
"""
import os
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from sexpr import Q, dump, find, find_all, parse

KICAD_SYM = Path(os.path.expandvars(r"%LOCALAPPDATA%\Programs\KiCad\10.0\share\kicad\symbols"))
PROJECT_LIB = Path(__file__).parent / "lib" / "HebuIIDXPico.kicad_sym"
LIB_PATHS = {"HebuIIDXPico": PROJECT_LIB}

POWER_NETS = {"GND": "power:GND", "+5V": "power:+5V", "+3V3": "power:+3V3", "+1V1": "power:+1V1"}
NC = None          # 연결하지 않는 핀
STUB = 2.54
GRID = 2.54
FONT = 1.27
TEXT_FACE = "Malgun Gothic"   # 메모 글꼴 (KiCad 기본 획 글꼴에는 한글이 없음)


def text_width(s, size):
    """글자 폭 추정 (mm): 한글은 글자 크기만큼, 그 밖은 0.62배."""
    return sum(size * 1.15 if ord(c) > 0x2E80 else size * 0.78 for c in s)


def snap(v, g=1.27):
    return round(round(v / g) * g, 4)


# ------------------------------------------------------------------ 심볼 라이브러리
_lib_cache = {}


def _lib(name):
    if name not in _lib_cache:
        path = LIB_PATHS.get(name, KICAD_SYM / f"{name}.kicad_sym")
        tree = parse(path.read_text(encoding="utf-8"))
        _lib_cache[name] = {s[1]: s for s in find_all(tree, "symbol")}
    return _lib_cache[name]


def load_symbol(lib_id):
    """lib_id 심볼을 extends 없이 펼쳐서, 스키매틱 lib_symbols에 넣을 형태로 돌려준다."""
    lib, name = lib_id.split(":")
    syms = _lib(lib)
    sym = syms[name]
    ext = find(sym, "extends")
    if ext:
        parent = load_symbol(f"{lib}:{ext[1]}")
        pname = parent[1].split(":")[1]
        props = {p[1]: p for p in find_all(sym, "property")}
        out = [c for c in parent if not (isinstance(c, list) and c[0] in ("property", "symbol"))]
        out[1] = Q(lib_id)
        for p in find_all(parent, "property"):
            out.append(props.pop(p[1], p))
        out += list(props.values())
        for u in find_all(parent, "symbol"):
            nu = list(u)
            nu[1] = Q(u[1].replace(pname, name, 1))
            out.append(nu)
        return out
    out = list(sym)
    out[1] = Q(lib_id)
    return out


def symbol_pins(sym):
    """[(번호, 이름, 종류, x, y, 각도)] — 몸체 스타일 1, 모든 단위."""
    pins = []
    for u in find_all(sym, "symbol"):
        parts = u[1].rsplit("_", 2)
        if len(parts) == 3 and parts[2] not in ("0", "1"):
            continue
        for p in find_all(u, "pin"):
            at = find(p, "at")
            pins.append((find(p, "number")[1], find(p, "name")[1], p[1],
                         float(at[1]), float(at[2]), int(float(at[3]) if len(at) > 3 else 0)))
    return pins


def symbol_bbox(sym):
    xs, ys = [], []
    for u in find_all(sym, "symbol"):
        for g in u:
            if not isinstance(g, list):
                continue
            if g[0] == "rectangle":
                for k in ("start", "end"):
                    a = find(g, k)
                    xs.append(float(a[1])); ys.append(float(a[2]))
            elif g[0] in ("polyline",):
                for xy in find_all(find(g, "pts"), "xy"):
                    xs.append(float(xy[1])); ys.append(float(xy[2]))
            elif g[0] == "circle":
                c = find(g, "center"); r = float(find(g, "radius")[1])
                xs += [float(c[1]) - r, float(c[1]) + r]; ys += [float(c[2]) - r, float(c[2]) + r]
            elif g[0] == "pin":
                a = find(g, "at")
                xs.append(float(a[1])); ys.append(float(a[2]))
    if not xs:
        return (-2.54, -2.54, 2.54, 2.54)
    return min(xs), min(ys), max(xs), max(ys)


# ------------------------------------------------------------------ 회로 정의
@dataclass
class Part:
    ref: str
    lib_id: str
    value: str
    footprint: str
    nets: dict                   # 핀 번호 → 넷 이름 (None = 연결 안 함)
    lcsc: str = ""
    dnp: bool = False
    in_bom: bool = True
    fields: dict = field(default_factory=dict)


@dataclass
class Block:
    title: str
    parts: list
    cols: int = 4
    note: str = ""


# ------------------------------------------------------------------ 생성
class Sheet:
    def __init__(self, project, title, paper="A1", rev="0.1", date="", comments=()):
        self.project = project
        self.title = title
        self.paper = paper
        self.rev = rev
        self.date = date
        self.comments = comments
        self.root = self._uid("root")
        self.items = []
        self.lib_symbols = {}
        self.pwr_n = 0
        self.pin_types = {}      # 넷 → set(종류)

    def _uid(self, *key):
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"hebu/{self.project}/" + "/".join(map(str, key))))

    def _sym(self, lib_id):
        if lib_id not in self.lib_symbols:
            self.lib_symbols[lib_id] = load_symbol(lib_id)
        return self.lib_symbols[lib_id]

    @staticmethod
    def _eff(size=FONT, justify=None, hide=False, face=None):
        font = ["font"] + ([["face", Q(face)]] if face else []) + [["size", size, size]]
        e = ["effects", font]
        if justify:
            e.append(["justify"] + justify.split())
        if hide:
            e.append(["hide", "yes"])
        return e

    def _place_symbol(self, lib_id, ref, value, x, y, footprint="", fields=None, pins=None,
                      dnp=False, in_bom=True, ref_xy=None, val_xy=None, hide_ref=False, unit=1, rot=0,
                      ref_just=None, val_just=None, val_ang=0, hide_val=False):
        sym = self._sym(lib_id)
        fields = fields or {}
        uid = self._uid("sym", ref, x, y)
        rx, ry = ref_xy or (x, y - 2.54)
        vx, vy = val_xy or (x, y + 2.54)
        node = ["symbol", ["lib_id", Q(lib_id)], ["at", x, y, rot], ["unit", unit],
                ["exclude_from_sim", "no"], ["in_bom", "yes" if in_bom else "no"], ["on_board", "yes"],
                ["dnp", "yes" if dnp else "no"], ["uuid", Q(uid)],
                ["property", Q("Reference"), Q(ref), ["at", rx, ry, 0], self._eff(justify=ref_just, hide=hide_ref)],
                ["property", Q("Value"), Q(value), ["at", vx, vy, val_ang], self._eff(justify=val_just, hide=hide_val)],
                ["property", Q("Footprint"), Q(footprint), ["at", x, y, 0], self._eff(hide=True)],
                ["property", Q("Datasheet"), Q(""), ["at", x, y, 0], self._eff(hide=True)]]
        for k, v in fields.items():
            node.append(["property", Q(k), Q(v), ["at", x, y, 0], self._eff(hide=True)])
        for p in pins or symbol_pins(sym):
            node.append(["pin", Q(p[0]), ["uuid", Q(self._uid("pin", ref, p[0], x, y))]])
        node.append(["instances", ["project", Q(self.project),
                                   ["path", Q(f"/{self.root}"), ["reference", Q(ref)], ["unit", unit]]]])
        self.items.append(node)

    def _wire(self, a, b):
        self.items.append(["wire", ["pts", ["xy", a[0], a[1]], ["xy", b[0], b[1]]],
                           ["stroke", ["width", 0], ["type", "default"]], ["uuid", Q(self._uid("w", a, b))]])

    def _label(self, net, x, y, ang):
        just = {0: "left bottom", 90: "left bottom", 180: "right bottom", 270: "right bottom"}[ang]
        self.items.append(["label", Q(net), ["at", x, y, ang], self._eff(justify=just),
                           ["uuid", Q(self._uid("lbl", net, x, y))]])

    def _power(self, net, x, y, ang, hide_value=False):
        """전원 심볼: 핀 끝이 (x, y)에 오게. ang = 핀에서 바깥으로 나가는 방향."""
        self.pwr_n += 1
        ref = f"#PWR{self.pwr_n:03d}"
        lib_id = POWER_NETS[net]
        # 바깥 방향(화면 좌표): 핀 각도 0 → 왼쪽, 180 → 오른쪽, 90 → 아래, 270 → 위
        out = {0: "L", 180: "R", 90: "D", 270: "U"}[ang]
        if net == "GND":        # 기본 그림이 아래를 향함
            rot = {"D": 0, "L": 270, "U": 180, "R": 90}[out]
        else:                   # 기본 그림이 위를 향함
            rot = {"U": 0, "L": 90, "D": 180, "R": 270}[out]
        d = 3.81 if net != "GND" else 4.45
        vx, vy, just = {"L": (x - d - 0.635, y, "right"), "R": (x + d + 0.635, y, "left"),
                        "U": (x, y - d - 0.635, None), "D": (x, y + d + 1.27, None)}[out]
        if rot == 90 and just:   # 90° 회전에서는 필드 글자가 뒤집혀 그려지므로 정렬을 반대로
            just = {"left": "right", "right": "left"}[just]
        self._place_symbol(lib_id, ref, net, x, y, ref_xy=(x, y), hide_ref=True, rot=rot,
                           val_xy=(snap(vx, 0.635), snap(vy, 0.635)), val_just=just,
                           val_ang=90 if rot in (90, 270) else 0, hide_val=hide_value)

    def _no_connect(self, x, y):
        self.items.append(["no_connect", ["at", x, y], ["uuid", Q(self._uid("nc", x, y))]])

    def text(self, s, x, y, size=2.54):
        self.items.append(["text", Q(s), ["exclude_from_sim", "no"], ["at", x, y, 0],
                           self._eff(size=size, justify="left top", face=TEXT_FACE), ["uuid", Q(self._uid("t", s, x, y))]])

    # ---------------- 부품 하나: 심볼 + 핀마다 짧은 선과 레이블
    def part_extent(self, part):
        sym = self._sym(part.lib_id)
        x0, y0, x1, y1 = symbol_bbox(sym)
        lab = 0.0
        for num, name, kind, px, py, ang in symbol_pins(sym):
            net = part.nets.get(num)
            if net and ang in (0, 180):
                lab = max(lab, 7.0 if net in POWER_NETS else len(net) * FONT * 0.75 + 1.0)
        top_extra = bot_extra = 0.0
        for num, name, kind, px, py, ang in symbol_pins(sym):
            net = part.nets.get(num)
            if not net:
                continue
            if ang == 270:            # 위쪽 핀 → 바깥(위)
                top_extra = max(top_extra, 6.35 if net in POWER_NETS else len(net) * FONT * 0.75 + 3)
            if ang == 90:
                bot_extra = max(bot_extra, 10.16 if net in POWER_NETS else len(net) * FONT * 0.75 + 3)
        narrow = (x1 - x0) <= 5.1
        w = (x1 - x0) + 2 * (STUB + lab) + 5.08
        if not narrow:            # 값 글자를 몸체 아래 왼쪽부터 쓴다
            w = max(w, len(part.value) * FONT * 0.8 + 2 * (STUB + lab) + 2.54)
        h = (y1 - y0) + top_extra + bot_extra + 7.62 + (0 if narrow else 2.54)
        return w, h, (x0, y0, x1, y1), top_extra

    def place_part(self, part, x, y):
        sym = self._sym(part.lib_id)
        pins = symbol_pins(sym)
        known = {p[0] for p in pins}
        bad = set(part.nets) - known
        if bad:
            raise ValueError(f"{part.ref} ({part.lib_id}): 없는 핀 {sorted(bad)}")
        fields = dict(part.fields)
        if part.lcsc:
            fields["LCSC"] = part.lcsc
        x0, y0, x1, y1 = symbol_bbox(sym)
        if x1 - x0 <= 5.1:      # 좁은 2핀 부품(R, C, 스위치 등): 오른쪽에
            ref_xy, rj = (snap(x + x1 + 1.27, 0.635), snap(y - 0.635, 0.635)), "left"
            val_xy, vj = (snap(x + x1 + 1.27, 0.635), snap(y + 1.905, 0.635)), "left"
        else:                   # 몸체 왼쪽 위 / 왼쪽 아래 모서리 바깥
            ref_xy, rj = (snap(x + x0, 0.635), snap(y - y1 - 0.635, 0.635)), "right bottom"
            bot = 0.0
            for num, name, kind, px, py, ang in symbol_pins(sym):
                if ang == 90 and part.nets.get(num):
                    bot = max(bot, 10.16 if part.nets[num] in POWER_NETS else len(part.nets[num]) * FONT * 0.75 + 3)
            val_xy, vj = (snap(x + x0, 0.635), snap(y - y0 + bot + 0.635, 0.635)), "left top"
        self._place_symbol(part.lib_id, part.ref, part.value, x, y, part.footprint, fields, pins,
                           dnp=part.dnp, in_bom=part.in_bom, ref_xy=ref_xy, val_xy=val_xy,
                           ref_just=rj, val_just=vj)
        seen_pos = set()
        shown = []      # (넷, 방향, x, y) — 이웃한 같은 전원 심볼의 값 글자는 숨김
        for num, name, kind, px, py, ang in pins:
            ex, ey = snap(x + px), snap(y - py)        # 심볼 좌표는 Y가 위로
            net = part.nets.get(num, NC)
            if (ex, ey) in seen_pos:                    # 같은 자리에 겹친 핀 (예: 여러 GND 핀)
                continue
            seen_pos.add((ex, ey))
            if net is NC:
                if kind != "no_connect":
                    self._no_connect(ex, ey)
                continue
            self.pin_types.setdefault(net, set()).add(kind)
            dx, dy = {0: (-1, 0), 180: (1, 0), 90: (0, 1), 270: (0, -1)}[ang]
            sx, sy = snap(ex + dx * STUB), snap(ey + dy * STUB)
            self._wire((ex, ey), (sx, sy))
            if net in POWER_NETS:
                near = any(n == net and a == ang and abs(px2 - sx) + abs(py2 - sy) <= 5.1
                           for n, a, px2, py2 in shown)
                self._power(net, sx, sy, ang, hide_value=near)
                shown.append((net, ang, sx, sy))
            else:
                lang = {(-1, 0): 180, (1, 0): 0, (0, 1): 270, (0, -1): 90}[(dx, dy)]
                self._label(net, sx, sy, lang)

    # ---------------- 블록 배치
    def place_blocks(self, blocks, origin=(25.4, 30.48), max_width=780.0):
        """블록을 왼쪽 위부터 가로로 채우고, 넘치면 다음 줄로."""
        bx, by = origin
        row_h = 0.0
        for b in blocks:
            cells = [self.part_extent(p) for p in b.parts]
            cols = max(1, min(b.cols, len(b.parts)))
            col_w = [0.0] * cols
            rows = (len(b.parts) + cols - 1) // cols
            row_hs = [0.0] * rows
            for i, (w, h, _, _) in enumerate(cells):
                col_w[i % cols] = max(col_w[i % cols], w)
                row_hs[i // cols] = max(row_hs[i // cols], h)
            bw = sum(col_w) + 5.08
            bw = max(bw, text_width(b.title, 3.0) + 7.62,
                     *(text_width(line, 1.5) + 7.62 for line in b.note.split("\n") if b.note))
            bh = sum(row_hs) + 12.7 + (5.08 * (b.note.count("\n") + 1) if b.note else 0)
            if bx + bw > origin[0] + max_width and bx > origin[0]:
                bx = origin[0]
                by += row_h + 7.62
                row_h = 0.0
            self.text(b.title, snap(bx, GRID), snap(by + 5.08, GRID), size=3.0)
            ny = by + 7.62
            if b.note:
                self.text(b.note, snap(bx, GRID), snap(ny + 2.54, GRID), size=1.5)
                ny += 5.08 * (b.note.count("\n") + 1)
            cy = ny
            for r in range(rows):
                cx = bx
                for c in range(cols):
                    i = r * cols + c
                    if i >= len(b.parts):
                        break
                    w, h, (x0, y0, x1, y1), top_extra = cells[i]
                    # 심볼 원점 위치: 셀 안에서 몸체가 가운데
                    sx = snap(cx + col_w[c] / 2 - (x0 + x1) / 2, GRID)
                    sy = snap(cy + 5.08 + top_extra + y1, GRID)
                    self.place_part(b.parts[i], sx, sy)
                    cx += col_w[c]
                cy += row_hs[r]
            self.items.append(["rectangle", ["start", snap(bx - 2.54), snap(by)],
                               ["end", snap(bx + bw - 2.54), snap(by + bh)],
                               ["stroke", ["width", 0.15], ["type", "dash"]], ["fill", ["type", "none"]],
                               ["uuid", Q(self._uid("box", b.title))]])
            bx += bw + 7.62
            row_h = max(row_h, bh)
        return by + row_h

    def add_pwr_flags(self, x, y):
        """전원 입력만 있고 구동(power_out)이 없는 넷에 PWR_FLAG."""
        for net, kinds in sorted(self.pin_types.items()):
            if ("power_in" in kinds or net in POWER_NETS) and "power_out" not in kinds:
                self.pwr_n += 1
                ref = f"#FLG{self.pwr_n:03d}"
                self._place_symbol("power:PWR_FLAG", ref, "PWR_FLAG", x, y, hide_ref=True,
                                   ref_xy=(x, y - 5), val_xy=(x, y - 3.81))
                self._wire((x, y), (x, snap(y + STUB)))
                if net in POWER_NETS:
                    self._power(net, x, snap(y + STUB), 90)
                else:
                    self._label(net, x, snap(y + STUB), 270)
                x += 15.24

    def write(self, path):
        tb = ["title_block", ["title", Q(self.title)], ["date", Q(self.date)], ["rev", Q(self.rev)],
              ["company", Q("HebuIIDXPico (based on iidx_pico by whowechina, CC BY-NC)")]]
        for i, c in enumerate(self.comments, 1):
            tb.append(["comment", i, Q(c)])
        doc = ["kicad_sch", ["version", 20260306], ["generator", Q("eeschema")],
               ["generator_version", Q("10.0")], ["uuid", Q(self.root)], ["paper", Q(self.paper)], tb,
               ["lib_symbols"] + list(self.lib_symbols.values())]
        doc += self.items
        doc.append(["sheet_instances", ["path", Q("/"), ["page", Q("1")]]])
        doc.append(["embedded_fonts", "no"])
        Path(path).write_text(dump(doc) + "\n", encoding="utf-8")
