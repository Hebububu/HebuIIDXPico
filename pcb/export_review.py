"""스키매틱 3장을 SVG/PDF로 내보내고, 브라우저에서 확대·이동하며 보는 검토 페이지를 만든다.

사용: python pcb/export_review.py [--open]
      python pcb/export_review.py --layout main     (이미 있는 페이지에서 그 보드의 PCB 층 그림만 갱신)
출력: out/pcb/review/index.html (+ *.svg, *.pdf)
"""
import csv
import html
import io
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE.parent / "out" / "pcb" / "review"
KICAD_CLI = os.path.expandvars(r"%LOCALAPPDATA%\Programs\KiCad\10.0\bin\kicad-cli.exe")
BOARDS = [("main", "키 유닛 메인 PCB"), ("tt_pad", "턴테이블 패드 보드"), ("tt_sensor", "턴테이블 센서 보드")]
FOLDER = {"main": "main_v2"}      # 메인은 pcb/main_v2 보드를 쓴다 (pcb/main은 예전 배선)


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


# 검토·변경 기록 (최신이 위). 검토 페이지 마지막 탭.
NOTES = [
    ("2026-12-19 뒷면 실크 배치", [
        "제목·No. # 묶음을 3mm 아래로.",
        "라이선스·상표, 깃허브 QR, 펌웨어·포고·적층 글을 밑에서 볼 때 오른쪽 빈 곳에 한 줄로 쌓음 (가운데 x 212.85).",
        "옛 QR 자리에서 뺐던 GND 비아 4개를 되살림. 배선은 그대로.",
        "앞면 To. / # 이름·번호 칸을 Pico 오른쪽에 크게, 로고와 같은 금박으로 옮김 (예전 USB-C 양옆 흰 실크는 틀에 가려 삭제).",
    ]),
    ("2026-12-18 실크 세리프 · 앞면 To. / No. #", [
        "세 보드의 실크 글자를 모두 세리프(Arvo Bold)로. 윤곽 도형이라 글꼴 설치가 필요 없다. 설명 글은 1.0 → 1.2mm.",
        "앞면 USB-C 왼쪽에 To. 이름 자리, 오른쪽에 No. # 칸 추가 (뒷면 칸은 그대로).",
        "센서·패드 보드 실크에 찍히던 LCSC 번호와 메모 필드를 숨김.",
    ]),
    ("2026-12-18 Codex 생산 검토 반영 (아트)", [
        "JLC 주문 번호 자리(JLCJLCJLCJLC) 삭제: JLC가 2026-05부터 주문 번호 인쇄를 하지 않음.",
        "로고 마스크 틈 0.13mm 미만 21곳·작은 조각 정리: 0.2mm보다 가는 금은 깎고 좁은 검은 틈은 메움 (앞면 0.13 미만 틈 0).",
        "QR 여백 2칸 → 4칸 (표준), 설명 글자 아래로. 판독 확인.",
        "아트가 지운 GND 비아 중 신호 귀환 비아를 되살리고 보호 (KEY_LED_D7 10.7 → 2.45mm, 최악 2.99mm).",
        "D 글자: 원본 픽셀을 줄마다 재어 다시 그림 (II·D 사이 홈, 반지름 33 바깥, 오른쪽 끝 464.6의 속 구멍). ™ 1.5mm.",
    ]),
    ("2026-12-18 PCB 아트 (검은 마스크 + ENIG 금)", [
        "앞면 A안: 왼쪽 턴테이블에서 번져 나오는 원반 홈 + beatmania IIDX 로고 (원본을 재서 다시 그린 벡터, 로고 파일은 git 제외).",
        "뒷면: To. 이름 쓸 자리, 제목·제작자·깃허브·No. # 칸, 라이선스·상표, 택트 이름, 펌웨어·포고·적층 메모, 깃허브 QR (금).",
        "금 아트는 GND 동박 + 마스크 개방. 신호·구멍에서 0.5, 피듀셜 3mm 비움, 금 자리 GND 비아 제거. DRC 오류 0.",
        "3D 렌더: out/pcb/art/render_top.png, render_bottom.png",
    ]),
    ("2026-12-18 USB ESD 추가 · 키 유닛 밑판 나사 대칭", [
        "USB-C 뒤 밑면에 SRV05-4 (U3, 포트와 같은 부품이라 추가 부품비 없음). D+는 1·6번, D−는 3·4번 패드를 곧게 지나가 "
        "클램프가 신호 길 위에 있다 (TI SLVA680 흐름 통과). 길이 맞춤 혹 수는 생성기가 실제 길이로 계산.",
        "② 밑판 나사 (331, 270) 추가: (215, 270)의 좌우 대칭 짝. Pico가 오른쪽 위에 있던 시절 빠졌던 자리 (키 유닛 11 → 12개).",
    ]),
    ("2026-12-18 메인 PCB: Codex 주문 전 재검토 (제작 파일 기준)", [
        "판단: 맨 PCB는 바로 주문 가능, PCBA는 소켓 CPL 수정 후 (반영함). Gerber 15개·드릴(도금 슬롯 6개)·외곽 닫힘·BOM/CPL 113개 일치·"
        "Pico(U1)·나사 구멍·피듀셜 제외·LCSC 패키지 일치 확인.",
        "핫스왑 소켓 11개: CPL이 MX 스위치 중심을 내보내 소켓 몸통과 약 4mm 어긋남 → FT Position Offset 0.75,3.95 추가.",
        "포트 TVS: LED·DET가 TVS 앞에서 갈라지던 것 → TVS 뒤 길까지 잠금 (LED → R14, DET → R15·R16·R17).",
        "주문 설정: 4층 1.6mm, 1oz/0.5oz, 적층 JLC04161H-7628, ENIG 권장, Standard PCBA 양면, JLC 레일 5mm, 배치 확인 켬.",
        "JLC 미리보기에서 확인: 소켓 위치·방향, 역실장 LED 창·1번 핀, SOT-23 1번 핀, USB-C 방향·쉘 다리 납땜, 2차 리플로 공정.",
    ]),
    ("2026-12-18 메인 PCB: Codex 세컨드 오피니언 반영 (TI 지침 + JLCPCB 제약)", [
        "USB D+/D−: Freerouting 자유 배선 → 잠근 결합 차동 쌍. 폭 0.30 / 간격 0.20 (JLC04161H-7628 적층 겉층, "
        "IPC-2141 근사 Zdiff ≈ 90Ω), 윗면(In1 GND 기준)으로 Pico TP2/TP3까지. 두 선 비아 2개씩, D+에 작은 혹 7개로 길이 맞춤 "
        "(TI SPRAAR7 §2.3·2.4·3.2·3.3, SLLA414 §2.1). 다른 선과 0.5 이상 (Freerouting 금지 영역).",
        "위 4키(AUX) 묶음: 윗면 → 밑면 (핀 바로 위 비아). 소켓 패드가 밑면이라 끝 비아가 없어지고, 윗면은 USB 쌍이 곧게 지나감.",
        "포트 ESD (SRV05-4): 채널 재배정 (1 SCL · 3 SDA · 4 DET · 6 LED)과 포고 쪽으로 1.8mm 이동. 포고 → TVS 패드까지 "
        "비아·분기 없는 밑면 직선 (TI SLVA680 §2). TVS GND·+5V 비아를 패드 바로 옆에.",
        "바이패스 커패시터를 전원 핀 옆 1.2~1.7mm로: C4(U2), C20/C40(U10/U20), C22/C42(U11/U21), C23/C43(SY6280 OUT). "
        "SY6280 VIN 입력 1µF 추가 C24/C44 (C15849, JLC 기본 부품) (TI SLVA959 §5.3.1).",
        "비아가 납땜 패드 안에 들어가던 6곳(포고 GND 4, 택트 GND 2) 제거, 생성기에서 같은 넷 패드 안 비아 금지 + 최종 검사.",
        "Pico TP2/TP3 도금 슬롯 1.5×2.4 → 1.2×2.4 (JLC: 슬롯 길이 ≥ 폭 × 2).",
        "실크: 0.12 선 → 0.15, 1.0mm 미만 글자(Pico 핀 이름)는 Fab 층으로. 실크 간격 0.15, 실크 겹침 검사 켬 (경고).",
        "Freerouting 실행 관리: 예상 시간 × 4 제한, 60초 정체 감지, 중단 시 진행도·실패 넷 보고 후 패스 절반·시간 2배로 재시도.",
        "그대로 둔 것: USB 커넥터 쪽 ESD 부품(J1 탈출부 밑면에 자리가 없고 부품 추가 — 별도 결정), LED 데이터 층 전환 "
        "(800kHz, 두 내층 모두 면 + 귀환 비아).",
    ]),
]


