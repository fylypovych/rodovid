"""Local genealogy editor, SQLite storage and JSON API (Python 3.11+)."""
import argparse, base64, csv, hashlib, io, json, mimetypes, re, secrets, sqlite3, threading, time, unicodedata, uuid, zipfile
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
import gedcom

ROOT=Path(__file__).resolve().parent
LIMIT=30*1024*1024
KINDS=('persons','families','sources','reviews','evidence','tasks')
FIELDS={
 'persons':('name','raw_name','aliases','sex','birth','birth_place','death','death_place','house','occupation','notes','status'),
 'families':('partner1','partner2','children','marriage','marriage_place','house','notes','status'),
 'sources':('title','repository','reference','dgs','item','url','place','rite','record_type','years','total_frames','notes'),
 'reviews':('source_id','start','end','target','status','notes','url'),
 'evidence':('source_id','person_id','family_id','frame','locator','url','title','transcription','translation','notes','status','attachments','field'),
 'tasks':('title','target','status','priority','person_id','family_id','source_id','review_id','evidence_id','start','end','url','notes','result')}
REVIEW_STATUS={'unreviewed','reviewed','negative','finding','recheck','unavailable'}
EVID_STATUS={'confirmed','hypothesis','uncertain','rejected'}
TASK_STATUS={'todo','in_progress','blocked','completed','cancelled'}
TASK_PRIORITY={'low','normal','high'}
TASK_REFS={'person_id':'persons','family_id':'families','source_id':'sources','review_id':'reviews','evidence_id':'evidence'}
LISTS={'aliases','children','attachments'}
INTS={'partner1','partner2','person_id','family_id','source_id','start','end','frame','total_frames','review_id','evidence_id'}
REQUIRED={'persons':'name','sources':'title','reviews':'source_id','evidence':'source_id','tasks':'title'}
class Problem(Exception):
    def __init__(self,msg,status=400): super().__init__(msg); self.status=status
def now(): return time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())
def dumps(v): return json.dumps(v,ensure_ascii=False,separators=(',',':'))
def normalized(s):
    return ''.join(c for c in unicodedata.normalize('NFKD',str(s).casefold().replace('ł','l')) if not unicodedata.combining(c))
class ClosingConnection(sqlite3.Connection):
    def __exit__(self, *args):
        try: return super().__exit__(*args)
        finally: self.close()
