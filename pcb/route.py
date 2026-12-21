"""Freerouting으로 자동 배선 (KiCad 동봉 Python으로 실행).

  보드 → Specctra DSN → freerouting-cli → SES → 보드에 가져오기 → GND 면 채우기 → 저장

배선 전 보드(gen_layout.py 출력, GND 팬아웃 포함)에서 시작한다.
사용: "%LOCALAPPDATA%\\Programs\\KiCad\\10.0\\bin\\python.exe" pcb/route.py <board.kicad_pcb> <freerouting-cli.exe> [패스 수]
Freerouting은 저장소에 넣지 않는다 (https://github.com/freerouting/freerouting, v2.6.0 CLI).
"""
import subprocess
import sys
from pathlib import Path

import pcbnew


def main():
    pcb = Path(sys.argv[1]).resolve()
    fr = sys.argv[2]
    passes = sys.argv[3] if len(sys.argv) > 3 else "40"
    dsn, ses = pcb.with_suffix(".dsn"), pcb.with_suffix(".ses")

    board = pcbnew.LoadBoard(str(pcb))
    # Freerouting에는 외층만 넘겨 내부 GND 면에 신호선이 생기지 않게 한다.
    main_board = pcb.stem == "HebuIIDXPico_main"
    if main_board:
        from gen_layout import INNER_PLANES, add_ground_planes
        if board.GetCopperLayerCount() != 4:
            raise SystemExit("메인 보드는 4층으로 생성한 뒤 배선하세요.")
        for z in list(board.Zones()):
            if z.GetLayer() in INNER_PLANES:
                if z.GetNetname() not in ("GND", "+5V") or z.GetIsRuleArea():
                    raise SystemExit("내층에 GND·+5V 외 구역이 있습니다.")
                board.Delete(z)
        board.SetCopperLayerCount(2)
    if not pcbnew.ExportSpecctraDSN(board, str(dsn)):
        raise SystemExit("DSN 내보내기 실패")
    r = subprocess.run([fr, "-de", str(dsn), "-do", str(ses), "-mp", passes, "-l", "en"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    tail = "\n".join((r.stdout + r.stderr).splitlines()[-15:])
    print(tail)
    if not ses.exists():
        raise SystemExit("Freerouting 결과(SES) 없음")
    if not pcbnew.ImportSpecctraSES(board, str(ses)):     # SES는 팬아웃 비아까지 포함해 배선 전체를 바꾼다
        raise SystemExit("SES 가져오기 실패")
    sys.path.insert(0, str(Path(__file__).parent))
    import copper
    print("GND 스티칭 비아:", copper.stitch(board, pitch=10.0, avoid_fps=("U1", "J1")))
    import returns
    print("보조 보드 GND 귀환 비아:", returns.apply(board, pcb.stem.removeprefix("HebuIIDXPico_")))
    if main_board:
        add_ground_planes(board)
        print("신호 귀환용 GND 비아:", copper.stitch_returns(board))
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(str(pcb), board)
    dsn.unlink(missing_ok=True)
    ses.unlink(missing_ok=True)
    print("배선:", sum(1 for t in board.GetTracks() if t.GetClass() == "PCB_TRACK"), "선분,",
          sum(1 for t in board.GetTracks() if t.GetClass() == "PCB_VIA"), "비아")


if __name__ == "__main__":
    main()
