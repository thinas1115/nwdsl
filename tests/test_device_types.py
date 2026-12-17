"""機器種別のアイコンと凡例 (内蔵SVG) の検証。"""

from pathlib import Path

from nwdsl.graph import resolve_view
from nwdsl.loader import load_document
from nwdsl.render_svg import ROLE_NAMES, render_svg

ROOT = Path(__file__).resolve().parents[1]
TYPES = ROOT / "examples" / "device-types" / "network.yaml"


def _svg(path, vid):
    doc = load_document(path)
    return render_svg(resolve_view(doc, next(v for v in doc.views if v.id == vid)))


def test_every_role_has_icon_and_legend():
    svg = _svg(TYPES, "physical")
    for name in ROLE_NAMES.values():
        assert f">{name}<" in svg
    # 機器9種 × (箱のアイコン) + 凡例 9件
    assert svg.count('<g transform="translate(') >= 9 + 9


def test_legend_lists_only_present_roles():
    svg = _svg(ROOT / "examples" / "static-routes" / "network.yaml", "physical")
    assert ">ルータ<" in svg
    assert ">ロードバランサ<" not in svg
