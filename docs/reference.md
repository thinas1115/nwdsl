# リファレンス

nwdsl `0.1` の全フィールドの意味・制約・例。構文の機械可読な定義は `nwdsl schema` で生成する JSON Schema、意味的制約はバリデーション規則(後半)を参照。

- 未定義のフィールドを書くとスキーマ違反になる(タイポ検出のため `extra: forbid`)
- ID はファイル内での参照キー。命名は自由だが、機器は `拠点-役割連番` (例: `hq-rt01`) を推奨

## トップレベル

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `nwdsl` | string | ✓ | スキーマバージョン。現在は `"0.1"` のみ |
| `network` | object | ✓ | メタ情報 (`name` 必須、`description` 任意) |
| `sites` | list | - | 拠点 |
| `devices` | list | - | 機器 |
| `clouds` | list | - | 事業者網・外部網 |
| `circuits` | list | - | キャリア回線契約 |
| `links` | list | - | 接続 |
| `segments` | list | - | L3セグメント |
| `domains` | list | - | ルーティングドメイン (OSPFエリア/BGP AS/EIGRP AS/IS-ISエリア/RIP/VRF等) |
| `zones` | list | - | FW のセキュリティゾーン (Untrust / DMZ / Trust 等) |
| `paths` | list | - | 通信経路 (正常時/障害時) |
| `failure_points` | list | - | 想定する障害ポイント (障害ポイント一覧図と表) |
| `views` | list | - | 図の描き分け定義 |

## sites (拠点)

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `id` | string | ✓ | 拠点ID (一意) |
| `name` | string | ✓ | 拠点名 (図のコンテナ名・表に表示) |
| `location` | string | - | 所在地 |
| `description` | string | - | 補足 |

## devices (機器)

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `id` | string | ✓ | 機器ID (clouds と合わせて一意) |
| `site` | string | ✓ | 設置拠点ID (sites を参照) |
| `role` | enum | - | `router` / `l3switch` / `l2switch` / `firewall` / `loadbalancer` / `wlc` / `ap` / `server` / `client`(PC等の利用者端末) / `other` (default)。図の配色と表の分類に使う。内蔵SVGでは `other` 以外の箱の左端に**機器種別のアイコン** (ルータは丸に十字の矢印、L3 スイッチは四角に十字の矢印、L2 スイッチは四角に左右の矢印、FW はレンガの壁、LB は分かれる矢印、WLC・AP は電波、サーバは筐体、端末はモニタ) を描き、凡例に図に出てくる種別名を載せる。配色はルータ・L3 スイッチが青、L2 スイッチが緑、FW が赤、LB が紫、WLC・AP が水色、サーバが灰、端末が橙 (例: `examples/device-types`) |
| `platform` | string | - | 機種・型番 (図のノードの2行目に表示) |
| `mgmt_ipv4` | string | - | 管理IP (CIDR形式) |
| `redundancy_group` | string | - | 冗長グループ名。HSRP/VRRPペア・スタックは同名を指定。内蔵SVGエンジンでは同じ段に横並びで配置され、メンバ間の接続は水平線で直結される |
| `interfaces` | list | - | インターフェース定義 (下記) |
| `nat_rules` | list | - | 図で伝えたい NAT 変換 (下記「NAT」) |
| `static_routes` | list | - | 静的経路 (下記)。論理図でネクストホップへ向かう橙色の矢印として描く |
| `status` | enum | - | `up` (default) / `down`。down は故障・停止中の機器で、図では箱を赤枠にして右上の角に障害の✕印 (白い丸に赤い✕。機器・網・回線・配線で同じ形)を付け、つながる線を赤破線にする (下記「障害の描き方」) |
| `description` | string | - | 補足 |

### devices[].interfaces

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `name` | string | ✓ | IF名 (機器内で一意。例: `Gi0/0/1`, `eth0`, `Tunnel0`, `Vlan10`) |
| `ipv4` | string | - | IPv4アドレス (CIDR形式。例: `10.1.0.1/24`) |
| `segment` | string | - | 所属セグメントID (segments を参照) |
| `description` | string | - | 用途 (表の「説明」列に表示) |
| `zone` | string | - | セキュリティゾーンID (zones を参照)。FW の IF に書く |
| `fhrp` | object | - | ゲートウェイ冗長 (HSRP / VRRP)。下記 |
| `nat` | enum | - | `inside` / `outside`。NAT の内側・外側の IF (下記「NAT」) |

#### devices[].interfaces[].fhrp (ゲートウェイ冗長)

HSRP / VRRP などで2台が1つの仮想IPを共有するとき、冗長ペアの**各機器の同じセグメントの IF** に書く。

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `protocol` | enum | ✓ | `hsrp` / `vrrp` / `glbp` / `other` |
| `vip` | string | ✓ | 仮想IPアドレス (端末のデフォルトゲートウェイ)。IF のサブネットに含まれること |
| `role` | enum | ✓ | `active` / `standby` (VRRP の master / backup もこれで書く) |
| `group` | int | - | グループ番号。仮想ゲートウェイに `HSRP 10` のように書く |
| `priority` | int | - | プライオリティ 0〜255。IF の端に `Pri 110` のように書く |

```yaml
- {name: Vlan10, ipv4: 10.1.10.2/24, segment: hq-server,
   fhrp: {protocol: hsrp, vip: 10.1.10.1, role: active, group: 10, priority: 110}}
```

