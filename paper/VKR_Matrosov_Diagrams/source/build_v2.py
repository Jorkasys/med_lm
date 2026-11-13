from pathlib import Path
import xml.etree.ElementTree as E
import csv,json,math,textwrap
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pagesizes import A3,landscape
O=Path(r'D:\med_proj\paper\VKR_Matrosov_Diagrams'); W,H=1900,1200
pdfmetrics.registerFont(TTFont('Arial',r'C:\Windows\Fonts\arial.ttf'))
T='Аналитика подбора аналогов и дополнительного приёма препаратов'
C='Правила подбора аналогов, оценки неопределённости и обмена данными'
M='Модуль аналитики, графовое хранилище и вычислительные ресурсы'
N={
'0':['Подготовить данные и граф','Подобрать кандидатов-аналогов','Построить варианты назначений','Оценить сочетания препаратов','Сформировать и передать отчёт'],
'1':['Проверить запрос и подготовленные данные','Выбрать или обновить версию графа','Связать назначения с веществами','Сформировать контекст анализа'],
'2':['Выделить состав заменяемого препарата','Найти кандидатов по составу и справочнику','Проверить форму, дозировку и ограничения','Сформировать кандидатов с основаниями'],
'3':['Зафиксировать исходную схему','Сформировать варианты замены или добавления','Раскрыть состав и сформировать проверяемые пары'],
'4':['Получить сведения о взаимодействиях','Уточнить тип и направление эффектов','Оценить пробелы и неопределённость','Проверить повторения веществ и ограничения','Сопоставить варианты с исходной схемой']}
F={1:'Контекст анализа',2:'Контекст и кандидаты-аналогии',3:'Варианты и пары веществ',4:'Результаты оценки вариантов',5:'Ответ графового модуля о совместимости'}
F[2]='Контекст и кандидаты-аналоги'
inner={'1':['Принятые данные и диагностика','Версия графа и исходные данные','Назначения с идентификаторами веществ'], '2':['Состав и параметры замены','Кандидаты и справочные основания','Кандидаты, ограничения и неизвестные поля'], '3':['Исходные назначения и режим','Отдельные варианты и контрольная схема'], '4':['Наблюдаемые записи и непокрытые пары','Типизированные факты и пробелы','Факты, оценки и неизвестные случаи','Оценки сочетаний и ограничения']}
I=['Запрос врача из ИС больницы','Подготовленные назначения и ограничения пациента','Справочные записи о препаратах и взаимодействиях']
mx=E.Element('mxfile',host='app.diagrams.net',version='24.7.17'); diagrams=[];records=[]
class D:
 def __init__(self,notation,key):
  self.notation=notation;self.key=key;self.id=notation+'_'+key;self.label=('A-0' if key=='context' else 'A'+key) if notation=='IDEF0' else ('0' if key=='context' else 'Декомпозиция 0' if key=='0' else 'Декомпозиция '+key)
  self.title=T if key in ['context','0'] else N['0'][int(key)-1];self.items=[];self.nodes={};self.count=0
 def text(self,t,x,y,w,h=60,size=20,align='left'):self.items.append(dict(kind='text',t=t,x=x,y=y,w=w,h=h,size=size,align=align))
 def node(self,id,t,x,y,w=250,h=125,kind='process'):
  z=dict(kind=kind,id=id,t=t,x=x,y=y,w=w,h=h,size=22);self.items.append(z);self.nodes[id]=z
 def point(self,id,side='R',frac=.5):
  z=self.nodes[id];x,y,w,h=z['x'],z['y'],z['w'],z['h'];return {'R':(x+w,y+h*frac),'L':(x,y+h*frac),'T':(x+w*frac,y),'B':(x+w*frac,y+h)}[side]
 def arrow(self,pts,t='',label=None,src=None,dst=None,kind='I',code=None):
  self.count+=1;id='f'+str(self.count);self.items.append(dict(kind='arrow',id=id,pts=pts,t=t,src=src,dst=dst,role=kind))
  if label:self.text(t,*label,size=18)
  records.append([self.notation,self.label,code or id,src or 'Граница листа',dst or 'Граница листа',kind,t,json.dumps(pts)])
 def chain(self,a,b,t):
  s=self.point(a);e=self.point(b,'L');mx=s[0]+24;self.arrow([s,(mx,s[1]),(mx,e[1]),e],t,(s[0]+35,s[1]-45,210,70),a,b)
 def boundary(self,node,t,incoming=True,idx=0,total=1):
  z=self.nodes[node];y=z['y']+z['h']*(idx+1)/(total+1)
  yy=y if total==1 else z['y']+z['h']/2+(idx-(total-1)/2)*110
  if incoming:
   elbow=z['x']-25-idx*9
   self.arrow([(20,yy),(elbow,yy),(elbow,y),(z['x'],y)],t,(25,yy-98,max(z['x']-70,140),92),None,node,code='I'+str(idx+1))
  else:
   elbow=z['x']+z['w']+25+idx*9
   self.arrow([(z['x']+z['w'],y),(elbow,y),(elbow,yy),(1880,yy)],t,(elbow+10,yy-74,1880-elbow-20,70),node,None,'O',code='O'+str(idx+1))

 def bus(self,ids):
  self.text('C1  '+C,540,90,900,65,20,'center');self.text('M1  '+M,510,1080,1000,65,20,'center')
  # Shared trunk with junctions; branch ends connect to function sides.
  cs=[self.point(i,'T',.98)[0] for i in ids];ms=[self.point(i,'B',.03)[0] for i in ids]
  self.items.append(dict(kind='line',pts=[(min(cs),175),(max(cs),175)]));self.items.append(dict(kind='line',pts=[(min(ms),1050),(max(ms),1050)]))
  for id in ids:
   t=self.point(id,'T',.98);b=self.point(id,'B',.03);self.arrow([(t[0],175),t],src=None,dst=id,kind='C',code='C1');self.arrow([(b[0],1050),b],src=None,dst=id,kind='M',code='M1')
   for x,y in [(t[0],175),(b[0],1050)]:self.items.append(dict(kind='dot',x=x,y=y))
 def support(self,id,t,target,x,y,read=True):
  self.node(id,t,x,y,290,80,'store');s=self.point(id,'B') if read else self.point(target,'B');e=self.point(target,'T') if read else self.point(id,'T')
  self.arrow([s,(e[0],s[1]),e], 'Чтение' if read else 'Запись',None,id if read else target,target if read else id)
