"""HebuIIDXPico 스키매틱 생성 (HARDWARES.md §5, §6, §7).

보드 3장:
  main      키 유닛 메인 PCB: RP2040, USB-C, MX 핫스왑 소켓 11, 키 LED 11, 탭트 2, 포트 A/B
  tt_pad    턴테이블 유닛 패드 보드: 포고 대상 패드 2×8, 센서·LED 링 JST-SH
  tt_sensor 턴테이블 센서 보드: TMAG5273 (원작 펌웨어 주소 0x35)

사용: python pcb/gen_schematic.py   (pcb/<board>/<board>.kicad_sch 생성)
"""
import datetime
import json
from pathlib import Path

from kisch import NC, Block, Part, Sheet

HERE = Path(__file__).parent
DATE = datetime.date(2026, 12, 17).isoformat()

# ------------------------------------------------------------------ 부품 (JLC C번호, 2026-12-17 재고 확인)
LCSC = {
    "R5k1": "C23186", "R4k7": "C23162", "R10k": "C25804", "R100k": "C25803", "R1k": "C21190",
    "R33": "C23140", "R47": "C23182", "R6k8": "C23212", "R47k": "C25819", "R100_1206": "C17901",
    "C100n": "C14663", "C1u": "C15849", "C10u": "C15850", "C22u": "C12891", "C47u": "C96123",
    "socket": "C41430893",   # MX 핫스왑 소켓 CPG151101S11-16 (Kailh 호환, 원품 C2803348은 품절)
    "led": "C5378731",       # SK6812MINI-EA
    "tact": "C318884",       # TS-1187A-B-A-B
    "usbc": "C165948",       # HRO TYPE-C-31-M-12
    "buf": "C52140417",      # 74AHCT1G125GV
    "inv": "C19829592",      # 74LVC1G14GV
    "lsw": "C55136",         # SY6280AAC
    "tvs": "C7420376",       # SRV05-4
    "pogo": "C20770803",     # Mill-Max 0906-0-15-20-76-14-11-0 (스루홀, 자유 높이 3.48, 중간 행정 0.50 / 60 gf)
    "efuse": "C2155674",     # TPS259531DSGR (USB 입력, 과전압 클램프 5.7 V, 자동 재시도)
    "diode": "C81598",       # 1N4148W SOD-123 (1 = K, 2 = A)
    "ldo": "C5446",          # XC6206P332MR
    "tmag": "C3716049",      # TMAG5273A1QDBVR
    # RP2040과 주변 부품 (2026-12-21 재고 확인)
    "rp2040": "C2040", "flash": "C97521", "xtal": "C20625731",   # W25Q128JVSIQ, ABM8-272-T3 12 MHz
    "ldo33": "C82942",       # ME6211C33M5G-N (1 VIN / 2 VSS / 3 CE / 4 NC / 5 VOUT, 입력 최대 6.0 V)
    "R27_4": "C25100", "R1k_4": "C11702", "R10k_4": "C25744",    # 0402
    "C15p_4": "C1548", "C100n_4": "C1525", "C1u_4": "C52923",
    "jst3": "C160403",       # JST SM03B-SRSS-TB
    "jst4": "C160404",       # JST SM04B-SRSS-TB
}
FP_R = "Resistor_SMD:R_0603_1608Metric"
FP_C = "Capacitor_SMD:C_0603_1608Metric"
FP_R0402 = "Resistor_SMD:R_0402_1005Metric"
FP_C0402 = "Capacitor_SMD:C_0402_1005Metric"
FP_C0805 = "Capacitor_SMD:C_0805_2012Metric"
FP_C1206 = "Capacitor_SMD:C_1206_3216Metric"
FP_SOT5 = "Package_TO_SOT_SMD:SOT-23-5"
FP_SOT6 = "Package_TO_SOT_SMD:SOT-23-6"
FP_SOT3 = "Package_TO_SOT_SMD:SOT-23"
# JLC 라이브러리 풋프린트가 "-BL"(1번 핀 왼쪽 아래)인 SOT-23은 "-BR" 기준인 Fabrication Toolkit 보정(SOT-23 = 180)보다
# 90도 더 돌려야 한다 (2026-12-20 JLC 미리보기로 확인). 같은 패키지라도 C번호마다 다르니 부품을 바꾸면 다시 확인.
# "-BR"이라 필요 없는 것: inv (C19829592), tmag (C3716049), ldo (C5446)
ROT_BL = {"FT Rotation Offset": "90"}
# RP2040 (C2040): JLC 도면은 1번 핀이 KiCad와 같은 왼쪽 위라 돌리면 안 된다. Fabrication Toolkit의 QFN 보정(+90)을 되돌린다
# (2026-12-21 EasyEDA 패드 좌표와 대조. 플래시 C97521·크리스털 C20625731은 기본 보정이 맞다)
ROT_QFN = {"FT Rotation Offset": "270"}


