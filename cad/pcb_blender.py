"""메인 PCB를 블렌더 장면(out/blender/pcb_main.blend)으로 만든다. 블렌더 안에서 실행한다.

  kicad-cli pcb export glb --subst-models --include-tracks --include-pads --include-zones \
      --include-silkscreen --include-soldermask -f -o out/blender/main.glb pcb/main/HebuIIDXPico_main.kicad_pcb
  blender --background --factory-startup --python cad/pcb_blender.py -- [--render 샘플수]

HDRI(선택): https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/4k/studio_small_08_4k.hdr 를 out/blender/에 둔다.
카메라: 카메라, 카메라_뒷면, 카메라_정면, 카메라_뒷면_정면, 카메라_피코/소켓/포고/배선

외형은 STEP과 같다: 검은 마스크, 마스크를 연 곳만 금도금, 흰 실크.
마스크 아래 동박은 실제 기판처럼 살짝 솟은 요철과 옅은 명암으로만 보인다 (동박을 위·아래에서 찍은 그림을 쓴다).
"""
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out" / "blender"
S = 10.0                                  # 1 단위 = 10 cm
MM = S / 1000
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
SAMPLES = int(args[args.index("--render") + 1]) if "--render" in args else 0

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
bpy.ops.import_scene.gltf(filepath=str(OUT / "main.glb"))

# 메시마다 변환을 적용해 보드 중심을 원점으로
bpy.context.view_layer.update()
meshes = [o for o in sc.objects if o.type == "MESH"]
body = next(o for o in meshes if any(m and m.name == "mat_29" for m in o.data.materials))
pts = [body.matrix_world @ v.co for v in body.data.vertices]
lo = Vector(min(p[i] for p in pts) for i in range(3))
hi = Vector(max(p[i] for p in pts) for i in range(3))
mid = (lo + hi) / 2
ref = {}                                  # 메시 → 부품 번호
for o in meshes:
    t = o
    while t.parent and t.parent.parent:
        t = t.parent
    ref[o] = t.name.split(".")[0]
for o in meshes:
    if o.data.users > 1:
        o.data = o.data.copy()
    o.data.transform(o.matrix_world)
    for v in o.data.vertices:
        v.co = (v.co - mid) * S
    o.parent = None
    o.matrix_world.identity()
for o in [o for o in sc.objects if o.type != "MESH"]:
    bpy.data.objects.remove(o)
W, H, T = ((hi - lo) * S)
print("board", W, H, T, len(meshes))


def by_mat(*names):
    return [o for o in meshes if any(m and m.name in names for m in o.data.materials)]


copper = by_mat("mat_23", "mat_24")
pad_objs = by_mat("mat_24")


# ── 동박 그림 (위·아래에서 직교로) ───────────────────────────────
def bake(side, kind, objs):
    img = OUT / f"{kind}_{side}.png"
    if img.exists() and img.stat().st_mtime > (OUT / "main.glb").stat().st_mtime:
        return
    s = bpy.data.scenes.new("bake_" + side)
    em = bpy.data.materials.new("bake_" + side)
    em.use_nodes = True
    nt = em.node_tree
    nt.nodes.clear()
    e, o = nt.nodes.new("ShaderNodeEmission"), nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(e.outputs[0], o.inputs[0])
    sign = 1 if side == "top" else -1
    for c in objs:
        s.collection.objects.link(c)
    cam = bpy.data.objects.new("bakecam", bpy.data.cameras.new("bakecam"))
    s.collection.objects.link(cam)
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = max(W, H)
    # 판 가운데에서 잘라 반대쪽 동박이 찍히지 않게
    cam.location = (0, 0, sign)
    cam.data.clip_start, cam.data.clip_end = 0.01, 1.0
    cam.rotation_euler = (0, 0, 0) if side == "top" else (math.pi, 0, 0)
    s.camera = cam
    s.world = bpy.data.worlds.new("bake")
    s.world.use_nodes = True
    s.world.node_tree.nodes["Background"].inputs[0].default_value = (0, 0, 0, 1)
    s.render.engine = "CYCLES"
    gpu(s)
    s.cycles.samples = 16
    s.cycles.use_denoising = False
    s.view_layers[0].material_override = em
    s.view_settings.view_transform = "Raw"
    s.render.resolution_x, s.render.resolution_y = 8192, round(8192 * H / W)
    s.render.image_settings.file_format = "PNG"
    s.render.image_settings.color_mode = "BW"
    s.render.filepath = str(img)
    bpy.ops.render.render(write_still=True, scene=s.name)
    bpy.data.scenes.remove(s)
    bpy.data.objects.remove(cam)


def relief(side):
    """동박·마스크·비아를 합친 요철 지도 (cad/pcb_relief.py)"""
    bake(side, "copper", copper)
    bake(side, "mask", by_mat("mat_27" if side == "top" else "mat_28"))
    r = subprocess.run([str(ROOT / ".venv/Scripts/python.exe"), str(ROOT / "cad/pcb_relief.py"), side,
                        *(str(v / MM) for v in (W, H)), str(mid.x * 1000), str(-mid.y * 1000)],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr)
    print(r.stdout)
    im = bpy.data.images.load(str(OUT / f"relief_{side}.png"))
    im.colorspace_settings.name = "Non-Color"
    im.pack()
    return im


