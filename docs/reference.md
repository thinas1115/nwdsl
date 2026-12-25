# リファレンス

nwdsl `0.1` の全フィールドの意味・制約・例。構文の機械可読な定義は `nwdsl schema` で書き出す JSON Schema、意味の検査は後半の「バリデーション規則」にまとめてある。

図の描き方の説明は内蔵SVGエンジン(既定の出力)のもの。見た目が分かるよう、図を描く表現には最小の YAML とその出力を「図の例」として添えてある (YAML は `docs/reference/` にある)。D2 / Mermaid の簡易出力は機能を凍結しているので、各項目に「D2/Mermaid は描かない」とある表現は出ない(後半の「描画エンジン」)。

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
| `role` | enum | - | `router` / `l3switch` / `l2switch` / `firewall` / `loadbalancer` / `wlc` / `ap` / `server` / `client`(PC等の利用者端末) / `other` (default)。図の配色と表の分類に使う。内蔵SVGでは `other` 以外の箱の左端に**機器種別のアイコン** (ルータは円筒に交差する矢印、L3 スイッチは四角に交差する矢印、L2 スイッチは四角に左右の矢印、FW はレンガの壁、LB は天秤、WLC は筐体に電波、AP は電波、サーバは縦長の筐体、端末はモニタ) を描き、凡例に図に出てくる種別名を載せる。配色はルータ・L3 スイッチが青、L2 スイッチが緑、FW が赤、LB が紫、WLC・AP が水色、サーバが灰、端末が橙 (例: `examples/device-types`) |
| `platform` | string | - | 機種・型番 (図のノードの2行目に表示) |
| `mgmt_ipv4` | string | - | 管理IP (CIDR形式) |
| `redundancy_group` | string | - | 冗長グループ名。冗長ペア・スタックに同じ名前を付ける。図では同じ段に横並びで置き、メンバ間の配線は水平線で直結する。仮想IP や Active / Standby は IF の `fhrp` で書く |
| `interfaces` | list | - | インターフェース定義 (下記) |
| `nat_rules` | list | - | 図で伝えたい NAT 変換 (下記「NAT」) |
| `static_routes` | list | - | 静的経路 (下記)。論理図でネクストホップへ向かう橙色の矢印として描く |
| `status` | enum | - | `up` (default) / `down`。down は故障・停止中の機器。図では箱を赤枠にして右上の角に障害の✕印を付け、つながる線を赤破線にする (下記「障害の描き方」) |
| `description` | string | - | 補足 |

図の例 ([YAML](reference/roles/network.yaml)):

![role ごとのアイコンと配色](reference/roles/generated-svg/physical.svg)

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

図の例 ([YAML](reference/fhrp/network.yaml)):

![HSRP の仮想ゲートウェイ](reference/fhrp/generated-svg/logical.svg)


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

**図での描き方 (内蔵SVGのみ)**: L3 の図 (layers に `logical` を含み `wan-circuit` を含まないビュー、拠点を畳んだ図を除く) で、機器からネクストホップへ**橙色の片矢印**を引き、宛先プレフィックスを線の上に置く。ネイバー関係 (緑の破線の両矢印) とは色と矢印の向きで区別する。主系は実線、副系 (`distance` 指定) は破線。同じ機器から同じ行き先・同じ出力 IF への主系 (または副系) は1本にまとめ、`0.0.0.0/0, 10.0.0.0/8` のように並べる。凡例に「静的経路 (→ ネクストホップ)」「静的経路の副系 (フローティング)」が加わる。回線ラベルが番号札になる図でも、静的経路は回線ではないので番号札にせず、宛先を線の上に書く。

矢印の行き先は次の順に決める:

1. `next_hop` のアドレスを持つ IF がある機器
2. 無ければ、`next_hop` を含むサブネットの自機 IF を出力 IF とし、その IF につながる link の相手 (機器・網)。ISP のルーターなど YAML に無い相手は、回線の先の網 (インターネット等) になる
3. link が無く出力 IF がセグメントに属していれば、そのセグメント

どれにも当たらない経路は図に描かず、`validate` が警告 (`static.next-hop-unresolved`) を出す。`nwdsl tables` は静的経路があるとき「静的経路一覧」(機器・宛先・ネクストホップ・出力IF・行き先・AD・説明) を出す。D2/Mermaid は凍結しているため静的経路を描かない。

図の例 ([YAML](reference/static/network.yaml)):

![静的経路の主系と副系](reference/static/generated-svg/logical.svg)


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

図の例 ([YAML](reference/nat/network.yaml)):

![NAT の inside / outside と変換表](reference/nat/generated-svg/logical.svg)


## clouds (事業者網・外部網)

