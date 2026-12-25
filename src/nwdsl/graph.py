"""ビュー解決: Document + View から描画用中間グラフ (RenderGraph) を作る。

出力フォーマット (D2 / Mermaid) に依存しない層。ここで
- layers による接続種別フィルタ
- include_sites / exclude_sites による範囲フィルタ
- collapse_sites による拠点の畳み込み
を解決し、シリアライザは RenderGraph を書き出すだけにする。
"""

from __future__ import annotations

import ipaddress
from collections import defaultdict, deque
from dataclasses import dataclass, field, replace
from typing import Optional

from .model import FHRP_LABELS, Circuit, Document, Fhrp, View, parse_endpoint, vlan_label


@dataclass
class RenderNode:
    id: str                      # グラフ内で一意
    label: str                   # 表示名 (改行 \n 可)
    kind: str                    # "device" | "cloud" | "site" | "external-device"
    role: Optional[str] = None   # device の role / cloud の kind
    site: Optional[str] = None   # 所属拠点 (コンテナ描画用。None はグループ外)
    emphasis: Optional[str] = None  # 経路ビュー用: None(通常) | "dim" | "failed"
    group: Optional[str] = None     # 冗長グループ (devices[].redundancy_group)。内蔵SVGで同一段に並べる
    zone: Optional[str] = None       # 所属するセキュリティゾーン (内蔵SVGの並び順にだけ使う)
    svg_only_lines: int = 0          # label 末尾の、内蔵SVGだけに出す行数 (D2/Mermaid は凍結のため落とす)
    nat_ifs: dict[str, str] = field(default_factory=dict)  # NAT の境界 IF 名 -> "inside"|"outside" (内蔵SVGのみ)
    nat_table: list[tuple[str, str, str, str]] = field(default_factory=list)  # NAT 変換 (種別, 向き, 内部, 外部) (内蔵SVGのみ)


@dataclass
class RenderEdge:
    src: str
    dst: str
    type: str                    # link type (線種スタイルの決定に使う)
    label: Optional[str] = None
    src_label: Optional[str] = None  # 端点付近に描く小ラベル (IF名)
    dst_label: Optional[str] = None
    circuit: Optional[str] = None    # 経由回線ID (障害マーク用)
    domain: Optional[str] = None     # 所属ルーティングドメイン (色分け用)
    continuation: bool = False       # via分割の後半 (domain凡例名フォールバックの重複表示を抑止。
                                      # description由来のlabelは雲の両側で意図的に揃える。ADR-0005)
    emphasis: Optional[str] = None   # None | "path" | "disabled" | "dim" | "failed" | "affected"
    # failed = 障害ポイントそのもの (赤破線 + 障害の✕印)。affected = 障害の機器・網につながっていて
    # 使えない線 (赤破線のみ。✕印は障害ポイントにだけ付ける)
    link: Optional[str] = None       # 元の接続ID (links[].id。障害ポイント一覧図の印の位置に使う)
    seq: Optional[int] = None        # 経路上のホップ番号 (1始まり)
    directed: bool = False           # True なら矢印付きで描く
    reverse_arrow: bool = False      # True なら矢印を src 側に描く (dst→src へ進む経路のホップ)。
                                      # レイアウトの向き付けのため src/dst は入れ替えない
    lag: Optional[str] = None        # LAG (Port-channel) 名。メンバー線は束ねず楕円で囲んで描く
    tunnels: list[str] = field(default_factory=list)  # この回線の上を通るトンネル名 (管で包んで描く)
    encap: tuple[str, ...] = ()      # 管のカプセル化 (links[].encap、内側から順。内蔵SVGのみ)
    tunnel_ends: list[tuple[str, str]] = field(default_factory=list)  # 網で2分割したトンネルの両端
    # (内蔵SVGのみ。両端の線に同じ番号札を付ける)
    bundle: list["RenderEdge"] = field(default_factory=list)  # 1本の管にまとめたトンネル (内蔵SVGのみ)
    backup: bool = False             # 静的経路の副系 (フローティングスタティック)。破線で描く
    src_note: Optional[str] = None   # src_label の下に添える行 (内蔵SVGのみ。GW 冗長の実IP・役割・優先度)
    vlan_note: Optional[str] = None  # 配線の VLAN (内蔵SVGのみ。下側の機器の IF 名の上に添える)
    vlans: list[int] = field(default_factory=list)  # L2 構成図で線を色分けする VLAN (内蔵SVGのみ)
    peer_label: Optional[str] = None  # 回線に重ねたネイバー関係の名前 (内蔵SVGのみ。D2/Mermaid は従来の
                                      # ピアリングの線に戻す)


@dataclass
class FailurePointMark:
    """障害ポイント一覧図の1行 (内蔵SVGのみ)。印は nodes の箱と edges の線に付ける。"""
    no: int
    kind: str                     # 機器 / 網 / 回線 / 配線
    target: str                   # 対象の表示名
    event: str
    impact: Optional[str] = None
    nodes: list[str] = field(default_factory=list)     # 印を付けるノードID
    circuit: Optional[str] = None  # 印を付ける回線ID (この回線の線すべて)
    link: Optional[str] = None     # 印を付ける接続ID


@dataclass
class RenderGraph:
    title: str
    note: Optional[str] = None  # タイトル下の注記 (描画範囲の断り書き等)
    groups: list[tuple[str, str]] = field(default_factory=list)  # (site_id, 表示名)
    nodes: list[RenderNode] = field(default_factory=list)
    edges: list[RenderEdge] = field(default_factory=list)
    domains: dict[str, str] = field(default_factory=dict)  # id -> 表示名 (凡例用)
    site_order: dict[str, int] = field(default_factory=dict)  # site_id -> sites宣言順index
    order: str = "auto"  # "auto" (クロス最小化) | "declared" (site_order優先、内蔵SVGのみ)
    tiers: list[list[str]] = field(default_factory=list)  # 段ごとの site_id / node_id (views[].tiers。内蔵SVGのみ)
    segment_members: dict[str, list[str]] = field(default_factory=dict)  # segment_node_id -> 内包する端末device_id列
    member_ifs: dict[tuple[str, str], str] = field(default_factory=dict)  # (segment_node_id, device_id) -> IF名
    tunnels: list[str] = field(default_factory=list)  # 回線に重ねて描いたトンネル名 (凡例用、出現順)
    tunnel_encaps: list[tuple[str, ...]] = field(default_factory=list)  # tunnels と同じ順のカプセル化
    domain_members: dict[str, list[str]] = field(default_factory=dict)  # domain_id -> 囲む node_id 列 (domains[].members 由来)
    zones: dict[str, tuple[str, str]] = field(default_factory=dict)  # zone_id -> (表示名, level)。内蔵SVGのみ
    zone_members: dict[str, list[list[str]]] = field(default_factory=dict)  # zone_id -> 囲む node_id 列 (FW の拠点ごと)
    domain_ifs: dict[str, list[tuple[str, str]]] = field(default_factory=dict)  # domain_id -> (node_id, IF名) 列 (members の "機器:IF")
    failure_points: list[FailurePointMark] = field(default_factory=list)  # 障害ポイント一覧図 (内蔵SVGのみ)
    legend: str = "right"  # 凡例の置き場所 (views[].legend)
    vlans: dict[int, str] = field(default_factory=dict)  # L2 構成図の VLAN -> 凡例の表示名 (内蔵SVGのみ)
    show_vlans: bool = False  # L2 構成図 (内蔵SVGでは VLAN ごとに線を色分け)


_DOMAIN_PALETTE = ["#e8710a", "#0b8043", "#8430ce", "#00838f",
                   "#a56500", "#d01884", "#3949ab", "#5f6368"]


def with_member_edges(graph: RenderGraph) -> RenderGraph:
    """セグメント内包表示 (D2のみ) を持たないエンジン向けに、内包端末を
    セグメント→端末の線で繋いだグラフを返す (端末が浮いて見えるのを防ぐ)。"""
    if not graph.segment_members:
        return graph
    connected = {n for e in graph.edges for n in (e.src, e.dst)}
    extra = [RenderEdge(seg, dev, "segment", dst_label=graph.member_ifs.get((seg, dev)))
             for seg, devs in graph.segment_members.items() for dev in devs
             if dev not in connected]  # 物理配線等で既に繋がっている端末には足さない
    return replace(graph, edges=graph.edges + extra, segment_members={})


def domain_colors(graph: RenderGraph) -> dict[str, str]:
    """ドメインIDへ決定的に色を割り当てる (DSLには色を書かせない方針)。"""
    return {d: _DOMAIN_PALETTE[i % len(_DOMAIN_PALETTE)]
            for i, d in enumerate(sorted(graph.domains))}


