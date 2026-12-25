"""views[].tiers を指定した図の配置。拠点と網を、書かれた段の順に上から並べる。

段の中の左右は書いた順のまま動かさず、間隔だけを、つながる相手の真上・真下に来るように決める。
段と段の間 (チャネル) は、上の段の側から「名前と番号札 / 横線 / 名前と番号札」の3つの帯に分け、
線の横区間は必ず横線の帯を通す。段を飛ばす線は、間の段の箱と箱のあいだを抜ける。
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field, replace
from typing import Optional

from .cloud_row import CLOUD_EDGE, CLOUD_GAP, CloudSpec, _ports, plan_row
from .graph import RenderEdge, RenderGraph, RenderNode
from .svg_layout import (BADGE_R, BADGE_ROW_H, BADGE_STACK_MAX, CLOUD_H, LABEL_ROW_H, NEIGHBOR_TYPES,
                         NOTE_LINE_H, OVERLAY_TYPES, SITE_GAP, SITE_PAD, SITE_TITLE_H, SKY_LANE_H, X_GAP,
                         Placed, RoutedEdge, SiteBox, SvgLayout, _number_badges, _port_slots, _shift,
                         _sky_width, _Sub, _unit_box, line_half_w, node_size, text_w)

LEFT = 40.0
PASS_PITCH = 16.0     # 段を飛ばす線が箱のあいだを抜けるときの間隔
PASS_GAP = 44.0       # 段を飛ばす線がある段の、網どうしの間隔
NAMED_MAX = 6         # 線の名前の幅に合わせて間隔を広げる、段の中の箱の数の上限
AREA_PAD = 26.0       # 網を囲む範囲 (BGP AS 等) が、網の外へ出る幅
CHANNEL_MARGIN = 24.0
CHANNEL_MIN = 64.0
UP, DOWN = "up", "down"


@dataclass
class _Item:
    """段に置く箱。拠点 (枠付き)、拠点枠の無いノード、網のどれか。"""
    key: str                     # 拠点の ID か、ノードの ID
    tier: int
    w: float
    h: float
    label: Optional[str] = None  # 拠点の名前 (枠付きのときだけ)
    sub: Optional[_Sub] = None   # 網では None
    cloud: Optional[RenderNode] = None
    x: float = 0.0
    y: float = 0.0

    @property
    def cx(self) -> float:
        return self.x + self.w / 2


@dataclass
class _Line:
    """箱と箱を結ぶ線。ends は src・dst の (箱, ノード ID, 箱から出る向き)。"""
    edge: RenderEdge
    ends: tuple[tuple[_Item, str, str], tuple[_Item, str, str]]
    x: list[float] = field(default_factory=lambda: [0.0, 0.0])  # src・dst の、箱から出る x
    passes: dict[int, float] = field(default_factory=dict)      # 飛ばす段 → 抜ける x

    @property
    def device_end(self) -> int:
        """名前と番号札を付ける側 (網につながる線では機器の側)。"""
        return 1 if self.ends[0][0].cloud else 0


@dataclass
class _Seg:
    """1つのチャネルの中の線。端はチャネルの上辺 (True) か下辺 (False) につく。"""
    line: int
    a: tuple[float, bool]
    b: tuple[float, bool]

    def xs(self, top: bool) -> list[float]:
        return [x for x, t in (self.a, self.b) if t == top]


def _spread(want: list[float], sep: list[float]) -> list[float]:
    """want に近く、隣との間隔が sep 以上になる位置 (ずれの二乗和が最小)。"""
    offset = [0.0]
    for s in sep:
        offset.append(offset[-1] + s)
    blocks: list[list[float]] = []  # [合計, 個数]
    for w, o in zip(want, offset):
        blocks.append([w - o, 1])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            total, n = blocks.pop()
            blocks[-1][0] += total
            blocks[-1][1] += n
    base = [total / n for total, n in blocks for _ in range(int(n))]
    return [b + o for b, o in zip(base, offset)]


def _orient(nodes: list[RenderNode], edges: list[RenderEdge],
            ups: set[str], downs: set[str]) -> list[RenderEdge]:
    """上の段へ出る機器が上、下の段へ出る機器が下に来るよう、拠点の中の線の向きを揃える。"""
    if not ups or not downs - ups:
        return edges
    adj: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        if e.type not in OVERLAY_TYPES:
            adj[e.src].append(e.dst)
            adj[e.dst].append(e.src)
    # 冗長グループは同じ段に並ぶので、1台とみなして上からの遠さを測る
    group = {n.id: n.group or n.id for n in nodes}
    peers: dict[str, list[str]] = defaultdict(list)
    for n in nodes:
        peers[group[n.id]].append(n.id)
    dist: dict[str, int] = {}
    level = [n.id for n in nodes if n.id in ups]
    depth = 0
    while level:
        level = [m for n in dict.fromkeys(level) for m in peers[group[n]] if m not in dist]
        dist.update((n, depth) for n in level)
        level = [m for n in level for m in adj[n] if m not in dist]
        depth += 1
    far = len(dist) + 1
    return [replace(e, src=e.dst, dst=e.src, src_label=e.dst_label, dst_label=e.src_label,
                    reverse_arrow=e.directed and not e.reverse_arrow)
            if e.type != "static" and not e.src_note and not e.vlan_note
            and dist.get(e.src, far) > dist.get(e.dst, far) else e for e in edges]


class _TierLayout:
    def __init__(self, graph: RenderGraph):
        self.graph = graph
        self.cloud_ids = {n.id for n in graph.nodes if n.kind == "cloud"}
        self.out = SvgLayout(title=graph.title)
        self._build()
        self._place_x()
        self._route_x()
        self._stack()
        self._emit()

    # ---- 箱と線 ----
    def _build(self) -> None:
        graph = self.graph
        nodes = {n.id: n for n in graph.nodes}
        members: dict[str, list[RenderNode]] = defaultdict(list)
        for n in graph.nodes:
            if n.site:
                members[n.site].append(n)
        names = dict(graph.groups)
        rows = [row for row in ([k for k in tier if k in members or k in nodes]
                                for tier in graph.tiers) if row]
        self.n_tiers = len(rows)
        tier_of = {k: t for t, row in enumerate(rows) for k in row}
        key_of = {n.id: n.site or n.id for n in graph.nodes}

        def way(a: str, b: str) -> str:
            """a から b への線が a を出る向き。同じ段どうしは段の下 (一番下の段では上) を回す。"""
            ta, tb = tier_of[a], tier_of[b]
            if ta == tb:
                return UP if ta == self.n_tiers - 1 else DOWN
            return DOWN if ta < tb else UP

        cross = [e for e in graph.edges if key_of[e.src] != key_of[e.dst]]
        exits: dict[str, list[tuple[RenderEdge, str, str]]] = defaultdict(list)  # 箱 → (線, 機器, 向き)
        order = {k: (t, i) for t, row in enumerate(rows) for i, k in enumerate(row)}
        for e in cross:
            for nid, other in ((e.src, e.dst), (e.dst, e.src)):
                exits[key_of[nid]].append((e, nid, way(key_of[nid], key_of[other])))
        for key, ex in exits.items():  # 出る線は、行き先の左右の順に並べる
            ex.sort(key=lambda t: order[key_of[t[0].dst if t[1] == t[0].src else t[0].src]][1])
        sky_w = _sky_width(graph.edges, {n.id: n.site for n in graph.nodes}, self.cloud_ids)
        # ネイバー関係・静的経路の名前は番号札にできないので、隣の線にかからない間隔をとる
        sides: dict[tuple[str, str], list[tuple[RenderEdge, str]]] = defaultdict(list)
        for ex in exits.values():
            for e, nid, d in ex:
                sides[(nid, d)].append((e, e.dst if nid == e.src else e.src))
        for (nid, _), ends in sides.items():
            texts = [text_w(e.label, 12.5) for e, other in ends if e.type in NEIGHBOR_TYPES and e.label
                     and (e.src == nid or other in self.cloud_ids)]
            if len(ends) >= 2 and texts:
                pitch = max(texts) / 2 + 14 + max(line_half_w(e) for e, _ in ends)
                sky_w[nid] = max(sky_w.get(nid, 0.0),
                                 pitch * _port_slots([o for _, o in ends], self.cloud_ids)[1])

        self.items: dict[str, _Item] = {}
        self.rows: list[list[_Item]] = []
        for t, row in enumerate(rows):
            self.rows.append([])
            for key in row:
                if key in self.cloud_ids:
                    w, h = node_size(nodes[key])
                    item = _Item(key, t, w, h, cloud=nodes[key])
                else:
                    group = members.get(key) or [nodes[key]]
                    ids = {n.id for n in group}
                    inner = [e for e in graph.edges if e.src in ids and e.dst in ids]
                    ex = exits[key]
                    ups = [(e, n) for e, n, d in ex if d == UP]
                    downs = [(e, n) for e, n, d in ex if d == DOWN]
                    if downs and not ups:  # 線が下にだけ出る拠点は、WAN 側の機器を下にする
                        sub = _Sub(group, inner, sky_w, downs)
                        sub.flip()
                    else:
                        inner = _orient(group, inner, {n for _, n in ups}, {n for _, n in downs})
                        sub = _Sub(group, inner, sky_w, ups, downs)
                    sid = key if key in members else None
                    w, h = _unit_box(sid, sub)
                    item = _Item(key, t, w, h, label=names.get(key, key) if sid else None, sub=sub)
                self.items[key] = item
                self.rows[-1].append(item)

        def end(a: str, b: str) -> tuple[_Item, str, str]:
            return self.items[key_of[a]], a, way(key_of[a], key_of[b])
        self.lines = [_Line(e, (end(e.src, e.dst), end(e.dst, e.src))) for e in cross]
        self.skipped = {t for ln in self.lines for t in self._between(ln)}
        in_area = {n for ids in graph.domain_members.values() for n in ids}
        # 範囲 (BGP AS 等) で囲む網があるときは、囲みが隣の網にかからない間隔をとる
        self.area_pad = {t: AREA_PAD if in_area & {i.key for i in row if i.cloud} else 0.0
                         for t, row in enumerate(self.rows)}
        self.cloud_gap = {t: PASS_GAP + 2 * pad if t in self.skipped else PASS_GAP if pad else CLOUD_GAP
                          for t, pad in self.area_pad.items()}

    @staticmethod
    def _between(ln: _Line) -> list[int]:
        """線が飛ばす段 (src から dst への順)。"""
        a, b = ln.ends[0][0].tier, ln.ends[1][0].tier
        return list(range(a + 1, b)) if a < b else list(range(a - 1, b, -1))

    # ---- 左右の位置 ----
    def _gap(self, a: _Item, b: _Item) -> float:
        if a.label or b.label:
            return SITE_GAP
        return max(X_GAP, self.cloud_gap[a.tier])

    def _place_x(self) -> None:
        near: dict[str, list[_Item]] = defaultdict(list)
        for ln in self.lines:
            a, b = ln.ends[0][0], ln.ends[1][0]
            if a.tier != b.tier:
                near[a.key].append(b)
                near[b.key].append(a)

        # 箱が少ない段では、線の名前を1行に並べられる間隔をとる
        named: dict[str, float] = defaultdict(float)
        for ln in self.lines:
            if ln.edge.label:
                key = ln.ends[ln.device_end][0].key
                named[key] = max([named[key]] + [text_w(s, 12.5) + 12 for s in ln.edge.label.split("\n")])

        def settle(row: list[_Item]) -> None:
            want = [sum(o.cx for o in near[i.key]) / len(near[i.key]) if near[i.key] else i.cx for i in row]
            sep = [max(a.w / 2 + b.w / 2 + self._gap(a, b), (named[a.key] + named[b.key]) / 2 + 14
                       if len(row) <= NAMED_MAX else 0.0) for a, b in zip(row, row[1:])]
            for item, cx in zip(row, _spread(want, sep)):
                item.x = cx - item.w / 2

        for row in self.rows:
            x = -(sum(i.w for i in row) + sum(self._gap(a, b) for a, b in zip(row, row[1:]))) / 2
            for k, item in enumerate(row):
                item.x = x
                x += item.w + (self._gap(item, row[k + 1]) if k + 1 < len(row) else 0.0)
        for _ in range(12):
            for row in [*self.rows, *reversed(self.rows)]:
                settle(row)

    def _route_x(self) -> None:
        for _ in range(4):  # 網の幅と、線が1本だけの箱の位置を、互いに合わせる
            self._device_ports()
            for t, row in enumerate(self.rows):
                if not any(i.cloud for i in row):
                    self._pass_tier(t)
            for row in self.rows:
                if any(i.cloud for i in row):
                    self._plan_clouds(row)
            for t, row in enumerate(self.rows):
                if any(i.cloud for i in row):
                    self._pass_tier(t)
            if not self._center_single_lines():
                break

    def _device_ports(self) -> None:
        """箱から出る線の x。拠点の中を通り抜ける線は、中で確保した通り道の端に合わせる。"""
        attach: dict[tuple[str, str], list[tuple[float, int, int]]] = defaultdict(list)
        for i, ln in enumerate(self.lines):
            for k, (item, nid, way) in enumerate(ln.ends):
                if item.cloud:
                    continue
                leg = item.sub.legs.get((id(ln.edge), nid))
                if leg:
                    ln.x[k] = item.x + (SITE_PAD if item.label else 0) + leg[-1][0]
                else:
                    attach[(nid, way)].append((ln.ends[1 - k][0].cx, i, k))
        for (nid, _), ends in attach.items():
            ends.sort()
            item = self.lines[ends[0][1]].ends[ends[0][2]][0]
            p = item.sub.placed[nid]
            left = item.x + (SITE_PAD if item.label else 0) + p.x
            at, total = _port_slots([self.lines[i].ends[1 - k][1] for _, i, k in ends], self.cloud_ids)
            for pos, (_, i, k) in zip(at, ends):
                self.lines[i].x[k] = left + p.w * pos / total

    def _pass_tier(self, t: int) -> None:
        """段 t を飛ばす線が抜ける x を、箱のあいだか、段の左右の外側に決める。"""
        users = [ln for ln in self.lines if t in self._between(ln)]
        if not users:
            return
        row = sorted(self.rows[t], key=lambda i: i.x)
        slots: list[float] = []
        pad = self.area_pad[t]
        for a, b in zip(row, row[1:]):
            lo, hi = a.x + a.w + pad, b.x - pad
            n = int((hi - lo - 12) // PASS_PITCH)
            slots += [(lo + hi) / 2 + (k - (n - 1) / 2) * PASS_PITCH for k in range(n)]
        for k in range(len(users)):
            slots += [row[0].x - 22 - pad - k * PASS_PITCH,
                      row[-1].x + row[-1].w + 22 + pad + k * PASS_PITCH]

        def want(ln: _Line) -> float:
            xs = [x if not item.cloud else min(max(ln.x[1 - k], item.x), item.x + item.w)
                  for k, (x, (item, _, _)) in enumerate(zip(ln.x, ln.ends))]
            return sum(xs) / 2
        for ln in sorted(users, key=want):
            ln.passes[t] = min(slots, key=lambda x: (abs(x - want(ln)), x))
            slots.remove(ln.passes[t])

    def _arrival(self, ln: _Line, k: int) -> float:
        """線が k 側の箱の段へ来るときの x (段を飛ばす線は、最後に抜けた所の x)。"""
        skipped = self._between(ln)
        if skipped:
            t = skipped[0] if k == 0 else skipped[-1]
            if t in ln.passes:
                return ln.passes[t]
        return ln.x[1 - k]

    def _plan_clouds(self, row: list[_Item]) -> None:
        """網を、つながる機器の真上・真下まで広げ、線をつなぐ x を決める。"""
        lines: dict[str, list[tuple[tuple[int, int], float, float]]] = {i.key: [] for i in row if i.cloud}
        for n, ln in enumerate(self.lines):
            for k, (item, _, _) in enumerate(ln.ends):
                if item.key in lines and item.tier == row[0].tier:
                    lines[item.key].append(((n, k), self._arrival(ln, k), line_half_w(ln.edge)))
        gap = self.cloud_gap[row[0].tier]
        port: dict[tuple[int, int], float] = {}
        if all(i.cloud for i in row):
            shift = min([x for v in lines.values() for _, x, _ in v] + [i.x for i in row]) - 400.0
            plan = plan_row([CloudSpec(i.key, node_size(i.cloud)[0],
                                       [(key, x - shift, h) for key, x, h in lines[i.key]]) for i in row], gap)
            for item in row:
                item.x, item.w = plan.x[item.key][0] + shift, plan.x[item.key][1]
            port = {key: x + shift for key, x in plan.port.items()}
        else:  # 拠点と同じ段の網は、隣の箱にかからない範囲で広げる
            for k, item in enumerate(row):
                if not item.cloud or not lines[item.key]:
                    continue
                mid, half = item.cx, node_size(item.cloud)[0] / 2
                xs = [x for _, x, _ in lines[item.key]]
                lo = row[k - 1].x + row[k - 1].w + self._gap(row[k - 1], item) if k else -1e9
                hi = row[k + 1].x - self._gap(item, row[k + 1]) if k + 1 < len(row) else 1e9
                lo = min(mid - half, max(lo, min(xs) - CLOUD_EDGE))
                hi = max(mid + half, min(hi, max(xs) + CLOUD_EDGE))
                item.x, item.w = lo, hi - lo
                for side in (UP, DOWN):
                    ends = sorted((t for t in lines[item.key]
                                   if self.lines[t[0][0]].ends[t[0][1]][2] == side), key=lambda t: t[1])
                    if ends:
                        pitch = 10.0 + 2 * max(h for _, _, h in ends)
                        for (key, _, _), x in zip(ends, _ports([x for _, x, _ in ends], lo, hi, pitch)[0]):
                            port[key] = min(max(x, lo + 8), hi - 8)
        for (n, k), x in port.items():
            self.lines[n].x[k] = x
        # 網の上側か下側に1本だけつながる線は、網の中心につなぐ
        for (n, k), x in self._single_ends():
            item = self.lines[n].ends[k][0]
            if item.tier == row[0].tier and abs(item.cx - self._arrival(self.lines[n], k)) < 1:
                self.lines[n].x[k] = item.cx

    def _single_ends(self) -> list[tuple[tuple[int, int], float]]:
        """網の同じ側に1本だけつながる線の端と、網の中心の x。"""
        by: dict[tuple[str, str], list[tuple[int, int]]] = defaultdict(list)
        for n, ln in enumerate(self.lines):
            for k, (item, _, way) in enumerate(ln.ends):
                if item.cloud:
                    by[(item.key, way)].append((n, k))
        return [(v[0], self.items[key].cx) for (key, _), v in by.items() if len(v) == 1]

    def _center_single_lines(self) -> bool:
        """網へ1本だけ出る線を網の中心につなげるよう、箱を左右に動かす。動かしたら True。"""
        moved = False
        for (n, k), target in self._single_ends():
            ln = self.lines[n]
            item = ln.ends[1 - k][0]
            if item.cloud or self._between(ln):
                continue
            d = target - ln.x[1 - k]
            row = self.rows[item.tier]
            at = row.index(item)
            if at:
                d = max(d, row[at - 1].x + row[at - 1].w + self._gap(row[at - 1], item) - item.x)
            if at + 1 < len(row):
                d = min(d, row[at + 1].x - self._gap(item, row[at + 1]) - item.x - item.w)
            # 同じ箱から同じ側へ別の線も出ているなら、そちらが曲がるので動かさない
            same = sum(1 for o in self.lines for it, _, way in o.ends if it is item and way == ln.ends[1 - k][2])
            if same == 1 and abs(d) > 0.5:
                item.x += d
                moved = True
        return moved

    # ---- 上下の位置 ----
    def _segments(self) -> dict[int, list[_Seg]]:
        """チャネル c は段 c-1 と段 c の間 (0 は一番上の段の上)。"""
        res: dict[int, list[_Seg]] = defaultdict(list)
        for i, ln in enumerate(self.lines):
            (a, _, way_a), (b, _, _) = ln.ends
            if a.tier == b.tier:
                top = way_a == DOWN
                res[a.tier + (1 if top else 0)].append(_Seg(i, (ln.x[0], top), (ln.x[1], top)))
                continue
            down = a.tier < b.tier
            xs = [ln.x[0]] + [ln.passes[t] for t in self._between(ln)] + [ln.x[1]]
            for s, (xa, xb) in enumerate(zip(xs, xs[1:])):
                c = a.tier + 1 + s if down else a.tier - s
                res[c].append(_Seg(i, (xa, down), (xb, not down)))
        return res

    @staticmethod
    def _lanes(segs: list[_Seg]) -> dict[int, int]:
        """横線の段 (0 が一番上)。縦線どうしが重ならない順に積み、交差の少ない並びを採る。"""
        bent = [s for s in segs if s.a[1] == s.b[1] or abs(s.a[0] - s.b[0]) > 0.5]
        span = {s.line: (min(s.a[0], s.b[0]) - 8, max(s.a[0], s.b[0]) + 8) for s in bent}

        def above(a: _Seg, b: _Seg) -> bool:
            """a の上から下りる縦線と、b の下へ下りる縦線が同じ所にある (a の横線を上にする)。"""
            return any(abs(x - y) < 12 for x in a.xs(True) for y in b.xs(False))

        def pack(order: list[_Seg]) -> dict[int, int]:
            lane: dict[int, int] = {}
            rest = list(order)
            while rest:
                s = min(rest, key=lambda b: sum(above(a, b) for a in rest if a is not b))
                rest.remove(s)
                lo, hi = span[s.line]
                low = max([lane[o.line] + 1 for o in bent if o.line in lane and above(o, s)], default=0)
                used = {lane[o.line] for o in bent if o.line in lane
                        and span[o.line][0] < hi and lo < span[o.line][1]}
                lane[s.line] = next(n for n in range(low, len(bent) + low + 1) if n not in used)
            return lane

        def cost(lane: dict[int, int]) -> int:
            n = 0
            for s in bent:
                lo, hi = span[s.line][0] + 8, span[s.line][1] - 8
                for o in segs:
                    if o is s:
                        continue
                    mine = lane[s.line]
                    level = lane.get(o.line)
                    n += sum(lo < x < hi for x in o.xs(True) if level is None or level > mine)
                    n += sum(lo < x < hi for x in o.xs(False) if level is not None and level < mine)
            return n

        order = sorted(bent, key=lambda s: span[s.line][1] - span[s.line][0])
        best = min((pack(o) for o in (order, order[::-1])), key=cost, default={})
        low_cost = cost(best)
        improved = 1 < len(order) <= 16
        while improved and low_cost:
            improved = False
            for i in range(len(order)):
                for j in range(i + 1, len(order)):
                    cand = order[:]
                    cand[i], cand[j] = cand[j], cand[i]
                    lane = pack(cand)
                    if (c := cost(lane)) < low_cost:
                        order, best, low_cost, improved = cand, lane, c, True
        return best

    def _stack(self) -> None:
        segs = self._segments()
        self.lane = {c: self._lanes(s) for c, s in segs.items()}
        self._plan_labels(segs)
        sky = SKY_LANE_H + (8.0 if any(len(ln.edge.encap) >= 2 for ln in self.lines) else 0.0)
        self.sky = sky
        self.lane_y: dict[int, float] = {}
        self.zone_y: dict[tuple[int, bool], float] = {}  # 番号札の帯の、箱に近い側の辺
        y = 50.0 if not any(i.label for i in self.rows[0]) else 62.0
        self.bottom = y
        for c in range(self.n_tiers + 1):
            if segs.get(c) or 0 < c < self.n_tiers:
                start = y
                if c and self.area_pad[c - 1]:
                    y += self.area_pad[c - 1] - 6
                self.zone_y[(c, True)] = y + (CHANNEL_MARGIN if self._zone_h(c, True) else 0.0)
                y = self.zone_y[(c, True)] + self._zone_h(c, True) + (20 if self.lane.get(c) else 0)
                self.lane_y[c] = y
                n = max(self.lane.get(c, {}).values(), default=-1) + 1
                y += n * sky + self._zone_h(c, False)
                self.zone_y[(c, False)] = y
                y += CHANNEL_MARGIN
                if c < self.n_tiers:
                    if self.area_pad[c]:  # 範囲の囲みと名前の分
                        y += self.area_pad[c]
                    if any(i.label for i in self.rows[c]):  # 拠点名を書く分
                        y += 10
                    y = max(y, start + CHANNEL_MIN)
            if c < self.n_tiers:
                row = self.rows[c]
                h = max(i.h for i in row)
                ways: dict[str, set[str]] = defaultdict(set)
                for ln in self.lines:
                    for item, _, way in ln.ends:
                        ways[item.key].add(way)
                for i in row:  # 線の出る側の辺を揃える。両側に出る箱と網は中央
                    i.y = y + {frozenset({UP}): 0.0, frozenset({DOWN}): h - i.h}.get(
                        frozenset(ways[i.key]), (h - i.h) / 2 if ways[i.key] else 0.0)
                y += h
            self.bottom = y

    # ---- 名前と番号札 ----
    def _plan_labels(self, segs: dict[int, list[_Seg]]) -> None:
        self.label: dict[int, tuple[tuple[int, bool], float, float, float, int]] = {}  # 線 → (帯, 中心, 幅, 高さ, 行)
        self.badge: dict[int, tuple[tuple[int, bool], float, int]] = {}  # 線 → (帯, x, 行)
        self.zone_labels: dict[tuple[int, bool], list[list[tuple[float, float]]]] = defaultdict(list)
        self.zone_label_h: dict[tuple[int, bool], float] = defaultdict(lambda: LABEL_ROW_H)
        self.zone_badges: dict[tuple[int, bool], list[list[tuple[float, float]]]] = defaultdict(list)
        self.zone_lock: set[tuple[int, bool]] = set()
        plan = []
        for i, ln in enumerate(self.lines):
            e = ln.edge
            if not e.label and not e.bundle:
                continue
            k = ln.device_end
            item, _, way = ln.ends[k]
            zone = (item.tier + (1 if way == DOWN else 0), way == DOWN)
            x = ln.x[k]
            if e.bundle:
                plan.append((i, zone, x, None, 0.0))
                continue
            w = max(text_w(s, 12.5) for s in e.label.split("\n")) + 12
            others = [(ox, line_half_w(self.lines[s.line].edge) - 2) for s in segs[zone[0]] for ox in s.xs(zone[1]) if s.line != i or ox != x]
            off = w / 2 + line_half_w(e) + 2
            cands = [(x, 0.0), (x - off, 24.0), (x + off, 24.0)]
            if e.type in NEIGHBOR_TYPES:  # 番号札に逃がせないので、余白の狭い所も候補にする
                cands += [(x + sign * d, -2.0) for d in range(4, int(w / 2) - 6, 4) for sign in (1, -1)]
                cands += [(x + off, -5.0), (x - off, -5.0)]
            center = next((c for c, m in cands
                           if not any(c - w / 2 - 6 - m - half < ox < c + w / 2 + 6 + m + half
                                      for ox, half in others)), None)
            if center is None and (e.type in NEIGHBOR_TYPES or e.emphasis is not None):
                center = x
            plan.append((i, zone, x, center, w))
        use_badges = any(center is None for *_, center, _ in plan)
        for i, zone, x, center, w in plan:
            e = self.lines[i].edge
            if use_badges and e.emphasis is None and e.type not in NEIGHBOR_TYPES:
                depth = len(e.bundle) if 0 < len(e.bundle) <= BADGE_STACK_MAX else 1
                lo, hi = x - BADGE_R - 3, x + BADGE_R + 3
                self.badge[i] = (zone, x, self._reserve(self.zone_badges[zone], lo, hi, depth))
                if "ipsec" in e.encap and not self.lines[i].ends[self.lines[i].device_end][0].label:
                    self.zone_lock.add(zone)  # 拠点枠が無い図では、箱と番号札の間に鍵の印を置く
                continue
            h = 18.0 * len(e.label.split("\n")) + 6
            row = self._reserve(self.zone_labels[zone], center - w / 2 - 6, center + w / 2 + 6, 1)
            self.zone_label_h[zone] = max(self.zone_label_h[zone], h + 8)
            self.label[i] = (zone, center, w, h, row)

    @staticmethod
    def _reserve(rows: list[list[tuple[float, float]]], lo: float, hi: float, depth: int) -> int:
        k = next(r for r in range(len(rows) + 1)
                 if all(hi < a or lo > b for row in rows[r:r + depth] for a, b in row))
        while len(rows) < k + depth:
            rows.append([])
        for row in rows[k:k + depth]:
            row.append((lo, hi))
        return k

    def _zone_h(self, c: int, top: bool) -> float:
        z = (c, top)
        return (len(self.zone_badges[z]) * BADGE_ROW_H + (24 if z in self.zone_lock else 0)
                + len(self.zone_labels[z]) * self.zone_label_h[z] + (6 if self.zone_labels[z] else 0))

    # ---- 出力 ----
    def _emit(self) -> None:
        out = self.out
        xs = [i.x for row in self.rows for i in row]
        xs += [x for ln in self.lines for x in [*ln.x, *ln.passes.values()]]
        xs += [c - w / 2 for _, c, w, _, _ in self.label.values()]
        dx = LEFT - min(xs, default=0.0)
        for item in self.items.values():
            item.x += dx
            if item.cloud:
                out.placed[item.key] = Placed(item.cloud, item.x, item.y, item.w, CLOUD_H)
            elif item.label:
                out.site_boxes.append(SiteBox(item.key, item.label, item.x, item.y, item.w, item.h))
                _shift(item.sub, item.x + SITE_PAD, item.y + SITE_TITLE_H + SITE_PAD, out)
            else:
                _shift(item.sub, item.x, item.y, out)
        for i, ln in enumerate(self.lines):
            out.routed.append(self._routed(i, ln, dx))
        right = [i.x + i.w for i in self.items.values()]
        right += [x + dx for ln in self.lines for x in [*ln.x, *ln.passes.values()]]
        right += [r.label_box[0] + r.label_box[2] for r in out.routed if r.label_box]
        out.width = max(right, default=0.0) + LEFT
        out.height = self.bottom + 40
        if any(r.badge for r in out.routed):
            _number_badges(out, self.cloud_ids)
            out.notes_xy = (LEFT, self.bottom + 28)  # 対応表は一番下の段の下に置く
            out.height = out.notes_xy[1] + NOTE_LINE_H * len(out.notes) + 24

    def _leg(self, ln: _Line, k: int, dx: float) -> list[tuple[float, float]]:
        """箱の中の端点から、箱を出る所まで。"""
        item, nid, way = ln.ends[k]
        x = ln.x[k] + dx
        if item.cloud:  # 楕円の縁 (管の角が出ない高さ)
            t = min((abs(x - item.cx) + line_half_w(ln.edge)) / (item.w / 2), 1.0)
            dy = CLOUD_H / 2 * (1 - t * t) ** 0.5
            return [(x, item.y + CLOUD_H / 2 + (dy if way == DOWN else -dy))]
        ox, oy = (item.x + SITE_PAD, item.y + SITE_TITLE_H + SITE_PAD) if item.label else (item.x, item.y)
        leg = item.sub.legs.get((id(ln.edge), nid))
        if leg:
            return [(px + ox, py + oy) for px, py in leg]
        p = item.sub.placed[nid]
        return [(x, oy + p.y + (p.h if way == DOWN else 0.0))]

    def _routed(self, i: int, ln: _Line, dx: float) -> RoutedEdge:
        e = ln.edge
        src, dst = self._leg(ln, 0, dx), self._leg(ln, 1, dx)
        (a, _, way), (b, _, _) = ln.ends
        points = list(src)
        xs = [ln.x[0]] + [ln.passes[t] for t in self._between(ln)] + [ln.x[1]]
        for s, (xa, xb) in enumerate(zip(xs, xs[1:])):
            c = a.tier + 1 + s if way == DOWN else a.tier - s
            if i in self.lane[c]:
                y = self.lane_y[c] + self.lane[c][i] * self.sky
                points += [(xa + dx, y), (xb + dx, y)]
        points += reversed(dst)
        r = RoutedEdge(e, points)
        for k, text in enumerate((e.src_label, e.dst_label)):
            item, _, w = ln.ends[k]
            if not text or item.cloud:
                continue
            x, y = (src if k == 0 else dst)[0]
            if k == 0:  # src の名前は基準点の下、dst の名前は基準点の上に書かれる
                r.src_port_label = (x, y if w == DOWN else y - 18, text)
            else:
                r.dst_port_label = (x, y + 18 if w == DOWN else y, text)
        if i in self.label:
            zone, center, w, h, row = self.label[i]
            depth = (len(self.zone_badges[zone]) * BADGE_ROW_H + row * self.zone_label_h[zone]
                     + (6 if self.zone_badges[zone] else 0))
            y = self.zone_y[zone] + depth if zone[1] else self.zone_y[zone] - depth - h
            r.label_box = (center + dx - w / 2, y, w, h)
        if i in self.badge:
            zone, x, row = self.badge[i]
            depth = (row + 0.5) * BADGE_ROW_H + (24 if zone in self.zone_lock else 0)
            stack = max(len(e.bundle), 1) if len(e.bundle) <= BADGE_STACK_MAX else 1
            if zone[1]:  # まとめた管の番号札は下から上へ積むので、上の段の側では一番下の札を基準にする
                r.badge = (x + dx, self.zone_y[zone] + depth + (stack - 1) * BADGE_ROW_H, 0)
            else:
                r.badge = (x + dx, self.zone_y[zone] - depth, 0)
        return r


def layout_tiers(graph: RenderGraph) -> SvgLayout:
    return _TierLayout(graph).out
