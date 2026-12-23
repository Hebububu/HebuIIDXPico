# C2826547 포고 핀 검토

2026-12-20 · HebuIIDXPico 메인 ↔ TT Pad · BAT WIRELESS BWCD-L3.5W2.0H1.0

**3.00 mm 간격으로 시제품을 시험하고 양산 승인은 보류한다.** 현재 풋프린트를 유지할 근거는 충분하다. 허용 작동 높이 범위와 최대 압축량은 제조사 확인이 필요하다.

## 도면 대조

[BAT WIRELESS A01, 2025-08-21, 4–5쪽](https://datasheet.lcsc.com/datasheet/pdf/6cbfc4912fc57274e6b75bc61db0dc80.pdf?productCode=C2826547)과 [JLCPCB 제공 도면](https://jlcpcb.com/api/file/downloadByFileSystemAccessId/8589784674525880320)을 대조했다.

| 항목 | 확인값 | 적용 |
|---|---|---|
| 자유 높이 | 3.50 ±0.15 mm | 납땜 전 부품 자체 |
| 고정 몸체 높이 | 2.50 ±0.015 mm | 하단 플랜지 0.50 mm 포함 |
| 접촉봉 / 몸통 / 베이스 지름 | 0.90 / 1.50 / 2.00 mm, 각각 ±0.03 mm | 접촉봉은 끝이 둥글다 |
| 작동 높이에서 반력 | A01 기준 45 ±20 gf | 어느 높이에서 측정했는지는 미기재 |
| 몸통 및 접촉봉 | 황동, 금도금 최소 1 µin ≈ 0.0254 µm | 상대 PCB의 금도금 사양은 별도 |
| 내구성 | 최소 10,000회 | 상대 패드와 완제품의 반복 결합 수명은 별도 검증 |
| 핀당 전류 / 접촉 저항 | 1.5 A / 약 30 mΩ | 1.5 A에서 30 mΩ이면 한 접점 전압 강하 45 mV |

JLC 도면은 중문 45 ±20 gf, 영문 100 ±20 gf로 서로 다르다. A01은 45 ±20 gf로 일치하므로 우선 이 값을 사용한다. A01 표지의 BWCD와 5쪽 도곽의 BFCD 표기 차이도 있어 납품 로트 기준 확인을 권한다. 정격 전압은 A01 4쪽 36 V, 5쪽 30 V로 다르며 프로젝트의 5 V는 양쪽 모두 충족한다.

## 현재 설계에 적용

- [기구 기준](../cad/params.py)과 [패드 보드 배치](../cad/housing.py)에서 메인 밑면 Z 18 mm, 상대 패드면 Z 15 mm다. 납땜 높이와 휨을 무시하면 압축량은 0.50 mm다. 간격을 정확히 3.00 mm로 유지하고 핀 높이 공차만 적용하면 0.35~0.65 mm다.
- 자유 높이에서 몸체 높이를 뺀 1.00 mm는 명목 돌출량이다. 내부 스프링이 먼저 바닥에 닿을 수 있으므로 이를 허용 행정으로 쓰지 않는다. 납땜 높이를 제외한 기하학적 필요조건은 간격 2.515 mm 초과, 3.35 mm 미만이다. 이 범위만으로 접촉력이나 수명을 보증할 수 없다.
- [기존 발주 문서](archive/JLC_ORDER.md)의 −0.21~1.21 mm는 공차 산출 내역을 확인하지 못한 추정이다. 그대로 적용하면 한쪽 끝은 0.21 mm 미접촉이고 반대쪽은 명목 돌출량을 초과한다. 이 추정에 핀 공차를 중복 가산하지 않는다.
- 한쪽 포트 16핀의 합력은 A01 작동점에서 약 7.06 N, 전 핀이 사양 하한 또는 상한일 때 3.92~10.20 N이다. JLC 영문값을 쓰면 12.55~18.83 N이다. 실제 3.00 mm에서의 합력은 실측한다. 기존 백업 패드 설계 가정 5~9 N을 초과할 수 있어 체결 후 PCB 들뜸도 확인한다.
- [메인 랜드](../pcb/lib/HebuIIDXPico.pretty/Pogo_SMD_D2.0.kicad_mod) Ø2.2 mm, 피치 2.54 mm로 랜드 사이 0.34 mm다. 최대 Ø2.03 mm 베이스가 정중앙에 놓이면 반경 여유는 0.085 mm다. [상대 패드](../pcb/lib/HebuIIDXPico.pretty/PogoTarget_2x8_P2.54.kicad_mod) Ø2.0 mm에 최대 Ø0.93 mm 접촉봉의 단면 전체가 들어가는 중심 오차 한계는 0.535 mm다. 실제 정렬 오차에는 실장 편심, 핀 기울기, 두 PCB의 조립 유격이 함께 들어간다.

## 발주 및 검증 순서

1. [JLCPCB 부품 페이지](https://jlcpcb.com/partdetail/BatWireless-BWCD_L3_5W2_0H10/C2826547)는 Standard 전용 SMT이며 조립 지그가 필요하다고 명시한다. 메인 하부 32핀의 지그 비용, 리플로 후 수직도와 실장 높이, Ø2.2 mm 랜드와 페이스트 개구 적합성을 견적 단계에서 확인한다.
2. 실제 납땜한 2×8 배열에서 핀별 자유 높이와 체결 후 접점별 간격을 같은 PCB 기준면에서 측정한다. 각 핀 압축량은 실장 후 자유 높이에서 해당 위치의 간격을 뺀 값이다. 제조사가 승인한 범위 내에서만 간격을 조정한다.
3. [회로](../pcb/gen_schematic.py)에서 GND와 +5V는 각 4핀, LED·SCL·SDA·DET는 각 2핀이다. 같은 신호가 병렬이라 완성 보드 도통만으로 개별 불량을 찾기 어렵다. 16패드가 각각 분리된 시험판으로 양쪽 포트를 따로 검사한다.
4. 결합·흔들림·반복 탈착 시 개별 순간 단선과 보드 처짐을 기록한다. 완제품에서는 최대 계획 부하로 전압 강하, I²C 오류, LED 오동작, DET 변화를 함께 확인한다. 상대 ENIG 패드의 마모도 관찰한다.

## 제조사 문의 초안

> Please confirm the specifications for BAT WIRELESS BWCD-L3.5W2.0H1.0 (C2826547) as supplied for JLCPCB assembly. What are the recommended working height, allowable operating range, maximum safe compression and force at 3.00 mm measured from the component seating plane? The JLC drawing lists both 45 ±20 gf and 100 ±20 gf. Which applies to the current lot? Please provide the force–displacement curve, the conditions for the 10,000-cycle rating, recommended mating pad finish, SMT land and stencil dimensions, and reflow profile.
