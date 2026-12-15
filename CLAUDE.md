# nwdsl リポジトリ固有ルール

## コミットメッセージにCo-Authored-Byを付けない
このリポジトリはGitHub公開リポジトリ。コミットに `Co-Authored-By: Claude ...` トレーラーを
付けると、GitHubのContributorsページに "claude" が別アカウントとして表示されてしまう。

**このリポジトリでは、コミットメッセージに `Co-Authored-By: Claude` 系のトレーラーを一切付けないこと。**
著者・コミッターは常にユーザー自身のgit設定 (thinas1115) のままにする。

## 描画エンジンの方針: 内蔵SVGが正、D2/Mermaidは凍結 (ADR-0010)
- 正規の出力は内蔵SVGエンジン (`render_svg.py` / `svg_layout.py`)。README・docs の図の例も内蔵SVGだけを使う。
- D2 (`render_d2.py`) と Mermaid (`render_mermaid.py`) は「テキストで貼れる簡易出力」として現機能で凍結。
  **新しい表現は内蔵SVGにだけ実装し、D2/Mermaid には追従させない。** テストが落ちる・出力が壊れる場合だけ直す。
- PR の比較画像も内蔵SVGで撮る。
