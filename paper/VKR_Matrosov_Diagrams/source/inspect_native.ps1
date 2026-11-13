$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject ProcessModeler70.SCAPI
Write-Output 'OPEN'
$unit = $app.PersistenceUnits.Add('D:\med_proj\paper\VKR_Matrosov_Diagrams\qa\probe_idef0.bp1')
Write-Output ('LOADED ' + $unit.Name)
$session = $app.Sessions.Add()
[void]$session.Open($unit)
$objects = $session.ModelObjects
Write-Output ('OBJECTS ' + $objects.Count)
$root=$objects.Root
foreach($object in $objects) {
  Write-Output ('OBJECT ' + $object.ClassName + ' | ' + $object.Name + ' | ' + $object.ObjectId)
  if ($object.ClassName -in @('PMModel','PMActivity','PMDiagram','PMBox','PMFont','PMBorder')) {
    foreach($p in $object.Properties) { try { Write-Output ('    '+$p.ClassName+' = '+$p.FormatAsString) } catch {} }
  }
}
[void]$session.Close()
[void][System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($app)
Write-Output 'DONE'
