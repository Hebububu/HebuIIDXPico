"""조립 순서 영상 (MP4) + 완성 대표 이미지 (PNG).

부품이 위에서 내려와 차례로 끼워지고, 키 유닛은 옆에서 조립된 뒤 턴테이블 유닛의 턱 위로
내려와 결합한다. 마지막에 한 바퀴 둘러본다. 형상·색은 cad/housing.py의 부품 목록을 그대로 쓴다.
순서는 실제로 할 수 있는 효율적인 순서를 따른다 (아래 TT_STEPS 위 설명). 다른 순서로 조립해도 된다 (HARDWARES.md §3.10).

실행: uv run python cad/assembly_video.py            # out/housing/assembly.mp4, assembly_hero.png
      uv run python cad/assembly_video.py --fast     # 저해상도·짧은 미리보기
"""
from __future__ import annotations

import argparse
import math
import tempfile
from pathlib import Path

import numpy as np
import pyvista as pv
from build123d import export_stl

import housing as H

OUT = Path(__file__).resolve().parent.parent / "out" / "housing"
FONT = "C:/Windows/Fonts/malgun.ttf"

# (자막, [부품 이름 또는 (부품 이름, -1)]) — 이름은 housing.build_*_unit()의 이름과 같아야 한다.
# -1은 아래에서 올라오는 부품 (밑에서 박는 나사, 밑에서 넣는 부품, 밑판 밑에 붙이는 발).
#
# 효율적인 순서 (HARDWARES.md §3.10: 순서는 자유, 튼튼하게 체결되는 순서면 된다)
# - 뒤집어서 작업해도 되지만, 이 순서는 뒤집을 필요가 없어 가장 짧다: 받침 블록 위에 바로 세워 두고
#   바닥 나사를 아래에서 박는다 → 케이스 윗면에서 떨어뜨려 넣은 너트(②·③·손나사)를 따로 막아 둘 필요가 없다.
# - 압입·접착 부품(다웰핀, 인서트, 자석)과 회전부 묶음은 먼저 따로 만들어 접착제를 굳힌다.
# - 키 유닛: 밑판 → PCB(위치 기준 기둥에 끼우고 ③) → 틀(위에서, ②) → 시트·상판(①) → 버튼(눌러 꽂음) → 스위치 → 키캡.
#   스태빌은 PCB를 올리기 전에 PCB에 나사로 고정한다.
TT_STEPS = [
    ("턴테이블 밑판 15mm + 턱: 다웰핀 Ø6 압입·접착 · 이음 자석 (N이 위) · 실리콘 발",
     ["(a) 밑판 + 턱", "정렬 다웰핀 Ø6×20 ×2", "자석 ×2", ("실리콘 발 ×4 (턴테이블)", -1)]),
    ("받침 기둥 (인서트 압입) + 센서 보드 · 플랜지 육각 포켓에 너트 → 바닥에서 렌치볼트 (가조임)",
     ["받침 기둥", "받침 기둥 인서트 ×4", "센서 보드 TMAG5273", "센서 보드 동박", "센서 보드 부품", "받침 기둥 너트 M3 ×4", ("받침 기둥 나사 ×4", -1)]),
    ("패드 보드 밑면 JST-SH 4핀·3핀 연결 → 턱 홈에 M2 ×2 · 센서·LED 쪽 JST-SH 커넥터",
     ["패드 보드 2x8", "패드 보드 JST-SH", "패드 보드 동박 (포고 대상 패드)", "7선 리본 케이블 (센서 4 + LED 3)", "패드 보드 나사 M2 ×2", "JST-SH 커넥터 (센서 4P · LED 3P)"]),
    ("상부 케이스 (M4 인서트 미리 압입): 기둥 구멍에 맞춰 내림 · ② 너트 (위에서) · ② 렌치볼트 (아래에서) · 기둥 볼트 본조임",
     [("① 인서트 M4 ×4", -1), "(b) 상부 케이스", "② 너트 M3 (턴테이블)", ("② 밑판 나사 ×11", -1)]),
    ("받침 선반 (인서트 압입) + LED 링: 위치 잡기 턱을 케이스 홈에 · 아래에서 렌치볼트",
     ["LED 링", "받침 선반 인서트 ×4", "받침 선반 Ø254", ("받침 선반 나사 ×4", -1)]),
    ("회전부 묶음 (베어링 시트 + 6705-2RS ×2 + 자석 시트 (자석·너트 접착) + 원반 시트) → 기둥에 M3×12 ×4",
     ["베어링 시트 (원작 2B)", "6705-2RS 25×32×4 ×2", "자석 시트 (원작 2B)", "자석 5×2", "원반 너트 M3 ×4",
      "원반 시트 (원작 2B)", "베어링 시트 나사 ×4"]),
    ("원반 Ø220 (3mm 검정 아크릴) + M3×12 버튼 ×4", ["원반 Ø220 (검정 아크릴)", "원반 나사 M3×12 버튼 ×4"]),
    ("스킨 + 아크릴 상판 5mm + 나일론 와셔 · ① M4 버튼머리 ×4",
     ["스킨 (턴테이블)", "(c) 아크릴 상판", "① 나일론 와셔 ×4", "① 상판 볼트 ×4"]),
]
KEY_STEPS = [
    ("키 밑판 (발 부착): 소켓 받침 PORON 패드 + 흡음 폼",
     ["(a) 밑판", ("실리콘 발 ×4 (키)", -1), "소켓 받침 PORON 패드", "PCB 밑 흡음 폼"]),
    ("메인 PCB (2U 스태빌 나사 고정) → 위치 기준 기둥 2개에 끼움 · ③ 와셔 + 너트 ×4 · 바닥에서 ③ M3×16 ×4",
     ["메인 PCB 1.6", "메인 PCB 동박 (배선·패드·비아·금 아트)", "메인 PCB 솔더마스크 (검정)", "메인 PCB 실크 (흰색)", "RP2040 회로", "USB-C",
      "핫스왑 소켓", "포고 2x8 ×2", "키 LED SK6812MINI-E ×11", "택트 스위치 ×3", "PCB 밑면 수동 부품·IC", "2U 스태빌 ×7",
      "③ 나일론 와셔 ×4", "③ 너트 M3 ×4", ("③ PCB 볼트 ×4", -1), "포고 백업 탄성 패드 ×4"]),
    ("틀 (M4 인서트 · 이음 자석 접착, 부싱은 자리에만) → PCB 위로 내림 · ② · 손나사 너트는 위에서 · ② 렌치볼트 ×12는 바닥에서",
     [("① 인서트 M4 ×4", -1), ("이음 자석 ×4 (키 유닛)", -1), ("정렬 핀 부싱 ×4", -1), "(b) 상부 케이스 (틀)",
      "② 너트 M3 (키)", "손나사 너트 M3 ×4", ("② 밑판 나사 ×12", -1)]),
    ("빈 끝 받침 + 손나사 ×2 (아래에서)", [("빈 끝 받침 (제안)", -1), ("빈 끝 받침 손나사 ×2", -1)]),
    ("투명 시트 (또는 스킨) + 아크릴 상판 5mm + 나일론 와셔 · ① M4 버튼머리 ×4 (버튼을 꽂은 뒤 본조임)",
     ["투명 시트 또는 스킨 (키)", "(c) 아크릴 상판", "① 나일론 와셔 ×4", "① 상판 볼트 ×4"]),
    ("버튼 유닛 ×11 (우물 안에 행정 정지 패드를 먼저 붙임): 위에서 눌러 꽂으면 걸쇠가 상판 밑에 걸린다",
     ["버튼 유닛 ×11 (PA12 검정)", "행정 정지 패드 (메인)", "행정 정지 패드 (보조)"]),
    ("MX 스위치 ×11 (버튼 안으로, 핀이 PCB 소켓에)", ["MX 스위치 ×11"]),
    ("키캡 ×7 + 보조 키캡 ×4", ["키캡 ×7 (8001)", "보조 키캡 ×4"]),
]
JOIN_PARTS = [("결합 손나사 ×2", -1)]   # 결합 뒤 밑에서 조임 (키 유닛 목록에 있음)


