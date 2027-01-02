"""Conservative, local-only sync between Rodovid and JSON-frontmatter genealogy cards.
No automatic deletion, no guessed identity matching, and no edits of native evidence.
"""
import argparse, copy, hashlib, json, os, re, time, uuid, zipfile, shutil, tempfile, subprocess
from pathlib import Path
from app import Store, FIELDS, ClosingConnection

KINDS=('persons','sources','families')
PREFIX={'persons':'I','families':'F','sources':'S_RODOVID_'}
CARD=re.compile(r'^[A-Za-z0-9_-]+$')
FACT_FIELDS={'birth':('birth','birth_place'), 'death':('death','death_place'),
             'marriage':('marriage','marriage_place'), 'residence':(None,'house'),
             'occupation':(None,'occupation')}
class Conflict(RuntimeError): pass
def atomic(path, content):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        with tmp.open('wb') as f:
            f.write(content); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if tmp.exists(): tmp.unlink()
def read_cards(root):
    cards={}
    for k in KINDS:
        for p in sorted((root/k).glob('*.md')):
            if p.is_symlink() or p.resolve().parent!=(root/k).resolve(): raise Conflict('Unsafe card path')
            raw=p.read_bytes()
            try:
                empty,head,body=re.split(r'(?m)^---[ \t]*$',raw.decode('utf-8-sig').replace('\r\n','\n'),maxsplit=2)
                obj=json.loads(head)
                assert not empty.strip() and obj['id']==p.stem and CARD.fullmatch(p.stem)
            except Exception as e: raise Conflict(f'Malformed card: {p.name}') from e
            cards[(k,p.stem)]=(obj,body.strip('\n'),raw,p)
    return cards
def serial(obj,body):
    return ('---\n'+json.dumps(obj,ensure_ascii=False,indent=2)+'\n---\n'+body.rstrip('\n')+'\n').encode()
def blank(k): return {f:[] if f in ('aliases','children') else None if f in ('partner1','partner2','total_frames') else '' for f in FIELDS[k]}
def pick_fact(obj,typ):
    facts=[f for f in obj.get('facts',[]) if f['type']==typ]
    return facts[0] if facts else {}
def project(k,obj,body,mapping):
    v=blank(k); v['notes']=body.strip()
    if k=='persons':
        names=obj.get('names',[])
        primary=next((x for x in names if x.get('primary')),names[0] if names else {})
        v.update(name=primary.get('form',''),aliases=[x['form'] for x in names if x!=primary],
                 sex=obj.get('sex','U'),status='uncertain')
    elif k=='sources':
        v.update(title=obj['title'],reference=obj.get('repository_ref',''),url=obj.get('url',''))
        meta=parse_props(re.split(r'(?m)^(?:Evidence|Review):',body,maxsplit=1)[0])
        for f in ('repository','dgs','item','place','rite','record_type','years'):
            if meta.get(f):v[f]=meta[f]
        if str(meta.get('total_frames','')).isdigit():v['total_frames']=int(meta['total_frames'])
    else:
        def resolve(i):
            if not i:return None
            try:return mapping['persons'][i]
            except KeyError:raise Conflict('Unknown canonical person '+i)
        v.update(partner1=resolve(obj.get('husband')),partner2=resolve(obj.get('wife')),
                 children=[resolve(i) for i in obj.get('children',[])],status='uncertain')
    if k!='sources':
        for typ,(date,value) in FACT_FIELDS.items():
            f=pick_fact(obj,typ)
            if value in v:v[value]=f.get('value','')
            if date in v:v[date]=f.get('date',{}).get('value','')
    return v
def supported(k):
    if k=='persons': return {'name','aliases','sex','birth','birth_place','death','death_place','house','occupation','notes'}
    if k=='families': return {'partner1','partner2','children','marriage','marriage_place','house','notes'}
    return {'title','reference','url','notes'}
def payload(k,r):return {f:r[f] for f in FIELDS[k]}
def as_date(s):
    if not s:return None
    if not re.fullmatch(r'\d{4}(?:-\d{2}(?:-\d{2})?)?',s):raise Conflict('Use ISO date YYYY[-MM[-DD]] in synced fields')
    return {'value':s,'precision':{4:'year',7:'month',10:'day'}[len(s)],'qualifier':'exact'}