class Store:
    def __init__(self, path):
        self.path=Path(path); self.path.mkdir(parents=True,exist_ok=True)
        self.media=self.path/'attachments'; self.media.mkdir(exist_ok=True)
        self.imports=self.path/'imports'; self.imports.mkdir(exist_ok=True)
        self.db=self.path/'rodovid.sqlite3'; self.lock=threading.RLock()
        with self.connect() as c:
            c.executescript('''PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT NOT NULL, revision INTEGER NOT NULL, payload TEXT NOT NULL, updated TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS kind_index ON records(kind);
            CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY,kind TEXT,record_id INTEGER,action TEXT,timestamp TEXT,before TEXT,after TEXT);
            CREATE TABLE IF NOT EXISTS import_log(digest TEXT PRIMARY KEY, format TEXT, timestamp TEXT);''')
    def connect(self):
        c=sqlite3.connect(self.db,timeout=10,factory=ClosingConnection); c.row_factory=sqlite3.Row; return c
    def unpack(self,row):
        if row is None: return None
        return dict(json.loads(row['payload']),id=row['id'],revision=row['revision'],updated=row['updated'])
    def list(self,kind,c=None):
        if kind not in KINDS: raise Problem('Невідома колекція',404)
        if c is None:
            with self.connect() as db: return self.list(kind,db)
        return [self.unpack(x) for x in c.execute('SELECT * FROM records WHERE kind=? ORDER BY id',(kind,))]
    def get(self,kind,i,c):
        item=self.unpack(c.execute('SELECT * FROM records WHERE kind=? AND id=?',(kind,i)).fetchone())
        if item is None: raise Problem('Запис не знайдено',404)
        return item
    def validate(self,kind,v,c,record_id=None):
        if kind not in KINDS: raise Problem('Невідома колекція',404)
        if not isinstance(v,dict): raise Problem('Потрібен JSON-об’єкт')
        out={}
        for f in FIELDS[kind]:
            val=v.get(f,[] if f in LISTS else None if f in INTS else '')
            if f in LISTS:
                if not isinstance(val,list): raise Problem(f'{f}: потрібен список')
                if f=='children':
                    if any(type(x)!=int or x<1 for x in val): raise Problem('Діти: потрібні ідентифікатори')
                    val=list(dict.fromkeys(val))
                elif f=='attachments':
                    if any(not isinstance(x,str) or not re.fullmatch(r'[0-9a-f]{64}\.(png|jpg|webp|pdf|gif)',x) or not (self.media/x).is_file() for x in val): raise Problem('Некоректне вкладення')
                    val=list(dict.fromkeys(val))
                else: val=list(dict.fromkeys(str(x).strip() for x in val if str(x).strip()))
            elif f in INTS:
                if val in (None,''): val=None
                elif type(val)!=int or val<1: raise Problem(f'{f}: потрібне додатне ціле число')
            elif not isinstance(val,str): raise Problem(f'{f}: потрібен текст')
            else:
                val=val.strip()
                if len(val)>200000: raise Problem('Текст завеликий')
                if f=='url' and val and urlsplit(val).scheme not in ('http','https'): raise Problem('Посилання має починатися з http:// або https://')
            out[f]=val
        if kind in REQUIRED and not out.get(REQUIRED[kind]): raise Problem(f'Обов’язкове поле: {REQUIRED[kind]}')
        if kind=='families':
            parents=[x for x in (out['partner1'],out['partner2']) if x]
            if not parents: raise Problem('Потрібен хоча б один партнер/батько')
            if len(set(parents))!=len(parents) or set(parents)&set(out['children']): raise Problem('Особа не може бути власним партнером чи дитиною')
            for i in parents+out['children']: self.get('persons',i,c)
            # Detect ancestor cycles across families, not just immediate self-links.
            graph={}
            for f in self.list('families',c)+[out]:
                if f.get('id')==record_id and record_id is not None: continue
                for p in (f.get('partner1'),f.get('partner2')):
                    if p: graph.setdefault(p,set()).update(f['children'])
            active=set(); done=set()
            def visit(p):
                if p in active: raise Problem('Зв’язок створює цикл предків')
                if p in done: return
                active.add(p)
                for k in graph.get(p,()): visit(k)
                active.remove(p); done.add(p)
            for p in graph: visit(p)
        if kind=='reviews':
            if not out['start'] or not out['end'] or out['start']>out['end']: raise Problem('Перевірте межі кадрів')
            if out['status'] not in REVIEW_STATUS: raise Problem('Виберіть стан перегляду')
            if out['status']=='negative' and not out['target']: raise Problem('Негативний результат потребує конкретної цілі пошуку')
            s=self.get('sources',out['source_id'],c)
            if s['total_frames'] and out['end']>s['total_frames']: raise Problem('Кадр виходить за межі книги')
        if kind=='evidence':
            s=self.get('sources',out['source_id'],c)
            if out['frame'] and s['total_frames'] and out['frame']>s['total_frames']: raise Problem('Кадр виходить за межі книги')
            for f,k in [('person_id','persons'),('family_id','families')]:
                if out[f]: self.get(k,out[f],c)
            if out['status'] not in EVID_STATUS: raise Problem('Виберіть оцінку доказу')
            if not out['title']: raise Problem('Назвіть знахідку')
        if kind=='tasks':
            out['status']=out['status'] or 'todo'
            out['priority']=out['priority'] or 'normal'
            if out['status'] not in TASK_STATUS: raise Problem('Невідомий стан завдання')
            if out['priority'] not in TASK_PRIORITY: raise Problem('Невідомий пріоритет')
            related={key:self.get(collection,out[key],c) for key,collection in TASK_REFS.items() if out[key]}
            for key in ('review_id','evidence_id'):
                if key in related:
                    linked=related[key]['source_id']
                    if out['source_id'] and out['source_id']!=linked: raise Problem('Джерела завдання та запису не збігаються')
                    out['source_id']=linked
            if out['start'] or out['end']:
                if not out['source_id'] or not out['start'] or not out['end'] or out['start']>out['end']: raise Problem('Для діапазону потрібне джерело та коректні межі кадрів')
                source=self.get('sources',out['source_id'],c)
                if source['total_frames'] and out['end']>source['total_frames']: raise Problem('Кадр виходить за межі книги')
        if kind in ('persons','families'):
            if not out['status']: out['status']='uncertain'
            if out['status'] not in EVID_STATUS: raise Problem('Виберіть статус')
        if kind=='sources' and record_id and out['total_frames']:
            for r in self.list('reviews',c):
                if r['source_id']==record_id and r['end']>out['total_frames']: raise Problem('Книга вже має журнал із більшим номером кадру')
            for e in self.list('evidence',c):
                if e['source_id']==record_id and (e['frame'] or 0)>out['total_frames']: raise Problem('Книга вже має знахідку з більшим номером кадру')
            for t in self.list('tasks',c):
                if t['source_id']==record_id and (t['end'] or 0)>out['total_frames']: raise Problem('Книга вже має завдання з більшим номером кадру')
        return out
    def put(self,kind,v,i=None,c=None):
        if c is None:
            with self.lock,self.connect() as db:
                db.execute('BEGIN IMMEDIATE'); return self.put(kind,v,i,db)
        old=self.get(kind,i,c) if i else None
        if old and v.get('revision')!=old['revision']: raise Problem('Запис змінився. Оновіть сторінку та перевірте зміни.',409)
        out=self.validate(kind,v,c,i); timestamp=now(); rev=old['revision']+1 if old else 1
        if old: c.execute('UPDATE records SET payload=?,revision=?,updated=? WHERE id=?',(dumps(out),rev,timestamp,i))
        else: i=c.execute('INSERT INTO records(kind,revision,payload,updated) VALUES(?,?,?,?)',(kind,rev,dumps(out),timestamp)).lastrowid
        new=dict(out,id=i,revision=rev,updated=timestamp)
        c.execute('INSERT INTO history(kind,record_id,action,timestamp,before,after) VALUES(?,?,?,?,?,?)',(kind,i,'update' if old else 'create',timestamp,dumps(old),dumps(new)))
        return new
    def all(self):
        with self.lock,self.connect() as c: return {k:self.list(k,c) for k in KINDS}
    def history(self):
        with self.connect() as c: return [dict(r) for r in c.execute('SELECT * FROM history ORDER BY id DESC LIMIT 200')]
    def undo(self,kind,i,revision):
        with self.lock,self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            current=self.get(kind,i,c)
            if revision!=current['revision']: raise Problem('Запис змінився',409)
            h=c.execute("SELECT before FROM history WHERE kind=? AND record_id=? AND action='update' ORDER BY id DESC LIMIT 1",(kind,i)).fetchone()
            if not h: raise Problem('Немає попередньої версії')
            v=json.loads(h['before']); v['revision']=revision
            return self.put(kind,v,i,c)
    def attach(self,data,mime):
        ext={'image/png':'png','image/jpeg':'jpg','image/webp':'webp','image/gif':'gif','application/pdf':'pdf'}.get(mime)
        if not ext: raise Problem('Дозволені PNG, JPG, WEBP, GIF або PDF')
        try: b=base64.b64decode(data,validate=True)
        except Exception: raise Problem('Некоректні дані вкладення')
        if len(b)>20*1024*1024 or not b: raise Problem('Вкладення має бути до 20 МБ')
        signatures={'png':b'\x89PNG\r\n\x1a\n','jpg':b'\xff\xd8','gif':b'GIF8','pdf':b'%PDF','webp':b'RIFF'}
        if not b.startswith(signatures[ext]) or (ext=='webp' and b[8:12]!=b'WEBP'): raise Problem('Формат файлу не відповідає заявленому')
        name=hashlib.sha256(b).hexdigest()+'.'+ext
        with self.lock:
            if not (self.media/name).exists():
                temp=self.media/(name+'.'+uuid.uuid4().hex+'.tmp'); temp.write_bytes(b); temp.replace(self.media/name)
        return {'name':name,'url':'/attachments/'+name}
    def preview(self,data,fmt):
        if not isinstance(data,str): raise Problem('Потрібен текст файлу')
        if fmt=='gedcom': parsed=gedcom.parse(data); parsed.update(reviews=[],evidence=[],tasks=[])
        elif fmt=='csv': parsed=read_csv(data)
        else: raise Problem('Підтримуються GEDCOM та CSV')
        current=self.all(); byname= {normalized(p['name']):p['id'] for p in current['persons']}
        duplicates=[{'name':p['name'],'existing_id':byname[normalized(p['name'])]} for p in parsed['persons'] if normalized(p['name']) in byname]
        warnings=[]; refs={p['xref'] for p in parsed['persons']}
        for f in parsed['families']:
            if any(p and p not in refs for p in [f.get('partner1'),f.get('partner2')]+f.get('children',[])):
                warnings.append('Сім’я '+str(f['xref'])+' посилається на відсутню особу')
        source_refs={s['xref'] for s in parsed['sources']}
        family_refs={f['xref'] for f in parsed['families']}
        for e in parsed['evidence']:
            if e['source_id'] not in source_refs or (e.get('person_id') and e['person_id'] not in refs) or (e.get('family_id') and e['family_id'] not in family_refs):
                warnings.append('Знахідка посилається на відсутній запис')
        for r in parsed['reviews']:
            if r['source_id'] not in source_refs: warnings.append('Журнал посилається на відсутнє джерело')
        refsets={'person_id':refs,'family_id':family_refs,'source_id':source_refs,'review_id':{r['xref'] for r in parsed['reviews']},'evidence_id':{e['xref'] for e in parsed['evidence']}}
        for t in parsed['tasks']:
            if any(t.get(k) and t[k] not in ids for k,ids in refsets.items()): warnings.append('Завдання посилається на відсутній запис')
        return parsed,{'counts':{k:len(v) for k,v in parsed.items()},'possible_duplicates':duplicates,'warnings':warnings,'digest':hashlib.sha256(data.encode()).hexdigest()}
    def import_data(self,data,fmt,digest,allow_duplicates=False):
        parsed,preview=self.preview(data,fmt)
        if digest!=preview['digest']: raise Problem('Не збігається з попереднім переглядом')
        if preview['warnings']: raise Problem('Імпорт містить нерозв’язані посилання')
        if preview['possible_duplicates'] and not allow_duplicates: raise Problem('Є можливі дублікати. Потрібне явне підтвердження окремого імпорту.',409)
        with self.lock,self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute('SELECT 1 FROM import_log WHERE digest=?',(digest,)).fetchone(): raise Problem('Цей файл уже імпортовано',409)
            names={normalized(p['name']) for p in self.list('persons',c)}
            if not allow_duplicates and any(normalized(p['name']) in names for p in parsed['persons']): raise Problem('Нові можливі дублікати після попереднього перегляду',409)
            mapping={}; source_map={}
            for p in parsed['persons']:
                mapping[p['xref']]=self.put('persons',p,c=c)['id']
            for s in parsed['sources']:
                source_map[s['xref']]=self.put('sources',s,c=c)['id']
            for f in parsed['families']:
                x=dict(f,partner1=mapping.get(f['partner1']),partner2=mapping.get(f['partner2']),children=[mapping[k] for k in f['children']])
                mapping[f['xref']]=self.put('families',x,c=c)['id']
            people={p['xref'] for p in parsed['persons']}
            for e in parsed['citations']:
                if e['owner'] not in mapping or e['source'] not in source_map: continue
                self.put('evidence',{'source_id':source_map[e['source']], 'person_id':mapping[e['owner']] if e['owner'] in people else None,'family_id':mapping[e['owner']] if e['owner'] not in people else None,'title':'Імпортоване посилання','locator':e.get('page',''),'notes':e.get('notes',''),'field':e.get('field',''),'status':'uncertain'},c=c)
            for r in parsed['reviews']:
                mapping[r['xref']]=self.put('reviews',dict(r,source_id=source_map[r['source_id']]),c=c)['id']
            for e in parsed['evidence']:
                mapping[e['xref']]=self.put('evidence',dict(e,source_id=source_map[e['source_id']],person_id=mapping.get(e.get('person_id')),family_id=mapping.get(e.get('family_id')),attachments=[]),c=c)['id']
            for t in parsed['tasks']:
                v=dict(t,**{key:(source_map if key=='source_id' else mapping).get(t.get(key)) for key in TASK_REFS})
                self.put('tasks',v,c=c)
            self.imports.joinpath(digest+'.'+('ged' if fmt=='gedcom' else 'csv')).write_text(data,encoding='utf-8')
            c.execute('INSERT INTO import_log VALUES(?,?,?)',(digest,fmt,now()))
        return preview
    def backup(self):
        with self.lock:
            tmp=self.path/('backup-'+uuid.uuid4().hex+'.sqlite')
            try:
                with self.connect() as source,sqlite3.connect(tmp,factory=ClosingConnection) as target: source.backup(target)
                out=io.BytesIO()
                with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
                    z.write(tmp,'rodovid.sqlite3')
                    for folder in (self.media,self.imports):
                        for p in folder.iterdir():
                            if p.is_file() and not p.name.endswith('.tmp'): z.write(p,str(p.relative_to(self.path)))
                return out.getvalue()
            finally: tmp.unlink(missing_ok=True)

