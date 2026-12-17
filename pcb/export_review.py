"""스키매틱 3장을 SVG/PDF로 내보내고, 브라우저에서 확대·이동하며 보는 검토 페이지를 만든다.

사용: python pcb/export_review.py [--open]
출력: out/pcb/review/index.html (+ *.svg, *.pdf)
"""
import csv
import html
import io
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE.parent / "out" / "pcb" / "review"
KICAD_CLI = os.path.expandvars(r"%LOCALAPPDATA%\Programs\KiCad\10.0\bin\kicad-cli.exe")
BOARDS = [("main", "키 유닛 메인 PCB"), ("tt_pad", "턴테이블 패드 보드"), ("tt_sensor", "턴테이블 센서 보드")]


def run(*args):
    return subprocess.run([KICAD_CLI, *args], check=True, capture_output=True, text=True, encoding="utf-8").stdout


def bom_rows(sch):
    tmp = OUT / "_bom.csv"
    run("sch", "export", "bom", "--fields", "Reference,Value,Footprint,LCSC,${DNP}",
        "--labels", "Ref,Value,Footprint,LCSC,DNP", "--group-by", "Value,Footprint,LCSC,${DNP}",
        "--ref-range-delimiter", "", "-o", str(tmp), str(sch))
    rows = list(csv.DictReader(io.StringIO(tmp.read_text(encoding="utf-8-sig"))))
    tmp.unlink()
    return [r for r in rows if not r["Ref"].startswith("#")]


FOOTPRINTS = [("SW_MX_Hotswap_2U_Stab", "메인 키: MX 5핀 + 핫스왑 소켓 + 2U 스태빌 (밑면에 놓음, 그림은 라이브러리 형태 = 좌우 반전)"),
              ("SW_MX_Hotswap_1U", "보조 키: MX 5핀 + 핫스왑 소켓 (밑면)"),
              ("Pogo_SMD_D2.0", "포고 핀 패드 Ø2.2 (밑면)"),
              ("PogoTarget_2x8_P2.54", "턴테이블 포고 대상 패드 2×8, 페이스트 없음 (경질 금도금)")]


def fp_tab(i):
    return f'<button data-i="{i}">풋프린트</button>'


def fp_pane(i):
    lib = HERE / "lib" / "HebuIIDXPico.pretty"
    cards = []
    for name, note in FOOTPRINTS:
        run("fp", "export", "svg", "--fp", name, "--layers",
            "F.Cu,F.SilkS,F.Fab,F.CrtYd,Dwgs.User,Edge.Cuts,F.Mask", "-o", str(OUT), str(lib))
        cards.append(f'<figure><img src="{name}.svg"><figcaption><b>{name}</b><br>{html.escape(note)}</figcaption></figure>')
    return f'<section data-i="{i}" class="fps">{"".join(cards)}</section>'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    tabs, panes = [], []
    for b, title in BOARDS:
        sch = next((HERE / b).glob("*.kicad_sch"))
        run("sch", "export", "svg", "--exclude-drawing-sheet", "-o", str(OUT), str(sch))
        run("sch", "export", "pdf", "-o", str(OUT / f"{sch.stem}.pdf"), str(sch))
        svg = f"{sch.stem}.svg"
        rows = bom_rows(sch)
        trs = "".join(
            "<tr{}><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
                ' class="dnp"' if r.get("DNP") else "",
                html.escape(r["Ref"]), html.escape(r["Value"]),
                html.escape(r["Footprint"].split(":")[-1]),
                html.escape(r["LCSC"] or ("DNP" if r.get("DNP") else "")))
            for r in rows)
        i = len(tabs)
        tabs.append(f'<button data-i="{i}"{" class=on" if i == 0 else ""}>{title}</button>')
        panes.append(f'''<section data-i="{i}"{" class=on" if i == 0 else ""}>
  <div class="view"><img src="{svg}" draggable="false"></div>
  <details><summary>부품표 ({len(rows)}줄) · <a href="{sch.stem}.pdf" target="_blank">PDF</a></summary>
  <table><tr><th>Ref</th><th>Value</th><th>Footprint</th><th>LCSC</th></tr>{trs}</table></details>
</section>''')
        pcb = sch.with_suffix(".kicad_pcb")
        if pcb.exists():
            views = [("top", "윗면", "F.Cu,F.SilkS,F.Mask,Edge.Cuts", [])]
            if b == "main":
                views += [("in1", "L2 GND", "In1.Cu,Edge.Cuts", []),
                          ("in2", "L3 GND", "In2.Cu,Edge.Cuts", [])]
            views.append(("bottom", "밑면 (아래에서 본 모습)", "B.Cu,B.SilkS,B.Mask,Edge.Cuts", ["--mirror"]))
            for suffix, side, layers, extra in views:
                name = f"{pcb.stem}_{suffix}.svg"
                run("pcb", "export", "svg", "--mode-single", "--layers", layers, "--exclude-drawing-sheet",
                    "--fit-page-to-board", *extra, "-o", str(OUT / name), str(pcb))
                i = len(tabs)
                tabs.append(f'<button data-i="{i}">PCB {title.split()[-2]} {side.split(" (")[0]}</button>')
                version = (OUT / name).stat().st_mtime_ns
                panes.append(f'<section data-i="{i}"><div class="view pcbv"><img src="{name}?v={version}" draggable="false"></div>'
                             f'<details><summary>{title} PCB {side}</summary></details></section>')
    page = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><title>HebuIIDXPico 스키매틱·PCB 검토</title>