def patch(k,obj,body,old,new,reverse):
    obj=copy.deepcopy(obj); changed={f for f in supported(k) if old.get(f)!=new.get(f)}
    if 'notes' in changed:body=new['notes']
    if k=='persons':
        names=obj.setdefault('names',[])
        if 'name' in changed:
            primary=next((x for x in names if x.get('primary')),None)
            if primary is None:names.insert(0,{'form':new['name'],'lang':'other','primary':True})
            else:primary['form']=new['name']
        if 'aliases' in changed:
            # Preserve native language metadata and any removed documentary forms.
            existing={n['form'] for n in names}
            for form in new['aliases']:
                if form not in existing:names.append({'form':form,'lang':'other','primary':False})
            if set(old['aliases'])-set(new['aliases']):raise Conflict('Removing native name variants requires manual canonical review')
        if 'sex' in changed:
            if new['sex'] not in ('','M','F','U'):raise Conflict('Use M/F/U for sex')
            obj['sex']=new['sex'] or 'U'
    if k=='families':
        def lookup(i):return reverse['persons'][i] if i else None
        for field,key in [('partner1','husband'),('partner2','wife')]:
            if field in changed:
                if new[field]:obj[key]=lookup(new[field])
                else:obj.pop(key,None)
        if 'children' in changed:obj['children']=[lookup(i) for i in new['children']]
    if k=='sources':
        for field,key in [('title','title'),('reference','repository_ref'),('url','url')]:
            if field in changed:obj[key]=new[field]
    else:
        for typ,(date,value) in FACT_FIELDS.items():
            if not ({date,value}&changed):continue
            raise Conflict('Fact edits require native citation review ('+typ+')')
    return obj,body
def new_card(k,id):
    if k=='persons':return {'id':id,'names':[],'sex':'U','private':True,'spouse_families':[],'facts':[]}
    if k=='families':return {'id':id,'children':[],'facts':[]}
    return {'id':id,'type':'website','title':''}
def backlinks(objects):
    people={i:o for (k,i),(o,b) in objects.items() if k=='persons'}
    spouse={i:[] for i in people}; parent={}
    for (k,i),(o,b) in objects.items():
        if k!='families':continue
        for p in [o.get('husband'),o.get('wife')]:
            if p:spouse[p].append(i)
        for child in o.get('children',[]):
            if child in parent:raise Conflict('Multiple parent families for '+child)
            parent[child]=i
    for i,o in people.items():
        # Keep a canonical file unchanged if order alone differs.
        if set(o.get('spouse_families',[]))!=set(spouse[i]):o['spouse_families']=spouse[i]
        if o.get('parent_family')!=parent.get(i):
            if i in parent:o['parent_family']=parent[i]
            else:o.pop('parent_family',None)


def native_check(python,root,planned=None):
    """Run the actual installed native validator against an isolated staged copy."""
    def run(script,path):
        r=subprocess.run([str(python),'-c',script,str(path)],capture_output=True,encoding='utf-8',errors='replace',timeout=120)
        if r.returncode:raise Conflict('Native validation/index failed: '+(r.stdout+r.stderr)[-3000:])
    check="import sys,json;from pathlib import Path;from nyshporka.canon.check import check; r=check(Path(sys.argv[1])); print(json.dumps(r.as_dict(),ensure_ascii=True));sys.exit(0 if r.ok else 1)"
    if planned is not None:
        with tempfile.TemporaryDirectory(prefix='rodovid-canon-') as tmp:
            stage=Path(tmp)
            shutil.copytree(root/'data'/'canonical',stage/'data'/'canonical')
            for (p,(_,new)) in planned.items():
                if p.is_relative_to(root/'data'/'canonical'):atomic(stage/p.relative_to(root),new)
            run(check,stage)
    else:
        run(check,root)
