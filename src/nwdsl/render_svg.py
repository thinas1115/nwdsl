"""自前SVGレンダラ (ADR-0008)。svg_layout の座標をそのまま描くだけの薄い層。

配色・線種の意味論は render_d2 と同一。D2バイナリ不要でSVGまで到達できる。
"""

from __future__ import annotations

from .model import ENCAP_NAMES, L2_ENCAPS, encap_name
from .graph import with_member_edges, RenderEdge, RenderGraph, RenderNode, domain_colors
from .svg_layout import (ICON_W, NOTE_LINE_H, PORT_LINE_H, Placed, RoutedEdge, has_role_icon, layout_view,
                         line_half_w, nat_tag, port_text_w, text_w)

_ROLE_FILL = {
    "router": ("#e8f0fe", "#1a56b0"), "l3switch": ("#d2e3fc", "#1a56b0"),
    "l2switch": ("#e6f4ea", "#137333"), "firewall": ("#fce8e6", "#c5221f"),
    "client": ("#fef7e0", "#b06000"),
    "loadbalancer": ("#f3e8fd", "#7b1fa2"), "wlc": ("#e0f7fa", "#00838f"),
    "ap": ("#e0f7fa", "#00838f"), "server": ("#eceff1", "#455a64"),
}
ROLE_NAMES = {"router": "ルータ", "l3switch": "L3 スイッチ", "l2switch": "L2 スイッチ",
              "firewall": "ファイアウォール", "loadbalancer": "ロードバランサ",
              "wlc": "無線 LAN コントローラ", "ap": "無線 AP", "server": "サーバ",
              "client": "端末"}


def _role_icon(role: str, x: float, y: float, color: str, opacity: str = "") -> str:
    """機器種別のアイコン (20x20、左上 x,y)。ルータは丸に矢印、スイッチは四角に矢印など、
    構成図で一般的な形を線画で描く。"""
    sw = f'stroke="{color}" stroke-width="1.5" fill="none" stroke-linecap="round" stroke-linejoin="round"'
    arrow = lambda x1, y1, x2, y2: (  # noqa: E731
        f'<path d="M{x1},{y1} L{x2},{y2}" {sw}/>'
        + (f'<path d="M{x2 - 3 * (1 if x2 > x1 else -1)},{y2 - 3} L{x2},{y2} '
           f'L{x2 - 3 * (1 if x2 > x1 else -1)},{y2 + 3}" {sw}/>' if y1 == y2 else
           f'<path d="M{x2 - 3},{y2 - 3 * (1 if y2 > y1 else -1)} L{x2},{y2} '
           f'L{x2 + 3},{y2 - 3 * (1 if y2 > y1 else -1)}" {sw}/>'))
    body = {
        # ルータ: 円筒 (横から見た Cisco のルータ形) + 上面に交差する矢印
        "router": f'<path d="M1,7 V13 A9,4 0 0 0 19,13 V7" {sw}/>'
                  f'<ellipse cx="10" cy="7" rx="9" ry="4" {sw}/>'
                  f'<path d="M5,5.5 L15,8.5 M15,5.5 L5,8.5" {sw}/>'
                  f'<path d="M12.6,8.6 L15,8.5 L13.6,6.6 M7.4,8.6 L5,8.5 L6.4,6.6" {sw}/>',
        # L3 スイッチ: 四角 (スイッチ) + ルータと同じ交差する矢印 (ルーティングする)
        "l3switch": f'<rect x="1" y="1" width="18" height="18" rx="2" {sw}/>'
                    f'<path d="M5,5 L15,15 M15,5 L5,15" {sw}/>'
                    f'<path d="M5,8.5 V5 H8.5 M15,11.5 V15 H11.5 M11.5,5 H15 V8.5 M8.5,15 H5 V11.5" {sw}/>',
        # L2 スイッチ: 四角 + 左右の矢印2本
        "l2switch": f'<rect x="1" y="1" width="18" height="18" rx="2" {sw}/>' + arrow(4, 7, 16, 7)
                    + arrow(16, 13, 4, 13),
        # ファイアウォール: レンガの壁
        "firewall": f'<rect x="1" y="3" width="18" height="14" {sw}/>'
                    f'<path d="M1,7.7 H19 M1,12.3 H19 M7,3 V7.7 M13,3 V7.7 M4,7.7 V12.3 M10,7.7 V12.3 '
                    f'M16,7.7 V12.3 M7,12.3 V17 M13,12.3 V17" {sw}/>',
        # ロードバランサ: 天秤 (負荷を振り分けて釣り合わせる)
        "loadbalancer": f'<path d="M10,2 V17 M6,18 H14 M3,5 H17" {sw}/>'
                        f'<path d="M3,5 L0.8,11 H5.2 Z M17,5 L14.8,11 H19.2 Z" {sw}/>'
                        f'<circle cx="10" cy="2.5" r="1.3" fill="{color}"/>',
        # 無線 LAN コントローラ: 筐体 (ラック機器) の上に、配下の AP を表す電波を3つ
        "wlc": f'<rect x="1" y="12" width="18" height="7" rx="1.5" {sw}/>'
               f'<path d="M4,15.5 H11" {sw}/><circle cx="15" cy="15.5" r="1.1" fill="{color}"/>'
               f'<path d="M2,7 A3,3 0 0 1 6,7 M8,5 A3,3 0 0 1 12,5 M14,7 A3,3 0 0 1 18,7" {sw}/>'
               f'<circle cx="4" cy="8.3" r="1" fill="{color}"/><circle cx="10" cy="6.3" r="1" fill="{color}"/>'
               f'<circle cx="16" cy="8.3" r="1" fill="{color}"/>',
        # 無線 AP: 点 + 電波
        "ap": f'<circle cx="10" cy="14" r="1.8" fill="{color}"/>'
              f'<path d="M5.5,10.5 A6,6 0 0 1 14.5,10.5 M2.5,7.5 A10,10 0 0 1 17.5,7.5" {sw}/>'
              f'<path d="M10,14 V19 M6,19 H14" {sw}/>',
        # サーバ: 縦長の筐体 + スロット
        "server": f'<rect x="4" y="1" width="12" height="18" rx="1.5" {sw}/>'
                  f'<path d="M7,5 H13 M7,8.5 H13 M7,12 H13" {sw}/>'
                  f'<circle cx="10" cy="15.8" r="1" fill="{color}"/>',
        # 端末: モニタ
        "client": f'<rect x="1" y="2" width="18" height="12" rx="1.5" {sw}/>'
                  f'<path d="M10,14 V17 M6,18 H14" {sw}/>',
    }[role]
    return f'<g transform="translate({x:.1f},{y:.1f})"{opacity}>{body}</g>'

STATIC_COLOR = "#e8710a"
NAT_COLOR = "#1a56b0"   # NAT の文字と引き出し線 (ルータの枠と同じ青)
NAT_FILL = "#e8f0fe"    # NAT 変換表の見出しの塗り (ルータの箱と同じ淡い青)
NAT_BORDER = "#8fa8c4"  # NAT 変換表の枠 (拠点の枠と同じ灰青)
_EDGE_STYLE = {
    "lan-cable": ("#4a4a4a", 2.0, None),
    "wireless": ("#5f6368", 1.6, "2 4"),
    "wan-circuit": ("#1a73e8", 3.5, None),
    "tunnel": ("#7b1fa2", 2.0, "7 4"),
    "logical": ("#80868b", 1.6, "3 3"),  # L3 でのつながり (IF 付き、main と同じ破線)
    "peering": ("#188038", 1.4, "5 3"),
    "peer-via": ("#188038", 1.4, "5 3"),  # 網経由のネイバー (機器→網、矢印なし)  # ネイバー関係 (両矢印 + プロトコル名)
    "segment": ("#0f766e", 1.5, None),
    "static": (STATIC_COLOR, 1.6, None),  # 静的経路 (機器→ネクストホップの片矢印 + 宛先プレフィックス)
}


