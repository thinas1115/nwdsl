# 実務パターン集

実務でよく出る構成の書き方。YAML は `examples/` のサンプルをもとにした断片で、図はそのサンプルから生成したもの。断片だけでは動かないので、全体は各節の「出典」のサンプルを見てほしい。各フィールドの細かい決まりは [リファレンス](reference.md) にある。

ここに出てくる表現のうち、冗長ペアの横並び・回線・網・セグメント以外はどれも任意で、書いたときだけ図に出る。要る図にだけ足せばよい。

## 1. 冗長ペアとゲートウェイ冗長(HSRP / VRRP)

2 台で組む冗長ペアには同じ `redundancy_group` を付ける。図では同じ段に横並びになる。

仮想 IP と Active / Standby は、ペアの各機器の同じセグメントの IF に `fhrp` で書く。

```yaml
devices:
  - id: hq-core01
    site: hq
    role: l3switch
    redundancy_group: hq-core
    interfaces:
      - {name: Vlan10, ipv4: 10.1.10.2/24, segment: hq-server,
         fhrp: {protocol: hsrp, vip: 10.1.10.1, role: active, group: 10, priority: 110}}
  - id: hq-core02
    site: hq
    role: l3switch
    redundancy_group: hq-core
    interfaces:
      - {name: Vlan10, ipv4: 10.1.10.3/24, segment: hq-server,
         fhrp: {protocol: hsrp, vip: 10.1.10.1, role: standby, group: 10, priority: 100}}
```

論理構成図では、2 台の IF からの線が仮想ゲートウェイ(点線の楕円。中に `VIP 10.1.10.1` と `HSRP 10`)に集まり、そこからセグメントへ 1 本つながる。各機器の線の端には実 IP・役割・優先度(`.2 Active Pri 110`)が付く。VRRP は `protocol: vrrp` と書き、役割は `Master` / `Backup` と表示される。

出典: [complex-lan](../examples/complex-lan/)

![HSRP の仮想ゲートウェイを含む論理構成図](../examples/complex-lan/generated-svg/logical-all.svg)

## 2. IP-VPN・広域イーサネットなど多拠点の網

網は `clouds` に 1 つ書き、各拠点の回線を `wan-circuit` で網につなぐ。回線の契約情報は `circuits` に書き、`circuit` で指す。

```yaml
clouds:
  - {id: wide-ether, name: 広域Ethernet網, kind: wan}
circuits:
  - {id: cct-we-hq1, provider: キャリアA, service: 広域Ethernet, bandwidth: 1G}
  - {id: cct-we-dc,  provider: キャリアA, service: 広域Ethernet, bandwidth: 10G}
links:
  - {type: wan-circuit, endpoints: ["hq-rt01:Gi0/0/0", "wide-ether"], circuit: cct-we-hq1}
  - {type: wan-circuit, endpoints: ["dc-rt01:Te0/0/0", "wide-ether"], circuit: cct-we-dc}
```

網の上でルーティングのネイバーを張るときは、`logical` に `via` で網を書く(論理構成図で網を通る線になる)。

```yaml
  - {type: logical, endpoints: ["hq-rt01", "osk-rt01"], via: ipvpn, description: BGP}
```

出典: [hq-dc-cloud](../examples/hq-dc-cloud/)

![広域イーサネットと専用線の物理構成図](../examples/hq-dc-cloud/generated-svg/physical-all.svg)

## 3. 2 拠点を直接結ぶ専用線

網を介さない回線は、機器の IF 同士を `wan-circuit` で直接結ぶ。上の図の AWS Direct Connect がこの書き方。

```yaml
circuits:
  - {id: cct-dx, provider: エクイニクス経由, service: AWS Direct Connect 専用線, bandwidth: 1G}
links:
  - {type: wan-circuit, endpoints: ["dc-rt01:Te0/0/3", "aws-vgw01:dx1"], circuit: cct-dx}
```

- 拠点を専用線で数珠つなぎにしたメトロリングも同じ書き方を続ける。内蔵SVGは円環に並べて描く(例: `examples/stress/ring.yaml`)

## 4. インターネット VPN のバックアップ(IPsec)

インターネットへの回線は `wan-circuit`、拠点間のトンネルは `tunnel` に分けて書く。トンネルの端は Tunnel IF(devices 側に書いておく)か機器にし、通る網を `via` に書く。