**図での描き方 (内蔵SVGのみ)**: 論理図で、同じ仮想IP を共有する GW の IF からの線を**仮想ゲートウェイ (点線の楕円。中に `VIP 10.1.10.1` と `HSRP 10`)** に束ね、仮想ゲートウェイからセグメントへ1本引く。端末から見たゲートウェイが VIP で、それを2台の GW が持っていることが線のつながりで分かる。各 GW の線の端には IF 名の下に実IP・役割・プライオリティ (`.2 Active Pri 110`、VRRP は `Master` / `Backup`) を添える。実IP はセグメントが /24 以下の細かさならホスト部 (`.2`) だけ、それ以外はフルで書く。セグメントの箱は VLAN とサブネットだけのまま。凡例に「GW 冗長の仮想ゲートウェイ (VIP)」が加わる。`nwdsl tables` は fhrp があるとき「ゲートウェイ冗長一覧」(セグメント・仮想IP・プロトコル・グループ・機器・IF・実IP・役割・プライオリティ) を出す。`validate` は、仮想IP が IF のサブネット外ならエラー、segment が無い IF の fhrp と、同じ仮想IP の Active が1台でないときに警告を出す。D2/Mermaid は凍結しているため描かない。

links の端点に書く IF は必ずここで宣言する。SVI (`Vlan10`) やトンネルIF (`Tunnel0`) も IF として書ける。

### devices[].static_routes

構成図で伝えたい静的経路。**全部の静的経路を書く必要はない** (全経路を並べるのはルーティング表・パラメータシートの役割)。図に描く価値があるのは、意図のある数本:

- デフォルトルートの出口 (どの ISP・FW へ出るか)
- フローティングスタティックによる主系と副系
- 動的ルーティングへ再配布する経路の境界 (どこで静的経路を入れているか)

拠点ごとの細かい宛先を1本ずつ書くと矢印が増え、図が番号札に切り替わって読みにくくなる。

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `prefix` | string | ✓ | 宛先ネットワーク (例: `0.0.0.0/0`, `10.2.0.0/16`。ホストビットが立っていると構文エラー) |
| `next_hop` | string | ✓ | ネクストホップの IPv4 アドレス (例: `203.0.113.1`) |
| `distance` | int | - | アドミニストレーティブディスタンス (1〜255)。指定すると副系 (フローティングスタティック) とみなし、図では破線の矢印にして `0.0.0.0/0 (AD 250)` のように添える |
| `description` | string | - | 補足 (静的経路一覧の表にだけ出す) |

```yaml
static_routes:
  - {prefix: 0.0.0.0/0, next_hop: 203.0.113.1}                    # 出口 (主系) ISP-A
  - {prefix: 0.0.0.0/0, next_hop: 198.51.100.1, distance: 250}    # 出口 (副系) ISP-B
```

**図での描き方 (内蔵SVGのみ)**: L3 の図 (layers に `logical` を含み `wan-circuit` を含まないビュー、拠点を畳んだ図を除く) で、機器からネクストホップへ**橙色の片矢印**を引き、宛先プレフィックスを線の上に置く。ネイバー関係 (緑の破線の両矢印) とは色と矢印の向きで区別する。主系は実線、副系 (`distance` 指定) は破線。同じ機器から同じ行き先・同じ出力 IF への主系 (または副系) は1本にまとめ、`0.0.0.0/0, 10.0.0.0/8` のように並べる。凡例に「静的経路 (→ ネクストホップ)」「静的経路の副系 (フローティング)」が加わる。番号札の図では対応表に `hq-rt02 → インターネット：0.0.0.0/0` のように向き付きで出る。

矢印の行き先は次の順に決める:

1. `next_hop` のアドレスを持つ IF がある機器
2. 無ければ、`next_hop` を含むサブネットの自機 IF を出力 IF とし、その IF につながる link の相手 (機器・網)。ISP のルーターなど YAML に無い相手は、回線の先の網 (インターネット等) になる
3. link が無く出力 IF がセグメントに属していれば、そのセグメント

どれにも当たらない経路は図に描かず、`validate` が警告 (`static.next-hop-unresolved`) を出す。`nwdsl tables` は静的経路があるとき「静的経路一覧」(機器・宛先・ネクストホップ・出力IF・行き先・AD・説明) を出す。D2/Mermaid は凍結しているため静的経路を描かない。

### NAT (devices[].nat_rules と interfaces[].nat)

インターネット出口の動的 NAPT や公開サーバの静的 NAT・静的 NAPT など、**構成図で伝えたい変換だけ**を書く (全ルールを並べるのはパラメータシートの役割)。境界は IF の `nat: inside / outside` で示す。

種別は「静的 / 動的」×「NAT (アドレスだけ変換) / NAPT (アドレスとポートを変換)」の4つ。

| `type` | 表の種別 | 向き | 用途 | `inside` | `outside` | ポート |
|---|---|---|---|---|---|---|
| `static-nat` | 静的NAT | 双方向 | サーバに外部アドレスを1対1で割り当てる | アドレス | アドレス (必須) | 書かない |
| `dynamic-nat` | 動的NAT | 内→外 | 外部アドレスのプールから都度割り当てる | ネットワーク | プール (必須。`203.0.113.20-203.0.113.29` / `203.0.113.20-29`) | 書かない |
| `static-napt` | 静的NAPT | 外→内 | 公開サーバの特定ポートだけ外から通す | アドレス | アドレス (省略で outside の IF) | `port` 必須、`inside_port` 任意 |
| `dynamic-napt` | 動的NAPT | 内→外 | 多数の端末が1つの外部アドレスを共有して外へ出る | ネットワーク | アドレス (省略で outside の IF) | 書かない (外部ポートは動的) |

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `type` | enum | ✓ | `static-nat` / `dynamic-nat` / `static-napt` / `dynamic-napt` (上の表) |
| `inside` | string | ✓ | 内部 (変換前)。動的はネットワーク (例: `10.1.0.0/16`)、静的はアドレス1つ |
| `outside` | string | - | 外部 (変換後)。`dynamic-nat` はプール |
| `port` | string | - | `static-napt` の外部のポート。`プロトコル/番号` (例: `tcp/443`) |
| `inside_port` | int | - | `static-napt` の内部のポート番号。省略時は `port` と同じ (例: `tcp/8080` を 80 へなら `80`) |
| `description` | string | - | 補足 (表にのみ表示) |

