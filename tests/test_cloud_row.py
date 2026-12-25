"""網 (雲) を横一列に並べ、回線をまっすぐ下ろす配置 (cloud_row) と、番号札の付け方。"""

import random
from pathlib import Path

import pytest

from nwdsl.cloud_row import CloudSpec, order_units, plan_row
from nwdsl.graph import resolve_view
from nwdsl.loader import load_document
from nwdsl.render_svg import _note_text, render_svg
from nwdsl.svg_layout import layout_view

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def _layout(name, view_id):
    doc = load_document(EXAMPLES / name / "network.yaml")
    return layout_view(resolve_view(doc, next(v for v in doc.views if v.id == view_id)))


def _views():
    for path in sorted(EXAMPLES.glob("*/network.yaml")):
        doc = load_document(path)
        for view in doc.views:
            if view.tiers:  # 段を指定した図は test_tiers.py で確かめる
                continue
            yield pytest.param(doc, view, id=f"{path.parent.name}-{view.id}")


def _hub(tmp_path, encaps, name=lambda k: f"拠点{k} VPN"):
    n = len(encaps)
    text = f"""
nwdsl: "0.1"
network: {{name: hub}}
sites: [{{id: hq, name: 本社}}{"".join(f", {{id: s{k}, name: 拠点{k}}}" for k in range(n))}]
clouds: [{{id: inet, name: インターネット, kind: internet}}]
devices:
  - {{id: hq, site: hq, role: router}}
{"".join(f"  - {{id: r{k}, site: s{k}, role: router}}{chr(10)}" for k in range(n))}
links:
{"".join(f"  - {{type: tunnel, endpoints: [hq, r{k}], via: inet, encap: [{e}], description: {name(k)}}}{chr(10)}" for k, e in enumerate(encaps))}
views: [{{id: l, title: 論理, layers: [logical, tunnel]}}]
"""
    path = tmp_path / "n.yaml"
    path.write_text(text, encoding="utf-8")
    doc = load_document(path)
    graph = resolve_view(doc, doc.views[0])
    return layout_view(graph), render_svg(graph)


def _hq_lines(layout):
    return [r for r in layout.routed if "hq" in (r.edge.src, r.edge.dst)]


@pytest.mark.parametrize("doc,view", list(_views()))
def test_clouds_are_in_one_row_without_overlap(doc, view):
    layout = layout_view(resolve_view(doc, view))
    clouds = sorted((p for p in layout.placed.values() if p.node.kind == "cloud"), key=lambda p: p.x)
    assert len({p.y for p in clouds}) <= 1
    assert all(a.x + a.w < b.x for a, b in zip(clouds, clouds[1:]))
    assert all(p.x >= 0 and p.x + p.w <= layout.width for p in clouds)


@pytest.mark.parametrize("doc,view", list(_views()))
def test_lines_start_inside_their_cloud(doc, view):
    layout = layout_view(resolve_view(doc, view))
    for r in layout.routed:
        for nid, (x, y) in ((r.edge.src, r.points[0]), (r.edge.dst, r.points[-1])):
            p = layout.placed.get(nid)
            if p and p.node.kind == "cloud":
                assert p.x < x < p.x + p.w and p.y <= y <= p.y + p.h


def test_most_circuits_drop_straight():
    layout = _layout("branch-20", "wan-overview")
    bent = [r for r in layout.routed if len({round(x, 1) for x, _ in r.points}) > 1]
    assert len(layout.routed) == 30 and len(bent) <= 8  # モバイル閉域網への8本だけが横に走る
    layout = _layout("tunnels", "logical")
    bent = [r for r in layout.routed if r.edge.type == "tunnel"
            and len({round(x, 1) for x, _ in r.points}) > 1]
    assert len(bent) == 1


def test_different_kinds_are_not_bundled(tmp_path):
    layout, _ = _hub(tmp_path, ["ipsec", "gre", "pptp"])
    lines = _hq_lines(layout)
    assert {r.edge.encap for r in lines} == {("ipsec",), ("gre",), ("pptp",)}
    assert not any(r.edge.bundle for r in lines)


def test_same_kind_is_bundled_with_numbers(tmp_path):
    layout, svg = _hub(tmp_path, ["ipsec"] * 3 + ["gre"])
    lines = _hq_lines(layout)
    assert sorted(len(r.badge_numbers) for r in lines) == [1, 3]
    far = {n for r in layout.routed if r not in lines for n in r.badge_numbers}
    assert far == {n for r in lines for n in r.badge_numbers} == {1, 2, 3, 4}
    assert len(layout.notes) == 4


def test_many_bundled_tunnels_show_a_range(tmp_path):
    layout, svg = _hub(tmp_path, ["ipsec"] * 8)
    (line,) = _hq_lines(layout)
    assert [t for _, _, t in line.badge_marks()] == ["1–8"]
    assert ">1–8<" in svg