def native_index(python,root):
    script="import sys;from pathlib import Path;from nyshporka.storage.reindex import reindex;from nyshporka.canon import check,evidence;root=Path(sys.argv[1]); reindex(root); evidence.refresh_cited_by(root,check.load(root).files)"
    r=subprocess.run([str(python),'-c',script,str(root)],capture_output=True,encoding='utf-8',errors='replace',timeout=120)
    if r.returncode:raise Conflict('Native index failed: '+(r.stdout+r.stderr)[-3000:])

def parse_props(block):
    props={}
    for line in block.splitlines():
        if ':' in line:
            key,val=line.split(':',1);props[key.strip()]=val.strip()
    return props

def import_evidence(store,c,state,objects,mapping):
    """Append native citation snapshots; keep all original notes and don't overwrite edits."""
    seen=state.setdefault('native_evidence',{})
    reviews=state.setdefault('native_reviews',{})
    count=0
    for (k,i),(obj,body) in objects.items():
        candidates=[]
        if k in ('persons','families'):
            for fact in obj.get('facts',[]):
                for cit in fact.get('citations',[]):
                    candidates.append((cit['source_id'],fact['type'],cit,fact.get('status','uncertain'),fact))
        elif k=='sources':
            # Legacy evidence blocks written in source Markdown notes.
            blocks=re.split(r'(?m)^(Evidence|Review):\s*',body)
            for typ,block in zip(blocks[1::2],blocks[2::2]):
                props=parse_props(block)
                if typ=='Evidence' and props.get('title'):
                    candidates.append((i,'source evidence',props,props.get('status','uncertain'),{}))
                if typ=='Review':
                    key=hashlib.sha256(json.dumps([i,props],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
                    if key in reviews:continue
                    rec=store.put('reviews',{'source_id':mapping['sources'][i],'start':int(props['start']),'end':int(props['end']),'target':props.get('target',''),'status':props['status'],'notes':props.get('notes',''),'url':props.get('url','')},c=c)
                    reviews[key]=rec['id'];count+=1
        for source,field,cit,status,fact in candidates:
            if source not in mapping['sources']:raise Conflict('Unknown citation source '+source)
            key=hashlib.sha256(json.dumps([k,i,source,field,cit,fact],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            if key in seen:continue
            notes='\n'.join(filter(None,[cit.get('note',''),cit.get('notes',''),('Confidence: '+cit['confidence']) if cit.get('confidence') else '',('Accessed: '+cit['accessed']) if cit.get('accessed') else '', ('Native fact: '+json.dumps(fact,ensure_ascii=False)) if fact else '']))
            frame=cit.get('frame')
            v={'source_id':mapping['sources'][source], 'person_id':mapping['persons'][i] if k=='persons' else None,'family_id':mapping['families'][i] if k=='families' else None,
               'title':cit.get('title','Native citation: '+field),'locator':str(cit.get('page',cit.get('locator',''))),'transcription':cit.get('quote',cit.get('transcription','')),'notes':notes,
               'status':status if status in ('confirmed','hypothesis','uncertain','rejected') else 'uncertain','field':field}
            if frame and str(frame).isdigit() and int(frame)>0:v['frame']=int(frame)
            rec=store.put('evidence',v,c=c);seen[key]=rec['id'];count+=1
    return count

def sync(project_root,data,nysh_python=None):
    root=Path(project_root).resolve()
    # Opt-in pinned project plus a genuine project marker. No default discovery.
    if not (root/'.nysh-project.json').is_file():
        raise Conflict('Refusing unmarked project')
    canon=root/'data'/'canonical'
    if not canon.is_dir() or canon.resolve()!=canon or any((canon/k).resolve()!=canon/k for k in KINDS):
        raise Conflict('Unsafe canonical root')
    data=Path(data).resolve()
    if data==root or root in data.parents:raise Conflict('Rodovid database must be separate')
    store=Store(data)
    lock=data/'nysh-sync.lock'; pending=data/'nysh-sync.pending'
    try:fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY)
    except FileExistsError:raise Conflict('Sync lock exists; check for running process')
    os.close(fd)
    try:
        if pending.exists():raise Conflict('Interrupted sync; inspect pending journal and backup before retrying')
        return _sync(store,root,canon,pending,nysh_python)
    finally:lock.unlink(missing_ok=True)
def _sync(store,root,canon,pending,nysh_python):
    cards=read_cards(canon)
    objects={k:(copy.deepcopy(v[0]),v[1]) for k,v in cards.items()}
    with store.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        c.execute('CREATE TABLE IF NOT EXISTS nysh_sync_state (id INTEGER PRIMARY KEY CHECK(id=1), state TEXT NOT NULL)')
        row=c.execute('SELECT state FROM nysh_sync_state WHERE id=1').fetchone()
        state=json.loads(row[0]) if row else {'project':str(root),'map':{k:{} for k in KINDS},'base':{}}
        if state['project']!=str(root):raise Conflict('This database is already paired to another project')
        mapping=state['map']; base=state['base']
        current={k:{r['id']:r for r in store.list(k,c)} for k in KINDS}
        if not row and any(current.values()):raise Conflict('Initial sync requires blank Rodovid DB; never guess identity')
        for k in KINDS:
            for n,rid in mapping[k].items():
                if (k,n) not in cards or rid not in current[k]:
                    raise Conflict('Deletion or missing mapped card; manual review required')
        changed=0
        # First pull native-only objects; persons/sources before family links.
        for k in KINDS:
            for (kind,id),(o,b) in objects.items():
                if kind!=k or id in mapping[k]:continue
                v=project(k,o,b,mapping)
                v=store.put(k,v,c=c)
                mapping[k][id]=v['id'];current[k][v['id']]=v
                base[k+'/'+id]=project(k,o,b,mapping)
                changed+=1
        # Assign persistent native IDs to new Rodovid records before resolving links.
        reverse={k:{rid:n for n,rid in m.items()} for k,m in mapping.items()}
        for k in KINDS:
            for rid,r in current[k].items():
                if rid in reverse[k]:continue
                if k=='sources':id=PREFIX[k]+uuid.uuid4().hex[:12]
                else:
                    n=max([int(i[1:]) for i in mapping[k] if re.fullmatch(PREFIX[k]+r'\d+',i)] or [0])+1
                    id=PREFIX[k]+f'{n:04d}'
                mapping[k][id]=rid;reverse[k][rid]=id
                objects[(k,id)]=(new_card(k,id),'')
                base[k+'/'+id]=project(k,*objects[(k,id)],mapping)
        modified_native=set(); merges=[]
        for (k,id),(o,b) in objects.items():
            r=current[k][mapping[k][id]]
            prev=base[k+'/'+id]; native=project(k,o,b,mapping); rv=payload(k,r)
            merged=copy.deepcopy(rv)
            for field in supported(k):
                p=prev.get(field); n=native[field]; u=rv[field]
                if n!=p and u!=p and n!=u:
                    raise Conflict(f'Concurrent edits: {k}/{id}/{field}')
                if n!=p:merged[field]=n
            if any(native[f]!=merged[f] for f in supported(k)):
                obj,body=patch(k,o,b,native,merged,reverse)
                objects[(k,id)]=(obj,body);modified_native.add((k,id))
            merges.append((k,id,r,merged))
        # Relationship pointers are native-owned except explicit family edits.
        if modified_native:backlinks(objects)
        planned={}
        for key,(o,b) in objects.items():
            old=cards.get(key)
            if old is None or old[:2]!=(o,b):
                k,id=key; p=canon/k/(id+'.md')
                planned[p]=(old[2] if old else None,serial(o,b))
        for k,id,r,merged in merges:
            n=project(k,*objects[(k,id)],mapping)
            for field in supported(k):merged[field]=n[field]
            if payload(k,r)!=merged:
                merged['revision']=r['revision'];store.put(k,merged,r['id'],c);changed+=1
            base[k+'/'+id]=n
        changed+=import_evidence(store,c,state,objects,mapping)
        # Preserve Rodovid-only fields, reviews/evidence/attachments references separately.
        # This is a private read-only snapshot for canonical researchers; not a native citation conversion.
        extra={'version':1,'mapping':mapping,'records':{k:store.list(k,c) for k in ('reviews','evidence','tasks')}}
        extra['unmapped_fields']={k:[{'id':r['id'],**{f:r[f] for f in FIELDS[k] if f not in supported(k)}} for r in store.list(k,c)] for k in KINDS}
        side=root/'notes'/'rodovid_sync_records.json'
        old_side=side.read_bytes() if side.exists() else None
        new_side=json.dumps(extra,ensure_ascii=False,sort_keys=True,indent=2).encode()
        # If manually changed, never overwrite a researcher-edited sidecar.
        if old_side is not None and (not row or state.get('side_hash')!=hashlib.sha256(old_side).hexdigest()):
            raise Conflict('Sidecar manually modified; review before sync')
        if old_side!=new_side:planned[side]=(old_side,new_side)
        state['side_hash']=hashlib.sha256(new_side).hexdigest()
        if not planned and not changed and row:
            return {'updated':0,'canonical_writes':0}
        # Backup canonical bytes and previous SQLite state before filesystem writes.
        backups=store.path/'sync-backups';backups.mkdir(exist_ok=True)
        tag=time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]
        backup=backups/(tag+'.zip'); dbcopy=backups/(tag+'.sqlite')
        import sqlite3
        with sqlite3.connect(store.db,factory=ClosingConnection) as src,sqlite3.connect(dbcopy,factory=ClosingConnection) as dst:src.backup(dst)
        try:
            with zipfile.ZipFile(backup,'w',zipfile.ZIP_DEFLATED) as z:
                z.write(dbcopy,'rodovid.sqlite3')
                for k,v in cards.items():z.writestr(str(v[3].relative_to(root)),v[2])
                if old_side is not None:z.writestr(str(side.relative_to(root)),old_side)
        finally:dbcopy.unlink(missing_ok=True)
        native_writes=any(p.is_relative_to(canon) for p in planned)
        if native_writes and nysh_python:native_check(nysh_python,root,planned)
        atomic(pending,json.dumps({'backup':str(backup),'paths':[str(p) for p in planned]}).encode())
        written=[]
        try:
            # Recheck source files for racing editors before any write.
            for p,(old,new) in planned.items():
                if p.is_symlink() or (p.read_bytes() if p.exists() else None)!=old:
                    raise Conflict('Concurrent filesystem edit: '+p.name)
            for p,(old,new) in planned.items():
                if (p.read_bytes() if p.exists() else None)!=old:raise Conflict('Concurrent filesystem edit: '+p.name)
                atomic(p,new);written.append(p)
            if native_writes and nysh_python:
                native_check(nysh_python,root)
                native_index(nysh_python,root)
            c.execute('INSERT OR REPLACE INTO nysh_sync_state VALUES(1,?)',(json.dumps(state,ensure_ascii=False),))
            c.commit()
        except BaseException:
            c.rollback()
            # Roll back only bytes written by us, never somebody else's edit.
            unsafe=False
            for p in reversed(written):
                old,new=planned[p]
                if p.read_bytes()!=new:unsafe=True;continue
                if old is None:p.unlink()
                else:atomic(p,old)
            if native_writes and nysh_python and not unsafe:
                try:native_index(nysh_python,root)
                except Exception:unsafe=True
            if not unsafe:pending.unlink(missing_ok=True)
            raise
        pending.unlink()
        return {'updated':changed,'canonical_writes':len(planned),'backup':str(backup)}
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project',required=True)
    parser.add_argument('--data',required=True)
    parser.add_argument('--nysh-python',required=True,help='Python executable from installed native application')
    parser.add_argument('--watch',action='store_true')
    parser.add_argument('--interval',type=int,default=5)
    args=parser.parse_args()
    if args.interval<2:parser.error('interval >= 2')
    while True:
        try:
            result=sync(args.project,args.data)
            if result['updated'] or result['canonical_writes'] or not args.watch:print(json.dumps(result),flush=True)
        except Exception as e:
            print('SYNC STOPPED: '+str(e),flush=True);return 2
        if not args.watch:return 0
        time.sleep(args.interval)
if __name__=='__main__':raise SystemExit(main())

