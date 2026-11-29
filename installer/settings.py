"""Keep Claude's updater from racing the versioned FreeAiTek installer."""
import json, os, tempfile
from pathlib import Path
from core.runtime import paths
from backup.manager import create_backup

def disable_self_updates():
    settings=paths()['claude_home']/'settings.json'
    settings.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    data={}
    if settings.exists():
        try: data=json.loads(settings.read_text())
        except (OSError,json.JSONDecodeError) as e: raise RuntimeError('settings.json não é JSON válido; instalação preservada, corrija ou faça backup antes de continuar.') from e
        if not isinstance(data,dict): raise RuntimeError('settings.json não contém um objeto JSON; instalação preservada.')
        create_backup()
    data['autoUpdates']=False
    target=settings.resolve() if settings.is_symlink() else settings
    fd,tmp=tempfile.mkstemp(prefix='.fta-settings-',dir=target.parent)
    try:
        with os.fdopen(fd,'w') as f: json.dump(data,f,indent=2); f.write('\n')
        os.chmod(tmp,0o600); os.replace(tmp,target)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
