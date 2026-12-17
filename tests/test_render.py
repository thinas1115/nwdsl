"""ビュー解決とD2/Mermaidシリアライザのテスト。"""

from pathlib import Path

import pytest

from nwdsl.graph import resolve_view
from nwdsl.loader import load_document
from nwdsl.render_d2 import render_d2
from nwdsl.render_mermaid import render_mermaid

SAMPLE = Path(__file__).parent.parent / "examples" / "sample-corp" / "network.yaml"


@pytest.fixture(scope="module")
def doc():
    return load_document(SAMPLE)


def _view(doc, view_id):
    return next(v for v in doc.views if v.id == view_id)


def test_physical_all_has_all_devices_and_clouds(doc):
    g = resolve_view(doc, _view(doc, "physical-all"))
    ids = {n.id for n in g.nodes}
    assert {"hq-rt01", "hq-rt02", "hq-sw01", "hq-srv01", "hq-srv02", "hq-srv03",
            "osk-rt01", "osk-sw01", "ngy-rt01", "ngy-sw01", "ipvpn", "internet"} == ids
    assert len(g.groups) == 3
    # 物理図に logical / tunnel は含まれない
    assert all(e.type in ("lan-cable", "wan-circuit") for e in g.edges)


def test_collapse_sites_folds_devices(doc):
    g = resolve_view(doc, _view(doc, "wan-overview"))
    kinds = {n.kind for n in g.nodes}
    assert kinds == {"site", "cloud"}
    # 拠点内で閉じる lan-cable 由来のエッジは存在しない (layersにも含まれない)
    assert len([e for e in g.edges if e.type == "wan-circuit"]) == 5
    # 本社-大阪の IPsec トンネルは別の線にせず、通っているインターネット回線に載せる
    assert not [e for e in g.edges if e.type == "tunnel"]
    carriers = {frozenset((e.src, e.dst)) for e in g.edges if e.tunnels}
    assert carriers == {frozenset(("cloud__internet", "site__hq")),
                        frozenset(("cloud__internet", "site__osk"))}
    assert g.tunnels == ["IPsec バックアップVPN：本社 ⇄ 大阪支店"]


def test_tunnel_without_carrier_circuit_reaches_end_through_cloud():
    """終端側 (AWS) に自社契約の回線が無くても、管は雲を通って終端まで描く。"""
    d = load_document(SAMPLE.parent.parent / "hq-dc-cloud" / "network.yaml")
    g = resolve_view(d, _view(d, "overview"))
    assert [frozenset((e.src, e.dst)) for e in g.edges if e.type == "tunnel"] == [
        frozenset(("cloud__internet", "site__aws"))]
    assert [frozenset((e.src, e.dst)) for e in g.edges if e.tunnels and e.type != "tunnel"] == [
        frozenset(("cloud__internet", "site__dc"))]
    p = resolve_view(d, _view(d, "path-dx-fail"))
    lone = [e for e in p.edges if e.type == "tunnel"]
    assert [frozenset((e.src, e.dst)) for e in lone] == [frozenset(("internet", "aws-vgw01"))]
    assert lone[0].emphasis == "path"


def test_tube_drawn_in_builtin_svg_and_d2(doc):
    from nwdsl.render_svg import render_svg, TUBE_FILL
    g = resolve_view(doc, _view(doc, "wan-overview"))
    svg = render_svg(g)
    assert svg.count(f'stroke="{TUBE_FILL}"') >= 3  # 回線2本 + 凡例
    assert "IPsec バックアップVPN：本社 ⇄ 大阪支店" in svg
    d2 = render_d2(g)
    assert d2.count("class: edge-tunnel") == 4  # 回線2本 × (雲–ラベル, ラベル–拠点)
    assert "▬▬ IPsec バックアップVPN：本社 ⇄ 大阪支店" in d2


