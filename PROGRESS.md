# PROGRESS

## 2026-07-04 — Comprehensive UI/UX Redesign (Fable 5 Ultra)

**Task summary:** Brutally critique and completely redesign the UI/UX of the local-first
Windows Lab Notebook to 2026 Fluent 2 standards (Mica/Acrylic, typography, depth, motion),
adapted to the real stack (PySide6 + QSS + QPainter), preserving strict local-first values.
Deliver in the exact required 5-section structure.

**Ground truth established (from source, not assumptions):**
- Stack is **PySide6 + SQLite + QSS**, NOT WinUI 3. Fluent 2 must be *simulated* in Qt.
- Theme = `theme.py` "Pro Slate" dual dark/light. Flat backgrounds, 1px-border "cards",
  scattered radii (5/6/8/9/10/12px), no elevation/shadow system, **no motion grammar at all**.
- Icons = 21 runtime QPainter line-art glyphs (`icons.py`), 1.4–1.6px stroke, cached.
- Navigation = sidebar (Home / Review / Todos + Projects list) + 56px header + 4-page
  `QStackedWidget`. Selecting a project jumps to a workspace that **highlights no nav item**
  (dead state). 11 unrelated actions buried in a header "⋯" overflow menu.
- Editor = permanent 3-row metadata grid above content; one-button-per-block-type toolbar
  row for effectively a single "Text" block type; AI is a ghost "AI draft" button.
- AI = `ai_client.py` OpenAI-compatible **only** (base_url+key+model). No Ollama/local
  discovery, no Local/Cloud/Offline indicator — contradicts CLAUDE.md AI philosophy.

### Checkpoints
- [x] **CP-0** Started comprehensive UI/UX redesign for the local-first Windows Lab Notebook
  project using Fable 5 Ultra. Established Design System foundation and Information Architecture.
- [x] **CP-1** Read all source ground truth (theme, config, main UI builders, ai_client, icons, spec).
- [x] **CP-2** Specialist critique + audit workflow complete (Visual / Researcher-UX / Qt-feasibility / Coherence).
  4 agents, all source-verified, 0 errors (run wf_6e3eca3a-499). Audit reconciled 10 contradictions
  (C1 shell = Rail+Pane; C2 no live shadows on repeats; C3 pixmap-crossfade transitions; C4 Mica
  chrome-band scope; C5 radii 4/6/10/pill; C6 hybrid type plumbing; C7 Assist = shell column 340;
  C8 create-names-target law; C9 filled icons rail-only; C10 QProxyStyle focus ring) and flagged
  10 missed items (redaction, health-poll privacy, zh/en, signed exports, WAL restore, labpkg
  import, first-run, tray, settings surface, header inventory) — all folded into the deliverable.
  - [x] CP-2b Researcher-UX / IA specialist audit delivered (nav model, Ctrl+K palette, 7 screens,
    local-first AI panel, top-10 fixes). Source-verified: `_set_nav` dead state main.py:1433-1458;
    11-action overflow menu main.py:946-960; `BLOCK_TYPES=["text"]` main.py:129; 4 filter combos
    main.py:1173-1208; permanent metadata grid main.py:1295-1320; 3rd "New" button main.py:1391;
    `AISettings.ready` requires api_key (blocks keyless Ollama) ai_client.py:17.
- [x] **CP-3** Design System finalized in DESIGN_SYSTEM.md (tokens, type, elevation, motion, components).
  DESIGN_SYSTEM.md v1.0 written 2026-07-04: Graphite/Lab Paper token tables (core, status
  triples, semantic, AI provenance), verdigris-teal 188° accent, E0–E4 elevation w/ shadow
  budget, simulated-Mica recipe + gated DWM spike, frozen-acrylic transients, hybrid type ramp
  (Segoe UI Variable + Cascadia mono mandate + CJK rules), geometry (4/6/10/pill, 4px grid,
  h32, focus ring), icon spec (24-grid, DPR fix, +25–30 glyphs, filled rail variants), motion
  grammar (durations/beziers/8 signature interactions/ban list), token plumbing + a11y floors.
  - [x] CP-3a Visual-language specialist spec delivered (dual-theme semantic tokens "Lab Paper"/"Graphite",
    verdigris-teal accent replacing #4c8dff, Mica/Acrylic/elevation simulation recipe for Qt, modular type
    scale w/ Segoe UI Variable + Cascadia Code mono, motion grammar, unified geometry: radius 4/6/10/pill,
    4px grid, hairline + focus-ring spec). Source-verified against theme.py tokens/QSS, icons.py stroke
    math, main.py metrics (sidebar 252, header 56, buttons 34, margin scatter). Handed to orchestrator.
- [x] **CP-4** Section 1 — Current Major Problems. 16 problems, all with file:line receipts,
  grouped: IA/navigation (dead nav, junk drawer, 3× New, filter rig, metadata grid, one-verb
  toolbar), visual (flat depth, blue collision, invisible fields, radius chaos, no grid),
  type/a11y (additive scale, 700@8pt, contrast fails, no mono/CJK), zero motion, AI-vs-constitution.
- [x] **CP-5** Section 2 — New Information Architecture & Navigation. Rail64→Pane280→Canvas→
  Assist340 shell; 5 destinations Ctrl+1..5; exactly-one-selected law + sliding pill; verbs≠
  destinations; Ctrl+K palette (7 groups, prefixes, double-confirm destructive); header
  end-state inventory; first-run/empty-state law; responsive collapse order.
- [x] **CP-6** Section 3 — Complete UI Redesign Proposal. All 10 surfaces delivered in audit
  priority order:
  - [x] 3.1 App Shell (rail + context pane + header + command palette) — w/ mockup
  - [x] 3.2 Experiment Record Editor (properties strip, status-pill workflow, signing
        ceremony, slash menu, evidence cards) — w/ mockup
  - [x] 3.3 Project Workspace pane (chips, filter pill, month groups, mono rows)
  - [x] 3.4 Home / Today (Continue hero, named Start-today split-button)
  - [x] 3.5 AI Assist panel (provenance pill, context-scope card, pending draft, consent gate)
  - [x] 3.6 Review Queue (read-optimized canvas, sticky bar, J/K, diff-since-confirmed)
  - [x] 3.7 Export & Report (live preview, visible destination, report mode, signed rendering)
  - [x] 3.8 Library (segmented, mono tables, usage backlinks, drag-to-record)
  - [x] 3.9 Calendar / Todos (source chips, drag-reschedule, natural-date quick-add)
  - [x] 3.10 Settings + first-run/empty states (AI providers, consent, material, motion)
- [x] **CP-7** Section 4 — Design System (condensed; canonical spec = DESIGN_SYSTEM.md v1.0).
- [x] **CP-8** Section 5 — Implementation Roadmap (Phases 0–3, S/M/L, acceptance criteria,
  cross-cutting guardrails from audit misses, risk register).

## Validation notes
- Every critique claim carries a source citation; specialists independently re-verified
  against main.py/theme.py/icons.py/ai_client.py before writing.
- Design System constraints encode the audit rulings (shadow budget, pixmap transitions,
  radius scale, type plumbing) so later screens can't drift.

## Remaining tasks (next session picks up here)
- None for the design deliverable — all 8 checkpoints verified complete.
- Implementation begins at Roadmap Phase 0 (5 items, ~1 wk, zero visual risk):
  nav exclusivity fix → radius/spacing/type normalization → single New → theme-toggle
  no-rebuild → icon DPR + first glyphs. See Section 5 acceptance criteria.

## 2026-07-04 — Implementation: "Update according to DESIGN_SYSTEM.md"

Scope: apply the DS foundations to the codebase (tokens, type, geometry, motion API,
icons, inline-style purge) without restructuring the shell (rail/palette = Phase 1).