def _esc(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _edge_attrs(edge: RenderEdge,
                dmap: dict[str, str] | None = None) -> tuple[str, float, str | None, float, bool]:
    """(色, 太さ, dasharray, opacity, animated)"""
    color, width, dash = _EDGE_STYLE.get(edge.type, ("#4a4a4a", 2.0, None))
    if edge.type == "static" and edge.backup:
        dash = "6 4"  # 副系 (フローティングスタティック) は破線
    if dmap and edge.domain and edge.emphasis is None:
        color = dmap[edge.domain]
    opacity, animated = 1.0, False
    if edge.emphasis == "path":
        color, width, dash, animated = "#c5221f", 4.0, "10 6", True
    elif edge.emphasis == "disabled":
        color, width, dash, opacity = "#9aa0a6", 2.0, "5 5", 0.55
    elif edge.emphasis in ("failed", "affected"):
        color, dash, opacity = FAIL_COLOR, "5 4", 0.55
    elif edge.emphasis == "dim":
        opacity = 0.15
    return color, width, dash, opacity, animated


def _node_svg(p: Placed) -> list[str]:
    n: RenderNode = p.node
    parts: list[str] = []
    opacity = ' opacity="0.3"' if n.emphasis == "dim" else ""
    label = n.label
    if n.kind == "vip":
        parts.append(
            f'<ellipse cx="{p.cx:.1f}" cy="{p.y + p.h / 2:.1f}" rx="{p.w / 2:.1f}" '
            f'ry="{p.h / 2:.1f}" fill="#e0f2f1" stroke="{FHRP_COLOR}" stroke-width="1.5" '
            f'stroke-dasharray="5 3"{opacity}/>')
        for i, line in enumerate(label.split("\n")):
            weight = "700" if i == 0 else "400"
            parts.append(
                f'<text x="{p.cx:.1f}" y="{p.y + p.h / 2 - 8 + i * 16:.1f}" text-anchor="middle" '
                f'dominant-baseline="central" font-size="12" font-weight="{weight}" '
                f'fill="{FHRP_COLOR}"{opacity}>{_esc(line)}</text>')
        return parts
    if n.kind == "cloud":
        fill, stroke, sw = "#f1f3f4", "#5f6368", 1.6
        if n.emphasis == "failed":
            fill, stroke, sw = "#fce8e6", FAIL_COLOR, 3
        parts.append(
            f'<ellipse cx="{p.cx:.1f}" cy="{p.y + p.h / 2:.1f}" rx="{p.w / 2:.1f}" '
            f'ry="{p.h / 2:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{opacity}/>')
    else:
        if n.emphasis == "failed":
            fill, stroke, sw = "#fce8e6", FAIL_COLOR, 3.0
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
    cx = p.cx
    if has_role_icon(n):
        # 機器種別のアイコンを左端 (1行目の高さ) に置き、文字はその右の範囲の中央に揃える
        icolor = "#9aa0a6" if n.kind == "external-device" else stroke
        parts.append(_role_icon(n.role, p.x + 8, y0 - 10, icolor, opacity))
        cx += ICON_W / 2
    for i, line in enumerate(lines):
        weight = "600" if i == 0 else "400"
        # NAT の境界 IF の行には inside / outside の印を色付きで添える
        tag = nat_tag(n, line) if i > 0 else None
        tag_svg = (f'<tspan fill="{NAT_COLOR}" font-weight="700"> {tag}</tspan>' if tag else "")
        parts.append(
            f'<text x="{cx:.1f}" y="{y0 + i * 16:.1f}" text-anchor="middle" '
            f'dominant-baseline="central" font-size="12.5" font-weight="{weight}" '
            f'fill="#1e293b"{opacity}>{_esc(line)}{tag_svg}</text>')
    if n.emphasis == "failed":
        parts.extend(failure_mark(*node_mark_xy(p)))
    return parts


FAIL_COLOR = "#c5221f"
FAIL_LEGEND = "障害ポイント"


def failure_mark(cx: float, cy: float, no: int | None = None) -> list[str]:
    """障害の✕印。機器・網・回線・配線で同じ形 (白い丸に赤い✕)。
    障害ポイント一覧図では右に赤地の番号を添え、図の下の一覧と番号で対応させる。"""
    parts = [f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="9" fill="#ffffff" stroke="{FAIL_COLOR}" '
             f'stroke-width="2"/>',
             f'<path d="M{cx - 4.5:.1f},{cy - 4.5:.1f} L{cx + 4.5:.1f},{cy + 4.5:.1f} '
             f'M{cx + 4.5:.1f},{cy - 4.5:.1f} L{cx - 4.5:.1f},{cy + 4.5:.1f}" '
             f'stroke="{FAIL_COLOR}" stroke-width="2.4" stroke-linecap="round"/>']
    if no is not None:
        w = 8 + 7 * len(str(no))
        parts.append(f'<rect x="{cx + 8:.1f}" y="{cy - 8:.1f}" width="{w}" height="16" rx="3" '
                     f'fill="{FAIL_COLOR}"/>')
        parts.append(f'<text x="{cx + 8 + w / 2:.1f}" y="{cy:.1f}" text-anchor="middle" '
                     f'dominant-baseline="central" font-size="11" font-weight="700" '
                     f'fill="#ffffff">{no}</text>')
    return parts


def node_mark_xy(p: Placed) -> tuple[float, float]:
    """機器・網の✕印の位置: 箱の右上の角 (雲は輪郭の右上)。"""
    if p.node.kind == "cloud":
        return p.cx + p.w / 2 * 0.72, p.y + p.h / 2 * (1 - 0.69)
    return p.x + p.w, p.y


def _port_label_boxes(layout) -> list[tuple[float, float, float, float]]:
    """IF 名 (端点ラベル) の文字の範囲 (x0, y0, x1, y1)。"""
    boxes = []
    for r in layout.routed:
        for plabel, above in ((r.src_port_label, False), (r.dst_port_label, True)):
            if plabel:
                x, y, text = plabel
                n = len(text.split("\n"))
                y0 = y - 15 - (n - 1) * PORT_LINE_H if above else y + 2
                boxes.append((x + 2, y0, x + 6 + port_text_w(text), y0 + 14 + (n - 1) * PORT_LINE_H))
    return boxes


def _seg_dist(px: float, py: float, a: tuple[float, float], b: tuple[float, float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln = dx * dx + dy * dy
    t = 0.0 if ln == 0 else max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / ln))
    return ((px - a[0] - t * dx) ** 2 + (py - a[1] - t * dy) ** 2) ** 0.5


def edge_mark_xy(r: RoutedEdge, layout, tag_w: float = 0.0) -> tuple[float, float]:
    """線の✕印の位置。区間の中ほどを長い区間から順に試し、ほかの線・IF 名・機器の箱・
    置いた印に重ならない所を選ぶ (曲がり角や線の合流に置くと、どの線の障害か分からないため)。
    置き場所が無ければ最初に試した区間の中点。"""
    # 縦の区間 (機器から立ち上がる線) を先に試す。横の区間は他の線と並んで走りやすい
    segs = sorted(zip(r.points, r.points[1:]),
                  key=lambda s: (abs(s[1][0] - s[0][0]) > abs(s[1][1] - s[0][1]),
                                 -(abs(s[1][0] - s[0][0]) + abs(s[1][1] - s[0][1]))))
    others = [(a, b) for o in layout.routed if o is not r for a, b in zip(o.points, o.points[1:])]
    for sb in layout.site_boxes:  # 拠点の枠線にも重ねない
        c = [(sb.x, sb.y), (sb.x + sb.w, sb.y), (sb.x + sb.w, sb.y + sb.h), (sb.x, sb.y + sb.h)]
        others += list(zip(c, c[1:] + c[:1]))
    labels = _port_label_boxes(layout)
    boxes = [(q.x, q.y, q.x + q.w, q.y + q.h) for q in layout.placed.values()]
    boxes += [(o.label_box[0], o.label_box[1], o.label_box[0] + o.label_box[2], o.label_box[1] + o.label_box[3])
              for o in layout.routed if o.label_box and o.edge.label]
    boxes += [(_site_label_x(sb, layout) - 4, sb.y - 26,
               _site_label_x(sb, layout) + text_w(sb.label, 14.5) + 4, sb.y - 2)  # 拠点名
              for sb in layout.site_boxes]
    boxes += getattr(layout, "fail_marks", [])
    for a, b in segs:
        for t in (0.5, 0.35, 0.65, 0.2, 0.8):
            x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            box = (x - 11, y - 11, x + 11 + tag_w, y + 11)
            if any(_seg_dist(x, y, p, q) < 13 for p, q in others):
                continue
            if any(box[0] < c and c0 < box[2] and box[1] < d and d0 < box[3]
                   for c0, d0, c, d in labels + boxes):
                continue
            layout.fail_marks = getattr(layout, "fail_marks", []) + [box]
            return x, y
    a, b = segs[0]
    return (a[0] + b[0]) / 2, (a[1] + b[1]) / 2


NAT_FONT = 11.5
NAT_ROW_H = 17.0


NAT_TABLE_HEAD = ("種別", "向き", "内部 (inside)", "外部 (outside)")


def _nat_table_size(n: RenderNode) -> tuple[float, list[float]]:
    head = NAT_TABLE_HEAD
    cols = [max(text_w(r[k], NAT_FONT) for r in n.nat_table + [tuple(head)]) + 14 for k in range(len(head))]
    return sum(cols), cols


def _nat_tables(layout, legend_rect=None) -> tuple[list[str], list[tuple[float, float, float, float]]]:
    """NAT 変換表: NAT をする機器の近くに小さな表を置き、点線で機器と結ぶ。
    表は 種別 / 向き / 内部 (inside local) / 外部 (inside global) の4列 (教科書の NAT テーブルの形)。

    置き場所は機器のまわりを近い順に探し、機器の箱・線・ラベル・他の表・他拠点の枠・凡例と
    重ならない所を選ぶ。NAT をする機器が近くに集まって置き場所が無い表は、図の下の
    「NAT 変換」欄にまとめ、表題の機器名で対応させる (表同士・機器と被らせない)。"""
    parts: list[str] = []
    rects: list[tuple[float, float, float, float]] = []
    blockers = [(q.x, q.y, q.w, q.h) for q in layout.placed.values()]
    for r in layout.routed:
        for a, b in zip(r.points, r.points[1:]):
            blockers.append((min(a[0], b[0]) - 3, min(a[1], b[1]) - 3,
                             abs(a[0] - b[0]) + 6, abs(a[1] - b[1]) + 6))
        if r.label_box:
            blockers.append(r.label_box)
        for plabel in (r.src_port_label, r.dst_port_label):
            if plabel:
                blockers.append((plabel[0], plabel[1] - 16, text_w(plabel[2], 10.5) + 8, 32))
    for box in layout.site_boxes:  # 拠点名
        blockers.append((_site_label_x(box, layout) - 4, box.y - 26, text_w(box.label, 14.5) + 8, 24))
    if legend_rect:
        blockers.append(legend_rect)
    if layout.notes:
        nx, ny = layout.notes_xy
        blockers.append((nx, ny, _notes_width(layout), NOTE_LINE_H * len(layout.notes) + 8))

    def hit(a, b):
        return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]

    placed_tables: list[tuple] = []   # (p, x, y, tw, th, cols, near)
    overflow = []
    for p in layout.placed.values():
        n = p.node
        if not n.nat_table:
            continue
        tw, cols = _nat_table_size(n)
        th = NAT_ROW_H * (len(n.nat_table) + 2) + 4
        own = next((b for b in layout.site_boxes if b.site_id == n.site), None)
        others = [(b.x, b.y, b.w, b.h) for b in layout.site_boxes if b is not own]
        cands = []
        for gap in (24.0, 36.0, 48.0):  # 機器のすぐ近くだけ (遠いと結びの点線が他を横切る)
            for dy in range(-int(th), int(p.h) + 1, 18):
                cands += [(p.x + p.w + gap, p.y + dy), (p.x - gap - tw, p.y + dy)]
            for dx in range(-int(tw), int(p.w) + 1, 24):
                cands += [(p.x + dx, p.y + p.h + gap), (p.x + dx, p.y - gap - th)]
        # 機器に近い順。同じ近さなら表の上端を機器の上端に揃えた位置を優先
        cands.sort(key=lambda c: (max(0.0, max(c[0] - (p.x + p.w), p.x - (c[0] + tw))) ** 2
                                  + max(0.0, max(c[1] - (p.y + p.h), p.y - (c[1] + th))) ** 2,
                                  abs(c[1] - p.y), abs(c[0] + tw / 2 - p.cx)))

        def ok(c):
            r = (c[0] - 4, c[1] - 4, tw + 8, th + 8)
            # 自拠点の枠はまたいでよい (表は枠より手前に描く)。他拠点の枠には入れない
            return not any(hit(r, b) for b in blockers + rects + others)

        spot = next((c for c in cands if ok(c)), None)
        if spot is None:
            overflow.append((p, tw, th, cols))
            continue
        rects.append((spot[0], spot[1], tw, th))
        placed_tables.append((p, spot[0], spot[1], tw, th, cols, True))

    if overflow:
        # 1つでも近くに置けない表があれば、すべての表を図の下の「NAT 変換」欄に並べる
        # (近くに置いた表と欄に置いた表が混ざると、どこを見ればよいか分かりにくいため)
        overflow = [(p, tw, th, cols) for p, _, _, tw, th, cols, _ in placed_tables] + overflow
        overflow.sort(key=lambda t: (t[0].x, t[0].y))
        placed_tables, rects = [], []
        bottom = layout.height - 24
        x, y = 40.0, bottom + 20
        parts.append(f'<text x="{x:.1f}" y="{y + 12:.1f}" font-size="12.5" font-weight="700" '
                     f'fill="{NAT_COLOR}">NAT 変換</text>')
        y += 22
        row_h = 0.0
        limit = max(layout.width, 600.0)
        for p, tw, th, cols in overflow:
            if x > 40.0 and x + tw > limit:
                x, y, row_h = 40.0, y + row_h + 16, 0.0
            rects.append((x, y, tw, th))
            placed_tables.append((p, x, y, tw, th, cols, False))
            x += tw + 20
            row_h = max(row_h, th)

    for p, x, y, tw, th, cols, near in placed_tables:
        n = p.node
        if near:  # 機器との結び (点線)
            ay = p.y + min(p.h / 2, 18)
            if x >= p.x + p.w:
                ax, bx, by = p.x + p.w, x, y + NAT_ROW_H / 2 + 1
            elif x + tw <= p.x:
                ax, bx, by = p.x, x + tw, y + NAT_ROW_H / 2 + 1
            else:
                ax = bx = min(max(p.cx, x + 10), x + tw - 10)
                ay, by = (p.y + p.h, y) if y > p.y else (p.y, y + th)
            parts.append(f'<path d="M{ax:.1f},{ay:.1f} L{bx:.1f},{by:.1f}" stroke="{NAT_COLOR}" '
                         f'stroke-width="1.3" stroke-dasharray="4 3" fill="none"/>')
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{tw:.1f}" height="{th:.1f}" rx="4" '
                     f'fill="#ffffff" stroke="{NAT_BORDER}" stroke-width="1.3"/>')
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{tw:.1f}" height="{NAT_ROW_H + 2:.1f}" rx="4" '
                     f'fill="{NAT_FILL}" stroke="{NAT_BORDER}" stroke-width="1.3"/>')
        title = n.label.split("\n")[0]
        parts.append(f'<text x="{x + 7:.1f}" y="{y + 13:.1f}" font-size="{NAT_FONT}" font-weight="700" '
                     f'fill="{NAT_COLOR}">NAT 変換 ({_esc(title)})</text>')
        for ri, row in enumerate([NAT_TABLE_HEAD] + list(n.nat_table)):
            ry = y + NAT_ROW_H * (ri + 1) + 2
            if ri:
                parts.append(f'<line x1="{x:.1f}" y1="{ry:.1f}" x2="{x + tw:.1f}" y2="{ry:.1f}" '
                             f'stroke="#e2e8f0"/>')
            cxp = x
            for ci, cell in enumerate(row):
                style = 'fill="#1e293b"' + (' font-weight="600"' if ri == 0 else "")
                parts.append(f'<text x="{cxp + 7:.1f}" y="{ry + 12.5:.1f}" font-size="{NAT_FONT}" '
                             f'{style}>{_esc(cell)}</text>')
                cxp += cols[ci]
    return parts, rects


