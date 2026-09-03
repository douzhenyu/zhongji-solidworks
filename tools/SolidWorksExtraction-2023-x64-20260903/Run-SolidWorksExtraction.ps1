[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$DrawingPath,

    [Parameter(Position = 1)]
    [string]$OutputDirectory = (Join-Path $PSScriptRoot 'output'),

    [double]$ContactToleranceMm = 0.05,

    [double]$DetailedDistanceLimitMm = 25.0,

    [string]$RulesPath
)

$ErrorActionPreference = 'Stop'

$drawing = (Resolve-Path -LiteralPath $DrawingPath).Path
if ([System.IO.Path]::GetExtension($drawing) -ine '.slddrw') {
    throw "DrawingPath must point to a .slddrw file: $drawing"
}

$output = [System.IO.Path]::GetFullPath($OutputDirectory)
$bin = Join-Path $PSScriptRoot 'bin'
$apiExtractor = Join-Path $bin 'SolidWorksDrawingExtractor.exe'
$spatialAnalyzer = Join-Path $bin 'SolidWorksSpatialAnalyzer.exe'

foreach ($required in @($apiExtractor, $spatialAnalyzer)) {
    if (-not (Test-Path -LiteralPath $required -PathType Leaf)) {
        throw "Package file is missing: $required"
    }
}

if ($RulesPath) {
    $RulesPath = (Resolve-Path -LiteralPath $RulesPath).Path
}

New-Item -ItemType Directory -Force -Path $output | Out-Null
$stem = [System.IO.Path]::GetFileNameWithoutExtension($drawing)
$apiJson = Join-Path $output ($stem + '_api.json')
$spatialJson = Join-Path $output ($stem + '_spatial.json')
$pdf = Join-Path $output ($stem + '_api.pdf')

& $apiExtractor $drawing $apiJson $pdf
if ($LASTEXITCODE -ne 0) {
    throw "SolidWorksDrawingExtractor failed with exit code $LASTEXITCODE."
}

$apiResult = Get-Content -LiteralPath $apiJson -Raw -Encoding UTF8 | ConvertFrom-Json
if (-not $apiResult.pdfExport.success -or -not (Test-Path -LiteralPath $pdf -PathType Leaf)) {
    throw "SolidWorks PDF export failed. errors=$($apiResult.pdfExport.errors), warnings=$($apiResult.pdfExport.warnings)"
}

$contact = $ContactToleranceMm.ToString([System.Globalization.CultureInfo]::InvariantCulture)
$detail = $DetailedDistanceLimitMm.ToString([System.Globalization.CultureInfo]::InvariantCulture)
if ($RulesPath) {
    & $spatialAnalyzer $drawing $spatialJson $contact $detail $RulesPath
} else {
    & $spatialAnalyzer $drawing $spatialJson $contact $detail
}
if ($LASTEXITCODE -ne 0) {
    throw "SolidWorksSpatialAnalyzer failed with exit code $LASTEXITCODE."
}

Get-Content -LiteralPath $spatialJson -Raw -Encoding UTF8 | ConvertFrom-Json | Out-Null

[pscustomobject]@{
    Drawing = $drawing
    ApiJson = $apiJson
    SpatialJson = $spatialJson
    Pdf = $pdf
    Rules = $RulesPath
}
