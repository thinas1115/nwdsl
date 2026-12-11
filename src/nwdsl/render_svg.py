"""自前SVGレンダラ (ADR-0008)。svg_layout の座標をそのまま描くだけの薄い層。

配色・線種の意味論は render_d2 と同一。D2バイナリ不要でSVGまで到達できる。
"""

from __future__ import annotations

from .graph import with_member_edges, RenderEdge, RenderGraph, RenderNode, domain_colors
from .svg_layout import Placed, RoutedEdge, layout_view, text_w

_ROLE_FILL = {
    "router": ("#e8f0fe", "#1a56b0"), "l3switch": ("#d2e3fc", "#1a56b0"),
    "l2switch": ("#e6f4ea", "#137333"), "firewall": ("#fce8e6", "#c5221f"),
    "client": ("#fef7e0", "#b06000"),
}
_EDGE_STYLE = {
    "lan-cable": ("#4a4a4a", 2.0, None),
    "wireless": ("#5f6368", 1.6, "2 4"),
    "wan-circuit": ("#1a73e8", 3.5, None),
    "tunnel": ("#7b1fa2", 2.0, "7 4"),
    "logical": ("#188038", 2.0, "3 3"),
    "segment": ("#0f766e", 1.5, None),
}


def _esc(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _edge_attrs(edge: RenderEdge,
                dmap: dict[str, str] | None = None) -> tuple[str, float, str | None, float, bool]:
    """(色, 太さ, dasharray, opacity, animated)"""
    color, width, dash = _EDGE_STYLE.get(edge.type, ("#4a4a4a", 2.0, None))
    if dmap and edge.domain and edge.emphasis is None:
        color = dmap[edge.domain]
    opacity, animated = 1.0, False
    if edge.emphasis == "path":
        color, width, dash, animated = "#c5221f", 4.0, "10 6", True
    elif edge.emphasis == "disabled":
        color, width, dash, opacity = "#9aa0a6", 2.0, "5 5", 0.55
    elif edge.emphasis == "failed":
        color, dash, opacity = "#c5221f", "5 4", 0.55
    elif edge.emphasis == "dim":
        opacity = 0.15
    return color, width, dash, opacity, animated


def _node_svg(p: Placed) -> list[str]:
    n: RenderNode = p.node
    parts: list[str] = []
    opacity = ' opacity="0.3"' if n.emphasis == "dim" else ""
    label = n.label
    if n.kind == "cloud":
        fill, stroke, sw = "#f1f3f4", "#5f6368", 1.6
        if n.emphasis == "failed":
            fill, stroke, sw, label = "#fce8e6", "#c5221f", 3, f"✕障害\n{label}"
        parts.append(
            f'<ellipse cx="{p.cx:.1f}" cy="{p.y + p.h / 2:.1f}" rx="{p.w / 2:.1f}" '
            f'ry="{p.h / 2:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{opacity}/>')
    else:
        if n.emphasis == "failed":
            fill, stroke, sw = "#fce8e6", "#c5221f", 3.0
            label = f"✕障害\n{label}"
        elif n.kind == "segment":
            fill, stroke, sw = "#e2f5f0", "#0f766e", 1.4
        elif n.kind == "site":
            fill, stroke, sw = "#fff8e1", "#b58105", 1.4
        elif n.kind == "external-device":
            fill, stroke, sw = "#ffffff", "#9aa0a6", 1.4
        else:
            fill, stroke = _ROLE_FILL.get(n.role or "", ("#f1f3f4", "#5f6368"))
            sw = 1.4
        dash = ' stroke-dasharray="4 3"' if n.kind == "external-device" else ""
        parts.append(
            f'<rect x="{p.x:.1f}" y="{p.y:.1f}" width="{p.w:.1f}" height="{p.h:.1f}" '
            f'rx="4" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{dash}{opacity}/>')
    lines = label.split("\n")
    total = len(lines)
    y0 = p.y + p.h / 2 - (total - 1) * 8
    for i, line in enumerate(lines):
        weight = "600" if i == 0 else "400"
        parts.append(
            f'<text x="{p.cx:.1f}" y="{y0 + i * 16:.1f}" text-anchor="middle" '
            f'dominant-baseline="central" font-size="12.5" font-weight="{weight}" '
            f'fill="#1e293b"{opacity}>{_esc(line)}</text>')
    return parts


def _edge_svg(r: RoutedEdge, marker_ids: set[str],
              dmap: dict[str, str] | None = None) -> list[str]:
    color, width, dash, opacity, animated = _edge_attrs(r.edge, dmap)
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in r.points)
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
    marker = ""
    if r.edge.directed:
        mid = f"arrow-{color.lstrip('#')}"
        marker_ids.add(mid)
        marker = f' marker-end="url(#{mid})"'
    anim = ('<animate attributeName="stroke-dashoffset" from="32" to="0" '
            'dur="1.2s" repeatCount="indefinite"/>') if animated else ""
    parts = [f'<polyline points="{pts}" fill="none" stroke="{color}" '
             f'stroke-width="{width}" opacity="{opacity}"{dash_attr}{marker}>{anim}</polyline>']
    for plabel, above in ((r.src_port_label, False), (r.dst_port_label, True)):
        if plabel:
            x, y, text = plabel
            dy = -5 if above else 13
            parts.append(
                f'<text x="{x + 4:.1f}" y="{y + dy:.1f}" font-size="10.5" '
                f'font-style="italic" fill="#5f6368" opacity="{opacity}">{_esc(text)}</text>')
    if r.edge.emphasis == "failed" and len(r.points) >= 2:
        # 障害・リンクダウンの線は中点に赤✕を描く
        segs = list(zip(r.points, r.points[1:]))
        lengths = [abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in segs]
        half, acc = sum(lengths) / 2, 0.0
        for (a, b), ln in zip(segs, lengths):
            if acc + ln >= half and ln > 0:
                t = (half - acc) / ln
                mx, my = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                break
            acc += ln
        else:
            mx, my = r.points[0]
        parts.append(f'<circle cx="{mx:.1f}" cy="{my:.1f}" r="9" fill="#ffffff" stroke="#c5221f" stroke-width="2"/>')
        parts.append(f'<path d="M{mx - 4.5:.1f},{my - 4.5:.1f} L{mx + 4.5:.1f},{my + 4.5:.1f} '
                     f'M{mx + 4.5:.1f},{my - 4.5:.1f} L{mx - 4.5:.1f},{my + 4.5:.1f}" '
                     f'stroke="#c5221f" stroke-width="2.4" stroke-linecap="round"/>')
    if r.label_box and r.edge.label:
        x, y, w, h = r.label_box
        lines = r.edge.label.split("\n")
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                     f'rx="4" fill="#ffffff" fill-opacity="0.92" opacity="{opacity}"/>')
        for i, line in enumerate(lines):
            bold = "600" if r.edge.emphasis == "path" else "400"
            fill = "#c5221f" if r.edge.emphasis == "path" else "#5f6368"
            parts.append(
                f'<text x="{x + w / 2:.1f}" y="{y + 13 + i * 17:.1f}" text-anchor="middle" '
                f'font-size="12" font-style="italic" font-weight="{bold}" fill="{fill}" '
                f'opacity="{opacity}">{_esc(line)}</text>')
    return parts


