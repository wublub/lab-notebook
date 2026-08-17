param(
    [switch]$Rebuild
)

$ErrorActionPreference = "Stop"

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments
    )
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$FilePath failed with exit code $LASTEXITCODE"
    }
}

$root = Split-Path -Parent $PSScriptRoot
$verifyRoot = Join-Path $root ".tmp\ReleaseVerify"
$portableRoot = Join-Path $verifyRoot "PortableExe"
$sourceSmoke = Join-Path $verifyRoot "SourceSmoke"
$securitySmoke = Join-Path $verifyRoot "SecuritySmoke"

if (Test-Path $verifyRoot) {
    Remove-Item -LiteralPath $verifyRoot -Recurse -Force
}
New-Item -ItemType Directory -Path $verifyRoot | Out-Null

Push-Location $root
try {
    Invoke-Checked python -m compileall lab_notebook
    Invoke-Checked python -m lab_notebook --smoke-test --data-dir $sourceSmoke
    Invoke-Checked python scripts\release_security_smoke.py --data-root $securitySmoke

    if ($Rebuild) {
        Invoke-Checked python -m PyInstaller --clean --noconfirm LabNotebook.spec
    }

    $sourceExe = Join-Path $root "dist\LabNotebook.exe"
    if (!(Test-Path -LiteralPath $sourceExe -PathType Leaf)) {
        throw "dist\LabNotebook.exe was not found"
    }

    New-Item -ItemType Directory -Path $portableRoot | Out-Null
    $testExe = Join-Path $portableRoot "LabNotebook.exe"
    Copy-Item -LiteralPath $sourceExe -Destination $testExe

    $exeSmokeDir = Join-Path $verifyRoot "ExeSmoke"
    $smokeProc = Start-Process -FilePath $testExe -ArgumentList @("--smoke-test", "--data-dir", $exeSmokeDir) -WorkingDirectory $portableRoot -WindowStyle Hidden -Wait -PassThru
    if ($smokeProc.ExitCode -ne 0) {
        throw "Exe smoke failed with exit code $($smokeProc.ExitCode)"
    }

    $oldQt = $env:QT_QPA_PLATFORM
    $env:QT_QPA_PLATFORM = "offscreen"
    try {
        $uiProc = Start-Process -FilePath $testExe -ArgumentList @("--ui-smoke-test") -WorkingDirectory $portableRoot -WindowStyle Hidden -Wait -PassThru
        if ($uiProc.ExitCode -ne 0) {
            throw "Portable UI smoke failed with exit code $($uiProc.ExitCode)"
        }
    }
    finally {
        $env:QT_QPA_PLATFORM = $oldQt
    }

    if (!(Test-Path (Join-Path $portableRoot "LabData\lab.db"))) {
        throw "Portable LabData was not created beside the exe"
    }
    if (!(Test-Path (Join-Path $portableRoot "LabNotebook.config.json"))) {
        throw "Portable config was not created beside the exe"
    }

    $hash = Get-FileHash $sourceExe -Algorithm SHA256
    Write-Output "RELEASE_VERIFY_OK exe=$sourceExe sha256=$($hash.Hash)"
}
finally {
    Pop-Location
}
