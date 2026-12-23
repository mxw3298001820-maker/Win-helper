"""Fixture testing for connector and release selection. No external credentials."""
import hashlib,unittest,tempfile,os,sys
from pathlib import Path
from unittest.mock import patch
import connect as c

class Setup(unittest.TestCase):
    def test_windows_asset(self):
        sha="f"*64
        for arch in ("arm64","amd64"):
            for v in ("v",""):
                name="tunnel-client-"+v+"0.0.23-windows-"+arch+".zip"
                body=sha+"  tunnel-client-runtime-v0.0.23-windows-"+arch+".zip\n"+sha+"  "+name+"\n"
                self.assertEqual(c.parse_asset(body,arch),(name,sha))
        with self.assertRaises(ValueError):c.parse_asset(sha+"  ../tunnel-client-v0.0.23-windows-amd64.zip","amd64")
    def test_archives(self):
        with tempfile.TemporaryDirectory() as root:
            d=Path(root)
            archive=d/"client.zip"
            with c.zipfile.ZipFile(archive,"w") as z:
                for k in ("tunnel-client.exe","cloudflared.exe","cloudflared-manifest.json","../ignore"):
                    z.writestr(k,b"test")
            with self.assertRaises(RuntimeError):c.install_zip(archive,"0"*64,d/"official")
            self.assertFalse((d/"official").exists())
            c.install_zip(archive,hashlib.sha256(archive.read_bytes()).hexdigest(),d/"official")
            self.assertEqual((d/"official"/"tunnel-client.exe").read_bytes(),b"test")
            self.assertFalse((d/"ignore").exists())
    def test_no_secret_in_arguments_and_reuse(self):
        with tempfile.TemporaryDirectory() as root,patch.object(c,"ROOT",Path(root)),patch.object(c.sys.stdin,"isatty",return_value=True),patch.object(c.getpass,"getpass",return_value="sk-"+"x"*24):
            calls=[]
            def fake(args,**kwargs):
                self.assertFalse(any("sk-" in str(a) for a in args))
                if args[1] in ["doctor","run"]:
                    self.assertEqual(kwargs["env"]["CONTROL_PLANE_API_KEY"],"sk-"+"x"*24)
                calls.append(args[1])
            with patch.object(c,"run",fake):
                for i in range(2):c.connect("tunnel_example01")
            self.assertEqual(calls,["init","doctor","run","doctor","run"])
            for f in Path(root).iterdir():self.assertNotIn("sk-",f.read_text())
    def test_failed_doctor_stops(self):
        with tempfile.TemporaryDirectory() as root,patch.object(c,"ROOT",Path(root)),patch.object(c.sys.stdin,"isatty",return_value=True),patch.object(c.getpass,"getpass",return_value="sk-"+"y"*24):
            with patch.object(c,"run",side_effect=[None,RuntimeError("failed")]) as mock:
                self.assertRaises(RuntimeError,c.connect,"tunnel_example02")
                self.assertEqual(mock.call_count,2)
    def test_invalid(self):
        for name in ("sk-test","tunnel_a; echo","x","tunnel_../../","tunnel_X Y ABC"):
            self.assertRaises(RuntimeError,c.options,name)
    def test_stdio(self):
        c.probe_mcp(sys.executable)
if __name__=="__main__":unittest.main()