def gpu(s):
    p = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            p.compute_device_type = kind
        except TypeError:
            continue
        p.get_devices()
        for d in p.devices:
            d.use = d.type == kind
        s.cycles.device = "GPU"
        return


# ── 재질 ─────────────────────────────────────────────────────
def pbsdf(name, color, rough, metal=0.0, coat=0.0, spec=0.5):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Coat Roughness"].default_value = 0.2
    b.inputs["Specular IOR Level"].default_value = spec
    return m


def detail(m, scale, rough=0.0, bump=0.0, color=0.0, bevel=0.0, stretch=(1, 1, 1)):
    """재질에 미세 질감을 더한다. scale: 무늬 크기(mm), rough: 거칠기 흔들림, bump: 요철 높이(mm),
    color: 명암 흔들림, bevel: 모서리 둥글림(mm, 셰이더)."""
    nt = m.node_tree
    n, l = nt.nodes, nt.links
    b = n["Principled BSDF"]
    geo = n.new("ShaderNodeNewGeometry")
    mp = n.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = stretch
    nz = n.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 1 / (scale * MM)
    nz.inputs["Detail"].default_value = 4
    l.new(geo.outputs["Position"], mp.inputs[0])
    l.new(mp.outputs[0], nz.inputs["Vector"])
    if rough:
        r = n.new("ShaderNodeMapRange")
        r.inputs["From Min"].default_value, r.inputs["From Max"].default_value = 0.3, 0.7
        base = b.inputs["Roughness"].default_value
        r.inputs["To Min"].default_value, r.inputs["To Max"].default_value = base - rough, base + rough
        l.new(nz.outputs[0], r.inputs["Value"])
        l.new(r.outputs[0], b.inputs["Roughness"])
    if color:
        c = b.inputs["Base Color"].default_value[:3]
        mix = n.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.inputs[6].default_value = (*(v * (1 - color) for v in c), 1)
        mix.inputs[7].default_value = (*(min(1, v * (1 + color)) for v in c), 1)
        r = n.new("ShaderNodeMapRange")
        r.inputs["From Min"].default_value, r.inputs["From Max"].default_value = 0.3, 0.7
        l.new(nz.outputs[0], r.inputs["Value"])
        l.new(r.outputs[0], mix.inputs[0])
        l.new(mix.outputs[2], b.inputs["Base Color"])
    normal = b.inputs["Normal"].links[0].from_socket if b.inputs["Normal"].is_linked else None
    if bevel:
        bv = n.new("ShaderNodeBevel")
        bv.samples = 4
        bv.inputs["Radius"].default_value = bevel * MM
        normal = bv.outputs[0]
    if bump:
        bp = n.new("ShaderNodeBump")
        bp.inputs["Distance"].default_value = bump * MM
        l.new(nz.outputs[0], bp.inputs["Height"])
        if normal:
            l.new(normal, bp.inputs["Normal"])
        normal = bp.outputs[0]
    if normal:
        l.new(normal, b.inputs["Normal"])
    return m


def led_mat():
    """SK6812MINI-EA 역실장: 노르스름한 에폭시 창은 기판 구멍 속, 앞면(키캡) 쪽에만 있다. 밑면에서는 막힌 흰 몸체만 보인다."""
    m = pbsdf("LED", (0.8, 0.8, 0.76), 0.4)
    nt = m.node_tree
    n, l = nt.nodes, nt.links
    b = n["Principled BSDF"]
    tc, sep = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeVectorMath")
    sep.operation = "DISTANCE"
    flat = n.new("ShaderNodeVectorMath")
    flat.operation = "MULTIPLY"
    flat.inputs[1].default_value = (3.2, 2.8, 0)            # mm, 높이 무시
    sep.inputs[1].default_value = (1.6, 1.4, 0)
    l.new(tc.outputs["Generated"], flat.inputs[0])
    l.new(flat.outputs[0], sep.inputs[0])
    win = n.new("ShaderNodeMapRange")
    win.inputs["From Min"].default_value, win.inputs["From Max"].default_value = 1.02, 0.97
    l.new(sep.outputs["Value"], win.inputs["Value"])
    xyz, up, lens = n.new("ShaderNodeSeparateXYZ"), n.new("ShaderNodeMath"), n.new("ShaderNodeMath")
    up.operation, up.inputs[1].default_value = "GREATER_THAN", 0.35     # 창 바닥이 몸체 높이의 0.44에 있다. 밑면 홈은 0.12 아래
    lens.operation = "MULTIPLY"
    l.new(tc.outputs["Generated"], xyz.inputs[0])
    l.new(xyz.outputs["Z"], up.inputs[0])
    l.new(win.outputs[0], lens.inputs[0])
    l.new(up.outputs[0], lens.inputs[1])
    mix = n.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs[6].default_value = (0.8, 0.8, 0.76, 1)
    mix.inputs[7].default_value = (0.62, 0.50, 0.22, 1)
    l.new(lens.outputs[0], mix.inputs[0])
    l.new(mix.outputs[2], b.inputs["Base Color"])
    l.new(lens.outputs[0], b.inputs["Coat Weight"])
    b.inputs["Coat Roughness"].default_value = 0.05
    return m


