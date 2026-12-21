# tunnels 構成表

本社を中心に、種類の違うトンネルで拠点・データセンター・在宅端末をつなぐ構成

## 拠点一覧

| 拠点ID | 拠点名 | 所在地 | 機器数 | 備考 |
|---|---|---|---|---|
| hq | 本社 | - | 2 | - |
| osk | 大阪支店 | - | 1 | - |
| fk | 福岡営業所 | - | 1 | - |
| dc | データセンター | - | 1 | - |
| home | 在宅勤務 | - | 1 | - |
| trip | 出張先 | - | 1 | - |

## 機器一覧

| 機器ID | 拠点 | 役割 | 機種 | 冗長グループ | 管理IP | 備考 |
|---|---|---|---|---|---|---|
| hq-rt01 | 本社 | ルーター | Cisco C8300 | - | - | - |
| hq-rt02 | 本社 | ルーター | Cisco ASR1001-X | - | - | - |
| osk-rt01 | 大阪支店 | ルーター | Cisco C8200 | - | - | - |
| fk-rt01 | 福岡営業所 | ルーター | Yamaha RTX830 | - | - | - |
| dc-rt01 | データセンター | ルーター | Cisco ASR1001-X | - | - | - |
| home-pc01 | 在宅勤務 | クライアント端末 | Windows 11 | - | - | - |
| trip-pc01 | 出張先 | クライアント端末 | Windows 10 (旧端末) | - | - | - |

## インターフェース一覧

| 機器 | インターフェース | IPv4 | セグメント | 接続先 | 説明 |
|---|---|---|---|---|---|
| hq-rt01 | Gi0/0/0 | - | - | インターネット | インターネット |
| hq-rt01 | Gi0/0/1 | - | - | IP-VPN網 | IP-VPN |
| hq-rt01 | Gi0/0/2 | 10.0.0.1/24 | hq-lan | - | - |
| hq-rt01 | Tunnel1 | 172.31.1.1/30 | - | - | 大阪向け GRE over IPsec |
| hq-rt01 | Tunnel2 | 172.31.2.1/30 | - | - | 福岡向け IPsec (VTI) |
| hq-rt01 | Tunnel3 | 172.31.3.1/30 | - | - | DC 向け GRE |
| hq-rt01 | Virtual-Template1 | - | - | - | リモートアクセス (L2TP over IPsec / PPTP) |
| hq-rt02 | Te0/0/0 | - | - | 広域Ethernet網 | 広域Ethernet |
| hq-rt02 | Gi0/0/1 | - | - | - | 本社 L2 延伸 (xconnect) |
| osk-rt01 | Gi0/0/0 | - | - | インターネット | インターネット |
| osk-rt01 | Gi0/0/1 | 10.1.0.1/24 | osk-lan | - | - |
| osk-rt01 | Tunnel1 | 172.31.1.2/30 | - | - | 本社向け GRE over IPsec |
| fk-rt01 | lan2 | - | - | インターネット | インターネット |
| fk-rt01 | lan1 | 10.2.0.1/24 | fk-lan | - | - |
| fk-rt01 | tunnel1 | 172.31.2.2/30 | - | - | 本社向け IPsec |
| dc-rt01 | Gi0/0/0 | - | - | IP-VPN網 | IP-VPN |
| dc-rt01 | Te0/0/1 | - | - | 広域Ethernet網 | 広域Ethernet |
| dc-rt01 | Gi0/0/2 | 10.9.0.1/24 | dc-lan | - | - |
| dc-rt01 | Tunnel3 | 172.31.3.2/30 | - | - | 本社向け GRE |
| home-pc01 | VPN | - | - | - | L2TP/IPsec 接続 |
| trip-pc01 | VPN | - | - | - | PPTP 接続 |

## 回線一覧

| 回線ID | 事業者 | サービス | 回線番号 | 帯域 | 状態 | 収容先 | 備考 |
|---|---|---|---|---|---|---|---|
| c-inet-hq | ISP-A | 光インターネット | - | 1G | 利用中 | 本社 hq-rt01 Gi0/0/0 | - |
| c-inet-osk | ISP-A | 光インターネット | - | 1G | 利用中 | 大阪支店 osk-rt01 Gi0/0/0 | - |
| c-inet-fk | ISP-B | フレッツ光 | - | 1G | 利用中 | 福岡営業所 fk-rt01 lan2 | - |
| c-vpn-hq | キャリアA | IP-VPN | - | 100M | 利用中 | 本社 hq-rt01 Gi0/0/1 | - |
| c-vpn-dc | キャリアA | IP-VPN | - | 1G | 利用中 | データセンター dc-rt01 Gi0/0/0 | - |
| c-we-hq | キャリアB | 広域Ethernet | - | 10G | 利用中 | 本社 hq-rt02 Te0/0/0 | - |
| c-we-dc | キャリアB | 広域Ethernet | - | 10G | 利用中 | データセンター dc-rt01 Te0/0/1 | - |

## 接続一覧

| 種別 | 端点1 | 端点2 | 回線 | カプセル化 | ドメイン | 備考 |
|---|---|---|---|---|---|---|
| WAN回線 | hq-rt01:Gi0/0/0 | internet | c-inet-hq | - | - | - |
| WAN回線 | osk-rt01:Gi0/0/0 | internet | c-inet-osk | - | - | - |
| WAN回線 | fk-rt01:lan2 | internet | c-inet-fk | - | - | - |
| WAN回線 | hq-rt01:Gi0/0/1 | ipvpn | c-vpn-hq | - | - | - |
| WAN回線 | dc-rt01:Gi0/0/0 | ipvpn | c-vpn-dc | - | - | - |
| WAN回線 | hq-rt02:Te0/0/0 | wide-ether | c-we-hq | - | - | - |
| WAN回線 | dc-rt01:Te0/0/1 | wide-ether | c-we-dc | - | - | - |
| トンネル | hq-rt01:Tunnel1 | osk-rt01:Tunnel1 | - | GRE over IPsec | - | 大阪 VPN (OSPF を通す) |
| トンネル | hq-rt01:Tunnel2 | fk-rt01:tunnel1 | - | IPsec | - | 福岡 VPN |
| トンネル | hq-rt01:Tunnel3 | dc-rt01:Tunnel3 | - | GRE | - | DC マルチキャスト用 |
| トンネル | hq-rt02:Gi0/0/1 | dc-rt01:Te0/0/1 | - | L2TPv3 | - | サーバ VLAN の L2 延伸 |
| トンネル | home-pc01:VPN | hq-rt01:Virtual-Template1 | - | L2TP over IPsec | - | 在宅リモートアクセス |
| トンネル | trip-pc01:VPN | hq-rt01:Virtual-Template1 | - | PPTP | - | 旧リモートアクセス (廃止予定) |

## セグメント一覧

| セグメントID | 拠点 | VLAN | ネットワーク | 名称 | ゲートウェイ | 備考 |
|---|---|---|---|---|---|---|
| hq-lan | 本社 | 10 | 10.0.0.0/24 | 本社LAN | hq-rt01 Gi0/0/2 (10.0.0.1/24) | - |
| osk-lan | 大阪支店 | 10 | 10.1.0.0/24 | 大阪LAN | osk-rt01 Gi0/0/1 (10.1.0.1/24) | - |
| fk-lan | 福岡営業所 | 1 | 10.2.0.0/24 | 福岡LAN | fk-rt01 lan1 (10.2.0.1/24) | - |
| dc-lan | データセンター | 100 | 10.9.0.0/24 | DCサーバ | dc-rt01 Gi0/0/2 (10.9.0.1/24) | - |
