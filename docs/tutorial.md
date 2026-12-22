# チュートリアル

本社と支店の 2 拠点を IP-VPN でつなぐ小さな構成を、1 台ずつ足しながら書いていく。物理構成図・論理構成図・WAN 概要図・通信経路図・表まで出すと、nwdsl の書き方をひととおり使うことになる。30 分ほどで終わる。

各段階の YAML は [docs/tutorial/](tutorial/) に置いてある(`step1/network.yaml` 〜 `step4/network.yaml`)。途中から試すときや、書いたものと見比べたいときに使ってほしい。載せている図はその YAML から生成したものそのまま。

## 0. 準備

いちばん手軽なのはブラウザ版の playground(https://thinas1115.github.io/nwdsl/ )。インストールは要らず、左に YAML を貼ると右に図が出る。このチュートリアルも、画面上部の「リファレンス」から開くドキュメント欄で読める。

手元で動かす場合は [uv](https://docs.astral.sh/uv/) か pip で入れる。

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

実行ポリシーで `Activate.ps1` が弾かれる場合は、`.\.venv\Scripts\nwdsl.exe --help` のようにフルパスで呼ぶ。以降のコマンドは uv の書き方(`uv run nwdsl ...`)で書く。pip の場合は先頭の `uv run` を外して読む。

`uv run nwdsl serve` を実行すると、playground が手元で http://127.0.0.1:8321/ に開く。図は内蔵の SVG エンジンで描くので、ほかのツールは要らない。

## 1. 1 拠点・2 台・1 本の配線

`network.yaml` を作る。

```yaml
nwdsl: "0.1"

network:
  name: my-first-network

sites:
  - id: hq
    name: 本社

devices:
  - id: hq-rt01
    site: hq
    role: router
    platform: Cisco ISR1100
    interfaces:
      - name: Gi0/1/0
  - id: hq-sw01
    site: hq
    role: l2switch
    platform: Cisco Catalyst 1000
    interfaces:
      - name: Gi1/0/1

links:
  - type: lan-cable
    endpoints: ["hq-rt01:Gi0/1/0", "hq-sw01:Gi1/0/1"]

views:
  - id: physical
    title: 物理構成図
    layers: [lan-cable]
```

押さえておくこと:

- 線は `links` に書き、何の線かを `type` で必ず宣言する。`lan-cable` は構内の配線。
- 線の端は `"機器ID:IF名"` で書く。その IF は `devices` の `interfaces` に書いておく必要がある(書き間違いを検出するため)。
- `role` で機器の種別を決める。図では箱の左端のアイコンと色が種別ごとに変わる。
- 図は `views` に 1 つずつ宣言する。`layers` はその図に出す線の種類。

検証して描く:

```powershell
uv run nwdsl validate network.yaml
# OK: エラー 0件 / 警告 0件

uv run nwdsl render network.yaml -o diagrams
# wrote diagrams\physical.svg
```

![1 拠点・2 台の物理構成図](tutorial/step1/generated-svg/physical.svg)

## 2. 支店を足して IP-VPN でつなぐ

支店と IP-VPN を足す。キャリアから買う回線は、契約の情報(`circuits`)と、どこに挿さっているか(`links`)に分けて書く。IP-VPN のように多拠点が乗る網は `clouds` に 1 つ書き、各拠点の回線の端にする。

```yaml
sites:
  - id: hq
    name: 本社
  - id: br1
    name: 支店

devices:
  # hq-rt01 に WAN 側の IF を足す
  - id: hq-rt01
    ...
    interfaces:
      - name: Gi0/0/0
        description: IP-VPN アクセス回線
      - name: Gi0/1/0
  # 支店の機器を足す
  - id: br1-rt01
    site: br1
    role: router
    platform: Cisco ISR1100
    interfaces:
      - name: Gi0/0/0
        description: IP-VPN アクセス回線
      - name: Gi0/1/0
  - id: br1-sw01
    site: br1
    role: l2switch
    platform: Cisco Catalyst 1000
    interfaces:
      - name: Gi1/0/1

clouds:
  - id: ipvpn
    name: IP-VPN網
    kind: wan

circuits:
  - id: cct-ipvpn-hq
    provider: NTTコミュニケーションズ
    service: IP-VPN
    circuit_id: N-000001   # 事業者が発行した回線番号
    bandwidth: 100M
  - id: cct-ipvpn-br1
    provider: NTTコミュニケーションズ
    service: IP-VPN
    circuit_id: N-000002
    bandwidth: 50M

links:
  - type: lan-cable
    endpoints: ["hq-rt01:Gi0/1/0", "hq-sw01:Gi1/0/1"]
  - type: lan-cable
    endpoints: ["br1-rt01:Gi0/1/0", "br1-sw01:Gi1/0/1"]
  # 回線: 機器の IF と網を wan-circuit で結び、契約を circuit で指す
  - type: wan-circuit
    endpoints: ["hq-rt01:Gi0/0/0", "ipvpn"]
    circuit: cct-ipvpn-hq
  - type: wan-circuit
    endpoints: ["br1-rt01:Gi0/0/0", "ipvpn"]
    circuit: cct-ipvpn-br1

views:
  - id: physical
    title: 物理構成図
    layers: [lan-cable, wan-circuit]
```

全体は [step2/network.yaml](tutorial/step2/network.yaml)。描くと、拠点ごとに機器が囲まれ、回線が青の太線で網につながる。線の横には事業者・サービス・帯域と IF 名が出る。

![IP-VPN でつないだ 2 拠点の物理構成図](tutorial/step2/generated-svg/physical.svg)

- 専用線のように 2 拠点を直接結ぶ回線は、網を置かずに `endpoints: ["機器A:IF", "機器B:IF"]` で結ぶ。
- `wan-circuit` に `circuit` を書き忘れると `link.circuit-required` のエラーになる。
- 回線が多い図では、線の横に文字を並べる代わりに番号札を付け、図の下の対応表にまとめる(自動で切り替わる)。

## 3. IP アドレスとルーティングを足して論理構成図を出す

IF に IP アドレスとセグメントを書き、ルーティングを足す。本社にはサーバを 1 台置く。

```yaml
devices:
  - id: hq-rt01
    ...
    interfaces:
      - name: Gi0/0/0
        description: IP-VPN アクセス回線
        ipv4: 172.16.255.1/30
      - name: Gi0/1/0
        description: 本社 LAN のゲートウェイ
        ipv4: 10.1.1.1/24
        segment: hq-lan
  - id: hq-srv01
    site: hq
    role: server
    platform: PowerEdge R760
    interfaces:
      - name: eno1
        ipv4: 10.1.1.10/24
        segment: hq-lan
  # br1-rt01 も同じように IP とセグメントを書く

segments:
  - {id: hq-lan,  site: hq,  name: 本社LAN, vlan: 1, ipv4: 10.1.1.0/24}
  - {id: br1-lan, site: br1, name: 支店LAN, vlan: 1, ipv4: 10.2.1.0/24}

domains:
  - {id: as-hq,  name: BGP AS 65001, protocol: bgp, members: [hq-rt01]}
  - {id: as-br1, name: BGP AS 65002, protocol: bgp, members: [br1-rt01]}

links:
  # (配線と回線はそのまま。サーバの配線を 1 本足す)
  - type: lan-cable
    endpoints: ["hq-srv01:eno1", "hq-sw01:Gi1/0/2"]
  # BGP のネイバー関係。IP-VPN 網を経由して張っている
  - type: logical
    endpoints: ["hq-rt01", "br1-rt01"]
    via: ipvpn
    description: BGP

views:
  - id: physical
    title: 物理構成図
    layers: [lan-cable, wan-circuit]
  - id: logical
    title: 論理構成図
    layers: [logical]
```

全体は [step3/network.yaml](tutorial/step3/network.yaml)。

- `segments` はセグメント(サブネット)。IF の `segment` でどのセグメントにつながるかを書く。
- `domains` はルーティングの範囲。AS や OSPF のエリアを書き、図では範囲を面や帯で塗る。機器単位で決まる BGP の AS は `members` に機器 ID を並べる。
- `type: logical` はルーティングのネイバー関係。端は機器 ID だけでよく、IF は回線から補われる。網を経由するときは `via` に網の ID を書く。`description` は線のラベルになる。

論理構成図では、IF の IP アドレスが機器の箱に並び、ルータ → セグメント → サーバの順につながる。BGP の AS は機器を囲む面になり、ネイバー関係は各ルータから網への緑の破線で描かれる。

![論理構成図](tutorial/step3/generated-svg/logical.svg)

物理構成図は step 2 と同じく配線と回線だけで、IP アドレスやルーティングは出ない。何を出すかは `layers` で決まる。

## 4. 図を描き分ける

構成はそのままで、`views` を足すだけで別の図が出る。

```yaml
views:
  - id: physical
    title: 物理構成図
    layers: [lan-cable, wan-circuit]
  - id: logical
    title: 論理構成図
    layers: [logical]
  - id: overview
    title: WAN 概要図
    layers: [wan-circuit]
    collapse_sites: true      # 拠点を 1 つの箱に畳む
  - id: hq-only
    title: 本社 物理構成図
    layers: [lan-cable, wan-circuit]
    include_sites: [hq]       # 本社だけを描く
```

`collapse_sites: true` は拠点を 1 つの箱に畳み、拠点間の線だけを残す。拠点が多い全社の概要図に使う。

![WAN 概要図](tutorial/step4/generated-svg/overview.svg)

`include_sites` は描く拠点を絞る。拠点ごとの詳細図に使う。範囲の外の機器とつながっている場合は、その機器を破線の箱で境界として描く。

![本社だけの物理構成図](tutorial/step4/generated-svg/hq-only.svg)

## 5. 通信経路を描く

「この通信がどこを通るか」を示す経路図も出せる。経路は通る機器と網を順に並べて書き、そのホップを決めたプロトコルと理由を添えられる。

```yaml
paths:
  - id: hq-br1
    title: 本社サーバ → 支店
    hops:
      - node: hq-srv01
      - node: hq-sw01
      - node: hq-rt01
      - node: ipvpn
        protocol: BGP
        note: 支店の経路を IP-VPN から学習
      - node: br1-rt01
      - node: br1-sw01

views:
  - id: path-hq-br1
    title: 通信経路 本社サーバ → 支店
    type: path
    path: hq-br1
```

全体は [step4/network.yaml](tutorial/step4/network.yaml)。経路は赤の太線とホップ番号で強調され、経路に関係しない機器やセグメントは薄く描かれる。

![通信経路図](tutorial/step4/generated-svg/path-hq-br1.svg)

- 隣り合うホップの間に `links` が無いと `path.hop-not-adjacent` のエラーになる。構成に無い経路は書けない。
- 障害時の経路は `failure`(障害の箇所に ✕ を付ける)と `fallback_of`(正常時の経路を薄く併記する)を足して書く。[実務パターン集](patterns.md) の「通信経路(正常時・障害時)」を参照。

## 6. 設計書に貼る表を出す

```powershell
uv run nwdsl tables network.yaml -o tables.md
uv run nwdsl tables network.yaml --section interfaces --section circuits   # 一部の表だけ
```

拠点一覧・機器一覧・インターフェース一覧・回線一覧・接続一覧・セグメント一覧が Markdown の表で出る。静的経路・ゲートウェイ冗長・NAT・障害ポイントを書いた構成では、その一覧も加わる。インターフェース一覧の「接続先」と回線一覧の「収容先」は `links` から求めるので、図と表がずれることはない。

```
## 回線一覧

| 回線ID | 事業者 | サービス | 回線番号 | 帯域 | 状態 | 収容先 | 備考 |
|---|---|---|---|---|---|---|---|
| cct-ipvpn-hq | NTTコミュニケーションズ | IP-VPN | N-000001 | 100M | 利用中 | 本社 hq-rt01 Gi0/0/0 | - |
| cct-ipvpn-br1 | NTTコミュニケーションズ | IP-VPN | N-000002 | 50M | 利用中 | 支店 br1-rt01 Gi0/0/0 | - |
```

## 7. 検証でまちがいに気づく

わざとスイッチ側の IF 名を書き間違えてみる。

```powershell
uv run nwdsl validate network.yaml
# [ERROR] ref.interface: link links[0] (hq-rt01:Gi0/1/0 -- hq-sw01:Gi1/0/99): device 'hq-sw01' に interface 'Gi1/0/99' が宣言されていません
# NG: エラー 1件 / 警告 0件
```

エラーがあると `render` と `tables` も止まる。CI に `nwdsl validate --strict`(警告もエラーとして扱う)を入れておくと、レビューの前に食い違いに気づける。

エディタで補完を効かせたいときは JSON Schema を書き出し、YAML Language Server に読ませる。

```powershell
uv run nwdsl schema -o nwdsl.schema.json
```

```yaml
# yaml-language-server: $schema=./nwdsl.schema.json
nwdsl: "0.1"
...
```

## 次に読むもの

ここまでで使わなかった表現は、どれも必要な図にだけ足す任意のもの。書き方は [実務パターン集](patterns.md) にまとめてある。

- 冗長ペアとゲートウェイ冗長(HSRP / VRRP の仮想ゲートウェイ)
- インターネット VPN のバックアップ(トンネルの管)
- 静的経路の出口と主系・副系、NAT
- LAG、トランク、L2 構成図(VLAN)
- OSPF のエリアなど IF 単位のルーティング範囲
- セキュリティゾーン図
- 障害の✕印と障害ポイント一覧図

全フィールドと検証規則は [リファレンス](reference.md)、まとまった構成例は [examples/sample-corp/](../examples/sample-corp/) を参照。AI エージェントに YAML を書かせるときは [Agent Skill](../skills/nwdsl/SKILL.md) を使う。入れ方は [FAQ](faq.md) の「AIにDSLを書かせたい」にある。