def _circuit_label(circuit: Circuit) -> str:
    # 複数行ラベルは隣接エッジと重なりやすいため1行に収める
    parts = [circuit.provider, circuit.service]
    if circuit.bandwidth:
        parts.append(circuit.bandwidth)
    return " ".join(parts)


def _device_label(doc: Document, device_id: str) -> str:
    dev = next(d for d in doc.devices if d.id == device_id)
    return f"{dev.id}\n{dev.platform}" if dev.platform else dev.id


def _edge_label(doc: Document, link, ifnames: dict[str, Optional[str]]) -> Optional[str]:
    if link.type == "lan-cable":
        # IF名は両端の機器側小ラベルに置くため中央ラベルは速度・媒体・説明のみ
        phys = " ".join(x for x in (link.speed, link.media) if x)
        parts = [x for x in (phys, link.description) if x]
        return "\n".join(parts) if parts else None
    if link.type == "wireless":
        return link.description  # SSID 等
    if link.type == "wan-circuit":
        circuit = next((c for c in doc.circuits if c.id == link.circuit), None)
        label = _circuit_label(circuit) if circuit else (link.circuit or "")
        dev_if = [n for n in ifnames.values() if n]
        if dev_if:
            # 縦レイアウトではWAN線同士が空間的に分離するため2行目にIFを添えられる
            label += f"\n({' - '.join(dev_if)})"
        return label
    # tunnel / logical: domain指定時は凡例が意味を伝えるため個別ラベルを出さない
    if link.description:
        return link.description
    return None if link.domain else link.type


def resolve_view(doc: Document, view: View) -> RenderGraph:
    """View を描画用中間グラフに解決する (type により分岐)。"""
    if view.type == "path":
        graph = _resolve_path_view(doc, view)
        graph.legend = view.legend
        graph.tiers, _ = tier_rows(doc, view, graph)
        return graph
    graph = _resolve_topology_view(doc, view)
    graph.legend = view.legend
    graph.tiers, _ = tier_rows(doc, view, graph)
    if view.show_vlans:
        graph.show_vlans = True
        graph.vlans = _vlan_legend(doc, graph)
    return graph


MAX_VLAN_STRIPES = 6  # これより多い VLAN を通すトランクは色分けせず文字だけにする


def vlan_ids(vlans: str) -> list[int]:
    """許可 VLAN の並び ("10,20,100-103") を VLAN ID の列にする。
    "all" や、色で塗り分けられないほど多い並びは空 (色分けしない)。"""
    ids: list[int] = []
    for part in vlans.replace(" ", "").split(","):
        if not part:
            continue
        lo, _, hi = part.partition("-")
        if not lo.isdigit() or (hi and not hi.isdigit()):
            return []
        ids.extend(range(int(lo), int(hi or lo) + 1))
        if len(ids) > MAX_VLAN_STRIPES:
            return []
    return sorted(set(ids))


def _vlan_legend(doc: Document, graph: RenderGraph) -> dict[int, str]:
    """L2 構成図の凡例: 図に出てくる VLAN と、その VLAN のセグメント名。"""
    sites = {n.site for n in graph.nodes if n.site}
    names: dict[int, list[str]] = {}
    for seg in doc.segments:
        if seg.vlan is not None and seg.site in sites and seg.name:
            names.setdefault(seg.vlan, [])
            if seg.name not in names[seg.vlan]:
                names[seg.vlan].append(seg.name)
    used = sorted({v for e in graph.edges for v in e.vlans})
    return {v: f"VLAN {v}" + (f" {' / '.join(names[v])}" if v in names else "") for v in used}


