import os,sys,ctypes,json,queue,threading,subprocess,codecs
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox as msg, filedialog as fd
from tkinter.scrolledtext import ScrolledText
import project as pr
from desktop import Window,parse_actions

TEMPLATE="""我在 Windows 本地使用 WinHelper。请按以下格式只回复可直接复制的 JSON，不要 Markdown。只处理我明确指定的文件。缺源文件先向我要内容，不要猜原文。
{"edits":[{"file":"demo.py","create":"print(42)\\n"},{"file":"main.py","old":"唯一的原代码","new":"新代码"}],"run":{"file":"demo.py","args":[]}}
按需删去无关的演示项。edits 和 run 均可省略一个。create 仅限新文件，old 必须非空且精确匹配一次。相对路径用 /，文件夹应已存在，UTF-8。不允许删除、命令行或安装依赖。run 只接受项目内的 Python 脚本及字符串参数，运行前我会单独确认。不要读取凭据或联网。
我的任务是："""
MACRO="""请把我的操作写成一个 JSON 数组，只返回 JSON。示例 [{"click":1},{"text":"测试"},{"key":"Tab"},{"wait_ms":500}]。click 只接受我手动标记过的点位编号（从 1 起），不能猜坐标。text 只接受 1 到 240 个可打印字符。key 只接受 Tab、Left、Up、Right、Down、Home、End。wait_ms 范围 50 到 3000。最多 30 步，只在同一个可见窗口执行，不提交、发送、付款、删除或操作终端。点位及任务如下："""
EXAMPLE={"edits":[{"file":"hello_local.py","create":'import sys\nprint("本地 Python 运行成功！")\nprint(sys.executable)\n'}],
         "run":{"file":"hello_local.py","args":[]}}
GPU={"edits":[{"file":"check_gpu_local.py","create":'import sys\nprint("解释器", sys.executable)\nprint("Python", sys.version.split()[0])\ntry:\n    import torch\nexcept ModuleNotFoundError as exc:\n    if exc.name != "torch":\n        raise\n    print("当前环境未找到 PyTorch，请检查解释器路径。")\nelse:\n    print("PyTorch", torch.__version__)\n    print("PyTorch 编译时使用的 CUDA", torch.version.cuda)\n    available = torch.cuda.is_available()\n    print("CUDA 是否可用", available)\n    if available:\n        for i in range(torch.cuda.device_count()):\n            device = torch.cuda.get_device_properties(i)\n            print(f"设备 {i}  {device.name}  总显存 {device.total_memory / 1024**3:.2f} GiB")\n'}], "run":{"file":"check_gpu_local.py"}}
def write(w,s):
    w.delete("1.0","end")
    w.insert("1.0",s)
def content(w):
    return w.get("1.0","end-1c")
def row(parent):
    r=ttk.Frame(parent)
    r.pack(fill="x",pady=4)
    return r
def button(r,title,func):
    b=ttk.Button(r,text=title,command=func)
    b.pack(side="left",padx=(0,6))
    return b
def label(r,t):
    ttk.Label(r,text=t,wraplength=740,justify="left").pack(side="left")
def editor(parent,h,expand=False):
    w=ScrolledText(parent,font=("Consolas",11),height=h,width=50,wrap="char",undo=True,
                   padx=10,pady=7,relief="solid",borderwidth=1,foreground="#17334b")
    w.pack(fill="both",expand=expand,pady=3)
    return w
def pretty(obj):
    return json.dumps(obj,ensure_ascii=False,indent=2)

