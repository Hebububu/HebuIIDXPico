"""완성품 전체를 블렌더 장면(out/blender/assembly.blend)으로 조립한다. 블렌더 안에서 실행한다.

  1) uv run python cad/assembly_meshes.py                       하우징·체결 부품 메시
  2) kicad-cli pcb export glb (옵션은 cad/pcb_blender.py와 같음)  → out/blender/tt_pad.glb, tt_sensor.glb
  3) blender --background --factory-startup --python cad/assembly_blender.py
  4) 렌더: cad/assembly_render.py

메인 PCB·스위치·스태빌은 cad/pcb_blender.py가 만든 out/blender/pcb_main.blend를 그대로 쓴다 (그 파일은 고치지 않는다).
부품 이름은 cad/housing.py와 같다. 컬렉션을 끄면 상판·키캡 등을 벗긴 모습이 된다.
좌표: 1 단위 = 100 mm, 원점 = 메인 PCB 중심. 검증 결과는 out/blender/assembly_check.txt.
"""
import json
import math
import traceback
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out" / "blender"
MM = 0.01
ORIGIN = np.array((273.0, 167.25, 18.8))        # 하우징 좌표(mm)에서 메인 PCB 중심
GAP = 0.02                                      # 투명 부품을 안으로 줄이는 양 (mm): 맞닿은 면 사이의 실제 공기층

# 벽 하나(1.2 mm)를 지날 때의 빛 투과율. 검은건반은 어두운 속과 구분되지 않아 더 불투명하게 (2026-12-20)
KEYCAP_WHITE_T, KEYCAP_BLACK_T = 0.70, 0.25
KEYCAP_WHITE, KEYCAP_BLACK = (0.86, 0.86, 0.84), (0.016, 0.016, 0.018)
RESIN_HAZE, RESIN_MILK = 0.085, 0.07            # 8001 레진: 속의 흐림, 면마다 섞인 유백색 (0이면 아크릴처럼 맑다)
BOLT_BLACK = (0.035, 0.034, 0.034)              # ① 상판 볼트: 흑색 산화 피막

# 장면에서만 빼는 부품 (설계와 BOM에는 그대로 있다): 상판 볼트 밑의 흰 와셔. 볼트는 와셔 두께만큼 내려 상판에 붙인다
OMIT = ("① 나일론 와셔",)
DROP = {"① 상판 볼트": 0.8}

SHELF_HAZE, SHELF_MILK = 0.28, 0.22              # 받침 선반 겉면: 빛이 번지도록 케이스보다 더 흐리다
LED_COUNT = 60                                  # 스크래치 LED 개수 (HARDWARES.md §8: 50~60개)

log = []


def say(*a):
    log.append(" ".join(map(str, a)))
    print(*a)


# ── 재질 ─────────────────────────────────────────────────────
class Mat:
    """Principled 재질 하나와 노드 도우미. 무늬는 모두 오브젝트 좌표라 부품을 옮겨도 따라간다."""

    def __init__(self, name, color=(0.8, 0.8, 0.8), rough=0.5, metal=0.0, spec=0.5, ior=1.5, trans=0.0):
        self.m = bpy.data.materials.new(name)
        self.m.use_nodes = True
        self.n, self.l = self.m.node_tree.nodes, self.m.node_tree.links
        self.b = self.n["Principled BSDF"]
        for k, v in {"Base Color": (*color, 1), "Roughness": rough, "Metallic": metal, "Specular IOR Level": spec,
                     "IOR": ior, "Transmission Weight": trans}.items():
            self.b.inputs[k].default_value = v
        self.normal = None
        self.coord = None

    def node(self, kind, **props):
        x = self.n.new(kind)
        for k, v in props.items():
            setattr(x, k, v)
        return x

    def math(self, op, a, b=0.0, c=0.0):
        x = self.node("ShaderNodeMath", operation=op)
        for s, v in zip(x.inputs, (a, b, c)):
            if isinstance(v, (int, float)):
                s.default_value = v
            else:
                self.l.new(v, s)
        return x.outputs[0]

    def obj(self):
        if not self.coord:
            self.coord = self.node("ShaderNodeTexCoord")
        return self.coord.outputs["Object"]

    def noise(self, mm, detail=3.0, stretch=(1, 1, 1)):
        mp, nz = self.node("ShaderNodeMapping"), self.node("ShaderNodeTexNoise")
        mp.inputs["Scale"].default_value = stretch
        nz.inputs["Scale"].default_value = 1 / (mm * MM)
        nz.inputs["Detail"].default_value = detail
        self.l.new(self.obj(), mp.inputs[0])
        self.l.new(mp.outputs[0], nz.inputs["Vector"])
        return nz.outputs[0]

    def bevel(self, mm):
        x = self.node("ShaderNodeBevel", samples=4)
        x.inputs["Radius"].default_value = mm * MM
        self.normal = x.outputs[0]
        return self

    def bump(self, height, mm):
        x = self.node("ShaderNodeBump")
        x.inputs["Distance"].default_value = mm * MM
        self.l.new(height, x.inputs["Height"])
        if self.normal:
            self.l.new(self.normal, x.inputs["Normal"])
        self.normal = x.outputs[0]
        return self

    def vary_rough(self, fac, amount):
        base = self.b.inputs["Roughness"].default_value
        r = self.node("ShaderNodeMapRange")
        r.inputs["From Min"].default_value, r.inputs["From Max"].default_value = 0.3, 0.7
        r.inputs["To Min"].default_value, r.inputs["To Max"].default_value = max(0, base - amount), base + amount
        self.l.new(fac, r.inputs["Value"])
        self.l.new(r.outputs[0], self.b.inputs["Roughness"])
        return self

    def absorb(self, color, per_mm):
        """부피 흡수: 두꺼울수록 색이 짙어진다. per_mm: 1 mm마다 줄어드는 비율 (가장 많이 흡수되는 색)."""
        v = self.node("ShaderNodeVolumeAbsorption")
        v.inputs["Color"].default_value = (*color, 1)
        v.inputs["Density"].default_value = per_mm / MM / max(1e-3, 1 - min(color))
        self.l.new(v.outputs[0], self.n["Material Output"].inputs["Volume"])
        return self

    def mix_in(self, fac, color):
        """면마다 fac만큼 빛을 흩뜨리는 색소를 섞는다 (반은 반사, 반은 투과 확산)."""
        half, mix = self.node("ShaderNodeMixShader"), self.node("ShaderNodeMixShader")
        for i, kind in enumerate(("ShaderNodeBsdfDiffuse", "ShaderNodeBsdfTranslucent")):
            x = self.node(kind)
            x.inputs["Color"].default_value = (*color, 1)
            self.l.new(x.outputs[0], half.inputs[i + 1])
        mix.inputs[0].default_value = fac
        self.l.new(self.b.outputs[0], mix.inputs[1])
        self.l.new(half.outputs[0], mix.inputs[2])
        self.l.new(mix.outputs[0], self.n["Material Output"].inputs["Surface"])
        return mix

    def done(self):
        if self.normal:
            self.l.new(self.normal, self.b.inputs["Normal"])
        return self.m


def uv_mm(m):
    sep = m.node("ShaderNodeSeparateXYZ")
    m.l.new(m.node("ShaderNodeUVMap", uv_map="mm").outputs[0], sep.inputs[0])
    return sep.outputs["X"], sep.outputs["Y"]


def metal(name, color, rough, bevel=0.08):
    """금속 + 나사산 + 널링 세 재질 (메시의 표시 0/1/2 순서)."""
    out = []
    for kind in ("", " 나사산", " 널링"):
        m = Mat(name + kind, color, rough, 1.0)
        m.bevel(bevel)
        m.vary_rough(m.noise(0.4), 0.05)
        if kind == " 나사산":
            _, v = uv_mm(m)
            m.bump(m.math("PINGPONG", v, 0.5), 0.55)                 # 나선 좌표: 1 = 한 피치
        elif kind == " 널링":
            u, _ = uv_mm(m)
            m.bump(m.math("PINGPONG", m.math("MULTIPLY", u, 1.6), 0.5), 0.35)
        else:
            m.bump(m.noise(0.06), 0.0006)
        out.append(m.done())
    return out


