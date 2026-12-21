"""トンネルの種類 (links[].encap) の描き分け。"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from nwdsl.graph import resolve_view
from nwdsl.loader import load_document
from nwdsl.model import Link, encap_name
from nwdsl.render_svg import _tube_layers, render_svg
from nwdsl.tables import render_tables

TUNNELS = Path(__file__).parent.parent / "examples" / "tunnels" / "network.yaml"


@pytest.fixture(scope="module")
def doc():
    return load_document(TUNNELS)


def _view(doc, view_id):
    return next(v for v in doc.views if v.id == view_id)


def test_encap_accepts_string_and_list():
    assert Link(type="tunnel", endpoints=["a", "b"], encap="ipsec").encap == ["ipsec"]
    assert Link(type="tunnel", endpoints=["a", "b"], encap=["gre", "ipsec"]).encap == ["gre", "ipsec"]


@pytest.mark.parametrize("kw", [
    {"type": "logical", "encap": "gre"},          # tunnel 以外には書けない
    {"type": "tunnel", "encap": []},             # 空
    {"type": "tunnel", "encap": ["gre", "gre"]},  # 重複
    {"type": "tunnel", "encap": "vxlan"},        # 未定義の値
])
def test_encap_rejected(kw):
    with pytest.raises(ValidationError):
        Link(endpoints=["a", "b"], **kw)


def test_encap_name_inner_first():
    assert encap_name(["gre", "ipsec"]) == "GRE over IPsec"
    assert encap_name(["l2tp", "ipsec"]) == "L2TP over IPsec"


def test_tube_layers_nest_outer_first():
    # 外側 (IPsec, 紫) が太く、内側 (L2TP, 緑) が細い
    (w1, c1, _), (w2, c2, _) = _tube_layers(("l2tp", "ipsec"))
    assert w1 > w2 and c1 != c2
    assert len(_tube_layers(())) == 1  # 種類なしは従来の管1層


def test_overview_tunnel_kinds(doc):
    g = resolve_view(doc, _view(doc, "overview"))
    kinds = dict(zip([t.split("：")[0] for t in g.tunnels], g.tunnel_encaps))
    assert kinds["大阪 VPN (OSPF を通す)"] == ("gre", "ipsec")
    assert kinds["旧リモートアクセス (廃止予定)"] == ("pptp",)
    svg = render_svg(g)
    assert "（GRE over IPsec）" in svg and "（PPTP）" in svg
    assert 'class="tunnel-lock"' in svg


def test_logical_legend_lists_kinds(doc):
    svg = render_svg(resolve_view(doc, _view(doc, "logical")))
    for kind in ("GRE over IPsec", "IPsec", "GRE", "L2TPv3", "L2TP over IPsec", "PPTP"):
        assert f">{kind} トンネル<" in svg
    # 鍵の印は IPsec を含む管 (大阪・福岡・在宅) の両側にだけ付く
    # 凡例の見本3つ + 対応表の見本3つ (大阪・福岡・在宅の両側の行 6) + 管6本
    assert svg.count('class="tunnel-lock"') == 3 + 6 + 6


def test_links_table_has_encap_column(doc):
    md = render_tables(doc)
    assert "| カプセル化 |" in md and "GRE over IPsec" in md