def test_include_sites_filters_and_keeps_clouds(doc):
    g = resolve_view(doc, _view(doc, "hq-physical"))
    ids = {n.id for n in g.nodes}
    assert "osk-rt01" not in ids and "ngy-rt01" not in ids
    assert {"hq-rt01", "hq-rt02", "hq-sw01", "hq-srv01", "hq-srv02", "hq-srv03",
            "ipvpn", "internet"} == ids


def test_cross_boundary_link_shows_external_device(doc):
    # 本社のみのビューに tunnel レイヤを足すと、対向の osk-rt01 が境界ノードになる
    view = _view(doc, "hq-physical").model_copy(
        update={"layers": ["lan-cable", "wan-circuit", "tunnel"]})
    g = resolve_view(doc, view)
    ext = [n for n in g.nodes if n.kind == "external-device"]
    assert len(ext) == 1 and ext[0].id == "osk-rt01"
    assert "大阪支店" in ext[0].label


def test_wan_circuit_edge_label_format(doc):
    g = resolve_view(doc, _view(doc, "physical-all"))
    wan = [e for e in g.edges if e.type == "wan-circuit"]
    labeled = next(e for e in wan if "IP-VPN" in (e.label or "") and "100M" in e.label)
    line1, line2 = labeled.label.split("\n")
    assert "\n" not in line1          # 回線情報は1行
    assert line2 == "(Gi0/0/0)"       # 2行目に機器側IF


def test_edges_oriented_wan_to_lan(doc):
    """全エッジがWAN側→LAN側に向き付けされる (ADR-0005)。"""
    g = resolve_view(doc, _view(doc, "physical-all"))
    # クラウドが端点のエッジは必ずクラウドが src
    for e in g.edges:
        if e.dst in ("ipvpn", "internet"):
            raise AssertionError(f"cloud must be src: {e.src} -- {e.dst}")
    # LAN配線はルーター(WAN距離1)が src、スイッチ(距離2)が dst
    lan = [e for e in g.edges if e.type == "lan-cable"]
    assert ("hq-rt01", "hq-sw01") in [(e.src, e.dst) for e in lan]
    # LAN配線のIF名は両端の機器側小ラベルに分散配置される
    rt_sw = next(e for e in lan if (e.src, e.dst) == ("hq-rt01", "hq-sw01"))
    assert rt_sw.src_label == "Gi0/0/1" and rt_sw.dst_label == "Gi1/0/1"
    # WAN回線のIF名は中央ラベルの2行目 (端点ラベルは使わない)
    wan = next(e for e in g.edges if e.src == "ipvpn" and e.dst == "hq-rt01")
    assert "(Gi0/0/0)" in wan.label
    assert wan.src_label is None and wan.dst_label is None


def test_orientation_fallback_without_clouds(doc):
    """tunnel レイヤのみのビューでも、via: internet がクラウドを持ち込み
    クラウド起点で向き付けされる。"""
    g = resolve_view(doc, _view(doc, "logical-all"))
    tunnel_pairs = {(e.src, e.dst) for e in g.edges if e.type == "tunnel"}
    assert tunnel_pairs == {("internet", "hq-rt02"), ("internet", "osk-rt01")}


def test_d2_output_structure(doc):
    out = render_d2(resolve_view(doc, _view(doc, "physical-all")))
    assert "direction: down" in out
    assert "label.near: outside-top-left" in out  # 拠点タイトルを線の通り道から退避
    assert 's_hq: "本社"' in out
    assert "class: edge-wan-circuit" in out
    assert "shape: cloud" in out
    assert "source-arrowhead.label" in out or "target-arrowhead.label" in out
    # D2のキーに使えない文字が残っていないこと (ラベル・クラス定義以外の行頭キー)
    for line in out.splitlines():
        if "--" in line and "style" not in line:
            key = line.split(" -- ")[0].strip()
            assert all(c.isalnum() or c in "._" for c in key), key