def resin():
    """JLC3DP 8001, 연마 + 투명 코팅. 아크릴과 구분되는 점: 겉은 코팅이 매끈하게 비치지만 속은 살짝 뿌옇고 따뜻한 기가 돈다.
    (굴절은 거칠게, 코팅 반사는 또렷하게, 면마다 RESIN_MILK만큼 유백색)"""
    m = Mat("8001 레진 (연마·코팅)", (1, 1, 1), RESIN_HAZE, ior=1.51, trans=1.0)
    m.bump(m.noise(9.0, 2.0), 0.02)
    m.b.inputs["Coat Weight"].default_value, m.b.inputs["Coat Roughness"].default_value = 1.0, 0.03
    m.l.new(m.normal, m.b.inputs["Coat Normal"])
    m.mix_in(RESIN_MILK, (0.86, 0.83, 0.74))
    return m.absorb((0.60, 0.50, 0.12), 0.0022).done()


def shelf_resin():
    """받침 선반: 바깥 경사면은 연마·코팅, 밑면 LED 홈(반지름 114~124, 높이 6)은 출력 그대로 뿌옇게 남는다 (HARDWARES.md §3.9:
    보이는 면만 연마). 이 뿌연 홈이 확산판이 되어 LED 빛이 은은하게 번진다."""
    m = Mat("8001 레진 (받침, LED 확산)", (1, 1, 1), 0.3, ior=1.51, trans=1.0)
    c = (np.array((0.0, 142.5, 0.0)) - ORIGIN) * MM
    sub, xyz = m.node("ShaderNodeVectorMath", operation="SUBTRACT"), m.node("ShaderNodeSeparateXYZ")
    sub.inputs[1].default_value = c
    m.l.new(m.obj(), sub.inputs[0])
    m.l.new(sub.outputs[0], xyz.inputs[0])
    x, y, z = (xyz.outputs[k] for k in "XYZ")
    rad = m.math("SQRT", m.math("ADD", m.math("MULTIPLY", x, x), m.math("MULTIPLY", y, y)))
    groove = m.math("MULTIPLY", m.math("LESS_THAN", m.math("ABSOLUTE", m.math("SUBTRACT", rad, 119.0 * MM)), 5.2 * MM),
                    m.math("LESS_THAN", z, 32.7 * MM))
    m.l.new(m.math("MULTIPLY_ADD", groove, 0.45, SHELF_HAZE), m.b.inputs["Roughness"])
    m.b.inputs["Coat Weight"].default_value, m.b.inputs["Coat Roughness"].default_value = 1.0, 0.04
    m.bump(m.noise(9.0, 2.0), 0.02)
    m.l.new(m.normal, m.b.inputs["Coat Normal"])
    mix = m.mix_in(SHELF_MILK, (0.88, 0.87, 0.82))
    m.l.new(m.math("MULTIPLY_ADD", groove, 0.6, SHELF_MILK), mix.inputs[0])
    return m.absorb((0.60, 0.50, 0.12), 0.0022).done()


def acrylic():
    """캐스트 PMMA 5 mm: 물처럼 맑고 왜곡이 없다. 긴 길을 지나는 단면에서만 옅은 청록 기."""
    m = Mat("투명 아크릴", (1, 1, 1), 0.0, ior=1.49, trans=1.0)
    return m.absorb((0.10, 0.72, 0.80), 0.0022).done()


def sheet():
    m = Mat("투명 시트 PET", (1, 1, 1), 0.02, ior=1.57, trans=1.0)
    return m.bump(m.noise(45.0, 1.0), 0.03).done()


def keycap(name, color, through):
    """염색한 8001: 벽 하나를 지나면 through만큼 빛이 통과한다 (면 두 장이므로 면마다 제곱근)."""
    m = Mat(name, (1, 1, 1), 0.06, ior=1.51, trans=1.0)
    m.bump(m.noise(7.0, 2.0), 0.012)
    solid = m.node("ShaderNodeBsdfPrincipled")
    for k, v in {"Base Color": (*color, 1), "Roughness": 0.14, "IOR": 1.51}.items():
        solid.inputs[k].default_value = v
    m.l.new(m.normal, solid.inputs["Normal"])
    mix = m.node("ShaderNodeMixShader")
    mix.inputs[0].default_value = 1 - math.sqrt(through)
    m.l.new(m.b.outputs[0], mix.inputs[1])
    m.l.new(solid.outputs[0], mix.inputs[2])
    m.l.new(mix.outputs[0], m.n["Material Output"].inputs["Surface"])
    return m.done()


def pa12():
    """MJF PA12 검정: 분말이 남긴 고운 알갱이 질감."""
    m = Mat("MJF PA12 검정", (0.010, 0.010, 0.0105), 0.62, spec=0.4)
    m.bevel(0.2)
    m.vary_rough(m.noise(0.5), 0.08)
    m.bump(m.noise(0.22, 4.0), 0.035)
    return m.done()


def black_acrylic():
    m = Mat("검정 아크릴", (0.0025, 0.0025, 0.003), 0.035, ior=1.49)
    m.bevel(0.1)
    m.bump(m.noise(60.0, 1.0), 0.02)
    return m.done()


def soft(name, color, rough, grain=0.1, bump=0.01, bevel=0.1):
    m = Mat(name, color, rough, spec=0.35)
    m.bevel(bevel)
    return m.bump(m.noise(grain), bump).done()


def nylon_white():
    m = Mat("흰 나일론", (0.82, 0.81, 0.76), 0.4)
    m.b.inputs["Subsurface Weight"].default_value = 0.3
    m.b.inputs["Subsurface Scale"].default_value = 0.8 * MM
    return m.bevel(0.1).done()


def bearing():
    """6705-2RS: 안·바깥 링은 강, 그 사이는 검은 고무 실 (housing.py에는 통짜 고리라 반지름으로 나눈다)."""
    m = Mat("베어링 강 + 고무 실", (0.62, 0.61, 0.60), 0.18, 1.0)
    c = (np.array((0.0, 142.5, 0.0)) - ORIGIN) * MM
    sub = m.node("ShaderNodeVectorMath", operation="SUBTRACT")
    sub.inputs[1].default_value = c
    flat = m.node("ShaderNodeVectorMath", operation="MULTIPLY")
    flat.inputs[1].default_value = (1 / MM, 1 / MM, 0)
    ln = m.node("ShaderNodeVectorMath", operation="LENGTH")
    m.l.new(m.obj(), sub.inputs[0])
    m.l.new(sub.outputs[0], flat.inputs[0])
    m.l.new(flat.outputs[0], ln.inputs[0])
    r = ln.outputs["Value"]
    seal = m.math("MULTIPLY", m.math("GREATER_THAN", r, 13.3), m.math("LESS_THAN", r, 15.2))
    for sock, v in (("Metallic", m.math("SUBTRACT", 1, seal)), ("Roughness", m.math("MULTIPLY_ADD", seal, 0.4, 0.18))):
        m.l.new(v, m.b.inputs[sock])
    mix = m.node("ShaderNodeMix", data_type="RGBA")
    mix.inputs[6].default_value, mix.inputs[7].default_value = (0.62, 0.61, 0.60, 1), (0.012, 0.012, 0.012, 1)
    m.l.new(seal, mix.inputs[0])
    m.l.new(mix.outputs[2], m.b.inputs["Base Color"])
    return m.bevel(0.12).done()