IP-VPN網・広域Ethernet網・インターネットなど、内部構造を持たない「雲」。

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `id` | string | ✓ | 網ID (devices と合わせて一意) |
| `name` | string | ✓ | 表示名 (例: `NTT Com IP-VPN網`) |
| `kind` | enum | - | `wan` (default) / `internet` / `other` |
| `status` | enum | - | `up` (default) / `down`。down は網の障害。図では雲を赤枠にして右上に障害の✕印を付け、つながる回線を赤破線にする (下記「障害の描き方」) |
| `description` | string | - | 補足 |

**図での描き方 (内蔵SVGのみ)**: 網は横一列に並べ、つながる機器・拠点の上まで横に広げて、線をまっすぐ下ろす。広げきれない相手へは、網のすぐ下に横線を1本通す。網の左右の順は、線の交差が少なくなるように自動で決まる。

線の名前を番号札にする図では、1本のトンネルの両端と、同じ網への同じ内容の回線に同じ番号を付け、対応表の1行にまとめる。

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
| `via` | string | - | 経由する網ID (clouds を参照、logical / tunnel のみ)。論理図で網の雲を通る線として描く |
| `status` | enum | - | `up` (default) / `down`。down は障害・抜線中などで止まっている接続。図では赤破線にして、線・IF 名・ラベルに重ならない区間の中ほどに障害の✕印を付ける。障害試験や障害対応の説明図向け (下記「障害の描き方」) |
| `lag` | string | - | 所属する LAG (Port-channel) 名 (lan-cable のみ。例: `Po1`)。同じ機器ペア間で同じ `lag` を持つ配線は、メンバー線を本数分描いて楕円で束ね、`Po1 ×2` のように LAG 名と本数を添える。速度・媒体 (`speed` / `media`) は LAG 表記には書かず、メンバーのうち1本の線ラベルとして1回だけ表示する (メンバーごとに `description` が異なる場合はそれぞれに表示) |
| `speed` | string | - | リンク速度 (lan-cable のみ。例: `1G`, `10G`)。物理図の線ラベルに表示 |
| `media` | string | - | ケーブル・媒体種別 (lan-cable のみ。例: `UTP Cat6`, `SMF LR`, `DAC`)。物理図の線ラベルに `10G SMF` のように表示 |
| `vlan` | object | - | スイッチポートの VLAN (lan-cable のみ)。`{mode: trunk, vlans: "10,20", native: 999}` / `{mode: access, vlans: "10"}`。`vlans` は trunk なら許可 VLAN の並び (`10,20,100-110`、全許可は `all`)、access なら VLAN ID 1つ。`native` は trunk のみ。内蔵SVGでは、**物理図はトランクと分かる程度**に、trunk の配線の下側の機器の IF 名の上へ `Trunk` とだけ添える (access は書かない)。VLAN まで書くのは views の `show_vlans: true` を付けた **L2 構成図**で、IF 名に `Trunk VLAN 10,20 / native 999`、`Access VLAN 10` を添える (実務でも許可 VLAN・ネイティブ VLAN は物理図ではなく L2 図やポート設計表に書くため)。横に直結する配線は endpoints の1つめの機器の IF 名の下。L2 構成図では、配線を通す VLAN ごとの色の線を平行に並べ (アクセスはその VLAN の色の1本)、凡例に VLAN 番号とセグメント名を載せる。速度・媒体と LAG の束ね (`Po1 ×2`) は物理図と同じに描く (横向きの LAG のトランクは `Po1 ×2 Trunk VLAN …` と LAG 名に並べる)。L3 スイッチなどの SVI (配線の無い IF でセグメントに属するもの) は箱に `Vlan10: 10.1.10.2/24` のように出す。許可 VLAN が `all` や 7 つ以上のときは色分けせず文字だけにする。`nwdsl tables` の接続一覧に VLAN 列が加わる (vlan を書いた構成のみ)。D2/Mermaid は凍結しているため描かない |
| `encap` | string / list | tunnel は ✓ | トンネルのカプセル化 (**tunnel では必須、他typeでは指定不可**)。`gre` / `ipsec` / `l2tp` / `l2tpv3` / `pptp` / `l2f`。重ねるときは内側から順に書く (`[gre, ipsec]` = GRE over IPsec、`[l2tp, ipsec]` = L2TP over IPsec)。内蔵SVGの管の描き分けと、`nwdsl tables` の接続一覧のカプセル化列 (encap を書いた構成のみ) に使う (下記「トンネルの種類」) |
| `description` | string | - | 補足 (tunnel では図の線ラベル、logical ではネイバー関係の両矢印のラベルになる) |

LAG・速度・媒体・VLAN の図の例 ([YAML](reference/links/network.yaml)):