def R(ref, val, a, b, code):
    return Part(ref, "Device:R_Small", val, FP_R, {"1": a, "2": b}, LCSC[code])


def C(ref, val, a, b="GND", code=None, fp=FP_C):
    code = code or {"100nF": "C100n", "1uF": "C1u", "10uF": "C10u", "22uF": "C22u", "47uF": "C47u"}[val]
    fp = {"C10u": FP_C0805, "C22u": FP_C1206, "C47u": FP_C1206}.get(code, fp)
    return Part(ref, "Device:C_Small", val, fp, {"1": a, "2": b}, LCSC[code])


# 포고 열 배치 (§5): 열 1~8, 열마다 2핀 (줄 1, 2). 핀 번호 = (열-1)*2 + 줄
POGO_COLUMNS = ["GND", "TT_LED", "GND", "SCL", "SDA", "DET", "+5V_TT", "+5V_TT"]


# ================================================================== 키 유닛 메인 PCB
def main_board():
    blocks = []

    # ---- MCU / USB
    gp = {   # GPIO → 넷 (§6, DET는 14/15: 원작 펌웨어가 Hall 보드로 판단하면 18~21을 출력으로 구동함)
        0: "BTN_T2", 1: "BTN_T1",
        8: "KEY1", 7: "KEY2", 6: "KEY3", 5: "KEY4", 4: "KEY5", 3: "KEY6", 2: "KEY7",
        12: "AUX1", 11: "AUX2", 10: "AUX3", 9: "AUX4",
        13: "KEY_LED_IN",
        14: "DET_A_SENSE", 15: "DET_B_SENSE",
        16: "SDA_A", 17: "SCL_A", 22: "TT_LED_A_IN",
        26: "SDA_B", 27: "SCL_B", 28: "TT_LED_B_IN",
    }
    # RP2040 QFN-56 핀 번호 (RP2040 데이터시트 Table 636~642와 대조, docs/RP2040_PINCHECK.md)
    gpio_pin = {g: 2 + g for g in range(8)} | {g: 3 + g for g in range(8, 16)} | {16: 27, 17: 28} \
        | {g: 11 + g for g in range(18, 22)} | {g: 12 + g for g in range(22, 30)}
    nets = {str(p): gp.get(g, NC) for g, p in gpio_pin.items()}
    nets.update({p: "+3V3" for p in ("1", "10", "22", "33", "42", "49", "43", "44", "48")})   # IOVDD, ADC_AVDD, VREG_VIN, USB_VDD
    nets.update({p: "+1V1" for p in ("23", "50", "45")})       # DVDD ×2, VREG_VOUT: 칩 안 레귤레이터의 1.1 V
    nets.update({"19": "GND", "57": "GND", "20": "XIN", "21": "XOUT", "24": "SWCLK", "25": "SWDIO", "26": "RUN",
                 "46": "MCU_DN", "47": "MCU_DP", "51": "QSPI_SD3", "52": "QSPI_SCLK", "53": "QSPI_SD0",
                 "54": "QSPI_SD2", "55": "QSPI_SD1", "56": "QSPI_SS"})
    mcu = Part("U1", "MCU_RaspberryPi:RP2040", "RP2040", "Package_DFN_QFN:QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm",
               nets, LCSC["rp2040"], fields=ROT_QFN)
    usb = Part("J1", "HebuIIDXPico:HRO-TYPE-C-31-M-12", "TYPE-C-31-M-12",
               "HebuIIDXPico:HRO-TYPE-C-31-M-12-Assembly",
               {"1": "GND", "12": "GND", "13": "GND", "2": "VBUS", "11": "VBUS", "4": "CC1", "10": "CC2",
                "5": "USB_DN", "7": "USB_DN", "6": "USB_DP", "8": "USB_DP", "3": NC, "9": NC}, LCSC["usbc"])
    # MCU부: Raspberry Pi 'Hardware design with RP2040' 최소 설계 (Figure 3~9)와 같은 값
    def c4(ref, val, a, code):
        return C(ref, val, a, code=code, fp=FP_C0402)

    def r4(ref, val, a, b, code):
        return Part(ref, "Device:R_Small", val, FP_R0402, {"1": a, "2": b}, LCSC[code])

    flash = Part("U4", "Memory_Flash:W25Q128JVS", "W25Q128JVSIQ", "Package_SO:SOIC-8_5.3x5.3mm_P1.27mm",
                 {"1": "QSPI_SS", "2": "QSPI_SD1", "3": "QSPI_SD2", "4": "GND", "5": "QSPI_SD0", "6": "QSPI_SCLK",
                  "7": "QSPI_SD3", "8": "+3V3"}, LCSC["flash"])
    xtal = Part("Y1", "Device:Crystal_GND24", "12MHz ABM8-272-T3", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
                {"1": "XIN", "2": "GND", "3": "XTAL_R", "4": "GND"}, LCSC["xtal"])
    ldo = Part("U5", "Regulator_Linear:ME6211C33M5", "ME6211C33M5G", FP_SOT5,
               {"1": "+5V", "2": "GND", "3": "+5V", "4": NC, "5": "+3V3"}, LCSC["ldo33"], fields=ROT_BL)
    tps = [Part(f"TP{i}", "Connector:TestPoint", n, "TestPoint:TestPoint_Pad_D1.0mm", {"1": n}, in_bom=False)
           for i, n in enumerate(("SWCLK", "SWDIO", "RUN", "GND"), 1)]
    blocks.append(Block("MCU · RP2040 (윗면 가운데)",
                        [mcu, flash, xtal, ldo,
                         r4("R4", "27", "MCU_DP", "USB_DP", "R27_4"), r4("R5", "27", "MCU_DN", "USB_DN", "R27_4"),
                         r4("R6", "1k", "XOUT", "XTAL_R", "R1k_4"),
                         r4("R7", "1k", "BOOTSEL", "QSPI_SS", "R1k_4"), r4("R8", "10k", "+3V3", "QSPI_SS", "R10k_4"),
                         c4("C50", "15pF", "XIN", "C15p_4"), c4("C51", "15pF", "XTAL_R", "C15p_4"),
                         c4("C52", "1uF", "+3V3", "C1u_4"), c4("C53", "1uF", "+1V1", "C1u_4"),
                         c4("C54", "100nF", "+1V1", "C100n_4"), c4("C55", "100nF", "+1V1", "C100n_4"),
                         *[c4(f"C{n}", "100nF", "+3V3", "C100n_4") for n in range(56, 63)],
                         C("C63", "10uF", "+5V"), C("C64", "10uF", "+3V3"), *tps], cols=4,
                        note="C52 = VREG_VIN(44)·ADC_AVDD(43), C53 = VREG_VOUT(45), C54·C55 = DVDD 50·23, C56 = 48·49, "
                             "C57 = 1, C58 = 10, C59 = 22, C60 = 33, C61 = 42, C62 = 플래시.\n"
                             "+1V1은 칩 안 레귤레이터의 출력이다: 3.3 V에 연결하면 안 된다. "
                             "GPIO 18~21은 비워 둔다: 원작 펌웨어는 Hall 보드로 판단하면 이 핀을 출력으로 구동한다."))
    blocks.append(Block("USB-C (뒤쪽 벽)", [usb,
                                         R("R1", "5.1k", "CC1", "GND", "R5k1"),
                                         R("R2", "5.1k", "CC2", "GND", "R5k1"),
                                         C("C1", "22uF", "+5V"), C("C2", "100nF", "+5V"),
                                         C("C3", "10uF", "+3V3"),
                                         # USB ESD: J1 바로 뒤 밑면. 선마다 I/O 두 핀을 지나가게(흐름 통과) 묶는다:
                                         # D+ = 1·6, D− = 3·4 → 쌍이 패키지를 곧게 지나며 가지 없이 클램프
                                         Part("U3", "Power_Protection:SRV05-4", "SRV05-4", FP_SOT6,
                                              {"1": "USB_DP", "6": "USB_DP", "3": "USB_DN", "4": "USB_DN",
                                               "2": "GND", "5": "+5V"}, LCSC["tvs"], fields=ROT_BL)], cols=3,
                        note="USB VBUS → eFuse U6 → +5V → LDO U5 → +3V3. D+/D-는 27Ω(R4·R5)을 거쳐 RP2040으로."))

    # ---- 키 소켓 (스위치는 사용자가 꽂음: BOM에는 소켓만)
    keys = []
    # 풋프린트 원점 = MX 스위치 중심, JLC CPL은 소켓 몸통 중심 (gen_footprints SOCKET_BODY 가운데).
    # Fabrication Toolkit 오프셋 (밑면·회전 270에서 CPL에 (−3.95, −0.75)로 들어감, 2026-12-18 Codex 지적)
    # 회전 180: 소켓은 핀·패드가 점대칭이라 뒤집혀도 맞아 보이지만, 몸통의 오목한 쪽이 스위치 가운데 기둥(Ø4)을 향해야 한다
    # (2026-12-20 JLC 미리보기에서 11개 모두 몸통이 가운데 구멍을 가림)
    sock = {"FT Position Offset": "0.75,3.95", "FT Rotation Offset": "180"}
    for i in range(7):
        keys.append(Part(f"SW{i + 1}", "Switch:SW_Push", f"KEY{i + 1} MX hotswap",
                         "HebuIIDXPico:SW_MX_Hotswap_2U_Stab", {"1": f"KEY{i + 1}", "2": "GND"}, LCSC["socket"],
                         fields=sock))
    for i in range(4):
        keys.append(Part(f"SW{i + 8}", "Switch:SW_Push", f"AUX{i + 1} MX hotswap",
                         "HebuIIDXPico:SW_MX_Hotswap_1U", {"1": f"AUX{i + 1}", "2": "GND"}, LCSC["socket"],
                         fields=sock))
    keys.append(Part("SW12", "Switch:SW_Push", "TACT1", "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A",
                     {"1": "BTN_T1", "2": "GND"}, LCSC["tact"]))
    keys.append(Part("SW13", "Switch:SW_Push", "TACT2", "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A",
                     {"1": "BTN_T2", "2": "GND"}, LCSC["tact"]))
    keys.append(Part("SW14", "Switch:SW_Push", "BOOTSEL", "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A",
                     {"1": "BOOTSEL", "2": "GND"}, LCSC["tact"]))
    blocks.append(Block("키 (MX 5핀 핫스왑 소켓, PCB 밑면) · 탭트 (밑면)", keys, cols=7,
                        note="메인 KEY1~7: 2U PCB 마운트 스태빌 구멍 포함. 풀업은 RP2040 내부. 스위치는 미포함 (사용자가 꽂음).\n"
                             "탭트 3개는 밑판 구멍(x 226/236/246)으로 누름: SW14 BOOTSEL(1k → 플래시 CS), "
                             "SW12 GPIO1, SW13 GPIO0 (원작 SW12/13)."))

    # ---- 키 LED: GPIO13 → 5V 버퍼 → 33Ω → 체인 (원작 BUTTON_RGB_MAP {6,0,5,1,4,2,3,7,8,9,10} 순서 유지)
    order = [2, 4, 6, 7, 5, 3, 1]                        # 체인 위치 0~6 = 키 번호
    chain = [f"D{k}" for k in order] + ["D8", "D9", "D10", "D11"]
    led_parts = [
        Part("U2", "74xGxx:74AHCT1G125", "74AHCT1G125", FP_SOT5,
             {"1": "GND", "2": "KEY_LED_IN", "3": "GND", "4": "KEY_LED_BUF", "5": "+5V"}, LCSC["buf"], fields=ROT_BL),
        C("C4", "100nF", "+5V"),
        R("R3", "33", "KEY_LED_BUF", "KEY_LED_D0", "R33"),
    ]
    din = "KEY_LED_D0"
    for pos, ref in enumerate(chain):
        dout = f"KEY_LED_D{pos + 1}" if pos < len(chain) - 1 else NC
        n = int(ref[1:])
        label = f"KEY{n}" if n <= 7 else f"AUX{n - 7}"
        led_parts.append(Part(ref, "HebuIIDXPico:SK6812MINI-E", f"SK6812MINI-EA ({label})",
                              "LED_SMD:LED_SK6812MINI-E_3.2x2.8mm_P1.5mm_ReverseMount",
                              {"1": "+5V", "2": dout, "3": "GND", "4": din}, LCSC["led"]))
        din = "KEY_LED_LONG" if ref == "D1" else dout
    led_parts += [C(f"C{5 + i}", "100nF", "+5V") for i in range(11)]
    blocks.append(Block("키 LED (SK6812MINI-EA 역실장, 스위치 북쪽)", led_parts, cols=8,
                        note="체인 순서 KEY2→4→6→7→5→3→1→AUX1→2→3→4 = 원작 board_defs.h BUTTON_RGB_MAP 그대로 "
                             "(펌웨어 수정 없음). LED마다 100nF."))

    # ---- 포트 A / B (같은 회로 두 벌, §5)
    port_cfg = {"A": dict(r=10, c=20, u=10, j=101, side="왼쪽 끝, 1P"),
                "B": dict(r=30, c=40, u=20, j=201, side="오른쪽 끝, 2P")}
    for p, k in port_cfg.items():
        r, c, u = k["r"], k["c"], k["u"]
        V = f"+5V_TT_{p}"
        parts = [
            # I2C: 풀업(키 유닛 쪽) + 직렬 47Ω
            R(f"R{r}", "4.7k", f"SDA_{p}", "+3V3", "R4k7"),
            R(f"R{r + 1}", "4.7k", f"SCL_{p}", "+3V3", "R4k7"),
            R(f"R{r + 2}", "47", f"SDA_{p}", f"P_SDA_{p}", "R47"),
            R(f"R{r + 3}", "47", f"SCL_{p}", f"P_SCL_{p}", "R47"),
            # TT LED: 3.3V → 5V 버퍼 (+5V_TT로 전원: 끊기면 버퍼도 꺼짐) → 33Ω
            Part(f"U{u}", "74xGxx:74AHCT1G125", "74AHCT1G125", FP_SOT5,
                 {"1": "GND", "2": f"TT_LED_{p}_LINE", "3": "GND", "4": f"TT_LED_{p}_BUF", "5": V}, LCSC["buf"], fields=ROT_BL),
            C(f"C{c}", "100nF", V),
            R(f"R{r + 4}", "33", f"TT_LED_{p}_BUF", f"P_LED_{p}", "R33"),
            # DET: 풀업 10k, GPIO 감시(1k), RC 100k·1µF ≈ 0.1s → 슈미트 인버터 → 부하 스위치 EN
            R(f"R{r + 5}", "10k", f"DET_{p}", "+3V3", "R10k"),
            R(f"R{r + 6}", "1k", f"DET_{p}", f"DET_{p}_SENSE", "R1k"),
            R(f"R{r + 7}", "100k", f"DET_{p}", f"DET_{p}_F", "R100k"),
            C(f"C{c + 1}", "1uF", f"DET_{p}_F", "+3V3"),   # +3V3 기준: 전원을 켜면 DET_F가 High → 포트 꺼짐에서 시작
            Part(f"U{u + 1}", "74xGxx:74LVC1G14", "74LVC1G14", FP_SOT5,
                 {"1": NC, "2": f"DET_{p}_IN", "3": "GND", "4": f"TT_EN_{p}", "5": "+3V3"}, LCSC["inv"]),
            C(f"C{c + 2}", "100nF", "+3V3"),
            # 전류 제한 부하 스위치 (폴리퓨즈 + 로드 스위치 대신): I_LIM = 6800 / 6.8k ≈ 1A
            Part(f"U{u + 2}", "HebuIIDXPico:SY6280AAC", "SY6280AAC", FP_SOT5,
                 {"5": "+5V", "4": f"TT_EN_{p}", "3": f"ISET_{p}", "1": V, "2": "GND"}, LCSC["lsw"], fields=ROT_BL),
            R(f"R{r + 8}", "6.8k", f"ISET_{p}", "GND", "R6k8"),
            C(f"C{c + 3}", "10uF", V),
            C(f"C{c + 4}", "1uF", "+5V"),          # 부하 스위치 VIN 바로 옆 입력 커패시터 (TI SLVA959 §5.3)
            # ESD: 신호 4선 → +5V(상시) 기준 클램프. 채널은 서로 같으므로 포고 줄 순서에 맞춰 배정:
            # 포고에서 TVS 패드까지 비아·분기 없이 곧게 (TI SLVA680 §2). 1·3 = 왼쪽 열(포고 쪽), 4·6 = 오른쪽 열
            Part(f"U{u + 3}", "Power_Protection:SRV05-4", "SRV05-4", FP_SOT6,
                 {"1": f"P_SCL_{p}", "2": "GND", "3": f"P_SDA_{p}", "4": f"DET_{p}", "5": "+5V",
                  "6": f"P_LED_{p}"}, LCSC["tvs"], fields=ROT_BL),
        ]
        pogo_net = {"GND": "GND", "TT_LED": f"P_LED_{p}", "SCL": f"P_SCL_{p}", "SDA": f"P_SDA_{p}",
                    "DET": f"DET_{p}", "+5V_TT": V}
        pogos = []
        for col, sig in enumerate(POGO_COLUMNS, 1):
            for row in (1, 2):
                n = (col - 1) * 2 + row
                pogos.append(Part(f"J{k['j'] + n - 1}", "HebuIIDXPico:PogoPin", f"{p}{col}.{row} {sig}",
                                  "HebuIIDXPico:Pogo_THT_MillMax_0906", {"1": pogo_net[sig]}, LCSC["pogo"]))
        blocks.append(Block(f"포트 {p} ({k['side']}) — 보호·전원·버퍼", parts, cols=6,
                            note=f"GPIO: SDA {16 if p == 'A' else 26} / SCL {17 if p == 'A' else 27} / "
                                 f"LED {22 if p == 'A' else 28} / DET 감시 {14 if p == 'A' else 15}. "
                                 "DET 끊김 0.1s 이상이면 +5V_TT 차단."))
        blocks.append(Block(f"포트 {p} 포고 2×8 (립 밑면, 아래 방향)", pogos, cols=8,
                            note="열 1~8 = GND, TT_LED, GND, SCL, SDA, DET, +5V_TT, +5V_TT. "
                                 "포트 B는 포트 A를 키 유닛 중심 기준 180° 돌린 배치 (§3.2)."))

    # ---- 나사 구멍 (③ PCB 볼트 M3 ×6, cad KEY_PCB_SCREWS)
    holes = [Part(f"H{i}", "Mechanical:MountingHole", "M3", "HebuIIDXPico:MountingHole_3.2mm_M3_GoldRing", {},
                  dnp=True, in_bom=False) for i in range(1, 7)]
    blocks.append(Block("③ PCB 볼트 구멍 M3 ×6", holes, cols=6))

    blocks.append(Block("장거리 LED 신호 직렬 저항", [
        R("R9", "33", "KEY_LED_D7", "KEY_LED_LONG", "R33"),
        R("R19", "33", "TT_LED_A_IN", "TT_LED_A_LINE", "R33"),
        R("R39", "33", "TT_LED_B_IN", "TT_LED_B_LINE", "R33"),
        C("C65", "100nF", "+5V"), C("C66", "100nF", "+5V"),
    ], cols=3, note="저항: D1 및 GPIO22·28 구동단. 초도 33Ω, 수신단 파형 확인 후 조정.\n"
                    "C65·C66: KEY_LED_LONG·TT_LED_A_LINE이 GND 기준에서 +5V 기준으로 바뀌는 비아 옆 바이패스."))
    diode = lambda ref, a, k: Part(ref, "Device:D_Small", "1N4148W", "Diode_SMD:D_SOD-123", {"1": k, "2": a}, LCSC["diode"])
    blocks.append(Block("USB 입력 eFuse · 포트 기본 꺼짐", [
        Part("U6", "HebuIIDXPico:TPS259531DSG", "TPS259531", "Package_SON:Texas_DSG0008A_WSON-8-1EP_2x2mm_P0.5mm_EP0.9x1.6mm",
             {"3": "VBUS", "4": "VBUS", "2": "VBUS_EN", "1": "VBUS_SS", "5": "+5V", "6": NC, "7": "VBUS_ILM", "8": "GND", "9": "GND"},
             LCSC["efuse"]),
        C("C67", "1uF", "VBUS"), R("R41", "100k", "VBUS", "VBUS_EN", "R100k"), R("R42", "47k", "VBUS_EN", "GND", "R47k"),
        C("C68", "100nF", "VBUS_SS"), R("R43", "1k", "VBUS_ILM", "GND", "R1k"),
        diode("D12", "DET_A_F", "DET_A"), diode("D13", "DET_B_F", "DET_B"),
        r4("R44", "10k", "DET_A_F", "DET_A_IN", "R10k_4"), r4("R45", "10k", "DET_B_F", "DET_B_IN", "R10k_4"),
    ], cols=4, note="VBUS 직결 용량은 1 µF. C68로 +5V를 수 ms에 걸쳐 올린다. R43 1k → 약 2.0 A. EN: 약 3.75 V에서 켜지고 3.44 V에서 꺼진다.\n"
                    "C21·C41은 +3V3 기준이라 빈 포트는 켜는 순간부터 꺼져 있다. D12·D13은 붙어 있는 포트를 바로 켠다 "
                    "(원작 펌웨어는 부팅 때 한 번만 센서를 찾는다). 떨어지면 100k·1 µF로 0.1~0.2 s 뒤에 끈다.\n"
                    "R44·R45: 전원을 끌 때 DET_F가 음전압이 되어도 인버터 입력 전류를 0.4 mA 아래로 제한한다."))
    sh = Sheet("HebuIIDXPico_main", "HebuIIDXPico 키 유닛 메인 PCB", paper="A0", date=DATE,
               comments=["HARDWARES.md §5 §6 §7.1", "스위치 미포함: MX 핫스왑 소켓만 실장"])
    return sh, blocks


