"""프로젝트 심볼 라이브러리 lib/HebuIIDXPico.kicad_sym 생성.

- 원작 iidx_pico 스키매틱에 들어 있는 심볼(Pico, HRO USB-C)을 그대로 옮긴다 (CC-NC, 원작자 표기).
- KiCad 기본 라이브러리에 없거나 핀 번호가 부품과 다른 심볼은 여기서 직접 그린다.

사용: python pcb/build_lib.py <원작 iidx_pico.kicad_sch>
"""
import re
import sys
from pathlib import Path

from sexpr import Q, dump, find, find_all, parse

HERE = Path(__file__).parent
OUT = HERE / "lib" / "HebuIIDXPico.kicad_sym"

FROM_ORIGINAL = {
    "iidx_pico:PiPico_No_SWD": "PiPico_No_SWD",
    "Type-C:HRO-TYPE-C-31-M-12": "HRO-TYPE-C-31-M-12",
}


def prop(name, value, x=0.0, y=0.0, hide=False):
    eff =["effects", ["font", ["size", 1.27, 1.27]]] + ([["hide", "yes"]] if hide else [])
    return ["property", Q(name), Q(value), ["at", x, y, 0], eff]


def pin(kind, x, y, ang, name, num, length=2.54):
    return ["pin", kind, "line", ["at", x, y, ang], ["length", length],
            ["name", Q(name), ["effects", ["font", ["size", 1.27, 1.27]]]],
            ["number", Q(num), ["effects", ["font", ["size", 1.27, 1.27]]]]]


def box_symbol(name, ref, value, footprint, desc, left, right, top=(), bottom=(), w=10.16, pitch=2.54):
    """사각형 심볼. left/right/top/bottom = [(번호, 이름, 종류)], 옆 핀은 pitch 간격."""
    n = max(len(left), len(right), 1)
    hw = w / 2
    y0 = round((n - 1) * pitch / 2 / 2.54) * 2.54
    top_y = y0 + 2.54 + (2.54 if top else 0)
    bot_y = y0 - (n - 1) * pitch - 2.54 - (2.54 if bottom else 0)
    pins = []
    for i, (num, pname, kind) in enumerate(left):
        pins.append(pin(kind, -hw - 2.54, y0 - i * pitch, 0, pname, num))
    for i, (num, pname, kind) in enumerate(right):
        pins.append(pin(kind, hw + 2.54, y0 - i * pitch, 180, pname, num))
    for i, (num, pname, kind) in enumerate(top):
        x = (i - (len(top) - 1) / 2) * 2.54
        pins.append(pin(kind, x, top_y + 2.54, 270, pname, num))
    for i, (num, pname, kind) in enumerate(bottom):
        x = (i - (len(bottom) - 1) / 2) * 2.54
        pins.append(pin(kind, x, bot_y - 2.54, 90, pname, num))
    body = ["symbol", Q(f"{name}_0_1"),
            ["rectangle", ["start", -hw, top_y], ["end", hw, bot_y],
             ["stroke", ["width", 0.254], ["type", "default"]], ["fill", ["type", "background"]]]]
    unit = ["symbol", Q(f"{name}_1_1")] + pins
    return ["symbol", Q(name), ["exclude_from_sim", "no"], ["in_bom", "yes"], ["on_board", "yes"],
            prop("Reference", ref, -hw, top_y + 1.27),
            prop("Value", value, -hw, bot_y - 1.27),
            prop("Footprint", footprint, 0, 0, hide=True),
            prop("Datasheet", "", 0, 0, hide=True),
            prop("Description", desc, 0, 0, hide=True),
            body, unit]


