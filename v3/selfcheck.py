"""Optional Windows checks. No screen capture, input, tunnel or access to user projects."""
import os,sys,time,tempfile,threading
from pathlib import Path
from unittest.mock import patch
import tkinter as tk
from PIL import Image
import panel,shared as s,window as w,engine,start

def run():
    print("1/3  检查 Windows 界面与系统接口，不截屏、不点击。",flush=True)
    if os.name!="nt":raise RuntimeError("请在 Windows 电脑上执行。")
    w.dpi()
    w.Target()
    with tempfile.TemporaryDirectory() as temp,patch.object(s,"BASE",Path(temp)/"local"/"sessions"),patch.object(Path,"home",lambda:Path(temp)):
        r=tk.Tk()
        r.withdraw()
        try:
            ui=panel.Panel(r)
            ui.demo()
            ui.picture=Image.new("RGB",(120,120),"white")
            ui.draw()
            r.update_idletasks()
            job,_=s.prepare(ui.dir,"stats_demo.py","test_stats.py",["math_helpers.py"],[])
        finally:r.destroy()
        print("2/3  检查 5 个 MCP 工具。",flush=True)
        start.probe_mcp(sys.executable)
        print("3/3  在 Docker 中验证示例。第一次应失败，修复后应通过 3 项。",flush=True)
        ok,log=engine.test(job,threading.Event())
        if ok or "Ran 3 tests" not in log:raise RuntimeError("未复现预期报错。\n"+log)
        job=s.revise(job,{"stats_demo.py":"from math_helpers import total\ndef mean(values):\n    if not values: raise ValueError()\n    return total(values) / len(values)\n","math_helpers.py":"def total(values):\n    return sum(values)\n"})
        ok,log=engine.test(job,threading.Event())
        print(log)
        if not ok or "Ran 3 tests" not in log:raise RuntimeError("示例修复验证失败")
        print("PASS  本机界面、工具清单和 Docker 示例通过。仍需在网页用空白记事本核验截图和输入。")

if __name__=="__main__":run()