```yaml
interfaces:
  - {name: Gi0/0/0, ipv4: 203.0.113.10/29, nat: outside}
  - {name: Gi0/0/1, ipv4: 10.1.0.3/24, nat: inside}
nat_rules:
  - {type: dynamic-napt, inside: 10.1.0.0/16}
  - {type: static-napt, inside: 10.1.10.5, outside: 203.0.113.11, port: tcp/443}
```

**図での描き方 (内蔵SVGのみ)**: L3 の図 (layers に `logical` を含み `wan-circuit` を含まないビュー) で、教科書の NAT の図と同じく、(1) 機器の箱の IF の行に **`inside` / `outside` の印**を色付きで添え (線が無い IF でも、NAT の IF は箱に IP を出す)、(2) 機器の横に**NAT 変換表** (種別 / 向き / 内部 (inside) / 外部 (outside) の4列) を置き、点線で機器と結ぶ。NAPT は「アドレス:ポート」で書く (例: `動的NAPT | 内→外 | 10.1.0.0/16 | 203.0.113.10:動的 (Gi0/0/0)`、`静的NAPT | 外→内 | 10.1.10.5:443 | 203.0.113.11:443/tcp`)。表は機器の右・左・下・上の順に、箱・線・ラベルと重ならない所に置く。物理図・回線図・経路図には出さない。`nwdsl tables` は同じ列の「NAT 変換一覧」を出す。`validate` は outside の IF が無い nat_rules と、静的NAT・静的NAPT の inside がアドレス1つでないときに警告を出す。D2/Mermaid は凍結しているため描かない。

## clouds (事業者網・外部網)

IP-VPN網・広域Ethernet網・インターネットなど、内部構造を持たない「雲」。

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `id` | string | ✓ | 網ID (devices と合わせて一意) |
| `name` | string | ✓ | 表示名 (例: `NTT Com IP-VPN網`) |
| `kind` | enum | - | `wan` (default) / `internet` / `other` |
| `status` | enum | - | `up` (default) / `down`。down は網障害で、図では雲を赤枠にして右上に障害の✕印を付け、つながる回線を赤破線にする (下記「障害の描き方」) |
| `description` | string | - | 補足 |

## circuits (回線契約)

キャリアから購入する回線の**契約情報**。どこに結線されるかは wan-circuit link 側に書く(契約と結線の分離)。

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `id` | string | ✓ | 回線ID (一意) |
| `provider` | string | ✓ | 事業者 |
| `service` | string | ✓ | サービス名 (例: `IP-VPN`, `フレッツ光ネクスト + OCN`) |
| `circuit_id` | string | - | 事業者発行の回線番号 |
| `bandwidth` | string | - | 契約帯域 (例: `100M`, `1G`) |
| `status` | enum | - | `planned` / `active` (default) / `decommissioned`。新旧回線の移行期を1ファイルで表せる |
| `description` | string | - | 補足 |

## links (接続)

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `id` | string | - | 接続ID (指定時は一意) |
| `type` | enum | ✓ | 線の意味 (下表) |
| `endpoints` | list[2] | ✓ | 両端点 (記法は下記) |
| `circuit` | string | - | 経由する回線契約ID (**wan-circuit では必須、他typeでは指定不可**) |
| `domain` | string | - | 所属ルーティングドメインID (domains を参照)。色分け+凡例で表現される |
| `via` | string | - | 経由する網ID (clouds を参照、logical/tunnel のみ)。論理図で「網の雲を通るピアリング」として2分割描画される |
| `status` | enum | - | `up` (default) / `down`。down は障害・抜線中など運用上ダウンしている接続で、図では赤破線にして障害の✕印を付ける (内蔵SVG。✕印は線・IF 名・ラベルに重ならない区間の中ほど)。障害試験や障害対応の説明図向け (下記「障害の描き方」) |
| `lag` | string | - | 所属する LAG (Port-channel) 名 (lan-cable のみ。例: `Po1`)。同じ機器ペア間で同じ `lag` を持つ配線は、メンバー線を本数分描いて楕円で束ね、`Po1 ×2` のように LAG 名と本数を添える。速度・媒体 (`speed` / `media`) は LAG 表記には書かず、メンバーのうち1本の線ラベルとして1回だけ表示する (メンバーごとに `description` が異なる場合はそれぞれに表示) |
| `speed` | string | - | リンク速度 (lan-cable のみ。例: `1G`, `10G`)。物理図の線ラベルに表示 |
| `media` | string | - | ケーブル・媒体種別 (lan-cable のみ。例: `UTP Cat6`, `SMF LR`, `DAC`)。物理図の線ラベルに `10G SMF` のように表示 |
| `vlan` | object | - | スイッチポートの VLAN (lan-cable のみ)。`{mode: trunk, vlans: "10,20", native: 999}` / `{mode: access, vlans: "10"}`。`vlans` は trunk なら許可 VLAN の並び (`10,20,100-110`、全許可は `all`)、access なら VLAN ID 1つ。`native` は trunk のみ。内蔵SVGでは、**物理図はトランクと分かる程度**に、trunk の配線の下側の機器の IF 名の上へ `Trunk` とだけ添える (access は書かない)。VLAN まで書くのは views の `show_vlans: true` を付けた **L2 構成図**で、`Trunk VLAN 10,20 / native 999`、`Access VLAN 10` を添える (実務でも許可 VLAN・ネイティブ VLAN は物理図ではなく L2 図やポート設計表に書くため)。横に直結する配線は src 側の IF 名の下。LAG はメンバーのうち1本にだけ書く。`nwdsl tables` の接続一覧に VLAN 列が加わる (vlan を書いた構成のみ)。D2/Mermaid は凍結しているため描かない |
| `description` | string | - | 補足 (tunnel では図の線ラベル、logical ではネイバー関係の両矢印のラベルになる) |