**Changed files (uncommitted):**
- `lab_notebook/theme.py` — full rewrite: GRAPHITE/LAB_PAPER semantic tokens + legacy
  aliases; STATUS_COLORS → (fg,bg,spine) triples (+`status_triple`); `repolish`;
  TYPE_SCALE + `scale_pt`/`type_ramp` (Segoe UI Variable / YaHei UI / Cascadia chains);
  DUR/`easing`/`animate`/`reduce_motion` motion API; QSS rewritten to the geometry law
  (radii 4/6/10/pill, 4px paddings, captions 600 never 700, 2px focus with padding
  compensation, #chip/#statusBadge attribute rules, alpha hover/pressed fills,
  menus=surface_3, dialogs=surface_4, editor canvas token).
- `lab_notebook/icons.py` — DPR = max(2, ceil(screen dpr)) lazily, dpr in cache key;
  +25 DS glyphs (46 total: filter, sort, calendar, tag, folder, file, image, link, copy,
  pin, eye, undo, export, package, keyboard, command, flask, cloud, cloud-off, chip,
  wifi-off, send, stop, refresh, panel-right).
- `lab_notebook/main.py` — apply_font → setFamilies chain (user family first, CJK
  fallback); StatusBadge → property-driven `[status]` + repolish; entry_no chip →
  #chip + mono property + visibility; tag/priority chips → #chip; toggle_theme wrapped
  in setUpdatesEnabled guard (Phase 0.4 flicker fix); imports updated.
- `lab_notebook/appicon.py` — brand accent → verdigris `#107B87`.

### Implementation checkpoints
- [x] **IMPL-1** theme.py rewrite compiles; stylesheet() substitutes cleanly for both
  themes × base_pt {8,10,14,22}, zero leaked `$keys`; all 18 legacy alias keys present.
- [x] **IMPL-2** 46 icons render offscreen; DPR-aware cache.
- [x] **IMPL-3** `--smoke-test` exit 0; `--ui-smoke-test` exit 0 (offscreen, temp cwd —
  repo LabNotebook.config.json untouched).
- [x] **IMPL-4** Migrated-path exercise passes: light-theme startup, open_entry,
  statusBadge[status]="review", entry_no chip mono+visible, entry-card badges
  property-driven, toggle_theme ×2 round-trip, updatesEnabled restored.
- [x] **IMPL-5** Adversarial review workflow (run wf_e3e29eb6-c97: 2 reviewers + 11
  refuting verifiers, 16 agents) returned 13 confirmed findings (1 duplicate). Disposition:
  - Fixed (11): empty entry_no blank-pill regression (`_set_editor_enabled` guard);
    apply_font demoting a user family already in the chain (remove-then-insert);
    blockTitle 1px focus jitter (2px transparent rest underline); animate() leak/clobber
    (per-property key + DeleteWhenStopped); date-picker accent slab → accent/selection;
    hover discipline ($selection → $hover_fill ×3); light text_tertiary AA fail →
    `#67707A` (4.53:1 on bg/base, DS table updated); MarkdownLiveHighlighter weight law
    (700→600 below 14.5pt) + mono chain (setFontFamilies(MONO_FAMILIES)); button/card
    focus 2px w/ padding compensation (incl. ghost/danger/primary); true pills (radius
    from caption QFontMetrics, scales with base_pt, min 9); 6 filled rail glyphs
    (home/folder/calendar/flag/bookmark/check-square, knockout check) — 52 glyphs total;
    hover/pressed/chip tokens documented in DESIGN_SYSTEM.md §1.1.
  - Deferred by design (2, recorded as Phase 1/2 work): type_ramp() wiring of the seven
    distinguished roles into widget code + removing those QSS font rules (belongs with the
    Phase-1 shell rebuild — QSS font rules override programmatic QFonts, so it must land
    as one coordinated change); theme-switch grab-crossfade + delete the six refresh_*
    rebuilds (Phase 2 motion kit — the setUpdatesEnabled guard is the shipped Phase-0 step).
- [x] **IMPL-6** Post-fix re-verification: py_compile OK; QSS clean at base_pt
  {8,9,10,14,18,22} both themes with pill radius scaling and appearing in all 3 pill rules;
  light tertiary 4.53:1 on bg_base; both smoke tests exit 0; regression script confirms
  empty-entry_no chip stays hidden, user font honored first, toggle round-trip stable.

## 2026-07-04 — Increment 2: Phase-0 finish + Phase-1 command palette

Scope: complete Phase-0 structural fixes and land the flagship Phase-1 surface (Ctrl+K
command palette + header search), retiring the 11-action overflow "junk drawer".

**Changed files:** `main.py`, `theme.py`, `i18n.py`.

### Checkpoints
- [x] **NAV-1** Nav exclusivity law. `_set_nav` now also drives `project_list`: checks a
  nav button OR highlights the current project row (workspace), never both/neither. New
  `_sync_project_selection` helper; `restore_last_selection` re-asserts `_set_nav("home")`
  at startup; all row changes wrapped in blockSignals (no re-entrant `project_selected`).
  Fixes the dead-nav-state bug (Problem 1 / roadmap Phase-0.1).
- [x] **NAV-2** Single primary create action. Dashboard "New Today" and editor empty-state
  "New record" demoted from `#primary` to plain buttons; header "New record" is the sole
  primary. (Phase-0.3 — full Home "Continue hero + named Start-today split" is Phase-1.)
- [x] **PAL-1** Header rebuilt: 11-item "⋯" overflow menu deleted; replaced by a
  `#headerSearch` button (shows the Ctrl+K hint, opens the palette) + primary New record +
  ghost Export. No dangling `more_btn` refs; all 11 actions rehomed in the palette.
- [x] **PAL-2** `CommandPalette(QDialog)`: frameless translucent, `#paletteFrame`
  surface_4 + E3 drop shadow + radius 10 (DS-compliant), 120ms-debounced subsequence
  fuzzy match, group headers (nav/create/search/library/data/app), per-project nav rows,
  create-names-current-project, cross-project record search, danger-tinted Restore Backup,
  Open Data Folder. Ctrl+K via DEFAULT_SHORTCUTS; `_run_item` defers via singleShot(0)
  so palette-launched dialogs don't nest in the modal loop. New `open_data_folder`.
- [x] **PAL-3** i18n: command_palette / palette_placeholder / open_data_folder /
  palette_{nav,create,library,data,app} added in zh + en.
- [x] **PAL-4** Verification: py_compile OK; both smoke tests exit 0; functional test
  proves nav-law across home/workspace/review, all ex-junk-drawer actions present in the
  palette, create-names-target, fuzzy record search hits, first-selectable auto-selected;
  zh-locale palette builds and toggles theme via a palette command.
- [x] **PAL-5** Adversarial review (run wf_158bb7a4-4ce: 2 reviewers + 7 verifiers, opus)
  returned 6 confirmed findings (1 refuted: Restore Backup already self-confirms via its
  own dialog, so no palette-layer double-confirm needed). All 6 fixed:
  - Major x2 (nav-law regressions this increment introduced): (1) toggle_theme /
    sidebar-search re-highlighting the project row on Home/Todos/Review while a nav button
    is checked -> refresh_projects highlights the row only on the workspace page
    (stack.currentIndex()==2); (2) first-run/zero-project Ctrl+F entering the workspace with
    neither nav item nor project row selected -> focus_search returns early when no project
    exists and uses currentItem() is None (also fixes the filtered-out-project case).
  - Minor x4: (3) CommandPalette leaked one hidden dialog per open -> WA_DeleteOnClose;
    (4) no per-command keybinding hints -> _PaletteHintDelegate renders the resolved
    shortcut right-aligned in mono; (5) header primary "New record" didn't name its target
    -> _refresh_new_record_label appends the current project (elided), called from _set_nav;
    (6) missing the §3 frozen-acrylic backdrop -> _FrozenBackdrop (grab -> 1/8 downscale ->
    smooth upscale -> surface/3 82% tint, opacity-faded 120ms), built in showEvent, torn
    down in closeEvent.
- [x] **PAL-6** Re-verification: py_compile OK; both smoke tests exit 0; targeted script
  proves all six fixes; palette contents/search/first-selectable re-verified intact.

## 2026-07-04 — Increment 3: entry-pane chips + editor properties strip (Phase 1)

