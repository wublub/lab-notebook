from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPolygonF


@dataclass
class Annotation:
    kind: str
    points: list[tuple[float, float]] = field(default_factory=list)
    rect: tuple[float, float, float, float] | None = None
    text: str = ""
    color: str = "#D65451"
    width: float = 3.0
    font_size: float = 18.0

    def to_dict(self) -> dict[str, Any]:
        value: dict[str, Any] = {
            "kind": self.kind,
            "points": [[float(x), float(y)] for x, y in self.points],
            "color": self.color,
            "width": float(self.width),
        }
        if self.rect is not None:
            value["rect"] = [float(v) for v in self.rect]
        if self.text:
            value["text"] = self.text
        if self.font_size:
            value["font_size"] = float(self.font_size)
        return value

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Annotation":
        points = [
            (float(point[0]), float(point[1]))
            for point in value.get("points", []) or []
            if isinstance(point, (list, tuple)) and len(point) >= 2
        ]
        raw_rect = value.get("rect")
        rect = tuple(float(v) for v in raw_rect[:4]) if isinstance(raw_rect, (list, tuple)) and len(raw_rect) >= 4 else None
        return cls(
            str(value.get("kind", "freehand")), points, rect,
            str(value.get("text", "")), str(value.get("color", "#D65451")),
            float(value.get("width", 3)), float(value.get("font_size", 18)),
        )


def annotations_to_json(annotations: list[Annotation] | dict[str, Any]) -> str:
    if isinstance(annotations, dict):
        annotations = annotations_from_json(annotations)
    return json.dumps({"version": 1, "items": [item.to_dict() for item in annotations]}, ensure_ascii=False, separators=(",", ":"))


def normalize_annotations(value: str | dict[str, Any] | list[Annotation] | None) -> dict[str, Any]:
    items = value if isinstance(value, list) else annotations_from_json(value)
    return {"version": 1, "items": [item.to_dict() for item in items if item.kind in {"rectangle", "arrow", "text", "freehand"}]}


def annotations_from_json(value: str | dict[str, Any] | None) -> list[Annotation]:
    if isinstance(value, dict):
        payload = value
    else:
        try:
            payload = json.loads(value or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            return []
    items = payload.get("items", []) if isinstance(payload, dict) else []
    return [Annotation.from_dict(item) for item in items if isinstance(item, dict) and item.get("kind") in {"rectangle", "arrow", "text", "freehand"}]


def render_annotated_image(source: QImage | str | Path, annotations: list[Annotation] | str | dict[str, Any], target: QImage | str | Path | None = None) -> QImage | bool:
    image = source.copy() if isinstance(source, QImage) else QImage(str(source))
    if image.isNull():
        return False if target is not None else QImage()
    output = image.convertToFormat(QImage.Format_ARGB32)
    painter = QPainter(output)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.drawImage(0, 0, image)
    items = annotations if isinstance(annotations, list) else annotations_from_json(annotations)
    for item in items:
        if isinstance(item, dict):
            item = Annotation.from_dict(item)
        painter.setPen(QPen(QColor(item.color), max(1.0, item.width), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if item.kind == "rectangle" and item.rect:
            painter.drawRect(QRectF(*item.rect))
        elif item.kind == "freehand":
            for first, second in zip(item.points, item.points[1:]):
                painter.drawLine(QPointF(*first), QPointF(*second))
        elif item.kind == "arrow" and len(item.points) >= 2:
            start, end = QPointF(*item.points[0]), QPointF(*item.points[-1])
            painter.drawLine(start, end)
            angle = math.atan2(end.y() - start.y(), end.x() - start.x())
            size = max(8.0, item.width * 4.0)
            left = end - QPointF(math.cos(angle - math.pi / 6) * size, math.sin(angle - math.pi / 6) * size)
            right = end - QPointF(math.cos(angle + math.pi / 6) * size, math.sin(angle + math.pi / 6) * size)
            painter.drawPolygon(QPolygonF([end, left, right]))
        elif item.kind == "text" and item.points and item.text:
            font = QFont("Segoe UI", max(8, int(item.font_size)))
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(QPointF(*item.points[0]), item.text)
    painter.end()
    if target is None:
        return output
    return output.save(str(target), "PNG")


def annotated_image_path(source: Path, annotation_json: Any, output_dir: Path | None = None, cache_key: str = "") -> Path:
    """Materialize one cached PNG shared by Markdown, PDF, and DOCX exports."""
    if not annotations_from_json(annotation_json):
        return source
    import hashlib
    import tempfile
    output_dir = output_dir or (Path(tempfile.gettempdir()) / "LabNotebookAnnotatedImages")
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        stat = source.stat()
        identity = f"{source.resolve()}|{stat.st_mtime_ns}|{stat.st_size}|{annotations_to_json(annotations_from_json(annotation_json))}|{cache_key}"
    except OSError:
        identity = f"{source}|{annotations_to_json(annotations_from_json(annotation_json))}|{cache_key}"
    digest = hashlib.sha256(identity.encode("utf-8", errors="ignore")).hexdigest()[:24]
    target = output_dir / f"annotated-{digest}.png"
    if not target.exists():
        render_annotated_image(source, annotation_json, target)
    return target

    image = render_annotated_image(source_path, annotation_json or {})
    if isinstance(image, QImage) and not image.isNull():
        image.save(str(target_path), "PNG")
        return str(target_path)
    return source_path
