import os, platform, shutil, subprocess
from pathlib import Path
from core.runtime import paths,is_termux

def diagnose():
    p=paths(); prefix=os.environ.get('PREFIX','')
    android=os.environ.get('ANDROID_VERSION','')
    if not android and shutil.which('getprop'):
        try: android=subprocess.run(['getprop','ro.build.version.release'],capture_output=True,text=True,timeout=2).stdout.strip()
        except Exception: pass
    return {'Termux':f'sim ({prefix})' if is_termux() else 'não detectado (use Termux nativo)','Arquitetura':platform.machine(),'Android':android or 'desconhecida','Python':platform.python_version(),'pkg':shutil.which('pkg') or 'ausente','patchelf-glibc':str(Path(prefix,'glibc/bin/patchelf').exists()) if prefix else 'ausente','glibc-runner':'presente' if prefix and (Path(prefix)/'glibc/lib/ld-linux-aarch64.so.1').exists() else 'ausente','Claude instalado':str(p['binary'].is_file()),'Espaço livre (bytes)':shutil.disk_usage(p['root'].parent).free,'Armazenamento FTA':str(p['root'])}
