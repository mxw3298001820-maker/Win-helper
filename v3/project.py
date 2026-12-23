"""Local previews, backups, approved writes and rollback."""
import difflib, json, os, re, tempfile, stat, uuid
from pathlib import Path
from datetime import datetime

ALLOWED = {".py"}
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