def test_mermaid_output_structure(doc):
    out = render_mermaid(resolve_view(doc, _view(doc, "wan-overview")))
    assert out.startswith("flowchart TB")
    assert 'site__hq["本社"]' in out
    assert "linkStyle" in out and "stroke:#1a73e8" in out
    assert "((" in out  # cloud ノード
    # エッジ数と linkStyle の index 整合
    edge_lines = [l for l in out.splitlines() if " --- " in l or " ---|" in l]
    max_idx = max(int(i) for l in out.splitlines() if l.strip().startswith("linkStyle")
                  for i in l.strip().split()[1].split(","))
    assert max_idx == len(edge_lines) - 1


def test_all_views_render_without_error(doc):
    for view in doc.views:
        g = resolve_view(doc, view)
        assert render_d2(g) and render_mermaid(g)


def test_path_view_overlay(doc):
    g = resolve_view(doc, _view(doc, "path-ipvpn-fail"))
    nodes = {n.id: n for n in g.nodes}
    # 障害コンポーネントは failed、経路外は dim、経路上は通常
    assert nodes["ipvpn"].emphasis == "failed"
    assert nodes["internet"].emphasis is None       # バックアップ経路上のクラウドなので淡色化しない
    assert nodes["hq-rt01"].emphasis is None        # fallback経路上は淡色化しない
    assert nodes["hq-rt02"].emphasis is None
    # 経路エッジ: ホップ順に directed + seq (internet クラウドを経由する2区間を含む)。
    # src/dst はレイアウトの向き付け(ADR-0005)を維持するため、ホップの進行方向と
    # 逆向きになる区間があってもここでは入れ替えず、矢印だけを src 側に付ける (reverse_arrow)
    path_edges = sorted((e for e in g.edges if e.emphasis == "path"), key=lambda e: e.seq)
    assert [(e.src, e.dst) for e in path_edges] == [
        ("hq-rt02", "hq-sw01"), ("internet", "hq-rt02"),
        ("internet", "osk-rt01"), ("osk-rt01", "osk-sw01")]
    assert all(e.directed for e in path_edges)
    # hq-sw01→hq-rt02→internet は下から上へ進むので矢印は src 側
    assert [e.reverse_arrow for e in path_edges] == [True, True, False, False]
    assert "HSRP" in path_edges[0].label
    # 無効化された正常経路 (fallback_of) は disabled
    assert any(e.emphasis == "disabled" for e in g.edges)
    # 障害回線のエッジは failed
    assert any(e.emphasis == "affected" and e.circuit == "cct-ipvpn-hq" for e in g.edges)


def test_l3_hides_unused_interface_address():
    """linkにもsegmentにも使われていないIFのアドレスはL3表示に出さない。"""
    from nwdsl.model import Document
    raw = {
        "nwdsl": "0.1", "network": {"name": "t"},
        "sites": [{"id": "s1", "name": "S1"}],
        "devices": [
            {"id": "r1", "site": "s1", "role": "router", "interfaces": [
                {"name": "ge0", "ipv4": "10.0.0.1/30"},          # link使用 → 表示
                {"name": "ge9", "ipv4": "192.168.99.1/24"},      # 未使用 → 非表示
            ]},
            {"id": "r2", "site": "s1", "role": "router",
             "interfaces": [{"name": "ge0", "ipv4": "10.0.0.2/30"}]},
        ],
        "links": [{"type": "logical", "endpoints": ["r1:ge0", "r2:ge0"]}],
        "views": [{"id": "v", "title": "t", "layers": ["logical"]}],
    }
    d = Document.model_validate(raw)
    g = resolve_view(d, d.views[0])
    label = next(n for n in g.nodes if n.id == "r1").label
    assert "ge0: 10.0.0.1/30" in label
    assert "192.168.99.1" not in label