# ================================================================== 턴테이블 패드 보드
FP_SH4 = "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal"
FP_SH3 = "Connector_JST:JST_SH_SM03B-SRSS-TB_1x03-1MP_P1.00mm_Horizontal"
SENSOR_PINS = {"1": "+5V_TT", "2": "SDA", "3": "SCL", "4": "GND", "MP": "GND"}


def tt_pad_board():
    """12 × 32 × 1.6, 턱 홈에 묻힘: 커넥터는 밑면 (§7.2)."""
    pad_net = {"GND": "GND", "TT_LED": "TT_LED", "SCL": "SCL", "SDA": "SDA", "DET": "GND", "+5V_TT": "+5V_TT"}
    pads = {str((col - 1) * 2 + row): pad_net[sig]
            for col, sig in enumerate(POGO_COLUMNS, 1) for row in (1, 2)}
    parts = [
        Part("J1", "Connector_Generic:Conn_02x08_Odd_Even", "Pogo target pads 2x8",
             "HebuIIDXPico:PogoTarget_2x8_P2.54", pads, dnp=True, in_bom=False,
             fields={"Note": "경질 금도금 패드, 부품 없음"}),
        Part("J2", "Connector_Generic_MountingPin:Conn_01x04_MountingPin", "SENSOR (5V SDA SCL GND)",
             FP_SH4, SENSOR_PINS, LCSC["jst4"]),
        Part("J3", "Connector_Generic_MountingPin:Conn_01x03_MountingPin", "LED RING (5V DIN GND)",
             FP_SH3, {"1": "+5V_TT", "2": "TT_LED", "3": "GND", "MP": "GND"}, LCSC["jst3"]),
        Part("H1", "Mechanical:MountingHole", "M2", "MountingHole:MountingHole_2.2mm_M2", {},
             dnp=True, in_bom=False),
        Part("H2", "Mechanical:MountingHole", "M2", "MountingHole:MountingHole_2.2mm_M2", {},
             dnp=True, in_bom=False),
    ]
    blocks = [Block("턴테이블 패드 보드 12×32 (밑면 JST-SH)", parts, cols=3,
                    note="DET 패드(열 6)는 GND. 3.3V는 포고로 받지 않고 센서 보드 LDO가 +5V_TT에서 만든다 (§5, §7.2).\n"
                         "J2 → 센서 J1은 4핀 1:1, J3 → LED 링은 3핀. M2×6 태핑 ×2로 턱에 고정.")]
    sh = Sheet("HebuIIDXPico_tt_pad", "HebuIIDXPico 턴테이블 패드 보드", paper="A4", date=DATE,
               comments=["HARDWARES.md §5 §7.2"])
    return sh, blocks