def _resolve_topology_view(doc: Document, view: View) -> RenderGraph:
    site_by_id = {s.id: s for s in doc.sites}
    device_by_id = {d.id: d for d in doc.devices}
    cloud_by_id = {c.id: c for c in doc.clouds}

    in_scope = {s.id for s in doc.sites}
    if view.include_sites is not None:
        in_scope = set(view.include_sites)
    if view.exclude_sites:
        in_scope -= set(view.exclude_sites)

    selected = [l for l in doc.links if l.type in view.layers]
    # 回線と同じ図では、網経由のネイバーを拠点同士の両矢印で描く (回線の線と区別するため)。
    # 論理だけの図では、各機器から網へ緑の破線を1本ずつ引く (ハブ&スポークでも線が交差しない)
    circuits_shown = "wan-circuit" in view.layers
    peer_domains: dict[str, str] = {}  # 回線に帯で重ねたネイバー関係 (id -> 名前。内蔵SVGのみ)

    graph = RenderGraph(title=view.title, note=view.note, order=view.order,
                       site_order={s.id: i for i, s in enumerate(doc.sites)})
    nodes: dict[str, RenderNode] = {}
    used_sites: list[str] = []

    def add_node(node: RenderNode) -> None:
        if node.id not in nodes:
            nodes[node.id] = node
            if node.site and node.site not in used_sites:
                used_sites.append(node.site)

    if view.collapse_sites:
        # ---- 拠点を1ノードに畳む ----
        for link in selected:
            mapped: list[str] = []
            for ep in link.endpoints:
                node_id, _ = parse_endpoint(ep)
                if node_id in device_by_id:
                    mapped.append(f"site__{device_by_id[node_id].site}")
                elif node_id in cloud_by_id:
                    mapped.append(f"cloud__{node_id}")
            if len(mapped) != 2 or mapped[0] == mapped[1]:
                continue  # 拠点内で閉じる接続は畳み込みで消える
            sids = [m.removeprefix("site__") for m in mapped if m.startswith("site__")]
            if in_scope and not any(s in in_scope for s in sids):
                continue
            for m in mapped:
                if m.startswith("site__"):
                    site = site_by_id[m.removeprefix("site__")]
                    add_node(RenderNode(id=m, label=site.name, kind="site"))
                else:
                    cloud = cloud_by_id[m.removeprefix("cloud__")]
                    add_node(RenderNode(id=m, label=cloud.name, kind="cloud", role=cloud.kind))
            label = _edge_label(doc, link, {})
            if link.type == "wan-circuit":
                circuit = next((c for c in doc.circuits if c.id == link.circuit), None)
                label = _circuit_label(circuit) if circuit else link.circuit
            if link.via and link.via in cloud_by_id and all(
                    m.startswith("site__") for m in mapped):
                via_cloud = cloud_by_id[link.via]
                via_id = f"cloud__{via_cloud.id}"
                add_node(RenderNode(id=via_id, label=via_cloud.name, kind="cloud",
                                    role=via_cloud.kind))
                if link.type == "logical" and link.domain is None and circuits_shown:
                    graph.edges.append(RenderEdge(mapped[0], via_id, "logical", None))
                    graph.edges.append(RenderEdge(via_id, mapped[1], "logical", None))
                    graph.edges.append(RenderEdge(mapped[0], mapped[1], "peering",
                                                  link.description))
                elif link.type == "logical" and link.domain is None:
                    # 網経由のネイバー: 各機器から網へ緑の破線を1本ずつ (同じ線は1本に統合)。
                    # 拠点同士を直接結ぶ線を足すと、ハブ&スポークで線が交差して読めなくなる
                    graph.edges.append(RenderEdge(mapped[0], via_id, "peer-via", link.description))
                    graph.edges.append(RenderEdge(via_id, mapped[1], "peer-via", link.description))
                elif link.type == "logical":
                    graph.edges.append(RenderEdge(mapped[0], via_id, "logical", None,
                                                  domain=link.domain))
                    graph.edges.append(RenderEdge(via_id, mapped[1], "logical", None,
                                                  domain=link.domain))
                else:
                    graph.edges.append(RenderEdge(mapped[0], via_id, link.type, label,
                                                  domain=link.domain, encap=tuple(link.encap or ()),
                                                  tunnel_ends=[(mapped[0], mapped[1])]))
                    graph.edges.append(RenderEdge(via_id, mapped[1], link.type, label,
                                                  domain=link.domain, continuation=True,
                                                  encap=tuple(link.encap or ()),
                                                  tunnel_ends=[(mapped[0], mapped[1])]))
            elif link.type == "logical" and link.domain is None:
                graph.edges.append(RenderEdge(mapped[0], mapped[1], "peering", link.description))
            else:
                graph.edges.append(RenderEdge(mapped[0], mapped[1], link.type, label,
                                              circuit=link.circuit, domain=link.domain, link=link.id,
                                              encap=tuple(link.encap or ())))
    else:
        # ---- 機器レベルの図 ----
        view_ifs: set[tuple[str, str]] = set()  # このビューに現れた接続のIF
        for link in selected:
            ep_nodes: list[str] = []
            ifnames: dict[str, Optional[str]] = {}
            dev_sites: list[str] = []
            for ep in link.endpoints:
                node_id, ifname = parse_endpoint(ep)
                ep_nodes.append(node_id)
                ifnames[node_id] = ifname
                if node_id in device_by_id:
                    dev_sites.append(device_by_id[node_id].site)
            # 機器端点が1つも範囲内になければ除外
            if dev_sites and not any(s in in_scope for s in dev_sites):
                continue
            for node_id in ep_nodes:
                if node_id in device_by_id:
                    dev = device_by_id[node_id]
                    if dev.site in in_scope:
                        add_node(RenderNode(id=node_id, label=_device_label(doc, node_id),
                                            kind="device", role=dev.role, site=dev.site,
                                            group=dev.redundancy_group))
                    else:
                        # 範囲外の対向機器は拠点名を添えた境界ノードとして表示
                        site_name = site_by_id[dev.site].name if dev.site in site_by_id else dev.site
                        add_node(RenderNode(id=node_id, label=f"{node_id}\n({site_name})",
                                            kind="external-device", role=dev.role))
                elif node_id in cloud_by_id:
                    cloud = cloud_by_id[node_id]
                    add_node(RenderNode(id=node_id, label=cloud.name, kind="cloud", role=cloud.kind))
            if link.type == "logical":
                # 端点に IF が書かれていなければ、その隣接が実際に使う IF を回線・配線から補う
                # (論理図で WAN 側 IF の名前と IP が消えないように)
                for n in ep_nodes:
                    if ifnames.get(n) is None and n in device_by_id:
                        other = next((o for o in ep_nodes if o != n), None)
                        ifnames[n] = _infer_logical_if(doc, n, other, link.via)
            label = _edge_label(doc, link, ifnames)
            if link.type == "logical":
                # logical は「L3 のつながり」の線 (IF 付き) と、ネイバー関係を示す
                # ピアリングの線 (両矢印 + プロトコル名) に分けて描く。
                # domain 付き (OSPF エリア等) は L3 の線をドメイン色で描き、ピアリングの線は足さない
                a, b = ep_nodes
                if link.via and link.via in cloud_by_id:
                    cloud = cloud_by_id[link.via]
                    add_node(RenderNode(id=cloud.id, label=cloud.name, kind="cloud",
                                        role=cloud.kind))
                    via_line = link.domain is None and not circuits_shown
                    etype = "peer-via" if via_line else "logical"
                    elabel = link.description if via_line else None
                    graph.edges.append(RenderEdge(a, cloud.id, etype, elabel, domain=link.domain,
                                                  src_label=ifnames.get(a)))
                    graph.edges.append(RenderEdge(cloud.id, b, etype, elabel, domain=link.domain,
                                                  dst_label=ifnames.get(b)))
                    if link.domain is None and circuits_shown:
                        graph.edges.append(RenderEdge(a, b, "peering", link.description))
                elif link.domain is not None:
                    graph.edges.append(RenderEdge(a, b, "logical", None, domain=link.domain,
                                                  src_label=ifnames.get(a), dst_label=ifnames.get(b)))
                elif (not circuits_shown and
                      (cct := _circuit_between(doc, a, ifnames.get(a), b, ifnames.get(b)))):
                    # 2台を直接結ぶ回線 (専用線等) の上のネイバー関係は、その回線の L3 の線に
                    # 帯を重ねて示す (OSPF の帯と同じ)。どの回線の上で張っているかを線そのもので見せる
                    dom = f"~peer:{a}:{b}"
                    peer_domains[dom] = link.description or "ネイバー"
                    graph.edges.append(RenderEdge(a, b, "logical", cct, domain=dom,
                                                  src_label=ifnames.get(a), dst_label=ifnames.get(b),
                                                  peer_label=link.description))
                else:
                    graph.edges.append(RenderEdge(a, b, "peering", link.description,
                                                  src_label=ifnames.get(a), dst_label=ifnames.get(b)))
            elif link.via and link.via in cloud_by_id:
                # 網経由のトンネル: 雲を通して2分割で描く
                cloud = cloud_by_id[link.via]
                add_node(RenderNode(id=cloud.id, label=cloud.name, kind="cloud",
                                    role=cloud.kind))
                graph.edges.append(RenderEdge(ep_nodes[0], cloud.id, link.type, label,
                                              domain=link.domain, encap=tuple(link.encap or ()),
                                              tunnel_ends=[(ep_nodes[0], ep_nodes[1])]))
                graph.edges.append(RenderEdge(cloud.id, ep_nodes[1], link.type, label,
                                              domain=link.domain, continuation=True,
                                              encap=tuple(link.encap or ()),
                                              tunnel_ends=[(ep_nodes[0], ep_nodes[1])]))
            else:
                edge = RenderEdge(ep_nodes[0], ep_nodes[1], link.type, label,
                                  circuit=link.circuit, domain=link.domain, link=link.id,
                                  encap=tuple(link.encap or ()))
                if link.status == "down":
                    edge.emphasis = "failed"
                if link.type == "lan-cable":
                    edge.lag = link.lag
                    # 物理図ではトランクと分かる程度 (「Trunk」)、L2 構成図 (show_vlans) で VLAN まで書く
                    if link.vlan and view.show_vlans:
                        edge.vlan_note = vlan_label(link.vlan)
                        edge.vlans = vlan_ids(link.vlan.vlans)
                    elif link.vlan and link.vlan.mode == "trunk":
                        edge.vlan_note = "Trunk"
                if link.type in ("lan-cable", "wireless"):
                    # IF名は各機器の接続点そばに分散配置する (平行エッジの中央ラベルの
                    # 衝突、複数WAN機器での端点ラベル密着を実測して選択)
                    edge.src_label = ifnames.get(ep_nodes[0])
                    edge.dst_label = ifnames.get(ep_nodes[1])
                graph.edges.append(edge)
            view_ifs.update((n, i) for n, i in ifnames.items() if i is not None)

        # 純粋なL3ビュー (logicalを含む、または物理レイヤ抜きのtunnelのみ) か
        pure_l3 = ("logical" in view.layers
                   or ("tunnel" in view.layers
                       and not {"lan-cable", "wireless", "wan-circuit"} & set(view.layers)))

        # 機器ごとの参照セグメント集合 (末端機器判定に使う。孤立機器補完・
        # セグメント処理の両方で参照するためここで1回だけ計算する)
        dev_segments: dict[str, set[str]] = defaultdict(set)
        for dev in doc.devices:
            for intf in dev.interfaces:
                if intf.segment:
                    dev_segments[dev.id].add(intf.segment)

        def _is_segment_member(dev) -> bool:
            return dev.role == "server" and len(dev_segments[dev.id]) == 1

        def _is_gateway(dev) -> bool:
            return (dev.role in ("router", "l3switch", "firewall", "loadbalancer")
                    or len(dev_segments[dev.id]) >= 2)

        seg_gws: dict[str, set[str]] = defaultdict(set)
        for dev in doc.devices:
            if _is_gateway(dev):
                for intf in dev.interfaces:
                    if intf.segment and not intf.fhrp:
                        seg_gws[intf.segment].add(dev.id)

        def _is_downstream_of(dev, seg_id: str) -> bool:
            """セグメントの先にいる機器か: 自分以外に GW が2台以上つながる中継セグメントで、
            自分はほかにもセグメントを持つ (その奥の LAN へ中継する) ルータ。"""
            return (len(dev_segments[dev.id]) >= 2
                    and len(seg_gws[seg_id] - {dev.id}) >= 2)

        raw_l3 = view.show_l3
        if raw_l3 is None:
            l3_mode = "view" if pure_l3 else None
        elif raw_l3 is True:
            l3_mode = "view"
        elif raw_l3 is False:
            l3_mode = None
        else:
            l3_mode = raw_l3
        # 純L3ビューでは、セグメントに属する機器はセグメント線で到達が示されるため
        # 物理配線での補完は行わない (論理図に物理リンクを混ぜない)
        l3_attached = ({d.id for d in doc.devices
                        if dev_segments[d.id] and not _is_gateway(d)}
                       if (pure_l3 and l3_mode) else set())

        def _intf_segment(dev, ifname) -> Optional[str]:
            if dev is None or ifname is None:
                return None
            return next((i.segment for i in dev.interfaces if i.name == ifname), None)

        # 接続を持たない範囲内の機器も孤立ノードとして表示する。
        # ただし純L3ビューでは、L3情報を持たない機器 (L2アクセスSW等) は省く
        for dev in doc.devices:
            if dev.site in in_scope and dev.id not in nodes:
                if pure_l3 and not any(i.ipv4 or i.segment for i in dev.interfaces):
                    continue
                add_node(RenderNode(id=dev.id, label=_device_label(doc, dev.id),
                                    kind="device", role=dev.role, site=dev.site,
                                    group=dev.redundancy_group))

        # ---- 孤立機器を実在のlan-cableで補完接続 ----
        # 上のループで追加された機器 (例: L3スイッチ) が現ビューのlayersでは
        # 誰とも繋がらず「外部から浮いている」ように見えることがある。実際には
        # lan-cableで他機器と繋がっているはずなので、その配線を通常のlan-cable
        # 描画 (黒細線+IF名) で補って「どう到達するか」を示す。
        # ただしセグメントの内包物になる機器 (下記) は、そちら側の描画で
        # 到達経路が示されるため対象外にする (重複配線防止)
        connected = {n for e in graph.edges for n in (e.src, e.dst)}
        for dev in doc.devices:
            if (dev.id not in nodes or dev.id in connected or _is_segment_member(dev)
                    or dev.id in l3_attached):
                continue
            for link in doc.links:
                if link.type != "lan-cable":
                    continue
                ep_ids = [parse_endpoint(ep)[0] for ep in link.endpoints]
                if dev.id not in ep_ids:
                    continue
                other = next((e for e in ep_ids if e != dev.id), None)
                if other is None or other not in nodes:
                    continue
                other_dev = device_by_id.get(other)
                if other_dev is not None and (_is_segment_member(other_dev)
                                              or other in l3_attached):
                    continue
                ifnames = {parse_endpoint(ep)[0]: parse_endpoint(ep)[1]
                          for ep in link.endpoints}
                if pure_l3 and l3_mode and all(
                        _intf_segment(device_by_id.get(n), i)
                        for n, i in ifnames.items()):
                    continue  # 両端がセグメント所属IF = セグメント線で表現済み
                # 論理図での補完配線には物理情報 (速度・媒体) を載せない
                label = (link.description if pure_l3
                         else _edge_label(doc, link, ifnames))
                edge = RenderEdge(ep_ids[0], ep_ids[1], link.type, label)
                edge.src_label = ifnames.get(ep_ids[0])
                edge.dst_label = ifnames.get(ep_ids[1])
                graph.edges.append(edge)
                connected.add(dev.id)
                connected.add(other)

        # ---- L2 構成図: VLAN の SVI (配線の無い IF でセグメントに属するもの) を箱に出す ----
        #   どの機器がその VLAN のゲートウェイかを L2 図から読めるようにする
        if view.show_vlans and not l3_mode:
            seg_vlan = {g.id: g.vlan for g in doc.segments if g.vlan is not None}
            for node in nodes.values():
                if node.kind != "device":
                    continue
                svis = [f"{i.name}: {i.ipv4}" for i in device_by_id[node.id].interfaces
                        if i.ipv4 and i.segment in seg_vlan and (node.id, i.name) not in view_ifs]
                if svis:
                    node.label += "\n" + "\n".join(svis)
                    node.svg_only_lines += len(svis)

        # ---- L3情報の表示 (論理ビューでは自動有効、show_l3 で表示範囲を制御) ----
        if l3_mode:
            used_ifs: set[tuple[str, str]] = set()
            for link in doc.links:
                for ep in link.endpoints:
                    ep_node, ep_if = parse_endpoint(ep)
                    if ep_if is not None:
                        used_ifs.add((ep_node, ep_if))

            # 箱に書き添える NAT の IF と、静的経路の出力 IF は、線が無くても IP を出す
            # (NAT の行や静的経路の矢印が指す IF のアドレスが図から読めるように)
            #   内蔵SVGだけの表現に伴う行なので、D2/Mermaid では落とす (ADR-0010)
            extra_ifs: set[tuple[str, str]] = set()
            if not circuits_shown:
                for dev in doc.devices:
                    if dev.id not in nodes:
                        continue
                    extra_ifs.update((dev.id, i.name) for i in dev.interfaces if i.nat)
                    if "logical" in view.layers and not view.collapse_sites:
                        for route in dev.static_routes:
                            _, _, out_if = resolve_next_hop(doc, dev, route)
                            if out_if:
                                extra_ifs.add((dev.id, out_if))

            def _l3_visible(dev_id: str, intf) -> bool:
                if not intf.ipv4:
                    return False
                if l3_mode == "all":
                    return True
                if intf.segment:  # 表示されるセグメントのGWは常に対象
                    return True
                if l3_mode == "view":
                    return (dev_id, intf.name) in view_ifs
                return (dev_id, intf.name) in used_ifs  # "used"

            for node in nodes.values():
                if node.kind != "device":
                    continue
                dev = device_by_id[node.id]
                ips = [f"{i.name}: {i.ipv4}" for i in dev.interfaces
                       if _l3_visible(dev.id, i)]
                if len(ips) > 5:
                    ips = ips[:5] + [f"…他{len(ips) - 5}件"]
                if ips:
                    node.label += "\n" + "\n".join(ips)
                more = [f"{i.name}: {i.ipv4}" for i in dev.interfaces
                        if i.ipv4 and (dev.id, i.name) in extra_ifs
                        and not _l3_visible(dev.id, i)]
                if more:
                    node.label += "\n" + "\n".join(more)
                    node.svg_only_lines += len(more)
                # 経路図・回線を含む図には出さない (静的経路と同じく L3 の図だけ)
                # NAT: 箱の IF の行に inside / outside の印、変換は箱の横の変換表に書く
                #   (経路図・回線を含む図には出さない。静的経路と同じく L3 の図だけ)
                if not circuits_shown:
                    node.nat_ifs = {i.name: i.nat for i in dev.interfaces if i.nat}
                    node.nat_table = nat_table_rows(dev)
            for seg in doc.segments:
                if seg.site not in in_scope:
                    continue
                lines = [seg.name or seg.id]
                detail = " / ".join(x for x in (
                    f"VLAN {seg.vlan}" if seg.vlan else None, seg.ipv4) if x)
                if detail:
                    lines.append(detail)
                seg_node_id = f"seg__{seg.id}"
                add_node(RenderNode(id=seg_node_id, label="\n".join(lines),
                                    kind="segment", site=seg.site))
                for dev in doc.devices:
                    if dev.id not in nodes:
                        continue
                    for intf in dev.interfaces:
                        if intf.segment == seg.id:
                            if _is_segment_member(dev):
                                graph.segment_members.setdefault(
                                    seg_node_id, []).append(dev.id)
                                graph.member_ifs[(seg_node_id, dev.id)] = intf.name
                            elif _is_gateway(dev) and intf.fhrp:
                                # GW 冗長: 2台の IF の線を仮想ゲートウェイ (VIP) に束ね、
                                # VIP からセグメントへ1本引く。IF の端に実IP・役割・優先度
                                vip_id = f"vip__{seg.id}__{intf.fhrp.vip}"
                                if vip_id not in nodes:
                                    add_node(RenderNode(
                                        id=vip_id, kind="vip", site=seg.site,
                                        label=f"VIP {intf.fhrp.vip}\n{fhrp_group_label(intf.fhrp)}"))
                                    graph.edges.append(RenderEdge(vip_id, seg_node_id, "segment"))
                                graph.edges.append(RenderEdge(
                                    dev.id, vip_id, "segment", src_label=intf.name,
                                    src_note=_fhrp_note(intf, seg)))
                            elif _is_gateway(dev) and _is_downstream_of(dev, seg.id):
                                # 2台以上の GW (FW の冗長ペア等) の先にあるルータは、そのセグメントの
                                # 下に置く (GW と同じ段に並ぶと、セグメントへの線が交差するため)
                                graph.edges.append(RenderEdge(
                                    seg_node_id, dev.id, "segment", dst_label=intf.name))
                            elif _is_gateway(dev):
                                graph.edges.append(RenderEdge(
                                    dev.id, seg_node_id, "segment", src_label=intf.name))
                            else:
                                # 末端機器はセグメントの下にぶら下げる (GW→セグメント→端末の3段)
                                graph.edges.append(RenderEdge(
                                    seg_node_id, dev.id, "segment", dst_label=intf.name))

    # ---- 静的経路: L3 の図 (logical を含み wan-circuit を含まない。経路図・拠点を畳んだ図は除く) で、
    #      機器からネクストホップへ橙の矢印。同じ行き先への経路は1本の矢印にまとめ、宛先を行に並べる
    if "logical" in view.layers and not circuits_shown and not view.collapse_sites:
        grouped: dict[tuple[str, str, Optional[str], bool], list[str]] = {}
        for dev in doc.devices:
            if dev.id not in nodes:
                continue
            for route in dev.static_routes:
                kind, target, out_if = resolve_next_hop(doc, dev, route)
                if kind is None:
                    continue
                tid = f"seg__{target}" if kind == "segment" else target
                if tid not in nodes:
                    if kind == "cloud":
                        cloud = cloud_by_id[target]
                        add_node(RenderNode(id=cloud.id, label=cloud.name, kind="cloud",
                                            role=cloud.kind))
                    else:
                        continue
                # 同じ行き先でも出力 IF が違えば別の矢印 (2回線で同じ網へ出る主系/副系を見分けるため)
                # 主系と副系 (distance 指定) は線種を変えるので別の矢印にする
                grouped.setdefault((dev.id, tid, out_if, route.distance is not None), []).append(
                    static_route_label(route))
        # 矢印の根元に出力 IF 名を添える (どの IF から出ていく経路か読めるように)
        for (src, dst, out_if, backup), labels in grouped.items():
            graph.edges.append(RenderEdge(src, dst, "static", ", ".join(labels), directed=True,
                                          backup=backup, src_label=out_if))

    graph.nodes = list(nodes.values())
    if view.order == "declared":
        site_ids = sorted((s for s in used_sites if s in site_by_id),
                          key=lambda s: graph.site_order.get(s, 0))
    else:
        site_ids = [s for s in used_sites if s in site_by_id]
    graph.groups = [(sid, site_by_id[sid].name) for sid in site_ids]
    # domains[].members (BGP AS 等、機器単位の所属) を図のノードに対応付ける。
    # 拠点を畳んだ図では機器は拠点ノードに、網は雲ノードに置き換わる
    def _member_node(mid: str) -> Optional[str]:
        if mid in device_by_id:
            if view.collapse_sites:
                return f"site__{device_by_id[mid].site}"
            return mid
        if mid in cloud_by_id:
            return f"cloud__{mid}" if view.collapse_sites else mid
        return None

    # 機器単位のドメインは L3 の図 (logical を含み、回線を含まないビュー) でだけ囲む。
    # 物理図・回線図・回線と論理を重ねた概要図には出さない (囲みの名前が回線と重なって読めないため)
    for dom in (doc.domains if "logical" in view.layers and not circuits_shown else []):
        mapped = []
        ifs: list[tuple[str, str]] = []
        for mid in dom.members:
            dev_id, ifname = parse_endpoint(mid)
            nid = _member_node(dev_id)
            if nid is None or nid not in nodes:
                continue
            if ifname is not None and not view.collapse_sites:
                ifs.append((nid, ifname))  # IF 単位の所属 (その IF の線に沿って塗る)
            elif nid not in mapped:
                mapped.append(nid)
        if mapped:
            graph.domain_members[dom.id] = mapped
        if ifs:
            graph.domain_ifs[dom.id] = ifs
    # セキュリティゾーン: FW の IF の先 (同じ拠点の中) にある機器・セグメント・網を囲む。
    # ゾーンは見せたい図でだけ使う任意の表現なので、views の show_zones を付けた図にだけ出す。
    # また FW の設定 (IF の所属) という論理の概念なので、論理図に限る
    # (物理の配線・回線を含む図、経路図、拠点を畳んだ図には出さない)
    physical_layers = {"lan-cable", "wireless", "wan-circuit"}
    is_logical_view = (view.type != "path" and bool(view.layers)
                       and not physical_layers & set(view.layers))
    if view.show_zones and is_logical_view and not view.collapse_sites:
        for zid, groups in zone_members(doc).items():
            for members in groups.values():
                ids = [f"seg__{m[4:]}" if m.startswith("seg:") else m for m in members]
                ids = [i for i in ids if i in nodes]
                # GW 冗長の仮想ゲートウェイは、そのセグメントと同じゾーンに入れる
                ids += [e.src for e in graph.edges
                        if e.src.startswith("vip__") and e.dst in ids and e.src not in ids]
                if ids:
                    graph.zone_members.setdefault(zid, []).append(ids)
                    for i in ids:
                        nodes[i].zone = nodes[i].zone or zid
        graph.zones = {z.id: (z.name, z.level) for z in doc.zones if z.id in graph.zone_members}
    used_domains = ({e.domain for e in graph.edges if e.domain} | set(graph.domain_members)
                    | set(graph.domain_ifs))
    graph.domains = {d.id: d.name for d in doc.domains if d.id in used_domains}
    graph.domains.update({d: n for d, n in peer_domains.items() if d in used_domains})
    _mark_down_nodes(doc, graph)
    if view.show_failure_points:
        graph.failure_points = failure_point_marks(doc, graph)
        # 障害ポイントの番号と回線の番号札が1枚に混ざらないよう、線のラベル (回線名・速度) は
        # 出さない。回線名は図の下の障害ポイント一覧の「対象」に書く
        for edge in graph.edges:
            if edge.type in ("wan-circuit", "lan-cable"):
                edge.label = None
    _ride_tunnels_on_circuits(graph)
    _drop_logical_under_circuits(graph)
    _bundle_parallel_cables(graph)
    _dedupe_duplicate_edges(graph)
    _orient_edges(doc, graph)
    return graph