![物理構成図の LAG・速度媒体・Trunk の印](reference/links/generated-svg/physical.svg)

![L2 構成図の VLAN](reference/links/generated-svg/l2.svg)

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
| `logical` | L3 のつながりとルーティングのネイバー関係 | 緑の破線。網を経由しない隣接は機器同士を結ぶ両矢印 (`description` がラベル、端に IF 名)。`via` 付きは、論理だけの図では各機器から網の雲へ1本ずつ、回線と同じ図では網を通る灰色の破線と拠点間の両矢印。`domain` 付きはドメイン色の線 (両矢印は付けない)。ネイバー関係の線は配置 (段) を決めないが、機器どうしを結ぶ線がネイバー関係しかない論理だけの図では、ネイバー関係の向き (endpoints の 1 つめ → 2 つめ) で上から下へ段を並べる。端点の IF を省略すると回線・配線から補う | circuit不可。cloud端点不可 |
| `tunnel` | オーバーレイ (IPsec/GRE/L2TP等) | 紫の管 (縁取りした太い帯)。`encap` で種類を描き分ける (下記)。回線と同じ図では別の線にせず、通っている wan-circuit を管で包み、トンネル名と両端は凡例に出す。回線の無い側の区間は論理図に任せる (経路図では管だけを残す)。同じ機器から同じ網へ出る同じ種類のトンネルは1本の管にまとめ、番号札を並べて付ける。種類の違うトンネルは管を並べて描く。D2/Mermaid は縁取りできないため淡紫の太線 | circuit不可。cloud端点不可 |

logical (`via`) と tunnel の図の例 ([YAML](reference/overlay/network.yaml)):

![網経由のネイバーとトンネルの管 (論理構成図)](reference/overlay/generated-svg/logical.svg)

![トンネルが回線を包む管 (WAN 概要図)](reference/overlay/generated-svg/overview.svg)

### トンネルの種類 (`encap`)

トンネルとは、あるパケットやフレームを別の IP パケットで包み (カプセル化)、途中の網からは中身が見えない通り道として運ぶ仕組み。何で包むか (GRE / IPsec / L2TP など) で、暗号化されるか、運べるのが IP パケットだけか L2 のフレームまでかが変わる。内蔵SVGでは `encap` から次のように管を描き分ける。

| 見た目 | 意味 | 例 |
|---|---|---|
| 管の層の数 | カプセル化の重なり。1つにつき1層で、外側ほど太い | `gre` は1層、`[gre, ipsec]` は IPsec の管の中に GRE の管 |
| 紫の管 | IP パケットを運ぶトンネル | `gre`、`ipsec` |
| 緑の管 | L2 のフレーム (PPP / Ethernet) を運ぶトンネル | `l2tp`、`l2tpv3`、`pptp`、`l2f` |
| 鍵の印 | IPsec で暗号化している | `ipsec` を含むもの。管の機器側の端の近くに付ける |

`encap` は tunnel では必須 (無いと `link.encap-required` のエラー)。トンネルの種類を線のラベル (`description`) に書く運用に頼らず、YAML に必ず種類が入り、図に必ず出るようにするため。`description` には種類ではなく用途 (「本線」「バックアップVPN」など) を書く。凡例には、回線と同じ図ではトンネルごとに名前と両端と種類 (名前に種類が書いてあれば省く) を、論理図では管の種類ごとに1行を載せる。種類の違うトンネルが同じ回線を通るとき、その回線の管は種類を描き分けず紫の管1層にする (種類は凡例で分かる)。D2/Mermaid は凍結しているため描き分けない。

図の例 ([YAML](../examples/tunnels/network.yaml)):

![トンネルの種類 (WAN 概要図)](../examples/tunnels/generated-svg/overview.svg)

![トンネルの種類 (論理構成図)](../examples/tunnels/generated-svg/logical.svg)

## segments (L3セグメント)

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `id` | string | ✓ | セグメントID (一意) |
| `site` | string | ✓ | 所属拠点ID |
| `name` | string | - | セグメント名 |
| `vlan` | int | - | VLAN ID (1〜4094) |
| `ipv4` | string | - | ネットワークアドレス (例: `10.1.10.0/24`。ホストビットが立っていると構文エラー) |
| `description` | string | - | 補足 |

