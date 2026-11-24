param(
    [string]$ReferenceProject = $env:MINITO_UNITY_REFERENCE_PROJECT,
    [string]$UnityPath = "C:\Program Files\Unity 2022.3.22f1\Editor\Unity.exe"
)

$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PackagePath = Join-Path $ProjectDir "dist\Minito_OSCPOSE_Unity_v3.1.1.unitypackage"
$BuildRoot = Join-Path $ProjectDir "build"
$VerificationProject = Join-Path $BuildRoot "MinitoUnityVerificationProject"
$ImportLog = Join-Path $BuildRoot "minito-unity-import.log"
$VerifyLog = Join-Path $BuildRoot "minito-unity-ndmf-verify.log"
$TestSource = Join-Path $ProjectDir "unity\MinitoOSCPOSETests\MinitoPackageVerification.cs"

if (-not $ReferenceProject -or -not (Test-Path -LiteralPath $ReferenceProject)) {
    throw "Pass -ReferenceProject with a VRChat Unity project containing VRChat SDK, NDMF, and Modular Avatar, or set MINITO_UNITY_REFERENCE_PROJECT."
}
if (-not (Test-Path -LiteralPath $UnityPath -PathType Leaf)) {
    throw "Unity executable was not found: $UnityPath"
}

& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $ProjectDir "build_unitypackage.ps1")
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $PackagePath)) {
    throw "Unity package build failed."
}

New-Item -ItemType Directory -Path $BuildRoot -Force | Out-Null
if (Test-Path -LiteralPath $VerificationProject) {
    $resolvedBuild = [System.IO.Path]::GetFullPath($BuildRoot).TrimEnd("\")
    $resolvedVerification = [System.IO.Path]::GetFullPath($VerificationProject)
    if (-not $resolvedVerification.StartsWith(
            $resolvedBuild + "\",
            [System.StringComparison]::OrdinalIgnoreCase
        )) {
        throw "Unsafe verification project path: $resolvedVerification"
    }
    Remove-Item -LiteralPath $resolvedVerification -Recurse -Force
}
New-Item -ItemType Directory -Path (Join-Path $VerificationProject "Assets") -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $ReferenceProject "Packages") -Destination (Join-Path $VerificationProject "Packages") -Recurse
Copy-Item -LiteralPath (Join-Path $ReferenceProject "ProjectSettings") -Destination (Join-Path $VerificationProject "ProjectSettings") -Recurse

foreach ($logPath in @($ImportLog, $VerifyLog)) {
    if (Test-Path -LiteralPath $logPath) {
        Remove-Item -LiteralPath $logPath -Force
    }
}

$importProcess = Start-Process `
    -FilePath $UnityPath `
    -ArgumentList @(
        "-batchmode",
        "-nographics",
        "-quit",
        "-projectPath",
        $VerificationProject,
        "-importPackage",
        $PackagePath,
        "-logFile",
        $ImportLog
    ) `
    -PassThru `
    -WindowStyle Hidden
if (-not $importProcess.WaitForExit(600000)) {
    Stop-Process -Id $importProcess.Id -Force -ErrorAction SilentlyContinue
    throw "Unity package import timed out."
}
if (-not (Test-Path -LiteralPath (Join-Path $VerificationProject "Assets\Minito_OSCPOSE"))) {
    if (Test-Path -LiteralPath $ImportLog) {
        Get-Content -LiteralPath $ImportLog -Tail 200
    }
    throw "Unity package did not create Assets/Minito_OSCPOSE."
}

$verificationSourceDir = Join-Path $VerificationProject "Assets\Minito_OSCPOSE_Verification"
New-Item -ItemType Directory -Path $verificationSourceDir -Force | Out-Null
Copy-Item -LiteralPath $TestSource -Destination (Join-Path $verificationSourceDir "MinitoPackageVerification.cs") -Force

$verifyProcess = Start-Process `
    -FilePath $UnityPath `
    -ArgumentList @(
        "-batchmode",
        "-nographics",
        "-quit",
        "-projectPath",
        $VerificationProject,
        "-executeMethod",
        "Minito.OSCPose.Tests.MinitoPackageVerification.Run",
        "-logFile",
        $VerifyLog
    ) `
    -PassThru `
    -WindowStyle Hidden
if (-not $verifyProcess.WaitForExit(600000)) {
    Stop-Process -Id $verifyProcess.Id -Force -ErrorAction SilentlyContinue
    throw "Unity NDMF verification timed out."
}
if ($verifyProcess.ExitCode -ne 0) {
    Get-Content -LiteralPath $VerifyLog -Tail 250
    throw "Unity NDMF verification failed with exit code $($verifyProcess.ExitCode)."
}
if (-not (Select-String `
        -LiteralPath $VerifyLog `
        -Pattern "MINITO_UNITYPACKAGE_VERIFICATION_OK" `
        -Quiet)) {
    Get-Content -LiteralPath $VerifyLog -Tail 250
    throw "Imported Minito Unity package did not pass NDMF verification."
}

Write-Output "Minito .unitypackage import and NDMF verification passed."