def fr4_mat():
    """라우터로 자른 유리섬유 단면: 두께 방향으로 층이 보인다."""
    m = pbsdf("FR4", (0.46, 0.27, 0.085), 0.6)
    return detail(m, 0.25, rough=0.1, bump=0.03, color=0.45, stretch=(0.25, 0.25, 3))


def mask_mat(side, im):
    m = pbsdf("솔더마스크_" + side, (0.006, 0.006, 0.007), 0.33)
    nt = m.node_tree
    n, l = nt.nodes, nt.links
    b = n["Principled BSDF"]
    geo = n.new("ShaderNodeNewGeometry")
    mp = n.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1 / W, (1 if side == "top" else -1) / H, 1)
    mp.inputs["Location"].default_value = (0.5, 0.5, 0)
    tex = n.new("ShaderNodeTexImage")
    tex.image = im
    tex.extension = "EXTEND"
    l.new(geo.outputs["Position"], mp.inputs[0])
    l.new(mp.outputs[0], tex.inputs[0])
    tex.interpolation = "Cubic"
    ch = n.new("ShaderNodeSeparateColor")
    l.new(tex.outputs[0], ch.inputs[0])

    def mix(fac, a, b):
        x = n.new("ShaderNodeMix")
        x.data_type = "RGBA"
        for sock, v in ((x.inputs[6], a), (x.inputs[7], b)):
            if isinstance(v, tuple):
                sock.default_value = (*v, 1)
            else:
                l.new(v, sock)
        l.new(fac, x.inputs[0])
        return x.outputs[2]

    # 유리섬유 직조: 0.45 mm 간격의 가로·세로 실
    weave = []
    for axis in ("X", "Y"):
        wv = n.new("ShaderNodeTexWave")
        wv.bands_direction = axis
        wv.inputs["Scale"].default_value = 70
        wv.inputs["Distortion"].default_value = 0.6
        wv.inputs["Detail Scale"].default_value = 0.2
        l.new(geo.outputs["Position"], wv.inputs[0])
        weave.append(wv.outputs["Fac"])
    cloth = n.new("ShaderNodeMath")
    cloth.operation = "MAXIMUM"
    l.new(weave[0], cloth.inputs[0])
    l.new(weave[1], cloth.inputs[1])
    bare = mix(cloth.outputs[0], (0.001, 0.001, 0.0013), (0.004, 0.004, 0.0042))   # 동박 없는 곳
    pour = mix(cloth.outputs[0], (0.013, 0.0125, 0.0125), (0.018, 0.017, 0.0165))       # 동박 위: 조금 밝고 따뜻하다
    col = mix(ch.outputs[0], bare, pour)
    col = mix(ch.outputs[2], col, (0.15, 0.105, 0.055))                             # 모서리: 마스크가 얇다
    l.new(col, b.inputs["Base Color"])
    b.inputs["Specular IOR Level"].default_value = 0.22
    b.inputs["Coat Weight"].default_value = 0.12
    b.inputs["Coat Roughness"].default_value = 0.16
    wb = n.new("ShaderNodeBump")
    wb.inputs["Distance"].default_value = 0.0012 * MM
    l.new(cloth.outputs[0], wb.inputs["Height"])
    bump = n.new("ShaderNodeBump")
    bump.inputs["Distance"].default_value = 0.11 * MM       # 동박 35 um에 마스크가 흘러내린 턱을 보태 조금 과장
    l.new(ch.outputs[1], bump.inputs["Height"])
    l.new(wb.outputs[0], bump.inputs["Normal"])
    l.new(bump.outputs[0], b.inputs["Normal"])
    l.new(bump.outputs[0], b.inputs["Coat Normal"])
    return m


# ── 피코: 검은 마스크 + 흰 실크 로고 (로고 파일은 git 제외, 없으면 로고 없이) ─────────
PICO_LOGO = ROOT / "pcb" / "art_local" / "raspberry_pi_logo.json"     # 높이 1, 중심 원점인 윤곽 목록


def black_pico(silk):
    black = detail(pbsdf("피코 마스크", (0.006, 0.006, 0.007), 0.33), 0.12, rough=0.012, bump=0.0003)
    pcb = []
    for o in bpy.context.scene.objects:
        if o.type == "MESH":
            for s in o.material_slots:
                if s.material and s.material.name.split(".")[0] == "mat_4":
                    s.material = black
                    pcb.append(o)
    if not PICO_LOGO.exists() or not pcb:
        print("피코 로고 없이 진행")
        return
    co = [v.co for o in pcb for v in o.data.vertices]
    x0, x1 = min(c.x for c in co), max(c.x for c in co)
    y0, y1 = min(c.y for c in co), max(c.y for c in co)
    cu = bpy.data.curves.new("피코 로고", "CURVE")
    cu.dimensions, cu.fill_mode = "2D", "BOTH"
    cu.extrude = 0.00005                          # 실크 두께 10 um
    for ring in json.loads(PICO_LOGO.read_text()):
        sp = cu.splines.new("POLY")
        sp.points.add(len(ring) - 1)
        for p, (x, y) in zip(sp.points, ring):
            p.co = (x * 0.08, y * 0.08, 0, 1)     # 높이 8 mm
        sp.use_cyclic_u = True
    cu.materials.append(silk)
    o = bpy.data.objects.new("피코 로고", cu)
    bpy.context.scene.collection.objects.link(o)
    # USB 반대편 빈 자리: 피코 중심에서 15.3 mm
    o.location = ((x0 + x1) / 2 - 0.153, (y0 + y1) / 2, max(c.z for c in co) + 0.00006)
    print("pico", x0, x1, y0, y1, o.location)


