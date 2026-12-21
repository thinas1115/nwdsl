"""GitHub Pages 用の静的サイト書き出し (scripts/build_pages.py) のテスト。"""

import importlib.util
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_build():
    spec = importlib.util.spec_from_file_location("build_pages", ROOT / "scripts" / "build_pages.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.build


def test_build_pages(tmp_path):
    out = tmp_path / "site"
    _load_build()(out)

    page = (out / "index.html").read_text(encoding="utf-8")
    # バックエンドは本体スクリプトより前に読み込む (window.nwdslBackend を先に用意する)
    assert page.index('src="pages-backend.js"') < page.index("const backend = window.nwdslBackend")
    assert (out / "pages-backend.js").is_file()
    assert (out / ".nojekyll").is_file()

    with zipfile.ZipFile(out / "nwdsl-bundle.zip") as zf:
        names = set(zf.namelist())
    assert "src/nwdsl/webapp.py" in names
    assert "examples/sample-corp/network.yaml" in names
    assert "docs/reference.md" in names
    assert not any(n.startswith("docs/adr/") for n in names)  # ADR は利用者に見せない

    # ドキュメントに貼った図は静的ファイルとして配る (ドキュメント欄で表示するため)
    assert (out / "docs" / "tutorial" / "step1" / "generated-svg" / "physical.svg").is_file()
    assert (out / "examples" / "sample-corp" / "generated-svg" / "logical-all.svg").is_file()
