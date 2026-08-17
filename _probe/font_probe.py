"""Compare PDF text output under offscreen vs real windows Qt platform.

Run as:  python _probe/font_probe.py <platform>
"""
import sys
import os
from pathlib import Path

platform = sys.argv[1] if len(sys.argv) > 1 else "windows"
if platform == "offscreen":
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
else:
    os.environ.pop("QT_QPA_PLATFORM", None)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFontDatabase

app = QApplication.instance() or QApplication(sys.argv)

from lab_notebook.report_export import write_pdf, html_shell
from pypdf import PdfReader

families = QFontDatabase.families()
print(f"platform={platform} font_families={len(families)}")
print("has_yahei:", any("YaHei" in f for f in families))

body = "<h1>实验记录 Lab Record</h1><p>Latin text ABC 123</p>"
out = Path(__file__).parent / f"font-{platform}.pdf"
write_pdf(html_shell(body), out)

reader = PdfReader(str(out))
page = reader.pages[0]
res = page["/Resources"]
fonts = res.get("/Font", {})
text = page.extract_text() or ""
print("font_entries:", list(fonts.keys()))
print("extracted_repr:", repr(text[:80]))