top, bot = relief("top"), relief("bottom")
gold = detail(pbsdf("금도금", (1.0, 0.58, 0.17), 0.3, 1.0), 0.05, rough=0.025, bump=0.0003)
gold_pin = detail(pbsdf("금 접점", (1.0, 0.62, 0.22), 0.18, 1.0), 0.3, rough=0.05)
tin = detail(pbsdf("주석 단자", (0.74, 0.74, 0.72), 0.36, 1.0), 0.2, rough=0.07, bump=0.0015, bevel=0.04)
lead = detail(pbsdf("리드", (0.70, 0.70, 0.69), 0.3, 1.0), 0.4, rough=0.05, bevel=0.02)
solder = detail(pbsdf("납", (0.78, 0.78, 0.77), 0.26, 1.0), 0.6, rough=0.06, bump=0.012)
steel = detail(pbsdf("스테인리스", (0.60, 0.59, 0.57), 0.28, 1.0), 0.1, rough=0.05, bump=0.0003, stretch=(0.06, 1, 1))
silk = detail(pbsdf("실크", (0.80, 0.80, 0.77), 0.65), 0.08, rough=0.1, bump=0.006, color=0.06)
mold = detail(pbsdf("IC 몰드", (0.016, 0.016, 0.017), 0.55), 0.04, rough=0.1, bump=0.004, color=0.25, bevel=0.04)
nylon = detail(pbsdf("검은 나일론", (0.012, 0.012, 0.013), 0.42), 0.08, rough=0.08, bump=0.004, bevel=0.06)
plastic = pbsdf("검은 수지", (0.010, 0.010, 0.011), 0.4)
mlcc = detail(pbsdf("MLCC", (0.36, 0.215, 0.12), 0.42), 0.06, rough=0.08, bump=0.003, color=0.14, bevel=0.05)
white = pbsdf("흰 수지", (0.78, 0.78, 0.75), 0.38)
etch = pbsdf("레이저 각인", (0.30, 0.30, 0.29), 0.7)
masks = {s: detail(mask_mat(s, im), 0.12, rough=0.012, bump=0.0003) for s, im in (("top", top), ("bottom", bot))}
NEW = {
    0: plastic, 1: gold_pin, 2: steel, 3: gold, 5: plastic, 6: gold_pin, 7: mold, 8: white, 9: lead, 10: white,
    11: steel, 12: tin, 13: mlcc, 14: tin, 15: mlcc,
    16: detail(pbsdf("저항 알루미나", (0.80, 0.79, 0.74), 0.55), 0.06, rough=0.08, color=0.06, bevel=0.03),
    17: detail(pbsdf("저항 보호 유리", (0.010, 0.010, 0.012), 0.22, coat=0.4), 0.2, rough=0.05, bump=0.004),
    18: mold, 19: lead, 20: etch, 21: led_mat(), 22: lead, 23: gold, 24: gold, 25: silk, 26: silk,
    27: masks["top"], 28: masks["bottom"], 29: fr4_mat(),
}
for o in meshes:
    size = sorted(round((max(v.co[i] for v in o.data.vertices) - min(v.co[i] for v in o.data.vertices)) / MM, 1)
                  for i in range(3))
    for s in o.material_slots:
        if s.material and s.material.name.startswith("mat_"):
            i = int(s.material.name[4:].split(".")[0])
            if i in NEW:
                s.material = NEW[i]
    # STEP에 색이 없는 부품은 번호와 크기로 고른다
    if not any(s.material for s in o.material_slots):
        if ref[o].startswith("J"):
            m = gold_pin                                  # 포고핀
        elif len(o.data.polygons) > 5000:
            m = nylon                                     # 핫스왑 소켓 몸체
        elif size[2] == 5.1:
            m = steel                                     # 택트 스위치 덮개
        elif size[2] == 2.5:
            m = plastic                                   # 택트 스위치 누름쇠
        else:
            m = lead                                      # 소켓·스위치 단자
        o.data.materials.clear()
        o.data.materials.append(m)


# 납은 패드 가장자리에서 볼록하게 솟는다: 패드마다 둥근 네모 돔
def bead_mesh(beads):
    vs, fs = [], []
    RINGS, SEG = 10, 48
    for x, y, z, a, b, up in beads:
        top = min(max(0.42 * min(a, b), 0.05 * MM), 0.24 * MM)
        base = len(vs)
        vs.append((x, y, z + up * top))
        for i in range(1, RINGS + 1):
            t = math.sin(i / RINGS * math.pi / 2)            # 가장자리로 갈수록 촘촘하게
            for k in range(SEG):
                th = 2 * math.pi * k / SEG
                c, s = math.cos(th), math.sin(th)
                q = (abs(c) ** 5 + abs(s) ** 5) ** (-1 / 5)  # 둥근 네모
                vs.append((x + a * t * q * c, y + b * t * q * s, z + up * top * (1 - t ** 2.6)))
        for k in range(SEG):
            tri = (base, base + 1 + k, base + 1 + (k + 1) % SEG)
            fs.append(tri if up > 0 else tri[::-1])
            for i in range(RINGS - 1):
                p, q = base + 1 + i * SEG, base + 1 + (i + 1) * SEG
                f = (p + k, q + k, q + (k + 1) % SEG, p + (k + 1) % SEG)
                fs.append(f if up > 0 else f[::-1])
    me = bpy.data.meshes.new("납땜")
    me.from_pydata(vs, [], fs)
    me.shade_smooth()
    me.materials.append(solder)
    sc.collection.objects.link(bpy.data.objects.new("납땜", me))