def test_tunnels_with_same_name_share_one_note(tmp_path):
    layout, _ = _hub(tmp_path, ["ipsec"] * 3 + ["gre"], name=lambda k: "とても長い名前の拠点間 VPN トンネル" * 2)
    texts = [_note_text(layout, r) for _, r in layout.notes]
    assert any(t.startswith("hq – r0, r1, r2：") for t in texts) and len(texts) == 2


def test_order_units_removes_crossings_and_keeps_order():
    # 拠点 0 は網 1、拠点 1 は網 0 → 網の順を入れ替えれば、拠点は動かさなくてよい
    assert order_units([[[1]], [[0]]], 2) == ([0, 1], [1, 0])
    # どの順でも交差しないなら宣言順のまま
    assert order_units([[[0]], [[0]], [[0]]], 1) == ([0, 1, 2], [0])


def test_declared_order_is_kept():
    doc = load_document(EXAMPLES / "sample-corp" / "network.yaml")
    for view in doc.views:
        if view.order == "declared":
            layout = layout_view(resolve_view(doc, view))
            order = [b.site_id for b in sorted(layout.site_boxes, key=lambda b: b.x)]
            assert order == [s.id for s in doc.sites if s.id in order]


def test_plan_row_bends_only_lines_out_of_reach():
    row = plan_row([CloudSpec("a", 100, [("a1", 100, 2), ("a2", 400, 2)]),
                    CloudSpec("b", 100, [("b1", 250, 2), ("b2", 600, 2)])])
    assert row.port["a1"] == 100 and row.port["b2"] == 600
    assert len(row.lane) == 1


def _assert_ports_inside(row, specs):
    for c in specs:
        lo, w = row.x[c.id]
        ports = sorted((row.port[key], half) for key, _, half in c.lines)
        for x, half in ports:
            assert lo < x - half and x + half < lo + w
        for (p, a), (q, b) in zip(ports, ports[1:]):
            assert q - p > a + b


@pytest.mark.parametrize("half", [2, 9])
def test_side_lines_stay_inside_a_narrow_cloud(half):
    # 網の真下に機器が少なく、多数の線が横から来ても、つなぐ場所は自分の網の範囲に収まる
    xs = [(90 + 150 * k, 130 + 150 * k) for k in range(7)]
    for tail in ([], [("t", 1100, half)]):
        specs = [CloudSpec(c, 90, [(f"{c}{k}", x[i], half) for k, x in enumerate(xs)])
                 for i, c in enumerate("ab")]
        specs[1].lines.extend(tail)
        _assert_ports_inside(plan_row(specs), specs)


def test_ports_stay_inside_for_random_rows():
    rng = random.Random(0)
    for _ in range(300):
        half = rng.choice([1, 5, 9])
        specs = [CloudSpec(c, rng.choice([80, 130]), []) for c in "abcd"[:rng.randint(1, 4)]]
        for k, x in enumerate(range(60, 60 + 45 * rng.randint(1, 30), 45)):
            rng.choice(specs).lines.append((k, x, half))
        _assert_ports_inside(plan_row(specs), specs)


@pytest.mark.parametrize("doc,view", list(_views()))
def test_cloud_side_vertical_does_not_cover_another_line(doc, view):
    layout = layout_view(resolve_view(doc, view))
    tops = {p.y + p.h for p in layout.placed.values() if p.node.kind == "cloud"}
    ends = {i for i, p in layout.placed.items() if p.node.kind == "cloud"}
    segs = []
    for r in layout.routed:
        if (r.edge.src in ends) != (r.edge.dst in ends) and len(r.points) == 4:
            pts = r.points if r.edge.src in ends else r.points[::-1]
            segs.append((pts[0], pts[1], pts[2], pts[3]))
    for a in segs:
        for b in segs:
            if a is not b and tops:
                assert abs(a[0][0] - b[2][0]) >= 4 or a[1][1] <= b[2][1]


def test_all_sites_to_all_clouds_keeps_one_cloud_straight():
    # 8 拠点すべてが 3 網につながるとき、1 網の線はすべてまっすぐ、残りの 2 網は右に寄る
    row = plan_row([CloudSpec(c, 90, [(f"{c}{k}", 40 + 110 * k + 32 * i, 1) for k in range(8)])
                    for i, c in enumerate("abc")])
    assert len(row.lane) == 16 and not any(key[0] == "a" for key in row.lane)


def _segments(r):
    return list(zip(r.points, r.points[1:]))