### endpoints の記法

| 記法 | 意味 | 使える type |
|---|---|---|
| `"機器ID:IF名"` | 機器の特定IF | すべて (lan-cable / wan-circuit はこれのみ) |
| `"機器ID"` | 機器そのもの | logical / tunnel |
| `"cloudID"` | 網 | wan-circuit のみ |

### type の意味と制約

| type | 意味 | 図での線 | 制約 |
|---|---|---|---|
| `lan-cable` | 構内の物理結線 | 黒細線 + IF名 | 同一拠点の機器IF同士。circuit不可 |
| `wireless` | 無線LANの接続 (AP⇔端末) | 灰点線 + IF名 + 説明 (SSID等) | 同一拠点の機器IF同士。circuit不可。1つのAP無線IFに複数端末を繋げられる (ポート二重使用の検査対象外) |
| `wan-circuit` | キャリア回線を通る接続 | 青太線 + 回線情報 | circuit必須。機器IF↔機器IF(異拠点) or 機器IF↔cloud |
| `logical` | L3論理隣接 (ルーティングピア等) | 灰色の細い破線 (L3 のつながり、端に IF 名) と、ネイバー関係を示す緑の破線の両矢印 (description がプロトコル名のラベル) に分けて描く。domain 付きは L3 の線をドメイン色で描き、両矢印は足さない。端点の IF を省略すると回線・配線から補う | circuit不可。cloud端点不可 |
| `tunnel` | オーバーレイ (IPsec/GRE等) | 紫の管 (縁取りした太い帯)。回線と同じ図では別の線にせず、通っている wan-circuit を管で包み、トンネル名と両端は凡例に出す。回線の無い側の区間は論理図に任せる (経路図では管だけを残す)。D2/Mermaid は縁取りできないため淡紫の太線 | circuit不可。cloud端点不可 |

## segments (L3セグメント)

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `id` | string | ✓ | セグメントID (一意) |
| `site` | string | ✓ | 所属拠点ID |
| `name` | string | - | セグメント名 |
| `vlan` | int | - | VLAN ID (1〜4094) |
| `ipv4` | string | - | ネットワークアドレス (例: `10.1.10.0/24`。ホストビットが立っていると構文エラー) |
| `description` | string | - | 補足 |

**論理図での端末の配置**: ルーター・L3スイッチ・FW・LB、または2つ以上のセグメントに属する機器を「GW」とみなし、GW→セグメント→端末の3段で描く (端末はセグメントの下にぶら下がる)。純粋なL3ビューでは、セグメントに属する端末を物理配線 (lan-cable) で補完接続しない (論理図に物理リンクを混ぜない)。

**論理図でのセグメント内包表示 (D2のみ)**: `role: server` の機器が、そのセグメントだけを参照し(他のセグメント・回線に属さない)場合、セグメントの箱の外側にGW接続として描く代わりに、セグメントの箱の中に入れ子で描画する。複数セグメントに跨る機器(L3スイッチ等)やルーターは今まで通り拠点レベルに置き、箱へはGW接続の線で繋ぐ。内蔵SVGエンジンと Mermaid では、内包対象の端末をセグメント→端末の線で繋いで描く (他の線で既に繋がっている場合を除く)。

## domains (ルーティングドメイン)

OSPFエリア・BGP AS・EIGRP AS・IS-IS エリア/レベル・RIP・VRFなどの所属を表す。**プロトコルやエリア名を線1本ずつにラベルせず、範囲(囲み)+凡例で表す**実務の描き方に対応する(色はレンダラが自動割当。DSLに色は書けない)。

**ルーティングプロトコルの所属は `domains` で書くのが正規の書き方**。機器にプロトコル名の札は付けない (範囲の表示名が `BGP AS 65001` のようにプロトコルを示すため)。`logical` の `description` (例: `BGP`) はネイバー関係の線のラベルにだけ使い、範囲は作らない。

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `id` | string | ✓ | ドメインID (一意) |
| `name` | string | ✓ | 表示名 (例: `OSPF Area 0`, `BGP AS 65001`, `EIGRP AS 100`)。凡例・面塗りラベルに使用 |
| `protocol` | enum | - | `ospf` / `ospfv3` / `bgp` / `eigrp` / `isis` / `rip` / `ripng` / `other`。図には出さない (範囲の囲み・帯と表示名で示す) が、構成を機械可読にするため書いておく |
| `members` | list | - | 所属する機器・網のID (BGP の AS など機器単位)、または `"機器ID:IF名"` (OSPF エリアや RIP など IF 単位) |
| `description` | string | - | 補足 |