```yaml
clouds:
  - {id: internet, name: インターネット, kind: internet}
circuits:
  - {id: cct-inet-hq,  provider: NTT東日本, service: フレッツ光ネクスト + OCN, bandwidth: 1G}
  - {id: cct-inet-osk, provider: NTT西日本, service: フレッツ光ネクスト + OCN, bandwidth: 1G}
links:
  - {type: wan-circuit, endpoints: ["hq-rt02:Gi0/0/0", "internet"],  circuit: cct-inet-hq}
  - {type: wan-circuit, endpoints: ["osk-rt01:Gi0/0/1", "internet"], circuit: cct-inet-osk}
  - type: tunnel
    endpoints: ["hq-rt02:Tunnel0", "osk-rt01:Tunnel0"]
    via: internet
    encap: ipsec
    description: バックアップVPN
```

トンネルは紫の管で描き、`encap: ipsec` を書くと管に鍵の印が付く。GRE over IPsec (`encap: [gre, ipsec]`) は管が入れ子に、L2TP などの L2 トンネルは緑の管になる (出典: [tunnels](../examples/tunnels/))。回線と同じ図(WAN 概要図など)では別の線を足さず、トンネルが通る回線を管で包み、トンネル名と両端は凡例に出す。

出典: [sample-corp](../examples/sample-corp/)

![トンネルが回線を包む WAN 概要図](../examples/sample-corp/generated-svg/wan-overview.svg)

論理構成図(`layers: [logical, tunnel]`)では、拠点のルータから網を通る管として描く。

出典: [two-site-ipsec](../examples/two-site-ipsec/)

![インターネット VPN の論理構成図](../examples/two-site-ipsec/generated-svg/logical-all.svg)

## 5. インターネットの出口と主系・副系(静的経路)

静的経路は、図で伝えたいものだけを `static_routes` に書く。デフォルトルートの出口、フローティングスタティックの主系と副系、動的ルーティングへ再配布する境界などがこれにあたる。全部の経路を並べるのはルーティング表の役割なので書かない。

```yaml
devices:
  - id: hq-rt01
    interfaces:
      - {name: Gi0/0/0, ipv4: 203.0.113.2/29, description: ISP-A (主)}
      - {name: Gi0/0/4, ipv4: 198.51.100.2/29, description: ISP-B (副)}
    static_routes:
      - {prefix: 0.0.0.0/0, next_hop: 203.0.113.1}                   # 主系
      - {prefix: 0.0.0.0/0, next_hop: 198.51.100.1, distance: 250}   # 副系 (フローティング)
links:
  - {type: wan-circuit, endpoints: ["hq-rt01:Gi0/0/0", "isp-a"], circuit: c-isp-a}
  - {type: wan-circuit, endpoints: ["hq-rt01:Gi0/0/4", "isp-b"], circuit: c-isp-b}
```

論理構成図で、機器からネクストホップへ橙の矢印を引き、宛先を線の上に書く。`distance` を書いた副系は破線にして `(AD 250)` を添える。ネクストホップが YAML に無い ISP のルータのときは、出力 IF の回線の先の網へ向ける。

出典: [static-routes](../examples/static-routes/)

![静的経路の出口と主系・副系](../examples/static-routes/generated-svg/logical.svg)

## 6. NAT(インターネット出口と公開サーバ)

NAT の境界は IF の `nat: inside / outside` で示し、図で伝えたい変換だけを機器の `nat_rules` に書く。種別は 静的NAT / 動的NAT / 静的NAPT / 動的NAPT の 4 つ。

```yaml
devices:
  - id: hq-rt02
    interfaces:
      - {name: Gi0/0/0, ipv4: 203.0.113.10/29, nat: outside}
      - {name: Gi0/0/1, ipv4: 10.1.0.3/24, nat: inside}
    nat_rules:
      - {type: dynamic-napt, inside: 10.1.0.0/16}                                      # 社内から外へ
      - {type: static-napt, inside: 10.1.10.5, outside: 203.0.113.11, port: tcp/443}  # 公開 Web サーバ
```

論理構成図で、IF の行に `inside` / `outside` の印を付け、機器の横に NAT 変換の表(種別 / 向き / 内部 / 外部)を置く。

出典: [sample-corp](../examples/sample-corp/)(本社の hq-rt02)