**論理図での端末の配置**: ルーター・L3スイッチ・FW・LB と、2つ以上のセグメントに属する機器を「GW」とみなし、GW → セグメント → 端末の3段で描く。端末 (`role: server` など、そのセグメントにだけ属する機器) はセグメントの下に線でぶら下げる。論理図には配線 (lan-cable) を混ぜないので、端末とスイッチの配線は出ない。ほかに GW が2台以上つながるセグメント (FW の冗長ペアの下の FW-ルータ間など) にいて、その奥にもセグメントを持つルータは、そのセグメントの下に置く (GW → セグメント → ルータ → 奥のセグメント)。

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
- **domain 側の `members` の `"機器ID:IF名"`** (IF 単位): その IF の線に沿った帯で塗る。ただし、図の中で機器・網につながる IF (ネイバー関係・配線・回線の端) がすべてそのドメインに入っている機器は、機器ごと面で囲み、同じ拠点の中でそうした機器どうしを結ぶ線は帯にしない (面に含まれるため)。WAN 区間や拠点をまたぐ線、別ドメインの IF も持つ機器 (ABR 等) につながる線は帯のまま。LAN のセグメント側の IF (passive 等) は判定に使わない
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
- **内蔵SVGのみ**: 帯・面塗りとドメイン名が描かれる。機器単位の囲みは拠点ごと (間にある無関係な機器を囲まないため)。拠点ごとに分かれた囲みでも、ドメイン名は図に1つだけ (左上の囲み) 付け、残りは色と凡例で示す
- **D2/Mermaid**: 面塗りができないため、`members` のドメインは機器名の下に〔BGP AS 65001〕のように添える

網を経由する (`via`) ネイバーは図の種類で描き方を変える。**論理だけの図** (layers に wan-circuit を含まない) では、各機器から網の雲へ緑の破線を1本ずつ引き、機器側に `description` (例: `BGP`) と WAN 側 IF を添える。同じ機器から同じ網への線は1本にまとめるので、ハブ&スポークでも線が交差しない。**回線と同じ図** (経路図など) では、網を通る灰色の破線 (L3 のつながり) と、拠点・機器同士を結ぶ緑の破線の両矢印 (ネイバー関係) に分けて描く。

**回線の番号札との関係**: 回線ラベルが番号札と対応表になる図でも、ネイバー関係の名前は番号札にせず線の上に書く (OSPF の帯の名前と同じ扱い)。番号札が付くのは回線・トンネルだけ。

**専用線の上のネイバー**: 網を経由しない隣接で、同じ2台 (と IF) を直接結ぶ `wan-circuit` がある場合 (Direct Connect 等の専用線)、論理だけの図では両矢印の代わりに、その回線の L3 の線を回線名付きで引き、線に沿った帯と `description` の名前でネイバー関係を示す (凡例にも帯の名前が出る)。どの回線の上で張っているかを線そのもので示すため。D2/Mermaid は従来どおり両矢印。

両矢印で描く図で、1台の機器が同じラベルで3台以上とネイバーを張る場合は、両矢印を1本ずつ引かずに**束ねて描く**。ハブから1本の幹を出し、各ピアへ枝を下ろす (ラベルはハブ側に1つだけ)。2台以下のときは1本ずつの両矢印。

図の例 ([YAML](reference/domains/network.yaml)):

![機器単位の範囲 (BGP AS) と IF 単位の帯 (OSPF エリア)](reference/domains/generated-svg/logical.svg)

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

図の例 ([YAML](reference/zones/network.yaml)):

![セキュリティゾーン図](reference/zones/generated-svg/zones.svg)


## paths (通信経路)

正常時・障害時のトラフィックの通り道。通る機器と網を順に書き、隣り合うホップの間に実在の link があることを `validate` が確かめる。

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `id` | string | ✓ | 経路ID (一意) |
| `title` | string | - | 経路の表示名 |
| `hops` | list | ✓ | 始点→終点の順序付きホップ列 (2件以上) |
| `failure` | list | - | この経路が前提とする障害の箇所 (device / cloud / circuit の ID)。図では障害の✕印を付ける (機器・網は赤枠と✕印でつながる線は赤破線、回線は赤破線と✕印) |
| `fallback_of` | string | - | 正常時経路のID。指定すると当該経路が灰破線で併記される |
| `description` | string | - | 補足 |

経路図の例は [チュートリアル](tutorial.md) の「5. 通信経路を描く」と [実務パターン集](patterns.md) の「通信経路(正常時・障害時)」にある。

### paths[].hops

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `node` | string | ✓ | ホップのノードID (device または cloud) |
| `protocol` | string | - | このホップへの到達を決めるプロトコル (例: HSRP, BGP)。線ラベルに表示 |
| `note` | string | - | 経路選択の理由 (例: standbyがactive昇格)。線ラベルに表示 |

## 障害の描き方 (status: down と failure_points)

機器・網・回線・配線の障害は、どれも同じ**障害の✕印** (白い丸に赤い✕) で示し、凡例に「障害ポイント」と載せる。