Scope: replace the four stacked filter combos with visible-state chips + funnel popover
+ "Filtered · n" pill (roadmap item 9), and collapse the permanent metadata grid into a
one-line properties strip (roadmap item 8). Filter STATE stays in the existing combos so
all downstream logic (refresh_records, _ensure_record_visible, restore) is untouched.

### Checkpoints
- [x] **CHIP-1** Status chip row (#statusChip ×6: All + 5 statuses) drives the hidden
  status_filter combo; checked chip takes its status tint via [status] attribute rules;
  active chip shows inline "· n" count, all chips carry count tooltips. Counts computed
  post search/tag/period and pre status, so each chip states truthfully what it would show.
- [x] **CHIP-2** Period/sort/tag combos moved into a funnel QToolButton popover
  (QWidgetAction); "Filtered · n ✕" #filterPill (warn tint) replaces the old clear
  button — silent filters impossible; pill click = clear_entry_filters (chips resynced).
- [x] **PROPS-1** Metadata grid wrapped in a collapsible props_panel; #propsToggle
  chevron + #propsSummary elided one-liner (date · recorder · reviewer · #tags, full text
  in tooltip); collapsed by default; persisted in config["properties_expanded"];
  summary refreshed on load_record and on collapse; chevron re-tinted on theme switch.
  (maxHeight slide animation deferred to the Phase-2 motion-kit pass with page transitions.)
- [x] **CHIP/PROPS-2** Verification: compile OK; both smoke tests exit 0; functional test
  covers chip counts/tooltips, tint filtering, pill show/clear, popover-filter pill,
  props default-collapse, summary content, expand/collapse round-trip, persistence,
  theme double-toggle consistency.
- [x] **CHIP/PROPS-3** Adversarial review (run wf_96b634d4-527: 2 reviewers + 10 verifiers,
  several with empirical offscreen probes) returned 9 confirmed findings (1 refuted:
  no-project early-return leaves chips stale — refuted, path unreachable with chips built).
  All 9 fixed and re-verified:
  - Critical: chip row's summed width (measured 501px EN min) exceeded the 360px pane and
    silently overrode the splitter, squeezing the editor below the 560px canvas minimum ->
    chips now live in a FlowLayout (wraps; pane min ~one chip) and the inline "· n" count
    is dropped (count lives in a localized tooltip; no width jitter).
  - Major: props summary elided against pre-layout width and never re-elided -> new
    ElidedLabel (resizeEvent re-elide + Ignored h-policy, matching ElidedButton) used for
    #propsSummary; also stops long summaries inflating the pane minimum.
  - Major: editor status/tag change left chips + status-filtered list stale until an
    unrelated refresh -> save_current_record diffs the pre-save DB row (NOT
    _current_status, which on_status_changed mutates pre-save — caught by the regression
    test) and calls refresh_records only when status/tags actually changed.
  - Minor x5: ✕ U+2715 -> font-safe × in filtered_pill (zh+en); #filterPill warn tint ->
    accent selection tint (warn reserved for real warnings); funnel button gains
    [active="true"] state when period/tag set + tooltip renamed "Filters & Sort";
    checked-chip border hairline_strong -> per-status spine tokens (st_*_spine now
    substituted); chip tooltips localized via entries_count.
- [x] **CHIP/PROPS-4** Post-fix verification: py_compile OK; both smoke tests exit 0
  (save path re-exercised); regression script proves pane min < 360, no inline counts,
  truthful counts after editor status change, elide-on-resize, funnel active property,
  × glyph.

## 2026-07-04 — Increment 4: shell + motion + Mica + AI alignment (Phases 1–3 finish)

Scope: fixed rail-style shell w/ sliding nav pill + filled icons (Phase-1 item 6),
motion payoff (page crossfades, theme grab-fade — Phase-2 item 12), simulated Mica on
the chrome band (Phase-2 item 13), and the full local-first AI layer + Assist panel
(Phase-3 items 14–15, the constitution gap).

**Changed:** main.py, theme.py, i18n.py, ai_client.py, diagnostics.py.

### Checkpoints
- [x] **SHELL-1** Central QSplitter → HBox; sidebar = fixed-256 ChromePane, header =
  ChromePane-56, both painting cached simulated Mica (surface_1 gradient + accent bloom
  10/6 alpha + seeded noise 2.5%/1.8%, DS §3.1) with their own edge hairline; #sidebar/
  #header QSS backgrounds removed so the material shows.
- [x] **SHELL-2** Sliding #navPill (3×20 accent) animates between Home/Todos/Review via
  the motion kit, hides on workspace (project row carries selection); filled icon
  variants + accent tint on the active destination; pill snapped post-layout in showEvent.
- [x] **MOTION-1** _fade_from_snapshot + _transition_stack: page switches and theme
  toggles now grab-swap-fade (150ms decelerate) per DS motion #3; reduce-motion honored;
  toggle_theme keeps rebuilds under the guard with the snapshot covering the seam.
- [x] **AI-1** ai_client.py: `ready` no longer requires api_key (keyless local unblocked);
  Authorization header only when a key exists; CONTEXT_LIMIT shared constant;
  is_local_endpoint; discover_local_models probes Ollama /api/tags + LM Studio /v1/models
  — localhost only, never a cloud ping.
- [x] **AI-2** AssistPanel (fixed-340 third shell column): provenance pill
  local=ok/cloud=info/offline=neutral (never accent), model combo from discovery +
  configured entry, context-scope card (record title · blocks · ~chars · 12000 limit ·
  attachments not sent), pending #draftCard (dashed) with Insert-as-block/Copy/Discard,
  per-project cloud consent gate (config ai_cloud_consented_projects), provenance footer
  (model · date · AI draft) on inserted blocks, offline hint + skeleton insert; header
  checkable toggle + Ctrl+Shift+A + palette command; Settings AI tab "Detect local models".
- [x] **AI-3** Two real bugs found by the e2e test and fixed: parentless AIWorker was
  GC'd before started() ran (kept ref); plain-callable signal connections executed
  callbacks in the worker thread (sqlite thread-affinity crash) — now dispatched through
  bound MainWindow methods so Qt queues to the GUI thread. Both were latent in the
  legacy path too.
- [x] **AI-4** diagnostics.redact_config extends to ai_base_url/ai_model (rule: schema
  additions update redaction in the same commit).
- [x] **BATCH-VERIFY** py_compile all; both smoke tests exit 0; e2e offscreen test with a
  fake local Ollama server: discovery, LOCAL pill, keyless generation (server rejects
  Authorization), pending-draft-not-auto-inserted, insert-with-provenance, context scope,
  nav pill states, theme double-toggle, zh/light construction, redaction.
- [ ] **BATCH-REVIEW** Adversarial review (run wf_6b623e05-788) clean or fixed + re-smoked.

---

## 2026-08-11 — Increment 5: PDF export fidelity + ExportDialog redesign

Scope: user report that uploaded PDF / image / Excel / Word attachments must appear in the
exported PDF as *source-quality, selectable text* (never rasterized), plus a visual
overhaul of the export surface to the Fluent 2 + Graphite design system.

**Changed:** report_export.py, attachment_render.py, main.py, theme.py, i18n.py.

### Checkpoints
- [x] **EXP-1** Root-caused the "text is an image" defect: `report_export.py` gated the
  offscreen render path on `sys.platform != "win32"`, which is true for *every* non-Windows
  build but was also forcing the offscreen QPdfWriter path in the packaged Windows GUI.
  Offscreen QPdfWriter emits empty `BT/Tj` operators — every glyph became a bitmap. Now
  keyed on the actual runtime surface, `app.platformName() == "offscreen"`.
- [x] **EXP-2** Converter priority inverted for Excel: `render_excel_fallback_pdf` (naive XML
  reader) sat at rank 0 ahead of `convert_excel_via_com`, so .xlsx always took the lossy
  path even with Office installed. Office COM promoted to rank 0, XML kept as rank-1
  fallback. Word was already correctly ordered.
- [x] **EXP-3** `office_converter_status()` added to attachment_render.py: probes
  LibreOffice CLI then Word/Excel COM, returns `{engine, libreoffice, word, excel,
  high_fidelity}`. Local-only probing — no network, no telemetry.
