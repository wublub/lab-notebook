# Lab Notebook Product Spec

## Product Direction

Lab Notebook is a local-first Windows desktop app for experiment results and
report preparation. The first complete product should support project-based
lab results, Notion-style lightweight content blocks, attachments, reminders,
reports, AI draft assistance, project packages, and a single-file exe.

Confirmed direction:

- App display name: `Lab Notebook` / `实验记录本`
- Executable: `LabNotebook.exe`
- Stack: Python + PySide6 + SQLite + PyInstaller
- Data default: `LabData` beside the exe
- Config default: `LabNotebook.config.json` beside the exe
- Fallback config: `%APPDATA%\LabNotebook\LabNotebook.config.json` when the exe
  directory is not writable
- First version is local-first and does not implement real multi-user login
- `.labpkg` is a selectable data migration package for moving a project,
  chosen experiment entries, or chosen content blocks to another computer; it
  is not an incremental sync package

## Core Workflow

The main workflow is project-first:

1. Create or open a project.
2. Add experiment results inside that project.
3. Edit each result as a vertical content list.
4. Attach images/files inside the relevant text content as experiment evidence.
5. Export a result or project to a report format.

Dates are properties of experiment results and are used for filtering and export ranges.
Report exports can include or exclude attachments and empty content blocks, plus
preset/custom date ranges for the current project or all projects. Data
migration packages are separate from report export and can include selected
entries/blocks plus their attachments, project samples, and optionally the
global resource library.

Todos are managed outside experiment records in a standalone calendar page under
the Home / Review navigation. Calendar todos can be added, completed, deleted,
and exported as CSV.

## Editor Model

The editor is a lightweight content editor, not a full Notion clone.

Current content types:

- Text, with embedded image/file attachments and final-result marking

Experiment results are created from a default template:

- Experiment purpose
- Samples / materials
- Conditions
- Procedure
- Results
- Conclusion
- Problems / exceptions
- Next steps

Content items can be reordered, collapsed, deleted, and restored from a simple
recycle flow. Empty content items are skipped in Markdown export.

## Data Safety

Data is local-first. API keys are never stored in project packages. Attachments
are copied into `LabData\attachments` and de-duplicated by content hash.

The current storage layer uses:

- SQLite for core data
- JSON for lightweight local config
- A data-directory lock to avoid two app instances writing the same `LabData`
- Basic backup and startup self-check

## Privacy Rules

AI rules:

- AI output is a draft and never silently overwrites original records.
- AI context scope must be visible before calls.
- Project packages do not include API keys.
- Diagnostic packages should redact sensitive paths/titles by default.
