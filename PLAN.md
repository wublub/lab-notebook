# PLAN — Lab Notebook UI/UX Redesign

## Guiding principles
1. **Local-first is visible, not just architectural.** Privacy/offline/data-ownership state
   must be legible in the UI (storage location, offline AI, "your data never leaves this PC").
2. **Fluent 2 in spirit, Qt in reality.** We simulate Mica (layered translucent gradient fill),
   elevation (QGraphicsDropShadowEffect on cards), and motion (QPropertyAnimation / QVariantAnimation).
   True DWM Mica is an optional win32 enhancement, never a dependency.
3. **One primary action per surface.** Kill the three-competing-"New" problem.
4. **Project → Entry → Content is the spine.** Everything else (todos, review, library, export,
   AI) orbits it and must be reachable in ≤2 clicks or via a command palette (Ctrl+K).
5. **Scientific rigor as an aesthetic.** Monospace for IDs/timestamps/quantities, a calm
   "lab paper" light theme and a "graphite" dark theme, signature/lock states that read as legally serious.

## Information architecture decisions
- **Three-zone shell:** (A) rail — persistent navigation + project tree; (B) list/context pane;
  (C) document canvas. Panes B/C collapse responsively.
- **Command palette (Ctrl+K)** becomes the home for the 11 buried overflow actions + global search.
- **Metadata → collapsible "properties" strip** (Notion-style) instead of a permanent form grid.
- **AI → first-class right-docked "Assist" panel** with Local/Cloud/Offline status pill.
- **Nav model:** Home, Projects (tree), Review, Calendar, Library — each a real selected state.

## Output contract (must follow exactly)
Exactly 5 sections, no preface/conclusion/meta:
1. Current Major Problems
2. New Information Architecture & Navigation
3. Complete UI Redesign Proposal (screen by screen)
4. Design System
5. Implementation Roadmap
