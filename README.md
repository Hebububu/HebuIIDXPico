# HebuIIDXPico

[whowechina/iidx_pico](https://github.com/whowechina/iidx_pico)를 바탕으로 만드는 IIDX 컨트롤러다. 아케이드 치수에 MX 핫스왑 키를 쓰고, 턴테이블 유닛과 키 유닛을 분리해 1P와 2P를 바꿀 수 있다.

**상태: 시제품 주문 전.** 전기 검증과 제작 파일 준비는 끝났지만 실물로 확인한 적은 없다. 주문 전에 풀어야 할 조건은 [주문 안내](docs/JLC_BATCH.md)에 있다.

## 먼저 볼 문서

| 문서 | 내용 |
|---|---|
| [docs/JLC_BATCH.md](docs/JLC_BATCH.md) | 현행 주문 파일, 수량, 제작 조건, 수령 검사 |
| [TODOS.md](TODOS.md) | 남은 일 |
| [HARDWARES.md](HARDWARES.md) | 구조, 치수, 핀 배치, 부품. 이전 설계 기록도 함께 있다 |
| [docs/V2_VERIFY.md](docs/V2_VERIFY.md) | 메인 PCB v2 검증 결과 |
| [docs/SIM_REVIEW.md](docs/SIM_REVIEW.md) · [SIM_AUDIT.md](docs/SIM_AUDIT.md) | 신호·전원 계산과 그 감사, 첫 기판에서 잴 것 |
| [docs/LED_RING_REVIEW.md](docs/LED_RING_REVIEW.md) · [POGO_REVIEW.md](docs/POGO_REVIEW.md) | LED 링과 포고 핀 검토 |
| [docs/RP2040_PINCHECK.md](docs/RP2040_PINCHECK.md) | RP2040 핀 대조표 |

[docs/archive](docs/archive)에는 지난 검토와 예전 주문 기록이 있다. 지금 설계와 다를 수 있다.

## 폴더

| 폴더 | 내용 |
|---|---|
| `pcb/main_v2` | **현행 메인 PCB** (4층, RP2040 직접 실장) |
| `pcb/tt_pad`, `pcb/tt_sensor` | 턴테이블 패드 보드, 센서 보드 |
| `pcb/main` | 예전 배선. `main_v2/route_v2.py`가 원본으로 읽으므로 지우지 않는다. 주문하지 않는다 |
| `pcb/lib` | 심볼, 풋프린트, 3D 모델, 글꼴 |
| `cad` | 하우징 모델과 검사, 렌더 스크립트 (build123d, Blender) |
| `out` | 출력물과 작업 기록. git에는 [규칙](out/README.md)만 올라간다 |

## 자주 쓰는 명령

KiCad 10과 [uv](https://docs.astral.sh/uv/)가 필요하다. Windows에서만 써 봤다.

```powershell
uv run python cad/housing.py
uv run --with manifold3d python cad/check_housing.py
python pcb/export_review.py --open
```

순서대로 하우징 내보내기, 하우징 간섭 검사, 회로도와 기판 검토 페이지 만들기다.

## 크레딧과 이용 조건

- 원작은 whowechina의 [iidx_pico](https://github.com/whowechina/iidx_pico)이며 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)으로 공개되어 있다. 원작을 바탕으로 한 부분에는 이 조건이 적용된다. 원작자를 표시해야 하고 상업적으로 쓸 수 없다.
- 실크 글꼴 Arvo는 [SIL Open Font License](pcb/lib/fonts/OFL-Arvo.txt)를 따른다.
- beatmania IIDX는 Konami의 상표다. 이 프로젝트는 Konami와 관련이 없다.
