import json, os, socket, tempfile, unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from providers.openai_adapter import AdapterError, anthropic_to_openai, openai_to_anthropic, forward, open_stream, openai_stream_to_anthropic, list_models
from providers import adapter_service
from backup import manager
from core.runtime import paths
from config.secrets import write_key, read_key, clear_key
from config.store import save, load
from updater import adapter as adapter_updater


class AdapterConversionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.env=patch.dict(os.environ,{'HOME':self.tmp.name,'FTA_HOME':str(Path(self.tmp.name)/'.freeaitek')}); self.env.start()
    def tearDown(self): self.env.stop(); self.tmp.cleanup()

    def test_messages_and_parameters(self):
        got=anthropic_to_openai({'model':'m','max_tokens':20,'system':'you','temperature':0.2,'stop_sequences':['x'],'messages':[{'role':'user','content':'hello'}]})
        self.assertEqual(got['messages'],[{'role':'system','content':'you'},{'role':'user','content':'hello'}])
        self.assertEqual(got['max_tokens'],20); self.assertEqual(got['stop'],['x']); self.assertFalse(got['stream'])

    def test_tool_calls_round_trip(self):
        body={'model':'m','max_tokens':10,'tools':[{'name':'read','description':'read file','input_schema':{'type':'object','properties':{'p':{'type':'string'}}}}],'messages':[{'role':'assistant','content':[{'type':'text','text':'I will inspect.'},{'type':'tool_use','id':'call_1','name':'read','input':{'p':'a'}},{'type':'tool_use','id':'call_2','name':'read','input':{'p':'b'}}]},{'role':'user','content':[{'type':'tool_result','tool_use_id':'call_1','content':'one'},{'type':'tool_result','tool_use_id':'call_2','content':[{'type':'text','text':'two'}]}]},{'role':'assistant','content':'Both files are read.'},{'role':'user','content':'Summarize.'}]}
        out=anthropic_to_openai(body)
        self.assertEqual(len(out['messages'][0]['tool_calls']),2)
        self.assertEqual(json.loads(out['messages'][0]['tool_calls'][1]['function']['arguments']),{'p':'b'})
        self.assertEqual([m['tool_call_id'] for m in out['messages'][1:3]],['call_1','call_2'])
        self.assertEqual(out['messages'][3:], [{'role':'assistant','content':'Both files are read.'},{'role':'user','content':'Summarize.'}])
        msg=openai_to_anthropic({'id':'cmpl','choices':[{'message':{'content':'','tool_calls':[{'id':'call_2','function':{'name':'read','arguments':'{"p":"a"}'}}]},'finish_reason':'tool_calls'}]},'m')
        self.assertEqual(msg['stop_reason'],'tool_use'); self.assertEqual(msg['content'][0]['input'],{'p':'a'})

    def test_response_text_and_usage(self):
        got=openai_to_anthropic({'id':'x','choices':[{'message':{'content':'hi'},'finish_reason':'stop'}],'usage':{'prompt_tokens':2,'completion_tokens':3}},'m')
        self.assertEqual(got['content'],[{'type':'text','text':'hi'}]); self.assertEqual(got['usage']['output_tokens'],3)

    def test_stream_contract_and_unsupported_features(self):
        got=anthropic_to_openai({'model':'m','max_tokens':10,'stream':True,'messages':[{'role':'user','content':'x'}]})
        self.assertTrue(got['stream'])
        with self.assertRaisesRegex(AdapterError,'Imagens'): anthropic_to_openai({'model':'m','messages':[{'role':'user','content':[{'type':'image'}]}]})
        with self.assertRaisesRegex(AdapterError,'thinking'): anthropic_to_openai({'model':'m','thinking':{},'messages':[]})
        with self.assertRaisesRegex(AdapterError,'strict'): anthropic_to_openai({'model':'m','messages':[{'role':'user','content':'x'}],'tools':[{'name':'t','strict':True,'input_schema':{}}]})

    def test_gpt_oss_effort_and_tool_serialization_options(self):
        got=anthropic_to_openai({'model':'openai/gpt-oss-120b','max_tokens':2,'output_config':{'effort':'high'},'tool_choice':{'type':'auto','disable_parallel_tool_use':True},'tools':[{'name':'t','input_schema':{'type':'object'}}],'messages':[{'role':'user','content':'x'}]})
        self.assertEqual(got['reasoning_effort'],'high'); self.assertFalse(got['parallel_tool_calls'])

    def test_http_errors_are_sanitized(self):
        cases={401:('autenticação rejeitada',401),403:('autenticação rejeitada',403),404:('modelo indisponível',404),429:('limite do provedor atingido',429),502:('provedor retornou erro',502),500:('provedor retornou erro',500)}
        for status,(expected,preserved_status) in cases.items():
            error=__import__('urllib').error.HTTPError('url',status,'bad',{},None)
            with patch('urllib.request.urlopen',side_effect=error):
                with self.assertRaisesRegex(AdapterError,expected) as caught: forward({'model':'m','messages':[]},'https://x/v1','FAKE_SECRET')
            self.assertEqual(caught.exception.http_status,preserved_status)
            self.assertNotIn('FAKE_SECRET',str(caught.exception))
            error.close()
        with patch('urllib.request.urlopen',side_effect=TimeoutError()):
            with self.assertRaisesRegex(AdapterError,'TimeoutError'): forward({'model':'m','messages':[]},'https://x/v1','FAKE_SECRET')
        with patch('urllib.request.urlopen',side_effect=__import__('urllib').error.URLError('offline')):
            with self.assertRaisesRegex(AdapterError,'URLError'): forward({'model':'m','messages':[]},'https://x/v1','FAKE_SECRET')

    def test_stream_http_errors_preserve_auth_and_gateway_statuses(self):
        import urllib.error
        for status in (401,403,404,429,502):
            error=urllib.error.HTTPError('url',status,'failed',{},None)
            with patch('urllib.request.urlopen',side_effect=error):
                with self.assertRaises(AdapterError) as caught: open_stream({'model':'m','messages':[]},'https://x/v1','FAKE_SECRET')
            self.assertEqual(caught.exception.http_status,status)
            error.close()

    def test_upstream_payload_and_model_listing(self):
        response=MagicMock(); response.__enter__.return_value=response; response.__exit__.return_value=False
        response.read.return_value=json.dumps({'id':'x','choices':[{'message':{'content':'ok'},'finish_reason':'stop'}]}).encode()
        body={'model':'openai/gpt-oss-120b','max_tokens':44,'messages':[{'role':'user','content':'hi'}]}
        with patch('urllib.request.urlopen',return_value=response) as request: forward(body,'https://api.groq.com/openai/v1','FAKE_SECRET')
        payload=json.loads(request.call_args.args[0].data)
        self.assertEqual(payload['model'],'openai/gpt-oss-120b'); self.assertEqual(payload['max_tokens'],44); self.assertFalse(payload['stream'])
        response.read.return_value=b''
        with patch('urllib.request.urlopen',return_value=response) as request: open_stream(body,'https://api.groq.com/openai/v1','FAKE_SECRET')
        self.assertTrue(json.loads(request.call_args.args[0].data)['stream']); response.close()
        response.read.return_value=json.dumps({'data':[{'id':'openai/gpt-oss-120b'}]}).encode()
        with patch('urllib.request.urlopen',return_value=response): self.assertEqual(list_models('https://api.groq.com/openai/v1','FAKE_SECRET'),['openai/gpt-oss-120b'])
        error=__import__('urllib').error.HTTPError('url',404,'missing',{},None)
        with patch('urllib.request.urlopen',side_effect=error):
            with self.assertRaisesRegex(AdapterError,'listar modelos'): list_models('https://x/v1','FAKE_SECRET')
        error.close()

    def test_models_listing_is_optional_for_common_failures(self):
        import urllib.error
        for status in (403,404):
            error=urllib.error.HTTPError('url',status,'unavailable',{},None)
            with patch('urllib.request.urlopen',side_effect=error):
                with self.assertRaises(AdapterError): list_models('https://x/v1','FAKE_SECRET')
            error.close()
        with patch('urllib.request.urlopen',side_effect=urllib.error.URLError('offline')):
            with self.assertRaisesRegex(AdapterError,'Falha ao listar modelos'): list_models('https://x/v1','FAKE_SECRET')

    def test_real_chat_completion_success_auth_model_and_invalid_response(self):
        import urllib.error
        body={'model':'openai/gpt-oss-120b','max_tokens':1,'messages':[{'role':'user','content':'OK'}]}
        response=MagicMock(); response.__enter__.return_value=response; response.__exit__.return_value=False
        response.read.return_value=json.dumps({'choices':[{'message':{'content':'OK'},'finish_reason':'stop'}]}).encode()
        with patch('urllib.request.urlopen',return_value=response):
            result=openai_to_anthropic(forward(body,'https://x/v1','FAKE_SECRET'),'m')
        self.assertEqual(result['content'][0]['text'],'OK')
        for status, message in ((401,'autenticação rejeitada'),(403,'autenticação rejeitada'),(404,'modelo indisponível')):
            error=urllib.error.HTTPError('url',status,'failed',{},None)
            with patch('urllib.request.urlopen',side_effect=error):
                with self.assertRaisesRegex(AdapterError,message) as caught: forward(body,'https://x/v1','FAKE_SECRET')
            self.assertNotIn('FAKE_SECRET',str(caught.exception)); error.close()
        response.read.return_value=b'{broken'
        with patch('urllib.request.urlopen',return_value=response):
            with self.assertRaisesRegex(AdapterError,'JSON inválido'): forward(body,'https://x/v1','FAKE_SECRET')
        with self.assertRaisesRegex(AdapterError,'sem choices'):
            openai_to_anthropic({},'m')
        response.read.return_value=json.dumps({'choices':[{'message':{'content':42}}]}).encode()
        with patch('urllib.request.urlopen',return_value=response):
            with self.assertRaisesRegex(AdapterError,'conteúdo inválido'):
                openai_to_anthropic(forward(body,'https://x/v1','FAKE_SECRET'),'m')

    def test_openai_sse_is_translated_incrementally_with_tool_json(self):
        chunks=[
          {'id':'stream-1','choices':[{'delta':{'content':'hello'},'finish_reason':None}]},
          {'id':'stream-1','choices':[{'delta':{'tool_calls':[{'index':0,'id':'call-x','type':'function','function':{'name':'lookup','arguments':'{"x"'}}]},'finish_reason':None}]},
          {'id':'stream-1','choices':[{'delta':{'tool_calls':[{'index':0,'function':{'arguments':':1}'}}]},'finish_reason':None}]},
          {'id':'stream-1','choices':[{'delta':{},'finish_reason':'tool_calls'}]},
          {'id':'stream-1','choices':[],'usage':{'prompt_tokens':4,'completion_tokens':5}},
        ]
        class Stream:
            def __iter__(self):
                for item in chunks: yield ('data: '+json.dumps(item)+'\n\n').encode()
                yield b'data: [DONE]\n\n'
            def close(self): pass
        events=list(openai_stream_to_anthropic(Stream(),'m'))
        self.assertEqual(events[0][0],'message_start'); self.assertEqual(events[-1][0],'message_stop')
        deltas=[e[1]['delta'] for e in events if e[0]=='content_block_delta']
        self.assertEqual(''.join(d['partial_json'] for d in deltas if d['type']=='input_json_delta'),' {"x":1}'.strip())
        self.assertEqual(events[-2][1]['delta']['stop_reason'],'tool_use')

    def test_sse_sequence_ends_cleanly(self):
        message={'id':'m','type':'message','role':'assistant','model':'gpt-oss','content':[{'type':'text','text':'ok'},{'type':'tool_use','id':'t','name':'run','input':{'x':1}}],'stop_reason':'tool_use','stop_sequence':None,'usage':{'input_tokens':2,'output_tokens':3}}
        events=list(adapter_service.anthropic_sse_events(message))
        self.assertEqual(events[0][0],'message_start'); self.assertEqual(events[-1],('message_stop',{'type':'message_stop'}))
        self.assertEqual(events[-2][1]['delta']['stop_reason'],'tool_use')
        self.assertEqual([name for name,_ in events].count('content_block_start'),2)
        self.assertIsNone(events[0][1]['message']['stop_reason'])

    def test_model_config_and_secret_permissions_backup_restore(self):
        save({'provider':'groq','endpoint':'https://api.groq.com/openai/v1','model':'openai/gpt-oss-120b'})
        write_key('simulated-key'); p=paths(); secret=p['root']/'secrets'/'api_key'
        self.assertEqual(secret.stat().st_mode & 0o777,0o600)
        backup=manager.create_backup(); save({'provider':'groq','model':'changed'}); write_key('changed-secret')
        manager.restore(backup)
        self.assertEqual(load()['model'],'openai/gpt-oss-120b'); self.assertEqual(read_key(),'simulated-key')
        clear_key()

    def test_adapter_update_requires_clean_checkout_and_backs_up(self):
        dirty=MagicMock(returncode=0,stdout='?? private.txt\n')
        with patch.object(adapter_updater,'PROJECT_ROOT',Path(self.tmp.name)), patch('subprocess.run',return_value=dirty):
            with self.assertRaisesRegex(RuntimeError,'arquivos locais'): adapter_updater.update_adapter()
        calls=[MagicMock(returncode=0,stdout=''),MagicMock(returncode=0,stdout='abc123\n'),MagicMock(returncode=0),MagicMock(returncode=0),MagicMock(returncode=0),MagicMock(returncode=0,stdout='def456\n')]
        with patch.object(adapter_updater,'PROJECT_ROOT',Path(self.tmp.name)), patch.object(adapter_updater,'active_clients',return_value=0), patch.object(adapter_updater,'stop_service'), patch('updater.adapter.create_backup',return_value=Path('backup.tar.gz')), patch('subprocess.run',side_effect=calls) as run:
            self.assertEqual(adapter_updater.update_adapter(),'def456')
        self.assertEqual(run.call_count,6)

    def test_failed_groq_validation_restores_existing_credentials(self):
        from core import cli
        previous={'provider':'openai-compatible','endpoint':'https://old.example/v1','model':'old-model'}
        save(previous); write_key('previous-secret')
        with patch('builtins.input',return_value=''), patch('getpass.getpass',return_value='new-simulated-secret') as hidden, patch('core.cli.list_models',return_value=['openai/gpt-oss-120b']), patch('core.cli.validate_adapter',side_effect=RuntimeError('simulated adapter failure')):
            with self.assertRaisesRegex(RuntimeError,'simulated adapter failure'): cli.configure('g')
        hidden.assert_called_once()
        self.assertEqual(load(),previous); self.assertEqual(read_key(),'previous-secret')
        clear_key()

    def test_validate_adapter_uses_gpt_oss_low_effort_and_256_tokens(self):
        from core import cli
        token=paths()['root']/'adapter.token'; token.parent.mkdir(parents=True,exist_ok=True); token.write_text('local-token')
        response=MagicMock(); response.__enter__.return_value=response; response.__exit__.return_value=False
        response.read.return_value=json.dumps({'type':'message','content':[{'type':'text','text':'OK'}]}).encode()
        with patch('providers.adapter_service.start_service',return_value=False), patch('urllib.request.urlopen',return_value=response) as request:
            cli.validate_adapter({'model':'openai/gpt-oss-120b'},'api-key-must-not-appear')
        payload=json.loads(request.call_args.args[0].data)
        self.assertEqual(payload['max_tokens'],256)
        self.assertEqual(payload['output_config'],{'effort':'low'})
        self.assertNotIn('api-key-must-not-appear',request.call_args.args[0].data.decode())

    def test_validate_adapter_rejects_missing_or_invalid_content(self):
        from core import cli
        token=paths()['root']/'adapter.token'; token.parent.mkdir(parents=True,exist_ok=True); token.write_text('local-token')
        for body in ({'type':'message','content':[]},{'type':'message','content':[{'type':'text','text':''}]},{'type':'error'}):
            response=MagicMock(); response.__enter__.return_value=response; response.__exit__.return_value=False; response.read.return_value=json.dumps(body).encode()
            with patch('providers.adapter_service.start_service',return_value=False), patch('urllib.request.urlopen',return_value=response):
                with self.assertRaisesRegex(RuntimeError,'Anthropic Messages|conteúdo válido') as error:
                    cli.validate_adapter({'model':'openai/gpt-oss-120b'},'private-api-key')
                self.assertNotIn('private-api-key',str(error.exception))

    def test_validate_adapter_sanitizes_authentication_errors(self):
        from core import cli
        import urllib.error
        token=paths()['root']/'adapter.token'; token.parent.mkdir(parents=True,exist_ok=True); token.write_text('local-token')
        for status in (401,403):
            error=urllib.error.HTTPError('url',status,'denied',{},None)
            with patch('providers.adapter_service.start_service',return_value=False), patch('urllib.request.urlopen',side_effect=error):
                with self.assertRaisesRegex(RuntimeError,'autenticação rejeitada') as caught:
                    cli.validate_adapter({'model':'openai/gpt-oss-120b'},'private-api-key')
                self.assertNotIn('private-api-key',str(caught.exception))
            error.close()

    def test_validate_adapter_displays_sanitized_local_error_message(self):
        from core import cli
        import urllib.error
        token=paths()['root']/'adapter.token'; token.parent.mkdir(parents=True,exist_ok=True); token.write_text('local-token')
        secret='must-never-be-shown'
        body=json.dumps({'type':'error','error':{'message':f'autenticação rejeitada ({secret})'}}).encode()
        for status in (401,403):
            error=urllib.error.HTTPError('local',status,'denied',{},None); error.read=lambda:body
            with patch('providers.adapter_service.start_service',return_value=False), patch('urllib.request.urlopen',side_effect=error):
                with self.assertRaisesRegex(RuntimeError,f'HTTP {status}') as caught:
                    cli.validate_adapter({'model':'openai/gpt-oss-120b'},secret)
            self.assertIn('autenticação rejeitada',str(caught.exception))
            self.assertIn('[REDACTED]',str(caught.exception))
            self.assertNotIn(secret,str(caught.exception))
            error.close()

    def test_groq_config_and_test_do_not_require_models_listing(self):
        from core import cli
        for _ in range(3):
            with patch('builtins.input',return_value=''), patch('getpass.getpass',return_value='temporary-secret'), patch('core.cli.list_models',side_effect=AdapterError('models unavailable')), patch('core.cli.validate_adapter') as validate, patch('core.cli.log'):
                cli.configure('g')
                validate.assert_called_once()
            self.assertEqual(load()['model'],'openai/gpt-oss-120b')
            self.assertEqual(read_key(),'temporary-secret')
            clear_key()
        save({'provider':'groq','endpoint':'https://api.groq.com/openai/v1','model':'manual-model'}); write_key('temporary-secret')
        with patch('core.cli.list_models',side_effect=AssertionError('must not list models')), patch('core.cli.validate_adapter') as validate:
            cli.test_connection()
        validate.assert_called_once()
        clear_key()


