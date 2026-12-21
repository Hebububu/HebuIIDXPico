"""GND 비아 도우미 (pcbnew): 패드 옆 팬아웃 비아, 빈자리 스티칭 비아.

양면 GND 면이 부품·배선에 잘려 섬이 되지 않게, 배선 전에 GND SMD 패드마다 짧은 선 + 비아를 달고
배선 뒤에는 빈 자리에 격자로 비아를 박는다. 다른 넷의 구리·구멍·판 가장자리·LED 구멍과의 거리를 확인한다.
"""
import math

import pcbnew

MM = pcbnew.FromMM


def _v(x, y):
    return pcbnew.VECTOR2I(int(x), int(y))


class Space:
    def __init__(self, board, avoid_fps=()):
        self.board = board
        self.edges = []
        for d in board.GetDrawings():
            if d.GetLayer() == pcbnew.Edge_Cuts:
                self.edges.append(d.GetEffectiveShape(pcbnew.Edge_Cuts))
        self.pads = []
        self.avoid = []
        for fp in board.GetFootprints():
            for d in fp.GraphicalItems():
                if d.GetLayer() == pcbnew.Edge_Cuts:
                    self.edges.append(d.GetEffectiveShape(pcbnew.Edge_Cuts))
            for p in fp.Pads():
                self.pads.append(p)
            if fp.GetReference() in avoid_fps:      # 모듈 밑(Pico 시험 패드 등)은 비아 금지
                self.avoid.append(fp.GetCourtyard(pcbnew.F_CrtYd if not fp.IsFlipped() else pcbnew.B_CrtYd))
        self.outline = pcbnew.SHAPE_POLY_SET()
        board.GetBoardPolygonOutlines(self.outline, False)

    def tracks(self):
        return list(self.board.GetTracks())

    def via_ok(self, pos, r, net, clr, ignore_pad=None, edge_clr=MM(0.5)):
        if not self.outline.Contains(pos):
            return False
        c = pcbnew.SHAPE_CIRCLE(pos, r)
        for e in self.edges:
            if e.Collide(c, edge_clr):
                return False
        for poly in self.avoid:
            if poly.Contains(pos):
                return False
        for p in self.pads:
            if p.HasHole() and p.GetEffectiveHoleShape().Collide(c, MM(0.3)):
                return False
            if p.GetNetCode() == net.GetNetCode() and p.GetNetCode() != 0:
                # 같은 넷 패드라도 비아가 납땜 패드 안에 들어가면 안 된다 (via-in-pad: 납이 구멍으로 빠짐)
                if any(p.IsOnLayer(L) and p.GetEffectiveShape(L).Collide(c, MM(0.1)) for L in (pcbnew.F_Cu, pcbnew.B_Cu)):
                    return False
                continue
            if p is ignore_pad:
                continue
            for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
                if p.IsOnLayer(layer) and p.GetEffectiveShape(layer).Collide(c, clr):
                    return False
        for t in self.tracks():
            if t.GetClass() == "PCB_VIA":                       # 비아끼리는 넷과 관계없이 구멍 간격
                d = math.hypot(t.GetPosition().x - pos.x, t.GetPosition().y - pos.y)
                if d < r + t.GetWidth(pcbnew.F_Cu) / 2 + MM(0.3):
                    return False
            if t.GetNetCode() == net.GetNetCode():
                continue
            for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
                if t.IsOnLayer(layer) and t.GetEffectiveShape(layer).Collide(c, clr):
                    return False
        return True

    def seg_ok(self, a, b, w, layer, net, clr, ignore_pad):
        s = pcbnew.SHAPE_SEGMENT(a, b, w)
        for p in self.pads:
            if p is ignore_pad or (p.GetNetCode() == net.GetNetCode() and p.GetNetCode() != 0):
                continue
            if p.IsOnLayer(layer) and p.GetEffectiveShape(layer).Collide(s, clr):
                return False
            if p.HasHole() and p.GetEffectiveHoleShape().Collide(s, clr):
                return False
        for e in self.edges:
            if e.Collide(s, MM(0.3)):
                return False
        return True


def add_via(board, pos, net, size=0.6, drill=0.3):
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(pos)
    v.SetWidth(MM(size))
    v.SetDrill(MM(drill))
    v.SetNet(net)
    board.Add(v)
    return v


def add_track(board, a, b, net, layer, w=0.4):
    t = pcbnew.PCB_TRACK(board)
    t.SetStart(a)
    t.SetEnd(b)
    t.SetWidth(MM(w))
    t.SetLayer(layer)
    t.SetNet(net)
    board.Add(t)