# 부품이 얹힌 패드는 납이 덮고, 빈 패드는 금도금이 드러난다
def solder_pads():
    boxes = []
    for o in meshes:
        if ref[o][:1] in "CRUDJS" and not ref[o].startswith("=>"):
            co = [v.co for v in o.data.vertices]
            boxes.append((min(c.x for c in co), max(c.x for c in co), min(c.y for c in co), max(c.y for c in co),
                          sum(c.z for c in co) > 0))
    for o in by_mat(gold.name):
        if ref[o] != PAD_REF:
            continue
        me = o.data
        me.materials.append(solder)
        par = list(range(len(me.vertices)))

        def find(i):
            while par[i] != i:
                par[i] = par[par[i]]
                i = par[i]
            return i
        seen = {}                                         # 면마다 갈라진 꼭짓점을 좌표로 잇는다
        for v in me.vertices:
            key = tuple(round(c, 5) for c in v.co)
            par[find(v.index)] = find(seen.setdefault(key, v.index))
        for e in me.edges:
            par[find(e.vertices[0])] = find(e.vertices[1])
        isl = {}
        for v in me.vertices:
            isl.setdefault(find(v.index), []).append(v.co)
        wet, beads = set(), []
        for k, co in isl.items():
            x = (min(c.x for c in co) + max(c.x for c in co)) / 2
            y = (min(c.y for c in co) + max(c.y for c in co)) / 2
            up = sum(c.z for c in co) > 0
            g = 0.4 * MM
            if any(u == up and a - g < x < b + g and c - g < y < d + g for a, b, c, d, u in boxes):
                wet.add(k)
                z = [c.z for c in co]
                if max(z) - min(z) < 0.3 * MM:
                    beads.append((x, y, max(z) if up else min(z), max(c.x for c in co) - x,
                                  max(c.y for c in co) - y, 1 if up else -1))
        for f in me.polygons:
            if find(f.vertices[0]) in wet:
                f.material_index = len(me.materials) - 1
        bead_mesh(beads)
        print("pads", len(isl), "soldered", len(wet))


PAD_REF = next(ref[o] for o in meshes if o.data.materials and o in pad_objs)
solder_pads()


# ── 각인: RP2040, 저항값 (1% 저항은 EIA-96 코드) ──────────────────
def label(text, loc, size, up, turn, mat):
    cu = bpy.data.curves.new("각인 " + text, "FONT")
    cu.body, cu.size = text, size * MM
    cu.align_x, cu.align_y = "CENTER", "CENTER"
    cu.materials.append(mat)
    o = bpy.data.objects.new("각인 " + text, cu)
    sc.collection.objects.link(o)
    o.location = loc
    m = Matrix.Rotation(0 if up else math.pi, 4, "Y") @ Matrix.Rotation(math.pi / 2 if turn else 0, 4, "Z")
    o.rotation_euler = m.to_euler()


def eia96(value):
    m = re.fullmatch(r"([\d.]+)\s*([kKM]?)(\d*)", value.replace("R", "").strip())
    if not m or not float(m[1]):
        return None
    ohm = float(m[1] + ("." + m[3] if m[3] else "")) * {"": 1, "k": 1e3, "K": 1e3, "M": 1e6}[m[2]]
    e = math.floor(math.log10(ohm)) - 2
    sig = round(ohm / 10 ** e)
    codes = [round(100 * 10 ** (i / 96)) for i in range(96)]
    near = min(range(96), key=lambda i: abs(codes[i] - sig))
    if abs(codes[near] - sig) > 0.01 * sig or not -3 <= e <= 5:
        return None
    return f"{near + 1:02d}" + {-3: "Z", -2: "Y", -1: "X", 0: "A", 1: "B", 2: "C", 3: "D", 4: "E", 5: "F"}[e]


pcb_text = (ROOT / "pcb/main/HebuIIDXPico_main.kicad_pcb").read_text(encoding="utf-8")
values = {}
for f in pcb_text.split("\n\t(footprint ")[1:]:
    a, b = re.search(r'"Reference" "([^"]*)"', f), re.search(r'"Value" "([^"]*)"', f)
    if a and b:
        values[a[1]] = b[1]
print("R", {k: (v, eia96(v)) for k, v in values.items() if k[0] == "R"})
for o in list(meshes):
    if not ref[o].startswith("=>"):
        o.name = ref[o]
    co = [v.co for v in o.data.vertices]
    a = Vector(min(c[i] for c in co) for i in range(3))
    b = Vector(max(c[i] for c in co) for i in range(3))
    c, d = (a + b) / 2, (b - a) / MM
    if re.fullmatch(r"R\d+", ref[o]) and eia96(values.get(ref[o], "")):
        up = c.z > 0
        label(eia96(values[ref[o]]), (c.x, c.y, b.z + 0.004 * MM if up else a.z - 0.004 * MM), 0.5, up, d.y > d.x, silk)
    if ref[o] == "U1" and abs(d.x - 7) < 0.1 and abs(d.y - 7) < 0.1:
        label("RP2040", (c.x, c.y + 0.8 * MM, b.z + 0.004 * MM), 1.35, True, False, etch)
        label("Raspberry Pi", (c.x, c.y - 0.7 * MM, b.z + 0.004 * MM), 0.8, True, False, etch)
