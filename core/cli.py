import argparse,getpass,sys
from core.runtime import paths
from pathlib import Path
from core.logging import log
from config import store
from config.secrets import write_key,read_key,clear_key
from providers.anthropic import AnthropicProvider
from providers.anthropic_compatible import CompatibleProvider
from providers.openai_adapter import list_models, AdapterError
from backup.manager import create_backup,list_backups,restore
from diagnostics.checks import diagnose
from launcher.start import start
from installer.install import install
from updater.update import update,rollback

def configure(mode=None):
    if not mode:
        print('1 Anthropic API (chave própria)\n2 Endpoint Anthropic Messages\n3 Login oficial Claude (assinatura)\n4 Gerenciador de provedores')
        mode=input('Modo [1]: ').strip() or '1'
    if mode=='4': return provider_manager()
    cfg={'provider':'anthropic','auth_mode':'api'}
    if mode=='3':
        store.save({'provider':'anthropic','auth_mode':'subscription'}); clear_key(); start(['auth','login']); return
    if mode=='5':
        cfg={'provider':'anthropic-compatible','auth_mode':'api','endpoint':input('URL base HTTPS do endpoint: ').strip(),'model':input('Modelo: ').strip()}
        if not cfg['endpoint'].startswith('https://') or not cfg['model']: raise RuntimeError('Informe URL HTTPS e modelo.')
        provider=CompatibleProvider(cfg['endpoint'],cfg['model'])
    elif mode in ('g','6'):
        cfg={'provider':'groq','auth_mode':'api','endpoint':'https://api.groq.com/openai/v1','model':input('Modelo [openai/gpt-oss-120b]: ').strip() or 'openai/gpt-oss-120b'}
        provider=None
    elif mode=='7':
        cfg={'provider':'openai-compatible','auth_mode':'api','endpoint':input('URL base HTTPS (inclua /v1): ').strip(),'model':input('Modelo: ').strip()}
        if not cfg['endpoint'].startswith('https://') or not cfg['model']: raise RuntimeError('Informe URL HTTPS e modelo.')
        provider=None
    elif mode=='2':
        cfg={'provider':'anthropic-compatible','auth_mode':'api','endpoint':input('URL base do endpoint: ').strip(),'model':input('Nome do modelo nesse endpoint: ').strip()}
        if not cfg['endpoint'].startswith('https://') or not cfg['model']: raise RuntimeError('Informe URL HTTPS e modelo.')
        provider=CompatibleProvider(cfg['endpoint'],cfg['model'])
    elif mode=='1': provider=AnthropicProvider()
    else: raise RuntimeError('Opção inválida.')
    secret=getpass.getpass('Chave API (entrada oculta): ').strip()
    if not secret: raise RuntimeError('Chave vazia; configuração não alterada.')
    if cfg['provider'] in ('groq','openai-compatible'):
        # /models is only a convenience. Providers may deny or omit this endpoint;
        # the real chat completion below is the definitive validation.
        try: models=list_models(cfg['endpoint'],secret)
        except AdapterError:
            models=[]; print('Listagem de modelos indisponível; validando o modelo informado por uma geração real.')
        if models:
            print('Modelos disponíveis: '+', '.join(models[:40]))
        # Store temporarily so the local adapter can exercise the complete Messages path.
        previous_cfg=store.load(); previous_key=read_key()
        try:
            store.save(cfg); write_key(secret)
            validate_adapter(cfg,secret)
        except Exception:
            store.save(previous_cfg)
            if previous_key: write_key(previous_key)
            else: clear_key()
            raise
        print('[OK] Geração real confirmada\n[OK] Adaptador funcionando\n[OK] Anthropic Messages validado')
        log('provider configured mode='+cfg['provider'])
        print('Configuração validada e salva com permissões restritas.'); return
    print('Validando com requisição real; o provedor pode cobrar o uso mínimo.')
    if not provider.validate(secret): raise RuntimeError('Provedor não confirmou a conexão; configuração não alterada.')
    store.save(cfg); write_key(secret); log(f'provider configured mode={cfg["provider"]}'); print('Configuração validada e salva com permissões restritas.')

