# FAQ / トラブルシューティング

## よく出るバリデーションエラーと対処

| エラーコード | 意味 | 対処 |
|---|---|---|
| `ref.interface` | link端点のIFが機器に宣言されていない | `devices[].interfaces` に該当IFを追加する (タイポ検出のための仕様。自動生成はしない) |
| `ref.endpoint` | 端点のIDが devices/clouds に無い | ID のタイポを確認。cloud を使う場合は `clouds` に定義があるか確認 |
| `link.circuit-required` | wan-circuit に回線契約が無い | `circuits` に契約を定義し `circuit:` で参照する |
| `link.circuit-forbidden` | lan-cable/logical/tunnel に circuit を指定 | 回線はアクセス回線側の wan-circuit link に付ける |
| `link.encap-required` | tunnel に種類が書かれていない | `encap: ipsec` のようにトンネルの種類を書く (重ねるときは `[gre, ipsec]`) |
| `link.lan-cross-site` | lan-cable が拠点をまたいでいる | 拠点間は wan-circuit (専用線) か tunnel を使う |
| `link.port-reuse` | 同じ物理ポートを2本の物理linkが使用 | IF を分ける。LAG は配線ごとに別の IF を書き、同じ `lag` を付ける |
| `circuit.multi-use` | 1契約を複数linkが参照 | 1契約=1結線。回線が2本あるなら circuits も2つ定義する |
| `path.hop-not-adjacent` | 経路の隣接ホップを結ぶlinkが無い | 経路は実在の link 上しか通れない。中間ホップ (cloudやSW) の書き漏れが典型 |
| `circuit.unused` (警告) | active な回線が未使用 | 解約済みなら `status: decommissioned` に。移行中ならそのままでよい |

## Q&A

**Q. 図が崩れる/重なるときは?**
内蔵SVG (既定) は重なりゼロを機械検証しているので、重なりが出たらバグとして報告してほしい。読みにくいだけならビューを分ける (`collapse_sites` / `include_sites`)。D2 / Mermaid は簡易出力で、新しい表現 (管・範囲など) には追従しない。

**Q. D2バイナリはどこから?** (D2 の簡易出力を SVG にしたい場合だけ必要)
Windowsは `.\scripts\install_d2.ps1` を実行すると [GitHub Releases](https://github.com/terrastruct/d2/releases) から `.tools/` に取得され自動検出される(`.tools/` は`.gitignore`対象なのでclone後に各自実行が必要)。手動で入れる場合はtar.gzを展開してPATHへ、またはリポジトリの `.tools/` に置いても自動検出される。図は内蔵SVGエンジンが描くので、通常は不要。

**Q. インターフェースを自動生成してくれないの?**
しない (設計判断)。IF宣言の強制はタイポ検出とIF一覧表の品質保証のため。書くのが手間な場合は playground でエラーを見ながら追記するのが速い。

**Q. 図とYAMLどちらを直すべき?**
内容の問題 (機器がない・線が違う) は常にYAML。見た目の問題はビューを分けて対処。`.d2`/`.mmd`/`.svg` の手編集は再生成で消えるため禁止。

**Q. 拠点が多くて全社図が読めない**
全社図は `collapse_sites: true` で拠点を畳み、詳細は `include_sites: [拠点]` の拠点別ビューに分ける。「全部入り1枚」はどのツールでも破綻する。

**Q. Mermaidがplaygroundで描画されない**
Mermaid描画はCDN (jsdelivr) から mermaid.js を取得するためオフラインでは不可。「Mermaid」タブのソースをコピーして GitHub/Obsidian に貼れば描画される。

**Q. AIにDSLを書かせたい**
[Agent Skill](../skills/nwdsl/SKILL.md) を使う。YAML の書き方、`nwdsl validate --strict` での確認、図と表の作り直しまでの手順が入っている。Claude Code では、nwdsl リポジトリの `skills/nwdsl` フォルダを、`network.yaml` を置くリポジトリの `.claude/skills/` にコピーする (`.claude/skills/nwdsl/SKILL.md` になる)。どのリポジトリでも使うなら `~/.claude/skills/` に置く。エージェントが検証と生成を実行できるよう、`nwdsl` コマンドも入れておく。

**Q. 経路 (paths) は自動計算できないの?**
しない (設計判断)。設計書に書くべきは「意図した経路」であり、明示+バリデータ検証が正。実機からのas-built取得は将来のAWX連携スコープ。

**Q. 表の「接続先」「収容先」はどこから来る?**
links からの逆引き導出。手入力ではないので図と表が食い違うことは構造的にない。

**Q. バージョン管理の運用は?**
network.yaml をGit管理し、CIで `nwdsl validate --strict` + 生成物の再生成差分チェックを回す。GitHub Actions の例:

```yaml
- run: pip install git+https://github.com/thinas1115/nwdsl
- run: nwdsl validate network/network.yaml --strict
- run: nwdsl render network/network.yaml -o docs/diagrams
- run: nwdsl tables network/network.yaml -o docs/tables.md
- run: git diff --exit-code docs/   # 再生成して差分が出たら未更新
```
