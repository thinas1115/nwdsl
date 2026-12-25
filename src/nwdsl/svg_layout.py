"""不変条件保証型レイアウトエンジン (ADR-0008)。

保証する不変条件:
  I1: ノード同士が重ならない (スロット割当)
  I2: ラベルが何とも重ならない (ポートスロット + 区間スケジューリングの帯)
  I3: 線がノード箱を貫通しない (Sugiyama ダミー頂点により全セグメントを
      行間チャネルに閉じ込める。大域配線は空域レーン + コリドーのみ通す)

美しさ (交差数) は重心法による順序付けで最小化を試みるが、保証対象ではない。
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field, replace
from math import cos, pi, sin
from typing import Optional

from .cloud_row import CLOUD_GAP, ROW_MIN_X, CloudSpec, order_units, plan_row
from .graph import RenderEdge, RenderGraph, RenderNode

NODE_H = 46
DUMMY_W = 10
X_GAP = 30
CHANNEL_BASE = 56
LANE_H = 16
PORT_MIN = 52
SITE_PAD = 26
SITE_TITLE_H = 30
SITE_GAP = 56
SKY_LANE_H = 18
LABEL_ROW_H = 36
BADGE_R = 9          # 番号札 (ラベルを置くと他の線を跨ぐ回線に付ける) の半径
BADGE_ROW_H = 24
BADGE_STACK_MAX = 5   # まとめた管の番号札を縦に並べる数の上限 (超えたら範囲で書く)
NOTE_LINE_H = 22     # 番号札の対応表の行高
CLOUD_H = 60


# 段組みに影響させず、2台を結ぶ線として上から重ねる種類 (ネイバー関係・静的経路)
OVERLAY_TYPES = ("peering", "static")
# 回線ではない線 (ネイバー関係・静的経路)。名前は番号札にせず、OSPF の帯の名前と同じく線の上に置く
NEIGHBOR_TYPES = OVERLAY_TYPES + ("peer-via",)
PORT_LINE_H = 13     # 複数行の端点ラベル (IF名 + GW 冗長の実IP・役割) の行高


def src_port_text(e: RenderEdge) -> Optional[str]:
    """src 側の端点ラベル (IF名、GW 冗長なら次の行に実IP・役割)。"""
    if e.src_label and e.src_note:
        return f"{e.src_label}\n{e.src_note}"
    return e.src_label


def dst_port_text(e: RenderEdge) -> Optional[str]:
    """dst 側 (下側の機器) の端点ラベル。配線の VLAN は IF 名の上の行に書く。"""
    if e.vlan_note:
        return f"{e.vlan_note}\n{e.dst_label}" if e.dst_label else e.vlan_note
    return e.dst_label


def port_text_w(text: str) -> float:
    return max(text_w(t, 10.5) for t in text.split("\n"))


def text_w(text: str, size: float = 13.0) -> float:
    """概算テキスト幅 (CJK=1.05em / ASCII=0.62em)。"""
    w = 0.0
    for ch in text:
        w += size * (1.05 if ord(ch) > 0x2E80 else 0.62)
    return w


ICON_W = 26.0         # 機器の箱の左端に置く機器種別アイコンの幅
ICON_ROLES = ("router", "l3switch", "l2switch", "firewall", "loadbalancer",
              "wlc", "ap", "server", "client")


def has_role_icon(node: RenderNode) -> bool:
    return node.kind in ("device", "external-device") and node.role in ICON_ROLES


def nat_tag(node: RenderNode, line: str) -> Optional[str]:
    """箱の IF の行 ("Gi0/0/0: 203.0.113.10/29") に添える NAT の印 ("outside" 等)。"""
    name = line.split(":", 1)[0]
    return node.nat_ifs.get(name) if node.nat_ifs and ":" in line else None


def node_size(node: RenderNode) -> tuple[float, float]:
    lines = node.label.split("\n")
    w = max(90.0, max(text_w(s, 13) + (text_w(" " + t, 13) if (t := nat_tag(node, s)) else 0)
                      for s in lines) + 28)
    if node.kind == "cloud":
        return max(w + 4, 100), CLOUD_H
    if node.kind == "vip":  # GW 冗長の仮想ゲートウェイ (点線の楕円)
        return w + 24, 46.0
    if has_role_icon(node):
        w += ICON_W  # 左端に機器種別のアイコンを置く分
    h = 30 + 16 * max(0, len(lines) - 1)
    return w, max(h, 40)


@dataclass
class Placed:
    node: RenderNode
    x: float = 0.0  # 左上
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0

    @property
    def cx(self) -> float:
        return self.x + self.w / 2


@dataclass
class RoutedEdge:
    edge: RenderEdge
    points: list[tuple[float, float]] = field(default_factory=list)
    label_box: Optional[tuple[float, float, float, float]] = None  # x,y,w,h (中央配置済み)
    src_port_label: Optional[tuple[float, float, str]] = None
    dst_port_label: Optional[tuple[float, float, str]] = None
    badge: Optional[tuple[float, float, int]] = None  # 番号札 (cx, cy, 番号)。ラベルは対応表へ
    badge_numbers: list[int] = field(default_factory=list)  # まとめた管の番号札 (下から上へ積む)
    note_ends: list[tuple[str, str]] = field(default_factory=list)  # 対応表に書くトンネルの両端
    note_shared: bool = False  # 対応表の1行が、同じ内容の回線の何本かを表す

    def badge_marks(self) -> list[tuple[float, float, str]]:
        """番号札の (cx, cy, 文字)。"""
        if not self.badge:
            return []
        (cx, cy, _), nums = self.badge, self.badge_numbers
        if len(nums) <= 1:
            return [(cx, cy, str(self.badge[2]))]
        if len(nums) > BADGE_STACK_MAX:
            text = (f"{nums[0]}–{nums[-1]}" if nums[-1] - nums[0] == len(nums) - 1
                    else f"{nums[0]} 他{len(nums) - 1}")
            return [(cx, cy, text)]
        return [(cx, cy - k * BADGE_ROW_H, str(n)) for k, n in enumerate(reversed(nums))]


@dataclass
class SiteBox:
    site_id: str
    label: str
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0


@dataclass
class SvgLayout:
    title: str
    width: float = 0.0
    height: float = 0.0
    placed: dict[str, Placed] = field(default_factory=dict)
    site_boxes: list[SiteBox] = field(default_factory=list)
    routed: list[RoutedEdge] = field(default_factory=list)
    # 番号札を付けた回線の対応表: 左上座標と (番号, 回線) の並び
    notes_xy: tuple[float, float] = (0.0, 0.0)
    notes: list[tuple[int, RoutedEdge]] = field(default_factory=list)


class _Sub:
    """1領域 (拠点内部 or 非グループ全体) の Sugiyama レイアウト。座標は領域ローカル。"""

    def __init__(self, nodes: list[RenderNode], edges: list[RenderEdge],
                 min_w: dict[str, float] | None = None,
                 rising: list[tuple[RenderEdge, str]] | None = None,
                 sinking: list[tuple[RenderEdge, str]] | None = None):
        self.min_w = min_w or {}  # 網・他拠点への線の本数ぶんの、箱の最小幅
        self.rising = rising or []  # 領域の外へ上がる線 (線, 機器)。左からの順
        self.sinking = sinking or []  # 領域の外へ下りる線 (views[].tiers の中段の拠点だけ)
        self.risers: dict[tuple[int, str], list[tuple[float, float]]] = {}  # 下の段の機器から領域の上端まで
        self.sinks: dict[tuple[int, str], list[tuple[float, float]]] = {}  # 上の段の機器から領域の下端まで
        self.nodes = {n.id: n for n in nodes}
        self.edges = edges
        self.placed: dict[str, Placed] = {}
        self.routed: list[RoutedEdge] = []
        self.w = 0.0
        self.h = 0.0
        self._layout()

    @property
    def legs(self) -> dict[tuple[int, str], list[tuple[float, float]]]:
        """領域の中に確保した、機器から領域の端までの通り道。"""
        return {**self.risers, **self.sinks}

    def flip(self) -> None:
        """上下を反転する (網が下に来る拠点で、WAN 側の機器を下にするため)。"""
        def up(box: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
            return box[0], self.h - box[1] - box[3], box[2], box[3]

        def label(pl: Optional[tuple[float, float, str]]) -> Optional[tuple[float, float, str]]:
            # 複数行 (IF 名と添え書き) は、IF 名が線の端に近い行に来るように並べ直す
            return (pl[0], self.h - pl[1], "\n".join(reversed(pl[2].split("\n")))) if pl else None

        for p in self.placed.values():
            p.y = self.h - p.y - p.h
        for r in self.routed:
            r.points = [(x, self.h - y) for x, y in r.points]
            r.label_box = up(r.label_box) if r.label_box else None
            # src の名前は線の端の下、dst の名前は上に書かれるので、線の向きごと入れ替える
            e = r.edge
            r.edge = replace(e, src=e.dst, dst=e.src, src_label=e.dst_label, dst_label=e.src_label,
                             reverse_arrow=e.directed and not e.reverse_arrow)
            r.points.reverse()
            r.src_port_label, r.dst_port_label = label(r.dst_port_label), label(r.src_port_label)
        self.risers, self.sinks = {}, {k: [(x, self.h - y) for x, y in v] for k, v in self.risers.items()}

    # ---- ランク割当 (最長路。向きは graph 側で WAN→LAN に揃っている) ----
    def _ranks(self) -> dict[str, int]:
        rank = {nid: 0 for nid in self.nodes}

        def grp(nid: str) -> Optional[str]:
            n = self.nodes.get(nid)
            return n.group if n is not None else None

        # 冗長グループ (HSRP/VRRPペア・スタック) 内の接続はランク差を生まない (同一段に並べる)
        edges = [e for e in self.edges
                 if not (grp(e.src) and grp(e.src) == grp(e.dst)) and e.type not in OVERLAY_TYPES]
        # 機器どうしをつなぐ線が重ね描き (ネイバー関係・静的経路) しかない論理だけの図では、
        # ネイバー関係の線で段を決める。どの線も段を作らないと全機器が横1列に並び、図が横に長くなる
        def _box(nid: str) -> bool:
            n = self.nodes.get(nid)
            return n is not None and n.kind in ("device", "external-device", "cloud")
        if not any(_box(e.src) and _box(e.dst) for e in edges):
            edges += [e for e in self.edges if e.type == "peering"
                      and not (grp(e.src) and grp(e.src) == grp(e.dst))]
        groups: dict[str, list[str]] = defaultdict(list)
        for nid in self.nodes:
            if grp(nid):
                groups[grp(nid)].append(nid)
        for _ in range(len(self.nodes) + 1):
            changed = False
            for e in edges:
                if e.src in rank and e.dst in rank and rank[e.dst] < rank[e.src] + 1:
                    rank[e.dst] = rank[e.src] + 1
                    changed = True
            for members in groups.values():
                top = max(rank[m] for m in members)
                for m in members:
                    if rank[m] != top:
                        rank[m] = top
                        changed = True
            if not changed:
                break
        # 閉路 (向き付けの同点タイ等) ではランクが不連続になりうるため正規化する
        remap = {v: i for i, v in enumerate(sorted(set(rank.values())))}
        return {k: remap[v] for k, v in rank.items()}

    def _layout(self) -> None:
        if not self.nodes:
            return
        rank = self._ranks()
        max_rank = max(rank.values())

        # ---- ダミー頂点挿入: 全エッジを隣接ランク間セグメントに分解 (I3) ----
        rows: dict[int, list[str]] = defaultdict(list)
        for nid in self.nodes:
            rows[rank[nid]].append(nid)
        chains: list[tuple[RenderEdge, list[str]]] = []  # (edge, [src, d1, .., dst])
        same_rank: list[RenderEdge] = []
        dummy_no = 0
        for e in self.edges:
            if e.src not in self.nodes or e.dst not in self.nodes:
                continue
            r1, r2 = rank[e.src], rank[e.dst]
            if r1 == r2:
                same_rank.append(e)
                continue
            lo, hi = (e.src, e.dst) if r1 < r2 else (e.dst, e.src)
            chain = [lo]
            for r in range(min(r1, r2) + 1, max(r1, r2)):
                dummy_no += 1
                did = f"__d{dummy_no}"
                rank[did] = r
                rows[r].append(did)
                chain.append(did)
            chain.append(hi)
            if r1 > r2:  # 経路点列は常に src 起点で持つ
                chain = list(reversed(chain))
            chains.append((e, chain))
        # 下の段の機器から領域の外へ上がる線も、上端までの通り道を1本ずつ確保する
        n_rising: dict[str, int] = defaultdict(int)
        riser_of: dict[int, tuple[RenderEdge, str]] = {}  # chain id -> (線, 機器)
        for e, nid in self.rising:
            if rank[nid] == 0:
                continue
            chain = []
            for r in range(rank[nid]):
                dummy_no += 1
                did = f"__d{dummy_no}"
                rank[did] = r
                rows[r].append(did)
                chain.append(did)
            chain.append(nid)
            chains.append((RenderEdge(chain[0], nid, "riser"), chain))
            riser_of[id(chain)] = (e, nid)
            n_rising[nid] += 1
        n_sinking: dict[str, int] = defaultdict(int)
        sink_of: dict[int, tuple[RenderEdge, str]] = {}  # chain id -> (線, 機器)
        for e, nid in self.sinking:
            if rank[nid] == max_rank:
                continue
            chain = [nid]
            for r in range(rank[nid] + 1, max_rank + 1):
                dummy_no += 1
                did = f"__d{dummy_no}"
                rank[did] = r
                rows[r].append(did)
                chain.append(did)
            chains.append((RenderEdge(nid, chain[-1], "sink"), chain))
            sink_of[id(chain)] = (e, nid)
            n_sinking[nid] += 1

        # ---- 順序付け: 重心法スイープ ----
        adj_up: dict[str, list[str]] = defaultdict(list)
        adj_dn: dict[str, list[str]] = defaultdict(list)
        for _, chain in chains:
            seq = chain if rank[chain[0]] < rank[chain[-1]] else list(reversed(chain))
            for a, b in zip(seq, seq[1:]):
                adj_dn[a].append(b)
                adj_up[b].append(a)
        order: dict[int, list[str]] = {r: list(rows[r]) for r in rows}

        def sweep(direction_down: bool) -> None:
            rng = range(1, max_rank + 1) if direction_down else range(max_rank - 1, -1, -1)
            ref = adj_up if direction_down else adj_dn
            for r in rng:
                if r not in order:
                    continue
                pos = {nid: i for rr in order for i, nid in enumerate(order[rr])}
                order[r].sort(key=lambda nid: (
                    sum(pos.get(p, 0) for p in ref[nid]) / len(ref[nid]) if ref[nid]
                    else pos.get(nid, 0)))

        def crossings() -> int:
            # 隣り合う段の間で交差する辺の組の数
            total = 0
            for r in range(max_rank):
                if r not in order or r + 1 not in order:
                    continue
                pa = {nid: i for i, nid in enumerate(order[r])}
                pb = {nid: i for i, nid in enumerate(order[r + 1])}
                segs = [(pa[a], pb[b]) for a in order[r] for b in adj_dn[a] if b in pb]
                for i, (a1, b1) in enumerate(segs):
                    for a2, b2 in segs[i + 1:]:
                        if (a1 - a2) * (b1 - b2) < 0:
                            total += 1
            return total

        # スイープを繰り返し、交差が最も少なかった並びを採る
        # (最後の上向きスイープで、子を持たない機器が別の親の子の間に紛れ込むことがあるため)
        best = {r: list(v) for r, v in order.items()}
        best_c = crossings()
        for _ in range(4):
            for down in (True, False):
                sweep(down)
                c = crossings()
                if c < best_c:
                    best, best_c = {r: list(v) for r, v in order.items()}, c
        order = best

        # セキュリティゾーンのメンバは各段で隣り合わせ、ゾーンの左右の並びを段の間で揃える
        # (ゾーンの囲みが他のゾーンの機器を含まないように)
        zone_of = {nid: n.zone for nid, n in self.nodes.items() if n.zone}
        if zone_of:
            npos = {nid: i / max(len(order[r]), 1) for r in order for i, nid in enumerate(order[r])}
            zkey: dict[str, list[float]] = defaultdict(list)
            for nid, z in zone_of.items():
                if nid in npos:
                    zkey[z].append(npos[nid])
            zmean = {z: sum(v) / len(v) for z, v in zkey.items()}
            for r in order:
                order[r].sort(key=lambda nid: zmean[zone_of[nid]] if nid in zone_of
                              else npos.get(nid, 0.0))

        # 冗長グループのメンバは同一段で隣り合わせにする (ペアを横並びで読めるように)
        for r in order:
            row = order[r]
            seen: list[str] = []
            for nid in row:
                if nid in seen:
                    continue
                g = self.nodes[nid].group if nid in self.nodes else None
                seen.append(nid)
                if g:
                    seen.extend(m for m in row if m not in seen and m in self.nodes
                                and self.nodes[m].group == g)
            order[r] = seen

        def _top_chains(nid: str) -> list[tuple[list[str], str]]:
            """機器の上辺につながる線と、その端 ("src" | "dst")。"""
            res = []
            for _, chain in chains:
                if chain[0] == nid and rank[chain[1]] < rank[nid]:
                    res.append((chain, "src"))
                elif chain[-1] == nid and rank[chain[-2]] < rank[nid]:
                    res.append((chain, "dst"))
            return res

        # ---- 座標: スロット割当 (I1) + 親子の重心整列 ----
        widths: dict[str, float] = {}
        for r in rows:
            for nid in order[r]:
                if nid.startswith("__d"):
                    widths[nid] = DUMMY_W
                else:
                    node = self.nodes[nid]
                    w, _ = node_size(node)
                    n_out = sum(1 for e in self.edges if e.src == nid) + n_sinking[nid]
                    n_in = sum(1 for e in self.edges if e.dst == nid)
                    if nid in n_rising:  # 上辺につながる線をすべて数える (_top_chains と同じ)
                        n_in = max(n_in, len(_top_chains(nid)))
                    # 端点IF名ラベルが隣同士で重ならないよう、ポート間隔をラベル幅以上にする
                    lbls = [src_port_text(e) for e in self.edges if e.src == nid and e.src_label]
                    lbls += [dst_port_text(e) for e in self.edges
                             if e.dst == nid and dst_port_text(e)]
                    pitch = max([PORT_MIN] + [port_text_w(t) + 14 for t in lbls])
                    if n_sinking[nid]:  # 管は太いので、IF 名にかからないよう間隔に足す
                        pitch += max(line_half_w(e) for e, n in self.sinking if n == nid) * 2 - 4
                    slots = max(n_out, n_in, 1)
                    if any((e.src == nid and e.src_note) or (e.dst == nid and e.vlan_note)
                           for e in self.edges):
                        slots += 1  # 実IP・役割の行は長いので、ポート間隔をラベル幅いっぱいにとる
                    widths[nid] = max(w, pitch * slots, self.min_w.get(nid, 0.0))
        # 同ランク辺で直結される隣接ペアは、IF名ラベルが収まるよう間隔を広げる
        pair_gap: dict[frozenset, float] = {}
        for e in same_rank:
            labels = [t for t in (e.src_label, e.dst_label) if t]
            need = sum(text_w(t, 10.5) + 12 for t in labels) + 24
            if e.vlan_note and e.lag:  # 横の LAG は「Po1 ×2 Trunk …」を間に書く
                n = sum(1 for o in same_rank if o.lag == e.lag
                        and frozenset((o.src, o.dst)) == frozenset((e.src, e.dst)))
                need = max(need, text_w(f"{e.lag} ×{n} {e.vlan_note}", 11.5) + 24)
            elif e.vlan_note:  # VLAN は src 側の IF 名の下に書くので、その幅も間に収める
                need = max(need, text_w(e.vlan_note, 10.5) + 24)
            key = frozenset((e.src, e.dst))  # LAG メンバーなど同じペアの線は広い方に合わせる
            pair_gap[key] = max(pair_gap.get(key, X_GAP), need)

        def gap(a: Optional[str], b: str) -> float:
            if a is None:
                return 0.0
            return pair_gap.get(frozenset((a, b)), X_GAP)

        xs: dict[str, float] = {}
        for r in rows:
            row_w = sum(widths[n] for n in order[r]) + sum(
                gap(a, b) for a, b in zip(order[r], order[r][1:]))
            x = -row_w / 2
            prev_n: Optional[str] = None
            for nid in order[r]:
                x += gap(prev_n, nid)
                xs[nid] = x
                x += widths[nid]
                prev_n = nid

        def _cx(nid: str) -> float:
            return xs[nid] + widths[nid] / 2

        def _reposition(r: int, ref: dict[str, list[str]]) -> None:
            """隣接ランクの重心へ寄せる。順序と最小間隔は保つ (I1)。"""
            desired = [(sum(_cx(p) for p in ref[nid]) / len(ref[nid])
                        if ref[nid] else _cx(nid)) for nid in order[r]]
            pos: list[float] = []
            prev = -1e18
            prev_n: Optional[str] = None
            for nid, d in zip(order[r], desired):
                x = max(prev + (gap(prev_n, nid) if prev_n else X_GAP), d - widths[nid] / 2)
                pos.append(x)
                prev = x + widths[nid]
                prev_n = nid
            nxt = 1e18
            next_n: Optional[str] = None
            for k in range(len(order[r]) - 1, -1, -1):
                nid, d = order[r][k], desired[k]
                g = gap(nid, next_n) if next_n else X_GAP
                pos[k] = min(nxt - g - widths[nid],
                             max(pos[k], d - widths[nid] / 2))
                nxt = pos[k]
                next_n = nid
            for nid, x in zip(order[r], pos):
                xs[nid] = x

        for _ in range(3):
            for r in range(1, max_rank + 1):
                if r in order:
                    _reposition(r, adj_up)
            for r in range(max_rank - 1, -1, -1):
                if r in order:
                    _reposition(r, adj_dn)
        min_x = min(xs[n] for n in xs)
        for nid in xs:
            xs[nid] -= min_x
        total_w = max(xs[n] + widths[n] for n in xs)

        # ---- ポート割当 (I2: ポート間隔 >= PORT_MIN をノード幅で保証済み) ----
        out_edges: dict[str, list[tuple[float, RenderEdge, list[str]]]] = defaultdict(list)
        in_edges: dict[str, list[tuple[float, RenderEdge, list[str]]]] = defaultdict(list)
        for e, chain in chains:
            tgt_x = xs[chain[1]] + widths[chain[1]] / 2
            src_x = xs[chain[-2]] + widths[chain[-2]] / 2
            out_edges[chain[0]].append((tgt_x, e, chain))
            in_edges[chain[-1]].append((src_x, e, chain))

        def port_x(nid: str, index: int, count: int) -> float:
            return xs[nid] + widths[nid] * (index + 1) / (count + 1)

        port_of: dict[tuple[int, str], float] = {}  # (chain id, "src"|"dst") -> x
        for nid, items in out_edges.items():
            items.sort(key=lambda t: t[0])
            for i, (_, e, chain) in enumerate(items):
                port_of[(id(chain), "src")] = port_x(nid, i, len(items))
        for nid, items in in_edges.items():
            items.sort(key=lambda t: t[0])
            for i, (_, e, chain) in enumerate(items):
                port_of[(id(chain), "dst")] = port_x(nid, i, len(items))

        # 領域の外へ上がる線がある機器は、上辺の線を向きによらずまとめて並べる
        for nid in n_rising:
            tops = [(_cx(chain[1] if end == "src" else chain[-2]), k, chain, end)
                    for k, (chain, end) in enumerate(_top_chains(nid))]
            for i, (_, _, chain, end) in enumerate(sorted(tops, key=lambda t: t[:2])):
                port_of[(id(chain), end)] = port_x(nid, i, len(tops))
                if id(chain) in riser_of:
                    # 通り道と機器の端がわずかにずれるときは、そろえてまっすぐ上げる
                    want = port_of[(id(chain), end)] - DUMMY_W / 2
                    if all(abs(xs[d] - want) <= X_GAP / 2 - 3 for d in chain[:-1]):
                        for d in chain[:-1]:
                            xs[d] = want
                        port_of[(id(chain), "src")] = want + DUMMY_W / 2

        for chain_id in sink_of:  # 下りる線も、機器の端とのわずかなずれはそろえる
            chain = next(c for _, c in chains if id(c) == chain_id)
            want = port_of[(chain_id, "src")] - DUMMY_W / 2
            if all(abs(xs[d] - want) <= X_GAP / 2 - 3 for d in chain[1:]):
                for d in chain[1:]:
                    xs[d] = want
                port_of[(chain_id, "dst")] = want + DUMMY_W / 2

        # ---- 直交配線: チャネルごとの水平レーンを区間スケジューリングで予約 (I2/I3) ----
        channel_lanes: dict[int, list[list[tuple[float, float]]]] = defaultdict(list)

        def alloc_lane(ch: int, x1: float, x2: float, low: int = 0) -> int:
            lo, hi = min(x1, x2) - 8, max(x1, x2) + 8
            for li, intervals in enumerate(channel_lanes[ch]):
                if li >= low and all(hi < a or lo > b for a, b in intervals):
                    intervals.append((lo, hi))
                    return li
            channel_lanes[ch].append([(lo, hi)])
            return len(channel_lanes[ch]) - 1

        def chain_seq(chain: list[str]) -> list[str]:
            return chain if rank[chain[0]] < rank[chain[-1]] else list(reversed(chain))

        def seg_x(chain: list[str], seq: list[str], k: int) -> tuple[float, float]:
            """seq[k] → seq[k+1] セグメントの上端x・下端x。"""
            flipped = rank[chain[0]] > rank[chain[-1]]
            top_key, bot_key = ("dst", "src") if flipped else ("src", "dst")
            xa = (port_of[(id(chain), top_key)] if k == 0
                  else xs[seq[k]] + widths[seq[k]] / 2)
            xb = (port_of[(id(chain), bot_key)] if k == len(seq) - 2
                  else xs[seq[k + 1]] + widths[seq[k + 1]] / 2)
            return xa, xb

        seg_lane: dict[tuple[int, int], int] = {}  # (chain id, seg idx) -> lane
        for e, chain in chains:
            seq = chain_seq(chain)
            for k in range(len(seq) - 1):
                xa, xb = seg_x(chain, seq, k)
                if abs(xa - xb) > 1:
                    seg_lane[(id(chain), k)] = alloc_lane(rank[seq[k]], xa, xb)
        sr_lane: dict[int, int] = {}  # same-rank edge index -> lane
        for si, e in enumerate(same_rank):
            sr_lane[si] = alloc_lane(rank[e.src], _cx(e.src), _cx(e.dst))

        if riser_of:
            # 上から下りる縦線と、別の線の下へ下りる縦線が同じ x にあるときは、
            # 前者の横線を上の段にする (逆だと縦線どうしが重なる)
            segs: dict[int, dict[tuple[int, int], tuple[float, float]]] = defaultdict(dict)
            for _, chain in chains:
                seq = chain_seq(chain)
                for k in range(len(seq) - 1):
                    if (id(chain), k) in seg_lane:
                        segs[rank[seq[k]]][(id(chain), k)] = seg_x(chain, seq, k)
            for ch, items in segs.items():
                above = {b: {a for a, (xa, _) in items.items() if a != b and abs(xa - items[b][1]) < X_GAP / 2}
                         for b in items}
                channel_lanes[ch] = []
                for si, e in enumerate(same_rank):
                    if rank[e.src] == ch:
                        sr_lane[si] = alloc_lane(ch, _cx(e.src), _cx(e.dst))
                left = list(items)
                while left:
                    # 上に来るべき線が残っていないものから置く (循環するときは残りが最少のもの)
                    key = min(left, key=lambda b: len(above[b] & set(left)))
                    left.remove(key)
                    low = max((seg_lane[a] + 1 for a in above[key] if a not in left), default=0)
                    seg_lane[key] = alloc_lane(ch, *items[key], low)

        # ---- y座標: チャネル高さはレーン数に応じて確保 ----
        row_h = {r: max([max(node_size(self.nodes[n])[1], NODE_H)
                         for n in order[r] if not n.startswith("__d")] or [NODE_H])
                 for r in rows}
        # 中央ラベル付きの構内配線は、下側ノード直上の脚にラベルを置くため
        # その直上チャネルにラベル1行分の高さを足す (ポート名との重なり防止)
        labeled_ch: set[int] = set()
        top_extra: dict[int, float] = defaultdict(float)  # チャネル上端に足す高さ (複数行の端点ラベル)
        bottom_extra: dict[int, float] = defaultdict(float)  # チャネル下端に足す高さ (配線の VLAN)
        for e, chain in chains:
            if e.type == "lan-cable" and (e.label or e.lag):
                labeled_ch.add(max(rank[chain[0]], rank[chain[-1]]) - 1)
            text = src_port_text(e)
            if text and rank[chain[0]] < rank[chain[-1]]:
                top_extra[rank[chain[0]]] = max(top_extra[rank[chain[0]]],
                                                (text.count("\n")) * PORT_LINE_H)
            if e.vlan_note and rank[chain[0]] < rank[chain[-1]]:
                low_ch = rank[chain[-1]] - 1
                bottom_extra[low_ch] = max(bottom_extra[low_ch], PORT_LINE_H)
        row_y: dict[int, float] = {}
        y = 0.0
        for r in range(max_rank + 1):
            row_y[r] = y
            lanes = len(channel_lanes.get(r, []))
            extra = 26 if r in labeled_ch else 0
            extra += top_extra.get(r, 0) + bottom_extra.get(r, 0)
            y += row_h.get(r, NODE_H) + max(CHANNEL_BASE + extra,
                                            30 + lanes * LANE_H + 16 + extra)
        ys = {nid: row_y[rank[nid]] for nid in list(self.nodes) + [n for r in rows
              for n in order[r] if n.startswith("__d")]}
        self.w = total_w
        self.h = row_y[max_rank] + row_h.get(max_rank, NODE_H)

        def lane_y(ch: int, lane: int) -> float:
            return row_y[ch] + row_h.get(ch, NODE_H) + 22 + top_extra.get(ch, 0) + lane * LANE_H

        for nid, node in self.nodes.items():
            _, h = node_size(node)
            self.placed[nid] = Placed(node, xs[nid], ys[nid], widths[nid], max(h, NODE_H))

        # ---- 経路点列: 全セグメントがチャネル内 (I3) ----
        label_rects: list[tuple[float, float, float, float]] = []
        node_rects = [(p.x, p.y, p.w, p.h) for p in self.placed.values()]

        def _clear(rect: tuple[float, float, float, float]) -> bool:
            if self.risers and rect[0] < -SITE_PAD:  # 左は枠の余白まで
                return False
            return all(rect[0] + rect[2] < r[0] or rect[0] > r[0] + r[2]
                       or rect[1] + rect[3] < r[1] or rect[1] > r[1] + r[3]
                       for r in label_rects + node_rects)

        def place_label(routed: RoutedEdge) -> None:
            """エッジ中点付近にラベルを置き、ノード・他ラベルと重なるなら逃がす (I2)。"""
            if not routed.edge.label:
                return
            pts = routed.points
            m = len(pts) // 2
            mx = (pts[m - 1][0] + pts[m][0]) / 2
            my = (pts[m - 1][1] + pts[m][1]) / 2
            lines = routed.edge.label.split("\n")
            w = max(text_w(s, 12.5) for s in lines) + 12
            h = 18 * len(lines) + 4
            if len(pts) == 2 and abs(pts[0][1] - pts[1][1]) < 1:
                # 水平直結 (冗長ペア間) はポート名が線の下に付くため、ラベルは線の上に置く
                my = pts[0][1] - 4 - h / 2
            elif (routed.edge.type == "lan-cable" and len(pts) >= 2
                    and abs(pts[0][1] - pts[-1][1]) > 1):
                # 構内配線の速度・媒体ラベルは下側ノード直上の縦脚 (ポート名の上) に置く
                low = pts[0] if pts[0][1] > pts[-1][1] else pts[-1]
                mx, my = low[0], low[1] - 18 - h / 2
            placed = False
            # 上がる線をよけて横に置くときは、自分の線の曲がり角も隠さない
            side = w / 2 + 6 + (abs(pts[m - 1][0] - pts[m][0]) / 2 if self.risers else 0.0)
            for dx in (0.0, -side, side):
                for dy in (0, -18, 18, -34, 34, -52, 52, 70, -70, 88):
                    rect = (mx + dx - w / 2, my + dy - h / 2, w, h)
                    if _clear(rect):
                        mx += dx
                        my += dy
                        placed = True
                        break
                if placed:
                    break
            label_rects.append((mx - w / 2, my - h / 2, w, h))
            routed.label_box = (mx - w / 2, my - h / 2, w, h)

        pending: list[RoutedEdge] = []
        for e, chain in chains:
            seq = chain_seq(chain)
            pts: list[tuple[float, float]] = []
            for k in range(len(seq) - 1):
                a, b = seq[k], seq[k + 1]
                ch = rank[a]
                xa, xb = seg_x(chain, seq, k)
                ya = (self.placed[a].y + self.placed[a].h if a in self.placed
                      else ys[a] + row_h.get(rank[a], NODE_H) / 2)
                yb = (self.placed[b].y if b in self.placed
                      else ys[b] + row_h.get(rank[b], NODE_H) / 2)
                if k == 0:
                    pts.append((xa, ya))
                if abs(xa - xb) > 1:
                    ly = lane_y(ch, seg_lane[(id(chain), k)])
                    pts.append((xa, ly))
                    pts.append((xb, ly))
                pts.append((xb, yb))
            if rank[chain[0]] > rank[chain[-1]]:
                pts = list(reversed(pts))  # 点列は常に e.src 起点で持つ
            if id(chain) in riser_of:
                edge, nid = riser_of[id(chain)]
                path = [*reversed(pts[1:]), (pts[0][0], 0.0)]
                self.risers[(id(edge), nid)] = path
                hw = line_half_w(edge) + 2
                label_rects += [(min(ax, bx) - hw, min(ay, by) - hw, abs(ax - bx) + hw * 2, abs(ay - by) + hw * 2)
                                for (ax, ay), (bx, by) in zip(path, path[1:])]  # 配線の名前を重ねない
                continue
            if id(chain) in sink_of:
                edge, nid = sink_of[id(chain)]
                path = [*pts[:-1], (pts[-1][0], self.h)]
                self.sinks[(id(edge), nid)] = path
                hw = line_half_w(edge) + 2
                label_rects += [(min(ax, bx) - hw, min(ay, by) - hw, abs(ax - bx) + hw * 2, abs(ay - by) + hw * 2)
                                for (ax, ay), (bx, by) in zip(path, path[1:])]
                continue
            routed = RoutedEdge(e, pts)
            if e.src_label:
                text = src_port_text(e)
                routed.src_port_label = (pts[0][0], pts[0][1], text)
                label_rects.append((pts[0][0] + 2, pts[0][1] + 2, port_text_w(text) + 4,
                                    13 + text.count("\n") * PORT_LINE_H))
            # 配線の VLAN は下側の機器の IF 名の上に書く (dst が下側のときだけ)
            dtext = (dst_port_text(e) if rank[chain[0]] < rank[chain[-1]] else e.dst_label)
            if dtext:
                n = dtext.count("\n")
                routed.dst_port_label = (pts[-1][0], pts[-1][1], dtext)
                label_rects.append((pts[-1][0] + 2, pts[-1][1] - 15 - n * PORT_LINE_H,
                                    port_text_w(dtext) + 4, 13 + n * PORT_LINE_H))
            pending.append(routed)
        for routed in pending:  # ポート名を全て登録してから中央ラベルを置く
            place_label(routed)
            self.routed.append(routed)

        # ---- 同ランク辺: 直下チャネルの予約レーンをU字経由 (I3) ----
        pair_members: dict[frozenset, list[int]] = defaultdict(list)
        for si, e in enumerate(same_rank):
            pair_members[frozenset((e.src, e.dst))].append(si)
        for si, e in enumerate(same_rank):
            sp, dp = self.placed[e.src], self.placed[e.dst]
            row = order[rank[e.src]]
            i1, i2 = sorted((row.index(e.src), row.index(e.dst)))
            if i2 - i1 == 1:
                # 隣接する同ランクノード (冗長ペア等) は向かい合う辺を水平線で直結する
                left, right = (sp, dp) if sp.x < dp.x else (dp, sp)
                # 同じペア間の平行線 (LAGメンバー等) は上下にずらして並べる
                mem = pair_members[frozenset((e.src, e.dst))]
                k = mem.index(si)
                # L2 図の VLAN の色の線は幅があるので、IF 名が隣の線にかからないよう広げる
                band = max(max(len(same_rank[m].vlans) - 1, 0) * 3.2 for m in mem)
                cy = left.y + left.h / 2 + (k - (len(mem) - 1) / 2) * (20 + band)
                pts = [(left.x + left.w, cy), (right.x, cy)]
                if left is dp:
                    pts = list(reversed(pts))
                routed = RoutedEdge(e, pts)
                lab_l = e.src_label if left is sp else e.dst_label
                lab_r = e.dst_label if left is sp else e.src_label
                if lab_l:
                    lp = (left.x + left.w, cy - 2, lab_l)
                    if left is sp:
                        routed.src_port_label = lp
                    else:
                        routed.dst_port_label = (lp[0], lp[1] + 15, lab_l)
                if lab_r:
                    rp = (right.x - text_w(lab_r, 10.5) - 8, cy - 2, lab_r)
                    if right is dp:
                        routed.dst_port_label = (rp[0], rp[1] + 15, lab_r)
                    else:
                        routed.src_port_label = rp
                if e.vlan_note and not e.lag:
                    # 横に直結する配線の VLAN は src 側の IF 名の下に書く (LAG は LAG 名の横)
                    sx, sy, st = routed.src_port_label or (
                        (left.x + left.w, cy - 2, "") if left is sp
                        else (right.x - text_w(e.vlan_note, 10.5) - 8, cy - 2, ""))
                    if not st and right is sp:
                        sx = right.x - text_w(e.vlan_note, 10.5) - 8
                    elif right is sp:
                        sx = min(sx, right.x - text_w(e.vlan_note, 10.5) - 8)
                    routed.src_port_label = (sx, sy, f"{st}\n{e.vlan_note}" if st else e.vlan_note)
                place_label(routed)
                self.routed.append(routed)
                continue
            ly = lane_y(rank[e.src], sr_lane[si])
            pts = [(sp.cx, sp.y + sp.h), (sp.cx, ly),
                   (dp.cx, ly), (dp.cx, dp.y + dp.h)]
            routed = RoutedEdge(e, pts)
            place_label(routed)
            self.routed.append(routed)
        # 線のラベルを横へ逃がしたとき、拠点の枠からはみ出さないよう領域の幅を広げる
        self.w = max([self.w] + [r.label_box[0] + r.label_box[2] + 6
                                 for r in self.routed if r.label_box])


def _shift(sub: _Sub, dx: float, dy: float, out: SvgLayout) -> None:
    for nid, p in sub.placed.items():
        out.placed[nid] = Placed(p.node, p.x + dx, p.y + dy, p.w, p.h)
    for r in sub.routed:
        out.routed.append(RoutedEdge(
            r.edge, [(x + dx, y + dy) for x, y in r.points],
            label_box=(r.label_box[0] + dx, r.label_box[1] + dy,
                       r.label_box[2], r.label_box[3]) if r.label_box else None,
            src_port_label=(r.src_port_label[0] + dx, r.src_port_label[1] + dy,
                            r.src_port_label[2]) if r.src_port_label else None,
            dst_port_label=(r.dst_port_label[0] + dx, r.dst_port_label[1] + dy,
                            r.dst_port_label[2]) if r.dst_port_label else None))


def _clip_to_rect(cx: float, cy: float, tx: float, ty: float,
                  x: float, y: float, w: float, h: float) -> tuple[float, float]:
    """矩形中心(cx,cy)から(tx,ty)への線分と矩形境界の交点。"""
    dx, dy = tx - cx, ty - cy
    if dx == 0 and dy == 0:
        return cx, cy
    ts = []
    if dx:
        ts += [(x - cx) / dx, (x + w - cx) / dx]
    if dy:
        ts += [(y - cy) / dy, (y + h - cy) / dy]
    t = min(t for t in ts if t > 0)
    return cx + dx * t, cy + dy * t


def line_half_w(e: RenderEdge) -> float:
    """線の太さの半分 (トンネルの管は、カプセル化を重ねるほど太い)。"""
    if e.type == "tunnel" or e.tunnels:
        return 6.0 + 4.0 * max(len(e.encap) - 1, 0)
    return 2.0


def _bundle_tunnels(graph: RenderGraph) -> RenderGraph:
    """同じ機器から同じ網へ出る、同じ種類 (encap) のトンネルを1本の管にまとめる。

    種類は管の見た目で示すので、種類の違うトンネルはまとめずに並べる。
    どのトンネルが通るかは、線の上に並べる番号札で示す (対向側の線にも同じ番号が付く)。
    経路図の線 (強調・矢印付き) はまとめない。"""
    cloud_ids = {n.id for n in graph.nodes if n.kind == "cloud"}
    groups: dict[tuple, list[RenderEdge]] = defaultdict(list)
    for e in graph.edges:
        if (e.type == "tunnel" and not e.tunnels and not e.emphasis and not e.directed and e.label
                and (e.src in cloud_ids) != (e.dst in cloud_ids)):
            dev, cloud = (e.dst, e.src) if e.src in cloud_ids else (e.src, e.dst)
            groups[(dev, cloud, e.encap)].append(e)
    head: dict[int, RenderEdge] = {}
    for (dev, cloud, encap), es in groups.items():
        if len(es) < 2:
            continue
        merged = RenderEdge(dev, cloud, "tunnel", None, encap=encap, bundle=es)
        for e in es:
            head[id(e)] = merged
    if not head:
        return graph
    edges: list[RenderEdge] = []
    for e in graph.edges:
        m = head.get(id(e), e)
        if m is e or not any(x is m for x in edges):
            edges.append(m)
    return replace(graph, edges=edges)


def _arrange(graph: RenderGraph) -> tuple[RenderGraph, list[str]]:
    """網への線が交差しにくいように、拠点の左右の順と網の順を決める (order: declared では拠点は動かさない)。"""
    clouds = [n.id for n in graph.nodes if n.kind == "cloud"]
    if not clouds:
        return graph, []
    cno = {c: k for k, c in enumerate(clouds)}
    devices = [n for n in graph.nodes if n.kind != "cloud"]
    floor = [n for n in devices if not n.site]
    by_site: dict[str, list[RenderNode]] = defaultdict(list)
    for n in devices:
        if n.site:
            by_site[n.site].append(n)
    groups = [(sid, label) for sid, label in graph.groups if by_site.get(sid)]
    # 拠点枠の無いノード (拠点を畳んだ図の拠点) は、互いに直結していなければ1つずつ並べ替えられる
    floor_ids = {n.id for n in floor}
    linked = any(e.src in floor_ids and e.dst in floor_ids and e.type not in OVERLAY_TYPES
                 for e in graph.edges)
    units = [by_site[sid] for sid, _ in groups]
    floor_units = [floor] if floor and (linked or units) else [[n] for n in floor]
    units += floor_units
    unit_of = {n.id: k for k, u in enumerate(units) for n in u}
    to: dict[str, list[int]] = defaultdict(list)
    links: list[tuple[int, int]] = []
    for e in graph.edges:
        if e.src in cno and e.dst in unit_of:
            to[e.dst].append(cno[e.src])
        elif e.dst in cno and e.src in unit_of:
            to[e.src].append(cno[e.dst])
        elif e.src in unit_of and e.dst in unit_of and unit_of[e.src] != unit_of[e.dst]:
            links.append((unit_of[e.src], unit_of[e.dst]))
    lines = [[to[n.id] for n in u if to[n.id]] for u in units]
    if graph.order == "declared":
        # 拠点は1つの塊とみなし、網の順だけを決める
        _, corder = order_units([[dev for u in lines for dev in u]], len(clouds))
        return graph, [clouds[c] for c in corder]
    order, corder = order_units(lines, len(clouds), links)
    names = [clouds[c] for c in corder]
    n_site = len(groups)
    new_groups = [groups[u] for u in order if u < n_site]
    if len(floor_units) > 1:
        moved = iter([units[u][0] for u in order])
        nodes = [n if n.kind == "cloud" else next(moved) for n in graph.nodes]
        return replace(graph, nodes=nodes), names
    return replace(graph, groups=new_groups), names


def _port_slots(targets: list[str], cloud_ids: set[str]) -> tuple[list[float], float]:
    """機器の上辺に並べる線の位置 (線の間隔を1とする) と、箱の幅。targets は各線の行き先。"""
    edge = 0.8 if any(t in cloud_ids for t in targets) and len(targets) > 1 else 1.0
    at = [edge]
    for a, b in zip(targets, targets[1:]):
        at.append(at[-1] + (2.0 if a != b and (a in cloud_ids or b in cloud_ids) else 1.0))
    return at, at[-1] + edge


def _sky_width(edges: list[RenderEdge], node_site: dict[str, Optional[str]],
               cloud_ids: set[str]) -> dict[str, float]:
    """網・他拠点へ出る線が隣と重ならないために要る、機器の箱の幅。"""
    need: dict[str, float] = defaultdict(float)
    targets: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        for nid, other in ((e.src, e.dst), (e.dst, e.src)):
            if node_site.get(nid) is None or node_site.get(nid) != node_site.get(other):
                # 番号札が隣と並べられる間隔もとる
                need[nid] = max(need[nid], line_half_w(e) * 2 + 8,
                                BADGE_R * 2 + 7.0 if e.label or e.bundle else 0.0)
                targets[nid].append(other)
    return {nid: need[nid] * _port_slots(sorted(ts), cloud_ids)[1]
            for nid, ts in targets.items() if len(ts) >= 2}


def layout_view(graph: RenderGraph) -> SvgLayout:
    graph = _bundle_tunnels(graph)
    if graph.tiers:
        from .tiers import layout_tiers
        return layout_tiers(graph)
    graph, cloud_order = _arrange(graph)
    sky_w = _sky_width(graph.edges, {n.id: n.site for n in graph.nodes},
                       {n.id for n in graph.nodes if n.kind == "cloud"})
    out = SvgLayout(title=graph.title)
    clouds = sorted((n for n in graph.nodes if n.kind == "cloud"),
                    key=lambda n: cloud_order.index(n.id))
    cloud_ids = {n.id for n in clouds}
    site_members: dict[str, list[RenderNode]] = defaultdict(list)
    floor_nodes: list[RenderNode] = []
    for n in graph.nodes:
        if n.kind == "cloud":
            continue
        (site_members[n.site] if n.site else floor_nodes).append(n)

    def internal(members: list[RenderNode], site: bool = True) -> list[RenderEdge]:
        ids = {m.id for m in members}
        # 拠点枠の無いノード群 (拠点を畳んだ図の拠点ノード等) どうしのネイバー関係は、
        # 段組みに混ぜず空域の線として描く
        return [e for e in graph.edges if e.src in ids and e.dst in ids
                and (site or e.type not in OVERLAY_TYPES)]

    # ---- 領域 (拠点 or 非グループ集合) をサブレイアウト ----
    def rising(members: list[RenderNode], inner: list[RenderEdge]) -> list[tuple[RenderEdge, str]]:
        """領域の外へ出る線。行き先の網の左右の順に並べる (ネイバー関係などの重ね描きは除く)。"""
        ids = {m.id for m in members}
        own = {id(e) for e in inner}
        res = [(e, nid, other) for e in graph.edges if id(e) not in own and e.type not in OVERLAY_TYPES
               for nid, other in ((e.src, e.dst), (e.dst, e.src)) if nid in ids]
        res.sort(key=lambda t: cloud_order.index(t[2]) if t[2] in cloud_ids else len(cloud_order))
        return [(e, nid) for e, nid, _ in res]

    def layout_unit(members: list[RenderNode], site: bool) -> _Sub:
        inner = internal(members, site)
        return _Sub(members, inner, sky_w, rising(members, inner))

    units: list[tuple[Optional[str], Optional[str], _Sub]] = []  # (site_id, label, sub)
    for sid, label in graph.groups:
        members = site_members.get(sid, [])
        if members:
            units.append((sid, label, layout_unit(members, True)))
    if floor_nodes:
        units.append((None, None, layout_unit(floor_nodes, False)))

    inside = {id(r.edge) for _, _, s in units for r in s.routed}
    cross = [e for e in graph.edges if id(e) not in inside]

    # ---- リング検出: 拠点サブ + 非グループの各ノードを個別ユニットとした
    #      メタグラフが単一閉路なら円環配置 (collapsed でも機器レベルでも効く) ----
    ring_units: list[tuple[Optional[str], Optional[str], _Sub]] = [
        (sid, label, sub) for sid, label, sub in units if sid is not None]
    ring_units += [(None, None, _Sub([n], [])) for n in floor_nodes]
    unit_of: dict[str, int] = {}
    for i, (_, _, sub) in enumerate(ring_units):
        for nid in sub.placed:
            unit_of[nid] = i
    meta: dict[int, set[int]] = defaultdict(set)
    meta_edges = 0
    ring_cross: list[RenderEdge] = []
    for e in graph.edges:
        if e.type in OVERLAY_TYPES:
            continue
        ui, uj = unit_of.get(e.src), unit_of.get(e.dst)
        if ui is not None and uj is not None and ui != uj:
            meta[ui].add(uj)
            meta[uj].add(ui)
            meta_edges += 1
            ring_cross.append(e)
    is_ring = (not clouds and len(ring_units) >= 4 and meta_edges == len(ring_units)
               and all(len(meta[i]) == 2 for i in range(len(ring_units))))

    if is_ring:
        return _compose_ring(graph, out, ring_units, ring_cross)
    return _compose_generic(graph, out, units, cross, clouds, cloud_ids)


def _unit_box(sid: Optional[str], sub: _Sub) -> tuple[float, float]:
    if sid is None:
        return sub.w, sub.h
    return sub.w + SITE_PAD * 2, sub.h + SITE_PAD * 2 + SITE_TITLE_H


def _compose_generic(graph: RenderGraph, out: SvgLayout, units, cross,
                     clouds: list[RenderNode], cloud_ids: set[str], left: float = 40.0) -> SvgLayout:
    top = 46.0  # タイトル帯
    # 空域の必要高さは後で決まるため、まず仮に領域行を組んでX座標を確定する
    x = left
    unit_pos: list[tuple[float, str | None, str | None, _Sub, float, float]] = []
    row_h = 0.0
    for sid, label, sub in units:
        bw, bh = _unit_box(sid, sub)
        unit_pos.append((x, sid, label, sub, bw, bh))
        x += bw + SITE_GAP
        row_h = max(row_h, bh)
    row_w = x - SITE_GAP + 40

    # ---- 空域: 雲の並び / レーン / ラベル帯 ----
    risers: dict[tuple[int, str], list[tuple[float, float]]] = {}  # 下の段の機器から上がる線の経路
    gp: dict[str, tuple[float, float, float, float]] = {}  # 仮のグローバル座標 (領域行 y=0)
    for ux, sid, _, sub, bw, bh in unit_pos:
        ox = ux + (SITE_PAD if sid else 0)
        oy = SITE_TITLE_H + SITE_PAD if sid else 0
        for nid, p in sub.placed.items():
            gp[nid] = (p.x + ox, p.y + oy, p.w, p.h)
        for key, pts in sub.risers.items():
            risers[key] = [(px + ox, py + oy) for px, py in pts]

    cloud_pref: dict[str, list[float]] = defaultdict(list)
    for e in cross:
        for c, other in ((e.src, e.dst), (e.dst, e.src)):
            if c in cloud_ids and other in gp:
                cloud_pref[c].append(gp[other][0] + gp[other][2] / 2)
    cloud_cx = {c.id: sum(v) / len(v) if (v := cloud_pref[c.id]) else row_w / 2 for c in clouds}
    cloud_rank = {c.id: k for k, c in enumerate(clouds)}
    cloud_y = top

    # ---- 空域配線: 雲↔機器 と 拠点をまたぐ機器↔機器 (トンネル等) の両方 ----
    #      各端点の接続x座標を先に集め、対向のx順でポートを割り振る
    def _want_x(nid: str) -> float:
        if nid in gp:
            return gp[nid][0] + gp[nid][2] / 2
        return cloud_cx.get(nid, 0.0)

    def _device_end(i: int) -> str:
        return "dst" if cross[i].src in cloud_ids else "src"

    def _port_key(nid: str, item: tuple[float, int, str]) -> tuple[int, float, float]:
        """機器の上辺に並べる線の順。網への線は網の左右の順、ほかの拠点への線はその外側に置く。"""
        want, i, end = item
        e = cross[i]
        cloud = e.dst if end == "src" else e.src
        if cloud not in cloud_ids:
            return (-1 if want < _want_x(nid) else 1), want, 0.0
        return 0, float(cloud_rank[cloud]), want

    attach: dict[str, list[tuple[float, int, str]]] = defaultdict(list)
    routable: list[int] = []
    for i, e in enumerate(cross):
        if not ((e.src in gp or e.src in cloud_ids) and (e.dst in gp or e.dst in cloud_ids)):
            continue
        routable.append(i)

    # ---- ネイバー関係の束: 1台が同じプロトコルで3台以上と張るピアリング (ハブ&スポーク等) は、
    #      ハブから出る1本の幹と各ピアへの枝で描く。1本ずつ引くと線と番号札が対向数ぶん増えて読めない
    bus_of: dict[int, tuple[str, int]] = {}  # edge index -> (ハブ node_id, 代表 edge index)
    by_end: dict[tuple[str, Optional[str]], list[int]] = defaultdict(list)
    for i in routable:
        e = cross[i]
        if e.type == "peering":
            by_end[(e.src, e.label)].append(i)
            by_end[(e.dst, e.label)].append(i)
    for (hub, _), idxs in sorted(by_end.items(), key=lambda kv: (-len(kv[1]), kv[0][0])):
        free = [i for i in idxs if i not in bus_of]
        if len(free) >= 3:
            for i in free:
                bus_of[i] = (hub, free[0])

    end_x: dict[tuple[int, str], float] = {}

    def _hub_end(i: int) -> str:
        return "src" if cross[i].src == bus_of[i][0] else "dst"

    for i in routable:
        e = cross[i]
        for end, other in (("src", e.dst), ("dst", e.src)):
            if i in bus_of and end == _hub_end(i) and bus_of[i][1] != i:
                continue  # 幹はハブから1本だけ出す (代表のポートを共有する)
            if (id(e), getattr(e, end)) in risers:
                end_x[(i, end)] = risers[(id(e), getattr(e, end))][-1][0]
                continue
            attach[getattr(e, end)].append((_want_x(other), i, end))
    for nid, items in attach.items():
        if nid in cloud_ids:
            continue  # 網の側は、機器から上がる線の真上につなぐ (下で決める)
        items.sort(key=lambda t: (_port_key(nid, t), t))
        x0, _, w0, _ = gp[nid]
        # 行き先の網が変わる所は広くあける (網どうしの間に線が来て、まっすぐ下ろせなくなるのを防ぐ)
        at, total = _port_slots([cross[i].dst if end == "src" else cross[i].src
                                 for _, i, end in items], cloud_ids)
        for t, (_, i, end) in zip(at, items):
            end_x[(i, end)] = x0 + w0 * t / total
    for i, (hub, rep) in bus_of.items():
        if (rep, _hub_end(rep)) in end_x:
            end_x[(i, _hub_end(i))] = end_x[(rep, _hub_end(rep))]

    # ---- 機器の端点から空域までの脚 (領域行の上端を y=0 とした座標) ----
    unit_of = {nid: (ux, bw) for ux, sid, _, sub, bw, _ in unit_pos if sid for nid in sub.placed}

    def _leg(i: int, end: str) -> list[tuple[float, float]]:
        """機器から空域の下端まで。下の段の機器からは、領域の中に確保した通り道を上がる (I3)。

        重ね描きの線 (ネイバー関係など) は通り道を確保しないので、余白を通って上がる。"""
        nid, x = getattr(cross[i], end), end_x[(i, end)]
        if (id(cross[i]), nid) in risers:
            return risers[(id(cross[i]), nid)]
        px, py, pw, ph = gp[nid]
        if nid not in unit_of:
            if py <= 4:
                return [(x, py)]
            # 拠点枠の無い深い段のノード (拠点を畳んだ図の、別の拠点の先にある拠点など)。
            # 真上に抜けると上段のノードと、そこから下りる線を貫くため、
            # 横から出て上段のノードの外側を回って空域へ上がる
            above = [q for q in gp.values() if q[1] + q[3] <= py
                     and q[0] < px + pw + 40 and q[0] + q[2] > px - 40]
            right = max([q[0] + q[2] for q in above] + [px + pw]) + 18
            left = min([q[0] for q in above] + [px]) - 18
            if right - x <= x - left:
                return [(px + pw, py + ph / 2), (right, py + ph / 2)]
            return [(px, py + ph / 2), (left, py + ph / 2)]
        if py <= SITE_TITLE_H + SITE_PAD + 4:
            return [(x, py)]  # 最上段: 真上に抜けて良い
        bx, bw = unit_of[nid]
        corr_x = bx + 10 if x - bx < bx + bw - x else bx + bw - 10
        jog_y = py - 14  # ノード直上のチャネル帯
        return [(x, py), (x, jog_y), (corr_x, jog_y)]

    # ---- 網: 横一列に並べ、接続先の上まで広げる ----
    specs = {c.id: CloudSpec(c.id, node_size(c)[0]) for c in clouds}
    for i in routable:
        e = cross[i]
        if (e.src in cloud_ids) == (e.dst in cloud_ids):
            continue
        end = _device_end(i)
        x = _leg(i, end)[-1][0]
        specs[e.src if end == "dst" else e.dst].lines.append((i, x, line_half_w(e)))
    in_area = {nid for ids in graph.domain_members.values() for nid in ids}
    # 範囲 (BGP AS 等) で囲む網があるときは、囲みが隣の網にかからない間隔をとる
    row = plan_row(list(specs.values()), 44.0 if in_area & cloud_ids and len(clouds) > 1 else CLOUD_GAP)
    first = min((x for x, _ in row.x.values()), default=ROW_MIN_X)
    if first < ROW_MIN_X - 0.5:  # 左端の網が図からはみ出すときは、全体を右へずらしてやり直す
        return _compose_generic(graph, out, units, cross, clouds, cloud_ids, left + ROW_MIN_X - first)
    cloud_box = {cid: (x, cloud_y, w, CLOUD_H) for cid, (x, w) in row.x.items()}
    for i in routable:
        for end in ("src", "dst"):
            nid = getattr(cross[i], end)
            if nid in cloud_ids:
                end_x[(i, end)] = row.port.get(i, cloud_box[nid][0] + cloud_box[nid][2] / 2)

    # ラベル帯を縦に貫く線の x 座標 (深い段の機器は横から回り込むので、端点の x とは違う)
    rise_x = {(i, end): _leg(i, end)[-1][0]
              for i in routable for end in ("src", "dst")
              if (i, end) in end_x and getattr(cross[i], end) not in cloud_ids}
    band_xs = [(i, rise_x[(i, end)]) for i in routable for end in ("src", "dst")
               if (i, end) in end_x and getattr(cross[i], end) not in cloud_ids]

    lanes: list[list[tuple[float, float]]] = []
    lane_of: dict[int, int] = {}
    badge_rows: list[list[tuple[float, float]]] = []
    badge_row_of: dict[int, int] = {}
    label_rows: list[list[tuple[float, float]]] = []
    upper_rows: list[list[tuple[float, float]]] = []  # 網とレーンの間に書く名前の行
    upper_labels: set[int] = set()
    label_row_of: dict[int, int] = {}
    label_anchor: dict[int, float] = {}
    label_plan: list[tuple[int, RenderEdge, float, Optional[float], float]] = []
    sky: list[tuple[int, RenderEdge]] = []
    for i in routable:
        e = cross[i]
        if (i, "src") not in end_x or (i, "dst") not in end_x:
            continue
        xa, xb = end_x[(i, "src")], end_x[(i, "dst")]
        to_cloud = (e.src in cloud_ids) != (e.dst in cloud_ids)
        lo, hi = min(xa, xb) - 6, max(xa, xb) + 6
        if i in bus_of:
            rep = bus_of[i][1]
            if rep != i and rep in lane_of:
                lane_of[i] = lane_of[rep]  # 束の枝は幹と同じ横線を共有する
                sky.append((i, e))
                continue
            members = [j for j, (_, r) in bus_of.items() if r == rep]
            xs = [end_x[(j, end)] for j in members for end in ("src", "dst") if (j, end) in end_x]
            lo, hi = min(xs) - 6, max(xs) + 6
        # 網への線の横区間は網のすぐ下で済ませてある (-1 = どのレーンよりも上から下りる)
        lane_of[i] = -1
        for li, intervals in enumerate([] if to_cloud else lanes):
            if all(hi < a or lo > b for a, b in intervals):
                intervals.append((lo, hi))
                lane_of[i] = li
                break
        else:
            if not to_cloud:
                lanes.append([(lo, hi)])
                lane_of[i] = len(lanes) - 1
        sky.append((i, e))
        if e.bundle:
            label_plan.append((i, e, rise_x[(i, _device_end(i))], None, 0.0))
        elif e.label and (i not in bus_of or bus_of[i][1] == i):  # 束の名前は幹に1つだけ
            # ラベルは機器側端点の縦線上に置く。機器同士のエッジなら中間点
            if to_cloud:
                anchor = rise_x[(i, _device_end(i))]
            else:
                anchor = (rise_x[(i, "src")] + rise_x[(i, "dst")]) / 2
            w = max(text_w(s, 12.5) for s in e.label.split("\n")) + 12
            # 網へのネイバー関係・静的経路の名前は、網とレーンの間に書く。
            # そこを通るのは網への線だけなので、機器どうしの線は避けなくてよい
            upper = to_cloud and e.type in NEIGHBOR_TYPES
            others = [bx for j, bx in band_xs if j != i
                      and not (upper and cross[j].src not in cloud_ids
                               and cross[j].dst not in cloud_ids)]
            # 線の上に中央寄せ → 線の左に寄せる → 右に寄せる、の順で他の縦線を跨がない位置を探す。
            # 横に寄せるときは、反対側の近くに別の線があると取り違えるので余白も空ける
            off = w / 2 + line_half_w(e) + 2
            cands = [(anchor, 0.0), (anchor - off, 24.0), (anchor + off, 24.0)]
            if e.type in NEIGHBOR_TYPES:  # 番号札に逃がせないので、少しずらす → 余白が狭くても線の横、の順で探す
                cands += [(anchor + sign * k, -2.0) for k in range(4, int(w / 2) - 6, 4)
                          for sign in (1, -1)]
                cands += [(anchor + off, -5.0), (anchor - off, -5.0)]
            center = next((c for c, margin in cands
                           if not any(c - w / 2 - 6 - margin < bx < c + w / 2 + 6 + margin
                                      for bx in others)), None)
            if center is None and e.type in NEIGHBOR_TYPES:
                # ネイバー関係・静的経路の名前は番号札にしない。機器どうしの線は横線の上、
                # 網への線は縦線の上に置く
                center = anchor
            if center is None and e.emphasis is not None:
                # 経路図の線 (経路・障害・薄く描く線) は番号札にしない。
                # 経路のラベルはホップ番号 (①②…) を持つので、番号札と紛れる
                center = anchor
            # 番号札は必ず縦線の上に置く。機器同士の線は中間点に縦線が無いので src 側の縦線に付ける
            badge_x = anchor if to_cloud else rise_x[(i, "src")]
            label_plan.append((i, e, badge_x, center, w))

    # 1つの図の中で「線の横に文字」と「番号札 + 対応表」を混ぜると読みにくいので、
    # 番号札が要る回線が1本でもあれば、その図の (経路図の線以外の) 回線ラベルは全部番号札にする。
    # ネイバー関係・静的経路は回線ではないので巻き込まない (NEIGHBOR_TYPES)
    use_badges = any(c is None for _, _, _, c, _ in label_plan)
    for i, e, anchor, center, w in label_plan:
        if use_badges and e.emphasis is None and e.type not in NEIGHBOR_TYPES:
            label_anchor[i] = anchor
            blo, bhi = anchor - BADGE_R - 3, anchor + BADGE_R + 3
            depth = len(e.bundle) if 0 < len(e.bundle) <= BADGE_STACK_MAX else 1
            ri = next(r for r in range(len(badge_rows) + 1)
                      if all(bhi < a or blo > b for row_ in badge_rows[r:r + depth] for a, b in row_))
            while len(badge_rows) < ri + depth:
                badge_rows.append([])
            for row_ in badge_rows[ri:ri + depth]:
                row_.append((blo, bhi))
            badge_row_of[i] = ri
            continue
        label_anchor[i] = center
        if e.type in OVERLAY_TYPES and e.src not in cloud_ids and e.dst not in cloud_ids:
            continue  # ピアリングの名前は帯ではなく2台を結ぶ横線の上に置く (下で配置)
        llo, lhi = center - w / 2 - 6, center + w / 2 + 6
        # ラベル同士の重なりは禁止 (他の縦線を跨がない位置は上で選んである)
        upper = e.type in NEIGHBOR_TYPES
        if upper:
            upper_labels.add(i)
        rows = upper_rows if upper else label_rows
        for ri, intervals in enumerate(rows):
            if all(lhi < a or llo > b for a, b in intervals):
                intervals.append((llo, lhi))
                label_row_of[i] = ri
                break
        else:
            rows.append([(llo, lhi)])
            label_row_of[i] = len(rows) - 1

    sky_top = cloud_y + (CLOUD_H + 18 if clouds else 0)
    # カプセル化を重ねたトンネル (入れ子の管) は太いので、レーンの間を管1層ぶん広げる
    sky_lane_h = SKY_LANE_H + (8.0 if any(len(cross[i].encap) >= 2 for i in routable) else 0.0)
    side_y = sky_top  # 網の端から横へ出る線の段
    sky_top += row.lanes * sky_lane_h
    upper_top = sky_top - 8
    sky_top += len(upper_rows) * LABEL_ROW_H - (0 if lanes else 8)
    label_top = sky_top + len(lanes) * sky_lane_h + 10
    badge_top = label_top + len(label_rows) * LABEL_ROW_H + (6 if badge_rows else 0)
    # 空域 (雲・拠点間配線・回線ラベル帯) を使う場合はそのぶん拠点行を下げる
    if clouds or lanes or label_rows:
        units_y = badge_top + len(badge_rows) * BADGE_ROW_H + 24
        if badge_rows and any("ipsec" in cross[i].encap
                              and getattr(cross[i], _device_end(i)) not in unit_of for i in badge_row_of):
            units_y += 24  # 拠点枠が無いと番号札と箱の間が狭いので、鍵の印を置く分をあける
    else:
        units_y = top + 10

    # ---- 確定座標で出力を組み立て ----
    for c in clouds:
        out.placed[c.id] = Placed(c, *cloud_box[c.id])
    for ux, sid, label, sub, bw, bh in unit_pos:
        if sid is not None:
            out.site_boxes.append(SiteBox(sid, label or sid, ux, units_y, bw, bh))
            _shift(sub, ux + SITE_PAD, units_y + SITE_TITLE_H + SITE_PAD, out)
        else:
            _shift(sub, ux, units_y, out)
    peer_labels: list[tuple[float, float, float]] = []
    for i, e in sky:
        def _end_leg(end: str, half: float) -> list[tuple[float, float]]:
            nid, x = getattr(e, end), end_x[(i, end)]
            if nid in cloud_ids:
                cx0, cy0, cw, ch = cloud_box[nid]
                t = min((abs(x - cx0 - cw / 2) + half) / (cw / 2), 1.0)
                return [(x, cy0 + ch / 2 + ch / 2 * (1 - t * t) ** 0.5)]  # 楕円の縁 (管の角が出ない高さ)
            return [(lx, ly + units_y) for lx, ly in _leg(i, end)]

        xa, xb = end_x[(i, "src")], end_x[(i, "dst")]
        lane_y = sky_top + lane_of[i] * sky_lane_h
        src_leg = _end_leg("src", line_half_w(e))
        dst_leg = _end_leg("dst", line_half_w(e))
        xa_eff = src_leg[-1][0]
        xb_eff = dst_leg[-1][0]
        if i in row.lane:
            y = side_y + row.lane[i] * sky_lane_h
            pts = src_leg + [(xa_eff, y), (xb_eff, y)] + list(reversed(dst_leg))
        elif lane_of[i] < 0:
            pts = src_leg + list(reversed(dst_leg))
        else:
            pts = src_leg + [(xa_eff, lane_y), (xb_eff, lane_y)] + list(reversed(dst_leg))
        r = RoutedEdge(e, pts)
        # 空域を通る線でも、機器側の端に IF 名を添える (論理図の WAN 側 IF)
        if e.src_label and e.src not in cloud_ids:
            r.src_port_label = (pts[0][0], pts[0][1] - 18, e.src_label)
        if e.dst_label and e.dst not in cloud_ids:
            r.dst_port_label = (pts[-1][0], pts[-1][1], e.dst_label)
        if e.type in OVERLAY_TYPES and e.label and i not in badge_row_of and i not in label_row_of:
            # ネイバー関係の名前 (BGP 等) は、2台を結ぶ横線の上に白抜きで置く
            w = text_w(e.label, 12.5) + 12
            lo, hi = min(xa_eff, xb_eff), max(xa_eff, xb_eff)
            cx = (lo + hi) / 2
            if i in bus_of:
                if bus_of[i][1] != i:
                    out.routed.append(r)
                    continue  # 束の枝には名前を付けない
                members = [j for j, (_, rr) in bus_of.items() if rr == i]
                hx = end_x[(i, _hub_end(i))]
                far = [end_x[(j, "dst" if _hub_end(j) == "src" else "src")] for j in members]
                lo, hi = min(far + [hx]), max(far + [hx])
                cx = hx + (w / 2 + 10 if sum(far) / len(far) >= hx else -(w / 2 + 10))
            def _label_hit(x: float) -> bool:
                return any(abs(lane_y - py) < 18 and abs(x - px) < (w + pw) / 2 + 6
                           for px, py, pw in peer_labels)

            # この横線を縦に横切る他の線 (機器側の脚はレーンより下、網側の脚はレーンより上)
            crossing = [end_x[(j, end)] for j, _ in sky if j != i and j in lane_of
                        for end in ("src", "dst") if (j, end) in end_x
                        and ((getattr(cross[j], end) in cloud_ids)
                             == (lane_of[j] > lane_of[i]))]
            # 名前の白地で他の線を隠さないよう、中央から外へ縦線の無い位置を探す
            span = [cx] + [lo + w / 2 + 4 + k * 4 for k in range(int(max(0.0, hi - lo - w - 8) // 4) + 1)]
            free = [x for x in sorted(span, key=lambda x: abs(x - cx))
                    if not _label_hit(x)
                    and not any(abs(x - bx) < w / 2 + 4 for bx in crossing)]
            if free and e.emphasis is None:  # 経路図の線は従来どおり
                cx = free[0]
            for _ in range(8):
                if not _label_hit(cx):
                    break
                cx += w + 8
                if cx > hi - w / 2:
                    cx = lo + w / 2 + 4
            peer_labels.append((cx, lane_y, w))
            r.label_box = (cx - w / 2, lane_y - 9, w, 18)
        if i in label_row_of and e.label:
            w = max(text_w(s, 12.5) for s in e.label.split("\n")) + 12
            h = 18 * len(e.label.split("\n")) + 6
            r.label_box = (label_anchor[i] - w / 2,
                           (upper_top if i in upper_labels else label_top)
                           + label_row_of[i] * LABEL_ROW_H, w, h)
        if i in badge_row_of:
            # 段は拠点に近い方から埋める (番号札が横にそろい、対向を探しやすい)
            r.badge = (label_anchor[i], badge_top + (len(badge_rows) - badge_row_of[i] - 0.5) * BADGE_ROW_H, 0)
        out.routed.append(r)

    out.width = max([row_w] + [x + w + 40 for x, _, w, _ in cloud_box.values()]
                    + [r.label_box[0] + r.label_box[2] + 8 for r in out.routed if r.label_box])
    out.height = units_y + row_h + 40
    if any(r.badge for r in out.routed):
        _number_badges(out, cloud_ids)
        # 対応表は拠点行の下に置く
        out.notes_xy = (40.0, units_y + row_h + 28)
        out.height = out.notes_xy[1] + NOTE_LINE_H * len(out.notes) + 24
    out.title = graph.title
    return out


def _number_badges(out: SvgLayout, cloud_ids: set[str]) -> None:
    """番号札に番号を振り、対応表 (out.notes) を作る。

    1本のトンネルの両端と、同じ網への同じ内容の回線には同じ番号を付ける。番号は左から順。"""
    items = [(r.badge[0], r.badge[1], r, m) for r in out.routed if r.badge
             for m in (r.edge.bundle or [r.edge])]
    # 同じ名前のトンネルは、両端の機器がつながっているものどうしを1つとみなす (別の組なら別の番号)
    root: dict[tuple, tuple] = {}

    def find(k: tuple) -> tuple:
        while root.setdefault(k, k) != k:
            k = root[k]
        return k

    def same(e: RenderEdge) -> tuple:
        cloud = e.src if e.src in cloud_ids else e.dst if e.dst in cloud_ids else None
        return (cloud, e.type, e.label, e.encap, tuple(e.tunnels), e.domain, e.emphasis, e.backup)

    for _, _, _, m in items:
        for a, b in m.tunnel_ends:
            root[find((same(m), a))] = find((same(m), b))

    def key(m: RenderEdge) -> tuple:
        if m.tunnel_ends:
            return find((same(m), m.tunnel_ends[0][0]))
        if m.type == "wan-circuit" and (m.src in cloud_ids) != (m.dst in cloud_ids):
            return same(m)
        return (id(m),)

    # まとめた管の札が多いときは「1–8」のように範囲で書くため、その番号を先に続けて振る
    items.sort(key=lambda t: (not len(t[2].edge.bundle) > BADGE_STACK_MAX, t[0], t[1]))
    number: dict[tuple, int] = {}
    for _, _, r, m in items:
        k = key(m)
        if k not in number:
            number[k] = len(number) + 1
            out.notes.append((number[k], RoutedEdge(m, [])))
    ends: dict[tuple, list[tuple[str, str]]] = defaultdict(list)
    count: dict[tuple, int] = defaultdict(int)
    for _, _, _, m in items:
        k = key(m)
        count[k] += 1
        ends[k] += [p for p in m.tunnel_ends if p not in ends[k]]
    for n, r in out.notes:
        k = key(r.edge)
        r.note_ends = ends[k]
        r.note_shared = count[k] > 1
    for r in out.routed:
        if r.badge:
            nums = sorted({number[key(m)] for m in (r.edge.bundle or [r.edge])})
            r.badge = (r.badge[0], r.badge[1], nums[0])
            r.badge_numbers = nums


def _compose_ring(graph: RenderGraph, out: SvgLayout, units, cross) -> SvgLayout:
    n = len(units)
    sizes = [_unit_box(sid, sub) for sid, _, sub in units]
    circumference = sum(w + h for w, h in sizes) * 1.15 + n * 90
    radius = max(circumference / (2 * pi), 240.0)
    cx = radius + max(w for w, _ in sizes) / 2 + 60
    cy = radius + max(h for _, h in sizes) / 2 + 80
    centers: list[tuple[float, float]] = []
    for i, ((sid, label, sub), (bw, bh)) in enumerate(zip(units, sizes)):
        ang = 2 * pi * i / n - pi / 2
        ux, uy = cx + radius * cos(ang) - bw / 2, cy + radius * sin(ang) - bh / 2
        centers.append((ux + bw / 2, uy + bh / 2))
        if sid is not None:
            out.site_boxes.append(SiteBox(sid, label or sid, ux, uy, bw, bh))
            _shift(sub, ux + SITE_PAD, uy + SITE_TITLE_H + SITE_PAD, out)
        else:
            _shift(sub, ux, uy, out)
    unit_of: dict[str, int] = {}
    for i, (_, _, sub) in enumerate(units):
        for nid in sub.placed:
            unit_of[nid] = i
    boxes = [(c[0] - s[0] / 2, c[1] - s[1] / 2, s[0], s[1])
             for c, s in zip(centers, sizes)]
    for k, e in enumerate(cross):
        i, j = unit_of.get(e.src), unit_of.get(e.dst)
        if i is None or j is None:
            continue
        (x1, y1), (x2, y2) = centers[i], centers[j]
        p1 = _clip_to_rect(x1, y1, x2, y2, *boxes[i])
        p2 = _clip_to_rect(x2, y2, x1, y1, *boxes[j])
        r = RoutedEdge(e, [p1, p2])
        if e.label:
            mx, my = (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2
            norm = max(1, ((mx - cx) ** 2 + (my - cy) ** 2) ** .5)
            ox, oy = (mx - cx) / norm, (my - cy) / norm
            w = max(text_w(s, 12.5) for s in e.label.split("\n")) + 12
            h = 18 * len(e.label.split("\n")) + 6
            blockers = ([(p.x, p.y, p.w, p.h) for p in out.placed.values()]
                        + [(b.x, b.y, b.w, b.h) for b in out.site_boxes]
                        + [rr.label_box for rr in out.routed if rr.label_box])
            for dist in (46, 66, 86, 108, 130, 154):
                rect = (mx + ox * dist - w / 2, my + oy * dist - h / 2, w, h)
                if all(rect[0] + w < bx or rect[0] > bx + bw
                       or rect[1] + h < by or rect[1] > by + bh
                       for bx, by, bw, bh in blockers):
                    break
            r.label_box = rect
        out.routed.append(r)
    out.width = cx + radius + max(w for w, _ in sizes) / 2 + 60
    out.height = cy + radius + max(h for _, h in sizes) / 2 + 60
    return out
