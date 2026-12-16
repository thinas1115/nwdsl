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


def test_segment_shows_vip_and_active():
    graph = _logical(load_document(LAN))
    label = _seg(graph, "hq-server").label.split("\n")
    assert "VIP 10.1.10.1 (HSRP)" in label
    assert "Active: hq-core01" in label


def test_standby_line_is_dashed():
    graph = _logical(load_document(LAN))
    gw = {(e.src, e.dst): e.backup for e in graph.edges if e.type == "segment"}
    assert gw[("hq-core01", "seg__hq-server")] is False
    assert gw[("hq-core02", "seg__hq-server")] is True
    svg = render_svg(graph)
    assert 'stroke="#0f766e" stroke-width="1.5" opacity="1.0" stroke-dasharray="6 4"' in svg
    assert "GW 冗長の Standby" in svg


def test_frozen_engines_drop_fhrp():
    graph = frozen_view(_logical(load_document(LAN)))
    assert "VIP" not in _seg(graph, "hq-server").label
    assert not any(e.backup for e in graph.edges)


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
