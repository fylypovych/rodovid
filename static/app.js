'use strict';
const $=s=>document.querySelector(s), el=(tag,cls,txt)=>{const a=document.createElement(tag);if(cls)a.className=cls;if(txt!==undefined)a.textContent=String(txt);return a;};
const labels={persons:'Особи',families:'Родини та шлюби',sources:'Книги та джерела',reviews:'Журнал кадрів',evidence:'Знахідки й докази',tasks:'Завдання',tree:'Родинне дерево',history:'Історія змін',transfer:'Імпорт / експорт'};
const statusNames={confirmed:'Підтверджено',hypothesis:'Гіпотеза',uncertain:'Потребує перевірки',rejected:'Відхилено',unreviewed:'Не переглянуто',reviewed:'Переглянуто',negative:'Немає цільового запису',finding:'Є знахідка',recheck:'Перевірити вручну',unavailable:'Недоступно',todo:'Заплановано',in_progress:'У роботі',blocked:'Заблоковано',completed:'Виконано',cancelled:'Скасовано'};
const evOpts=['confirmed','hypothesis','uncertain','rejected'].map(x=>[x,statusNames[x]]);
const rvOpts=['reviewed','negative','finding','recheck','unavailable','unreviewed'].map(x=>[x,statusNames[x]]);
const taskOpts=['todo','in_progress','blocked','completed','cancelled'].map(x=>[x,statusNames[x]]);
const priorities=[['high','Високий'],['normal','Звичайний'],['low','Низький']];
const schema={
 persons:[['name','Ім’я й прізвище в оригіналі','text',true],['raw_name','Ім’я для GEDCOM (ім’я /прізвище/)'],['aliases','Варіанти імені (по одному на рядок)','lines'],['sex','Стать',[['','Не зазначено'],['M','Чоловіча'],['F','Жіноча'],['U','Невідомо']]],['birth','Народження — дата'],['birth_place','Місце народження'],['death','Смерть — дата'],['death_place','Місце смерті'],['house','Будинок / адреса'],['occupation','Фах'],['status','Достовірність',evOpts],['notes','Примітки','textarea']],
 families:[['partner1','Партнер 1','person'],['partner2','Партнер 2','person'],['children','Діти','persons'],['marriage','Шлюб — дата'],['marriage_place','Місце шлюбу'],['house','Будинок / адреса'],['status','Достовірність',evOpts],['notes','Примітки','textarea']],
 sources:[['title','Назва книги / справи','text',true],['repository','Архів'],['reference','Фонд / опис / справа'],['dgs','DGS'],['item','Item / том'],['url','Оригінальне посилання FamilySearch / архів','url'],['place','Населений пункт'],['rite','Конфесія'],['record_type','Тип записів'],['years','Роки'],['total_frames','Кількість кадрів','number'],['notes','Примітки','textarea']],
 reviews:[['source_id','Книга / справа','source',true],['start','Перший кадр','number',true],['end','Останній кадр','number',true],['target','Ціль пошуку (особа, дім, прізвище)'],['status','Стан',rvOpts],['url','Посилання на кадр','url'],['notes','Примітка / причини сумніву','textarea']],
 evidence:[['title','Назва знахідки','text',true],['source_id','Джерело','source',true],['person_id','Особа','person'],['family_id','Родина','family'],['frame','Кадр','number'],['locator','Сторінка / запис / рядок'],['url','Пряме посилання на оригінал','url'],['field','Який факт підтверджує'],['status','Достовірність',evOpts],['transcription','Транскрипція оригіналу','textarea'],['translation','Переклад','textarea'],['notes','Коментар / гіпотеза','textarea'],['attachments','Скріншоти / файл','attachments']],
 tasks:[['title','Що перевірити','text',true],['target','Ціль пошуку (імена, роки, будинок)'],['status','Стан завдання',taskOpts],['priority','Пріоритет',priorities],['person_id','Особа','person'],['family_id','Родина','family'],['source_id','Книга / справа','source'],['review_id','Ділянка журналу','review'],['evidence_id','Знахідка / доказ','evidence'],['start','Перший кадр','number'],['end','Останній кадр','number'],['url','Посилання на джерело','url'],['notes','Що і де перевірити / кроки','textarea'],['result','Результат / причини блокування','textarea']]
};
let data={persons:[],families:[],sources:[],reviews:[],evidence:[],tasks:[]}, tab='tree', focus=null, editing=null, attachments=[], pendingImport=null, query='', reviewPending=false, sourceFilter=null, treeDetail=null, taskContext=null, taskFilter='active';
const person=id=>data.persons.find(x=>x.id===id), source=id=>data.sources.find(x=>x.id===id), family=id=>data.families.find(x=>x.id===id);
const pn=id=>person(id)?.name||'—', fn=f=>[pn(f.partner1),pn(f.partner2)].filter(x=>x!=='—').join(' + ')||'Родина';
const norm=v=>String(v??'').toLocaleLowerCase().normalize('NFD').replace(/\p{Diacritic}/gu,'').replace(/ł/g,'l');
const match=o=>(!sourceFilter||o.source_id===sourceFilter)&&(!query||norm(JSON.stringify(o)).includes(norm(query))||norm(pn(o.person_id)).includes(norm(query))||norm(source(o.source_id)?.title).includes(norm(query))||norm(family(o.family_id)?fn(family(o.family_id)):'').includes(norm(query))||norm(data.evidence.find(e=>e.id===o.evidence_id)?.title).includes(norm(query)));
function button(txt,action,cls='secondary'){const b=el('button',cls,txt);b.type='button';b.addEventListener('click',action);return b}
const treePath=location.pathname.match(/^\/tree\/([a-z0-9][a-z0-9_-]{0,63})(?:\/|$)/);
const treePrefix=treePath?'/tree/'+treePath[1]:'';
const scoped=url=>/^\/(?:api|attachments)\//.test(url)?treePrefix+url:url;
async function setupTreeSelector(){
 const selector=$('#tree-selector');
 try{
  const response=await fetch('/api/trees');
  if(!response.ok)throw Error('Tree registry unavailable');
  const registry=await response.json();
  const active=treePath?treePath[1]:registry.default;
  for(const tree of registry.trees){ const option=el('option','',tree.title);option.value=tree.id;selector.append(option); }
  selector.value=active;selector.disabled=registry.trees.length<2;
  selector.addEventListener('change',()=>{
   if(pendingImport&&!window.confirm('Перейти до іншого родоводу без імпорту?')){selector.value=active;return}
   location.assign(selector.value===registry.default?'/':'/tree/'+encodeURIComponent(selector.value)+'/');
  });
 }catch(e){selector.disabled=true;selector.append(el('option','','Родовід'))}
}
function link(txt,url,cls=''){let a=el('a',cls,txt);if(/^https?:\/\//i.test(url)||url.startsWith('/')){a.href=scoped(url);a.target='_blank';a.rel='noopener noreferrer'}return a;}
function tag(s){return el('span','tag '+(s||''),statusNames[s]||s||'Невідомо')}
async function api(url,method='GET',body){let r=await fetch(scoped(url),{method,headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined});let res=await r.json();if(!r.ok)throw Error(res.error||'Запит не виконано');return res}
function notify(msg=''){ $('#status').textContent=msg; }
async function refresh(){try{data=await api('/api/all');if(!person(focus))focus=data.persons[0]?.id||null;render()}catch(e){notify(e.message)}}
function navigate(t,pending=false,sid=null){taskContext=null;taskFilter='active';pedigreeRoot=null;pedigreeReturn=null;treeDetail=null;tab=t;reviewPending=t==='reviews'&&pending;sourceFilter=sid;query='';$('#query').value='';document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('selected',b.dataset.tab===t));render()}
document.querySelectorAll('nav button').forEach(b=>b.addEventListener('click',()=>navigate(b.dataset.tab)));
$('#query').addEventListener('input',e=>{query=e.target.value.trim();pedigreeRoot=null;pedigreeReturn=null;treeDetail=null;render()});
function needsReview(r){return ['recheck','unavailable'].includes(r.status)}
function metrics(){const root=$('#metrics');root.replaceChildren();let counts=[['Осіб',data.persons.length,'persons'],['Джерел',data.sources.length,'sources'],['Знахідок',data.evidence.length,'evidence'],['На перевірку',data.reviews.filter(needsReview).length,'reviews'],['Завдання',data.tasks.filter(taskActive).length,'tasks']];counts.forEach(([n,c,t])=>{let b=button('',()=>navigate(t,t==='reviews'),'metric');b.setAttribute('aria-label',n+': '+c);b.setAttribute('aria-pressed',String(tab===t&&(t!=='reviews'||reviewPending)));b.append(el('small','',n),el('strong','',c),el('span','metric-arrow','↗'));root.append(b)})}
function head(title,subtitle,action){let x=el('div','section-head');let tx=el('div');tx.append(el('h2','',title),el('p','',subtitle));x.append(tx);if(action)x.append(action);return x}
function empty(title,body,action){let x=el('div','empty');x.append(el('h3','',title),el('p','',body));if(action)x.append(action);return x}
function card(title,subtitle,edit){let x=el('article','card');x.append(el('h3','',title));if(subtitle)x.append(el('p','',subtitle));if(edit)x.append(button('Відкрити картку',edit));return x}
function coverage(s){const ranges=data.reviews.filter(r=>r.source_id===s.id&&['reviewed','negative','finding'].includes(r.status)).map(r=>[r.start,r.end]).sort((a,b)=>a[0]-b[0]);let count=0,last=0;for(let [a,b] of ranges){let start=Math.max(a,last+1);if(b>=start){count+=b-start+1;last=b}}return count}
const taskRefs={persons:'person_id',families:'family_id',sources:'source_id',reviews:'review_id',evidence:'evidence_id'};
function taskActive(t){return !['completed','cancelled'].includes(t.status)}
function taskSeed(kind,r){
 const v={[taskRefs[kind]]:r.id};
 if(kind==='reviews')Object.assign(v,{source_id:r.source_id,start:r.start,end:r.end,target:r.target,url:r.url});
 if(kind==='evidence')Object.assign(v,{source_id:r.source_id,person_id:r.person_id,family_id:r.family_id,start:r.frame,end:r.frame,url:r.url,target:r.field});
 return v;
}
function taskLinked(t,kind,r){return t[taskRefs[kind]]===r.id}
function taskRecordLabel(kind,r){return kind==='persons'?r.name:kind==='families'?fn(r):kind==='reviews'?(source(r.source_id)?.title||'Книга')+' · '+r.start+'–'+r.end:r.title}
function showTasks(kind,r){
 navigate('tasks');taskContext={kind,record:r};taskFilter='all';render();
}
function taskActions(kind,r){
 const a=el('div','links task-links');
 const count=data.tasks.filter(t=>taskLinked(t,kind,r)&&taskActive(t)).length;
 a.append(button('Завдання ('+count+')',()=>showTasks(kind,r)),button('+ Завдання',()=>edit('tasks',taskSeed(kind,r))));
 return a;
}
function taskCard(t){
 const c=card(t.title,t.target);
 c.prepend(tag(t.status),el('span','tag priority-'+t.priority,'Пріоритет: '+(priorities.find(p=>p[0]===t.priority)?.[1]||t.priority)));
 if(t.notes)c.append(el('p','verification-notes',t.notes));
 if(t.start)c.append(el('p','subtle','Кадри: '+t.start+'–'+t.end));
 if(t.result)c.append(el('p','','Результат: '+t.result));
 const refs=el('div','links task-refs');
 for(const [kind,key] of Object.entries(taskRefs)){
   const r=data[kind].find(x=>x.id===t[key]);if(!r)continue;
   refs.append(button(labels[kind]+': '+taskRecordLabel(kind,r),()=>{if(kind==='persons'){focus=r.id;navigate('tree');openPedigreePerson(r.id)}else edit(kind,r)}));
 }
 if(t.url||source(t.source_id)?.url)refs.append(link('Оригінал ↗',t.url||source(t.source_id).url,'secondary'));
 c.append(refs);
 const actions=el('div','links');actions.append(button('Редагувати завдання',()=>edit('tasks',t)));
 if(taskActive(t))actions.append(button('Позначити виконаним',async()=>{try{await api('/api/tasks/'+t.id,'PUT',{...t,status:'completed'});await refresh()}catch(e){notify(e.message)}}));
 else actions.append(button('Відновити завдання',async()=>{try{await api('/api/tasks/'+t.id,'PUT',{...t,status:'todo'});await refresh()}catch(e){notify(e.message)}}));
 c.append(actions);return c;
}
function tasksView(root){
 root.append(head('Завдання','План досліджень: що, де і за якими кадрами перевірити. Завдання не є родинними доказами.',button('+ Завдання',()=>edit('tasks',taskContext?taskSeed(taskContext.kind,taskContext.record):{}),'primary')));
 const toolbar=el('div','toolbar');
 const filter=selectField([['active','Відкриті'],['all','Усі'],...taskOpts],taskFilter);
 filter.setAttribute('aria-label','Фільтр завдань');filter.addEventListener('change',()=>{taskFilter=filter.value;render()});
 toolbar.append(filter);
 if(taskContext)toolbar.append(el('strong','',taskRecordLabel(taskContext.kind,taskContext.record)),button('Усі завдання',()=>navigate('tasks')));
 root.append(toolbar);
 let rows=data.tasks.filter(t=>match(t)&&(!taskContext||taskLinked(t,taskContext.kind,taskContext.record))&&(taskFilter==='all'||(taskFilter==='active'?taskActive(t):t.status===taskFilter)));
 const order={high:0,normal:1,low:2};rows.sort((a,b)=>order[a.priority]-order[b.priority]||a.id-b.id);
 if(!rows.length){root.append(empty('Немає завдань','Додайте завдання або змініть фільтр.'));return}
 const cards=el('div','cards');rows.forEach(t=>cards.append(taskCard(t)));root.append(cards);
}
function sourceCard(s){let c=card(s.title,[s.place,s.rite,s.record_type,s.years].filter(Boolean).join(' · '));c.append(el('p','', [s.repository,s.reference,s.dgs?'DGS '+s.dgs:'',s.item?'Item '+s.item:''].filter(Boolean).join(' · ')));let n=coverage(s);let bar=el('div','progress'),fill=el('span');fill.style.width=s.total_frames?Math.min(100,100*n/s.total_frames)+'%':'0%';bar.append(fill);c.append(bar,el('small','subtle',s.total_frames?`${n} / ${s.total_frames} кадрів мають позначку перегляду`:`${n} кадрів позначено, загалом невідомо`));let actions=el('div','links');actions.append(button('Редагувати',()=>edit('sources',s)),button('Журнал ('+data.reviews.filter(r=>r.source_id===s.id).length+')',()=>navigate('reviews',false,s.id)),button('Знахідки ('+data.evidence.filter(e=>e.source_id===s.id).length+')',()=>navigate('evidence',false,s.id)),button('+ Кадри',()=>edit('reviews',{source_id:s.id})),button('+ Знахідка',()=>edit('evidence',{source_id:s.id})));if(s.url)actions.append(link('Оригінал ↗',s.url,'secondary'));c.append(actions,taskActions('sources',s));return c}
function pedigreeIcon(id){
 const b=button('',e=>{e.stopPropagation();openPedigree(id)},'pedigree-button pedigree-icon');
 b.setAttribute('aria-label','Стилізований родовід');b.title='Стилізований родовід';
 b.dataset.pedigreeFor=id;
 const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
 svg.setAttribute('viewBox','0 0 32 32');svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');
 const paths=document.createElementNS(ns,'path');paths.setAttribute('d','M4 8v3h8V8 M8 11v4 M20 8v3h8V8 M24 11v4 M8 19v4h16v-4 M16 23v4');paths.setAttribute('stroke','currentColor');paths.setAttribute('stroke-width','1.65');paths.setAttribute('stroke-linecap','round');paths.setAttribute('stroke-linejoin','round');paths.setAttribute('fill','none');svg.append(paths);
 for(const [x,y,r] of [[4,5,3],[12,5,3],[20,5,3],[28,5,3],[8,17,3.3],[24,17,3.3],[16,29,2.6]]){
   const dot=document.createElementNS(ns,'circle');dot.setAttribute('cx',x);dot.setAttribute('cy',y);dot.setAttribute('r',r);dot.setAttribute('fill','currentColor');svg.append(dot);
 }
 b.append(svg);return b;
}
function iconCard(node,id,kind=''){
 const wrap=el('div','genealogy-card-wrap '+kind);wrap.append(node,pedigreeIcon(id));return wrap;
}function needsVerification(status){return ['uncertain','hypothesis','recheck','unavailable','unreviewed'].includes(status)}
function verificationTag(kind,record){
 if(!needsVerification(record.status))return tag(record.status);
 const b=button(statusNames[record.status]||record.status,e=>{e.stopPropagation();openVerification(kind,record.id)},'tag verification-badge '+record.status);
 b.title='Перелік відомостей, які потребують перевірки';b.setAttribute('aria-haspopup','dialog');return b;
}
function openVerification(kind,id){
 const record=data[kind]?.find(x=>x.id===id);if(!record)return;
 const title=kind==='persons'?record.name:kind==='families'?fn(record):kind==='reviews'?(source(record.source_id)?.title||'Кадри'):(record.title||'Запис');
 $('#verification-title').textContent='Потребує перевірки — '+title;
 const body=$('#verification-body');body.replaceChildren();
 body.append(el('p','subtle','Показано лише наявні позначки та записи, без автоматичних припущень.'));
 const items=[];
 function item(k,r){
   const entry=el('article','verification-item'),heading=k==='evidence'?(r.field||r.title||'Знахідка'):k==='families'?fn(r):k==='reviews'?'Кадри '+r.start+'–'+r.end:'Картка особи';
   entry.append(el('h3','',heading),tag(r.status));
   if(k==='evidence'){
     if(r.field&&r.title)entry.append(el('p','',r.title));
     const s=source(r.source_id),locator=[s?.title,r.frame?'кадр '+r.frame:'',r.locator].filter(Boolean).join(' · ');
     if(locator)entry.append(el('p','subtle',locator));
     const excerpt=r.notes||r.transcription||r.translation;if(excerpt)entry.append(el('p','verification-notes',excerpt));
     if(r.url||s?.url)entry.append(link('Джерело ↗',r.url||s.url,'secondary'));
     if(!r.field&&!r.notes&&!r.transcription&&!r.translation)entry.append(el('p','subtle','Конкретне поле або причина сумніву не зазначені.'));
   }else if(k==='families'){
     const details=[r.marriage,r.marriage_place,r.children?.length?'Діти: '+r.children.map(pn).join(', '):''].filter(Boolean).join(' · ');if(details)entry.append(el('p','subtle',details));
     if(r.notes)entry.append(el('p','verification-notes',r.notes));else entry.append(el('p','subtle','Причина сумніву щодо родинного зв’язку не зазначена.'));
   }else if(k==='reviews'){
     if(r.target)entry.append(el('p','','Ціль: '+r.target));
     if(r.notes)entry.append(el('p','verification-notes',r.notes));
     if(r.url||source(r.source_id)?.url)entry.append(link('Джерело ↗',r.url||source(r.source_id).url,'secondary'));
     if(!r.target&&!r.notes)entry.append(el('p','subtle','Конкретна причина не зазначена.'));
   }else if(r.notes){entry.append(el('p','subtle','Примітки картки (не означає, що кожне поле непідтверджене):'),el('p','verification-notes',r.notes))}
   entry.append(button('Редагувати запис',()=>{$('#verification').close();edit(k,r)}));
   entry.append(button('+ Завдання',()=>{$('#verification').close();edit('tasks',taskSeed(k,r))}));
   items.push(entry);
 }
 if(kind==='persons'){
   const families=data.families.filter(f=>f.partner1===id||f.partner2===id||(f.children||[]).includes(id));
   const familyIds=new Set(families.map(f=>f.id));
   if(record.notes)item(kind,record);
   for(const f of families)if(needsVerification(f.status))item('families',f);
   for(const e of data.evidence)if(needsVerification(e.status)&&(e.person_id===id||familyIds.has(e.family_id)))item('evidence',e);
 }else{
   item(kind,record);
   if(kind==='families')for(const e of data.evidence)if(e.family_id===id&&needsVerification(e.status))item('evidence',e);
 }
 if(!items.length)body.append(empty('Конкретні причини не зафіксовано','Є статус «'+(statusNames[record.status]||record.status)+'», але немає приміток, гіпотез або непідтверджених прив’язаних доказів, які пояснюють, що саме треба перевірити.',button('Редагувати картку',()=>{$('#verification').close();edit(kind,record)})));
 else body.append(...items);
 body.append(button('Завдання цієї картки',()=>{$('#verification').close();showTasks(kind,record)}),button('+ Завдання для перевірки',()=>{$('#verification').close();edit('tasks',taskSeed(kind,record))}));
 $('#verification').showModal();
}
$('#verification-close').addEventListener('click',()=>$('#verification').close());
$('#verification-back').addEventListener('click',()=>$('#verification').close());
function personCard(p){let c=card(p.name,[p.birth,p.death].filter(Boolean).join(' — '));c.classList.add('person-card');c.prepend(verificationTag('persons',p));c.append(pedigreeIcon(p.id));if(p.aliases.length)c.append(el('p','',p.aliases.join(' · ')));if(p.birth_place||p.house)c.append(el('p','', [p.birth_place,p.house].filter(Boolean).join(' · ')));let a=el('div','links');a.append(button('Редагувати',()=>edit('persons',p)),button('У дереві',()=>{focus=p.id;navigate('tree')}),button('+ Доказ',()=>edit('evidence',{person_id:p.id})));c.append(a,taskActions('persons',p));return c}
function evidenceCard(e){let c=card(e.title,[source(e.source_id)?.title,e.frame?'кадр '+e.frame:'',e.locator,e.person_id?pn(e.person_id):'',e.family_id&&family(e.family_id)?fn(family(e.family_id)):''].filter(Boolean).join(' · '));c.prepend(verificationTag('evidence',e));if(e.transcription)c.append(el('p','',e.transcription));if(e.translation)c.append(el('p','',e.translation));let thumbs=el('div','thumbs');for(let f of e.attachments||[]){let a=link(f.endsWith('.pdf')?'PDF':'','/attachments/'+f);if(!f.endsWith('.pdf')){let img=el('img');img.src=scoped('/attachments/'+f);img.alt='Скріншот джерела';a.append(img)}thumbs.append(a)}c.append(thumbs);let a=el('div','links');a.append(button('Редагувати',()=>edit('evidence',e)));if(e.url)a.append(link('Запис ↗',e.url,'secondary'));c.append(a,taskActions('evidence',e));return c}
function listCards(kind,make){let root=el('div','cards');let items=data[kind].filter(match);if(!items.length)return empty('Немає записів',query?'Змініть запит або додайте запис.':'Додайте перший запис у цьому розділі.',button('+ Додати',()=>edit(kind),'primary'));items.forEach(p=>root.append(make(p)));return root}
function table(headers,rows){let wrap=el('div','tablewrap'),t=el('table'),h=el('thead'),r=el('tr');headers.forEach(x=>r.append(el('th','',x)));h.append(r);t.append(h);let b=el('tbody');rows.forEach(row=>{let tr=el('tr');row.forEach(x=>{let td=el('td');td.append(x instanceof Node?x:document.createTextNode(String(x??'')));tr.append(td)});b.append(tr)});t.append(b);wrap.append(t);return wrap}
function treeNode(p,selected=false){const n=el('button','tree-node'+(selected?' focus':''));n.type='button';n.append(tag(p.status),el('strong','',p.name),el('small','',[p.birth,p.death].filter(Boolean).join(' — ')||'Дати не встановлені'));n.dataset.personId=p.id;n.setAttribute('aria-controls','tree-person-panel');n.setAttribute('aria-expanded',String(treeDetail===p.id));n.addEventListener('click',()=>{treeDetail=p.id;drawTreePanel();if(matchMedia('(max-width:1050px)').matches)document.getElementById("tree-person-panel")?.scrollIntoView({block:'start'})});return iconCard(n,p.id,'regular-tree-card')}
function closeTreePanel(){
 const selected=treeDetail;
 treeDetail=null;drawTreePanel();
 document.querySelector('.tree-node[data-person-id="'+selected+'"],.pedigree-tile[data-person-id="'+selected+'"]')?.focus({preventScroll:true});
}
function drawTreePanel(){
 const panel=$('#tree-person-panel');if(!panel)return;
 const p=person(treeDetail);
 panel.hidden=!p;
 panel.parentElement.classList.toggle('has-panel',!!p);
 document.querySelectorAll('.tree-node[data-person-id],.pedigree-tile[data-person-id]').forEach(n=>{
   const selected=!!p&&Number(n.dataset.personId)===p.id;
   n.classList.toggle('inspected',selected);n.setAttribute('aria-expanded',String(selected));
 });
 panel.replaceChildren();if(!p)return;
 const top=el('div','tree-panel-top'),title=el('h3','',p.name),dismiss=button('×',closeTreePanel,'quiet');
 dismiss.setAttribute('aria-label','Закрити картку особи');top.append(title,pedigreeIcon(p.id),dismiss);panel.append(top,verificationTag('persons',p));
 const facts=el('dl','tree-facts');
 const fields=[['raw_name','Ім’я GEDCOM'],['aliases','Варіанти імені'],['birth','Народження'],['birth_place','Місце народження'],['death','Смерть'],['death_place','Місце смерті'],['house','Будинок / адреса'],['occupation','Фах'],['notes','Примітки']];
 for(const [key,label] of fields){const value=Array.isArray(p[key])?p[key].join(' · '):p[key];if(value)facts.append(el('dt','',label),el('dd','',value))}
 if(!facts.children.length)facts.append(el('dd','subtle','Додаткових відомостей ще немає.'));
 panel.append(facts);
 const actions=el('div','tree-panel-actions');actions.append(button('Редагувати',()=>edit('persons',p),'primary'),button('+ Доказ',()=>edit('evidence',{person_id:p.id})));
 if(pedigreeRoot!==null){if(p.id!==pedigreeRoot)actions.append(button('У центр дерева',()=>openPedigree(p.id)))}else if(p.id!==focus)actions.append(button('У центр дерева',()=>{focus=p.id;render()}));
 panel.append(actions,taskActions('persons',p));
 const proofs=data.evidence.filter(e=>e.person_id===p.id);panel.append(el('h3','','Докази ('+proofs.length+')'));
 if(proofs.length)proofs.forEach(e=>panel.append(evidenceCard(e)));else panel.append(el('p','subtle','Докази ще не додано.'));
}
document.addEventListener('keydown',e=>{
 if(e.key!=='Escape'||$('#editor').open||$('#verification').open)return;
 if(tab==='tree'&&treeDetail!==null){e.preventDefault();closeTreePanel()}
 else if(pedigreeRoot!==null&&pedigreeReturn){e.preventDefault();closePedigree()}
});
let pedigreeRoot=null,pedigreeReturn=null,pedigreeDepth=3;
function openPedigree(id){
 if(!person(id))return;
 if(pedigreeRoot===null){
   pedigreeReturn={tab,focus,treeDetail,query,reviewPending,sourceFilter,scroll:window.scrollY,iconId:id};
   tab='tree';query='';$('#query').value='';sourceFilter=null;reviewPending=false;
   document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('selected',b.dataset.tab==='tree'));
 }
 pedigreeRoot=id;focus=id;treeDetail=null;render();
 $('#pedigree-title')?.focus({preventScroll:true});
 $('#pedigree')?.scrollIntoView({block:'start'});
}
function closePedigree(){
 const previous=pedigreeReturn;
 pedigreeRoot=null;pedigreeReturn=null;
 if(!previous){render();return}
 ({tab,focus,treeDetail,query,reviewPending,sourceFilter}=previous);
 $('#query').value=query;
 document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('selected',b.dataset.tab===tab));
 render();
 requestAnimationFrame(()=>{
   window.scrollTo(0,previous.scroll);
   document.querySelector('.pedigree-icon[data-pedigree-for="'+previous.iconId+'"]')?.focus({preventScroll:true});
 });
}
function pedigreeView(root){
 if(!person(pedigreeRoot)){treeView(root);return}
 const workspace=el('div','tree-workspace pedigree-workspace'),panel=el('section','tree-person-panel');
 panel.id='tree-person-panel';panel.setAttribute('aria-label','Картка особи');panel.hidden=true;
 workspace.append($('#pedigree-template').content.cloneNode(true),panel);root.append(workspace);
 $('#pedigree-title').tabIndex=-1;
 const back=$('#pedigree-close'),footer=$('#pedigree-back').parentElement;back.hidden=!pedigreeReturn;footer.hidden=!pedigreeReturn;
 const pick=$('#pedigree-person');for(const p of data.persons){const o=el('option','',p.name+(p.birth?' · '+p.birth:''));o.value=p.id;o.selected=p.id===pedigreeRoot;pick.append(o)}
 pick.addEventListener('change',()=>openPedigree(Number(pick.value)));
 $('#pedigree-actions').append(button('+ Особа',()=>edit('persons'),'primary'),button('+ Родина',()=>edit('families',{partner1:pedigreeRoot})),button('+ Доказ',()=>edit('evidence',{person_id:pedigreeRoot})));
 $('#pedigree-depth').value=String(pedigreeDepth);
 $('#pedigree-close').addEventListener('click',closePedigree);
 $('#pedigree-back').addEventListener('click',closePedigree);
 $('#pedigree-depth').addEventListener('change',()=>{pedigreeDepth=Number($('#pedigree-depth').value)||3;drawPedigree();drawTreePanel();positionPedigree()});
 drawPedigree();drawTreePanel();positionPedigree();
}
function positionPedigree(){
 requestAnimationFrame(()=>{
   const scroll=$('#pedigree-scroll'),center=$('#pedigree-root');
   if(!scroll||!center||pedigreeRoot===null)return;
   scroll.scrollLeft+=center.getBoundingClientRect().left+center.offsetWidth/2-scroll.getBoundingClientRect().left-scroll.clientWidth/2;
   scroll.scrollTop+=center.getBoundingClientRect().top+center.offsetHeight/2-scroll.getBoundingClientRect().top-scroll.clientHeight/2;
 });
}
function openPedigreePerson(id){
 treeDetail=id;drawTreePanel();
 if(matchMedia('(max-width:1050px)').matches)$('#tree-person-panel')?.scrollIntoView({block:'start'});
}function drawPedigree(){
 const p=person(pedigreeRoot),root=$('#pedigree-chart');root.replaceChildren();if(!p)return;
 $('#pedigree-subtitle').textContent=p.name;
 const depth=Number($('#pedigree-depth').value)||3;
 const parentIndex=new Map(),partnerIndex=new Map();
 function add(index,id,f){if(!id)return;if(!index.has(id))index.set(id,[]);index.get(id).push(f)}
 for(const f of data.families){for(const id of f.children||[])add(parentIndex,id,f);for(const id of [f.partner1,f.partner2])add(partnerIndex,id,f)}
 const limit=250;let count=0,truncated=false;
 function tile(id,role,central=false){
   const relative=person(id);if(!relative)return null;
   if(count>=limit){truncated=true;return null}count++;
   const n=el('button','pedigree-tile'+(central?' pedigree-central':''));
   n.type='button';n.dataset.personId=id;n.setAttribute('aria-controls','tree-person-panel');n.setAttribute('aria-expanded',String(treeDetail===id));
   if(central)n.id='pedigree-root';
   n.setAttribute('aria-label',relative.name+' — '+role);
   n.append(el('small','pedigree-role',role),el('strong','',relative.name),el('span','pedigree-dates',[relative.birth,relative.death].filter(Boolean).join(' — ')||'Дати не встановлені'),tag(relative.status));
   n.addEventListener('click',()=>openPedigreePerson(id));const wrap=iconCard(n,id,'stylized-tree-card');if(needsVerification(relative.status)){n.querySelector('.tag')?.remove();wrap.classList.add('has-verification');const badge=verificationTag('persons',relative);badge.classList.add('card-verification');wrap.append(badge)}return wrap;
 }
 function familyCaption(f,type){
   const cap=el('div','pedigree-family-caption');
   cap.append(el('span','',type),verificationTag('families',f));
   if(type==='Родина'&&(f.marriage||f.marriage_place))cap.append(el('span','pedigree-marriage',[f.marriage,f.marriage_place].filter(Boolean).join(' · ')));
   return cap;
 }
 function cycleMarker(){return el('p','pedigree-limit','Повторний зв’язок (далі не розгортається)')}
 function parentsOf(id,remaining,path=new Set()){
   if(!remaining||count>=limit){if(count>=limit)truncated=true;return null}
   const families=parentIndex.get(id)||[];if(!families.length)return null;
   const groups=el('div','pedigree-groups pedigree-parents');
   for(const f of families){
     const members=el('div','pedigree-members');
     for(const pid of [...new Set([f.partner1,f.partner2].filter(Boolean))]){
       const n=tile(pid,'Предок');if(!n)continue;
       const branch=el('div','pedigree-branch pedigree-ancestor');
       if(path.has(pid))branch.append(cycleMarker());else{
         const next=parentsOf(pid,remaining-1,new Set([...path,pid]));if(next)branch.append(next);
       }
       branch.append(n);members.append(branch);
     }
     if(members.children.length){const group=el('div','pedigree-family');group.append(members,familyCaption(f,'Батьки'));groups.append(group)}
   }
   return groups.children.length?groups:null;
 }
 function familiesOf(id,remaining,path=new Set()){
   if(!remaining||count>=limit){if(count>=limit)truncated=true;return null}
   const families=partnerIndex.get(id)||[];if(!families.length)return null;
   const groups=el('div','pedigree-groups pedigree-descendants');
   for(const f of families){
     const group=el('div','pedigree-family');group.append(familyCaption(f,'Родина'));
     const others=[...new Set([f.partner1,f.partner2].filter(v=>v&&v!==id))];
     for(const other of others){const n=tile(other,'Партнер / партнерка');if(n)group.append(n)}
     const kids=el('div','pedigree-members');
     for(const cid of [...new Set(f.children||[])]){
       const n=tile(cid,'Нащадок');if(!n)continue;
       const branch=el('div','pedigree-branch pedigree-descendant');branch.append(n);
       if(path.has(cid))branch.append(cycleMarker());else{
         const next=familiesOf(cid,remaining-1,new Set([...path,cid]));if(next)branch.append(next);
       }
       kids.append(branch);
     }
     if(kids.children.length)group.append(kids);
     groups.append(group);
   }
   return groups;
 }
 const centralTile=tile(p.id,'Вибрана особа',true);const ancestry=parentsOf(p.id,depth,new Set([p.id]));
 root.append(el('h3','pedigree-section-label','Предки'));
 if(ancestry)root.append(ancestry);else root.append(el('p','pedigree-empty','Батьків ще не встановлено'));
 const center=el('div','pedigree-center');center.append(centralTile);root.append(center);
 root.append(el('h3','pedigree-section-label','Родини та нащадки'));
 const descendants=familiesOf(p.id,depth,new Set([p.id]));
 if(descendants)root.append(descendants);else root.append(el('p','pedigree-empty','Партнерів або дітей ще не встановлено'));
 if(truncated)root.append(el('p','pedigree-limit','Дерево обмежено до '+limit+' карток. Оберіть менше поколінь або відкрийте окрему особу.'));
}

