param(
    [string]$PythonExe = "",
    [switch]$SkipDependencyInstall
)

$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $ProjectDir

$versionFile = Join-Path $ProjectDir "apc\version.py"
$versionMatch = [regex]::Match(
    (Get-Content -LiteralPath $versionFile -Raw),
    '__version__\s*=\s*"([^"]+)"'
)
if (-not $versionMatch.Success) {
    throw "Could not read the application version from $versionFile"
}
$version = $versionMatch.Groups[1].Value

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
    "apc\__init__.py",
    "apc\core\stream.py",
    "apc\formats\_legacy.py",
    "apc\rendering\_legacy.py",
    "apc_logo.ico",
    "apc_logo.png",
    "README.md",
    "README.en.md",
    "README.ja.md",
    "docs\images\main-window.png",
    "docs\images\gaze-control.png",
    "lang\en_US.json",
    "lang\zh_TW.json",
    "LICENSE",
    "installer\VRChatAvaterPoseControl.iss",
    "installer\languages\ChineseSimplified.isl",
    "installer\languages\ChineseTraditional.isl",
    "scripts\build_installer.ps1",
    "version_info.txt",
    "VRChatAvaterPoseControl.spec",
    "VRM\8590256991748008892.vrm",
    "THIRD_PARTY_NOTICES.md"
)

foreach ($relativePath in $requiredFiles) {
    if (-not (Test-Path -LiteralPath (Join-Path $ProjectDir $relativePath))) {
        throw "Required build file is missing: $relativePath"
    }
}

& $PythonExe -m PyInstaller --noconfirm --clean "VRChatAvaterPoseControl.spec"
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

$exePath = Join-Path $ProjectDir "dist\VRChatAvaterPoseControl\VRChatAvaterPoseControl.exe"
if (-not (Test-Path -LiteralPath $exePath)) {
    throw "Expected executable was not produced: $exePath"
}

$unityPackageBuilder = Join-Path $ProjectDir "build_unitypackage.ps1"
& powershell -NoProfile -ExecutionPolicy Bypass -File $unityPackageBuilder
if ($LASTEXITCODE -ne 0) {
    throw "Unity package build failed with exit code $LASTEXITCODE"
}
$unityPackagePath = Join-Path $ProjectDir "dist\VRChatAvaterPoseControl_Unity_v3.1.1.unitypackage"
if (-not (Test-Path -LiteralPath $unityPackagePath -PathType Leaf)) {
    throw "Expected Unity package was not produced: $unityPackagePath"
}

$file = Get-Item -LiteralPath $exePath
$hash = Get-FileHash -LiteralPath $exePath -Algorithm SHA256
$portableDir = Split-Path -Parent $exePath
$portableUnityDir = Join-Path $portableDir "Unity"
New-Item -ItemType Directory -Path $portableUnityDir -Force | Out-Null
Copy-Item -LiteralPath $unityPackagePath -Destination (Join-Path $portableUnityDir (Split-Path -Leaf $unityPackagePath)) -Force
foreach ($document in @("LICENSE", "README.md", "README.en.md", "README.ja.md", "THIRD_PARTY_NOTICES.md")) {
    Copy-Item -LiteralPath (Join-Path $ProjectDir $document) -Destination (Join-Path $portableDir $document) -Force
}
$portableLangDir = Join-Path $portableDir "lang"
New-Item -ItemType Directory -Path $portableLangDir -Force | Out-Null
foreach ($languageFile in @("en_US.json", "zh_TW.json")) {
    Copy-Item -LiteralPath (Join-Path $ProjectDir "lang\$languageFile") -Destination (Join-Path $portableLangDir $languageFile) -Force
}
$portableVrmDir = Join-Path $portableDir "VRM"
New-Item -ItemType Directory -Path $portableVrmDir -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $ProjectDir "VRM\8590256991748008892.vrm") -Destination (Join-Path $portableVrmDir "8590256991748008892.vrm") -Force
$portableImageDir = Join-Path $portableDir "docs\images"
New-Item -ItemType Directory -Path $portableImageDir -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $ProjectDir "docs\images\main-window.png") -Destination (Join-Path $portableImageDir "main-window.png") -Force
Copy-Item -LiteralPath (Join-Path $ProjectDir "docs\images\gaze-control.png") -Destination (Join-Path $portableImageDir "gaze-control.png") -Force
$zipPath = Join-Path $ProjectDir "dist\VRChatAvaterPoseControl_Portable_v$version.zip"
if (Test-Path -LiteralPath $zipPath) {
    Remove-Item -LiteralPath $zipPath -Force
}
Compress-Archive -LiteralPath $portableDir -DestinationPath $zipPath -CompressionLevel Optimal
$zipHash = Get-FileHash -LiteralPath $zipPath -Algorithm SHA256

$installerBuilder = Join-Path $ProjectDir "scripts\build_installer.ps1"
& powershell -NoProfile -ExecutionPolicy Bypass -File $installerBuilder -Root $ProjectDir
if ($LASTEXITCODE -ne 0) {
    throw "Windows installer build failed with exit code $LASTEXITCODE"
}
$installerPath = Join-Path $ProjectDir "dist\installer\VRChatAvaterPoseControl-$version-Setup.exe"
if (-not (Test-Path -LiteralPath $installerPath -PathType Leaf)) {
    throw "Expected installer was not produced: $installerPath"
}
$installerHash = Get-FileHash -LiteralPath $installerPath -Algorithm SHA256

Write-Host ""
Write-Host "Built: $($file.FullName)"
Write-Host "Size:  $([math]::Round($file.Length / 1MB, 2)) MB"
Write-Host "EXE SHA256: $($hash.Hash)"
Write-Host "UnityPackage: $unityPackagePath"
Write-Host "ZIP:   $zipPath"
Write-Host "ZIP SHA256: $($zipHash.Hash)"
Write-Host "Installer: $installerPath"
Write-Host "Installer SHA256: $($installerHash.Hash)"
