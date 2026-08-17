# 导出与筛选人性化改进建议

## 一、导出对话框 (ExportDialog) 人性化问题

### 问题 1：日期范围预期管理不足 ⚠️ **高优先级**

**现状**：
- 用户选择"当前项目"导出，可选时间段"本周/本月/本年"
- 一个持续3年的项目选择"本月"可能只导出1-2条记录，但用户看不到预期结果
- 只有点击"导出"后才发现内容远少于预期

**改进方案**：
```python
# 方案A：在日期预设下拉框中显示匹配记录数（推荐）
def _populate_date_preset_with_counts(self) -> None:
    """每个时间段选项显示会匹配的记录数"""
    base_records = self._get_scope_records()
    today = QDate.currentDate()
    
    presets = [
        ("any_time", "all", None),
        ("this_week", "week", today.addDays(1 - today.dayOfWeek())),
        ("this_month", "month", QDate(today.year(), today.month(), 1)),
        ("this_year", "year", QDate(today.year(), 1, 1)),
        ("custom_range", "custom", None),
    ]
    
    self.date_preset.clear()
    for label_key, value, cutoff in presets:
        if cutoff:
            count = sum(1 for r in base_records if r["record_date"] >= cutoff.toString("yyyy-MM-dd"))
            label = f"{self.tr.t(label_key)} ({count})"
        else:
            label = self.tr.t(label_key)
        self.date_preset.addItem(label, value)

# 方案B：在对话框底部显示实时统计
# "将导出 156 条记录，时间范围：2023-01-15 至 2026-08-14"
```

**预期效果**：
- 用户在选择时间段时就能看到"本周 (0)" "本月 (3)" "本年 (42)" "任意时间 (156)"
- 避免导出后发现"怎么只有3条？"的困惑

---

### 问题 2：精细调整按钮的发现性和状态反馈 ⚠️ **高优先级**

**现状**：
```python
# 8586-8593 行：按钮始终启用，文本固定
self.adjust_images = QPushButton(self.tr.t("adjust_images"), refine_card)
self.adjust_images.clicked.connect(self.open_image_resize_dialog)
self.adjust_attachments = QPushButton(self.tr.t("export_attachment_options"), refine_card)
```
- 用户不知道有多少内容可调整
- 当范围内没有图片时，按钮仍可点击，点击后弹 toast："没有可调整的图片"
- 这是一种"先尝试再报错"的交互，体验不佳

**改进方案**：
```python
def __init__(self, ...):
    # 连接所有会影响内容的信号
    self.include_attachments.stateChanged.connect(self._update_refine_buttons)
    self.date_preset.currentIndexChanged.connect(self._update_refine_buttons)
    # scope/format 的 _select_* 方法中也调用
    
def _select_scope(self, idx: int) -> None:
    # ... 原有逻辑 ...
    self._update_refine_buttons()  # 新增
    
def _update_refine_buttons(self) -> None:
    """根据当前范围实时更新精细调整按钮状态"""
    if not self.storage:
        return
    
    # 计算当前范围内的内容数量
    try:
        images = collect_export_images(
            self.storage,
            self.scope_values[self.selected_scope_index],
            self.current_record_id,
            self.current_project_id,
            self.export_options(),
        )
        attachments = collect_export_attachments(
            self.storage,
            self.scope_values[self.selected_scope_index],
            self.current_record_id,
            self.current_project_id,
            self.export_options(),
        )
    except Exception:
        images, attachments = [], []
    
    image_count = len(images)
    attachment_count = len(attachments)
    
    # 动态文本 + 启用状态
    if image_count > 0:
        self.adjust_images.setText(f"{self.tr.t('adjust_images')} ({image_count})")
        self.adjust_images.setEnabled(True)
    else:
        self.adjust_images.setText(self.tr.t('adjust_images_none'))  # "调整图片（无）"
        self.adjust_images.setEnabled(False)
        
    if attachment_count > 0:
        self.adjust_attachments.setText(f"{self.tr.t('export_attachment_options')} ({attachment_count})")
        self.adjust_attachments.setEnabled(True)
    else:
        self.adjust_attachments.setText(self.tr.t('export_attachment_options_none'))
        self.adjust_attachments.setEnabled(False)
```

**i18n 新增**：
```python
"adjust_images_none": {"zh": "调整图片（无）", "en": "Adjust images (none)"}
"export_attachment_options_none": {"zh": "附件选项（无）", "en": "Attachment options (none)"}
```

**预期效果**：
- 按钮文本："调整图片 (5)" "附件选项 (12)"
- 没有内容时按钮禁用且文本变为"调整图片（无）"
- 用户一眼就能看到有多少内容可调整，避免无效点击

