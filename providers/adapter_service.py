"""Local HTTP service and lifecycle management for the protocol adapter."""
import json, os, signal, socket, subprocess, sys, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from core.runtime import paths
from config.secrets import read_key
from config.store import load
from .openai_adapter import AdapterError, forward, open_stream, openai_stream_to_anthropic, openai_to_anthropic

HOST, PORT = "127.0.0.1", int(os.environ.get('FTA_ADAPTER_PORT','8765'))
PROJECT_ROOT=Path(__file__).resolve().parents[1]
_PROCESS_HANDLES={}

def _files():
    p=paths(); return p['root']/'adapter.pid', p['root']/'adapter.token'

def _client_dir(): return paths()['root']/'adapter-clients'

def _token():
    pid, token = _files()
    try: return token.read_text().strip()
    except OSError: return ''

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def _send(self, status, obj, content_type='application/json'):
        raw=json.dumps(obj).encode(); self.send_response(status); self.send_header('Content-Type',content_type); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self):
        path=self.path.split('?',1)[0]
        if path == '/health': return self._send(200, {'status':'ok'})
        if path == '/v1/models': return self._send(200, {'data':[{'id':load().get('model','')}], 'object':'list'})
        self._send(404, {'error':{'type':'not_found','message':'Rota não encontrada.'}})
    def do_POST(self):
        if self.path.split('?',1)[0] != '/v1/messages': return self._send(404, {'error':{'type':'not_found','message':'Rota não encontrada.'}})
        expected=_token()
        if not expected or (self.headers.get('x-api-key','') or self.headers.get('authorization','').removeprefix('Bearer ')) != expected: return self._send(401, {'error':{'type':'authentication_error','message':'Token local inválido.'}})
        try:
            body=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))))
            cfg=load(); key=read_key()
            if not key: raise AdapterError('Credencial do provedor não configurada.')
            if body.get('stream'):
                upstream=open_stream(body,cfg['endpoint'],key)
                self.send_response(200); self.send_header('Content-Type','text/event-stream'); self.send_header('Cache-Control','no-cache'); self.end_headers()
                self._streaming_started=True
                try:
                    for name,event in openai_stream_to_anthropic(upstream,body.get('model',cfg.get('model',''))):
                        self.wfile.write((f'event: {name}\ndata: {json.dumps(event)}\n\n').encode()); self.wfile.flush()
                finally: upstream.close()
            else:
                converted=openai_to_anthropic(forward(body,cfg['endpoint'],key),body.get('model',cfg.get('model','')))
                self._send(200,converted)
        except (ValueError, KeyError, AdapterError) as e:
            if getattr(self,'_streaming_started',False):
                data={'type':'error','error':{'type':'api_error','message':str(e)}}
                self.wfile.write((f'event: error\ndata: {json.dumps(data)}\n\n').encode()); self.wfile.flush()
            else:
                status=e.http_status if isinstance(e,AdapterError) else 400
                kind={401:'authentication_error',404:'not_found_error',429:'rate_limit_error',502:'api_error',504:'api_error'}.get(status,'invalid_request_error')
                self._send(status, {'type':'error','error':{'type':kind,'message':str(e)}})
        except Exception as e:
            if getattr(self,'_streaming_started',False):
                data={'type':'error','error':{'type':'api_error','message':f'Falha de streaming ({type(e).__name__}).'}}
                self.wfile.write((f'event: error\ndata: {json.dumps(data)}\n\n').encode()); self.wfile.flush()
            else: self._send(502, {'type':'error','error':{'type':'api_error','message':f'Falha interna do adaptador ({type(e).__name__}).'}})

class Server(ThreadingHTTPServer): allow_reuse_address=True; daemon_threads=True

def anthropic_sse_events(message):
    start={k:v for k,v in message.items() if k not in ('content','stop_reason','stop_sequence')}
    start['content']=[]; start['stop_reason']=None; start['stop_sequence']=None; start['usage']={**start.get('usage',{}),'output_tokens':0}
    yield 'message_start',{'type':'message_start','message':start}
    for i,block in enumerate(message.get('content',[])):
        initial=dict(block)
        if block.get('type')=='text': initial['text']=''
        elif block.get('type')=='tool_use': initial['input']={}
        yield 'content_block_start',{'type':'content_block_start','index':i,'content_block':initial}
        if block.get('type')=='text': yield 'content_block_delta',{'type':'content_block_delta','index':i,'delta':{'type':'text_delta','text':block['text']}}
        elif block.get('type')=='tool_use': yield 'content_block_delta',{'type':'content_block_delta','index':i,'delta':{'type':'input_json_delta','partial_json':json.dumps(block.get('input',{}),ensure_ascii=False,separators=(',',':'))}}
        yield 'content_block_stop',{'type':'content_block_stop','index':i}
    yield 'message_delta',{'type':'message_delta','delta':{'stop_reason':message.get('stop_reason'),'stop_sequence':None},'usage':{'output_tokens':message.get('usage',{}).get('output_tokens',0)}}
    yield 'message_stop',{'type':'message_stop'}

