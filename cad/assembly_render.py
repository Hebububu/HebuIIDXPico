"""완성품 장면(out/blender/assembly.blend)을 렌더한다. 카메라에 적어 둔 HDRI 회전·세기·노출을 컷마다 적용한다.

  blender --background out/blender/assembly.blend --python cad/assembly_render.py -- \
      [--px 가로] [--samples N] [--square] [--hide 컬렉션,컬렉션] [--tag 이름] [--out 폴더] 카메라 [카메라 ...]

카메라를 적지 않으면 "완성_"으로 시작하는 카메라를 모두 (--set 무지개_,비교_ 로 묶음을 고른다) 찍는다. 끝나면 폴더에 done<_이름>.txt를 쓴다.
조명 시험: --try 회전,세기,노출,방위각,고도,와트 (여러 번 쓰면 후보마다 <카메라>_t0, _t1 ...)
벗긴 모습: --hide "키캡 (메인),키캡 (보조)"
"""
import argparse
import math
import sys
import time
import traceback
from pathlib import Path

import bpy
from mathutils import Vector


def apply_shot(sc):
    """지금 카메라에 적어 둔 HDRI 회전·세기·노출·LED 밝기를 맞추고, 그 컷의 주광과 담배갑을 켠다."""
    cam, nt = sc.camera, sc.world.node_tree
    next(n for n in nt.nodes if n.type == "MAPPING").inputs["Rotation"].default_value[2] = math.radians(cam.get("HDRI 회전", 250))
    next(n for n in nt.nodes if n.type == "BACKGROUND" and n.inputs[0].is_linked).inputs[1].default_value = cam.get("HDRI 세기", 1.0)
    sc.view_settings.exposure = cam.get("노출", 0.25)
    for nm in ("축 턴테이블", "축 키 유닛", "축 키캡"):           # 유닛·키캡을 옮긴 컷
        bpy.data.objects[nm].location = cam.get(nm, (0, 0, 0))
    for c in filter(None, sc.get("컷이 끈 것", "").split(",")):
        bpy.data.collections[c].hide_render = bpy.data.collections[c].hide_viewport = False
    sc["컷이 끈 것"] = cam.get("숨김", "")
    for c in filter(None, sc["컷이 끈 것"].split(",")):
        bpy.data.collections[c].hide_render = bpy.data.collections[c].hide_viewport = True
    cut = bool(cam.get("단면", False))                         # 이음 단면: 원래 부품 대신 잘라 낸 조각
    bpy.data.collections["단면 조각"].hide_render = bpy.data.collections["단면 조각"].hide_viewport = not cut
    for o in sc.objects:
        if "단면" in o and o.type == "MESH":
            o.hide_render = cut
    for m in bpy.data.materials:
        if m.name == "LED 스트립":
            m.node_tree.nodes["LED 밝기"].outputs[0].default_value = cam.get("LED 밝기", 40)
            m.node_tree.nodes["무지개 바퀴"].outputs[0].default_value = cam.get("무지개 바퀴", 2)
    for o in sc.objects:
        if o.name.startswith("옆 띠"):
            o.data.energy = 60 * cam.get("옆 띠", 1.0)
    for c in bpy.data.collections:                            # 비교 컷에서만 담배갑을 켠다
        if c.name.startswith("담배갑_"):
            c.hide_render = c.hide_viewport = c.name != "담배갑_" + cam.get("담배갑", "")
    for o in sc.objects:
        if o.name.startswith(("건반광_", "금박광_", "금박광2_")):
            o.hide_render = o.hide_viewport = o.name.split("_", 1)[1] != cam.name
    keys = [o for o in sc.objects if o.name.startswith("주광_")]
    if any(o.name == "주광_" + cam.name for o in keys):
        for o in keys:
            o.hide_render = o.hide_viewport = o.name != "주광_" + cam.name


def place_key(cam, az, el, watt):
    """주광을 카메라 기준 방위각·고도로 옮긴다 (초점 거리의 점을 본다)."""
    look = cam.matrix_world @ Vector((0, 0, -cam.data.dof.focus_distance))
    d = cam.matrix_world.translation - look
    a, e = math.atan2(d.x, -d.y) + math.radians(az), math.radians(el)
    off = 7.5 * Vector((math.cos(e) * math.sin(a), -math.cos(e) * math.cos(a), math.sin(e)))
    o = bpy.data.objects["주광_" + cam.name]
    o.location, o.rotation_euler, o.data.energy = look + off, (-off).to_track_quat("-Z", "Y").to_euler(), watt


def main():
    ROOT = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--px", type=int, default=960)
    ap.add_argument("--samples", type=int, default=64)
    ap.add_argument("--square", action="store_true")
    ap.add_argument("--hide", default="")
    ap.add_argument("--try", dest="trial", action="append", default=[])
    ap.add_argument("--tag", default="")
    ap.add_argument("--out", default=str(ROOT / "out" / "assembly"))
    ap.add_argument("--set", default="완성_")
    ap.add_argument("cams", nargs="*")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    out, tag = Path(a.out), f"_{a.tag}" if a.tag else ""
    out.mkdir(parents=True, exist_ok=True)
    log = []
    try:
        sc = bpy.context.scene
        p = bpy.context.preferences.addons["cycles"].preferences
        p.compute_device_type = "OPTIX"
        p.get_devices()
        for d in p.devices:
            d.use = d.type == "OPTIX"
        sc.cycles.samples = a.samples
        sc.cycles.adaptive_threshold = 0.01 if a.px > 2000 else 0.03
        sc.render.resolution_x, sc.render.resolution_y = a.px, a.px if a.square else round(a.px * 9 / 16)
        for c in filter(None, a.hide.split(",")):
            bpy.data.collections[c.strip()].hide_render = True
        for nm in a.cams or sorted(o.name for o in sc.objects if o.type == "CAMERA" and o.name.startswith(tuple(a.set.split(",")))):
            cam = sc.camera = bpy.data.objects[nm]
            for i, v in enumerate(a.trial or [None]):
                if v:
                    rot, sky, ex, az, el, watt = map(float, v.split(","))
                    cam["HDRI 회전"], cam["HDRI 세기"], cam["노출"] = rot, sky, ex
                    place_key(cam, az, el, watt)
                apply_shot(sc)
                sc.render.filepath = str(out / (f"{nm}{tag}_t{i}.png" if v else f"{nm}{tag}.png"))
                t = time.time()
                bpy.ops.render.render(write_still=True)
                log.append(f"{nm} {v or ''} {time.time() - t:.1f}s")
    except BaseException:
        log.append(traceback.format_exc())
    (out / f"done{tag}.txt").write_text("\n".join(log), encoding="utf-8")


if __name__ == "__main__":
    main()
