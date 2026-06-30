"""Entry templates for new experiment records.

A template is an ordered list of ``(block_type, title, content)`` tuples.
Titles use the existing bilingual ``中文 / English`` convention so the same
template reads well in either UI language and in exports.
"""

from __future__ import annotations

from typing import Any

BlockSpec = tuple[str, str, dict[str, Any]]


# Full lab-notebook template: the classic record structure enriched with the
# instrument / reagent / raw-data / analysis sections labs expect.
FULL_TEMPLATE: list[BlockSpec] = [
    ("text", "实验目的 / Purpose", {"text": "", "attachments": [], "final_result": False}),
    ("text", "样本 · 材料 / Samples & Materials", {"text": "", "attachments": [], "final_result": False}),
    ("text", "仪器 · 设备 / Instruments", {"text": "", "attachments": [], "final_result": False}),
    ("text", "试剂 · 耗材 / Reagents & Consumables", {"text": "", "attachments": [], "final_result": False}),
    ("text", "实验条件 / Conditions", {"text": "", "attachments": [], "final_result": False}),
    ("text", "实验步骤 / Procedure", {"text": "", "attachments": [], "final_result": False}),
    ("text", "原始数据 / Raw Data", {"text": "", "attachments": [], "final_result": False}),
    ("text", "结果 / Results", {"text": "", "attachments": [], "final_result": True}),
    ("text", "数据分析 / Analysis", {"text": "", "attachments": [], "final_result": False}),
    ("text", "结论 / Conclusion", {"text": "", "attachments": [], "final_result": True}),
    ("text", "问题 · 异常 / Problems", {"text": "", "attachments": [], "final_result": False}),
    ("text", "下一步 / Next Steps", {"text": "", "attachments": [], "final_result": False}),
]

# Minimal template for short experiments.
MINIMAL_TEMPLATE: list[BlockSpec] = [
    ("text", "实验目的 / Purpose", {"text": "", "attachments": [], "final_result": False}),
    ("text", "实验步骤 / Procedure", {"text": "", "attachments": [], "final_result": False}),
    ("text", "结果 / Results", {"text": "", "attachments": [], "final_result": True}),
    ("text", "结论 / Conclusion", {"text": "", "attachments": [], "final_result": True}),
]

# Quick note: used by quick capture and one-line observations.
QUICK_TEMPLATE: list[BlockSpec] = [
    ("text", "记录 / Note", {"text": "", "attachments": [], "final_result": False}),
]


TEMPLATES: dict[str, dict[str, Any]] = {
    "full": {"id": "full", "name_key": "template_full", "blocks": FULL_TEMPLATE},
    "minimal": {"id": "minimal", "name_key": "template_minimal", "blocks": MINIMAL_TEMPLATE},
    "quick": {"id": "quick", "name_key": "template_quick", "blocks": QUICK_TEMPLATE},
}

# Display order for the template picker.
TEMPLATE_ORDER: list[str] = ["full", "minimal", "quick"]
DEFAULT_TEMPLATE_ID = "full"

# User-defined templates, registered at startup from config (id -> {name, sections}).
# A section is a (block_type, title) pair; default content is filled by block type.
_CUSTOM: dict[str, dict[str, Any]] = {}

BLOCK_TYPES = ["text"]


def _content_for(_block_type: str) -> dict[str, Any]:
    return {"text": "", "attachments": [], "final_result": False}


def set_custom_templates(definitions: Any) -> None:
    """Replace the custom-template registry from a config list."""
    _CUSTOM.clear()
    for definition in definitions or []:
        template_id = str(definition.get("id") or "").strip()
        if not template_id or template_id in TEMPLATES:
            continue
        sections = []
        for section in definition.get("sections", []):
            block_type = section.get("type", "text")
            if block_type not in BLOCK_TYPES:
                block_type = "text"
            sections.append((block_type, str(section.get("title", ""))))
        _CUSTOM[template_id] = {"id": template_id, "name": str(definition.get("name") or template_id), "sections": sections}


def iter_templates(translator: Any = None) -> list[tuple[str, str, bool]]:
    """Ordered list of (template_id, display_name, is_custom) for pickers."""
    out: list[tuple[str, str, bool]] = []
    for template_id in TEMPLATE_ORDER:
        name = translator.t(TEMPLATES[template_id]["name_key"]) if translator else TEMPLATES[template_id]["name_key"]
        out.append((template_id, name, False))
    for template_id, definition in _CUSTOM.items():
        out.append((template_id, definition["name"], True))
    return out


def template_blocks(template_id: str) -> list[BlockSpec]:
    """Return a fresh copy of the block specs for ``template_id`` (built-in or custom)."""
    if template_id in TEMPLATES:
        template = TEMPLATES[template_id]
        return [(block_type, title, dict(content)) for block_type, title, content in template["blocks"]]
    if template_id in _CUSTOM:
        blocks = [(block_type, title, _content_for(block_type)) for block_type, title in _CUSTOM[template_id]["sections"]]
        return blocks or [("text", "记录 / Note", {"text": ""})]
    template = TEMPLATES[DEFAULT_TEMPLATE_ID]
    return [(block_type, title, dict(content)) for block_type, title, content in template["blocks"]]
