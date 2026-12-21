# nwdsl — ネットワーク構成記述 DSL

機器・回線・セグメント・ルーティングを YAML で書くと、物理構成図・論理構成図・WAN 概要図・L2 構成図・通信経路図と、設計書に貼る表(Markdown)を生成する。図はすべて同じ YAML から出るので、図同士も図と表も食い違わない。

![1つのYAMLソースから物理図・論理図・概要図・表を導出](docs/images/concept-one-source.png)

インストールせずに試すならブラウザ版の playground: https://thinas1115.github.io/nwdsl/

---

## コンセプト

構成図の箱と線には、NW エンジニアが頭の中で区別していることが込められている。ところが Visio や draw.io のファイルに残るのは箱と線の座標だけで、ある線が構内の LAN ケーブルなのか、キャリアとの回線契約なのか、BGP のピアなのかはどこにも書かれていない。人は経験で読み取れるが、機械には読めない。AI に設計書を書かせたり構成をレビューさせたりしようとすると、ここで行き詰まる。

nwdsl は、エンジニアが頭の中で区別しているものを、そのまま YAML の書き方にしたものである。

- 物理と論理を分ける。線ごとに種類(`links[].type` の `lan-cable`、`wan-circuit`、`logical`、`tunnel` など)を書く。
- 配線と回線契約を分ける。どの IF とどの IF がつながっているかは `links` に、事業者・回線番号・帯域などの契約は `circuits` に書く。
- 構成と図を分ける。構成は 1 回だけ書き、どの図に何を出すかは `views` に書く。

区別が YAML に書いてあるので、物理図・論理図・概要図や表はそこから機械的に作れるし、人も AI も同じ意味で読める。

![全て同じ線で描かれた従来の構成図(左)と、線の種類を書き分けた構成図(右)](docs/images/concept-typed-links.png)

---

## 構成図の例

以下はすべて `examples/` の YAML から生成した図そのもの。表現はどれも YAML に書いたときだけ出るので、要らない図には何も足されない。図の種類ごとに、その図で見せる表現と書き方を添える。

### 物理構成図: 拠点と回線

拠点ごとに機器を囲み、キャリア回線は青の太線で描く。回線には番号札を付け、事業者・サービス・帯域・IF を図の下の対応表にまとめる。

書き方: `links[].type: wan-circuit`、`circuits`(回線契約)　出典: [sample-corp](examples/sample-corp/)

![全社物理構成図](examples/sample-corp/generated-svg/physical-all.svg)

### 物理構成図: 構内の配線

構内の配線は IF 名付きの細線で描き、速度・媒体(`10G SMF`)を線に添える。LAG はメンバー線を楕円で束ねて `Po1 ×2` と書き、トランクのポートには `Trunk` の印を付ける(VLAN 番号は L2 構成図に出す)。冗長ペアは同じ段に横並びにする。

書き方: `links[].type: lan-cable`、`speed` / `media`、`lag`、`vlan`、`devices[].redundancy_group`　出典: [complex-lan](examples/complex-lan/)

![本社 物理構成図](examples/complex-lan/generated-svg/hq-physical.svg)

### 物理構成図: 機器の種別と無線

機器の箱の左端に種別のアイコンを付け、配色も種別で分ける。無線 LAN は AP と端末を点線で結び、SSID を添える。

書き方: `devices[].role`、`links[].type: wireless`　出典: [device-types](examples/device-types/)

![機器種別と無線の物理構成図](examples/device-types/generated-svg/physical.svg)

### L2 構成図(VLAN)

配線を VLAN ごとの色の線で描き、トランクの許可 VLAN・ネイティブ VLAN と、アクセスポートの VLAN を添える。速度・媒体と LAG の束ねは物理図と同じで、L3 スイッチの SVI を箱に出す。

書き方: `links[].vlan`、ビューに `show_vlans: true`　出典: [complex-lan](examples/complex-lan/)

![本社 L2 構成図](examples/complex-lan/generated-svg/hq-l2.svg)

### 論理構成図: ルーティング・静的経路・NAT

IF の IP アドレスとセグメントを出し、セグメントに属するサーバはセグメントの下にぶら下げる。BGP の AS はルーティングの範囲として面で囲み、ネイバー関係は網を経由する緑の破線で描く。静的経路はネクストホップへの橙の矢印(副系は破線)、NAT は IF の inside / outside と機器横の変換表で示す。

書き方: `segments`、`domains`、`links[].type: logical` と `via`、`devices[].static_routes`、`devices[].nat_rules` と `interfaces[].nat`　出典: [sample-corp](examples/sample-corp/)

![全社論理構成図](examples/sample-corp/generated-svg/logical-all.svg)

