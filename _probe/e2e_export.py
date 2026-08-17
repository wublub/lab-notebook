"""End-to-end: real docx/xlsx/pptx/png attachments -> PDF export. Inspect what lands."""
import sys, os, shutil, tempfile, time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv)

from lab_notebook.storage import LabStorage
from lab_notebook.report_export import export_record_pdf
from lab_notebook.export_options import ExportOptions
from pypdf import PdfReader

samples = Path(__file__).parent / "samples"
work = Path(tempfile.mkdtemp(prefix="labe2e-"))
st = LabStorage(work / "data")

st.open()
pid = st.create_project("Export Probe")
rid = st.create_record(pid, "附件呈现测试", recorder="probe")
bid = st.add_block(rid, "text", "Attachments", {"text": "body text here"})

added = []
for name in ["inline.png", "sample.docx", "wide.xlsx", "deck.pptx"]:
    p = samples / name
    if not p.exists():
        print(f"MISSING {name}"); continue
    st.add_attachment(rid, bid, p, caption=name)
    added.append(name)
print("attached:", added)

out = work / "out.pdf"
t0 = time.time()
export_record_pdf(st, rid, out, ExportOptions())
elapsed = time.time() - t0
print(f"export took {elapsed:.1f}s -> {out.stat().st_size} bytes")

reader = PdfReader(str(out))
print(f"pages: {len(reader.pages)}")
for i, page in enumerate(reader.pages):
    w = round(float(page.mediabox.width), 1)
    h = round(float(page.mediabox.height), 1)
    orient = "landscape" if w > h else "portrait"
    res = page.get("/Resources", {})
    xo = res.get("/XObject", {})
    imgs = []
    try:
        for k in xo.keys():
            o = xo[k].get_object()
            if o.get("/Subtype") == "/Image":
                imgs.append(f"{o.get('/Width')}x{o.get('/Height')}")
    except Exception as e:
        imgs = [f"err:{e}"]
    txt = (page.extract_text() or "").strip().replace("\n", " / ")
    nfonts = len(res.get("/Font", {}) or {})
    print(f"  p{i+1} {w}x{h} {orient} fonts={nfonts} imgs={imgs} text[:90]={txt[:90]!r}")

print("WORKDIR", work)