TUBE_COLOR = "#7b1fa2"   # 管の縁
TUBE_FILL = "#f1e4f7"    # 管の中
TUBE_W = 13.0


TUBE_L2_COLOR = "#00796b"  # L2 トンネル (L2TP / PPTP 等。フレームを運ぶ) の管の縁
TUBE_L2_FILL = "#d3eee8"
TUBE_LAYER_STEP = 8.0      # カプセル化を重ねた管の、1層ごとの太さの差
LOCK_COLOR = "#7b1fa2"


def _tube_layers(encap: tuple[str, ...] | list[str]) -> list[tuple[float, str, str]]:
    """管の層 (太さ, 縁の色, 中の色) を外側から。カプセル化1つにつき1層 (GRE over IPsec は
    IPsec の管の中に GRE の管)。L2 トンネルは緑、IP を運ぶトンネル (GRE / IPsec) は紫。"""
    layers = list(encap) or ["?"]
    out = []
    for i, e in enumerate(reversed(layers)):
        w = TUBE_W + TUBE_LAYER_STEP * (len(layers) - 1 - i)
        l2 = e in L2_ENCAPS
        out.append((w, TUBE_L2_COLOR if l2 else TUBE_COLOR, TUBE_L2_FILL if l2 else TUBE_FILL))
    return out


def _tube_svg(points: list[tuple[float, float]], opacity: float,
              encap: tuple[str, ...] | list[str] = ()) -> list[str]:
    """トンネルの「管」: 縁取りした太い帯。回線の上を通るときは回線の線を中に通す。
    カプセル化を重ねたトンネルは管を入れ子にする。"""
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    parts = []
    for w, edge, fill in _tube_layers(encap):
        parts.append(f'<polyline points="{pts}" fill="none" stroke="{edge}" '
                     f'stroke-width="{w}" stroke-linejoin="round" opacity="{opacity}"/>')
        parts.append(f'<polyline points="{pts}" fill="none" stroke="{fill}" '
                     f'stroke-width="{w - 3.2}" stroke-linejoin="round" opacity="{opacity}"/>')
    return parts


def _lock_svg(cx: float, cy: float, opacity: float = 1.0, scale: float = 1.0) -> list[str]:
    """暗号化 (IPsec) の鍵の印。管の上に白抜きで重ねる。"""
    w, h = 10.0 * scale, 8.0 * scale
    x, y = cx - w / 2, cy - h / 2 + 2.0 * scale
    r = 3.0 * scale
    return [f'<g class="tunnel-lock" opacity="{opacity}">'
            f'<path d="M{cx - r:.1f},{y + 0.5:.1f} v{-2.2 * scale:.1f} a{r:.1f},{r:.1f} 0 0 1 {2 * r:.1f},0 '
            f'v{2.2 * scale:.1f}" fill="none" stroke="#ffffff" stroke-width="{4.2 * scale:.1f}"/>'
            f'<path d="M{cx - r:.1f},{y + 0.5:.1f} v{-2.2 * scale:.1f} a{r:.1f},{r:.1f} 0 0 1 {2 * r:.1f},0 '
            f'v{2.2 * scale:.1f}" fill="none" stroke="{LOCK_COLOR}" stroke-width="{1.6 * scale:.1f}"/>'
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{1.5 * scale:.1f}" '
            f'fill="{LOCK_COLOR}" stroke="#ffffff" stroke-width="{1.2 * scale:.1f}"/>'
            f'<circle cx="{cx:.1f}" cy="{y + h * 0.45:.1f}" r="{1.1 * scale:.1f}" fill="#ffffff"/></g>']


def _point_at(points: list[tuple[float, float]], frac: float) -> tuple[float, float]:
    segs = [(a, b, ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5) for a, b in zip(points, points[1:])]
    total = sum(s[2] for s in segs) or 1.0
    d = total * frac
    for a, b, ln in segs:
        if d <= ln or (a, b, ln) == segs[-1]:
            t = d / ln if ln else 0.0
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        d -= ln
    return points[-1]


def _lock_pos(r: RoutedEdge, taken: list[tuple[float, float, float, float]],
              end_at_dst: bool) -> tuple[float, float] | None:
    """鍵の印の位置: 管の機器 (拠点) 側の端の近くで、番号札・線ラベル・IF 名・ほかの印と
    重ならない所。網の近くは管が集まって、どの管の印か分からなくなるので避ける。"""
    if len(r.points) < 2:
        return None
    total = sum(((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 for a, b in zip(r.points, r.points[1:]))
    if total < 30:
        return None
    boxes = list(taken)
    for bx, by, text in r.badge_marks():
        half = 12 + (len(text) - 1) * 3
        boxes.append((bx - half, by - 12, half * 2, 24))
    if r.label_box:
        boxes.append(r.label_box)
    for pl in (r.src_port_label, r.dst_port_label):
        if pl:
            boxes.append((pl[0] - 2, pl[1] - 16, text_w(pl[2], 10.5) + 8, 32))
    fracs = [min(d / total, 0.5) for d in (34, 56, 80, 110, 145)] + [0.5, 0.65, 0.8]
    for frac in fracs:
        x, y = _point_at(r.points, 1.0 - frac if end_at_dst else frac)
        if all(not (x + 9 > bx and x - 9 < bx + bw and y + 11 > by and y - 11 < by + bh)
               for bx, by, bw, bh in boxes):
            return x, y
    return None


VLAN_PALETTE = ["#1a73e8", "#e8710a", "#0b8043", "#a142f4", "#d93025", "#00838f",
                "#795548", "#c2185b"]
VLAN_STRIPE_GAP = 3.2  # VLAN ごとの色の線の間隔


def vlan_colors(graph: RenderGraph) -> dict[int, str]:
    """L2 構成図の VLAN の色。図に出てくる VLAN を番号順に色へ割り当てる。"""
    return {v: VLAN_PALETTE[i % len(VLAN_PALETTE)] for i, v in enumerate(sorted(graph.vlans))}


def _offset_polyline(points: list[tuple[float, float]], d: float) -> list[tuple[float, float]]:
    """折れ線を左右に d だけ平行にずらす (角は線の向きの法線を合わせて求める)。"""
    def normal(a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = (dx * dx + dy * dy) ** 0.5 or 1.0
        return (-dy / ln, dx / ln)
    normals = [normal(points[i], points[i + 1]) for i in range(len(points) - 1)]
    out = []
    for i, (x, y) in enumerate(points):
        n1 = normals[max(i - 1, 0)]
        n2 = normals[min(i, len(normals) - 1)]
        k = 1.0 + n1[0] * n2[0] + n1[1] * n2[1]
        mx, my = ((n1[0] + n2[0]) / k, (n1[1] + n2[1]) / k) if k > 1e-6 else n2
        out.append((x + mx * d, y + my * d))
    return out


def _vlan_stripes(r: RoutedEdge, vmap: dict[int, str], opacity: float) -> list[str]:
    """L2 構成図の配線: 通す VLAN ごとに色の線を平行に並べる。"""
    n = len(r.edge.vlans)
    parts = []
    for i, v in enumerate(r.edge.vlans):
        d = (i - (n - 1) / 2) * VLAN_STRIPE_GAP
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in _offset_polyline(r.points, d))
        parts.append(f'<polyline points="{pts}" fill="none" stroke="{vmap[v]}" '
                     f'stroke-width="2.2" stroke-linejoin="round" opacity="{opacity}"/>')
    return parts


def _edge_svg(r: RoutedEdge, marker_ids: set[str],
              dmap: dict[str, str] | None = None, skip_tube: bool = False,
              vmap: dict[int, str] | None = None) -> list[str]:
    color, width, dash, opacity, animated = _edge_attrs(r.edge, dmap)
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in r.points)
    tube = r.edge.type == "tunnel" or bool(r.edge.tunnels)
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
    marker = ""
    if r.edge.directed or r.edge.type == "peering":
        mid = f"arrow-{color.lstrip('#')}"
        marker_ids.add(mid)
        marker = f' marker-{"start" if r.edge.reverse_arrow else "end"}="url(#{mid})"'
        if r.edge.type == "peering" and not r.edge.directed:
            marker += f' marker-start="url(#{mid})"'
    # 線の流れも進行方向に合わせる (dst→src へ進むホップは逆向きに流す)
    flow = 'from="0" to="32"' if r.edge.reverse_arrow else 'from="32" to="0"'
    anim = (f'<animate attributeName="stroke-dashoffset" {flow} '
            'dur="1.2s" repeatCount="indefinite"/>') if animated else ""
    parts: list[str] = []
    if tube and not skip_tube:
        parts.extend(_tube_svg(r.points, opacity, r.edge.encap))
    if vmap and r.edge.vlans and r.edge.emphasis is None and len(r.points) >= 2:
        parts.extend(_vlan_stripes(r, vmap, opacity))
    elif r.edge.type != "tunnel" or r.edge.emphasis in ("path", "failed", "affected", "disabled"):
        parts.append(f'<polyline points="{pts}" fill="none" stroke="{color}" '
                     f'stroke-width="{width}" opacity="{opacity}"{dash_attr}{marker}>{anim}</polyline>')
    # VLAN の色の線は幅があるので、IF 名・VLAN の文字をその分だけ右へずらす
    stripe_pad = ((len(r.edge.vlans) - 1) / 2 * VLAN_STRIPE_GAP
                  if vmap and r.edge.vlans and r.edge.emphasis is None else 0.0)
    horizontal = len(r.points) == 2 and abs(r.points[0][1] - r.points[1][1]) < 0.5
    for plabel, above in ((r.src_port_label, False), (r.dst_port_label, True)):
        if plabel:
            x, y, text = plabel
            lines = text.split("\n")
            # IF 名は斜体の灰色。添え書き (GW 冗長の実IP・役割、配線の VLAN) は太字の色付き。
            # 下向き (src) は IF 名が1行目、上向き (dst) は IF 名が最終行
            y0 = y - 5 - (len(lines) - 1) * PORT_LINE_H if above else y + 13
            if horizontal:
                y0 += stripe_pad  # 横の線では文字が線の下に来るので、色の線の幅だけ下げる
            if_line = len(lines) - 1 if above else 0
            note_color = VLAN_COLOR if r.edge.type == "lan-cable" else FHRP_COLOR
            ifname = r.edge.dst_label if above else r.edge.src_label
            for i, line in enumerate(lines):
                style = ('font-style="italic" fill="#5f6368"' if i == if_line and line == ifname
                         else f'font-weight="600" fill="{note_color}"')
                parts.append(
                    f'<text x="{x + 4 + (0.0 if horizontal else stripe_pad):.1f}" y="{y0 + i * PORT_LINE_H:.1f}" font-size="10.5" '
                    f'{style} opacity="{opacity}">{_esc(line)}</text>')
    for bx, by, text in r.badge_marks():
        parts.extend(_badge_svg(bx, by, text, color, opacity))
    if r.label_box and r.edge.label:
        x, y, w, h = r.label_box
        lines = r.edge.label.split("\n")
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                     f'rx="4" fill="#ffffff" fill-opacity="0.92" opacity="{opacity}"/>')
        for i, line in enumerate(lines):
            bold = "600" if r.edge.emphasis == "path" else "400"
            fill = ("#c5221f" if r.edge.emphasis == "path"
                    else "#188038" if r.edge.type in ("peering", "peer-via")
                    else STATIC_COLOR if r.edge.type == "static" else "#5f6368")
            parts.append(
                f'<text x="{x + w / 2:.1f}" y="{y + 13 + i * 17:.1f}" text-anchor="middle" '
                f'font-size="12" font-style="italic" font-weight="{bold}" fill="{fill}" '
                f'opacity="{opacity}">{_esc(line)}</text>')
    return parts


