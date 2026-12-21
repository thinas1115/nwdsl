"""設計書向け Markdown 表の生成。

すべての表はトポロジ定義から導出する。特に「接続先」「収容拠点」の列は
links から逆引きしており、図と表の不整合が構造的に起きないことの実証部分。
"""

from __future__ import annotations

from .model import Document, PHYSICAL_LINK_TYPES, parse_endpoint, vlan_label, encap_name

_ROLE_LABELS = {
    "router": "ルーター",
    "l3switch": "L3スイッチ",
    "l2switch": "L2スイッチ",
    "firewall": "ファイアウォール",
    "loadbalancer": "ロードバランサ",
    "wlc": "無線LANコントローラ",
    "ap": "アクセスポイント",
    "server": "サーバー",
    "client": "クライアント端末",
    "other": "その他",
}

_LINK_TYPE_LABELS = {
    "lan-cable": "構内配線",
    "wireless": "無線接続",
    "wan-circuit": "WAN回線",
    "logical": "論理隣接",
    "tunnel": "トンネル",
}

_STATUS_LABELS = {"planned": "計画中", "active": "利用中", "decommissioned": "廃止"}


def _cell(value: object) -> str:
    if value is None or value == "":
        return "-"
    return str(value).replace("|", "\\|").replace("\n", " ")