def _hull(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """凸包 (Andrew's monotone chain)。"""
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _domain_hulls(graph: RenderGraph, layout, dmap: dict[str, str]) -> list[str]:
    """ドメインの所属機器を囲む半透明の面塗り (I2の対象外: 背面レイヤ)。"""
    parts: list[str] = []
    used_labels: list[tuple[float, float, float]] = []
    for dom in sorted(graph.domains):
        members = {e.src for e in graph.edges if e.domain == dom}
        members |= {e.dst for e in graph.edges if e.domain == dom}
        corners: list[tuple[float, float]] = []
        pad = 20.0
        for nid in members:
            p = layout.placed.get(nid)
            if p is None:
                continue
            corners += [(p.x - pad, p.y - pad), (p.x + p.w + pad, p.y - pad),
                        (p.x - pad, p.y + p.h + pad), (p.x + p.w + pad, p.y + p.h + pad)]
        if len(corners) < 4:
            continue
        hull = _hull(corners)
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in hull)
        color = dmap[dom]
        # フラットな単色塗り (太い縁取りは二重の帯=グラデ風に見えるため使わない)
        parts.append(
            f'<polygon class="domain-hull" points="{pts}" fill="{color}" '
            f'fill-opacity="0.09" stroke="{color}" stroke-opacity="0.35" '
            f'stroke-width="1.2" stroke-linejoin="round"/>')
        name = graph.domains[dom]
        lw = text_w(name, 14)
        top = min(hull, key=lambda p: (p[1], p[0]))
        lx, ly = top[0] + 6, top[1] - 6
        if any(abs(ly - uy) < 18 and lx < ux + uw and ux < lx + lw
               for ux, uy, uw in used_labels):
            # 他ドメインのラベルと重なる場合は面塗りの下端に置く
            bottom = max(hull, key=lambda p: (p[1], -p[0]))
            lx, ly = bottom[0] + 6, bottom[1] + 18
        used_labels.append((lx, ly, lw))
        parts.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" font-size="14" '
            f'font-weight="600" fill="{color}" opacity="0.85">'
            f"{_esc(name)}</text>")
    return parts