def _node_id_in_graph(doc: Document, graph: RenderGraph, target: str) -> Optional[str]:
    """機器・網の ID を、この図でそれを表すノードの ID にする (拠点を畳んだ図では拠点・網のノード)。"""
    ids = {n.id for n in graph.nodes}
    if target in ids:
        return target
    dev = next((d for d in doc.devices if d.id == target), None)
    if dev and f"site__{dev.site}" in ids:
        return f"site__{dev.site}"
    if f"cloud__{target}" in ids:
        return f"cloud__{target}"
    return None


def _mark_down_nodes(doc: Document, graph: RenderGraph) -> None:
    """status: down の機器・網を障害表示にし、つながる線を「使えない線」(赤破線) にする。
    拠点を畳んだ図では拠点全体が止まるわけではないので、機器の障害は描かない。"""
    down = {d.id for d in doc.devices if d.status == "down"} | {
        c.id for c in doc.clouds if c.status == "down"}
    hit = set()
    for node in graph.nodes:
        nid = node.id.removeprefix("cloud__") if node.kind == "cloud" else node.id
        if nid in down and node.kind in ("device", "cloud", "external-device"):
            node.emphasis = "failed"
            hit.add(node.id)
    for edge in graph.edges:
        if edge.emphasis is None and (edge.src in hit or edge.dst in hit):
            edge.emphasis = "affected"


