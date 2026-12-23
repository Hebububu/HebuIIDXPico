# 남은 일

2026-12-23에 현행 설계(`pcb/main_v2`) 기준으로 다시 추렸다. 예전 목록과 도구 설치 기록은 [docs/archive/TODOS_2026-12-16.md](docs/archive/TODOS_2026-12-16.md)에 있다.

## 1. 주문 전

근거와 자세한 조건은 [주문 안내](docs/JLC_BATCH.md)에 있다.

- [ ] LED 링 입력 연결 방식과 하네스 2종 확정 ([검토](docs/LED_RING_REVIEW.md))
- [ ] 포고 핀 스루홀 조립과 지그 승인 문의. 기판당 32개를 쓰므로 재고도 다시 확인
- [ ] 작은 두 보드의 공정 레일과 분리 방식 확인
- [ ] U1 바닥 패드 비아 메움 옵션과 추가 비용 확인
- [ ] JLC 미리보기에서 부품 방향 확인. 미리보기로 본 적 없는 부품은 [V2_VERIFY §4](docs/V2_VERIFY.md)에 있다
- [ ] 최소 수량으로 주문

## 2. 펌웨어

원작 `iidx_pico/firmware`를 고친다. 자세한 내용은 [HARDWARES.md §6](HARDWARES.md)에 있다.

- [ ] **링 밝기 상한.** 넣기 전에는 링을 흰색 최대로 켜지 않는다. 부하 스위치 기준 0.5 A 이하, USB 500 mA를 지키려면 약 0.15 A ([SIM_REVIEW §1](docs/SIM_REVIEW.md))
- [ ] USB 신고 전류. 원작은 100 mA로 신고한다. 실제 전류 예산에 맞춘다
- [ ] Hall 경로(`hebtn_init`) 끄기. 필수
- [ ] I2C 버스 복구, 각도 타당성 필터, TMAG5273 오류 확인, 오류 계수기
- [ ] 부트로더 진입(`reset_usb_boot`) 확인
- [ ] 크리스털 기동 대기 `PICO_XOSC_STARTUP_DELAY_MULTIPLIER=64`로 빌드 ([V2_VERIFY §7](docs/V2_VERIFY.md))

## 3. 첫 기판

합격 기준은 [SIM_REVIEW §6](docs/SIM_REVIEW.md)에 있다.

- [ ] 전원을 넣기 전에 전원 레일 단락 확인
- [ ] USB 인식과 소비 전류 확인. 링은 분리한 상태에서 시작
- [ ] 링 LED와 키 LED 파형, I2C, 버튼 간섭, DET 문턱 측정
- [ ] 나쁜 케이블로 포트를 켤 때 VBUS와 +5V를 함께 측정
- [ ] 링 상한 밝기로 10분 켜고 부하 스위치 온도 측정
- [ ] 차가울 때와 따뜻할 때 각각 50번 이상 전원을 넣어 USB 인식 확인

## 4. 기구

- [ ] 수령 검사와 가조립 ([주문 안내](docs/JLC_BATCH.md)의 "수령 검사")
- [ ] 스위치, 산와 버튼, 포고 압축량 실측 후 `cad/params.py`에 반영
- [ ] 격렬한 플레이 중 포고 순간 끊김과 I2C 오류 확인
- [ ] 그 밖의 미확정 항목은 [HARDWARES.md §4.2와 §9](HARDWARES.md)에서 확인