def notes_tab(i):
    return f'<button data-i="{i}">검토·변경 기록</button>'


def notes_pane(i):
    body = "".join(f"<h3>{html.escape(t)}</h3><ul>" + "".join(f"<li>{html.escape(x)}</li>" for x in items) + "</ul>"
                   for t, items in NOTES)
    return f'<section data-i="{i}" class="notes"><div style="padding:16px 24px;max-width:1100px">{body}</div></section>'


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


def layout_views(b):
    """보드의 PCB 층 그림: (파일 꼬리, 탭 이름, 층, 추가 옵션)."""
    views = [("top", "윗면", "F.Cu,F.SilkS,F.Mask,Edge.Cuts", [])]
    if b == "main":
        views += [("in1", "L2 GND 면", "In1.Cu,Edge.Cuts", []), ("in2", "L3 +5V 면", "In2.Cu,Edge.Cuts", [])]
    return views + [("bottom", "밑면 (아래에서 본 모습)", "B.Cu,B.SilkS,B.Mask,Edge.Cuts", ["--mirror"])]


def export_layout(pcb, suffix, side, layers, extra):
    name = f"{pcb.stem}_{suffix}.svg"
    run("pcb", "export", "svg", "--mode-single", "--layers", layers, "--exclude-drawing-sheet",
        "--fit-page-to-board", *extra, "-o", str(OUT / name), str(pcb))
    return name