def _overlap(a, b):
    """平行な線分どうしが、同じ場所で重なる長さ。"""
    for ax in (0, 1):
        if abs(a[0][ax] - a[1][ax]) < 0.5 and abs(b[0][ax] - b[1][ax]) < 0.5 and abs(a[0][ax] - b[0][ax]) < 4:
            o = 1 - ax
            return min(max(a[0][o], a[1][o]), max(b[0][o], b[1][o])) - max(min(a[0][o], a[1][o]), min(b[0][o], b[1][o]))
    return 0.0


def _assert_lines_are_apart(layout):
    lines = [r for r in layout.routed if r.edge.type in ("wan-circuit", "tunnel", "lan-cable")]
    for k, r in enumerate(lines):
        for o in lines[k + 1:]:
            assert all(_overlap(a, b) <= 4 for a in _segments(r) for b in _segments(o)), (r.edge, o.edge)
    boxes = [p for p in layout.placed.values() if p.node.kind != "cloud"]
    for r in lines:
        for (x1, y1), (x2, y2) in _segments(r):
            for p in boxes:
                assert not (min(x1, x2) < p.x + p.w - 1 and max(x1, x2) > p.x + 1
                            and min(y1, y2) < p.y + p.h - 1 and max(y1, y2) > p.y + 1), (r.edge, p.node.id)


def test_lines_from_lower_devices_do_not_overlap(tmp_path):
    # ファイアウォールの下のルータが、それぞれ別の網へ回線を持つ (同じ機器から 2 本を含む)
    text = """
nwdsl: "0.1"
network: {name: lower}
sites: [{id: a, name: 拠点A}, {id: b, name: 拠点B}]
clouds: [{id: inet, name: インターネット, kind: internet}, {id: vpn, name: IP-VPN網, kind: wan},
         {id: mob, name: モバイル網, kind: wan}]
"""
    devices, circuits, links = "devices:\n", "circuits:\n", "links:\n"
    for s in "ab":
        for d, role in (("fw", "firewall"), ("r1", "router"), ("r2", "router")):
            devices += (f"  - {{id: {s}-{d}, site: {s}, role: {role}, "
                        "interfaces: [{name: e0}, {name: e1}, {name: e2}]}\n")
        links += "".join(f"  - {{type: lan-cable, endpoints: [{s}-fw:e{k}, {s}-r{k}:e0]}}\n" for k in (1, 2))
        for d, e, c in (("fw", "e0", "inet"), ("r1", "e1", "vpn"), ("r2", "e1", "vpn"), ("r2", "e2", "mob")):
            circuits += f"  - {{id: {s}{d}{c}, provider: X, service: {c}, bandwidth: 1G}}\n"
            links += f"  - {{type: wan-circuit, circuit: {s}{d}{c}, endpoints: [{s}-{d}:{e}, {c}]}}\n"
    path = tmp_path / "n.yaml"
    path.write_text(text + devices + circuits + links
                    + "views: [{id: p, title: 物理, layers: [lan-cable, wan-circuit]}]\n", encoding="utf-8")
    doc = load_document(path)
    layout = layout_view(resolve_view(doc, doc.views[0]))
    assert sum(r.edge.type == "wan-circuit" for r in layout.routed) == 8
    _assert_lines_are_apart(layout)


def test_lines_from_lower_sites_do_not_overlap():
    doc = load_document(EXAMPLES / "stress" / "multisite.yaml")
    view = next(v for v in doc.views if v.id == "wan-overview")
    _assert_lines_are_apart(layout_view(resolve_view(doc, view)))


@pytest.mark.parametrize("doc,view", list(_views()))
def test_single_line_meets_the_center_of_its_cloud(doc, view):
    layout = layout_view(resolve_view(doc, view))
    for p in layout.placed.values():
        if p.node.kind != "cloud":
            continue
        ends = [r.points[0 if r.edge.src == p.node.id else -1][0] for r in layout.routed
                if p.node.id in (r.edge.src, r.edge.dst)]
        if len(ends) == 1:
            assert abs(ends[0] - (p.x + p.w / 2)) < 1.5


def test_single_line_is_straight_when_there_is_room():
    # 左端の網は図の外へはみ出してもよい (呼び出し側が全体を右へずらす)
    row = plan_row([CloudSpec("a", 200, [("a1", 60, 2)]), CloudSpec("b", 100, [("b1", 400, 2)])])
    assert row.x["a"] == (-40, 200) and row.x["b"] == (350, 100)
    assert not row.lane


def test_line_bends_to_the_center_when_clouds_are_too_close():
    # 1 台から 2 つの網へ出る線。両方の真上に網の中心は置けないので、片方だけ横から回す
    specs = [CloudSpec("a", 200, [("a1", 200, 2)]), CloudSpec("b", 200, [("b1", 260, 2)])]
    row = plan_row(specs)
    assert len(row.lane) == 1
    for c, key in (("a", "a1"), ("b", "b1")):
        assert row.port[key] == row.x[c][0] + 100