def led_ring():
    """스크래치 둘레 RGB 스트립: 흰 기판 위 LED_COUNT개의 발광면, 각도를 따라 색상이 한 바퀴 돈다.
    밝기는 "LED 밝기" 노드 하나로 조절한다 (카메라마다 값이 있다)."""
    m = Mat("LED 스트립", (0.75, 0.75, 0.73), 0.5)
    c = (np.array((0.0, 142.5, 0.0)) - ORIGIN) * MM
    sub, xyz, nor = m.node("ShaderNodeVectorMath", operation="SUBTRACT"), m.node("ShaderNodeSeparateXYZ"), m.node("ShaderNodeSeparateXYZ")
    sub.inputs[1].default_value = c
    m.l.new(m.obj(), sub.inputs[0])
    m.l.new(sub.outputs[0], xyz.inputs[0])
    m.l.new(m.node("ShaderNodeNewGeometry").outputs["Normal"], nor.inputs[0])
    turn = m.math("MULTIPLY_ADD", m.math("ARCTAN2", xyz.outputs["Y"], xyz.outputs["X"]), 1 / (2 * math.pi), 0.5)
    cell = m.math("ABSOLUTE", m.math("SUBTRACT", m.math("FRACT", m.math("MULTIPLY", turn, LED_COUNT)), 0.5))
    # 홈 안에서 섞인 빛: LED 자리만 조금 밝고 사이도 이어진다 (점이 하나씩 보이지 않게)
    on = m.math("MULTIPLY_ADD", m.math("SMOOTH_MIN", cell, 0.5, 0.2), -0.7, 1.0)
    on = m.math("MULTIPLY", on, m.math("GREATER_THAN", nor.outputs["Z"], 0.5))
    laps = m.node("ShaderNodeValue", name="무지개 바퀴", label="무지개 바퀴")                # 한 둘레에 색상이 도는 횟수 (정수)
    laps.outputs[0].default_value = 2
    hue = m.math("FRACT", m.math("MULTIPLY", turn, laps.outputs[0]))
    col = m.node("ShaderNodeCombineColor", mode="HSV")
    m.l.new(hue, col.inputs[0])
    col.inputs[1].default_value, col.inputs[2].default_value = 0.96, 1.0
    power = m.node("ShaderNodeValue", name="LED 밝기", label="LED 밝기")
    power.outputs[0].default_value = 40
    m.l.new(col.outputs[0], m.b.inputs["Emission Color"])
    m.l.new(m.math("MULTIPLY", on, power.outputs[0]), m.b.inputs["Emission Strength"])
    return m.done()


def floor_mat():
    """검은 무광 바닥. 가장자리로 갈수록 사라져 검은 배경과 이어진다."""
    m = Mat("검은 바닥", (0.0012, 0.0012, 0.0013), 0.5, spec=0.0)
    gloss, mix = m.node("ShaderNodeBsdfAnisotropic"), m.node("ShaderNodeMixShader")     # 각도와 상관없이 2%만 비친다
    gloss.inputs["Roughness"].default_value, mix.inputs[0].default_value = 0.25, 0.005
    m.l.new(m.b.outputs[0], mix.inputs[1])
    m.l.new(gloss.outputs[0], mix.inputs[2])
    ln = m.node("ShaderNodeVectorMath", operation="LENGTH")
    m.l.new(m.obj(), ln.inputs[0])
    r = m.node("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP")
    r.inputs["From Min"].default_value, r.inputs["From Max"].default_value = 3.6, 8.0
    r.inputs["To Min"].default_value, r.inputs["To Max"].default_value = 1, 0
    m.l.new(ln.outputs["Value"], r.inputs["Value"])
    fade = m.node("ShaderNodeMixShader")
    m.l.new(r.outputs[0], fade.inputs[0])
    m.l.new(m.node("ShaderNodeBsdfTransparent").outputs[0], fade.inputs[1])
    m.l.new(mix.outputs[0], fade.inputs[2])
    m.l.new(fade.outputs[0], m.n["Material Output"].inputs["Surface"])
    return m.done()


# ── 컬렉션 ───────────────────────────────────────────────────
TT, KEY, HW = "턴테이블 유닛", "키 유닛", "체결 부품"


def collection(name, parent):
    c = bpy.data.collections.get(name)
    if not c:
        c = bpy.data.collections.new(name)
        parent.children.link(c)
    return c


def move(o, col):
    for c in list(o.users_collection):
        c.objects.unlink(o)
    col.objects.link(o)


# 유닛 → [(이름 앞부분, 컬렉션, 재질 열쇠)]. 앞에서부터 맞는 것을 쓰고, 맞는 것이 없으면 멈춘다 (새 부품을 놓치지 않게)
RULES = {
    "tt": [
        ("(a) 밑판 + 턱", "TT 밑판", "resin"), ("(b) 상부 케이스", "TT 케이스", "resin"),
        ("받침 선반 Ø254", "TT 받침 선반", "shelf"), ("LED 링", "TT 받침 선반", "led"),
        ("받침 기둥 나사", "TT 바닥 볼트", "steel"), ("받침 기둥 너트", "TT 바닥 볼트", "nut"),
        ("받침 기둥 인서트", "TT 회전부 체결", "brass"), ("받침 선반 나사", "TT 바닥 볼트", "steel"),
        ("받침 선반 인서트", "TT 바닥 볼트", "brass"), ("받침 기둥", "TT 회전부", "resin"),
        ("베어링 시트 나사", "TT 회전부 체결", "steel"), ("베어링 시트", "TT 회전부", "resin"),
        ("6705-2RS", "TT 회전부 체결", "bearing"), ("자석 시트", "TT 회전부", "resin"),
        ("자석 5×2", "TT 회전부 체결", "nickel"), ("원반 시트", "TT 회전부", "resin"),
        ("원반 Ø220", "TT 원반", "disc"), ("원반 나사", "TT 원반 나사", "steel"), ("원반 너트", "TT 회전부 체결", "nut"),
        ("정렬 다웰핀", "이음 (핀·자석·손나사)", "ground"), ("자석 ×2", "이음 (핀·자석·손나사)", "nickel"),
        ("스킨", "TT 투명 시트", "sheet"), ("(c) 아크릴 상판", "TT 아크릴 상판", "acrylic"),
        ("① 상판 볼트", "① TT 상판 볼트", "black"), ("① 나일론 와셔", "① TT 상판 볼트", "nylon"),
        ("① 인서트", "TT 바닥 볼트", "brass"), ("② 밑판 나사", "TT 바닥 볼트", "steel"), ("② 너트", "TT 바닥 볼트", "nut"),
        ("실리콘 발", "발·폼·배선", "rubber"), ("7선 리본", "발·폼·배선", "wire"), ("JST-SH", "발·폼·배선", "jst"),
        ("패드 보드 나사", "TT 바닥 볼트", "steel"),
    ],
    "key": [
        ("(a) 밑판", "키 밑판", "resin"), ("빈 끝 받침 결합 볼트", "이음 (핀·자석·손나사)", "steel"),
        ("빈 끝 받침", "키 빈 끝 받침", "resin"), ("(b) 상부 케이스", "키 케이스 (틀)", "resin"),
        ("투명 시트", "키 투명 시트", "sheet"), ("(c) 아크릴 상판", "키 아크릴 상판", "acrylic"),
        ("버튼 유닛", "버튼 유닛", "pa12"), ("키캡", "키캡 (메인)", "cap"), ("보조 키캡", "키캡 (보조)", "resin"),
        ("① 상판 볼트", "① 키 상판 볼트", "black"), ("① 나일론 와셔", "① 키 상판 볼트", "nylon"),
        ("① 인서트", "키 바닥 볼트", "brass"), ("정렬 핀 부싱", "이음 (핀·자석·손나사)", "ground"),
        ("소켓 받침 PORON", "발·폼·배선", "foam"), ("② 밑판 나사", "키 바닥 볼트", "steel"), ("② 너트", "키 바닥 볼트", "nut"),
        ("③ PCB 볼트", "③ PCB 볼트", "steel"), ("③ 나일론 와셔", "③ PCB 볼트", "nylon"), ("③ 너트", "③ PCB 볼트", "nut"),
        ("포고 백업", "발·폼·배선", "foam"), ("행정 정지 패드", "발·폼·배선", "rubber"), ("결합 볼트 너트", "이음 (핀·자석·손나사)", "nut"),
        ("이음 자석", "이음 (핀·자석·손나사)", "nickel"), ("결합 결합 볼트", "결합 손나사", "steel"),
        ("PCB 밑 흡음 폼", "발·폼·배선", "foam"), ("실리콘 발", "발·폼·배선", "rubber"),
    ],
}


