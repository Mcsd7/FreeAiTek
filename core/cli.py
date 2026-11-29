import argparse,getpass,sys
from core.runtime import paths
from pathlib import Path
from core.logging import log
from config import store
from config.secrets import write_key,read_key,clear_key
from providers.anthropic import AnthropicProvider
from providers.anthropic_compatible import CompatibleProvider
from backup.manager import create_backup,list_backups,restore
from diagnostics.checks import diagnose
from launcher.start import start
from installer.install import install
from updater.update import update,rollback

def configure():
    print('1 Anthropic API (chave própria)\n2 Endpoint compatível com Anthropic Messages\n3 Login oficial Claude (assinatura)')
    mode=input('Modo [1]: ').strip() or '1'; cfg={'provider':'anthropic','auth_mode':'api'}
    if mode=='3':
        store.save({'provider':'anthropic','auth_mode':'subscription'}); start(['auth','login']); return
    if mode=='2':
        cfg={'provider':'anthropic-compatible','auth_mode':'api','endpoint':input('URL base do endpoint: ').strip(),'model':input('Nome do modelo nesse endpoint: ').strip()}
        if not cfg['endpoint'].startswith('https://') or not cfg['model']: raise RuntimeError('Informe URL HTTPS e modelo.')
        provider=CompatibleProvider(cfg['endpoint'],cfg['model'])
    elif mode=='1': provider=AnthropicProvider()
    else: raise RuntimeError('Opção inválida.')
    secret=getpass.getpass('Chave API (entrada oculta): ').strip()
    if not secret: raise RuntimeError('Chave vazia; configuração não alterada.')
    print('Validando com requisição real; o provedor pode cobrar o uso mínimo.')
    if not provider.validate(secret): raise RuntimeError('Provedor não confirmou a conexão; configuração não alterada.')
    store.save(cfg); write_key(secret); log(f'provider configured mode={cfg["provider"]}'); print('Configuração validada e salva com permissões restritas.')

def test_connection():
    cfg=store.load(); key=read_key()
    if not key: raise RuntimeError('Nenhuma chave gerenciada. Use fta config ou claude auth login.')
    provider=CompatibleProvider(cfg['endpoint'],cfg['model']) if cfg.get('provider')=='anthropic-compatible' else AnthropicProvider()
    provider.validate(key); print('Conexão validada pela API.')

def do_backup(): print('Backup criado:',create_backup())
def do_restore():
    files=list_backups()
    if not files: raise RuntimeError('Nenhum backup FTA encontrado.')
    for i,f in enumerate(files,1): print(f'[{i}] {f.name}')
    n=int(input('Número para restaurar: ')); chosen=files[n-1]
    if input(f'Restaurar {chosen.name}? Digite RESTAURAR: ')!='RESTAURAR': print('Cancelado.'); return
    restore(chosen); print('Backup restaurado. O estado anterior foi salvo em um backup novo.')

def uninstall():
    p=paths(); target=p['root']
    if not target.exists(): print('FreeAiTek não tem arquivos instalados.'); return
    if input('Remover binários e configuração gerenciada do FreeAiTek? Claude login e ~/.claude serão preservados. Digite REMOVER: ')!='REMOVER': print('Cancelado.'); return
    import shutil
    backup=create_backup(); saved=Path.home()/'.freeaitek-backups'; saved.mkdir(exist_ok=True); final=saved/backup.name; shutil.move(str(backup),final); shutil.rmtree(target); print('Removido. Backup preservado em',final)

def action(cmd,args):
    if cmd=='install': print('Instalado:',install())
    elif cmd=='start': start(args)
    elif cmd=='auth':
        store.save({'provider':'anthropic','auth_mode':'subscription'}); start(['auth','login'])
    elif cmd=='update': print('Atualizado:',update())
    elif cmd=='repair':
        try: print('Reparo reinstalou/verificou:',install())
        except Exception:
            if input('Reparo falhou. Tentar rollback? [s/N] ').lower() in ('s','sim'): print('Rollback:',rollback())
            else: raise
    elif cmd=='rollback': print('Versão ativa:',rollback(args[0] if args else None))
    elif cmd=='doctor':
        for k,v in diagnose().items(): print(f'{k}: {v}')
    elif cmd=='config': configure()
    elif cmd=='test': test_connection()
    elif cmd=='backup': do_backup()
    elif cmd=='restore': do_restore()
    elif cmd=='uninstall': uninstall()
    elif cmd=='version':
        b=paths()['binary']; print('instalada' if b.exists() else 'não instalada')
        if b.exists():
            import subprocess
            r=subprocess.run([str(b),'--version'],text=True,capture_output=True,env={**__import__('os').environ,'LD_PRELOAD':''}); print(r.stdout.strip() or r.stderr.strip())

def main():
    parser=argparse.ArgumentParser(prog='fta',description='FreeAiTek — Claude Code manager para Termux')
    parser.add_argument('command',nargs='?',choices=['install','start','update','repair','rollback','doctor','config','test','backup','restore','uninstall','version','auth'])
    parser.add_argument('args',nargs=argparse.REMAINDER); ns=parser.parse_args()
    try:
        if ns.command: action(ns.command,ns.args); return 0
        from ui.menu import BANNER
        while True:
            print(BANNER); choice=input('fta> ').strip()
            if choice=='0': return 0
            mapping={'1':'install','2':'start','3':'config','4':'test','5':'update','6':'repair','7':'backup','8':'doctor','9':'uninstall'}
            if choice=='7':
                sub=input('b) backup ou r) restaurar? ').strip().lower(); action('backup' if sub=='b' else 'restore' if sub=='r' else 'help',[]); continue
            try:
                if choice in mapping: action(mapping[choice],[])
                else: print('Opção inválida.')
            except Exception as e: print(f'Erro: {e}',file=sys.stderr)
    except KeyboardInterrupt: print('\nCancelado.'); return 130
    except Exception as e: print(f'Erro: {e}',file=sys.stderr); return 1
