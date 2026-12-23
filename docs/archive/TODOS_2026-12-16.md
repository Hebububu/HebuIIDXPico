# HebuIIDXPico — TODOS

원작 [whowechina/iidx_pico](https://github.com/whowechina/iidx_pico)를 기반으로 **IIDX Jumbo + MX 핫스왑 키보드** 파생 버전을 만드는 작업 목록.
원작 클론 위치: `C:\Users\Hebu5\Documents\iidx_pico` (커밋 `ca3fdef`, 2026-12-01)

> 라이선스: 원작은 CC-NC. 개인 DIY / 공개 시 원작자(whowechina) 표기 필수, 판매 불가.

---

## 0. 배경 정리 (분석 결과 요약)

### IIDX Jumbo
- Jumbo = **IIDX Pico 키보드 + 확대 턴테이블**. Jumbo 전용 PCB 없음 → Pico PCB / Pico 펌웨어(`Production/Firmware/iidx_pico.uf2`) 공용.
- 크기 비교 (STL 바운딩 박스 실측):

  | 모델 | 디스크 | 턴테이블 베이스 W×D×H | 키보드 베이스 |
  |---|---|---|---|
  | Pico | Ø150 | 177 × 164 × 16 | 183.5 × 163.5 × 7 |
  | **Jumbo** | **Ø218** | **245.7 × 232 × 16** | 183.5 × 163.5 × 7 (Pico와 같음) |

- Jumbo 전용 파일
  - `Production/3DPrint/Turntable Jumbo - Disc(_Flat).stl`
  - `Turntable Jumbo 1P/2P - Base.stl` (베어링 1개)
  - `Turntable Jumbo 2B 1P/2B 2P - Base.stl` (베어링 2개)
  - `Turntable Jumbo 1P/2P - Banner.stl`
  - `Production/AcrylicCut/Turntable Jumbo - Disc.dxf` (3mm 검정 아크릴)
- 시트류는 공용 파일: 1베어링은 `Turntable - *Seat.stl`, 2베어링은 `Turntable 2B - *Seat.stl`
- 베어링: 기본은 61804-2RS 1개, **Jumbo 권장은 6705-2RS 2개를 겹쳐 사용(2B, 흔들림 감소)**
- 원작 상태에는 MX 지원 설계가 없음 (모든 세대가 Kailh Choc 기준, 키보드 베이스 높이 7mm).

### Pico PCB 기준값 (`PCB/Pico/iidx_pico.kicad_pcb`)
- 메인 키 SW1~7 (`SW_Kailh_Choc_HE_IIDX`)
  - 흰 건반 y=144.4, x = 75.82 / 116.82 / 157.82 / 198.82 (간격 41mm)
  - 검은 건반 y=88.4, x = 96.32 / 137.32 / 178.32 (흰 건반 사이 20.5mm 지점, 두 열 간격 56mm)
- AUX: SW8~11 (Choc 1U + LED), SW12/13 (EVQP1K05M 탭트)
- 스태빌라이저: 세로(Y축) 방향, 키 중심 기준 ±12mm, PCB Edge.Cuts 컷아웃 형태
- LED: 키마다 WS2812B-1615 4개(키 중심 기준 ±8.3, ±12mm) 또는 2835 1개(키 중심에서 아래로 4.7mm)
- Hall 관련 부품: SS49E(H1~7, 각 스위치 아래), MUX U4, 기준전압 U5, LDO U6
- 키캡 23 × 40mm, PCB 두께 1.2mm
- 펌웨어 핀 (`firmware/src/board_defs.h`)
  - 버튼 `{8,7,6,5,4,3,2,12,11,10,9,1,0}`, 버튼 LED GPIO13 (`BUTTON_RGB_NUM 11`)
  - 턴테이블 LED GPIO28(보조 22), 턴테이블 센서 I2C GPIO26/27(보조 16/17)

---

## 1. 결정 사항 (작업 전 확정)
- [ ] Hall(HE) 기능 포기 → 기계식 MX 전용 (H1~7, U4, U5, U6 제거) — 권장
- [ ] 스위치 플레이트 사용 (1.5mm) 및 재질 결정: 강철 / 알루미늄 / FR4 / 아크릴
- [ ] 핫스왑 소켓 모델 결정 (예: Kailh CPG151101S11)
- [ ] 키 LED 방식: 스위치 북쪽 역실장 LED 1개(SK6812MINI-E 등) 권장 (1615 4개 방식은 MX 스태빌라이저와 간섭 우려)
- [ ] AUX 4키도 MX로 바꿀지 결정
- [ ] PCB 두께 1.6mm로 변경 (MX 핫스왑 소켓·스태빌라이저 기준)
- [ ] 턴테이블: Jumbo **2B(베어링 2개)** 버전 채택
- [ ] 하우징 가공 방식: 3D 프린트 / 아크릴 적층(레이저 커팅) / CNC 밀링

---

## 2. 개발 환경 세팅
- [x] KiCad 설치 (스키매틱 / PCB / 3D 뷰어) — **KiCad 10.0.8**, 사용자 단위 설치 `%LOCALAPPDATA%\Programs\KiCad\10.0` (2026-12-16)
- [x] AI 에이전트용 KiCad → JLCPCB PCBA 도구 구성 (2026-12-16, 아래 "작업 기록" 참고)
  - [x] `kicad-cli`: ERC/DRC JSON 출력으로 에이전트 검증 루프
  - [x] `pcbparts` MCP (JLC 부품 검색, Basic 필터, 실시간 JLCPCB 재고) — Claude Code user scope 등록
  - [x] Fabrication Toolkit 5.3.1 (Gerber / BOM / CPL 헤드리스 생성)
  - [x] Claude Code 스킬 `kicad-jlc-pcba` + C번호 검사 스크립트 `check_lcsc.py`
  - [ ] Claude Code 재시작 후 `pcbparts` 도구 실제 호출 확인
  - [ ] (선택) KiCad PCM에서 Fabrication Toolkit 재설치 → 툴바 버튼 / 자동 업데이트
- [x] Python 3.12 가상환경 (`uv`, `.venv`, `.python-version`=3.12; 시스템 Python 3.15는 OCP 휠 없음 확인) (2026-12-16)
- [x] build123d 설치 (하우징 Code-CAD: STEP / DXF / STL 출력) (2026-12-16)
- [x] ocp_viewer: 브라우저 기반 독립 3D 뷰어 (작업 중 실시간 확인, VS Code 불필요) (2026-12-16)
- [x] F3D 4.0.1 설치 (STEP/STL/3MF/IGES 확인, `--watch` 자동 갱신, `--output` PNG 렌더) (2026-12-16)
- [ ] LibreCAD 설치 (레이저 커팅용 DXF 확인)
- [x] ezdxf 설치 (DXF 생성 및 검증) (2026-12-16)
- [ ] 선택: FreeCAD (가공 도면 PDF가 필요할 때만)
- [ ] 원작 OnShape 문서를 계정에 복사해서 참조 STEP/DXF를 내보낼 수 있게 준비
  https://cad.onshape.com/documents/ed99bfa5b4aec5d3ea6e6ed6/w/9a87f8b714078597b4ef5e3c/e/2e27bace5a421a921473c027

---

## 3. 풋프린트 라이브러리
- [ ] MX 핫스왑 풋프린트 추가 (`keyswitch-kicad-library`의 `SW_Cherry_MX_1.00u_Hotswap` 계열)
- [ ] MX PCB 마운트 2U 스태빌라이저 풋프린트, **90° 회전 버전** (구멍 위치 ±11.938mm, 구멍 Ø3.988 + Ø3.048)
- [ ] 스위치 + 스태빌라이저 + LED를 묶은 IIDX 전용 복합 풋프린트 `SW_MX_Hotswap_IIDX`
- [ ] 3D 모델(STEP) 연결 (레포의 `3dmodels/SW_Hotswap_Kailh_MX.stp` 활용 가능)

## 4. 스키매틱 수정 (`iidx_pico.kicad_sch`)
- [ ] 메인 스위치 7개(필요하면 AUX 4개 포함)의 풋프린트를 MX 핫스왑으로 교체
- [ ] Hall 관련 부품 삭제 또는 DNP 처리
- [ ] LED 데이터 체인(GPIO13) 순서 재정의
- [ ] **GPIO 배치 유지** → 펌웨어 수정 최소화

## 5. PCB 레이아웃 수정
- [ ] SW1~7(+SW8~11)을 새 풋프린트로 교체, 중심 좌표 유지
- [ ] 기존 Choc 스태빌라이저 Edge.Cuts 컷아웃 삭제
- [ ] MX 스태빌라이저 구멍 배치 (큰 구멍/작은 구멍 방향을 키캡 설계와 일치)
- [ ] LED 재배치
- [ ] 뒷면 배선 전면 재작업 (핫스왑 소켓 영역 회피)
- [ ] 플레이트 고정 구멍 / 스탠드오프 추가
- [ ] 보드 두께 1.6mm 설정, DRC 통과
- [ ] 3D 뷰어로 스태빌라이저 하우징 / LED / 소켓 / Pico 간섭 확인
- [ ] 보드 STEP 내보내기 (하우징 조립 검증용)

## 6. 부품 간섭 실물 확인
- [ ] MX 스태빌라이저 하우징과 LED 배치 간섭 (실물 도면으로 확인)
- [ ] 키캡 폭 23mm에서 스태빌라이저 와이어 노출 여부

## 7. 스위치 플레이트
- [ ] 스위치 구멍 14×14mm, 스태빌라이저 클리어런스, 고정 구멍 포함
- [ ] 두께 1.5mm, DXF 출력 (레이저 커팅 시 커프 보정을 업체에 요청)

## 8. 하우징 설계 (build123d)
프로젝트 구성안:
```
params.py        ← PCB 좌표, 키 간격(41 / 20.5 / 56mm), 판 두께, 공차
plate.py         ← MX 스위치 플레이트 → DXF
case_layers.py   ← 아크릴 적층 레이어 → 레이어별 DXF
case_milled.py   ← 밀링용 일체형 하우징 → STEP
keycap.py        ← MX 스템 키캡 → STL
render.py        ← PNG 렌더 (agent가 이미지로 확인)
check.py         ← 간섭 / 최소 벽 두께 / DXF 닫힌 윤곽 검사
```
- [ ] 키보드 베이스 높이 재설계 (기존 7mm로는 부족, 대략 2배 이상 예상)
- [ ] 패널 재설계 (플레이트 위 덮개 형태, MX 키캡 이동 범위 반영)
- [ ] 1P / 2P / DP 베이스 모두 반영
- [ ] 실리콘 힌지 고리 위치와 높이 조정
- [ ] Jumbo 턴테이블(높이 16mm)과 키보드 높이 맞추기: 턴테이블 베이스를 높이거나 스페이서 사용
- [ ] BOOTSEL 접근 구멍, USB-C 위치 확인
- [ ] PCB STEP을 불러와 조립 상태에서 간섭 검사 (ocp_viewer에서 반투명 / 단면 표시)

### 가공 방식별 출력 포맷
| 방식 | 제출 포맷 | 설계 시 주의 |
|---|---|---|
| 3D 프린트 | STL / 3MF | 원작 방식 그대로 |
| 아크릴 레이저 커팅 | **DXF** (레이어/판 두께별) | 적층 구조로 재설계, 커프 보정 |
| CNC 밀링 | **STEP** + 2D 도면(PDF: 공차, 나사, 표면처리) | 안쪽 모서리 R1 이상(도그본), 언더컷 금지, 세팅 횟수 최소화 |

> STL은 메쉬라서 레이저 커팅·밀링 주문에 부적합. STL을 STEP으로 변환하지 말고 원본(OnShape/build123d)에서 직접 STEP/DXF를 내보낼 것.

## 9. 키캡
- [ ] 크기 23×40mm 유지, MX 십자 스템으로 교체
- [ ] 스태빌라이저 스템 2개를 ±11.938mm 위치에
- [ ] 반투명 레진 출력, LED 디퓨저 구조 유지
- [ ] 키캡 높이와 패널 개구부 정합

## 10. 펌웨어
- [ ] GPIO를 유지했다면 코드 수정 불필요 (`hebtn_init()`이 Hall 유무를 자동 탐지)
- [ ] LED 개수나 순서가 바뀌면 `board_defs.h`의 `BUTTON_RGB_NUM` / `BUTTON_RGB_MAP` 수정 후 빌드
- [ ] 첫 부팅 후 SETUP 모드에서 **턴테이블 LED 개수 설정** (기본 24개; Jumbo는 80 LED/m 기준 약 50~60개로 추정, 최대 start+num ≤ 128)
- [ ] 센서 방향 / PPR / LED 방향 설정

## 11. 턴테이블 (Jumbo 2B)
- [ ] `Turntable Jumbo 2B 1P(또는 2P) - Base.stl` 출력 (프린터 베드 250mm급 이상 필요)
- [ ] `Turntable 2B - Bearing/Magnet/Disc Seat.stl` 출력 (인필 40~60%)
- [ ] 6705-2RS 베어링 2개, 5×2mm 레이디얼 자석, AS5600/MT6701/TMAG5273 센서
- [ ] `Turntable Jumbo - Disc.dxf`로 3mm 검정 아크릴 커팅 주문 (프린트 디스크는 열 변형 위험)
- [ ] WS2812B LED 스트립 80 LED/m 이상, 7선 리본 케이블, 실리콘 튜브 힌지 (내경 25 / 외경 27mm)

## 12. 시제품 및 검증
- [ ] JLCPCB PCBA 준비: 조립할 모든 부품 심볼에 `LCSC` 필드(C번호) 입력, 수동 부품은 Basic 우선, 실장 안 할 부품(핫스왑 소켓 수동 납땜 여부 등)은 DNP
- [ ] `check_lcsc.py`로 회로도 / 생성된 `production/bom.csv` 모두 통과 확인
- [ ] JLCPCB 웹 조립 미리보기에서 부품 방향(특히 하단면·극성 부품) 사람이 확인 후 주문
- [ ] PCB(1.6mm)와 플레이트 소량 주문
- [ ] Pico만 먼저 실장 → 펌웨어 업로드 → 키 / LED / 턴테이블 센서 단계별 테스트
- [ ] 스태빌라이저 윤활, 키 걸림 확인 (원작 v1.2 "sticky" 이슈처럼 스태빌라이저 축 간섭이 없는지)
- [ ] 실제 연주로 키압과 반응 확인

## 13. 문서화
- [ ] BOM 갱신 (MX 스위치, 핫스왑 소켓, 2U PCB 마운트 스태빌라이저 7세트, 플레이트, 키캡, 1.6mm PCB)
- [ ] 원작 크레딧과 CC-NC 라이선스 명시

---

## 리스크
1. **케이스 전면 재설계**: 작업량이 가장 많고, 원작의 얇은 접이식 콘셉트가 사라짐
2. **스태빌라이저와 LED 간섭**: 실물로 검증 필요
3. **Hall 기능 손실**: HE가 필요하면 MX 크기 자석 스위치용으로 처음부터 별도 설계해야 함

## 작업 기록

### 2026-12-16 — KiCad + JLCPCB PCBA 에이전트 도구 구성
- 조사 결론: 거대한 KiCad MCP 하나에 맡기기보다 **kicad-cli(검증·출력) + JLC 부품 검색 MCP + Fabrication Toolkit** 조합이 PCBA 주문까지 가장 안정적 ("1안" 채택).
- 설치 / 위치
  - KiCad 10.0.8: `C:\Users\Hebu5\AppData\Local\Programs\KiCad\10.0` (Program Files 아님)
  - Fabrication Toolkit 5.3.1: `C:\Users\Hebu5\Documents\KiCad\10.0\3rdparty\plugins\com_github_bennymeg_JLC-Plugin-for-KiCad` (PCM 미경유 수동 설치)
  - pcbparts MCP: `https://pcbparts.dev/mcp` (호스팅, 키 불필요. 부품 검색어가 외부로 전송됨)
  - 스킬 / 검사 스크립트: `C:\Users\Hebu5\.claude\skills\kicad-jlc-pcba\` (`SKILL.md`, `check_lcsc.py`)
- 데모 보드(StickHub, 부품 93개)로 전체 흐름 검증: ERC 0 / DRC 0 / 회로도-PCB 불일치 0, Gerber zip·`bom.csv`·`positions.csv` 생성 성공.
- **발견한 문제**: Fabrication Toolkit은 `LCSC` 필드가 없으면 `MPN` 값으로 BOM의 `LCSC Part #`를 채움. 데모에서 커패시터 행에 저항 MPN이 들어감 → 출력 후 `bom.csv` 검사 단계를 스크립트·스킬 규칙에 추가.

### 2026-12-16 — 하우징 모델링 환경 구성
- 설치 / 위치
  - F3D 4.0.1 (winget `f3d-app.f3d`): `C:\Program Files\F3D\bin\f3d.exe`, 사용자 PATH에 추가 (새 터미널부터 `f3d` 명령 사용 가능)
  - uv 0.13.16 (winget `astral-sh.uv`)
  - Python 3.12 프로젝트: 이 폴더의 `pyproject.toml`, `.python-version`, `.venv` (build123d, ocp_viewer, ezdxf)
  - VS Code는 사용하지 않음 → 처음 설치했던 ocp_vscode 패키지와 VS Code 확장(OCP CAD Viewer, Python, Pylance)은 제거하고 독립 뷰어 `ocp_viewer`로 교체
- 검증: `cad/smoke_test.py` → `out/smoke/smoke_plate.{step,stl,dxf}` 생성, F3D로 STEP을 PNG 렌더 성공, ezdxf로 DXF 판독(LINE 16개, 단위 mm). 원작 `PCB/Pico/iidx_pico.step`도 F3D로 정상 렌더.
- 사용법
  - 스크립트 실행: `uv run python cad/<파일>.py`
  - 실시간 뷰어: `uv run python -m ocp_viewer` 실행 후 브라우저에서 http://127.0.0.1:3939/viewer 열기 → 스크립트에서 `from ocp_viewer import show`로 `show(part)`
  - 완성 파일 보기: `f3d out/<파일>.step` (`--watch` 붙이면 다시 내보낼 때 자동 갱신)
  - 에이전트 확인용 렌더: `f3d out/<파일>.step --output=out/<파일>.png --resolution=900,600 --up=+Z`

## 참고
- 원작: https://github.com/whowechina/iidx_pico
- MX 기반 Pico 리듬게임 컨트롤러 예시: https://www.github.com/dj505/PicoFX
- DIY 컨트롤러 목록: https://rhythmconswiki.github.io/controllers/beatmania-iidx/beatmania-iidx/
