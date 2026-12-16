"""devices[].interfaces[].fhrp (ゲートウェイ冗長 HSRP / VRRP) の検証。"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from nwdsl.graph import frozen_view, resolve_view
from nwdsl.loader import load_document
from nwdsl.model import Fhrp
from nwdsl.render_svg import render_svg
from nwdsl.tables import render_tables
from nwdsl.validate import validate_document

ROOT = Path(__file__).resolve().parents[1]
LAN = ROOT / "examples" / "complex-lan" / "network.yaml"


def _logical(doc):
    return resolve_view(doc, next(v for v in doc.views if v.id == "logical-all"))


def _seg(graph, sid):
    return next(n for n in graph.nodes if n.id == f"seg__{sid}")


def test_vip_must_be_address():
    with pytest.raises(ValidationError):
        Fhrp(protocol="hsrp", vip="10.1.10.0/24", role="active")


def test_gateway_ifs_meet_at_virtual_gateway():
    graph = _logical(load_document(LAN))
    vip = next(n for n in graph.nodes if n.kind == "vip" and "10.1.10.1" in n.label)
    assert vip.label == "VIP 10.1.10.1\nHSRP 10"
    into = {e.src: e for e in graph.edges if e.dst == vip.id}
    assert (into["hq-core01"].src_label, into["hq-core01"].src_note) == ("Vlan10", ".2 Active Pri 110")
    assert (into["hq-core02"].src_label, into["hq-core02"].src_note) == ("Vlan10", ".3 Standby Pri 100")
    # 仮想ゲートウェイからセグメントへ1本。GW からセグメントへの直結は無い
    assert [e.dst for e in graph.edges if e.src == vip.id] == ["seg__hq-server"]
    assert not any(e.src == "hq-core01" and e.dst == "seg__hq-server" for e in graph.edges)
    assert "VIP" not in _seg(graph, "hq-server").label


def test_svg_draws_virtual_gateway():
    svg = render_svg(_logical(load_document(LAN)))
    assert ">VIP 10.1.10.1<" in svg and ">HSRP 10<" in svg
    assert ">.3 Standby Pri 100<" in svg
    assert "GW 冗長の仮想ゲートウェイ (VIP)" in svg


def test_vrrp_roles_are_master_backup():
    from nwdsl.graph import fhrp_role_label
    assert fhrp_role_label(Fhrp(protocol="vrrp", vip="10.0.0.1", role="active")) == "Master"
    assert fhrp_role_label(Fhrp(protocol="vrrp", vip="10.0.0.1", role="standby")) == "Backup"


def test_frozen_engines_ignore_fhrp():
    from nwdsl.render_d2 import render_d2
    graph = frozen_view(_logical(load_document(LAN)))
    assert not any(n.kind == "vip" for n in graph.nodes)
    assert any(e.src == "hq-core02" and e.dst == "seg__hq-server" for e in graph.edges)
    d2 = render_d2(_logical(load_document(LAN)))
    assert "VIP" not in d2 and "Standby" not in d2


def test_validate_subnet_and_active_count():
    doc = load_document(LAN)
    core02 = next(d for d in doc.devices if d.id == "hq-core02")
    vlan10 = next(i for i in core02.interfaces if i.name == "Vlan10")
    vlan10.fhrp = Fhrp(protocol="hsrp", vip="10.1.10.1", role="active")
    codes = {i.code for i in validate_document(doc)}
    assert "fhrp.active-count" in codes
    vlan10.fhrp = Fhrp(protocol="hsrp", vip="10.9.9.1", role="standby")
    codes = {i.code for i in validate_document(doc)}
    assert "fhrp.vip-subnet" in codes


def test_table_only_when_present():
    assert "ゲートウェイ冗長一覧" in render_tables(load_document(LAN))
    assert "ゲートウェイ冗長一覧" not in render_tables(
        load_document(ROOT / "examples" / "sample-corp" / "network.yaml"))
