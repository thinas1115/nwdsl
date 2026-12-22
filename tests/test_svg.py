"""自前SVGレンダラの不変条件テスト (ADR-0008)。

全サンプル・全ビューに対して:
  I1: ノード同士が重ならない
  ラベル帯: 空域ラベル同士が重ならない
  出力: SVGとして成立している
を機械検査する。美しさは対象外 (目視レビューで担保)。
"""

from pathlib import Path

import pytest

from nwdsl.loader import load_document
from nwdsl.graph import resolve_view
from nwdsl.render_svg import render_svg
from nwdsl.svg_layout import NEIGHBOR_TYPES, layout_view

EXAMPLES = Path(__file__).parent.parent / "examples"
TARGETS = [
    EXAMPLES / "sample-corp" / "network.yaml",
    EXAMPLES / "complex-lan" / "network.yaml",
    EXAMPLES / "scale-50" / "network.yaml",
    EXAMPLES / "two-site-ipsec" / "network.yaml",
    EXAMPLES / "hq-dc-cloud" / "network.yaml",
    EXAMPLES / "branch-20" / "network.yaml",
    EXAMPLES / "stress" / "leafspine.yaml",
    EXAMPLES / "stress" / "ring.yaml",
    EXAMPLES / "stress" / "multisite.yaml",
    EXAMPLES / "stress" / "lag.yaml",
]


@pytest.mark.parametrize("path", TARGETS, ids=lambda p: p.parent.name + "-" + p.stem)
def test_all_examples_validate_clean(path):
    from nwdsl.validate import validate_document, has_errors
    issues = validate_document(load_document(path))
    assert not has_errors(issues), [str(i) for i in issues]


def _views():
    for path in TARGETS:
        doc = load_document(path)
        for view in doc.views:
            yield pytest.param(doc, view, id=f"{path.parent.name}-{view.id}")


def _overlap(a, b, tol=1.0):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return not (ax + aw <= bx + tol or bx + bw <= ax + tol
                or ay + ah <= by + tol or by + bh <= ay + tol)


@pytest.mark.parametrize("doc,view", list(_views()))
def test_invariants(doc, view):
    graph = resolve_view(doc, view)
    layout = layout_view(graph)

    # I1: ノード同士の重なりゼロ
    rects = [(p.node.id, (p.x, p.y, p.w, p.h)) for p in layout.placed.values()]
    for i, (ida, ra) in enumerate(rects):
        for idb, rb in rects[i + 1:]:
            assert not _overlap(ra, rb), f"ノード重なり: {ida} と {idb} ({view.id})"

    # 空域ラベル同士の重なりゼロ (領域内ラベルは逃がし配置のためここでは対象外)
    boxes = [r.label_box for r in layout.routed if r.label_box is not None]
    # ノードとラベルの重なりもゼロ (網の中を通すトンネルの名前は、その網の帯の中に書く)
    inside = {id(r.label_box): nid for r in layout.routed if r.label_box and r.edge.type == "tunnel"
              for nid, p in layout.placed.items() if p.band
              and any(y == ly for _, y in r.points for ly in p.band.lane_y.values())}
    for lb in boxes:
        for ida, ra in rects:
            if inside.get(id(lb)) == ida:
                continue
            assert not _overlap(lb, ra), f"ラベルとノード {ida} が重なり ({view.id})"

    # キャンバス内に収まっている
    for _, (x, y, w, h) in rects:
        assert x >= -1 and y >= -1
        assert x + w <= layout.width + 1, f"canvas幅不足 ({view.id})"
        assert y + h <= layout.height + 1, f"canvas高さ不足 ({view.id})"


@pytest.mark.parametrize("doc,view", list(_views()))
def test_svg_emits(doc, view):
    svg = render_svg(resolve_view(doc, view))
    assert svg.startswith("<svg") and svg.endswith("</svg>")
    assert "<polyline" in svg


def test_order_declared_matches_across_views():
    """order: declared なら、layers が異なるビュー間でも拠点の左右順序が
    sites 宣言順で揃うこと(内蔵SVGエンジンのみ対象)。"""
    doc = load_document(EXAMPLES / "sample-corp" / "network.yaml")
    physical = next(v for v in doc.views if v.id == "physical-all")
    logical = next(v for v in doc.views if v.id == "logical-all")
    assert physical.order == logical.order == "declared"
    declared_site_ids = [s.id for s in doc.sites]

    for view in (physical, logical):
        layout = layout_view(resolve_view(doc, view))
        by_x = sorted(layout.site_boxes, key=lambda b: b.x)
        assert [b.site_id for b in by_x] == declared_site_ids, (
            f"{view.id}: 拠点順序が宣言順と不一致")