for nt in ['IDEF0','DFD']:
 for key in ['context','0','1','2','3','4']:
  d=D(nt,key);diagrams.append(d)
  if key=='context':
   d.node('p','0\n'+T,660,410,540,260)
   if nt=='IDEF0':
    for j,t in enumerate(I):d.boundary('p',t,True,j,3)
    for j,t in enumerate([F[5],'Диагностика исходных данных','Статус обработки запроса']):d.boundary('p',t,False,j,3)
    d.bus(['p'])
   else:
    d.node('e1','E1\nИС больницы / врач',30,260,320,100,'external');d.node('e2','E2\nПодсистема Коренца',30,790,320,100,'external');d.node('e3','E3\nLLM-модуль Ризоева',1500,450,330,120,'external')
    d.arrow([(350,310),(500,310),(500,470),(660,470)],I[0],(370,240,270,60),'e1','p')
    d.arrow([(350,840),(520,840),(520,610),(660,610)],'Назначения, ограничения и справочные записи',(370,855,290,80),'e2','p')
    d.arrow([(1200,520),(1500,520)],F[5],(1215,435,275,75),'p','e3')
    d.arrow([(800,410),(800,190),(180,190),(180,260)],'Статус обработки',(380,125,340,60),'p','e1')
    d.arrow([(800,670),(800,980),(180,980),(180,890)],'Диагностика данных',(385,990,340,60),'p','e2')
   continue
  n=len(N[key]);xs=[260+280*i for i in range(n)];ys=[245+130*i for i in range(n)]
  if n<5:xs=[300+330*i for i in range(n)];ys=[300+160*i for i in range(n)]
  for j,t in enumerate(N[key]):
   code=str(j+1) if key=='0' else key+str(j+1);d.node('p'+str(j+1),('A'+code if nt=='IDEF0' else code)+'\n'+t,xs[j],ys[j])
  for j in range(n-1):d.chain('p'+str(j+1),'p'+str(j+2),F[j+1] if key=='0' else inner[key][j])
  inp=I if key in ['0','1'] else [F[int(key)-1]];out=[F[5],'Диагностика данных','Статус запроса'] if key=='0' else [F[int(key)]]
  if nt=='IDEF0':
   for j,t in enumerate(inp):d.boundary('p1',t,True,j,len(inp))
   for j,t in enumerate(out):d.boundary('p'+str(n),t,False,j,len(out))
   d.bus(['p'+str(j+1) for j in range(n)])
  else:
   # Off-sheet references on child pages denote processes from the parent, not new systems.
   d.node('e_in','E1 / E2\nИС и подсистема Коренца' if key in ['0','1'] else 'С родительского листа\n'+inp[0],20,920,330,105,'external')
   s=d.point('e_in','T');e=d.point('p1','L');d.arrow([s,(175,s[1]),(175,e[1]),e],'; '.join(inp),(20,565,230,135),'e_in','p1')
   d.node('e_out','E3  Модуль Ризоева' if key=='0' else 'На родительский лист\n'+out[0],1520,930,350,110,'external')
   s=d.point('p'+str(n));e=d.point('e_out','T');d.arrow([s,(e[0],s[1]),e],out[0],(s[0]+12,s[1]-85,max(180,1880-s[0]-20),80),'p'+str(n),'e_out')
   if key=='0':
    d.nodes['e_in']['t']='E1 / E2  ИС больницы и подсистема Коренца'
    d.arrow([d.point('p5','B',.8),(1580,1120),(120,1120),(120,1025)],'Статус запроса и диагностика данных',(590,1120,620,32),'p5','e_in')
   d.support('d3','D3  Правила и параметры','p'+str(n),1250,100)
   if key in ['0','1']:d.support('d1','D1  Подготовленные справочники','p1',250,100)
   if key=='0':d.support('d2','D2  Версии графа','p4',850,100);d.support('d4','D4  Журнал результатов','p5',1130,1030,False)
   elif key=='1':d.support('d2','D2  Версии графа','p2',720,100)
   elif key=='2':d.support('d1','D1  Справочник препаратов','p2',600,100)
   elif key=='4':d.support('d2','D2  Зафиксированный граф','p1',270,100)
  if nt=='DFD' and key in ['0','1']:
   writer='p1' if key=='0' else 'p2'
   a=d.point(writer,'R',.2);b=d.point('d2','T',.8)
   d.arrow([a,(a[0]+12,a[1]),(a[0]+12,215),(b[0]+55,215),(b[0]+55,75),(b[0],75),b],'Новая версия графа',(770,195,260,28),writer,'d2')
  if nt=='DFD' and key=='0':
   for j in range(1,5):
    a=d.point('d3','B',.05);b=d.point('p'+str(j),'T',.9)
    d.arrow([a,(a[0],205),(b[0],205),b],src='d3',dst='p'+str(j))
  d.text('Потоки обозначают данные, а не порядок исполнения. Диагностика сохраняется в контексте анализа.',25,1155,1800,30,17)
