from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


EXPORT_A4_IMAGE_WIDTH_PX = 600


def fit_image_row_widths(widths: list[int], max_width_px: int = EXPORT_A4_IMAGE_WIDTH_PX, gap_px: int = 0) -> list[int]:
    if not widths:
        return []
    max_width_px = max(1, int(max_width_px or EXPORT_A4_IMAGE_WIDTH_PX))
    gap_total = max(0, int(gap_px or 0)) * max(0, len(widths) - 1)
    usable_width_px = max(1, max_width_px - gap_total)
    if len(widths) >= 3:
        base_width = max(1, usable_width_px // len(widths))
        remainder = max(0, usable_width_px - base_width * len(widths))
        return [base_width + (1 if index < remainder else 0) for index in range(len(widths))]
    cleaned = [max(1, min(usable_width_px, int(width or EXPORT_A4_IMAGE_WIDTH_PX))) for width in widths]
    total = sum(cleaned)
    if total <= usable_width_px:
        return cleaned
    scale = usable_width_px / total
    return [max(1, int(width * scale)) for width in cleaned]


@dataclass(frozen=True)
class ExportOptions:
    include_attachments: bool = True
    include_todos: bool = True
    include_empty: bool = False
    include_signature: bool = True
    final_results_only: bool = False
    start_date: str = ""
    end_date: str = ""
    # Copy referenced attachments next to the export so the file still shows
    # its images after being mailed or moved out of the LabData folder.
    bundle_assets: bool = False
    image_width_px: int = EXPORT_A4_IMAGE_WIDTH_PX
    images_per_row: int = 1
    image_widths_by_ref: dict[str, int] = field(default_factory=dict)
    image_rows: list[list[str]] = field(default_factory=list)
    attachment_ref_ids: list[str] = field(default_factory=list)
    attachment_names_by_ref: dict[str, str] = field(default_factory=dict)
    pdf_pages_by_ref: dict[str, str] = field(default_factory=dict)
    pdf_crop_by_ref: dict[str, tuple[int, int, int, int]] = field(default_factory=dict)
    excel_ranges_by_ref: dict[str, str] = field(default_factory=dict)

    def normalized_image_width_px(self, ref_id: str = "") -> int:
        if ref_id:
            try:
                return max(
                    80,
                    min(EXPORT_A4_IMAGE_WIDTH_PX, int(self.image_widths_by_ref.get(ref_id, self.image_width_px) or EXPORT_A4_IMAGE_WIDTH_PX)),
                )
            except (TypeError, ValueError):
                return max(80, min(EXPORT_A4_IMAGE_WIDTH_PX, int(self.image_width_px or EXPORT_A4_IMAGE_WIDTH_PX)))
        return max(80, min(EXPORT_A4_IMAGE_WIDTH_PX, int(self.image_width_px or EXPORT_A4_IMAGE_WIDTH_PX)))

    def normalized_images_per_row(self) -> int:
        return max(1, min(4, int(self.images_per_row or 1)))

    def image_rows_for(self, image_ids: list[str]) -> list[list[str]]:
        if not image_ids:
            return []
        if self.image_rows:
            available = set(image_ids)
            seen: set[str] = set()
            rows: list[list[str]] = []
            for configured_row in self.image_rows:
                row = [ref_id for ref_id in configured_row if ref_id in available and ref_id not in seen]
                if row:
                    rows.append(row)
                    seen.update(row)
            for ref_id in image_ids:
                if ref_id not in seen:
                    rows.append([ref_id])
            return rows
        columns = self.normalized_images_per_row()
        return [image_ids[index : index + columns] for index in range(0, len(image_ids), columns)]

    def normalized_widths_by_row(self, image_ids: list[str], gap_px: int = 0, max_width_px: int = EXPORT_A4_IMAGE_WIDTH_PX) -> dict[str, int]:
        widths: dict[str, int] = {}
        for row in self.image_rows_for(image_ids):
            fitted = fit_image_row_widths([self.normalized_image_width_px(ref_id) for ref_id in row], max_width_px, gap_px)
            widths.update({ref_id: width for ref_id, width in zip(row, fitted)})
        return widths

    def allows_attachment(self, ref_id: str) -> bool:
        return not self.attachment_ref_ids or ref_id in self.attachment_ref_ids

    def pdf_page_range_for(self, ref_id: str, page_count: int) -> tuple[int, int]:
        page_count = max(1, int(page_count or 1))
        spec = str(self.pdf_pages_by_ref.get(ref_id, "") or "").strip()
        if not spec:
            return 1, page_count
        parts = [part.strip() for part in spec.replace("，", ",").split(",") if part.strip()]
        first_start = page_count + 1
        last_end = 0
        for part in parts:
            if "-" in part:
                left, right = part.split("-", 1)
                try:
                    start = int(left.strip() or "1")
                    end = int(right.strip() or str(page_count))
                except ValueError:
                    continue
            else:
                try:
                    start = end = int(part)
                except ValueError:
                    continue
            start = max(1, min(page_count, start))
            end = max(1, min(page_count, end))
            if start > end:
                start, end = end, start
            first_start = min(first_start, start)
            last_end = max(last_end, end)
        if last_end <= 0:
            return 1, page_count
        return first_start, last_end

    def pdf_crop_for(self, ref_id: str) -> tuple[int, int, int, int]:
        raw = self.pdf_crop_by_ref.get(ref_id, (0, 0, 0, 0))
        try:
            left, top, right, bottom = raw
        except (TypeError, ValueError):
            return (0, 0, 0, 0)
        values = [max(0, min(45, int(value or 0))) for value in (left, top, right, bottom)]
        if values[0] + values[2] >= 90:
            values[0] = values[2] = 0
        if values[1] + values[3] >= 90:
            values[1] = values[3] = 0
        return tuple(values)  # type: ignore[return-value]

    def excel_range_for(self, ref_id: str) -> str:
        return str(self.excel_ranges_by_ref.get(ref_id, "") or "").strip()

    def allows_record(self, record: Any) -> bool:
        record_date = str(record["record_date"] if "record_date" in record.keys() else "")
        if not record_date:
            # Dateless records (e.g. imported) should never be silently dropped.
            return True
        if self.start_date and record_date < self.start_date:
            return False
        if self.end_date and record_date > self.end_date:
            return False
        return True


@dataclass
class FigureCounter:
    index: int = 0

    def caption(self, name: object) -> str:
        self.index += 1
        title = str(name or "").strip() or "未命名图片"
        return f"图 {self.index}. {title}"


def _row_value(row: Any, key: str) -> object:
    try:
        if hasattr(row, "keys") and key in row.keys():
            return row[key]
    except Exception:
        pass
    if isinstance(row, dict):
        return row.get(key, "")
    return getattr(row, key, "")


def attachment_base_name(ref: Any) -> str:
    source_path = str(_row_value(ref, "source_path") or "").strip()
    if source_path:
        source_name = Path(source_path).name.strip()
        if source_name:
            return source_name
    original_name = str(_row_value(ref, "original_name") or "").strip()
    return original_name or "未命名图片"


def attachment_display_name(ref: Any) -> str:
    caption = str(_row_value(ref, "caption") or "").strip()
    if caption:
        return caption
    return attachment_base_name(ref)
