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
