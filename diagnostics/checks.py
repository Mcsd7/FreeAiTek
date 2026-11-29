import os, platform, shutil, socket, subprocess
from pathlib import Path
from core.runtime import paths,is_termux

def _version(command):
    try:
        r=subprocess.run([command,'--version'],capture_output=True,text=True,timeout=3)
        return (r.stdout or r.stderr).splitlines()[0][:100]
    except Exception: return 'ausente'

def _termux_version():
    if not shutil.which('termux-info'): return 'indisponível (termux-info ausente)'
    try:
        output=subprocess.run(['termux-info'],capture_output=True,text=True,timeout=4).stdout
        for line in output.splitlines():
            if 'TERMUX_VERSION' in line.upper() or 'TERMUX_APP' in line.upper(): return line.strip()[:120]
        return 'não identificada'
    except Exception: return 'falha ao consultar'

def diagnose():
    p=paths(); prefix=os.environ.get('PREFIX','')
    android=os.environ.get('ANDROID_VERSION','')
    if not android and shutil.which('getprop'):
        try: android=subprocess.run(['getprop','ro.build.version.release'],capture_output=True,text=True,timeout=2).stdout.strip()
        except Exception: pass
    try:
        from config.store import load
        cfg=load()
    except Exception: cfg={}
    try:
        from providers.adapter_service import health,PORT
        alive=health(); adapter='ativo' if alive else 'inativo'
    except Exception: alive=False; adapter='erro'; PORT='?'
    if alive: port_status='serviço respondendo'
    else:
        try:
            with socket.socket() as probe: probe.bind(('127.0.0.1',PORT))
            port_status='livre'
        except (OSError,TypeError): port_status='ocupada por outro processo'
    process='não detectado'
    try:
        pid=int((p['root']/'adapter.pid').read_text())
        cmd=Path(f'/proc/{pid}/cmdline').read_bytes().replace(b'\0',b' ').decode(errors='ignore')
        process=f'adaptador PID {pid}' if 'providers.adapter_service' in cmd else 'PID antigo'
    except Exception: pass
    secret=p['root']/'secrets'/'api_key'
    try:
        claude=subprocess.run([str(p['binary']),'--version'],capture_output=True,text=True,timeout=5,env={**os.environ,'LD_PRELOAD':''}).stdout.strip()[:100] if p['binary'].exists() else 'ausente'
    except Exception: claude='falha ao consultar'
    provider_connection='não testada'
    if cfg.get('provider') in ('groq','openai-compatible'):
        try:
            from config.secrets import read_key
            from providers.openai_adapter import list_models
            models=list_models(cfg['endpoint'],read_key())
            provider_connection='acessível; modelo disponível' if cfg.get('model') in models else 'acessível; modelo não listado'
        except Exception as e: provider_connection=f'falha ({type(e).__name__}: {str(e)[:100]})'
    return {
      'Termux':f'sim ({prefix})' if is_termux() else 'não detectado (use Termux nativo)','Versão Termux':_termux_version(),
      'Arquitetura':platform.machine(),'Android':android or 'desconhecida','Python':platform.python_version(),
      'Node.js':_version('node'),'Claude Code':claude,'Provedor':cfg.get('provider','não configurado'),
      'Modelo':cfg.get('model','não definido'),'Estado do adaptador':adapter,
      'Porta local':f'{PORT}: {port_status}',
      'Conectividade':f'adaptador local {"respondendo" if alive else "inativo"}; provedor {provider_connection}','Permissões credencial':oct(secret.stat().st_mode & 0o777) if secret.exists() else 'não configurada',
      'Processos ativos':process,'pkg':shutil.which('pkg') or 'ausente',
      'patchelf-glibc':str(Path(prefix,'glibc/bin/patchelf').exists()) if prefix else 'ausente',
      'glibc-runner':'presente' if prefix and (Path(prefix)/'glibc/lib/ld-linux-aarch64.so.1').exists() else 'ausente',
      'Claude instalado':str(p['binary'].is_file()),'Espaço livre (bytes)':shutil.disk_usage(p['root'].parent).free,'Armazenamento FTA':str(p['root'])}
