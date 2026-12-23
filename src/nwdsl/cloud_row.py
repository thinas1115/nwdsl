"""網 (雲) を横一列に並べ、回線を短くまっすぐ下ろすための配置計算。

- order_units: 網への線が交差しにくい、拠点と網の左右の順を決める。
- plan_row: 各網の楕円を接続先の上まで広げる。真下に来た機器へは線をまっすぐ下ろし、
  広げきれない機器へは網の端から横線を1本通して下ろす。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from itertools import permutations
from typing import Hashable, Sequence

CLOUD_GAP = 16.0      # 隣の網との間隔
CLOUD_EDGE = 22.0     # 端の線から楕円の端までの余白
ROW_MIN_X = 16.0      # 網の左端がこれより左なら、図全体を右へずらす (svg_layout)
PORT_GAP = 10.0       # 網の端から横へ出る線の間隔 (線の太さは別に足す)
CLOUD_LIP = 1.5       # 網の左端と、横へ出る線の縁とのあいだの最小の余白
_MAX_PERMUTE = 5      # 網の順を総当たりする数の上限


# ---- 左右の順 ----

def order_units(units: Sequence[Sequence[Sequence[int]]], n_clouds: int,
                links: Sequence[tuple[int, int]] = ()) -> tuple[list[int], list[int]]:
    """(拠点の順, 網の順) を返す。

    units[u] は拠点 u の上段の機器を左から並べたもので、機器ごとに、つながる網の番号を線の本数ぶん
    持つ。links は網を通らずに拠点どうしを結ぶ線。交差が減らないなら、元の順をなるべく保つ。"""
    n = len(units)
    keep = min(1.0, 30.0 / max(n * (n - 1), 1))  # 元の順を崩すことの重み
    degree = [sum(dev.count(c) for u in units for dev in u) for c in range(n_clouds)]

    def solve(clouds: tuple[int, ...]) -> tuple[float, list[int], tuple[int, ...]]:
        rank = {c: k for k, c in enumerate(clouds)}
        # 線を左から並べたときの網の順位。左の線の方が順位が大きければ交差する
        flat = [[r for dev in u for r in sorted(rank[c] for c in dev)] for u in units]
        inner = sum(a > b for f in flat for i, a in enumerate(f) for b in f[i + 1:])
        before = [[10.0 * sum(x > y for x in flat[a] for y in flat[b]) + keep * (a > b)
                   for b in range(n)] for a in range(n)]

        def cost(order: list[int]) -> float:
            pos = {u: k for k, u in enumerate(order)}
            return (sum(before[a][b] for i, a in enumerate(order) for b in order[i + 1:])
                    + sum(3.0 * abs(pos[a] - pos[b]) for a, b in links))

        mean = [sum(f) / len(f) if f else 0.0 for f in flat]
        best: tuple[float, list[int]] | None = None
        for start in (list(range(n)), sorted(range(n), key=lambda u: (mean[u], u))):
            cur, cur_cost = start, cost(start)
            for _ in range(n * 2):  # 1つ抜いて別の所へ入れる、を良くならなくなるまで繰り返す
                moves = ((cur[:i] + cur[i + 1:])[:j] + [cur[i]] + (cur[:i] + cur[i + 1:])[j:]
                         for i in range(n) for j in range(n) if i != j)
                cand = min(((cost(m), m) for m in moves), default=(cur_cost, cur))
                if cand[0] >= cur_cost:
                    break
                cur_cost, cur = cand
            if best is None or cur_cost < best[0]:
                best = (cur_cost, cur)
        # 右側はいくらでも広げられるので、線の少ない網を右に置くと残りの線をまっすぐ下ろせる
        lean = sum(5.0 for a, b in zip(clouds, clouds[1:]) if degree[a] < degree[b])
        return best[0] + 10.0 * inner + lean, best[1], clouds

    if n_clouds <= _MAX_PERMUTE and n <= 12:
        orders = list(permutations(range(n_clouds)))
    else:
        at: dict[int, list[int]] = {c: [] for c in range(n_clouds)}
        for u, devs in enumerate(units):
            for dev in devs:
                for c in dev:
                    at[c].append(u)
        orders = [tuple(sorted(at, key=lambda c: (sum(at[c]) / len(at[c]) if at[c] else 0.0, c)))]
        orders += [tuple(reversed(orders[0]))]
    _, order, clouds = min((solve(o) for o in orders), key=lambda s: s[0])
    return order, list(clouds)


# ---- 網の幅と、線のつなぎ方 ----

@dataclass
class CloudSpec:
    """横一列に置く網。lines は (識別子, 機器側の x, 線の太さの半分)。"""
    id: str
    min_w: float
    lines: list[tuple[Hashable, float, float]] = field(default_factory=list)


@dataclass
class CloudRow:
    x: dict[str, tuple[float, float]] = field(default_factory=dict)   # 網 → (左端, 幅)
    port: dict[Hashable, float] = field(default_factory=dict)         # 線 → 網側の x
    lane: dict[Hashable, int] = field(default_factory=dict)           # 横に走る線 → 段 (0 が一番上)
    lanes: int = 0


def _split(xs: list[float], lo: float, hi: float, pitch: float) -> tuple[int, list[float], int]:
    """網を [lo, hi] に置いたときの (左から来る線の数, まっすぐ下ろせる線の x, 右から来る線の数)。

    左から来る線は、まっすぐ下りる線より左につなぐ。その場所に入る線はまっすぐ下ろすのをあきらめる。"""
    half = (pitch - PORT_GAP) / 2
    left = sum(1 for x in xs if x < lo + CLOUD_EDGE - 1)
    while left and left < len(xs) and xs[left] < lo + CLOUD_LIP + half + pitch * left \
            and xs[left] <= hi - CLOUD_EDGE + 1:
        left += 1
    right = sum(1 for x in xs[left:] if x > hi - CLOUD_EDGE + 1)
    return left, xs[left:len(xs) - right], right


def _ports(xs: list[float], lo: float, hi: float, pitch: float) -> tuple[list[float], int, int]:
    """[lo, hi] に置いた網の (xs の順の、線をつなぐ x, 左から来る線の数, 右から来る線の数)。

    1 本だけの線は網の中心につなぐ。中心の真下に機器が無ければ、横から回す。"""
    if len(xs) == 1:
        mid = (lo + hi) / 2
        return [mid], int(xs[0] < mid - 1), int(xs[0] > mid + 1)
    left, inside, right = _split(xs, lo, hi, pitch)
    if inside:
        a, b = inside[0], inside[-1]
    else:  # 真下に機器が無い網は、線を下辺の中央に寄せる
        mid = (lo + hi) / 2 + pitch * (left - right) / 2
        a, b = mid + pitch / 2, mid - pitch / 2
    return ([a - pitch * (left - k) for k in range(left)] + inside
            + [b + pitch * (k + 1) for k in range(right)]), left, right


def plan_row(specs: list[CloudSpec], gap: float = CLOUD_GAP) -> CloudRow:
    """網の左右の範囲と、各線の網側の x・横に走る線の段を決める。specs は左からの順。

    網を左へ詰める置き方と、線の真上に置く置き方を、線の束を網の中心に寄せるかどうかも
    変えて試し、曲がる線と交差の少ないものを採る。"""
    rows = [_plan(specs, gap, pack, centered) for centered in (True, False) for pack in (True, False)]
    return min(rows, key=lambda row: 2 * len(row.lane) + _row_crossings(specs, row))


def _row_crossings(specs: list[CloudSpec], row: CloudRow) -> int:
    lines = [(key, row.port[key], x) for s in specs for key, x, _ in s.lines]
    n = 0
    for key, port, x in lines:
        if key not in row.lane:
            continue
        lo, hi = min(port, x), max(port, x)
        for o, oport, ox in lines:
            if o == key:
                continue
            if o not in row.lane:
                n += lo < ox < hi
            else:
                n += row.lane[o] > row.lane[key] and lo < oport < hi
                n += row.lane[o] < row.lane[key] and lo < ox < hi
    return n


def _plan(specs: list[CloudSpec], gap: float, pack: bool, centered: bool) -> CloudRow:
    row = CloudRow()
    xs = [sorted(x for _, x, _ in s.lines) for s in specs]
    pitch = [PORT_GAP + 2 * max((h for _, _, h in s.lines), default=0.0) for s in specs]

    @lru_cache(maxsize=None)
    def spans(i: int) -> list[tuple[float, float, float]]:
        """直前の網に関係なく決まる候補 (左端, 右端, 線の損)。"""
        los = {x - CLOUD_EDGE for x in xs[i]}
        # 線が網の最小幅に収まるなら、線の束の真ん中に網の中心を合わせる
        for k, a in enumerate(xs[i] if centered or len(xs[i]) == 1 else []):
            los |= {(a + b - specs[i].min_w) / 2 for b in xs[i][k:]
                    if b - a + 2 * CLOUD_EDGE <= specs[i].min_w}
        if xs[i]:
            los.add(sum(xs[i]) / len(xs[i]) - specs[i].min_w / 2)
        # 同点の候補から選ぶ順が環境 (CLI と、ブラウザの 32 ビット Python) で変わらないように並べる
        return [s for lo in sorted(los) for s in widths(i, lo)]

    def widths(i: int, lo: float) -> list[tuple[float, float, float]]:
        res = []
        for hi in sorted({lo + specs[i].min_w} | {x + CLOUD_EDGE for x in xs[i]
                                                  if x + CLOUD_EDGE > lo + specs[i].min_w}):
            # 横へ出る線をつなぐ場所を、まっすぐ下りる線の外側に確保する。
            # 広げると真下に入る線が増えるので、幅が決まるまで繰り返す
            while True:
                left, inside, right = _split(xs[i], lo, hi, pitch[i])
                need = hi
                if right:
                    b = inside[-1] if inside else lo + CLOUD_EDGE / 2 + pitch[i] * left
                    need = max(need, b + pitch[i] * right + CLOUD_EDGE / 2)
                if not inside:
                    need = max(need, lo + CLOUD_EDGE + pitch[i] * (left + right + 1))
                if need <= hi:
                    break
                hi = need
            away = sum(max(lo - x, x - hi, 0.0) for x in xs[i])
            # 真下にあるのに横から回す線は、ほかに置き方が無いときだけにする
            forced = left - sum(1 for x in xs[i] if x < lo + CLOUD_EDGE - 1)
            ports, left, right = _ports(xs[i], lo, hi, pitch[i])
            # 線が片側に寄って刺さらないように、線の束の真ん中と網の中心のずれも損に数える
            off = abs(ports[0] + ports[-1] - lo - hi) / 2 / (hi - lo) if ports and centered else 0.0
            res.append((lo, hi, left + right + 10 * forced + 1.5 * bool(left + right) + off
                        + away / 1500 + (hi - lo) / 20000))
        return res

    @lru_cache(maxsize=None)
    def best(i: int, prev: float) -> tuple[float, tuple[tuple[float, float], ...]]:
        if i == len(specs):
            return 0.0, ()
        start = prev + gap
        res = None
        cands = [s for s in spans(i) if s[0] >= start or i == 0]
        if pack or not cands:
            cands += widths(i, start)
        for lo, hi, c in cands:
            rest = best(i + 1, round(hi))
            if res is None or c + rest[0] < res[0]:
                res = (c + rest[0], ((lo, hi),) + rest[1])
        return res

    side: list[tuple[Hashable, float, float]] = []  # 横に走る線 (識別子, 網側の x, 機器側の x)
    at = list(best(0, ROW_MIN_X - gap)[1])
    for i, (lo, hi) in enumerate(at):  # 隣にあきがあれば、線の束の真ん中へ網を寄せる
        ports, n_left, n_right = _ports(xs[i], lo, hi, pitch[i])
        if not ports:
            continue
        d = (ports[0] + ports[-1] - lo - hi) / 2
        if i:
            d = max(d, at[i - 1][1] + gap - lo)
        if i + 1 < len(at):
            d = min(d, at[i + 1][0] - gap - hi)
        if _ports(xs[i], lo + d, hi + d, pitch[i])[1:] == (n_left, n_right):
            at[i] = (lo + d, hi + d)
    for i, (s, (lo, hi)) in enumerate(zip(specs, at)):
        row.x[s.id] = (lo, hi - lo)
        lines = sorted(s.lines, key=lambda t: t[1])
        ports, n_left, n_right = _ports([t[1] for t in lines], lo, hi, pitch[i])
        for k, ((key, x, _), port) in enumerate(zip(lines, ports)):
            row.port[key] = port
            if k < n_left or k >= len(lines) - n_right:
                side.append((key, port, x))
    row.lane = _side_lanes(side)
    row.lanes = max(row.lane.values(), default=-1) + 1
    return row


def _side_lanes(side: list[tuple[Hashable, float, float]]) -> dict[Hashable, int]:
    """横に走る線の段。横線どうしが重ならず、縦線との交差が少ない順に積む。"""
    def span(t):
        return min(t[1], t[2]) - 14, max(t[1], t[2]) + 14

    def pack(order) -> dict[Hashable, int]:
        up: list[tuple[float, float, int]] = []
        level = {}
        for t in order:
            lo, hi = span(t)
            k = 1 + max((l for a, b, l in up if lo < b and a < hi), default=-1)
            up.append((lo, hi, k))
            level[t[0]] = k
        top = max(level.values(), default=0)
        return {key: top - k for key, k in level.items()}

    def crossings(lane) -> int:
        n = 0
        for t in side:
            lo, hi = min(t[1], t[2]), max(t[1], t[2])
            for o in side:
                if o is not t:
                    n += lane[o[0]] > lane[t[0]] and lo < o[1] < hi  # 網から下りてくる縦線
                    n += lane[o[0]] < lane[t[0]] and lo < o[2] < hi  # 機器へ下りる縦線
                    # 網から下りる縦線が、別の線の機器へ下りる縦線に重なると、つながって見える
                    n += 10 * (lane[o[0]] > lane[t[0]] and abs(o[1] - t[2]) < PORT_GAP)
        return n

    order = sorted(side, key=lambda t: abs(t[1] - t[2]))  # 短い線ほど下の段
    best = pack(order)
    cost = crossings(best)
    improved = 1 < len(side) <= 24
    while improved and cost:
        improved = False
        for i in range(len(order) - 1):
            for j in range(i + 1, len(order)):
                cand = order[:]
                cand[i], cand[j] = cand[j], cand[i]
                lane = pack(cand)
                c = crossings(lane)
                if c < cost:
                    order, best, cost, improved = cand, lane, c, True
    return best