所属の書き方は2通りで、併用できる:

- **link 側の `domain: <id>`** (OSPF エリアなど隣接単位): そのエッジがドメイン色で描かれ、**その線に沿った帯**で塗られる (機器全体は囲まない。WAN 側・LAN 側のどの IF までエリアかを読み取れるようにするため)
- **domain 側の `members` の `"機器ID:IF名"`** (IF 単位): その IF の線に沿った帯で塗る
- **domain 側の `members` の機器ID・網ID** (BGP AS など機器単位): 所属機器・網を面で囲む
- `members` の囲み・帯は `logical` を含み `wan-circuit` を含まないビューでのみ描き、物理図・回線図・回線と論理を重ねた概要図・経路図には出さない

例:

```yaml
domains:
  - {id: area0,  name: OSPF Area 0,  protocol: ospf}                     # links[].domain で参照 (線に沿って塗る)
  - {id: rip,    name: RIPv2,        protocol: rip, members: ["lab-rt01:lan1"]}   # IF 単位
  - {id: as-hq,  name: BGP AS 65001, protocol: bgp, members: [hq-rt01, hq-rt02]}
  - {id: eigrp,  name: EIGRP AS 100, protocol: eigrp, members: [br-rt01, br-l3sw01]}
  - {id: carrier, name: 事業者 AS (IP-VPN), protocol: bgp, members: [ipvpn]}   # 網も囲める
```

link 側は `domain: <id>` で参照する。指定したエッジは:

- **全エンジン**: ドメイン色で描画され、図に凡例が自動追加される。`description` が無ければエッジ個別ラベルは出ない
- **内蔵SVGのみ**: 帯・面塗りとドメイン名が描かれる。機器単位の囲みは拠点ごと (間にある無関係な機器を囲まないため)
- **D2/Mermaid**: 面塗りができないため、`members` のドメインは機器名の下に〔BGP AS 65001〕のように添える

`logical` は「L3 でつながっている」ことを示す灰色の破線 (端に IF 名) と、ネイバー関係を示す緑の破線の両矢印 (`description` がラベル、例: `BGP`) に分けて描く。

網を経由する (`via`) ネイバーは図の種類で描き方を変える。**論理だけの図** (layers に wan-circuit を含まない) では、各機器から網の雲へ緑の破線を1本ずつ引き、機器側に `description` (例: `BGP`) と WAN 側 IF を添える。同じ機器から同じ網への線は1本にまとめるので、ハブ&スポークでも線が交差しない。**回線と同じ図** (経路図など) では、回線の線と区別するため拠点・機器同士を結ぶ両矢印で描く。

両矢印で描く図で、1台の機器が同じラベルで3台以上とネイバーを張る場合は、両矢印を1本ずつ引かずに**束ねて描く**。ハブから1本の幹を出し、各ピアへ枝を下ろす (ラベルはハブ側に1つだけ)。内蔵SVGは共通の幹線、D2 は小さな分岐点ノードを経由する線になる。2台以下のときは従来どおり1本ずつの両矢印。

## zones (セキュリティゾーン)

FW のゾーン (Untrust / DMZ / Trust 等)。所属は **FW の IF の `zone`** で決める (FW の設定と同じく、ゾーンは IF の集まり)。

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `id` | string | ✓ | ゾーンID |
| `name` | string | ✓ | 表示名 (例: `Untrust`) |
| `level` | enum | - | `untrust` (赤) / `dmz` (橙) / `trust` (緑) / `other` (青、default)。図の色 |
| `description` | string | - | 補足 |

```yaml
devices:
  - id: fw01
    role: firewall
    interfaces:
      - {name: wan1, zone: untrust}
      - {name: dmz, ipv4: 192.168.10.1/24, segment: dmz, zone: dmz}
      - {name: internal1, zone: trust}
zones:
  - {id: untrust, name: Untrust, level: untrust}
  - {id: dmz,     name: DMZ,     level: dmz}
  - {id: trust,   name: Trust,   level: trust}
views:
  - {id: zones, title: セキュリティゾーン図, layers: [logical], show_zones: true}   # ゾーンはこのビューにだけ出る
```

**図での描き方 (内蔵SVGのみ)**: ゾーンを持つ IF から配線・回線・セグメントをたどり、届いた機器・セグメント・網をゾーンの範囲として**点線の囲み** (色は `level`) で描き、枠の左上に `Untrust ゾーン` のタブを付ける。FW 自身は境界なので囲まない。FW の拠点の外へは広げない (網は囲むが、網の先の拠点は囲まない)。囲みが他のゾーンの機器を含まないよう、各段でゾーンのメンバを隣り合わせに並べ、囲みは段ごとの範囲を段差でつないだ形にする。ゾーンは見せたい図でだけ使う任意の表現なので、**views に `show_zones: true` を付けた論理図 (layers に lan-cable / wireless / wan-circuit を含まない図) にだけ出す**。普通の論理図には出さず、ゾーン用のビューを別に用意する。FW の設定 (IF の所属) という論理の概念なので、`show_zones` を付けても物理図・L2 構成図・経路図・拠点を畳んだ図には出さない。`validate` は IF の `zone` が zones に無ければエラー。D2/Mermaid は凍結しているため描かない (例: `examples/device-types`、`examples/complex-lan`)。

## paths (通信経路)

