"""하우징 치수 파라미터 (HARDWARES.md 기준, 단위 mm).

좌표계 (1P 결합 상태)
  X: 왼쪽 → 오른쪽 (턴테이블 → 키). 원점 = 턴테이블 중심
  Y: 앞(연주자 쪽, 0) → 뒤(285). USB-C는 뒤쪽 벽
  Z: 바닥(0) → 위

값 대부분은 HARDWARES.md의 '예시, 확정 아님' 값이다. 바꿀 때는 이 파일만 고친다.
"""

# ---------------------------------------------------------------- 외곽 (§3 예시 치수)
DEPTH = 285.0                 # 두 유닛 공통 깊이
YC = DEPTH / 2                # 깊이 방향 중심선 (§3.2 대칭 기준)

TT_X0 = -140.0                # 턴테이블 유닛 왼쪽 끝 (유닛 폭 290)
SEAM_X = 150.0                # 이음선: 턴테이블 중심 → 150 (§3.1)
LEDGE = 25.0                  # 턱 길이 (§3.1)
KEY_W = 246.0                 # 키 유닛 폭 (양 끝 립 포함)
KEY_X0 = SEAM_X
KEY_X1 = SEAM_X + KEY_W       # 396

WALL = 3.0                    # 측벽 두께
CORNER_R = 8.0                # 유닛 외곽 평면 모서리 R (사진 추정 R7~8). 두 유닛 모두 네 모서리 R. 단, 턴테이블 밑판(턱 포함)의 연결 쪽 두 모서리만 직각

# ---------------------------------------------------------------- 수직 구조 (§3.3, §3.6)
BASE_T = 15.0                 # (a) 통짜 밑판 두께 (무게로 진동·소음 억제, 턱 강성. 판 전체 허용 두께 40 이내)
BOTTOM_CB = BASE_T - 6.0      # 바닥에서 박는 나사의 카운터보어 깊이 (머리가 닿는 면 높이)
Z_BASE = BASE_T               # (a) 밑판 윗면
Z_PCB0 = Z_BASE + 3.0         # 소켓 간격 3 → PCB 밑면 18.0
PCB_T = 1.6
Z_PCB1 = Z_PCB0 + PCB_T       # PCB 윗면 19.6
Z_PLATE = Z_PCB1 + 5.0        # 스위치 플레이트 윗면 24.6 (MX 기준)
PLATE_T = 1.5                 # 스위치가 걸리는 턱 두께
Z_LEDGE0 = Z_PLATE - PLATE_T  # 23.1
Z_RIB0 = Z_PCB1 + 0.5         # 리브 아래 끝 (PCB 위 0.5 간격) 20.1
# ---- MX 스위치·키캡 (높이는 키캡에서 위 구조가 정해진다)
# 확인: 전체 높이 18.5, 행정 4 / 프리트래블 2 (Cherry MX2A 데이터시트), 플레이트 윗면 = PCB 위 5.0
# 추정 (실측 필요, §4.2): 하우징 윗면 = 플레이트 위 6.6, 스템 십자 돌출 3.6 (18.5 − 핀 3.3 − 5.0 = 10.2)
MX_HOUSING_TOP = 6.6          # 플레이트 윗면 → 스위치 윗하우징 윗면
MX_STEM_PROTRUDE = 3.6        # 하우징 윗면 → 스템 끝
MX_CROSS = (4.15, 1.25)       # 키캡 십자 소켓 (Cherry 키캡 규격 4.1+0.05 × 1.17, SLA 여유 +0.08)
CAP_BOSS_D = 5.6              # 키캡 스템 보스 외경
CAP_STEM_GAP = 0.8            # 소켓이 스템보다 깊은 양: 4mm 끝까지 눌러도 천장이 하우징 위 0.4에 머묾
CAP_ROOF = 1.2                # 키캡 천장 두께
CAP_WALL = 1.2                # 키캡 치마 두께
Z_CAP = (Z_PLATE + MX_HOUSING_TOP + MX_STEM_PROTRUDE + CAP_STEM_GAP + CAP_ROOF)   # 키캡 윗면 36.8
CAP_ABOVE_BEZEL = 1.5
BEZEL_H = 3.5
Z_BEZEL = Z_CAP - CAP_ABOVE_BEZEL   # 35.3
Z_TOP = Z_BEZEL - BEZEL_H     # (c) 아크릴 상판 윗면 31.8
TOP_T = 5.0                   # 아크릴 상판 두께 (3 → 5: 윗면 강성·고급감. 키캡 높이는 고정이라 케이스 윗면이 그만큼 내려감)
TOP_EDGE_CH = 2.5             # 아크릴 상판 윗면 바깥 테두리 45° 모따기 (3mm 중 2.5, 수직 0.5 남음. 레이저 컷 후 라우터 가공)
SKIN_T = 0.3
Z_SKIN = Z_TOP - TOP_T        # 28.8
Z_CASE = Z_SKIN - SKIN_T      # (b) 케이스 윗면 28.5 (플레이트 위 3.9)
MAX_TRAVEL = 4.0
TRAVEL_MARGIN = 0.5
Z_CAP0 = Z_PLATE + TRAVEL_MARGIN + MAX_TRAVEL  # 키캡 치마 끝 (놓은 상태) 29.1

