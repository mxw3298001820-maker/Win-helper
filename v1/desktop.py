"""Explicit, single-window foreground macros. No listener or background service."""
import ctypes as c
from ctypes import wintypes as w
import os, time, json
from project import check

KEYS={"Tab":9,"Left":37,"Up":38,"Right":39,"Down":40,"Home":36,"End":35}
class Mouse(c.Structure):
    _fields_=[("x",w.LONG),("y",w.LONG),("data",w.DWORD),("flags",w.DWORD),
              ("time",w.DWORD),("extra",c.c_size_t)]
class Keyboard(c.Structure):
    _fields_=[("vk",w.WORD),("scan",w.WORD),("flags",w.DWORD),("time",w.DWORD),("extra",c.c_size_t)]
class Body(c.Union):
    _fields_=[("m",Mouse),("k",Keyboard)]
class Input(c.Structure):
    _fields_=[("kind",w.DWORD),("body",Body)]

def parse_actions(src,points):
    obj=json.loads(src)
    check(isinstance(obj,list) and 1<=len(obj)<=30,"每次执行 1 到 30 步")
    for item in obj:
        check(type(item) is dict and len(item)==1,"每一步只能有一个动作")
        k,x=next(iter(item.items()))
        if k=="click":
            check(type(x) is int and 1<=x<=len(points),"只能点击你已采集的点位编号")
        elif k=="text":
            check(type(x) is str and 0<len(x)<=240 and x.isprintable(),"只允许 1 到 240 个可打印字符，不允许换行")
        elif k=="key":
            check(type(x) is str and x in KEYS,"只允许 Tab、方向键、Home、End")
        elif k=="wait_ms":
            check(type(x) is int and 50<=x<=3000,"等待时间限 50 到 3000 毫秒")
        else:
            raise ValueError("未知动作 "+str(k))
    return obj

class Window:
    def __init__(self):
        check(os.name=="nt","桌面操作需要 Windows")
        self.u=u=c.WinDLL("user32",use_last_error=True)
        for name,out,args in [
            ("GetForegroundWindow",w.HWND,[]),("WindowFromPoint",w.HWND,[w.POINT]),
            ("GetAncestor",w.HWND,[w.HWND,w.UINT]),("GetWindowTextW",c.c_int,[w.HWND,w.LPWSTR,c.c_int]),
            ("GetWindowThreadProcessId",w.DWORD,[w.HWND,c.POINTER(w.DWORD)]),
            ("GetCursorPos",w.BOOL,[c.POINTER(w.POINT)]),("SetCursorPos",w.BOOL,[c.c_int,c.c_int]),
            ("GetClientRect",w.BOOL,[w.HWND,c.POINTER(w.RECT)]),
            ("ClientToScreen",w.BOOL,[w.HWND,c.POINTER(w.POINT)]),
            ("GetAsyncKeyState",c.c_short,[c.c_int]),
            ("SendInput",w.UINT,[w.UINT,c.POINTER(Input),c.c_int])]:
            f=getattr(u,name)
            f.restype=out
            f.argtypes=args
        check(c.sizeof(Input)==(40 if c.sizeof(c.c_void_p)==8 else 28),"不支持的输入结构")
        self.target=None
        self.points=[]
        self.title=""
    def geometry(self):
        u=self.u
        h=u.GetForegroundWindow()
        pid=w.DWORD()
        pt=w.POINT()
        r=w.RECT()
        check(h and u.GetWindowThreadProcessId(h,c.byref(pid)) and pid.value!=os.getpid(),
              "请先切换到目标窗口，不能选择助手自身")
        check(u.GetClientRect(h,c.byref(r)) and u.ClientToScreen(h,c.byref(pt)), "无法读取窗口范围")
        return (h,pid.value,r.right,r.bottom),pt
    def capture(self):
        target,origin=self.geometry()
        check(not self.target or target==self.target,"目标窗口或大小已变，请清空后重新定位")
        pos=w.POINT()
        check(self.u.GetCursorPos(c.byref(pos)) and self.u.GetAncestor(self.u.WindowFromPoint(pos),2)==target[0],
              "鼠标必须放在目标窗口内")
        x,y=pos.x-origin.x,pos.y-origin.y
        check(0<=x<target[2] and 0<=y<target[3],"请放在内容区，避开标题栏")
        title=c.create_unicode_buffer(300)
        self.u.GetWindowTextW(target[0],title,300)
        self.title=title.value or "未命名窗口"
        self.target=target
        self.points.append((x,y))
    def guard(self):
        check(not any(self.u.GetAsyncKeyState(v)&0x8000 for v in (27,16,17,18,91,92,1,2)),
              "已停止。检测到 Esc、修饰键或鼠标按键")
        target,origin=self.geometry()
        check(target==self.target,"已停止。窗口失焦或尺寸改变")
        return origin
    def send(self,down,up):
        self.guard()
        pair=(Input*2)(down,up)
        check(self.u.SendInput(2,pair,c.sizeof(Input))==2,"Windows 拒绝了输入，请勿以管理员身份运行")
    def wait(self,secs):
        end=time.monotonic()+secs
        while time.monotonic()<end:
            self.guard()
            time.sleep(.025)
    def play(self,actions):
        check(self.target is not None,"请先定位")
        for item in actions:
            origin=self.guard()
            k,x=next(iter(item.items()))
            if k=="click":
                a,b=self.points[x-1]
                pos=w.POINT(a+origin.x,b+origin.y)
                check(self.u.SetCursorPos(pos.x,pos.y),"无法移动光标")
                self.wait(.1)
                now=w.POINT()
                check(self.u.GetCursorPos(c.byref(now)) and (pos.x,pos.y)==(now.x,now.y)
                      and self.u.GetAncestor(self.u.WindowFromPoint(now),2)==self.target[0],
                      "位置已偏移或被遮挡")
                self.send(Input(0,Body(m=Mouse(0,0,0,2,0,0))),Input(0,Body(m=Mouse(0,0,0,4,0,0))))
            elif k=="wait_ms":
                self.wait(x/1000)
            else:
                data=x.encode("utf-16-le") if k=="text" else b"\0\0"
                for i in range(0,len(data),2):
                    scan=int.from_bytes(data[i:i+2],"little")
                    vk,flags=(0,4) if k=="text" else (KEYS[x],0)
                    self.send(Input(1,Body(k=Keyboard(vk,scan,flags,0,0))),
                              Input(1,Body(k=Keyboard(vk,scan,flags|2,0,0))))
                    time.sleep(.012)
            self.wait(.22)
