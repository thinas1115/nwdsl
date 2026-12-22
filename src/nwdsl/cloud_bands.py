"""網 (雲) を横長の帯で描くための配置計算。

回線を網の1か所に集めると、線の根元が固まり、横線が何段も並走する。網を接続先の上まで
横に広げれば、回線は網から機器へまっすぐ下ろせる。網が複数あって左右の範囲が重なるときは
段に分け、上の段の網の線が下の段の網を横切る所は、下の段の帯を切って「つながらずに通り過ぎる」
ことを示す。

トンネルは網の中を通す。両端の機器を1本の管でつなぎ、横の区間を帯の中の段に置く。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import permutations
from typing import Hashable

BAND_H = 44.0          # トンネルを通さない網の高さ
BAND_GAP = 26.0        # 網の段の間隔
BAND_PAD = 34.0        # 端の線から帯の端までの余白 (端の丸みに線がかからない幅)
BAND_NAME_H = 30.0     # トンネルを通す網の、名前の行の高さ
TUNNEL_LANE_H = 28.0   # 網の中のトンネル1段の高さ
BAND_MIN_X = 16.0      # 帯の左端がこれより左 (図の外) に出ないようにする
_MAX_PERMUTE = 6       # 段の順を総当たりする網の数の上限


@dataclass
class Band:
    x: float
    y: float
    w: float
    h: float
    gaps: list[tuple[float, float]] = field(default_factory=list)  # 帯を切る範囲 (左端, 右端)
    name_xy: tuple[float, float] = (0.0, 0.0)
    lane_y: dict[Hashable, float] = field(default_factory=dict)    # トンネル → 横の区間の y


@dataclass
class CloudSpec:
    """帯にする網。lines は (機器側の x, 線の太さの半分)、tunnels は (識別子, 端の x, 端の x)。"""
    id: str
    cx: float
    min_w: float
    name_w: float
    lines: list[tuple[float, float]] = field(default_factory=list)
    tunnels: list[tuple[Hashable, float, float]] = field(default_factory=list)


def free_center(lo: float, hi: float, w: float,
                blocked: list[tuple[float, float]]) -> float | None:
    """[lo, hi] の中で、幅 w の文字が blocked のどれにもかからない中心。中央に近い所を選ぶ。"""
    mid = (lo + hi) / 2
    if hi - lo < w:
        return None
    cands = [mid] + [edge for a, b in blocked for edge in (a - w / 2, b + w / 2)]
    ok = [c for c in cands if lo + w / 2 <= c <= hi - w / 2
          and all(c + w / 2 <= a or c - w / 2 >= b for a, b in blocked)]
    return min(ok, key=lambda c: abs(c - mid)) if ok else None


@dataclass
class _Fit:
    """上から order の順に置いたときの、網の範囲・切れ目・名前の位置。"""
    order: tuple[CloudSpec, ...]
    ranges: dict[str, tuple[float, float]] = field(default_factory=dict)
    gaps: dict[str, list[tuple[float, float]]] = field(default_factory=dict)
    name_x: dict[str, float] = field(default_factory=dict)

    @property
    def cost(self) -> tuple[int, float]:
        """網を横切る線の数。同じなら帯の幅の合計。"""
        return (sum(len(g) for g in self.gaps.values()),
                sum(hi - lo for lo, hi in self.ranges.values()))


def _base_range(s: CloudSpec) -> tuple[float, float]:
    xs = [x for x, _ in s.lines] or [s.cx]
    lo, hi = min(xs) - BAND_PAD, max(xs) + BAND_PAD
    short = max(0.0, s.min_w - (hi - lo))
    left = max(lo - short / 2, min(lo, BAND_MIN_X), 4.0)
    return left, max(left + s.min_w, hi)


def _fit(order: tuple[CloudSpec, ...]) -> _Fit:
    fit = _Fit(order)
    edge = BAND_PAD - 6
    for i, s in enumerate(order):
        lo, hi = _base_range(s)
        above = [(x - half - 3, x + half + 3) for u in order[:i] for x, half in u.lines]
        while True:
            # 端の丸みにかかる切れ目があれば帯を広げる。広げた先に別の線があれば繰り返す
            cut = [(a, b) for a, b in above if a < hi and b > lo]
            new_lo = min([lo] + [max(a - edge, BAND_MIN_X) for a, _ in cut if a - lo < edge])
            new_hi = max([hi] + [b + edge for _, b in cut if hi - b < edge])
            if (new_lo, new_hi) != (lo, hi):
                lo, hi = new_lo, new_hi
                continue
            nx = free_center(lo + 12, hi - 12, s.name_w + 12, cut)
            if nx is not None:
                break
            hi += 12  # 名前を切れ目なく書ける幅になるまで右へ広げる
        fit.ranges[s.id], fit.gaps[s.id], fit.name_x[s.id] = (lo, hi), sorted(cut), nx
    return fit


def _best_fit(specs: list[CloudSpec]) -> _Fit:
    """網を横切る線が最も少ない並びを選ぶ。"""
    if len(specs) > _MAX_PERMUTE:
        return _fit(tuple(sorted(specs, key=lambda s: len(s.lines))))  # 線の少ない網を上に
    return min((_fit(o) for o in permutations(specs)), key=lambda f: f.cost)


def _tunnel_lanes(tunnels: list[tuple[Hashable, float, float]]) -> dict[Hashable, int]:
    """トンネルの段 (0 が一番下)。短いものを下に置くと、同じ機器から出る管どうしが交差しない。"""
    lanes: dict[Hashable, int] = {}
    placed: list[tuple[float, float, int]] = []
    for key, a, b in sorted(tunnels, key=lambda t: abs(t[1] - t[2])):
        lo, hi = min(a, b) - 12, max(a, b) + 12
        lane = 1 + max((k for x1, x2, k in placed if lo < x2 and x1 < hi), default=-1)
        placed.append((lo, hi, lane))
        lanes[key] = lane
    return lanes


def plan_bands(specs: list[CloudSpec], top: float) -> tuple[dict[str, Band], float]:
    """各網の帯と、全体の下端の y を返す。"""
    fit = _best_fit(specs)
    order, ranges, gaps, name_x = fit.order, fit.ranges, fit.gaps, fit.name_x

    # 左右の範囲が重ならない網は同じ段に並べる
    tier: dict[str, int] = {}
    for s in order:
        lo, hi = ranges[s.id]
        tier[s.id] = 1 + max((k for o, k in tier.items()
                              if lo < ranges[o][1] + 20 and ranges[o][0] - 20 < hi), default=-1)
    lanes = {s.id: _tunnel_lanes(s.tunnels) for s in specs}
    height = {s.id: BAND_NAME_H + (max(lanes[s.id].values()) + 1) * TUNNEL_LANE_H + 6
              if s.tunnels else BAND_H for s in specs}

    bands: dict[str, Band] = {}
    y = top
    for k in range(max(tier.values(), default=-1) + 1):
        row = [s for s in order if tier[s.id] == k]
        for s in row:
            lo, hi = ranges[s.id]
            h = height[s.id]
            band = Band(lo, y, hi - lo, h, gaps[s.id],
                        (name_x[s.id], y + (BAND_NAME_H / 2 + 1 if s.tunnels else h / 2)))
            band.lane_y = {key: y + h - 20 - lane * TUNNEL_LANE_H
                           for key, lane in lanes[s.id].items()}
            bands[s.id] = band
        y += max(height[s.id] for s in row) + BAND_GAP
    return bands, (y - BAND_GAP if bands else top)
