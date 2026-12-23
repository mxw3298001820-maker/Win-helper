"""Tests use fixed, trusted fixtures. The product has no fallback to unsandboxed execution."""
import json,unittest,sys,subprocess,tempfile,threading,os
from pathlib import Path
from unittest.mock import patch
import engine as e
import app
FIX="def mean(values):\n    if not values: raise ValueError()\n    return sum(values)/len(values)\n"
class Auto(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.c=threading.Event()
        (self.root/"stats_demo.py").write_text(app.SAMPLE)
        (self.root/"test_stats.py").write_text(app.TEST)
        self.job,self.orig=e.prepare(self.root,"stats_demo.py","test_stats.py")
        self.local=patch.object(e,"STATE",self.root/"sessions")
        self.local.start()
        self.addCleanup(self.local.stop)
    def fixture(self,job,cancel):
        self.assertIn(job["files"]["stats_demo.py"],(app.SAMPLE,FIX))
        self.assertEqual(job["files"]["test_stats.py"],app.TEST)
        with tempfile.TemporaryDirectory() as d:
            boot=e.BOOT.replace("/tmp/task",Path(d,"task").as_posix())
            res=subprocess.run([sys.executable,"-I","-B","-u","-X","utf8","-c",boot],
                  input=json.dumps(job).encode(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=8)
            return res.returncode==0,res.stdout.decode()
    def test_original_and_fix(self):
        ok,out=self.fixture(self.job,self.c)
        self.assertFalse(ok)
        self.assertIn("AssertionError",out)
        job=dict(self.job,files={**self.job["files"],"stats_demo.py":FIX})
        ok,out=self.fixture(job,self.c)
        self.assertTrue(ok,out)
        self.assertIn("Ran 2 tests",out)
    def test_repair(self):
        feedback=[]
        def gen(job,goal,source,error,stop):
            feedback.append(error)
            return app.SAMPLE if len(feedback)==1 else FIX
        result=e.automatic(self.job,app.DEMO,self.c,lambda s:None,gen,self.fixture)
        self.assertEqual(result,FIX)
        self.assertEqual(len(feedback),2)
        self.assertIn("AssertionError",feedback[-1])
        self.assertEqual((self.root/"stats_demo.py").read_bytes(),self.orig)
        diff=e.changes(self.root,self.job,self.orig,result)
        backup=app.p.apply(self.root,diff,self.root/"backups")
        self.assertEqual((backup/"before"/"stats_demo.py").read_bytes(),self.orig)
    def test_cancel(self):
        self.c.set()
        with self.assertRaisesRegex(ValueError,"停止"):
            e.automatic(self.job,app.DEMO,self.c,print,lambda *a:FIX,lambda *a:(False,""))
    def test_cap(self):
        attempts=[]
        def gen(*args):
            attempts.append(True)
            return FIX
        with self.assertRaisesRegex(ValueError,"4 轮"):
            e.automatic(self.job,"test",self.c,lambda _:None,gen,lambda *a:(False,"failed"))
        self.assertEqual(len(attempts),4)
    def test_path(self):
        for x in ["../file.py","a.b","NUL.py","dir/ok.py","a.b.py","C:\\file.py"]:
            self.assertRaises(ValueError,e.valid_name,x)
    def test_moved_source(self):
        (self.root/"stats_demo.py").write_text("changed")
        self.assertRaises(ValueError,e.changes,self.root,self.job,self.orig,FIX)
    def test_moved_tests(self):
        (self.root/"test_stats.py").write_text("changed")
        self.assertRaises(ValueError,e.changes,self.root,self.job,self.orig,FIX)
    def test_creation(self):
        job,raw=e.prepare(self.root,"new_file.py","")
        self.assertIsNone(raw)
        diff=e.changes(self.root,job,raw,"print(123)")
        self.assertIsNone(next(iter(diff.values()))[0])
    def test_restricted_launch(self):
        cmd=e.docker_cmd("docker","fixture")
        for flag in ["--network=none","--read-only","--cap-drop=ALL","--user=65534:65534","--pull=never","--rm"]:
            self.assertIn(flag,cmd)
        for flag in ["--privileged","-v","--mount","--net=host"]:self.assertNotIn(flag,cmd)
        with patch.object(e.shutil,"which",return_value=None):
            self.assertRaises(ValueError,e.test,self.job,self.c)
    def test_model_interface(self):
        with patch.object(e.http.client,"HTTPConnection") as api:
            response=api.return_value.getresponse.return_value
            response.status=200
            response.read.return_value=json.dumps({"response":json.dumps({"source":FIX})}).encode()
            self.assertEqual(e.local_model(self.job,app.DEMO,app.SAMPLE,"bad result",self.c),FIX)
            self.assertEqual(api.call_args.args[0],"127.0.0.1")
            self.assertIn("bad result",json.loads(api.return_value.request.call_args.args[2])["prompt"])
    def test_sessions(self):
        key=e.open_job(self.job)
        self.assertEqual(e.session(key)[1],self.job)
        self.assertRaises(ValueError,e.session,"../"+key)
        with patch.object(e.time,"time",return_value=1e11):
            self.assertRaises(ValueError,e.session,key)
        e.close_job(key)
        self.assertRaises(ValueError,e.session,key)
    def test_mcp(self):
        try:import bridge
        except ImportError:self.skipTest("optional mcp package missing")
        key=e.open_job(self.job)
        path,_=e.session(key)
        self.assertEqual(bridge.view_python_task(key),self.job)
        with patch.object(e,"test",self.fixture):
            self.assertFalse(bridge.test_python_revision(key,app.SAMPLE)["exit_zero"])
            self.assertTrue(bridge.test_python_revision(key,FIX)["exit_zero"])
            self.assertEqual(json.loads((path/"result.json").read_text(encoding="utf8"))["source"],FIX)
            self.assertEqual((self.root/"stats_demo.py").read_bytes(),self.orig)
            (path/"count").write_text("6")
            self.assertRaises(ValueError,bridge.test_python_revision,key,FIX)
        e.close_job(key)
        self.assertRaises(ValueError,bridge.view_python_task,key)
if __name__=="__main__":unittest.main()
