"""Embedded line icons and the MetaClean application mark.

All artwork is generated locally.  The GUI never downloads icons or loads
remote resources.
"""

from __future__ import annotations

from typing import Dict

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer


_SVG_TEMPLATE = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
    'fill="none" stroke="{color}" stroke-width="1.7" '
    'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
)

_ICONS: Dict[str, str] = {
    "dashboard": (
        '<rect x="3" y="3" width="7" height="7" rx="2"/>'
        '<rect x="14" y="3" width="7" height="7" rx="2"/>'
        '<rect x="3" y="14" width="7" height="7" rx="2"/>'
        '<rect x="14" y="14" width="7" height="7" rx="2"/>'
    ),
    "scan": (
        '<path d="M4 8V6a2 2 0 0 1 2-2h2"/>'
        '<path d="M16 4h2a2 2 0 0 1 2 2v2"/>'
        '<path d="M20 16v2a2 2 0 0 1-2 2h-2"/>'
        '<path d="M8 20H6a2 2 0 0 1-2-2v-2"/>'
        '<circle cx="11" cy="11" r="3.4"/>'
        '<path d="m13.6 13.6 2.8 2.8"/>'
    ),
    "clean": (
        '<path d="M12 3l1.6 4.3L18 9l-4.4 1.7L12 15l-1.6-4.3L6 9l4.4-1.7z"/>'
        '<path d="M18.5 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z"/>'
        '<path d="M5 15.5l.6 1.7 1.7.6-1.7.6L5 20l-.6-1.6-1.7-.6 1.7-.6z"/>'
    ),
    "verify": (
        '<path d="M12 3l7 3v5.3c0 4.2-2.8 7.6-7 9.7-4.2-2.1-7-5.5-7-9.7V6z"/>'
        '<path d="m8.8 12 2.2 2.2 4.4-4.5"/>'
    ),
    "batch": (
        '<path d="m12 3 8 4.3-8 4.3-8-4.3z"/>'
        '<path d="m4 12 8 4.3 8-4.3"/>'
        '<path d="m4 16.5 8 4.3 8-4.3"/>'
    ),
    "reports": (
        '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
        '<path d="M14 3v5h5"/>'
        '<path d="M9 13h6"/><path d="M9 17h6"/><path d="M9 9h2"/>'
    ),
    "settings": (
        '<path d="M4 6h9"/><path d="M17 6h3"/>'
        '<path d="M4 12h3"/><path d="M11 12h9"/>'
        '<path d="M4 18h11"/><path d="M19 18h1"/>'
        '<circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/>'
        '<circle cx="17" cy="18" r="2"/>'
    ),
    "about": (
        '<circle cx="12" cy="12" r="9"/>'
        '<path d="M12 11v6"/><path d="M12 7.5h.01"/>'
    ),
    "search": (
        '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4 4"/>'
    ),
    "file": (
        '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
        '<path d="M14 3v5h5"/>'
    ),
    "copy": (
        '<rect x="9" y="9" width="11" height="11" rx="2"/>'
        '<path d="M15 9V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h3"/>'
    ),
    "image": (
        '<rect x="3" y="4" width="18" height="16" rx="2.5"/>'
        '<circle cx="8.5" cy="9" r="1.5"/>'
        '<path d="m4 17 4.6-4.6a2 2 0 0 1 2.8 0L16 17"/>'
        '<path d="m14 15 1.8-1.8a2 2 0 0 1 2.8 0L21 15.6"/>'
    ),
    "folder": (
        '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
    ),
    "refresh": (
        '<path d="M20 11a8 8 0 0 0-14.5-4L3 10"/>'
        '<path d="M3 4v6h6"/>'
        '<path d="M4 13a8 8 0 0 0 14.5 4L21 14"/>'
        '<path d="M21 20v-6h-6"/>'
    ),
    "clock": (
        '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'
    ),
    "alert": (
        '<path d="M12 3 2.8 19a1.6 1.6 0 0 0 1.4 2h15.6a1.6 1.6 0 0 0 1.4-2z"/>'
        '<path d="M12 9v4"/><path d="M12 17h.01"/>'
    ),
    # A stop-sign octagon, visually distinct from the warning triangle so that
    # errors never rely on colour alone (L8).
    "error": (
        '<path d="M8.2 3h7.6L21 8.2v7.6L15.8 21H8.2L3 15.8V8.2z"/>'
        '<path d="m9 9 6 6"/><path d="m15 9-6 6"/>'
    ),
    "check": ('<path d="m5 12 4.5 4.5L19 7"/>'),
    "close": ('<path d="M6 6l12 12"/><path d="M18 6 6 18"/>'),
    "sun": (
        '<circle cx="12" cy="12" r="4"/>'
        '<path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.9 4.9 1.4 1.4"/>'
        '<path d="m17.7 17.7 1.4 1.4"/><path d="M2 12h2"/><path d="M20 12h2"/>'
        '<path d="m4.9 19.1 1.4-1.4"/><path d="m17.7 6.3 1.4-1.4"/>'
    ),
    "moon": ('<path d="M20 15.2A8.5 8.5 0 0 1 8.8 4 8.5 8.5 0 1 0 20 15.2z"/>'),
    "shield": (
        '<path d="M12 3l7 3v5.3c0 4.2-2.8 7.6-7 9.7-4.2-2.1-7-5.5-7-9.7V6z"/>'
    ),
    "share": (
        '<circle cx="6" cy="12" r="2.4"/>'
        '<circle cx="17.5" cy="5.5" r="2.4"/>'
        '<circle cx="17.5" cy="18.5" r="2.4"/>'
        '<path d="m8.1 10.9 7.2-4.2"/><path d="m8.1 13.1 7.2 4.2"/>'
    ),
    "lock": (
        '<rect x="5" y="10" width="14" height="10" rx="2"/>'
        '<path d="M8 10V7a4 4 0 0 1 8 0v3"/>'
        '<path d="M12 14v2.5"/>'
    ),
    "arrow-right": ('<path d="M5 12h14"/><path d="m14 7 5 5-5 5"/>'),
    "chevron-down": ('<path d="m6 9 6 6 6-6"/>'),
    "chevron-right": ('<path d="m9 6 6 6-6 6"/>'),
    "open": (
        '<path d="M14 4h6v6"/><path d="m20 4-8.5 8.5"/>'
        '<path d="M19 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h4"/>'
    ),
    "filter": (
        '<path d="M4 5h16l-6.2 7.2V20l-3.6-2v-5.8z"/>'
    ),
    "eye": (
        '<path d="M2.5 12S6 5.8 12 5.8 21.5 12 21.5 12 18 18.2 12 18.2 2.5 12 2.5 12z"/>'
        '<circle cx="12" cy="12" r="3"/>'
    ),
}


