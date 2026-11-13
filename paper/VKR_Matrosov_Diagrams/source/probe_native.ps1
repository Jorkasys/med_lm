$ErrorActionPreference = 'Stop'
Write-Output 'STEP 1 COM'
$app = New-Object -ComObject ProcessModeler70.SCAPI
Write-Output ('API ' + $app.Name)
$bag = New-Object -ComObject ProcessModeler70.SCAPI.PropertyBag
[void]$bag.Add('Name', 'Matrosov_probe')
[void]$bag.Add('ModelType', [int16]0)
Write-Output 'STEP 2 CREATE'
$unit = $app.PersistenceUnits.Create($bag)
Write-Output ('CREATED ' + $unit.Name)
$path = 'D:\med_proj\paper\VKR_Matrosov_Diagrams\qa\probe_idef0.bp1'
Write-Output 'STEP 3 SAVE'
$saved = $unit.Save($path)
Write-Output ('SAVED ' + $saved)
[void][System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($app)
Write-Output 'DONE'