black_pico(silk)


# ── 스위치 ×11, 2U 스태빌 ×7 (메시는 cad/pcb_switch_models.py, 없으면 보드만) ─────────
def soft_plastic(name, color, rough, sss=0.12, grain=0.004):
    m = pbsdf(name, color, rough)
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Subsurface Weight"].default_value = sss
    b.inputs["Subsurface Radius"].default_value = (1.0, 0.45, 0.25)
    b.inputs["Subsurface Scale"].default_value = 0.6 * MM
    return detail(m, 0.12, rough=0.05, bump=grain, color=0.04, bevel=0.07)


def switches():
    parts = ROOT / "out/blender/parts"
    if not (parts / "sw_top.stl").exists():
        print("스위치 메시 없음: 보드만")
        return
    # 80Retros x HMX Volume 0-T 실물 사진의 색: 진갈색 PA12 상부, 캐러멜 P4 하부, 아이보리 POM+TPE 스템
    stem = soft_plastic("V0-T 스템 POM", (0.80, 0.73, 0.56), 0.34, 0.25, 0.001)
    black = soft_plastic("스태빌 POM", (0.012, 0.012, 0.013), 0.36, 0.0)
    wire = detail(pbsdf("스태빌 철사", (0.66, 0.65, 0.62), 0.2, 1.0), 0.15, rough=0.06)
    mats = {
        "sw_top": soft_plastic("V0-T 상부 PA12", (0.098, 0.024, 0.014), 0.36),
        "sw_bottom": soft_plastic("V0-T 하부 P4", (0.50, 0.125, 0.032), 0.42, 0.2),
        "sw_stem": stem, "sw_damper": stem,
        "sw_leaf": detail(pbsdf("접점판", (0.80, 0.60, 0.36), 0.25, 1.0), 0.2, rough=0.05), "sw_spring": wire,
        "stab_wire": wire,
        "washer": pbsdf("절연 와셔", (0.22, 0.05, 0.02), 0.6),
        "screw": detail(pbsdf("M2 나사", (0.62, 0.60, 0.57), 0.28, 1.0), 0.2, rough=0.08),
    }
    mats["sw_contact"] = mats["sw_leaf"]
    lib = {}
    for f in sorted(parts.glob("*.stl")):
        bpy.ops.wm.stl_import(filepath=str(f), global_scale=MM)
        o = bpy.context.object
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.mesh.remove_doubles(threshold=0.0005 * MM)
        bpy.ops.object.mode_set(mode="OBJECT")
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        bpy.ops.object.shade_smooth_by_angle(angle=math.radians(28))
        o.data.materials.clear()
        o.data.materials.append(next((m for k, m in mats.items() if k in f.stem), black))
        lib[f.stem] = o.data
        bpy.data.objects.remove(o)
    cols = {}
    for nm in ("스위치", "스태빌"):
        cols[nm] = bpy.data.collections.new(nm)
        sc.collection.children.link(cols[nm])
    top_z = T / 2 + 0.045 * MM
    logo = bpy.data.curves.new("HMX", "FONT")             # 상부 하우징 윗면의 음각 (핀 쪽 띠)
    logo.body, logo.size, logo.align_x, logo.align_y = "HMX", 1.15 * MM, "CENTER", "CENTER"
    logo.materials.append(pbsdf("V0-T 음각", (0.045, 0.011, 0.007), 0.5))
    for f in pcb_text.split("\n\t(footprint ")[1:]:
        if "SW_MX_Hotswap" not in f.split("\n")[0]:
            continue
        nm = re.search(r'"Reference" "([^"]*)"', f)[1]
        kx, ky, rot = map(float, re.search(r"\n\t\t\(at ([-\d.]+) ([-\d.]+) ([-\d.]+)\)", f).groups())
        # 풋프린트가 뒷면(B.Cu)이라 보드 파일의 좌표가 뒤집혀 있다: 모델을 180° 돌려야 핀·나사가 구멍과 맞는다
        at = Matrix.Translation(((kx / 1000 - mid.x) * S, (-ky / 1000 - mid.y) * S, top_z)) @ Matrix.Rotation(math.radians(rot + 180), 4, "Z")
        KEYS[nm] = at.translation.copy()
        for k, me in lib.items():
            stab = k.startswith("stab")
            if stab and "2U_Stab" not in f.split("\n")[0]:
                continue
            o = bpy.data.objects.new(f"{nm}_{k}", me)
            o.matrix_world = at
            cols["스태빌" if stab else "스위치"].objects.link(o)
        o = bpy.data.objects.new(f"{nm}_HMX", logo)
        o.matrix_world = at @ Matrix.Translation((0, 3.55 * MM, 11.25 * MM))
        cols["스위치"].objects.link(o)
    print("keys", len(KEYS))


