"""Runtime-drawn line-art icons, tinted to the active theme.

Windows renders emoji glyphs inconsistently (some full-color, some
monochrome, mixed baselines), so the UI draws its own small icon set with
QPainter — the same technique appicon.py uses for the app icon. Icons are
cached per (name, color, size).
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

_CACHE: dict[tuple[str, str, int], QIcon] = {}


def icon(name: str, color: str, size: int = 18) -> QIcon:
    key = (name, color, size)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    pixmap = QPixmap(size * 2, size * 2)  # 2x for crisp HiDPI rendering
    pixmap.setDevicePixelRatio(2.0)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color), max(1.4, size / 11.0))
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    drawer = _DRAWERS.get(name)
    if drawer:
        drawer(painter, float(size))
    painter.end()
    result = QIcon(pixmap)
    _CACHE[key] = result
    return result


def _pts(size: float, coords: list[tuple[float, float]]) -> list[QPointF]:
    return [QPointF(x * size, y * size) for x, y in coords]


def _home(p: QPainter, s: float) -> None:
    p.drawPolyline(_pts(s, [(0.15, 0.5), (0.5, 0.18), (0.85, 0.5)]))
    p.drawPolyline(_pts(s, [(0.25, 0.48), (0.25, 0.82), (0.75, 0.82), (0.75, 0.48)]))


def _flag(p: QPainter, s: float) -> None:
    p.drawLine(QPointF(0.28 * s, 0.16 * s), QPointF(0.28 * s, 0.84 * s))
    p.drawPolyline(_pts(s, [(0.28, 0.2), (0.74, 0.3), (0.28, 0.48)]))


def _check_square(p: QPainter, s: float) -> None:
    p.drawRoundedRect(QRectF(0.18 * s, 0.18 * s, 0.64 * s, 0.64 * s), 0.12 * s, 0.12 * s)
    p.drawPolyline(_pts(s, [(0.34, 0.5), (0.46, 0.63), (0.68, 0.36)]))


def _gear(p: QPainter, s: float) -> None:
    p.drawEllipse(QPointF(0.5 * s, 0.5 * s), 0.27 * s, 0.27 * s)
    p.drawEllipse(QPointF(0.5 * s, 0.5 * s), 0.1 * s, 0.1 * s)
    for dx, dy in [(0, -1), (0, 1), (-1, 0), (1, 0), (-0.7, -0.7), (0.7, -0.7), (-0.7, 0.7), (0.7, 0.7)]:
        p.drawLine(
            QPointF(0.5 * s + dx * 0.27 * s, 0.5 * s + dy * 0.27 * s),
            QPointF(0.5 * s + dx * 0.38 * s, 0.5 * s + dy * 0.38 * s),
        )


def _sun(p: QPainter, s: float) -> None:
    p.drawEllipse(QPointF(0.5 * s, 0.5 * s), 0.17 * s, 0.17 * s)
    for dx, dy in [(0, -1), (0, 1), (-1, 0), (1, 0), (-0.7, -0.7), (0.7, -0.7), (-0.7, 0.7), (0.7, 0.7)]:
        p.drawLine(
            QPointF(0.5 * s + dx * 0.27 * s, 0.5 * s + dy * 0.27 * s),
            QPointF(0.5 * s + dx * 0.36 * s, 0.5 * s + dy * 0.36 * s),
        )


def _moon(p: QPainter, s: float) -> None:
    rect = QRectF(0.2 * s, 0.18 * s, 0.62 * s, 0.62 * s)
    p.drawArc(rect, 50 * 16, 250 * 16)
    inner = QRectF(0.32 * s, 0.1 * s, 0.62 * s, 0.62 * s)
    p.drawArc(inner, 215 * 16, 100 * 16)


def _dots(p: QPainter, s: float) -> None:
    p.setBrush(p.pen().color())
    for x in (0.26, 0.5, 0.74):
        p.drawEllipse(QPointF(x * s, 0.5 * s), 0.05 * s, 0.05 * s)
    p.setBrush(Qt.NoBrush)


def _plus(p: QPainter, s: float) -> None:
    p.drawLine(QPointF(0.5 * s, 0.22 * s), QPointF(0.5 * s, 0.78 * s))
    p.drawLine(QPointF(0.22 * s, 0.5 * s), QPointF(0.78 * s, 0.5 * s))


def _arrow_up(p: QPainter, s: float) -> None:
    p.drawLine(QPointF(0.5 * s, 0.22 * s), QPointF(0.5 * s, 0.78 * s))
    p.drawPolyline(_pts(s, [(0.28, 0.44), (0.5, 0.22), (0.72, 0.44)]))


def _arrow_down(p: QPainter, s: float) -> None:
    p.drawLine(QPointF(0.5 * s, 0.22 * s), QPointF(0.5 * s, 0.78 * s))
    p.drawPolyline(_pts(s, [(0.28, 0.56), (0.5, 0.78), (0.72, 0.56)]))


def _chevron_down(p: QPainter, s: float) -> None:
    p.drawPolyline(_pts(s, [(0.26, 0.4), (0.5, 0.64), (0.74, 0.4)]))


def _chevron_right(p: QPainter, s: float) -> None:
    p.drawPolyline(_pts(s, [(0.4, 0.26), (0.64, 0.5), (0.4, 0.74)]))


def _chevron_left(p: QPainter, s: float) -> None:
    p.drawPolyline(_pts(s, [(0.6, 0.26), (0.36, 0.5), (0.6, 0.74)]))


def _history(p: QPainter, s: float) -> None:
    rect = QRectF(0.2 * s, 0.2 * s, 0.6 * s, 0.6 * s)
    p.drawArc(rect, 60 * 16, 300 * 16)
    p.drawPolyline(_pts(s, [(0.2, 0.18), (0.2, 0.38), (0.4, 0.38)]))
    p.drawPolyline(_pts(s, [(0.5, 0.36), (0.5, 0.52), (0.64, 0.6)]))


def _close(p: QPainter, s: float) -> None:
    p.drawLine(QPointF(0.28 * s, 0.28 * s), QPointF(0.72 * s, 0.72 * s))
    p.drawLine(QPointF(0.72 * s, 0.28 * s), QPointF(0.28 * s, 0.72 * s))


def _sparkle(p: QPainter, s: float) -> None:
    p.drawLine(QPointF(0.5 * s, 0.18 * s), QPointF(0.5 * s, 0.82 * s))
    p.drawLine(QPointF(0.18 * s, 0.5 * s), QPointF(0.82 * s, 0.5 * s))
    p.drawLine(QPointF(0.3 * s, 0.3 * s), QPointF(0.42 * s, 0.42 * s))
    p.drawLine(QPointF(0.7 * s, 0.3 * s), QPointF(0.58 * s, 0.42 * s))
    p.drawLine(QPointF(0.3 * s, 0.7 * s), QPointF(0.42 * s, 0.58 * s))
    p.drawLine(QPointF(0.7 * s, 0.7 * s), QPointF(0.58 * s, 0.58 * s))


def _lock(p: QPainter, s: float) -> None:
    p.drawRoundedRect(QRectF(0.26 * s, 0.44 * s, 0.48 * s, 0.4 * s), 0.08 * s, 0.08 * s)
    p.drawArc(QRectF(0.34 * s, 0.16 * s, 0.32 * s, 0.4 * s), 0, 180 * 16)


def _unlock(p: QPainter, s: float) -> None:
    p.drawRoundedRect(QRectF(0.26 * s, 0.44 * s, 0.48 * s, 0.4 * s), 0.08 * s, 0.08 * s)
    p.drawArc(QRectF(0.42 * s, 0.14 * s, 0.32 * s, 0.4 * s), 20 * 16, 160 * 16)


def _search(p: QPainter, s: float) -> None:
    p.drawEllipse(QPointF(0.44 * s, 0.44 * s), 0.2 * s, 0.2 * s)
    p.drawLine(QPointF(0.6 * s, 0.6 * s), QPointF(0.8 * s, 0.8 * s))


def _trash(p: QPainter, s: float) -> None:
    p.drawLine(QPointF(0.22 * s, 0.3 * s), QPointF(0.78 * s, 0.3 * s))
    p.drawPolyline(_pts(s, [(0.3, 0.3), (0.34, 0.8), (0.66, 0.8), (0.7, 0.3)]))
    p.drawLine(QPointF(0.42 * s, 0.3 * s), QPointF(0.42 * s, 0.2 * s))
    p.drawLine(QPointF(0.58 * s, 0.3 * s), QPointF(0.58 * s, 0.2 * s))
    p.drawLine(QPointF(0.42 * s, 0.2 * s), QPointF(0.58 * s, 0.2 * s))


def _bookmark(p: QPainter, s: float) -> None:
    p.drawPolyline(_pts(s, [(0.3, 0.82), (0.3, 0.18), (0.7, 0.18), (0.7, 0.82), (0.5, 0.64), (0.3, 0.82)]))


_DRAWERS = {
    "home": _home,
    "flag": _flag,
    "check-square": _check_square,
    "gear": _gear,
    "sun": _sun,
    "moon": _moon,
    "dots": _dots,
    "plus": _plus,
    "arrow-up": _arrow_up,
    "arrow-down": _arrow_down,
    "chevron-down": _chevron_down,
    "chevron-right": _chevron_right,
    "chevron-left": _chevron_left,
    "history": _history,
    "close": _close,
    "sparkle": _sparkle,
    "lock": _lock,
    "unlock": _unlock,
    "search": _search,
    "trash": _trash,
    "bookmark": _bookmark,
}
