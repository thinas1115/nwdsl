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
        NatRule(type="dynamic-napt", inside="10.1.0.0/16", outside="wan")


def test_logical_marks_boundary_ifs_and_draws_table():
    graph = _view(load_document(CORP), "logical-all")
    node = _node(graph, "hq-rt02")
    assert node.nat_ifs == {"Gi0/0/0": "outside", "Gi0/0/1": "inside"}
    assert node.nat_table == [("動的NAPT", "内→外", "10.1.0.0/16", "203.0.113.10:動的 (Gi0/0/0)"),
                              ("静的NAPT", "外→内", "10.1.10.5:443", "203.0.113.11:443/tcp")]
    assert "NAPT" not in node.label  # 箱には文字を足さない (変換表に書く)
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
    rt.nat_rules.append(NatRule(type="static-nat", inside="10.1.10.0/24", outside="203.0.113.12"))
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


def test_four_types_rows_and_checks():
    """種別は 静的NAT / 動的NAT / 静的NAPT / 動的NAPT の4つ。NAPT はアドレス:ポートで書く。"""
    from nwdsl.graph import nat_table_rows
    from nwdsl.model import Device
    dev = Device(id="r", site="s", role="router",
                 interfaces=[{"name": "g0", "ipv4": "198.51.100.2/29", "nat": "outside"}],
                 nat_rules=[{"type": "static-nat", "inside": "10.0.0.6", "outside": "198.51.100.3"},
                            {"type": "dynamic-nat", "inside": "10.0.0.0/24", "outside": "198.51.100.4-6"},
                            {"type": "dynamic-napt", "inside": "10.0.0.0/16"},
                            {"type": "static-napt", "inside": "10.0.0.5", "port": "TCP/8080", "inside_port": 80}])
    assert nat_table_rows(dev) == [
        ("静的NAT", "双方向", "10.0.0.6", "198.51.100.3"),
        ("動的NAT", "内→外", "10.0.0.0/24", "198.51.100.4-6 (プール)"),
        ("動的NAPT", "内→外", "10.0.0.0/16", "198.51.100.2:動的 (g0)"),
        ("静的NAPT", "外→内", "10.0.0.5:80", "198.51.100.2:8080/tcp (g0)")]
    for bad in ({"type": "static-napt", "inside": "10.0.0.5", "port": "443"},
                {"type": "static-napt", "inside": "10.0.0.5"},
                {"type": "static-nat", "inside": "10.0.0.5"},
                {"type": "dynamic-nat", "inside": "10.0.0.0/24"},
                {"type": "dynamic-nat", "inside": "10.0.0.0/24", "outside": "a-b"},
                {"type": "dynamic-napt", "inside": "10.0.0.0/24", "port": "tcp/443"},
                {"type": "pat", "inside": "10.0.0.0/24"}):
        with pytest.raises(ValidationError):
            NatRule(**bad)


def test_tables_never_overlap_boxes_or_each_other():
    """NAT をする機器が近くに集まっても、変換表同士・機器の箱と重ならない。
    近くに置けない表があるときは、すべての表を図の下の「NAT 変換」欄に並べる。"""
    from nwdsl.model import NatRule
    from nwdsl.render_svg import _nat_tables
    from nwdsl.svg_layout import layout_view
    doc = load_document(CORP)
    for dev_id in ("hq-rt01", "osk-rt01", "ngy-rt01"):
        dev = next(d for d in doc.devices if d.id == dev_id)
        dev.interfaces[0].nat = "outside"
        dev.nat_rules.append(NatRule(type="dynamic-napt", inside="10.0.0.0/8"))
    layout = layout_view(_view(doc, "logical-all"))
    parts, rects = _nat_tables(layout)
    assert len(rects) == 4

    def hit(a, b):
        return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]
    boxes = [(q.x, q.y, q.w, q.h) for q in layout.placed.values()]
    for k, r in enumerate(rects):
        assert not any(hit(r, b) for b in boxes)
        assert not any(hit(r, o) for o in rects[k + 1:])
    assert any(">NAT 変換</text>" in p for p in parts)  # 図の下の欄にまとめた
    # 1台だけなら機器の横に置く
    parts, _ = _nat_tables(layout_view(_view(load_document(CORP), "logical-all")))
    assert not any(">NAT 変換</text>" in p for p in parts)
