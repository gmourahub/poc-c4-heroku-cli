# 03 — Flows Principais

Este documento descreve o fluxo de execução dos comandos mais importantes do Heroku CLI, do ponto de vista do que acontece internamente. Cada flow cobre: hooks oclif (início/fim), o comando em si (chamadas de API, subprocessos), e o tratamento de erros.

---

## Flow 1: `heroku auth:login` (autenticação)

```
heroku auth:login
  │
  ├── Oclif init hooks (executados em toda execução):
  │   ├── version.ts → verifica versão do CLI (alerta sobre update)
  │   ├── terms-of-service.ts → verifica termos de serviço
  │   ├── setup-otel-telemetry.ts → inicializa OTel + Sentry (se habilitado)
  │   │   └── isTelemetryEnabled() → DISABLE_TELEMETRY=true desabilita;
  │   │         Windows requer ENABLE_WINDOWS_TELEMETRY=true
  │   │   └── globalThis.cliTelemetry = telemetryManager.setupTelemetry(config, options)
  │   └── configure-git-credential-manager.ts → (skipped para --version/--help/autocomplete)
  │         └── new Git().configureCredentialHelper() — best-effort (catch ignora erro)
  │
  ├── Parse flags:
  │   ├── --browser: usa navegador SSO (padrão)
  │   ├── --interactive: username/password
  │   ├── --sso: SSO enterprise (hidden)
  │   └── --expires-in: duração do token
  │
  ├── prerun hook:
  │   └── collect-and-send-herokulytics.ts → coleta métricas de uso
  │
  ├── Command.run():
  │   │
  │   ├── this.heroku.login({browser, expiresIn, method})
  │   │   ├── Se browser:
  │   │   │   ├── Abre navegador (open package)
  │   │   │   ├── Navegador → sso.heroku.com/saml (SSO) ou cli-auth.heroku.com
  │   │   │   ├── SSO → cli-auth.heroku.com (OAuth callback)
  │   │   │   └── Token gerado e armazenado no credential store
  │   │   └── Se interactive:
  │   │       ├── Pede username + password
  │   │       └── cli-auth.heroku.com → token
  │   │
  │   ├── this.heroku.get('/account') → "Logged in as <email>"
  │   │
  │   ├── git.configureCredentialHelper()
  │   │   └── git config --global credential.https://git.heroku.com.helper '!heroku git:credentials'
  │   │       └── (o '!' faz o git executar o comando como helper de credencial)
  │   │
  │   ├── git.eraseCredentials() → limpa credenciais antigas
  │   │
  │   └── config.runHook('recache', {type: 'login'})
  │       └── Inicializa cache de dados (apps, orgs, etc.)
  │
  ├── postrun hook:
  │   └── send-otel-telemetry.ts → envia traces OTel via worker process
  │
  └── finally hooks:
      └── send-otel-and-sentry-errors.ts → envia erros ao Sentry (sempre executa)
```

**Detalhes importantes:**

- O `configureCredentialHelper()` é **best-effort**: se falhar (ex: git não instalado), o erro é ignorado. O login em si já foi concluído.
- O credential helper é configurado **apenas para `https://git.heroku.com`** — para outros hosts, o helper retorna nada (o git usa o credential manager nativo do SO).
- `git.eraseCredentials()` remove credenciais antigas do credential store para evitar conflitos.

---

## Flow 2: `heroku apps:create` (criar app)

```
heroku apps:create my-app
  │
  ├── Parse flags:
  │   ├── --name: nome do app
  │   ├── --org: organização
  │   ├── --buildpack: buildpack a usar
  │   └── --stack: stack (cedar/fir)
  │
  ├── Command.run():
  │   ├── Validar nome do app (formato)
  │   ├── Verificar organização (se --org)
  │   │   ├── this.heroku.get('/teams/{id}')
  │   │   └── Verificar permissão
  │   │
  │   ├── this.heroku.post('/apps', {body: {name, org, buildpack, stack}})
  │   │   ├── Platform API cria o app
  │   │   └── Retorna app com ID
  │   │
  │   ├── configureGitRemote():
  │   │   ├── git.httpGitUrl() → gera URL do repositório git do app
  │   │   ├── git.createRemote() → adiciona remote 'heroku' ao repositório atual
  │   │   └── git.configureCredentialHelper() → configura helper para git.heroku.com
  │   │
  │   ├── printAppSummary():
  │   │   └── Exibe: nome, URL, git remote, próximo passo (git push heroku main)
  │   │
  │   └── runFromFlags() (se aplicável):
  │       ├── --internal-routing: configura internal routing
  │       └── --space: associa ao space
  │
  │   └── this.log("created app: my-app")
  │
  └── Postrun/finally hooks (telemetria)
```