def _render(name: str, color: str, size: int, scale: float = 1.0) -> QPixmap:
    body = _ICONS.get(name, _ICONS["about"])
    svg = _SVG_TEMPLATE.format(color=color, body=body)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    px = max(1, int(round(size * scale)))
    pixmap = QPixmap(px, px)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(scale)
    return pixmap


def icon(name: str, color: str, size: int = 18) -> QIcon:
    """Build a crisp QIcon at 1x and 2x from an embedded SVG."""
    result = QIcon()
    result.addPixmap(_render(name, color, size, 1.0))
    result.addPixmap(_render(name, color, size, 2.0))
    return result


def nav_icon(name: str, color: str) -> QIcon:
    return icon(name, color, 18)


def _logo_pixmap(size: int) -> QPixmap:
    scale = 4  # render large, then scale down for a smooth mark
    px = size * scale
    pixmap = QPixmap(px, px)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    inset = px * 0.04
    rect = QRectF(inset, inset, px - 2 * inset, px - 2 * inset)
    gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
    gradient.setColorAt(0.0, QColor("#F7C963"))
    gradient.setColorAt(0.55, QColor("#EDB94B"))
    gradient.setColorAt(1.0, QColor("#D99B2F"))

    path = QPainterPath()
    path.addRoundedRect(rect, px * 0.24, px * 0.24)
    painter.fillPath(path, gradient)

    # Soft inner highlight.
    highlight = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    highlight.setColorAt(0.0, QColor(255, 255, 255, 72))
    highlight.setColorAt(0.45, QColor(255, 255, 255, 0))
    painter.fillPath(path, highlight)

    # Shield outline.
    shield = QPainterPath()
    shield.moveTo(px * 0.50, px * 0.17)
    shield.lineTo(px * 0.79, px * 0.29)
    shield.lineTo(px * 0.79, px * 0.50)
    shield.cubicTo(px * 0.79, px * 0.70, px * 0.65, px * 0.82, px * 0.50, px * 0.88)
    shield.cubicTo(px * 0.35, px * 0.82, px * 0.21, px * 0.70, px * 0.21, px * 0.50)
    shield.lineTo(px * 0.21, px * 0.29)
    shield.closeSubpath()

    painter.setPen(QPen(QColor(42, 31, 12, 238), px * 0.045, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(QColor(42, 31, 12, 34))
    painter.drawPath(shield)

    # Keyhole.
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(42, 31, 12, 242))
    painter.drawEllipse(QRectF(px * 0.435, px * 0.35, px * 0.13, px * 0.13))
    stem = QPainterPath()
    stem.moveTo(px * 0.478, px * 0.465)
    stem.lineTo(px * 0.522, px * 0.465)
    stem.lineTo(px * 0.538, px * 0.625)
    stem.lineTo(px * 0.462, px * 0.625)
    stem.closeSubpath()
    painter.drawPath(stem)

    # Tiny check accent at the shield base.
    painter.setPen(QPen(QColor(42, 31, 12, 220), px * 0.035,
                        Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    check = QPainterPath()
    check.moveTo(px * 0.40, px * 0.72)
    check.lineTo(px * 0.47, px * 0.79)
    check.lineTo(px * 0.59, px * 0.66)
    painter.drawPath(check)

    painter.end()
    return pixmap.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)


def app_icon() -> QIcon:
    result = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256, 512):
        result.addPixmap(_logo_pixmap(size))
    return result


def logo_pixmap(size: int = 40) -> QPixmap:
    return _logo_pixmap(size)
