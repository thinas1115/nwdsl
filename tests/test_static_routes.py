"""devices[].static_routes (静的経路) の検証。"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from nwdsl.graph import frozen_view, resolve_view
from nwdsl.loader import load_document
from nwdsl.model import StaticRoute
from nwdsl.render_svg import render_svg
from nwdsl.tables import render_tables
from nwdsl.validate import validate_document

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "examples" / "static-routes" / "network.yaml"
CORP = ROOT / "examples" / "sample-corp" / "network.yaml"


def _view(doc, vid):
    return resolve_view(doc, next(v for v in doc.views if v.id == vid))


def _static(graph):
    return {(e.src, e.dst): e.label for e in graph.edges if e.type == "static"}


def test_prefix_must_be_network():
    with pytest.raises(ValidationError):
        StaticRoute(prefix="10.0.0.1/24", next_hop="10.0.0.254")
    with pytest.raises(ValidationError):
        StaticRoute(prefix="0.0.0.0/0", next_hop="gw01")


def test_next_hop_resolution_and_grouping():
    doc = load_document(STATIC)
    edges = _static(_view(doc, "logical"))
    # ISP ルーターは YAML に無い → 出力 IF の回線の先の網へ
    assert edges[("hq-rt01", "isp-a")] == "0.0.0.0/0"
    assert edges[("hq-rt01", "isp-b")] == "0.0.0.0/0 (AD 250)"
    # ネクストホップのアドレスを持つ機器へ
    assert edges[("fuk-rt01", "hq-rt01")] == "0.0.0.0/0"
    # フローティングスタティックは AD を添える
    assert edges[("fuk-rt01", "sdi-rt01")] == "0.0.0.0/0 (AD 250)"


def test_backup_routes_are_dashed_and_in_legend():
    doc = load_document(STATIC)
    graph = _view(doc, "logical")
    backups = {(e.src, e.dst) for e in graph.edges if e.type == "static" and e.backup}
    assert backups == {("hq-rt01", "isp-b"), ("fuk-rt01", "sdi-rt01")}
    svg = render_svg(graph)
    assert 'stroke="#e8710a" stroke-width="1.6" opacity="1.0" stroke-dasharray="6 4"' in svg
    assert "静的経路の副系 (フローティング)" in svg


def test_same_target_routes_share_one_arrow():
    doc = load_document(CORP)
    edges = _static(_view(doc, "logical-all"))
    assert edges[("osk-rt01", "hq-rt02")] == "10.1.0.0/16 (AD 250)"
    assert edges[("osk-rt01", "internet")] == "0.0.0.0/0"


def test_static_only_in_l3_views():
    doc = load_document(CORP)
    for vid in ("physical-all", "wan-overview", "path-normal", "path-ipvpn-fail"):
        assert not _static(_view(doc, vid)), vid


def test_svg_arrow_legend_and_direction_in_notes():
    doc = load_document(CORP)
    svg = render_svg(_view(doc, "logical-all"))
    assert 'stroke="#e8710a"' in svg and "marker-end" in svg
    assert "静的経路 (→ ネクストホップ)" in svg
    # 静的経路は回線ではないので、回線が番号札の図でも宛先を線の上に書く (対応表に入れない)
    assert "10.1.0.0/16 (AD 250)" in svg
    assert "osk-rt01 → hq-rt02" not in svg


def test_frozen_engines_skip_static():
    doc = load_document(STATIC)
    graph = frozen_view(_view(doc, "logical"))
    assert not _static(graph)
    assert "isp-a" not in {n.id for n in graph.nodes}  # 静的経路のためだけの雲は出さない


def test_unresolved_next_hop_warns():
    doc = load_document(STATIC)
    doc.devices[0].static_routes.append(StaticRoute(prefix="192.0.2.0/24", next_hop="198.18.0.1"))
    issues = validate_document(doc)
    assert any(i.code == "static.next-hop-unresolved" for i in issues)
    assert ("hq-rt01", None) not in _static(_view(doc, "logical"))


def test_tables_section_only_when_routes_exist():
    assert "静的経路一覧" in render_tables(load_document(STATIC))
    assert "静的経路一覧" not in render_tables(load_document(ROOT / "examples" / "routing-domains" / "network.yaml"))
