"""Short lived, owner-selected snapshots and a one-shot local approval queue."""
import codecs,json,os,re,secrets,shutil,time
from pathlib import Path
import project as p
from project import check

BASE=Path(os.getenv("LOCALAPPDATA") or Path.home())/"WinHelper3"/"sessions"
MAX_TRIES=8
TTL=1200
WINDOW_TTL=600
TYPING={"notepad.exe","winword.exe"}
APPS=TYPING|{"code.exe","sldworks.exe","mspaint.exe","calculatorapp.exe","calculator.exe"}
NAV={"Tab":9,"Left":37,"Up":38,"Right":39,"Down":40,"Home":36,"End":35}

def write(path,data):
    buf=json.dumps(data,ensure_ascii=False).encode("utf-8")
    p.put(path,buf)
def read(path):
    return json.loads(path.read_text(encoding="utf-8"))
def token():
    return secrets.token_hex(12)
def location(task):
    check(isinstance(task,str) and re.fullmatch("[0-9a-f]{24}",task),"请使用 3.0 控制台生成的 24 位任务号")
    return BASE/task
def open_session(kind,meta,seconds=TTL):
    task=token()
    folder=location(task)
    folder.mkdir(mode=0o700,parents=True)
    try:
        (folder/"live").touch()
        write(folder/"meta.json",dict(kind=kind,until=time.time()+seconds,**meta))
    except Exception:
        close(task)
        raise
    return task
def tick(task):
    folder=location(task)
    check(read(folder/"meta.json")["until"]>time.time(),"共享已到期")
    os.utime(folder/"live",None)
def fetch(task,kind):
    folder=location(task)
    try:
        age=time.time()-(folder/"live").stat().st_mtime
        meta=read(folder/"meta.json")
    except OSError:raise ValueError("任务已关闭，或任务号有误") from None
    check(-3<=age<=15 and meta["until"]>time.time(),"任务已到期或本地窗口已关闭")
    check(meta["kind"]==kind,"请使用正确类型的任务号")
    return folder,meta
def close(task):
    if not task:return
    path=location(task)
    (path/"live").unlink(missing_ok=True)
    shutil.rmtree(path,ignore_errors=True)
def clean():
    if not BASE.exists():return
    for item in BASE.iterdir():
        if not re.fullmatch("[0-9a-f]{24}",item.name) or item.is_symlink():continue
        try:
            if time.time()-item.stat().st_mtime>3600 and not (item.lstat().st_file_attributes & 1024 if os.name=="nt" else False):
                close(item.name)
        except OSError:pass
def valid_name(n):
    check(type(n) is str and 0<len(n)<=160 and n.endswith(".py"),"只允许 Python 文件")
    parts=n[:-3].split("/")
    check(1<=len(parts)<=8 and all(s.isidentifier() and len(s)<=64 and s.lower() not in
        {"venv","__pycache__","sitecustomize","usercustomize","con","nul","aux","prn"} for s in parts),
          "请使用合法的 Python 模块名，目录间使用 /")
def validate(job):
    files=job["files"]
    check(1<=len(files)<=24 and len({k.casefold() for k in files})==len(files),"最多 24 个文件，文件名不能冲突")
    check(job["target"] in files and (not job["tests"] or (job["tests"] in files and job["tests"]!=job["target"])),"检查入口和测试文件")
    check(job["target"] in job["editable"] and set(job["editable"])<=set(files) and job["tests"] not in job["editable"],"测试文件不能作为修改目标")
    total=0
    for k,v in files.items():
        valid_name(k)
        check(isinstance(v,str) and "\x00" not in v,"仅限文本")
        length=len(v.encode("utf-8"))
        check(length<=64*1024,"单个文件不能超过 64 KB")
        total+=length
    check(total<=192*1024,"任务源码总量不能超过 192 KB")
def prepare(root,target,tests,editable,refs):
    names=list(dict.fromkeys([target]+editable+refs+([tests] if tests else [])))
    check(len(names)<=24,"最多选择 24 个文件")
    original={}
    files={}
    for n in names:
        valid_name(n)
        path=p.path_for(root,n)
        check(all(not path.resolve().is_relative_to(d.resolve()) for d in (BASE.parent,Path(__file__).parent)),"禁止将助手或会话目录作为项目")
        raw=p.readfile(path)
        check(raw is not None or n in [target]+editable,"缺少只读文件 "+n)
        original[n]=raw
        files[n]=(raw or b"").decode("utf-8-sig")
    job=dict(target=target,tests=tests,editable=list(dict.fromkeys([target]+editable)),files=files)
    validate(job)
    return job,original
def make_changes(root,job,original,candidate):
    check(set(candidate)==set(job["files"]),"文件集合发生变化")
    validate(dict(job,files=candidate))
    changes={}
    for name,old in original.items():
        path=p.path_for(root,name)
        check(p.readfile(path)==old,"原文件发生变化，请重新建立任务："+name)
        if candidate[name]==job["files"][name]:continue
        check(name in job["editable"],"禁止改动只读模块")
        raw=old or b""
        encoding="utf-8-sig" if raw.startswith(codecs.BOM_UTF8) else "utf-8"
        nl="\r\n" if b"\r\n" in raw else "\n"
        new=candidate[name].replace("\r\n","\n").replace("\n",nl).encode(encoding)
        if old!=new:changes[path]=[old,new,name]
    return changes
def revise(job,edits):
    check(isinstance(edits,dict) and len(edits)<=24,"修改列表无效")
    check(set(edits)<=set(job["editable"]),"只能修改用户明确选中的可编辑文件")
    new=dict(job,files={**job["files"],**edits})
    validate(new)
    return new
def actions(meta,items):
    check(isinstance(items,list) and 1<=len(items)<=10,"一次只能提交 1 至 10 个动作")
    check(meta["app"] in APPS,"不支持的应用")
    out=[]
    for i in items:
        check(type(i) is dict,"无效动作")
        op=i.get("op")
        if op=="click":
            check(set(i)=={"op","x","y"} and type(i["x"])==type(i["y"])==int and
                  0<=i["x"]<meta["width"] and 0<=i["y"]<meta["height"],"单击坐标越界")
            out.append(f"单击 ({i['x']}, {i['y']})")
        elif op=="text":
            t=i.get("text")
            check(set(i)=={"op","text"} and meta["app"] in TYPING and isinstance(t,str)
                  and t.isprintable() and 1<=len(t)<=180,"文本仅可写入记事本和 Word，限 180 个可打印字符")
            out.append("输入 "+json.dumps(t,ensure_ascii=False))
        elif op=="key":
            check(set(i)=={"op","key"} and i["key"] in NAV,"只允许导航键")
            out.append("按键 "+i["key"])
        else:raise ValueError("不支持此动作")
    check(sum(len(i.get('text','')) for i in items)<=300,"单批输入不能超过 300 字符")
    return out