| 対象 | 書き方 | 図 |
|---|---|---|
| 機器 | `devices[].status: down` | 箱を赤枠・薄赤にし、右上の角に✕印。つながる線は赤破線 (✕印なし) |
| 網 | `clouds[].status: down` | 雲を赤枠・薄赤にし、輪郭の右上に✕印。つながる回線は赤破線 (✕印なし) |
| 回線・配線 | `links[].status: down` | 赤破線にし、線の上に✕印 |
| 経路図の障害 | `paths[].failure` | 上と同じ |

✕印は壊れている所にだけ付け、障害の機器・網につながっているだけの線には付けない (どこが壊れたかを1か所で示すため)。D2/Mermaid は凍結しているため、赤枠・赤破線だけで✕印は描かない (例: `examples/status-down`)。

図の例 ([YAML](reference/failure/network.yaml)):

![status: down の機器・網・回線](reference/failure/generated-svg/physical.svg)


### failure_points (障害ポイント一覧図)

想定する障害点を1枚の構成図に番号付きで示し、番号ごとに想定事象と影響を一覧にした「障害ポイント一覧図」を作る。番号は書いた順に 1 から振る。

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `id` | string | ✓ | 障害ポイントID (一意) |
| `target` | string | ✓ | 障害の対象。機器ID (devices)、網ID (clouds)、回線ID (circuits)、接続ID (`links[].id`。配線・回線の線1本) |
| `event` | string | ✓ | 想定事象 (例: 機器故障、回線断、網障害、配線断) |
| `impact` | string | - | 影響と切替の動き (例: HSRP で hq-rt02 が Active へ) |
| `description` | string | - | 補足 (表にのみ表示) |

```yaml
failure_points:
  - {id: fp-hq-rt01, target: hq-rt01, event: 機器故障, impact: HSRP で hq-rt02 が Active へ}
  - {id: fp-ipvpn,   target: ipvpn,   event: 網障害,   impact: 大阪はインターネット VPN へ切替}
views:
  - {id: failure-points, title: 障害ポイント一覧図, layers: [lan-cable, wan-circuit], show_failure_points: true}
```

**図での描き方 (内蔵SVGのみ)**: views に `show_failure_points: true` を付けた図で、各対象に障害の✕印と**赤地の番号**を付け、図の下に「障害ポイント一覧」(No. / 種別 / 対象 / 想定事象 / 影響) を置く。種別は 機器 / 網 / 回線 / 配線。機器・網は箱の右上、回線・配線は線の上で、ほかの線・IF 名・ラベル・箱に重ならない所に置く。同じ所に複数あるときは下へずらして並べる。障害ポイントの番号と回線の番号札が1枚に混ざらないよう、この図では線のラベル (回線名・速度・媒体) を出さない (回線名は一覧の「対象」に書く)。`show_failure_points` を付けない図には何も出さない。`nwdsl tables` は「障害ポイント一覧」の表も出す (例: `examples/sample-corp` の `failure-points`)。

図の例 ([YAML](reference/failure-points/network.yaml)):

![障害ポイント一覧図](reference/failure-points/generated-svg/failure-points.svg)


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
| `show_vlans` | bool | - | true で L2 構成図にする。配線を VLAN ごとの色の線で描き、IF 名に許可 VLAN・ネイティブ VLAN・アクセス VLAN を添え、凡例に VLAN を載せる。速度・媒体と LAG の束ねは物理図と同じ。SVI を箱に出す。既定 false (物理図では trunk に `Trunk` とだけ書く) |
| `show_zones` | bool | - | true でセキュリティゾーン (zones) の囲みを描く。論理図でのみ有効。既定 false (ゾーンは描かない) |
| `show_failure_points` | bool | - | true で障害ポイント一覧図にする (failure_points の対象に✕印と番号、図の下に一覧)。既定 false |
| `legend` | enum | - | 凡例の置き場所。`right`(既定)=図の右 / `bottom`=図の下に横並び (図の幅で折り返す)。凡例のぶん図が横に広がらないので、横幅の限られた所 (Web ページの本文欄など) に載せる図に向く。内蔵SVGエンジンのみ |
| `note` | string | - | タイトル下に「※ …」で表示する注記。描画範囲の断り書き (例: `他フロア・サーバ室は省略`) 向け。内蔵SVGエンジンで表示 |
| `order` | enum | - | 拠点の左右順序。`auto`(既定)=網への線の交差が少なくなる順に並べ替える (交差が減らないなら宣言順のまま) / `declared`=`sites`の宣言順で固定しビュー間の順序を一致させる。内蔵SVGエンジンで有効 (D2 の簡易出力は外部エンジンのため順序を保証できず`auto`と同じ挙動になる) |
| `tiers` | list | - | 拠点と網を段に並べる。上の段から順に、その段に置く `sites` / `clouds` の ID を左から書く (下記)。省略時は、網を上に横一列、拠点をその下に横一列で並べる。内蔵SVGエンジンのみ |
| `description` | string | - | 補足 |