CSV_FIELDS=['type','id','name','raw_name','aliases','sex','birth','birth_place','death','death_place','house','occupation','notes','status','partner1','partner2','children','marriage','marriage_place','title','reference','dgs','item','url','place','rite','record_type','years','total_frames','source_id','person_id','family_id','frame','locator','transcription','translation','field','start','end','target','repository','priority','review_id','evidence_id','result']
def export_csv(data):
    stream=io.StringIO(newline=''); w=csv.DictWriter(stream,fieldnames=CSV_FIELDS,extrasaction='ignore'); w.writeheader()
    for k in KINDS:
        for i in data.get(k,[]):
            row=dict(i,type=k)
            for col in ('aliases','children'): row[col]=dumps(row[col]) if col in row else ''
            w.writerow(row)
    return stream.getvalue()
def read_csv(data):
    r=csv.DictReader(io.StringIO(data.lstrip('\ufeff')))
    if not r.fieldnames or 'name' not in r.fieldnames and 'type' not in r.fieldnames: raise Problem('CSV має містити заголовок name або type')
    parsed={'persons':[],'families':[],'sources':[],'citations':[],'reviews':[],'evidence':[],'tasks':[]}
    evidence=[]; ignored=[]
    for n,row in enumerate(r,1):
        if None in row: raise Problem(f'Зайві стовпці CSV у рядку {n+1}')
        kind=row.get('type') or 'persons'; xref=row.get('id') or 'row'+str(n)
        if kind not in KINDS: raise Problem(f'Невідомий тип CSV: {kind}')
        v={k:x for k,x in row.items() if k in FIELDS.get(kind,()) and x not in ('',None)}
        for key in LISTS:
            if key in v:
                try: v[key]=json.loads(v[key])
                except Exception: raise Problem(f'Некоректний список {key}')
        if kind=='persons':
            v['xref']='I'+xref; v['name']=v.get('name',''); parsed[kind].append(v)
        elif kind=='families':
            v['xref']='F'+xref; v['partner1']='I'+v['partner1'] if v.get('partner1') else ''
            v['partner2']='I'+v['partner2'] if v.get('partner2') else ''
            v['children']=['I'+str(i) for i in v.get('children',[])]
            parsed[kind].append(v)
        elif kind=='sources':
            v['xref']='S'+xref
            if 'total_frames' in v: v['total_frames']=int(v['total_frames'])
            parsed[kind].append(v)
        elif kind=='evidence':
            v['xref']='E'+xref
            v['source_id']='S'+v.get('source_id','')
            if v.get('person_id'): v['person_id']='I'+v['person_id']
            if v.get('family_id'): v['family_id']='F'+v['family_id']
            if 'frame' in v: v['frame']=int(v['frame'])
            parsed[kind].append(v)
        elif kind=='reviews':
            v['xref']='R'+xref
            v['source_id']='S'+v.get('source_id','')
            for k in ('start','end'):
                if k in v: v[k]=int(v[k])
            parsed[kind].append(v)
        elif kind=='tasks':
            v['xref']='T'+xref
            for key,prefix in [('person_id','I'),('family_id','F'),('source_id','S'),('review_id','R'),('evidence_id','E')]:
                if v.get(key): v[key]=prefix+v[key]
            for key in ('start','end'):
                if key in v:v[key]=int(v[key])
            parsed[kind].append(v)
    ids=[p['xref'] for k in KINDS for p in parsed[k]]
    if len(set(ids))!=len(ids): raise Problem('Дубльовані ідентифікатори CSV')
    return parsed

