# nwdsl — ネットワーク構成記述 DSL

ネットワークの構成を YAML に 1 回書くと、次の図と表が出る。

- 物理構成図、L2 構成図、論理構成図、WAN 概要図、通信経路図、障害ポイント一覧図(SVG)
- 設計書に貼る機器一覧・インターフェース一覧・回線一覧など(Markdown の表)

IF 名や回線を変えるときは YAML を 1 か所直して生成し直す。すべての図と表に反映される。

![1つのYAMLソースから物理図・論理図・概要図・表を導出](docs/images/concept-one-source.png)

<p align="center">
  <a href="https://thinas1115.github.io/nwdsl/"><img src="docs/images/open-playground.svg" width="260" alt="ブラウザで試す"></a>
</p>

[![playground: 左で YAML を編集すると右の図がその場で描き直される](docs/images/nwdsl-ui.png)](https://thinas1115.github.io/nwdsl/)

左に YAML を書くと、右の図がその場で描き直される。

---

## はじめに

本社と支店を IP-VPN でつなぐ構成。このまま `network.yaml` に保存するか、[playground](https://thinas1115.github.io/nwdsl/) の左側に貼る。手元で動かす場合は、先に[インストール](#インストール)する。

```yaml
nwdsl: "0.1"

network:
  name: my-first-network

sites:
  - {id: hq,  name: 本社}
  - {id: br1, name: 支店}

devices:
  - id: hq-rt01
    site: hq
    role: router
    platform: Cisco ISR1100
    interfaces:
      - {name: Gi0/0/0, description: IP-VPN アクセス回線}
      - {name: Gi0/1/0}
  - id: hq-sw01
    site: hq
    role: l2switch
    platform: Cisco Catalyst 1000
    interfaces:
      - {name: Gi1/0/1}
  - id: br1-rt01
    site: br1
    role: router
    platform: Cisco ISR1100
    interfaces:
      - {name: Gi0/0/0, description: IP-VPN アクセス回線}
      - {name: Gi0/1/0}
  - id: br1-sw01
    site: br1
    role: l2switch
    platform: Cisco Catalyst 1000
    interfaces:
      - {name: Gi1/0/1}

clouds:
  - {id: ipvpn, name: IP-VPN網, kind: wan}

circuits:   # 回線の契約
  - {id: cct-ipvpn-hq, provider: NTTコミュニケーションズ, service: IP-VPN,
     circuit_id: N-000001, bandwidth: 100M}
  - {id: cct-ipvpn-br1, provider: NTTコミュニケーションズ, service: IP-VPN,
     circuit_id: N-000002, bandwidth: 50M}

links:      # 配線と回線
  - {type: lan-cable,   endpoints: ["hq-rt01:Gi0/1/0", "hq-sw01:Gi1/0/1"]}
  - {type: lan-cable,   endpoints: ["br1-rt01:Gi0/1/0", "br1-sw01:Gi1/0/1"]}
  - {type: wan-circuit, endpoints: ["hq-rt01:Gi0/0/0", "ipvpn"],  circuit: cct-ipvpn-hq}
  - {type: wan-circuit, endpoints: ["br1-rt01:Gi0/0/0", "ipvpn"], circuit: cct-ipvpn-br1}

views:      # 出す図
  - {id: physical, title: 物理構成図, layers: [lan-cable, wan-circuit]}
```

検証して描く。

```powershell
uv run nwdsl validate network.yaml
# OK: エラー 0件 / 警告 0件

uv run nwdsl render network.yaml -o diagrams
# wrote diagrams\physical.svg
```

![IP-VPN でつないだ 2 拠点の物理構成図](docs/tutorial/step2/generated-svg/physical.svg)

- 線は `links` に書き、何の線かを `type` で宣言する。`lan-cable` は構内の配線、`wan-circuit` はキャリア回線、`logical` はルーティングのネイバー関係、`tunnel` は IPsec などのトンネル、`wireless` は無線。種類ごとに線の描き方が変わる。
- 線の端は `"機器ID:IF名"` で書く。
- 回線は、契約(事業者・回線番号・帯域)を `circuits` に、どの IF に挿さっているかを `links` に書く。
- 図は `views` に 1 つずつ書く。`layers` に並べた種類の線だけが出る。構成はそのままで、`views` を足せば別の図が出る。

この続き(IP アドレス、ルーティング、通信経路、表)は [チュートリアル](docs/tutorial.md) で順に書ける。

---

## インストール

Python 3.11 以上が要る。図は内蔵の SVG エンジンで描くので、ほかのツールは要らない。

[uv](https://docs.astral.sh/uv/) の場合:

```powershell
git clone https://github.com/thinas1115/nwdsl.git ; cd nwdsl
uv sync
uv run nwdsl --help
```

pip の場合:

```powershell
git clone https://github.com/thinas1115/nwdsl.git ; cd nwdsl
python -m venv .venv
.\.venv\Scripts\pip install -e .
.\.venv\Scripts\Activate.ps1
nwdsl --help
```

実行ポリシーで `Activate.ps1` が弾かれる場合は、`.\.venv\Scripts\nwdsl.exe --help` のようにフルパスで呼ぶ。以降のコマンドは uv の書き方で書く。pip の場合は先頭の `uv run` を外して読む。

---

## 使い方

### playground で書く

```powershell
uv run nwdsl serve      # http://127.0.0.1:8321/ が開く
```

左で YAML を編集すると、その場で検証して右の図と表を描き直す。サンプルの読み込み、ビューの切替、SVG・PNG・表のダウンロード、ドキュメントの閲覧(Markdown のままコピーできる)もここでできる。[ブラウザ版](https://thinas1115.github.io/nwdsl/)も同じ画面で、初回の読み込みに数秒かかる。

### コマンドで検証・生成する

```powershell
uv run nwdsl validate examples\sample-corp\network.yaml                     # 整合性の検査
uv run nwdsl render   examples\sample-corp\network.yaml -o out              # 全ビューを SVG で出力
uv run nwdsl tables   examples\sample-corp\network.yaml -o out\tables.md    # 設計書に貼る表
uv run nwdsl schema   -o nwdsl.schema.json                                  # エディタ補完用の JSON Schema
```

`validate` は、宣言していない IF や機器を指した線、契約を書き忘れた回線などを見つける。エラーがあると `render` と `tables` も止まる。

```powershell
uv run nwdsl validate network.yaml
# [ERROR] ref.interface: link links[0] (hq-rt01:Gi0/1/0 -- hq-sw01:Gi1/0/99):
#   device 'hq-sw01' に interface 'Gi1/0/99' が宣言されていません
# NG: エラー 1件 / 警告 0件
```

`tables` は次のような表を出す。全体は [sample-corp の tables.md](examples/sample-corp/generated/tables.md)。

| 回線ID | 事業者 | サービス | 回線番号 | 帯域 | 状態 | 収容先 | 備考 |
|---|---|---|---|---|---|---|---|
| cct-ipvpn-hq | NTTコミュニケーションズ | IP-VPN | N-000001 | 100M | 利用中 | 本社 hq-rt01 Gi0/0/0 | - |
| cct-ipvpn-br1 | NTTコミュニケーションズ | IP-VPN | N-000002 | 50M | 利用中 | 支店 br1-rt01 Gi0/0/0 | - |

`render` に `--format d2` / `mermaid` を付けると、テキストで貼れる簡易出力になる。機能を凍結しているので、下の例のうちトンネルの管・ルーティングの範囲・静的経路・NAT・仮想ゲートウェイ・ゾーン・VLAN などは出ない。D2 の簡易出力を SVG にするときだけ [D2](https://github.com/terrastruct/d2/releases) v0.7 系が要る(Windows は `.\scripts\install_d2.ps1` で取得できる)。

### AI エージェントに書かせる

[Agent Skill](skills/nwdsl/SKILL.md) を使う。Claude Code なら、`skills/nwdsl` フォルダを自分のプロジェクトの `.claude/skills/` にコピーすると、`network.yaml` の作成・検証・図の生成を任せられる。

---

## 描ける図

図はすべて `examples/` の YAML から生成したもの。YAML は要点だけの抜粋なので、全体は「出典」のサンプルを見る。どの表現も、YAML に書いたときだけ図に出る。

### 物理構成図: 拠点と回線

機器を拠点ごとに囲み、キャリア回線を青の太線で描く。網は接続先の上まで横に広げ、回線をまっすぐ下ろす。回線には番号札を付け、事業者・サービス・帯域・IF を図の下の対応表にまとめる。

```yaml
circuits:
  - {id: cct-ipvpn-hq, provider: NTTコミュニケーションズ, service: IP-VPN, bandwidth: 100M}
links:
  - {type: wan-circuit, endpoints: ["hq-rt01:Gi0/0/0", "ipvpn"], circuit: cct-ipvpn-hq}
```

出典: [sample-corp](examples/sample-corp/)

![全社物理構成図](examples/sample-corp/generated-svg/physical-all.svg)

### 物理構成図: 構内の配線

配線を IF 名付きの細線で描き、速度・媒体(`10G SMF`)を添える。LAG はメンバー線を楕円で束ねて `Po1 ×2` と書く。トランクのポートには `Trunk` の印を付ける。同じ `redundancy_group` の機器は横に並べる。

```yaml
links:
  - {type: lan-cable, endpoints: ["hq-core01:Te1/0/2", "hq-core02:Te1/0/2"],
     lag: Po1, speed: 10G, media: DAC}
  - {type: lan-cable, endpoints: ["hq-core01:Te1/0/6", "hq-core02:Te1/0/6"],
     lag: Po1, speed: 10G, media: DAC}
```

出典: [complex-lan](examples/complex-lan/)

![本社 物理構成図](examples/complex-lan/generated-svg/hq-physical.svg)

### 物理構成図: 機器の種別と無線

`role` に書いた種別で、箱の左端のアイコンと配色が変わる。無線 LAN は AP と端末を点線で結び、SSID を添える。

```yaml
links:
  - {type: wireless, endpoints: ["ap01:Radio0", "pc02:wlan0"], description: SSID corp}
```

出典: [device-types](examples/device-types/)

![機器種別と無線の物理構成図](examples/device-types/generated-svg/physical.svg)

### L2 構成図(VLAN)

配線を VLAN ごとの色の線で描き、トランクの許可 VLAN・ネイティブ VLAN と、アクセスポートの VLAN を添える。L3 スイッチの SVI は箱の中に出る。速度・媒体と LAG の束ねは物理構成図と同じ。

```yaml
links:
  - {type: lan-cable, endpoints: ["hq-core01:Te1/0/3", "hq-dist01:Te1/1/1"],
     vlan: {mode: trunk, vlans: "10,20", native: 999}}
views:
  - {id: hq-l2, title: 本社 L2 構成図 (VLAN), layers: [lan-cable], include_sites: [hq], show_vlans: true}
```

出典: [complex-lan](examples/complex-lan/)

![本社 L2 構成図](examples/complex-lan/generated-svg/hq-l2.svg)

### 論理構成図: IP アドレス・ルーティング・NAT

IF の IP アドレスを機器の箱に出し、セグメントの下にサーバをぶら下げる。

- BGP の AS は機器を囲む面、ネイバー関係は網を通る緑の破線
- 静的経路はネクストホップへの橙の矢印。副系は破線
- NAT は IF の行の `inside` / `outside` と、機器の横の変換表

```yaml
domains:
  - {id: as-hq, name: BGP AS 65001, protocol: bgp, members: [hq-rt01]}
links:
  - {type: logical, endpoints: ["hq-rt01", "osk-rt01"], via: ipvpn, description: BGP}
devices:
  - id: hq-rt02
    interfaces:
      - {name: Gi0/0/0, ipv4: 203.0.113.10/29, nat: outside}
    static_routes:
      - {prefix: 0.0.0.0/0, next_hop: 203.0.113.9}
    nat_rules:
      - {type: dynamic-napt, inside: 10.1.0.0/16}
```

出典: [sample-corp](examples/sample-corp/)

![全社論理構成図](examples/sample-corp/generated-svg/logical-all.svg)

### 論理構成図: OSPF などの範囲

OSPF のエリアや EIGRP・IS-IS・RIP のように IF 単位で決まる範囲は、線に沿った帯で塗る。どの線までがエリアに入るかが分かる。下は、拠点ごとに異なる IGP を BGP でつなぐ構成。

```yaml
domains:
  - {id: ospf-hq, name: OSPF Area 0, protocol: ospf}   # links[].domain から指す
  - {id: rip-lab, name: RIPv2, protocol: rip, members: ["lab-rt01:lan1"]}   # IF を並べる
```

出典: [routing-domains](examples/routing-domains/)

![ルーティングドメインの論理構成図](examples/routing-domains/generated-svg/logical-all.svg)

### 論理構成図: ゲートウェイ冗長(HSRP / VRRP)

仮想 IP を、ゲートウェイとセグメントの間の仮想ゲートウェイ(点線の楕円)として描く。各ゲートウェイの IF 端に実 IP・Active / Standby・優先度が付く。

```yaml
interfaces:
  - {name: Vlan10, ipv4: 10.1.10.2/24, segment: hq-server,
     fhrp: {protocol: hsrp, vip: 10.1.10.1, role: active, group: 10, priority: 110}}
```

出典: [complex-lan](examples/complex-lan/)

![HSRP の仮想ゲートウェイを含む論理構成図](examples/complex-lan/generated-svg/logical-all.svg)

### セキュリティゾーン図

FW の IF に付けたゾーンごとに、つながる機器・セグメント・網を点線で囲む。`show_zones: true` を付けた論理図にだけ出る。

```yaml
devices:
  - id: fw01
    interfaces:
      - {name: dmz, ipv4: 192.168.10.1/24, segment: dmz, zone: dmz}
zones:
  - {id: dmz, name: DMZ, level: dmz}
views:
  - {id: zones, title: 本社 セキュリティゾーン図, layers: [logical], show_zones: true}
```

出典: [device-types](examples/device-types/)

![本社 セキュリティゾーン図](examples/device-types/generated-svg/zones.svg)

### WAN 概要図とトンネル

`collapse_sites: true` で拠点を 1 つの箱に畳み、拠点間の線だけを残す。トンネルは、通っている回線を紫の管で包んで示す。

```yaml
links:
  - {type: tunnel, endpoints: ["hq-rt02:Tunnel0", "osk-rt01:Tunnel0"],
     via: internet, encap: ipsec, description: バックアップVPN}
views:
  - {id: wan-overview, title: 全社WAN概要図, layers: [wan-circuit, tunnel], collapse_sites: true}
```

出典: [sample-corp](examples/sample-corp/)

![全社WAN概要図](examples/sample-corp/generated-svg/wan-overview.svg)

`encap`(必須)に書いた種類で管の描き方が変わる。IPsec は鍵の印、GRE over IPsec は入れ子の管、L2TP・PPTP などの L2 トンネルは緑の管になる(例: [tunnels](examples/tunnels/))。

論理構成図では、拠点のルータから網を通る管として描く。

出典: [two-site-ipsec](examples/two-site-ipsec/)

![インターネット VPN の論理構成図](examples/two-site-ipsec/generated-svg/logical-all.svg)

### 通信経路図(正常時・障害時)

通る機器と網を `hops` に順に書くと、経路を赤の太線とホップ番号で強調し、経路を決めたプロトコルと理由を添える。障害時の図では、障害の箇所に ✕ を付け、正常時の経路を薄く併記する。経路に関係しない機器は薄く描く。

```yaml
paths:
  - id: hq-osk-backup
    title: 本社→大阪 (IP-VPN障害時)
    failure: [ipvpn]                # 障害の箇所
    fallback_of: hq-osk-normal      # 正常時の経路
    hops:
      - {node: hq-sw01}
      - {node: hq-rt02,  protocol: HSRP,  note: standbyがactive昇格}
      - {node: internet, protocol: IPsec, note: インターネット網経由}
      - {node: osk-rt01, protocol: BGP,   note: IPsecトンネルへ経路切替}
      - {node: osk-sw01}
views:
  - {id: path-ipvpn-fail, title: 通信経路 本社→大阪 (IP-VPN障害時), type: path, path: hq-osk-backup}
```

出典: [sample-corp](examples/sample-corp/)

![IP-VPN 障害時の通信経路図](examples/sample-corp/generated-svg/path-ipvpn-fail.svg)

### 障害ポイント一覧図

想定する障害の箇所(機器・網・回線・配線)に ✕ と番号を付け、番号ごとの想定事象と影響を図の下の一覧にまとめる。

```yaml
failure_points:
  - {id: fp-cct-ipvpn-hq, target: cct-ipvpn-hq, event: 回線断,
     impact: BGP 断。大阪とはインターネット VPN で継続}
views:
  - {id: failure-points, title: 障害ポイント一覧図, layers: [lan-cable, wan-circuit],
     show_failure_points: true}
```

出典: [sample-corp](examples/sample-corp/)

![障害ポイント一覧図](examples/sample-corp/generated-svg/failure-points.svg)

### 障害中の構成図

いま止まっている機器・網・回線・配線に `status: down` を書くと、✕ を付けて描く。機器と網は赤枠に、回線・配線と、止まった機器・網につながる線は赤の破線になる。

```yaml
clouds:
  - {id: ipvpn, name: IP-VPN網, kind: wan, status: down}
```

出典: [status-down](examples/status-down/)

![障害中の全社物理構成図](examples/status-down/generated-svg/physical.svg)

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
| 論理 | IF の IP とセグメント、配下のサーバ | `interfaces[].ipv4` / `segment`、`segments` | IP アドレス・ルーティング・NAT |
| 論理 | ルーティングの範囲(面・帯) | `domains` | IP アドレス・ルーティング・NAT、OSPF などの範囲 |
| 論理 | ネイバー関係(網経由) | `links[].type: logical`、`via` | IP アドレス・ルーティング・NAT |
| 論理 | 静的経路(主系・副系) | `devices[].static_routes` | IP アドレス・ルーティング・NAT |
| 論理 | NAT の inside / outside と変換表 | `devices[].nat_rules`、`interfaces[].nat` | IP アドレス・ルーティング・NAT |
| 論理 | 仮想ゲートウェイ(HSRP / VRRP) | `interfaces[].fhrp` | ゲートウェイ冗長 |
| ゾーン図(任意) | セキュリティゾーンの囲み | `zones`、`interfaces[].zone`、`show_zones: true` | セキュリティゾーン図 |
| 物理・論理・概要 | トンネルの管 (種類ごとに描き分け) | `links[].type: tunnel`、`links[].encap` | WAN 概要図とトンネル |
| 概要 | 拠点を畳む | `collapse_sites: true` | WAN 概要図とトンネル |
| 経路 | 経路の強調・障害の ✕・正常時の併記 | `paths`、`type: path` | 通信経路図 |
| 障害 | 障害ポイントの ✕ と番号、障害ポイント一覧 | `failure_points`、`show_failure_points: true` | 障害ポイント一覧図 |
| 共通 | 拠点を絞った詳細図 | `include_sites` / `exclude_sites` | 構内の配線、L2 構成図 |
| 共通 | 障害中の機器・網・回線・配線(赤枠・赤破線と ✕) | `devices[].status` / `clouds[].status` / `links[].status: down` | 障害中の構成図 |
| 共通 | 拠点と網を上から段に並べる | `views[].tiers` | [実務パターン集](docs/patterns.md) の「中継拠点」 |
| 共通 | 図の注記 | `views[].note` | [リファレンス](docs/reference.md) |

全フィールドと検証規則は [リファレンス](docs/reference.md)、冗長構成・DMZ・専用線などの書き方は [実務パターン集](docs/patterns.md) にある。

---

## サンプル一覧

`stress/` 以外は、playground のサンプル選択からも開ける。

| サンプル | 規模 | 内容 |
|---|---|---|
| [two-site-ipsec](examples/two-site-ipsec/) | 2拠点4台 | 小規模2拠点のインターネット VPN(フレッツ + IPsec、ヤマハ機) |
| [sample-corp](examples/sample-corp/) | 3拠点10台 | 標準サンプル。IP-VPN + インターネット VPN バックアップ、BGP、静的経路、NAT、正常時・障害時の経路、障害ポイント一覧図 |
| [status-down](examples/status-down/) | 3拠点6台 | 障害中の機器・網・配線 |
| [hq-dc-cloud](examples/hq-dc-cloud/) | 3拠点10台 | 本社・DC・AWS のハイブリッド構成(広域イーサネット + Direct Connect + VPN バックアップ) |
| [routing-domains](examples/routing-domains/) | 4拠点8台 | 拠点ごとに OSPF / EIGRP / IS-IS / RIP、拠点間は BGP |
| [tunnels](examples/tunnels/) | 6拠点7台 | トンネルの種類の描き分け(IPsec / GRE / L2 トンネル) |
| [static-routes](examples/static-routes/) | 3拠点3台 | 静的経路の出口と主系・副系(フローティング) |
| [device-types](examples/device-types/) | 1拠点11台 | 機器種別のアイコン、無線 LAN、セキュリティゾーン図 |
| [complex-lan](examples/complex-lan/) | 2拠点19台 | 多段 LAN(FW・コア冗長 → ディストリ → アクセス、DMZ)、LAG、HSRP、L2 構成図、セキュリティゾーン図 |
| [three-tier](examples/three-tier/) | 7拠点13台 | センタ・中継網・AP(中継拠点)・アクセス網・拠点を段に並べた図 |
| [branch-20](examples/branch-20/) | 20拠点44台 | 多拠点ハブ&スポーク(東西 DR ハブ + モバイル閉域網バックアップ) |
| [scale-50](examples/scale-50/) | 3拠点50台 | 規模の検証(本社29台の多段構成) |
| [stress/](examples/stress/) | 合成4種 | 描画の限界検証(leaf-spine / リング / 多拠点 / LAG) |

---

## ドキュメント

- [チュートリアル](docs/tutorial.md) — 1 拠点 2 台から始めて、物理・論理・概要・経路の図と表まで書く
- [リファレンス](docs/reference.md) — 全フィールド、検証規則、CLI
- [実務パターン集](docs/patterns.md) — 冗長構成・網接続・専用線・DMZ・OSPF エリアなどの書き方
- [FAQ](docs/faq.md) — エラーの対処とよくある質問
- [Agent Skill](skills/nwdsl/SKILL.md) — AI エージェントに YAML を書かせるための手順書

---

## 開発

```
src/nwdsl/     スキーマ(model.py)、検証、ビュー解決(graph.py)、内蔵SVG(render_svg.py / svg_layout.py)、表、CLI、playground
examples/      サンプルと生成物(generated-svg/ が上の図)
tests/         pytest
docs/          ドキュメント(docs/adr/ は開発者向けの設計判断記録)
scripts/       サンプルの一括再生成、Pages 版の書き出し
```

描画やビュー解決を変えたら `python scripts/regen_examples.py` で `examples/` の生成物を作り直す(README の図もこれで更新される)。再生成漏れは `tests/test_examples_fresh.py` が検出する。

---

## ライセンス

[MIT](LICENSE)
