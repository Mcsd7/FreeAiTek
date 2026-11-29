import os, shutil
from pathlib import Path
from core.runtime import architecture,is_termux,run,paths
from core.logging import log
from .download import latest_version,fetch_binary

def preflight():
    if not is_termux(): raise RuntimeError('Execute dentro do Termux nativo (PREFIX esperado).')
    if architecture() not in ('aarch64','arm64'): raise RuntimeError(f'Arquitetura sem suporte: {architecture()}.')
    free=shutil.disk_usage(Path.home()).free
    if free < 700*1024*1024: raise RuntimeError('Espaço insuficiente; libere pelo menos 700 MB antes de instalar.')
    return True

def install():
    preflight(); p=paths(); prefix=p['prefix']; p['versions'].mkdir(parents=True,exist_ok=True)
    missing=[n for n in ('curl','jq') if shutil.which(n) is None]
    if missing: run(['pkg','install','-y',*missing],check=True)
    loader=prefix/'glibc/lib/ld-linux-aarch64.so.1'; patchelf=prefix/'glibc/bin/patchelf'
    if not loader.exists() or not patchelf.exists():
        print('O instalador precisa dos pacotes Termux glibc-repo, glibc-runner e patchelf-glibc.')
        if input('Instalar via pkg agora? [s/N] ').strip().lower() not in ('s','sim'): raise RuntimeError('Instalação de dependências cancelada.')
        run(['pkg','install','-y','glibc-repo'],check=True); run(['pkg','update','-y'],check=True)
        run(['pkg','install','-y','glibc-runner','patchelf-glibc'],check=True)
    version=latest_version(); version_dir=p['versions']/version; version_dir.mkdir(parents=True,exist_ok=True); target=version_dir/'claude'
    if target.exists(): print('Versão',version,'já baixada.')
    else:
        print('Baixando Claude Code oficial',version,'(download grande).')
        fetch_binary(version,target)
    env=os.environ.copy(); env['LD_PRELOAD']=''
    run([str(patchelf),'--set-interpreter',str(loader),str(target)],check=True,env=env)
    import tempfile
    smoke_home=Path(tempfile.mkdtemp(prefix='fta-smoke-')); (smoke_home/'.claude').mkdir()
    smoke_env=env.copy(); smoke_env['HOME']=str(smoke_home)
    try:
        smoke=run([str(target),'--init-only'],capture=True,env=smoke_env,timeout=60)
        if smoke.returncode: raise RuntimeError('Smoke test --init-only falhou; versão anterior mantida.')
    finally: shutil.rmtree(smoke_home,ignore_errors=True)
    from .settings import disable_self_updates
    disable_self_updates()
    link=p['root']/'current.new'; link.unlink(missing_ok=True); link.symlink_to(Path('versions')/version); link.replace(p['root']/'current')
    old=sorted((x for x in p['versions'].iterdir() if x.is_dir()),key=lambda x:x.stat().st_mtime,reverse=True)
    for obsolete in old[2:]: shutil.rmtree(obsolete,ignore_errors=True)
    log(f'install version={version} sha256=verified'); return version
