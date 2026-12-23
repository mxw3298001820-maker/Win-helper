"""Developer checks on trusted fixtures. No real input events, network or credentials."""
import asyncio,io,json,os,subprocess,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from PIL import Image
import bridge as b,engine,panel,project as p,shared as s,start,window as w

class Checks(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d=Path(temp.name)
        for obj,key,value in [(s,"BASE",self.d/"private"/"sessions"),(Path,"home",lambda:self.d)]:
            mock=patch.object(obj,key,value)
            mock.start()
            self.addCleanup(mock.stop)
    def task(self):
        folder=panel.sample()
        job,raw=s.prepare(folder,"stats_demo.py","test_stats.py",["math_helpers.py"],[])
        return folder,job,raw,s.open_session("python",{"job":job})
    def picture(self):
        tid=s.open_session("window",dict(app="notepad.exe",frame_id="123",width=120,height=100))
        folder=s.location(tid)
        s.write(folder/"status.json",dict(state="available"))
        Image.new("RGB",(120,100),"white").save(folder/"approved.png")
        return tid,folder
    def test_paths(self):
        for name in ["../hi.py","C:/bad.py","/test.py","NUL.py","ok/.bad.py","usercustomize.py","etc.txt","a.py:b.py","com1.py","a\\b.py"]:
            with self.subTest(name=name),self.assertRaises(ValueError):s.prepare(self.d,name,"",[],[])
        with self.assertRaises(ValueError):s.location("../bad")
    def test_expiry(self):
        _,_,_,tid=self.task()
        s.tick(tid)
        os.utime(s.location(tid)/"live",(1,1))
        self.assertRaises(ValueError,b.view_python_task,tid)
        s.close(tid)
        self.assertRaises(ValueError,b.view_python_task,tid)
    def test_project(self):
        folder,job,raw,tid=self.task()
        # Only test the bundled example with a trusted local interpreter. Production always uses Docker.
        def trusted_fixture(job,cancel):
            with tempfile.TemporaryDirectory() as d:
                boot=engine.BOOT.replace("/tmp/task",Path(d,"task").as_posix())
                r=subprocess.run([sys.executable,"-I","-B","-X","utf8","-c",boot],
                      input=json.dumps(job).encode(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=10)
                return r.returncode==0,r.stdout.decode()
        fixed="from math_helpers import total\n\ndef mean(values):\n    if not values: raise ValueError('empty')\n    return total(values)/len(values)\n"
        with patch.object(engine,"test",trusted_fixture):
            baseline=b.test_python_project(tid,[])
            self.assertFalse(baseline["exit_zero"])
            self.assertIn("Ran 3 tests",baseline["output"])
            self.assertFalse(b.test_python_revision(tid,fixed)["exit_zero"])
            report=b.test_python_project(tid,[b.Edit(file="math_helpers.py",source="def total(values):\n    return sum(values)\n")])
            self.assertTrue(report["exit_zero"],report)
            self.assertIn("Ran 3 tests",report["output"])
            self.assertEqual(report["attempt"],3)
        staged=b.view_python_task(tid)["files"]
        s.close(tid)
        diff=s.make_changes(folder,job,raw,staged)
        self.assertEqual(len(diff),2)
        self.assertIn("math_helpers.py",p.preview(diff))
        backup=p.apply(folder,diff,self.d/"backup")
        self.assertEqual((backup/"before"/"stats_demo.py").read_bytes(),raw["stats_demo.py"])
        self.assertEqual((folder/"stats_demo.py").read_text(encoding="utf8"),fixed)
        self.assertRaises(ValueError,s.make_changes,folder,job,raw,staged)
    def test_new(self):
        job,raw=s.prepare(self.d,"new.py","",[],[])
        diff=s.make_changes(self.d,job,raw,{"new.py":"print('你好')\n"})
        p.apply(self.d,diff,self.d/"backup")
        self.assertEqual((self.d/"new.py").read_text(encoding="utf8"),"print('你好')\n")
    def test_restrictions(self):
        _,job,_,tid=self.task()
        self.assertRaises(ValueError,s.revise,job,{"test_stats.py":""})
        self.assertRaises(ValueError,s.revise,job,{"stats_demo.py":"x"*66000})
        self.assertRaises(ValueError,s.revise,job,{"extra.py":"x"})
        with patch.object(engine,"test",return_value=(True,"ok")):
            for _ in range(8):b.test_python_project(tid,[])
            self.assertRaises(ValueError,b.test_python_project,tid,[])
        self.assertRaises(ValueError,s.fetch,tid,"window")
    def test_isolation(self):
        args=engine.docker_cmd("docker","wh-sample")
        for expected in ["--cap-drop=ALL","--read-only","--network=none","--user=65534:65534","--memory=256m","--security-opt=no-new-privileges"]:
            self.assertIn(expected,args)
        for forbidden in ["-v","--mount","--privileged"]:self.assertNotIn(forbidden,args)
    def test_mcp(self):
        start.probe_mcp(sys.executable)
    def test_snapshot(self):
        tid,folder=self.picture()
        args=dict(task_id=tid)
        view=asyncio.run(b.service.call_tool("view_shared_window",args))
        self.assertEqual([x.type for x in view],["text","image"])
        act=[b.Action(op="text",text="你好")]
        self.assertRaises(ValueError,b.propose_window_actions,tid,"bad",act)
        self.assertEqual(b.propose_window_actions(tid,"123",act)["state"],"pending")
        self.assertTrue((folder/"proposal.json").exists())
        self.assertEqual(len(b.view_shared_window(tid)),1)
        self.assertRaises(ValueError,b.propose_window_actions,tid,"123",act)
        self.assertEqual(s.read(folder/"status.json")["state"],"available")
    def test_bad_actions(self):
        meta=dict(app="notepad.exe",width=120,height=100)
        for action in [dict(op="text",text="x\n"),dict(op="key",key="Enter"),dict(op="click",x=120,y=0),dict(op="shell"),dict(op="text",text="a"*181)]:
            self.assertRaises(ValueError,s.actions,meta,[action])
        self.assertRaises(ValueError,s.actions,meta,[dict(op="key",key="Tab")]*11)
        self.assertRaises(ValueError,s.actions,dict(meta,app="code.exe"),[dict(op="text",text="abc")])
    def test_reject(self):
        tid,folder=self.picture()
        b.propose_window_actions(tid,"123",[b.Action(op="click",x=3,y=4)])
        ui=panel.Panel.__new__(panel.Panel)
        ui.wid,ui.proposal,ui.inflight=tid,None,False
        for key in ["draw","buttons","r","tabs","windowtxt","steps","capturebtn","window","countdown"]:
            setattr(ui,key,Mock())
        ui.check_window()
        self.assertFalse((folder/"approved.png").exists())
        self.assertEqual(s.read(folder/"status.json")["state"],"pending")
        ui.reject()
        self.assertEqual(s.read(folder/"status.json")["state"],"denied")
        ui.countdown.assert_not_called()
        ui.window.perform.assert_not_called()
    def test_guards(self):
        t=w.Target.__new__(w.Target)
        t.identity=(33,1,240,200)
        t.app="notepad.exe"
        img=Image.new("RGB",(120,100),"white")
        t.wait=Mock()
        t.geometry=Mock(return_value=(t.identity,(0,0)))
        t.capture=Mock(return_value=img)
        t.send=Mock(return_value=2)
        t.pressed=Mock(return_value=0)
        actions=[dict(op="text",text="你好")]
        self.assertRaises(ValueError,t.perform,img,actions,lambda:True)
        t.pressed.return_value=0x8000
        self.assertRaises(ValueError,t.perform,img,actions,lambda:False)
        t.pressed.return_value=0
        self.assertRaises(ValueError,t.perform,Image.new("RGB",img.size),actions,lambda:False)
        t.geometry.return_value=((27,1,240,200),(0,0))
        self.assertRaises(ValueError,t.perform,img,actions,lambda:False)
        t.send.assert_not_called()
        t.geometry.return_value=(t.identity,(0,0))
        t.perform(img,actions,lambda:False)
        self.assertEqual(t.send.call_count,2)
        self.assertEqual(w.point(119,99,img.size,t.identity[2:]),(239,199))
        self.assertNotEqual(img.tobytes(),w.marked(img,[dict(op="click",x=15,y=15)]).tobytes())
    def test_secret(self):
        fake="sk-"+"fixture"*4
        args,env=start.launch_settings("tunnel_"+"a"*32,fake,self.d/"file")
        self.assertNotIn(fake," ".join(args))
        self.assertEqual(env["CONTROL_PLANE_API_KEY"],fake)
        self.assertTrue(start.check_entry("sk-...","key")[1])
        self.assertTrue(start.check_entry(fake,"id")[1])

if __name__=="__main__":unittest.main(verbosity=2)