![NAT と静的経路を含む論理構成図](../examples/sample-corp/generated-svg/logical-all.svg)

## 7. ルーティングの範囲(BGP の AS・OSPF のエリアなど)

ルーティングプロトコルの所属は `domains` に書き、図では範囲として塗る。範囲の名前(`BGP AS 65001`、`OSPF Area 0` など)でプロトコルが分かるので、線や機器にプロトコル名は付けない。

```yaml
domains:
  # 機器単位で決まるもの (BGP の AS など): members に機器・網の ID
  - {id: as-hq,      name: BGP AS 65001,       protocol: bgp, members: [hq-rt01]}
  - {id: as-carrier, name: 事業者 AS (IP-VPN), protocol: bgp, members: [ipvpn]}
  # IF 単位で決まるもの (OSPF のエリア、RIP など): members に "機器ID:IF名"
  - {id: rip-lab,    name: RIPv2,              protocol: rip, members: ["lab-rt01:lan1"]}
  # 隣接単位で書くもの: links[].domain から参照する
  - {id: ospf-hq,    name: OSPF Area 0,        protocol: ospf}
links:
  - {type: logical, endpoints: ["hq-rt01", "hq-core01"], domain: ospf-hq}
```

- 機器単位の範囲は機器を面で囲む
- IF 単位・隣接単位の範囲は、その IF の線に沿った帯で塗る。WAN 側と LAN 側のどこまでがエリアかが読み取れる
- 色は自動で割り当てる(YAML に色は書けない)
- 範囲は論理構成図(`logical` を含み `wan-circuit` を含まない図)にだけ出る

出典: [routing-domains](../examples/routing-domains/)

![拠点ごとに異なる IGP を BGP で束ねる論理構成図](../examples/routing-domains/generated-svg/logical-all.svg)

## 8. LAG・トランクと L2 構成図

LAG はメンバーの配線それぞれに同じ `lag` を書く。トランク・アクセスのポートは `vlan` で書く。

```yaml
links:
  - {type: lan-cable, endpoints: ["hq-core01:Te1/0/2", "hq-core02:Te1/0/2"], lag: Po1, speed: 10G, media: DAC}
  - {type: lan-cable, endpoints: ["hq-core01:Te1/0/6", "hq-core02:Te1/0/6"], lag: Po1, speed: 10G, media: DAC}
  - {type: lan-cable, endpoints: ["hq-core01:Te1/0/3", "hq-dist01:Te1/1/1"], vlan: {mode: trunk, vlans: "10,20", native: 999}}
  - {type: lan-cable, endpoints: ["hq-srv-sw01:Gi1/0/1", "hq-srv01:eno1"], vlan: {mode: access, vlans: "10"}}
views:
  - {id: hq-physical, title: 本社 物理構成図,     layers: [lan-cable, wan-circuit], include_sites: [hq]}
  - {id: hq-l2,       title: 本社 L2 構成図 (VLAN), layers: [lan-cable], include_sites: [hq], show_vlans: true}
```

物理構成図では、LAG はメンバー線を楕円で束ねて `Po1 ×2` と書き、速度・媒体は 1 回だけ添える。トランクには `Trunk` の印だけを付ける。

![本社 物理構成図](../examples/complex-lan/generated-svg/hq-physical.svg)

許可 VLAN・ネイティブ VLAN・アクセス VLAN は、`show_vlans: true` を付けた L2 構成図にだけ出る。L2 構成図では配線を VLAN ごとの色の線で描き、凡例に VLAN 番号とセグメント名を載せる。速度・媒体と LAG の束ねは物理図と同じに描き、L3 スイッチの SVI(`Vlan10` の IP)を箱に出す。

![本社 L2 構成図](../examples/complex-lan/generated-svg/hq-l2.svg)

- `lag` を書かずに同じ機器ペアの間に配線を複数書いても、1 本に束ねて `×2` と書く。`description` が違う配線は別の線になる

出典: [complex-lan](../examples/complex-lan/)

## 9. 無線 LAN

AP と端末の間は `type: wireless` で結ぶ。1 つの AP の無線 IF に複数の端末をつないでよい。`description` に SSID などを書くと線に添えられる。

