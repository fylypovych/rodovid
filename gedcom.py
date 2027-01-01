"""Small, conservative GEDCOM 5.5.1 reader/writer. Original file is retained."""
import re
from collections import defaultdict

def parse(text):
    roots=[]; stack=[]
    for no,line in enumerate(text.lstrip('\ufeff').splitlines(),1):
        if not line.strip(): continue
        m=re.fullmatch(r'(\d+)\s+(?:(@[^@]+@)\s+)?([A-Za-z0-9_]+)(?:\s+(.*))?',line)
        if not m: raise ValueError(f'Некоректний GEDCOM, рядок {no}')
        level=int(m[1]); node={'id':m[2],'tag':m[3].upper(),'value':m[4] or '', 'children':[]}
        if level>len(stack): raise ValueError(f'Некоректний рівень у рядку {no}')
        stack=stack[:level]
        (stack[-1]['children'] if stack else roots).append(node); stack.append(node)
    if not roots or roots[0]['tag']!='HEAD' or roots[-1]['tag']!='TRLR': raise ValueError('GEDCOM має містити HEAD і TRLR')
    def child(n,t): return next((x for x in n['children'] if x['tag']==t), {'value':'','children':[]})
    def content(n):
        v=n['value']
        for k in n['children']:
            if k['tag']=='CONT': v+='\n'+k['value']
            elif k['tag']=='CONC': v+=k['value']
        return v
    def val(n,t): return content(child(n,t))
    def event(n,t):
        x=child(n,t); return val(x,'DATE'),val(x,'PLAC')
    def notes(n):
        return '\n'.join(content(x) for x in n['children'] if x['tag']=='NOTE')
    persons=[]; families=[]; sources=[]; citations=[]
    for n in roots:
        x=n['id']
        if n['tag']=='INDI':
            name=val(n,'NAME').replace('/',' ').strip()
            b,bp=event(n,'BIRT'); d,dp=event(n,'DEAT')
            persons.append({'xref':x,'name':name,'aliases':[k['value'].replace('/',' ').strip() for k in n['children'] if k['tag']=='NAME'][1:], 'sex':val(n,'SEX'), 'birth':b,'birth_place':bp,'death':d,'death_place':dp,'notes':notes(n),'raw_name':val(n,'NAME')})
        elif n['tag']=='FAM':
            a,ap=event(n,'MARR')
            families.append({'xref':x,'partner1':val(n,'HUSB'),'partner2':val(n,'WIFE'),'children':[k['value'] for k in n['children'] if k['tag']=='CHIL'],'marriage':a,'marriage_place':ap,'notes':notes(n)})
        elif n['tag']=='SOUR':
            sources.append({'xref':x,'title':val(n,'TITL') or x,'notes':notes(n),'reference':val(n,'AUTH'),'url':''})
        if n['tag'] in ('INDI','FAM'):
            for k in n['children']:
                if k['tag']=='SOUR': citations.append({'owner':x,'source':k['value'],'page':val(k,'PAGE'),'notes':notes(k)})
                elif k['tag'] in ('BIRT','DEAT','MARR'):
                    for s in k['children']:
                        if s['tag']=='SOUR': citations.append({'owner':x,'source':s['value'],'page':val(s,'PAGE'),'notes':notes(s),'field':k['tag']})
    ids=[p['xref'] for p in persons+families+sources]
    if None in ids or len(ids)!=len(set(ids)): raise ValueError('Відсутні чи дубльовані ідентифікатори в GEDCOM')
    return {'persons':persons,'families':families,'sources':sources,'citations':citations}

def normalized_date(value):
    value=str(value or '').strip()
    m=re.fullmatch(r'(\d{1,2})[./](\d{1,2})[./](\d{4})',value)
    if m:
        day,month,year=map(int,m.groups())
        if 1<=day<=31 and 1<=month<=12:
            return f'{day} '+('JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split()[month-1])+f' {year}'
    return value

def export(data):
    lines=['0 HEAD','1 SOUR RODOVID','1 GEDC','2 VERS 5.5.1','2 FORM LINEAGE-LINKED','1 CHAR UTF-8']
    def emit(level,tag,value=''):
        chunks=str(value or '').replace('\r','').split('\n')
        lines.append(f'{level} {tag}'+(' '+chunks[0] if chunks[0] else ''))
        lines.extend(f'{level+1} CONT {s}' for s in chunks[1:])
    def event(level,tag,date,place):
        if date or place:
            emit(level,tag)
            if date: emit(level+1,'DATE',normalized_date(date))
            if place: emit(level+1,'PLAC',place)
    def xref(prefix,i): return f'@{prefix}{i}@'
    fam_by_person=defaultdict(list)
    for f in data['families']:
        for p in [f.get('partner1'),f.get('partner2')]:
            if p: fam_by_person[p].append(('FAMS',f['id']))
        for p in f.get('children',[]): fam_by_person[p].append(('FAMC',f['id']))
    evidence=defaultdict(list)
    for e in data['evidence']:
        for field in ('person_id','family_id'):
            if e.get(field): evidence[field,e[field]].append(e)
    source_ids={s['id'] for s in data['sources']}
    def sources_for(field,i):
        for e in evidence[field,i]:
            if e.get('source_id') not in source_ids: continue
            emit(1,'SOUR',xref('S',e['source_id']))
            emit(2,'PAGE',e.get('locator') or ('Кадр '+str(e['frame']) if e.get('frame') else ''))
            if e.get('url'): emit(2,'NOTE',e['url'])
    for p in data['persons']:
        lines.append(f"0 {xref('I',p['id'])} INDI")
        emit(1,'NAME',p.get('raw_name') or p.get('name'))
        for a in p.get('aliases',[]): emit(1,'NAME',a)
        if p.get('sex'): emit(1,'SEX',p['sex'])
        event(1,'BIRT',p.get('birth'),p.get('birth_place'))
        event(1,'DEAT',p.get('death'),p.get('death_place'))
        if p.get('notes'): emit(1,'NOTE',p['notes'])
        for t,i in fam_by_person[p['id']]: emit(1,t,xref('F',i))
        sources_for('person_id',p['id'])
    for f in data['families']:
        lines.append(f"0 {xref('F',f['id'])} FAM")
        p1=f.get('partner1'); p2=f.get('partner2')
        if p1: emit(1,'HUSB',xref('I',p1))
        if p2: emit(1,'WIFE',xref('I',p2))
        for p in f.get('children',[]): emit(1,'CHIL',xref('I',p))
        event(1,'MARR',f.get('marriage'),f.get('marriage_place'))
        if f.get('notes'): emit(1,'NOTE',f['notes'])
        sources_for('family_id',f['id'])
    for s in data['sources']:
        lines.append(f"0 {xref('S',s['id'])} SOUR"); emit(1,'TITL',s['title'])
        if s.get('reference'): emit(1,'AUTH',s['reference'])
        if s.get('url'): emit(1,'NOTE',s['url'])
    lines.append('0 TRLR')
    return '\r\n'.join(lines)+'\r\n'
