import sys, tempfile, zlib
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from lab_notebook.report_export import write_pdf, html_shell
from pypdf import PdfReader

tmp = Path(tempfile.mkdtemp())
out = tmp / "text.pdf"
write_pdf(html_shell("<h1>实验记录 Heading</h1><p>正文 body text 12345</p>"), out)
print("bytes:", out.stat().st_size)
r = PdfReader(str(out))
print("pages:", len(r.pages))
p = r.pages[0]
print("page keys:", list(p.keys()))
res = p.get("/Resources")
print("resources:", res)
data = p.get_contents().get_data()
print("content len:", len(data))
print(data[:600])