FAILURE_KIND = {"device": "機器", "cloud": "網", "circuit": "回線", "lan-cable": "配線",
                "wireless": "無線", "wan-circuit": "回線"}


def failure_point_marks(doc: Document, graph: RenderGraph) -> list[FailurePointMark]:
    """障害ポイント一覧図の行。番号は failure_points に書いた順 (図に出ない対象も番号は詰めない)。"""
    marks: list[FailurePointMark] = []
    for no, fp in enumerate(doc.failure_points, 1):
        mark = FailurePointMark(no=no, kind="", target=fp.target, event=fp.event, impact=fp.impact)
        dev = next((d for d in doc.devices if d.id == fp.target), None)
        cloud = next((c for c in doc.clouds if c.id == fp.target), None)
        circuit = next((c for c in doc.circuits if c.id == fp.target), None)
        link = next((l for l in doc.links if l.id and l.id == fp.target), None)
        if dev or cloud:
            mark.kind = FAILURE_KIND["device" if dev else "cloud"]
            mark.target = dev.id if dev else cloud.name
            nid = _node_id_in_graph(doc, graph, fp.target)
            mark.nodes = [nid] if nid else []
        elif circuit:
            mark.kind = FAILURE_KIND["circuit"]
            mark.target = f"{circuit.id} ({_circuit_label(circuit)})"
            mark.circuit = circuit.id
        elif link:
            mark.kind = FAILURE_KIND.get(link.type, "接続")
            a, b = (parse_endpoint(ep) for ep in link.endpoints)
            mark.target = " – ".join(f"{n}:{i}" if i else n for n, i in (a, b))
            if link.type == "wan-circuit" and link.circuit:
                mark.target += f" ({link.circuit})"
            mark.link = link.id
        marks.append(mark)
    return marks