### 論理構成図: ルーティングドメイン

OSPF のエリアや EIGRP・IS-IS・RIP のように IF 単位で決まる範囲は、線に沿った帯で塗る。拠点ごとに異なる IGP を BGP で束ねる構成の例。

書き方: `domains`(`members` に `"機器ID:IF名"`、または `links[].domain`)　出典: [routing-domains](examples/routing-domains/)

![ルーティングドメインの論理構成図](examples/routing-domains/generated-svg/logical-all.svg)

### 論理構成図: ゲートウェイ冗長(HSRP / VRRP)

VIP はゲートウェイとセグメントの間の仮想ゲートウェイ(点線の楕円)として描き、各ゲートウェイの IF 端に実 IP・Active / Standby・優先度を添える。

書き方: `interfaces[].fhrp`　出典: [complex-lan](examples/complex-lan/)

![HSRP の仮想ゲートウェイを含む論理構成図](examples/complex-lan/generated-svg/logical-all.svg)

### 任意: セキュリティゾーン図

FW のセキュリティゾーンは、見せたいときにだけ作る別の図で描く。FW の IF に付けたゾーンから、つながる機器・セグメント・網を点線で囲む。ゾーンは論理の概念なので、物理図や普通の論理図には出さない。

書き方: `zones` と `interfaces[].zone`、ビューに `show_zones: true`(論理図のみ)　出典: [device-types](examples/device-types/)

![本社 セキュリティゾーン図](examples/device-types/generated-svg/zones.svg)

### WAN 概要図とトンネル

拠点を 1 つの箱に畳み、拠点間の回線だけを残す。IPsec などのトンネルは、通っている回線を紫の管で包んで示す。`links[].encap` (必須) に書いた種類で、IPsec は鍵の印、GRE over IPsec は入れ子の管、L2TP・PPTP などの L2 トンネルは緑の管で描き分ける（[tunnels](examples/tunnels/)）。

書き方: ビューに `collapse_sites: true`、`links[].type: tunnel` と `links[].encap`　出典: [sample-corp](examples/sample-corp/)

![全社WAN概要図](examples/sample-corp/generated-svg/wan-overview.svg)

論理図では、トンネルを拠点のルータから網を経由する管として描く。

出典: [two-site-ipsec](examples/two-site-ipsec/)

![インターネット VPN の論理構成図](examples/two-site-ipsec/generated-svg/logical-all.svg)

### 通信経路図(正常時・障害時)

指定した経路を赤の太線とホップ番号で強調し、ホップごとに経路を決めたプロトコルと理由を添える。障害時の図は、障害ポイント(網・機器・回線)に障害の ✕ 印を付け、正常時の経路を薄く併記する。経路に関係しない機器は薄く描く。

書き方: `paths`(`hops`、`failure`、`fallback_of`)、ビューに `type: path`　出典: [sample-corp](examples/sample-corp/)

![IP-VPN 障害時の通信経路図](examples/sample-corp/generated-svg/path-ipvpn-fail.svg)

### 障害ポイント一覧図

想定する障害ポイントを 1 枚の構成図に番号付きで示し、番号ごとの想定事象と影響を図の下の「障害ポイント一覧」にまとめる。機器・網・回線・配線のどれにも同じ障害の ✕ 印を付け、赤地の番号を添える。

書き方: `failure_points`(`target`、`event`、`impact`)、ビューに `show_failure_points: true`　出典: [sample-corp](examples/sample-corp/)

![障害ポイント一覧図](examples/sample-corp/generated-svg/failure-points.svg)

### 障害中の構成図

いま障害が起きている機器・網・回線・配線を構成図に出す。機器・網は赤枠にして障害の ✕ 印を付け、つながる線を赤破線にする。回線・配線は赤破線にして ✕ 印を付ける。

書き方: `devices[].status: down`、`clouds[].status: down`、`links[].status: down`　出典: [status-down](examples/status-down/)

![障害中の全社物理構成図](examples/status-down/generated-svg/physical.svg)

### 多拠点

拠点が増えても、機器・文字・線が重ならないように配置する。20 拠点のハブ&スポークを WAN 概要図にした例。

出典: [branch-20](examples/branch-20/)

![20拠点 WAN概要図](examples/branch-20/generated-svg/wan-overview.svg)

### 表現の一覧