# ── 메시 ─────────────────────────────────────────────────────
def inset(v, f, d):
    """모든 면을 안쪽으로 d만큼 옮긴다: 꼭짓점마다 둘레 면의 평면을 d 물린 교점 (최소제곱)."""
    a, b, c = (v[f[:, k]] for k in range(3))
    n = np.cross(b - a, c - a)
    ln = np.linalg.norm(n, axis=1)
    n /= np.maximum(ln, 1e-12)[:, None]
    A, r = np.zeros((len(v), 3, 3)), np.zeros((len(v), 3))
    for k in range(3):
        p, q = v[f[:, (k + 1) % 3]] - v[f[:, k]], v[f[:, (k + 2) % 3]] - v[f[:, k]]
        ang = np.arctan2(np.linalg.norm(np.cross(p, q), axis=1), (p * q).sum(1))[:, None]
        np.add.at(A, f[:, k], n[:, :, None] * n[:, None, :] * ang[:, :, None])
        np.add.at(r, f[:, k], -d * n * ang)
    step = np.einsum("nij,nj->ni", np.linalg.pinv(A, rcond=1e-3, hermitian=True), r)
    size = np.linalg.norm(step, axis=1)
    step *= np.minimum(1, 3 * d / np.maximum(size, 1e-12))[:, None]
    return v + step


def build(name, z, key, mats, col, shrink):
    v, f, n, uv, t = (z[f"{key}_{k}"] for k in ("v", "f", "n", "uv", "t"))
    v = v.astype(np.float64)
    if shrink:
        v = inset(v, f, GAP)
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(v))
    me.vertices.foreach_set("co", ((v - ORIGIN) * MM).astype(np.float32).ravel())
    me.loops.add(3 * len(f))
    me.loops.foreach_set("vertex_index", f.ravel())
    me.polygons.add(len(f))
    me.polygons.foreach_set("loop_start", np.arange(0, 3 * len(f), 3, dtype=np.int32))
    for m in mats:
        me.materials.append(m)
    if len(mats) > 1:
        me.polygons.foreach_set("material_index", t.astype(np.int32))
        me.uv_layers.new(name="mm").data.foreach_set("uv", uv.ravel())
    me.polygons.foreach_set("use_smooth", np.ones(len(f), bool))
    me.update(calc_edges=True)
    if me.validate():
        say("  주의: 메시 정리됨", name)
    else:
        me.normals_split_custom_set(n)
    o = bpy.data.objects.new(name, me)
    col.objects.link(o)
    return o


