"""意味的整合性の検査。

構文 (型・必須フィールド) は model.py の pydantic が保証するため、
ここでは ID 参照の整合性と link type ごとの制約を検査する。
検査結果は Issue のリストで返し、error が1件でもあれば不合格。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Optional, Literal

from .model import Document, Link, PHYSICAL_LINK_TYPES, parse_endpoint


@dataclass(frozen=True)
class Issue:
    level: Literal["error", "warning"]
    code: str
    message: str

    def __str__(self) -> str:
        mark = "ERROR" if self.level == "error" else "WARN "
        return f"[{mark}] {self.code}: {self.message}"


def _link_label(index: int, link: Link) -> str:
    name = link.id or f"links[{index}]"
    return f"{name} ({link.endpoints[0]} -- {link.endpoints[1]})"


def _check_duplicates(issues: list[Issue], ids: list[str], kind: str) -> None:
    for dup, n in Counter(ids).items():
        if n > 1:
            issues.append(Issue("error", "dup.id", f"{kind} の id '{dup}' が{n}回定義されています"))


def validate_document(doc: Document) -> list[Issue]:
    issues: list[Issue] = []

    site_ids = {s.id for s in doc.sites}
    device_by_id = {d.id: d for d in doc.devices}
    cloud_ids = {c.id for c in doc.clouds}
    circuit_by_id = {c.id: c for c in doc.circuits}
    segment_ids = {s.id for s in doc.segments}

    # ---- ID 重複 ----
    _check_duplicates(issues, [s.id for s in doc.sites], "sites")
    _check_duplicates(issues, [c.id for c in doc.circuits], "circuits")
    _check_duplicates(issues, [s.id for s in doc.segments], "segments")
    _check_duplicates(issues, [v.id for v in doc.views], "views")
    # devices と clouds は link 端点の名前空間を共有するため、まとめて一意
    _check_duplicates(issues, [d.id for d in doc.devices] + [c.id for c in doc.clouds],
                      "devices/clouds")
    link_ids = [l.id for l in doc.links if l.id is not None]
    _check_duplicates(issues, link_ids, "links")

    # ---- devices ----
    for dev in doc.devices:
        if dev.site not in site_ids:
            issues.append(Issue("error", "ref.site",
                                f"device '{dev.id}' の site '{dev.site}' が sites に存在しません"))
        for name, n in Counter(i.name for i in dev.interfaces).items():
            if n > 1:
                issues.append(Issue("error", "dup.interface",
                                    f"device '{dev.id}' の interface '{name}' が{n}回定義されています"))
        for intf in dev.interfaces:
            if intf.zone is not None and intf.zone not in {z.id for z in doc.zones}:
                issues.append(Issue("error", "ref.zone",
                                    f"device '{dev.id}' interface '{intf.name}' の zone "
                                    f"'{intf.zone}' が zones に存在しません"))
            if intf.segment is not None and intf.segment not in segment_ids:
                issues.append(Issue("error", "ref.segment",
                                    f"device '{dev.id}' interface '{intf.name}' の segment "
                                    f"'{intf.segment}' が segments に存在しません"))

    # ---- segments ----
    for seg in doc.segments:
        if seg.site not in site_ids:
            issues.append(Issue("error", "ref.site",
                                f"segment '{seg.id}' の site '{seg.site}' が sites に存在しません"))

    # ---- links ----
    used_ports: Counter[str] = Counter()  # 物理linkでのIF使用回数
    used_circuits: Counter[str] = Counter()

    for i, link in enumerate(doc.links):
        label = _link_label(i, link)
        endpoint_sites: list[str] = []
        endpoint_kinds: list[str] = []  # "interface" | "device" | "cloud"

        for ep in link.endpoints:
            node, ifname = parse_endpoint(ep)
            if node in device_by_id:
                dev = device_by_id[node]
                endpoint_sites.append(dev.site)
                if ifname is not None:
                    endpoint_kinds.append("interface")
                    if ifname not in {x.name for x in dev.interfaces}:
                        issues.append(Issue("error", "ref.interface",
                                            f"link {label}: device '{node}' に interface "
                                            f"'{ifname}' が宣言されていません"))
                else:
                    endpoint_kinds.append("device")
            elif node in cloud_ids:
                endpoint_kinds.append("cloud")
                if ifname is not None:
                    issues.append(Issue("error", "endpoint.cloud-interface",
                                        f"link {label}: cloud '{node}' にインターフェース指定はできません"))
            else:
                endpoint_kinds.append("unknown")
                issues.append(Issue("error", "ref.endpoint",
                                    f"link {label}: 端点 '{node}' が devices/clouds に存在しません"))

        # --- type 別の制約 ---
        if link.type != "lan-cable" and (link.speed or link.media or link.lag):
            issues.append(Issue("error", "link.phys-attr-forbidden",
                                f"link {label}: speed / media / lag は lan-cable のみ指定できます "
                                "(wan-circuit の帯域は circuits[].bandwidth に書く)"))
        if link.type != "lan-cable" and link.vlan is not None:
            issues.append(Issue("error", "link.vlan-forbidden",
                                f"link {label}: vlan (access / trunk) は lan-cable のみ指定できます"))
        if link.type == "lan-cable":
            if link.circuit is not None:
                issues.append(Issue("error", "link.circuit-forbidden",
                                    f"link {label}: lan-cable に circuit は指定できません"))
            if "cloud" in endpoint_kinds:
                issues.append(Issue("error", "link.lan-endpoint",
                                    f"link {label}: lan-cable の端点に cloud は指定できません"))
            elif "device" in endpoint_kinds:
                issues.append(Issue("error", "link.lan-endpoint",
                                    f"link {label}: lan-cable の端点は 'device:interface' 形式で指定してください"))
            elif len(set(endpoint_sites)) > 1:
                issues.append(Issue("error", "link.lan-cross-site",
                                    f"link {label}: lan-cable が異なる拠点をまたいでいます "
                                    f"({' / '.join(endpoint_sites)})。拠点間は wan-circuit 等を使用してください"))

        elif link.type == "wireless":
            if link.circuit is not None:
                issues.append(Issue("error", "link.circuit-forbidden",
                                    f"link {label}: wireless に circuit は指定できません"))
            if "cloud" in endpoint_kinds or "device" in endpoint_kinds:
                issues.append(Issue("error", "link.wireless-endpoint",
                                    f"link {label}: wireless の端点は 'device:interface' 形式で指定してください"))
            elif len(set(endpoint_sites)) > 1:
                issues.append(Issue("error", "link.wireless-cross-site",
                                    f"link {label}: wireless が異なる拠点をまたいでいます"))

        elif link.type == "wan-circuit":
            if link.circuit is None:
                issues.append(Issue("error", "link.circuit-required",
                                    f"link {label}: wan-circuit には circuit (回線契約ID) が必須です"))
            elif link.circuit not in circuit_by_id:
                issues.append(Issue("error", "ref.circuit",
                                    f"link {label}: circuit '{link.circuit}' が circuits に存在しません"))
            else:
                used_circuits[link.circuit] += 1
                if circuit_by_id[link.circuit].status == "decommissioned":
                    issues.append(Issue("warning", "circuit.decommissioned",
                                        f"link {label}: 廃止済み回線 '{link.circuit}' を参照しています"))
            if "device" in endpoint_kinds:
                issues.append(Issue("error", "link.wan-endpoint",
                                    f"link {label}: wan-circuit の機器側端点は 'device:interface' 形式で指定してください"))
            if endpoint_kinds.count("cloud") == 0 and len(set(endpoint_sites)) == 1 and "unknown" not in endpoint_kinds:
                issues.append(Issue("error", "link.wan-same-site",
                                    f"link {label}: wan-circuit の両端が同一拠点です。構内配線は lan-cable を使用してください"))
            if endpoint_kinds.count("cloud") == 2:
                issues.append(Issue("error", "link.wan-endpoint",
                                    f"link {label}: wan-circuit の両端を cloud にはできません"))

        else:  # logical / tunnel
            if link.circuit is not None:
                issues.append(Issue("error", "link.circuit-forbidden",
                                    f"link {label}: {link.type} に circuit は指定できません "
                                    f"(回線はアクセス回線側の wan-circuit link で表現します)"))
            if link.type == "tunnel" and not link.encap:
                issues.append(Issue("error", "link.encap-required",
                                    f"link {label}: tunnel には encap (gre / ipsec / l2tp / l2tpv3 / pptp / l2f) "
                                    f"を書いてください (図の管の描き分けに使います)"))
            if "cloud" in endpoint_kinds:
                issues.append(Issue("error", "link.overlay-endpoint",
                                    f"link {label}: {link.type} の端点に cloud は指定できません"))

        if link.via is not None:
            if link.type not in ("logical", "tunnel"):
                issues.append(Issue("error", "link.via-forbidden",
                                    f"link {label}: via は logical/tunnel でのみ指定できます"))
            elif link.via not in cloud_ids:
                issues.append(Issue("error", "ref.via",
                                    f"link {label}: via '{link.via}' が clouds に存在しません"))

        # --- 物理ポートの二重使用 ---
        if link.type in PHYSICAL_LINK_TYPES:
            for ep in link.endpoints:
                node, ifname = parse_endpoint(ep)
                if node in device_by_id and ifname is not None:
                    used_ports[ep] += 1

    for port, n in used_ports.items():
        if n > 1:
            issues.append(Issue("error", "link.port-reuse",
                                f"物理ポート '{port}' が{n}本の物理接続 (lan-cable/wan-circuit) で使用されています"))

    # ---- circuits の使用状況 ----
    for cct in doc.circuits:
        n = used_circuits.get(cct.id, 0)
        if n == 0 and cct.status == "active":
            issues.append(Issue("warning", "circuit.unused",
                                f"circuit '{cct.id}' はどの link からも参照されていません"))
        elif n > 1:
            issues.append(Issue("error", "circuit.multi-use",
                                f"circuit '{cct.id}' が{n}本の link から参照されています "
                                f"(1契約=1結線。複数回線は circuits を分けてください)"))

    # ---- domains ----
    _check_duplicates(issues, [d.id for d in doc.domains], "domains")
    domain_ids = {d.id for d in doc.domains}
    member_ids = {d.id for d in doc.devices} | {c.id for c in doc.clouds}
    for dom in doc.domains:
        for m in dom.members:
            m_node, m_if = parse_endpoint(m)
            if m_if is not None and m_node in device_by_id:
                if m_if not in {i.name for i in device_by_id[m_node].interfaces}:
                    issues.append(Issue("error", "ref.domain-member",
                                        f"domain '{dom.id}': members の '{m}' の IF が "
                                        f"{m_node} の interfaces に存在しません"))
                continue
            if m not in member_ids:
                issues.append(Issue("error", "ref.domain-member",
                                    f"domain '{dom.id}': members の '{m}' が devices / clouds に"
                                    f"存在しません"))
    for i, link in enumerate(doc.links):
        if link.domain is not None and link.domain not in domain_ids:
            issues.append(Issue("error", "ref.domain",
                                f"link {_link_label(i, link)}: domain '{link.domain}' が "
                                f"domains に存在しません"))

    # ---- fhrp (ゲートウェイ冗長) ----
    import ipaddress
    fhrp_groups: dict[tuple[Optional[str], str], list[tuple[str, str]]] = {}
    for dev in doc.devices:
        for intf in dev.interfaces:
            if not intf.fhrp:
                continue
            where = f"device '{dev.id}' の {intf.name}"
            if intf.ipv4 and ipaddress.ip_address(intf.fhrp.vip) not in ipaddress.ip_interface(intf.ipv4).network:
                issues.append(Issue("error", "fhrp.vip-subnet",
                                    f"{where}: 仮想IP {intf.fhrp.vip} が IF のサブネット {intf.ipv4} に含まれません"))
            if not intf.segment:
                issues.append(Issue("warning", "fhrp.no-segment",
                                    f"{where}: fhrp があるのに segment が無いため、図に仮想IPを描けません"))
            fhrp_groups.setdefault((intf.segment, intf.fhrp.vip), []).append((dev.id, intf.fhrp.role))
    for (seg, vip), members in fhrp_groups.items():
        actives = [d for d, r in members if r == "active"]
        if len(actives) != 1:
            issues.append(Issue("warning", "fhrp.active-count",
                                f"仮想IP {vip} の Active が {len(actives)} 台です (1台にしてください): "
                                + ", ".join(f"{d}={r}" for d, r in members)))

    # ---- nat ----
    for dev in doc.devices:
        outside = [i for i in dev.interfaces if i.nat == "outside"]
        if dev.nat_rules and not outside:
            issues.append(Issue("warning", "nat.no-outside",
                                f"device '{dev.id}': nat_rules があるのに nat: outside の IF がありません"))
        for r in dev.nat_rules:
            if r.type in ("static-nat", "static-napt") and "/" in r.inside and not r.inside.endswith("/32"):
                issues.append(Issue("warning", "nat.inside-not-host",
                                    f"device '{dev.id}': {r.type} の inside はアドレス1つで書いてください: {r.inside}"))

    # ---- static_routes ----
    from .graph import resolve_next_hop
    for dev in doc.devices:
        for route in dev.static_routes:
            kind, _, _ = resolve_next_hop(doc, dev, route)
            if kind is None:
                issues.append(Issue(
                    "warning", "static.next-hop-unresolved",
                    f"device '{dev.id}' の静的経路 {route.prefix} → {route.next_hop}: "
                    "ネクストホップを持つ機器も、それを含むサブネットの IF も見つからないため図に描けません"))

    # ---- paths ----
    _check_duplicates(issues, [p.id for p in doc.paths], "paths")
    path_ids = {p.id for p in doc.paths}
    node_ids = set(device_by_id) | cloud_ids
    # 隣接判定用: 全link (全type) のノードペア
    adjacent: set[frozenset[str]] = set()
    for link in doc.links:
        a, _ = parse_endpoint(link.endpoints[0])
        b, _ = parse_endpoint(link.endpoints[1])
        if link.via:
            # via で網を経由する場合、実際の描画は a--via--b の2区間になるため
            # ホップ隣接もその2区間で判定する (a--b の直接隣接ではない)
            adjacent.add(frozenset((a, link.via)))
            adjacent.add(frozenset((link.via, b)))
        else:
            adjacent.add(frozenset((a, b)))

    for path in doc.paths:
        for hop in path.hops:
            if hop.node not in node_ids:
                issues.append(Issue("error", "ref.path-node",
                                    f"path '{path.id}' のホップ '{hop.node}' が devices/clouds に存在しません"))
        for prev, nxt in zip(path.hops, path.hops[1:]):
            pair = frozenset((prev.node, nxt.node))
            if prev.node == nxt.node:
                issues.append(Issue("error", "path.hop-duplicate",
                                    f"path '{path.id}': 連続ホップが同一ノードです ({prev.node})"))
            elif prev.node in node_ids and nxt.node in node_ids and pair not in adjacent:
                issues.append(Issue("error", "path.hop-not-adjacent",
                                    f"path '{path.id}': '{prev.node}' と '{nxt.node}' を直接結ぶ link がありません"))
        for comp in path.failure:
            if comp not in node_ids and comp not in circuit_by_id:
                issues.append(Issue("error", "ref.path-failure",
                                    f"path '{path.id}' の failure '{comp}' が devices/clouds/circuits に存在しません"))
        if path.fallback_of is not None:
            if path.fallback_of not in path_ids:
                issues.append(Issue("error", "ref.path-fallback",
                                    f"path '{path.id}' の fallback_of '{path.fallback_of}' が paths に存在しません"))
            elif path.fallback_of == path.id:
                issues.append(Issue("error", "ref.path-fallback",
                                    f"path '{path.id}' の fallback_of が自分自身を指しています"))

    # ---- failure_points ----
    _check_duplicates(issues, [f.id for f in doc.failure_points], "failure_points")
    link_ids = {l.id for l in doc.links if l.id}
    for fp in doc.failure_points:
        if fp.target not in node_ids and fp.target not in circuit_by_id and fp.target not in link_ids:
            issues.append(Issue("error", "ref.failure-point-target",
                                f"failure_points '{fp.id}' の target '{fp.target}' が "
                                f"devices/clouds/circuits/links に存在しません"))
    if any(v.show_failure_points for v in doc.views) and not doc.failure_points:
        issues.append(Issue("warning", "view.failure-points-empty",
                            "show_failure_points のビューがありますが failure_points がありません"))

    # ---- views ----
    for view in doc.views:
        for attr in ("include_sites", "exclude_sites"):
            targets = getattr(view, attr) or []
            for sid in targets:
                if sid not in site_ids:
                    issues.append(Issue("error", "ref.view-site",
                                        f"view '{view.id}' の {attr} '{sid}' が sites に存在しません"))
        seen_tiers: set[str] = set()
        for ref in (r for tier in view.tiers or [] for r in tier):
            if ref not in site_ids and ref not in cloud_ids:
                issues.append(Issue("error", "ref.view-tier",
                                    f"view '{view.id}' の tiers '{ref}' が sites / clouds に存在しません"))
            elif ref in seen_tiers:
                issues.append(Issue("error", "view.tier-duplicate",
                                    f"view '{view.id}' の tiers に '{ref}' が 2 回書かれています"))
            seen_tiers.add(ref)
        if view.type == "path":
            if view.path is None:
                issues.append(Issue("error", "view.path-required",
                                    f"view '{view.id}': type: path には path (経路ID) が必須です"))
            elif view.path not in path_ids:
                issues.append(Issue("error", "ref.view-path",
                                    f"view '{view.id}' の path '{view.path}' が paths に存在しません"))
        elif view.path is not None:
            issues.append(Issue("error", "view.path-forbidden",
                                f"view '{view.id}': path は type: path のビューでのみ指定できます"))

    # 図に出るものは図を組み立てないと分からないので、ほかにエラーが無いときだけ調べる
    if not has_errors(issues):
        from .graph import resolve_view, tier_rows
        for view in doc.views:
            if view.tiers:
                _, rest = tier_rows(doc, view, resolve_view(doc, view))
                if rest:
                    issues.append(Issue("warning", "view.tier-missing",
                                        f"view '{view.id}' の tiers に書かれていないものがあります "
                                        f"(一番下の段に置きます): {', '.join(rest)}"))

    return issues


def has_errors(issues: list[Issue]) -> bool:
    return any(i.level == "error" for i in issues)