FP_FONT = 12.0
FP_ROW_H = 24.0
FP_HEAD = ("No.", "種別", "対象", "想定事象", "影響")


def _failure_point_marks(graph: RenderGraph, layout) -> list[str]:
    """障害ポイント一覧図の印: 対象 (機器・網の箱、回線・配線の線) に✕印と番号。
    同じ所に複数の障害ポイントがあるときは下へずらして並べる。"""
    parts: list[str] = []
    used: dict[tuple[int, int], int] = {}
    for fp in graph.failure_points:
        spots = [node_mark_xy(layout.placed[n]) for n in fp.nodes if n in layout.placed]
        spots += [edge_mark_xy(r, layout, 8 + 7 * len(str(fp.no))) for r in layout.routed
                  if len(r.points) >= 2 and ((fp.circuit and r.edge.circuit == fp.circuit)
                                             or (fp.link and r.edge.link == fp.link))]
        for x, y in spots:
            key = (round(x), round(y))
            k = used.get(key, 0)
            used[key] = k + 1
            parts.extend(failure_mark(x, y + k * 20, fp.no))
    return parts


def _failure_table_cols(graph: RenderGraph) -> list[float]:
    rows = [FP_HEAD] + [("00", fp.kind, fp.target, fp.event, fp.impact or "-")
                        for fp in graph.failure_points]
    cols = [max(text_w(r[k], FP_FONT) for r in rows) + 16 for k in range(len(FP_HEAD))]
    cols[0] = max(cols[0], 52)
    return cols


def _failure_table(graph: RenderGraph, x: float, y: float) -> tuple[list[str], float, float]:
    """図の下の「障害ポイント一覧」(No. / 種別 / 対象 / 想定事象 / 影響)。戻り値は (部品, 幅, 高さ)。"""
    cols = _failure_table_cols(graph)
    w = sum(cols)
    n = len(graph.failure_points)
    parts = [f'<text x="{x:.1f}" y="{y + 14:.1f}" font-size="14" font-weight="700" '
             f'fill="#1e293b">障害ポイント一覧</text>']
    ty = y + 24
    h = FP_ROW_H * (n + 1)
    parts.append(f'<rect x="{x:.1f}" y="{ty:.1f}" width="{w:.1f}" height="{h:.1f}" fill="#ffffff" '
                 f'stroke="#c3ccd6"/>')
    parts.append(f'<rect x="{x:.1f}" y="{ty:.1f}" width="{w:.1f}" height="{FP_ROW_H}" fill="#f1f3f4" '
                 f'stroke="#c3ccd6"/>')
    rows = [FP_HEAD] + [(fp.no, fp.kind, fp.target, fp.event, fp.impact or "-")
                        for fp in graph.failure_points]
    for i, row in enumerate(rows):
        cy = ty + i * FP_ROW_H + FP_ROW_H / 2
        if i:
            parts.append(f'<line x1="{x:.1f}" y1="{ty + i * FP_ROW_H:.1f}" x2="{x + w:.1f}" '
                         f'y2="{ty + i * FP_ROW_H:.1f}" stroke="#e2e8f0"/>')
        cx = x
        for k, cell in enumerate(row):
            if i and k == 0:
                parts.extend(failure_mark(cx + 14, cy, cell))
            else:
                weight = ' font-weight="600"' if i == 0 else ""
                parts.append(f'<text x="{cx + 8:.1f}" y="{cy:.1f}" dominant-baseline="central" '
                             f'font-size="{FP_FONT}"{weight} fill="#1e293b">{_esc(str(cell))}</text>')
            cx += cols[k]
    return parts, w, 24 + h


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


BAND_W = 18.0


def _inner_devices(graph: RenderGraph, layout, dom: str) -> set[str]:
    """IF 単位のドメインで、機器ごと入っているとみなせる機器。

    この図で機器・網とつながる IF (ネイバー関係・配線・回線の端) がすべてそのドメインの
    members にある機器。セグメント側の IF (passive 等) は見ない。ABR のように別のドメインの
    IF を持つ機器は入らない (帯だけで示す)。"""
    ifs = set(graph.domain_ifs.get(dom, []))
    if not ifs:
        return set()
    seen: dict[str, list[bool]] = {}
    for r in layout.routed:
        e = r.edge
        ends = [(e.src, e.src_label, e.dst), (e.dst, e.dst_label, e.src)]
        for nid, label, other in ends:
            p, q = layout.placed.get(nid), layout.placed.get(other)
            if p is None or q is None or p.node.kind not in ("device", "external-device"):
                continue
            if q.node.kind not in ("device", "external-device", "cloud") or not label:
                continue
            seen.setdefault(nid, []).append((nid, label) in ifs)
    return {nid for nid, oks in seen.items() if oks and all(oks)}


def _domain_band_routes(graph: RenderGraph, layout, dom: str,
                        inner: set[str] = frozenset()) -> list[list[tuple[float, float]]]:
    """ドメインに入る線 (link の domain、members の "機器:IF") の経路。

    機器ごと入る機器どうしを同じ拠点の中で結ぶ線は、機器の囲みに入るので帯にしない。"""
    ifs = set(graph.domain_ifs.get(dom, []))
    routes = []
    for r in layout.routed:
        e = r.edge
        if len(r.points) < 2:
            continue
        if e.src in inner and e.dst in inner and (layout.placed[e.src].node.site
                                                  == layout.placed[e.dst].node.site):
            continue
        if (e.domain == dom or (e.src, e.src_label) in ifs or (e.dst, e.dst_label) in ifs):
            routes.append(r.points)
    return routes


def _domain_hulls(graph: RenderGraph, layout, dmap: dict[str, str]) -> list[str]:
    """ドメインの範囲 (I2の対象外: 背面レイヤ)。

    - IF 単位で決まるドメイン (OSPF エリア等: link の domain、members の "機器:IF") は、
      その線に沿った太い帯で塗る。機器全体を囲むと、WAN 側・LAN 側のどの IF まで
      エリアに入るのか読み取れないため
    - 機器単位で決まるドメイン (BGP AS 等: members の機器ID) は、機器を面で囲む
    """
    parts: list[str] = []
    band_labels: list[list[str]] = []
    used_labels: list[tuple[float, float, float]] = []
    for dom in sorted(graph.domains):
        color = dmap[dom]
        inner = _inner_devices(graph, layout, dom)
        routes = _domain_band_routes(graph, layout, dom, inner)
        if routes:
            polylines = "".join(
                f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}"/>'
                for pts in routes)
            # 重なりで濃くならないよう、不透明の帯をまとめてから群ごと薄くする
            parts.append(f'<g class="domain-band" opacity="0.16" fill="none" stroke="{color}" '
                         f'stroke-width="{BAND_W}" stroke-linecap="round" '
                         f'stroke-linejoin="round">{polylines}</g>')
            if not inner:  # 囲みがあれば名前は囲みに付ける
                band_labels.append(_band_label(graph, layout, dom, color, routes, used_labels))
        members = set(graph.domain_members.get(dom, [])) | inner
        # 拠点 (雲は単独) ごとに囲む。拠点をまたぐドメインを1つの凸包で囲むと、
        # 間にある無関係な機器や拠点まで囲んでしまうため
        groups: dict[str, list[tuple[float, float]]] = {}
        pad = 20.0
        for nid in sorted(members):
            p = layout.placed.get(nid)
            if p is None:
                continue
            key = p.node.site or nid
            groups.setdefault(key, []).extend(
                [(p.x - pad, p.y - pad), (p.x + p.w + pad, p.y - pad),
                 (p.x - pad, p.y + p.h + pad), (p.x + p.w + pad, p.y + p.h + pad)])
        # 拠点ごとに分かれた囲みでも、ドメイン名は図に1つだけ (左上の囲みに付ける)。
        # 同じ名前が拠点の数だけ並ぶと煩雑なので、残りの囲みは色と凡例で示す
        hulls = sorted(_merge_row_groups(layout, members, groups),
                       key=lambda cs: (min(x for x, _ in cs), min(y for _, y in cs)))
        for k, corners in enumerate(hulls):
            parts.extend(_one_hull(graph, dom, corners, dmap, used_labels, label=k == 0, layout=layout))
    return parts, [p for lbl in band_labels for p in lbl]