class App:
    def __init__(self,win):
        self.win=win
        win.title("本地助手  |  WinHelper")
        win.geometry(f"{min(900,win.winfo_screenwidth()-40)}x{min(730,win.winfo_screenheight()-100)}")
        win.minsize(730,570)
        win.report_callback_exception=lambda typ,e,tb:msg.showerror("操作未完成",str(e),parent=win)
        style=ttk.Style()
        if "vista" in style.theme_names():style.theme_use("vista")
        style.configure(".",font=("Microsoft YaHei UI",10))
        outer=ttk.Frame(win,padding=14)
        outer.pack(fill="both",expand=True)
        ttk.Label(outer,text="本地助手",font=("Microsoft YaHei UI",16,"bold"),foreground="#075d62").pack(anchor="w")
        book=ttk.Notebook(outer)
        book.pack(fill="both",expand=True,pady=7)
        a=ttk.Frame(book,padding=10)
        b=ttk.Frame(book,padding=10)
        book.add(a,text="  代码与运行  ")
        book.add(b,text="  桌面操作  ")
        self.status=tk.StringVar(value="本工具不会自动上传。只运行你读过且信任的代码。")
        ttk.Label(outer,textvariable=self.status,foreground="#075d62",wraplength=770).pack(anchor="w")
        self.path=None
        self.proc=None
        self.timer=None
        self.q=queue.Queue(maxsize=120)
        self.playing=False
        self.python=Path(sys.executable)
        self.backup=None
        r=row(a)
        button(r,"选择项目",self.choose)
        self.pathlabel=ttk.Label(r,text="首次建议选一个空文件夹")
        self.pathlabel.pack(side="left")
        r=row(a)
        button(r,"选择 Python",self.interpreter)
        self.pyl=ttk.Label(r,text=str(self.python))
        self.pyl.pack(side="left")
        r=row(a)
        button(r,"复制提问模板",lambda:self.copy(TEMPLATE))
        button(r,"载入示例",lambda:write(self.source,pretty(EXAMPLE)))
        button(r,"显卡示例",lambda:write(self.source,pretty(GPU)))
        button(r,"粘贴任务",lambda:write(self.source,win.clipboard_get()))
        button(r,"预览任务",self.review)
        button(r,"最近备份",self.showbackup)
        self.source=editor(a,4,True)
        r=row(a)
        label(r,"运行输出与记录     ")
        button(r,"复制日志",lambda:self.copy(content(self.log)))
        button(r,"清空日志",lambda:write(self.log,""))
        button(r,"停止脚本",self.stop)
        self.log=editor(a,3,True)
        self.append("先选项目，点击「载入示例」→「预览任务」。\n实际使用时，先把提问模板发给网页版，再粘贴它返回的 JSON。\n")
        label(row(b),"① 先打开空白记事本。点「采集点位」后，4 秒内切换到记事本，把鼠标停在编辑区。")
        label(row(b),"② 回到这里，载入示例并预览。确认后，4 秒内切回同一窗口，松开按键。按住 Esc 停止。")
        r=row(b)
        button(r,"采集点位",lambda:self.countdown("采集",self.capture))
        button(r,"清空定位",self.reset)
        button(r,"复制提问模板",lambda:self.copy(MACRO))
        button(r,"载入示例",lambda:write(self.actions,pretty([{"click":1},{"text":"本地输入测试 123"}])))
        self.points=ttk.Label(b,text="尚未定位",wraplength=680,foreground="#075d62")
        self.points.pack(anchor="w",pady=5)
        self.actions=editor(b,8,True)
        r=row(b)
        button(r,"粘贴动作",lambda:write(self.actions,win.clipboard_get()))
        button(r,"预览并确认",self.play)
        button(r,"取消倒计时",self.cancel)
        label(row(b),"请勿用于终端、支付、密码或发送按钮。窗口内布局变化仍可能导致误点。动作无法自动撤销。")
        self.window=None
        win.protocol("WM_DELETE_WINDOW",self.close)
        win.after(100,self.poll)
    def choose(self):
        d=fd.askdirectory(mustexist=True)
        if d:
            self.path=Path(d).resolve()
            self.pathlabel.config(text=str(self.path))
            self.backup=None
    def interpreter(self):
        p=fd.askopenfilename(title="选择可信的 Python 解释器",filetypes=[("Python","python.exe python3.exe")])
        if p:
            self.python=Path(p)
            self.pyl.config(text=p)
    def showbackup(self):
        pr.check(self.backup,"本项目还没有备份。过往备份保存在用户目录的 WinHelperBackups 中。")
        os.startfile(str(self.backup))
    def append(self,s):
        self.log.insert("end",s)
        if int(self.log.index("end-1c").split(".")[0])>4000:
            self.log.delete("1.0","1000.0")
        if self.log.compare("end-1c",">","1.0+400000c"):
            self.log.delete("1.0","1.0+100000c")
        self.log.see("end")
    def copy(self,s):
        self.win.clipboard_clear()
        self.win.clipboard_append(s)
        self.status.set("已复制。发给网页前，请去掉个人路径、令牌及敏感数据。")
    def confirm(self,title,body,action):
        top=tk.Toplevel(self.win)
        top.title(title)
        top.geometry("780x540")
        top.transient(self.win)
        ok=[]
        r=row(top)
        button(r,"取消",top.destroy)
        button(r,action,lambda:(ok.append(True),top.destroy()))
        v=editor(top,12,True)
        write(v,body)
        v.tag_configure("add",foreground="#086e50")
        v.tag_configure("remove",foreground="#ac3025")
        for i,line in enumerate(body.splitlines(),1):
            if line.startswith(("+","-")):
                v.tag_add("add" if line.startswith("+") else "remove",f"{i}.0",f"{i}.end")
        v.config(state="disabled")
        top.bind("<Escape>",lambda e:top.destroy())
        top.grab_set()
        self.win.wait_window(top)
        return bool(ok)
    def review(self):
        pr.check(self.path and not self.proc and not self.timer and not self.playing,"请先选项目，并等待其他任务结束")
        changes,run=pr.plan(self.path,content(self.source))
        intro=f"项目  {self.path}\n"
        if run:
            intro+="待单独确认的运行项  "+subprocess.list2cmdline([str(self.python),*run])+"\n"
        if changes:
            if not self.confirm("检查文件差异",intro+"\n"+pr.preview(changes),"备份并写入"):return
            self.backup=pr.apply(self.path,changes)
            self.append(f"\n已写入 {len(changes)} 个文件。备份目录  {self.backup}\n")
            self.status.set("文件已写入。取消脚本运行不会撤销写入。")
        if run:
            script=pr.readfile(Path(run[0]))
            body=("脚本以你的 Windows 用户权限运行，可以读写其他目录及联网。\n请检查脚本以及它导入的代码。停止只能终止主进程。\n\n"
                  +intro+"\n"+script.decode("utf-8-sig"))
            if not self.confirm("运行前检查代码",body,"信任并运行"):return
            pr.check(pr.readfile(pr.path_for(self.path,str(Path(run[0]).relative_to(self.path))))==script,"脚本已变化，请重新检查")
            self.proc=pr.launch(self.path,self.python,run)
            self.status.set("脚本运行中")
            self.append("\n> "+subprocess.list2cmdline([str(self.python),*run])+"\n")
            threading.Thread(target=self.stream,args=(self.proc,),daemon=True).start()
    def stream(self,p):
        decode=codecs.getincrementaldecoder("utf8")("replace")
        with p.stdout:
            while True:
                data=p.stdout.read1(16384)
                if not data:break
                self.q.put(decode.decode(data))
        self.q.put(decode.decode(b"",final=True))
        self.q.put(p.wait())
    def poll(self):
        for _ in range(15):
            try:v=self.q.get_nowait()
            except queue.Empty:break
            if type(v) is tuple:
                self.playing=False
                self.status.set(v[0])
            elif type(v) is int:
                self.proc=None
                self.append(f"\n退出码 {v}\n")
                self.status.set("脚本执行结束" if not v else "运行未成功，可复制日志排查")
            else:self.append(v.replace("\0","�"))
        self.win.after(90,self.poll)
    def stop(self):
        if self.proc and self.proc.poll() is None:self.proc.terminate()
    def close(self):
        pr.check(not self.playing,"请按住 Esc 停止桌面动作后再关闭")
        if self.proc:
            if not msg.askyesno("退出","同时停止 Python 主进程？"):return
            self.stop()
        self.win.destroy()
    def reset(self):
        self.cancel()
        self.window=None
        self.points.config(text="尚未定位")
        write(self.actions,"")
    def cancel(self):
        pr.check(not self.playing,"请按住 Esc 停止桌面动作")
        if self.timer:self.win.after_cancel(self.timer)
        self.timer=None
        self.status.set("倒计时已取消")
    def countdown(self,title,fn):
        pr.check(not self.timer and not self.proc and not self.playing,"请先等待当前任务结束")
        if not self.window:self.window=Window()
        def tick(n):
            self.timer=None
            if self.window.u.GetAsyncKeyState(27)&0x8000:
                self.cancel()
            elif n:
                self.status.set(f"{title}倒计时 {n/10:.1f} 秒，请切换到目标窗口。按住 Esc 停止。")
                self.timer=self.win.after(100,lambda:tick(n-1))
            else:
                self.status.set("操作未完成，请检查窗口和动作")
                fn()
        tick(40)
    def capture(self):
        self.window.capture()
        self.points.config(text=self.window.title+"    "+"   ".join(f"#{i} {pt}" for i,pt in enumerate(self.window.points,1)))
        self.status.set("点位已记录，可继续采集同一窗口中的其他位置。")
    def play(self):
        pr.check(self.window and self.window.target and not self.timer and not self.proc and not self.playing,"请先完成定位并等待其他任务结束")
        seq=parse_actions(content(self.actions),self.window.points)
        if self.confirm("确认目标窗口与动作",self.points.cget("text")+"\n\n"+pretty(seq),"4 秒后执行"):
            def execute():
                self.playing=True
                self.status.set("执行中，按住 Esc 停止。")
                def worker():
                    try:
                        self.window.play(seq)
                        result="已发出输入，请在目标窗口核对结果。"
                    except Exception as e:
                        result="已中止。"+str(e)
                    self.q.put((result,))
                threading.Thread(target=worker,daemon=True).start()
            self.countdown("执行",execute)

if __name__=="__main__":
    if os.name=="nt":
        try:ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:pass
    root=tk.Tk()
    App(root)
    root.mainloop()