def _lag_marks(layout) -> list[str]:
    """LAG メンバー線を楕円で束ね、LAG 名・本数・速度を添える (物理図の LAG 表記)。"""
    groups: dict[tuple, list] = {}
    for r in layout.routed:
        if r.edge.lag and len(r.points) >= 2:
            key = (frozenset((r.edge.src, r.edge.dst)), r.edge.lag)
            groups.setdefault(key, []).append(r)
    parts: list[str] = []
    for (_, lag), members in groups.items():
        horizontal = all(len(r.points) == 2 and abs(r.points[0][1] - r.points[1][1]) < 1
                         for r in members)
        pts = []
        for r in members:
            if horizontal:
                a, b = r.points
                pts.append(((a[0] + b[0]) / 2, a[1]))
            else:
                # 下側ノードに入る最後の縦区間、ポート名より上に楕円を置く
                low, prev = ((r.points[0], r.points[1]) if r.points[0][1] > r.points[-1][1]
                             else (r.points[-1], r.points[-2]))
                pts.append((low[0], low[1] - min(30.0, abs(low[1] - prev[1]) / 2)))
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
        rx = (max(xs) - min(xs)) / 2 + 9
        ry = (max(ys) - min(ys)) / 2 + 7
        note = members[0].edge.lag_note
        text = f"{lag} ×{len(members)}" + (f" {note.replace(chr(10), ' ')}" if note else "")
        parts.append(f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" '
                     f'fill="none" stroke="#1e293b" stroke-width="1.3"/>')
        if horizontal:
            parts.append(f'<text x="{cx:.1f}" y="{cy - ry - 5:.1f}" font-size="11.5" '
                         f'font-weight="600" text-anchor="middle" fill="#1e293b">{_esc(text)}</text>')
        else:
            tw = text_w(text, 11.5)
            right = (cx + rx + 5, cy - 9, tw, 16)
            others = [r.label_box for r in layout.routed if r.label_box]
            others += [(min(p[0] for p in r.points) - 1, min(p[1] for p in r.points),
                        max(p[0] for p in r.points) - min(p[0] for p in r.points) + 2,
                        max(p[1] for p in r.points) - min(p[1] for p in r.points))
                       for r in layout.routed if r not in members]
            def _hit(a, b):
                return not (a[0] + a[2] < b[0] or b[0] + b[2] < a[0]
                            or a[1] + a[3] < b[1] or b[1] + b[3] < a[1])
            if any(_hit(right, o) for o in others):
                # 右側が他の線・ラベルと重なるなら左側に置く
                parts.append(f'<text x="{cx - rx - 5:.1f}" y="{cy + 4:.1f}" font-size="11.5" '
                             f'font-weight="600" text-anchor="end" fill="#1e293b">{_esc(text)}</text>')
            else:
                parts.append(f'<text x="{cx + rx + 5:.1f}" y="{cy + 4:.1f}" font-size="11.5" '
                             f'font-weight="600" fill="#1e293b">{_esc(text)}</text>')
    return parts


def _hull_top(graph: RenderGraph, layout) -> float:
    """ドメイン面塗りのラベルを含む最上端のy (面塗りが無ければ inf)。"""
    tops = [layout.placed[n].y - 20.0 - 22.0
            for dom in graph.domains
            for e in graph.edges if e.domain == dom
            for n in (e.src, e.dst) if n in layout.placed]
    return min(tops) if tops else float("inf")


def _legend_width(graph: RenderGraph) -> float:
    if not graph.domains:
        return 0.0
    return max(text_w(graph.domains[d], 13) for d in graph.domains) + 64


