import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from lab_notebook.report_export import write_pdf, html_shell, ensure_pdf_app
ensure_pdf_app()
from PySide6.QtPdf import QPdfDocument
from PySide6.QtCore import QSize

out = Path("_probe/text.pdf")
write_pdf(html_shell("<h1>实验记录 Heading</h1><p>正文 body text 12345</p>"), out)
d = QPdfDocument()
st = d.load(str(out))
print("load:", st)
img = d.render(0, QSize(900, 1272))
print("img:", img.width(), img.height(), img.isNull())
img.save("_probe/text_render.png", "PNG")
print("saved")