---

### 问题 3：附件统计的性能优化 🔧 **中优先级**

**现状**：
```python
# 8679-8713 行：每次范围/格式/附件开关变化都立即统计
def update_fidelity_note(self) -> None:
    counts = {"images": 0, "pdfs": 0, "office": 0, "other": 0}
    if self.storage:
        attachments = collect_export_attachments(...)  # 可能查询数千条记录
        counts = _count_attachment_types(attachments)
```
- 用户快速切换"当前记录 → 当前项目 → 全部项目"时，每次都触发数据库查询
- 如果项目有数千条记录，可能感知到卡顿

**改进方案**：
```python
def __init__(self, ...):
    self._fidelity_timer = QTimer(self)
    self._fidelity_timer.setSingleShot(True)
    self._fidelity_timer.timeout.connect(self._do_update_fidelity_note)
    
    # 原来直接连接 update_fidelity_note 的地方都改为延迟触发
    self.include_attachments.stateChanged.connect(self.update_fidelity_note)
    
def update_fidelity_note(self) -> None:
    """防抖延迟计算，避免快速切换时重复统计"""
    self._fidelity_timer.stop()
    self._fidelity_timer.start(150)  # 150ms 内无新触发才执行
    
def _do_update_fidelity_note(self) -> None:
    """实际的附件统计逻辑（原 update_fidelity_note 内容移到这里）"""
    fmt = self.format_values[self.selected_format_index]
    attachments_enabled = self.include_attachments.isChecked()
    
    if not attachments_enabled:
        # ... 原有逻辑 ...
    # ... 其余逻辑保持不变 ...
```

**预期效果**：
- 用户在 150ms 内连续切换3个范围选项，只触发1次统计查询
- 消除快速操作时的卡顿感

---

### 问题 4：自定义日期范围的直观性 💡 **低优先级**

**现状**：
- 选择"自定义范围"后，开始/结束日期默认值是"上个月 ~ 今天"
- 这个默认值的意图不明确

**改进方案**：
```python
def apply_date_preset(self) -> None:
    today = QDate.currentDate()
    preset = self.date_preset.currentData()
    
    # ... 原有 week/month/year 逻辑 ...
    
    elif preset == "custom":
        # 自定义模式：智能默认为项目实际时间范围
        if self.storage and self.current_project_id:
            first_record = self.storage.db.execute(
                "SELECT MIN(record_date) as first_date FROM records "
                "WHERE project_id = ? AND deleted_at IS NULL",
                (self.current_project_id,)
            ).fetchone()
            if first_record and first_record["first_date"]:
                self.start_date.setDate(QDate.fromString(first_record["first_date"], "yyyy-MM-dd"))
        self.end_date.setDate(today)
```

**预期效果**：
- 切换到"自定义范围"时，开始日期默认是项目第一条记录的日期
- 更符合"导出整个项目"的常见需求

---

## 二、记录筛选 (Entry Pane Filter) 人性化问题

### 问题 5：状态芯片计数隐藏在 tooltip 中 ⚠️ **高优先级**

**现状**：
```python
# 3428-3443 行：内联计数被移除，只在 tooltip 显示
def _update_status_chips(self, counts: dict[str, int], total: int) -> None:
    for value, chip in self.status_chips.items():
        label = self.tr.t("all_status") if not value else self.tr.t(value)
        n = total if not value else counts.get(value, 0)
        # 注释说明：内联计数会导致宽度抖动，所以移到 tooltip
        chip.setText(label)
        chip.setToolTip(self.tr.t("entries_count").format(count=n))
```
- 用户需要逐个 hover 才能了解各状态的分布
- 尤其是想快速评估"还有多少记录待处理"时，必须 hover "进行中"芯片才能看到

**改进方案 A（固定宽度 + 内联计数）**：
```python
def _update_status_chips(self, counts: dict[str, int], total: int) -> None:
    for value, chip in self.status_chips.items():
        label = self.tr.t("all_status") if not value else self.tr.t(value)
        n = total if not value else counts.get(value, 0)
        
        # 固定最小宽度防止抖动
        chip.setText(f"{label} · {n}")
        chip.setMinimumWidth(90)  # 根据最长文本 + 最大计数调整
        chip.setToolTip(self.tr.t("click_to_filter"))
        
        # ... 其余逻辑保持不变 ...
```

