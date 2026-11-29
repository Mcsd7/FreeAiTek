import json, os, tempfile
from pathlib import Path
from core.runtime import paths

def load():
    p=paths()['config']
    if not p.exists(): return {'provider':'anthropic','endpoint':'https://api.anthropic.com'}
    try: return json.loads(p.read_text())
    except (OSError,json.JSONDecodeError) as e: raise RuntimeError('Configuração FTA inválida; preserve o arquivo e use backup/reparo.') from e

def save(data):
    p=paths()['config']; p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():
        from backup.manager import create_backup
        create_backup()
    fd,tmp=tempfile.mkstemp(prefix='.config-',dir=p.parent)
    try:
        with os.fdopen(fd,'w') as f: json.dump(data,f,indent=2); f.write('\n')
        os.chmod(tmp,0o600); os.replace(tmp,p)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
