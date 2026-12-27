import io,os,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'fnos/app/server'))
import enhancements as ext,journal,transfer

class Features(unittest.TestCase):
    def setUp(self):
        old=os.getcwd()
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir,old)
        os.chdir(tmp.name)
        Path('data').mkdir()
        Path('docs').mkdir()
        self.root=Path('docs').resolve()
        os.chdir('data')
        self.state=dict(root=str(self.root),permission='workspace-write',history=True,model='demo',key='private')
        journal.setup([])

    def test_branch(self):
        with journal.conn() as c:
            for n in ['first','next']:
                journal.add(c,dict(source='chat-a',q=n,result='ok',root=str(self.root),at=1))
        src=ext.branch(self.state,'chat-a',1)
        self.assertIn('first',ext.prior(dict(source=src)))
        self.assertNotIn('next',ext.prior(dict(source=src)))

    def test_migrate(self):
        self.test_branch()
        self.state['desk']={'a':dict(root=str(self.root),kind='timer',enabled=True,title='ok',text='test',clock='21:00',day=-1)}
        data=transfer.export(self.state)
        self.assertNotIn('private',str(data))
        result=transfer.restore(self.state,self.state.update,data,['demo'])
        self.assertEqual(result['threads'],2)
        self.assertFalse(list(self.state['desk'].values())[-1]['enabled'])
        with self.assertRaises(ValueError):transfer.restore(self.state,self.state.update,data,['demo'])

    def test_stream(self):
        class Handler:
            wfile=io.BytesIO()
            def send_response(self,*args):pass
            send_header=end_headers=send_response
        ext.events(Handler(),dict(done=True,result='done',_bot='private'),lambda:True)
        self.assertNotIn(b'private',Handler.wfile.getvalue())
        self.assertIn(b'data:',Handler.wfile.getvalue())

    def test_queue(self):
        a=dict(source='a',phase='queued',done=False,paused=True)
        b=dict(a,paused=False)
        c=dict(b,source='b')
        jobs=dict(a=a,b=b,c=c)
        self.assertFalse(ext.eligible(b,jobs))
        self.assertTrue(ext.eligible(c,jobs))
        b['_rank']=-1
        self.assertTrue(ext.eligible(b,jobs))

    def test_undo_conflict(self):
        job=dict(source='chat-a',remember=True,tools={'files':True},root=str(self.root))
        path=self.root/'a'
        path.write_text('old')
        ext.capture(job,'write',dict(file_path='a',content='new'))
        path.write_text('new')
        key=ext.finish_edits(job)[0]['key']
        path.write_text('concurrent')
        with self.assertRaises(ValueError):ext.undo(self.state,key)
        self.assertEqual(path.read_text(),'concurrent')
        path.write_text('new')
        ext.undo(self.state,key)
        self.assertEqual(path.read_text(),'old')