def _merge_row_groups(layout, members: set[str],
                      groups: dict[str, list[tuple[float, float]]]) -> list[list[tuple[float, float]]]:
    """拠点を畳んだ図で、同じ段に隣り合う所属ノード (拠点・雲) の囲みを1つにまとめる。

    拠点ごとに別の囲みにすると、同じドメインの拠点が並ぶ図 (支店共通 AS 等) で
    囲みとドメイン名が拠点の数だけ並んで読めない。間に所属しないノードを挟まず、
    拠点の枠も持たない (機器レベルの図ではない) 囲み同士だけをまとめる。
    """
    def bbox(cs):
        xs, ys = [x for x, _ in cs], [y for _, y in cs]
        return min(xs), min(ys), max(xs), max(ys)

    mergeable = {k for k in groups
                 if k in layout.placed and layout.placed[k].node.site is None}
    others = [(q.x, q.y, q.x + q.w, q.y + q.h) for nid, q in layout.placed.items()
              if nid not in members]
    rows = [[k] for k in groups]
    merged = True
    while merged:
        merged = False
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                if not all(k in mergeable for k in rows[i] + rows[j]):
                    continue
                a = bbox([c for k in rows[i] for c in groups[k]])
                b = bbox([c for k in rows[j] for c in groups[k]])
                if abs(a[1] - b[1]) > 1 or abs(a[3] - b[3]) > 1:
                    continue  # 別の段
                u = (min(a[0], b[0]), a[1], max(a[2], b[2]), a[3])
                if any(o[0] < u[2] and u[0] < o[2] and o[1] < u[3] and u[1] < o[3]
                       for o in others):
                    continue  # 間に所属しないノードがある
                rows[i] += rows.pop(j)
                merged = True
                break
            if merged:
                break
    return [[c for k in row for c in groups[k]] for row in rows]


def _band_label(graph: RenderGraph, layout, dom: str, color: str,
                routes: list[list[tuple[float, float]]],
                used_labels: list[tuple[float, float, float]]) -> list[str]:
    """帯のドメイン名。帯の横 (縦の区間) か上 (横の区間) の、機器の箱と重ならない所に置く。"""
    name = graph.domains[dom]
    lw, lh = text_w(name, 13) + 8, 18.0
    boxes = [(p.x, p.y, p.w, p.h) for p in layout.placed.values()]
    segs = sorted(((a, b) for pts in routes for a, b in zip(pts, pts[1:])),
                  key=lambda ab: -(abs(ab[1][0] - ab[0][0]) + abs(ab[1][1] - ab[0][1])))

    # 線のラベル・IF 名・拠点名にも重ねない (帯の名前が回線やネイバーのラベルに被ると読めないため)
    boxes += [r.label_box for r in layout.routed if r.label_box and r.edge.label]
    boxes += [(x0, y0, x1 - x0, y1 - y0) for x0, y0, x1, y1 in _port_label_boxes(layout)]
    boxes += [(_site_label_x(sb, layout) - 4, sb.y - 26, text_w(sb.label, 14.5) + 8, 24)
              for sb in layout.site_boxes]
    # 帯以外の線と拠点の枠線をまたがない
    band = {(a, b) for pts in routes for a, b in zip(pts, pts[1:])}
    lines = [(a, b) for r in layout.routed for a, b in zip(r.points, r.points[1:])
             if (a, b) not in band]
    for sb in layout.site_boxes:
        c = [(sb.x, sb.y), (sb.x + sb.w, sb.y), (sb.x + sb.w, sb.y + sb.h), (sb.x, sb.y + sb.h)]
        lines += list(zip(c, c[1:] + c[:1]))

    def crosses(x: float, y: float) -> bool:
        for (ax, ay), (bx, by) in lines:
            if abs(ax - bx) < 1:  # 縦
                if x < ax < x + lw and min(ay, by) < y + lh and y < max(ay, by):
                    return True
            elif abs(ay - by) < 1:  # 横
                if y < ay < y + lh and min(ax, bx) < x + lw and x < max(ax, bx):
                    return True
        return False

    def free(x: float, y: float, strict: bool = True) -> bool:
        bs = boxes if strict else boxes[:len(layout.placed)]
        if any(x < bx + bw and bx < x + lw and y < by + bh and by < y + lh
               for bx, by, bw, bh in bs):
            return False
        if strict and crosses(x, y):
            return False
        return not any(abs(y - uy) < lh and x < ux + uw and ux < x + lw
                       for ux, uy, uw in used_labels)

    def cands_of(a, b):
        (ax, ay), (bx, by) = a, b
        for t in (0.5, 0.35, 0.65, 0.2, 0.8):
            mx, my = ax + (bx - ax) * t, ay + (by - ay) * t
            if abs(ax - bx) < 1:
                yield from [(mx + BAND_W / 2 + 2, my - lh / 2), (mx - BAND_W / 2 - 2 - lw, my - lh / 2)]
            else:
                yield from [(mx - lw / 2, my - BAND_W / 2 - lh - 1), (mx - lw / 2, my + BAND_W / 2 + 1)]

    spot = None
    for strict in (True, False):
        for a, b in segs:
            spot = next((c for c in cands_of(a, b) if free(*c, strict=strict)), None)
            if spot:
                break
        if spot:
            break
    if spot is None:
        (ax, ay), _ = segs[0]
        spot = (ax + BAND_W / 2 + 2, ay - lh / 2)
    x, y = spot
    used_labels.append((x, y, lw))
    return [f'<rect x="{x:.1f}" y="{y:.1f}" width="{lw:.1f}" height="{lh:.1f}" rx="4" '
            f'fill="#ffffff" fill-opacity="0.85"/>',
            f'<text x="{x + 4:.1f}" y="{y + 13:.1f}" font-size="13" font-weight="600" '
            f'fill="{color}">{_esc(name)}</text>']


# 線の上に重ねる文字の白縁 (下の線に文字が埋もれないように)
HALO = 'stroke="#ffffff" stroke-width="4" stroke-linejoin="round" paint-order="stroke"'


def _hull_label(graph: RenderGraph, dom: str, color: str, lx: float, ly: float,
                used_labels: list[tuple[float, float, float]]) -> list[str]:
    name = graph.domains[dom]
    lw = text_w(name, 14)
    while any(abs(ly - uy) < 18 and lx < ux + uw and ux < lx + lw for ux, uy, uw in used_labels):
        ly += 18
    used_labels.append((lx, ly, lw))
    return [f'<text class="domain-label" x="{lx:.1f}" y="{ly:.1f}" font-size="14" font-weight="600" '
            f'fill="{color}" opacity="0.85" {HALO}>{_esc(name)}</text>']


def _one_hull(graph: RenderGraph, dom: str, corners: list[tuple[float, float]],
              dmap: dict[str, str], used_labels: list[tuple[float, float, float]],
              label: bool = True, layout=None) -> list[str]:
    parts: list[str] = []
    hull = _hull(corners)
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in hull)
    color = dmap[dom]
    # フラットな単色塗り (太い縁取りは二重の帯=グラデ風に見えるため使わない)
    parts.append(
        f'<polygon class="domain-hull" points="{pts}" fill="{color}" '
        f'fill-opacity="0.09" stroke="{color}" stroke-opacity="0.35" '
        f'stroke-width="1.2" stroke-linejoin="round"/>')
    if not label:
        return parts
    name = graph.domains[dom]
    lw = text_w(name, 14)
    top = min(hull, key=lambda p: (p[1], p[0]))
    lx, ly = top[0] + 6, top[1] - 6
    if layout is not None:
        # 段に並べた図では網の上からも線が入るので、囲みの幅に収まらなければ線の右に続けて書く
        lx = _clear_text_x(layout, lx, max(p[0] for p in hull) + (lw if graph.tiers else 0.0), ly, lw)
    if any(abs(ly - uy) < 18 and lx < ux + uw and ux < lx + lw
           for ux, uy, uw in used_labels):
        # 他ドメインのラベルと重なる場合は面塗りの下端に置く
        bottom = max(hull, key=lambda p: (p[1], -p[0]))
        lx, ly = bottom[0] + 6, bottom[1] + 18
    used_labels.append((lx, ly, lw))
    parts.append(
        f'<text class="domain-label" x="{lx:.1f}" y="{ly:.1f}" font-size="14" '
        f'font-weight="600" fill="{color}" opacity="0.85" {HALO}>'
        f"{_esc(name)}</text>")
    return parts


def _lag_make_room(layout) -> None:
    """LAG メンバーの線ラベル (速度・媒体) を、楕円と LAG 名に重ならない位置へ寄せる。

    横向き: 上から「線ラベル → LAG 名 → 楕円」の順に並べる。
    縦向き: メンバー線の外側 (左、だめなら右) に置き、メンバー線に被せない。"""
    def _hit(a, b):
        return not (a[0] + a[2] < b[0] or b[0] + b[2] < a[0]
                    or a[1] + a[3] < b[1] or b[1] + b[3] < a[1])

    groups: dict[tuple, list] = {}
    for r in layout.routed:
        if r.edge.lag and len(r.points) >= 2:
            groups.setdefault((frozenset((r.edge.src, r.edge.dst)), r.edge.lag), []).append(r)
    for members in groups.values():
        if len(members) < 2:
            continue
        horizontal = all(len(r.points) == 2 and abs(r.points[0][1] - r.points[1][1]) < 1
                         for r in members)
        if horizontal:
            ys = [r.points[0][1] for r in members]
            top = min(ys) - 7 - 21  # 楕円の上端 (min(ys)-7) からさらに LAG 名1行分
            for r in members:
                if r.label_box:
                    x, y, w, h = r.label_box
                    if y + h > top:
                        r.label_box = (x, top - h, w, h)
            continue
        lows = [r.points[0] if r.points[0][1] > r.points[-1][1] else r.points[-1] for r in members]
        xmin, xmax = min(p[0] for p in lows), max(p[0] for p in lows)
        others = ([(p.x, p.y, p.w, p.h) for p in layout.placed.values()]
                  + [r.label_box for r in layout.routed if r.label_box and r not in members])
        for r in members:
            if not r.label_box:
                continue
            x, y, w, h = r.label_box
            if x + w < xmin or x > xmax:
                continue  # 既にメンバー線の外側
            left = (xmin - 6 - w, y, w, h)
            right = (xmax + 6, y, w, h)
            r.label_box = next((c for c in (left, right) if not any(_hit(c, o) for o in others)), left)