def validate_adapter(cfg,secret):
    from providers.adapter_service import start_service,stop_service,PORT
    import urllib.request,urllib.error,json
    started=start_service()
    # Resolve FTA_HOME consistently rather than assuming the default location.
    token=__import__('core.runtime',fromlist=['paths']).paths()['root']/'adapter.token'
    try:
        body={'model':cfg['model'],'max_tokens':256,'messages':[{'role':'user','content':'Responda apenas OK.'}]}
        if cfg['model'] in ('openai/gpt-oss-20b','openai/gpt-oss-120b'):
            body['output_config']={'effort':'low'}
        req=urllib.request.Request(f'http://127.0.0.1:{PORT}/v1/messages',data=json.dumps(body).encode(),headers={'content-type':'application/json','x-api-key':token.read_text().strip()})
        try:
            with urllib.request.urlopen(req,timeout=90) as response: result=json.loads(response.read())
        except urllib.error.HTTPError as e:
            detail=''
            try:
                error_data=json.loads(e.read())
                error_obj=error_data.get('error',{}) if isinstance(error_data,dict) else {}
                if isinstance(error_obj,dict) and isinstance(error_obj.get('message'),str): detail=error_obj['message']
            except (ValueError,UnicodeDecodeError,OSError): pass
            if not detail:
                detail='autenticação rejeitada' if e.code in (401,403) else 'modelo indisponível' if e.code==404 else 'erro retornado pelo adaptador local'
            if secret: detail=detail.replace(secret,'[REDACTED]')
            detail=' '.join(detail.split())[:500]
            raise RuntimeError(f'Validação da geração real (HTTP {e.code}): {detail}') from None
        except (urllib.error.URLError,TimeoutError,OSError) as e:
            raise RuntimeError(f'Falha de rede durante validação ({type(e).__name__}).') from None
        except (json.JSONDecodeError,UnicodeDecodeError):
            raise RuntimeError('Resposta inválida durante validação (JSON malformado).') from None
        if not isinstance(result,dict) or result.get('type')!='message' or not isinstance(result.get('content'),list):
            raise RuntimeError('Resposta convertida não corresponde a Anthropic Messages.')
        content=result['content']
        valid_text=any(isinstance(block,dict) and block.get('type')=='text' and isinstance(block.get('text'),str) and bool(block['text'].strip()) for block in content)
        valid_tool=any(isinstance(block,dict) and block.get('type')=='tool_use' and isinstance(block.get('name'),str) and bool(block['name']) and isinstance(block.get('input'),dict) for block in content)
        if not (valid_text or valid_tool): raise RuntimeError('Resposta Anthropic Messages sem conteúdo válido.')
    finally:
        if started: stop_service()

def provider_manager():
    print('Provedores de IA\n1 Groq\n2 Endpoint OpenAI-compatible personalizado\n3 Endpoint Anthropic Messages personalizado\n4 Login oficial Claude por assinatura\n5 Remover credencial salva')
    choice=input('Seleção: ').strip()
    if choice=='1': return configure('g')
    if choice=='2': return configure('7')
    if choice=='3': return configure('5')
    if choice=='4': return configure('3')
    if choice=='5': clear_key(); print('Credencial removida.'); return
    raise RuntimeError('Opção inválida.')

def test_connection():
    cfg=store.load(); key=read_key()
    if not key: raise RuntimeError('Nenhuma chave gerenciada. Use fta config ou claude auth login.')
    if cfg.get('provider') in ('groq','openai-compatible'):
        print('[OK] Credencial local configurada')
        try: validate_adapter(cfg,key)
        except Exception as e:
            print('[FALHA] Geração real/adaptador Anthropic Messages: '+str(e)); raise
        print('[OK] Geração real confirmada\n[OK] Adaptador funcionando\n[OK] Anthropic Messages validado'); return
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
    from providers.adapter_service import stop_service,active_clients
    if active_clients(): raise RuntimeError('Feche as sessões Claude Code iniciadas pelo FTA antes de desinstalar.')
    stop_service()
    backup=create_backup(); saved=Path.home()/'.freeaitek-backups'; saved.mkdir(exist_ok=True); final=saved/backup.name; shutil.move(str(backup),final); shutil.rmtree(target); print('Removido. Backup preservado em',final)

