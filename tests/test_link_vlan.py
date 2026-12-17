"""links[].vlan (配線の access / trunk VLAN) の検証。"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from nwdsl.graph import frozen_view, resolve_view
from nwdsl.loader import load_document
from nwdsl.model import LinkVlan, vlan_label
from nwdsl.render_svg import render_svg
from nwdsl.tables import render_tables
from nwdsl.validate import validate_document

ROOT = Path(__file__).resolve().parents[1]
LAN = ROOT / "examples" / "complex-lan" / "network.yaml"


def _view(doc, vid):
    return resolve_view(doc, next(v for v in doc.views if v.id == vid))


def test_label_format():
    assert vlan_label(LinkVlan(mode="trunk", vlans="10,20", native=999)) == "Trunk VLAN 10,20 / native 999"
    assert vlan_label(LinkVlan(mode="trunk", vlans="all")) == "Trunk VLAN all"
    assert vlan_label(LinkVlan(mode="access", vlans="10")) == "Access VLAN 10"


@pytest.mark.parametrize("kw", [dict(mode="access", vlans="10,20"),
                                dict(mode="access", vlans="10", native=1),
                                dict(mode="trunk", vlans="10-x"),
                                dict(mode="trunk", vlans="5000")])
def test_invalid(kw):
    with pytest.raises(ValidationError):
        LinkVlan(**kw)


def test_physical_view_only_marks_trunk():
    graph = _view(load_document(LAN), "hq-physical")
    e = next(e for e in graph.edges if {e.src, e.dst} == {"hq-core01", "hq-dist01"})
    assert e.vlan_note == "Trunk"
    srv = next(e for e in graph.edges if {e.src, e.dst} == {"hq-srv-sw01", "hq-srv01"})
    assert srv.vlan_note is None  # access は物理図では書かない
    assert "native" not in render_svg(graph)


def test_l2_view_puts_vlans_above_lower_port():
    graph = _view(load_document(LAN), "hq-l2")
    e = next(e for e in graph.edges if {e.src, e.dst} == {"hq-core01", "hq-dist01"})
    assert e.vlan_note == "Trunk VLAN 10,20 / native 999"
    assert e.label is None  # 線の中ほどには書かない (他の線と重ならないよう IF 名の上に置く)
    svg = render_svg(graph)
    assert ">Trunk VLAN 10,20 / native 999<" in svg and ">Access VLAN 10<" in svg


def test_frozen_engines_ignore_vlan():
    from nwdsl.render_d2 import render_d2
    d2 = render_d2(_view(load_document(LAN), "hq-l2"))
    assert "Trunk" not in d2


def test_vlan_only_on_lan_cable():
    doc = load_document(LAN)
    wan = next(l for l in doc.links if l.type == "wan-circuit")
    wan.vlan = LinkVlan(mode="access", vlans="10")
    assert "link.vlan-forbidden" in {i.code for i in validate_document(doc)}


def test_links_table_has_vlan_column_only_when_used():
    assert "| VLAN |" in render_tables(load_document(LAN), ["links"])
    assert "| VLAN |" not in render_tables(
        load_document(ROOT / "examples" / "sample-corp" / "network.yaml"), ["links"])


def test_vlan_ids_expand_and_limit():
    from nwdsl.graph import vlan_ids
    assert vlan_ids("10,20") == [10, 20]
    assert vlan_ids("100-102,10") == [10, 100, 101, 102]
    assert vlan_ids("all") == []            # 全許可は色分けしない (文字だけ)
    assert vlan_ids("100-110") == []        # 多すぎる並びも色分けしない


L2REF = ROOT / "docs" / "reference" / "links" / "network.yaml"


def test_l2_view_colors_vlans_and_drops_physical_details():
    from nwdsl.graph import l2_svg_view
    doc = load_document(L2REF)
    raw = _view(doc, "l2")
    g = l2_svg_view(raw)
    cables = [e for e in g.edges if e.type == "lan-cable"]
    assert all(e.label is None for e in cables)          # 速度・媒体は物理図だけ
    po = [e for e in cables if e.src_label == "Po1"]
    assert len(po) == 1 and po[0].lag is None             # LAG は1本の Port-channel として描く
    assert po[0].vlans == [10, 20, 30]
    assert g.vlans == {10: "VLAN 10 サーバ", 20: "VLAN 20 社員", 30: "VLAN 30 無線ゲスト"}
    core = next(n for n in g.nodes if n.id == "core01")
    assert "Vlan10: 10.1.10.2/24" in core.label           # SVI を箱に出す
    svg = render_svg(raw)
    assert "VLAN 20 社員" in svg and "#e8710a" in svg       # 凡例と VLAN の色
    # D2/Mermaid は凍結: 速度・媒体・LAG・SVI の行は従来どおり
    fz = frozen_view(raw)
    assert any(e.label and "10G" in e.label for e in fz.edges if e.type == "lan-cable")
    assert "Vlan10" not in next(n for n in fz.nodes if n.id == "core01").label


def test_physical_view_keeps_speed_and_lag():
    doc = load_document(L2REF)
    g = _view(doc, "physical")
    cables = [e for e in g.edges if e.type == "lan-cable"]
    assert any(e.label and "10G" in e.label for e in cables)
    assert any(e.lag == "Po1" for e in cables)
    assert all(not e.vlans for e in cables) and not g.vlans