def _lag_marks(layout) -> list[str]:
    """LAG メンバー線を楕円で束ね、LAG 名と本数を添える (物理図の LAG 表記)。

    速度・媒体はケーブルの線ラベルが持つ。ここでは重ねて書かない。
    楕円と LAG 名は、線ラベル・ポート名・他の線と重ならない位置を選ぶ。
    """
    groups: dict[tuple, list] = {}
    for r in layout.routed:
        if r.edge.lag and len(r.points) >= 2:
            key = (frozenset((r.edge.src, r.edge.dst)), r.edge.lag)
            groups.setdefault(key, []).append(r)

    def _hit(a, b):
        return not (a[0] + a[2] < b[0] or b[0] + b[2] < a[0]
                    or a[1] + a[3] < b[1] or b[1] + b[3] < a[1])

    texts: list[tuple] = []  # 先に置いた LAG 名の矩形
    port_boxes = []
    for r in layout.routed:
        for plabel, above in ((r.src_port_label, False), (r.dst_port_label, True)):
            if plabel:
                x, y, t = plabel
                n = t.count("\n")
                dy = -5 - n * PORT_LINE_H if above else 13
                port_boxes.append((x + 4, y + dy - 10, port_text_w(t), 12 + n * PORT_LINE_H))
    label_boxes = [r.label_box for r in layout.routed if r.label_box]
    node_boxes = [(p.x, p.y, p.w, p.h) for p in layout.placed.values()]

    parts: list[str] = []
    for (_, lag), members in groups.items():
        horizontal = all(len(r.points) == 2 and abs(r.points[0][1] - r.points[1][1]) < 1
                         for r in members)
        lines = [(min(p[0] for p in r.points) - 1, min(p[1] for p in r.points),
                  max(p[0] for p in r.points) - min(p[0] for p in r.points) + 2,
                  max(p[1] for p in r.points) - min(p[1] for p in r.points))
                 for r in layout.routed if r not in members]
        if horizontal:
            xa = max(min(r.points[0][0], r.points[1][0]) for r in members)
            xb = min(max(r.points[0][0], r.points[1][0]) for r in members)
            ys = [r.points[0][1] for r in members]
            ry = (max(ys) - min(ys)) / 2 + 7
            rx = 9.0
            cy = sum(ys) / len(ys)
            mid = (xa + xb) / 2
            cands = [mid + d for d in (0, -20, 20, -40, 40, -60, 60)
                     if xa + rx + 2 <= mid + d <= xb - rx - 2] or [mid]
            centers = [(x, cy) for x in cands]
        else:
            segs = []
            for r in members:
                low, prev = ((r.points[0], r.points[1]) if r.points[0][1] > r.points[-1][1]
                             else (r.points[-1], r.points[-2]))
                segs.append((low, prev))
            xs = [low[0] for low, _ in segs]
            rx = (max(xs) - min(xs)) / 2 + 9
            ry = 7.0
            cx = sum(xs) / len(xs)
            y_low = min(low[1] for low, _ in segs) - 22          # ポート名より上
            y_high = max(prev[1] for _, prev in segs) + ry + 2   # 最後の縦区間の上端
            first = min(y_low, max(y_high, y_low + 22 - 30))
            centers = [(cx, y) for y in [first - d for d in range(0, 400, 8)]
                       if y >= y_high] or [(cx, first)]
        blockers = label_boxes + port_boxes + lines
        others = blockers + node_boxes + texts
        text = f"{lag} ×{len(members)}"
        note = next((r.edge.vlan_note for r in members if r.edge.vlan_note), None)
        if horizontal and note:
            text += f" {note}"  # 横の LAG は IF 名の行が詰まるので、Trunk の印は LAG 名に並べる
        tw = text_w(text, 11.5)

        def _opts(cx, cy):
            # (x, y, anchor, 矩形)。横向きの LAG は線の上下、縦向きは楕円の左右に置く
            side = [(cx + rx + 5, cy + 4, "start", (cx + rx + 5, cy - 9, tw, 16)),
                    (cx - rx - 5, cy + 4, "end", (cx - rx - 5 - tw, cy - 9, tw, 16))]
            vert = [(cx, cy - ry - 5, "middle", (cx - tw / 2, cy - ry - 19, tw, 16)),
                    (cx, cy + ry + 14, "middle", (cx - tw / 2, cy + ry, tw, 16))]
            return vert if horizontal else side + vert

        found = None
        for c in centers:
            ebox = (c[0] - rx, c[1] - ry, 2 * rx, 2 * ry)
            if any(_hit(ebox, o) for o in blockers):
                continue
            o = next((o for o in _opts(*c) if not any(_hit(o[3], b) for b in others)), None)
            if o:
                found = (c, o)
                break
        if found is None:
            c = next((c for c in centers
                      if not any(_hit((c[0] - rx, c[1] - ry, 2 * rx, 2 * ry), o) for o in blockers)),
                     centers[0])
            found = (c, _opts(*c)[0])
        (cx, cy), choice = found
        texts.append(choice[3])
        parts.append(f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" '
                     f'fill="none" stroke="#1e293b" stroke-width="1.3"/>')
        parts.append(f'<text x="{choice[0]:.1f}" y="{choice[1]:.1f}" font-size="11.5" '
                     f'font-weight="600" text-anchor="{choice[2]}" fill="#1e293b">'
                     + (f'{_esc(f"{lag} ×{len(members)}")} <tspan fill="{VLAN_COLOR}">{_esc(note)}</tspan>'
                        if horizontal and note else _esc(text)) + '</text>')
    return parts


def _clear_text_x(layout, left: float, right: float, baseline: float, w: float) -> float:
    """幅 w の文字の左端。縦に通る線と重なるときは、線の間の空いた所へずらす (無ければ left のまま)。"""
    lines = []
    for r in layout.routed:
        half = line_half_w(r.edge) + 4
        for (xa, ya), (xb, yb) in zip(r.points, r.points[1:]):
            if abs(xa - xb) < 1 and min(ya, yb) < baseline + 3 and max(ya, yb) > baseline - 13:
                lines.append((xa - half, xa + half))
    for x in [left] + sorted(b for _, b in lines if b > left):
        if x + w <= right and all(x + w <= a or x >= b for a, b in lines):
            return x
    return left


def _site_label_x(box, layout) -> float:
    return _clear_text_x(layout, box.x + 4, box.x + box.w, box.y - 8, text_w(box.label, 14.5))


def _badge_svg(cx: float, cy: float, n: int | str, color: str, opacity: float = 1.0) -> list[str]:
    """回線の番号札。線の上に置き、図の下の対応表と番号で結ぶ。「1–8」のような範囲は横長にする。"""
    half = max(9.0, text_w(str(n), 11) / 2 + 6) if len(str(n)) > 2 else 9.0
    return [f'<rect x="{cx - half:.1f}" y="{cy - 9:.1f}" width="{half * 2:.1f}" height="18" rx="9" '
            f'fill="#ffffff" stroke="{color}" stroke-width="2" opacity="{opacity}"/>',
            f'<text x="{cx:.1f}" y="{cy:.1f}" text-anchor="middle" dominant-baseline="central" '
            f'font-size="11" font-weight="700" fill="#1e293b" opacity="{opacity}">{n}</text>']


def _note_text(layout, r: RoutedEdge) -> str:
    def name(nid: str) -> str:
        p = layout.placed.get(nid)
        return p.node.label.split("\n")[0] if p else nid
    label = " ".join((r.edge.label or "").split("\n"))
    if r.edge.type == "static":
        return f"{name(r.edge.src)} → {name(r.edge.dst)}：{label}"
    if r.note_ends and all(nid in layout.placed for p in r.note_ends for nid in p):
        hubs = set(r.note_ends[0]).intersection(*r.note_ends[1:])
        if hubs:  # 1台から同じ名前のトンネルが何本も出るときは、対向を並べて書く
            hub = next(nid for nid in r.note_ends[0] if nid in hubs)
            far = [name(b if a == hub else a) for a, b in r.note_ends]
            more = f" 他{len(far) - 4}" if len(far) > 5 else ""
            return f"{name(hub)} – {', '.join(far[:4] if more else far)}{more}：{label}"
    if r.note_shared:  # 同じ網への同じ内容の回線は1行にまとめる
        cloud = next((n for n in (r.edge.src, r.edge.dst)
                      if n in layout.placed and layout.placed[n].node.kind == "cloud"), r.edge.src)
        return f"{name(cloud)}：{label}"
    return f"{name(r.edge.src)} – {name(r.edge.dst)}：{label}"


def _notes_width(layout) -> float:
    if not layout.notes:
        return 0.0
    return max(text_w(_note_text(layout, r), 12.5) for _, r in layout.notes) + 72


def _notes(layout, dmap: dict[str, str]) -> list[str]:
    """番号札の対応表 (番号・線種の見本・両端・回線名)。"""
    parts: list[str] = []
    x, y = layout.notes_xy
    for k, (n, r) in enumerate(layout.notes):
        cy = y + k * 22 + 11
        color, width, dash, _, _ = _edge_attrs(r.edge, dmap)
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        parts.extend(_badge_svg(x + 9, cy, n, color))
        if r.edge.tunnels or r.edge.type == "tunnel":
            parts.extend(_tube_svg([(x + 24, cy), (x + 52, cy)], 1.0, r.edge.encap))
            if "ipsec" in r.edge.encap:
                parts.extend(_lock_svg(x + 38, cy, 1.0, 0.8))
        if r.edge.type != "tunnel":
            parts.append(f'<line x1="{x + 24:.1f}" y1="{cy:.1f}" x2="{x + 52:.1f}" y2="{cy:.1f}" '
                         f'stroke="{color}" stroke-width="{min(width, 3.0)}"{dash_attr}/>')
        parts.append(f'<text x="{x + 60:.1f}" y="{cy:.1f}" dominant-baseline="central" '
                     f'font-size="12.5" fill="#1e293b">{_esc(_note_text(layout, r))}</text>')
    return parts


ZONE_COLORS = {"untrust": "#d93025", "dmz": "#e37400", "trust": "#188038", "other": "#1a73e8"}
ZONE_PAD = 12.0