**Detalhes importantes:**

- `configureGitRemote()` é chamado **depois** da criação do app — se a criação falhar, o remote git não é criado.
- O buildpack pode ser aplicado via `PUT /apps/{app}/buildpacks` (conferir `src/commands/apps/create.ts`).
- O comando termina com uma sugestão de `git push heroku main` para o deploy.

---

## Flow 3: `git push heroku main` (deploy)

```
git push heroku main
  │
  ├── Git CLI → git.heroku.com (Heroku Git)
  │   └── Credential helper: heroku git:credentials (ver Flow 9)
  │       └── Busca token no credential store do SO
  │
  ├── Heroku Git:
  │   ├── Recebe o push
  │   └── Notifica Platform API (cria Build)
  │
  ├── Platform API:
  │   ├── Cria Build (POST /apps/{app}/builds)
  │   └── Build System inicia:
  │       ├── Cedar: buildpack → slug compiler → slug
  │       └── Fir: CNB → imagem OCI
  │
  ├── Build completo:
  │   ├── Cria Release
  │   └── Runtime sobe os novos dynos (rolling deploy)
  │
  └── CLI (se o usuário monitora):
      └── heroku apps:info / heroku logs:tail → mostra status
```

**Detalhes importantes:**

- O deploy é **assíncrono**: o `git push` retorna assim que o push é aceito pelo Heroku Git, não quando o build termina.
- Para acompanhar o build em tempo real, use `heroku apps:info` (polls o status) ou `heroku logs:tail` (stream dos logs do build).
- Se o build falhar, o runtime faz **rollback automático** ao último release estável.
- O `git push` não usa a Platform API diretamente — ele fala com o Heroku Git, que por sua vez notifica a Platform API.

---

## Flow 4: `heroku logs:tail` (streaming de logs)

```
heroku logs:tail
  │
  ├── Parse: app name (posicional ou --app)
  │
  ├── Command.run():
  │   ├── this.heroku.get('/apps/{appId}/logs')
  │   │   ├── Endpoint: /apps/{appId}/logs
  │   │   ├── Protocolo: Server-Sent Events (SSE)
  │   │   └── Cliente: eventsource (dependência)
  │   │
  │   └── Stream de logs em tempo real:
  │       ├── Logs dos dynos
  │       ├── Logs de build
  │       └── Logs de add-ons
  │
  └── Ctrl+C → encerra stream
```

**Detalhes importantes:**

- SSE é escolhido por ser simples (HTTP longo) e funcionar bem com proxies.
- O stream inclui logs de **todos** os recursos do app (dynos, builds, add-ons) — não apenas dinos.
- O endpoint `/apps/{appId}/logs` é específico do app — não é possível streamar logs de múltiplos apps simultaneamente via este endpoint.

---

## Flow 5: `heroku run` (one-off dyno)

```
heroku run:bin/migrate
  │
  ├── Parse: comando a executar
  │
  ├── Command.run():
  │   ├── buildCommand: constrói o comando (prefixa 'launcher' em apps CNB)
  │   ├── Dyno class (lib/run/dyno.ts):
  │   │   ├── GET /apps/{app} → app + stack
  │   │   ├── GET /apps/{app}/formation → process types
  │   │   ├── POST /apps/{app}/dynos → cria one-off dyno (attach)
  │   │   └── Stream: logs do dyno (SSE) + notificação quando dinos sobe
  │   │
  │   └── Exibe output e exit code do comando
  │
  └── Postrun/finally hooks (telemetria)
```

**Detalhes importantes:**

- O one-off dyno é **temporário**: é destruído quando o comando termina.
- O `launcher` prefixo é usado em apps CNB para garantir que o comando é executado no contexto correto do container.
- O exit code do comando é propagado ao usuário (0 = sucesso, não-zero = falha).

