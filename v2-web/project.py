"""Local file previews and explicit Python invocations. Standard library only."""
import codecs, difflib, json, os, re, tempfile, subprocess, stat, uuid
from pathlib import Path
from datetime import datetime

ALLOWED = set(".py .txt .md .json .yaml .yml .toml .csv .ini .cpp .h .hpp .c .cu .m .bas .js .ts .css .html".split())
LIMIT = 512 * 1024

def check(test, msg):
    if not test:
        raise ValueError(msg)

def path_for(root, name):
    check(isinstance(name,str) and 0<len(name)<=220, "请输入项目内的相对路径")
    p = Path(root).resolve(strict=True)
    check(p.is_dir(), "项目路径不是文件夹")
    for part in name.replace("\\","/").split("/"):
        check(part and not part.startswith(".") and part == part.strip(" .")
              and not re.search(r'[<>:"|?*\x00-\x1f]',part)
              and not re.fullmatch(r"(?i)(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$) *(?:\..*)?",part)
              and part.lower() not in {"venv","node_modules","__pycache__","site-packages"},
              "不允许绝对路径、隐藏目录、特殊文件或路径跳转")
        p = p / part
        try:
            info = p.lstat()
        except FileNotFoundError:
            continue
        check(not (stat.S_ISLNK(info.st_mode) or getattr(info,"st_file_attributes",0) & 1024),
              "禁止符号链接和目录联接")
    check(p.suffix.lower() in ALLOWED, "仅支持常见代码、配置与文本文档")
    check(p.parent.is_dir(), "请先手动建好父目录")
    check(p.resolve().is_relative_to(Path(root).resolve()), "路径超出项目")
    return p

def readfile(p):
    if not p.exists():
        return None
    check(p.is_file() and p.stat().st_size <= LIMIT, "只支持 512 KB 以内的文本")
    data = p.read_bytes()
    check(b"\x00" not in data, "请使用 UTF-8 文本")
    data.decode("utf-8-sig")
    return data

def parse(src):
    src=src.strip()
    if src.startswith("~~~") or src.startswith(chr(96)*3):
        lines=src.splitlines()
        check(lines[-1].strip()==src[:3], "请复制完整的 JSON")
        src="\n".join(lines[1:-1])
    obj=json.loads(src)
    check(type(obj) is dict and all(k in {"edits","run"} for k in obj), "顶层只接受 edits 和 run")
    return obj

def plan(root,src):
    obj=parse(src)
    edits=obj.get("edits",[])
    check(type(edits) is list and len(edits)<=20,"edits 应为列表，最多 20 项")
    changes={}
    for e in edits:
        check(type(e) is dict and set(e) in ({"file","create"},{"file","old","new"})
              and all(type(v) is str for v in e.values()),"每项使用 file + create 或 file + old + new")
        path=path_for(root,e["file"])
        if path not in changes:
            raw=readfile(path)
            changes[path]=[raw,raw,e["file"]]
        before,current,name=changes[path]
        if "create" in e:
            check(current is None, f"{name} 已存在。请用 old 和 new 修改，或选择空目录")
            new=e["create"].encode("utf8")
        else:
            check(current is not None,f"找不到 {name}")
            txt=current.decode("utf-8-sig")
            nl="\r\n" if "\r\n" in txt else "\n"
            old=e["old"].replace("\r\n","\n").replace("\n",nl)
            repl=e["new"].replace("\r\n","\n").replace("\n",nl)
            check(old and txt.count(old)==1,f"{name} 中 old 必须恰好匹配一次，请补充上下文")
            new=txt.replace(old,repl,1).encode("utf-8-sig" if current.startswith(codecs.BOM_UTF8) else "utf8")
        check(len(new)<=LIMIT and b"\0" not in new, "文件太大或包含空字符")
        changes[path][1]=new
    run=obj.get("run")
    if run is not None:
        check(type(run) is dict and set(run) in ({"file"},{"file","args"}),"run 仅允许 file 和可选的 args")
        target=path_for(root,run["file"])
        check(target.suffix.lower()==".py" and (target in changes or target.is_file()),"请指定存在或本次新建的 .py 文件")
        args=run.get("args",[])
        check(type(args) is list and len(args)<=64 and all(type(a) is str and len(a)<=2048
              and not re.search(r'[\x00-\x1f]',a) for a in args),"args 必须是单行字符串列表")
        run=[str(target),*args]
    check(changes or run, "任务为空")
    return changes,run

def preview(changes):
    parts=[]
    for path,(a,b,name) in changes.items():
        lines=lambda data: (data or b"").decode("utf-8-sig").splitlines(True)
        diff=list(difflib.unified_diff(lines(a),lines(b),fromfile=name if a is not None else "/dev/null",tofile=name))
        parts.append(("新增  " if a is None else "修改  ")+name+"\n")
        parts.extend(s if s.endswith("\n") else s+"\n" for s in diff)
    return "".join(parts)

def put(path,data):
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
            tmp=Path(f.name)
            f.write(data)
        os.replace(tmp,path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)

def apply(root, changes, base=None):
    base=base or Path.home()/"WinHelperBackups"
    folder=base/(datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:6])
    folder.mkdir(parents=True,exist_ok=False)
    meta={"project":str(root),"existing":[],"created":[]}
    for p,(a,b,name) in changes.items():
        check(path_for(root,name)==p and readfile(p)==a,"预览后文件发生变化，请重新预览")
        if a is None:
            meta["created"].append(name)
        else:
            meta["existing"].append(name)
            dest=folder/"before"/p.relative_to(root)
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(a)
    (folder/"changes.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf8")
    done=[]
    try:
        for p,(a,b,name) in changes.items():
            check(path_for(root,name)==p and readfile(p)==a,"文件发生变化，请重新检查")
            if a is None:
                with p.open("xb") as f:
                    f.write(b)
            else:
                put(p,b)
            done.append(p)
    except Exception as ex:
        for p in reversed(done):
            a,b,name=changes[p]
            if path_for(root,name)==p and readfile(p)==b:
                if a is None:
                    p.unlink()
                else:
                    put(p,a)
        raise RuntimeError(f"{ex}\n请检查备份 {folder}") from ex
    return folder

def launch(root,python,run):
    check(Path(python).is_file() and Path(python).name.lower() in
          {"python.exe","python3.exe","python","python3"},"请手动选择可信的 python.exe")
    return subprocess.Popen([str(python),"-X","utf8","-u",*run],cwd=root,stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,stderr=subprocess.STDOUT,shell=False,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
