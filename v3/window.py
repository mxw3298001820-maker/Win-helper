"""Explicitly approved foreground actions only. No global hooks or screen streaming."""
import ctypes as C
from ctypes import wintypes as W
import os,time
from pathlib import PureWindowsPath
from PIL import Image,ImageDraw,ImageChops
import shared as s
from project import check

class Mouse(C.Structure):
    _fields_=[("x",W.LONG),("y",W.LONG),("data",W.DWORD),("flags",W.DWORD),("time",W.DWORD),("extra",C.c_size_t)]
class Key(C.Structure):
    _fields_=[("key",W.WORD),("scan",W.WORD),("flags",W.DWORD),("time",W.DWORD),("extra",C.c_size_t)]
class Data(C.Union):
    _fields_=[("mouse",Mouse),("key",Key)]
class Input(C.Structure):
    _fields_=[("kind",W.DWORD),("data",Data)]
class DIB(C.Structure):
    _fields_=[("size",W.DWORD),("width",W.LONG),("height",W.LONG),("planes",W.WORD),("bits",W.WORD),
              ("type",W.DWORD),("length",W.DWORD),("x",W.LONG),("y",W.LONG),("used",W.DWORD),("important",W.DWORD)]
def bind(lib,name,out,*args):
    fn=getattr(lib,name)
    fn.argtypes=args
    fn.restype=out
    return fn

def dpi():
    if os.name=="nt":
        try:
            C.windll.user32.SetProcessDpiAwarenessContext(C.c_void_p(-4))
        except AttributeError:C.windll.user32.SetProcessDPIAware()

def resized(img):
    img=img.convert("RGB")
    img.thumbnail((1152,800),Image.Resampling.LANCZOS)
    return img
def marked(img,items):
    copy=img.copy()
    paint=ImageDraw.Draw(copy)
    for i,a in enumerate(items,1):
        if a["op"]=="click":
            x,y=a["x"],a["y"]
            paint.ellipse((x-14,y-14,x+14,y+14),fill="#bb233d",outline="white",width=2)
            paint.text((x,y),str(i),fill="white",anchor="mm")
    return copy
def point(x,y,size,full):
    return tuple(min(dest-1,int((a+.5)*dest/src)) for a,src,dest in zip((x,y),size,full))