- [x] **UI-1** ExportDialog rebuilt from a flat 20-row QFormLayout into 5 grouped `#formCard`
  sections inside a scroll area (640×720): scope segmented control (pill `#segmented`
  + `#segment` buttons, DS radii), 2×2 `#formatTile` grid where each tile carries a hint
  line explaining the format, filter/options, refine, and the fidelity note.
- [x] **UI-2** Fidelity note card is property-driven (`#noteCard[level="ok|warn|info"]`) and
  recomputed on every scope/format/attachment-toggle change: names the converter that will
  actually run and shows live image/PDF/Office counts for the selected scope, so export
  quality is predictable *before* the user commits.
- [x] **UI-3** 12 QSS rule groups added to theme.py and 14 i18n keys added in both zh and en
  (no hardcoded strings in the new dialog).
- [x] **FIX-1** Three defects found while writing the headless test, all mine from UI-1/UI-2:
  (a) `_count_attachment_types` existed **twice** at module scope — the surviving second copy
  classified *everything* that was not an image or PDF as "office", so a .zip inflated the
  Office count and could raise a false "no converter" warning. Merged into one definition
  that checks MIME **and** suffix (attachments stored with a generic
  `application/octet-stream` MIME need the extension as the only signal) and keeps an
  `other` bucket. (b) The fidelity note announced "will use LibreOffice/Office to convert"
  even when the scope contained zero Office files; the has-Office test now precedes the
  engine test. (c) Scope→date-control enabling lived only inside `apply_date_preset`, which
  is wired to the combo's signal, so switching to a single-record scope left the date preset
  enabled; extracted `_sync_date_controls()` and called it from `_select_scope`,
  `apply_date_preset`, and construction.
- [x] **EXP-VERIFY** e2e export on the real `windows` QPA: 4-page PDF, body/Word/Excel tokens
  all extract as text (`ALL PASS`), 9 embedded font programs, exactly 1 image XObject (the
  PNG figure — Office pages stayed vector), 0 quality degradations. Headless
  `.tmp/test_dialog_logic.py` drives the dialog state machine without `exec()` and asserts
  classification + note level + scope/date coupling: ALL PASS. `py_compile` clean on all 5
  modules; `scripts/release_security_smoke.py` exits `RELEASE_SECURITY_OK`; AST scan
  confirms no remaining duplicate top-level or method definitions in main.py.

---

## 2026-08-13 — Increment 6 (Batch 1): polish fixes + motion payoff + animation-lifetime hardening

Scope: QSS corrections from the Batch-1 visual pass, DS §7 motion additions (nav pill,
save pulse, AI streaming bar), unicode-glyph → drawn-icon replacements, review surface
upgrade (count header + row hover + A4 tokens) — then two adversarial review reports
triaged and all verified defects fixed, culminating in a packaged-Qt animation-lifetime
root cause and a self-healing watchdog.

**Changed:** main.py, theme.py, icons.py, i18n.py (+ `_qa_visual.py` RAPID_TOGGLE gauntlet,
`_qa_repro.py` kept as regression evidence).

### Checkpoints
- [x] **B1-1** QSS: accent-button state rules (hover/pressed/disabled) no longer inherit a
  stale base color; scrollbars get r-6 thumbs; QMessageBox chrome narrowed — the blanket
  `QMessageBox QLabel { color }` rule also hit the cloud-consent QCheckBox's label, now
  scoped to `#qt_msgbox_label` only.
- [x] **B1-2** Motion payoff: sliding #navPill retimed to DUR.move decelerate; assist panel
  slides via maximumWidth 0↔340; save pulse on the status dot (opacity fade, guarded by
  `_save_pulse_active` + dirty check); AI `StreamingBar` (looping QVariantAnimation shimmer)
  with explicit `stop()` on every exit path — refused-start branch and `closeEvent` both
  kill it (found by review: the bar started before the worker check would loop forever).
- [x] **B1-3** Unicode glyphs → runtime-drawn icons (no bundled assets): EntryCard number
  chip, todo-row badges, expand/collapse chevrons; `review_pending_count` i18n in zh+en;
  review header shows a truthful pending count; `#reviewRow:hover > QLabel` carries the
  hover fill because EntryCard children are opaque and hid the row-level hover; A4 paper
  tokens for the review canvas.
- [x] **B1-4** Review-driven fixes (both reports triaged; refused items documented):
  TodoDayCell populated/cleared branches now reset pixmap AND contents margins (stale
  margins squeezed the elide area); EntryCard.apply clears the chip pixmap before hiding
  (QLabel keeps the last pixmap otherwise); save-pulse timer left as-is (already guarded).
- [x] **ANIM-CRASH-1** First lifetime fix: QPropertyAnimation (DeleteWhenStopped) stored in
  a QObject dynamic property leaves a dangling wrapper → native access violation on read.
  Replaced with a plain Python dict `target._labnb_anim_refs` keyed by property name
  (`_qa_repro.py` reproduces, REPRO_OK after fix).
- [x] **ANIM-CRASH-2** Interrupt semantics: `theme.animate` stops the dying run FIRST
  (its finished-slot sees itself already popped from the ledger and no-ops — the reverse
  order lets old-stop code paths latch a wrong start value that the new run then holds
  forever); both `_slide_assist_panel` paths additionally call `old.finished.disconnect()`
  before starting the new run; finish lambdas are ownership-guarded
  (`refs.get("maximumWidth") is a`); the show path freezes width at
  `int(old.currentValue() or 0)` when interrupting a hide so the re-show starts from where
  the panel actually is.
- [x] **ANIM-CRASH-3** Toggle means "flip the committed state", not "flip the pixel state":
  `toggle_assist_panel(None)` now reads `config["assist_visible"]` — during a slide, pixel
  state no longer tracks user intent (proven by the RAPID_TOGGLE gauntlet).
- [x] **ANIM-CRASH-4** Packaged-Qt dead-wrapper root cause: on the Qt 6.11.1 Windows wheel
  a re-show animation interrupting a mid-flight hide can be deleted at the C++ level while
  its Python wrapper still reports `state() == Running` (`shiboken6.isValid()` = False, no
  ticks, `finished` never fires, ledger entry immortal, width frozen mid-value — DBG trace:
  `valid=False state=DELETED cur=35`). A finished-signal fallback cannot fire on a dead
  run, so the fix is a 600ms `_resurrect` QTimer keyed on **desired state** (config flag),
  not animation identity: dead own-run or dead ledger owner ⇒ pop ledger, drive
  `setMaximumWidth(340)` directly, re-assert visibility + button state. Standalone repro
  with identical timing never triggered it (only the full `_qa_visual` flow does) — the
  watchdog covers it regardless of trigger.
