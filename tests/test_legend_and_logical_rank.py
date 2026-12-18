"""凡例の置き場所 (views[].legend) と、ネイバー関係だけの論理図の段の決め方。"""

import re

from nwdsl.graph import resolve_view
from nwdsl.loader import load_document
from nwdsl.render_svg import render_svg
from nwdsl.svg_layout import layout_view

OSPF_TRIANGLE = """
nwdsl: "0.1"
network: {name: t}
sites: [{id: c, name: 拠点A〜DC}]
devices:
  - {id: a-rt, site: c, role: router, interfaces: [{name: Te0/1, ipv4: 10.255.1.1/30}, {name: Gi0/2, ipv4: 10.255.9.1/30}]}
  - {id: core1, site: c, role: l3switch, interfaces: [{name: Te1/0/1, ipv4: 10.255.1.2/30}, {name: Te1/0/2, ipv4: 10.255.2.1/30}]}
  - {id: core2, site: c, role: l3switch, interfaces: [{name: Te1/0/2, ipv4: 10.255.2.2/30}, {name: Gi1/0/48, ipv4: 10.255.9.2/30}, {name: Vlan200, ipv4: 10.200.1.1/24, segment: srv}]}
segments: [{id: srv, site: c, name: サーバ, vlan: 200, ipv4: 10.200.1.0/24}]
links:
  - {type: logical, endpoints: ["a-rt:Te0/1", "core1:Te1/0/1"], description: "OSPF (10G)"}
  - {type: logical, endpoints: ["core1:Te1/0/2", "core2:Te1/0/2"], description: "OSPF (10G)"}
  - {type: logical, endpoints: ["a-rt:Gi0/2", "core2:Gi1/0/48"], description: "OSPF (1G)"}
views:
  - {id: right, title: L3, layers: [logical], show_l3: all}
  - {id: bottom, title: L3, layers: [logical], show_l3: all, legend: bottom}
"""


def _graphs(tmp_path):
    p = tmp_path / "n.yaml"
    p.write_text(OSPF_TRIANGLE, encoding="utf-8")
    doc = load_document(p)
    return [resolve_view(doc, v) for v in doc.views]


def _size(svg):
    m = re.search(r'<svg[^>]*width="([\d.]+)"[^>]*height="([\d.]+)"', svg)
    return float(m.group(1)), float(m.group(2))


def test_neighbor_only_view_is_ranked_top_to_bottom(tmp_path):
    graph, _ = _graphs(tmp_path)
    placed = layout_view(graph).placed
    assert placed["a-rt"].y < placed["core1"].y < placed["core2"].y


def test_legend_bottom_keeps_width_and_goes_below(tmp_path):
    right, bottom = _graphs(tmp_path)
    assert right.legend == "right" and bottom.legend == "bottom"
    layout = layout_view(bottom)
    svg_r, svg_b = render_svg(right), render_svg(bottom)
    w_r, h_r = _size(svg_r)
    w_b, h_b = _size(svg_b)
    assert w_b < w_r and h_b > h_r
    m = re.search(r'<text x="([\d.]+)" y="([\d.]+)"[^>]*>凡例</text>', svg_b)
    assert m, "凡例が描かれていない"
    assert float(m.group(2)) > max(p.y + p.h for p in layout.placed.values())
    for label in ("ルータ", "L3 スイッチ"):
        assert f">{label}</text>" in svg_b
