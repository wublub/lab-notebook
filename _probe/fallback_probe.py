"""Exercise the no-Office fallback renderers directly and report page content."""
import sys, tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv)

from lab_notebook import attachment_render as ar
from pypdf import PdfReader

samples = Path(__file__).parent / "samples"
work = Path(tempfile.mkdtemp(prefix="labfb-"))

cases = [
    ("sample.docx", ar._render_word_fallback_pdf),
    ("wide.xlsx", ar._render_excel_fallback_pdf),
    ("deck.pptx", ar._render_pptx_fallback_pdf),
]

for name, fn in cases:
    src = samples / name
    if not src.exists():
        print(f"MISSING {name}")
        continue
    out = work / f"{Path(name).stem}-fallback.pdf"
    try:
        ok = fn(src, out, None, None)
    except Exception as exc:
        print(f"{name}: EXCEPTION {type(exc).__name__}: {exc}")
        continue
    if not ok or not out.exists():
        print(f"{name}: returned {ok}, no output")
        continue
    reader = PdfReader(str(out))
    print(f"{name}: {len(reader.pages)} pages, {out.stat().st_size} bytes")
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
        print(f"   p{i+1} {w}x{h} {orient} imgs={imgs} text={txt[:160]!r}")

print("WORKDIR", work)
