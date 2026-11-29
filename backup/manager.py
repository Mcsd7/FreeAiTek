import os,tarfile,time,shutil,tempfile
from pathlib import Path
from core.runtime import paths

def create_backup():
    p=paths(); d=p['root']/'backups'; d.mkdir(parents=True,exist_ok=True)
    out=d/f'freeaitek-{time.strftime("%Y%m%d-%H%M%S")}.tar.gz'
    items=[('fta',p['root']),('claude',p['claude_home']),('claude.json',Path.home()/'.claude.json')]
    index=1
    while out.exists():
        out=d/f'freeaitek-{time.strftime("%Y%m%d-%H%M%S")}-{index}.tar.gz'; index+=1
    with tarfile.open(out,'w:gz') as tar:
        for name,src in items:
            if not src.exists() and not src.is_symlink(): continue
            if src==p['root']:
                # Avoid recursively embedding older backup archives.
                for child in src.iterdir():
                    if child.name=='backups': continue
                    tar.add(child,arcname=f'fta/{child.name}')
            else: tar.add(src,arcname=name)
    out.chmod(0o600); return out

def list_backups():
    d=paths()['root']/'backups'; external=Path.home()/'.freeaitek-backups'
    return sorted(set(d.glob('*.tar.gz') if d.exists() else []) | set(external.glob('*.tar.gz') if external.exists() else []))

def restore(path):
    p=paths(); path=Path(path); staging=Path(tempfile.mkdtemp(prefix='.fta-restore-',dir=Path.home()))
    with tarfile.open(path,'r:gz') as tar:
        base=staging.resolve()
        for m in tar.getmembers():
            target=(staging/m.name).resolve()
            if base not in target.parents and target!=base: raise RuntimeError('Backup contém caminho inválido.')
        tar.extractall(staging,filter='data')
    # Preserve active state first, then restore only known managed paths.
    create_backup()
    mapping=[(staging/'fta',p['root']),(staging/'claude',p['claude_home']),(staging/'claude.json',Path.home()/'.claude.json')]
    for src,dst in mapping:
        if not src.exists(): continue
        saved_backups=None
        if dst==p['root'] and (dst/'backups').exists():
            saved_backups=staging/'saved-backups'; shutil.move(str(dst/'backups'),saved_backups)
        if dst.exists() or dst.is_symlink():
            if dst.is_dir() and not dst.is_symlink(): shutil.rmtree(dst)
            else: dst.unlink()
        if src.is_dir(): shutil.copytree(src,dst,symlinks=True)
        else: shutil.copy2(src,dst)
        if saved_backups:
            (dst/'backups').parent.mkdir(parents=True,exist_ok=True); shutil.move(str(saved_backups),dst/'backups')
    shutil.rmtree(staging,ignore_errors=True); return True
