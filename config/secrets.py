import os
from core.runtime import paths

def key_path(): return paths()['root']/'secrets'/'api_key'
def write_key(value):
    p=key_path(); p.parent.mkdir(parents=True,exist_ok=True,mode=0o700); p.parent.chmod(0o700); fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(fd,'w') as f: f.write(value+'\n')
    p.chmod(0o600)
def read_key():
    try: return key_path().read_text().strip()
    except OSError: return ''
def clear_key(): key_path().unlink(missing_ok=True)
