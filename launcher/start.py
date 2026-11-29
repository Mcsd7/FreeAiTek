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
    elif cfg.get('provider') in ('groq','openai-compatible'):
        if not cfg.get('endpoint') or not cfg.get('model') or not read_key():
            raise RuntimeError('Provedor OpenAI-compatible incompleto. Configure endpoint, modelo e chave em fta providers.')
        from providers.adapter_service import start_client,stop_client,PORT
        lease=start_client()
        try:
            token_path=paths()['root']/'adapter.token'
            env['ANTHROPIC_BASE_URL']=f'http://127.0.0.1:{PORT}'
            env['ANTHROPIC_AUTH_TOKEN']=token_path.read_text().strip()
            env['ANTHROPIC_MODEL']=cfg['model']
            env['ANTHROPIC_DEFAULT_OPUS_MODEL']=cfg['model']
            env['ANTHROPIC_DEFAULT_SONNET_MODEL']=cfg['model']
            env['ANTHROPIC_DEFAULT_HAIKU_MODEL']=cfg['model']
            # Unknown gateway aliases are treated as current Claude models by the CLI.
            # Keep unsupported adaptive reasoning and beta tool-search fields off.
            env['CLAUDE_CODE_DISABLE_ADAPTIVE_THINKING']='1'
            env['CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS']='1'
            import subprocess
            return subprocess.run([str(binary),*args],env=env).returncode
        finally: stop_client(lease)
    elif cfg.get('provider')=='anthropic-compatible':
        env['ANTHROPIC_BASE_URL']=cfg['endpoint'].rstrip('/')
        env['ANTHROPIC_MODEL']=cfg['model']
        if key: env['ANTHROPIC_API_KEY']=key
    elif key and cfg.get('auth_mode','api')=='api': env['ANTHROPIC_API_KEY']=key
    os.execve(str(binary),[str(binary),*args],env)
