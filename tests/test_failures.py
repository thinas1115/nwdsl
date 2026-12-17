"""障害の表現 (status: down と failure_points の障害ポイント一覧図)。"""

from pathlib import Path

from nwdsl.graph import frozen_view, resolve_view
from nwdsl.loader import load_document
from nwdsl.model import Document
from nwdsl.render_d2 import render_d2
from nwdsl.render_svg import render_svg
from nwdsl.tables import render_tables
from nwdsl.validate import validate_document

ROOT = Path(__file__).resolve().parents[1]
CORP = ROOT / "examples" / "sample-corp" / "network.yaml"
DOWN = ROOT / "examples" / "status-down" / "network.yaml"


def _view(doc, vid):
    return next(v for v in doc.views if v.id == vid)


def test_status_down_marks_node_and_affected_edges():
    doc = load_document(DOWN)
    g = resolve_view(doc, _view(doc, "physical"))
    nodes = {n.id: n for n in g.nodes}
    assert nodes["osk-rt01"].emphasis == "failed"
    assert nodes["ipvpn"].emphasis == "failed"
    assert nodes["hq-rt01"].emphasis is None
    # 障害の機器・網につながる線は affected (赤破線のみ)、down の配線は failed (✕印)
    assert all(e.emphasis == "affected" for e in g.edges if "ipvpn" in (e.src, e.dst))
    down = [e for e in g.edges if {e.src, e.dst} == {"ngy-rt01", "ngy-sw01"}]
    assert down and down[0].emphasis == "failed"


def test_status_down_svg_uses_one_mark_shape():
    doc = load_document(DOWN)
    svg = render_svg(resolve_view(doc, _view(doc, "physical")))
    # 機器・網・配線の3か所 + 凡例の見本1つ
    assert svg.count('r="9" fill="#ffffff" stroke="#c5221f"') == 4
    assert "✕障害" not in svg
    assert "障害ポイント" in svg


def test_d2_keeps_old_failed_style():
    doc = load_document(DOWN)
    g = frozen_view(resolve_view(doc, _view(doc, "physical")))
    assert not any(e.emphasis == "affected" for e in g.edges)
    assert "c5221f" in render_d2(g)


def test_failure_points_view():
    doc = load_document(CORP)
    g = resolve_view(doc, _view(doc, "failure-points"))
    marks = {m.no: m for m in g.failure_points}
    assert [m.kind for m in g.failure_points] == ["機器", "配線", "回線", "網", "機器"]
    assert marks[1].nodes == ["hq-rt01"]
    assert marks[2].link == "cbl-hq-rt01-sw01"
    assert marks[3].circuit == "cct-ipvpn-hq"
    # 番号が混ざらないよう回線・配線のラベルは出さない
    assert not any(e.label for e in g.edges if e.type in ("wan-circuit", "lan-cable"))
    svg = render_svg(g)
    assert "障害ポイント一覧" in svg
    assert "単一障害点" in svg


def test_failure_points_only_in_flagged_view():
    doc = load_document(CORP)
    g = resolve_view(doc, _view(doc, "physical-all"))
    assert g.failure_points == []
    assert "障害ポイント一覧" not in render_svg(g)


def test_failure_points_table():
    md = render_tables(load_document(CORP))
    assert "## 障害ポイント一覧" in md
    assert "| 3 | 回線 | cct-ipvpn-hq" in md
    assert "## 障害ポイント一覧" not in render_tables(load_document(DOWN))


def test_failure_point_target_validation():
    doc = Document.model_validate({
        "nwdsl": "0.1", "network": {"name": "t"},
        "sites": [{"id": "s", "name": "S"}],
        "devices": [{"id": "r1", "site": "s"}],
        "failure_points": [{"id": "f1", "target": "nope", "event": "故障"},
                           {"id": "f2", "target": "r1", "event": "故障"}],
        "views": [{"id": "v", "title": "v", "show_failure_points": True}],
    })
    codes = [i.code for i in validate_document(doc)]
    assert codes.count("ref.failure-point-target") == 1