正常時/障害時のトラフィックの通り道。作成者が明示し、隣接ホップ間に実在の link があることをバリデータが保証する(設計根拠は [ADR-0006](adr/0006-path-visualization.md))。

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `id` | string | ✓ | 経路ID (一意) |
| `title` | string | - | 経路の表示名 |
| `hops` | list | ✓ | 始点→終点の順序付きホップ列 (2件以上) |
| `failure` | list | - | この経路が前提とする障害コンポーネント (device/cloud/circuit のID)。図では障害の✕印を付ける (機器・網は赤枠＋✕印でつながる線は赤破線、回線は赤破線＋✕印) |
| `fallback_of` | string | - | 正常時経路のID。指定すると当該経路が灰破線で併記される |
| `description` | string | - | 補足 |

### paths[].hops

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `node` | string | ✓ | ホップのノードID (device または cloud) |
| `protocol` | string | - | このホップへの到達を決めるプロトコル (例: HSRP, BGP)。線ラベルに表示 |
| `note` | string | - | 経路選択の理由 (例: standbyがactive昇格)。線ラベルに表示 |

## 障害の描き方 (status: down と failure_points)

機器・網・回線・配線の障害は、内蔵SVGではどれも同じ**障害の✕印** (白い丸に赤い✕) で示す。凡例には「障害ポイント」と載せる。

| 対象 | 書き方 | 図 |
|---|---|---|
| 機器 | `devices[].status: down` | 箱を赤枠・薄赤にし、右上の角に✕印。つながる線は赤破線 (✕印なし) |
| 網 | `clouds[].status: down` | 雲を赤枠・薄赤にし、輪郭の右上に✕印。つながる回線は赤破線 (✕印なし) |
| 回線・配線 | `links[].status: down` | 赤破線にし、線の上に✕印 |
| 経路図の障害 | `paths[].failure` | 上と同じ (網・機器・回線) |

✕印は障害が起きている所にだけ付け、障害の機器・網につながっているだけの線には付けない (どこが壊れたかを1か所で示すため)。D2/Mermaid は凍結しているため従来の描き方 (赤枠・赤破線、✕印なし) のまま (例: `examples/status-down`)。

### failure_points (障害ポイント一覧図)

実務で使う「障害ポイント一覧図」(想定する障害点を1枚の構成図に番号付きで示し、番号ごとに想定事象と影響を一覧にする) を作る。番号は書いた順 (1 から)。

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `id` | string | ✓ | 障害ポイントID (一意) |
| `target` | string | ✓ | 障害の対象。機器ID (devices)、網ID (clouds)、回線ID (circuits)、接続ID (`links[].id`。配線・回線の線1本) |
| `event` | string | ✓ | 想定事象 (例: 機器故障、回線断、網障害、配線断) |
| `impact` | string | - | 影響と切替動作 (例: HSRP で hq-rt02 が Active へ) |
| `description` | string | - | 補足 (表にのみ表示) |

**図での描き方 (内蔵SVGのみ)**: views に `show_failure_points: true` を付けた図で、各対象に障害の✕印と**赤地の番号**を付け、図の下に「障害ポイント一覧」(No. / 種別 / 対象 / 想定事象 / 影響) を描く。種別は 機器 / 網 / 回線 / 配線。機器・網は箱の右上、回線・配線は線の上 (縦の区間の中ほどを優先し、ほかの線・IF 名・ラベル・機器の箱に重ならない所)。同じ所に複数あるときは下へずらして並べる。障害ポイントの番号と回線の番号札が1枚に混ざらないよう、この図では線のラベル (回線名・速度・媒体) を出さない (回線名は一覧の「対象」に書く)。`show_failure_points` を付けない図には何も出さない。`nwdsl tables` は「障害ポイント一覧」の表も出す。`validate` は target が devices / clouds / circuits / links に無ければエラー (例: `examples/sample-corp` の `failure-points`)。

## views (描き分け定義)

ビューは「事実」ではなく「見せ方」の宣言。座標・色は書けない(描画スタイルは role / type から機械的に決まる)。

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `id` | string | ✓ | ビューID (= 出力ファイル名) |
| `title` | string | ✓ | 図のタイトル |
| `type` | enum | - | `topology` (default) / `path` (経路ハイライト図) |
| `path` | string | - | `type: path` のとき対象の経路ID (必須)。経路・障害に関係する拠点だけが描かれ、経路が赤太線+ホップ番号+プロトコル注記で強調される |
| `layers` | list | - | 含める接続種別 (省略時は全種別) |
| `include_sites` | list | - | この拠点だけ描く。範囲外の対向機器は「機器ID (拠点名)」の破線ノードで境界表示 |
| `exclude_sites` | list | - | 除外する拠点 |
| `collapse_sites` | bool | - | true で拠点を1ノードに畳む。拠点内で閉じる接続は消え、拠点間接続だけが残る (全社概要図向け) |
| `show_l3` | bool / enum | - | L3表示 (IF IPv4一覧+セグメントノード)。`view`=このビューに現れる接続のIFのみ (`true` と同義・既定挙動) / `used`=いずれかのlinkで使用中のIF / `all`=IPv4を持つ全IF / `false`=非表示。**省略時は純粋なL3ビュー (logical を含む、または物理レイヤ抜きの tunnel のみ) で view モードが自動有効**。セグメントGWのIFは常に表示対象 |
| `show_vlans` | bool | - | true で配線の VLAN (trunk の許可 VLAN・ネイティブ VLAN、access の VLAN) を IF 名に添える L2 構成図にする。既定 false (物理図では trunk に `Trunk` とだけ書く) |
| `show_zones` | bool | - | true でセキュリティゾーン (zones) の囲みを描く。論理図でのみ有効。既定 false (ゾーンは描かない) |
| `show_failure_points` | bool | - | true で障害ポイント一覧図にする (failure_points の対象に✕印と番号、図の下に障害ポイント一覧)。内蔵SVGのみ。既定 false |
| `note` | string | - | タイトル下に「※ …」で表示する注記。描画範囲の断り書き (例: `他フロア・サーバ室は省略`) 向け。内蔵SVGエンジンで表示 |
| `order` | enum | - | 拠点の左右順序。`auto`(既定)=クロス最小化で見た目を最適化 / `declared`=`sites`の宣言順で固定しビュー間の順序を一致させる。内蔵SVGエンジンで有効 (D2 の簡易出力は外部エンジンのため順序を保証できず`auto`と同じ挙動になる) |
| `description` | string | - | 補足 |