---

## Flow 6: `heroku local:run` (execução local)

```
heroku local:run
  │
  ├── Parse flags:
  │   ├── --env: arquivo de env (default .env)
  │   └── --port: porta local
  │
  ├── Command.run():
  │   ├── load-foreman-procfile.ts → lê Procfile
  │   ├── env-file-validator.ts → valida .env
  │   │   └── Pede para criar .env se não existir
  │   │
  │   ├── fork-foreman.ts → executa Node Foreman (vendorado)
  │   │   ├── run-foreman.cjs → processa Procfile
  │   │   └── Subprocessa cada process type
  │   │
  │   └── Expõe portas localmente
  │
  └── Ctrl+C → encerra todos os processos
```

**Detalhes importantes:**

- O Node Foreman é **vendorado** em `src/lib/local/foreman/` (v3.0.1) — não é uma dependência externa.
- O `.env` é validado: se não existir, o CLI pede ao usuário para criá-lo (não cria automaticamente).
- Cada process type do Procfile é subprocessado como um processo filho; o `--port` flag redefine a porta local.
- `Ctrl+C` envia `SIGINT` para todos os processos filhos, encerrando a execução.

---

## Flow 7: Telemetria (coleta de métricas)

```
Iniciando qualquer comando:
  │
  ├── bin/run.js (entrypoint):
  │   ├── settings.performanceEnabled = true (se DEBUG inclui oclif:perf/oclif:*)
  │   ├── setupTelemetryHandlers({cliStartTime, computeDuration, enableTelemetry})
  │   │   ├── Conecta o processo principal ao worker de telemetria (JSON envelope via stdin)
  │   │   └── Registra handlers de SIGINT/SIGTERM para flush limpo
  │   └── await run(process.argv.slice(2), import.meta.url).then(flush)
  │       └── catch: isUnsupportedNodeCrash(process.versions.node, error)
  │           └── Se Node não suportado → CLIError com code UNSUPPORTED_NODE_ERROR_CODE
  │
  ├── init hook: setup-otel-telemetry.ts
  │   ├── isTelemetryEnabled()? → verifica env var:
  │   │   ├── DISABLE_TELEMETRY=true → desabilita
  │   │   └── Windows: requer ENABLE_WINDOWS_TELEMETRY=true
  │   ├── Se habilitada: telemetryManager.setupTelemetry(config, options)
  │   │   ├── Cria TelemetryManager
  │   │   └── Inicia worker process (spawn detached + unref)
  │   └── globalThis.cliTelemetry = telemetryManager
  │
  ├── prerun hook: collect-and-send-herokulytics.ts
  │   ├── Coleta: comando, flags, duração, versão, OS
  │   └── Envia ao Herokulytics
  │
  ├── Durante o comando:
  │   └── OTel: captura spans/trace (traces, métricas, logs)
  │
  ├── postrun hook: send-otel-telemetry.ts
  │   └── Envia traces via OTLP HTTP (via worker process)
  │
  └── finally hook: send-otel-and-sentry-errors.ts
      ├── Envia erros ao Sentry
      └── Sempre executa (mesmo em erro)
      └── process-shutdown.ts coordena o shutdown limpo do worker
```

**Detalhes importantes:**

- A telemetria é executada em um **worker process separado** (spawn detached + unref). O processo principal não faz I/O de telemetria diretamente — isso evita bloquear o comando.
- A comunicação entre o processo principal e o worker é via **JSON envelope** no stdin (texto puro, sem protocolo binário).
- O worker tem um **timeout de 10 segundos** para exportar os dados. Se não terminar, é matado.
- **Scrubbing**: antes de enviar, os dados passam por `telemetry-scrubbing.ts` que remove credenciais, tokens e dados sensíveis (via `@heroku/js-blanket`, `redactHomeDir`, `scrubErrorText`, `scrubStack`).
- **Classificação de erros**: `error-classification.ts` classifica erros em categorias (4xx, exit 127, SIGINT, Node version) para análise mais granular.
- O `flush()` é chamado no fim do `run()` — garante que todos os dados pendentes sejam enviados antes do processo sair.
- `DISABLE_TELEMETRY=true` desabilita tudo; `ENABLE_WINDOWS_TELEMETRY=true` é necessário no Windows (telemetria desabilitada por padrão lá).