# Emit deterministic geometry: no automatic arrow routing or invisible text vertices as endpoints.
for d in diagrams:
 de=E.SubElement(mx,'diagram',id=d.id,name=d.notation+' '+d.label); mo=E.SubElement(de,'mxGraphModel',page='1',pageWidth=str(W),pageHeight=str(H),grid='1',gridSize='10');r=E.SubElement(mo,'root');E.SubElement(r,'mxCell',id='0');E.SubElement(r,'mxCell',id='1',parent='0')
 d.text(d.notation+' | '+d.label+' | '+d.title,25,15,1840,65,26)
 for z,item in enumerate(d.items):
  typ=item['kind'];id=item.get('id','v'+str(z));style='fontFamily=Arial;html=0;whiteSpace=wrap;strokeColor=#000000;fillColor=#ffffff;'
  if typ in ['arrow','line']:
   pts=item['pts'];style+='endArrow='+('block' if typ=='arrow' else 'none')+';endFill=1;rounded=0;edgeStyle=none;strokeWidth=1.5;'
   
   attrs={}
   for fld,pt,pre in [('src',pts[0],'exit'),('dst',pts[-1],'entry')]:
    nid=item.get(fld)
    if nid in d.nodes:
     nd=d.nodes[nid];attrs['source' if fld=='src' else 'target']=nid;style+=f'{pre}X={(pt[0]-nd["x"])/nd["w"]};{pre}Y={(pt[1]-nd["y"])/nd["h"]};{pre}Perimeter=0;'
   c=E.SubElement(r,'mxCell',id=id,style=style,edge='1',parent='1',**attrs);g=E.SubElement(c,'mxGeometry',relative='1',attrib={'as':'geometry'})
   for p,as_ in [(pts[0],'sourcePoint'),(pts[-1],'targetPoint')]:E.SubElement(g,'mxPoint',x=str(p[0]),y=str(p[1]),attrib={'as':as_})
   if len(pts)>2:
    a=E.SubElement(g,'Array',attrib={'as':'points'})
    for x,y in pts[1:-1]:E.SubElement(a,'mxPoint',x=str(x),y=str(y))
  else:
   if typ=='dot':style+='ellipse;fillColor=#000000;';item={**item,'x':item['x']-3,'y':item['y']-3,'w':6,'h':6}
   elif typ=='text':style+='text;strokeColor=none;align='+item.get('align','left')+';fontSize='+str(item['size'])+';'
   else:style+='fontSize=22;'+('rounded=1;arcSize=12;' if typ=='process' and d.notation=='DFD' else '')+('shape=partialRectangle;right=0;' if typ=='store' else '')
   c=E.SubElement(r,'mxCell',id=id,value=item.get('t',''),style=style,vertex='1',parent='1');E.SubElement(c,'mxGeometry',x=str(item['x']),y=str(item['y']),width=str(item['w']),height=str(item['h']),attrib={'as':'geometry'})
