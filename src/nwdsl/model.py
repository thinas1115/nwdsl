"""nwdsl スキーマ定義 (pydantic モデル)。

このモジュールが DSL の構文レベルの唯一の定義。JSON Schema は
`Document.model_json_schema()` から生成する。参照整合性などの
意味的検査は validate.py が担う。
"""

from __future__ import annotations

import ipaddress
import re
from typing import Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

LinkType = Literal["lan-cable", "wireless", "wan-circuit", "logical", "tunnel"]
DeviceRole = Literal[
    "router", "l3switch", "l2switch", "firewall", "loadbalancer",
    "wlc", "ap", "server", "client", "other",
]
CloudKind = Literal["wan", "internet", "other"]
CircuitStatus = Literal["planned", "active", "decommissioned"]
LinkStatus = Literal["up", "down"]
NodeStatus = Literal["up", "down"]
TunnelEncap = Literal["gre", "ipsec", "l2tp", "l2tpv3", "pptp", "l2f"]
# L2 トンネル (PPP / Ethernet のフレームを運ぶ)。それ以外 (GRE / IPsec) は IP パケットを運ぶ
L2_ENCAPS = ("l2tp", "l2tpv3", "pptp", "l2f")
ENCAP_NAMES = {"gre": "GRE", "ipsec": "IPsec", "l2tp": "L2TP", "l2tpv3": "L2TPv3",
               "pptp": "PPTP", "l2f": "L2F"}


def encap_name(encap) -> str:
    """カプセル化の表記。内側から順に書いた列を「GRE over IPsec」の形にする。"""
    return " over ".join(ENCAP_NAMES.get(e, e) for e in encap)

PHYSICAL_LINK_TYPES: tuple[str, ...] = ("lan-cable", "wan-circuit")


def _check_cidr(value: str, field: str) -> str:
    try:
        ipaddress.ip_interface(value)
    except ValueError as exc:
        raise ValueError(f"{field} はCIDR形式 (例: 10.0.0.1/24) で指定してください: {value}") from exc
    return value


class StrictModel(BaseModel):
    """未知フィールドをエラーにする共通基底。タイポの黙殺を防ぐ。"""

    model_config = ConfigDict(extra="forbid")


class NetworkMeta(StrictModel):
    name: str = Field(description="ネットワーク(案件)名")
    description: Optional[str] = Field(default=None, description="説明")


class Site(StrictModel):
    id: str = Field(description="拠点ID (ファイル内で一意)")
    name: str = Field(description="拠点名")
    location: Optional[str] = Field(default=None, description="所在地")
    description: Optional[str] = Field(default=None, description="補足")


FhrpProtocol = Literal["hsrp", "vrrp", "glbp", "other"]
FHRP_LABELS = {"hsrp": "HSRP", "vrrp": "VRRP", "glbp": "GLBP"}


class Fhrp(StrictModel):
    """ゲートウェイ冗長 (HSRP / VRRP 等)。冗長ペアの各機器の同じセグメントの IF に書く。"""

    protocol: FhrpProtocol = Field(description="プロトコル (hsrp / vrrp / glbp / other)")
    vip: str = Field(description="仮想IPアドレス (端末のデフォルトゲートウェイ。例: 10.1.10.1)")
    role: Literal["active", "standby"] = Field(
        description="この機器の役割。active (VRRP の master) / standby (VRRP の backup)。"
                    "図では IF の端に実IP と並べて書く")
    group: Optional[int] = Field(default=None, ge=0, description="グループ番号 (図の仮想ゲートウェイに HSRP 10 のように書く)")
    priority: Optional[int] = Field(default=None, ge=0, le=255, description="プライオリティ (図の IF の端に Pri 110 のように書く)")

    @field_validator("vip")
    @classmethod
    def _vip(cls, v: str) -> str:
        try:
            ipaddress.ip_address(v)
        except ValueError as exc:
            raise ValueError(f"fhrp.vip は IPv4 アドレス (例: 10.1.10.1) で指定してください: {v}") from exc
        return v


