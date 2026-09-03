[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$required = @(
    'Run-SolidWorksExtraction.ps1',
    'README.md',
    'bin\SolidWorksDrawingExtractor.exe',
    'bin\SolidWorksSpatialAnalyzer.exe',
    'bin\SolidWorks.Interop.sldworks.dll',
    'bin\SolidWorks.Interop.swconst.dll',
    'src\SolidWorksDrawingExtractor.cs',
    'src\SolidWorksSpatialAnalyzer.cs'
)

$missing = @($required | Where-Object { -not (Test-Path -LiteralPath (Join-Path $PSScriptRoot $_) -PathType Leaf) })
if ($missing.Count -gt 0) {
    throw "Package is incomplete: $($missing -join ', ')"
}

$tokens = $null
$errors = $null
[System.Management.Automation.Language.Parser]::ParseFile(
    (Join-Path $PSScriptRoot 'Run-SolidWorksExtraction.ps1'),
    [ref]$tokens,
    [ref]$errors
) | Out-Null
if ($errors.Count -gt 0) {
    throw "Runner syntax error: $($errors[0].Message)"
}

[pscustomobject]@{
    Status = 'OK'
    FilesChecked = $required.Count
    Package = $PSScriptRoot
}
