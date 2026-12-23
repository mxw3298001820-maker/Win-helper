import os,sys,queue,time,threading,tempfile,shutil,subprocess
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox as msg,filedialog as fd
from tkinter.scrolledtext import ScrolledText
import engine as e
import project as p

DEMO="请修复 mean 函数，使它能计算非空列表的平均数。空列表要抛出 ValueError。保留函数签名。"
SAMPLE="""def mean(values):
    return sum(values)
"""
TEST="""import unittest
from stats_demo import mean

class TestMean(unittest.TestCase):
    def test_average(self):
        self.assertAlmostEqual(mean([2, 3, 7]), 4.0)
        self.assertAlmostEqual(mean([-2, 1]), -0.5)
    def test_empty(self):
        with self.assertRaises(ValueError):
            mean([])
"""
def btn(frame,text,func):
    b=ttk.Button(frame,text=text,command=func)
    b.pack(side="left",padx=(0,6))
    return b
def bar(root):
    r=ttk.Frame(root)
    r.pack(fill="x",pady=4)
    return r
def box(root,h):
    w=ScrolledText(root,height=h,width=60,font=("Consolas",11),wrap="char",relief="solid",borderwidth=1,padx=8,pady=6)
    w.pack(fill="both",expand=True,pady=4)
    return w
def show(w,t):
    w.delete("1.0","end")
    w.insert("1.0",t)
def example():
    d=Path(tempfile.mkdtemp(prefix="WinHelperDemo-",dir=Path.home()))
    (d/"stats_demo.py").write_text(SAMPLE,encoding="utf8")
    (d/"test_stats.py").write_text(TEST,encoding="utf8")
    return d

