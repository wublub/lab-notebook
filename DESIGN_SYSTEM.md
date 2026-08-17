# DESIGN_SYSTEM.md — Lab Notebook "Graphite / Lab Paper" v1.0

Canonical visual + interaction spec. QSS and QPainter code both consume THESE names;
neither may hardcode a hex, radius, duration, or size that isn't defined here.
Stack reality: PySide6 + Template-QSS + QPainter. Fluent 2 is simulated; real DWM Mica
is a gated progressive enhancement, never a dependency.

---

## 1. Themes & Color Tokens

Two themes: **Graphite** (dark, warm-neutral — kills the current navy cast) and
**Lab Paper** (light, paper-warm — kills the Bootstrap blue-grey).

**Accent = Verdigris teal, hue ≈188°.** Rationale: vacates blue so *accent / status-active /
selection* stop colliding (today three near-identical blues); reads as borosilicate-glass
laboratory, not fintech; AA-passes as fill in light and as text in dark; never encodes a
status so data colors stay uncontaminated.
Fill-text rule (Fluent-authentic): light-theme fills carry white text; dark-theme fills carry ink `#0C1214`.

### 1.1 Core tokens

| Token | Graphite | Lab Paper | Use |
|---|---|---|---|
| `bg/base` | `#141518` | `#F4F3F0` | window floor / Mica fallback |
| `bg/gradient` | `#17191C→#141518` | `#F7F6F3→#F2F1EE` | simulated Mica wash (§3) |
| `canvas` | `#191B1E` | `#FDFCFA` | editor writing field behind blocks |
| `surface/1` | `#1C1E21` | `#FAF9F7` | rail, context pane, header, status bar |
| `surface/2` | `#212428` | `#FFFFFF` | cards, entry rows, block cards |
| `surface/3` | `#26292E` | `#FFFFFF` + E2 | menus, tooltips, flyouts |
| `surface/4` | `#2C3036` | `#FFFFFF` + E3/E4 | dialogs, command palette |
| `field/rest` | `#101214` | `#F6F5F2` on white / `#FFFFFF` on tinted | inputs — a real "well" at last |
| `field/disabled` | `#1A1C1F` | `#EDECE9` | |
| `text/primary` | `#F2F5F7` (≈14:1) | `#1C2126` (16:1) | titles, body |
| `text/secondary` | `#B4BCC4` (≈8.5:1) | `#4D565F` (≈7.6:1) | labels, metadata |
| `text/tertiary` | `#8A929B` (5.0:1 on surface/2) | `#67707A` (4.5:1 on bg/base, worst-case surface) | captions — **AA floor, nothing dimmer carries meaning** |
| `text/disabled` | `#5C646D` | `#98A0A8` | decorative only |
| `text/on-accent` | `#0C1214` | `#FFFFFF` | on accent/danger fills |
| `hairline/rest` | `#14FFFFFF` (8% white) | `#1A1C2126` (10% ink) | all 1px borders |
| `hairline/strong` | `#24FFFFFF` (14%) | `#291C2126` (16%) | popup edges, table grid |
| `hairline/inner-hi` | `#0DFFFFFF` (5%) | — (light uses shadow) | 1px top highlight on raised dark surfaces |
| `accent/rest` | `#45C0CE` | `#107B87` | wayfinding, primary action, focus, links |
| `accent/hover` | `#5FCBD8` | `#0D6E79` | |
| `accent/pressed` | `#37AAB8` | `#0B5F69` | |
| `accent/selection` | `#1C3539` | `#D9EEF1` | selected rows, calendar day |
| `interaction/hover-fill` | `#0DFFFFFF` | `#0D1C2126` | alpha fill composited over any surface on hover |
| `interaction/pressed-fill` | `#14FFFFFF` | `#141C2126` | alpha fill on press |
| `chip/bg` | `#2A2E33` | `#ECEDEA` | neutral chip background (= draft status tint) |
| `scrim` | `#80000000` | `#591C2126` | behind modals |

### 1.2 Status tokens `(text, tint-bg, spine)` — spine = 3px left bar on rows/cards

