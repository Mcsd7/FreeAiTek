# FreeAiTek

Gerenciador CLI comunitário para Claude Code no Termux ARM64, sem root. Não é afiliado à Anthropic.

## Integração com Groq e provedores

O FreeAiTek inclui um gateway local em Python padrão, sem LiteLLM, pacotes nativos ou serviço externo. Ele recebe Anthropic Messages em `127.0.0.1:8765`, traduz texto, parâmetros básicos e tool calls para OpenAI Chat Completions e encaminha ao endpoint configurado. Groq usa `https://api.groq.com/openai/v1`; o modelo é configurável e pode ser consultado na API de modelos.

O gateway mantém a chave do provedor no lado do adaptador, em `~/.freeaitek/secrets/api_key` (diretório 0700 e arquivo 0600). O Claude recebe um token local aleatório via `ANTHROPIC_AUTH_TOKEN`; a chave Groq não é passada ao processo Claude. As variáveis de endpoint e modelo são definidas apenas no ambiente do processo filho iniciado pelo `fta`.

### Configurar Groq

```sh
fta providers
```

Escolha `1 Groq`, informe um modelo como `openai/gpt-oss-120b` e digite a chave na entrada oculta. O FreeAiTek lista modelos disponíveis, valida autenticação, faz uma chamada real curta através do adaptador e só então confirma a configuração. Essa requisição pode gerar cobrança. Se a validação falhar, o estado anterior é restaurado.

Para listar modelos ou testar depois:

```sh
fta test
```

`fta test` lista modelos, confere o modelo escolhido e envia uma requisição Anthropic Messages real até a Groq através do serviço local. Mocks dos testes não comprovam disponibilidade de uma conta, chave ou modelo Groq.

### Outros provedores

No gerenciador `fta providers` também estão disponíveis endpoint OpenAI-compatible personalizado, endpoint Anthropic Messages e login oficial Claude por assinatura. Para OpenAI-compatible, informe uma URL HTTPS que termine na raiz da API (por exemplo `/v1`) e um modelo. A listagem é usada quando o endpoint suporta `GET /models`; se não suportar, o identificador informado manualmente é aceito.

Alternar de provedor salva o estado anterior antes de atualizar a configuração. Use a opção 5 no gerenciador para remover a credencial. Login oficial continua no fluxo oficial do Claude Code.

### Iniciar e ciclo de vida

```sh
fta start
fta adapter status
fta adapter stop
fta adapter restart
fta adapter repair
```

Ao iniciar com um provedor OpenAI-compatible, o FTA verifica a configuração, inicia ou reutiliza o adaptador, verifica a porta e o health check, então inicia Claude Code com o endpoint e modelo escolhidos. Sessões simultâneas usam o mesmo serviço local; leases evitam duplicação e o serviço iniciado pelo gerenciador encerra quando a última sessão termina. O adaptador também monitora leases abandonados se o processo pai for encerrado à força. O encerramento do processo Claude e exceções no launcher liberam o lease. `fta uninstall` encerra o gateway e remove somente dados gerenciados do FTA. A porta padrão é 8765; se estiver ocupada, selecione outra porta para cada execução, por exemplo `FTA_ADAPTER_PORT=8766 fta start`.

`fta adapter update` faz backup das configurações e credenciais e atualiza o checkout por fast-forward da branch `main`, mas recusa prosseguir se houver arquivos locais alterados ou não rastreados. Se a verificação de sintaxe falhar, reverte o código. Reinicie o terminal/FTA após a atualização. `fta update` atualiza o binário do Claude Code upstream.

## Instalação e comandos

Requisitos: Termux oficial em sessão nativa ARM64, Python 3, internet e espaço livre. Claude Code não publica binário Android nativo; o instalador usa o binário Linux ARM64 oficial com glibc-runner/patchelf-glibc dos repositórios Termux. A compatibilidade depende do kernel do dispositivo.

```sh
pkg install python git
git clone https://github.com/Mcsd7/FreeAiTek.git
cd FreeAiTek
bash install-termux.sh
fta doctor
fta install
```

Comandos: `fta` painel; `fta install`; `fta start`; `fta providers`; `fta config`; `fta test`; `fta update`; `fta repair`; `fta rollback`; `fta backup`; `fta restore`; `fta doctor`; `fta uninstall`.

O instalador conserva versões anteriores para rollback. `fta update` cria backup de configuração e credenciais antes da atualização e preserva a versão atual se a instalação ou smoke test falhar. Backup inclui dados potencialmente sensíveis e usa modo 0600; mantenha-o em armazenamento privado.

## Limitações e compatibilidade

Este é um adaptador parcial, não uma implementação Anthropic completa nem compatibilidade completa com Claude Code. O adaptador suporta mensagens de texto, system prompt textual, parâmetros de geração básicos, tool schemas, múltiplas tool calls, retorno de ferramenta e continuação da conversa. Tool calls são encaminhadas para o Claude Code; o gateway não executa ferramentas. O esforço `low`, `medium` ou `high` é convertido para GPT-OSS 20B/120B da Groq.

Imagens, blocos de thinking, `top_k`, campos de `output_config` exceto esforço compatível, controle de contexto, tool search/deferred tools, schemas estritos e funcionalidades específicas do Claude não são convertidos. Requisições desconhecidas falham com mensagem clara. O streaming traduz eventos OpenAI SSE para Anthropic à medida que chegam; erros antes do início do stream retornam status HTTP e falhas durante o stream retornam evento `error`. Compatibilidade completa do Claude Code, especialmente background agents, recursos multimodais, cache de prompt, reasoning privado, modelos auxiliares e modos especiais, não foi validada. O launcher desativa adaptive thinking e betas experimentais somente no processo gerenciado, pois esses recursos incluem campos que não são traduzidos. A compatibilidade de tool calling depende do modelo e limites da conta Groq; GPT-OSS 120B precisa de validação real no dispositivo antes de uso de produção.

Claude Code pode oferecer recursos que exigem conta Claude ou headers/protocolos exclusivos. A Anthropic declara que não dá suporte a Claude Code roteado para modelos não-Claude por gateways. O gateway local também não roteia telemetria ou tráfego não essencial. Funcionalidades que dependem de login Claude, como Remote Control e ditado por voz, não ficam disponíveis durante o uso de credenciais gateway.

Solução rápida: `fta doctor`; se a porta padrão 8765 estiver ocupada, execute `FTA_ADAPTER_PORT=8766 fta start`; use `fta adapter repair` quando o processo local instalado estiver inconsistente; confira autenticação/modelo via `fta test`. Diagnóstico não revela valores de chaves.

Documentação de protocolo consultada: [Claude Code gateways](https://code.claude.com/docs/en/llm-gateway), [conexão a um gateway](https://code.claude.com/docs/en/llm-gateway-connect), [compatibilidade do protocolo](https://code.claude.com/docs/en/llm-gateway-protocol), [compatibilidade OpenAI da Groq](https://console.groq.com/docs/openai) e [modelos Groq](https://console.groq.com/docs/models).

## Desenvolvimento

```sh
python -m unittest discover -s tests -v
```

Os testes simulam rede, provedor e credenciais; nenhum segredo real está incluído e nenhuma chamada real à Groq é feita pela suíte.

## Licença

MIT.