# ================================================================== 턴테이블 센서 보드
def tt_sensor_board():
    parts = [
        Part("U1", "Sensor_Magnetic:TMAG5273x1QDBV", "TMAG5273A1", FP_SOT6,
             {"1": "SCL", "2": "GND", "3": "GND", "4": "+3V3", "5": NC, "6": "SDA"}, LCSC["tmag"]),
        C("C1", "100nF", "+3V3"),
        Part("J1", "Connector_Generic_MountingPin:Conn_01x04_MountingPin", "SENSOR (5V SDA SCL GND)",
             FP_SH4, SENSOR_PINS, LCSC["jst4"]),
        Part("U2", "Regulator_Linear:XC6206PxxxMR", "XC6206P332MR", FP_SOT3,
             {"1": "GND", "2": "+3V3", "3": "+5V_S"}, LCSC["ldo"]),
        Part("R1", "Device:R_Small", "100", "Resistor_SMD:R_1206_3216Metric", {"1": "+5V_TT", "2": "+5V_S"},
             LCSC["R100_1206"]),                       # 47µF ×2의 충전 전류를 약 0.05 A로 제한. 1/4 W: +5V_S가 단락돼도 정격 부근
        C("C2", "47uF", "+5V_S"), C("C3", "47uF", "+5V_S"), C("C4", "1uF", "+5V_S"), C("C5", "1uF", "+3V3"),
    ]
    blocks = [Block("턴테이블 센서 보드 23×23 (받침 기둥 선반)", parts, cols=4,
                    note="윗면: TMAG5273A1 (I2C 0x35 = 원작 펌웨어 기본 주소, TEST 핀 GND), 칩 중심 = 회전축, 자석과 공기 틈 약 1mm.\n"
                         "밑면: 100Ω → LDO XC6206 + 47µF ×2 (짧은 전원 끊김을 넘김), JST-SH 4핀. I2C 풀업은 키 유닛 쪽 (§7.2).\n"
                         "주의: J1 1번 핀은 +5V (원작 센서 케이블의 3.3V와 다름).")]
    sh = Sheet("HebuIIDXPico_tt_sensor", "HebuIIDXPico 턴테이블 센서 보드", paper="A4", date=DATE,
               comments=["HARDWARES.md §7.2"])
    return sh, blocks


