param([string]$Dossier=$PSScriptRoot)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms.DataVisualization
$chart=New-Object System.Windows.Forms.DataVisualization.Charting.Chart
$chart.Width=1050
$chart.Height=540
$area=$chart.ChartAreas.Add('Débit')
$area.AxisY.Title='Tokens générés par seconde'
$area.AxisX.Title='Threads CPU demandés'
$area.AxisX.Interval=2
$area.AxisY.Minimum=0
$area.AxisX.Minimum=0
$area.AxisX.Maximum=34
$area.AxisX.MajorGrid.Enabled=$false
$area.AxisY.MajorGrid.LineColor=[Drawing.Color]::Gainsboro
$null=$chart.Legends.Add('Prompts')
$null=$chart.Titles.Add('DeepSeek 1214 avec DSpark compact sur RTX 4080')
$rows=Import-Csv (Join-Path $Dossier 'comparatif.csv')
foreach($test in 'chat','code','raisonnement'){
    $s=$chart.Series.Add($test)
    $s.ChartType='Line'
    $s.MarkerStyle='Circle'
    $s.MarkerSize=7
    $s.BorderWidth=3
    $points=$rows | Where-Object {$_.profil -match '^cpu\d+$' -and $_.test -eq $test -and $_.suite -eq 'screen'} | Sort-Object {[int]$_.profil.Substring(3)}
    foreach($p in $points){
        $value=[double]::Parse($p.generation_med,[cultureinfo]::InvariantCulture)
        $null=$s.Points.AddXY([int]$p.profil.Substring(3),$value)
    }
}
$chart.SaveImage((Join-Path $Dossier 'threads.png'),'Png')
$chart.Dispose()

$prefill=$rows | Where-Object {$_.suite -eq 'prefill' -and $_.test -match '^prefill-\d+-first$' -and $_.prefill_med}
if ($prefill) {
    $fig=New-Object System.Windows.Forms.DataVisualization.Charting.Chart
    $fig.Width=1050
    $fig.Height=540
    $a=$fig.ChartAreas.Add('Préfill')
    $a.AxisX.IsLogarithmic=$true
    $a.AxisX.LogarithmBase=2
    $a.AxisX.Title='Longueur cible du prompt (tokens)'
    $a.AxisY.Title='Tokens effectivement lus par seconde'
    $a.AxisY.Minimum=0
    $a.AxisY.MajorGrid.LineColor=[Drawing.Color]::Gainsboro
    $null=$fig.Legends.Add('Profil')
    $null=$fig.Titles.Add('Préfill sur un nouveau document')
    foreach($group in ($prefill | Group-Object profil)){
        $s=$fig.Series.Add($group.Name)
        $s.ChartType='Line'
        $s.BorderWidth=3
        $s.MarkerSize=7
        $s.MarkerStyle='Circle'
        foreach($p in ($group.Group | Sort-Object {[int]($_.test.Split('-')[1])})){
            $null=$s.Points.AddXY([int]$p.test.Split('-')[1],[double]::Parse($p.prefill_med,[cultureinfo]::InvariantCulture))
        }
    }
    $fig.SaveImage((Join-Path $Dossier 'prefill.png'),'Png')
    $fig.Dispose()
}
