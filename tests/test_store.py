import os,sys,tempfile,unittest,uuid
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
from app import Store,Problem,export_csv
import gedcom
class StoreTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.s=Store(self.temp.name)
    def tearDown(self): self.temp.cleanup()
    def person(self): return self.s.put('persons',{'name':uuid.uuid4().hex})
    def test_blank(self): self.assertTrue(all(not v for v in self.s.all().values()))
    def test_revision(self):
        p=self.person(); self.s.put('persons',p,p['id'])
        with self.assertRaises(Problem): self.s.put('persons',p,p['id'])
    def test_cycle(self):
        a,b=self.person(),self.person()
        self.s.put('families',{'partner1':a['id'],'children':[b['id']]})
        with self.assertRaises(Problem): self.s.put('families',{'partner1':b['id'],'children':[a['id']]})
    def test_roundtrip(self):
        a,b=self.person(),self.person()
        f=self.s.put('families',{'partner1':a['id'],'children':[b['id']]})
        source=self.s.put('sources',{'title':uuid.uuid4().hex,'total_frames':10})
        self.s.put('reviews',{'source_id':source['id'],'start':2,'end':6,'status':'reviewed'})
        self.s.put('evidence',{'source_id':source['id'],'person_id':a['id'],'family_id':f['id'],'title':uuid.uuid4().hex,'status':'confirmed'})
        for fmt,raw in [('csv',export_csv(self.s.all())),('gedcom',gedcom.export(self.s.all()))]:
            with tempfile.TemporaryDirectory() as d:
                s=Store(d); preview=s.preview(raw,fmt)[1]
                s.import_data(raw,fmt,preview['digest'])
                self.assertEqual(len(s.all()['persons']),2)
                self.assertEqual(len(s.all()['families']),1)
                self.assertEqual(len(s.all()['sources']),1)
                if fmt=='csv': self.assertEqual(s.all()['reviews'][0]['end'],6)
                with self.assertRaises(Problem): s.import_data(raw,fmt,preview['digest'],True)
    def test_negative_requires_target(self):
        source=self.s.put('sources',{'title':uuid.uuid4().hex})
        with self.assertRaises(Problem): self.s.put('reviews',{'source_id':source['id'],'start':1,'end':1,'status':'negative'})
if __name__=='__main__': unittest.main()
