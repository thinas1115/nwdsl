"""views[].tiers: 拠点と網を、書いた段の順に上から並べる。"""

import copy
from pathlib import Path

import pytest
import yaml

from nwdsl.graph import resolve_view
from nwdsl.model import Document
from nwdsl.render_svg import render_svg
from nwdsl.svg_layout import layout_view
from nwdsl.validate import validate_document

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
TIERS = [["dc"], ["core"], ["ap1", "ap2"], ["access"], ["br1", "br2", "br3", "br4"]]


def _raw(name="three-tier"):
    return yaml.safe_load((EXAMPLES / name / "network.yaml").read_text(encoding="utf-8"))


def _view(raw, view_id):
    doc = Document.model_validate(raw)
    return doc, next(v for v in doc.views if v.id == view_id)


def _layout(raw, view_id):
    return layout_view(resolve_view(*_view(raw, view_id)))


def _box(layout, ref):
    """拠点か網の (左, 上, 右, 下)。"""
    for b in layout.site_boxes:
        if b.site_id == ref:
            return b.x, b.y, b.x + b.w, b.y + b.h
    p = next(layout.placed[k] for k in (ref, f"site__{ref}", f"cloud__{ref}") if k in layout.placed)
    return p.x, p.y, p.x + p.w, p.y + p.h


def _assert_clean(layout):
    """線は縦横だけで描かれ、つながらない箱を貫かず、別の線と縦に重ならない。"""
    for r in layout.routed:
        for a, b in zip(r.points, r.points[1:]):
            assert abs(a[0] - b[0]) < 0.1 or abs(a[1] - b[1]) < 0.1, (r.edge.src, r.edge.dst)
            for p in layout.placed.values():
                if p.node.id not in (r.edge.src, r.edge.dst):
                    assert not (max(a[0], b[0]) > p.x + 1 and min(a[0], b[0]) < p.x + p.w - 1
                                and max(a[1], b[1]) > p.y + 1 and min(a[1], b[1]) < p.y + p.h - 1), (
                        r.edge.src, r.edge.dst, p.node.id)
    vertical = [(k, a[0], *sorted((a[1], b[1]))) for k, r in enumerate(layout.routed)
                for a, b in zip(r.points, r.points[1:]) if abs(a[0] - b[0]) < 0.1]
    for k, x, top, bottom in vertical:
        for j, x2, top2, bottom2 in vertical:
            if j > k and abs(x - x2) < 2:
                assert min(bottom, bottom2) - max(top, top2) <= 2


@pytest.mark.parametrize("view_id", ["overview", "physical", "logical"])
def test_tiers_are_stacked_in_the_written_order(view_id):
    layout = _layout(_raw(), view_id)
    rows = [[_box(layout, ref) for ref in tier] for tier in TIERS]
    for upper, lower in zip(rows, rows[1:]):
        assert max(b[3] for b in upper) < min(b[1] for b in lower)
    for row in rows:
        assert all(a[2] < b[0] for a, b in zip(row, row[1:]))
    _assert_clean(layout)


def test_every_line_is_straight_in_a_plain_hierarchy():
    layout = _layout(_raw(), "overview")
    assert all(len(r.points) == 2 for r in layout.routed)


def test_left_to_right_follows_the_written_order():
    raw = _raw()
    raw["views"][0]["tiers"][4] = ["br3", "br1", "br4", "br2"]
    layout = _layout(raw, "overview")
    lefts = [_box(layout, ref)[0] for ref in ("br3", "br1", "br4", "br2")]
    assert lefts == sorted(lefts)


def test_site_above_its_cloud_has_the_router_at_the_bottom():
    placed = _layout(_raw(), "physical").placed
    assert placed["dc-srv01"].y < placed["dc-sw01"].y < placed["dc-rt01"].y
    assert placed["br1-rt01"].y < placed["br1-sw01"].y


def test_view_without_tiers_keeps_the_clouds_in_one_row():
    raw = _raw()
    del raw["views"][0]["tiers"]
    layout = _layout(raw, "overview")
    assert _box(layout, "core")[1] == _box(layout, "access")[1] < _box(layout, "dc")[1]