BOARDS = {"main": main_board, "tt_pad": tt_pad_board, "tt_sensor": tt_sensor_board}


# 프로젝트 라이브러리 표: 전역 표가 없는 환경(kicad-cli 포함)에서도 열리도록 쓰는 기본 라이브러리도 넣는다
STOCK_SYM = ["power", "Device", "Switch", "74xGxx", "Power_Protection", "Regulator_Linear",
             "MCU_RaspberryPi", "Memory_Flash", "Connector", "Sensor_Magnetic", "Connector_Generic", "Connector_Generic_MountingPin", "Mechanical"]
STOCK_FP = ["Resistor_SMD", "Capacitor_SMD", "Package_TO_SOT_SMD", "Button_Switch_SMD", "MountingHole", "Fiducial",
            "Connector_Wire", "Connector_JST", "LED_SMD", "Package_DFN_QFN", "Package_SO", "Package_SON", "Diode_SMD", "Crystal", "TestPoint"]


def lib_table(kind, own, stock, pattern):
    rows = [f'  (lib (name "HebuIIDXPico")(type "KiCad")(uri "${{KIPRJMOD}}/../lib/{own}")(options "")(descr ""))']
    rows += [f'  (lib (name "{n}")(type "KiCad")(uri "{pattern.replace("{}", n)}")(options "")(descr ""))' for n in stock]
    return f"({kind}\n  (version 7)\n" + "\n".join(rows) + "\n)\n"