class UI:
    def __init__(self,win):
        self.win=win
        win.title("WinHelper 2   ·   Python 自动调试")
        win.geometry(f"860x{min(760,win.winfo_screenheight()-95)}")
        win.minsize(720,580)
        win.report_callback_exception=lambda _,v,t:msg.showerror("无法继续",str(v),parent=win)
        ttk.Style().configure(".",font=("Microsoft YaHei UI",10))
        outer=ttk.Frame(win,padding=15)
        outer.pack(fill="both",expand=True)
        ttk.Label(outer,text="Python 自动调试",font=("Microsoft YaHei UI",17,"bold"),foreground="#125b60").pack(anchor="w")
        ttk.Label(outer,text="每次修改一个模块，其他文件用于参考或测试。核对最终差异后才会写入原项目。").pack(anchor="w",pady=4)
        r=bar(outer)
        self.controls=[btn(r,"创建示例",self.demo),btn(r,"选择文件夹",self.choose)]
        btn(r,"打开文件夹",self.folder)
        btn(r,"检查环境",self.doctor)
        self.directory=tk.StringVar(value="请先创建示例，或选择一个 Python 项目目录")
        ttk.Label(outer,textvariable=self.directory,foreground="#125b60",wraplength=680).pack(anchor="w")
        fields=[]
        for title in ["目标文件","测试文件","其他模块"]:
            r=bar(outer)
            ttk.Label(r,text=title,width=10).pack(side="left")
            w=ttk.Entry(r)
            w.pack(side="left",fill="x",expand=True)
            fields.append(w)
            self.controls.append(btn(r,"浏览",lambda w=w:self.pick(w)))
        self.target,self.tests,self.refs=fields
        self.controls+=fields
        ttk.Label(outer,text="测试用 unittest，可留空。其他模块填同目录的 .py 文件名，用英文逗号分隔。").pack(anchor="w")
        ttk.Label(outer,text="本地任务    ·    用一句话描述期望行为，网页版任务请直接在 ChatGPT 中描述").pack(anchor="w",pady=(6,0))
        self.goal=box(outer,3)
        r=bar(outer)
        self.controls+=[btn(r,"本地自动调试",self.start),btn(r,"开启网页任务",self.web)]
        btn(r,"停止 / 关闭共享",self.stop)
        self.applybtn=btn(r,"查看差异并保存",self.apply)
        self.applybtn.config(state="disabled")
        self.status=tk.StringVar(value="本地模式需要 Ollama 和 Docker。网页模式需预先配置私有 MCP 连接。")
        ttk.Label(outer,textvariable=self.status,foreground="#125b60",wraplength=710).pack(anchor="w",pady=4)
        self.log=box(outer,5)
        self.q=queue.Queue()
        self.root=None
        self.cancel=None
        self.webid=None
        self.candidate=None
        self.seq=0
        self.report=0
        self.locked=False
        win.after(250,self.poll)
        win.protocol("WM_DELETE_WINDOW",self.close)
    def say(self,text):
        self.log.insert("end",text+"\n")
        self.log.see("end")
    def doctor(self):
        def query():
            lines=[]
            for name,args,expected in [("docker",[e.DOCKER_ENDPOINT,"image","inspect",e.IMAGE,"--format","{{.Os}}"],"linux"),
                                       ("ollama",["list"],e.MODEL)]:
                try:
                    exe=shutil.which(name)
                    if not exe:raise OSError("没有找到程序")
                    r=subprocess.run([exe,*args],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                     timeout=12,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                    hit=not r.returncode and expected in r.stdout.decode(errors="replace")
                    lines.append(name+("  已检测到 "+expected if hit else "  未就绪，请查看快速开始"))
                except Exception as err:lines.append(name+"  "+str(err))
            self.q.put((None,"log","\n".join(lines)))
        threading.Thread(target=query,daemon=True).start()
    def lock(self,b):
        self.locked=b
        for w in self.controls+[self.goal]:w.config(state="disabled" if b else "normal")
        self.applybtn.config(state="normal" if not b and self.candidate else "disabled")
    def setdir(self,d):
        self.root=d.resolve()
        self.directory.set(str(self.root))
        for w in (self.target,self.tests,self.refs):w.delete(0,"end")
        self.candidate=None
        self.lock(False)
    def choose(self):
        path=fd.askdirectory(mustexist=True)
        if path:self.setdir(Path(path))
    def folder(self):
        p.check(self.root,"请先选择文件夹")
        os.startfile(str(self.root))
    def demo(self):
        self.setdir(example())
        self.target.insert(0,"stats_demo.py")
        self.tests.insert(0,"test_stats.py")
        show(self.goal,DEMO)
        show(self.log,"示例已创建。原函数算出了总和。两项测试分别检查平均值及空列表。\n")
    def pick(self,w):
        p.check(self.root,"请先选择文件夹")
        names=fd.askopenfilenames(initialdir=str(self.root),filetypes=[("Python","*.py")])
        if names:
            p.check(all(Path(x).resolve().parent==self.root for x in names),"必须选同一目录的文件")
            p.check(w==self.refs or len(names)==1,"目标或测试只能选择一个文件")
            w.delete(0,"end")
            w.insert(0,",".join(Path(x).name for x in names))
    def load(self):
        p.check(self.root,"请先选择文件夹")
        self.job,self.original=e.prepare(self.root,self.target.get().strip(),self.tests.get().strip(),
                [x.strip() for x in self.refs.get().split(",") if x.strip()])
        self.basedir=self.root
        self.candidate=None
        self.seq+=1
        self.lock(False)
        show(self.log,"本次文件  "+", ".join(self.job["files"])+"\n")
    def start(self):
        goal=self.goal.get("1.0","end-1c")
        p.check(goal.strip(),"请输入任务")
        self.load()
        seq=self.seq
        job=self.job
        self.cancel=cancel=threading.Event()
        self.status.set("本地自动调试中，最多 4 轮")
        self.lock(True)
        def worker():
            try:
                value=e.automatic(job,goal,cancel,lambda s:self.q.put((seq,"log",s)))
                self.q.put((seq,"ok",value))
            except Exception as err:self.q.put((seq,"error",str(err)))
        threading.Thread(target=worker,daemon=True).start()
    def web(self):
        self.load()
        if not msg.askokcancel("仅限已配置的私有连接","本按钮不会自动连接 ChatGPT。需先按说明配置私有 MCP 服务和官方隧道。\n\n开放以下文件的快照 20 分钟。能使用该连接并获知编号的人可读取所选源码及测试输出，并提交隔离测试。请勿分享秘密或受限代码。\n\n"+", ".join(self.job["files"])):return
        self.webid=e.open_job(self.job)
        self.report=0
        self.lock(True)
        self.status.set("任务编号  "+self.webid+"    ·    20 分钟有效。完成后点「停止 / 关闭共享」再保存。")
        self.say("在已连接 WinHelper 的网页对话中输入一次：\n请读取任务 "+self.webid+"，修复问题并反复测试，最多 6 次。请加入你的具体要求。")
    def poll(self):
        while True:
            try:seq,kind,val=self.q.get_nowait()
            except queue.Empty:break
            if seq is not None and seq!=self.seq:continue
            if kind=="log":self.say(val)
            else:
                self.cancel=None
                if kind=="ok":
                    self.candidate=val
                    self.status.set("候选代码已生成，请检查差异后保存。")
                else:
                    self.say(val)
                    self.status.set("调试结束，未写入。请查看日志。")
                self.lock(False)
        if self.webid:
            try:
                folder,_=e.session(self.webid)
                path=folder/"result.json"
                if path.exists():
                    data=e.json.loads(path.read_text(encoding="utf8"))
                    if data["attempt"]>self.report:
                        self.report=data["attempt"]
                        self.say(f"网页测试第 {self.report} 次。退出码为 0 ？ {data['exit_zero']}\n"+data["output"])
                        if data["source"]:
                            self.candidate=data["source"]
                            self.say("已保留最近一次成功的候选。完成后关闭共享才能预览。")
            except (ValueError,OSError) as err:
                self.say(str(err))
                self.stop()
        self.win.after(350,self.poll)
    def stop(self):
        if self.cancel:
            self.cancel.set()
            self.cancel=None
        self.seq+=1
        e.close_job(self.webid)
        self.webid=None
        self.status.set("已停止。已发出的推理或测试可能稍后结束。未写入项目。")
        self.lock(False)
    def close(self):
        self.stop()
        self.win.destroy()
    def apply(self):
        p.check(self.candidate and not self.locked,"暂时没有候选代码")
        changes=e.changes(self.basedir,self.job,self.original,self.candidate)
        pnl=tk.Toplevel(self.win)
        pnl.title("保存前请检查所有改动，不自动在 Windows 上运行")
        pnl.geometry("740x520")
        r=bar(pnl)
        def commit():
            backup=p.apply(self.basedir,changes)
            self.say("已保存到 "+str(self.basedir)+"\n备份位置 "+str(backup))
            self.candidate=None
            self.status.set("已保存。请在本机运行前检查源码。")
            self.lock(False)
            pnl.destroy()
        btn(r,"返回",pnl.destroy)
        btn(r,"备份并保存",commit)
        view=box(pnl,12)
        show(view,str(self.basedir)+"\n"+p.preview(changes))
        view.config(state="disabled")
        pnl.transient(self.win)
        pnl.grab_set()
if __name__=="__main__":
    if os.name=="nt":
        import ctypes
        try:ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:pass
    win=tk.Tk()
    UI(win)
    win.mainloop()