class Server(ThreadingHTTPServer): daemon_threads=True

def configure_trees(server, data, config=None):
    if config is None:
        server.default_tree='default'
        server.trees={'default': {'title':'Родовід','store':Store(data)}}
    else:
        config=Path(config).resolve()
        value=json.loads(config.read_text(encoding='utf-8-sig'))
        entries=value['trees']
        default=value['default']
        if not isinstance(entries,dict) or not entries or default not in entries:
            raise ValueError('Invalid tree registry or default')
        paths=set(); specs={}
        for key, entry in entries.items():
            if not isinstance(key,str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}',key):
                raise ValueError('Invalid tree key')
            path=(config.parent/entry['data']).resolve()
            if path in paths: raise ValueError('Trees must use distinct data directories')
            paths.add(path)
            title=entry.get('title',key)
            if not isinstance(title,str) or not title.strip(): raise ValueError('Invalid tree title')
            specs[key]=(title,path)
        server.default_tree=default
        server.trees={key:{'title':title,'store':Store(path)} for key,(title,path) in specs.items()}
    server.store=server.trees[server.default_tree]['store']

class Handler(BaseHTTPRequestHandler):
    server_version='Rodovid/0.1'
    def log_message(self,format,*args): pass
    @property
    def store(self): return getattr(self,'request_store',self.server.store)
    def response(self,content,status=200,mime='application/json; charset=utf-8',name=None):
        if not isinstance(content,bytes): content=dumps(content).encode()
        self.send_response(status); self.send_header('Content-Type',mime); self.send_header('Content-Length',len(content))
        self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        if name: self.send_header('Content-Disposition',f'attachment; filename="{name}"')
        self.end_headers(); self.wfile.write(content)
    def local(self):
        host=self.headers.get('Host','').split(':')[0]
        if host not in ('127.0.0.1','localhost'): raise Problem('Доступ лише локально',403)
        origin=self.headers.get('Origin')
        if origin and urlsplit(origin).netloc!=self.headers.get('Host'): raise Problem('Сторонній origin заборонено',403)
    def body(self):
        if not self.headers.get('Content-Type','').startswith('application/json'): raise Problem('Потрібен Content-Type application/json',415)
        length=int(self.headers.get('Content-Length','0'))
        if length<1 or length>LIMIT: raise Problem('Некоректний розмір запиту',413)
        try: return json.loads(self.rfile.read(length))
        except Exception: raise Problem('Некоректний JSON')
    def dispatch(self,method):
        try:
            self.local(); path=urlsplit(self.path).path; q=parse_qs(urlsplit(self.path).query)
            trees=getattr(self.server,'trees',None)
            default=getattr(self.server,'default_tree','default')
            if method=='GET' and path=='/api/trees':
                return self.response({'default':default,'trees':[{'id':k,'title':v['title']} for k,v in (trees or {'default':{'title':'Родовід'}}).items()]})
            self.request_store=self.server.store
            if path.startswith('/tree/'):
                match=re.fullmatch(r'/tree/([a-z0-9][a-z0-9_-]{0,63})(/.*)?',path)
                if not match or not trees or match[1] not in trees:
                    raise Problem('Родовід не знайдено',404)
                self.request_store=trees[match[1]]['store']
                path=match[2] or '/'
            parts=path.strip('/').split('/')
            if method=='GET':
                if path in ('/','/app.js','/style.css'):
                    filename='index.html' if path=='/' else path[1:]
                    return self.response((ROOT/'static'/filename).read_bytes(),mime=mimetypes.guess_type(filename)[0]+'; charset=utf-8')
                if len(parts)==2 and parts[0]=='attachments':
                    name=parts[1]
                    if not re.fullmatch(r'[0-9a-f]{64}\.(png|jpg|webp|gif|pdf)',name) or not (self.store.media/name).is_file(): raise Problem('Вкладення не знайдено',404)
                    return self.response((self.store.media/name).read_bytes(),mime=mimetypes.guess_type(name)[0],name=name if name.endswith('.pdf') else None)
                if path=='/api/all': return self.response(self.store.all())
                if path=='/api/history': return self.response(self.store.history())
                if path=='/api/backup': return self.response(self.store.backup(),mime='application/zip',name='rodovid-backup.zip')
                if path=='/api/export/gedcom': return self.response(gedcom.export(self.store.all()).encode(),mime='application/octet-stream',name='rodovid.ged')
                if path=='/api/export/csv': return self.response(export_csv(self.store.all()).encode('utf-8-sig'),mime='text/csv; charset=utf-8',name='rodovid.csv')
                if path=='/api/search':
                    needle=normalized(q.get('q',[''])[0])
                    return self.response({k:[v for v in rows if needle in normalized(dumps(v))] for k,rows in self.store.all().items()})
                if len(parts)==2 and parts[0]=='api' and parts[1] in KINDS: return self.response(self.store.list(parts[1]))
                if len(parts)==3 and parts[0]=='api' and parts[1] in KINDS:
                    with self.store.connect() as c: return self.response(self.store.get(parts[1],int(parts[2]),c))
            elif method in ('POST','PUT'):
                v=self.body()
                if not isinstance(v,dict): raise Problem('Потрібен JSON-об’єкт')
                if path=='/api/attach': return self.response(self.store.attach(v.get('data',''),v.get('mime','')),201)
                if path=='/api/import/preview': return self.response(self.store.preview(v.get('data'),v.get('format'))[1])
                if path=='/api/import/apply': return self.response(self.store.import_data(v.get('data'),v.get('format'),v.get('digest'),v.get('allow_duplicates') is True),201)
                if len(parts)==4 and parts[0]=='api' and parts[1] in KINDS and parts[3]=='undo': return self.response(self.store.undo(parts[1],int(parts[2]),v.get('revision')))
                if len(parts)==2 and parts[0]=='api' and parts[1] in KINDS and method=='POST': return self.response(self.store.put(parts[1],v),201)
                if len(parts)==3 and parts[0]=='api' and parts[1] in KINDS and method=='PUT': return self.response(self.store.put(parts[1],v,int(parts[2])))
            raise Problem('Не знайдено',404)
        except Problem as ex: self.response({'error':str(ex)},ex.status)
        except (ValueError,TypeError,KeyError) as ex: self.response({'error':str(ex)},400)
        except Exception: self.response({'error':'Помилка сервера; дані не підтверджено збереженими'},500)
    def do_GET(self): self.dispatch('GET')
    def do_POST(self): self.dispatch('POST')
    def do_PUT(self): self.dispatch('PUT')
def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--data',default=str(ROOT/'data')); parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--trees',help='Local JSON registry of independent tree data directories')
    args=parser.parse_args(); server=Server(('127.0.0.1',args.port),Handler); configure_trees(server,args.data,args.trees)
    print(f'Родовід: http://127.0.0.1:{args.port}',flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
if __name__=='__main__': main()