# ---------------------------------------------------------------- 키 (§4.1, §4.3)
PANEL_W, PANEL_D = 213.4, 262.2
KEY1_FROM_TT = 210.8          # 턴테이블 중심 → 1번 키 중심
PANEL_X0 = KEY1_FROM_TT - 44.6           # 패널 왼쪽 끝 (전역 X) 166.2
PANEL_Y_BACK = YC + PANEL_D / 2          # 패널 뒤쪽 끝 (전역 Y) 273.6

WHITE_PX = (44.6, 86.1, 127.6, 169.1)
WHITE_PY = 200.9
BLACK_PX = (65.35, 106.85, 148.35)
BLACK_PY = 145.4
AUX_PX = WHITE_PX
AUX_PY = 16.8 + 28.8 / 2


def panel_to_global(px: float, py: float) -> tuple[float, float]:
    """키 패널 좌표(왼쪽 위 = 뒤-왼쪽 모서리 기준) → 전역 XY."""
    return PANEL_X0 + px, PANEL_Y_BACK - py


# 1P 키 순서: 1(흰) 2(검) 3(흰) 4(검) 5(흰) 6(검) 7(흰)
MAIN_KEYS = []
for i in range(4):
    MAIN_KEYS.append(panel_to_global(WHITE_PX[i], WHITE_PY))
    if i < 3:
        MAIN_KEYS.append(panel_to_global(BLACK_PX[i], BLACK_PY))
AUX_KEYS = [panel_to_global(px, AUX_PY) for px in AUX_PX]

CAP = (23.5, 40.5)            # 키캡 (가로, 세로)
CAP_R = 1.5
BEZEL = (33.0, 50.0)
BEZEL_R = 2.0
WELL = (25.0, 42.0)           # 베젤 안쪽 키캡 통과창
WELL_R = 1.5
TOP_HOLE = (33.4, 50.4)       # 아크릴 상판·스킨 구멍
TOP_HOLE_R = 2.2

# 보조 버튼 (§4.2 미확정: MX 1U 가정)
# 베젤·키캡 경사 (산와 OBSA-45UK·PHOENIXWAN 사진에서 추정. 공개 도면에 수치 없음 → 실물 확인 필요)
BEZEL_OUT_CH = (3.0, 3.0)     # 베젤 바깥 경사: 가로 3.0 × 높이 3.0 (45°, 테두리 폭 4의 대부분)
BEZEL_IN_CH = (0.4, 0.4)      # 베젤 안쪽(창 쪽) 윗모서리: 모서리만 다듬음 → 창 옆 평면 약 0.6
CAP_TOP_CH = (2.0, 1.5)       # 키캡 윗면 테두리 경사: 가로 2.0 × 높이 1.5 (베젤 위 돌출 전체)

AUX_BEZEL = 28.8
AUX_WELL = 20.0
AUX_CAP = 18.5
AUX_TOP_HOLE = 29.2

SW_HOLE = 14.0                # MX 스위치 구멍
STAB_DY = 11.938              # 2U 스태빌라이저 (키 세로축, ±)
STAB_CUT = (15.4, 7.0)        # 플레이트(턱)의 스태빌라이저 컷아웃 (표준 12.3 × 6.65를 감싸는 여유값)
# 2U PCB 마운트 스태빌라이저 PCB 구멍 (KiCad SW_Cherry_MX_2.00u_PCB, Cherry 카탈로그): 스태빌 축에 수직 방향 오프셋
STAB_HOLE_A = (-7.0, 3.05)    # (오프셋, 지름)
STAB_HOLE_B = (8.24, 4.0)
FOAM_T = 3.0                  # PCB 밑 흡음 폼 (소켓 간격 3 채움)
RIB = 4.0                     # 키 우물 둘레 리브 폭 ( (33-25)/2 )