class ServiceLifecycleTests(unittest.TestCase):
    def setUp(self):
        import random
        self.tmp=tempfile.TemporaryDirectory(); self.port=20000+(os.getpid()+random.randint(0,10000))%30000
        self.env=patch.dict(os.environ,{'HOME':self.tmp.name,'FTA_HOME':str(Path(self.tmp.name)/'.freeaitek'),'FTA_ADAPTER_PORT':str(self.port)}); self.env.start()
        self.port_patch=patch.object(adapter_service,'PORT',self.port); self.port_patch.start()
    def tearDown(self):
        try: adapter_service.stop_service()
        finally: self.port_patch.stop(); self.env.stop(); self.tmp.cleanup()

    def test_start_health_stop_restart(self):
        self.assertTrue(adapter_service.start_service()); self.assertTrue(adapter_service.health())
        self.assertFalse(adapter_service.start_service())
        adapter_service.stop_service(); self.assertFalse(adapter_service.health())
        self.assertTrue(adapter_service.start_service()); adapter_service.stop_service()

    def test_port_occupied(self):
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); sock.bind((adapter_service.HOST,adapter_service.PORT)); sock.listen()
            with self.assertRaisesRegex(RuntimeError,'Porta local'): adapter_service.start_service()

    def test_authentication_and_anthropic_sse_shape(self):
        self.assertTrue(adapter_service.start_service())
        # Local endpoint rejects callers without the generated adapter token.
        import urllib.request, urllib.error
        req=urllib.request.Request(f'http://127.0.0.1:{adapter_service.PORT}/v1/messages',data=b'{}',method='POST')
        with self.assertRaises(urllib.error.HTTPError) as caught: urllib.request.urlopen(req)
        self.assertEqual(caught.exception.code,401)
        caught.exception.close()

    def test_existing_service_is_reused(self):
        self.assertTrue(adapter_service.start_service())
        self.assertFalse(adapter_service.start_service())

    def test_concurrent_client_leases_keep_service_until_last_exit(self):
        import subprocess, sys
        lease=adapter_service.start_client()
        peer=subprocess.Popen([sys.executable,'-c','import time; time.sleep(10)'])
        peerlease=adapter_service._client_dir()/str(peer.pid); peerlease.write_text(str(peer.pid))
        try:
            adapter_service.stop_client(lease)
            self.assertTrue(adapter_service.health())
            peer.terminate(); peer.wait(timeout=3)
            adapter_service.stop_client(peerlease)
            self.assertFalse(adapter_service.health())
        finally:
            if peer.poll() is None: peer.kill(); peer.wait()

    def test_full_local_messages_tool_cycle_and_sse(self):
        import threading, urllib.request
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        captured=[]
        class FakeGroq(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_POST(self):
                request=json.loads(self.rfile.read(int(self.headers['Content-Length']))); captured.append(request)
                if request.get('stream'):
                    chunks=[{'id':'stream','choices':[{'delta':{'content':'streamed'},'finish_reason':None}]},{'id':'stream','choices':[{'delta':{},'finish_reason':'stop'}]}]
                    body=''.join('data: '+json.dumps(chunk)+'\n\n' for chunk in chunks)+'data: [DONE]\n\n'
                    data=body.encode(); self.send_response(200); self.send_header('Content-Type','text/event-stream'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data); return
                if len(captured)==1:
                    answer={'id':'chat-1','choices':[{'message':{'content':None,'tool_calls':[{'id':'call-a','type':'function','function':{'name':'read','arguments':'{"path":"a"}'}},{'id':'call-b','type':'function','function':{'name':'read','arguments':'{"path":"b"}'}}]},'finish_reason':'tool_calls'}]}
                else: answer={'id':'chat-2','choices':[{'message':{'content':'Resumo concluído.'},'finish_reason':'stop'}]}
                data=json.dumps(answer).encode(); self.send_response(200); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
        upstream=ThreadingHTTPServer(('127.0.0.1',0),FakeGroq); thread=threading.Thread(target=upstream.serve_forever,daemon=True); thread.start()
        try:
            from config.store import save
            save({'provider':'openai-compatible','endpoint':f'http://127.0.0.1:{upstream.server_port}/v1','model':'simulated-gpt-oss'})
            write_key('simulated-only'); self.assertTrue(adapter_service.start_service()); token=(paths()['root']/'adapter.token').read_text().strip()
            endpoint=f'http://127.0.0.1:{adapter_service.PORT}/v1/messages?beta=true'; tools=[{'name':'read','input_schema':{'type':'object','properties':{'path':{'type':'string'}}}}]
            first={'model':'simulated-gpt-oss','max_tokens':20,'tools':tools,'messages':[{'role':'user','content':'Read a and b'}]}
            def post(payload):
                req=urllib.request.Request(endpoint,data=json.dumps(payload).encode(),headers={'content-type':'application/json','Authorization':'Bearer '+token})
                with urllib.request.urlopen(req,timeout=4) as response: return response.headers.get('Content-Type',''),response.read()
            _,raw=post(first); response=json.loads(raw)
            self.assertEqual(response['stop_reason'],'tool_use'); self.assertEqual([b['id'] for b in response['content']],['call-a','call-b'])
            second={'model':'simulated-gpt-oss','max_tokens':20,'messages':first['messages']+[{'role':'assistant','content':response['content']},{'role':'user','content':[{'type':'tool_result','tool_use_id':'call-a','content':'A'},{'type':'tool_result','tool_use_id':'call-b','content':'B'}]},{'role':'user','content':'Summarize'}]}
            _,raw=post(second); final=json.loads(raw); self.assertEqual(final['content'][0]['text'],'Resumo concluído.')
            self.assertEqual(len(captured[1]['messages'][1]['tool_calls']),2)
            self.assertEqual([m['tool_call_id'] for m in captured[1]['messages'][2:4]],['call-a','call-b'])
            stream={'model':'simulated-gpt-oss','max_tokens':10,'stream':True,'messages':[{'role':'user','content':'hello'}]}
            content_type,raw=post(stream); self.assertIn('text/event-stream',content_type)
            events=[line[7:] for line in raw.decode().splitlines() if line.startswith('event: ')]
            self.assertEqual(events[-1],'message_stop'); self.assertIn('message_start',events); self.assertIn('message_delta',events)
        finally:
            adapter_service.stop_service(); clear_key(); upstream.shutdown(); upstream.server_close(); thread.join(timeout=2)

    def test_launcher_scopes_environment_and_cleans_after_failure(self):
        from launcher import start as launcher
        from core.runtime import paths
        from config.store import save
        p=paths(); p['binary'].parent.mkdir(parents=True,exist_ok=True); p['binary'].touch()
        (p['root']/'adapter.token').write_text('local-token')
        save({'provider':'groq','model':'openai/gpt-oss-120b','endpoint':'https://api.groq.com/openai/v1'}); write_key('simulated-secret')
        original=os.environ.get('ANTHROPIC_BASE_URL')
        with patch('providers.adapter_service.start_client',return_value=p['root']/'lease') as start_client, patch('providers.adapter_service.stop_client') as stop_client, patch('subprocess.run',side_effect=RuntimeError('start failed')) as run:
            with self.assertRaisesRegex(RuntimeError,'start failed'): launcher.start([])
        start_client.assert_called_once(); stop_client.assert_called_once()
        childenv=run.call_args.kwargs['env']
        self.assertTrue(childenv['ANTHROPIC_BASE_URL'].startswith('http://127.0.0.1:'))
        self.assertEqual(childenv['ANTHROPIC_MODEL'],'openai/gpt-oss-120b')
        self.assertEqual(childenv['CLAUDE_CODE_DISABLE_ADAPTIVE_THINKING'],'1')
        self.assertEqual(childenv['CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS'],'1')
        self.assertEqual(os.environ.get('ANTHROPIC_BASE_URL'),original)
        clear_key()

    def test_launcher_refuses_missing_provider_credential_before_start(self):
        from launcher import start as launcher
        from core.runtime import paths
        from config.store import save
        p=paths(); p['binary'].parent.mkdir(parents=True,exist_ok=True); p['binary'].touch()
        save({'provider':'groq','model':'openai/gpt-oss-120b','endpoint':'https://api.groq.com/openai/v1'})
        clear_key()
        with patch('providers.adapter_service.start_client') as start_client:
            with self.assertRaisesRegex(RuntimeError,'chave'): launcher.start([])
        start_client.assert_not_called()

    def test_diagnostics_never_displays_credential_value(self):
        from diagnostics.checks import diagnose
        from config.store import save
        write_key('diagnostic-secret-must-not-appear')
        save({'provider':'groq','endpoint':'https://api.groq.com/openai/v1','model':'openai/gpt-oss-120b'})
        with patch('providers.openai_adapter.list_models',return_value=['openai/gpt-oss-120b']):
            result=diagnose()
        rendered=repr(result)
        self.assertNotIn('diagnostic-secret-must-not-appear',rendered)
        self.assertIn('Modelo',result); self.assertIn('Porta local',result)
        clear_key()


if __name__=='__main__': unittest.main()
