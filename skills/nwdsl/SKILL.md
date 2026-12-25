---
name: nwdsl
description: nwdsl の network.yaml を書く・直すとき、そこから構成図や設計書の表を作るときに使う。ネットワーク構成図を YAML で管理しているリポジトリ、nwdsl validate のエラー対応、要件や変更提案に合わせて構成を足すときにも使う。
---

# nwdsl で構成を書いて図と表を作る

nwdsl はネットワーク構成を YAML (`network.yaml`) で書き、構成図 (SVG) と設計書向けの表 (Markdown) を生成するツール。

## 決まりごと

- 構成の事実は `network.yaml` にだけ書く。図 (`.svg` / `.d2` / `.mmd`) と表 (`tables.md`) は生成物なので手で直さない。中身が違うなら YAML を直して作り直す。
- 図は既定の内蔵 SVG (`--format svg`) を使う。D2 / Mermaid は簡易出力で、管・範囲・NAT 表などの新しい表現は出ない。
- ID は他の場所 (要件、チケット、別ファイル) から参照される前提で扱い、既存の ID を勝手に変えない。機器は `拠点-役割連番` (例: `hq-rt01`)。
- 未定義のフィールドはエラーになる。分からないフィールドを推測で足さず、JSON Schema かリファレンスで確かめる。
- IF は自動では作られない。link の端点に使う IF は、必ず `devices[].interfaces` に書く。

## 手順

1. 構文を手元に用意する: `nwdsl schema -o nwdsl.schema.json`。YAML の先頭に `# yaml-language-server: $schema=./nwdsl.schema.json` を付けるとエディタで補完が効く。
2. 既存の `network.yaml` を読み、足したいものに近いサンプルを探す (下の「サンプル」)。
3. YAML を編集する。
4. `nwdsl validate network.yaml --strict` を実行し、エラーが 0 件になるまで直す。エラー文は直し方を書いてあるので、それに従う (例: 「構内配線は lan-cable を使用してください」)。
5. 図と表を作り直す:
   ```
   nwdsl render network.yaml -o diagrams
   nwdsl tables network.yaml -o diagrams/tables.md
   ```
6. 出力した SVG を開いて、足した機器や線が意図した図に出ているか確かめる。出ていないときは、ビューの `layers` / `include_sites` / `show_l3` などを見直す。

`nwdsl` が入っていなければ、nwdsl のリポジトリで `uv sync` (または `pip install -e .`) してから `uv run nwdsl ...` で実行する。

## 書き方の要点

トップレベル: `nwdsl: "0.1"`、`network` (必須)、`sites`、`devices`、`clouds`、`circuits`、`links`、`segments`、`domains`、`zones`、`paths`、`failure_points`、`views`。

links の `type` で線の意味が決まる。迷ったらここを見る:

| type | 使う場面 | 端点 | 制約 |
|---|---|---|---|
| `lan-cable` | 同じ拠点内の物理配線 | `機器:IF` | 拠点をまたげない。`speed` / `media` / `lag` / `vlan` はこれだけ |
| `wireless` | AP と端末の無線 | `機器:IF` | 同じ拠点内 |
| `wan-circuit` | キャリア回線 (専用線、IP-VPN、インターネット) | `機器:IF` か網 (`clouds` の ID) | `circuit` 必須。1 契約 = 1 本 |
| `logical` | L3 のつながり、ルーティングのネイバー | `機器` か `機器:IF` | 網は端点にできない。網を通るときは `via` |
| `tunnel` | IPsec / GRE / L2TP などのトンネル。種類は `encap` で必須 (内側から順。例 `[gre, ipsec]`。description には種類でなく用途を書く) | `機器` か `機器:IF` | 網は端点にできない |

よくある書き分け:

- 回線が 2 本なら `circuits` も 2 つ書く (`circuit.multi-use` を避ける)。
- 拠点間を `lan-cable` で結ばない。専用線は `wan-circuit`、VPN は `tunnel`。
- OSPF エリアや BGP AS は機器の属性ではなく `domains` に書く。IF 単位なら `links[].domain` か `members: ["機器:IF"]`、機器単位なら `members: [機器ID]`。
- HSRP / VRRP は `interfaces[].fhrp`、NAT は `interfaces[].nat` と `devices[].nat_rules`。NAT の種別は `static-nat` / `dynamic-nat` / `static-napt` / `dynamic-napt`。
- 静的経路 (`static_routes`) は全部を書かない。図で伝えたい経路 (デフォルトルートの出口、フローティングの主系と副系など) だけを書く。
- トランクの許可 VLAN は `links[].vlan` に書き、VLAN まで見せたい図は `show_vlans: true` のビューを作る。物理図には `Trunk` とだけ出る。
- セキュリティゾーンは FW の IF の `zone` に書き、`show_zones: true` の論理図ビューでだけ描かれる。
- 経路 (`paths`) は自動計算されない。意図した経路を、実在する link をたどるホップで書く。
- 想定する障害点は `failure_points` に書き、`show_failure_points: true` のビューで番号付きの一覧図にする。いま止まっている機器・網・接続は `status: down`。

