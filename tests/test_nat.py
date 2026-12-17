"""NAT (interfaces[].nat / devices[].nat_rules) の検証。"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from nwdsl.graph import frozen_view, resolve_view
from nwdsl.loader import load_document
from nwdsl.model import NatRule
from nwdsl.render_svg import NAT_COLOR, render_svg
from nwdsl.tables import render_tables
from nwdsl.validate import validate_document

ROOT = Path(__file__).resolve().parents[1]
CORP = ROOT / "examples" / "sample-corp" / "network.yaml"


def _view(doc, vid):
    return resolve_view(doc, next(v for v in doc.views if v.id == vid))


def _node(graph, nid):
    return next(n for n in graph.nodes if n.id == nid)


def test_outside_must_be_address():
    with pytest.raises(ValidationError):
        NatRule(type="pat", inside="10.1.0.0/16", outside="wan")


def test_logical_marks_boundary_ifs_and_draws_table():
    graph = _view(load_document(CORP), "logical-all")
    node = _node(graph, "hq-rt02")
    assert node.nat_ifs == {"Gi0/0/0": "outside", "Gi0/0/1": "inside"}
    assert node.nat_table == [("PAT", "10.1.0.0/16", "203.0.113.10:動的 (Gi0/0/0)"),
                              ("転送 (TCP)", "10.1.10.5:443", "203.0.113.11:443")]
    assert "PAT" not in node.label  # 箱には文字を足さない (変換表に書く)
    svg = render_svg(graph)
    assert "NAT 変換 (hq-rt02)" in svg
    assert f'<tspan fill="{NAT_COLOR}" font-weight="700"> outside</tspan>' in svg


def test_not_in_path_or_physical_views():
    doc = load_document(CORP)
    for vid in ("physical-all", "path-normal", "path-ipvpn-fail"):
        graph = _view(doc, vid)
        assert all(not n.nat_table and not n.nat_ifs for n in graph.nodes), vid


def test_frozen_engines_drop_nat():
    graph = frozen_view(_view(load_document(CORP), "logical-all"))
    node = _node(graph, "hq-rt02")
    assert not node.nat_table and not node.nat_ifs


def test_validate_and_table():
    doc = load_document(CORP)
    assert "NAT 変換一覧" in render_tables(doc)
    rt = next(d for d in doc.devices if d.id == "hq-rt02")
    for i in rt.interfaces:
        i.nat = None
    rt.nat_rules.append(NatRule(type="static", inside="10.1.10.0/24", outside="203.0.113.12"))
    codes = {i.code for i in validate_document(doc)}
    assert {"nat.no-outside", "nat.inside-not-host"} <= codes


def test_nat_and_static_out_if_addresses_shown():
    """NAT の行や静的経路の矢印が指す IF は、線が無い論理図でも箱に IP を出す (内蔵SVGのみ)。"""
    from nwdsl.graph import frozen_view, resolve_view
    from nwdsl.loader import load_document
    doc = load_document(ROOT / "examples" / "sample-corp" / "network.yaml")
    graph = resolve_view(doc, next(v for v in doc.views if v.id == "logical-all"))
    rt02 = next(n for n in graph.nodes if n.id == "hq-rt02")
    assert "Gi0/0/0: 203.0.113.10/29" in rt02.label.split("\n")
    frozen = next(n for n in frozen_view(graph).nodes if n.id == "hq-rt02")
    assert "Gi0/0/0: 203.0.113.10/29" not in frozen.label


def test_port_forward_inside_port_and_port_format():
    from nwdsl.graph import nat_table_rows
    from nwdsl.model import Device, NatRule
    import pytest
    dev = Device(id="r", site="s", role="router", interfaces=[{"name": "g0", "ipv4": "198.51.100.2/30", "nat": "outside"}],
                 nat_rules=[{"type": "port-forward", "inside": "10.0.0.5", "port": "TCP/8080", "inside_port": 80},
                            {"type": "static", "inside": "10.0.0.6", "outside": "198.51.100.3"}])
    assert nat_table_rows(dev) == [("転送 (TCP)", "10.0.0.5:80", "198.51.100.2:8080 (g0)"),
                                   ("静的NAT", "10.0.0.6", "198.51.100.3")]
    with pytest.raises(Exception):
        NatRule(type="port-forward", inside="10.0.0.5", port="443")