KEYS = {}                                             # 스위치 번호 → 위치
switches()
names = {23: "동박", 24: "패드", 25: "실크_앞", 26: "실크_뒤", 27: "마스크_앞", 28: "마스크_뒤", 29: "판"}
for i, nm in names.items():
    for o in by_mat(NEW[i].name):
        if ref[o].startswith("=>"):
            o.name = nm

# ── 조명: 검은 배경 + 부드러운 면광 ──────────────────────────────
w = sc.world = bpy.data.worlds.new("검정")
w.use_nodes = True
w.node_tree.nodes["Background"].inputs[0].default_value = (0, 0, 0, 1)
# 스튜디오 HDRI (Poly Haven studio_small_08, CC0): 금속과 납에 실제 촬영장이 비친다. 배경에는 보이지 않는다.
HDRI = OUT / "studio_small_08_4k.hdr"
if HDRI.exists():
    n, l = w.node_tree.nodes, w.node_tree.links
    env = n.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(str(HDRI))
    env.image.pack()
    tc, mp = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeMapping")
    mp.inputs["Rotation"].default_value = (0, 0, math.radians(250))
    bg = n.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 1.0         # 면광보다 약하면 티가 나지 않는다: 면광을 줄이고 HDRI를 올렸다
    lp, mx = n.new("ShaderNodeLightPath"), n.new("ShaderNodeMixShader")
    l.new(tc.outputs["Generated"], mp.inputs[0])
    l.new(mp.outputs[0], env.inputs[0])
    l.new(env.outputs[0], bg.inputs[0])
    l.new(lp.outputs["Is Camera Ray"], mx.inputs[0])
    l.new(bg.outputs[0], mx.inputs[1])
    l.new(n["Background"].outputs[0], mx.inputs[2])
    l.new(mx.outputs[0], n["World Output"].inputs[0])


def area(name, loc, size, power, color=(1, 1, 1), target=(0, 0, 0)):
    d = bpy.data.lights.new(name, "AREA")
    d.shape, (d.size, d.size_y) = "RECTANGLE", size
    d.energy, d.color = power, color
    o = bpy.data.objects.new(name, d)
    sc.collection.objects.link(o)
    o.location = loc
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    o.visible_camera = False


# 주광: 카메라 반대편의 큰 면광, 금과 마스크에 비친다. 역광: 낮고 긴 푸른 띠, 동박 턱과 납에 가는 하이라이트를 만든다.
for nm, z, y in (("윗면", 1, 1), ("아랫면", -1, -1)):
    area(nm + " 주광", (0.5, 4.0 * y, 4.0 * z), (6.0, 1.6), 33, (1, 0.95, 0.89))
    area(nm + " 역광", (1.2, 5.4 * y, 1.5 * z), (7.0, 0.4), 82, (0.42, 0.68, 1))
    area(nm + " 스침광", (-4.8, 1.2 * y, 1.4 * z), (0.35, 5.0), 41, (0.5, 0.74, 1))
    area(nm + " 앞빛", (-2.2, -3.2 * y, 3.8 * z), (0.9, 0.9), 66, (1, 0.86, 0.70))
    area(nm + " 테두리광", (4.6, 0.2 * y, 1.2 * z), (0.4, 3.6), 25, (1, 0.80, 0.58))

# ── 카메라 ───────────────────────────────────────────────────
focus = bpy.data.objects.new("초점", None)
focus.empty_display_size = 0.05
sc.collection.objects.link(focus)