<style>
 body{{margin:0;font:14px/1.5 "Malgun Gothic",system-ui,sans-serif;background:#1f2328;color:#e6e6e6}}
 header{{padding:10px 16px;display:flex;gap:8px;align-items:center;flex-wrap:wrap;background:#2b3036}}
 header h1{{font-size:16px;margin:0 12px 0 0}}
 header button{{background:#3a4048;color:#ddd;border:0;padding:6px 12px;border-radius:4px;cursor:pointer}}
 header button.on{{background:#4c8bf5;color:#fff}}
 header .hint{{margin-left:auto;color:#9aa;font-size:12px}}
 section{{display:none}} section.on{{display:block}}
 .view{{height:calc(100vh - 110px);overflow:hidden;background:#f5f4ef;cursor:grab;position:relative}}
 .view img{{position:absolute;transform-origin:0 0;user-select:none}}
 details{{padding:8px 16px;background:#2b3036}} summary{{cursor:pointer}} a{{color:#8ab4ff}}
 table{{border-collapse:collapse;margin:8px 0;font-size:12px}} td,th{{border:1px solid #444;padding:2px 8px;text-align:left}}
 tr.dnp td{{color:#888}} .pcbv{{background:#10151a}}
 section.fps.on{{display:grid;grid-template-columns:repeat(auto-fill,minmax(380px,1fr));gap:16px;padding:16px}}
 .fps figure{{margin:0;background:#fff;color:#222;border-radius:6px;padding:12px}} .fps img{{width:100%;height:340px;object-fit:contain}}
</style></head><body>
<header><h1>HebuIIDXPico</h1>{''.join(tabs)}<!--FP_TAB-->
<span class="hint">휠: 확대/축소 · 드래그: 이동 · 더블클릭: 전체 보기</span></header>
{''.join(panes)}<!--FP_PANE-->
<script>
const views=[...document.querySelectorAll('.view')];
views.forEach(v=>{{const img=v.querySelector('img');let s=1,x=0,y=0,drag=null;
 const apply=()=>img.style.transform=`translate(${{x}}px,${{y}}px) scale(${{s}})`;
 const fit=()=>{{const w=img.naturalWidth||1,h=img.naturalHeight||1;s=Math.min(v.clientWidth/w,v.clientHeight/h);x=(v.clientWidth-w*s)/2;y=(v.clientHeight-h*s)/2;apply();}};
 img.onload=fit; if(img.complete)fit(); v.ondblclick=fit; v._fit=fit;
 v.onwheel=e=>{{e.preventDefault();const r=v.getBoundingClientRect(),mx=e.clientX-r.left,my=e.clientY-r.top,k=e.deltaY<0?1.2:1/1.2;x=mx-(mx-x)*k;y=my-(my-y)*k;s*=k;apply();}};
 v.onmousedown=e=>{{drag=[e.clientX-x,e.clientY-y];v.style.cursor='grabbing';}};
 window.addEventListener('mousemove',e=>{{if(drag){{x=e.clientX-drag[0];y=e.clientY-drag[1];apply();}}}});
 window.addEventListener('mouseup',()=>{{drag=null;v.style.cursor='grab';}});}});
document.querySelectorAll('header button').forEach(b=>b.onclick=()=>{{
 document.querySelectorAll('header button,section').forEach(e=>e.classList.toggle('on',e.dataset.i===b.dataset.i));
 if(views[b.dataset.i])views[b.dataset.i]._fit();}});
</script></body></html>"""
    index = OUT / "index.html"
    page = page.replace("<!--FP_TAB-->", fp_tab(len(tabs))).replace("<!--FP_PANE-->", fp_pane(len(tabs)))
    index.write_text(page, encoding="utf-8")
    print(index)
    if "--open" in sys.argv:
        os.startfile(index)


if __name__ == "__main__":
    main()
