param([string]$Source, [string]$Target)
$ErrorActionPreference = 'Stop'
$ppt = New-Object -ComObject PowerPoint.Application
$pres = $null
try {
  $pres = $ppt.Presentations.Open($Source, -1, 0, 0)
  $pres.SaveAs($Target, 32)
  Write-Output "OK saveas32"
} catch {
  Write-Output "ERR saveas32: $($_.Exception.Message)"
} finally {
  if ($pres -ne $null) { try { $pres.Close() | Out-Null } catch {} }
  $ppt.Quit() | Out-Null
}
