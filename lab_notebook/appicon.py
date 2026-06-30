"""Application icon, drawn at runtime so no binary asset is needed.

``app_icon()`` returns a multi-size QIcon for the window/taskbar; ``write_ico``
packs the same artwork into a Windows .ico for the packaged executable.
"""

from __future__ import annotations

import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

ACCENT = "#4c8dff"


def _render(size: int) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    s = float(size)

    # rounded accent background
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(ACCENT))
    painter.drawRoundedRect(QRectF(0, 0, s, s), s * 0.22, s * 0.22)

    # Erlenmeyer flask outline (white)
    cx = s * 0.5
    neck_half = s * 0.08
    top_y = s * 0.27
    body_top_y = s * 0.46
    bot_y = s * 0.73
    bot_half = s * 0.26
    pen = QPen(QColor("#ffffff"), max(1.0, s * 0.045))
    pen.setJoinStyle(Qt.RoundJoin)
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    flask = QPainterPath()
    flask.moveTo(cx - neck_half, top_y)
    flask.lineTo(cx - neck_half, body_top_y)
    flask.lineTo(cx - bot_half, bot_y)
    flask.lineTo(cx + bot_half, bot_y)
    flask.lineTo(cx + neck_half, body_top_y)
    flask.lineTo(cx + neck_half, top_y)
    painter.drawPath(flask)
    painter.drawLine(QPointF(cx - neck_half - s * 0.05, top_y), QPointF(cx + neck_half + s * 0.05, top_y))

    # liquid fill
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(255, 255, 255, 150))
    level_y = s * 0.60
    ratio = (level_y - body_top_y) / (bot_y - body_top_y)
    level_half = neck_half + ratio * (bot_half - neck_half)
    liquid = QPainterPath()
    liquid.moveTo(cx - level_half, level_y)
    liquid.lineTo(cx - bot_half, bot_y)
    liquid.lineTo(cx + bot_half, bot_y)
    liquid.lineTo(cx + level_half, level_y)
    liquid.closeSubpath()
    painter.drawPath(liquid)
    painter.end()
    return pixmap


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(_render(size))
    return icon


def _png_bytes(pixmap: QPixmap) -> bytes:
    buffer = QBuffer()
    buffer.open(QBuffer.OpenModeFlag.ReadWrite)
    pixmap.save(buffer, "PNG")
    buffer.seek(0)
    data = bytes(buffer.data())
    buffer.close()
    return data


def write_ico(path: str | Path) -> Path:
    """Write a Windows .ico (PNG-compressed entries) for the executable."""
    sizes = [16, 24, 32, 48, 64, 128, 256]
    images = [(size, _png_bytes(_render(size))) for size in sizes]
    out = bytearray(struct.pack("<HHH", 0, 1, len(images)))
    offset = 6 + 16 * len(images)
    payload = bytearray()
    for size, data in images:
        dim = 0 if size >= 256 else size
        out += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        payload += data
        offset += len(data)
    out += payload
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(bytes(out))
    return target