def entries(names):
    return [(n, 1) if isinstance(n, str) else n for n in names]


KEY_OFFSET = np.array([170.0, 0.0, 0.0])   # 키 유닛을 조립하는 자리 (옆)
DROP = 70.0                                # 부품이 떨어지기 시작하는 높이
DROP_FASTENER = 35.0                       # 체결 부품이 떨어지기(올라오기) 시작하는 거리
# 이름에 이 말이 들어간 부품은 하나씩 차례로 끼운다 (나사·볼트는 돌면서 들어감)
FASTENER_WORDS = ("나사", "볼트", "너트", "인서트", "와셔")
SPIN_WORDS = ("나사", "볼트")
SPIN_TURNS = 3.0                           # 나사가 들어가며 도는 바퀴 수


def is_fastener(name: str) -> bool:
    return any(w in name for w in FASTENER_WORDS)


def ease(t: float) -> float:
    t = min(max(t, 0.0), 1.0)
    return 1 - (1 - t) ** 3


def load_parts(tmp: Path):
    """housing의 부품 → PyVista 메시. 반환: {(unit, name): ([mesh, ...], rgb, alpha)}
    체결 부품은 개수만큼 메시를 나눠 하나씩 움직일 수 있게 한다."""
    parts = {}
    for unit, items in (("tt", H.build_turntable_unit()), ("key", H.build_key_unit())):
        for i, (name, shape, rgb, alpha, *_rest) in enumerate(items):
            pieces = shape.solids() if is_fastener(name) else [shape]
            meshes = []
            for k, piece in enumerate(pieces):
                f = tmp / f"{unit}_{i}_{k}.stl"
                export_stl(piece, str(f), tolerance=0.05, angular_tolerance=0.2)
                meshes.append(pv.read(str(f)))
            parts[(unit, name)] = (meshes, rgb, alpha)
    return parts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true", help="저해상도·짧게 (확인용)")
    a = ap.parse_args()
    fps = 15 if a.fast else 30
    size = (960, 540) if a.fast else (1920, 1080)
    # 움직임은 빠르게, 단계마다 머무는 시간은 길게 (자막을 읽고 결과를 볼 수 있게)
    # 단계 시작 전 자막만 보임 / 큰 부품 움직임 / 단계 뒤 멈춤 / 체결 부품 하나 / 그 뒤 멈춤 / 결합 / 둘러보기 (초)
    t_lead, t_step, t_hold, t_fast, t_fast_hold, t_join, t_orbit = (
        (0.3, 0.5, 0.6, 0.15, 0.02, 1.5, 3.0) if a.fast else (1.0, 1.0, 2.0, 0.3, 0.05, 3.0, 6.0))

    with tempfile.TemporaryDirectory() as td:
        print("부품 메시 생성 중...")
        parts = load_parts(Path(td))

    pl = pv.Plotter(off_screen=True, window_size=size)
    pl.set_background("#1e2228", top="#4a5262")
    pl.enable_depth_peeling(12)
    pl.enable_anti_aliasing("ssaa")
    actors = {}                                       # (unit, name) → [actor, ...]
    for key, (meshes, rgb, alpha) in parts.items():
        acts = []
        for mesh in meshes:
            act = pl.add_mesh(mesh, color=rgb, opacity=alpha, smooth_shading=True,
                              split_sharp_edges=True, feature_angle=30,      # 평면·모서리 음영 얼룩 방지
                              specular=0.3, specular_power=20)
            act.SetVisibility(False)
            act.SetOrigin(*mesh.center)               # 나사가 제자리에서 돌도록 회전 중심 = 메시 중심
            acts.append(act)
        actors[key] = acts
    caption = pl.add_text("", position="upper_left", font_size=16, color="white", font_file=FONT)
    pl.add_text("HebuIIDXPico — 조립 순서 (1P)", position="lower_right", font_size=10,
                color="#c8ccd4", font_file=FONT)

    def set_caption(text):
        if hasattr(caption, "SetInput"):
            caption.SetInput(text)
        else:
            caption.SetText(2, text)

    # 카메라: 두 유닛 + 옆에서 조립 중인 키 유닛이 모두 보이는 비스듬한 위쪽 시점
    focus_build = np.array([215.0, 142.5, 10.0])     # 옆에서 키 유닛을 조립하는 동안
    focus_done = np.array([128.0, 142.5, 10.0])      # 결합 후 완성품 가운데
    dist_build, dist_done = 900.0, 760.0
    cam_dir = np.array([-0.30, -1.0, 0.85]); cam_dir /= np.linalg.norm(cam_dir)
    focus, dist = focus_build.copy(), dist_build

    def place_camera(azimuth_deg=0.0):
        a_ = math.radians(azimuth_deg)
        d = cam_dir.copy()
        d[0], d[1] = d[0] * math.cos(a_) - d[1] * math.sin(a_), d[0] * math.sin(a_) + d[1] * math.cos(a_)
        pl.camera.position = tuple(focus + d * dist)
        pl.camera.focal_point = tuple(focus)
        pl.camera.up = (0, 0, 1)
        pl.camera.view_angle = 30
        # 깊이 범위를 장면에 맞게 고정 (부품이 숨겨진 첫 프레임 기준으로 자동 설정되면 범위가 너무 넓어
        # 2~3mm 떨어진 원반·시트 면을 구분하지 못해 얼룩이 생긴다)
        pl.camera.clipping_range = (dist - 550, dist + 550)

    place_camera()
    movie = OUT / ("assembly_preview.mp4" if a.fast else "assembly.mp4")
    OUT.mkdir(parents=True, exist_ok=True)
    tmp_movie = movie.with_name(movie.stem + "_rendering.mp4")   # 플레이어가 기존 파일을 잡고 있어도 렌더되게
    pl.open_movie(str(tmp_movie), framerate=fps, quality=8, macro_block_size=2)

    steps = [("tt", c, entries(n)) for c, n in TT_STEPS] + [("key", c, entries(n)) for c, n in KEY_STEPS]
    used = {(u, n) for u, _, es in steps for n, _ in es} | {("key", n) for n, _ in JOIN_PARTS}
    missing = sorted(set(actors) - used)
    assert not missing, f"영상 단계에 빠진 부품: {missing}"
    total = len(steps) + 1
    key_pos = KEY_OFFSET.copy()
    n_lead, n_drop, n_hold = int(t_lead * fps), int(t_step * fps), int(t_hold * fps)
    n_fast, n_fast_hold = max(int(t_fast * fps), 2), int(t_fast_hold * fps)

    def key_actors():
        return [act for (u, _), acts in actors.items() if u == "key" for act in acts]

    def drop_in(acts_signs, base):
        """큰 부품: 한꺼번에 내려온다 (sign −1은 아래에서 올라옴)."""
        if not acts_signs:
            return
        for f in range(n_drop + n_fast_hold):
            z = DROP * (1 - ease(f / n_drop))
            for act, sign in acts_signs:
                act.SetVisibility(True)
                act.SetPosition(*(base + [0, 0, sign * z]))
            pl.write_frame()

    def fasten(name, acts, sign, base):
        """체결 부품: 하나씩 차례로 끼운다. 나사·볼트는 돌면서 들어간다."""
        spin = any(w in name for w in SPIN_WORDS)
        for act in acts:
            act.SetVisibility(True)
            for f in range(n_fast + n_fast_hold):
                t = min(f / n_fast, 1.0)
                act.SetPosition(*(base + [0, 0, sign * DROP_FASTENER * (1 - ease(t))]))
                if spin:
                    act.SetOrientation(0, 0, -360.0 * SPIN_TURNS * ease(t))
                pl.write_frame()
            act.SetOrientation(0, 0, 0)

    def play(unit, es, base):
        """단계 안의 부품을 목록 순서대로: 이어진 큰 부품은 함께, 체결 부품은 하나씩."""
        batch = []
        for n, sign in es:
            if is_fastener(n):
                drop_in(batch, base)
                batch = []
                fasten(n, actors[(unit, n)], sign, base)
            else:
                batch += [(act, sign) for act in actors[(unit, n)]]
        drop_in(batch, base)
        for _ in range(n_hold):
            pl.write_frame()

    for i, (unit, cap, es) in enumerate(steps, 1):
        set_caption(f"{i}/{total}  {cap}")
        for _ in range(n_lead):
            pl.write_frame()
        play(unit, es, key_pos if unit == "key" else np.zeros(3))

    # 결합: 키 유닛을 들어 올려 옮긴 뒤 턱 위로 내려놓고, 밑에서 손나사 2개를 조인다
    set_caption(f"{total}/{total}  결합: 립을 턱 위에 내려놓고 바닥 손나사 2개 (처음 한 번은 부싱을 다웰핀에 끼운 채 에폭시 맞춤 접착)")
    n1, n2 = int(t_join * 0.65 * fps), int(t_join * 0.35 * fps)
    lift = 30.0
    for f in range(n1):
        t = ease(f / n1)
        focus[:] = focus_build * (1 - t) + focus_done * t
        dist = dist_build * (1 - t) + dist_done * t
        place_camera()
        p = KEY_OFFSET * (1 - t) + np.array([0, 0, lift]) * min(1.0, 3 * t)
        for act in key_actors():
            act.SetPosition(*p)
        pl.write_frame()
    for f in range(n2):
        p = np.array([0, 0, lift * (1 - ease(f / n2))])
        for act in key_actors():
            act.SetPosition(*p)
        pl.write_frame()
    play("key", JOIN_PARTS, np.zeros(3))

    # 완성 대표 이미지 (영상과 같은 시점, 자막 없이)
    set_caption("")
    pl.render()
    hero = OUT / ("assembly_hero_preview.png" if a.fast else "assembly_hero.png")
    pl.screenshot(str(hero))

    # 둘러보기
    set_caption("완성 — 턴테이블 유닛 + 키 유닛 (1P)")
    n_orbit = int(t_orbit * fps)
    for f in range(n_orbit):
        place_camera(-70 * math.sin(math.pi * f / n_orbit))
        pl.write_frame()
    pl.close()
    try:
        tmp_movie.replace(movie)
    except PermissionError:
        import time
        movie = movie.with_name(f"{movie.stem}_{time.strftime('%H%M%S')}.mp4")
        tmp_movie.replace(movie)
        print("기존 영상 파일이 열려 있어 새 이름으로 저장함")
    print("written:", movie, hero)


if __name__ == "__main__":
    main()
