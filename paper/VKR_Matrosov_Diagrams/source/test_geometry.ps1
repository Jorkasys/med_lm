$ErrorActionPreference='Stop'
$miss=[Type]::Missing
function Prop($o,$n,$v) { $p=$o.Properties.Item($n); [void]$p.GetType().InvokeMember('Value',[System.Reflection.BindingFlags]::SetProperty,$null,$p,[object[]]@($miss,17,$v)) }
function Ref($o,$n,$v) { Prop $o $n $v.ObjectId }
function NewObj($parent,$type) { $list=$script:objects.Collect($parent,$miss,1); return $list.Add($type) }
function First($col) { foreach($item in $col) { return $item } }
$app=New-Object -ComObject ProcessModeler70.SCAPI
$bag=New-Object -ComObject ProcessModeler70.SCAPI.PropertyBag
[void]$bag.Add('Name','Matrosov_geometry')
[void]$bag.Add('ModelType',[int16]0)
$unit=$app.PersistenceUnits.Create($bag)
$session=$app.Sessions.Add(); [void]$session.Open($unit)
$objects=$session.ModelObjects; $root=$objects.Root
$txn=$session.BeginTransaction()
$act=First ($objects.Collect($root,'PMActivity'))
$diag=First ($objects.Collect($root,'PMDiagram'))
$box=First ($objects.Collect($root,'PMBox'))
Prop $act 'Name' 'Probe context'
Prop $box 'PMBoxCoordinates' ([int[]]@(400,230,750,430))
Prop $box 'PMDrawStyle' ([byte]24)
Write-Output 'SET BOX'
$dict=NewObj $root 'PMArrow'; Prop $dict 'Name' 'Input information'
$label=NewObj $diag 'PMArrowLabel'; Ref $label 'PMArrowRef' $dict
Prop $label 'PMTextBoundingBox' ([int[]]@(50,245,350,290))
Prop $label 'PMLabelConnectPoint' ([int[]]@(170,275))
Prop $label 'PMSegmentConnectPoint' ([int[]]@(170,300))
Prop $label 'PMDrawSquiggleFlag' ([byte]0)
Ref $label 'PMTextFontRef' (First ($objects.Collect($root,'PMFont')))
$seg=NewObj $label 'PMArrowSegment'
Prop $seg 'PMSourceConnectionRef' $diag.Properties.Item('PMLeftRef').Value()
Ref $seg 'PMSinkConnectionRef' $box
Prop $seg 'PMArrowDrawingStyleFlag' ([byte]0)
Prop $seg 'PMLineWidth' ([byte]1)
$points=New-Object 'int[,]' 2,2
$points[0,0]=30; $points[0,1]=300; $points[1,0]=400; $points[1,1]=300
Prop $seg 'PMVertices' $points
Prop $seg 'PMSinkTunnelStyle' ([byte]0);Prop $seg 'PMSourceTunnelStyle' ([byte]0)
Prop $seg 'PMLabeledSegment' 0
[void]$session.CommitTransaction($txn)
Write-Output ('SAVE '+$unit.Save('D:\med_proj\paper\VKR_Matrosov_Diagrams\qa\geometry.bp1'))
[void]$session.Close()
[void][System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($app)