def refresh_layout(b):
    """페이지의 다른 내용은 두고 층 그림과 그 버전 번호(브라우저 캐시 방지)만 바꾼다."""
    pcb = next((HERE / FOLDER.get(b, b)).glob("*.kicad_pcb"))
    with ThreadPoolExecutor(4) as ex:
        names = list(ex.map(lambda v: export_layout(pcb, *v), layout_views(b)))
    index = OUT / "index.html"
    page = index.read_text(encoding="utf-8")
    for name in names:
        page, n = re.subn(re.escape(name) + r"\?v=\d+", f"{name}?v={(OUT / name).stat().st_mtime_ns}", page)
        if n != 1:
            raise SystemExit(f"{index.name}에서 {name} 자리를 찾지 못함 ({n}곳)")
    index.write_text(page, encoding="utf-8")
    print("층 그림 갱신:", ", ".join(names))


def main():
    if "--layout" in sys.argv:
        return refresh_layout(sys.argv[sys.argv.index("--layout") + 1])
    OUT.mkdir(parents=True, exist_ok=True)
    tabs, panes = [], []
    for b, title in BOARDS:
        sch = next((HERE / FOLDER.get(b, b)).glob("*.kicad_sch"))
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
            for view in layout_views(b):
                side = view[1]
                name = export_layout(pcb, *view)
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
    page = page.replace("<!--FP_TAB-->", fp_tab(len(tabs)) + notes_tab(len(tabs) + 1)).replace(
        "<!--FP_PANE-->", fp_pane(len(tabs)) + notes_pane(len(tabs) + 1))
    index.write_text(page, encoding="utf-8")
    print(index)
    if "--open" in sys.argv:
        os.startfile(index)


if __name__ == "__main__":
    main()