よく使うビューの組み合わせ:

| 図 | 書き方 |
|---|---|
| 物理構成図 | `layers: [lan-cable, wireless, wan-circuit]` |
| L2 構成図 (VLAN) | `layers: [lan-cable]` + `show_vlans: true` |
| 論理構成図 | `layers: [logical, tunnel]` |
| セキュリティゾーン図 | `layers: [logical]` + `show_zones: true` |
| WAN 概要図 | `layers: [wan-circuit, tunnel]` + `collapse_sites: true` |
| 段に並べた WAN 概要図 | WAN 概要図に `tiers: [[センタ], [網A], [中継拠点], [網B], [拠点, 拠点]]` を足す |
| 拠点の詳細図 | 上のどれかに `include_sites: [拠点ID]` |
| 通信経路図 | `type: path` + `path: 経路ID` |
| 障害ポイント一覧図 | `layers: [lan-cable, wan-circuit]` + `show_failure_points: true` |

物理図・論理図など複数のビューで同じ拠点を同じ左右位置に揃えたい場合は、両方のビューに `order: declared` を付ける (例: `examples/sample-corp`)。

### tiers (段に並べる)

「拠点 ― 網 ― 中継拠点 ― 網 ― センタ」のように網を 2 つ以上はさむ構成は、`tiers` を付けると上から段に並ぶ。

```yaml
views:
  - id: overview
    title: WAN 概要図
    layers: [wan-circuit]
    collapse_sites: true
    tiers: [[dc], [core], [ap1, ap2], [access], [br1, br2, br3, br4]]
```

- 1 つの `[ ]` が 1 段。書くのは拠点 (`sites`) と網 (`clouds`) の ID で、機器の ID は書けない
- 段の中の左右は書いた順になる。`order` は使わない
- 付けたビューだけに効く。物理構成図・論理構成図・経路図にも付けられる
- 回線が下の段にだけ出る拠点は、ルータが下、LAN が上になる
- 図に出る拠点や網を書き漏らすと警告 (`view.tier-missing`) を出し、一番下の段に置く。図に出ないものを書いても問題ない

図の例 ([YAML](../examples/three-tier/network.yaml)):

![センタ・中継網・AP・アクセス網・拠点を段に並べた WAN 概要図](../examples/three-tier/generated-svg/overview.svg)

## スコープ — 何を書けて、何を書かないか

nwdsl は構成図・経路図・設計書の表を作るためのモデルに留めている。views で宣言できるのは抜き出し・畳み込み・強調までで、座標や色は書けない (図ツールの設定を YAML で作り直すことになるため)。

| 書ける | 書かない |
|---|---|
| 拠点 / 機器 / IF / 回線契約 / 接続 / セグメント / ルーティングの範囲 / 通信経路 / ビュー | Config 全文、ACL、QoS、BGP ネイバーの詳細パラメータ、監視設定、ラック・パッチパネルの収容、座標・色 |
| 図で伝えたい静的経路・NAT 変換 (`static_routes` / `nat_rules`) | 全部の静的経路・全部の NAT ルール (ルーティング表・パラメータシートの役割) |
| ゲートウェイ冗長 (`fhrp`)、トランクの VLAN (`vlan`)、セキュリティゾーン (`zones`) | |

## バリデーション規則

`nwdsl validate` が検査する規則。error が1件でもあると終了コード 1 で終わり、`render` と `tables` も止まる。`--strict` を付けると warning もエラーとして扱う。

YAML の構文とスキーマ違反 (未定義のフィールド、型、IP アドレスの書式、ホストビットが立ったネットワークアドレスなど) は、この表より前の読み込みの段階でエラーになる。