---

## Flow 8: `heroku pipelines:create`

```
heroku pipelines:create my-pipeline
  │
  ├── Parse flags: --org, --name
  │
  ├── Command.run():
  │   ├── createPipeline(name, owner, generationName='cedar')
  │   │   ├── POST /pipelines
  │   │   ├── Header: application/vnd.heroku+json; version=3.pipelines
  │   │   └── Body: {name, owner, generation: {name: 'cedar'}}
  │   │
  │   └── this.log("created pipeline: my-pipeline")
```

**Detalhes importantes:**

- O `generation` padrão é `'cedar'` — o pipeline usa o sistema de build Cedar por padrão.
- A `owner` pode ser um usuário ou uma organização (team).
- O header `version=3.pipelines` é específico de pipelines — o endpoint responde de forma diferente de outros endpoints.

---

## Flow 9: `heroku git:credentials` (git credential helper)

Este é um comando **interno** (hidden) do CLI, chamado pelo git quando o credential helper está configurado. É a chave do fluxo de deploy via `git push`.

```
git push heroku main
  │
  ├── Git CLI:
  │   ├── Precisa de credenciais para git.heroku.com
  │   └── Chama o credential helper: heroku git:credentials get
  │       └── (via: git config --global credential.https://git.heroku.com.helper '!heroku git:credentials')
  │
  ├── heroku git:credentials get (src/commands/git/credentials.ts):
  │   │
  │   ├── readInput(): lê stdin (formato key=value, um par por linha, terminado por linha vazia)
  │   │   ├── protocol=https
  │   │   ├── host=git.heroku.com
  │   │   ├── path=/my-app.git
  │   │   └── username=heroku (opcional)
  │   │
  │   ├── Valida:
  │   │   ├── protocol === 'https' → se não, retorna nada (o helper não se aplica)
  │   │   └── host === httpGitHost (git.heroku.com) → se não, retorna nada
  │   │
  │   ├── Verifica auth:
  │   │   ├── this.heroku.auth → se não está logado, throw 'not logged in'
  │   │   └── (o auth é o bearer token armazenado no credential store)
  │   │
  │   └── Output (stdout):
  │       protocol=https
  │       host=git.heroku.com
  │       username=heroku
  │       password=<token>
  │
  └── Git: usa username=heroku + password=<token> para autenticar no Heroku Git
```

**Detalhes importantes:**

- O comando só responde para `https://git.heroku.com` — para qualquer outro host, retorna nada (o git usa o credential manager nativo).
- Se o usuário não está logado (`this.heroku.auth` é null), o comando **throw** 'not logged in' — o git exibe o erro.
- O `store` e `erase` comandos são **no-op** — o helper não armazena credenciais, apenas recupera.
- O output é no formato padrão do credential helper do git (`key=value`, um par por linha, terminado por linha vazia).

---

## Flow 10: `heroku apps:destroy` (destruir app)

```
heroku apps:destroy my-app
  │
  ├── Parse: app name (posicional), --confirm (flag)
  │
  ├── Command.run():
  │   ├── if (!app) throw new Error('No app specified.\nUSAGE: heroku apps:destroy APPNAME')
  │   │
  │   ├── ConfirmCommand().confirm(app, flags.confirm, `This will delete ${color.app(app)} including all add-ons.`)
  │   │   ├── Se --confirm não for passada: pergunta ao usuário (y/n)
  │   │   └── Se --confirm: pulando a confirmação
  │   │
  │   ├── this.heroku.delete(`/apps/${app}`)
  │   │   └── Platform API: DELETE /apps/{app}
  │   │
  │   └── Cleanup:
  │       └── Delete git remotes apontando para este app (se existirem)
  │
  └── Postrun/finally hooks (telemetria)
```

**Detalhes importantes:**

- A confirmação é **obrigatória** a menos que `--confirm` seja passado. A mensagem avisa que **todos os add-ons** serão destruídos.
- O `DELETE /apps/{app}` é um endpoint destrutivo — não há undo.
- O cleanup de git remotes é best-effort: se o repositório atual não tem remote 'heroku', o comando continua.
- O alias `apps:delete` e `destroy` também funcionam (via `hiddenAliases`).

