"""Run staged Python files on stdin in a disposable Linux container."""
import json,os,subprocess,threading,time,uuid,shutil
from project import check
from shared import validate
DOCKER_ENDPOINT="--host=npipe:////./pipe/docker_engine" if os.name=="nt" else "--host=unix:///var/run/docker.sock"
IMAGE="python:3.12-slim"
# This fixed bootstrap is only executed in the container. Source files arrive on stdin.
BOOT=r'''
import os,sys,json,unittest,runpy
from pathlib import Path
job=json.load(sys.stdin)
os.mkdir("/tmp/task")
os.chdir("/tmp/task")
for name,text in job["files"].items():
    Path(name).parent.mkdir(parents=True, exist_ok=True)
    Path(name).write_text(text,encoding="utf8")
sys.path.insert(0,os.getcwd())
if job["tests"]:
    import importlib.util
    spec=importlib.util.spec_from_file_location("_wh_user_test",job["tests"])
    module=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=module
    spec.loader.exec_module(module)
    suite=unittest.defaultTestLoader.loadTestsFromModule(module)
    if not suite.countTestCases():
        sys.exit("No unittest cases found")
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful() or result.testsRun <= len(result.skipped):
        sys.exit(1)
else:
    sys.argv=[job["target"]]
    sys.path.insert(0,str(Path(job["target"]).resolve().parent))
    runpy.run_path(sys.argv[0],run_name="__main__")
'''
def docker_cmd(exe,name):
    return [exe,DOCKER_ENDPOINT,"run","--rm","--pull=never","-i","--name",name,"--network=none",
            "--cap-drop=ALL","--security-opt=no-new-privileges","--read-only",
            "--user=65534:65534","--pids-limit=32","--memory=256m","--cpus=1",
            "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=32m,mode=1777","--log-driver=none",
            IMAGE,"python","-I","-B","-u","-X","utf8","-c",BOOT]

def test(job,cancel):
    validate(job)
    exe=shutil.which("docker")
    check(exe,"未发现 Docker，请安装 Docker Desktop 并启用 Linux 容器")
    check(not cancel.is_set(),"已停止")
    name="wh-"+uuid.uuid4().hex
    flags=getattr(subprocess,"CREATE_NO_WINDOW",0)
    proc=subprocess.Popen(docker_cmd(exe,name),stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT,creationflags=flags)
    payload=json.dumps({k:job[k] for k in ("target","tests","files")},ensure_ascii=False).encode()
    log=bytearray()
    def feed():
        try:
            with proc.stdin:
                proc.stdin.write(payload)
        except OSError:pass
    def drain():
        with proc.stdout:
            while True:
                part=proc.stdout.read1(8192)
                if not part:break
                log.extend(part)
                if len(log)>20000:del log[:-16000]
    writer=threading.Thread(target=feed,daemon=True)
    reader=threading.Thread(target=drain,daemon=True)
    writer.start()
    reader.start()
    end=time.monotonic()+25
    while proc.poll() is None:
        if cancel.wait(.08) or time.monotonic()>end:
            proc.kill()
            proc.wait(timeout=5)
            try:
                subprocess.run([exe,DOCKER_ENDPOINT,"rm","-f",name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=8,creationflags=flags)
            except subprocess.TimeoutExpired:
                raise RuntimeError("请在 Docker Desktop 中检查容器 "+name)
            if cancel.is_set():raise ValueError("已停止")
            return False,"测试超时，检查是否等待输入或存在死循环。"
    reader.join(2)
    output=bytes(log).decode("utf-8","replace")[-8000:].replace("\x00","")
    check(proc.returncode not in (125,126,127),"Docker 未启动或缺少 python:3.12-slim 镜像。请检查 Docker Desktop。\n"+output)
    return proc.returncode==0,output