def serve():
    server=Server((HOST,PORT),Handler)
    stopping=__import__('threading').Event()
    def reap_when_unused():
        while not stopping.wait(.5):
            managed=paths()['root']/'adapter.managed'
            if managed.exists() and active_clients()==0:
                server.shutdown()
                return
    watcher=__import__('threading').Thread(target=reap_when_unused,daemon=True); watcher.start()
    try: server.serve_forever(poll_interval=.3)
    finally:
        stopping.set(); server.server_close()
        managed=paths()['root']/'adapter.managed'
        if managed.exists() and active_clients()==0: managed.unlink(missing_ok=True)

def health():
    try:
        with urllib.request.urlopen(f'http://{HOST}:{PORT}/health',timeout=1) as r: return r.status==200
    except Exception: return False

def start_service():
    if health(): return False
    pidfile, tokenfile=_files(); pidfile.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        try: s.bind((HOST,PORT))
        except OSError as e: raise RuntimeError(f'Porta local {PORT} ocupada por outro processo; serviço não iniciado.') from None
    import secrets
    token=secrets.token_urlsafe(32); fd=os.open(tokenfile,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(fd,'w') as f: f.write(token)
    env=os.environ.copy(); env['LD_PRELOAD']=''
    proc=subprocess.Popen([sys.executable,'-m','providers.adapter_service','--serve'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL, start_new_session=True, env=env, cwd=PROJECT_ROOT)
    _PROCESS_HANDLES[proc.pid]=proc
    pidfile.write_text(str(proc.pid)); pidfile.chmod(0o600)
    for _ in range(40):
        if health(): return True
        if proc.poll() is not None: break
        time.sleep(.1)
    stop_service(); raise RuntimeError('Adaptador não respondeu após a inicialização.')

def stop_service():
    pidfile, tokenfile=_files()
    try: pid=int(pidfile.read_text().strip())
    except (OSError,ValueError): pid=None
    if pid:
        try:
            cmdline=Path(f'/proc/{pid}/cmdline').read_bytes().replace(b'\0',b' ').decode(errors='ignore')
        except OSError: cmdline=''
        if 'providers.adapter_service' not in cmdline:
            pid=None
    if pid:
        try: os.kill(pid,signal.SIGTERM)
        except ProcessLookupError: pass
        for _ in range(20):
            try: os.kill(pid,0)
            except ProcessLookupError: break
            time.sleep(.1)
        else:
            try: os.kill(pid,signal.SIGKILL)
            except ProcessLookupError: pass
        child=_PROCESS_HANDLES.pop(pid,None)
        if child:
            try: child.wait(timeout=3)
            except subprocess.TimeoutExpired: pass
    pidfile.unlink(missing_ok=True); tokenfile.unlink(missing_ok=True)

def _prune_clients():
    directory=_client_dir(); directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    for lease in directory.iterdir():
        try: os.kill(int(lease.name),0)
        except (ProcessLookupError,ValueError): lease.unlink(missing_ok=True)
        except PermissionError: pass

def active_clients():
    _prune_clients()
    return len(list(_client_dir().iterdir()))

def start_client():
    """Start or reuse the daemon and take a lease for this FTA parent process."""
    import fcntl
    root=paths()['root']; lockpath=root/'adapter.lifecycle.lock'; lockpath.touch(mode=0o600,exist_ok=True)
    with lockpath.open('r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        started=start_service()
        directory=_client_dir(); directory.mkdir(parents=True,exist_ok=True,mode=0o700)
        lease=directory/str(os.getpid()); lease.write_text(str(os.getpid())); lease.chmod(0o600)
        if started: (root/'adapter.managed').write_text('1')
        return lease

def stop_client(lease):
    import fcntl
    root=paths()['root']; lockpath=root/'adapter.lifecycle.lock'; lockpath.touch(mode=0o600,exist_ok=True)
    with lockpath.open('r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        Path(lease).unlink(missing_ok=True); _prune_clients()
        directory=_client_dir()
        if (root/'adapter.managed').exists() and not any(directory.iterdir()):
            stop_service(); (root/'adapter.managed').unlink(missing_ok=True)

def main():
    if len(sys.argv)>1 and sys.argv[1]=='--serve': serve()
if __name__=='__main__': main()
