$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$smokeDir = Join-Path $env:TEMP "LabNotebookSmoke"
$exeSmokeRoot = Join-Path $env:TEMP "LabNotebookExeSmokeRun"
if (Test-Path $smokeDir) {
    Remove-Item -LiteralPath $smokeDir -Recurse -Force
}
if (Test-Path $exeSmokeRoot) {
    Remove-Item -LiteralPath $exeSmokeRoot -Recurse -Force
}

Push-Location $root
try {
    python -m compileall lab_notebook
    python -m lab_notebook --smoke-test --data-dir $smokeDir

    $builtExe = Join-Path $root "dist\LabNotebook.exe"
    if (Test-Path $builtExe) {
        New-Item -ItemType Directory -Path $exeSmokeRoot | Out-Null
        $testExe = Join-Path $exeSmokeRoot "LabNotebook.exe"
        Copy-Item -LiteralPath $builtExe -Destination $testExe
        $smokeProc = Start-Process -FilePath $testExe -ArgumentList @("--smoke-test", "--data-dir", (Join-Path $exeSmokeRoot "SmokeData")) -WorkingDirectory $exeSmokeRoot -WindowStyle Hidden -Wait -PassThru
        if ($smokeProc.ExitCode -ne 0) {
            throw "Exe smoke failed with exit code $($smokeProc.ExitCode)"
        }
        $oldQt = $env:QT_QPA_PLATFORM
        $env:QT_QPA_PLATFORM = "offscreen"
        try {
            $uiProc = Start-Process -FilePath $testExe -ArgumentList @("--ui-smoke-test", "--data-dir", (Join-Path $exeSmokeRoot "UiData")) -WorkingDirectory $exeSmokeRoot -WindowStyle Hidden -Wait -PassThru
            if ($uiProc.ExitCode -ne 0) {
                throw "Exe UI smoke failed with exit code $($uiProc.ExitCode)"
            }
        }
        finally {
            $env:QT_QPA_PLATFORM = $oldQt
        }
    }
}
finally {
    Pop-Location
}
