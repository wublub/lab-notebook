import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from lab_notebook.report_export import write_pdf, html_shell
from pypdf import PdfReader

tmp = Path(tempfile.mkdtemp())
out = tmp / "text.pdf"
write_pdf(html_shell("<h1>实验记录 Heading</h1><p>正文 body text 12345</p><table><tr><td>单元格</td><td>cell</td></tr></table>"), out)
r = PdfReader(str(out))
page = r.pages[0]
res = page.get("/Resources", {})
fonts = res.get("/Font", {})
print("fonts:", list(fonts.keys()))
for k, v in fonts.items():
    f = v.get_object()
    print(f"  {k}: subtype={f.get('/Subtype')} base={f.get('/BaseFont')}")
print("xobjects:", list(res.get("/XObject", {}).keys()))
txt = page.extract_text()
print("extracted:", repr(txt[:80]))
print("mediabox:", page.mediabox.width, page.mediabox.height)
