"""網の帯 (cloud_bands): 回線は網から機器へまっすぐ下ろし、トンネルは網の中を1本の管で通す。"""

from pathlib import Path

import pytest

from nwdsl.cloud_bands import CloudSpec, free_center, plan_bands
from nwdsl.graph import resolve_view
from nwdsl.loader import load_document
from nwdsl.svg_layout import layout_view, line_half_w

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def _layout(name, view_id):
    doc = load_document(EXAMPLES / name / "network.yaml")
    return layout_view(resolve_view(doc, next(v for v in doc.views if v.id == view_id)))


def _all_views():
    for path in sorted(EXAMPLES.glob("*/network.yaml")):
        doc = load_document(path)
        for view in doc.views:
            yield pytest.param(doc, view, id=f"{path.parent.name}-{view.id}")


def _hub_yaml(tmp_path, extra=""):
    spokes = "abcdefg"
    text = f"""
nwdsl: "0.1"
network: {{name: hub}}
sites: [{{id: hq, name: 本社}}{"".join(f", {{id: s{c}, name: 拠点{c}}}" for c in spokes)}]
clouds: [{{id: inet, name: インターネット, kind: internet}}]
devices:
  - {{id: hq, site: hq, role: router}}
{"".join(f"  - {{id: r{c}, site: s{c}, role: router}}{chr(10)}" for c in spokes)}
links:
{"".join(f"  - {{type: tunnel, endpoints: [hq, r{c}], via: inet, encap: [gre, ipsec], description: 拠点 VPN}}{chr(10)}" for c in spokes)}{extra}
views: [{{id: l, title: 論理, layers: [logical, tunnel]}}]
"""
    path = tmp_path / "n.yaml"
    path.write_text(text, encoding="utf-8")
    doc = load_document(path)
    return layout_view(resolve_view(doc, doc.views[0]))


def test_circuits_drop_straight_from_cloud():
    layout = _layout("branch-20", "wan-overview")
    assert len(layout.routed) == 30
    for r in layout.routed:
        assert len({round(x, 3) for x, _ in r.points}) == 1, "回線が横に走っている"


@pytest.mark.parametrize("doc,view", list(_all_views()))
def test_lines_pass_other_clouds_only_through_gaps(doc, view):
    layout = layout_view(resolve_view(doc, view))
    bands = {nid: p.band for nid, p in layout.placed.items() if p.band}
    for r in layout.routed:
        ends = {r.edge.src, r.edge.dst}
        for (xa, ya), (xb, yb) in zip(r.points, r.points[1:]):
            for nid, b in bands.items():
                if nid in ends or max(ya, yb) <= b.y or min(ya, yb) >= b.y + b.h:
                    continue
                if any(abs(y - ly) < 1 for y in (ya, yb) for ly in b.lane_y.values()):
                    continue  # この網の中を通すトンネル
                if max(xa, xb) <= b.x or min(xa, xb) >= b.x + b.w:
                    continue
                assert xa == xb and any(g0 <= xa <= g1 for g0, g1 in b.gaps), (
                    f"{r.edge.src}-{r.edge.dst} が {nid} とつながって見える ({view.id})")


@pytest.mark.parametrize("doc,view", list(_all_views()))
def test_cloud_name_is_not_cut(doc, view):
    from nwdsl.svg_layout import text_w
    layout = layout_view(resolve_view(doc, view))
    for p in layout.placed.values():
        if p.band:
            half = text_w(p.node.label, 14) / 2
            x = p.band.name_xy[0]
            assert p.x <= x - half and x + half <= p.x + p.w
            assert all(x + half <= g0 or x - half >= g1 for g0, g1 in p.band.gaps)


def test_tunnel_is_one_tube_between_devices():
    layout = _layout("tunnels", "logical")
    tubes = [r for r in layout.routed if r.edge.type == "tunnel"]
    assert {frozenset((r.edge.src, r.edge.dst)) for r in tubes} == {
        frozenset(p) for p in (("hq-rt01", "osk-rt01"), ("hq-rt01", "fk-rt01"),
                               ("hq-rt01", "dc-rt01"), ("hq-rt02", "dc-rt01"),
                               ("hq-rt01", "home-pc01"), ("hq-rt01", "trip-pc01"))}
    assert not layout.notes  # 名前は管の上に書くので、番号札の対応表は要らない
    assert all(r.label_box for r in tubes)


def _crossings(tubes):
    n = 0
    for r in tubes:
        (x1, y), (x2, _) = r.points[1], r.points[2]
        for o in tubes:
            if o is not r:
                n += sum(min(x1, x2) < x < max(x1, x2) and o.points[1][1] < y
                         for x, _ in (o.points[0], o.points[-1]))
    return n


def test_hub_tunnels_with_same_name_stay_separate_and_do_not_cross(tmp_path):
    layout = _hub_yaml(tmp_path)
    tubes = [r for r in layout.routed if r.edge.type == "tunnel"]
    assert len(tubes) == 7
    xs = sorted(r.points[0][0] if r.edge.src == "hq" else r.points[-1][0] for r in tubes)
    gap = min(b - a for a, b in zip(xs, xs[1:]))
    assert gap >= line_half_w(tubes[0].edge) * 2, "本社から出る管が重なっている"
    assert _crossings(tubes) == 0


def test_long_tunnel_name_turns_all_names_into_badges(tmp_path):
    layout = _hub_yaml(tmp_path, "  - {type: tunnel, endpoints: [ra, rb], via: inet, encap: gre, "
                                 "description: 横の区間に入りきらないとても長い名前のトンネルです}\n")
    tubes = [r for r in layout.routed if r.edge.type == "tunnel"]
    assert all(r.badge and not r.label_box for r in tubes)
    assert len(layout.notes) == len(tubes) == 8


def test_free_center_avoids_blocked():
    assert free_center(0, 100, 20, []) == 50
    c = free_center(0, 100, 20, [(45, 55)])
    assert c in (35, 65)
    assert free_center(0, 100, 60, [(45, 55)]) is None


def test_clouds_apart_share_a_tier():
    bands, _ = plan_bands([CloudSpec("a", 100, 120, 60, [(100, 2)]),
                           CloudSpec("b", 600, 120, 60, [(600, 2)])], 46)
    assert bands["a"].y == bands["b"].y
    bands, _ = plan_bands([CloudSpec("a", 100, 120, 60, [(100, 2), (600, 2)]),
                           CloudSpec("b", 300, 120, 60, [(300, 2)])], 46)
    assert bands["a"].y < bands["b"].y and not bands["b"].gaps
