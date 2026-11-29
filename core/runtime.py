import os, platform, shutil, subprocess
from pathlib import Path

def termux_prefix(): return os.environ.get('PREFIX', '')
def is_termux():
    p=termux_prefix(); return bool(p and '/com.termux/' in p and Path(p).is_dir())
def architecture(): return platform.machine().lower()
def run(args, *, check=False, capture=False, env=None, input_text=None, timeout=None):
    return subprocess.run(args,check=check,text=True,input=input_text,stdout=subprocess.PIPE if capture else None,stderr=subprocess.PIPE if capture else None,env=env,timeout=timeout)
def command_exists(name): return shutil.which(name) is not None
def paths():
    home=Path.home(); root=Path(os.environ.get('FTA_HOME',home/'.freeaitek')); root.mkdir(parents=True,exist_ok=True,mode=0o700)
    try: root.chmod(0o700)
    except OSError: pass
    return {'root':root,'versions':root/'versions','config':root/'config.json','log':root/'operations.log','claude_home':home/'.claude','binary':root/'current'/'claude','prefix':Path(termux_prefix()) if termux_prefix() else None}