class NatRule(StrictModel):
    """NAT の変換。構成図で伝えたい変換 (インターネット出口の動的 NAPT、公開サーバの静的 NAT・
    静的 NAPT 等) だけ書く。全ルールを並べるのはパラメータシートの役割。

    種別は「静的/動的」×「NAT (アドレスだけ変換)/NAPT (アドレスとポートを変換)」の4つ。
    """

    type: Literal["static-nat", "dynamic-nat", "static-napt", "dynamic-napt"] = Field(
        description="static-nat=1対1で固定 (双方向) / dynamic-nat=外部アドレスのプールから都度割当 (内→外) / "
                    "static-napt=外部アドレスの特定ポートを内部のサーバへ固定で変換 (外→内、公開サーバ) / "
                    "dynamic-napt=多数の端末が1つの外部アドレスをポートで分けて共有 (内→外)")
    inside: str = Field(description="内部 (変換前) のアドレス。dynamic-nat / dynamic-napt はネットワーク "
                                    "(例: 10.1.0.0/16)、static-nat / static-napt はアドレス (例: 10.1.10.5)")
    outside: Optional[str] = Field(
        default=None,
        description="外部 (変換後) のアドレス。dynamic-nat はプール (例: 203.0.113.20-203.0.113.29)。"
                    "dynamic-napt / static-napt で省略すると outside の IF のアドレス")
    port: Optional[str] = Field(default=None, description="static-napt の外部のポート (例: tcp/443)")
    inside_port: Optional[int] = Field(
        default=None, ge=1, le=65535,
        description="static-napt の内部のポート番号。省略時は port と同じ (例: tcp/8080 を 80 へなら 80)")
    description: Optional[str] = Field(default=None, description="補足 (表にのみ表示)")

    @field_validator("inside")
    @classmethod
    def _inside(cls, v: str) -> str:
        try:
            ipaddress.ip_network(v, strict=False)
        except ValueError as exc:
            raise ValueError(f"nat_rules.inside はアドレスかネットワーク (例: 10.1.0.0/16) で指定してください: {v}") from exc
        return v

    @field_validator("port")
    @classmethod
    def _port(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        m = re.fullmatch(r"(tcp|udp)/(\d{1,5})", v.strip().lower())
        if not m or not 1 <= int(m.group(2)) <= 65535:
            raise ValueError(f"nat_rules.port は プロトコル/番号 (例: tcp/443) で指定してください: {v}")
        return f"{m.group(1)}/{int(m.group(2))}"

    @model_validator(mode="after")
    def _by_type(self) -> "NatRule":
        out = self.outside
        if self.type == "dynamic-nat":
            if not out:
                raise ValueError("dynamic-nat は outside に外部アドレスのプール (例: 203.0.113.20-203.0.113.29) が必要です")
            parts = out.split("-")
            try:
                if len(parts) == 2 and "." not in parts[1]:  # 203.0.113.20-29 の略記
                    parts[1] = parts[0].rsplit(".", 1)[0] + "." + parts[1]
                for a in parts:
                    ipaddress.ip_address(a.strip())
                if len(parts) > 2:
                    raise ValueError
            except ValueError as exc:
                raise ValueError(f"nat_rules.outside (dynamic-nat) はアドレスかプール "
                                 f"(例: 203.0.113.20-203.0.113.29) で指定してください: {out}") from exc
        elif out is not None:
            try:
                ipaddress.ip_address(out)
            except ValueError as exc:
                raise ValueError(f"nat_rules.outside は IPv4 アドレス (例: 203.0.113.10) で指定してください: {out}") from exc
        if self.type == "static-nat" and not out:
            raise ValueError("static-nat は outside (1対1で割り当てる外部アドレス) が必要です")
        if self.type == "static-napt" and not self.port:
            raise ValueError("static-napt は port (外部のポート。例: tcp/443) が必要です")
        if self.type != "static-napt" and (self.port or self.inside_port):
            raise ValueError("port / inside_port は static-napt だけで指定します")
        return self


class Interface(StrictModel):
    name: str = Field(description="インターフェース名 (機器内で一意。例: Gi0/0/1, eth0, Tunnel0)")
    description: Optional[str] = Field(default=None, description="用途説明")
    ipv4: Optional[str] = Field(default=None, description="IPv4アドレス (CIDR形式)")
    segment: Optional[str] = Field(default=None, description="所属セグメントID (segments を参照)")
    nat: Optional[Literal["inside", "outside"]] = Field(
        default=None,
        description="NAT の内側/外側。論理図で IF の IP 一覧に (inside)/(outside) と添え、"
                    "outside の IF を NAT の境界として示す")
    zone: Optional[str] = Field(
        default=None,
        description="セキュリティゾーンID (zones を参照。FW の IF に書く)。図では、この IF の先にある"
                    "同じ拠点の機器・セグメント・網をゾーンの範囲として囲む")
    fhrp: Optional[Fhrp] = Field(
        default=None,
        description="ゲートウェイ冗長 (HSRP / VRRP)。論理図で同じ仮想IPの GW の線を仮想ゲートウェイ (VIP) に束ね、"
                    "各 IF に実IP と Active / Standby を添える")

    @field_validator("ipv4")
    @classmethod
    def _ipv4_cidr(cls, v: Optional[str]) -> Optional[str]:
        return _check_cidr(v, "interface.ipv4") if v is not None else None


class StaticRoute(StrictModel):
    """構成図で伝えたい静的経路 (デフォルトルートの出口・フローティングスタティックの主系/副系など)。

    全経路を書く前提ではない。全経路はルーティング表・パラメータシートの役割。
    """

    prefix: str = Field(description="宛先ネットワーク (CIDR形式。デフォルトルートは 0.0.0.0/0)")
    next_hop: str = Field(
        description="ネクストホップの IPv4 アドレス。図では、このアドレスを持つ機器、または"
                    "このアドレスを含むサブネットの IF から先の機器・網へ矢印を引く")
    distance: Optional[int] = Field(
        default=None, ge=1, le=255,
        description="アドミニストレーティブディスタンス。指定するとフローティングスタティック"
                    "(副系) とみなし、図では破線の矢印にして「(AD 250)」のように添える")
    description: Optional[str] = Field(default=None, description="補足 (表にのみ表示)")

    @field_validator("prefix")
    @classmethod
    def _prefix(cls, v: str) -> str:
        try:
            ipaddress.ip_network(v, strict=True)
        except ValueError as exc:
            raise ValueError(f"static_routes.prefix はネットワークアドレス (例: 10.2.0.0/16, 0.0.0.0/0) で指定してください: {v}") from exc
        return v

    @field_validator("next_hop")
    @classmethod
    def _next_hop(cls, v: str) -> str:
        try:
            ipaddress.ip_address(v)
        except ValueError as exc:
            raise ValueError(f"static_routes.next_hop は IPv4 アドレス (例: 203.0.113.9) で指定してください: {v}") from exc
        return v


class Device(StrictModel):
    id: str = Field(description="機器ID (clouds と合わせて一意)")
    site: str = Field(description="設置拠点ID (sites を参照)")
    role: DeviceRole = Field(default="other", description="機器の役割 (図の配色・表の分類に使用)")
    platform: Optional[str] = Field(default=None, description="機種・型番")
    mgmt_ipv4: Optional[str] = Field(default=None, description="管理IPアドレス (CIDR形式)")
    redundancy_group: Optional[str] = Field(
        default=None, description="冗長グループ名 (HSRP/VRRPペア・スタック等で同名を指定)")
    status: NodeStatus = Field(
        default="up",
        description="機器の運用状態。down は故障・停止中などを表し、図では箱を赤枠にして障害の✕印を付ける")
    description: Optional[str] = Field(default=None, description="補足")
    interfaces: list[Interface] = Field(default_factory=list, description="インターフェース定義")
    nat_rules: list[NatRule] = Field(
        default_factory=list,
        description="図で伝えたい NAT 変換。論理図で機器の横に NAT 変換表を置く")
    static_routes: list[StaticRoute] = Field(
        default_factory=list,
        description="図で伝えたい静的経路 (全経路を書く必要はない)。論理図でネクストホップへ向かう"
                    "橙色の矢印 (宛先プレフィックス付き) として描かれる")

    @field_validator("mgmt_ipv4")
    @classmethod
    def _mgmt_cidr(cls, v: Optional[str]) -> Optional[str]:
        return _check_cidr(v, "device.mgmt_ipv4") if v is not None else None


class Cloud(StrictModel):
    """事業者網・外部網 (IP-VPN網、インターネット等)。link の端点に指定できる。"""

    id: str = Field(description="網ID (devices と合わせて一意)")
    name: str = Field(description="網の表示名")
    kind: CloudKind = Field(default="wan", description="網の種別")
    status: NodeStatus = Field(
        default="up",
        description="網の運用状態。down は網障害を表し、図では雲を赤枠にして障害の✕印を付ける")
    description: Optional[str] = Field(default=None, description="補足")


class Circuit(StrictModel):
    """キャリア回線契約。結線 (link) とは分離して契約情報を保持する。"""

    id: str = Field(description="回線ID (ファイル内で一意)")
    provider: str = Field(description="回線事業者")
    service: str = Field(description="サービス名 (例: IP-VPN, フレッツ光ネクスト)")
    circuit_id: Optional[str] = Field(default=None, description="事業者発行の回線番号")
    bandwidth: Optional[str] = Field(default=None, description="契約帯域 (例: 100M, 1G)")
    status: CircuitStatus = Field(default="active", description="回線の状態")
    description: Optional[str] = Field(default=None, description="補足")


RoutingProtocol = Literal["ospf", "ospfv3", "bgp", "eigrp", "isis", "rip", "ripng", "other"]

PROTOCOL_LABELS = {"ospf": "OSPF", "ospfv3": "OSPFv3", "bgp": "BGP", "eigrp": "EIGRP",
                   "isis": "IS-IS", "rip": "RIP", "ripng": "RIPng"}


ZoneLevel = Literal["untrust", "dmz", "trust", "other"]


class Zone(StrictModel):
    """FW のセキュリティゾーン (Untrust / DMZ / Trust 等)。所属は FW の IF の zone で決まる。"""

    id: str = Field(description="ゾーンID (ファイル内で一意)")
    name: str = Field(description="表示名 (例: Untrust, DMZ, Trust)")
    level: ZoneLevel = Field(
        default="other",
        description="信頼度の区分。図の色を決める (untrust 赤 / dmz 橙 / trust 緑 / other 青)")
    description: Optional[str] = Field(default=None, description="補足")


class Domain(StrictModel):
    """ルーティングドメイン (OSPFエリア / BGP AS / EIGRP AS / IS-IS エリア / RIP / VRF等)。

    図では所属エッジの色分け+凡例で表現される (エリア名を線1本ずつにラベル
    しない、実務の描き方に合わせるため)。内蔵SVGエンジンでは所属機器を囲む
    半透明の面塗りとしても描かれる。色はレンダラが自動割当し、DSLでは指定しない。
    """

    id: str = Field(description="ドメインID (ファイル内で一意)")
    name: str = Field(description="表示名 (例: OSPF Area 0, BGP AS 65001, EIGRP AS 100)。凡例・面塗りラベルに使用")
    protocol: Optional[RoutingProtocol] = Field(
        default=None,
        description="ドメインのルーティングプロトコル。図には出さない (範囲の囲み・色と"
                    "表示名で示す) が、構成を機械可読にするため書いておく")
    members: list[str] = Field(
        default_factory=list,
        description="所属する機器・網のID、または \"機器ID:IF名\"。BGP の AS のように機器ごとに"
                    "所属が決まるドメインは機器IDで書き、内蔵SVGでは機器を面塗りで囲む。"
                    "OSPF エリアのように IF ごとに決まるドメインは \"機器ID:IF名\" で書き、"
                    "その IF の線に沿って塗る。D2/Mermaid では機器名の下に〔表示名〕を添える")
    description: Optional[str] = Field(default=None, description="補足")


class LinkVlan(StrictModel):
    """配線 (lan-cable) のスイッチポートの VLAN 設定。物理図には Trunk の印、L2 構成図に VLAN を出す。"""

    mode: Literal["access", "trunk"] = Field(description="access (1つの VLAN) / trunk (複数の VLAN を通す)")
    vlans: str = Field(
        description="access は VLAN ID (例: \"10\")。trunk は許可 VLAN の並び "
                    "(例: \"10,20,100-110\"、全許可は \"all\")")
    native: Optional[int] = Field(default=None, ge=1, le=4094,
                                  description="ネイティブ VLAN (trunk のみ。例: 99)")

    @field_validator("vlans")
    @classmethod
    def _vlans(cls, v: str) -> str:
        v = v.replace(" ", "")
        if v == "all":
            return v
        for part in v.split(","):
            lo, _, hi = part.partition("-")
            nums = [lo, hi] if hi else [lo]
            if not all(n.isdigit() and 1 <= int(n) <= 4094 for n in nums):
                raise ValueError(f"vlans は 10,20,100-110 や all の形で書いてください: {v}")
        return v

    @model_validator(mode="after")
    def _mode(self) -> "LinkVlan":
        if self.mode == "access" and (not self.vlans.isdigit() or self.native is not None):
            raise ValueError("access の vlans は VLAN ID 1つで、native は指定できません")
        return self


def vlan_label(v: LinkVlan) -> str:
    """線ラベルの表記。例: "Trunk VLAN 10,20 / native 99"、"Access VLAN 10"。"""
    if v.mode == "access":
        return f"Access VLAN {v.vlans}"
    text = f"Trunk VLAN {v.vlans}"
    return text + (f" / native {v.native}" if v.native is not None else "")


class Link(StrictModel):
    """機器間・機器-網間の接続。type が線の意味を決める。

    endpoints の記法:
      - "device-id:interface-name" … 機器のIF (lan-cable / wan-circuit では必須)
      - "device-id"                … 機器そのもの (logical / tunnel で許可)
      - "cloud-id"                 … 網 (wan-circuit でのみ許可)
    """

    id: Optional[str] = Field(default=None, description="接続ID (省略可。指定時は一意)")
    type: LinkType = Field(description="接続の種別 (線の意味)")
    endpoints: list[str] = Field(min_length=2, max_length=2, description="両端点")
    circuit: Optional[str] = Field(
        default=None, description="経由する回線契約ID (wan-circuit では必須、他typeでは指定不可)")
    domain: Optional[str] = Field(
        default=None,
        description="所属ルーティングドメインID (domains を参照)。指定すると図では"
                    "色分け+凡例で表現され、エッジ個別のラベルは不要になる")
    via: Optional[str] = Field(
        default=None,
        description="経由する網のID (clouds を参照。logical/tunnel のみ)。"
                    "論理図で『網の雲を通るピアリング』として描かれる")
    status: LinkStatus = Field(
        default="up",
        description="接続の運用状態。down は障害・抜線中などを表し、図では赤破線にして障害の✕印を付ける")
    lag: Optional[str] = Field(
        default=None,
        description="所属する LAG (Port-channel) 名 (lan-cable のみ。例: Po1)。同じ値を持つ同一機器ペア間の配線を"
                    "1つの LAG として、メンバー線を本数分描き楕円で束ねて表示する")
    speed: Optional[str] = Field(
        default=None, description="リンク速度 (lan-cable のみ。例: 1G, 10G)。物理図の線ラベルに表示")
    media: Optional[str] = Field(
        default=None,
        description="ケーブル・媒体種別 (lan-cable のみ。例: UTP Cat6, SMF LR, DAC)。物理図の線ラベルに表示")
    vlan: Optional[LinkVlan] = Field(
        default=None,
        description="スイッチポートの VLAN (lan-cable のみ)。access / trunk と通す VLAN、ネイティブ VLAN。"
                    "物理図には「Trunk」とだけ出し、VLAN は show_vlans: true の L2 構成図に出す")
    encap: Optional[list[TunnelEncap]] = Field(
        default=None,
        description="トンネルのカプセル化 (tunnel のみ)。gre / ipsec / l2tp / l2tpv3 / pptp / l2f。"
                    "重ねるときは内側から順に書く (例: [gre, ipsec] = GRE over IPsec、"
                    "[l2tp, ipsec] = L2TP over IPsec)。1つなら文字列でもよい")
    description: Optional[str] = Field(default=None, description="補足 (tunnel では図の線ラベル、logical ではネイバー関係の線のラベルになる)")

    @field_validator("encap", mode="before")
    @classmethod
    def _encap_list(cls, v):
        if isinstance(v, str):
            return [v]
        return v

    @model_validator(mode="after")
    def _encap_tunnel_only(self) -> "Link":
        if self.encap is not None:
            if self.type != "tunnel":
                raise ValueError("encap は type: tunnel でのみ指定できます")
            if not self.encap:
                raise ValueError("encap は1つ以上書いてください")
            if len(set(self.encap)) != len(self.encap):
                raise ValueError("encap に同じプロトコルを2回書いています")
        return self


class Segment(StrictModel):
    """L3セグメント (VLAN / サブネット)。論理構成図とIP設計表の情報源。"""

    id: str = Field(description="セグメントID (ファイル内で一意)")
    site: str = Field(description="所属拠点ID (sites を参照)")
    name: Optional[str] = Field(default=None, description="セグメント名")
    vlan: Optional[int] = Field(default=None, ge=1, le=4094, description="VLAN ID")
    ipv4: Optional[str] = Field(default=None, description="ネットワークアドレス (CIDR形式)")
    description: Optional[str] = Field(default=None, description="補足")

    @field_validator("ipv4")
    @classmethod
    def _ipv4_prefix(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        try:
            ipaddress.ip_network(v, strict=True)
        except ValueError as exc:
            raise ValueError(f"segment.ipv4 はネットワークアドレス (例: 10.1.10.0/24) で指定してください: {v}") from exc
        return v


class PathHop(StrictModel):
    """通信経路の1ホップ。node は devices / clouds の ID。"""

    node: str = Field(description="ホップのノードID (device または cloud)")
    protocol: Optional[str] = Field(
        default=None, description="このホップへの到達を決めるプロトコル (例: HSRP, BGP, OSPF)")
    note: Optional[str] = Field(
        default=None, description="経路選択の理由・補足 (図のラベルに表示)")


class Path(StrictModel):
    """通信経路 (正常時/障害時のトラフィックの通り道)。

    経路は作成者が明示する (ルーティング計算による自動導出はしない)。
    隣接ホップ間に実在の link があることをバリデータが検査する。
    """

    id: str = Field(description="経路ID (ファイル内で一意)")
    title: Optional[str] = Field(default=None, description="経路の表示名")
    failure: list[str] = Field(
        default_factory=list,
        description="この経路が前提とする障害コンポーネント (device/cloud/circuit のID)。図で赤✕表示")
    fallback_of: Optional[str] = Field(
        default=None, description="正常時経路のID。指定すると当該経路が灰破線で併記される")
    hops: list[PathHop] = Field(min_length=2, description="始点から終点までの順序付きホップ列")
    description: Optional[str] = Field(default=None, description="補足")


class FailurePoint(StrictModel):
    """想定する障害ポイント (障害ポイント一覧図と表の情報源)。

    機器・網・回線・配線のどれかを target に書く。図では対象に障害の✕印と番号を付け、
    図の下の「障害ポイント一覧」で番号と想定事象・影響を対応させる。番号は書いた順。
    """

    id: str = Field(description="障害ポイントID (ファイル内で一意)")
    target: str = Field(
        description="障害の対象。機器ID (devices)、網ID (clouds)、回線ID (circuits)、"
                    "接続ID (links[].id。配線・回線の線1本) のどれか")
    event: str = Field(description="想定事象 (例: 筐体故障、回線断、網障害)")
    impact: Optional[str] = Field(
        default=None, description="影響と切替動作 (例: HSRP で hq-rt02 へ切替、通信断 数秒)")
    description: Optional[str] = Field(default=None, description="補足 (表にのみ表示)")


class View(StrictModel):
    """図の描き分け定義。フィルタと抽象度のみを宣言し、座標・色は持たない。"""

    id: str = Field(description="ビューID (ファイル内で一意)")
    title: str = Field(description="図のタイトル")
    type: Literal["topology", "path"] = Field(
        default="topology", description="topology=構成図 / path=経路ハイライト図")
    path: Optional[str] = Field(
        default=None, description="type: path のとき対象の経路ID (paths を参照)")
    layers: list[LinkType] = Field(
        default_factory=lambda: ["lan-cable", "wireless", "wan-circuit", "logical", "tunnel"],
        description="図に含める接続種別")
    include_sites: Optional[list[str]] = Field(
        default=None, description="この拠点のみ描画 (省略時は全拠点)")
    exclude_sites: Optional[list[str]] = Field(default=None, description="除外する拠点")
    collapse_sites: bool = Field(
        default=False, description="true のとき拠点を1ノードに畳む (全社概要図向け)")
    show_l3: Optional[Union[bool, Literal["view", "used", "all"]]] = Field(
        default=None,
        description="L3情報 (IFのIPv4一覧とセグメントノード) の表示。"
                    "view=このビューに現れる接続のIFのみ (true と同義) / "
                    "used=いずれかのlinkで使用中のIF / all=IPv4を持つ全IF / false=非表示。"
                    "省略時は layers に logical を含むビューで view モードが自動有効")
    show_vlans: bool = Field(
        default=False,
        description="true のとき配線の VLAN (trunk の許可 VLAN・ネイティブ VLAN、access の VLAN) を"
                    "IF 名に添える (L2 構成図向け)。false (既定) の物理図では trunk の配線に「Trunk」とだけ書く")
    show_zones: bool = Field(
        default=False,
        description="true のとき FW のセキュリティゾーン (zones) を点線の囲みで描く (論理図のみ)。"
                    "ゾーンは見せたい図でだけ使う任意の表現なので、既定では描かない")
    show_failure_points: bool = Field(
        default=False,
        description="true のとき障害ポイント一覧図にする。failure_points の対象に障害の✕印と番号を付け、"
                    "図の下に「障害ポイント一覧」(番号 / 種別 / 対象 / 想定事象 / 影響) を描く (内蔵SVGのみ)")
    legend: Literal["right", "bottom"] = Field(
        default="right",
        description="凡例の置き場所 (内蔵SVGのみ)。right=図の右 (既定) / "
                    "bottom=図の下に横並び (横幅の限られた所に載せる図向け。凡例のぶん図が横に広がらない)")
    note: Optional[str] = Field(
        default=None,
        description="図のタイトル下に表示する注記 (例: 他フロア・サーバ室は省略)。描画範囲の断り書き向け")
    description: Optional[str] = Field(default=None, description="補足")
    order: Literal["auto", "declared"] = Field(
        default="auto",
        description="拠点の左右順序。auto=クロス最小化で見た目を最適化 (既定) / "
                    "declared=sites の宣言順で固定しビュー間の順序を一致させる。"
                    "内蔵SVGエンジンのみ有効、D2(ELK)では保証されない")
    tiers: Optional[list[list[str]]] = Field(
        default=None,
        description="拠点と網を段に並べる図にする (内蔵SVGのみ)。上の段から順に、その段に置く sites / clouds の"
                    " ID を左から書く (例: [[dc], [core], [ap1, ap2], [access], [br1, br2]])。"
                    "省略時は、網を上に横一列、拠点をその下に横一列で並べる。指定した図では order は使わない")


class Document(StrictModel):
    """DSL ファイル全体。"""

    nwdsl: str = Field(description="スキーマバージョン (現在は '0.1')")
    network: NetworkMeta
    sites: list[Site] = Field(default_factory=list)
    devices: list[Device] = Field(default_factory=list)
    clouds: list[Cloud] = Field(default_factory=list)
    circuits: list[Circuit] = Field(default_factory=list)
    links: list[Link] = Field(default_factory=list)
    segments: list[Segment] = Field(default_factory=list)
    domains: list[Domain] = Field(default_factory=list)
    zones: list[Zone] = Field(default_factory=list)
    paths: list[Path] = Field(default_factory=list)
    failure_points: list[FailurePoint] = Field(default_factory=list)
    views: list[View] = Field(default_factory=list)

    @field_validator("nwdsl")
    @classmethod
    def _version(cls, v: str) -> str:
        if v != "0.1":
            raise ValueError(f"未対応のスキーマバージョンです: {v} (対応: 0.1)")
        return v


def parse_endpoint(endpoint: str) -> tuple[str, Optional[str]]:
    """端点文字列を (ノードID, インターフェース名 or None) に分解する。"""
    if ":" in endpoint:
        node, ifname = endpoint.split(":", 1)
        return node, ifname
    return endpoint, None