```yaml
links:
  - {type: wireless, endpoints: ["ap01:Radio0", "pc02:wlan0"], description: SSID corp}
views:
  - {id: physical, title: 本社 物理構成図, layers: [lan-cable, wireless, wan-circuit]}
```

出典: [device-types](../examples/device-types/)

![機器種別と無線の物理構成図](../examples/device-types/generated-svg/physical.svg)

## 10. DMZ とセキュリティゾーン図

DMZ は FW の IF にセグメントをつなぐだけで書ける。`role: firewall` で FW のアイコンと赤系の色になる。

```yaml
devices:
  - id: hq-fw01
    site: hq
    role: firewall
    interfaces:
      - {name: eth1/1, description: rt01へ, zone: untrust}
      - {name: eth1/2, description: コアSW01へ, ipv4: 10.1.255.1/29, zone: trust}
      - {name: eth1/3, description: DMZセグメントGW, ipv4: 192.168.100.1/24, segment: hq-dmz, zone: dmz}
zones:
  - {id: untrust, name: Untrust, level: untrust}
  - {id: dmz,     name: DMZ,     level: dmz}
  - {id: trust,   name: Trust,   level: trust}
views:
  - {id: hq-zones, title: 本社 セキュリティゾーン図, layers: [logical], include_sites: [hq], show_zones: true}
```

ゾーンを図にしたいときは、FW の IF に `zone` を書き、`show_zones: true` を付けたゾーン用の論理図を別に作る。FW の IF から先につながる機器・セグメント・網をゾーンの色の点線で囲む。ゾーンは物理構成図にも普通の論理構成図にも出ない。

出典: [complex-lan](../examples/complex-lan/)

![本社 セキュリティゾーン図](../examples/complex-lan/generated-svg/hq-zones.svg)

## 11. セグメントにぶら下がるサーバ

サーバや端末は、IF の `segment` でセグメントを指せば、論理構成図でセグメントの下にぶら下がる。

```yaml
devices:
  - id: hq-srv01
    site: hq
    role: server
    interfaces:
      - {name: eno1, ipv4: 10.1.10.5/24, segment: hq-server}
```

- 2 つ以上のセグメントに属する機器やルータ・L3 スイッチは、セグメントの上に立つゲートウェイとして描く
- 論理構成図には配線を出さないので、サーバとスイッチの配線は物理構成図で見る

## 12. 中継拠点(拠点 ― 網A ― 拠点 ― 網B ― 拠点)

中継拠点には網ごとにルータを置き、間を構内の配線でつなぐ。

```yaml
devices:  # 中継拠点 ngy
  - {id: ngy-rt01, site: ngy, role: router}    # 網A 側
  - {id: ngy-rt02, site: ngy, role: router}    # 網B 側
  - {id: ngy-sw01, site: ngy, role: l2switch}
links:
  - {type: wan-circuit, endpoints: ["ngy-rt01:Gi0/0/0", "wan-a"], circuit: cct-a}
  - {type: wan-circuit, endpoints: ["ngy-rt02:Gi0/0/0", "wan-b"], circuit: cct-b}
  - {type: lan-cable, endpoints: ["ngy-rt01:Gi0/1/0", "ngy-sw01:Gi1/0/1"]}
  - {type: lan-cable, endpoints: ["ngy-rt02:Gi0/1/0", "ngy-sw01:Gi1/0/2"]}
```

網は指定しなければ上に横一列で並ぶ。「センタ ― 中継網 ― AP(拠点の回線を束ねる中継拠点)― アクセス網 ― 拠点」のような階層を見せる図には、ビューに `tiers` を付けて上の段から順に書く。

```yaml
views:
  - id: overview
    title: WAN 概要図
    layers: [wan-circuit]
    collapse_sites: true
    tiers: [[dc], [core], [ap1, ap2], [access], [br1, br2, br3, br4]]
```

出典: [three-tier](../examples/three-tier/)

![センタから拠点までを段に並べた WAN 概要図](../examples/three-tier/generated-svg/overview.svg)

## 13. 通信経路(正常時・障害時)

経路は通る機器と網を順に書き、ホップを決めたプロトコルと理由を添える。障害時の経路には、障害の箇所を `failure`、対になる正常時の経路を `fallback_of` で書く。

