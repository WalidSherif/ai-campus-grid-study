# Dump every filled table of an ETAP study result (SQL Server Compact file) to CSV, from a copy.
param([string]$File, [string]$Out, [string]$Dll = "C:\ETAP 1901\PlotManager\System.Data.SqlServerCe.dll")
$ErrorActionPreference = "Stop"
Add-Type -Path $Dll
New-Item -ItemType Directory -Force $Out | Out-Null
$copy = Join-Path $env:TEMP ("etap_" + [guid]::NewGuid().ToString("N") + ".sdf")
Copy-Item -LiteralPath $File $copy
$c = New-Object System.Data.SqlServerCe.SqlCeConnection "Data Source=$copy;Max Database Size=1024"
$c.Open()
function Read-Table($sql) { $a = New-Object System.Data.SqlServerCe.SqlCeDataAdapter $sql, $c; $t = New-Object System.Data.DataTable; [void]$a.Fill($t); , $t }
foreach ($r in (Read-Table "SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES").Rows) {
    $n = $r.TABLE_NAME; $t = Read-Table "SELECT * FROM [$n]"
    if ($t.Rows.Count) { $t | Export-Csv -NoTypeInformation -Encoding utf8 (Join-Path $Out "$n.csv"); "$n $($t.Rows.Count) rows" }
}
$c.Close(); Remove-Item -LiteralPath $copy