| コード | レベル | 内容 |
|---|---|---|
| `dup.id` | error | ID の重複 (devices と clouds は同じ名前空間) |
| `dup.interface` | error | 同じ機器の中で IF 名が重複 |
| `ref.site` / `ref.segment` / `ref.circuit` / `ref.endpoint` / `ref.interface` / `ref.view-site` / `ref.view-tier` | error | 参照先が無い |
| `ref.zone` | error | IF の `zone` が zones に無い |
| `ref.domain` | error | link の `domain` が domains に無い |
| `ref.domain-member` | error | domains[].members の機器・網、または `"機器ID:IF名"` の IF が無い |
| `ref.via` | error | `via` が clouds に無い |
| `endpoint.cloud-interface` | error | 網の端点に IF を書いた |
| `link.lan-endpoint` / `link.lan-cross-site` | error | lan-cable の端点が機器 IF でない / 拠点をまたぐ |
| `link.wireless-endpoint` / `link.wireless-cross-site` | error | wireless の端点が機器 IF でない / 拠点をまたぐ |
| `link.wan-endpoint` / `link.wan-same-site` | error | wan-circuit の端点の誤り / 同じ拠点の機器同士 |
| `link.overlay-endpoint` | error | logical / tunnel の端点に網を書いた |
| `link.circuit-required` / `link.circuit-forbidden` | error | wan-circuit に `circuit` が無い / それ以外に `circuit` を書いた |
| `link.phys-attr-forbidden` | error | `speed` / `media` / `lag` を lan-cable 以外に書いた |
| `link.vlan-forbidden` | error | `vlan` を lan-cable 以外に書いた |
| `link.via-forbidden` | error | `via` を logical / tunnel 以外に書いた |
| `link.encap-required` | error | tunnel に `encap` (トンネルの種類) を書いていない |
| `link.port-reuse` | error | 同じ物理ポートを複数の配線・回線が使っている (無線 IF は対象外) |
| `circuit.multi-use` | error | 1つの回線契約を複数の link が参照している (1契約 = 1結線) |
| `fhrp.vip-subnet` | error | 仮想IP が IF のサブネットに含まれない |
| `ref.path-node` / `ref.path-failure` / `ref.path-fallback` | error | 経路の参照先が無い |
| `ref.failure-point-target` | error | failure_points の `target` が devices / clouds / circuits / links に無い |
| `path.hop-not-adjacent` / `path.hop-duplicate` | error | 隣り合うホップを結ぶ link が無い / 同じノードが続く |
| `view.path-required` / `view.path-forbidden` / `ref.view-path` | error | view の `type` と `path` が合わない / 経路が無い |
| `circuit.unused` | warning | 利用中 (`active`) の回線契約をどの link も参照していない |
| `circuit.decommissioned` | warning | 廃止済みの回線契約を参照している |
| `fhrp.no-segment` | warning | `fhrp` を書いた IF に `segment` が無く、仮想IP を図に描けない |
| `fhrp.active-count` | warning | 同じ仮想IP の Active が1台でない |
| `nat.no-outside` | warning | `nat_rules` があるのに `nat: outside` の IF が無い |
| `nat.inside-not-host` | warning | 静的NAT・静的NAPT の `inside` がアドレス1つでない |
| `view.tier-duplicate` | error | `tiers` に同じ拠点・網を 2 回書いた |
| `view.tier-missing` | warning | 図に出る拠点・網が `tiers` に書かれていない (一番下の段に置く) |
| `view.failure-points-empty` | warning | `show_failure_points` のビューがあるのに failure_points が無い |
| `static.next-hop-unresolved` | warning | 静的経路のネクストホップの行き先が見つからず、図に描けない |

## CLI

リポジトリ直下で動く実行例。自分のファイルに使うときはパスを差し替える。

**uv の場合** (`uv sync` 済み)

```powershell
uv run nwdsl validate examples\sample-corp\network.yaml            # 検証
uv run nwdsl validate examples\sample-corp\network.yaml --strict   # 警告もエラーとして扱う
uv run nwdsl render   examples\sample-corp\network.yaml -o diagrams                # 全ビューを SVG で出力
uv run nwdsl render   examples\sample-corp\network.yaml -o diagrams --view wan-overview --format mermaid  # Mermaid の簡易出力
uv run nwdsl tables   examples\sample-corp\network.yaml -o diagrams\tables.md      # すべての表
uv run nwdsl tables   examples\sample-corp\network.yaml --section circuits         # 回線一覧だけを標準出力へ
uv run nwdsl schema   -o nwdsl.schema.json
uv run nwdsl serve                          # playground (http://127.0.0.1:8321/) を起動
uv run nwdsl serve --port 9000 --no-browser # ポートを指定 / ブラウザを開かない
```

**pip の場合** (`pip install -e .` と `Activate.ps1` 済み。`nwdsl` が見つからないときは `.\.venv\Scripts\nwdsl.exe` と読み替える)

```powershell
nwdsl validate examples\sample-corp\network.yaml
nwdsl render   examples\sample-corp\network.yaml -o diagrams
nwdsl tables   examples\sample-corp\network.yaml -o diagrams\tables.md
nwdsl schema   -o nwdsl.schema.json
nwdsl serve
```

