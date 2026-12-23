"""하우징 전체 부품(cad/housing.py)을 블렌더용 메시로 뽑는다: out/blender/housing/<유닛>.npz + <유닛>.json

  uv run python cad/assembly_meshes.py          (두 유닛을 동시에 처리)

STL 대신 쓰는 이유: CAD 면의 실제 법선을 함께 넘겨 큰 평면과 둥근 모서리가 투명 재질에서도 얼룩 없이 보이게 하고,
나사산·널링을 셰이더로 새길 원통면을 표시한다 (housing.py의 나사는 매끈한 원통이다).
메인 PCB·스위치·스태빌·작은 보드는 이름만 적는다: 블렌더 쪽에서 실제 모델을 쓴다 (cad/assembly_blender.py).
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out" / "blender" / "housing"
LIN, ANG = 0.01, 0.12                     # 메시 오차 (mm, rad)
THREAD_R = {1.0: 0.4, 1.5: 0.5, 2.0: 0.7}  # 나사 반지름 → 피치
KNURL_R = (6.0, 2.75)                     # 손나사 머리, 렌치볼트 머리
SPLIT = ("키캡", "보조 키캡", "버튼 유닛", "6705-2RS")     # 낱개 오브젝트로 나눌 부품 (베어링은 두 개가 맞닿아 있다)


def face_mesh(face, threaded):
    """면 하나 → (꼭짓점, 삼각형, 법선, uv, 표시). 표시: 0 보통, 1 나사산, 2 널링."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
    from OCP.gp import gp_Pnt, gp_Vec
    from OCP.TopAbs import TopAbs_REVERSED
    from OCP.TopLoc import TopLoc_Location
    loc = TopLoc_Location()
    t = BRep_Tool.Triangulation_s(face.wrapped, loc)
    if t is None:
        return None
    tr = loc.Transformation()
    n = t.NbNodes()
    v = np.empty((n, 3))
    for i in range(n):
        p = t.Node(i + 1).Transformed(tr)
        v[i] = p.X(), p.Y(), p.Z()
    f = np.array([t.Triangle(i + 1).Get() for i in range(t.NbTriangles())], np.int64) - 1
    if face.wrapped.Orientation() == TopAbs_REVERSED:
        f = f[:, ::-1]
    tri_n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    keep = np.linalg.norm(tri_n, axis=1) > 1e-10
    f, tri_n = f[keep], tri_n[keep]
    if not len(f):
        return None
    tri_n /= np.linalg.norm(tri_n, axis=1)[:, None]
    nor = np.zeros((n, 3))
    for k in range(3):
        np.add.at(nor, f[:, k], tri_n)
    nor /= np.maximum(np.linalg.norm(nor, axis=1), 1e-9)[:, None]
    s = BRepAdaptor_Surface(face.wrapped)
    uv, tag = np.zeros((n, 2)), 0
    if s.GetType() != GeomAbs_Plane and t.HasUVNodes():
        p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
        for i in range(n):
            q = t.UVNode(i + 1)
            uv[i] = q.X(), q.Y()
            s.D1(q.X(), q.Y(), p, du, dv)
            c = du.Crossed(dv)
            if c.Magnitude() > 1e-9:
                e = np.array((c.X(), c.Y(), c.Z())) / c.Magnitude()
                nor[i] = e if e @ nor[i] >= 0 else -e
        if threaded and s.GetType() == GeomAbs_Cylinder:
            r = round(s.Cylinder().Radius(), 3)
            if r in THREAD_R:
                tag = 1
                uv[:, 1] = uv[:, 1] / THREAD_R[r] + uv[:, 0] / (2 * math.pi)     # 나선: 1 = 한 피치
            elif r in KNURL_R:
                tag = 2
                uv[:, 0] *= r
    return v, f, nor, uv, np.full(len(f), tag)