| 図 | 表現 | 書き方 | 例 |
|---|---|---|---|
| 共通 | 機器種別のアイコンと配色 | `devices[].role` | 機器の種別と無線 |
| 共通 | 冗長ペアの横並び | `devices[].redundancy_group` | 構内の配線 |
| 物理 | キャリア回線の番号札と対応表 | `links[].type: wan-circuit`、`circuits` | 拠点と回線 |
| 物理 | 構内配線と IF 名 | `links[].type: lan-cable` | 構内の配線 |
| 物理 | 速度・媒体 | `links[].speed` / `media` | 構内の配線 |
| 物理 | LAG(Port-channel) | `links[].lag` | 構内の配線 |
| 物理 | トランクの印 | `links[].vlan` | 構内の配線 |
| 物理 | 無線 LAN | `links[].type: wireless` | 機器の種別と無線 |
| L2 | 許可 VLAN・ネイティブ VLAN・アクセス VLAN | `links[].vlan`、`show_vlans: true` | L2 構成図 |
| 論理 | IF の IP とセグメント、配下のサーバ | `interfaces[].ipv4` / `segment`、`segments` | ルーティング・静的経路・NAT |
| 論理 | ルーティングの範囲(面・帯) | `domains` | ルーティング・静的経路・NAT、ルーティングドメイン |
| 論理 | ネイバー関係(網経由) | `links[].type: logical`、`via` | ルーティング・静的経路・NAT |
| 論理 | 静的経路(主系・副系) | `devices[].static_routes` | ルーティング・静的経路・NAT |
| 論理 | NAT の inside / outside と変換表 | `devices[].nat_rules`、`interfaces[].nat` | ルーティング・静的経路・NAT |
| 論理 | 仮想ゲートウェイ(HSRP / VRRP) | `interfaces[].fhrp` | ゲートウェイ冗長 |
| ゾーン図(任意) | セキュリティゾーンの囲み | `zones`、`interfaces[].zone`、`show_zones: true` | セキュリティゾーン図 |
| 物理・論理・概要 | トンネルの管 (種類ごとに描き分け) | `links[].type: tunnel`、`links[].encap` | WAN 概要図とトンネル |
| 概要 | 拠点を畳む | `collapse_sites: true` | WAN 概要図とトンネル |
| 経路 | 経路の強調・障害の ✕・正常時の併記 | `paths`、`type: path` | 通信経路図 |
| 障害 | 障害ポイントの ✕ と番号、障害ポイント一覧 | `failure_points`、`show_failure_points: true` | 障害ポイント一覧図 |
| 共通 | 拠点を絞った詳細図 | `include_sites` / `exclude_sites` | 構内の配線、L2 構成図 |
| 共通 | 障害中の機器・網・回線・配線(赤枠・赤破線と ✕) | `devices[].status` / `clouds[].status` / `links[].status: down` | 障害中の構成図 |
| 共通 | 図の注記 | `views[].note` | [リファレンス](docs/reference.md) |

---

## 書き方

線の意味(`type`)を必ず書き、回線契約(`circuits`)と結線(`links`)を分け、図の描き分けは `views` で宣言する。

```yaml
nwdsl: "0.1"
network: {name: sample-corp}

sites:
  - {id: hq, name: 本社}

devices:
  - id: hq-rt01
    site: hq
    role: router
    platform: Cisco ISR4331
    interfaces:
      - {name: Gi0/0/0, ipv4: 172.16.255.1/30}

clouds:
  - {id: ipvpn, name: NTT Com IP-VPN網, kind: wan}

circuits:
  - {id: cct-ipvpn-hq, provider: NTTコミュニケーションズ, service: IP-VPN, bandwidth: 100M}

links:
  - type: wan-circuit
    endpoints: ["hq-rt01:Gi0/0/0", "ipvpn"]
    circuit: cct-ipvpn-hq

domains:
  - {id: as-hq, name: BGP AS 65001, protocol: bgp, members: [hq-rt01]}

views:
  - {id: physical, title: 物理構成図, layers: [lan-cable, wan-circuit]}
  - {id: logical,  title: 論理構成図, layers: [logical, tunnel]}
  - {id: overview, title: WAN概要図,  layers: [wan-circuit, tunnel], collapse_sites: true}
```

全フィールドは [リファレンス](docs/reference.md)、冗長構成・DMZ・専用線などの書き方は [実務パターン集](docs/patterns.md) を参照。

---

## 使い方

### playground(ブラウザ)

YAML を編集すると、その場で検証して図と表を描き直す。サンプルの読み込み、ビューの切替、SVG・PNG・表のダウンロード、ドキュメントの閲覧(Markdown のままコピーできる)もここでできる。

- インストール不要: https://thinas1115.github.io/nwdsl/ (ブラウザ内の Python で動くので、初回の読み込みに数秒かかる)
- ローカル: `nwdsl serve` で http://127.0.0.1:8321/ に起動

![playground: 左で YAML を編集すると右の図がその場で描き直される](docs/images/nwdsl-ui.png)

### CLI