def board(name, z_bottom, table, cols):
    """작은 보드 GLB → 하우징 자리. 보드는 하우징 좌표로 그려져 있다 (X = kx, Y = 300 − ky, cad/pcb_step.py)."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(OUT / f"{name}.glb"))
    bpy.context.view_layer.update()
    new = [o for o in bpy.data.objects if o not in before]
    shift = Vector((0, 300.0, z_bottom + (1.6 - 1.51) / 2)) - Vector(ORIGIN)
    out = []
    for o in [o for o in new if o.type == "MESH"]:
        if o.data.users > 1:
            o.data = o.data.copy()
        o.data.transform(o.matrix_world)
        for v in o.data.vertices:
            v.co = (v.co * 1000 + shift) * MM
        part = "부품"
        for s in o.material_slots:
            part, mat = table[int(s.material.name[4:].split(".")[0])]
            s.material = bpy.data.materials[mat] if isinstance(mat, str) else mat
        o.parent = None
        o.matrix_world.identity()
        out.append((o, part))
    for o in new:
        if o.type != "MESH":
            bpy.data.objects.remove(o)
    for o, part in out:
        o.name = cols[part][0]
        move(o, cols[part][1])
    return [o for o, _ in out]


# ── 조립 ─────────────────────────────────────────────────────
def world_bbox(objs):
    p = np.concatenate([np.array([o.matrix_world @ Vector(c) for c in o.bound_box]) for o in objs]) / MM + ORIGIN
    return p.min(0), p.max(0)


def adopt_pcb(unit):
    """pcb_main.blend의 오브젝트를 키 유닛 컬렉션으로 옮기고, 월드 좌표 무늬를 오브젝트 좌표로 바꾼다."""
    sc = bpy.context.scene
    pcb, cams, lights = collection("메인 PCB", unit), collection("PCB 카메라", sc.collection), collection("조명", sc.collection)
    for c in ("스위치", "스태빌"):
        sc.collection.children.unlink(bpy.data.collections[c])
        unit.children.link(bpy.data.collections[c])
    for o in list(sc.collection.objects):
        move(o, cams if o.type in ("CAMERA", "EMPTY") else lights if o.type == "LIGHT" else pcb)
    n = 0
    for m in bpy.data.materials:
        if not m.use_nodes:
            continue
        for g in [g for g in m.node_tree.nodes if g.type == "NEW_GEOMETRY"]:
            links = [l for l in m.node_tree.links if l.from_node == g and l.from_socket.name == "Position"]
            if links:
                tc = m.node_tree.nodes.new("ShaderNodeTexCoord")
                for to in [l.to_socket for l in links]:
                    m.node_tree.links.new(tc.outputs["Object"], to)
                n += 1
    say("메인 PCB 오브젝트", len(pcb.objects), "· 오브젝트 좌표로 바꾼 재질", n)
    return pcb


def main():
    bpy.ops.wm.open_mainfile(filepath=str(OUT / "pcb_main.blend"), load_ui=False)
    sc = bpy.context.scene
    units = {"tt": collection(TT, sc.collection), "key": collection(KEY, sc.collection)}
    fasten = collection(HW, sc.collection)
    adopt_pcb(units["key"])

    M = {
        "resin": [resin()], "shelf": [shelf_resin()], "acrylic": [acrylic()], "sheet": [sheet()], "pa12": [pa12()], "disc": [black_acrylic()],
        "white": [keycap("키캡 흰건반 (8001)", KEYCAP_WHITE, KEYCAP_WHITE_T)], "blackcap": [keycap("키캡 검은건반 (8001)", KEYCAP_BLACK, KEYCAP_BLACK_T)],
        "steel": metal("스테인리스 볼트", (0.60, 0.59, 0.57), 0.26), "nut": metal("스테인리스 너트", (0.58, 0.57, 0.56), 0.3),
        "black": metal("흑색 볼트", BOLT_BLACK, 0.34), "brass": metal("황동", (0.82, 0.56, 0.22), 0.27),
        "ground": metal("연삭 강", (0.66, 0.65, 0.64), 0.12), "nickel": metal("니켈 도금 자석", (0.68, 0.65, 0.60), 0.14),
        "bearing": [bearing()], "nylon": [nylon_white()], "foam": [soft("PORON", (0.016, 0.016, 0.017), 0.9, 0.25, 0.05)],
        "rubber": [soft("실리콘 고무", (0.012, 0.012, 0.012), 0.55)], "wire": [soft("실리콘 전선", (0.02, 0.02, 0.022), 0.45)],
        "jst": [soft("JST 나일론", (0.70, 0.68, 0.60), 0.45)], "led": [led_ring()],
    }
    clear = {"resin", "shelf", "acrylic", "sheet", "cap"}
    mask = Mat("솔더마스크 (작은 보드)", (0.006, 0.006, 0.007), 0.33).done()
    made, info = {}, {}
    for u in ("tt", "key"):
        z = np.load(OUT / "housing" / f"{u}.npz")
        info[u] = json.loads((OUT / "housing" / f"{u}.json").read_text(encoding="utf-8"))
        whites = sorted(info[u]["keys"][:7])[::2]                          # 1·3·5·7번: 앞줄 흰건반
        for p in info[u]["parts"]:
            if p["external"] or p["name"].startswith(OMIT):
                continue
            rule = next((r for r in RULES[u] if p["name"].startswith(r[0])), None)
            if not rule:
                raise SystemExit(f"규칙에 없는 부품: {u} {p['name']}")
            _, cname, mat = rule
            hw = bool(p["kind"] and p["kind"].startswith("hw:"))
            col = collection(cname, fasten if hw else units[u])
            for ob in p["objects"]:
                key = mat
                if mat == "cap":
                    c = np.mean(ob["bbox"], 0)[:2]
                    key = "white" if any(np.hypot(*(c - w)) < 2 for w in whites) else "blackcap"
                o = build(ob["name"], z, ob["key"], M[key], col, mat in clear)
                o.location.z = -next((d for k, d in DROP.items() if p["name"].startswith(k)), 0) * MM
                o["부품"], o["층"] = p["name"], p["layer"]
                o["유닛"] = "tt" if p["name"].startswith("결합 결합 볼트") else u     # 결합 볼트는 턱 쪽에 남는다
                made.setdefault((u, p["name"]), []).append(o)

    tt = units["tt"]
    c = collection("TT 센서 보드", tt)
    gold, silk = (("동박", "금도금")), ("실크", "실크")
    sensor = board("tt_sensor", info["tt"]["Z_SENSOR0"], {
        0: ("부품", "주석 단자"), 1: ("부품", "MLCC"), 2: ("부품", "IC 몰드"), 3: ("부품", "리드"), 4: ("부품", "레이저 각인"),
        5: ("부품", M["jst"][0]), 6: ("부품", "저항 알루미나"), 7: ("부품", "IC 몰드"),
        8: gold, 9: gold, 10: silk, 11: silk, 12: ("마스크", mask), 13: ("마스크", mask), 14: ("판", "FR4")},
        {"판": ("센서 보드 TMAG5273", c), "동박": ("센서 보드 동박", c), "부품": ("센서 보드 부품", c),
         "마스크": ("센서 보드 솔더마스크", c), "실크": ("센서 보드 실크", c)})
    c = collection("TT 패드 보드", tt)
    pad = board("tt_pad", info["tt"]["Z_PAD0"], {
        0: ("부품", M["jst"][0]), 1: ("부품", "주석 단자"), 2: gold, 3: gold, 4: silk, 5: silk,
        6: ("마스크", mask), 7: ("마스크", mask), 8: ("판", "FR4")},
                {"판": ("패드 보드 2x8", c), "부품": ("패드 보드 JST-SH", c), "동박": ("패드 보드 동박 (포고 대상 패드)", c),
                 "마스크": ("패드 보드 솔더마스크", c), "실크": ("패드 보드 실크", c)})
    bpy.context.view_layer.update()
    check(info, made, {"tt_sensor": sensor, "tt_pad": pad})
    axes(units)
    section(sc)
    packs(sc)
    stage(sc)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "assembly.blend"))


# ── 검증 ─────────────────────────────────────────────────────
def circle(p):
    """점들에 맞는 원 (x, y, r)."""
    A = np.c_[2 * p[:, 0], 2 * p[:, 1], np.ones(len(p))]
    x, y, k = np.linalg.lstsq(A, (p[:, :2] ** 2).sum(1), rcond=None)[0]
    return x, y, math.sqrt(k + x * x + y * y)


def check(info, made, boards):
    bad = 0

    def test(ok, *a):
        nonlocal bad
        bad += not ok
        say("통과" if ok else "✗ 실패", *a)

    def verts(o):
        a = np.empty(3 * len(o.data.vertices), np.float32)
        o.data.vertices.foreach_get("co", a)
        return a.reshape(-1, 3) / MM + ORIGIN

    total = 0
    for u in info:                                       # 1) 빠진 부품
        for p in info[u]["parts"]:
            total += 1
            if p["external"] in ("switch", "stab"):
                n = len([o for o in bpy.data.collections["스위치" if p["external"] == "switch" else "스태빌"].objects])
                test(n > 0, f"{p['name']} → 실제 모델 오브젝트 {n}개")
            elif p["name"].startswith(OMIT):
                say("뺌 (사용자 요청)", p["name"])
            elif not p["external"]:
                obs = made.get((u, p["name"]), [])
                lo, hi = world_bbox(obs) if obs else (np.zeros(3), np.zeros(3))
                want = np.array([o["bbox"] for o in p["objects"]])
                want[:, :, 2] -= next((d for k, d in DROP.items() if p["name"].startswith(k)), 0)
                err = max(np.abs(lo - want[:, 0].min(0)).max(), np.abs(hi - want[:, 1].max(0)).max())
                if not obs or err > 0.1:
                    test(False, p["name"], "없음 또는 위치 오차", round(float(err), 3))
    say("housing.py 부품", total, "개 모두 확인 (외부 모델 포함)")
    groups = {"main": list(bpy.data.collections["메인 PCB"].objects), **boards}
    for u in info:                                       # 2) 보드 자리: KiCad STEP 기준 범위와 비교
        for b in ("main", "tt_sensor", "tt_pad"):
            want = [np.array(p["bbox"]) for p in info[u]["parts"] if p["external"] == b]
            if want:
                lo, hi = world_bbox([o for o in groups[b] if o.type == "MESH"])
                w0, w1 = np.min([w[0] for w in want], 0), np.max([w[1] for w in want], 0)
                err = max(np.abs(lo - w0).max(), np.abs(hi - w1).max())
                test(err < 0.3, f"보드 {b} 범위 오차 {err:.3f} mm")
    plate = verts(bpy.data.objects["판"])                  # 3) PCB 구멍 ↔ 밑판 기둥 (계산식이 아니라 메시에서 잰 원)
    base = verts(made[("key", "(a) 밑판")][0])
    for x, y in info["key"]["datum"]:
        d = np.hypot(plate[:, 0] - x, plate[:, 1] - y)
        hx, hy, hr = circle(plate[d < 4.6])
        q = base[(np.hypot(base[:, 0] - x, base[:, 1] - y) < 4.2) & (base[:, 2] > 19.0)]
        px, py = (q[:, :2].min(0) + q[:, :2].max(0)) / 2
        test(math.hypot(hx - px, hy - py) < 0.05, f"구멍 Ø{2 * hr:.2f} ({hx:.2f}, {hy:.2f}) ↔ 기둥 ({px:.2f}, {py:.2f})")
    stems = [o for o in bpy.data.collections["스위치"].objects if o.name.endswith("_sw_stem")]     # 4) 스위치 축 ↔ 키캡
    caps = [o for (u, n), obs in made.items() if "키캡" in n for o in obs]
    test(len(stems) == len(caps) == 11, "스위치", len(stems), "키캡", len(caps))
    for s in stems:
        lo, hi = world_bbox([s])
        c = (lo + hi) / 2
        cap = min(caps, key=lambda o: np.hypot(*((np.add(*world_bbox([o])) / 2 - c)[:2])))
        off = np.hypot(*((np.add(*world_bbox([cap])) / 2 - c)[:2]))
        if off > 0.3 or hi[2] > 35.65:
            test(False, s.name, cap.name, f"어긋남 {off:.2f} mm, 스템 끝 z {hi[2]:.2f} (키캡 천장 밑 35.6)")
    say("스템 끝 z", sorted({round(float(world_bbox([s])[1][2]), 2) for s in stems}))
    say("결과:", "모두 통과" if not bad else f"실패 {bad}건")


# ── 컷마다 유닛·키캡을 옮기고 자르기 (cad/assembly_render.py apply_shot) ───────────
def axes(units):
    """유닛과 키캡을 빈 오브젝트(축)에 매단다: 축을 옮기면 통째로 움직인다."""
    ax = {}
    for nm, c in (("축 턴테이블", units["tt"]), ("축 키 유닛", units["key"]), ("축 키캡", units["key"])):
        ax[nm] = bpy.data.objects.new(nm, None)
        c.objects.link(ax[nm])
    ax["축 키캡"].parent = ax["축 키 유닛"]
    tt, key = set(units["tt"].all_objects), set(units["key"].all_objects)
    caps = {o for c in ("키캡 (메인)", "키캡 (보조)") for o in bpy.data.collections[c].objects}
    for o in list(bpy.data.objects):
        if o in ax.values() or o.parent:
            continue
        if o in caps:
            o.parent = ax["축 키캡"]
        elif o in tt or o.get("유닛") == "tt":
            o.parent = ax["축 턴테이블"]
        elif o in key or o.get("유닛") == "key":
            o.parent = ax["축 키 유닛"]
    bpy.context.view_layer.update()


CUT_Y = 142.5                                    # 이음 단면: 포고 여덟 줄의 한가운데 (핀 사이를 지나 핀은 잘리지 않는다)
CUT_X = (105.0, 235.0)                           # 이 범위에 걸치는 부품만 자른다


def section(sc):
    """이음 단면용 조각: CUT_Y 앞쪽을 잘라 낸 사본을 "단면 조각"에 넣는다 (평소에는 꺼 둔다)."""
    import bmesh
    col = collection("단면 조각", sc.collection)
    col.hide_render = col.hide_viewport = True
    caps = {}
    for nm, color in (("8001", (0.42, 0.39, 0.31)), ("투명 아크릴", (0.30, 0.40, 0.41)), ("투명 시트", (0.5, 0.5, 0.5))):
        caps[nm] = Mat("절단면 " + nm, color, 0.6).done()
    y0 = (CUT_Y - ORIGIN[1]) * MM
    n = front = 0
    for o in list(bpy.data.objects):
        if o.type != "MESH" or not o.parent or not o.parent.name.startswith("축"):
            continue
        lo, hi = world_bbox([o])
        if hi[0] < CUT_X[0] or lo[0] > CUT_X[1] or lo[1] >= CUT_Y:
            continue
        if hi[1] <= CUT_Y:
            o["단면"], front = "앞", front + 1
            continue
        o["단면"] = "걸침"
        me = o.data.copy()
        me.transform(o.matrix_world)
        bm = bmesh.new()
        bm.from_mesh(me)
        thin = any(w in o.name for w in ("동박", "실크", "마스크"))
        if not thin:                             # GLB 메시는 면마다 떨어져 있다: 이어야 절단면을 막을 수 있다
            bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6)
        g = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=1e-7, plane_co=(0, y0, 0),
                                   plane_no=(0, -1, 0), clear_outer=True)
        edges = [e for e in g["geom_cut"] if isinstance(e, bmesh.types.BMEdge) and len(e.link_faces) == 1]
        if edges and not thin:         # 얇은 면만 있는 것은 막지 않는다
            f = bmesh.ops.triangle_fill(bm, use_beauty=True, edges=edges, normal=(0, -1, 0))
            first = me.materials[0].name if me.materials else ""
            cap = next((m for k, m in caps.items() if first.startswith(k)), None)
            idx = 0
            if cap:
                me.materials.append(cap)
                idx = len(me.materials) - 1
            for x in f["geom"]:
                if isinstance(x, bmesh.types.BMFace):
                    x.material_index, x.smooth = idx, False
        bm.to_mesh(me)
        bm.free()
        c = bpy.data.objects.new("단면 " + o.name, me)
        c.parent = o.parent
        col.objects.link(c)
        n += 1
    say("단면 조각", n, "개, 앞쪽이라 감추는 부품", front, "개")


# ── 무대: 바닥, 조명, 카메라 ──────────────────────────────────────
MID = Vector((-1.5, -0.2475, 0.0))               # 1P 조립품 중심 (턴테이블 + 키)
# 이름: (방위각, 고도, 거리, 목표점, 렌즈, 조리개, HDRI 회전, HDRI 세기, 노출, 주광)
# 주광 (방위각, 고도, 세기)은 카메라 기준 (방위각 180 = 맞은편). 상판은 거울이라 맞은편 같은 고도에 두면 하얗게 뜬다:
# 그 자리에서 30° 넘게 비켜 두면 거친 금박만 빛을 받고 아크릴에는 비치지 않는다.
# 그 뒤에 LED 밝기, 같이 찍을 담배갑 배치(PACKS), 무지개 바퀴 수, 옆 띠 배율,
# 건반광 (카메라 기준 방위각, 고도, 세기), 금박광 세기를 더 적을 수 있다. 건반광은 키 유닛에만 닿아 스크래치 빛을 흐리지 않는다.
def at(x, y, z):
    """하우징 좌표(mm) → 장면 좌표."""
    return Vector((np.array((x, y, z)) - ORIGIN) * MM)


SHOTS = {
    "완성_대표": (-28, 36, 11.5, MID + Vector((0.05, -0.1, 0)), 60, 1.2, 300, 0.8, 0.7, (130, 60, 1800)),
    "완성_정면": (0, 52, 11.0, MID + Vector((0, -0.05, 0)), 60, 2.0, 250, 0.7, 0.7, (95, 62, 1500)),
    "완성_위": (0, 89.9, 11.0, MID, 60, 6.0, 250, 0.7, 0.8, (200, 50, 1500)),
    "완성_낮은각": (-38, 16, 10.0, MID + Vector((0.2, 0, 0.1)), 70, 1.2, 225, 0.5, 0.7, (90, 50, 1500)),
    "완성_키": (24, 34, 4.6, Vector((-0.05, -0.55, 0.12)), 70, 1.4, 250, 0.7, 0.7, (130, 60, 1500)),
    "완성_턴테이블": (-30, 24, 5.6, Vector((-2.6, -0.4, 0.2)), 60, 1.2, 205, 0.6, 0.9, (90, 55, 1500)),
    # 스크래치 무지개 조명 (끝의 두 값: 색이 도는 바퀴 수, 옆 띠 세기 배율)
    "무지개_1 대표": (-28, 36, 11.5, MID + Vector((0.05, -0.1, 0)), 60, 1.2, 300, 0.25, 0.8, (130, 60, 700), 80, "", 2, 0.25),
    "무지개_2 대표 한 바퀴": (-28, 36, 11.5, MID + Vector((0.05, -0.1, 0)), 60, 2.0, 300, 0.6, 1.1, (130, 60, 1200), 20, "", 1, 0.5, (180, 66, 600), 80),
    "무지개_3 위 한 바퀴": (0, 89.9, 11.0, MID, 60, 6.0, 250, 0.2, 1.2, (200, 50, 1200), 18, "", 1, 0.5, (180, 55, 300), 50),
    "무지개_4 스크래치": (-30, 24, 5.6, at(5, 120, 35), 60, 1.6, 205, 0.15, 0.8, (90, 55, 500), 75, "", 2, 0.15),
    "무지개_5 테두리 접사": (-22, 20, 2.9, at(-10, 30, 38), 60, 2.4, 203, 0.12, 0.7, (90, 55, 400), 60, "", 2, 0.1),
    "무지개_6 낮은각": (-38, 16, 10.0, MID + Vector((0.2, 0, 0.1)), 70, 1.2, 225, 0.2, 0.9, (90, 50, 700), 80, "", 2, 0.25),
    # 두께 비교 (말보로 88 × 55 × 23)
    "비교_1 눈높이 정면": (0, 2, 12.0, at(70, 40, 24), 62, 5.0, 187, 0.5, 1.1, (90, 50, 1300), 20, "왼쪽 눕힘", 2, 0.4, (30, 40, 700)),
    "비교_2 앞에 눕힘": (-24, 13, 6.0, at(5, 20, 22), 70, 2.2, 211, 0.4, 0.9, (90, 50, 1300), 50, "앞 눕힘", 2, 0.4),
    "비교_3 두 갑 쌓기": (-20, 8, 6.8, at(-105, 40, 26), 70, 2.8, 207, 0.4, 0.9, (90, 50, 1300), 50, "두 갑", 2, 0.4),
    "비교_4 세움": (-32, 18, 9.0, at(60, 90, 25), 60, 2.0, 219, 0.4, 0.9, (90, 50, 1300), 50, "세움", 2, 0.4),
    "비교_5 건반 쪽 끝": (34, 14, 5.2, at(345, 40, 22), 70, 3.2, 153, 0.5, 1.1, (90, 50, 1300), 20, "오른쪽 눕힘", 2, 0.4, (180, 50, 700), 80),
    "비교_6 원반 위": (-28, 34, 10.5, MID + Vector((0.05, -0.1, 0.1)), 60, 2.2, 300, 0.6, 1.0, (130, 60, 1300), 20, "원반 위", 2, 0.5, (180, 64, 600), 80),
    "비교_7 위에서": (0, 89.9, 12.5, MID + Vector((0, -0.35, 0)), 60, 6.0, 250, 0.2, 1.2, (200, 50, 1500), 18, "앞 눕힘", 2, 0.5, (180, 55, 300), 50),
    "비교_8 전체 낮은각": (-30, 12, 11.0, MID + Vector((-0.05, -0.2, 0.1)), 60, 2.0, 217, 0.4, 0.9, (90, 50, 1300), 50, "앞 눕힘", 2, 0.4),
}
AWAY = 9000                                      # 화면 밖으로 치우기 (mm)
SHOTS |= {
    # 키캡을 뽑은 키 유닛
    "키캡뽑음_1 비스듬히": (24, 36, 7.0, at(273, 138, 18), 60, 2.8, 163, 0.5, 1.0, (130, 60, 1300), 0, "", 2, 0.5, (180, 84, 450), 60),
    "키캡뽑음_2 위": (0, 89.9, 9.4, at(273, 142.5, 20), 60, 6.0, 250, 0.2, 1.2, (200, 50, 1200), 0, "", 2, 0.5, (180, 55, 300), 50),
    "키캡뽑음_3 접사": (-26, 30, 3.0, at(262, 108, 26), 70, 3.2, 205, 0.4, 1.1, (130, 60, 1300), 0, "", 2, 0.5, (180, 60, 500), 60),
    "키캡뽑음_4 키캡 띄움": (24, 22, 8.0, at(273, 140, 42), 60, 2.8, 163, 0.5, 1.0, (130, 60, 1300), 0, "", 2, 0.5, (180, 60, 500), 60),
    "키캡뽑음_5 전체": (-28, 36, 11.5, MID + Vector((0.05, -0.1, 0)), 60, 2.0, 300, 0.6, 1.1, (130, 60, 1200), 20, "", 1, 0.5, (180, 66, 600), 80),
    # 이음부
    "연결_1 분리": (-24, 26, 8.4, at(172, 118, 34), 60, 2.4, 205, 0.4, 1.2, (120, 60, 1300), 14, "", 2, 0.5, (180, 60, 400)),
    "연결_2 턱 (턴테이블 쪽)": (58, 36, 3.3, at(160, 142, 14), 60, 3.2, 250, 0.8, 1.4, (130, 60, 1900), 8, "", 2, 0.5),
    "연결_3 포고핀 (키 유닛 밑면)": (-62, -38, 3.0, at(166, 142, 17), 60, 3.2, 250, 0.8, 1.3, (120, -55, 1500), 0, "", 2, 0.5, (30, -50, 300)),
    "연결_4 단면 닿기 전": (0, 5, 1.9, at(163, 142.5, 21), 100, 6.0, 250, 0.6, 1.0, (40, 45, 900), 8, "", 2, 0.5),
    "연결_5 단면 결합": (0, 5, 1.9, at(163, 142.5, 21), 100, 6.0, 250, 0.6, 1.0, (40, 45, 900), 8, "", 2, 0.5),
}
# 컷의 상태: 축을 옮기는 양 (mm), 끌 컬렉션, 단면
STATES = {
    "키캡뽑음_1 비스듬히": {"축 턴테이블": (-AWAY, 0, 0), "축 키캡": (0, 0, AWAY), "숨김": "결합 손나사"},
    "키캡뽑음_2 위": {"축 턴테이블": (-AWAY, 0, 0), "축 키캡": (0, AWAY, 0), "숨김": "결합 손나사"},
    "키캡뽑음_3 접사": {"축 키캡": (0, 0, AWAY)},
    "키캡뽑음_4 키캡 띄움": {"축 턴테이블": (-AWAY, 0, 0), "축 키캡": (0, 0, 45), "숨김": "결합 손나사"},
    "키캡뽑음_5 전체": {"축 키캡": (0, 0, AWAY)},
    "연결_1 분리": {"축 키 유닛": (55, 0, 42), "숨김": "결합 손나사"},
    "연결_2 턱 (턴테이블 쪽)": {"축 키 유닛": (AWAY, 0, 0), "숨김": "결합 손나사"},
    "연결_3 포고핀 (키 유닛 밑면)": {"축 턴테이블": (-AWAY, 0, 0), "숨김": "결합 손나사,바닥"},
    "연결_4 단면 닿기 전": {"축 키 유닛": (0, 0, 12), "숨김": "결합 손나사", "단면": True},
    "연결_5 단면 결합": {"단면": True},
}
FLOOR_Z = -1.0                                   # 실리콘 발 밑 (mm)
# 배치 이름 → [(자세, x, y, z, 돌림)] : 갑 밑면 중심 위치 (mm). 눕힘 = 높이 23, 세움 = 높이 88
PACKS = {
    "왼쪽 눕힘": [("눕힘", -205, 30, FLOOR_Z, 0)],
    "앞 눕힘": [("눕힘", 5, -48, FLOOR_Z, 4)],
    "두 갑": [("눕힘", -208, 34, FLOOR_Z, 0), ("눕힘", -207, 35, FLOOR_Z + 23, 5)],
    "세움": [("세움", -35, -32, FLOOR_Z, -8)],
    "오른쪽 눕힘": [("눕힘", 350, -42, FLOOR_Z, -6)],
    "원반 위": [("눕힘", 0, 142.5, 51.8, 24)],
}


def packs(sc):
    """비교용 담배갑. 모델: "Cigarette packs" (Noahouou, Sketchfab 9bd8adc4cf074a0e85277acd3d6333e9, CC BY 4.0).
    out/blender/cig/cigarette_packs.glb에서 닫힌 갑 하나만 써서 88 × 55 × 23 mm(킹사이즈 20개비)에 맞춘다."""
    f = OUT / "cig" / "cigarette_packs.glb"
    if not f.exists():
        say("담배갑 모델 없음: 비교 컷 생략")
        return
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(f))
    bpy.context.view_layer.update()
    new = [o for o in bpy.data.objects if o not in before]
    src = next(o for o in new if o.type == "MESH" and o.material_slots[0].material.name == "Case_base")
    me = src.data.copy()
    me.transform(src.matrix_world)
    for o in new:
        bpy.data.objects.remove(o)
    v = np.empty(3 * len(me.vertices), np.float32)
    me.vertices.foreach_get("co", v)
    v = v.reshape(-1, 3).astype(float)
    best = None                                  # 비스듬히 놓인 갑을 축에 맞춘다: 바닥 넓이가 가장 작은 각도
    for t in np.radians(np.arange(0, 180, 0.1)):
        x, y = v[:, 0] * math.cos(t) + v[:, 1] * math.sin(t), v[:, 1] * math.cos(t) - v[:, 0] * math.sin(t)
        area = np.ptp(x) * np.ptp(y)
        if np.ptp(x) > np.ptp(y) and (best is None or area < best[0]):
            best = (area, x, y)
    w = np.c_[best[1], best[2], v[:, 2]]
    say("담배갑 모델 비율", (np.ptp(w, 0) / np.ptp(w, 0)[2] * 88).round(1).tolist(), "→ 55 × 23 × 88")
    w = (w - (w.min(0) + w.max(0)) / 2) / np.ptp(w, 0) * (55, 23, 88)
    lying = np.c_[-w[:, 2], w[:, 0], -w[:, 1]]   # 앞면이 위로, 뚜껑이 왼쪽 (회전만: 글자가 뒤집히지 않는다)
    m = me.materials[0]
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Roughness"].default_value = 0.42
    b.inputs["Coat Weight"].default_value, b.inputs["Coat Roughness"].default_value = 0.8, 0.06       # 셀로판
    m.name = "담배갑"
    shapes = {}
    for nm, q in (("세움", w), ("눕힘", lying)):
        d = me.copy()
        d.vertices.foreach_set("co", ((q - (0, 0, q[:, 2].min())) * MM).astype(np.float32).ravel())
        d.update()
        d.shade_smooth()
        d.name = "담배갑 " + nm
        shapes[nm] = d
    root = collection("비교용 담배갑", sc.collection)
    for nm, items in PACKS.items():
        c = collection("담배갑_" + nm, root)
        c.hide_render = c.hide_viewport = True
        for pose, x, y, z, turn in items:
            o = bpy.data.objects.new("담배갑 " + nm, shapes[pose])
            o.location, o.rotation_euler.z = at(x, y, z), math.radians(turn)
            c.objects.link(o)


def softbox(name, col, at, look, size, power, color):
    """가장자리로 갈수록 어두워지는 면광: 광택면에 비쳐도 네모난 경계가 보이지 않는다."""
    d = bpy.data.lights.new(name, "AREA")
    d.shape, d.size, d.size_y, d.energy, d.color = "RECTANGLE", *size, power, color
    d.use_nodes = True
    n, l = d.node_tree.nodes, d.node_tree.links
    em = next(x for x in n if x.type == "EMISSION")
    geo, sub, ln, r = (n.new(k) for k in ("ShaderNodeNewGeometry", "ShaderNodeVectorMath", "ShaderNodeVectorMath", "ShaderNodeMapRange"))
    sub.operation, ln.operation, r.interpolation_type = "SUBTRACT", "LENGTH", "SMOOTHSTEP"
    sub.inputs[1].default_value = (0.5, 0.5, 0)
    r.inputs["From Min"].default_value, r.inputs["From Max"].default_value = 0.08, 0.5
    r.inputs["To Min"].default_value, r.inputs["To Max"].default_value = 1, 0
    l.new(geo.outputs["Parametric"], sub.inputs[0])
    l.new(sub.outputs[0], ln.inputs[0])
    l.new(ln.outputs["Value"], r.inputs["Value"])
    l.new(r.outputs[0], em.inputs["Strength"])
    o = bpy.data.objects.new(name, d)
    col.objects.link(o)
    o.location = at
    o.rotation_euler = (Vector(look) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    o.visible_camera = False
    return o


def polar(az, el, d):
    a, e = math.radians(az), math.radians(el)
    return Vector((d * math.cos(e) * math.sin(a), -d * math.cos(e) * math.cos(a), d * math.sin(e)))


def stage(sc):
    cams, lights = collection("완성품 카메라", sc.collection), bpy.data.collections["조명"]
    me = bpy.data.meshes.new("바닥")
    R = 9.0
    me.from_pydata([(-R, -R, 0), (R, -R, 0), (R, R, 0), (-R, R, 0)], [], [(0, 1, 2, 3)])
    me.materials.append(floor_mat())
    fl = bpy.data.objects.new("바닥", me)
    fl.location = (MID.x, MID.y, (-1.02 - ORIGIN[2]) * MM)            # 실리콘 발 밑
    collection("바닥", sc.collection).objects.link(fl)
    for o in lights.objects:                                         # PCB만 찍을 때의 조명은 끄고 완성품용을 따로 둔다
        o.hide_render = o.hide_viewport = True
    rig = collection("완성품 조명", sc.collection)
    for x in (-1, 1):                                                # 옆 띠: 투명한 모서리에 가는 하이라이트
        softbox("옆 띠 " + ("왼쪽" if x < 0 else "오른쪽"), rig, MID + Vector((7.5 * x, 1.5, 1.6)), MID, (0.5, 6.0), 60,
                (0.62, 0.80, 1) if x < 0 else (1, 0.82, 0.62))
    # 배경: 화면에서 곧장(또는 투명 부품만 지나) 배경에 닿으면 검정, 반사·확산으로 닿으면 HDRI
    n, l = sc.world.node_tree.nodes, sc.world.node_tree.links
    lp = next(x for x in n if x.type == "LIGHT_PATH")
    mx = next(x for x in n if x.type == "MIX_SHADER")
    add, cmp = n.new("ShaderNodeMath"), n.new("ShaderNodeMath")
    add.operation, cmp.operation = "ADD", "LESS_THAN"
    cmp.inputs[1].default_value = 0.5
    l.new(lp.outputs["Diffuse Depth"], add.inputs[0])
    l.new(lp.outputs["Glossy Depth"], add.inputs[1])
    l.new(add.outputs[0], cmp.inputs[0])
    l.new(cmp.outputs[0], mx.inputs[0])
    for nm, (az, el, d, look, lens, fstop, rot, sky, ex, key, *extra) in SHOTS.items():
        off = polar(az, el, d)
        cd = bpy.data.cameras.new(nm)
        cam = bpy.data.objects.new(nm, cd)
        cams.objects.link(cam)
        cam.location = look + off
        cam.rotation_euler = (-off).to_track_quat("-Z", "Y").to_euler()
        cd.lens, cd.clip_start, cd.clip_end = lens, 0.01, 100
        cd.dof.use_dof, cd.dof.focus_distance, cd.dof.aperture_fstop, cd.dof.aperture_blades = True, d, fstop, 9
        kl = softbox("주광_" + nm, rig, look + polar(az + key[0], key[1], 7.5), look, (4.5, 3.0), key[2], (1, 0.95, 0.89))
        kl.hide_render = kl.hide_viewport = nm != "완성_대표"         # 컷마다 하나만 켠다 (cad/assembly_render.py)
        if len(extra) > 4:
            ka, ke, kw = extra[4]
            c = at(273, 150, 30)
            k2 = softbox("건반광_" + nm, rig, c + polar(az + ka, ke, 4.5), c, (2.6, 2.0), kw, (1, 0.96, 0.90))
            k2.light_linking.receiver_collection = bpy.data.collections[KEY]
            k2.hide_render = k2.hide_viewport = True
        if len(extra) > 5:                    # 금박광: 금이 카메라로 되비추는 자리의 크고 약한 면광 (금은 90%, 아크릴은 10%쯤 반사)
            # 두 유닛의 레진 윗면도 함께 은은하게 밝아진다
            for tag, unit, c in (("", KEY, at(273, 150, 20)), ("2", TT, at(0, 142.5, 20))):
                v = cam.location - c
                m = Vector((-v.x, -v.y, v.z)).normalized()
                k3 = softbox(f"금박광{tag}_" + nm, rig, c + m * 4.5, c, (5.6, 5.0), extra[5], (1, 0.95, 0.88))
                # 편광 필터 흉내: 상판 2면 + 시트 2면을 들어갔다 나온 빛(투과 8번)에만 보인다. 아크릴 겉면에 비치면 6번 이하다
                n3, l3 = k3.data.node_tree.nodes, k3.data.node_tree.links
                em = next(x for x in n3 if x.type == "EMISSION")
                lp3, gt, mul = n3.new("ShaderNodeLightPath"), n3.new("ShaderNodeMath"), n3.new("ShaderNodeMath")
                gt.operation, gt.inputs[1].default_value, mul.operation = "GREATER_THAN", 6.5, "MULTIPLY"
                l3.new(lp3.outputs["Transmission Depth"], gt.inputs[0])
                l3.new(em.inputs["Strength"].links[0].from_socket, mul.inputs[0])
                l3.new(gt.outputs[0], mul.inputs[1])
                l3.new(mul.outputs[0], em.inputs["Strength"])
                k3.light_linking.receiver_collection = bpy.data.collections[unit]
                k3.hide_render = k3.hide_viewport = True
        cam["HDRI 회전"], cam["HDRI 세기"], cam["노출"] = float(rot), float(sky), float(ex)
        cam["LED 밝기"], cam["담배갑"] = float(extra[0] if extra else 25), extra[1] if len(extra) > 1 else ""
        for k, v in STATES.get(nm, {}).items():
            cam[k] = [x * MM for x in v] if isinstance(v, tuple) else v
        cam["무지개 바퀴"], cam["옆 띠"] = float(extra[2] if len(extra) > 2 else 2), float(extra[3] if len(extra) > 3 else 1)
    sc.camera = bpy.data.objects["완성_대표"]
    cy = sc.cycles
    cy.max_bounces, cy.transmission_bounces, cy.transparent_max_bounces = 32, 28, 16       # 투명 부품이 여러 겹
    cy.glossy_bounces = 10
    sc.render.resolution_x, sc.render.resolution_y = 2560, 1440


try:
    main()
    say("DONE")
except BaseException:
    say(traceback.format_exc())
(OUT / "assembly_check.txt").write_text("\n".join(log), encoding="utf-8")
