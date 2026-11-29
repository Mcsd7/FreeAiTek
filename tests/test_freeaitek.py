import hashlib, json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from core import runtime
from installer import download
from installer import install as installer
from backup import manager
from updater import update as updater
from providers.anthropic import AnthropicProvider
from launcher import start as launcher

class FreeAiTekTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.home=Path(self.tmp.name)
        self.env=patch.dict(os.environ,{'HOME':str(self.home),'FTA_HOME':str(self.home/'.freeaitek'),'PREFIX':str(self.home/'com.termux/files/usr')})
        self.env.start(); (self.home/'com.termux/files/usr').mkdir(parents=True)
    def tearDown(self): self.env.stop(); self.tmp.cleanup()
    def test_arm64_detection(self):
        with patch('core.runtime.platform.machine',return_value='aarch64'): self.assertEqual(runtime.architecture(),'aarch64')
    def test_termux_detection(self): self.assertTrue(runtime.is_termux())
    def test_dependencies_detection(self):
        with patch('shutil.which',side_effect=lambda x:'/bin/'+x if x=='curl' else None):
            from diagnostics.checks import diagnose
            d=diagnose(); self.assertIn('pkg',d); self.assertEqual(d['pkg'],'ausente')
    def test_download_sha256_must_match(self):
        data=b'fake official payload'; digest=hashlib.sha256(data).hexdigest()
        response=MagicMock(); response.__enter__.return_value=response; response.__exit__.return_value=False; response.read.side_effect=[data,b'']
        with patch.object(download,'get',return_value=json.dumps({'platforms':{'linux-arm64':{'checksum':digest}}}).encode()), patch('urllib.request.urlopen',return_value=response):
            out=self.home/'bin'; download.fetch_binary('1.2.3',out); self.assertEqual(out.read_bytes(),data)
        response=MagicMock(); response.__enter__.return_value=response; response.__exit__.return_value=False; response.read.side_effect=[data,b'']
        with patch.object(download,'get',return_value=json.dumps({'platforms':{'linux-arm64':{'checksum':'0'*64}}}).encode()), patch('urllib.request.urlopen',return_value=response):
            with self.assertRaises(RuntimeError): download.fetch_binary('1.2.4',self.home/'bad')
    def test_install_rejects_wrong_platform(self):
        with patch.object(installer,'is_termux',return_value=True), patch.object(installer,'architecture',return_value='x86_64'):
            with self.assertRaises(RuntimeError): installer.preflight()
    def test_launch_requires_binary(self):
        with self.assertRaisesRegex(RuntimeError,'não instalado'): launcher.start([])
    def test_api_validation_never_leaks_key_in_error(self):
        p=AnthropicProvider()
        error=__import__('urllib').error.HTTPError('url',401,'bad',{},None)
        with patch('urllib.request.urlopen',side_effect=error):
            with self.assertRaises(RuntimeError) as e: p.validate('secret-sample')
        error.close()
        self.assertNotIn('secret-sample',str(e.exception))
    def test_update_delegates_to_installer(self):
        with patch('updater.update.create_backup'), patch('updater.update.install',return_value='1.2.3') as fn:
            self.assertEqual(updater.update(),'1.2.3'); fn.assert_called_once()
    def test_rollback_activates_prior_version(self):
        p=runtime.paths(); p['versions'].mkdir(parents=True); old=p['versions']/'1.0.0'; new=p['versions']/'2.0.0'; old.mkdir(); new.mkdir(); (old/'claude').touch(); (new/'claude').touch()
        (p['root']/'current').symlink_to(new)
        self.assertEqual(updater.rollback(),'1.0.0'); self.assertEqual(p['binary'].resolve(),old/'claude')
    def test_backup_restore_preserves_previous_state(self):
        p=runtime.paths(); p['root'].mkdir(parents=True,exist_ok=True); p['claude_home'].mkdir(exist_ok=True); (p['claude_home']/'prefs').write_text('before')
        archive=manager.create_backup(); (p['claude_home']/'prefs').write_text('after')
        manager.restore(archive); self.assertEqual((p['claude_home']/'prefs').read_text(),'before')
    def test_uninstall_requires_exact_confirmation(self):
        from core.cli import uninstall
        p=runtime.paths(); p['root'].mkdir(parents=True,exist_ok=True); (p['root']/'keep').write_text('x')
        with patch('builtins.input',return_value='no'): uninstall()
        self.assertTrue((p['root']/'keep').exists())

    def test_install_promotes_verified_staged_version(self):
        from subprocess import CompletedProcess
        prefix=Path(os.environ['PREFIX']); loader=prefix/'glibc/lib/ld-linux-aarch64.so.1'; patchelf=prefix/'glibc/bin/patchelf'
        loader.parent.mkdir(parents=True); loader.touch(); patchelf.parent.mkdir(parents=True); patchelf.touch()
        def fake_fetch(version,target): target.parent.mkdir(parents=True,exist_ok=True); target.write_bytes(b'binary'); return 'abc'
        with patch.object(installer,'preflight'), patch.object(installer,'latest_version',return_value='3.4.5'), patch.object(installer,'fetch_binary',side_effect=fake_fetch), patch.object(installer.shutil,'which',return_value='/bin/curl'), patch.object(installer,'run',return_value=CompletedProcess([],0,stdout='3.4.5\n',stderr='')):
            self.assertEqual(installer.install(),'3.4.5')
        p=runtime.paths(); self.assertEqual(p['binary'].read_bytes(),b'binary'); self.assertEqual(p['binary'].resolve().parent.name,'3.4.5'); self.assertFalse(json.loads((p['claude_home']/'settings.json').read_text())['autoUpdates'])

    def test_launch_passes_args_and_scoped_preload(self):
        p=runtime.paths(); p['binary'].parent.mkdir(parents=True); p['binary'].touch()
        from config import store
        store.save({'provider':'anthropic','auth_mode':'subscription'})
        with patch('launcher.start.os.execve',side_effect=RuntimeError('exec intercepted')) as ex:
            with self.assertRaisesRegex(RuntimeError,'intercepted'): launcher.start(['--version'])
        self.assertEqual(ex.call_args.args[1][-1],'--version'); self.assertEqual(ex.call_args.args[2]['LD_PRELOAD'],'')

    def test_api_success_is_a_real_provider_response(self):
        class Response:
            status=200
            def __enter__(self): return self
            def __exit__(self,*a): return False
        with patch('urllib.request.urlopen',return_value=Response()) as urlopen:
            self.assertTrue(AnthropicProvider().validate('fake-key'))
        self.assertEqual(urlopen.call_args.kwargs['timeout'],20)

    def test_uninstall_keeps_backup_and_claude_data(self):
        from core.cli import uninstall
        p=runtime.paths(); p['root'].mkdir(parents=True,exist_ok=True); (p['root']/'artifact').write_text('owned')
        p['claude_home'].mkdir(exist_ok=True); (p['claude_home']/'settings.json').write_text('{}')
        with patch('builtins.input',return_value='REMOVER'): uninstall()
        self.assertFalse(p['root'].exists()); self.assertTrue((p['claude_home']/'settings.json').exists())
        self.assertTrue(list((self.home/'.freeaitek-backups').glob('*.tar.gz')))
        self.assertIn(list((self.home/'.freeaitek-backups').glob('*.tar.gz'))[0],manager.list_backups())

    def test_dependency_installer_is_not_eager(self):
        with patch.object(installer,'is_termux',return_value=False):
            with self.assertRaises(RuntimeError): installer.preflight()

if __name__=='__main__': unittest.main()