典型的なビュー: 物理図=`[lan-cable, wireless, wan-circuit]` / 論理図=`[logical, tunnel]` / 全社概要図=`[wan-circuit, tunnel]` + `collapse_sites` / 拠点詳細図=`include_sites`。

物理図・論理図など複数のビューで同じ拠点を同じ左右位置に揃えたい場合は、両方のビューに `order: declared` を付けて内蔵SVGエンジンで描画する(`examples/sample-corp`で実演)。

## スコープ (v0.1) — 何を入れて、何を入れないか

nwdsl は「構成図・経路図・設計書表を生成するための最小NWモデル」に意図的に留めている。views は抽出・畳み込み・強調の宣言までとし、座標・色は今後も追加しない (図ツールのYAML再発明を防ぐため)。

| 入れる | 入れない (v0.1では拒否) |
|---|---|
| 拠点 / 機器 / IF / 回線契約 / 接続 / L3セグメント / 通信経路 / ビュー | Config全文、ACL/NAT/QoSの詳細、BGPネイバーパラメータ、監視設定、ラック・パッチパネル収容、座標指定 |

検討中のバックログ (必要になった時点でADRを起こして判断):

- `status` ライフサイクルの devices/links/segments への拡張 (現在は circuits のみ。NW更改・拠点撤去の移行期表現に有用)
- 大規模環境向けのファイル分割 (`include` / ディレクトリ構成)。現状は1ファイル=1ネットワーク
- NetBox/CMDB との import/export 方向の明確化 (network.yaml を「第二のマスタ」にしないため)

## バリデーション規則

`nwdsl validate` が検査する規則。error が1件でもあると exit code 1 (render / tables も中止される)。

| コード | レベル | 内容 |
|---|---|---|
| `dup.id` | error | ID重複 (devices と clouds は名前空間を共有) |
| `dup.interface` | error | 同一機器内のIF名重複 |
| `ref.site` / `ref.segment` / `ref.circuit` / `ref.endpoint` / `ref.interface` / `ref.view-site` | error | 参照先が存在しない |
| `endpoint.cloud-interface` | error | cloud端点にIF指定 |
| `link.lan-endpoint` / `link.lan-cross-site` | error | lan-cable の端点・拠点制約違反 |
| `link.circuit-required` / `link.circuit-forbidden` | error | circuit の必須/禁止違反 |
| `link.phys-attr-forbidden` | error | speed / media / lag を lan-cable 以外に指定した |
| `link.wireless-endpoint` / `link.wireless-cross-site` | error | wireless の端点・拠点制約違反 |
| `link.wan-endpoint` / `link.wan-same-site` | error | wan-circuit の端点制約違反 |
| `link.overlay-endpoint` | error | logical/tunnel の端点に cloud |
| `link.via-forbidden` | error | via を logical/tunnel 以外で指定 |
| `ref.via` | error | via の参照先が clouds に存在しない |
| `link.port-reuse` | error | 同一物理ポートを複数の物理linkが使用 |
| `ref.domain` | error | link の domain 参照先が domains に存在しない |
| `ref.domain-member` | error | domains[].members の ID が devices / clouds に存在しない |
| `ref.path-node` / `ref.path-failure` / `ref.path-fallback` | error | 経路の参照先が存在しない |
| `ref.failure-point-target` | error | failure_points の target が devices / clouds / circuits / links に存在しない |
| `view.failure-points-empty` | warning | `show_failure_points` のビューがあるのに failure_points が無い |
| `path.hop-not-adjacent` / `path.hop-duplicate` | error | 隣接ホップを結ぶ link が無い / 連続ホップが同一 |
| `view.path-required` / `view.path-forbidden` / `ref.view-path` | error | view の type と path 指定の不整合 |
| `circuit.multi-use` | error | 1つの回線契約を複数linkが参照 (1契約=1結線) |
| `circuit.unused` | warning | active な回線がどのlinkからも未参照 |
| `circuit.decommissioned` | warning | 廃止済み回線を参照 |

## CLI

コピペで動く実行例(リポジトリ直下、自分のファイルに使うときはパスを差し替える)。

**uv の場合** (`uv sync` 済みの前提)

```powershell
uv run nwdsl validate examples\sample-corp\network.yaml            # 整合性検査
uv run nwdsl validate examples\sample-corp\network.yaml --strict   # 警告もエラー扱い
uv run nwdsl render   examples\sample-corp\network.yaml -o diagrams                # 全ビューを内蔵SVGで出力
uv run nwdsl render   examples\sample-corp\network.yaml -o diagrams --view wan-overview --format mermaid  # 簡易出力
uv run nwdsl tables   examples\sample-corp\network.yaml -o diagrams\tables.md      # 6表すべて
uv run nwdsl tables   examples\sample-corp\network.yaml --section circuits         # 回線一覧のみ標準出力
uv run nwdsl schema   -o nwdsl.schema.json
uv run nwdsl serve                          # playground (http://127.0.0.1:8321/) を起動
uv run nwdsl serve --port 9000 --no-browser # ポート指定 / ブラウザ自動起動なし
```

