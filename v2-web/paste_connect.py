"""Interactive WinHelper setup. No elevation or background startup. Keep API keys out of files and argv."""
from pathlib import Path
import sys,os,platform,hashlib,re,urllib.request,zipfile,shutil,subprocess as sp
import tempfile,json,threading

ROOT=Path(__file__).resolve().parent
BASE="https://github.com/openai/tunnel-client/releases/download/v0.0.23/"
CACHE=ROOT/"release"
CLIENT=ROOT/"official"/"tunnel-client.exe"
ENV=ROOT/".bridge"/"Scripts"/"python.exe"
MODEL_IMAGE="python:3.12-slim"
ENDPOINT="--host=npipe:////./pipe/docker_engine"

def require(ok,why):
    if not ok:raise RuntimeError(why)

def download(name,dst,maximum):
    request=urllib.request.Request(BASE+name,headers={"User-Agent":"WinHelper-setup/1.0"})
    tmp=dst.with_suffix(".part")
    try:
        with urllib.request.urlopen(request,timeout=75) as reply,tmp.open("wb") as f:
            require(reply.geturl().startswith("https://"),"下载连接不安全")
            total=0
            while chunk:=reply.read(1024*256):
                total+=len(chunk)
                require(total<=maximum,"下载文件过大")
                f.write(chunk)
        os.replace(tmp,dst)
    finally:tmp.unlink(missing_ok=True)

def parse_asset(text,arch):
    for line in text.splitlines():
        match=re.fullmatch(r"([0-9A-Fa-f]{64})\s+\*?(?:\./)?(tunnel-client-v?0\.0\.23-windows-"+arch+r"\.zip)",line.strip())
        if match:return match[2],match[1].lower()
    raise ValueError("没有找到与 CPU 类型匹配的官方 Windows 客户端，请检查 release 目录。")

def install_zip(archive,expected,dest):
    digest=hashlib.sha256()
    with archive.open("rb") as f:
        for block in iter(lambda:f.read(1048576),b""):digest.update(block)
    require(digest.hexdigest()==expected,"客户端 SHA256 校验失败。不要执行。请重新下载官方压缩包和校验文件。")
    required=["tunnel-client.exe","cloudflared.exe","cloudflared-manifest.json"]
    with zipfile.ZipFile(archive) as z:
        require(all(name in z.namelist() for name in required),"官方归档内容与预期不符")
        dest.mkdir(exist_ok=True)
        for name in required+["LICENSE","NOTICE"]:
            if name not in z.namelist():continue
            require(z.getinfo(name).file_size<=300_000_000,"文件超过限制")
            with z.open(name) as src,(dest/(name+".part")).open("wb") as out:
                shutil.copyfileobj(src,out)
            os.replace(dest/(name+".part"),dest/name)

def setup_client():
    arch="arm64" if "arm64" in (os.getenv("PROCESSOR_ARCHITEW6432") or platform.machine()).lower() else "amd64"
    CACHE.mkdir(exist_ok=True)
    sums=CACHE/"SHA256SUMS.txt"
    if not sums.is_file():download(sums.name,sums,2_000_000)
    name,digest=parse_asset(sums.read_text(encoding="utf-8-sig"),arch)
    zip_path=CACHE/name
    if not zip_path.is_file():
        print("下载官方发行包",name)
        download(name,zip_path,300_000_000)
    install_zip(zip_path,digest,CLIENT.parent)
    print("校验完成。官方客户端位于",CLIENT)

def run(args,**opts):
    result=sp.run(list(map(str,args)),cwd=ROOT,**opts)
    require(result.returncode==0,"上方步骤未通过，退出码 "+str(result.returncode))
    return result

def setup_mcp():
    if not ENV.is_file():
        run([sys.executable,"-I","-m","venv",ROOT/".bridge"])
    spec="mcp==1.29.0"
    if sp.run([str(ENV),"-I","-c","import importlib.metadata as m;assert m.version('mcp')=='1.29.0'"],
              stdout=sp.DEVNULL,stderr=sp.DEVNULL).returncode:
        run([ENV,"-I","-m","pip","install","--disable-pip-version-check","--index-url","https://pypi.org/simple",spec])
    probe_mcp(ENV)