def custom_symbols():
    return [
        # SY6280AAC: 전류 제한 부하 스위치 (C55136). 핀 번호는 JLC/EasyEDA 기준
        box_symbol("SY6280AAC", "U", "SY6280AAC", "Package_TO_SOT_SMD:SOT-23-5",
                   "2A current-limited power switch, I_LIM = 6800/R_SET",
                   left=[("5", "IN", "power_in"), ("4", "EN", "input"), ("3", "ISET", "passive")],
                   right=[("1", "OUT", "power_out")], bottom=[("2", "GND", "power_in")], w=12.7, pitch=5.08),
        # TPS259531: USB 입력 eFuse (C2155674). 핀 번호는 TI SLVSE57C 핀 표와 JLC/EasyEDA 기준. OUT은 passive: +5V의 PWR_FLAG와 겹치지 않게
        box_symbol("TPS259531DSG", "U", "TPS259531", "Package_SON:Texas_DSG0008A_WSON-8-1EP_2x2mm_P0.5mm_EP0.9x1.6mm",
                   "2.7-18V eFuse, 5.7V output clamp, auto-retry, I_LIM about 2000/R_ILM",
                   left=[("3", "IN", "power_in"), ("4", "IN", "passive"), ("2", "EN/UVLO", "input"), ("1", "dVdt", "passive")],
                   right=[("5", "OUT", "passive"), ("6", "~{FLT}", "open_collector"), ("7", "ILM", "passive")],
                   bottom=[("8", "GND", "power_in"), ("9", "EP", "passive")], w=15.24, pitch=5.08),
        # SK6812MINI-E(A): 역실장 RGB LED. 핀 번호는 부품(C5378731) 기준 1 VDD / 2 DOUT / 3 GND / 4 DIN
        box_symbol("SK6812MINI-E", "D", "SK6812MINI-EA", "LED_SMD:LED_SK6812MINI-E_3.2x2.8mm_P1.5mm_ReverseMount",
                   "Reverse-mount addressable RGB LED (SK6812MINI-E/EA)",
                   left=[("4", "DIN", "input")], right=[("2", "DOUT", "output")],
                   top=[("1", "VDD", "power_in")], bottom=[("3", "GND", "power_in")], w=12.7),
        # 포고 핀 1개 (스프링 쪽, 키 유닛 PCB 밑면)
        box_symbol("PogoPin", "J", "Pogo", "HebuIIDXPico:Pogo_SMD_D2.0",
                   "Single SMD spring pogo pin", left=[("1", "~", "passive")], right=[], w=2.54),
    ]


# 원작 Pico 심볼의 핀 종류 보정 (ERC): VBUS는 USB에서 받는 입력, 3V3은 Pico 내부 레귤레이터 출력
PIN_TYPE_FIX = {"PiPico_No_SWD": {"VBUS": "power_in", "3V3": "power_out", "GND": "power_in"}}


def _fix_pins(sym):
    fix = PIN_TYPE_FIX.get(sym[1], {})
    for u in find_all(sym, "symbol"):
        for p in find_all(u, "pin"):
            name = find(p, "name")[1]
            if name in fix:
                p[1] = fix[name]
    if sym[1] == "PiPico_No_SWD":   # BOOTSEL 탭트용 TP6 (Pico 밑면 시험 패드) 핀 추가
        unit = [u for u in find_all(sym, "symbol") if u[1].endswith("_1_1")][0]
        unit.append(pin("bidirectional", 7.62, 30.48, 270, "BOOTSEL", "TP6"))


# ------------------------------------------------------------------ 풋프린트
FP_FROM_ORIGINAL = {   # 원작 폴더 기준 경로 → 이름
    "iidx_pico.pretty/RPi_Pico_SMD_Pins_No_SWD.kicad_mod": "RPi_Pico_SMD_Pins_No_SWD_TP6",
    "Type-C.pretty/HRO-TYPE-C-31-M-12-Assembly.kicad_mod": "HRO-TYPE-C-31-M-12-Assembly",
}
# TP6 = BOOTSEL. 위치는 KiCad 기본 Module:RaspberryPi_Pico_SMD와 같은 (-2.5, -12.5).
# TP2/TP3처럼 관통 패드로 두어 밑면에서 납을 흘려 Pico 시험 패드와 잇는다.
TP6_PAD = """	(pad "TP6" thru_hole circle
		(at -2.5 -12.5)
		(size 2 2)
		(drill 1.2)
		(layers "*.Cu" "*.Mask")
		(remove_unused_layers no)
		(uuid "7d0c3b1e-5a3f-4f5e-9a51-6b1f0c2d7e61")
	)
"""