def _with_extras(raw):
    """AP にルータを 2 台と LAN を置き、AP どうしの専用線と、AP を通らない回線を足す。"""
    raw = copy.deepcopy(raw)
    by_id = {d["id"]: d for d in raw["devices"]}
    for ap in ("ap1", "ap2"):
        by_id[f"{ap}-rt01"]["interfaces"] += [{"name": "Gi0/0/2"}, {"name": "Gi0/0/3"}, {"name": "Gi0/0/4"}]
        raw["devices"] += [
            {"id": f"{ap}-rt02", "site": ap, "role": "router",
             "interfaces": [{"name": "Gi0/0/1"}, {"name": "Gi0/0/2"}, {"name": "Gi0/0/3"}]},
            {"id": f"{ap}-sw01", "site": ap, "role": "l2switch",
             "interfaces": [{"name": "Gi1"}, {"name": "Gi2"}]}]
        link = next(l for l in raw["links"] if l["endpoints"] == [f"{ap}-rt01:Gi0/0/1", "access"])
        link["endpoints"][0] = f"{ap}-rt02:Gi0/0/1"
        raw["links"] += [
            {"type": "lan-cable", "endpoints": [f"{ap}-rt01:Gi0/0/2", f"{ap}-rt02:Gi0/0/2"]},
            {"type": "lan-cable", "endpoints": [f"{ap}-rt01:Gi0/0/3", f"{ap}-sw01:Gi1"]},
            {"type": "lan-cable", "endpoints": [f"{ap}-rt02:Gi0/0/3", f"{ap}-sw01:Gi2"]}]
    by_id["dc-rt01"]["interfaces"].append({"name": "Gi0/0/2"})
    raw["circuits"] += [{"id": "c-direct", "provider": "P", "service": "IP-VPN", "bandwidth": "1G"},
                        {"id": "c-ap", "provider": "P", "service": "専用線", "bandwidth": "10G"}]
    raw["links"] += [
        {"type": "wan-circuit", "endpoints": ["dc-rt01:Gi0/0/2", "access"], "circuit": "c-direct"},
        {"type": "wan-circuit", "endpoints": ["ap1-rt01:Gi0/0/4", "ap2-rt01:Gi0/0/4"], "circuit": "c-ap"}]
    raw["links"] = [l for l in raw["links"] if l["type"] != "logical"]
    raw["paths"], raw["views"] = [], [v for v in raw["views"] if v["id"] in ("overview", "physical")]
    return raw


@pytest.mark.parametrize("view_id", ["overview", "physical"])
def test_lines_that_skip_a_tier_or_join_the_same_tier(view_id):
    layout = _layout(_with_extras(_raw()), view_id)
    assert len([r for r in layout.routed if r.edge.type == "wan-circuit"]) == 11
    _assert_clean(layout)


@pytest.mark.parametrize("name,tiers", [
    ("tunnels", [["dc"], ["wide-ether", "ipvpn"], ["hq"], ["internet"], ["osk", "fk", "home", "trip"]]),
    ("sample-corp", [["hq"], ["ipvpn", "internet"], ["osk", "ngy"]]),
    ("hq-dc-cloud", [["aws", "dc"], ["wide-ether", "internet"], ["hq"]]),
    ("complex-lan", [["osk"], ["ipvpn"], ["hq"], ["internet"]]),
])
def test_other_examples_can_be_stacked(name, tiers):
    raw = _raw(name)
    for view in raw["views"]:
        view["tiers"] = tiers
    doc = Document.model_validate(raw)
    assert [i.message for i in validate_document(doc)] == []
    for view in doc.views:
        graph = resolve_view(doc, view)
        _assert_clean(layout_view(graph))
        assert render_svg(graph) == render_svg(resolve_view(doc, view))


def _codes(tiers):
    raw = _raw()
    raw["views"][0]["tiers"] = tiers
    return [i.code for i in validate_document(Document.model_validate(raw))]


def test_validation():
    assert _codes(TIERS) == []
    assert _codes(TIERS + [["nowhere"]]) == ["ref.view-tier"]
    assert _codes(TIERS + [["dc"]]) == ["view.tier-duplicate"]
    assert _codes(TIERS[:-1]) == ["view.tier-missing"]


def test_unwritten_sites_go_to_the_last_tier():
    raw = _raw()
    raw["views"][0]["tiers"] = [*TIERS[:4], ["br1", "br2"]]
    layout = _layout(raw, "overview")
    assert _box(layout, "br4")[1] == _box(layout, "br1")[1]