def probe_mcp(executable):
    requests=[
      dict(jsonrpc="2.0",id=1,method="initialize",params=dict(protocolVersion="2025-06-18",capabilities={},clientInfo=dict(name="WinHelper",version="2.1"))),
      dict(jsonrpc="2.0",method="notifications/initialized"),
      dict(jsonrpc="2.0",id=2,method="tools/list",params={})]
    import queue
    responses=queue.Queue()
    with sp.Popen([str(executable),"-E","-s","-B",str(ROOT/"bridge.py")],cwd=ROOT,stdin=sp.PIPE,stdout=sp.PIPE) as proc:
        def listen():
            try:
                for line in proc.stdout:
                    if line.strip():responses.put(json.loads(line))
            finally:responses.put(None)
        worker=threading.Thread(target=listen,daemon=True)
        worker.start()
        try:
            for message in requests:
                proc.stdin.write((json.dumps(message)+"\n").encode())
                proc.stdin.flush()
                if "id" in message:
                    while True:
                        try:response=responses.get(timeout=35)
                        except queue.Empty:raise RuntimeError("MCP 自检等待超时")
                        require(response is not None,"MCP 服务提前退出，请检查 Python 环境")
                        if response.get("id")==message["id"]:break
                    require("result" in response,"服务返回了协议错误")
            tools=response["result"]["tools"]
            require(sorted(x["name"] for x in tools)==["test_python_revision","view_python_task"],"MCP 工具清单不匹配")
        finally:
            proc.stdin.close()
            try:proc.wait(timeout=4)
            except sp.TimeoutExpired:
                proc.kill()
                proc.wait()
            worker.join(timeout=3)
    print("WinHelper 本地服务检查通过，只有两项工具。")

def docker_check():
    exe=shutil.which("docker.exe")
    require(exe,"没有检测到 Docker Desktop。请先安装，启动后重新打开 Connect.cmd。")
    cmd=[exe,ENDPOINT]
    result=run(cmd+["info","--format","{{.OSType}}"],stdout=sp.PIPE,timeout=45)
    require(result.stdout.strip()==b"linux","请将 Docker Desktop 切到 Linux 容器")
    if sp.run(cmd+["image","inspect",MODEL_IMAGE],stdout=sp.DEVNULL,stderr=sp.DEVNULL).returncode:
        run(cmd+["pull",MODEL_IMAGE])
    sys.path.insert(0,str(ROOT))
    import engine as e
    ok,output=e.test({"target":"hello.py","tests":"","files":{"hello.py":"print('WINHELPER_DOCKER_OK')"}},threading.Event())
    require(ok and "WINHELPER_DOCKER_OK" in output,"隔离运行失败。"+output[:350])
    print("隔离 Python 测试通过。")

def options(tid):
    require(re.fullmatch(r"tunnel_[A-Za-z0-9_-]{6,180}",tid),"必须输入隧道 ID，形如 tunnel_…，请勿在此输入密钥。")
    profile="wh-"+hashlib.sha256((tid+"|"+str(ROOT)).encode()).hexdigest()[:16]
    command=ENV.as_posix()+" -E -s -B "+(ROOT/"bridge.py").as_posix()
    init=[CLIENT,"init","--sample","sample_mcp_stdio_local","--profile",profile,"--tunnel-id",tid,"--mcp-command",command]
    return profile,init,[CLIENT,"doctor","--profile",profile,"--explain"],[CLIENT,"run","--profile",profile,"--health.listen-addr=127.0.0.1:0"]

def check_entry(raw,kind):
    value=raw.strip()
    if not value:
        return "", "还没有内容，请先复制，再点「粘贴」。"
    if kind=="id":
        if value.startswith("sk-"):
            return "", "这是密钥。请改用隧道管理页的复制按钮获取编号。"
        if not re.fullmatch(r"tunnel_[A-Za-z0-9_-]{6,180}",value):
            return "", "请复制完整的 tunnel_ 编号，不要复制名称或网址。"
    elif kind=="key":
        if value.startswith("tunnel_"):
            return "", "这是隧道编号。这里需要专用的运行密钥。"
        if not value.startswith("sk-") or len(value)<=15 or not value.isascii() or any(
                c.isspace() or not c.isprintable() or c in '.*' for c in value):
            return "", "需要完整的 sk- 运行密钥，列表中的打码缩写无效。"
    else:
        raise ValueError("未知字段")
    return value, ""

