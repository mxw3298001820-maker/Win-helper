"""Run with python -m unittest -v test_helper. No Windows input is generated."""
import json,os,sys,tempfile,unittest,codecs,ctypes
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import project as p, desktop as d, helper as h

class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.r=Path(t.name).resolve()
        self.back=self.r/"back"
    def plan(self,*edits):
        return p.plan(self.r,json.dumps({"edits":edits}))[0]
    def sample(self):
        ch,run=p.plan(self.r,h.pretty(h.EXAMPLE))
        self.assertIn("本地",p.preview(ch))
        p.apply(self.r,ch,self.back)
        return run
    def test_local(self):
        run=self.sample()
        proc=p.launch(self.r,Path(sys.executable),run)
        s=proc.communicate(timeout=10)[0].decode()
        self.assertEqual(proc.returncode,0)
        self.assertIn("本地 Python 运行成功",s)
        self.assertRaises(ValueError,self.sample)
    def test_gpu(self):
        ch,run=p.plan(self.r,h.pretty(h.GPU))
        p.apply(self.r,ch,self.back)
        proc=p.launch(self.r,sys.executable,run)
        data=proc.communicate(timeout=45)[0].decode()
        self.assertEqual(proc.returncode,0,data)
        self.assertTrue("未找到 PyTorch" in data or "CUDA 是否可用" in data)
    def test_stderr(self):
        (self.r/"b.py").write_text("raise ValueError('test traceback')")
        proc=p.launch(self.r,sys.executable,[str(self.r/"b.py")])
        self.assertIn(b"ValueError: test traceback",proc.communicate(timeout=10)[0])
        self.assertNotEqual(proc.returncode,0)
    def test_preview_backup(self):
        f=self.r/"a.py"
        old=codecs.BOM_UTF8+b"aaa\r\nbbb\r\n"
        f.write_bytes(old)
        ch=self.plan({"file":"a.py","old":"aaa\nbbb","new":"foo\nbar"})
        self.assertEqual(f.read_bytes(),old)
        backup=p.apply(self.r,ch,self.back)
        self.assertEqual((backup/"before"/"a.py").read_bytes(),old)
        self.assertEqual(f.read_bytes(),codecs.BOM_UTF8+b"foo\r\nbar\r\n")
    def test_no_blind_write(self):
        f=self.r/"a.py"
        f.write_text("aa")
        with self.assertRaises(ValueError):self.plan(dict(file="a.py",old="a",new="b"))
        ch=self.plan(dict(file="a.py",old="aa",new="b"))
        f.write_text("updated")
        self.assertRaises(ValueError,p.apply,self.r,ch,self.back)
        self.assertEqual(f.read_text(),"updated")
    def test_rollback(self):
        for x in "ab":(self.r/(x+".py")).write_text("old")
        ch=self.plan(*[dict(file=x+".py",old="old",new="new") for x in "ab"])
        put=p.put
        def fail(path,data):
            if path.name=="b.py":raise OSError("busy")
            put(path,data)
        with patch.object(p,"put",fail):
            self.assertRaises(RuntimeError,p.apply,self.r,ch,self.back)
        self.assertEqual((self.r/"a.py").read_text(),"old")
    def test_blocked_paths(self):
        for path in ["/a.py",r"C:\a.py","a/../b.py","a:b.py",".env","x.exe","CON.txt","../foo.py",".git/abc.py","files/x.py"]:
            with self.subTest(path=path):self.assertRaises(ValueError,p.path_for,self.r,path)
    def test_link(self):
        try:(self.r/"d").symlink_to(self.r,target_is_directory=True)
        except OSError:self.skipTest("symlink unavailable")
        self.assertRaises(ValueError,p.path_for,self.r,"d/x.py")
    def test_reject(self):
        for src in [{"run":{"file":"-c"}},{"shell":"abc"},{"edits":[]},{"run":{"file":"a.cmd"}}]:
            self.assertRaises(ValueError,p.plan,self.r,json.dumps(src))
    def test_bad_actions(self):
        for action in [{"click":0},{"click":True},{"click":2},{"command":"no"},{"text":"a\nb"},{"key":"Enter"},{"wait_ms":5000}]:
            self.assertRaises(ValueError,d.parse_actions,json.dumps([action]),[(1,2)])
    def test_input_sim(self):
        window=object.__new__(d.Window)
        window.target=(12,35,600,400)
        window.points=[(3,4)]
        events=[]
        def getpos(p):
            p._obj.x=13
            p._obj.y=24
            return True
        def mocksend(n,pair,size):
            events.append((pair[0].kind,pair[0].body.k.scan,pair[0].body.k.vk))
            self.assertEqual(n,2)
            return n
        window.u=SimpleNamespace(GetAsyncKeyState=lambda k:0,SetCursorPos=lambda x,y:(x,y)==(13,24),
            GetCursorPos=getpos,GetAncestor=lambda a,b:12,WindowFromPoint=lambda pt:12,SendInput=mocksend)
        window.geometry=lambda:(window.target,d.w.POINT(10,20))
        actions=d.parse_actions('[{"click":1},{"text":"甲A"},{"key":"Tab"}]',window.points)
        with patch.object(window,"wait",lambda t:None):
            window.play(actions)
            self.assertEqual(events,[(0,0,0),(1,ord("甲"),0),(1,65,0),(1,0,9)])
            window.u.GetAsyncKeyState=lambda k:32768 if k==27 else 0
            self.assertRaises(ValueError,window.play,actions)
            window.u.GetAsyncKeyState=lambda k:0
            window.geometry=lambda:((9,35,600,400),d.w.POINT(10,20))
            self.assertRaises(ValueError,window.play,actions)
            self.assertEqual(len(events),4)
    def test_prompt(self):
        template=h.TEMPLATE.splitlines()[1]
        (self.r/"main.py").write_text("唯一的原代码",encoding="utf8")
        ch,run=p.plan(self.r,template)
        self.assertEqual(len(ch),2)
        self.assertTrue(run[0].endswith("demo.py"))
if __name__=="__main__":unittest.main()