| コマンド | オプション | 説明 |
|---|---|---|
| `validate <file>` | `--strict` | 構文と整合性を検査する。error があると終了コード 1 |
| `render <file>` | `-o <dir>` (既定 `diagrams`)、`--view <id>` (複数可)、`--format svg / d2 / mermaid / all` (既定 `svg`) | ビューごとに図を書き出す。ファイル名はビューID |
| `tables <file>` | `-o <file>` (省略で標準出力)、`--section <id>` (複数可) | 設計書向けの Markdown の表を出す |
| `schema` | `-o <file>` (省略で標準出力) | JSON Schema を出す (エディタの補完用) |
| `serve` | `--port <n>` (既定 8321)、`--no-browser` | playground を起動する |

`tables` の `--section` に指定できる表:

| ID | 表 | 既定の出力 |
|---|---|---|
| `sites` | 拠点一覧 | 常に出す |
| `devices` | 機器一覧 | 常に出す |
| `interfaces` | インターフェース一覧 (接続先を links から求める) | 常に出す |
| `circuits` | 回線一覧 (収容先を links から求める) | 常に出す |
| `links` | 接続一覧 (`vlan` を書いた構成では VLAN 列、`encap` を書いた構成ではカプセル化列が加わる) | 常に出す |
| `segments` | セグメント一覧 | 常に出す |
| `routes` | 静的経路一覧 | `static_routes` があるときだけ |
| `fhrp` | ゲートウェイ冗長一覧 | `fhrp` があるときだけ |
| `nat` | NAT 変換一覧 | `nat_rules` があるときだけ |
| `failure-points` | 障害ポイント一覧 | `failure_points` があるときだけ |

`serve` は docs/ と examples/ を今いるディレクトリから探すので、リポジトリ直下で起動する。PNG が欲しいときは playground の「.png DL」で保存できる。

## 描画エンジン

**既定の出力は内蔵SVGエンジン**。Python だけで動き、外部ツールは要らない。機器・文字が重ならないこと、線が機器の箱を突き抜けないことを、全サンプルの全ビューでテストしている。リング・leaf-spine・多拠点の概要図も円環・2段・格子に並べて描く。この文書で説明している表現はすべてこのエンジンで描ける。

D2 / Mermaid は**テキストで貼れる簡易出力**で、機能を凍結している。新しい表現 (トンネルの管、ルーティングの範囲、静的経路、NAT、仮想ゲートウェイ、ゾーン、VLAN、障害の✕印と障害ポイント一覧図など) は出ないか、近い形になる。

- Mermaid (`.mmd`): GitHub や Obsidian に貼るとそのまま図になる
- D2 (`.d2`): SVG にするには D2 v0.7 系のバイナリで `d2 --layout=elk <view>.d2 <view>.svg`。リング・leaf-spine・10拠点を超える概要図では配置が崩れる

## エンティティの参照関係

箱はトップレベルの項目 (`interfaces` は機器の中の項目)、箱の中の行は ID を書くフィールド。矢印は、そのフィールドに書いた ID がどの項目を指すかを表す。

### 拠点・機器・セグメント・ゾーン

![devices・interfaces・segments が sites・segments・zones を参照する図](images/reference-sites-devices.svg)

- 機器とセグメントは、それぞれ `site` で拠点に属する
- セグメントとゾーンへの所属は、機器ではなく IF ごとに書く

### 接続・回線契約・ルーティングドメイン

![links と domains が circuits・devices・interfaces・clouds を参照する図](images/reference-links.svg)

- `endpoints` と `members` の書き方は、機器が `機器ID`、IF が `機器ID:IF名`、網が `網ID`。`endpoints` に使える書き方は接続の `type` で決まる (前の「type の意味と制約」の表)
- ドメインへの所属は、接続の `domain` とドメインの `members` のどちらからでも書ける

### 経路・障害ポイント・ビュー

![paths・failure_points・views が devices・clouds・circuits・links・sites を参照する図](images/reference-paths-views.svg)

- 点線の枠を指す矢印は、機器と網のどちらの ID も書けることを表す
- `hops` で隣り合うノードの間には、実際の接続 (links) が要る
- `fallback_of` には、迂回する前の正常時の経路を書く

参照先があるかどうかは、すべて `validate` が確かめる。逆向き (IF → 接続先、回線契約 → 収容先) は表を作るときに求める。

## playground

`nwdsl serve` で起動するローカルの画面 (ブラウザ版は https://thinas1115.github.io/nwdsl/ )。YAML を編集すると、その場で検証して図を描き直す。図・表・D2 / Mermaid のソースをタブで切り替えられ、SVG・PNG・表を保存できる。描画は内蔵SVGが既定で、D2 / Mermaid の簡易出力にも切り替えられる。ドキュメント欄では docs/ の文書を読め、右上の「.md をコピー」で Markdown のまま取り出せる。プレビューはドラッグで移動、ホイールで拡大・縮小できる。
