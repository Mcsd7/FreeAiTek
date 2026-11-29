import datetime
from .runtime import paths

def log(message):
    p=paths()['log']; p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('a',encoding='utf-8') as f: f.write(f'{datetime.datetime.now().astimezone().isoformat()} {message}\n')
    try: p.chmod(0o600)
    except OSError: pass
