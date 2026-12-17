"""GitHub Pages 用に playground を静的サイトとして書き出す。

ローカルの `nwdsl serve` は Python サーバーが検証・描画するが、Pages 版はサーバーを持てない。
そこで同じ playground.html に pages/backend.js を差し込み、nwdsl のソース・examples・docs を
zip にまとめてブラウザ内の Python (Pyodide) に読ませる。D2 は公式の WebAssembly 版で描く。

使い方: python scripts/build_pages.py [出力先 (既定: _site)]
確認:   python -m http.server -d _site 8000 → http://127.0.0.1:8000/
"""

from __future__ import annotations

import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAYGROUND = ROOT / "src" / "nwdsl" / "static" / "playground.html"
BACKEND = ROOT / "pages" / "backend.js"

# 本体スクリプト (marked の読み込み) より前に入れ、window.nwdslBackend を先に用意させる
_INJECT_BEFORE = '<script src="https://cdn.jsdelivr.net/npm/marked@12/marked.min.js"></script>'


def _bundle_files() -> list[Path]:
    files = sorted((ROOT / "src" / "nwdsl").glob("*.py"))
    files += sorted((ROOT / "examples").glob("*/network.yaml"))
    files += sorted((ROOT / "docs").glob("*.md"))
    files += sorted((ROOT / "docs" / "adr").glob("*.md"))
    return files


def _doc_images() -> list[Path]:
    images = [p for p in (ROOT / "docs").rglob("*") if p.suffix in (".svg", ".png")]
    images += (ROOT / "examples").glob("*/generated-svg/*.svg")
    return sorted(p for p in images if p.is_file())


def build(out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    page = PLAYGROUND.read_text(encoding="utf-8")
    if _INJECT_BEFORE not in page:
        raise SystemExit(f"playground.html に差し込み位置が見つかりません: {_INJECT_BEFORE}")
    page = page.replace(_INJECT_BEFORE,
                        f'<script src="pages-backend.js"></script>\n{_INJECT_BEFORE}', 1)
    (out / "index.html").write_text(page, encoding="utf-8")
    shutil.copyfile(BACKEND, out / "pages-backend.js")

    with zipfile.ZipFile(out / "nwdsl-bundle.zip", "w", zipfile.ZIP_DEFLATED) as zf:
        for path in _bundle_files():
            zf.write(path, path.relative_to(ROOT).as_posix())

    # ドキュメントに貼った図 (docs/ と examples/ の SVG・PNG) は静的ファイルとして配る
    for path in _doc_images():
        dest = out / path.relative_to(ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)

    (out / ".nojekyll").write_text("", encoding="utf-8")  # _ で始まるファイルも配信させる


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_site"
    build(out.resolve())
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