def pico_labels(text):
    """피코 양쪽 핀 이름을 패드와 기판 외곽 사이의 폭에 맞춘다."""
    def resize(match):
        label = match.group()
        if '(layer "F.SilkS")' not in label:
            return label
        label = re.sub(r'\(at (-?)[\d.]+ ', r'(at \g<1>13.25 ', label)
        return label.replace('(size 0.8 0.8)', '(size 0.6 0.6)').replace(
            '(thickness 0.15)', '(thickness 0.11)')
    return re.sub(r'\(fp_text user .*?\n\t\)', resize, text, flags=re.S)


# 원작 3D 모델 (원작 저장소 PCB/Pico/3dmodels에서 lib/HebuIIDXPico.3dshapes로 복사해 둔 것)
MODEL_PATHS = {
    "D:/Code/groove_pico/PCB/Lib/3dmodels/Raspberry Pi Pico-R3.STEP":
        "${KIPRJMOD}/../lib/HebuIIDXPico.3dshapes/RPi_Pico_R3.step",
    "${KIPRJMOD}/3dmodels/698b116-264-211.STEP": "${KIPRJMOD}/../lib/HebuIIDXPico.3dshapes/HRO_TYPE-C-31-M-12.step",
}


def copy_footprints(orig_pcb_dir):
    out = OUT.parent / "HebuIIDXPico.pretty"
    out.mkdir(exist_ok=True)
    for rel, name in FP_FROM_ORIGINAL.items():
        text = (Path(orig_pcb_dir) / rel).read_text(encoding="utf-8")
        old = rel.split("/")[-1][:-len(".kicad_mod")]
        text = text.replace(f'(footprint "{old}"', f'(footprint "{name}"', 1)
        if name.endswith("_TP6"):
            text = pico_labels(text)
            i = text.index("\t(model ")
            text = text[:i] + TP6_PAD + text[i:]
            # TP2/TP3 USB 납땜 슬롯 1.5×2.4 → 1.2×2.4: JLC 도금 슬롯은 길이 ≥ 폭 × 2 (패드 2×2.8 그대로)
            assert text.count("(drill oval 1.5 2.4)") == 2
            text = text.replace("(drill oval 1.5 2.4)", "(drill oval 1.2 2.4)")
        for old_model, new_model in MODEL_PATHS.items():
            text = text.replace(f'(model "{old_model}"', f'(model "{new_model}"')
        (out / f"{name}.kicad_mod").write_text(text, encoding="utf-8")


def from_original(sch_path):
    sch = parse(Path(sch_path).read_text(encoding="utf-8"))
    libs = find(sch, "lib_symbols")
    out = []
    for sym in find_all(libs, "symbol"):
        if sym[1] in FROM_ORIGINAL:
            new = list(sym)
            new[1] = Q(FROM_ORIGINAL[sym[1]])
            _fix_pins(new)
            out.append(new)
    missing = set(FROM_ORIGINAL.values()) - {s[1] for s in out}
    if missing:
        raise SystemExit(f"원작 스키매틱에 없는 심볼: {missing}")
    return out


def main():
    syms = from_original(sys.argv[1]) + custom_symbols()
    copy_footprints(Path(sys.argv[1]).parent)
    lib = ["kicad_symbol_lib", ["version", 20241209], ["generator", Q("hebu_build_lib")],
           ["generator_version", Q("1.0")]] + syms
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(dump(lib) + "\n", encoding="utf-8")
    print(f"{OUT}: {len(syms)} symbols")


if __name__ == "__main__":
    main()
