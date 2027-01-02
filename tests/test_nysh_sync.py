import tempfile,unittest,sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]))
from nysh_sync import sync,serial,read_cards,Conflict
from app import Store
class SyncTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'testproject';self.root.mkdir()
        (self.root/'.nysh-project.json').write_text('{}')
        self.canon=self.root/'data'/'canonical'
        for k in ('persons','families','sources'):(self.canon/k).mkdir(parents=True)
        self.data=Path(self.temp.name)/'rodovid'
        self.p=self.canon/'persons'/'I0001.md'
        self.p.write_bytes(serial({'id':'I0001','sex':'M','private':True,'names':[{'form':'Test person','primary':True,'lang':'other'}],'facts':[],'spouse_families':[]},'original note'))
    def check(self):return sync(self.root,self.data)
    def test_roundtrip(self):
        self.check();s=Store(self.data);r=s.list('persons')[0];r['name']='Changed name';s.put('persons',r,r['id']);self.check()
        o,b,*_=read_cards(self.canon)[('persons','I0001')];self.assertEqual(o['names'][0]['form'],'Changed name')
        self.p.write_bytes(serial(o,'native note'));self.check();self.assertEqual(s.list('persons')[0]['notes'],'native note')
        self.assertEqual(self.check()['canonical_writes'],0)
    def test_conflict(self):
        self.check();s=Store(self.data);r=s.list('persons')[0];r['name']='Rodovid edit';s.put('persons',r,r['id'])
        o,b,*_=read_cards(self.canon)[('persons','I0001')];o['names'][0]['form']='native edit';self.p.write_bytes(serial(o,b))
        with self.assertRaises(Conflict):self.check()
        self.assertEqual(s.list('persons')[0]['name'],'Rodovid edit')
        self.assertIn(b'native edit',self.p.read_bytes())
    def test_new(self):
        self.check();s=Store(self.data);p=s.put('persons',{'name':'new person'})
        s.put('families',{'partner1':s.list('persons')[0]['id'],'children':[p['id']]})
        self.check();cards=read_cards(self.canon)
        self.assertEqual(len([x for x in cards if x[0]=='persons']),2)
        self.assertEqual(cards[('persons','I0002')][0]['parent_family'],'F0001')
        self.assertEqual(self.check()['updated'],0)
    def test_delete_stops(self):
        self.check();self.p.unlink()
        with self.assertRaises(Conflict):self.check()
    def test_cited_fact_preserved(self):
        (self.canon/'sources'/'S_1.md').write_bytes(serial({'id':'S_1','type':'archive','title':'Example'},'Evidence: title: Sample\nframe: 4\nstatus: confirmed\n\nReview: start: 3\nend: 4\nstatus: reviewed\ntarget: Example'))
        o,b,*_=read_cards(self.canon)[('persons','I0001')];o['facts']=[{'type':'birth','date':{'value':'1900','precision':'year','qualifier':'exact'},'status':'confirmed','citations':[{'source_id':'S_1'}]}];self.p.write_bytes(serial(o,b))
        self.check();s=Store(self.data);self.assertEqual(len(s.list('evidence')),2);self.assertEqual(len(s.list('reviews')),1);r=s.list('persons')[0];r['birth']='1901';s.put('persons',r,r['id'])
        with self.assertRaises(Conflict):self.check()
        self.assertEqual(read_cards(self.canon)[('persons','I0001')][0]['facts'],o['facts'])
    def test_tasks_sidecar_only(self):
        self.check();s=Store(self.data);before=self.p.read_bytes()
        t=s.put('tasks',{'title':'check','person_id':s.list('persons')[0]['id']})
        self.check()
        side=json.loads((self.root/'notes'/'rodovid_sync_records.json').read_text())
        self.assertEqual(side['records']['tasks'][0]['id'],t['id'])
        self.assertEqual(self.p.read_bytes(),before)
        self.assertEqual(self.check()['canonical_writes'],0)
if __name__=='__main__':unittest.main()
