import sys,os,unittest,contextlib,tempfile,io
from pathlib import Path
from unittest.mock import patch,MagicMock
import fix_connect as f

tid='tunnel_'+'x'*32
key='sk-'+'a'*30
class TestFix(unittest.TestCase):
    def test_direct(self):
        with patch.dict(os.environ,{'MCP_SERVER_URL':'donotuse','TUNNEL_CLIENT_PROFILE':'ghost','TUNNEL_CLIENT_CONFIG':'ghost','TUNNEL_CLIENT_PROFILE_FILE':'ghost','CONTROL_PLANE_BASE_URL':'donotuse','OPENAI_API_KEY':'donotuse'}):
            command,environment=f.launch_settings(tid,key,Path('temp'))
        self.assertEqual(command[1:3],['run','--mcp.command'])
        self.assertTrue(command[3].endswith('/bridge.py'))
        self.assertNotIn(key,' '.join(command))
        self.assertEqual(environment['CONTROL_PLANE_API_KEY'],key)
        self.assertEqual(environment['CONTROL_PLANE_TUNNEL_ID'],tid)
        self.assertFalse(set(environment)&{'MCP_SERVER_URL','TUNNEL_CLIENT_PROFILE','TUNNEL_CLIENT_CONFIG','TUNNEL_CLIENT_PROFILE_FILE','CONTROL_PLANE_BASE_URL','OPENAI_API_KEY'})
    def test_ids(self):
        for id in [tid,'tunnel_1234_'+'z'*32]:
            f.validate_id(id)
        for id in [key,'','aaa','tunnel_invalid','tunnel_0000_','tunnel_../']:
            self.assertRaises(RuntimeError,f.validate_id,id)
    def test_loopback(self):
        with tempfile.TemporaryDirectory() as t,patch('http.client.HTTPConnection') as http:
            path=Path(t)/'address.txt'
            self.assertFalse(f.ready(path))
            for url in ['http://example.com/','http://127.0.0.1:99999','http://127.0.0.1:1234@example.com']:
                path.write_text(url)
                self.assertFalse(f.ready(path))
            http.assert_not_called()
            path.write_text('http://127.0.0.1:39122\n')
            http.return_value.getresponse.return_value.status=503
            self.assertFalse(f.ready(path))
            http.return_value.getresponse.return_value.status=200
            self.assertTrue(f.ready(path))
            self.assertEqual(http.call_args.args,('127.0.0.1',39122))
    def test_stale_marker_missing_yaml(self):
        calls=[]
        def fake(args,cwd,env):
            calls.append((args,env.copy()))
            p=MagicMock()
            p.poll.return_value=2
            p.returncode=2
            return p
        with tempfile.TemporaryDirectory() as t,patch.object(f,'ROOT',Path(t)),patch.object(f,'prompt_box',return_value=key),patch.object(f.sp,'Popen',side_effect=fake),contextlib.redirect_stdout(io.StringIO()) as out:
            legacy=Path(t)/('.wh-'+f.hashlib.sha256((tid+'|'+t).encode()).hexdigest()[:16]+'.ready')
            legacy.write_text('initialized')
            with self.assertRaises(RuntimeError):f.connect(tid)
            self.assertEqual(list(Path(t).iterdir()),[legacy])
            self.assertEqual(len(calls),1)
            self.assertEqual(calls[0][0][1],'run')
            self.assertNotIn('--profile',calls[0][0])
            self.assertNotIn(key,out.getvalue())
            self.assertNotIn('[READY]',out.getvalue().split('按 Ctrl+C')[-1])
    def test_readiness(self):
        for x in (True,False):
            with patch.object(f,'ready',return_value=x),contextlib.redirect_stdout(io.StringIO()) as out:
                p=MagicMock()
                p.poll.side_effect=[None,None,0] if x else [None,0]
                p.returncode=0
                f.monitor(p,None)
                self.assertEqual('[READY]' in out.getvalue(),x)
    def test_protocol(self):f.probe_mcp(sys.executable)
