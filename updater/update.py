from installer.install import install

def update(): return install()
def rollback(version=None):
    from core.runtime import paths
    p=paths(); versions=sorted((x for x in p['versions'].iterdir() if x.is_dir() and (x/'claude').is_file()),key=lambda x:x.stat().st_mtime,reverse=True)
    active=p['root']/'current'
    active_version=active.resolve().name if active.exists() else ''
    candidates=[x for x in versions if x.name != active_version]
    if version: candidates=[x for x in versions if x.name==version]
    if not candidates: raise RuntimeError('Nenhuma versão anterior disponível.')
    chosen=candidates[0]; link=p['root']/'current.new'; link.unlink(missing_ok=True); link.symlink_to(__import__('pathlib').Path('versions')/chosen.name); link.replace(p['root']/'current'); return chosen.name
