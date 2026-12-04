param(
    [string]$Root = ""
)

$ErrorActionPreference = "Stop"
if (-not $Root) {
    $Root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
}

$IsccCandidates = @(
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
)
$Iscc = $IsccCandidates |
    Where-Object { $_ -and (Test-Path -LiteralPath $_) } |
    Select-Object -First 1
if (-not $Iscc) {
    throw "Inno Setup 6 was not found. Install it before building the Windows installer."
}

$VersionFile = Join-Path $Root "apc\version.py"
$VersionMatch = [regex]::Match(
    (Get-Content -LiteralPath $VersionFile -Raw),
    '__version__\s*=\s*"([^"]+)"'
)
if (-not $VersionMatch.Success) {
    throw "Could not read the application version from $VersionFile"
}
$Version = $VersionMatch.Groups[1].Value

$PortableDir = Join-Path $Root "dist\VRChatAvaterPoseControl"
if (-not (Test-Path -LiteralPath $PortableDir -PathType Container)) {
    throw "Portable application directory is missing: $PortableDir"
}
$IssPath = Join-Path $Root "installer\VRChatAvaterPoseControl.iss"
$ExpectedSetup = Join-Path $Root "dist\installer\VRChatAvaterPoseControl-$Version-Setup.exe"

$Process = Start-Process `
    -FilePath $Iscc `
    -ArgumentList @("/DMyAppVersion=$Version", $IssPath) `
    -PassThru `
    -Wait `
    -WindowStyle Hidden
if ($Process.ExitCode -ne 0) {
    throw "Inno Setup build failed with exit code $($Process.ExitCode)."
}
if (-not (Test-Path -LiteralPath $ExpectedSetup -PathType Leaf)) {
    throw "Expected installer was not produced: $ExpectedSetup"
}

$Hash = Get-FileHash -LiteralPath $ExpectedSetup -Algorithm SHA256
Write-Host "Installer: $ExpectedSetup"
Write-Host "SHA256: $($Hash.Hash)"