def shape_mesh(shape, threaded=False):
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    BRepMesh_IncrementalMesh(shape.wrapped, LIN, False, ANG, True)
    vs, fs, ns, us, ts, base = [], [], [], [], [], 0
    for face in shape.faces():
        m = face_mesh(face, threaded)
        if m is None:
            continue
        v, f, nor, uv, tag = m
        vs.append(v)
        fs.append(f + base)
        ns.append(nor[f].reshape(-1, 3))      # 법선과 uv는 삼각형 모서리마다
        us.append(uv[f].reshape(-1, 2))
        ts.append(tag)
        base += len(v)
    v, f = np.concatenate(vs), np.concatenate(fs)
    _, first, idx = np.unique(np.round(v, 4), axis=0, return_index=True, return_inverse=True)   # 면 사이 꼭짓점 잇기
    v, f = v[first], idx.reshape(-1)[f]
    n, u, t = np.concatenate(ns), np.concatenate(us), np.concatenate(ts)
    ok = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
    loops = np.repeat(ok, 3)
    return {"v": v.astype(np.float32), "f": f[ok].astype(np.int32), "n": n[loops].astype(np.float32),
            "uv": u[loops].astype(np.float32), "t": t[ok].astype(np.int8)}


def unit(which):
    t0 = time.time()
    import housing as H
    import params as P
    from build123d import Box
    # 블렌더의 실제 모델로 바꿀 부품은 형상을 만들지 않는다 (이름만 쓴다)
    stub = Box(1, 1, 1)
    H.mx_switch = lambda *a, **k: stub
    H.stab_housings = H.stab_stems = lambda *a, **k: [stub]
    external = {}
    parts_of_board = H.pcb_parts

    def pcb_parts(groups, rename, layer, board_rgb=None):
        out = parts_of_board(groups, rename, layer, board_rgb)
        board = "main" if any(n.startswith("메인 PCB") for n, *_ in out) else \
            "tt_sensor" if any(n.startswith("센서 보드") for n, *_ in out) else "tt_pad"
        external.update({n: board for n, *_ in out})
        return out
    H.pcb_parts = pcb_parts
    parts = H.build_turntable_unit() if which == "tt" else H.build_key_unit()
    print(which, "형상", round(time.time() - t0, 1), "s", flush=True)
    external.update({n: "switch" for n, *_ in parts if n.startswith("MX 스위치")})
    external.update({n: "stab" for n, *_ in parts if n.startswith("2U 스태빌")})
    arrays, items = {}, []
    for name, shape, _rgb, _alpha, kind, layer in parts:
        item = {"name": name, "unit": which, "kind": kind, "layer": layer, "external": external.get(name), "objects": []}
        items.append(item)
        if item["external"]:
            if item["external"] not in ("switch", "stab"):
                b = shape.bounding_box(optimal=False)
                item["bbox"] = [[b.min.X, b.min.Y, b.min.Z], [b.max.X, b.max.Y, b.max.Z]]
            continue
        hw = bool(kind and kind.startswith("hw:"))
        pieces = [(name, shape)]
        if name.startswith(SPLIT):
            pieces = [(f"{name} #{i + 1}", s) for i, s in enumerate(shape.solids())]
        for nm, s in pieces:
            key = f"{which}{len(arrays) // 5}"
            m = shape_mesh(s, hw and any(w in name for w in ("볼트", "나사", "너트", "인서트")))
            arrays.update({f"{key}_{k}": a for k, a in m.items()})
            item["objects"].append({"name": nm, "key": key, "solids": len(s.solids()),
                                    "bbox": [m["v"].min(0).tolist(), m["v"].max(0).tolist()]})
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez(OUT / f"{which}.npz", **arrays)
    info = {"parts": items, "Z_PCB0": P.Z_PCB0, "PCB_T": P.PCB_T, "datum": P.KEY_BASE_DATUM, "DATUM_D": P.DATUM_D,
            "keys": P.MAIN_KEYS + P.AUX_KEYS, "Z_PAD0": P.Z_BASE - P.PAD_BOARD[2],
            "Z_SENSOR0": H.zr(0.4) - P.SENSOR_GAP - P.SENSOR_BOARD[2]}
    (OUT / f"{which}.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    tris = sum(len(a) for k, a in arrays.items() if k.endswith("_f"))
    print(which, len(items), "부품", tris, "삼각형", round(time.time() - t0, 1), "s", flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        unit(sys.argv[1])
    else:
        jobs = [subprocess.Popen([sys.executable, __file__, w]) for w in ("tt", "key")]
        if any([j.wait() for j in jobs]):
            raise SystemExit("메시 추출 실패")
