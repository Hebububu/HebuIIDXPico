# out 폴더 규칙

스크립트 출력, 주문 묶음, 작업 기록을 두는 곳이다. 이 파일만 git에 올라가고 나머지는 이 컴퓨터에만 있다.

## 어디에 두나

| 폴더 | 목적 |
|---|---|
| `JLC_batch/`, `JLC_batch.zip` | **지금 주문에 쓰는 묶음.** 항상 하나만 둔다 |
| `housing/` | `cad/housing.py` 등이 만드는 STEP·STL·DXF |
| `pcb_step/` | `cad/pcb_step.py`의 기판 STEP 캐시 |
| `blender/` | `cad/*_blender.py`가 쓰는 장면, 텍스처, 모델 |
| `assembly/` | `cad/assembly_render.py`의 렌더 |
| `pcb/` | `pcb/export_review.py`의 기판 검토 페이지 |
| `smoke/` | `cad/smoke_test.py`의 결과 |
| `renders/` | 공유하거나 다시 볼 완성 이미지 |
| `reference/` | 다시 만들 수 없는 외부 자료: 데이터시트, 견적 |
| `work/<날짜>_<작업>/` | 진행 중인 작업의 임시 파일. 예: `work/2026-12-21_esd-route/` |
| `archive/orders/` | 지난 주문 묶음과 그 제작 과정 |
| `archive/boards/` | 수정 전 보드와 회로도 백업 |
| `archive/pcb-work/` | 끝난 기판 작업: 배선 시도, 검토, 일회용 스크립트 |
| `archive/housing-work/` | 끝난 하우징 작업 |
| `archive/render-work/` | 끝난 렌더 작업 |
| `archive/prompts/` | 지난 세션 시작 프롬프트 |

`housing`부터 `smoke`까지는 스크립트에 경로가 적혀 있다. 이름이나 위치를 바꾸려면 스크립트도 함께 고친다.

## 규칙

1. **최상위에 파일을 만들지 않는다.** `README.md`와 `JLC_batch.zip`만 예외다. 새 폴더도 위 표에 있는 것만 쓴다.
2. **임시 파일은 `work/<날짜>_<작업>/`에 모은다.** 일회용 스크립트, 로그, DRC 결과, 시험용 보드가 모두 해당한다. 스크립트 출력 폴더에 섞지 않는다.
3. **작업이 끝나면** `work`의 폴더를 목적에 맞는 `archive` 아래로 옮긴다. 다시 쓸 스크립트는 `cad/`나 `pcb/`로, 남길 결론은 `docs/`로 옮긴다.
4. **수정 전 백업**은 그 작업 폴더의 `before/`에 둔다. 작업 폴더가 없으면 `archive/boards/<날짜>_<이유>/`에 둔다.
5. **주문 묶음을 갱신할 때**는 이전 폴더와 ZIP을 `archive/orders/JLC_batch_<날짜>`로 먼저 옮긴다. 갱신한 뒤 `SHA256SUMS.txt`를 다시 만들고 ZIP 내용을 보드와 대조한다.
6. **주문에는 `JLC_batch`만 쓴다.** `archive`의 제작 파일은 모두 구버전이다.
7. **파일은 사용자 확인 없이 지우지 않는다.** 옮기기만 한다.
8. **옮기기 전에 참조를 찾는다.** `git grep --untracked "out/이름"`으로 찾아 문서와 코드의 경로를 함께 고친다.
9. 이름은 영문 소문자와 `-`를 쓰고 날짜는 `YYYY-MM-DD`로 적는다. `final`, `new`, `fix2`처럼 내용을 알 수 없는 이름은 쓰지 않는다. 기존 이름은 그대로 둔다.

## 2026-12-23 정리

삭제한 파일은 없다. 이전 경로와 새 경로는 `archive/moves_2026-12-23.csv`에 있다. 계산과 검증 스크립트는 `out/work` 경로로 서로를 부르므로, 다시 돌리려면 경로를 `out/archive/pcb-work`로 바꿔야 한다. `work/2026-12-22_v2-batch`는 지금 주문 묶음을 만든 과정이라 주문이 끝날 때까지 `work`에 둔다.

## 2026-12-21 정리

삭제한 파일은 없다. 이전 경로와 새 경로는 `archive/moves_2026-12-21.csv`에 있다. `archive`의 옛 스크립트에는 예전 경로가 남아 있어 그대로 실행되지 않을 수 있다.