[uv](https://docs.astral.sh/uv/) の場合:

```powershell
uv sync
uv run nwdsl validate examples\sample-corp\network.yaml          # 整合性の検査
uv run nwdsl render   examples\sample-corp\network.yaml -o out   # 全ビューを SVG で出力
uv run nwdsl tables   examples\sample-corp\network.yaml -o out\tables.md
uv run nwdsl schema   -o nwdsl.schema.json                       # エディタ補完用の JSON Schema
uv run nwdsl serve                                               # playground
```

pip の場合:

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -e .
.\.venv\Scripts\Activate.ps1
nwdsl validate examples\sample-corp\network.yaml
```

実行ポリシーで `Activate.ps1` が弾かれる場合は、`.\.venv\Scripts\nwdsl.exe serve` のようにフルパスで呼ぶ。

生成される表の例: [examples/sample-corp/generated/tables.md](examples/sample-corp/generated/tables.md)

図は内蔵の SVG エンジンで描く(外部ツール不要)。テキストで貼れる D2 / Mermaid の簡易出力(`--format d2` / `mermaid`)もあるが、機能を凍結しているので、上の例のうち管・範囲・静的経路・NAT・仮想ゲートウェイ・ゾーン・VLAN などは出ない。

---

## サンプル一覧

playground のサンプル選択にも同じものが並ぶ。

| サンプル | 規模 | 内容 |
|---|---|---|
| [two-site-ipsec](examples/two-site-ipsec/) | 2拠点4台 | 小規模2拠点のインターネット VPN(フレッツ + IPsec、ヤマハ機) |
| [sample-corp](examples/sample-corp/) | 3拠点10台 | 標準サンプル。IP-VPN + インターネット VPN バックアップ、BGP、静的経路、NAT、正常時・障害時の経路、障害ポイント一覧図 |
| [status-down](examples/status-down/) | 3拠点6台 | 障害中の機器・網・配線 |
| [hq-dc-cloud](examples/hq-dc-cloud/) | 3拠点10台 | 本社・DC・AWS のハイブリッド構成(広域イーサネット + Direct Connect + VPN バックアップ) |
| [routing-domains](examples/routing-domains/) | 4拠点8台 | 拠点ごとに OSPF / EIGRP / IS-IS / RIP、拠点間は BGP |
| [static-routes](examples/static-routes/) | 3拠点3台 | 静的経路の出口と主系・副系(フローティング) |
| [device-types](examples/device-types/) | 1拠点11台 | 機器種別のアイコン、無線 LAN、セキュリティゾーン図 |
| [complex-lan](examples/complex-lan/) | 2拠点19台 | 多段 LAN(FW・コア冗長 → ディストリ → アクセス、DMZ)、LAG、HSRP、L2 構成図、セキュリティゾーン図 |
| [branch-20](examples/branch-20/) | 20拠点44台 | 多拠点ハブ&スポーク(東西 DR ハブ + モバイル閉域網バックアップ) |
| [scale-50](examples/scale-50/) | 3拠点50台 | 規模の検証(本社29台の多段構成) |
| [stress/](examples/stress/) | 合成4種 | 描画の限界検証(leaf-spine / リング / 多拠点 / LAG) |

---

## ドキュメント

- [チュートリアル](docs/tutorial.md) — 最小構成から順に書いてみる
- [リファレンス](docs/reference.md) — 全フィールド、検証規則、CLI
- [実務パターン集](docs/patterns.md) — 冗長構成・網接続・専用線・DMZ・OSPF エリアなどの書き方
- [FAQ](docs/faq.md) — エラーの対処とよくある質問
- [Agent Skill](skills/nwdsl/SKILL.md) — AI エージェントに network.yaml を書かせるときに使う。Claude Code なら `skills/nwdsl` を `.claude/skills/` にコピーする
- [設計判断記録(ADR)](docs/adr/)

---

## 開発

```
src/nwdsl/     スキーマ(model.py)、検証、ビュー解決(graph.py)、内蔵SVG(render_svg.py / svg_layout.py)、表、CLI、playground
examples/      サンプルと生成物(generated-svg/ が上の図)
tests/         pytest
docs/          ドキュメント
scripts/       サンプルの一括再生成、Pages 版の書き出し
```

描画やビュー解決を変えたら `python scripts/regen_examples.py` で `examples/` の生成物を作り直す(README の図もこれで更新される)。再生成漏れは `tests/test_examples_fresh.py` が検出する。

動作環境は Python 3.11 以上(pydantic v2、PyYAML)。D2 の簡易出力を SVG にするときだけ [D2](https://github.com/terrastruct/d2/releases) v0.7 系が別に要る(Windows は `.\scripts\install_d2.ps1` で取得できる)。

---

## ライセンス

[MIT](LICENSE)