def _zone_outline(placed: list) -> list[tuple[float, float]]:
    """ゾーンの囲みの輪郭。段ごとに所属ノードの左右の範囲をとり、上下の段とは
    段の間の中ほどで段差をつけてつなぐ (凸包だと隣のゾーンの機器まで囲んでしまうため)。"""
    rows: dict[float, list] = {}
    for p in placed:
        rows.setdefault(round(p.y), []).append(p)
    if not rows:
        return []
    bands = []  # (上端, 下端, 左, 右)
    for y in sorted(rows):
        ps = rows[y]
        bands.append([min(p.y for p in ps) - ZONE_PAD, max(p.y + p.h for p in ps) + ZONE_PAD,
                      min(p.x for p in ps) - ZONE_PAD, max(p.x + p.w for p in ps) + ZONE_PAD])
    for a, b in zip(bands, bands[1:]):  # 段の間は中ほどまで伸ばしてつなぐ
        mid = (a[1] + b[0]) / 2
        a[1], b[0] = mid, mid
    left = [pt for top, bot, lx, _ in bands for pt in ((lx, top), (lx, bot))]
    right = [pt for top, bot, _, rx in reversed(bands) for pt in ((rx, bot), (rx, top))]
    return left + right


def _zone_hulls(graph: RenderGraph, layout) -> list[str]:
    """セキュリティゾーンの範囲: 所属する機器・セグメント・網を点線の面で囲み、
    左上にゾーン名を書く。FW 自身は境界なので囲まない。"""
    parts: list[str] = []
    labels: list[str] = []
    used: list[tuple[float, float, float, float]] = []
    boxes = [(p.x, p.y, p.w, p.h) for p in layout.placed.values()]
    for r in layout.routed:  # 端点の IF 名
        for plabel, above in ((r.src_port_label, False), (r.dst_port_label, True)):
            if plabel:
                x, y, t = plabel
                n = t.count("\n")
                dy = -5 - n * PORT_LINE_H if above else 13
                boxes.append((x + 2, y + dy - 11, port_text_w(t) + 4, 13 + n * PORT_LINE_H))
    for zid, groups in graph.zone_members.items():
        name, level = graph.zones[zid]
        color = ZONE_COLORS.get(level, ZONE_COLORS["other"])
        for members in groups:
            hull = _zone_outline([layout.placed[n] for n in members if n in layout.placed])
            if not hull:
                continue
            pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in hull)
            parts.append(f'<polygon class="zone" points="{pts}" fill="{color}" fill-opacity="0.06" '
                         f'stroke="{color}" stroke-width="1.6" stroke-dasharray="8 4" '
                         f'stroke-linejoin="round"/>')
            # ゾーン名: 囲みの上端の左寄り。機器の箱や他のゾーン名と重なれば下へずらす
            text = f"{name} ゾーン"
            lw, lh = text_w(text, 13) + 10, 18.0
            top = min(hull, key=lambda q: (q[1], q[0]))
            # 枠線にまたがるタブとして置く。上辺に沿って右へ、だめなら下辺、上辺の外側、
            # それでもだめなら左辺の外へ。機器の箱・IF 名・他のゾーン名とは重ねない
            top_y = top[1]
            left_x = min(x for x, y in hull if abs(y - top_y) < 1)
            right_x = max(x for x, y in hull if abs(y - top_y) < 1)
            xs = [left_x + 8 + k * 12 for k in range(int(max(0, right_x - left_x - lw - 16) // 12) + 1)]
            bot_y = max(y for _, y in hull)
            bl = min(x for x, y in hull if abs(y - bot_y) < 1)
            br = max(x for x, y in hull if abs(y - bot_y) < 1)
            xb = [bl + 8 + k * 12 for k in range(int(max(0, br - bl - lw - 16) // 12) + 1)]
            cands = ([(x, top_y - lh / 2) for x in xs] + [(x, bot_y - lh / 2) for x in xb]
                     + [(x, top_y - lh - 3) for x in xs]
                     + [(left_x - lw - 4, top_y + k * 12) for k in range(6)])
            lx, ly = next((c for c in cands
                           if not any(c[0] < b[0] + b[2] and b[0] < c[0] + lw and
                                      c[1] < b[1] + b[3] and b[1] < c[1] + lh for b in boxes + used)),
                          cands[0])
            used.append((lx, ly, lw, lh))
            labels.append(f'<rect x="{lx:.1f}" y="{ly:.1f}" width="{lw:.1f}" height="{lh:.1f}" rx="4" '
                          f'fill="#ffffff" fill-opacity="0.9" stroke="{color}" stroke-width="1"/>')
            labels.append(f'<text x="{lx + 5:.1f}" y="{ly + 13:.1f}" font-size="13" font-weight="700" '
                          f'fill="{color}">{_esc(text)}</text>')
    return parts, labels


def _hull_top(graph: RenderGraph, layout) -> float:
    """ドメイン面塗りのラベルを含む最上端のy (面塗りが無ければ inf)。"""
    tops = [min(p[1] for p in pts) - BAND_W / 2 - 2
            for dom in graph.domains for pts in _domain_band_routes(graph, layout, dom)]
    tops += [layout.placed[n].y - 20.0 - 22.0
             for members in graph.domain_members.values()
             for n in members if n in layout.placed]
    tops += [layout.placed[n].y - ZONE_PAD - 12.0
             for groups in graph.zone_members.values() for members in groups
             for n in members if n in layout.placed]
    return min(tops) if tops else float("inf")


STATIC_LEGEND = "静的経路 (→ ネクストホップ)"
STATIC_BACKUP_LEGEND = "静的経路の副系 (フローティング)"
FHRP_LEGEND = "GW 冗長の仮想ゲートウェイ (VIP)"
FHRP_COLOR = "#00695c"
VLAN_COLOR = "#3949ab"   # 配線の VLAN (access / trunk)


def _legend_names(graph: RenderGraph) -> list[str]:
    static = [STATIC_LEGEND] if any(e.type == "static" and not e.backup for e in graph.edges) else []
    if any(e.type == "static" and e.backup for e in graph.edges):
        static.append(STATIC_BACKUP_LEGEND)
    if any(n.kind == "vip" for n in graph.nodes):
        static.append(FHRP_LEGEND)
    if (graph.failure_points or any(n.emphasis == "failed" for n in graph.nodes)
            or any(e.emphasis == "failed" for e in graph.edges)):
        static.append(FAIL_LEGEND)
    return ([graph.domains[d] for d in sorted(graph.domains)] + [t for t, _ in _tunnel_legend(graph)]
            + [graph.vlans[v] for v in sorted(graph.vlans)] + static
            + [ROLE_NAMES[r] for r in _legend_roles(graph)])


def _tunnel_legend(graph: RenderGraph) -> list[tuple[str, tuple[str, ...]]]:
    """凡例のトンネルの行 (文字, カプセル化)。回線を管で包む図はトンネルごと (名前と両端、
    名前に種類が無ければ種類を添える)。論理図は線に名前があるので、管の種類ごとに1行。"""
    if graph.tunnels:
        out = []
        for text, encap in zip(graph.tunnels, graph.tunnel_encaps or [()] * len(graph.tunnels)):
            kind = encap_name(encap) if encap else ""
            name = text.split("：")[0]
            if kind and not all(ENCAP_NAMES[e].lower() in name.lower() for e in encap):
                text += f"（{kind}）"
            out.append((text, encap))
        return out
    kinds: list[tuple[str, ...]] = []
    for e in graph.edges:
        if e.type == "tunnel" and e.encap and e.encap not in kinds:
            kinds.append(e.encap)
    return [(f"{encap_name(k)} トンネル", k) for k in kinds]


def _legend_roles(graph: RenderGraph) -> list[str]:
    """凡例に載せる機器種別 (図に出てくるものだけ、ROLE_NAMES の順)。"""
    present = {n.role for n in graph.nodes if has_role_icon(n)}
    return [r for r in ROLE_NAMES if r in present]


def _legend_width(graph: RenderGraph) -> float:
    names = _legend_names(graph)
    if not names:
        return 0.0
    return max(text_w(n, 13) for n in names) + 64


LEGEND_ITEM_GAP = 22.0  # 横並びの凡例の項目の間


def _legend_slots(graph: RenderGraph, x: float, y: float,
                  max_w: float = 0.0) -> tuple[list[tuple[float, float]], float, float]:
    """凡例の各項目の (見本の左端 x, 文字のベースライン y) と、凡例の枠の幅・高さ。

    graph.legend が right なら縦に1列。bottom なら「凡例」の後ろに横に並べ、max_w を超える所で折り返す (枠の右端が図の右余白の内側に収まるよう、呼び出し側は図の幅から左右の余白を引いて渡す)。"""
    names = _legend_names(graph)
    if graph.legend != "bottom":
        return ([(x, y + 38 + i * 20) for i in range(len(names))],
                _legend_width(graph), 20 * len(names) + 30)
    head = 12 + text_w("凡例", 12) + 10
    cx, row, slots, right = x + head, 0, [], x + head
    for n in names:
        iw = 48 + text_w(n, 12.5)
        if cx + iw > x + max(max_w, head + iw) and cx > x + head:
            cx, row = x + head, row + 1
        slots.append((cx - 12, y + 21 + row * 22))
        right = max(right, cx + iw)
        cx += iw + LEGEND_ITEM_GAP
    return slots, right - x + 12, 30 + row * 22


def _legend_origin(graph: RenderGraph, layout, bottom: float = 0.0) -> tuple[float, float]:
    """凡例の枠の左上。right は図の右外側、bottom は図 (と下に置いた表) の下。"""
    if graph.legend == "bottom":
        return 40.0, max(layout.height, bottom) + 8
    return layout.width + 10, 42.0


def _legend(graph: RenderGraph, layout, dmap: dict[str, str], bottom: float = 0.0) -> list[str]:
    names = _legend_names(graph)
    if not names:
        return []
    # 凡例は図の外側 (右か下) に置く (面塗り・ノードと重ねない)
    x, y = _legend_origin(graph, layout, bottom)
    slots, w, h = _legend_slots(graph, x, y, layout.width - 92)
    hy = y + 19 if graph.legend != "bottom" else slots[0][1]
    parts = [f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h}" rx="8" '
             f'fill="#ffffff" stroke="#c3ccd6"/>',
             f'<text x="{x + 12:.1f}" y="{hy:.1f}" font-size="12" '
             f'fill="#64748b">凡例</text>']
    for i, dom in enumerate(sorted(graph.domains)):
        x, ly = slots[i]
        if any(e.domain == dom for e in graph.edges) or dom in graph.domain_ifs:
            # 帯で塗るドメイン: 帯の見本 (線付き)
            parts.append(f'<line x1="{x + 16:.1f}" y1="{ly - 4:.1f}" x2="{x + 36:.1f}" '
                         f'y2="{ly - 4:.1f}" stroke="{dmap[dom]}" stroke-width="12" '
                         f'stroke-linecap="round" opacity="0.16"/>')
            parts.append(f'<line x1="{x + 12:.1f}" y1="{ly - 4:.1f}" x2="{x + 40:.1f}" '
                         f'y2="{ly - 4:.1f}" stroke="{dmap[dom]}" stroke-width="2"/>')
        else:  # 機器単位の所属 (BGP AS 等) は線を持たないので面塗りの見本
            parts.append(f'<rect x="{x + 12:.1f}" y="{ly - 10:.1f}" width="28" height="12" rx="3" '
                         f'fill="{dmap[dom]}" fill-opacity="0.12" stroke="{dmap[dom]}" '
                         f'stroke-opacity="0.5"/>')
        parts.append(f'<text x="{x + 48:.1f}" y="{ly:.1f}" font-size="12.5" '
                     f'fill="#1e293b">{_esc(graph.domains[dom])}</text>')
    tunnel_rows = _tunnel_legend(graph)
    for j, (name, encap) in enumerate(tunnel_rows):
        x, ly = slots[len(graph.domains) + j]
        parts.extend(_tube_svg([(x + 12, ly - 4), (x + 40, ly - 4)], 1.0, encap))
        if "ipsec" in encap:
            parts.extend(_lock_svg(x + 26, ly - 4, 1.0, 0.8))
        parts.append(f'<text x="{x + 48:.1f}" y="{ly:.1f}" font-size="12.5" '
                     f'fill="#1e293b">{_esc(name)}</text>')
    vmap = vlan_colors(graph)
    for k, v in enumerate(sorted(graph.vlans)):
        x, ly = slots[len(graph.domains) + len(tunnel_rows) + k]
        parts.append(f'<line x1="{x + 12:.1f}" y1="{ly - 4:.1f}" x2="{x + 40:.1f}" '
                     f'y2="{ly - 4:.1f}" stroke="{vmap[v]}" stroke-width="2.6"/>')
        parts.append(f'<text x="{x + 48:.1f}" y="{ly:.1f}" font-size="12.5" '
                     f'fill="#1e293b">{_esc(graph.vlans[v])}</text>')
    if STATIC_LEGEND in names:
        x, ly = slots[names.index(STATIC_LEGEND)]
        mid = f"arrow-{STATIC_COLOR.lstrip('#')}"
        parts.append(f'<line x1="{x + 12:.1f}" y1="{ly - 4:.1f}" x2="{x + 40:.1f}" y2="{ly - 4:.1f}" '
                     f'stroke="{STATIC_COLOR}" stroke-width="1.6" marker-end="url(#{mid})"/>')
        parts.append(f'<text x="{x + 48:.1f}" y="{ly:.1f}" font-size="12.5" '
                     f'fill="#1e293b">{_esc(STATIC_LEGEND)}</text>')
    for role in _legend_roles(graph):
        x, ly = slots[names.index(ROLE_NAMES[role])]
        color = _ROLE_FILL[role][1]
        parts.append(f'<g transform="translate({x + 18:.1f},{ly - 12:.1f}) scale(0.8)">'
                     f'{_role_icon(role, 0, 0, color)}</g>')
        parts.append(f'<text x="{x + 48:.1f}" y="{ly:.1f}" font-size="12.5" '
                     f'fill="#1e293b">{_esc(ROLE_NAMES[role])}</text>')
    if FHRP_LEGEND in names:
        x, ly = slots[names.index(FHRP_LEGEND)]
        parts.append(f'<ellipse cx="{x + 26:.1f}" cy="{ly - 4:.1f}" rx="14" ry="7" '
                     f'fill="#e0f2f1" stroke="{FHRP_COLOR}" stroke-width="1.2" '
                     f'stroke-dasharray="4 2"/>')
        parts.append(f'<text x="{x + 48:.1f}" y="{ly:.1f}" font-size="12.5" '
                     f'fill="#1e293b">{_esc(FHRP_LEGEND)}</text>')
    if FAIL_LEGEND in names:
        x, ly = slots[names.index(FAIL_LEGEND)]
        parts.append(f'<g transform="translate({x + 26:.1f},{ly - 4:.1f}) scale(0.8)">'
                     + "".join(failure_mark(0, 0)) + '</g>')
        parts.append(f'<text x="{x + 48:.1f}" y="{ly:.1f}" font-size="12.5" '
                     f'fill="#1e293b">{_esc(FAIL_LEGEND)}</text>')
    if STATIC_BACKUP_LEGEND in names:
        x, ly = slots[names.index(STATIC_BACKUP_LEGEND)]
        mid = f"arrow-{STATIC_COLOR.lstrip('#')}"
        parts.append(f'<line x1="{x + 12:.1f}" y1="{ly - 4:.1f}" x2="{x + 40:.1f}" y2="{ly - 4:.1f}" '
                     f'stroke="{STATIC_COLOR}" stroke-width="1.6" stroke-dasharray="6 4" '
                     f'marker-end="url(#{mid})"/>')
        parts.append(f'<text x="{x + 48:.1f}" y="{ly:.1f}" font-size="12.5" '
                     f'fill="#1e293b">{_esc(STATIC_BACKUP_LEGEND)}</text>')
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
    site_label_parts: list[str] = []
    for box in layout.site_boxes:
        parts.append(
            f'<rect x="{box.x:.1f}" y="{box.y:.1f}" width="{box.w:.1f}" '
            f'height="{box.h:.1f}" rx="6" fill="#f7f9fc" stroke="#8fa8c4"/>')
        # 拠点名は線の後に白縁付きで描く (拠点へ入る線が拠点名を横切って読めなくならないように)
        site_label_parts.append(
            f'<text x="{_site_label_x(box, layout):.1f}" y="{box.y - 8:.1f}" font-size="14.5" '
            f'font-weight="600" fill="#33475b" {HALO}>{_esc(box.label)}</text>')
    hull_parts, band_label_parts = _domain_hulls(graph, layout, dmap)
    # 面塗りは拠点枠の上・線の下。範囲の名前 (BGP AS 等) は線に隠れないよう線の後に白縁付きで描く
    hull_label_parts = [p for p in hull_parts if p.startswith('<text class="domain-label"')]
    parts.extend(p for p in hull_parts if not p.startswith('<text class="domain-label"'))
    zone_parts, zone_label_parts = _zone_hulls(graph, layout)
    parts.extend(zone_parts)
    _lag_make_room(layout)
    marker_ids: set[str] = set()
    vmap = vlan_colors(graph)
    edge_parts: list[str] = []
    # 管はすべての線の下に先に描く (管を横切る他の回線が途切れて見えないように)
    for r in layout.routed:
        if r.edge.type == "tunnel" or r.edge.tunnels:
            _, _, _, opacity, _ = _edge_attrs(r.edge, dmap)
            edge_parts.extend(_tube_svg(r.points, opacity, r.edge.encap))
    for r in sorted(layout.routed, key=lambda r: 1 if r.edge.emphasis == "path" else 0):
        edge_parts.extend(_edge_svg(r, marker_ids, dmap, skip_tube=True, vmap=vmap))
    # IPsec の管には鍵の印 (線の上、ラベル・番号札を避けた所)
    locks: list[tuple[float, float, float, float]] = []
    cloud_ids = {n.id for n in graph.nodes if n.kind == "cloud"}
    for r in layout.routed:
        if (r.edge.type == "tunnel" or r.edge.tunnels) and "ipsec" in r.edge.encap:
            pos = _lock_pos(r, locks, end_at_dst=r.edge.src in cloud_ids)
            if pos:
                _, _, _, opacity, _ = _edge_attrs(r.edge, dmap)
                edge_parts.extend(_lock_svg(pos[0], pos[1], opacity, 1.25))
                locks.append((pos[0] - 10, pos[1] - 12, 20, 24))
    parts.extend(edge_parts)
    parts.extend(site_label_parts)
    parts.extend(band_label_parts)  # 帯のドメイン名は線の上・機器の下
    parts.extend(hull_label_parts)
    parts.extend(_lag_marks(layout))
    legend_rect = None
    if _legend_names(graph) and graph.legend != "bottom":
        legend_rect = (layout.width + 10, 42.0, _legend_width(graph), 20 * len(_legend_names(graph)) + 30)
    nat_parts, nat_rects = _nat_tables(layout, legend_rect)
    if graph.legend != "bottom":
        parts.extend(_legend(graph, layout, dmap))
    parts.extend(_notes(layout, dmap))
    for p in layout.placed.values():
        parts.extend(_node_svg(p))
    parts.extend(zone_label_parts)  # ゾーン名は機器の箱より手前 (隠れないように)
    parts.extend(nat_parts)  # NAT 変換表は機器の箱より手前 (箱に隠れないように)
    # 障害の✕印は最前面。線の印 (リンクダウン・障害回線) は線・IF 名・箱を避けて置く
    for r in layout.routed:
        if r.edge.emphasis == "failed" and len(r.points) >= 2:
            parts.extend(failure_mark(*edge_mark_xy(r, layout)))
    parts.extend(_failure_point_marks(graph, layout))
    fp_rect = None
    if graph.failure_points:
        fy = max([layout.height] + [ny + nh + 16 for _, ny, _, nh in nat_rects])
        fparts, fw, fh = _failure_table(graph, 40.0, fy)
        parts.extend(fparts)
        fp_rect = (40.0, fy, fw, fh)
    legend_box = None
    if graph.legend == "bottom" and _legend_names(graph):
        # 図の下 (障害ポイント一覧・図の下に回した NAT 変換表があればその下) に横並びで置く
        below = max([layout.height] + [ny + nh + 8 for _, ny, _, nh in nat_rects]
                    + ([fp_rect[1] + fp_rect[3] + 8] if fp_rect else []))
        parts.extend(_legend(graph, layout, dmap, below))
        lx, ly = _legend_origin(graph, layout, below)
        _, lw, lh = _legend_slots(graph, lx, ly, layout.width - 92)
        legend_box = (lx, ly, lw, lh)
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
    if legend_box:
        x1 = max(x1, legend_box[0] + legend_box[2] + 16)
        h = max(h, legend_box[1] + legend_box[3] + 16)
    elif _legend_names(graph):
        x1 = max(x1, layout.width + 10 + _legend_width(graph) + 16)
    if layout.notes:
        x1 = max(x1, layout.notes_xy[0] + _notes_width(layout) + 16)
    if fp_rect:
        x1 = max(x1, fp_rect[0] + fp_rect[2] + 16)
        h = max(h, fp_rect[1] + fp_rect[3] + 20)
    for nx, ny, nw, nh in nat_rects:  # NAT 変換表が図の外にはみ出す分も描画範囲に入れる
        x0, x1 = min(x0, nx - 10), max(x1, nx + nw + 10)
        h = max(h, ny + nh + 10)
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