def _legend(graph: RenderGraph, layout, dmap: dict[str, str]) -> list[str]:
    if not graph.domains:
        return []
    names = [graph.domains[d] for d in sorted(graph.domains)]
    w = _legend_width(graph)
    h = 20 * len(names) + 30
    # 凡例は図の右外側に置く (面塗り・ノードと重ねない)
    x = layout.width + 10
    y = 42.0
    parts = [f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h}" rx="8" '
             f'fill="#ffffff" stroke="#c3ccd6"/>',
             f'<text x="{x + 12:.1f}" y="{y + 19:.1f}" font-size="12" '
             f'fill="#64748b">凡例</text>']
    for i, dom in enumerate(sorted(graph.domains)):
        ly = y + 38 + i * 20
        parts.append(f'<line x1="{x + 12:.1f}" y1="{ly - 4:.1f}" x2="{x + 40:.1f}" '
                     f'y2="{ly - 4:.1f}" stroke="{dmap[dom]}" stroke-width="3"/>')
        parts.append(f'<text x="{x + 48:.1f}" y="{ly:.1f}" font-size="12.5" '
                     f'fill="#1e293b">{_esc(graph.domains[dom])}</text>')
    return parts


def render_svg(graph: RenderGraph) -> str:
    graph = with_member_edges(graph)
    layout = layout_view(graph)
    w, h = layout.width, layout.height
    dmap = domain_colors(graph)
    parts: list[str] = []
    head = [f'<text x="24" y="30" font-size="19" font-weight="700" '
            f'fill="#1e293b">{_esc(layout.title)}</text>']
    note_h = 0
    if graph.note:
        note_h = 22
    # ドメイン面塗りのラベルがタイトル・注記に被る場合は本体を下げる
    head_h = 44 + (22 if graph.note else 0)
    hull_shift = max(0.0, head_h - _hull_top(graph, layout))
    if graph.note:
        head.append(f'<text x="26" y="52" font-size="12.5" fill="#64748b">'
                    f'※ {_esc(graph.note)}</text>')
    for box in layout.site_boxes:
        parts.append(
            f'<rect x="{box.x:.1f}" y="{box.y:.1f}" width="{box.w:.1f}" '
            f'height="{box.h:.1f}" rx="6" fill="#f7f9fc" stroke="#8fa8c4"/>')
        parts.append(
            f'<text x="{box.x + 4:.1f}" y="{box.y - 8:.1f}" font-size="14.5" '
            f'font-weight="600" fill="#33475b">{_esc(box.label)}</text>')
    parts.extend(_domain_hulls(graph, layout, dmap))  # 面塗りは拠点枠の上・線の下
    marker_ids: set[str] = set()
    edge_parts: list[str] = []
    for r in sorted(layout.routed, key=lambda r: 1 if r.edge.emphasis == "path" else 0):
        edge_parts.extend(_edge_svg(r, marker_ids, dmap))
    parts.extend(edge_parts)
    parts.extend(_lag_marks(layout))
    parts.extend(_legend(graph, layout, dmap))
    for p in layout.placed.values():
        parts.extend(_node_svg(p))
    markers = "".join(
        f'<marker id="arrow-{c}" viewBox="0 0 10 10" refX="9" refY="5" '
        f'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        f'<path d="M 0 0 L 10 5 L 0 10 z" fill="#{c}"/></marker>'
        for c in sorted(m.removeprefix("arrow-") for m in marker_ids))
    font = "'Segoe UI','Hiragino Sans','Noto Sans JP',Meiryo,sans-serif"
    # 長い線ラベルが図の外にはみ出す場合は、描画範囲をラベルまで広げる (切れ防止)
    x0, x1 = 0.0, w
    for r in layout.routed:
        if r.label_box and r.edge.label:
            bx, _, bw, _ = r.label_box
            x0, x1 = min(x0, bx - 8), max(x1, bx + bw + 8)
    if graph.note:
        x1 = max(x1, 26 + text_w("※ " + graph.note, 12.5) + 24)
    if graph.domains:
        x1 = max(x1, layout.width + 10 + _legend_width(graph) + 16)
    shift = note_h + hull_shift
    vw = x1 - x0
    h += shift
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{vw:.0f}" height="{h:.0f}" '
            f'viewBox="{x0:.0f} 0 {vw:.0f} {h:.0f}" font-family="{font}">'
            f'<defs>{markers}</defs>'
            f'<rect x="{x0:.0f}" width="{vw:.0f}" height="{h:.0f}" fill="#ffffff"/>'
            + "".join(head)
            + (f'<g transform="translate(0,{shift:.0f})">' if shift else "")
            + "".join(parts) + ("</g>" if shift else "") + "</svg>")
