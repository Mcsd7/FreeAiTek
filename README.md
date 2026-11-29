# FreeAiTek

Gerenciador CLI para usar o Claude Code no Termux ARM64 sem root. Ferramenta comunitária independente; não afiliada à Anthropic.

## Arquitetura

`core/` concentra ambiente e logging sem segredos; `installer/` consulta metadados npm e baixa o binário ARM64 do domínio oficial, validando SHA-256 via manifesto antes de alterar o ELF com os pacotes glibc do Termux; `launcher/` executa em processo filho com `LD_PRELOAD` vazio apenas para Claude; `providers/` separa Anthropic API e endpoints que implementam Anthropic Messages; `config/` salva dados e credencial em arquivos separados com modo 0600; `backup/`, `updater/`, `diagnostics/` e `ui/` implementam manutenção e interface.

Claude Code não publica binário Android nativo. Esta abordagem usa um binário Linux ARM64 oficial e glibc-runner/patchelf do repositório de pacotes Termux. Ela não virtualiza Linux nem contorna incompatibilidades de syscall; um release pode falhar em um kernel Android específico. O instalador testa `--version` e mantém a versão anterior para rollback.

## Requisitos

- Termux oficial F-Droid ou GitHub, shell nativo, ARM64 (`uname -m` = `aarch64`).
- Python 3, acesso à internet e ao menos 700 MB livres para baixar/instalar (o tamanho do upstream varia).
- Uma assinatura Claude para login oficial ou credencial de API própria.

## Instalar FreeAiTek

Dentro do checkout no Termux:

```sh
pkg install python
bash install-termux.sh
fta doctor
fta install
```

O helper cria apenas `fta` em `$PREFIX/bin`; não modifica arquivos de inicialização do shell. Dependências de compatibilidade são instaladas por `pkg` após confirmação. Não execute `pkg upgrade` automaticamente pelo FreeAiTek.

## Uso

```sh
fta                 # painel interativo
fta install
fta config          # escolhe login oficial ou chave API (entrada oculta)
fta auth            # inicia login oficial de assinatura
fta test            # valida conexão com chamada real mínima
fta start           # inicia Claude Code
fta update
fta repair
fta rollback        # ativa outra versão salva
fta version
fta backup
fta restore
fta doctor
fta uninstall
```

Autenticação por assinatura continua sob o fluxo oficial do Claude Code (`fta start` e login no próprio CLI). `fta config` guarda uma chave API própria em `~/.freeaitek/secrets/api_key` com permissão 0600; Android/Termux não fornece aqui um keystore, portanto não use chave compartilhada em dispositivo comprometido. O modo endpoint aceita apenas API Anthropic Messages, não o formato OpenAI. Testar/configurar envia uma chamada real pequena que pode ser cobrada.

Dados próprios ficam em `~/.freeaitek`; sessões, login e configurações do Claude ficam em `~/.claude` e `~/.claude.json`. O uninstall remove dados gerenciados do FTA após confirmação, mantém dados Claude, e salva um backup em `~/.freeaitek-backups`. Nenhuma dependência pkg é removida automaticamente.

## Segurança e integridade

- As origens do binário são o registro npm oficial para resolução da versão e `downloads.claude.ai` para binário/manifesto. SHA-256 detecta corrupção de transferência, mas não prova autenticidade se a origem oficial estiver comprometida.
- A ferramenta não configura DNS, não define `LD_PRELOAD` global, não edita `.bashrc` e não captura credenciais do login Claude.
- Configurações FTA preexistentes são copiadas antes da alteração. Logs registram operações e versões, nunca chaves ou cabeçalhos.
- Backups incluem configuração/autenticação Claude e podem conter dados sensíveis; ficam em modo 0600. Proteja o armazenamento do dispositivo.

## Testes

Execute `python -m unittest discover -s tests -v`. Testes simulam rede, Termux e filesystem temporário; não instalam o binário, não fazem login e não cobram chamadas API.

## Licença

MIT. O projeto de referência `claude-code-android` também informa licença MIT; o FreeAiTek não incorpora seu código. A estratégia foi reimplementada a partir da documentação e análise técnica.