def zone_members(doc: Document) -> dict[str, dict[str, list[str]]]:
    """ゾーンごと・FW の拠点ごとの所属 (機器ID・網ID・"seg:セグメントID")。

    ゾーンを持つ IF (FW の IF) から配線・回線・セグメントをたどり、届いた機器・網・セグメントを
    そのゾーンに入れる。ゾーンを持つ機器 (FW) は境界なので入れず、その先へも進まない。
    拠点をまたいでは広げない (網には入るが、網の先の拠点へは進まない)。
    """
    dev_by_id = {d.id: d for d in doc.devices}
    cloud_ids = {c.id for c in doc.clouds}
    seg_site = {s.id: s.site for s in doc.segments}
    boundary = {d.id for d in doc.devices if any(i.zone for i in d.interfaces)}
    # 端点 (機器:IF / 網) どうしの隣接
    adj: dict[str, list[tuple[str, Optional[str]]]] = defaultdict(list)  # node -> (相手, 自分側IF)
    for link in doc.links:
        if link.type not in ("lan-cable", "wan-circuit", "wireless"):
            continue
        (a, ai), (b, bi) = (parse_endpoint(ep) for ep in link.endpoints)
        adj[a].append((b, ai))
        adj[b].append((a, bi))
    seg_members: dict[str, list[str]] = defaultdict(list)
    for d in doc.devices:
        for i in d.interfaces:
            if i.segment:
                seg_members[i.segment].append(d.id)
                adj[d.id].append((f"seg:{i.segment}", i.name))
    for sid, devs in seg_members.items():
        for dev_id in devs:
            adj[f"seg:{sid}"].append((dev_id, None))

    def site_of(n: str) -> Optional[str]:
        if n.startswith("seg:"):
            return seg_site.get(n[4:])
        return dev_by_id[n].site if n in dev_by_id else None

    out: dict[str, dict[str, list[str]]] = {}
    for fw in doc.devices:
        for intf in fw.interfaces:
            if not intf.zone:
                continue
            members = out.setdefault(intf.zone, {}).setdefault(fw.site, [])
            start = [n for n, side_if in adj[fw.id] if side_if == intf.name]
            seen: set[str] = set()
            queue = deque(n for n in start if n not in boundary)
            while queue:
                n = queue.popleft()
                if n in seen:
                    continue
                seen.add(n)
                if n not in members:
                    members.append(n)
                if n in cloud_ids:
                    continue  # 網の先 (他拠点) へは進まない
                for m, _ in adj[n]:
                    if m in boundary or m in seen:
                        continue
                    if m not in cloud_ids and site_of(m) != fw.site:
                        continue
                    queue.append(m)
    return out


def resolve_next_hop(doc: Document, dev, route) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """静的経路のネクストホップを図のノードに対応付ける。

    戻り値は (行き先の種類, 行き先ID, 出力IF名)。種類は "device" / "cloud" / "segment"。
    1. ネクストホップのアドレスを持つ機器があればその機器
    2. 無ければ、ネクストホップを含むサブネットの自機 IF を出力 IF とし、その IF に
       つながる link の相手 (機器・網)。link が無く IF がセグメント所属ならそのセグメント
    3. どれにも当たらなければ (None, None, None)
    """
    hop = ipaddress.ip_address(route.next_hop)
    out_if = None
    for intf in dev.interfaces:
        if intf.ipv4 and hop in ipaddress.ip_interface(intf.ipv4).network:
            out_if = intf.name
            break
    for other in doc.devices:
        if other.id == dev.id:
            continue
        for intf in other.interfaces:
            if intf.ipv4 and ipaddress.ip_interface(intf.ipv4).ip == hop:
                return "device", other.id, out_if
    if out_if is None:
        return None, None, None
    cloud_ids = {c.id for c in doc.clouds}
    for link in doc.links:
        eps = [parse_endpoint(ep) for ep in link.endpoints]
        if (dev.id, out_if) not in eps:
            continue
        node, _ = next(e for e in eps if e != (dev.id, out_if))
        return ("cloud" if node in cloud_ids else "device"), node, out_if
    seg = next((i.segment for i in dev.interfaces if i.name == out_if), None)
    if seg:
        return "segment", seg, out_if
    return None, None, None


FHRP_ROLE_LABELS = {"vrrp": {"active": "Master", "standby": "Backup"}}


def fhrp_role_label(fhrp: Fhrp) -> str:
    """役割の表記。VRRP は Master / Backup、他は Active / Standby。"""
    return FHRP_ROLE_LABELS.get(fhrp.protocol, {}).get(
        fhrp.role, "Active" if fhrp.role == "active" else "Standby")


def fhrp_group_label(fhrp: Fhrp) -> str:
    """GW 冗長のグループ名 (例: "HSRP 10")。"""
    proto = FHRP_LABELS.get(fhrp.protocol, fhrp.protocol.upper())
    return f"{proto} {fhrp.group}" if fhrp.group is not None else proto


def _fhrp_note(intf, seg) -> str:
    """GW 冗長の IF の端に添える行 (実IP・役割・優先度。例: ".2 Active Pri 110")。

    実IP は /24 以下の細かさならホスト部 (.2) だけ書く。VIP は仮想ゲートウェイのノードに書く。
    """
    fhrp = intf.fhrp
    ip = intf.ipv4.split("/")[0] if intf.ipv4 else None
    if ip and seg.ipv4:
        net = ipaddress.ip_network(seg.ipv4, strict=False)
        if net.prefixlen >= 24 and ipaddress.ip_address(ip) in net:
            ip = "." + ip.rsplit(".", 1)[1]
    role = fhrp_role_label(fhrp)
    if fhrp.priority is not None:
        role += f" Pri {fhrp.priority}"
    return " ".join(x for x in (ip, role) if x)


def static_route_label(route) -> str:
    return f"{route.prefix} (AD {route.distance})" if route.distance else route.prefix


NAT_TYPE_LABELS = {"static-nat": "静的NAT", "dynamic-nat": "動的NAT",
                   "static-napt": "静的NAPT", "dynamic-napt": "動的NAPT"}
NAT_DIRECTIONS = {"static-nat": "双方向", "dynamic-nat": "内→外", "static-napt": "外→内", "dynamic-napt": "内→外"}


def nat_table_rows(dev) -> list[tuple[str, str, str, str]]:
    """NAT 変換表の行 (種別, 向き, 内部 = inside local, 外部 = inside global)。

    種別は 静的NAT / 動的NAT / 静的NAPT / 動的NAPT の4つ。ポートも変換する NAPT は
    「アドレス:ポート」で書く (show ip nat translations と同じ形)。
    - 動的NAPT: 外部のポートは変換のたびに割り当てられるので「203.0.113.10:動的」
    - 静的NAPT: 「10.1.10.5:443」⇔「203.0.113.11:443/tcp」
    - 静的NAT・動的NAT: アドレスだけを変換するのでポートは書かない (動的NAT の外部はプール)
    外部アドレスを省いた NAPT は outside の IF のアドレスで、IF 名を括弧で添える。
    """
    outside = next((i for i in dev.interfaces if i.nat == "outside"), None)
    if_addr = outside.ipv4.split("/")[0] if outside and outside.ipv4 else None
    if_name = f" ({outside.name})" if outside else ""
    rows = []
    for r in dev.nat_rules:
        out_addr, out_suffix = (r.outside, "") if r.outside else (if_addr or "outside", if_name)
        inside = r.inside
        if r.type == "dynamic-napt":
            out = f"{out_addr}:動的{out_suffix}"
        elif r.type == "static-napt":
            proto, num = r.port.split("/")
            out = f"{out_addr}:{num}/{proto}{out_suffix}"
            inside = f"{r.inside}:{r.inside_port or num}"
        elif r.type == "dynamic-nat":
            out = f"{out_addr} (プール)"
        else:
            out = f"{out_addr}{out_suffix}"
        rows.append((NAT_TYPE_LABELS[r.type], NAT_DIRECTIONS[r.type], inside, out))
    return rows


# D2/Mermaid は凍結 (ADR-0010)。内蔵SVGで後から足した表現はここで落として従来どおりに描く
SVG_ONLY_EDGE_TYPES = ("static",)


def frozen_view(graph: RenderGraph) -> RenderGraph:
    """D2/Mermaid 向けに、内蔵SVG専用の表現を除いたグラフを返す。"""
    edges = [e for e in graph.edges if e.type not in SVG_ONLY_EDGE_TYPES]
    # 回線に帯で重ねたネイバー関係は、従来どおりピアリングの線で描く
    edges = [replace(e, type="peering", label=e.peer_label, domain=None, peer_label=None)
             if e.peer_label is not None or (e.domain or "").startswith("~peer:") else e
             for e in edges]
    domains = {d: n for d, n in graph.domains.items() if not d.startswith("~peer:")}
    used = {n for e in edges for n in (e.src, e.dst)}
    only_svg = {n for e in graph.edges if e.type in SVG_ONLY_EDGE_TYPES
                for n in (e.src, e.dst)} - used
    nodes = [n for n in graph.nodes if not (n.kind == "cloud" and n.id in only_svg)]
    nodes = [replace(n, label="\n".join(n.label.split("\n")[:-n.svg_only_lines]), svg_only_lines=0)
             if n.svg_only_lines else n for n in nodes]
    nodes = [replace(n, nat_ifs={}, nat_table=[]) if n.nat_ifs or n.nat_table else n for n in nodes]
    # GW 冗長の仮想ゲートウェイ (内蔵SVGのみ) は畳み、GW からセグメントへ直接つなぐ (従来の描き方)
    vip_to_seg = {e.src: e.dst for e in edges if e.src.startswith("vip__")}
    if vip_to_seg:
        edges = [replace(e, dst=vip_to_seg[e.dst], src_note=None) if e.dst in vip_to_seg else e
                 for e in edges if e.src not in vip_to_seg]
        nodes = [n for n in nodes if n.kind != "vip"]
    # 障害の機器・網につながる線は従来どおり障害の線として描く
    edges = [replace(e, emphasis="failed") if e.emphasis == "affected" else e for e in edges]
    return replace(graph, edges=edges, nodes=nodes, failure_points=[], domains=domains)