ビューの定番:

```yaml
views:
  - {id: physical, title: 物理構成図, layers: [lan-cable, wireless, wan-circuit]}
  - {id: logical,  title: 論理構成図, layers: [logical, tunnel]}
  - {id: overview, title: 全社概要図, layers: [wan-circuit, tunnel], collapse_sites: true}
  - {id: hq,       title: 本社詳細,   include_sites: [hq]}
```

網を 2 つ以上はさむ階層 (拠点 ― 網 ― 中継拠点 ― 網 ― センタ) を上下の段で見せたいビューには、`tiers: [[dc], [core], [ap1, ap2], [access], [br1, br2]]` のように、上の段から順に拠点と網の ID を書く。書かなければ網は上に横一列で並ぶ。

拠点が多くて読めない図は、1 枚に詰め込まず `collapse_sites` と `include_sites` でビューを分ける。

## よく出るエラー

| コード | 直し方 |
|---|---|
| `ref.interface` | 端点の IF を `devices[].interfaces` に足す |
| `ref.endpoint` | ID の綴りを確認する。網なら `clouds` に定義があるか |
| `link.circuit-required` | `circuits` に契約を足し、link に `circuit:` を付ける |
| `link.circuit-forbidden` | `circuit` は `wan-circuit` にだけ付ける |
| `link.encap-required` | tunnel に `encap` (例: `ipsec`) を書く |
| `link.lan-cross-site` | 拠点間は `wan-circuit` か `tunnel` にする |
| `link.port-reuse` | 同じ物理ポートを 2 本で使っている。IF を分ける (LAG は `lag` を付けて別 IF で書く) |
| `circuit.multi-use` | 回線ごとに `circuits` を分ける |
| `path.hop-not-adjacent` | 経路の間に挟まる網やスイッチのホップが抜けている |
| `circuit.unused` (警告) | 解約済みなら `status: decommissioned`。`--strict` ではエラーになる |

全コードはリファレンスの「バリデーション規則」にある。

## 要件や変更提案と組み合わせる

要件 (仕様書、OpenSpec の spec、チケットなど) と一緒に管理するときは、役割を分ける。

- 要件側には「何を満たすか」を書き、構成は nwdsl の ID で参照する (例: 「site `hq` は異なる provider の `wan-circuit` を 2 本以上持つ」)。
- 構成の変更は `network.yaml` の編集で行い、図と表は生成コマンドに任せる。
- 変更のタスクには次を入れておく:
  ```markdown
  - [ ] network.yaml に変更を反映
  - [ ] nwdsl validate --strict がエラー 0 件
  - [ ] 図と表を再生成してコミット
  - [ ] 対象のビューに変更が出ていることを確認
  ```

生成物の更新漏れを CI で見つける例 (GitHub Actions):

```yaml
- run: pip install git+https://github.com/thinas1115/nwdsl
- run: nwdsl validate network/network.yaml --strict
- run: nwdsl render network/network.yaml -o docs/diagrams
- run: nwdsl tables network/network.yaml -o docs/tables.md
- run: git diff --exit-code docs/
```

## 参照先

- 全フィールドと検証規則: https://github.com/thinas1115/nwdsl/blob/main/docs/reference.md
- 実務の書き方 (冗長、網接続、専用線、DMZ、LAG、OSPF エリア、ビューの組み方): https://github.com/thinas1115/nwdsl/blob/main/docs/patterns.md
- エラーと Q&A: https://github.com/thinas1115/nwdsl/blob/main/docs/faq.md

## サンプル

https://github.com/thinas1115/nwdsl/tree/main/examples

| サンプル | 内容 |
|---|---|
| `two-site-ipsec` | 小規模 2 拠点のインターネット VPN |
| `sample-corp` | 3 拠点。IP-VPN + VPN バックアップ、BGP、静的経路、NAT、正常時と障害時の経路 |
| `hq-dc-cloud` | 本社・DC・AWS のハイブリッド |
| `routing-domains` | OSPF / EIGRP / IS-IS / RIP と拠点間 BGP |
| `static-routes` | 静的経路の出口と主系・副系 |
| `tunnels` | トンネルの種類 (GRE / IPsec / L2TP など) |
| `status-down` | 障害中の機器・網・配線 |
| `device-types` | 機器種別、無線 LAN、セキュリティゾーン図 |
| `complex-lan` | 多段 LAN、LAG、HSRP、L2 構成図 |
| `three-tier` | センタ・中継網・AP・アクセス網・拠点の 3 層。`tiers` で段に並べた図 |
| `branch-20` | 20 拠点のハブ&スポーク |