def test_order_auto_is_default():
    doc = load_document(EXAMPLES / "sample-corp" / "network.yaml")
    view = next(v for v in doc.views if v.id == "wan-overview")
    assert view.order == "auto"


def test_ring_detected():
    doc = load_document(EXAMPLES / "stress" / "ring.yaml")
    view = next(v for v in doc.views if v.id == "ring-collapsed")
    layout = layout_view(resolve_view(doc, view))
    # 円環配置: 全ノードのy座標が一列 (層状) ではなく分散している
    ys = sorted({round(p.y) for p in layout.placed.values()})
    assert len(ys) >= 4, "リングが層状に潰れている"


def _crossing_lines(layout, r):
    """ラベル枠を縦に貫く、ほかの線の縦区間の数。"""
    x, y, w, h = r.label_box
    hits = 0
    for o in layout.routed:
        if o is r:
            continue
        for (ax, ay), (bx, by) in zip(o.points, o.points[1:]):
            if abs(ax - bx) < 0.5 and x + 2 < ax < x + w - 2 and min(ay, by) < y + h and max(ay, by) > y:
                hits += 1
    return hits


@pytest.mark.parametrize("doc,view", list(_views()))
def test_band_labels_do_not_straddle_other_lines(doc, view):
    """拠点の上の帯に置く回線ラベルは他の線を跨がない (どの線のラベルか読めなくなるため)。
    置けない回線は線の上に番号札を付け、図の下の対応表にラベルを書く。"""
    layout = layout_view(resolve_view(doc, view))
    if not layout.site_boxes:
        pytest.skip("拠点枠を使わないビュー")
    band_bottom = min(b.y for b in layout.site_boxes)
    for r in layout.routed:
        if (r.label_box and r.edge.label and r.edge.emphasis is None
                and r.label_box[1] + r.label_box[3] <= band_bottom):
            assert _crossing_lines(layout, r) == 0, f"{r.edge.label} が他の線を跨いでいる ({view.id})"
    assert [n for n, _ in layout.notes] == list(range(1, len(layout.notes) + 1))
    assert all(r.badge and r.badge[2] == n and r.label_box is None for n, r in layout.notes)
    for _, r in layout.notes:
        # 番号札は自分の線の縦区間の上にある
        bx, by, _ = r.badge
        assert any(abs(ax - bx) < 0.5 and abs(cx - bx) < 0.5 and min(ay, cy) <= by <= max(ay, cy)
                   for (ax, ay), (cx, cy) in zip(r.points, r.points[1:])), f"番号札が線から外れている ({view.id})"
    if layout.notes:
        # 1つの図で「線の横に文字」と「番号札」を混ぜない (経路図の線は番号札にしないので除く)。
        # ネイバー関係・静的経路は回線ではないので、OSPF の帯の名前と同じく線の上に名前を置く
        assert all(r.edge.type not in NEIGHBOR_TYPES for _, r in layout.notes)
        assert not any(r.label_box and r.edge.emphasis is None and r.edge.type not in NEIGHBOR_TYPES
                       and r.label_box[1] + r.label_box[3] <= band_bottom
                       for r in layout.routed), f"ラベルと番号札が混在 ({view.id})"


def test_peering_over_direct_circuit_is_band_on_circuit():
    """2台を直接結ぶ回線 (専用線) の上のネイバー関係は、論理図でその回線の線に帯を重ねる。
    どの回線の上で張っているかを線で示し、D2/Mermaid は従来のピアリングの線のまま。"""
    from nwdsl.graph import frozen_view
    doc = load_document(EXAMPLES / "hq-dc-cloud" / "network.yaml")
    view = next(v for v in doc.views if v.id == "logical-all")
    graph = resolve_view(doc, view)
    e = next(e for e in graph.edges if {e.src, e.dst} == {"dc-rt01", "aws-vgw01"})
    assert e.type == "logical" and "Direct Connect" in (e.label or "")
    assert graph.domains[e.domain] == "BGP (DX上)"
    assert not any(x.type == "peering" for x in graph.edges)
    frozen = frozen_view(graph)
    f = next(e for e in frozen.edges if {e.src, e.dst} == {"dc-rt01", "aws-vgw01"})
    assert f.type == "peering" and f.label == "BGP (DX上)" and f.domain is None
    assert not any(d.startswith("~peer:") for d in frozen.domains)