def _circuit_between(doc: Document, a: str, a_if: Optional[str],
                     b: str, b_if: Optional[str]) -> Optional[str]:
    """2台の機器を直接結ぶ回線 (網を通らない専用線等) の表示名。IF が分かっていれば IF も合わせる。"""
    for link in doc.links:
        if link.type != "wan-circuit":
            continue
        eps = dict(parse_endpoint(ep) for ep in link.endpoints)
        if set(eps) != {a, b} or len(eps) != 2:
            continue
        if (a_if and eps[a] and eps[a] != a_if) or (b_if and eps[b] and eps[b] != b_if):
            continue
        circuit = next((c for c in doc.circuits if c.id == link.circuit), None)
        return _circuit_label(circuit) if circuit else (link.circuit or link.description or "回線")
    return None


def _infer_logical_if(doc: Document, dev: str, other: Optional[str],
                      via: Optional[str]) -> Optional[str]:
    """logical の端点 IF を、同じ2点 (via があれば機器と網) を結ぶ回線・配線から求める。"""
    target = via or other
    for link in doc.links:
        if link.type not in ("wan-circuit", "lan-cable", "wireless"):
            continue
        eps = [parse_endpoint(ep) for ep in link.endpoints]
        ids = [n for n, _ in eps]
        if dev in ids and target in ids:
            return next(i for n, i in eps if n == dev)
    return None


def _drop_logical_under_circuits(graph: RenderGraph) -> None:
    """L3 のつながりの線 (logical) を回線と重ねて描かない。

    回線と同じ図で、同じ2点を結ぶ回線があれば L3 のつながりは回線が示すので
    logical の線は消す (ネイバー関係はピアリングの線が示す)。
    """
    circuit_pairs = {frozenset((e.src, e.dst)) for e in graph.edges if e.type == "wan-circuit"}
    if circuit_pairs:
        graph.edges = [e for e in graph.edges
                       if not (e.type == "logical" and frozenset((e.src, e.dst)) in circuit_pairs)]


def _ride_tunnels_on_circuits(graph: RenderGraph) -> None:
    """回線と同じ図に出るトンネルは、別の線にせず回線を包む「管」として描く。

    トンネルは回線の上を通る論理的な通り道で、別の物理経路ではない。via で
    雲に分割したトンネルの片側 (機器/拠点 – 雲) と同じ2点を結ぶ wan-circuit が
    あれば、その回線エッジに tunnels として載せ、トンネル側のエッジは消す。
    終端側に自社で契約した回線が無い区間 (例: AWS など、事業者自身の設備で
    インターネットにつながる終端) は、管だけを雲から終端まで描く。回線が YAML に
    無いことは実回線が無いことを意味しないため、トンネルの到達先は省かない。
    トンネル名は線の横に書かず、両端の名前を添えて凡例にまとめる (回線ラベルとの
    混在を避ける)。回線が1本も無い図 (論理構成図) では何もしない。
    """
    circuits: dict[frozenset[str], list[RenderEdge]] = {}
    for edge in graph.edges:
        if edge.type == "wan-circuit":
            circuits.setdefault(frozenset((edge.src, edge.dst)), []).append(edge)
    if not circuits:
        return
    node_by_id = {n.id: n for n in graph.nodes}
    cloud_ids = {n.id for n in graph.nodes if n.kind == "cloud"}
    ends: dict[str, list[str]] = {}
    encaps: dict[str, tuple[str, ...]] = {}
    lone: list[RenderEdge] = []
    kept: list[RenderEdge] = []
    for edge in graph.edges:
        if edge.type != "tunnel":
            kept.append(edge)
            continue
        name = edge.label or "トンネル"
        encaps.setdefault(name, edge.encap)
        for nid in (edge.src, edge.dst):
            if nid not in cloud_ids and nid in node_by_id:
                label = node_by_id[nid].label.split("\n")[0]
                if label not in ends.setdefault(name, []):
                    ends[name].append(label)
        carrier = circuits.get(frozenset((edge.src, edge.dst)))
        if carrier:
            if name not in carrier[0].tunnels:
                carrier[0].tunnels.append(name)
                if len(carrier[0].tunnels) == 1:
                    carrier[0].encap = edge.encap
                elif carrier[0].encap != edge.encap:
                    carrier[0].encap = ()  # 種類の違うトンネルが同じ回線を通るときは種類を描き分けない
            continue
        edge.label = None  # 名前は凡例で示す
        edge.tunnels = [name]
        lone.append(edge)
    graph.edges = kept + lone
    for name, names in ends.items():
        graph.tunnels.append(f"{name}：{' ⇄ '.join(names)}" if len(names) >= 2 else name)
        graph.tunnel_encaps.append(encaps.get(name, ()))


def _dedupe_duplicate_edges(graph: RenderGraph) -> None:
    """viaで雲越えに分割した際、複数の別リンクが同じ雲側スタブに収束すると
    見た目上完全に同一なエッジが重複して描かれる (例: 同じ雲を経由する複数の
    BGPピアは、雲から見て手前側では同じ1本の線のはずが、リンクごとに別
    エッジとして生成されるため2本重なって描かれる)。lan-cableはLAG本数を
    ×N表示する_bundle_parallel_cablesに任せ、それ以外の型で見た目上完全に
    区別できないエッジは1本に統合する。
    """
    seen: dict[tuple, RenderEdge] = {}
    deduped: list[RenderEdge] = []
    for edge in graph.edges:
        if edge.type == "lan-cable":
            deduped.append(edge)
            continue
        key = (frozenset((edge.src, edge.dst)), edge.type, edge.label, edge.domain,
              edge.continuation, edge.src_label, edge.dst_label, edge.circuit, edge.encap)
        if key in seen:
            seen[key].tunnel_ends.extend(edge.tunnel_ends)
            continue
        seen[key] = edge
        deduped.append(edge)
    graph.edges = deduped


def _bundle_parallel_cables(graph: RenderGraph) -> None:
    """同一機器ペア間の平行な構内配線 (LAG等) を1本に束ね「×N」表示にする。

    メンバー個別のIF対応は表 (接続一覧) が持つため、図では本数情報に集約する。
    """
    seen: dict[frozenset[str], RenderEdge] = {}
    bundled: list[RenderEdge] = []
    counts: dict[frozenset[str], int] = {}
    ports: dict[frozenset[str], dict[str, list[Optional[str]]]] = {}
    lag_first: dict[tuple, RenderEdge] = {}
    for edge in graph.edges:
        if edge.type != "lan-cable":
            bundled.append(edge)
            continue
        if edge.lag:
            # LAG メンバーは束ねずに本数分描く。LAG 表記 (楕円) は Po 名と本数だけを持ち、
            # 速度・媒体は通常の線ラベルとして代表1本にだけ付ける (同じ内容の繰り返しを避ける)
            lkey = (frozenset((edge.src, edge.dst)), edge.lag)
            first = lag_first.setdefault(lkey, edge)
            if first is not edge and first.label == edge.label:
                edge.label = None
            if first is not edge and first.vlan_note == edge.vlan_note:
                edge.vlan_note = None  # VLAN は Port-channel の設定なので代表1本にだけ書く
            bundled.append(edge)
            continue
        key = frozenset((edge.src, edge.dst))
        if key in seen and (seen[key].label, seen[key].vlan_note) != (edge.label, edge.vlan_note):
            bundled.append(edge)  # 説明の異なる平行配線は別々の線として描く
            continue
        ports.setdefault(key, {edge.src: [], edge.dst: []})
        ports[key][edge.src].append(edge.src_label)
        ports[key][edge.dst].append(edge.dst_label)
        if key in seen:
            counts[key] = counts.get(key, 1) + 1
        else:
            seen[key] = edge
            bundled.append(edge)
    for key, n in counts.items():  # n は束ねた総本数
        edge = seen[key]
        edge.label = f"×{n}" + (f" {edge.label}" if edge.label else "")
        # 束ねたメンバーのIF名は端点ごとに列挙する (例: Gi0/23,24)。欠けがあれば表に委ねる
        edge.src_label = _join_ports(ports[key][edge.src])
        edge.dst_label = _join_ports(ports[key][edge.dst])
    graph.edges = bundled


def _join_ports(names: list[Optional[str]]) -> Optional[str]:
    """['Gi0/23', 'Gi0/24'] -> 'Gi0/23,24' のように共通接頭辞を省いて列挙する。"""
    if not names or any(n is None for n in names):
        return None
    first = names[0]
    head = first.rsplit("/", 1)[0] + "/" if "/" in first else None
    out = [first]
    for n in names[1:]:
        out.append(n[len(head):] if head and n.startswith(head) else n)
    return ",".join(out)