def test_logical_view_shows_l3_info(doc):
    """logicalレイヤを含むビューでは view モードのL3表示が自動有効になる。"""
    g = resolve_view(doc, _view(doc, "logical-all"))
    nodes = {n.id: n for n in g.nodes}
    # 既定 (view): このビューに現れる接続のIFのみ → トンネルIFは表示
    assert "Tunnel0: 172.31.0.1/30" in nodes["hq-rt02"].label
    # ビューに現れないWAN/LAN物理IFのアドレスは出さない
    assert "Gi0/0/1" not in nodes["hq-rt01"].label
    assert nodes["seg__hq-server"].kind == "segment"          # セグメントノード
    assert "VLAN 10 / 10.1.10.0/24" in nodes["seg__hq-server"].label
    seg_edges = [e for e in g.edges if e.type == "segment"]
    assert ("hq-sw01", "seg__hq-server") in [(e.src, e.dst) for e in seg_edges]
    # 物理ビューではL3は出ない (既定)
    g2 = resolve_view(doc, _view(doc, "physical-all"))
    assert all(n.kind != "segment" for n in g2.nodes)


def test_via_routes_logical_through_cloud(doc):
    """via指定のBGPピアは網の雲を通して2分割で描かれる。"""
    g = resolve_view(doc, _view(doc, "logical-all"))
    assert "ipvpn" in {n.id for n in g.nodes}       # 論理図にも網が現れる
    logical = [e for e in g.edges if e.type == "peer-via"]
    pairs = {frozenset((e.src, e.dst)) for e in logical}
    assert frozenset(("hq-rt01", "ipvpn")) in pairs
    assert frozenset(("ipvpn", "osk-rt01")) in pairs
    # 論理だけの図では、各機器から網へ緑の破線を1本ずつ (プロトコル名と WAN 側 IF 付き)。
    # 拠点同士を直接結ぶ線は足さない
    assert all(e.label == "BGP" for e in logical)
    assert {e.src_label or e.dst_label for e in logical} >= {"Gi0/0/0"}
    assert not [e for e in g.edges if e.type == "peering"]
    # 同じ雲へ向かう同一機器の線は1本にまとまる (hq-rt01 は大阪・名古屋の2ピア)
    assert len([e for e in logical if frozenset((e.src, e.dst)) == frozenset(("hq-rt01", "ipvpn"))]) == 1


def test_domains_coloring_and_legend():
    """domain指定: 個別ラベル抑制・凡例・色分け・面塗りが各レンダラに出る。"""
    from nwdsl.loader import load_document as _load_doc
    d = _load_doc(Path(__file__).parent.parent / "examples" / "scale-50" / "network.yaml")
    view = next(v for v in d.views if v.id == "logical-all")
    g = resolve_view(d, view)
    assert {"area0", "area1", "area2"} <= set(g.domains)
    area1_edges = [e for e in g.edges if e.domain == "area1"]
    assert area1_edges and all(e.label is None for e in area1_edges)  # ラベル抑制
    d2 = render_d2(g)
    assert "凡例" in d2 and "OSPF Area 1" in d2
    svg_out = __import__("nwdsl.render_svg", fromlist=["render_svg"]).render_svg(g)
    assert 'class="domain-band"' in svg_out   # エリアに入る線に沿った帯
    assert "凡例" in svg_out
    mmd = render_mermaid(g)
    assert "legend" in mmd and "classDef dom0" in mmd


def test_tunnel_only_view_gets_auto_l3():
    """静的経路構成 (logicalなし・tunnelのみ) の論理図でもL3が自動表示される。"""
    from nwdsl.loader import load_document as _load_doc
    d = _load_doc(Path(__file__).parent.parent / "examples" / "two-site-ipsec"
                  / "network.yaml")
    view = next(v for v in d.views if v.id == "logical-all")
    g = resolve_view(d, view)
    nodes = {n.id: n for n in g.nodes}
    assert "tunnel1: 172.16.0.1/30" in nodes["tk-rt01"].label
    assert nodes["seg__tk-lan"].kind == "segment"


