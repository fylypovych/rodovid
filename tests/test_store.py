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
    def test_tasks_link_validation_and_csv_roundtrip(self):
        p=self.person(); f=self.s.put('families',{'partner1':p['id']})
        src=self.s.put('sources',{'title':'book','total_frames':20})
        review=self.s.put('reviews',{'source_id':src['id'],'start':2,'end':6,'status':'recheck'})
        evidence=self.s.put('evidence',{'source_id':src['id'],'person_id':p['id'],'title':'record','status':'uncertain','frame':4})
        task=self.s.put('tasks',{'title':'verify','person_id':p['id'],'family_id':f['id'],'review_id':review['id'],'evidence_id':evidence['id'],'start':4,'end':4,'priority':'high'})
        self.assertEqual(task['source_id'],src['id'])
        self.assertEqual(task['status'],'todo')
        with self.assertRaises(Problem): self.s.put('tasks',{'title':'invalid','person_id':999})
        with self.assertRaises(Problem): self.s.put('tasks',{'title':'invalid','source_id':src['id'],'start':1,'end':21})
        other=self.s.put('sources',{'title':'other'})
        with self.assertRaises(Problem): self.s.put('tasks',{'title':'invalid','source_id':other['id'],'review_id':review['id']})
        task=self.s.put('tasks',dict(task,status='completed',result='checked'),task['id'])
        with self.s.connect() as c:self.assertEqual(self.s.get('tasks',task['id'],c)['result'],'checked')
        raw=export_csv(self.s.all())
        with tempfile.TemporaryDirectory() as d:
            dest=Store(d)
            preview=dest.preview(raw,'csv')[1]
            self.assertFalse(preview['warnings'])
            dest.import_data(raw,'csv',preview['digest'])
            all=dest.all(); t=all['tasks'][0]
            self.assertEqual(t['source_id'],all['sources'][0]['id'])
            self.assertEqual(t['person_id'],all['persons'][0]['id'])
            self.assertEqual(t['review_id'],all['reviews'][0]['id'])
            self.assertEqual(t['evidence_id'],all['evidence'][0]['id'])
            self.assertEqual(t['family_id'],all['families'][0]['id'])
            self.assertEqual(t['result'],'checked')
            self.assertEqual(t['status'],'completed')
if __name__=='__main__': unittest.main()