def tier_rows(doc: Document, view: View, graph: RenderGraph) -> tuple[list[list[str]], list[str]]:
    """views[].tiers を、図に出る拠点とノードの段にする。(段, tiers に書かれていない拠点・網の ID) を返す。

    範囲外の対向機器は、その機器の拠点と同じ段に置く。書かれていないものは一番下の段に足す。"""
    site_of = {d.id: d.site for d in doc.devices}
    drawn: dict[str, tuple[str, str]] = {}  # 段に置くもの -> (種類, 拠点か網の ID)
    for n in graph.nodes:
        if n.kind == "cloud":
            drawn[n.id] = ("cloud", n.id.removeprefix("cloud__"))
        elif n.site:
            drawn[n.site] = ("site", n.site)
        elif n.id in site_of:
            drawn[n.id] = ("site", site_of[n.id])
        else:
            drawn[n.id] = ("site", n.id.removeprefix("site__"))
    site_ids = {s.id for s in doc.sites}
    rows = [[key for ref in tier for key, (kind, origin) in drawn.items()
             if origin == ref and kind == ("site" if ref in site_ids else "cloud")]
            for tier in view.tiers or []]
    placed = {key for row in rows for key in row}
    rest = [key for key in drawn if key not in placed]
    if rest and rows:
        rows[-1] += rest
    return [row for row in rows if row], list(dict.fromkeys(drawn[key][1] for key in rest))


def _orient_edges(doc: Document, graph: RenderGraph) -> None:
    """全エッジを「WAN側 → LAN側」の順に揃える。

    ELK (layered) は無向エッジでも記述順 (source→target) をランク方向として
    使うことを実測で確認済み (ADR-0005)。クラウドを起点にマルチソースBFSで
    各ノードのWAN距離を求め、エッジの端点を距離の小さい側→大きい側に並べる。
    これと direction: down の組み合わせで「WANが上・LANが下へ降りる」層構造が
    tier 指定なしで保証される。
    """
    # 起点は2段シード: クラウド=距離0、WAN境界機器=距離1。
    # クラウドのみだと、WAN回線を表示しない論理ビューで冗長側ルーターが
    # 「下流」と誤認され最下段に落ちる。同格にすると物理図で雲が上に固定されない
    node_ids = {n.id for n in graph.nodes}
    clouds = sorted(n.id for n in graph.nodes if n.kind == "cloud")
    wan_devices: set[str] = set()
    for link in doc.links:
        if link.type == "wan-circuit":
            for ep in link.endpoints:
                ep_node, _ = parse_endpoint(ep)
                wan_devices.add(ep_node)
    wan_seeds = sorted((wan_devices & node_ids) - set(clouds))
    if not clouds and not wan_seeds:
        return

    adjacency: dict[str, set[str]] = defaultdict(set)
    for edge in graph.edges:
        if edge.type in ("peering", "static"):
            continue  # ネイバー関係・静的経路は上下の段の決め手にしない
        adjacency[edge.src].add(edge.dst)
        adjacency[edge.dst].add(edge.src)

    dist: dict[str, int] = {c: 0 for c in clouds}
    for w in wan_seeds:
        dist.setdefault(w, 1)
    queue = deque(clouds + [w for w in wan_seeds if dist[w] == 1])
    while queue:
        current = queue.popleft()
        for neighbor in adjacency[current]:
            if neighbor not in dist:
                dist[neighbor] = dist[current] + 1
                queue.append(neighbor)

    unreachable = float("inf")
    for edge in graph.edges:
        if edge.type == "static":
            continue  # 静的経路は向き (機器→ネクストホップ) に意味があるので入れ替えない
        if dist.get(edge.src, unreachable) > dist.get(edge.dst, unreachable):
            edge.src, edge.dst = edge.dst, edge.src
            edge.src_label, edge.dst_label = edge.dst_label, edge.src_label


_SEQ_MARKS = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"


def _seq_mark(index: int) -> str:
    return _SEQ_MARKS[index] if index < len(_SEQ_MARKS) else f"({index + 1})"


def _resolve_path_view(doc: Document, view: View) -> RenderGraph:
    """経路ビュー: トポロジ図の上に経路ハイライトを重ねる。

    - 経路上のノード/エッジ: 通常表示 + 赤太線・ホップ番号・注記
    - fallback_of の経路 (無効化された正常経路): 灰破線
    - failure のコンポーネント: 赤✕ (回線なら該当エッジを赤破線)
    - それ以外: 淡色化
    """
    path = next(p for p in doc.paths if p.id == view.path)
    fallback = next((p for p in doc.paths if p.id == path.fallback_of), None)

    device_by_id = {d.id: d for d in doc.devices}
    hop_nodes: list[str] = [h.node for h in path.hops]
    all_path_nodes = set(hop_nodes) | ({h.node for h in fallback.hops} if fallback else set())

    # 経路・障害に関係する拠点だけを描く (無関係拠点のノイズを避ける)
    involved_sites = {device_by_id[n].site for n in all_path_nodes if n in device_by_id}
    involved_sites |= {device_by_id[c].site for c in path.failure if c in device_by_id}

    base_view = View(
        id=view.id, title=view.title,
        layers=["lan-cable", "wireless", "wan-circuit", "logical", "tunnel"],
        include_sites=sorted(involved_sites) or None)
    graph = _resolve_topology_view(doc, base_view)
    graph.title = view.title
    # 経路図では経路を主役にするため、機器単位のドメインの囲みは描かない
    graph.domain_members = {}
    graph.domain_ifs = {}
    used = {e.domain for e in graph.edges if e.domain}
    graph.domains = {d: n for d, n in graph.domains.items() if d in used}

    # --- ノードの強調/淡色化 ---
    failed_nodes = set(path.failure)
    for node in graph.nodes:
        if node.id in failed_nodes:
            node.emphasis = "failed"
        elif node.emphasis == "failed":
            pass  # status: down の機器・網 (経路の前提でなくても障害として残す)
        elif node.id not in all_path_nodes:
            node.emphasis = "dim"

    # --- エッジ索引 (無向) ---
    edges_by_pair: dict[frozenset[str], list[RenderEdge]] = {}
    for edge in graph.edges:
        edges_by_pair.setdefault(frozenset((edge.src, edge.dst)), []).append(edge)

    def _mark_pair(a: str, b: str, emphasis: str) -> Optional[RenderEdge]:
        for candidate in edges_by_pair.get(frozenset((a, b)), []):
            if candidate.emphasis is None:
                candidate.emphasis = emphasis
                return candidate
        return None

    # --- 障害回線は赤破線 + ✕印、障害ノードにつながる線は赤破線だけ (✕印は障害ポイントにだけ) ---
    failed_circuits = {c for c in path.failure}
    for edge in graph.edges:
        if edge.circuit is not None and edge.circuit in failed_circuits:
            edge.emphasis = "failed"
        elif failed_nodes and (edge.src in failed_nodes or edge.dst in failed_nodes):
            edge.emphasis = "affected"

    # --- fallback (無効化された正常経路) を灰破線に ---
    if fallback is not None:
        for prev, nxt in zip(fallback.hops, fallback.hops[1:]):
            _mark_pair(prev.node, nxt.node, "disabled")

    # --- 経路本体を強調 (向き・ホップ番号・注記付き) ---
    for i, (prev, nxt) in enumerate(zip(path.hops, path.hops[1:])):
        edge = None
        for candidate in edges_by_pair.get(frozenset((prev.node, nxt.node)), []):
            if candidate.emphasis in (None, "failed", "affected", "disabled"):
                edge = candidate
                break
        if edge is None:
            continue  # バリデータが隣接性を保証するため通常到達しない
        edge.emphasis = "path"
        edge.seq = i + 1
        edge.directed = True
        # src/dst は常にレイアウトの向き付け (ADR-0005) 通りに維持する。
        # ホップ進行方向に合わせて src/dst を入れ替えると、D2/Mermaid/内蔵SVG いずれも
        # 記述順をランク(階層位置)に使うため、経路ごとに階層が変わり正常時/障害時で
        # 拠点・クラウドの位置がズレる原因になっていた。進行方向が dst→src のホップは
        # 線の向きはそのままで矢印だけを src 側に付ける。
        edge.reverse_arrow = edge.src == nxt.node and edge.dst == prev.node
        annotation = " ".join(x for x in (nxt.protocol, nxt.note) if x)
        edge.label = f"{_seq_mark(i)} {annotation}".strip()

    # --- 残りのエッジは淡色化 ---
    for edge in graph.edges:
        if edge.emphasis is None:
            edge.emphasis = "dim"
    return graph