def test_show_l3_modes(doc):
    """show_l3: used / all で表示範囲を切り替えられる。"""
    base = _view(doc, "logical-all")
    g_used = resolve_view(doc, base.model_copy(update={"show_l3": "used"}))
    label = next(n for n in g_used.nodes if n.id == "hq-rt01").label
    assert "Gi0/0/1: 10.1.0.2/24" in label      # 使用中IFまで拡大
    g_all = resolve_view(doc, base.model_copy(update={"show_l3": "all"}))
    label_all = next(n for n in g_all.nodes if n.id == "hq-rt01").label
    assert "Gi0/0/0: 172.16.255.1/30" in label_all
    g_off = resolve_view(doc, base.model_copy(update={"show_l3": False}))
    assert all(n.kind != "segment" for n in g_off.nodes)


def test_parallel_lan_cables_bundled():
    """LAG等の平行リンクは1本に束ねて ×N 表示になる。"""
    from nwdsl.model import Document
    raw = {
        "nwdsl": "0.1", "network": {"name": "t"},
        "sites": [{"id": "dc", "name": "DC"}],
        "devices": [
            {"id": "a", "site": "dc", "role": "l3switch",
             "interfaces": [{"name": f"e{i}"} for i in range(1, 5)]},
            {"id": "b", "site": "dc", "role": "l3switch",
             "interfaces": [{"name": f"e{i}"} for i in range(1, 5)]},
        ],
        "links": [{"type": "lan-cable", "endpoints": [f"a:e{i}", f"b:e{i}"]}
                  for i in range(1, 5)],
        "views": [{"id": "v", "title": "t", "layers": ["lan-cable"]}],
    }
    d = Document.model_validate(raw)
    g = resolve_view(d, d.views[0])
    assert len(g.edges) == 1
    assert g.edges[0].label == "×4"
    # メンバーのIF名は端点ごとに列挙される
    assert g.edges[0].src_label == "e1,e2,e3,e4"


def test_join_ports_compresses_common_prefix():
    from nwdsl.graph import _join_ports
    assert _join_ports(["Gi0/23", "Gi0/24"]) == "Gi0/23,24"
    assert _join_ports(["Gi1/0/5", "Te1/1/1"]) == "Gi1/0/5,Te1/1/1"
    assert _join_ports(["Gi0/1", None]) is None


def test_path_arrows_follow_hop_direction(doc):
    """下から上へ進むホップも、矢印は進行方向 (次のホップ側) に付く。"""
    from nwdsl.render_svg import render_svg
    g = resolve_view(doc, _view(doc, "path-normal"))
    first = next(e for e in g.edges if e.seq == 1)   # hq-sw01 → hq-rt01
    assert (first.src, first.dst) == ("hq-rt01", "hq-sw01") and first.reverse_arrow
    svg = render_svg(g)
    assert svg.count('marker-start="url(#arrow-c5221f)"') == 2   # ①② (上向き)
    assert svg.count('marker-end="url(#arrow-c5221f)"') == 2     # ③④ (下向き)
    d2 = render_d2(g)
    assert "s_hq.n_hq_rt01 <- s_hq.n_hq_sw01" in d2
    assert "n_ipvpn <- lbl_" in d2
    mmd = render_mermaid(g)
    assert "hq_rt01 -->" not in mmd and "ipvpn -->|\"②" not in mmd  # Mermaid は逆向き矢印を付けない
    assert "osk_rt01 -->|\"④\"| osk_sw01" in mmd


def test_path_view_d2_output(doc):
    out = render_d2(resolve_view(doc, _view(doc, "path-ipvpn-fail")))
    assert "style.animated: true" in out
    assert " -> " in out          # 経路は矢印付き
    assert "✕障害" in out          # 障害ラベル
    assert "style.opacity: 0.3" in out  # 淡色化ノード


