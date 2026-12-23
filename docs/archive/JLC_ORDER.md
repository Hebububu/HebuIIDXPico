# HebuIIDXPico 이전 분할 발주 검토 기록

> 아래는 시험편을 고려한 과거 기록이다. 이번 1대 본품 일괄 주문에는 [최신 제조 안내](../JLC_BATCH.md)와 out/JLC_batch.zip을 사용한다.

## 01 · 먼저 견적을 받을 시험품

각 STEP 한 개씩, mm, 배율 100%. `SLA_8001`은 투명 8001 레진, `MJF_PA12`는 검정 PA12, `CNC_PMMA`는 투명 아크릴 5 mm. 본품과 같은 후처리를 사용하고 끼움부와 접착면에 코팅이 쌓이지 않게 요청한다.

| 시험품 | 확인할 내용 |
|---|---|
| fit_test_a / b | 점이 있는 쪽부터 M3 접착 구멍 Ø4.4/4.5/4.6, 이음 자석 Ø10.2/10.4/10.6 깊이 2.3, 보스 Ø6 및 MX 결합력. 나머지 행은 cad/fit_test.py 참조 |
| fit_test_c / d, 버튼과 키캡 | MX 걸림, 버튼 스냅, 실제 스위치 입력과 복귀. 메인·보조 × Short·Deep 4종을 각 1개 시험. Deep은 가장자리 타건 시 쏠림과 복귀도 확인 |
| joint_tt_base / joint_key_case | 1P 절단 시험편. 핀 2, 무급유 황동 부싱 2, 자석 4, M3×20 렌치볼트와 너트 각 2로 맞춤. 부싱은 핀에 이형제를 바르고 결합 상태로 에폭시 접착. 패드 PCB를 끼우고 JST-SH 플러그 및 리본 굽힘 여유 확인 |
| tt_hub, tt_bearing_seat, tt_disc_seat, tt_magnet_seat | 6705 두 개 조립. 시트 간 0.2 mm 명목 차이, 내륜 고정과 자유 회전 확인. 기둥 인서트는 Ø4.2×5를 Ø4.5에 접착하고 완전 경화 후 인발·조임 시험. 베어링 시트 Ø54, 볼트 R22.5 |

이음 시험편만으로 포고 전기 접촉을 판정할 수 없다. 실장 샘플 또는 전용 지그에서 상대면 간격 3.0 mm와 자유 높이를 실측하고 16점 전부의 연속성, 흔들림, 최대 압축 시 바닥 닿음과 반복 탈착을 검사한다. 기존 공차 추정 −0.21~1.21 mm. C2826547의 허용 작동 범위와 도금 사양이 확인될 때까지 메인 양산 실장을 보류한다.

## PCB · ZIP은 보드별로 하나씩 업로드

FR-4, 1.6 mm. 조립 시 같은 폴더의 bom.csv와 positions.csv만 사용한다. 실장 수량은 보드 1장 기준이다. 견적 화면의 최소 발주 수량과 분리 후 치수는 별도 확인한다.

| 폴더 | 크기 mm | 주문 설정과 승인 조건 |
|---|---|---|
| 01_trial/tt_pad | 12 × 32 | 2층, 밑면 J2·J3 실장. 시제품 ENIG, 반복 사용 전 접점용 경질 금도금 가능 여부와 수명 확인 |
| 01_trial/tt_sensor | 23 × 23 | 2층, Standard 양면 실장 8개. 레일 추가, 분리 후 가장자리 돌기 제거. U1 A1 방향과 하단 JST 출구 확인 |
| 02_hold/main | 238.6 × 228.5 | 4층 JLC04161H-7628, 외층 1 oz / 내층 0.5 oz, 녹색·흰 실크, ENIG, 양면 비아 텐팅, 충전 없음. Standard 양면 114개, 레일 추가. 포고 승인 후 진행 |

[JLCPCB의 Standard PCBA 레일 안내](https://jlcpcb.com/help/article/common-pcba-after-sales-issues-and-faq)에 따라 센서판은 공정 크기 70 × 70 mm 이상이 되도록 업체 레일 또는 패널 검토를 요청한다. 미리보기에서 실장면, 회전, 핀 1, USB 입 방향, 역실장 LED 창 11개, 핫스왑 소켓 11개 중심, 포고 32개와 Pico 미실장을 확인한다. Pico는 별도 구매해 손납땜한다. 메인 실크 간격 10건과 마스크에 잘리는 실크 114건은 CAM 확인 대상이다.

**메인 CAM 전달 문구**

> Keep all six 3.2 mm mounting holes plated with exposed 6 mm lands on both sides. Preserve the intentional gold artwork and QR mask openings, the 11 LED cutouts and six plated slots. Clip silkscreen clear of exposed pads. Please confirm the stackup, bottom-side pogo and socket reflow support, and contact us before any design changes.

## 02 · 실측 후 본품

- 센서 PCB는 23.6 mm 사각 자리에 중심을 맞춰 모서리를 절연 접착제로 고정한다. JST 플러그와 배선은 먼저 가조립한다. Ø5×2 직경 방향 착자 자석 하면과 PCB 윗면 간격은 4.0 mm다. [TI A1](https://www.ti.com/product/TMAG5273)의 ±40/80 mT 범위를 확인하고 360° 회전 시 각 축 원시값의 포화, 각도 연속성, 고속 추종을 검사한다. 칩 내부 검출점의 간격은 PCB 기준과 다르다.
- LED는 폭 5 mm 이하, 부품 포함 반경 방향 두께 3 mm 이하, 중심 R122로 세우는 5 V 스트립 후보. 약 767 mm에서 절단 피치, 전원 예산, 커넥터와 배선 출구를 실물로 확인한 뒤 선반을 발주한다.
- CNC 원반은 **tt_disc.step**만 사용한다. 아크릴(PMMA) 3 mm 확정, Ø220, C0.8 양면, Ø3.2 네 곳 R7.4. 가공 후 평탄도와 손으로 가장자리를 눌러 돌릴 때의 간섭을 확인한다. 1 mm 심을 둘레에 균등하게 끼워 중심을 맞춘 후 조이고 심을 제거한다.
- 밑판은 평판 위에서 무부하로 대각선·가장자리 들뜸을 측정한다. 시제품 잠정 기준은 최대 0.5 mm 이내 및 네 발 흔들림 없음이다. 조립 상태에서 이음 단차와 포고 접촉도 확인한다.
- Short(스피드 MX, 2.0 mm) 또는 Deep(일반 MX, 3.2 mm) 중 하나만 선택한다. 공통 돌출 2.4 mm, 정지 패드 0.5 mm. 조립 모델 기본값은 Short다. 키캡과 버튼은 메인 7, 보조 4개씩이다. 시험품 재사용 시 차감한다. 본품 수량과 PCBA 포함 부품은 order.csv를 참조한다.

## 03 · 마지막 발주

턴테이블 케이스를 실측한 뒤 상판과 스킨의 구멍 간격을 확인한다. X와 Y의 배율 차이가 크면 별도 도면을 조정한다. 균일 보정은 cad/params.py의 ACRYLIC_SCALE에 실측/설계 비율을 넣고 housing.py를 다시 실행한다. 원반에는 적용하지 않는다. 03 폴더는 보정 전 명목 치수다.