function treeView(root){root.append(head('Родинне дерево','Натисніть на людину, щоб переглянути її картку поруч із деревом.',button('+ Особа',()=>edit('persons'),'primary')));
 if(!data.persons.length){root.append(empty('Почніть із першої особи','Додайте людину або імпортуйте GEDCOM / CSV.',button('Імпорт даних',()=>navigate('transfer'),'primary')));return}
 let t=el('div','toolbar'),select=el('select');select.setAttribute('aria-label','Особа в центрі дерева');for(let p of data.persons.filter(match)){let o=el('option','',p.name+' · '+(p.birth||'—'));o.value=p.id;o.selected=p.id===focus;select.append(o)}if(!select.options.length){root.append(empty('Немає збігів','Змініть пошуковий запит.'));return}if(![...select.options].some(o=>Number(o.value)===focus))focus=Number(select.value);select.addEventListener('change',()=>{focus=Number(select.value);treeDetail=null;render()});t.append(select,button('+ Родина',()=>edit('families',{partner1:focus})),button('+ Доказ',()=>edit('evidence',{person_id:focus})));root.append(t);
 let p=person(focus),parents=data.families.filter(f=>f.children.includes(p.id)),families=data.families.filter(f=>[f.partner1,f.partner2].includes(p.id));let ids=(arr)=>[...new Set(arr.filter(Boolean))].map(person).filter(Boolean);
 let par=ids(parents.flatMap(f=>[f.partner1,f.partner2])),partners=ids(families.flatMap(f=>[f.partner1,f.partner2]).filter(x=>x!==p.id)),children=ids(families.flatMap(f=>f.children)),grand=ids(data.families.filter(f=>f.children.some(x=>par.some(a=>a.id===x))).flatMap(f=>[f.partner1,f.partner2]));let graph=el('div','tree-focus');
 function generation(name,list,center=false){graph.append(el('div','generation-label',name));let row=el('div','generation');list.forEach(x=>row.append(treeNode(x,center&&x.id===p.id)));if(!list.length)row.append(el('small','subtle','Не встановлено'));graph.append(row);graph.append(el('div','connector'))}
 generation('Діди та баби',grand);generation('Батьки',par);generation('Особа та партнери',[p,...partners],true);generation('Діти',children);let workspace=el('div','tree-workspace'),panel=el('section','tree-person-panel');panel.id='tree-person-panel';panel.setAttribute('aria-label','Картка особи');panel.hidden=true;workspace.append(graph,panel);root.append(workspace);drawTreePanel();
 let e=data.evidence.filter(x=>x.person_id===p.id);root.append(head('Докази цієї особи','Прив’язані записи та скани.',button('+ Доказ',()=>edit('evidence',{person_id:p.id}))));
 if(e.length){let cards=el('div','cards');e.forEach(x=>cards.append(evidenceCard(x)));root.append(cards)}else root.append(empty('Докази ще не додано','Зв’яжіть метрику з карткою особи.'));
}
function transferView(root){root.append(head('Імпорт / експорт','Порожня база. Файли залишаються на вашому комп’ютері.'));let grid=el('div','transfer'),a=el('div','card'),b=el('div','card');a.append(el('h3','','Імпорт'),el('p','','GEDCOM (.ged) або CSV (.csv, кома, UTF-8). Перед імпортом перегляньте кількість записів і можливі дублікати.'));let input=el('input');input.type='file';input.accept='.ged,.gedcom,.csv';a.append(input);let preview=el('div');a.append(preview);
 input.addEventListener('change',async()=>{try{let f=input.files[0];if(!f)return;let format=f.name.toLowerCase().endsWith('.csv')?'csv':'gedcom';let text=await f.text();let res=await api('/api/import/preview','POST',{data:text,format});pendingImport={data:text,format,digest:res.digest};preview.replaceChildren();preview.append(el('p','',Object.entries(res.counts).map(([k,v])=>(labels[k]||k)+': '+v).join(' · ')));let dup=res.possible_duplicates.length;if(dup)preview.append(el('p','','Можливі дублікати: '+res.possible_duplicates.map(x=>x.name).join(', ')));if(res.warnings.length)preview.append(el('p','',res.warnings.join('; ')));else preview.append(button(dup?'Імпортувати окремими записами':'Підтвердити імпорт',async()=>{try{if(dup&&!window.confirm('Створити окремі картки без автоматичного злиття?'))return;await api('/api/import/apply','POST',{...pendingImport,allow_duplicates:!!dup});pendingImport=null;await refresh();notify('Імпорт збережено.')}catch(e){notify(e.message)}},'primary'))}catch(e){preview.textContent=e.message}});
 b.append(el('h3','','Експорт'),el('p','','GEDCOM — для інших генеалогічних програм. CSV — табличні дані. ZIP — повна резервна копія з журналами й оригінальними файлами.'));let links=el('div','links');for(let [label,path] of [['GEDCOM 5.5.1','/api/export/gedcom'],['CSV UTF-8','/api/export/csv'],['Повна копія ZIP','/api/backup']]){let l=link(label,path,'secondary');l.removeAttribute('target');links.append(l)}b.append(links);grid.append(a,b);root.append(grid)}
