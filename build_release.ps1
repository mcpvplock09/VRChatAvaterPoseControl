param(
    [string]$PythonExe = "",
    [switch]$SkipDependencyInstall
)

$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $ProjectDir

if (-not $PythonExe) {
    $venvDir = Join-Path $ProjectDir ".build_venv"
    $venvPython = Join-Path $venvDir "Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $venvPython)) {
        $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
        if ($null -eq $pythonCommand) {
            throw "Python 3.10+ was not found. Pass -PythonExe with the full python.exe path."
        }
        & $pythonCommand.Source -m venv $venvDir
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to create the isolated build environment."
        }
    }
    if (-not (Test-Path -LiteralPath $venvPython)) {
        throw "The isolated build environment is invalid: $venvPython"
    }
    $PythonExe = $venvPython
}

if (-not $SkipDependencyInstall) {
    & $PythonExe -m pip install --disable-pip-version-check -r "requirements-build.txt"
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install pinned build dependencies."
    }
}

$requiredFiles = @(
    "start.py",
    "minito_oscpose\__init__.py",
    "minito_oscpose\core\stream.py",
    "minito_oscpose\formats\_legacy.py",
    "minito_oscpose\rendering\_legacy.py",
    "minito_oscpose_icon.ico",
    "version_info.txt",
    "Minito_OSCPOSE.spec",
    "fbx\Milfy_Standard_Proxy.vrm"
)

foreach ($relativePath in $requiredFiles) {
    if (-not (Test-Path -LiteralPath (Join-Path $ProjectDir $relativePath))) {
        throw "Required build file is missing: $relativePath"
    }
}

& $PythonExe -m PyInstaller --noconfirm --clean "Minito_OSCPOSE.spec"
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

$exePath = Join-Path $ProjectDir "dist\Minito_OSCPOSE\Minito_OSCPOSE.exe"
if (-not (Test-Path -LiteralPath $exePath)) {
    throw "Expected executable was not produced: $exePath"
}

$unityPackageBuilder = Join-Path $ProjectDir "build_unitypackage.ps1"
& powershell -NoProfile -ExecutionPolicy Bypass -File $unityPackageBuilder
if ($LASTEXITCODE -ne 0) {
    throw "Unity package build failed with exit code $LASTEXITCODE"
}
$unityPackagePath = Join-Path $ProjectDir "dist\Minito_OSCPOSE_Unity_v3.1.1.unitypackage"
if (-not (Test-Path -LiteralPath $unityPackagePath -PathType Leaf)) {
    throw "Expected Unity package was not produced: $unityPackagePath"
}

$file = Get-Item -LiteralPath $exePath
$hash = Get-FileHash -LiteralPath $exePath -Algorithm SHA256
$portableDir = Split-Path -Parent $exePath
$portableUnityDir = Join-Path $portableDir "Unity"
New-Item -ItemType Directory -Path $portableUnityDir -Force | Out-Null
Copy-Item -LiteralPath $unityPackagePath -Destination (Join-Path $portableUnityDir (Split-Path -Leaf $unityPackagePath)) -Force
$zipPath = Join-Path $ProjectDir "dist\Minito_OSCPOSE_Portable_v4.0.0.zip"
if (Test-Path -LiteralPath $zipPath) {
    Remove-Item -LiteralPath $zipPath -Force
}
Compress-Archive -LiteralPath $portableDir -DestinationPath $zipPath -CompressionLevel Optimal
$zipHash = Get-FileHash -LiteralPath $zipPath -Algorithm SHA256

Write-Host ""
Write-Host "Built: $($file.FullName)"
Write-Host "Size:  $([math]::Round($file.Length / 1MB, 2)) MB"
Write-Host "EXE SHA256: $($hash.Hash)"
Write-Host "UnityPackage: $unityPackagePath"
Write-Host "ZIP:   $zipPath"
Write-Host "ZIP SHA256: $($zipHash.Hash)"
