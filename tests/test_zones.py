"""zones (FW のセキュリティゾーン) の検証。"""

from pathlib import Path

from nwdsl.graph import resolve_view, zone_members
from nwdsl.loader import load_document
from nwdsl.render_d2 import render_d2
from nwdsl.render_svg import render_svg
from nwdsl.validate import validate_document

ROOT = Path(__file__).resolve().parents[1]
TYPES = ROOT / "examples" / "device-types" / "network.yaml"
LAN = ROOT / "examples" / "complex-lan" / "network.yaml"


def _view(path, vid):
    doc = load_document(path)
    return resolve_view(doc, next(v for v in doc.views if v.id == vid))


def test_members_follow_fw_interfaces():
    z = zone_members(load_document(TYPES))
    assert set(z["untrust"]["hq"]) == {"rt01", "internet"}
    assert set(z["dmz"]["hq"]) == {"seg:dmz", "lb01", "web01", "web02"}
    assert {"core01", "acc01", "ap01", "pc01", "wlc01", "seg:office"} <= set(z["trust"]["hq"])
    # FW 自身は境界なのでどのゾーンにも入らない
    assert all("fw01" not in m for g in z.values() for m in g.values())


def test_zone_does_not_spread_to_other_sites():
    z = zone_members(load_document(LAN))
    assert "ipvpn" in z["untrust"]["hq"]
    assert "osk-rt01" not in z["untrust"]["hq"]


def test_svg_draws_zones_and_frozen_engines_do_not():
    svg = render_svg(_view(TYPES, "zones"))
    assert svg.count('class="zone"') == 3
    assert ">Untrust ゾーン<" in svg and ">DMZ ゾーン<" in svg and ">Trust ゾーン<" in svg
    assert "Untrust" not in render_d2(_view(TYPES, "zones"))


def test_zones_only_on_show_zones_logical_views():
    """ゾーンは任意の表現なので show_zones を付けた論理図にだけ出す。
    普通の論理図・物理図・L2 図には出さない。"""
    for path, vid in ((TYPES, "physical"), (TYPES, "logical"), (LAN, "physical-all"),
                      (LAN, "hq-physical"), (LAN, "hq-l2"), (LAN, "logical-all")):
        graph = _view(path, vid)
        assert not graph.zone_members, vid
        assert 'class="zone"' not in render_svg(graph), vid
    assert _view(LAN, "hq-zones").zone_members
    # show_zones を付けても物理図には出さない
    doc = load_document(TYPES)
    view = next(v for v in doc.views if v.id == "physical").model_copy(update={"show_zones": True})
    assert not resolve_view(doc, view).zone_members


def test_zone_rows_keep_members_together():
    # 論理図の各段で、同じゾーンのメンバが混ざらずに連続している
    from nwdsl.svg_layout import layout_view
    for path, vid in ((TYPES, "zones"), (LAN, "hq-zones")):
        lay = layout_view(_view(path, vid))
        rows: dict = {}
        for p in lay.placed.values():
            if p.node.zone:
                rows.setdefault(round(p.y), []).append(p)
        for row in rows.values():
            zones = [p.node.zone for p in sorted(row, key=lambda p: p.x)]
            assert zones == sorted(zones, key=zones.index), (vid, zones)


def test_unknown_zone_is_error():
    doc = load_document(TYPES)
    doc.devices[1].interfaces[0].zone = "nope"
    assert "ref.zone" in {i.code for i in validate_document(doc)}


def test_zone_labels_do_not_hide_behind_boxes():
    """ゾーン名のタブが機器の箱と重ならない (箱の裏に隠れない)。"""
    import re
    from nwdsl.svg_layout import layout_view
    from nwdsl.render_svg import _zone_hulls
    for path, vid in ((TYPES, "zones"), (LAN, "hq-zones")):
        graph = _view(path, vid)
        lay = layout_view(graph)
        _, labels = _zone_hulls(graph, lay)
        for m in re.finditer(r'<rect x="([\d.-]+)" y="([\d.-]+)" width="([\d.]+)" height="([\d.]+)"',
                             "".join(labels)):
            x, y, w, h = map(float, m.groups())
            for p in lay.placed.values():
                assert not (x < p.x + p.w and p.x < x + w and y < p.y + p.h and p.y < y + h), (vid, p.node.id)