function render(){metrics();let root=$('#content');root.replaceChildren();if(tab==='tree'&&query){root.append(head('Результати пошуку','Збіги в усіх колекціях.'));for(let k of Object.keys(data)){let rows=data[k].filter(match);if(!rows.length)continue;root.append(el('h3','',labels[k]));let cards=el('div','cards');rows.slice(0,200).forEach(x=>cards.append(k==='persons'?personCard(x):k==='sources'?sourceCard(x):k==='evidence'?evidenceCard(x):k==='tasks'?taskCard(x):card(k==='families'?fn(x):source(x.source_id)?.title||'Кадри',k==='reviews'?`${x.start}–${x.end} · ${statusNames[x.status]}`:x.marriage,()=>edit(k,x))));root.append(cards)}return}
 if(tab==='tree'){pedigreeRoot=focus;if(!person(focus))return treeView(root);return pedigreeView(root)}
 if(tab==='tasks')return tasksView(root);
 if(tab==='transfer')return transferView(root);
 if(tab==='history'){root.append(head('Історія','Останні 200 змін, зокрема попередній стан.'));api('/api/history').then(h=>{if(tab!=='history')return;root.append(h.length?table(['Час','Колекція','ID','Дія','Запис'],h.map(x=>[x.timestamp,labels[x.kind],x.record_id,x.action,button('Переглянути',()=>{let rec=data[x.kind].find(v=>v.id===x.record_id);if(rec)edit(x.kind,rec)})])):empty('Історія порожня','Зміни з’являться після збереження.'))});return}
 let subtitles={persons:'Оригінальні імена, варіанти, події та документи.',families:'Шлюби й батьківські зв’язки.',sources:'Архівні справи, посилання та покриття перегляду.',reviews:'Кадри, результати та прогалини; негативний пошук лише за заданою ціллю.',evidence:'Скан, транскрипція, переклад та оцінка достовірності.'};
 root.append(head(labels[tab],subtitles[tab],button('+ Додати',()=>edit(tab,sourceFilter?{source_id:sourceFilter}:{}),'primary')));if(sourceFilter){let t=el('div','toolbar');t.append(el('strong','',source(sourceFilter)?.title||'Джерело'),button('Усі джерела',()=>navigate(tab)));root.append(t)}
 if(tab==='persons')root.append(listCards(tab,personCard));
 if(tab==='sources')root.append(listCards(tab,sourceCard));
 if(tab==='evidence')root.append(listCards(tab,evidenceCard));
 if(tab==='families')root.append(listCards(tab,f=>{let c=card(fn(f),[f.marriage,f.marriage_place].filter(Boolean).join(' · '),()=>edit('families',f));c.prepend(verificationTag('families',f));c.append(el('p','','Діти: '+(f.children.map(pn).join(', ')||'—')),taskActions('families',f));return c}));
 if(tab==='reviews'){if(reviewPending){let filter=el('div','toolbar');filter.append(tag('recheck'),el('span','subtle','Лише кадри на ручну перевірку або недоступні'),button('Усі кадри',()=>navigate('reviews')));root.append(filter)}let items=data.reviews.filter(r=>match(r)&&(!reviewPending||needsReview(r)));root.append(items.length?table(['Джерело','Кадри','Стан','Ціль / примітка','Дія'],items.map(r=>[source(r.source_id)?.title||'—',r.start+'–'+r.end,verificationTag('reviews',r),[r.target,r.notes].filter(Boolean).join(' · '),(()=>{let a=el('div','links');a.append(button('Редагувати',()=>edit('reviews',r)),taskActions('reviews',r));if(r.url)a.append(link('Кадр ↗',r.url,'secondary'));return a})()])):empty(reviewPending?'Немає кадрів на перевірку':'Журнал порожній',reviewPending?'Усі поточні діапазони опрацьовано.':'Позначте перший діапазон кадрів.'))}
}
function selectField(opts,value,multiple=false){let s=el('select');s.multiple=multiple;for(let [id,label] of opts){let o=el('option','',label);o.value=id;o.selected=multiple?(value||[]).includes(Number(id)):String(value??'')===String(id);s.append(o)}return s}
function drawAttachments(){let box=$('#attached');if(!box)return;box.replaceChildren();for(let name of attachments){let d=el('div');let a=link(name.endsWith('.pdf')?'PDF':'','/attachments/'+name);if(!name.endsWith('.pdf')){let im=el('img');im.src=scoped('/attachments/'+name);im.alt='Скан';a.append(im)}d.append(a,button('Від’єднати',()=>{attachments=attachments.filter(x=>x!==name);drawAttachments()}));box.append(d)}}
async function addFile(f){if(!f)return;let dataurl=await new Promise((ok,no)=>{let r=new FileReader();r.onload=()=>ok(r.result);r.onerror=no;r.readAsDataURL(f)});let res=await api('/api/attach','POST',{data:dataurl.split(',')[1],mime:f.type});if(!attachments.includes(res.name))attachments.push(res.name);drawAttachments()}
function edit(kind,record={}){editing={kind,record};attachments=[...(record.attachments||[])];$('#editor-title').textContent=(record.id?'Редагування: ':'Додавання: ')+labels[kind];$('#edit-error').textContent='';let form=$('#fields');form.replaceChildren();
 for(let [key,label,type='text',required=false] of schema[kind]){let wrap=el('label','field');wrap.append(el('span','',label));let control;let val=record[key];
 if(type==='attachments'){wrap.classList.add('wide');let drop=el('div','dropper');drop.textContent='Перетягніть файл або вставте скріншот Ctrl+V';let input=el('input');input.type='file';input.multiple=true;input.accept='image/png,image/jpeg,image/webp,image/gif,application/pdf';input.addEventListener('change',async()=>{try{for(let f of input.files)await addFile(f)}catch(e){$('#edit-error').textContent=e.message}});drop.addEventListener('dragover',e=>e.preventDefault());drop.addEventListener('drop',async e=>{e.preventDefault();try{for(let f of e.dataTransfer.files)await addFile(f)}catch(err){$('#edit-error').textContent=err.message}});let thumbs=el('div','thumbs');thumbs.id='attached';wrap.append(drop,input,thumbs);form.append(wrap);continue}
 if(type==='person'||type==='persons')control=selectField([...(type==='persons'?[]:[['','—']]),...data.persons.map(p=>[p.id,p.name+' (#'+p.id+')'])],val,type==='persons');
 else if(type==='source')control=selectField([['','—'],...data.sources.map(s=>[s.id,s.title+' (#'+s.id+')'])],val);
 else if(type==='review'||type==='evidence'){let k=type==='review'?'reviews':'evidence';control=selectField([['','—'],...data[k].map(r=>[r.id,taskRecordLabel(k,r)+' (#'+r.id+')'])],val);}
 else if(type==='family')control=selectField([['','—'],...data.families.map(s=>[s.id,fn(s)+' (#'+s.id+')'])],val);
 else if(Array.isArray(type))control=selectField(type,val??(key==='status'?(kind==='reviews'?'reviewed':kind==='tasks'?'todo':'uncertain'):key==='priority'?'normal':''));
 else if(type==='textarea'||type==='lines'){control=el('textarea');control.value=type==='lines'?(val||[]).join('\n'):val||'';wrap.classList.add('wide')}
 else {control=el('input');control.type=type;control.value=val??'';if(type==='number')control.min='1';if(type==='url')wrap.classList.add('wide')}
 control.name=key;control.required=required;wrap.append(control);form.append(wrap)}
 if(kind==='evidence')drawAttachments();$('#undo').hidden=!record.id;$('#editor').showModal()
}
$('#editor').addEventListener('paste',async e=>{if(editing?.kind!=='evidence')return;let fs=[...e.clipboardData.items].filter(i=>i.kind==='file').map(i=>i.getAsFile());if(!fs.length)return;e.preventDefault();try{for(let f of fs)await addFile(f)}catch(err){$('#edit-error').textContent=err.message}});
function close(){if($('#editor').open)$('#editor').close()}
$('#close').addEventListener('click',close);$('#cancel').addEventListener('click',close);
$('#undo').addEventListener('click',async()=>{if(!editing?.record.id||!window.confirm('Відновити попередні дані?'))return;try{await api('/api/'+editing.kind+'/'+editing.record.id+'/undo','POST',{revision:editing.record.revision});close();await refresh()}catch(e){$('#edit-error').textContent=e.message}});
$('#form').addEventListener('submit',async e=>{e.preventDefault();let {kind,record}=editing;let v={};for(let [key,label,type='text'] of schema[kind]){if(type==='attachments'){v[key]=attachments;continue}let c=e.target.elements.namedItem(key);if(type==='persons')v[key]=[...c.selectedOptions].map(o=>Number(o.value));else if(['source','person','family','review','evidence','number'].includes(type))v[key]=c.value?Number(c.value):null;else if(type==='lines')v[key]=c.value.split('\n').map(s=>s.trim()).filter(Boolean);else v[key]=c.value}
 if(record.id)v.revision=record.revision;try{let saved=await api('/api/'+kind+(record.id?'/'+record.id:''),record.id?'PUT':'POST',v);if(kind==='persons'&&!(tab==='tree'&&treeDetail!==null&&record.id===treeDetail))focus=saved.id;close();await refresh();notify('')}catch(err){$('#edit-error').textContent=err.message}});
setupTreeSelector();
refresh();
