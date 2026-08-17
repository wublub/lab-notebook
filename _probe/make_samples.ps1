param([string]$OutDir)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

# --- Word sample: heading + bold + table + inline image ---
$png = Join-Path $OutDir 'inline.png'
Add-Type -AssemblyName System.Drawing
$bmp = New-Object System.Drawing.Bitmap 400, 240
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.Clear([System.Drawing.Color]::LightSteelBlue)
$g.FillEllipse([System.Drawing.Brushes]::Crimson, 40, 30, 300, 170)
$g.Dispose()
$bmp.Save($png, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()

$word = New-Object -ComObject Word.Application
$word.Visible = $false
try {
  $doc = $word.Documents.Add()
  $sel = $word.Selection
  $sel.Style = -2
  $sel.TypeText("实验方案 Protocol Heading")
  $sel.TypeParagraph()
  $sel.Style = -1
  $sel.Font.Bold = $true
  $sel.TypeText("This line is bold. 这行是粗体。")
  $sel.Font.Bold = $false
  $sel.TypeParagraph()
  $sel.TypeText("Normal paragraph with a list below:")
  $sel.TypeParagraph()
  $sel.Range.ListFormat.ApplyBulletDefault()
  $sel.TypeText("First bullet item")
  $sel.TypeParagraph()
  $sel.TypeText("Second bullet item")
  $sel.TypeParagraph()
  $sel.Range.ListFormat.RemoveNumbers()
  $sel.InlineShapes.AddPicture($png) | Out-Null
  $sel.TypeParagraph()
  $tbl = $doc.Tables.Add($sel.Range, 3, 3)
  $tbl.Borders.InsideLineStyle = 1
  $tbl.Borders.OutsideLineStyle = 1
  for ($r = 1; $r -le 3; $r++) {
    for ($c = 1; $c -le 3; $c++) {
      $tbl.Cell($r, $c).Range.Text = "R$r-C$c"
    }
  }
  $doc.SaveAs([ref](Join-Path $OutDir 'sample.docx'), [ref]16)
  $doc.Close($false) | Out-Null
} finally { $word.Quit() | Out-Null }

# --- Excel sample: 30 wide columns + colors ---
$excel = New-Object -ComObject Excel.Application
$excel.Visible = $false
$excel.DisplayAlerts = $false
try {
  $book = $excel.Workbooks.Add()
  $sheet = $book.Worksheets.Item(1)
  for ($c = 1; $c -le 30; $c++) {
    $sheet.Cells.Item(1, $c) = "Column_$c"
    $sheet.Cells.Item(1, $c).Interior.ColorIndex = 15
    $sheet.Cells.Item(1, $c).Font.Bold = $true
  }
  for ($r = 2; $r -le 25; $r++) {
    for ($c = 1; $c -le 30; $c++) {
      $sheet.Cells.Item($r, $c) = $r * $c
    }
  }
  $sheet.Range("A1:AD1").Borders.LineStyle = 1
  $sheet.Cells.Item(2,1).Formula = "=SUM(B2:D2)"
  $sheet.Range("A1:C1").Merge()
  $book.SaveAs((Join-Path $OutDir 'wide.xlsx'), 51)
  $book.Close($false) | Out-Null
} finally { $excel.Quit() | Out-Null }

# --- PowerPoint sample ---
try {
  $ppt = New-Object -ComObject PowerPoint.Application
  $pres = $ppt.Presentations.Add(0)
  $slide = $pres.Slides.Add(1, 2)
  $slide.Shapes.Item(1).TextFrame.TextRange.Text = "Slide Title 幻灯片"
  $slide.Shapes.Item(2).TextFrame.TextRange.Text = "Body bullet one`rBody bullet two"
  $slide2 = $pres.Slides.Add(2, 2)
  $slide2.Shapes.Item(1).TextFrame.TextRange.Text = "Second Slide"
  $slide2.Shapes.Item(2).TextFrame.TextRange.Text = "More content here"
  $pres.SaveAs((Join-Path $OutDir 'deck.pptx'), 24)
  $pres.Close() | Out-Null
  $ppt.Quit() | Out-Null
  Write-Output "PPTX_OK"
} catch { Write-Output "PPTX_SKIP: $_" }

Write-Output "SAMPLES_DONE"
