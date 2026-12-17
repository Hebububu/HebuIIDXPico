"""조립 순서 영상 (MP4) + 완성 대표 이미지 (PNG).

부품이 위에서 내려와 차례로 끼워지고, 키 유닛은 옆에서 조립된 뒤 턴테이블 유닛의 턱 위로
내려와 결합한다. 마지막에 한 바퀴 둘러본다. 형상·색은 cad/housing.py의 부품 목록을 그대로 쓴다.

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
# -1은 아래에서 올라오는 부품 (밑에서 박는 나사, 밑판 밑에 붙이는 발).
TT_STEPS = [
    ("턴테이블 통짜 밑판 15mm + 턱 (스타디움 정렬 핀 · 이음 자석 · 패드 보드)",
     ["(a) 밑판 + 턱", "패드 보드 2x8", "정렬 핀 스타디움 4×10 ×2", "자석 ×2"]),
    ("받침 기둥 + 센서 보드 AS5600 + 인서트 · 기둥 고정 렌치볼트 (밑에서) · 너트",
     ["받침 기둥", "받침 기둥 인서트 ×4", "센서 보드 AS5600", "받침 기둥 너트 M3 ×4", ("받침 기둥 나사 ×4", -1)]),
    ("7선 리본 케이블 (센서 4 + LED 3) → 턱의 패드 보드", ["7선 리본 케이블 (센서 4 + LED 3)"]),
    ("상부 케이스 (내부 채움, 밑판 단차에 끼움) + ① M4 너트 (밑에서) · ② 너트 (위에서) · ② 밑판 렌치볼트 (밑에서)",
     [("① 너트 M4 ×4", -1), "(b) 상부 케이스", "② 너트 M3 (턴테이블)", ("② 밑판 나사 ×11", -1)]),
    ("받침 선반 Ø260 + LED 링 + 인서트 · 고정 렌치볼트 (밑에서)",
     ["LED 링", "받침 선반 인서트 ×4", "받침 선반 Ø260", ("받침 선반 나사 ×4", -1)]),
    ("베어링 시트 (원작 Jumbo 2B) + M3×12 버튼 ×4", ["베어링 시트 (원작 2B)", "베어링 시트 나사 ×4"]),
    ("회전부: 자석 시트 (자석 5×2 · M3 너트) + 6705-2RS ×2 + 원반 시트",
     ["자석 시트 (원작 2B)", "자석 5×2", "원반 너트 M3 ×4", "6705-2RS 25×32×4 ×2", "원반 시트 (원작 2B)",
      ]),
    ("원반 Ø220 (3mm 검정 아크릴) + M3×12 버튼 ×4", ["원반 Ø220 (검정 아크릴)", "원반 나사 M3×12 버튼 ×4"]),
    ("스킨 시트", ["스킨 (턴테이블)"]),
    ("아크릴 상판 5mm (45° 모따기) + ① 상판 볼트 M4 ×4 (버튼머리, 육각 렌치)", ["(c) 아크릴 상판", "① 상판 볼트 ×4"]),
    ("실리콘 발 ×4 (밑면)", [("실리콘 발 ×4 (턴테이블)", -1)]),
]
KEY_STEPS = [
    ("키 유닛 통짜 밑판 15mm + 빈 끝 받침 + 실리콘 발 ×4 + PCB 밑 흡음 폼",
     ["(a) 밑판", "빈 끝 받침 (제안)", ("실리콘 발 ×4 (키)", -1), "PCB 밑 흡음 폼"]),
    ("메인 PCB (Pico · USB-C · 핫스왑 소켓 · 포고 2×8) + ③ PCB 볼트 M3×8 (밑에서)",
     ["메인 PCB 1.6", "Pico", "USB-C", "핫스왑 소켓", "포고 2x8 ×2", ("③ PCB 볼트 ×6", -1)]),
    ("MX 스위치 ×11 + 2U 스태빌라이저 ×7", ["MX 스위치 ×11", "2U 스태빌 ×7"]),
    ("상부 케이스 + 베젤 + 이음 자석 ×4 · ① M4 너트 (밑에서) · ②·손나사 너트 (위에서)",
     ["이음 자석 ×4 (키 유닛)", ("① 너트 M4 ×4", -1), "(b) 상부 케이스 + 베젤", "② 너트 M3 (키)", "③ 너트 M3 ×6", "손나사 너트 M3 ×4"]),
    ("② 밑판 렌치볼트 ×11 + 빈 끝 받침 손나사 ×2 (밑에서)",
     [("② 밑판 나사 ×11", -1), ("빈 끝 받침 손나사 ×2", -1)]),
    ("스킨 시트", ["스킨 (키)"]),
    ("아크릴 상판 5mm + ① 상판 볼트 M4 ×4", ["(c) 아크릴 상판", "① 상판 볼트 ×4"]),
    ("키캡 ×7 + 보조 키캡 ×4", ["키캡 ×7 (8001)", "보조 키캡 ×4"]),
]
JOIN_PARTS = [("결합 손나사 ×2", -1)]   # 결합 뒤 밑에서 조임 (키 유닛 목록에 있음)


def entries(names):
    return [(n, 1) if isinstance(n, str) else n for n in names]


KEY_OFFSET = np.array([170.0, 0.0, 0.0])   # 키 유닛을 조립하는 자리 (옆)
DROP = 70.0                                # 부품이 떨어지기 시작하는 높이


def ease(t: float) -> float:
    t = min(max(t, 0.0), 1.0)
    return 1 - (1 - t) ** 3


def load_parts(tmp: Path):
    """housing의 부품 → PyVista 메시. 반환: {(unit, name): (mesh, rgb, alpha)}"""
    parts = {}
    for unit, items in (("tt", H.build_turntable_unit()), ("key", H.build_key_unit())):
        for i, (name, shape, rgb, alpha, *_rest) in enumerate(items):
            f = tmp / f"{unit}_{i}.stl"
            export_stl(shape, str(f), tolerance=0.05, angular_tolerance=0.2)
            parts[(unit, name)] = (pv.read(str(f)), rgb, alpha)
    return parts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true", help="저해상도·짧게 (확인용)")
    a = ap.parse_args()
    fps = 15 if a.fast else 30
    size = (960, 540) if a.fast else (1920, 1080)
    t_step, t_hold, t_join, t_orbit = (0.5, 0.15, 1.5, 2.0) if a.fast else (1.0, 0.35, 3.0, 6.0)

    with tempfile.TemporaryDirectory() as td:
        print("부품 메시 생성 중...")
        parts = load_parts(Path(td))

    pl = pv.Plotter(off_screen=True, window_size=size)
    pl.set_background("#1e2228", top="#4a5262")
    pl.enable_depth_peeling(12)
    pl.enable_anti_aliasing("ssaa")
    actors = {}
    for key, (mesh, rgb, alpha) in parts.items():
        act = pl.add_mesh(mesh, color=rgb, opacity=alpha, smooth_shading=True,
                          split_sharp_edges=True, feature_angle=30,      # 평면·모서리 음영 얼룩 방지
                          specular=0.3, specular_power=20)
        act.SetVisibility(False)
        actors[key] = act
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
    n_drop, n_hold = int(t_step * fps), int(t_hold * fps)

    def key_actors():
        return [act for (u, _), act in actors.items() if u == "key"]

    def drop_in(acts_signs, base):
        for f in range(n_drop + n_hold):
            z = DROP * (1 - ease(f / n_drop))
            for act, sign in acts_signs:
                act.SetVisibility(True)
                act.SetPosition(*(base + [0, 0, sign * z]))
            pl.write_frame()

    for i, (unit, cap, es) in enumerate(steps, 1):
        set_caption(f"{i}/{total}  {cap}")
        drop_in([(actors[(unit, n)], sign) for n, sign in es], key_pos if unit == "key" else np.zeros(3))

    # 결합: 키 유닛을 들어 올려 옮긴 뒤 턱 위로 내려놓고, 밑에서 손나사 2개를 조인다
    set_caption(f"{total}/{total}  결합: 키 유닛 립을 턴테이블 유닛 턱 위에 내려놓고 바닥 손나사 2개 (DIN 653)로 고정")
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
    drop_in([(actors[("key", n)], sign) for n, sign in JOIN_PARTS], np.zeros(3))
    for _ in range(n_hold):
        pl.write_frame()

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
