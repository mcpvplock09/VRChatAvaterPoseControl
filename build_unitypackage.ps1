param(
    [string]$OutputPath = ""
)

$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SourceRoot = Join-Path $ProjectDir "unity\VRChatAvaterPoseControl"
$PackageJsonPath = Join-Path $SourceRoot "package.json"

if (-not (Test-Path -LiteralPath $PackageJsonPath -PathType Leaf)) {
    throw "Unity package.json is missing: $PackageJsonPath"
}
$PackageJson = Get-Content -LiteralPath $PackageJsonPath -Raw | ConvertFrom-Json
$PackageVersion = [string]$PackageJson.version
if (-not $PackageVersion) {
    throw "Unity package.json does not define a version."
}
if (-not $OutputPath) {
    $OutputPath = Join-Path $ProjectDir "dist\VRChatAvaterPoseControl_Unity_v$PackageVersion.unitypackage"
}
$OutputPath = [System.IO.Path]::GetFullPath($OutputPath)
$OutputDirectory = Split-Path -Parent $OutputPath
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null

$Tar = (Get-Command tar.exe -ErrorAction Stop).Source
$BuildRoot = Join-Path $ProjectDir "build"
New-Item -ItemType Directory -Path $BuildRoot -Force | Out-Null
$Staging = Join-Path $BuildRoot ("apc-unitypackage-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $Staging -Force | Out-Null

$EntryNames = [System.Collections.Generic.List[string]]::new()
try {
    $SourceFiles = Get-ChildItem -LiteralPath $SourceRoot -Recurse -File |
        Where-Object { $_.Extension -ne ".meta" } |
        Sort-Object FullName
    if (-not $SourceFiles) {
        throw "No Unity package source files were found."
    }
    $SourceRootUri = [System.Uri](
        [System.IO.Path]::GetFullPath($SourceRoot).TrimEnd("\") + "\"
    )

    foreach ($Source in $SourceFiles) {
        $MetaPath = "$($Source.FullName).meta"
        if (-not (Test-Path -LiteralPath $MetaPath -PathType Leaf)) {
            throw "Unity meta file is missing: $MetaPath"
        }
        $Meta = [System.IO.File]::ReadAllText($MetaPath)
        $Match = [regex]::Match($Meta, "(?m)^guid:\s*([0-9a-fA-F]{32})\s*$")
        if (-not $Match.Success) {
            throw "Unity meta file has no valid GUID: $MetaPath"
        }
        $Guid = $Match.Groups[1].Value.ToLowerInvariant()
        $RelativePath = [System.Uri]::UnescapeDataString(
            $SourceRootUri.MakeRelativeUri(
                [System.Uri]([System.IO.Path]::GetFullPath($Source.FullName))
            ).ToString()
        ).Replace("\", "/")
        $EntryDirectory = Join-Path $Staging $Guid
        New-Item -ItemType Directory -Path $EntryDirectory -Force | Out-Null
        Copy-Item -LiteralPath $Source.FullName -Destination (Join-Path $EntryDirectory "asset")
        Copy-Item -LiteralPath $MetaPath -Destination (Join-Path $EntryDirectory "asset.meta")
        [System.IO.File]::WriteAllText(
            (Join-Path $EntryDirectory "pathname"),
            ("Assets/VRChatAvaterPoseControl/" + $RelativePath),
            [System.Text.UTF8Encoding]::new($false)
        )
        $EntryNames.Add($Guid)
    }

    if (Test-Path -LiteralPath $OutputPath) {
        Remove-Item -LiteralPath $OutputPath -Force
    }
    & $Tar -czf $OutputPath -C $Staging @EntryNames
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $OutputPath -PathType Leaf)) {
        throw "APC Unity package creation failed."
    }

    $Hash = Get-FileHash -LiteralPath $OutputPath -Algorithm SHA256
    Write-Host "Built: $OutputPath"
    Write-Host "SHA256: $($Hash.Hash)"
}
finally {
    $ResolvedStaging = [System.IO.Path]::GetFullPath($Staging)
    $ResolvedBuild = [System.IO.Path]::GetFullPath($BuildRoot).TrimEnd("\")
    if (
        $ResolvedStaging.StartsWith(
            $ResolvedBuild + "\",
            [System.StringComparison]::OrdinalIgnoreCase
        ) -and
        (Test-Path -LiteralPath $ResolvedStaging)
    ) {
        Remove-Item -LiteralPath $ResolvedStaging -Recurse -Force
    }
}
