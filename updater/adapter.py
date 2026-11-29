"""Fast-forward the checked-out FreeAiTek code without overwriting local files."""
import subprocess
from pathlib import Path
from providers.adapter_service import PROJECT_ROOT
from backup.manager import create_backup
from providers.adapter_service import active_clients, stop_service

def update_adapter():
    if active_clients(): raise RuntimeError('Encerre as sessões Claude Code antes de atualizar o adaptador.')
    root=Path(PROJECT_ROOT)
    status=subprocess.run(['git','status','--porcelain'],cwd=root,capture_output=True,text=True)
    if status.returncode: raise RuntimeError('Não foi possível verificar o checkout FreeAiTek.')
    if status.stdout.strip(): raise RuntimeError('Checkout contém arquivos locais alterados ou não rastreados; faça backup e resolva-os antes de atualizar.')
    previous=subprocess.run(['git','rev-parse','HEAD'],cwd=root,capture_output=True,text=True,check=True).stdout.strip()
    backup=create_backup()
    fetched=subprocess.run(['git','fetch','origin','main'],cwd=root)
    if fetched.returncode: raise RuntimeError(f'git fetch falhou; backup preservado em {backup}.')
    merged=subprocess.run(['git','merge','--ff-only','FETCH_HEAD'],cwd=root)
    if merged.returncode:
        subprocess.run(['git','merge','--abort'],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        raise RuntimeError(f'Atualização não fast-forward; nenhuma alteração local foi aplicada. Backup: {backup}')
    check=subprocess.run(['python','-m','compileall','-q','core','providers','launcher','updater'],cwd=root)
    if check.returncode:
        subprocess.run(['git','reset','--hard',previous],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        raise RuntimeError(f'Verificação de sintaxe falhou; código revertido. Backup de configurações: {backup}')
    stop_service()
    return subprocess.run(['git','rev-parse','--short','HEAD'],cwd=root,capture_output=True,text=True,check=True).stdout.strip()
