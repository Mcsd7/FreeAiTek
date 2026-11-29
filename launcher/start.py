import os,sys
from core.runtime import paths
from config.store import load
from config.secrets import read_key

def start(args):
    binary=paths()['binary']
    if not binary.exists(): raise RuntimeError('Claude Code não instalado; execute fta install.')
    env=os.environ.copy(); env['LD_PRELOAD']=''
    cfg=load(); key=read_key()
    for name in ('ANTHROPIC_API_KEY','ANTHROPIC_AUTH_TOKEN','ANTHROPIC_BASE_URL','ANTHROPIC_MODEL','CLAUDE_CODE_USE_BEDROCK','CLAUDE_CODE_USE_VERTEX','CLAUDE_CODE_USE_FOUNDRY'):
        env.pop(name,None)
    if cfg.get('auth_mode') == 'subscription':
        pass
    elif cfg.get('provider')=='anthropic-compatible':
        env['ANTHROPIC_BASE_URL']=cfg['endpoint'].rstrip('/')
        env['ANTHROPIC_MODEL']=cfg['model']
        if key: env['ANTHROPIC_API_KEY']=key
    elif key and cfg.get('auth_mode','api')=='api': env['ANTHROPIC_API_KEY']=key
    os.execve(str(binary),[str(binary),*args],env)
