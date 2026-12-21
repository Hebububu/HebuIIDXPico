# 턴테이블 RGB 링 제작 검토

**조건부 제작 가능.** 5 V RGB 스트립의 입력 패드에 3심선을 납땜하고 패드판 J3에서 분리하는 안을 권장한다. 이 경우 별도 SM↔SH 어댑터와 링 쪽 소켓이 필요 없다. 발주 파일은 기존 양단 하네스 후보 기준으로 유지했다.

## 구매 전 확인

[Proledplus PLP-SK6812-3535-60](https://www.proledplus.com/5mm-wide-tiny-sk6812-mini-3535-digital-rgb-led-strip.html)은 5 V RGB, 5 mm 폭, 양단 JST-SM, 최대 60 mA/픽셀로 표기한다. 60개/m라면 피치는 16.67 mm인데 상세 표에는 11.1 mm로 적혀 있다. 폭의 인치 환산도 일치하지 않는다. 비방수 테이프형의 도면 또는 자를 댄 실물 사진을 요청한다.

> Please confirm the non-waterproof 5 V RGB version of PLP-SK6812-3535-60. Is it 60 pixels/m with one cut every 16.67 mm? Please provide the cut-to-cut length of 45 pixels, maximum width and total thickness including tape, solder joints and LEDs, minimum bend radius with LEDs facing inward, a close-up of the DIN pads with dimensions, RGB byte order, and idle and full-white current per pixel.

## 치수와 연결

- 홈은 R114~124, 높이 6 mm다. 폭 5 mm를 세우고 LED를 안쪽으로 향하게 한다. R122 기준 둘레 766.55 mm에서 45개는 750 mm, 잔여 16.55 mm다. 46개는 766.67 mm로 이 기준을 초과한다. 실제 길이는 접착 후 **FPCB가 놓이는 반경**으로 계산한다. 예를 들어 R123.5면 45개 후 약 26 mm가 남는다. 이음새의 발광 간격이 넓어질 수 있다.
- 발주용 `out/JLC_batch/JLC3DP/SLA_8001`의 tt_case와 tt_ring STEP에서 확인했다. 좌표는 mm이며 Y는 중심 142.5 기준 상대값이다. R120.5~123.5, Z27~32의 가상 링에서 +X 쪽 Y±8을 비웠다. 케이스와 선반까지 최소 거리 각각 0.5 mm다. 이 모델은 양면테이프 부착 위치와 공차를 확정하지 않는다.
- Ø8 통로 중심 X119에 3×3 mm 배선 단면을 두고 굽힘 공간 X117.5~122, Y−1.5~7.5, Z27.5~31.5를 검사했다. 케이스·선반·가상 링과 교차 부피 모두 0 mm³, 최소 거리 각각 1, 1, 0.5 mm다. 끝단 납땜 접합부와 실제 굽힘은 별도 확인한다. 5×4.3 mm 가상 플러그의 중앙 직선 통과 여유는 편측 최소 0.70 mm다.
- [3핀 100 mm 후보](https://www.adafruit.com/product/6404)는 양단 플러그다. 한쪽만 남기고 자유단을 Ø8로 먼저 통과시킨 뒤 실제 경로 60~75 mm와 정비 여유에 맞춰 자른다. 중앙에서 반으로 자르면 짧다. 전원 분리 후 도통계로 J3 **1 → +5V, 2 → DIN, 3 → GND**를 식별한다. 색상으로 판단하지 않는다. 납땜 후 패드 사이 단락을 검사하고 출력 끝을 절연한다. 전선 당김이 동박에 걸리지 않게 고정한다.
- [4핀 200 mm 후보](https://www.adafruit.com/product/4401)는 J2와 센서 J1 양단 1~4가 각각 +5V_TT, SDA, SCL, GND로 이어져야 한다. 181~187 mm 추정 경로에 13~19 mm가 남는다. J1은 +Y로 열리므로 조립 전 꽂고 통로에서 눌림을 확인한다.

## 점등 조건

회로상 74AHCT1G125와 33 Ω 직렬 저항이 있다. [Silergy 식](https://www.silergy.com/download/downloadFile?ftype=note&id=4369&type=product#page=7)에 따라 6.8 kΩ 설정은 약 1 A이며 센서와 공유한다. [JST SH 정격](https://www.jst-mfg.com/product/index.php?lang=2&series=231)은 AWG 28에서 1 A다. 호환 케이블의 허용 전류는 따로 확인한다. 링 단독 최대 백색은 45 × 60 mA = 2.7 A, 13.5 W다.

USB 500 mA를 허용받는 구성을 가정해도 전체 장치가 이를 공유한다. 예를 들어 링에 추가로 150 mA를 배정할 수 있다면 선형 추산으로 백색 약 5.6%다. 실제 한도는 전원 협상 상태와 측정값으로 정한다. 전류 제한 전원에서 전체 소등 시 소비량을 측정하고 한 픽셀씩 저휘도로 색 순서와 개수를 확인한다. 키 LED와 링을 동시에 켠 최악 패턴에서 총전류, 끝단 전압, 리셋과 센서 오류를 확인한다. 전원 투입과 재연결 때에도 제한을 적용한다. 실물 및 펌웨어 시험은 미실시다.
