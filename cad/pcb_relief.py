"""동박·마스크 그림과 비아 위치로 마스크 요철 지도를 만든다 (cad/pcb_blender.py가 .venv 파이썬으로 부른다).

  python cad/pcb_relief.py top|bottom 판폭mm 판높이mm 중심kx 중심ky
출력 out/blender/relief_<면>.png: R = 동박 유무, G = 높이, B = 동박 모서리(마스크가 얇아지는 곳)
"""
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

Image.MAX_IMAGE_PIXELS = None
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out" / "blender"
side, W, H, CX, CY = sys.argv[1], *map(float, sys.argv[2:6])


def blur(im, mm):
    return np.asarray(im.filter(ImageFilter.GaussianBlur(mm * px)), np.float32) / 255


cu = Image.open(OUT / f"copper_{side}.png").convert("L")
mask = Image.open(OUT / f"mask_{side}.png").convert("L")
w, h = cu.size
px = w / W                                             # 픽셀/mm
ring, hole = Image.new("L", cu.size), Image.new("L", cu.size)
dr, dh = ImageDraw.Draw(ring), ImageDraw.Draw(hole)
text = (ROOT / "pcb/main_v2/HebuIIDXPico_main_v2.kicad_pcb").read_text(encoding="utf-8")
vias = re.findall(r"\(via\s+\(at ([-\d.]+) ([-\d.]+)\)\s+\(size ([\d.]+)\)\s+\(drill ([\d.]+)\)", text)
for x, y, size, drill in (map(float, v) for v in vias):
    u = (x - CX + W / 2) * px
    v = (y - CY + H / 2) * px                          # 두 면 모두 +Y가 위인 그림 (아랫면은 셰이더가 같은 좌표로 읽는다)
    for d, r in ((dr, size / 2), (dh, drill / 2)):
        r *= px
        d.ellipse((u - r, v - r, u + r, v + r), fill=255)
c = np.asarray(cu, np.float32) / 255
vh = blur(hole, 0.035)
c = np.maximum(c, np.asarray(hole, np.float32) / 255)   # 비아 구멍 자리도 텐팅된 마스크
cu = Image.fromarray((c * 255).astype(np.uint8))
soft = blur(cu, 0.045)
height = 0.55 * soft + 0.25 * blur(mask, 0.05) + 0.14 * blur(ring, 0.04) - 0.34 * vh
edge = np.clip(4 * soft * (1 - soft), 0, 1) * c          # 동박 안쪽 모서리
edge = np.maximum(edge, 0.75 * np.clip(blur(ring, 0.03) - blur(hole, 0.03), 0, 1))
color = np.clip(c - 0.8 * vh, 0, 1)
rgb = np.stack([color, np.clip(height, 0, 1), edge], -1)
Image.fromarray((rgb * 255 + 0.5).astype(np.uint8)).save(OUT / f"relief_{side}.png", compress_level=1)
print(side, len(vias), "vias", cu.size)
