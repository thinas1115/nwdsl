"""冗長グループの同一段配置 / links[].status: down / role: client の検証。"""

from pathlib import Path

from nwdsl.graph import resolve_view
from nwdsl.loader import load_document
from nwdsl.render_svg import render_svg
from nwdsl.svg_layout import layout_view

FIX = Path(__file__).parent / "fixtures" / "redundancy-linkdown.yaml"


def _graph():
    doc = load_document(FIX)
    return doc, resolve_view(doc, doc.views[0])


def test_redundancy_group_same_row():
    _, graph = _graph()
    layout = layout_view(graph)
    a, b = layout.placed["CORE-SW01"], layout.placed["CORE-SW02"]
    assert abs(a.y - b.y) < 0.5, "冗長ペアは同じ段に並ぶ"


def test_link_down_marked_failed():
    _, graph = _graph()
    down = [e for e in graph.edges if e.emphasis == "failed"]
    assert len(down) == 1 and {down[0].src, down[0].dst} == {"FW01", "CORE-SW01"}
    svg = render_svg(graph)
    assert 'stroke="#c5221f"' in svg


def test_client_role_styled():
    _, graph = _graph()
    svg = render_svg(graph)
    assert "#fef7e0" in svg