**改进方案 B（汇总行）**：
```python
# 在状态芯片行下方显示汇总统计
# chips_row 后新增：
summary_label = QLabel("")
summary_label.setObjectName("faint")
layout.addWidget(summary_label)
self.filter_summary = summary_label

# 在 _update_status_chips 中更新：
def _update_status_chips(self, counts: dict[str, int], total: int) -> None:
    # ... 原有芯片更新逻辑 ...
    
    # 汇总行："共 23 条：草稿 5 · 进行中 8 · 待审 3 · 已确认 7"
    parts = [f"{self.tr.t(k)} {v}" for k, v in counts.items() if v > 0]
    summary = f"{self.tr.t('total_records').format(count=total)}：{' · '.join(parts)}"
    self.filter_summary.setText(summary)
```

**推荐**：方案 A（如果抖动不明显）或方案 B（如果空间充足）

**预期效果**：
- 用户无需 hover 即可看到每个状态的记录数
- 方便快速评估工作进度

---

### 问题 6：漏斗按钮缺少"激活"状态视觉反馈 🔧 **中优先级**

**现状**：
```python
# 2174-2191 行：漏斗按钮始终是默认样式
self.filter_btn = QToolButton()
self.filter_btn.setObjectName("filterBtn")
self.filter_btn.setToolTip(self.tr.t("filters"))
```
- PROGRESS.md 提到修复了"funnel button gains [active='true'] state when period/tag set"
- 但代码中搜索不到 `setProperty("active")` 相关逻辑，可能没有实现

**改进方案**：
```python
# 在 refresh_records 中同步漏斗按钮状态
def refresh_records(self) -> None:
    # ... 原有逻辑 ...
    
    # 同步漏斗按钮的激活状态
    self._sync_funnel_button()
    
def _sync_funnel_button(self) -> None:
    """漏斗按钮在有时间/标签/排序设置时显示激活状态"""
    is_active = (
        self.period_filter.currentData() != "" or
        self.tag_filter.currentData() != "" or
        self.sort_combo.currentData() != "date"  # 默认排序不算激活
    )
    self.filter_btn.setProperty("active", str(is_active).lower())
    repolish(self.filter_btn)
    
    # 更新 tooltip
    if is_active:
        active_filters = []
        if self.period_filter.currentData():
            active_filters.append(self.period_filter.currentText())
        if self.tag_filter.currentData():
            active_filters.append(self.tag_filter.currentText())
        if self.sort_combo.currentData() != "date":
            active_filters.append(self.tr.t("sort_by") + self.sort_combo.currentText())
        self.filter_btn.setToolTip(
            self.tr.t("filters_active") + "：" + "，".join(active_filters)
        )
    else:
        self.filter_btn.setToolTip(self.tr.t("filters_and_sort"))
```

**QSS 新增**：
```css
QToolButton#filterBtn[active="true"] {
    background: $accent_selection;
    border-color: $accent_rest;
}
```

**i18n 新增**：
```python
"filters_and_sort": {"zh": "筛选与排序", "en": "Filters & Sort"}
"filters_active": {"zh": "已启用", "en": "Active"}
"sort_by": {"zh": "排序：", "en": "Sort: "}
```

**预期效果**：
- 漏斗按钮在有活跃筛选时高亮显示（accent 色调背景）
- tooltip 显示当前启用的筛选项："已启用：最近30天，#实验A，排序：状态"

---

### 问题 7：单个筛选器无法快速清除 💡 **低优先级**

**现状**：
```python
# 3445-3454 行：只有"清除全部筛选"
def clear_entry_filters(self) -> None:
    for widget in (self.status_filter, self.period_filter, self.tag_filter):
        widget.setCurrentIndex(0)
    self.record_search.clear()
    self._sync_status_chips()
    self.refresh_records()
```
- 用户想保留搜索关键词，但清除时间段筛选时，必须：
  1. 点击漏斗按钮
  2. 在下拉菜单中改回"任意时间"
- 如果用户忘记当前筛选器的值，可能搞不清楚为什么记录变少了

**改进方案**：
```python
# 在 filter_pill（"Filtered · n ✕"）旁边显示活跃筛选器标签
# 或在漏斗弹出菜单中显示当前值 + 快速清除按钮

# 方案A：在主界面显示活跃筛选器
# count_row 新增筛选器标签容器：
# [entry_count] [时间:最近30天 ✕] [标签:#实验A ✕] [Filtered·12 ✕]

# 方案B：在漏斗菜单中增强（推荐）
def _build_filter_menu(self) -> QMenu:
    """构建增强的筛选菜单，显示当前值和快速清除"""
    menu = QMenu(self.filter_btn)
    panel = QWidget()
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(12, 10, 12, 10)
    layout.setSpacing(8)
    
    # 时间段行：[下拉框] [✕ 清除]
    period_row = QHBoxLayout()
    period_row.addWidget(self.period_filter, 1)
    period_clear = QPushButton("✕")
    period_clear.setObjectName("ghost")
    period_clear.setMaximumWidth(28)
    period_clear.setVisible(self.period_filter.currentData() != "")
    period_clear.clicked.connect(lambda: self.period_filter.setCurrentIndex(0))
    period_row.addWidget(period_clear)
    layout.addLayout(period_row)
    
    # 类似的标签清除、排序重置
    # ...
    
    action = QWidgetAction(menu)
    action.setDefaultWidget(panel)
    menu.addAction(action)
    return menu
```

