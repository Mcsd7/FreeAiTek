# Instalação, compatibilidade e limitações

1. Instale Termux de F-Droid ou GitHub e abra uma sessão nativa.
2. Obtenha o checkout do FreeAiTek no Termux, instale Python 3 e rode `bash install-termux.sh`.
3. Rode `fta doctor`; confirme `aarch64`, Termux e espaço disponível. `fta install` baixa o binário Linux ARM64 atual do Claude Code e pacotes glibc do Termux.
4. Se usar assinatura Claude, rode `fta auth`. Se usar uma chave própria, `fta config` valida a chave antes de persistir.

O binário upstream é extenso e exige espaço temporário. A instalação requer rede e APIs oficiais acessíveis. O loader glibc torna executáveis glibc carregáveis sobre Android/Bionic, mas não transforma o kernel Android em Linux desktop nem corrige syscalls bloqueadas. `--init-only` é limitado a 60 segundos para testar inicialização sem credenciais. Releases podem continuar incompatíveis com um aparelho; versões anteriores são mantidas e `fta rollback` as reativa.

FreeAiTek não baixa ferramentas de terceiros aleatórias, não instala serviços em background, não exige root e não remove os pacotes Termux na desinstalação. Não foi possível validar o desempenho térmico/RAM especificamente no Galaxy A07 nesta sessão; teste com poucos processos concorrentes e espaço livre suficiente.