E.indent(mx);E.ElementTree(mx).write(O/'Matrosov_IDEF0_DFD_v2.drawio',encoding='utf-8',xml_declaration=True)
# PDF uses the same coordinates as the editable source.
pw,ph=landscape(A3);pdf=canvas.Canvas(str(O/'Matrosov_Diagrams_v2.pdf'),pagesize=(pw,ph));scale=min((pw-30)/W,(ph-30)/H)
for d in diagrams:
 pdf.saveState();pdf.translate(15,ph-15);pdf.scale(scale,-scale)
 for it in d.items:
  typ=it['kind']
  if typ in ['arrow','line']:
   pts=it['pts'];p=pdf.beginPath();p.moveTo(*pts[0]);[p.lineTo(*v) for v in pts[1:]];pdf.setLineWidth(1.5);pdf.drawPath(p)
   if typ=='arrow':
    x,y=pts[-1];a,b=pts[-2];ang=math.atan2(y-b,x-a);p=pdf.beginPath();p.moveTo(x,y);p.lineTo(x-10*math.cos(ang)+4*math.sin(ang),y-10*math.sin(ang)-4*math.cos(ang));p.lineTo(x-10*math.cos(ang)-4*math.sin(ang),y-10*math.sin(ang)+4*math.cos(ang));p.close();pdf.drawPath(p,fill=1)
  elif typ=='dot':pdf.circle(it['x'],it['y'],3,fill=1)
  else:
   x,y,w,h=it['x'],it['y'],it['w'],it['h'];fs=it['size'];pdf.setFillColorRGB(1,1,1)
   if typ!='text':pdf.rect(x,y,w,h,fill=1)
   lines=[]
   for par in it['t'].split('\n'):
    line=''
    for word in par.split():
     if pdfmetrics.stringWidth((line+' '+word).strip(),'Arial',fs)>w-14:lines.append(line);line=word
     else:line=(line+' '+word).strip()
    lines.append(line)
   yy=y+(h-len(lines)*fs*1.17)/2+fs
   for line in lines:
    xx=x+7 if typ=='text' and it.get('align')!='center' else x+(w-pdfmetrics.stringWidth(line,'Arial',fs))/2
    pdf.saveState();pdf.translate(xx,yy);pdf.scale(1,-1);pdf.setFillColorRGB(0,0,0);pdf.setFont('Arial',fs);pdf.drawString(0,0,line);pdf.restoreState();yy+=fs*1.17
 pdf.restoreState();pdf.showPage()
pdf.save()
with (O/'Flows_v2.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f,delimiter=';');w.writerow(['Нотация','Лист','Код','Источник','Получатель','Тип','Название','Координаты']);w.writerows(records)
print('12 diagrams, root 5 functions, child counts 4/4/3/5;',len(records),'flows')