**pip の場合** (`pip install -e .` + `Activate.ps1` 済みの前提。`nwdsl` が見つからない場合は `.\.venv\Scripts\nwdsl.exe` に読み替える)

```powershell
nwdsl validate examples\sample-corp\network.yaml            # 整合性検査
nwdsl validate examples\sample-corp\network.yaml --strict   # 警告もエラー扱い
nwdsl render   examples\sample-corp\network.yaml -o diagrams                # 全ビューを内蔵SVGで出力
nwdsl render   examples\sample-corp\network.yaml -o diagrams --view wan-overview --format mermaid  # 簡易出力
nwdsl tables   examples\sample-corp\network.yaml -o diagrams\tables.md      # 6表すべて
nwdsl tables   examples\sample-corp\network.yaml --section circuits         # 回線一覧のみ標準出力
nwdsl schema   -o nwdsl.schema.json
nwdsl serve                          # playground (http://127.0.0.1:8321/) を起動
nwdsl serve --port 9000 --no-browser # ポート指定 / ブラウザ自動起動なし
```

`serve` は編集→自動描画の playground。図は内蔵SVGエンジンで描くので外部ツールは要らない (エンジンで D2 を選んだときだけ D2 バイナリを PATH または リポジトリ `.tools/` から自動検出する)。docs/ と examples/ はカレントディレクトリ基準で検出するため、リポジトリ直下での起動を推奨。

`--view` / `--section` は複数回指定できる。`--format` は `svg`(既定) / `d2` / `mermaid` / `all`(3つとも)。

PNG が必要なら Windows では Edge のヘッドレスで変換できる:

```powershell
& "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --headless --disable-gpu `
  --screenshot=out.png --window-size=1600,1000 --default-background-color=FFFFFFFF file:///C:/path/to/in.svg
```

## 描画エンジン

**正規の出力は内蔵SVGエンジン** ([ADR-0010](adr/0010-builtin-svg-canonical.md))。Python 内蔵で依存がなく、ノード/ラベル重なりゼロ・線のノード貫通ゼロを不変条件として全サンプル×全ビューで機械検証している ([ADR-0008](adr/0008-invariant-renderer.md))。リング・leaf-spine・多拠点概要も円環/2段/格子で描く。新しい表現 (トンネルの管、エリアや AS の範囲など) はこのエンジンにだけ実装する。

D2 / Mermaid は**テキストで貼れる簡易出力**として現機能で凍結している。壊れない限り残すが、新しい表現には追従しないので、管や範囲などは欠けたり近似になったりする。

- Mermaid (`.mmd`): GitHub / Obsidian に貼るとそのまま描画される
- D2 (`.d2`): SVG にするには D2 v0.7 系のバイナリで `d2 --layout=elk <view>.d2 <view>.svg`。リング・leaf-spine・10拠点超の概要では配置が破綻する ([ADR-0007](adr/0007-renderer-strategy.md))

## アーキテクチャ (コンポーネントと役割)

```
network.yaml ─▶ loader.py ─▶ model.py(pydantic) ─▶ validate.py ─▶ graph.py ─▶ シリアライザ群
   (唯一のソース)  YAML読込     スキーマ=型=検証      参照/意味検査   ビュー解決    (下記)
```

| コンポーネント | 役割 |
|---|---|
| `model.py` | スキーマの単一ソース。pydanticモデル=型=検証=JSON Schema生成元 |
| `loader.py` | YAML読込と構文レベル検証 (スキーマ違反を日本語で報告) |
| `validate.py` | 意味的整合性 (参照解決・linkタイプ制約・経路の隣接性など約20規則) |
| `graph.py` | View定義を **RenderGraph** (フォーマット非依存の中間グラフ) に解決。BFS向き付け・LAG束ね・経路オーバーレイもここ |
| `render_d2.py` / `render_mermaid.py` / `render_svg.py` | RenderGraph を各記法にシリアライズ。意味論 (色・線種) は3者で共通 |
| `svg_layout.py` | 内蔵SVGのレイアウトエンジン (不変条件保証, ADR-0008) |
| `tables.py` | 設計書向け6表をMarkdown生成 (接続先・収容先はlinksから逆引き) |
| `cli.py` / `webapp.py` | CLI 5コマンド / playground (ローカルWebサーバー) |

## エンティティ関係 (参照の向き)

```
Site ◀── Device ── Interface ──▶ Segment
            ▲          ▲
            │ endpoints │ (device:interface)
           Link ──▶ Circuit        Link ──▶ Cloud (端点として)
            ▲
           Path.hops (node列。隣接性はlinkで検証)
           Path.failure ──▶ Device / Cloud / Circuit
View ──▶ Site (include/exclude) / Path (type: path)
```

- ID参照はすべてバリデータが検査する。逆方向の導出 (IF→接続先、Circuit→収容先) は表生成が行う

## playground

`nwdsl serve` で起動するローカルUI。YAML編集 (ハイライト付き) → 自動検証+描画、内蔵SVGで描画 (D2/Mermaid の簡易出力にも切替可)、表/D2/Mermaidソースのタブ、Docsビューア (右上の「.md をコピー」でAIに読み込ませる用のMarkdown原文を取得可)。プレビューはドラッグ移動+ホイール拡大縮小。