```yaml
paths:
  - id: hq-osk-normal
    title: 本社→大阪 (正常時)
    hops:
      - {node: hq-sw01}
      - {node: hq-rt01, protocol: HSRP, note: active側GW}
      - {node: ipvpn,   protocol: BGP, note: IP-VPN網経由}
      - {node: osk-rt01}
      - {node: osk-sw01}
  - id: hq-osk-backup
    title: 本社→大阪 (IP-VPN障害時)
    failure: [ipvpn]
    fallback_of: hq-osk-normal
    hops:
      - {node: hq-sw01}
      - {node: hq-rt02,  protocol: HSRP, note: standbyがactive昇格}
      - {node: internet, protocol: IPsec, note: インターネット網経由}
      - {node: osk-rt01, protocol: BGP,   note: IPsecトンネルへ経路切替}
      - {node: osk-sw01}
views:
  - {id: path-ipvpn-fail, title: 通信経路 本社→大阪 (IP-VPN障害時), type: path, path: hq-osk-backup}
```

経路図では、経路を赤の太線とホップ番号で強調し、障害の箇所に ✕ を付け、正常時の経路を薄く併記する。経路に関係しない機器は薄く描く。

出典: [sample-corp](../examples/sample-corp/)

![IP-VPN 障害時の通信経路図](../examples/sample-corp/generated-svg/path-ipvpn-fail.svg)

- 経路とは別に、いま止まっている機器・網・配線・回線を示したいときは、それぞれに `status: down` を書く。どれも同じ障害の✕印で示す

## 14. 障害ポイント一覧図

想定する障害点を 1 枚の構成図に番号付きで示し、番号ごとに想定事象と影響を一覧にする。対象は機器・網・回線・配線(配線は `links[].id` で指す)。番号は書いた順に振られる。

```yaml
links:
  - {id: cbl-hq-rt01-sw01, type: lan-cable, endpoints: ["hq-rt01:Gi0/0/1", "hq-sw01:Gi1/0/1"]}
failure_points:
  - {id: fp-hq-rt01,      target: hq-rt01,          event: 機器故障, impact: HSRP で hq-rt02 が Active へ}
  - {id: fp-cbl-hq-rt01,  target: cbl-hq-rt01-sw01, event: 配線断,   impact: HSRP で hq-rt02 が Active へ}
  - {id: fp-cct-ipvpn-hq, target: cct-ipvpn-hq,     event: 回線断,   impact: BGP 断。大阪とはインターネット VPN で継続}
  - {id: fp-ipvpn,        target: ipvpn,            event: 網障害,   impact: 大阪はインターネット VPN へ切替}
views:
  - {id: failure-points, title: 障害ポイント一覧図, layers: [lan-cable, wan-circuit], show_failure_points: true}
```

`show_failure_points: true` を付けた図で、各対象に障害の✕印と赤地の番号を付け、図の下に「障害ポイント一覧」(No. / 種別 / 対象 / 想定事象 / 影響)を置く。番号と回線の番号札が混ざらないよう、この図では線のラベルを出さない。`nwdsl tables` も同じ一覧を出す。

出典: [sample-corp](../examples/sample-corp/)

![障害ポイント一覧図](../examples/sample-corp/generated-svg/failure-points.svg)

## 15. ビューの組み合わせ

用途ごとにビューを用意しておくと、設計書の図がひととおり揃う。

```yaml
views:
  - {id: wan-overview, title: 全社WAN概要図,   layers: [wan-circuit, tunnel], collapse_sites: true}
  - {id: physical-all, title: 全社物理構成図,  layers: [lan-cable, wan-circuit], order: declared}
  - {id: logical-all,  title: 全社論理構成図,  layers: [logical, tunnel],        order: declared}
  - {id: hq-physical,  title: 本社 物理構成図, layers: [lan-cable, wireless, wan-circuit], include_sites: [hq]}
  - {id: hq-l2,        title: 本社 L2 構成図,  layers: [lan-cable], include_sites: [hq], show_vlans: true}
```

- 拠点が多いと全社の物理構成図は読みにくくなる。全社は `collapse_sites` の概要図にし、構内は拠点ごとの図に分ける
- `order: declared` を付けたビュー同士は、拠点の左右の並びが `sites` を書いた順で揃う。物理構成図と論理構成図を並べて見せるときに使う
- 図の範囲を断っておきたいとき(「他フロアは省略」など)は `note` に書くと、タイトルの下に「※ …」で出る
