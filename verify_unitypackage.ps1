param(
    [string]$ReferenceProject = $env:APC_UNITY_REFERENCE_PROJECT,
    [string]$UnityPath = "C:\Program Files\Unity 2022.3.22f1\Editor\Unity.exe"
)

$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PackagePath = Join-Path $ProjectDir "dist\VRChatAvaterPoseControl_Unity_v3.1.1.unitypackage"
$BuildRoot = Join-Path $ProjectDir "build"
$VerificationProject = Join-Path $BuildRoot "APCUnityVerificationProject"
$ImportLog = Join-Path $BuildRoot "apc-unity-import.log"
$VerifyLog = Join-Path $BuildRoot "apc-unity-ndmf-verify.log"
$TestSource = Join-Path $ProjectDir "unity\VRChatAvaterPoseControlTests\ApcPackageVerification.cs"

if (-not $ReferenceProject -or -not (Test-Path -LiteralPath $ReferenceProject)) {
    throw "Pass -ReferenceProject with a VRChat Unity project containing VRChat SDK, NDMF, and Modular Avatar, or set APC_UNITY_REFERENCE_PROJECT."
}
if (-not (Test-Path -LiteralPath $UnityPath -PathType Leaf)) {
    throw "Unity executable was not found: $UnityPath"
}
$ReferenceProject = (Resolve-Path -LiteralPath $ReferenceProject).Path
$OriginalReferenceProject = $ReferenceProject
$ReferencePackages = Join-Path $ReferenceProject "Packages"
$ReferenceSettings = Join-Path $ReferenceProject "ProjectSettings"
if (-not (Test-Path -LiteralPath $ReferencePackages -PathType Container)) {
    throw "Reference project is missing Packages: $ReferencePackages"
}
if (-not (Test-Path -LiteralPath $ReferenceSettings -PathType Container)) {
    throw "Reference project is missing ProjectSettings: $ReferenceSettings"
}

function Add-CachedEmbeddedPackage {
    param(
        [Parameter(Mandatory = $true)]
        [string]$SourceProject,
        [Parameter(Mandatory = $true)]
        [string]$DestinationPackages,
        [Parameter(Mandatory = $true)]
        [string]$PackageName
    )

    $destination = Join-Path $DestinationPackages $PackageName
    if (Test-Path -LiteralPath $destination -PathType Container) {
        return
    }
    $packageCache = Join-Path $SourceProject "Library\PackageCache"
    $cachedPackage = Get-ChildItem `
        -LiteralPath $packageCache `
        -Directory `
        -Filter "$PackageName@*" `
        -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1
    if (-not $cachedPackage) {
        throw "Verification dependency $PackageName was not found in $packageCache."
    }
    Copy-Item `
        -LiteralPath $cachedPackage.FullName `
        -Destination $destination `
        -Recurse
}

function Add-VerificationTestPackages {
    param(
        [Parameter(Mandatory = $true)]
        [string]$SourceProject,
        [Parameter(Mandatory = $true)]
        [string]$DestinationPackages
    )

    Add-CachedEmbeddedPackage `
        -SourceProject $SourceProject `
        -DestinationPackages $DestinationPackages `
        -PackageName "com.unity.test-framework"
    Add-CachedEmbeddedPackage `
        -SourceProject $SourceProject `
        -DestinationPackages $DestinationPackages `
        -PackageName "com.unity.ext.nunit"
}

$ReferenceStage = $null
$resolvedReference = [System.IO.Path]::GetFullPath($ReferenceProject)
$resolvedVerification = [System.IO.Path]::GetFullPath($VerificationProject)
if ($resolvedReference.TrimEnd("\") -ieq $resolvedVerification.TrimEnd("\")) {
    $ReferenceStage = Join-Path $env:TEMP ("APCUnityReference_" + [Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $ReferenceStage -Force | Out-Null
    Copy-Item -LiteralPath $ReferencePackages -Destination (Join-Path $ReferenceStage "Packages") -Recurse
    Copy-Item -LiteralPath $ReferenceSettings -Destination (Join-Path $ReferenceStage "ProjectSettings") -Recurse
    Add-VerificationTestPackages `
        -SourceProject $OriginalReferenceProject `
        -DestinationPackages (Join-Path $ReferenceStage "Packages")
    $ReferenceProject = $ReferenceStage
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
Add-VerificationTestPackages `
    -SourceProject $OriginalReferenceProject `
    -DestinationPackages (Join-Path $VerificationProject "Packages")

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
if (-not (Test-Path -LiteralPath (Join-Path $VerificationProject "Assets\VRChatAvaterPoseControl"))) {
    if (Test-Path -LiteralPath $ImportLog) {
        Get-Content -LiteralPath $ImportLog -Tail 200
    }
    throw "Unity package did not create Assets/VRChatAvaterPoseControl."
}

$verificationSourceDir = Join-Path `
    $VerificationProject `
    "Assets\VRChatAvaterPoseControl\Editor\APC_Verification"
New-Item -ItemType Directory -Path $verificationSourceDir -Force | Out-Null
Copy-Item -LiteralPath $TestSource -Destination (Join-Path $verificationSourceDir "APCPackageVerification.cs") -Force

$verifyProcess = Start-Process `
    -FilePath $UnityPath `
    -ArgumentList @(
        "-batchmode",
        "-nographics",
        "-quit",
        "-projectPath",
        $VerificationProject,
        "-executeMethod",
        "APC.Tests.APCPackageVerification.Run",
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
        -Pattern "APC_UNITYPACKAGE_VERIFICATION_OK" `
        -Quiet)) {
    Get-Content -LiteralPath $VerifyLog -Tail 250
    throw "Imported APC Unity package did not pass NDMF verification."
}

Write-Output "APC .unitypackage import and NDMF verification passed."
if ($ReferenceStage -and (Test-Path -LiteralPath $ReferenceStage)) {
    Remove-Item -LiteralPath $ReferenceStage -Recurse -Force
}