| Status | Graphite | Lab Paper |
|---|---|---|
| draft | `#A9B1BA` / `#2A2E33` / `#6E7781` | `#57606A` / `#ECEDEA` / `#8A929B` |
| active | `#7CA5F2` / `#1C2B4A` / `#4C7DE0` | `#2B57C2` / `#E3EBFB` / `#3B6FE0` |
| review | `#EBB860` / `#3B2F14` / `#C99136` | `#8A5A00` / `#FBF0D3` / `#C99136` |
| confirmed | `#6FD39A` / `#14352A` / `#35A46C` | `#17693C` / `#DFF2E4` / `#2E9E62` |
| problem | `#F08A8A` / `#3E1F1F` / `#D65451` | `#B03A30` / `#FBE3DF` / `#C2453A` |

All status text ≥4.5:1 on its tint. Blue now means exactly one thing: status *active*.

### 1.3 Semantic tokens

| Role | Graphite fg/bg | Lab Paper fg/bg | Solid fill |
|---|---|---|---|
| info | `#7CA5F2`/`#1C2B4A` | `#2B57C2`/`#E3EBFB` | — |
| ok | `#6FD39A`/`#14352A` | `#17693C`/`#DFF2E4` | — |
| warn | `#EBB860`/`#3B2F14` | `#8A5A00`/`#FBF0D3` | — |
| danger | `#F08A8A`/`#3E1F1F` | `#B03A30`/`#FBE3DF` | dark `#D65451`+ink / light `#BE4239`+white |

**AI provenance pills** (never the accent): `LOCAL` = ok pair · `CLOUD` = info pair ·
`OFFLINE` = draft-neutral pair. AI state must be legible at a glance and distinct from selection.

---

## 2. Elevation