- [x] **B1-VERIFY** All gates green, 3 consecutive runs: `py_compile` ALL_CLEAN;
  `--smoke-test` SMOKE_OK; `--ui-smoke-test` exit 0; `_qa_repro.py` REPRO_OK;
  `_qa_visual.py` RAPID_TOGGLE_OK + SHOTS_DONE (6 screenshots in `_qa_shots\` regenerated
  for both themes); all SLIDE/ANIM/DBG/TRACE instrumentation removed post-diagnosis.
- [x] **B1-REVIEW-2** Visual judgment of the six regenerated screenshots against
  DESIGN_SYSTEM.md: 01_home and 02_workspace are fully on-system (graphite shell, chip
  geometry, card radii, type ramp all read as designed). Findings: (a) the simulated-Mica
  header band's accent bloom is barely perceptible at 1440×900 — visible only as a faint
  warmth; consider raising bloom alpha from 10/6 to ~14/9 or accepting it as intended
  subtlety; (b) 04_todos day-cell density is good but the populated-cell label stack
  crowds the 28px row at the default type ramp — watch on 125% DPI; (c) 05_review A4
  canvas + pending-count header landed cleanly, row hover fill now reaches through the
  opaque EntryCard labels; (d) 06_home_light confirms the Lab Paper palette inverts
  correctly with no token bleed (scrollbars, chips, nav pill all re-tint). No blocking
  visual defects; (a) and (b) filed as Batch-2 polish candidates.
---

## 2026-08-14 — Increment 7 (Batch 2): elevation, toast system, dialog composition sweep

Scope: LabCard painted elevation, toast system replacing stock QMessageBox for transient
feedback, Mica entry pane, bloom-alpha tuning, Settings/Library/Sample/Resource formCard
redesigns — then a full dialog-composition sweep bringing every remaining legacy dialog
onto the ExportDialog pattern (header + `#formCard` + `#dialogFooter`).

**Changed:** main.py, theme.py, i18n.py (+ `_qa_dialogs.py` dialog visual-walk driver,
`_qa_shots\dialogs\` 10-screenshot dump).

### Checkpoints
- [x] **B2-1** LabCard(QFrame) painted E1-tint elevation instead of flat QSS frame:
  `background: $surface_1` + 1px `$hairline` border + r-10; EntryCard and BlockWidget
  subclass it, so every card in the entry list / editor inherits one elevation language
  (eliminates the per-widget box-shadow/background duplication).
- [x] **B2-2** Toast system (DS §9): `ToastFrame` painted from design tokens — `surface_3`
  fill, severity-tinted 3px spine, r-10, mono timestamp; `ToastHost` bottom-right stack
  (max 3, TTL 5000ms, 500ms merge window with "×n", E2 shadow blur16/dy4);
  `show_toast(parent, severity, text)` walks up to the QMainWindow and owns
  `host._toast_host`. Transient `QMessageBox.warning/information` sites converted to
  toasts; `QMessageBox.critical` (10 failure sites) and `_confirm` questions stay modal by
  policy (destructive/irreversible).
- [x] **B2-3** Mica pane upgrade: `MicaPane(QWidget)` hosts the editor pane with the
  cached-QPixmap simulated Mica (`base_key="surface_1"`), `ChromePane` for sidebar/header;
  bloom alpha tuned from 10/6 → 14/9 (B1-REVIEW-2-a) so the accent bloom reads at
  1440×900 without noise.
- [x] **B2-4** SettingsDialog / LibraryDialog / SampleDialog / ResourceDialog rebuilt on
  `#dialogTitle` + `#dialogSubtitle` + per-tab `_tab_card()` `#formCard` rows +
  `#dialogFooter` (ghost Cancel + `#accent` primary); Settings adds `settings_subtitle`
  i18n.
- [x] **B2-5** Dialog-composition sweep — 13 legacy dialogs migrated to the ExportDialog
  pattern with one new subtitle key each (i18n zh+en: `new_record_subtitle`,
  `todo_dialog_subtitle`, `quick_capture_subtitle`, `package_export_subtitle`,
  `templates_subtitle`, `template_edit_subtitle`, `history_block_subtitle`,
  `history_record_subtitle`, `recently_deleted_subtitle`, `global_search_subtitle`,
  `image_layout_subtitle`, `attachment_options_subtitle`, plus a shared `close` key):
  NewEntryDialog, TemplateManagerDialog, TemplateEditDialog (dual formCards), BlockHistoryDialog,
  RestoreDeletedBlocksDialog, RecordHistoryDialog, RecentlyDeletedDialog, GlobalSearchDialog,
  CalendarTodoDialog, QuickCaptureDialog, DataPackageExportDialog, ExportImageResizeDialog,
  ExportAttachmentOptionsDialog. Single-primary-action rule enforced: every footer is
  ghost-secondary + one `#accent` primary; TextPrompt skipped (fully dynamic title/label).
- [x] **B2-REVIEW** `_qa_dialogs.py` walked all 10 migrated dialogs on the windows QPA and
  dumped `_qa_shots\dialogs\`. Visual findings triaged: 9/10 read cleanly on the
  composition (header / subtitle / formCard / footer all rendered, no overlap); GlobalSearchDialog
  had no footer at all → added ghost `#close` footer and re-verified. RecentlyDeletedDialog
  stays single-column by design (list + restore, no diff preview needed); TemplateManagerDialog
  action row (primary new + ghost edit/delete) sits between card and footer, matching
  ExportDialog's refine-card button row.
- [x] **B2-VERIFY** Gates green: `py_compile` main/theme/i18n/icons CLEAN; `--smoke-test`
  SMOKE_OK; `--ui-smoke-test` exit 0; `_qa_repro.py` REPRO_OK; `_qa_visual.py`
  RAPID_TOGGLE_OK + SHOTS_DONE (6 main-surface PNGs regenerated); `_qa_dialogs.py`
  DIALOG_SHOTS_DONE (10 dialog PNGs).

---

## 2026-08-14 — UX Review: Export & Filter Humanization Analysis

**Task**: User requested review of export dialog and filter logic for humanization improvements.
Full analysis delivered in `HUMANIZE_EXPORT_FILTER.md`.

**Key findings** (8 issues identified, prioritized High/Medium/Low):

**High-priority (immediate impact, low risk)**:
1. Export date-range expectation management — users can't see how many records each
   time preset (this week/month/year) will match before clicking "Export". Recommendation:
   show counts inline in the date preset dropdown: "本月 (3)" "本年 (42)" "任意时间 (156)".
2. Refine buttons (adjust images/attachments) lack state feedback — always enabled even
   when no content exists, users click to discover "none available" toast. Recommendation:
   dynamic text "调整图片 (5)" + disable when count=0, text becomes "调整图片（无）".
3. Status chip counts hidden in tooltips — users must hover each chip to see distribution.
   Recommendation: either inline count "进行中 · 8" with fixed minWidth (90px) to prevent
   jitter, or summary row below chips "共 23 条：草稿 5 · 进行中 8 · 待审 3 · 已确认 7".
4. Funnel button missing "active" state — PROGRESS.md claimed it was fixed (CHIP/PROPS-3)
   but no `setProperty("active")` code found. Recommendation: add visual highlight
   (accent_selection fill) when period/tag/sort is non-default + tooltip shows active filters.

**Medium-priority (performance / polish)**:
5. Attachment counting performance — `update_fidelity_note()` queries database on every
   scope/format toggle; fast switching can cause perceived lag. Recommendation: 150ms
   debounce timer before actual query.
6. Custom date range defaults unclear — starts at "last month to today" without context.
   Recommendation: smart default = project's first record date to today.

**Low-priority (power-user QOL)**:
7. No single-filter clear — only "clear all" exists; users can't keep search text while
   clearing time/tag. Recommendation: per-filter ✕ buttons in funnel menu.
8. Time-range semantics vague — filter_pill shows "Filtered · 12" without explaining
   what's filtered. Recommendation: descriptive pill text "Filtered · 12 (2026-08-07 至今, #实验A)".

**Location index**: all issues mapped to file/line/function for implementation.

**Design principles**: predictability, immediate feedback, error prevention, information
transparency, perceived performance — aligned with DS human-factors goals.

---

## 2026-08-14 — CHECKPOINT EXPORT-FILTER-1: all 8 humanization issues implemented

All items from `HUMANIZE_EXPORT_FILTER.md` are now in the code. One finding in that
document was wrong and is corrected here: **issue 4 (funnel active state) was already
implemented** at `refresh_records` — `setProperty("active", …)` + `repolish` existed.
This round extended it to also count a non-default sort as active.

**ExportDialog (`main.py`)**
- [x] **EF-1 bundle_assets init** — `setEnabled(is_markdown)` now applied at construction.
  Previously the checkbox stayed enabled under PDF/docx until the user clicked a format tile,
  because `_select_format` was the only place setting it and init only called `setChecked`.
- [x] **EF-2 missing signals** — `final_results_only`, `start_date`, `end_date` were connected
  to nothing; `date_preset` only ran `apply_date_preset` and never refreshed counts. All now
  route through the debounced update.
- [x] **EF-3 debounce** — `_fidelity_timer` (150 ms, single-shot) collapses bursts of
  scope/format/date changes into one query pass.
- [x] **EF-4 images count bug** — the fidelity note always printed `images=0` because
  `collect_export_attachments` skips `image/*` MIME. Now `collect_export_images` is called
  separately for the true count.
- [x] **EF-5 refine button state** — labels carry live counts ("调整图片 (5)") and disable at
  zero. Counts are computed *before* the early returns, so unchecking attachments or picking
  a non-PDF format still leaves the buttons truthful.
- [x] **EF-6 stale refine data** — `_select_scope` clears `image_widths_by_ref`, `image_rows`,
  `attachment_ref_ids`, `attachment_names_by_ref`, `pdf_pages_by_ref`, `pdf_crop_by_ref`,
  `excel_ranges_by_ref`. Without this, an `attachment_ref_ids` whitelist captured in one scope
  silently filtered out everything in the next (`allows_attachment` treats the list as a whitelist).
- [x] **EF-7 date validation** — three copies of the `start > end` check collapsed into
  `_date_range_valid()`; the export button now disables live via `_sync_export_enabled`
  instead of only toasting on click.
- [x] **EF-8 scope summary** — new `scope_summary` label under the date controls reports
  "将导出 N 条记录 · start 至 end", or an explicit empty/invalid message. Chosen over
  per-preset counts in the dropdown: `final_results_only` forces a per-record block scan,
  so five preset counts would mean five full scans per keystroke.
- [x] **EF-9 custom-date seeding** — first switch to "自定义日期" adopts the scope's real
  min/max `record_date` (via `_matching_export_records(ignore_dates=True)`, using
  `dataclasses.replace` to drop the window). Guarded by `_custom_dates_initialized` so later
  visits keep manual edits; the flag resets on scope change.

**Entry pane filters (`main.py`)**
- [x] **EF-10 inline chip counts** — counts moved from tooltip to chip face. The original
  jitter concern is handled by reserving width once per label: the chip is measured against
  `"{label} · 999"` and pinned with `setMinimumWidth`, so the number changes without resizing.
  Verified safe: `FlowLayout` lays out on `item.sizeHint()`, and `QWidgetItem::sizeHint()`
  expands to `minimumSize`; `repolish` only unpolishes/polishes and does not clear the width.
  Chips now zero out on the no-project early return instead of holding the last project's counts.
- [x] **EF-11 descriptive filter state** — `_active_filter_descriptions()` builds "label: value"
  lines (search / status / date range incl. resolved cutoff / tags, sort optional). The pill
  keeps its bare count as text — the narrow entry pane cannot absorb a long string — and moves
  the detail into its tooltip. The funnel tooltip lists its own three rows.
- [x] **EF-12 per-filter clear** — each funnel row (period / sort / tag) gained a `#filterReset`
  ✕ button, visible only while that row is off its default (`_sync_filter_resets`). Users can
  drop the period without losing search text; "clear all" was previously the only exit.
- [x] **EF-13** `_period_cutoff` audited, no change: `addDays(-6)` with the `>= cutoff`
  comparison is an inclusive 7-day window. `-7` would have been the bug.

**New i18n keys** (zh + en): `adjust_images_none`, `export_attachment_options_none`,
`export_scope_summary`, `export_scope_summary_empty`, `export_date_invalid_hint`,
`status_chip_tip`, `filter_pill_tip`, `filters_active`, `sort_by`, `clear_this_filter`.

**New QSS** (`theme.py`): `QToolButton#filterReset` + `:hover`.

**Verification**: `py_compile` main/i18n/theme CLEAN; `--smoke-test` SMOKE_OK;
`--ui-smoke-test` exit 0; `_qa_repro.py` REPRO_OK; `_qa_dialogs.py` DIALOG_SHOTS_DONE exit 0.

**Not verified**: no screenshot review of the reserved-width chips or the export scope summary
under a real dataset — `_qa_dialogs.py` does not cover ExportDialog, and the chip width budget
assumes counts stay ≤ 999 (a 4-digit project grows the chip once, then stays stable).
---

## 2026-08-17 — Increment 8: Cross-PC Data Migration UX

Scope: make experiment data export genuinely portable between computers, then make the migration workflow legible and polished rather than hiding a complete `.labpkg` capability behind ambiguous native confirmation prompts.

### Checkpoints
- [x] **MIGRATE-1** Cross-PC migration contract verified end-to-end: exported a project with a record, structured block content, a real attachment and a sample from an isolated storage A; imported into empty storage B; verified project/record/block/sample preservation, attachment reference, materialized file, original filename and byte-for-byte attachment equality.
- [x] **MIGRATE-2** Existing import safety remains intact: archive-version gate, strict ZIP member allow-list/path traversal defense, SHA-256 attachment validation before mutation, transaction import, blob de-duplication/self-heal and entry-number collision re-numbering. Re-import uniqueness and append-merge behavior passed.
- [x] **MIGRATE-3** `export_package` now explicitly asks for a `.labpkg` save destination (with extension normalization), so users can select a USB drive, shared folder, or other transfer location instead of hunting the app's exports directory. The package continues to carry selected records/blocks plus opted-in samples/resources and every referenced attachment.
- [x] **MIGRATE-4** Added `DataPackageImportDialog`, replacing raw manifest text plus Yes/No/Cancel semantics. The Fluent composition has: manifest fact card (project, scope, records, blocks, attachments, samples, resources, exported timestamp); explicit selectable import tiles; disabled merge when no current destination exists; and an info-state integrity card that states checksum verification before import. Copy/new-project is the safe default; merge is only possible with an active target.
- [x] **MIGRATE-5** Localized all new migration content in zh/en and aligned its geometry with ExportDialog (`#formCard`, `#formatTile`, `#noteCard`, `#dialogFooter`); manifest identifiers/counts use mono treatment. Added a general `QLabel[mono="true"]` token rule.
- [x] **MIGRATE-VERIFY** `py_compile` clean; `python -m lab_notebook --smoke-test` = `SMOKE_OK`; `--ui-smoke-test` exit 0; dedicated `.tmp/test_migration_e2e.py` = `MIGRATION_E2E_OK` for zh/en dialog state and storage-A→storage-B data migration; dark-theme zh/en dialog screenshots generated at `_qa_shots/migration_import_{zh,en}.png`, 600×640, nonblank.

---

## 2026-08-17 — Increment 9: Migration export scope selection

Scope: user asked whether export can choose *what* to export — a whole project, a few entries within it, or everything. Whole-project and manual-entry selection already existed but were conflated in one always-on checkbox tree; multi-project export did not exist at all.

### Checkpoints
- [x] **SCOPE-1** `export_labpkg` gained `project_ids`, letting one package carry several projects. Manifest now records `project_count` and a third `selection_scope` value `all_projects`; the payload carries a `projects` list while `project` is retained for backward compatibility. Single-project packages keep their previous manifest shape.
- [x] **SCOPE-2** Import side made multi-project aware: `_import_payloads_as_copies` partitions records/samples by their originating `project_id` and creates one local project per packaged project, so an "all projects" package restores as separate projects instead of a flattened blob. Global resources are processed once. Legacy single-project packages take the identical path.
- [x] **SCOPE-3** Merge is now refused for multi-project packages in both the data layer (`merge_labpkg_append` raises) and the UI (merge tile disabled with an explanatory note). Flattening several projects into one target would destroy exactly the boundaries the package exists to preserve.
- [x] **SCOPE-4** `DataPackageExportDialog` rebuilt around three explicit scope tiles (entire current project / choose entries / all projects) matching the import dialog's tile language. The checkbox tree and its select-all controls are hidden unless the manual scope is active, the project picker is disabled under all-projects, and a live summary states "N projects · M entries" for the active scope. A focused record still defaults to the manual scope with that record preselected.
- [x] **SCOPE-5** `export_package` passes the scope through: record/block filters are sent **only** for the manual scope (otherwise a whole-project export would silently shrink to whatever the tree happened to hold), and the default filename becomes `LabNotebook-All-Projects.labpkg` for multi-project exports.
- [x] **SCOPE-FIX-1** Real defect caught by the new dialog test: switching *into* the manual scope left the tree entirely unchecked (the preselect branch only ran during construction while the scope was whole-project), so the tile promising "only entries you tick" delivered a dead export button and a warning toast. Entering the manual scope with an empty selection now preselects all records, or the focused record when there is one.
- [x] **SCOPE-RELEASE** PyInstaller 6.20.0 rebuild from `LabNotebook.spec` (`--noconfirm --clean`) succeeded; `dist/LabNotebook.exe` = 72.7 MB, built 13:25:59, later than every changed source file (main/labpkg/i18n/theme), so the migration scope work is in the binary. Packaged `--smoke-test` = `SMOKE_OK` exit 0 and `--ui-smoke-test` exit 0.
- [x] **SCOPE-VERIFY** `py_compile` clean; `--smoke-test` `SMOKE_OK`; `--ui-smoke-test` exit 0; `_qa_repro.py` `REPRO_OK`; `scripts/release_security_smoke.py` `RELEASE_SECURITY_OK`. New `.tmp/test_export_scope_dialog.py` = `EXPORT_SCOPE_OK` (34 assertions, zh+en: tile exclusivity, tree/project-combo visibility per scope, summary counts, empty-selection rejection, whole-project accept with empty tree, focused-record default). Extended `.tmp/test_migration_e2e.py` = `MIGRATION_E2E_OK` including all-projects export → fresh-storage import with records landing in their own projects, and multi-project merge rejection. Screenshots `_qa_shots/migration_export_{zh,en}_{project,selected,all}.png`.

---

## 2026-08-17 — Increment 10: Migration picker legibility and scope tile order

Scope: user reported that the "选择要迁移的数据" tree inside the manual-entry scope rendered as a solid black box, making it impossible to tell which rows were ticked, and asked to swap the positions of the "选择实验记录" and "整个当前项目" scope tiles.

### Checkpoints
- [x] **TREE-1** Root cause, part one: `theme.py` contained no `QTreeWidget`/`QTreeView` rules, so the migration picker fell through to the Fusion default instead of Graphite tokens. Added item padding/radius/hover/selected states plus checkbox indicator styling: unchecked `$field` on `$hairline_strong`, hover `$accent` border, checked `$accent` with check glyph, and indeterminate `$selection`.
- [x] **TREE-2** Root cause, part two: after TREE-1, pixel sampling still reported `dominant=(0,0,0)` at exactly 60.21% in both themes, proving the surface was unpainted rather than wrongly colored. `QTreeWidget` inherits `QAbstractScrollArea`, while the later `QScrollArea, QAbstractScrollArea` rule sets a transparent background; equal selector weight means last-one-wins. Re-asserted the tree frame and `::viewport` field fill after that scroll-area rule, with an explanatory QSS comment.
- [x] **TREE-3** Latent crash caught during the same pass: the indeterminate rule initially used raw token `$accent_selection`; QSS substitution exposes the semantic `$selection` name only. Corrected it before release, preventing `stylesheet()` from raising `KeyError` for the entire application theme.
- [x] **TREE-4** Scope tiles reordered to `[selected, project, all_projects]`. `scope_values` remains the single source of truth and all production callers resolve scope by value rather than hardcoded index. `.tmp/test_export_scope_dialog.py` now uses the same value-based selection helper.
- [x] **TREE-5** Blast radius bounded: the migration picker is the package's sole `QTreeWidget()` instantiation (`main.py:7358`), so these QSS rules have no other surface consumer.
- [x] **TREE-VERIFY** New `.tmp/test_tree_contrast.py` verifies pixels in both themes: pure-black share < 0.5, non-black dominant fill, >8 distinct colors, and visibly different checked/unchecked renders. `TREE_CONTRAST_OK`: dark dominant `(16,18,20)` = `#101214`, light dominant `(246,245,242)` = `#F6F5F2`, pure black `0.00%` (was 60.21%), 31 colors. Full source regression green: `COMPILE_OK`, `SMOKE_OK`, `UI_OK`, `EXPORT_SCOPE_OK`, `MIGRATION_E2E_OK`, `REPRO_OK`, `_qa_dialogs.py`, `RELEASE_SECURITY_OK`.
- [x] **TREE-RELEASE** PyInstaller rebuild from `LabNotebook.spec` (`--noconfirm --clean`) succeeded. `dist/LabNotebook.exe` = 72.72 MB, built 14:01:20, later than every changed source (`theme.py` 13:54:01, `main.py` 13:47:07), so both the tree fix and the tile swap are in the shipped binary — the previous 13:25:59 build predated them. Packaged `--smoke-test` = `SMOKE_OK` exit 0 and `--ui-smoke-test` exit 0.

## 2026-08-17 — Increment 11: Image layout, ordering, editing, and annotation (implementation)

**Current checkpoint:** IMG-IMPL-0. Read and mapped `storage.py`, `labpkg.py`, `main.py`, `export_options.py`, `markdown_export.py`, `report_export.py`, and `attachment_render.py`. Existing `attachment_refs.sort_order` and shared `ExportOptions.image_rows` are reusable; annotation persistence and common annotated-image materialization are not yet implemented.

**Next checkpoint:** add the JSON annotation model and storage migration, then wire the common image path into all exporters before adding the compact annotation dialog.


**Audit findings fixed**

- Export scope segment buttons captured a live list length and sent project/all-project
  clicks to an out-of-range index; each button now captures its index at construction.
- The attachment picker could turn its non-image whitelist into an all-attachment whitelist,
  silently removing figures; image IDs are preserved and an explicit active-selection flag
  distinguishes “none selected” from the default “all”.
- Fidelity counts now reflect selected attachments while refine buttons reflect available
  content; generic MIME images are recognized by extension in every export format.
- Office conversion cache keys include converter availability and a version, so a previous
  fallback PDF is not reused after Office/LibreOffice becomes available.

**Verification**

- compileall, source smoke, UI smoke, and scripts/release_security_smoke.py: passed.
- Targeted scope-button, attachment-selection, generic-MIME-image, and cache-invalidation
  checks: passed.
- PyInstaller build from LabNotebook.spec: passed; packaged dist/LabNotebook.exe
  --smoke-test and --ui-smoke-test: exit code 0.

---

## 2026-08-18 — GROUND TRUTH CORRECTION (read this before trusting the entries above)

Everything from "2026-07-04 — Implementation" through Increment 11 describes work that
is **not in this source tree**. On 2026-08-17 20:44 the working tree was reverted:
`main.py`, `theme.py`, `i18n.py`, `icons.py`, `ai_client.py`, `config.py`, `storage.py`,
`labpkg.py`, `report_export.py`, `markdown_export.py`, `attachment_render.py` and
`export_options.py` all went back to the "Initial commit" state, which predates the
UI redesign.

Measured against the surviving bytecode in `lab_notebook/__pycache__/*.pyc` (the only
artifact of the newer sources; `main.cpython-311.pyc` is dated 2026-08-17 13:59):

| module | code objects matching the newer bytecode |
|---|---|
| storage | 94% · markdown_export 91% · export_options 88% |
| report_export | 73% · labpkg 70% · config 58% |
| main | 56% (205 of 710 objects missing, 105 differing) |
| attachment_render | 47% · icons 37% · theme 36% · ai_client 22% |

Concretely: `theme.py` is the pre-redesign "Pro Slate" palette (`#4c8dff`, no
Graphite/Lab Paper tokens), `icons.py` has 21 glyphs not 52, and `i18n.py` was missing
104 keys. Line references in older entries (e.g. "main.py:7358") do not resolve.

**Decision (user, 2026-08-18): do not recover — re-implement against the current tree.**
A partial bytecode reconstruction exists at `.tmp/main_recovered.py` (63.7% of objects)
and is abandoned, not deleted.

---

## 2026-08-18 — Increment 12: export scope/filter humanization, PDF source fidelity, cross-PC migration

Re-implements the user's three standing asks directly on the reverted tree.

### Ground truth established by measurement (not assumption)

- **PDF attachment fidelity already worked** in this tree. A record carrying PNG + PDF +
  .docx + .xlsx exports to a 5-page PDF with **5 embedded font programs, exactly 1 image
  XObject (the PNG), and all four body/PDF/Word/Excel tokens extractable as text**. Office
  attachments route through `attachment_pdf_path` → `convert_office_to_pdf` → pypdf page
  merge, so they stay vector. Probe: `.tmp/test_export_fidelity.py`.
- **The offscreen QPA was the real "text became a picture" defect.** Same record under
  `QT_QPA_PLATFORM=offscreen`: 1 font program, 91 extractable characters, body text lost.
  `ensure_pdf_app()` forced offscreen whenever no QGuiApplication existed, so every
  CLI/headless export silently rasterized.

### Checkpoints

- [x] **EXP12-1** `ensure_pdf_app()` no longer forces offscreen on Windows; it only falls
  back on non-Windows where there may be no display. Added `pdf_text_rendering_degraded()`
  so a degraded QPA can be reported instead of silently shipping pictures of words.
  Verified by `.tmp/test_headless_export_text.py`: a fresh process with no QPA env and no
  QGuiApplication now exports on the `windows` platform with real embedded fonts
  (`HEADLESS_TEXT_OK`).
- [x] **EXP12-2** `office_converter_status()` added to `attachment_render.py`: registry +
  PATH probe (no process launch, no network) returning `{engine, libreoffice, word, excel,
  high_fidelity}`. `_libreoffice_executable()` is now shared with the converter so the note
  the user reads cannot disagree with what runs.
- [x] **EXP12-3** Image detection is extension-aware everywhere (`is_image_like`): a .png
  stored with a generic MIME used to fall out of the figure path in
  `report_export.py` (6 sites) and `markdown_export.py` (2 sites).
- [x] **EXP12-4** **Real defect fixed:** confirming the "文件内容呈现" picker wrote a
  non-image whitelist into `attachment_ref_ids`, and `allows_attachment()` treats a
  non-empty list as a whitelist for *every* attachment — so every figure vanished from the
  export. Image ids are now merged back into the selection.
- [x] **EXP12-5** ExportDialog rebuilt from a 20-row `QFormLayout` into header + grouped
  `#formCard` sections + pinned fidelity note + `#dialogFooter` (640×720, scrollable):
  segmented scope picker, 2-column format tiles each carrying a purpose line, content
  card, refine card. Scope/format state still lives in the original hidden combos, so
  `open_export_dialog` and `export_options` are untouched.
- [x] **EXP12-6** Export humanization: live scope summary ("将导出 N 条记录 · start 至 end",
  plus explicit empty/invalid states); 150 ms debounced recompute; refine buttons carry
  live counts and disable at zero; custom range seeds from the scope's real first/last
  record date, once; invalid ranges disable the primary action instead of toasting after
  the click; date fields are hidden rather than greyed when they cannot do anything;
  scope changes clear stale per-ref refinement state; `bundle_assets` is markdown-only
  from construction.
- [x] **EXP12-7** Fidelity note (`#noteCard[level=ok|warn|info]`) states, before the user
  commits: in-scope image/PDF/Office counts, which converter will actually run, and
  whether text will stay selectable. Counting uses a dedicated cheap classifier —
  `collect_export_attachments` calls `attachment_page_count`, which boots Word/Excel, and
  must never run on a live UI update.
- [x] **EXP12-8** Entry-pane filters: status dropdown carries per-status counts computed
  after search/tag/period and before status; per-filter `×` reset buttons (dropping the
  date window no longer wipes the search); the count line becomes "shown/total" while
  filtering; the clear-all tooltip lists every active filter with its resolved value.
- [x] **EXP12-9** Migration data layer: `export_labpkg(project_ids=[...])` packs several
  projects (manifest gains `project_count`, `selection_scope="all_projects"`, a `projects`
  list; single-project manifests keep their old shape). Import partitions records/samples
  by originating project so an all-projects package restores as separate projects.
  `merge_labpkg_append` refuses multi-project packages in the data layer and the UI.
- [x] **EXP12-10** `DataPackageExportDialog` rebuilt around three explicit scope tiles
  (choose entries / entire project / all projects); the tree only exists for the manual
  scope; record filters travel **only** with that scope; live "N projects · M entries"
  summary; entering the manual scope with nothing ticked preselects rather than dead-ending.
  `export_package` now asks for a `.labpkg` destination (USB stick, share) with extension
  normalization instead of burying the file in the app's exports folder.
- [x] **EXP12-11** New `DataPackageImportDialog` replaces the raw manifest dump behind
  Yes/No/Cancel: manifest fact card in mono, named copy/merge tiles (merge disabled and
  explained when no project is open or the package is multi-project), and an integrity
  card stating the SHA-256 check.
- [x] **EXP12-12** `theme.py`: `ok_bg`/`info_fg`/`info_bg`/`danger_bg` tokens plus QSS for
  `#dialogTitle`, `#dialogSubtitle`, `#formCard`, `#dialogFooter`, `#segmented`/`#segment`,
  `#formatTile`, `#tileHint`, `#noteCard[level]`, `#scopeSummary`, `#filterReset`,
  `QLabel[mono]` and `QTreeWidget`. The tree rules are placed **after** the
  `QAbstractScrollArea` transparent-background rule — equal selector weight means last one
  wins, and a transparent tree viewport renders as an unpainted black box.
  104 i18n keys added in zh **and** en (parity asserted: 396 = 396).

### Verification

- `compileall` clean; `--smoke-test` `SMOKE_OK`; `--ui-smoke-test` exit 0;
  `scripts/release_security_smoke.py` `RELEASE_SECURITY_OK`; `_qa_dialogs.py` exit 0.
- `.tmp/test_export_dialog_logic.py` = `EXPORT_DIALOG_OK` (62 assertions × zh/en: scope and
  format exclusivity, live counts, record-scope date inertness, custom-range seeding,
  invalid-range gating, empty-scope message, note levels per format and per attachment
  switch, refine truthfulness, image-whitelist regression, stale-state clearing).
- `.tmp/test_migration_e2e.py` = `MIGRATION_E2E_OK` (storage A → B byte-identical
  attachment and preserved filename, all-projects package → fresh storage restoring two
  separate projects, merge append with unique entry numbers, multi-project merge refused,
  SHA-256 tamper rejection leaving nothing behind, plus both dialogs' state machines in
  zh/en).
- `.tmp/test_export_fidelity.py` on the real `windows` QPA after all edits:
  `ALL_TEXT_SELECTABLE`, 5 pages, 5 embedded fonts, 1 image XObject.
- Screenshots: `_qa_shots/export/` — export / migration-export / migration-import dialogs
  × dark+light × zh+en (12 PNGs), reviewed; date-field greying, buried fidelity note and
  short migration tree were fixed as a result.

**Not done / next checkpoint:** Increment 11's image annotation feature is still absent from
this tree — `image_markup.py` exists and is unwired.

## Checkpoint — PyInstaller rebuild (2026-08-18 22:43)

`dist/LabNotebook.exe` now carries increment 12's work; the previous binary was the
2026-08-17 14:01 build and predated it.

- Build: `python -m PyInstaller --clean --noconfirm LabNotebook.spec`, exit 0.
- Toolchain: Python 3.11.9, PyInstaller 6.20.0, PySide6 6.11.1, pypdf 6.12.1.
- Artifact: single-file `dist/LabNotebook.exe`, 75,636,990 bytes (72.1 MiB).
- SHA-256: `3E311D06C6AD29CEEAB674A69EBC378827890AEC9864383E326211D9E343F8C6`

### Verification

- Pre-build: `compileall` clean; source `--smoke-test` `SMOKE_OK`.
- Exe `--smoke-test` `SMOKE_OK` (exit 0); exe `--ui-smoke-test` on the `offscreen` QPA exit 0.
- `scripts/verify_release.ps1` (no `-Rebuild`, so it verified this exact binary) reported
  `RELEASE_SECURITY_OK` then `RELEASE_VERIFY_OK`. That covers the portable path: the exe is
  copied to a clean directory and confirmed to create `LabData\lab.db` and
  `LabNotebook.config.json` beside itself.
- Temporary smoke data directories under `.tmp/` removed afterwards.