def test_routing_shown_by_domains_not_device_tags(doc):
    """ルーティングは範囲 (domains) で示し、機器にプロトコル名の札は付けない。"""
    from nwdsl.render_svg import render_svg
    g = resolve_view(doc, _view(doc, "logical-all"))
    svg = render_svg(g)
    assert "BGP AS 65002" in svg                    # 範囲の表示名で示す
    assert 'stroke-dasharray="3 3"' not in svg      # 緑の点線 (回線のような線) は無い
    d2 = render_d2(g)
    assert "〔BGP AS 65002〕" in d2 and "〔BGP〕" not in d2  # D2 は範囲を機器名の下に添える (札は無い)
    assert "〔BGP〕" not in render_mermaid(g)
    assert '-- ngy.n_ngy_rt01: "BGP"' in d2 or 'n_ngy_rt01 -- ' in d2  # 網から機器へのネイバーの線
    # 回線と同じ図では、網経由のネイバーは拠点同士の両矢印で描く (回線の線と区別する)
    go = resolve_view(doc, _view(doc, "path-normal"))
    assert {frozenset((e.src, e.dst)) for e in go.edges if e.type == "peering"}


def test_domain_members_are_enclosed_in_logical_views_only():
    """BGP AS のような機器単位のドメイン (members) は論理図で囲み、物理図・経路図には出さない。"""
    from nwdsl.render_svg import render_svg
    d = load_document(SAMPLE)
    g = resolve_view(d, _view(d, "logical-all"))
    assert g.domain_members["as-hq"] == ["hq-rt01", "hq-rt02"]
    assert g.domain_members["as-ipvpn"] == ["ipvpn"]
    assert "BGP AS 65001" in render_svg(g)
    assert "〔BGP AS 65001〕" in render_d2(g) and "〔BGP AS 65001〕" in render_mermaid(g)
    for vid in ("physical-all", "wan-overview", "path-normal"):
        assert not resolve_view(d, _view(d, vid)).domain_members


def test_protocol_domains_drawn_as_ranges():
    """EIGRP / IS-IS / RIP なども同じ範囲 (帯・囲み) で描ける。"""
    d = load_document(SAMPLE.parent.parent / "routing-domains" / "network.yaml")
    g = resolve_view(d, _view(d, "logical-all"))
    assert {e.domain for e in g.edges if e.domain} >= {"ospf-hq", "eigrp-br", "isis-dc"}
    # IF 単位の所属 ("機器:IF") は、その IF の線に沿って塗る
    assert g.domain_ifs["rip-lab"] == [("lab-rt01", "lan1")]
    # ネイバー関係は L3 の線とは別のピアリングの線 (プロトコル名付き) で示す
    peers = {frozenset((e.src, e.dst)): e.label for e in g.edges if e.type == "peer-via"}
    assert peers[frozenset(("lab-rt01", "ipvpn"))] == "BGP"
    assert set(g.domains) == {"ospf-hq", "eigrp-br", "isis-dc", "rip-lab", "as-carrier"}
    h = load_document(SAMPLE.parent.parent / "hq-dc-cloud" / "network.yaml")
    gh = resolve_view(h, _view(h, "logical-all"))
    assert gh.domain_members["as-aws"] == ["aws-vgw01"]
    # WAN 側 IF は回線から補い、IF 名と IP を消さない
    assert "Gi0/0/0: 10.255.0.1/29" in {n.id: n.label for n in gh.nodes}["hq-rt01"]


def test_peering_via_cloud_one_line_per_device():
    """論理だけの図では、網経由のネイバーは各機器から網へ1本ずつ (ハブ&スポークでも交差しない)"""
    import re
    from nwdsl.render_svg import render_svg
    d = load_document(SAMPLE.parent.parent / "branch-20" / "network.yaml")
    g = resolve_view(d, _view(d, "logical-overview"))
    assert not [e for e in g.edges if e.type in ("peering", "logical")]
    via = [e for e in g.edges if e.type == "peer-via"]
    assert len(via) == 20  # 20 拠点 → 網へ 1 本ずつ
    svg = render_svg(g)
    assert len(re.findall(r'fill="#188038"[^>]*>BGP</text>', svg)) == 20