# ---------------------------------------------------------------- 턴테이블 (§4.1, §7.2)
DISC_D = 220.0
DISC_T = 3.0
DISC_EDGE_C = 0.8             # 원반 바깥 모서리 위·아래 45° 모따기 (원작 Turntable Jumbo - Disc.stl 실측: 0.8 × 0.8)
Z_DISC = Z_TOP + 20.0         # 원반 윗면 = 패널 윗면 + 20 → 51.8
# 받침(원반 둘레 선반)
#   바깥: 상판 위 짧은 수직부 → 윗면까지 45° 경사 (아케이드형 컨트롤러 사진: 경사면이 높이 대부분을 차지)
#   안쪽: 원작 Turntable Jumbo 2B - Base.stl 단면 (원반과 반지름 1mm 틈, 원반 밑 2.4mm 바닥,
#         바닥 안쪽 1mm 모따기, 원반 반지름 −4 구멍). 원반 윗면은 받침 윗면보다 2mm 높다
#         (원작 원반 STL은 1mm 낮게 내보내져 있어 원반 시트 윗면 기준으로 보정)
RING_OD = 260.0               # 받침 바닥 외경 (§4.2 참고값)
SHELF_FOOT_H = 1.0            # 아크릴 상판 윗면 위 수직부 높이
SHELF_SLOPE_DEG = 45.0        # 바깥 경사 각도 (수평면 기준)
DISC_GAP_R = 1.0              # 원반 ↔ 받침 안쪽 벽 반지름 틈 (원작 1)
DISC_PROUD = 2.0              # 원반 윗면 − 받침 윗면 (원작: 원반은 원반 시트 윗면 z10에 놓여 10~13, 받침 윗면 11)
RECESS_FLOOR_GAP = 2.4        # 원반 밑면 − 받침 안 바닥 (원작 10 − 7.6)
RECESS_FLOOR_W = 4.0          # 안 바닥 폭: 원반 반지름 +1 → −3 (원작 110 → 107)
RECESS_CHAMFER = 1.0          # 안 바닥 안쪽 모따기 (원작 107/7.6 → 106/6.6)
Z_RING = Z_DISC - DISC_PROUD  # 받침 윗면 49.8
TT_TOP_HOLE = RING_OD + 4.0       # 상판·스킨 받침 구멍
# 회전부: 원작 Turntable 2B - Disc/Bearing/Magnet Seat.stl 실측 (원작 좌표 = 원반 밑면 z10 기준 상대값으로 사용)
BEARING_OD, BEARING_ID, BEARING_W = 32.0, 25.0, 4.0   # 6705-2RS ×2 (원작 README: 25x32x4)
DISC_SCREW_R = 6.0            # 원반 M3 ×4 (45° 방향), 원반 Ø3.2 (원작 DXF)
SEAT_SCREW_R = 21.21          # 베어링 시트 → 받침 기둥 M3 ×4 (45° 방향)
HUB_OD = 56.0                 # 받침 기둥 외경 (우리 추가 부품: 원반 높이가 원작보다 높아 베어링 시트를 받침)
SENSOR_BOARD = (23.0, 23.0, 1.6)  # AS5600 보드 (원작 Gen1 README 23x23)

# ---------------------------------------------------------------- 이음 (§3.1, §3.4, §5)
JOINT_X = SEAM_X + LEDGE / 2  # 턱/립 중심 X 162.5
POGO_PITCH = 2.54
POGO_COLS, POGO_ROWS = 8, 2
PIN_DY = 25.0                 # 정렬 핀 (YC ± 25)
PIN_W = 4.0                   # 정렬 핀 스타디움 폭
PIN_L = 10.0                  # 정렬 핀 스타디움 길이 (긴 축 = X, 이음선에 수직)
PIN_SLOT = 2.0                # 자유 쪽 구멍의 Y 방향 여유 (과구속 방지 장공)
MAGNET_DY = 65.0              # 자석 (YC ± 65)
MAGNET_D, MAGNET_T = 10.0, 2.0
THUMB_DY = 45.0               # 바닥 손나사 (YC ± 45)
THUMB_HOLE = 3.4              # M3 관통
THUMB_CB_D, THUMB_CB_H = 22.0, 3.5  # 손가락 홈: DIN 653 M3 낮은 널링 손나사 머리 Ø12×2.5 + 손가락 여유
PIN_SEAT = 3.0                # 정렬 핀이 턱에 박히는 깊이
PAD_BOARD = (8.0, 24.0, 1.6)  # 턱 홈에 묻는 패드 보드

# ---------------------------------------------------------------- 내부 채움 (내구성)
FILL_INTERIOR = True          # 케이스 안 빈 공간을 부품·배선 자리만 남기고 채움
CABLE_W = 12.0                # 턴테이블 유닛 배선 통로 폭
CABLE_H = 5.0                 # 배선 통로 높이 (밑판 위)

# ---------------------------------------------------------------- 밑판 ↔ 상부 케이스 단차 끼움
STEP_W = 2.0                  # 케이스 측벽 아래 치마 폭 (밑판 둘레 단차에 끼움)
STEP_H = 3.0                  # 단차 깊이
STEP_CLR = 0.15               # 끼움 틈 (옆), 바닥은 0.2 띄움

# ---------------------------------------------------------------- 나사·보스 (§3.6)
TOP_SCREW_INSET = 8.0         # ① 상판 나사: 모서리에서 8mm 안쪽
M3_HOLE, M3_CSK_D, M3_CSK_H = 3.4, 6.5, 1.7
CORNER_BOSS_D = 9.0
BASE_BOSS_D = 7.0             # ② 밑판 나사 보스
PCB_BOSS_D = 5.0              # ③ PCB 나사 보스 (M2)

# ---------------------------------------------------------------- 전장품 위치 (예시)
PICO = (51.0, 21.0, 1.0)
PICO_XY = (325.0, 268.5)
USB_X = 273.0
USB_C = (9.0, 7.3, 3.2)       # HRO TYPE-C-31-M-12 대략