def unchanged(old,new):
    if old.size!=new.size:return False
    diff=ImageChops.difference(old.convert("L"),new.convert("L"))
    return sum(diff.histogram()[36:])<=max(25,old.width*old.height//200)

class Target:
    def __init__(self):
        check(os.name=="nt","仅支持 Windows")
        u=C.WinDLL("user32",use_last_error=True)
        k=C.WinDLL("kernel32",use_last_error=True)
        g=C.WinDLL("gdi32",use_last_error=True)
        H=W.HANDLE
        B=W.BOOL
        D=W.DWORD
        I=C.c_int
        P=C.POINTER
        self.fore=bind(u,"GetForegroundWindow",H)
        self.pid=bind(u,"GetWindowThreadProcessId",D,H,P(D))
        self.rect=bind(u,"GetClientRect",B,H,P(W.RECT))
        self.origin=bind(u,"ClientToScreen",B,H,P(W.POINT))
        self.cursor=bind(u,"SetCursorPos",B,I,I)
        self.getcursor=bind(u,"GetCursorPos",B,P(W.POINT))
        self.at=bind(u,"WindowFromPoint",H,W.POINT)
        self.ancestor=bind(u,"GetAncestor",H,H,W.UINT)
        self.pressed=bind(u,"GetAsyncKeyState",C.c_short,I)
        self.send=bind(u,"SendInput",W.UINT,W.UINT,P(Input),I)
        self.print=bind(u,"PrintWindow",B,H,H,W.UINT)
        self.open=bind(k,"OpenProcess",H,D,B,D)
        self.name=bind(k,"QueryFullProcessImageNameW",B,H,D,W.LPWSTR,P(D))
        self.close=bind(k,"CloseHandle",B,H)
        self.dc=bind(g,"CreateCompatibleDC",H,H)
        self.del_dc=bind(g,"DeleteDC",B,H)
        self.bitmap=bind(g,"CreateDIBSection",H,H,P(DIB),W.UINT,P(C.c_void_p),H,D)
        self.select=bind(g,"SelectObject",H,H,H)
        self.delete=bind(g,"DeleteObject",B,H)
        self.flush=bind(g,"GdiFlush",B)
        check(C.sizeof(Input)==(40 if C.sizeof(C.c_void_p)==8 else 28),"Windows 输入结构异常")
        self.identity=None
    def geometry(self):
        h=self.fore()
        pid=W.DWORD()
        rect=W.RECT()
        pt=W.POINT()
        check(h and self.pid(h,C.byref(pid)) and pid.value!=os.getpid(),"请先切到目标窗口")
        check(self.rect(h,C.byref(rect)) and self.origin(h,C.byref(pt)),"读取窗口失败")
        check(32<=rect.right<=7680 and 32<=rect.bottom<=4320 and rect.right*rect.bottom<=18000000,"窗口太小或过大，请调整尺寸")
        return (h,pid.value,rect.right,rect.bottom),(pt.x,pt.y)
    def executable(self,pid):
        proc=self.open(0x1000,False,pid)
        check(proc,"不能确认目标进程")
        try:
            buf=C.create_unicode_buffer(4096)
            size=W.DWORD(4096)
            check(self.name(proc,0,buf,C.byref(size)),"无法核对程序名")
            return PureWindowsPath(buf.value).name.lower()
        finally:self.close(proc)
    def capture(self):
        identity,origin=self.geometry()
        h,pid,w,height=identity
        app=self.executable(pid)
        check(app in s.APPS,"不支持该程序，请选择记事本、Word、VS Code、画图、计算器或 SolidWorks。")
        check(self.identity in (None,identity),"窗口或大小发生变化，请重新截图")
        self.identity=identity
        self.app=app
        dc=self.dc(None)
        check(dc,"创建绘图上下文失败")
        bmp=prev=None
        try:
            memory=C.c_void_p()
            info=DIB(C.sizeof(DIB),w,-height,1,32,0,0,0,0,0,0)
            bmp=self.bitmap(dc,C.byref(info),0,C.byref(memory),None,0)
            check(bmp and memory.value,"无法创建图片缓冲区")
            prev=self.select(dc,bmp)
            check(prev and self.print(h,dc,3),"此应用不支持单窗口截图")
            self.flush()
            img=Image.frombytes("RGB",(w,height),C.string_at(memory,w*height*4),"raw","BGRX")
        finally:
            if prev:self.select(dc,prev)
            if bmp:self.delete(bmp)
            self.del_dc(dc)
        check(self.geometry()[0]==identity,"截取过程中失焦，请重试")
        check(img.convert("L").getextrema()[1]>8,"截图为黑屏，本次已取消。不会改用整屏捕获。")
        return resized(img)
    def escape(self):
        return bool(self.pressed(27)&0x8000)
    def guard(self):
        check(not self.stopped() and not self.escape(),"操作已停止")
        check(not any(self.pressed(key)&0x8000 for key in (1,2,16,17,18,91,92)),"检测到鼠标键或修饰键，已停止")
        ident,origin=self.geometry()
        check(ident==self.identity,"窗口失焦或尺寸改变，已停止")
        return origin
    def wait(self,n):
        end=time.monotonic()+n
        while time.monotonic()<end:
            self.guard()
            time.sleep(.02)
    def pair(self,down,up):
        self.guard()
        items=(Input*2)(down,up)
        check(self.send(2,items,C.sizeof(Input))==2,"Windows 拒绝了输入。请勿提升权限。")
    def perform(self,img,items,stopped):
        self.stopped=stopped
        s.actions(dict(width=img.width,height=img.height,app=self.app),items)
        self.guard()
        check(unchanged(img,self.capture()),"窗口内容已变化，请重新预览")
        for a in items:
            origin=self.guard()
            if a["op"]=="click":
                x,y=point(a["x"],a["y"],img.size,self.identity[2:])
                xy=(x+origin[0],y+origin[1])
                check(self.cursor(*xy),"移动鼠标失败")
                self.wait(.10)
                pos=W.POINT()
                check(self.getcursor(C.byref(pos)) and (pos.x,pos.y)==xy and self.guard()==origin
                      and self.ancestor(self.at(pos),2)==self.identity[0],"目标被遮挡或光标位置改变")
                self.pair(Input(0,Data(mouse=Mouse(0,0,0,2,0,0))),Input(0,Data(mouse=Mouse(0,0,0,4,0,0))))
            else:
                typing=a["op"]=="text"
                raw=a["text"].encode("utf-16-le") if typing else bytes(2)
                for i in range(0,len(raw),2):
                    scan=int.from_bytes(raw[i:i+2],"little")
                    key,flag=(0,4) if typing else (s.NAV[a["key"]],0)
                    self.pair(Input(1,Data(key=Key(key,scan,flag,0,0))),Input(1,Data(key=Key(key,scan,flag|2,0,0))))
                    time.sleep(.013)
            self.wait(.20)
