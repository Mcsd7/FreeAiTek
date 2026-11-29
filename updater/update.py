from installer.install import install
from backup.manager import create_backup

def update():
    # Credentials and provider settings are captured before a potentially large update.
    create_backup()
    from core.runtime import paths
    p=paths(); active=p['root']/'current'
    previous=active.resolve().name if active.exists() else None
    try: return install()
    except Exception:
        current=active.resolve().name if active.exists() else None
        if previous and current != previous:
            link=p['root']/'current.rollback'; link.unlink(missing_ok=True)
            link.symlink_to(__import__('pathlib').Path('versions')/previous); link.replace(active)
        raise
def rollback(version=None):
    from core.runtime import paths
    p=paths(); versions=sorted((x for x in p['versions'].iterdir() if x.is_dir() and (x/'claude').is_file()),key=lambda x:x.stat().st_mtime,reverse=True)
    active=p['root']/'current'
    active_version=active.resolve().name if active.exists() else ''
    candidates=[x for x in versions if x.name != active_version]
    if version: candidates=[x for x in versions if x.name==version]
    if not candidates: raise RuntimeError('Nenhuma versão anterior disponível.')
    chosen=candidates[0]; link=p['root']/'current.new'; link.unlink(missing_ok=True); link.symlink_to(__import__('pathlib').Path('versions')/chosen.name); link.replace(p['root']/'current'); return chosen.name
