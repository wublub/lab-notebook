# Acceptance

The app passes acceptance only when the built exe is usable, not merely when
source code runs.

## Functional Acceptance

- `LabNotebook.exe` launches on Windows.
- The app creates or selects a `LabData` directory.
- If the exe directory is writable, `LabData` and `LabNotebook.config.json` are
  created beside the exe.
- If the exe directory is not writable, the user can choose a data directory and
  the fallback config is saved under `%APPDATA%\LabNotebook`.
- Only one app instance can write the same `LabData` at the same time.
- Projects can be created, renamed, selected, and soft-deleted.
- Experiment results can be created, renamed, selected, and soft-deleted.
- New experiment results contain the default template content.
- Result content can be edited, collapsed, moved up/down, deleted, and restored.
- Supported experiment-record content type is text/body result content.
- Todo items are managed in the standalone calendar page and can be added,
  completed, deleted, and exported.
- Text content can contain one or more image/file attachments, accepts pasted
  screenshots with Ctrl+V, and can be marked as a final experiment result.
- Attachments are copied into `LabData\attachments`.
- Duplicate attachments are stored once and referenced multiple times.
- Auto-save runs after edits and shows save state.
- The app restores the last selected project and record on restart.
- Search covers project names, record titles, block titles, and text blocks.
- Markdown export works for the current record and current project.
- Report export options can exclude attachments, include empty content blocks,
  and filter project/all-project exports by preset or custom date ranges.
- Project package export can include or exclude the global resource library.
- Quick capture can save text and optional attachments into an inbox.
- Interface supports Chinese and English resources and rebuilds the main UI
  after language changes.
- Core shortcuts can be customized in settings and are rebound after saving.
- Closing the main window hides it to the tray; tray Exit quits the app.

## Data Layout

```text
LabNotebook.exe
LabNotebook.config.json
LabData/
  lab.db
  .lock
  attachments/
  exports/
    markdown/
  backups/
    daily/
    manual/
  logs/
  temp/
```

## Verification

Verification should run:

- Python compile check
- Storage smoke test
- Markdown export smoke test
- PyInstaller build
- Built exe launch check
- Persistence check after restart
