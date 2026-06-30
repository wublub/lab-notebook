# Delivery Status

This file tracks the current delivered scope. It replaces the older M1-M4
planning split so the docs do not describe completed features as future work.

## Delivered

- Single-file Windows exe: `dist\LabNotebook.exe`
- Portable data rules: writable exe folder uses sibling `LabData`; otherwise the
  app asks the user to choose a writable data directory
- Project -> experiment result -> result content workflow
- Default experiment-result template
- Content types: text/body result content
- Standalone calendar todo page with add/edit/complete/delete and CSV export
- Text content supports multiple embedded image/file attachments, Ctrl+V pasted screenshots, and final-result marking
- Attachment copy into `LabData\attachments` with content-hash de-duplication
- Auto-save, last selection restore, and basic search
- Markdown, PDF, Word/docx, and `.labpkg` export
- Report export options for attachments, empty content blocks, and preset/custom date ranges
- `.labpkg` import as a copy and append-merge into the current project
- Project package option to include or exclude the global resource library
- Sample library and global resource library
- Optional tray reminders and optional Windows startup shortcut
- Close-to-tray background behavior with explicit tray Exit
- Chinese/English UI resources with runtime rebuild after switching language
- Font, theme, and core shortcut customization
- OpenAI-compatible AI draft generation without overwriting source content
- DPAPI-protected API key storage on Windows
- Diagnostic zip export with sensitive config and audit summaries redacted
- Block version history with diff and restore
- WAL-safe SQLite backup and restore
- Release verification script covering source smoke, data safety, exe smoke,
  portable layout, and single-file `dist` shape

## Optional Future Enhancements

- More granular schema migrations for future database versions
- Project-linked resource records instead of the current global-resource include
  toggle
- More advanced report filtering and image annotation
- More detailed end-to-end GUI regression tests
