"""HTTP regression tests: project selection is request-scoped."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from app import Server, Handler, configure_trees

class MultiTreeTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name)
        config=root/'trees.json'
        config.write_text(json.dumps({'default':'main','trees':{
            'main':{'title':'Main','data':'main'},
            'other':{'title':'Other','data':'other'}}}))
        self.server=Server(('127.0.0.1',0),Handler)
        configure_trees(self.server,root/'unused',config)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base='http://127.0.0.1:'+str(self.server.server_port)

    def req(self,path,method='GET',body=None):
        data=json.dumps(body).encode() if body is not None else None
        with urlopen(Request(self.base+path,data=data,method=method,
                             headers={'Content-Type':'application/json'})) as r:
            return json.load(r) if r.headers.get_content_type()=='application/json' else r.read()

    def test_isolation(self):
        self.assertEqual(self.req('/api/trees'),{'default':'main','trees':[
            {'id':'main','title':'Main'},{'id':'other','title':'Other'}]})
        main=self.req('/api/persons','POST',{'name':'Main person'})
        other=self.req('/tree/other/api/persons','POST',{'name':'Other person'})
        self.assertEqual(main['id'],other['id'])
        self.assertEqual(self.req('/api/all')['persons'][0]['name'],'Main person')
        self.assertEqual(self.req('/tree/main/api/all')['persons'][0]['name'],'Main person')
        self.assertEqual(self.req('/tree/other/api/all')['persons'][0]['name'],'Other person')
        self.req('/tree/other/api/persons/1','PUT',{**other,'name':'Edited other'})
        self.assertEqual(self.req('/api/persons/1')['name'],'Main person')
        self.assertEqual(self.req('/tree/other/api/persons/1')['name'],'Edited other')
        self.assertEqual(len(self.req('/api/history')),1)
        self.assertEqual(len(self.req('/tree/other/api/history')),2)
        self.assertIn(b'Edited other',self.req('/tree/other/api/export/csv'))
        self.assertNotIn(b'Edited other',self.req('/api/export/csv'))
        attached=self.req('/tree/other/api/attach','POST',{'mime':'image/png','data':'iVBORw0KGgo='})
        self.assertEqual(self.req('/tree/other/attachments/'+attached['name']),b'\x89PNG\r\n\x1a\n')
        for path in ('/attachments/'+attached['name'],'/tree/missing/api/all','/tree/../api/all'):
            with self.assertRaises(HTTPError) as error:self.req(path)
            self.assertEqual(error.exception.code,404)
        self.assertIn(b'tree-selector',self.req('/tree/other/'))

if __name__=='__main__': unittest.main()