**预期效果**：
- 用户可以在漏斗菜单中单独清除某个筛选器
- 避免"清除全部 → 重新设置其他筛选器"的繁琐流程

---

### 问题 8：时间段筛选语义不够明确 💡 **低优先级**

**现状**：
```python
# 2141-2147 行：时间段选项
("last7", "7"),      # "最近7天"
("last30", "30"),    # "最近30天"
("this_year", "year"),  # "本年"
```
- "最近7天"的具体含义是什么？今天往前推7天？还是最近7个自然日？
- 在 filter_pill 中只显示"Filtered · 12"，看不到具体筛选了什么时间段

**改进方案**：
```python
# 在 filter_pill 中显示活跃筛选器的具体值
def refresh_records(self) -> None:
    # ... 原有逻辑 ...
    
    if self._filters_active():
        # 构建描述性文本
        filter_desc = []
        if self.record_search.text():
            filter_desc.append(f'"{self.record_search.text()}"')
        if self.period_filter.currentData():
            cutoff = self._period_cutoff(self.period_filter.currentData())
            if cutoff:
                filter_desc.append(f"{cutoff} 至今")
        if self.tag_filter.currentData():
            filter_desc.append(f"#{self.tag_filter.currentData()}")
        
        pill_text = f"{self.tr.t('filtered')} · {len(records)}"
        if filter_desc:
            pill_text += f"  ({', '.join(filter_desc)})"
        self.filter_pill.setText(pill_text)
        self.filter_pill.setVisible(True)
    else:
        self.filter_pill.setVisible(False)
```

**预期效果**：
- filter_pill 显示："Filtered · 12  (2026-08-07 至今, #实验A)"
- 用户一眼就能看到当前筛选了什么，而不是只有一个模糊的数字

---

## 三、实施优先级建议

### 立即实施（影响大、风险低）：
1. ✅ **问题2：精细调整按钮状态** —— 避免无效点击，提升专业感
2. ✅ **问题5：状态芯片计数** —— 核心筛选功能，高频使用
3. ✅ **问题6：漏斗按钮激活状态** —— 视觉反馈完整性

### 第二批（性能和体验优化）：
4. ⚙️ **问题3：附件统计防抖** —— 大数据集性能优化
5. ⚙️ **问题1：日期范围预期** —— 避免用户困惑

### 第三批（锦上添花）：
6. 💎 **问题7：单个筛选器清除** —— 高级用户友好
7. 💎 **问题8：筛选器具体描述** —— 信息透明度
8. 💎 **问题4：智能日期默认值** —— 细节打磨

---

## 四、代码位置索引

| 问题 | 相关文件 | 行号范围 | 函数/类 |
|-----|---------|---------|---------|
| 导出日期预期 | main.py | 8656-8668 | `ExportDialog.apply_date_preset` |
| 精细调整按钮 | main.py | 8586-8593 | `ExportDialog.__init__` refine_card |
| 附件统计性能 | main.py | 8679-8713 | `ExportDialog.update_fidelity_note` |
| 状态芯片计数 | main.py | 3428-3443 | `MainWindow._update_status_chips` |
| 漏斗按钮状态 | main.py | 2174-2191 | `MainWindow.__init__` filter_btn |
| 筛选器清除 | main.py | 3445-3454 | `MainWindow.clear_entry_filters` |
| 时间段语义 | main.py | 3349-3410 | `MainWindow.refresh_records` |

---

## 五、用户体验设计原则总结

本次分析遵循的核心原则：

1. **可预期性**：用户在执行操作前就能预见结果（日期范围计数、按钮计数）
2. **即时反馈**：操作的结果立即可见（漏斗按钮激活、芯片计数）
3. **防错设计**：禁用无效操作而非报错（精细调整按钮禁用）
4. **信息透明**：当前状态清晰可见（筛选器描述、汇总统计）
5. **性能感知**：避免不必要的等待（防抖优化）

这些改进不改变核心逻辑，只优化用户与系统的交互体验。
