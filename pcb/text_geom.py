"""실크 글자 → 윤곽 도형 (uv Python + shapely/matplotlib). pcb/art.py가 부른다.

글꼴: Arvo Bold (슬랩 세리프, OFL, pcb/lib/fonts). KiCad 글꼴 설치 없이 어디서나 같은 Gerber가 나온다.
입력 JSON: [[글, 대문자 높이 mm], ...] → 출력 JSON: 같은 순서의 [도형(geojson), 폭].
도형 좌표: 왼쪽 0, 가로 → 오른쪽 +, 세로 → 위쪽 +, 대문자 높이의 가운데가 0.

사용: uv run --with shapely --with matplotlib python pcb/text_geom.py <in.json> <out.json>
"""
import functools
import json
import sys
from pathlib import Path

from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextPath
from shapely import affinity
from shapely.geometry import Polygon, mapping

FONT = FontProperties(fname=str(Path(__file__).parent / "lib" / "fonts" / "Arvo-Bold.ttf"))


def outline(s, size=100.0):
    rings = [Polygon(r).buffer(0) for r in TextPath((0, 0), s, size=size, prop=FONT).to_polygons(closed_only=True)
             if len(r) > 3]
    return functools.reduce(lambda a, b: a.symmetric_difference(b), [r for r in rings if r.area > 1e-6])


CAP = outline("H").bounds[3]


def text(s, h):
    """글 → 도형. 1.0mm에서도 획의 97% 이상이 0.15mm 이상 (나머지는 세리프 모서리 끝)."""
    k = h / CAP
    g = affinity.scale(outline(s), k, k, origin=(0, 0)).simplify(0.004)
    x0, _, x1, _ = g.bounds
    return affinity.translate(g, -x0, -h / 2), x1 - x0


def main():
    items = json.load(open(sys.argv[1], encoding="utf-8"))
    out = []
    for s, h in items:
        g, w = text(s, h)
        out.append([mapping(g), w])
    json.dump(out, open(sys.argv[2], "w"))


if __name__ == "__main__":
    main()