def camera(name, loc, look=(0, 0, 0)):
    c = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    sc.collection.objects.link(c)
    c.location = loc
    c.rotation_euler = (Vector(look) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    c.data.lens = 60
    c.data.clip_start, c.data.clip_end = 0.01, 100
    c.data.dof.use_dof = True
    c.data.dof.aperture_blades = 9                   # 9날 조리개
    c.data.dof.aperture_rotation = math.radians(12)
    c.data.dof.focus_object = focus
    c.data.dof.aperture_fstop = 0.6
    return c


el = math.radians(50)
D = 6.6
front = camera("카메라_정면", (0, -D * math.cos(el), D * math.sin(el)), (0, -0.1, 0))
rear = camera("카메라_뒷면_정면", (0, D * math.cos(el), -D * math.sin(el)), (0, 0.1, 0))

az, el = math.radians(30), math.radians(40)           # 기본 구도: 비스듬히, 얕은 심도
for nm, sg in (("카메라", 1), ("카메라_뒷면", -1)):
    c = camera(nm, (-6.6 * math.cos(el) * math.sin(az), -6.6 * sg * math.cos(el) * math.cos(az), 6.6 * sg * math.sin(el)),
               (0.02, -0.08 * sg, 0))
    c.data.dof.aperture_fstop = 0.36
cam, back = bpy.data.objects["카메라"], bpy.data.objects["카메라_뒷면"]


def closeup(name, parts, off, fstop):
    co = [v.co for o in meshes if ref[o] in parts for v in o.data.vertices]
    t = sum(co, Vector()) / len(co)
    c = camera(name, t + Vector(off), t)
    f = bpy.data.objects.new("초점_" + name, None)
    f.location = t
    sc.collection.objects.link(f)
    c.data.dof.focus_object, c.data.dof.aperture_fstop = f, fstop


closeup("카메라_피코", ("U1",), (-0.35, -1.0, 1.05), 1.6)
closeup("카메라_소켓", ("SW3", "D3"), (0.12, 0.5, -0.6), 2.2)
closeup("카메라_포고", ("U13",), (0.15, 0.6, -0.7), 2.2)
closeup("카메라_배선", ("R16", "U11"), (0.1, 0.45, -0.5), 2.2)
if KEYS:
    for nm, t, off, fstop in (("카메라_스위치", KEYS["SW1"] + Vector((0.1, 0, 0.06)), (-0.55, -0.85, 0.62), 2.0),
                              ("카메라_스위치_옆", KEYS["SW2"] + Vector((0, 0, 0.05)), (-0.85, -0.85, 0.52), 1.8)):
        c = camera(nm, t + Vector(off), t)
        f = bpy.data.objects.new("초점_" + nm, None)
        f.location = t
        sc.collection.objects.link(f)
        c.data.dof.focus_object, c.data.dof.aperture_fstop = f, fstop
sc.camera = cam

sc.render.engine = "CYCLES"
gpu(sc)
sc.cycles.samples = SAMPLES or 512
cy = sc.cycles
cy.use_adaptive_sampling, cy.adaptive_threshold = True, 0.008
cy.use_denoising, cy.denoiser = True, "OPENIMAGEDENOISE"
cy.denoising_input_passes, cy.denoising_prefilter = "RGB_ALBEDO_NORMAL", "ACCURATE"
cy.use_preview_denoising, cy.preview_samples = True, 512
cy.pixel_filter_type, cy.filter_width = "BLACKMAN_HARRIS", 1.6       # 렌즈 해상력처럼 부드러운 픽셀 필터
cy.max_bounces, cy.glossy_bounces, cy.diffuse_bounces = 16, 8, 6
cy.sample_clamp_indirect = 6
cy.blur_glossy = 0.3


def camera_look():
    """컴포지터 후처리: 번짐 → 렌즈 왜곡·색수차 → 비네팅 → 필름 입자"""
    t = bpy.data.node_groups.new("카메라 후처리", "CompositorNodeTree")
    t.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    n, l = t.nodes, t.links
    rl = n.new("CompositorNodeRLayers")
    gl = n.new("CompositorNodeGlare")
    for k, v in {"Type": "Bloom", "Quality": "High", "Threshold": 1.1, "Smoothness": 0.5, "Strength": 0.22, "Size": 0.45}.items():
        gl.inputs[k].default_value = v
    ld = n.new("CompositorNodeLensdist")
    ld.inputs["Distortion"].default_value, ld.inputs["Dispersion"].default_value = 0.006, 0.005
    ld.inputs["Fit"].default_value = True
    l.new(rl.outputs["Image"], gl.inputs["Image"])
    l.new(gl.outputs["Image"], ld.inputs["Image"])
    xy = n.new("CompositorNodeImageCoordinates")
    l.new(rl.outputs["Image"], xy.inputs[0])

    def math_node(op, a, b=None, c=None):
        x = n.new("ShaderNodeMath")
        x.operation = op
        for sock, v in zip(x.inputs, (a, b, c)):
            if isinstance(v, (int, float)):
                sock.default_value = v
            elif v is not None:
                l.new(v, sock)
        return x.outputs[0]
    dist = n.new("ShaderNodeVectorMath")
    dist.operation = "DISTANCE"
    dist.inputs[1].default_value = (0.5, 0.5, 0)
    l.new(xy.outputs["Normalized"], dist.inputs[0])
    vig = math_node("SUBTRACT", 1, math_node("MULTIPLY", math_node("POWER", dist.outputs["Value"], 2.5), 0.9))
    wn = n.new("ShaderNodeTexWhiteNoise")
    wn.noise_dimensions = "2D"
    l.new(xy.outputs["Pixel"], wn.inputs["Vector"])
    grain = math_node("MULTIPLY_ADD", math_node("SUBTRACT", wn.outputs["Value"], 0.5), 0.09, 1)
    mul = n.new("ShaderNodeMix")
    mul.data_type, mul.blend_type = "RGBA", "MULTIPLY"
    mul.inputs[0].default_value = 1
    cc = n.new("ShaderNodeCombineXYZ")
    f = math_node("MULTIPLY", vig, grain)
    for k in range(3):
        l.new(f, cc.inputs[k])
    l.new(ld.outputs["Image"], mul.inputs[6])
    l.new(cc.outputs[0], mul.inputs[7])
    out = n.new("NodeGroupOutput")
    l.new(mul.outputs[2], out.inputs[0])
    sc.compositing_node_group = t


camera_look()
sc.render.resolution_x, sc.render.resolution_y = 2560, 1440
sc.view_settings.view_transform = "Khronos PBR Neutral"
sc.view_settings.exposure = 0.25

for screen in bpy.data.screens:
    for a in screen.areas:
        if a.type == "VIEW_3D":
            a.spaces[0].shading.type = "RENDERED"
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "pcb_main.blend"))
if SAMPLES:
    for c, f in ((cam, "pcb_main.png"), (back, "pcb_main_back.png"), (front, "pcb_main_front.png")):
        sc.camera = c
        sc.render.filepath = str(OUT / f)
        bpy.ops.render.render(write_still=True)
print("DONE")
