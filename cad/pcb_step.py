"""KiCad 보드(pcb/*/*.kicad_pcb)를 부품까지 포함해 하우징 모델에 넣는다.

보드는 하우징 전역 좌표로 그려져 있다 (pcb/gen_layout.py: kx = X, ky = 300 - Y).
kicad-cli가 내보낸 STEP은 X = kx, Y = -ky 이므로 Y에 300을 더하면 하우징 좌표가 된다.

KiCad STEP의 판 몸체는 유전체 두께(1.51, z 0 ~ 1.51)이고 바깥 동박(배선·패드·비아)이 그 위아래 0.035에 붙는다.
윗면 부품은 1.59, 밑면 부품은 -0.08에 앉는다 (동박·마스크·납).
하우징에서는 PCB_T(1.6) 두께 안 가운데에 판과 동박을 두고, 윗면 부품은 PCB 윗면, 밑면 부품은 PCB 밑면에 붙인다.

STEP은 out/pcb_step/에 두고, 보드나 3D 모델(pcb/lib/HebuIIDXPico.3dshapes)이 더 새로우면 다시 내보낸다.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from build123d import Compound, Location, import_step

import params as P

ROOT = Path(__file__).resolve().parent.parent
PCB = ROOT / "pcb"
CACHE = ROOT / "out" / "pcb_step"
KICAD_CLI = Path(os.path.expandvars(r"%LOCALAPPDATA%\Programs\KiCad\10.0\bin\kicad-cli.exe"))
KY0 = 300.0
TOP_SEAT, BOTTOM_SEAT = 1.59, -0.08       # KiCad STEP에서 윗면·밑면 부품이 앉는 높이
SOURCE = {"main": "main_v2"}               # 메인은 pcb/main_v2 보드를 쓴다 (pcb/main은 예전 배선)
OPTIONS = ["--subst-models", "--include-tracks", "--include-pads"]     # 바깥 동박: 배선·패드·비아 (GND 면 제외)
# 메인 PCB는 아트(검은 마스크 + 노출 금 + 흰 실크)까지 보이게: 붓기·실크·마스크 면을 함께 내보낸다.
# 마스크가 판을 덮고, 마스크를 연 곳(금 아트·패드·QR)에서만 금색 동박이 보인다 (pcb/art.py)
EXTRA = {"main": ["--include-zones", "--include-silkscreen", "--include-soldermask"]}


def _options(board):
    return OPTIONS + EXTRA.get(board, [])


def _step(board: str) -> Path:
    name = SOURCE.get(board, board)
    src = PCB / name / f"HebuIIDXPico_{name}.kicad_pcb"
    want = " ".join([src.name, *_options(board)])
    out = CACHE / f"{board}.step"
    stamp = out.with_suffix(".options")             # 보드 파일이나 옵션이 바뀌어도 다시 내보낸다
    deps = [src, *(PCB / "lib" / "HebuIIDXPico.3dshapes").glob("*.step")]
    if (out.exists() and out.stat().st_mtime >= max(d.stat().st_mtime for d in deps)
            and stamp.exists() and stamp.read_text() == want):
        return out
    if not KICAD_CLI.exists():
        if out.exists():
            print(f"kicad-cli 없음: 예전 {out.name} 사용")
            return out
        raise SystemExit(f"kicad-cli 없음 ({KICAD_CLI}): {board} 보드 STEP을 만들 수 없음")
    CACHE.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([str(KICAD_CLI), "pcb", "export", "step", *_options(board), "--force", "-o", str(out), str(src)],
                       capture_output=True, text=True)
    missing = [ln for ln in (r.stdout + r.stderr).splitlines() if "Could not add 3D model" in ln]
    if r.returncode or not out.exists():
        raise SystemExit(f"{board} STEP 내보내기 실패:\n{r.stdout}\n{r.stderr}")
    if missing:
        print(f"{board}: 3D 모델 없는 부품 {len(missing)}개 →", "; ".join(missing[:4]))
    stamp.write_text(want)
    print(f"{board}: STEP 내보냄 → {out.relative_to(ROOT)}")
    return out


COPPER = ("_copper", "_pad", "_via")


def board(board: str, z_bottom: float, groups: dict[str, str], other: str | None, top_other: str | None = None):
    """보드 하나 → [(이름, 모양)]. 판, 동박("동박"), 부품 무리 순.
    groups: STEP 부품 이름의 앞부분 → 하우징 부품 이름. other: 나머지 부품을 모을 이름 (None이면 버림).
    top_other: 윗면의 나머지 부품 이름 (None이면 other와 같이)."""
    step = import_step(_step(board))
    plate = None
    found: dict[str, list] = {}
    core = z_bottom + (P.PCB_T - 1.51) / 2          # 판 몸체 z 0 → 여기
    for child in step.children:
        name = child.label or ""
        if name.endswith("_PCB"):
            plate = child.moved(Location((0, KY0, core)))
            continue
        if name.endswith(COPPER):
            found.setdefault("동박", []).append(child.moved(Location((0, KY0, core))))
            continue
        if name.endswith(("_soldermask", "_silkscreen")):
            key = "마스크" if name.endswith("_soldermask") else "실크"
            found.setdefault(key, []).append(child.moved(Location((0, KY0, core))))
            continue
        top = child.bounding_box(optimal=False).min.Z > TOP_SEAT - 0.05
        dz = z_bottom + (P.PCB_T - TOP_SEAT if top else -BOTTOM_SEAT)
        key = next((v for k, v in groups.items() if name.startswith(k)), top_other if top and top_other else other)
        if key:
            found.setdefault(key, []).append(child.moved(Location((0, KY0, dz))))
    if plate is None:
        raise SystemExit(f"{board} STEP에 판 몸체가 없음")
    order = list(dict.fromkeys(["동박", "마스크", "실크", *([top_other] if top_other else []), *groups.values(), *([other] if other else [])]))
    return [("판", plate)] + [(k, Compound(children=found[k])) for k in order if k in found]