---

## Flow 11: `heroku ci:run` (executar testes)

```
heroku ci:run --app my-app
  │
  ├── Parse flags: --app, --pipeline (opcional), --remote (opcional)
  │
  ├── Command.run():
  │   ├── gitService.inGitRepo() → se não, this.error(...)
  │   │   └── "You can't run heroku ci:run outside of your app's git repository."
  │   │
  │   ├── getPipeline(flags, this.heroku) → busca o pipeline (do flag ou do app)
  │   │
  │   ├── gitService.readCommit('HEAD') → lê commit SHA, branch, mensagem
  │   │
  │   ├── ux.action.start('Preparing source')
  │   │   └── createSourceBlob(commit.ref, this) → cria tarball do repositório, faz upload
  │   │   └── ux.action.stop()
  │   │
  │   ├── ux.action.start('Starting test run')
  │   │   ├── this.heroku.get< KolkrabbiApiPipelineRepositories>(`https://kolkrabbi.heroku.com/pipelines/${pipeline.id}/repository`)
  │   │   │   └── Obtenha o organização do pipeline
  │   │   ├── this.heroku.post<Heroku.TestRun>('/test-runs', {
  │   │   │   body: {
  │   │   │     commit_branch, commit_message, commit_sha,
  │   │   │     organization, pipeline: pipeline.id, source_blob_url
  │   │   │   }
  │   │   │ })
  │   │   └── ux.action.stop()
  │   │
  │   └── displayAndExit(pipeline, testRun.number, this)
  │       ├── Connecta WebSocket: wss://particleboard.heroku.com/socket (ou HEROKU_CI_WEBSOCKET_URL)
  │       ├── Stream de status do test run:
  │       │   ├── building → running → (succeeded | failed | errored | cancelled)
  │       │   └── Exibe icon e status em tempo real
  │       ├── Quando termina: exibe resultado final e exit code
  │       └── Exit: 0 se succeeded, 1 se failed/errored/cancelled
  │
  └── Postrun/finally hooks (telemetria)
```

**Detalhes importantes:**

- O `createSourceBlob` compõe um tarball do repositório git e faz upload para o Heroku — isso é o "source" que o CI vai testar.
- O WebSocket (`wss://particleboard.heroku.com/socket`) é usado para **streamar o status em tempo real** — o CLI não polls.
- O status final é exibido com um icon (✓/✗) e o commit SHA curto (7 chars).
- O `displayAndExit` trata o exit code: se o test run falhou, o CLI sai com exit code 1.
- A variável `HEROKU_CI_WEBSOCKET_URL` permite sobrescrever o endpoint do WebSocket (útil para testar localmente).

---

## Flow 12: `heroku mcp:start` (MCP server)

```
heroku mcp:start
  │
  ├── Command.run():
  │   ├── spawn node @heroku/mcp-server/bin/heroku-mcp-server.mjs
  │   │   ├── stdio: 'pipe' (stdin/stdout conectados ao processo pai)
  │   │   ├── SIGINT/SIGTERM: forwardados ao subprocesso
  │   │   └── O server MCP escuta no stdin e responde no stdout
  │   │
  │   └── O processo pai espera até o subprocesso terminar
  │
  └── O usuário executa: heroku mcp:start
      └── (usado por LLMs/agentici que implementam o protocolo MCP)
```

**Detalhes importantes:**

- O MCP server é uma **dependência externa** (`@heroku/mcp-server` v1.2.9) — não é parte do CLI core.
- O protocolo MCP (Model Context Protocol) permite que LLMs/agentici execuem comandos do Heroku CLI e leiam os resultados.
- O `stdio: 'pipe'` garante que o servidor fala diretamente com o cliente MCP via stdin/stdout.
- O `SIGINT/SIGTERM` forwarding garante que o Ctrl+C encerre o subprocesso corretamente.
- O modo MCP do REPL (`HEROKU_MCP_MODE=true`) permite que o MCP server execute comandos do Heroku CLI e leia resultados entre marcadores.