def _table(headers: list[str], rows: list[list[object]]) -> str:
    lines = ["| " + " | ".join(headers) + " |",
             "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(_cell(v) for v in row) + " |")
    return "\n".join(lines)


def _peer_map(doc: Document) -> dict[str, list[str]]:
    """'device:if' -> 接続先表示のリスト (物理linkのみ)。"""
    peers: dict[str, list[str]] = {}
    cloud_names = {c.id: c.name for c in doc.clouds}
    for link in doc.links:
        if link.type not in PHYSICAL_LINK_TYPES:
            continue
        a, b = link.endpoints
        for me, other in ((a, b), (b, a)):
            node, ifname = parse_endpoint(me)
            if ifname is None:
                continue
            other_node, other_if = parse_endpoint(other)
            if other_node in cloud_names:
                display = cloud_names[other_node]
            else:
                display = f"{other_node} {other_if}" if other_if else other_node
            peers.setdefault(me, []).append(display)
    return peers


def sites_table(doc: Document) -> str:
    dev_count = {s.id: 0 for s in doc.sites}
    for dev in doc.devices:
        dev_count[dev.site] = dev_count.get(dev.site, 0) + 1
    rows = [[s.id, s.name, s.location, dev_count.get(s.id, 0), s.description]
            for s in doc.sites]
    return _table(["拠点ID", "拠点名", "所在地", "機器数", "備考"], rows)


def devices_table(doc: Document) -> str:
    site_names = {s.id: s.name for s in doc.sites}
    rows = [[d.id, site_names.get(d.site, d.site), _ROLE_LABELS.get(d.role, d.role),
             d.platform, d.redundancy_group, d.mgmt_ipv4, d.description]
            for d in doc.devices]
    return _table(["機器ID", "拠点", "役割", "機種", "冗長グループ", "管理IP", "備考"], rows)


def interfaces_table(doc: Document) -> str:
    peers = _peer_map(doc)
    rows = []
    for dev in doc.devices:
        for intf in dev.interfaces:
            peer = " / ".join(peers.get(f"{dev.id}:{intf.name}", []))
            rows.append([dev.id, intf.name, intf.ipv4, intf.segment, peer, intf.description])
    return _table(["機器", "インターフェース", "IPv4", "セグメント", "接続先", "説明"], rows)


def circuits_table(doc: Document) -> str:
    site_names = {s.id: s.name for s in doc.sites}
    # 回線 -> 収容先 (wan-circuit link の機器側端点) を逆引き
    landing: dict[str, list[str]] = {}
    for link in doc.links:
        if link.type != "wan-circuit" or not link.circuit:
            continue
        for ep in link.endpoints:
            node, ifname = parse_endpoint(ep)
            dev = next((d for d in doc.devices if d.id == node), None)
            if dev is not None:
                site = site_names.get(dev.site, dev.site)
                landing.setdefault(link.circuit, []).append(
                    f"{site} {dev.id}" + (f" {ifname}" if ifname else ""))
    rows = [[c.id, c.provider, c.service, c.circuit_id, c.bandwidth,
             _STATUS_LABELS.get(c.status, c.status),
             " / ".join(landing.get(c.id, [])), c.description]
            for c in doc.circuits]
    return _table(["回線ID", "事業者", "サービス", "回線番号", "帯域", "状態", "収容先", "備考"], rows)


def links_table(doc: Document) -> str:
    domain_names = {d.id: d.name for d in doc.domains}
    rows = [[_LINK_TYPE_LABELS.get(l.type, l.type), l.endpoints[0], l.endpoints[1],
             l.circuit, domain_names.get(l.domain, l.domain), l.description]
            for l in doc.links]
    headers = ["種別", "端点1", "端点2", "回線", "ドメイン", "備考"]
    if any(l.vlan for l in doc.links):  # VLAN を書いた構成だけ列を足す (既存の表は変えない)
        headers.insert(5, "VLAN")
        for row, l in zip(rows, doc.links):
            row.insert(5, vlan_label(l.vlan) if l.vlan else None)
    if any(l.encap for l in doc.links):  # トンネルの種類を書いた構成だけ列を足す
        headers.insert(4, "カプセル化")
        for row, l in zip(rows, doc.links):
            row.insert(4, encap_name(l.encap) if l.encap else None)
    return _table(headers, rows)


def segments_table(doc: Document) -> str:
    site_names = {s.id: s.name for s in doc.sites}
    # セグメントのGW候補: そのセグメントを参照するIF
    gw: dict[str, list[str]] = {}
    for dev in doc.devices:
        for intf in dev.interfaces:
            if intf.segment:
                gw.setdefault(intf.segment, []).append(
                    f"{dev.id} {intf.name}" + (f" ({intf.ipv4})" if intf.ipv4 else ""))
    rows = [[s.id, site_names.get(s.site, s.site), s.vlan, s.ipv4, s.name,
             " / ".join(gw.get(s.id, [])), s.description]
            for s in doc.segments]
    return _table(["セグメントID", "拠点", "VLAN", "ネットワーク", "名称", "ゲートウェイ", "備考"], rows)


def static_routes_table(doc: Document) -> str:
    from .graph import resolve_next_hop
    rows = []
    for dev in doc.devices:
        for r in dev.static_routes:
            _, target, out_if = resolve_next_hop(doc, dev, r)
            rows.append([dev.id, r.prefix, r.next_hop, out_if, target, r.distance, r.description])
    return _table(["機器", "宛先", "ネクストホップ", "出力IF", "行き先", "AD", "説明"], rows)


def fhrp_table(doc: Document) -> str:
    rows = []
    for dev in doc.devices:
        for i in dev.interfaces:
            if i.fhrp:
                f = i.fhrp
                rows.append([i.segment, f.vip, f.protocol.upper(), f.group, dev.id, i.name,
                             i.ipv4, f.role.capitalize(), f.priority])
    rows.sort(key=lambda r: (str(r[0]), str(r[1]), r[7] != "Active"))
    return _table(["セグメント", "仮想IP", "プロトコル", "グループ", "機器", "IF", "実IP",
                   "役割", "プライオリティ"], rows)


def nat_table(doc: Document) -> str:
    from .graph import nat_table_rows
    rows = []
    for dev in doc.devices:
        for (kind, direction, inside, out), r in zip(nat_table_rows(dev), dev.nat_rules):
            rows.append([dev.id, kind, direction, inside, out, r.description])
    return _table(["機器", "種別", "向き", "内部 (inside)", "外部 (outside)", "説明"], rows)


def failure_points_table(doc: Document) -> str:
    from .graph import RenderGraph, failure_point_marks
    marks = failure_point_marks(doc, RenderGraph(title=""))
    rows = [[m.no, m.kind, m.target, m.event, m.impact, fp.description]
            for m, fp in zip(marks, doc.failure_points)]
    return _table(["No.", "種別", "対象", "想定事象", "影響", "補足"], rows)


_SECTIONS = [
    ("sites", "拠点一覧", sites_table),
    ("devices", "機器一覧", devices_table),
    ("interfaces", "インターフェース一覧", interfaces_table),
    ("circuits", "回線一覧", circuits_table),
    ("links", "接続一覧", links_table),
    ("segments", "セグメント一覧", segments_table),
    ("routes", "静的経路一覧", static_routes_table),
    ("fhrp", "ゲートウェイ冗長一覧", fhrp_table),
    ("nat", "NAT 変換一覧", nat_table),
    ("failure-points", "障害ポイント一覧", failure_points_table),
]

SECTION_IDS = [s[0] for s in _SECTIONS]


def render_tables(doc: Document, sections: list[str] | None = None) -> str:
    """指定セクション (省略時は全部) の Markdown を返す。"""
    selected = sections or SECTION_IDS
    parts = [f"# {doc.network.name} 構成表"]
    if doc.network.description:
        parts.append(doc.network.description)
    for sec_id, title, fn in _SECTIONS:
        if sec_id == "routes" and not sections and not any(d.static_routes for d in doc.devices):
            continue  # 静的経路の無い構成では既定の出力に空の表を出さない
        if sec_id == "fhrp" and not sections and not any(
                i.fhrp for d in doc.devices for i in d.interfaces):
            continue
        if sec_id == "nat" and not sections and not any(d.nat_rules for d in doc.devices):
            continue
        if sec_id == "failure-points" and not sections and not doc.failure_points:
            continue
        if sec_id in selected:
            parts.append(f"## {title}\n\n{fn(doc)}")
    return "\n\n".join(parts) + "\n"
