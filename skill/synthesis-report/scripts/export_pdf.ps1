param([Parameter(Mandatory)][string]$Docx)
$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath $Docx).Path
$pdf = [IO.Path]::ChangeExtension($source, '.pdf')
$word = New-Object -ComObject Word.Application
$doc = $null
try {
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $doc = $word.Documents.Open($source, $false, $true)
    $doc.Repaginate()
    $pages = $doc.ComputeStatistics(2)
    if ($pages -gt 20) { throw "Report exceeds 20 pages ($pages)" }
    $doc.ExportAsFixedFormat($pdf, 17)
    Write-Output "$pages pages -> $pdf"
} finally {
    if ($null -ne $doc) { $doc.Close(0) }
    $word.Quit()
}
