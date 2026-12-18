"""IF 単位のドメイン (OSPF エリア) で、機器ごと入る機器を面で囲み、WAN 区間は帯にする。"""

from nwdsl.graph import resolve_view
from nwdsl.loader import load_document
from nwdsl.render_svg import render_svg

TWO_SITES = """
nwdsl: "0.1"
network: {name: t}
sites: [{id: hq, name: 本社}, {id: br, name: 名古屋拠点}]
clouds: [{id: wan, name: 広域イーサネット網}]
devices:
  - {id: rt1, site: hq, role: router, interfaces: [{name: Gi0/1, ipv4: 10.0.0.1/24}, {name: Gi0/2, ipv4: 10.254.1.1/30}]}
  - {id: rt3, site: hq, role: router, interfaces: [{name: Gi0/1, ipv4: 10.0.0.3/24}]}
  - {id: br2, site: br, role: router, interfaces: [{name: Gi0/2, ipv4: 10.254.1.2/30}, {name: Gi0/3, ipv4: 10.9.0.1/30}]}
  - {id: br9, site: br, role: router, interfaces: [{name: Gi0/0, ipv4: 10.9.0.2/30}]}
domains:
  - {id: area0, name: OSPF Area 0, protocol: ospf, members: ["rt1:Gi0/1", "rt1:Gi0/2", "rt3:Gi0/1", "br2:Gi0/2"]}
links:
  - {type: logical, endpoints: ["rt1:Gi0/2", "br2:Gi0/2"], via: wan, description: "隣接 (EXSTART で停止)"}
  - {type: logical, endpoints: ["rt1:Gi0/1", "rt3:Gi0/1"], description: "隣接 (FULL)"}
  - {type: logical, endpoints: ["br2:Gi0/3", "br9:Gi0/0"], description: "EIGRP"}
views:
  - {id: l3, title: L3, layers: [logical]}
"""


def _svg(tmp_path):
    p = tmp_path / "n.yaml"
    p.write_text(TWO_SITES, encoding="utf-8")
    doc = load_document(p)
    return render_svg(resolve_view(doc, doc.views[0]))


def test_devices_fully_in_area_are_hulled_and_wan_is_banded(tmp_path):
    svg = _svg(tmp_path)
    # 本社の rt1・rt3 は全 IF がエリア内なので面で囲む (br2 は別プロトコルの IF があるので囲まない)
    assert svg.count('class="domain-hull"') == 1
    # WAN 区間 (rt1 → 網、網 → br2) は帯。本社の中の rt1 - rt3 は面に入るので帯にしない
    band = svg[svg.index('class="domain-band"'):]
    band = band[:band.index("</g>")]
    assert band.count("<polyline") == 2


def test_area_name_once_per_diagram(tmp_path):
    svg = _svg(tmp_path)
    assert svg.count(">OSPF Area 0</text>") == 2  # 図の中に 1 つ + 凡例


def test_split_hulls_carry_one_name(tmp_path):
    text = (TWO_SITES.replace('  - {type: logical, endpoints: ["br2:Gi0/3", "br9:Gi0/0"], description: "EIGRP"}\n', "")
            .replace('  - {id: br9, site: br, role: router, interfaces: [{name: Gi0/0, ipv4: 10.9.0.2/30}]}\n', ""))
    p = tmp_path / "n.yaml"
    p.write_text(text, encoding="utf-8")
    doc = load_document(p)
    svg = render_svg(resolve_view(doc, doc.views[0]))
    assert svg.count('class="domain-hull"') == 2  # 本社と名古屋拠点で分かれる
    assert svg.count(">OSPF Area 0</text>") == 2  # 名前は図に 1 つ + 凡例
