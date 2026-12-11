"""links[].speed/media、views[].note、論理図の端末配置のテスト。"""
from nwdsl.graph import resolve_view
from nwdsl.model import Document
from nwdsl.render_svg import render_svg
from nwdsl.validate import validate_document

BASE = {
    "nwdsl": "0.1",
    "network": {"name": "t"},
    "sites": [{"id": "hq", "name": "本社"}],
    "devices": [
        {"id": "CORE", "site": "hq", "role": "l3switch", "interfaces": [
            {"name": "Gi1/0/1"},
            {"name": "Vlan10", "ipv4": "10.1.10.1/24", "segment": "v10"},
            {"name": "Vlan30", "ipv4": "10.1.30.1/24", "segment": "v30"}]},
        {"id": "ACC", "site": "hq", "role": "l2switch",
         "interfaces": [{"name": "Gi0/1"}, {"name": "Gi0/5"}]},
        {"id": "PHONE", "site": "hq", "role": "other", "interfaces": [
            {"name": "sw"}, {"name": "pc"},
            {"name": "voice", "ipv4": "10.1.30.21/24", "segment": "v30"}]},
        {"id": "PC", "site": "hq", "role": "client", "interfaces": [
            {"name": "eth0", "ipv4": "10.1.10.21/24", "segment": "v10"}]},
    ],
    "segments": [
        {"id": "v10", "site": "hq", "vlan": 10, "ipv4": "10.1.10.0/24"},
        {"id": "v30", "site": "hq", "vlan": 30, "ipv4": "10.1.30.0/24"},
    ],
    "links": [
        {"type": "lan-cable", "endpoints": ["CORE:Gi1/0/1", "ACC:Gi0/1"],
         "speed": "10G", "media": "SMF"},
        {"type": "lan-cable", "endpoints": ["ACC:Gi0/5", "PHONE:sw"]},
        {"type": "lan-cable", "endpoints": ["PHONE:pc", "PC:eth0"]},
    ],
    "views": [
        {"id": "phys", "title": "物理", "layers": ["lan-cable"], "note": "他フロアは省略"},
        {"id": "l3", "title": "論理", "layers": ["logical"], "show_l3": "all"},
    ],
}


def _doc(**over):
    data = {**BASE, **over}
    return Document.model_validate(data)


def test_speed_media_label_and_note():
    doc = _doc()
    g = resolve_view(doc, doc.views[0])
    labels = [e.label for e in g.edges if e.label]
    assert "10G SMF" in labels
    assert g.note == "他フロアは省略"
    svg = render_svg(g)
    assert "※ 他フロアは省略" in svg and "10G SMF" in svg


def test_speed_media_forbidden_on_non_lan():
    links = BASE["links"] + [{"type": "logical", "endpoints": ["CORE", "PC"], "speed": "1G"}]
    issues = validate_document(_doc(links=links))
    assert any(i.code == "link.phys-attr-forbidden" for i in issues)


def test_logical_view_hangs_hosts_below_segments_without_cables():
    doc = _doc()
    g = resolve_view(doc, doc.views[1])
    assert not [e for e in g.edges if e.type == "lan-cable"]
    seg_edges = {(e.src, e.dst) for e in g.edges if e.type == "segment"}
    assert ("CORE", "seg__v10") in seg_edges
    assert ("seg__v10", "PC") in seg_edges
    assert ("seg__v30", "PHONE") in seg_edges


def test_wireless_link_drawn_and_allows_shared_radio():
    data = {**BASE}
    data["devices"] = BASE["devices"] + [
        {"id": "AP", "site": "hq", "role": "ap", "interfaces": [{"name": "eth0"}, {"name": "radio"}]},
        {"id": "PC2", "site": "hq", "role": "client", "interfaces": [{"name": "wlan"}]},
        {"id": "PC3", "site": "hq", "role": "client", "interfaces": [{"name": "wlan"}]},
    ]
    data["links"] = BASE["links"] + [
        {"type": "wireless", "endpoints": ["AP:radio", "PC2:wlan"], "description": "SSID corp"},
        {"type": "wireless", "endpoints": ["AP:radio", "PC3:wlan"], "description": "SSID corp"},
    ]
    data["views"] = [{"id": "p", "title": "物理", "layers": ["lan-cable", "wireless"]}]
    doc = Document.model_validate(data)
    assert not [i for i in validate_document(doc) if i.severity == "error"]
    g = resolve_view(doc, doc.views[0])
    wl = [e for e in g.edges if e.type == "wireless"]
    assert len(wl) == 2 and wl[0].label == "SSID corp" and wl[0].src_label == "radio"
    assert 'stroke-dasharray="2 4"' in render_svg(g)


def test_lag_members_drawn_individually_with_ellipse():
    data = {**BASE}
    data["devices"] = BASE["devices"][:1] + [
        {"id": "ACC2", "site": "hq", "role": "l2switch",
         "interfaces": [{"name": "Gi0/1"}, {"name": "Gi0/2"}]}]
    data["devices"][0] = {**BASE["devices"][0], "interfaces": BASE["devices"][0]["interfaces"]
                          + [{"name": "Gi1/0/5"}, {"name": "Gi1/0/6"}]}
    data["links"] = [
        {"type": "lan-cable", "endpoints": ["CORE:Gi1/0/5", "ACC2:Gi0/1"], "lag": "Po1",
         "speed": "1G", "media": "UTP"},
        {"type": "lan-cable", "endpoints": ["CORE:Gi1/0/6", "ACC2:Gi0/2"], "lag": "Po1",
         "speed": "1G", "media": "UTP"},
    ]
    data["segments"] = BASE["segments"]
    data["views"] = [{"id": "p", "title": "物理", "layers": ["lan-cable"]}]
    doc = Document.model_validate(data)
    g = resolve_view(doc, doc.views[0])
    lag = [e for e in g.edges if e.lag == "Po1"]
    assert len(lag) == 2 and {e.src_label for e in lag} == {"Gi1/0/5", "Gi1/0/6"}
    svg = render_svg(g)
    assert "<ellipse" in svg and ">Po1 ×2<" in svg
    # 速度・媒体は LAG 表記ではなく線ラベルとして代表1本にだけ出す
    assert [e.label for e in lag].count("1G UTP") == 1 and svg.count("1G UTP") == 1


def test_lag_forbidden_on_non_lan():
    links = BASE["links"] + [{"type": "logical", "endpoints": ["CORE", "PC"], "lag": "Po1"}]
    issues = validate_document(_doc(links=links))
    assert any(i.code == "link.phys-attr-forbidden" for i in issues)
