"""帯の名前・拠点名・中継ルータの配置 (ポータルの構成図を最新版で描き直したときに見つかった重なり)。"""

import re

from nwdsl.graph import resolve_view
from nwdsl.loader import load_document
from nwdsl.render_svg import render_svg
from nwdsl.svg_layout import layout_view

OSPF_P2P = """
nwdsl: "0.1"
network: {name: t}
sites: [{id: hq, name: 本社}]
devices:
  - {id: core, site: hq, role: l3switch, interfaces: [{name: Gi1/0/3, ipv4: 10.0.1.1/30}, {name: Gi1/0/4, ipv4: 10.0.3.1/30}, {name: Vlan100, ipv4: 10.0.100.1/24, segment: srv}]}
  - id: dist
    site: hq
    role: l3switch
    interfaces:
      - {name: Gi0/0, ipv4: 10.0.1.2/30}
      - {name: Vlan30, ipv4: 10.30.0.1/24, segment: f3}
      - {name: Vlan40, ipv4: 10.40.0.1/24, segment: f4}
      - {name: Gi0/1, ipv4: 10.0.2.1/30}
  # エリア外の IF を持たせ、core / dist を機器ごとの囲みにせず帯で描かせる
  - {id: ext, site: hq, role: router, interfaces: [{name: a, ipv4: 10.0.3.2/30}, {name: b, ipv4: 10.0.2.2/30}]}
segments:
  - {id: srv, site: hq, name: サーバ, vlan: 100, ipv4: 10.0.100.0/24}
  - {id: f3, site: hq, name: 3F, vlan: 30, ipv4: 10.30.0.0/24}
  - {id: f4, site: hq, name: 4F, vlan: 40, ipv4: 10.40.0.0/24}
domains:
  - {id: area0, name: OSPF Area 0, protocol: ospf, members: ["core:Gi1/0/3", "dist:Gi0/0"]}
links:
  - {type: logical, endpoints: ["core:Gi1/0/3", "dist:Gi0/0"], description: "OSPF 隣接 (10.0.1.0/30)"}
  - {type: logical, endpoints: ["core:Gi1/0/4", "ext:a"], description: "BGP"}
  - {type: logical, endpoints: ["dist:Gi0/1", "ext:b"], description: "BGP"}
views:
  - {id: l3, title: L3, layers: [logical], show_l3: all}
"""

FW_PAIR = """
nwdsl: "0.1"
network: {name: t}
sites: [{id: dc, name: DC}]
devices:
  - {id: fw-a, site: dc, role: firewall, redundancy_group: fw, interfaces: [{name: dmz, ipv4: 10.50.255.1/29, segment: dmz}]}
  - {id: fw-b, site: dc, role: firewall, redundancy_group: fw, interfaces: [{name: dmz, ipv4: 10.50.255.2/29, segment: dmz}]}
  - id: srv-rt
    site: dc
    role: router
    interfaces:
      - {name: fw, ipv4: 10.50.255.3/29, segment: dmz}
      - {name: srv, ipv4: 10.50.0.1/24, segment: srv}
segments:
  - {id: dmz, site: dc, name: FW-ルータ間, ipv4: 10.50.255.0/29}
  - {id: srv, site: dc, name: サーバ, ipv4: 10.50.0.0/24}
views:
  - {id: l3, title: L3, layers: [logical]}
"""


def _graph(tmp_path, text):
    p = tmp_path / "n.yaml"
    p.write_text(text, encoding="utf-8")
    doc = load_document(p)
    return resolve_view(doc, doc.views[0])


def test_band_label_avoids_edge_label(tmp_path):
    graph = _graph(tmp_path, OSPF_P2P)
    layout = layout_view(graph)
    edge_boxes = [r.label_box for r in layout.routed if r.label_box and r.edge.label]
    assert edge_boxes
    svg = render_svg(graph)
    m = re.search(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)" rx="4" '
                  r'fill="#ffffff" fill-opacity="0.85"/><text[^>]*>OSPF Area 0<', svg)
    assert m, "帯の名前が描かれていない"
    x, y, w, h = (float(v) for v in m.groups())
    for ex, ey, ew, eh in edge_boxes:
        assert not (x < ex + ew and ex < x + w and y < ey + eh and ey < y + h), "帯の名前が線のラベルに重なる"


def test_site_label_drawn_over_lines(tmp_path):
    svg = render_svg(_graph(tmp_path, OSPF_P2P))
    site = svg.index(">本社</text>")
    assert svg.rfind("<polyline", 0, site) != -1 or svg.rfind("<line", 0, site) != -1
    assert 'paint-order="stroke"' in svg[svg.rfind("<text", 0, site):site]


def test_router_behind_fw_pair_is_below_segment(tmp_path):
    graph = _graph(tmp_path, FW_PAIR)
    seg_edges = {(e.src, e.dst) for e in graph.edges if e.type == "segment"}
    assert ("seg__dmz", "srv-rt") in seg_edges
    assert ("fw-a", "seg__dmz") in seg_edges and ("fw-b", "seg__dmz") in seg_edges
    layout = layout_view(graph)
    assert layout.placed["srv-rt"].y > layout.placed["fw-a"].y