def prompt_box(kind):
    import tkinter as tk
    from tkinter import ttk
    is_id=kind=="id"
    answer=[]
    root=tk.Tk()
    root.title("WinHelper  |  连接到网页")
    root.resizable(False,False)
    card=ttk.Frame(root,padding=20)
    card.pack(fill="both",expand=True)
    title="1 / 2    隧道编号  ·  Tunnel ID" if is_id else "2 / 2    运行密钥  ·  Runtime key"
    hint=("复制隧道管理页中 tunnel_ 开头的编号，再点右侧按钮。" if is_id else
          "仅粘贴 sk- 开头、拥有 Tunnels Read 和 Use 的受限密钥。")
    ttk.Label(card,text=title,font=("Microsoft YaHei UI",13,"bold")).pack(anchor="w")
    ttk.Label(card,text=hint,font=("Microsoft YaHei UI",10)).pack(anchor="w",pady=(9,12))
    line=ttk.Frame(card)
    line.pack(fill="x")
    field=tk.StringVar(master=root)
    entry=ttk.Entry(line,textvariable=field,width=39,font=("Consolas",12),show="*",exportselection=False)
    entry.pack(side="left",expand=True,fill="x")
    label=ttk.Label(card,font=("Microsoft YaHei UI",10),wraplength=465)
    label.pack(anchor="w",pady=(10,4))
    ttk.Label(card,text="输入将被遮挡。仅在本机使用，不要发到聊天里。").pack(anchor="w")
    bottom=ttk.Frame(card)
    bottom.pack(fill="x",pady=(16,0))
    def update(*_):
        value,err=check_entry(field.get(),kind)
        label.config(text=err or "已输入，格式符合要求。尚未验证连接。",foreground="#9e4212" if err else "#00634d")
        submit.config(state="normal" if value else "disabled")
    def paste(event=None):
        try:
            raw=root.clipboard_get()
        except tk.TclError:
            field.set("")
            label.config(text="没有读到文本，请重新复制后再点「粘贴」。")
        else:
            field.set(raw.strip())
            entry.icursor("end")
        entry.focus_set()
        return "break"
    def accept(event=None):
        value,err=check_entry(field.get(),kind)
        if err:
            update()
            return "break"
        answer.append(value)
        close()
        return "break"
    def close(event=None):
        field.set("")
        root.destroy()
    ttk.Button(line,text="粘贴",command=paste).pack(side="left",padx=(8,0))
    ttk.Button(bottom,text="清空",command=lambda:field.set("")).pack(side="left")
    submit=ttk.Button(bottom,text="下一步" if is_id else "连接",command=accept)
    submit.pack(side="right")
    ttk.Button(bottom,text="取消",command=close).pack(side="right",padx=7)
    field.trace_add("write",update)
    update()
    entry.bind("<<Paste>>",paste)
    entry.bind("<Control-v>",paste)
    entry.bind("<Control-V>",paste)
    entry.bind("<Button-3>",paste)
    root.bind("<Return>",accept)
    root.bind("<Escape>",close)
    root.protocol("WM_DELETE_WINDOW",close)
    root.update_idletasks()
    x=max(0,(root.winfo_screenwidth()-root.winfo_reqwidth())//2)
    y=max(0,(root.winfo_screenheight()-root.winfo_reqheight())//3)
    root.geometry(f"+{x}+{y}")
    root.lift()
    root.after(90,entry.focus_force)
    root.mainloop()
    if not answer:raise KeyboardInterrupt
    return answer.pop()


def connect(tid):
    profile,init,doctor,daemon=options(tid)
    marker=ROOT/("."+profile+".ready")
    if not marker.exists():
        print("生成独立的本地隧道配置",profile)
        run(init)
        marker.write_text("initialized",encoding="ascii")
    print("在弹窗内粘贴运行密钥，点「连接」。")
    key=prompt_box("key")
    child=os.environ.copy()
    child["CONTROL_PLANE_API_KEY"]=key
    del key
    try:
        print("正在检查连接。如果诊断未通过，请先排查错误。")
        run(doctor,env=child)
        print("诊断已通过。正在启动官方客户端，请保持窗口开启。")
        print("请在网页中添加私有插件，并实际运行示例来验证连通性。按 Ctrl+C 可停止。")
        run(daemon,env=child)
    finally:
        child.pop("CONTROL_PLANE_API_KEY",None)

def main():
    require(os.name=="nt","此启动器用于 Windows")
    os.chdir(ROOT)
    require(re.fullmatch(r"[A-Za-z]:/[A-Za-z0-9_./-]+",ROOT.as_posix()),"请解压到无空格、无中文的本地路径，例如 D:\\WinHelperWeb")
    for k in ["OPENAI_API_KEY","OPENAI_ADMIN_KEY","CONTROL_PLANE_API_KEY","CONTROL_PLANE_TUNNEL_ID","MCP_COMMAND","MCP_SERVER_URL"]:
        os.environ.pop(k,None)
    print("WinHelper 网页连接  |  仅当前会话运行")
    print("将检查 Docker，按需下载 Python 镜像、安装独立 MCP 依赖和校验官方隧道客户端。")
    print("请先打开 Docker Desktop。无需 Ollama。按 Ctrl+C 取消。")
    input("按回车开始本机检查 > ")
    print("[1/3] Docker Desktop")
    docker_check()
    print("[2/3] MCP")
    setup_mcp()
    print("[3/3] OpenAI tunnel-client")
    setup_client()
    print("请切换至 WinHelper 弹窗，点「粘贴」输入隧道编号。")
    tid=prompt_box("id")
    options(tid)
    connect(tid)

if __name__=="__main__":
    try:main()
    except KeyboardInterrupt:print("\n已请求停止。")
    except Exception as exc:
        print("\n未完成连接。",type(exc).__name__,str(exc)[:450])
        print("请查看 使用说明.txt。请勿上传密钥、完整控制台输出或未脱敏的截图。")
        sys.exit(1)