Two mechanisms. **Tint elevation** (fill delta + hairline + dark-theme `hairline/inner-hi`
top line, painted in `LabCard.paintEvent` — QSS can't draw two strokes) for anything that
scrolls or repeats. **QGraphicsDropShadowEffect** for singleton overlays only.

| Level | Surfaces | Shadow (blur/dy/light/dark) |
|---|---|---|
| E0 | list rows, calendar cells, toolbars | none — hairline only |
| E1 | cards at rest | paint-only (surface/2 + hairline + inner-hi) |
| E2 | menus, tooltips | 16 / 4 / `#42000000` / `#85000000` |
| E3 | command palette, Assist flyout, date picker | 28 / 8 / `#4D000000` / `#94000000` |
| E4 | modal dialogs (+ scrim) | 40 / 12 / `#57000000` / `#A3000000` |

**Hard rules (audit ruling C2):** repeated surfaces NEVER get live shadow effects — hover
included; card hover = QVariantAnimation border/fill lerp on custom paint. ≤6 live effects
per window. Painted depth on repeats uses the 9-slice `ShadowFrame` pixmap util. Never
animate `blurRadius`. Native QMenu keeps DWM rounding/shadow; QSS restyles fill/hairline only.

---

## 3. Materials (Mica / Acrylic, simulated first)

**Simulated Mica — chrome band only** (rail + context pane + header; canvas stays opaque).
One cached QPixmap (rebuild on resize, debounced 80ms), three layers:
1. Vertical gradient `bg/gradient`.
2. Radial accent bloom, center (0.18w, −0.10h), r 0.9w: accent at alpha 10/255 (dark) or 6/255 (light) → 0.
3. Mono noise 128×128 tile, ±4 luma, opacity 0.025 dark / 0.018 light (kills banding; makes it *material*).

**Real DWM Mica — `_probe/` spike only.** `DwmSetWindowAttribute(hwnd, 38, DWMSBT_MAINWINDOW)`,
gate `build ≥ 22621`, **native frame retained** (no WM_NCHITTEST surgery, ever), force Solid
on RDP/software render. Setting: *Window material: Auto / Solid*. Cuttable without visual collapse.

**Frozen Acrylic — transients only** (palette, modal backdrops): `window.grab()` → downscale
1/8 → smooth upscale (that IS the blur — no QGraphicsBlurEffect anywhere) → surface/3 tint
82% + 2% noise → fade in 120ms. Never re-blur while open.

---

## 4. Typography

**Families.** UI: `QFont.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Microsoft YaHei UI"])`;
≥14.5pt uses `Segoe UI Variable Display`. Mono: `["Cascadia Code", "Consolas"]`. No bundled
fonts (onefile `datas=[]` stays empty; Phase-3 spike may revisit).

**Plumbing (ruling C6, hybrid):** Template QSS keeps *sizes only*, generated from this scale;
the seven roles needing tracking/weight/fractional-pt (caption/2, subtitle, title, title-lg,
display, body-strong, mono) get `type_ramp(role) -> QFont` in code
(`setPointSizeF` + `setLetterSpacing(PercentageSpacing)` + `setWeight`).

| Role | pt | Weight | LH | Tracking | Where |
|---|---|---|---|---|---|
| caption/2 | 8.5 | 600 | 1.35 | +6%, UPPERCASE (en only) | "PROJECTS", column headers, block-type tags |
| caption/1 | 9 | 400 | 1.4 | 0 | helper text, meta timestamps |
| body | 10 | 400 | 1.5 | 0 | reading text, inputs, rows |
| body-strong | 10 | 600 | 1.5 | 0 | buttons, nav labels |
| subtitle | 12 | 600 | 1.4 | 0 | card/pane titles |
| title | 14.5 | 600 | 1.3 | −0.5% | page titles, entry title field |
| title-lg | 17.5 | 700 | 1.25 | −1% | dialog headers, dashboard greeting |
| display | 21 | 700 | 1.2 | −1.5% | stat numerals |
| mono | 9.5 | 400/600 | 1.45 | 0 | see mandate |

Weights **400/600/700 only; 500 banned. 700 legal only ≥14.5pt or on numerals.**

**Mono mandate (rigor as aesthetic):** entry numbers (`LB-2026-0142`), sample/resource IDs,
attachment short hashes, ISO timestamps, signature lines, quantities+units, version numbers,
diagnostics output, .labpkg manifests, shortcut hints. Mono sits 0.5pt under its paired UI size.

**CJK rules (audit miss #3):** never letterspace or UPPERCASE zh (apply in code, locale-aware —
QSS has no text-transform anyway); zh prose line-height 1.6; rail/chip widths measured against
the *longer* locale (en "Calendar/Library" is the long case); slash-menu must not fire during
IME composition.

---

## 5. Geometry

**Radius scale (ruling C5) — replaces today's 4/5/6/7/8/9/10/12:**
`r-4` checkboxes, kbd chips · `r-6` buttons, inputs, list/nav rows, tabs, menu items,
scrollbar handles · `r-10` cards, block cards, menus, flyouts, dialogs, palette, banners ·
`pill` = fixedHeight 20 + radius h/2 in code (badges, chips, provenance pill).

**4px spacing grid:** tokens `4/8/12/16/24/32/48`.
Control height **32** (28 compact) · header **56** · rail **64** fixed · context pane **280**
(min 240 / max 320) · Assist panel **340** (`panel-w`) · canvas min **560** · page margins **24** ·
card padding **16** · card gap **12** · row padding **8×12** · input padding **6×12** ·
icons **16** in controls / **20** in rail. Splitters: 6px hit area, 1px painted hairline.

**Hairlines:** 1px always; 2px reserved for focus ring and title-field underline.

**Focus ring:** keyboard-only (focus reason Tab/Backtab/Shortcut): 2px `accent/rest`,
1px outside the control, radius = control radius + 2 — one `QProxyStyle` override of
`PE_FrameFocusRect`. QSS fallback without layout shift: rest `border:1px; padding:6px 12px` →
focus `border:2px; padding:5px 11px`. Selection and focus are independent and may coexist.

---

## 6. Iconography

Keep runtime QPainter line-art (onefile-safe, token-tinted, one aesthetic). Formalize:
**24-grid, stroke `max(1.4, size/11)`, RoundCap/RoundJoin.**
Fixes: render at `ceil(devicePixelRatioF())` (today hardcoded 2.0 — soft at 150%).
Add ~25–30 glyphs: filter, sort, calendar, tag, folder, file, image, link, copy, pin, eye,
undo, export, package, keyboard, command, flask, cloud, cloud-off, chip(local model),
wifi-off, send, stop, refresh, panel-right.
**Filled variants for exactly the five rail destinations** (selected state). No icon fonts,
no bundled TTF.

---

## 7. Motion Grammar

**Durations:** hint 80 · fast 120 · base 150 · move 250 · enter 400 · loop 1200 (ms).
**Reduced motion:** `SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION)` false → all 0.

**Easing (QEasingCurve.BezierSpline):**
decelerate (entrances) `(0.1,0.9)(0.2,1)(1,1)` ≈ OutCubic ·
accelerate (exits) `(0.7,0)(1,0.5)(1,1)` ≈ InCubic ·
standard (moves) `(0.8,0)(0.2,1)(1,1)` ≈ InOutCubic.

**The only allowed idiom** — one `animate(target, prop, end, ms, curve)` helper: stop prior
anim (interrupt = jump, never overlap), duration 0 under reduce-motion, remove opacity
effects on finish.

**Signature micro-interactions:**
1. **Nav pill slide** — 3×20px accent bar animates `pos()` between rail items, 250ms standard. The pill always exists somewhere: the dead-nav state becomes unrepresentable.
2. **Card hover/press** — border/fill lerp 120ms via QVariantAnimation → custom paint (never per-frame setStyleSheet); press = fill+1px content shift, 80ms. No scale transforms.
3. **Page transition (ruling C3)** — `grab()` both pages, hard-swap underneath, crossfade + 12px directional slide on the static pixmaps (150/250ms decelerate). Same mechanism fades theme/language switches (kills the documented flicker class).
4. **Save pulse** — on autosave commit: save chip swaps to check + 2px accent underline sweeps the editor header, 600ms one-shot. The local-first heartbeat, wired to the real commit.
5. **AI streaming** — 2px bar, gradient stop loops 0→1, 1200ms, in provenance color. No spinning sparkles.
6. **Block insert/delete** — placeholder frame animates maximumHeight 0→measured (250ms) + fade; real QTextEdit swaps in at end. Delete collapses 150ms accelerate. Bulk loads appear instantly.
7. **Panel slide** — Assist/properties animate `maximumWidth` 0↔340 (250ms decelerate), content fades 120ms after 80ms delay.
8. **Lock engage** — banner slides 200ms; shackle closes + 4px settle. Dignified, once.

**Ban list:** per-frame setStyleSheet / unpolish-polish · animating shadow blurRadius ·
any live blur · opacity effects on scrolling lists · widget transforms/scale ·
animating layouts containing live QTextEdits · live QStackedWidget slides.

---

## 8. Token Plumbing & Component Rules

- Three layers feed one `Template.substitute`: primitives → semantic names (above) →
  derived states computed in Python (`QColor.lighter(112)`), not hand-maintained hexes.
- QSS consumes only semantic names; `theme.py` exposes the same names to QPainter widgets —
  stylesheet and custom paint cannot drift.
- **Purge inline `setStyleSheet`** (badge/chip/warn_chip call sites) → dynamic properties +
  attribute selectors + one `repolish(w)` helper. The codebase already uses this pattern.
- Theme/language switch: swap sheet + retint icons + repolish chips only — **never rebuild
  views** (grab-fade covers the seam).
- Status rendering: `(fg, tint, spine)` triples; spine = 3px left bar; pill by code.
- Buttons: primary (accent fill) / secondary (surface/2 + hairline) / ghost (transparent) /
  danger (text `danger`, fill on hover). One primary per surface.
- Inputs: `field/rest` well + hairline; focus per §5. Read-only = surface/2 fill, no well.
- Empty states: QPainter line illustration (icon grammar), one sentence, one CTA.

## 9. Accessibility & Environment Floors

AA 4.5:1 for all meaning-bearing text (verified in §1 tables) · 3:1 for focus ring ·
keyboard path for every action (palette guarantees a floor) · reduce-motion honored ·
HiDPI test matrix 100/125/150/200% both themes · zh/en both locales in every screen QA ·
tray, toasts, and reminder popups use these tokens (no stock QMessageBox styling).
