# Lab Notebook / 实验记录本

Lab Notebook 是一个本地优先的 Windows 桌面实验记录工具，用于管理实验项目、实验记录、附件证据、待办提醒、报告导出和 AI 草稿辅助。数据默认保存在本机，不依赖云端服务。

## 功能概览

- 项目和实验记录管理
- 今日概览、待复核队列、待办日历和到期提醒
- 按日期分组的实验记录时间线，支持状态、时间范围和文本筛选
- 实验编号自动生成，支持记录人、复核人、签核时间戳和只读确认状态
- 文本块式实验内容编辑，支持 Markdown 编辑和预览
- 每个文本块可附加图片或文件，截图可直接粘贴
- 附件复制到本地 `LabData`，并按内容哈希去重
- Markdown、PDF、Word/docx 报告导出
- `.labpkg` 项目迁移包导入导出
- 本地 SQLite 存储、手动备份、托盘驻留每日备份和安全恢复
- 中文 / 英文界面切换，深色 / 浅色主题
- OpenAI 兼容 AI 草稿辅助，API key 使用 Windows DPAPI 保护
- 单文件 PyInstaller 打包为 `LabNotebook.exe`

## 技术栈

- Python 3.10+
- PySide6
- SQLite
- PyInstaller
- pypdf

## 从源码运行

在项目根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m lab_notebook
```

也可以直接运行入口脚本：

```powershell
python run_lab_notebook.py
```

## 打包 Windows EXE

```powershell
python -m PyInstaller --clean --noconfirm LabNotebook.spec
```

打包结果：

```text
dist\LabNotebook.exe
```

发布前建议运行验证脚本：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\verify_release.ps1 -Rebuild
```

## Smoke Tests

```powershell
python -m compileall lab_notebook
python -m lab_notebook --smoke-test --data-dir .tmp\Smoke
dist\LabNotebook.exe --smoke-test --data-dir .tmp\ExeSmoke
$env:QT_QPA_PLATFORM='offscreen'; dist\LabNotebook.exe --ui-smoke-test --data-dir .tmp\ExeUiSmoke
```

## 数据位置

默认情况下，打包后的应用会把配置和数据放在 exe 同级目录：

```text
LabNotebook.exe
LabNotebook.config.json
LabData\
  lab.db
  attachments\
  exports\
  backups\
  logs\
```

如果 exe 所在目录不可写，应用会提示选择一个可写的数据目录，并把备用配置写入：

```text
%APPDATA%\LabNotebook\LabNotebook.config.json
```

## 隐私与安全

- 应用采用本地优先设计，核心实验数据保存在本机 SQLite 数据库中。
- 附件会复制到 `LabData\attachments`，并按内容哈希去重。
- `.labpkg` 项目迁移包不会包含 API key。
- AI 功能只生成草稿，不会静默覆盖原始记录。
- 诊断包默认应避免暴露敏感路径和标题。

## 仓库结构

```text
lab_notebook\        应用源码
assets\              图标等静态资源
docs\                产品说明和验收文档
scripts\             验证和发布辅助脚本
run_lab_notebook.py  源码运行入口
LabNotebook.spec     PyInstaller 打包配置
requirements.txt     Python 依赖
```

## 不建议提交到 GitHub 的内容

以下内容通常是本地数据或构建产物，应通过 `.gitignore` 排除：

```text
LabData\
LabNotebook.config.json
.tmp\
build\
dist\
dist.zip
```

如果要发布 `LabNotebook.exe` 或 `dist.zip`，建议使用 GitHub Releases，而不是直接提交到源码仓库。

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