def gnd_fanout(board, net_name="GND", avoid_fps=(), skip_connected=False, width=0.4, skip_refs=()):
    """GND SMD 패드마다 바깥 방향으로 짧은 선 + 비아 (다른 면 GND와 연결).
    skip_connected: 이미 같은 넷 선이 닿아 있는 패드는 건너뛴다 (배선 뒤에 다시 돌릴 때)."""
    net = board.FindNet(net_name)
    sp = Space(board, avoid_fps)
    done = fail = 0
    own = [t for t in board.GetTracks() if t.GetNetCode() == net.GetNetCode()]
    for fp in board.GetFootprints():
        if fp.GetReference() in skip_refs:
            continue
        for p in fp.Pads():
            if p.GetNetCode() != net.GetNetCode() or p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
                continue
            if skip_connected and any(p.HitTest(t.GetStart()) or p.HitTest(t.GetEnd()) if t.GetClass() != "PCB_VIA"
                                      else p.HitTest(t.GetPosition()) for t in own):
                continue
            layer = pcbnew.B_Cu if p.IsOnLayer(pcbnew.B_Cu) else pcbnew.F_Cu
            c = p.GetPosition()
            half = max(p.GetSize().x, p.GetSize().y) / 2
            # 부품 중심에서 패드 쪽으로 먼저 시도
            f = fp.GetPosition()
            base = math.atan2(c.y - f.y, c.x - f.x) if (c.x, c.y) != (f.x, f.y) else 0.0
            ok = False
            for dist in (half + MM(0.75), half + MM(1.2), half + MM(1.8)):
                for k in (0, 1, -1, 2, -2, 3, -3, 4):
                    a = base + k * math.pi / 4
                    pos = _v(c.x + dist * math.cos(a), c.y + dist * math.sin(a))
                    if sp.via_ok(pos, MM(0.3), net, MM(0.25), ignore_pad=p) and \
                            sp.seg_ok(c, pos, MM(width), layer, net, MM(0.2), p):
                        add_track(board, c, pos, net, layer, width)
                        add_via(board, pos, net)
                        ok = True
                        break
                if ok:
                    break
            done += ok
            fail += not ok
    return done, fail


def stitch_returns(board):
    """층을 바꾸는 I2C·LED 신호 가까이에 두 GND 내층을 잇는 관통 비아를 둔다."""
    sp = Space(board, ("U1", "J1"))
    ground = board.FindNet("GND")
    vias = [t for t in board.GetTracks() if t.GetClass() == "PCB_VIA"]
    points = [t.GetPosition() for t in vias if t.GetNetname() == "GND"]
    pads = [p.GetBoundingBox() for p in sp.pads]
    for rect in pads:
        rect.Inflate(MM(0.5))
    added = 0
    for v in vias:
        if not v.GetNetname().startswith(("/SDA_", "/SCL_", "/TT_LED_", "/KEY_LED_", "/P_")):
            continue
        q = v.GetPosition()
        if any(math.hypot(q.x - a.x, q.y - a.y) <= MM(2.5) for a in points):
            continue
        for radius in (1.2, 1.6, 2.0, 2.4):
            for i in range(16):
                angle = math.pi * i / 8
                pos = _v(q.x + MM(radius) * math.cos(angle), q.y + MM(radius) * math.sin(angle))
                if not sp.via_ok(pos, MM(0.3), ground, MM(0.4), edge_clr=MM(0.9)):
                    continue
                # 같은 넷의 노출 패드에도 드릴이 걸리지 않게 한다.
                if any(rect.Contains(pos) for rect in pads):
                    continue
                add_via(board, pos, ground).SetLocked(True)    # 귀환 비아: 아트(pcb/art.py)가 지우지 않게 잠금
                points.append(pos)
                added += 1
                break
            else:
                continue
            break
    return added


def stitch(board, pitch=6.0, net_name="GND", avoid_fps=()):
    """빈 자리에 격자로 GND 비아."""
    net = board.FindNet(net_name)
    sp = Space(board, avoid_fps)
    bb = board.GetBoardEdgesBoundingBox()
    n = 0
    y = bb.GetY() + MM(pitch / 2)
    while y < bb.GetBottom():
        x = bb.GetX() + MM(pitch / 2)
        while x < bb.GetRight():
            pos = _v(x, y)
            if sp.via_ok(pos, MM(0.3), net, MM(0.35)):
                add_via(board, pos, net)
                n += 1
            x += MM(pitch)
        y += MM(pitch)
    return n
