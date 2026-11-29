import hashlib, json, re, urllib.request
REGISTRY='https://registry.npmjs.org/@anthropic-ai/claude-code/latest'
BASE='https://downloads.claude.ai/claude-code-releases'

def get(url,timeout=30):
    req=urllib.request.Request(url,headers={'User-Agent':'FreeAiTek/0.1'})
    with urllib.request.urlopen(req,timeout=timeout) as r: return r.read()
def latest_version():
    meta=json.loads(get(REGISTRY)); v=meta.get('version','')
    if not re.fullmatch(r'\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?',v): raise RuntimeError('Versão inválida no registro oficial.')
    return v
def fetch_binary(version,destination):
    import urllib.request
    from pathlib import Path
    base=f'{BASE}/{version}'; manifest=json.loads(get(f'{base}/manifest.json'))
    expected=manifest['platforms']['linux-arm64']['checksum'].lower()
    destination=Path(destination); destination.parent.mkdir(parents=True,exist_ok=True)
    tmp=destination.with_name(destination.name+'.download'); digest=hashlib.sha256()
    req=urllib.request.Request(f'{base}/linux-arm64/claude',headers={'User-Agent':'FreeAiTek/0.1'})
    try:
        with urllib.request.urlopen(req,timeout=300) as response, tmp.open('wb') as out:
            while True:
                chunk=response.read(1024*1024)
                if not chunk: break
                digest.update(chunk); out.write(chunk)
        actual=digest.hexdigest()
        if actual != expected: raise RuntimeError('SHA-256 do binário não confere com o manifesto oficial.')
        tmp.chmod(0o700); tmp.replace(destination); return actual
    except Exception:
        tmp.unlink(missing_ok=True); raise