def action(cmd,args):
    if cmd=='install': print('Instalado:',install())
    elif cmd=='start': start(args)
    elif cmd=='auth':
        store.save({'provider':'anthropic','auth_mode':'subscription'}); clear_key(); start(['auth','login'])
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
    elif cmd=='providers': provider_manager()
    elif cmd=='adapter':
        from providers.adapter_service import start_service,stop_service,health,active_clients
        operation=args[0] if args else 'status'
        if operation=='install':
            from pathlib import Path
            module=Path(__file__).resolve().parents[1]/'providers'/'openai_adapter.py'
            if not module.is_file(): raise RuntimeError('Arquivos do adaptador ausentes; restaure/atualize o checkout FreeAiTek.')
            print('Adaptador integrado, biblioteca padrão Python; nenhuma dependência externa necessária.')
        elif operation=='start': start_service(); print('Adaptador ativo.')
        elif operation in ('stop','restart'):
            if active_clients(): raise RuntimeError('Há sessões Claude Code ativas; encerre-as antes de parar/reiniciar o adaptador.')
            stop_service()
            if operation=='restart': start_service(); print('Adaptador reiniciado.')
            else: print('Adaptador encerrado.')
        elif operation=='status': print('ativo' if health() else 'inativo')
        elif operation=='repair':
            if active_clients(): raise RuntimeError('Encerre as sessões Claude Code antes de reparar o adaptador.')
            from pathlib import Path
            import py_compile
            module=Path(__file__).resolve().parents[1]/'providers'/'adapter_service.py'
            py_compile.compile(str(module),doraise=True)
            stop_service(); start_service(); print('Adaptador verificado e reiniciado.')
        elif operation=='update':
            from updater.adapter import update_adapter
            print('FreeAiTek atualizado para',update_adapter(),'- reinicie o terminal/FTA antes de usar.')
        else: raise RuntimeError('Use: fta adapter {install|status|start|stop|restart|repair|update}')
    elif cmd=='test': test_connection()
    elif cmd=='backup': do_backup()
    elif cmd=='restore': do_restore()
    elif cmd=='uninstall': uninstall()
    elif cmd=='version':
        try: print('FreeAiTek',Path(__file__).resolve().parents[1].joinpath('VERSION').read_text().strip())
        except OSError: pass
        b=paths()['binary']; print('instalada' if b.exists() else 'não instalada')
        if b.exists():
            import subprocess
            r=subprocess.run([str(b),'--version'],text=True,capture_output=True,env={**__import__('os').environ,'LD_PRELOAD':''}); print(r.stdout.strip() or r.stderr.strip())

def main():
    parser=argparse.ArgumentParser(prog='fta',description='FreeAiTek — Claude Code manager para Termux')
    parser.add_argument('command',nargs='?',choices=['install','start','update','repair','rollback','doctor','config','providers','adapter','test','backup','restore','uninstall','version','auth'])
    parser.add_argument('args',nargs=argparse.REMAINDER); ns=parser.parse_args()
    try:
        if ns.command: action(ns.command,ns.args); return 0
        from ui.menu import BANNER
        while True:
            print(BANNER); choice=input('fta> ').strip()
            if choice=='0': return 0
            mapping={'1':'install','2':'start','3':'config','4':'test','5':'update','6':'repair','7':'backup','8':'doctor','9':'uninstall','10':'providers'}
            if choice=='7':
                sub=input('b) backup ou r) restaurar? ').strip().lower(); action('backup' if sub=='b' else 'restore' if sub=='r' else 'help',[]); continue
            try:
                if choice in mapping: action(mapping[choice],[])
                else: print('Opção inválida.')
            except Exception as e: print(f'Erro: {e}',file=sys.stderr)
    except KeyboardInterrupt: print('\nCancelado.'); return 130
    except Exception as e: print(f'Erro: {e}',file=sys.stderr); return 1