def write_project(board, sheet, blocks, width):
    d = HERE / board
    d.mkdir(exist_ok=True)
    name = sheet.project
    end_y = sheet.place_blocks(blocks, max_width=width)
    sheet.add_pwr_flags(25.4, round((end_y + 12.7) / 2.54) * 2.54)
    sheet.write(d / f"{name}.kicad_sch")
    pro = d / f"{name}.kicad_pro"
    if not pro.exists():
        pro.write_text(json.dumps({"meta": {"filename": f"{name}.kicad_pro", "version": 3},
                                   "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []},
                                   "sheets": [[sheet.root, "Root"]]}, indent=2), encoding="utf-8")
    (d / "sym-lib-table").write_text(lib_table("sym_lib_table", "HebuIIDXPico.kicad_sym", STOCK_SYM,
                                               "${KICAD10_SYMBOL_DIR}/{}.kicad_sym"), encoding="utf-8")
    (d / "fp-lib-table").write_text(lib_table("fp_lib_table", "HebuIIDXPico.pretty", STOCK_FP,
                                              "${KICAD10_FOOTPRINT_DIR}/{}.pretty"), encoding="utf-8")
    return d / f"{name}.kicad_sch"


if __name__ == "__main__":
    widths = {"main": 780.0, "tt_pad": 250.0, "tt_sensor": 250.0}
    import sys
    for b, fn in BOARDS.items():
        if sys.argv[1:] and b not in sys.argv[1:]:      # 이름을 주면 그 보드만
            continue
        sh, blocks = fn()
        print(write_project(b, sh, blocks, widths[b]))
