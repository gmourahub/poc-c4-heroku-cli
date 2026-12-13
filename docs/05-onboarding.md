# 05 — Onboarding: Guia de Aprendizado do Heroku CLI

Este documento é o ponto de entrada para quem precisa entender, desenvolver e contribuir com o **Heroku CLI** (`heroku/cli`, v11.15.0). Ele assume que você conhece TypeScript e Node.js, e explica como o projeto está organizado, como desenvolver, testar e onde cada comportamento vem.

## 1. O que é este projeto

O Heroku CLI é o cliente de linha de comando da plataforma Heroku. Ele:

- autentica o usuário contra `cli-auth.heroku.com` / `sso.heroku.com`
- fala com a **Platform API** em `api.heroku.com` (REST, header `application/vnd.heroku+json; version=3`)
- gerencia apps, builds, dynos, pipelines, add-ons, config vars, domínios, espaços (spaces), dados (PG/Redis), containers e CI
- executa apps localmente via um **Node Foreman** vendorizado
- coleta telemetria (OpenTelemetry → Honeycomb, Sentry, Herokulytics) em um **processo worker separado**
- é um **oclif** CLI: o framework (`@oclif/core` v4) descobre comandos em `src/commands/`, executa hooks declarados em `package.json`, e resolve plugins

**Requisitos:** Node.js >= 20 (o update tooling usa Node 22.24.0 como referência).

## 2. Estrutura do repositório

```
heroku-cli/
├── bin/
│   └── run.js                 # Entrypoint: setup de telemetria + oclif run
├── src/
│   ├── index.ts               # export {run} from '@oclif/core'
│   ├── commands/              # 40 dirs de comando (37 topics no package.json), 360 arquivos TS (os comandos)
│   ├── lib/                   # 151 arquivos — a lógica de domínio
│   ├── hooks/                 # hooks oclif (init, prerun, postrun, finally, update, ...)
│   ├── types/                 # tipos extras (d.ts)
│   └── ...
├── test/
│   ├── unit/                  # 431 testes unitários
│   ├── acceptance/            # 3 testes de aceitação (via subprocess)
│   ├── integration/           # 7 testes de integração (API fake)
│   ├── fixtures/              # dados fixos
│   └── helpers/               # stubs, wrappers, init
├── docs/                      # 52 arquivos markdown (documentação dos comandos)
├── package.json               # config oclif: topics, hooks, plugins, aliases, update
└── AGENTS.md                  # diretrizes de design do projeto (RFC 000282)
```

### Direção da leitura

| Camada | Onde | O que tem |
|---|---|---|
| Entrypoint | `bin/run.js` | Setup de telemetria, run oclif, tratamento de erro de Node version |
| Comandos | `src/commands/<topic>/<command>.ts` | O que o usuário executa. Herdam `Command` de `@heroku-cli/command` |
| Domínio | `src/lib/<area>/*.ts` | Lógica real: API, git, builds, pipelines, data, container, run, etc. |
| Hooks | `src/hooks/<lifecycle>/` | Comportamento de todo o CLI (telemetria, git credential helper, TOS) |
| Tipos | `src/types/*.d.ts` + `@heroku-cli/schema` | Modelos da Platform API |
| Testes | `test/` | Unitários, aceitação, integração, fixtures |

## 3. Setup local

```bash
# Clone
git clone https://github.com/heroku/cli.git
cd heroku-cli

# Dependências
npm install

# Build (tsc + oclif manifest)
npm run build

# Executar
./bin/run.js apps:info --help
# ou, durante o desenvolvimento com sourcemap:
npm run build:dev && ./bin/run.js <comando>
```

> **Nota:** `bin/run.js` importa de `dist/` — o build é obrigatório antes de executar. O `pretest` faz `tsc -p test --noEmit && npm run build` automaticamente.

### Variáveis de ambiente

| Variável | Efeito |
|---|---|
| `DISABLE_TELEMETRY=true` | Desabilita toda a telemetria |
| `ENABLE_WINDOWS_TELEMETRY=true` | Habilita telemetria no Windows (necessária) |
| `DEBUG` | Habilita logs de debug (`debug` package); `DEBUG=oclif:perf` ativa performance tracking |
| `HEROKU_MCP_MODE=true` | Modo do MCP server (REPL lê resultados entre marcadores) |
| `HEROKU_MCP_SERVER_VERSION` | Versão do MCP server (telemetria) |
| `HEROKU_CI_WEBSOCKET_URL` | Overridável (default `wss://particleboard.heroku.com/socket`) |

## 4. Ciclo de vida de um comando (end-to-end)

Quando você executa `heroku apps:create my-app`:

```
bin/run.js
  │
  ├── 1. Telemetria: isTelemetryEnabled()?
  │     ├── Sim → setupTelemetryHandlers() (beforeExit, SIGINT, SIGTERM)
  │     └── Não → loga o motivo
  │
  ├── 2. await run(process.argv.slice(2), import.meta.url)
  │     └── oclif core:
  │         ├── Carrega config (package.json + plugins + oclif.manifest.json)
  │         ├── resolve: descobre o comando em src/commands/
  │         │     (topics: apps, config, pipelines, etc.)
  │         │
  │         ├── HOOK INIT (em ordem, de package.json):
  │         │   ├── init/version.ts          → valida versão do Node
  │         │   ├── init/terms-of-service.ts → verifica aceite de termos
  │         │   ├── init/setup-otel-telemetry.ts → cria TelemetryManager
  │         │   │   (globalThis.cliTelemetry = telemetryManager.setupTelemetry(...))
  │         │   └── init/configure-git-credential-manager.ts
  │         │       → git config --global credential.https://git.heroku.com.helper
  │         │       → '!heroku git:credentials' (skip para --help/--version)
  │         │
  │         ├── HOOK PRERUN:
  │         │   └── collect-and-send-herokulytics.ts
  │         │       → envia argv + Command id ao Herokulytics
  │         │
  │         ├── Executa Command.run()
  │         │   ├── Parse flags/args (oclif)
  │         │   ├── Lógica de negócio (src/lib/...)
  │         │   └── API: this.heroku.get/post/put/patch (APIClient)
  │         │
  │         ├── HOOK POSTRUN:
  │         │   └── send-otel-telemetry.ts
  │         │       → spawn de worker de telemetria (ver seção 6)
  │         │
  │         └── HOOK FINALLY (sempre, inclusive em erro):
  │             └── send-otel-and-sentry-errors.ts
  │                 → envia erros ao Sentry (se não for erro esperado)
  │
  └── 3. catch: isUnsupportedNodeCrash() → mensagem acionável
```

## 5. Como adicionar um novo comando

As regras do projeto estão em `AGENTS.md` (baseado no RFC 000282). Resumo prático:

### 5.1 Estrutura

```
src/commands/<topic>/<command>.ts
```

- O `topic` deve existir em `package.json > oclif > topics` (ex: `"apps": {description: "manage apps on Heroku"}`)
- O nome do arquivo é o nome do comando: `create.ts` → `heroku apps:create`

### 5.2 esqueleto

```typescript
import {APIClient, Command, flags} from '@heroku-cli/command'
import * as Heroku from '@heroku-cli/schema'
import {ux} from '@oclif/core/ux'

export default class MyCommand extends Command {
  static description = 'descrição curta (imperativo, sem "use this to...")'

  static flags = {
    app: flags.string({description: 'app', required: true}),
  }

  public async run() {
    const {flags} = this
    const {body: app} = await this.heroku.get<Heroku.App>(`/apps/${flags.app}`)
    ux.stdout(`App: ${app.name}`)
  }
}
```

### 5.3 Regras do RFC 000282 (AGENTS.md)

- **Naming:** verbos no imperativo, topic:command (`apps:create`, não `create-app`)
- **Flags:** sempre documentados; `required` quando possível; `--app` é padrão quando o comando opera sobre um app
- **Help text:** descrição curta + opções com exemplos
- **Exit codes:** 0 = sucesso; qualquer falha → não-zero (via exceção não capturada — oclif imprime a mensagem — ou `ux.exit`/`this.exit`); `ux.error` → exit 1; todos os comandos produzem alguma saída ao completar
- **Cores:** usar `color.*` de `@heroku-cli/util`
- **Telemetria:** nunca coletar dados sensíveis (os hooks fazem o scrubbing)
- **Error handling:** usar `this.error()` ou `ux.error()`, não `throw` raw

### 5.4 Testar

1. Crie `test/unit/commands/<topic>/<command>.test.ts`
2. Use `test/helpers/stubs/` para stubar `get/post/put/patch`
3. Use `test/helpers/wrappers/` para executar o comando em modo in-memory
4. `npm run test:file` para rodar um arquivo específico

## 6. Telemetria: arquitetura avançada

A telemetria é o sistema mais complexo do CLI. Ela opera em **três camadas**:

### 6.1 Coleta (no processo principal)

- `telemetry-manager.ts` — singleton `TelemetryManager`
- `setupTelemetry(config, opts)` — cria o objeto de telemetria inicial (comando, duração, exit code)
- `sendTelemetry(data)` — decide o destino:
  - **Erro esperado** (4xx, Ctrl+C, comando não encontrado, Node inválido, login não interativo) → só Honeycomb
  - **Erro inesperado** → Honeycomb + Sentry
  - **Sucesso** → só Honeycomb

### 6.2 Transporte (worker process)

```
Processo principal
  │
  │  spawn(node, dist/lib/analytics-telemetry/telemetry-worker.js, {detached: true})
  │  stdin: JSON envelope
  │
  ▼
Telemetry Worker (processo separado, unref'd)
  ├── Lê o envelope do stdin
  ├── setVersion(envelope.cliVersion)  ← re-hidrata versão
  ├── Se _type === 'herokulytics' → BackboardHerokulyticsClient
  ├── Se _type === 'error' → reconstrói Error → telemetryManager.sendTelemetry()
  │   ├── BackboardOtelClient.send() → OTLP HTTP → Honeycomb
  │   └── SentryClient.send() → Sentry
  └── process.exit() (timeout máximo: 10s)
```

**Por que em worker separado?**

- Evita bloquear o processo principal com I/O de rede
- O usuário nunca espera por telemetria
- Se a telemetria falhar, não afeta a UX (silencioso por design)
- O worker é `detached: true` + `unref()` — o parent sai imediatamente

### 6.3 Scrubbing de credenciais

Antes de qualquer dado deixar o processo:

- `telemetry-scrubbing.ts` usa `@heroku/js-blanket` com `CREDENTIAL_PATTERNS`:
  - Tokens, headers Authorization, URLs com password, query strings com secret, JWTs
- `redactHomeDir()` — substitui o diretório home por `~` (o nome do usuário aparece em stack traces)
- `scrubErrorText()` — limita a 64 KB, com margem de 16 KB para não cortar credenciais no meio
- `scrubStack()` — o message é substituído pela forma já scrubbed; o stack é scrubbed separadamente

### 6.4 Classificação de erros

`error-classification.ts` define o que é "erro esperado" (não é bug do CLI):

- 4xx do API (statusCode ou http.statusCode)
- Comando não encontrado (exit 127 ou message específico)
- SIGINT (Ctrl+C)
- Login não interativo (piped input, CI, 401 re-auth)
- Node version não suportado
- Mensagens de erro do CI git helper (detached HEAD, não em repo git)

## 7. Git integration

### 7.1 Credential helper

`lib/git/git.ts`:

- `configureCredentialHelper()`:
  ```
  git config --global credential.https://git.heroku.com.helper '!heroku git:credentials'
  ```
  - Só escreve se o valor atual não for esse (evita churn do gitconfig)
- `eraseCredentials()`:
  ```
  git credential reject   # com input: protocol=https\nhost=git.heroku.com\n
  ```
- `httpGitUrl(app)`: `https://git.heroku.com/<app>.git`
- `createRemote(remote, url)`: adiciona o remote `heroku` se não existir

### 7.2 Deploy via git

```
git push heroku main
  │
  ├── Git credential helper: '!heroku git:credentials'
  │   └── heroku git:credentials → executa a CLI e devolve username/password
  │       (credenciais vindas do credential store do SO)
  │
  └── git.heroku.com → Heroku Git → Platform API → build
```

## 8. `heroku run` — one-off dynos

`lib/run/dyno.ts` implementa a criação de um one-off dyno:

```typescript
// Resumo do fluxo:
1. GET /apps/{app} → app + stack
2. GET /apps/{app}/formation → process types
3. POST /apps/{app}/dynos {
     attachment: { ... },
     command: buildCommand(...),  // prefixa 'launcher' em apps CNB
     ...
   }
4. Stream logs do dyno via SSE
5. Espera o dyno terminar e retorna exit code
```

- `buildCommand` adiciona `launcher` no início do comando para apps CNB (que usam `launcher` como entrypoint)
- O dyno é criado com `attach: true` — o CLI streama a saída em tempo real
- `heroku run --detach` executa sem streamar (para jobs longos)

## 9. Containers (Docker)

`lib/container/docker-helper.ts` + `src/commands/container/`:

- `DockerHelper.buildImage({arch, buildArgs, dockerfile, noCache, path, resource})`:
  - `docker build -f <dockerfile> -t <resource> [--platform linux/amd64] [--no-cache] [--provenance false --sbom false] [--build-arg ...] <cwd>`
  - `--platform linux/amd64` quando `arch` for `arm64`/`aarch64` (ex.: Mac M1/M2)
  - `--provenance false --sbom false` apenas quando docker >= 24.0.0 (o registry do Heroku não suporta attestations/SBOM)
- `DockerHelper.chooseJobs(jobs)`:
  - Descobre `Dockerfile.<processType>` por process type (do Procfile)
  - Se múltiplos, prompt interativo
- Comandos: `container:login`, `container:push`, `container:pull`, `container:run`, `container:release`, `container:rm`

## 10. CI (Test Runs)

`lib/ci/test-run.ts`:

- **WebSocket:** `wss://particleboard.heroku.com/socket` (overridável)
- **Estados:** building → running → succeeded/failed/errored/cancelled
- **Display:** icons por status (✓, ✗, !, -)
- **Stream:** `node:https` + `phoenix` + `ws`
- `displayAndExit()` — exibe o teste e sai com exit code apropriado
- `displayTestRunInfo()` — trata single vs. parallel test runs

### Pipeline setup (`lib/pipelines/setup/setup-pipeline.ts`)

- Usa **Kolkrabbi** (API interna do Heroku para pipelines)
- `kolkrabbi.updateAppLink(app, settings)` — vincula app ao pipeline
- `kolkrabbi.updatePipelineRepository(pipelineID, ciSettings)` — configura repositório de CI

## 11. REPL

`lib/repl.ts` — `HerokuRepl`:

- Uses `node:readline/promises` (não o módulo antigo)
- `parseLine(input)` → tokens (com suporte a flags com valor)
- `scanArgs(args, cmd.flags)` → separa flags do positionals
- Suporte a:
  - `exit`, `history`, `set <flag> <value>`, `unset <flag>`
  - Tab completion (`ReplCompleter`)
  - History (persistida em `test/helpers/...`)
- **MCP mode:** quando `HEROKU_MCP_MODE=true`, o REPL lê resultados entre marcadores (usado pelo MCP server)

## 12. MCP Server

`src/commands/mcp/start.ts`:

- Inicia `@heroku/mcp-server/bin/heroku-mcp-server.mjs` via `node`
- **stdio mode:** pipes stdin/stdout/stderr entre o CLI e o server
- Trata SIGINT/SIGTERM para encerrar o server
- O MCP server expõe os comandos do Heroku via Model Context Protocol
- O `HerokuRepl` em `HEROKU_MCP_MODE=true` opera nesse contexto

## 13. Data (PG/Redis)

### 13.1 Postgres (`src/commands/pg/` + `src/lib/pg/`)

O `pg` topic é extenso — inclui:

- **Backups:** `pg:backups:list`, `pg:backups:restore`, `pg:backups:delete`
- **Copy/Pull/Push:** `pg:copy`, `pg:pull`, `pg:push` (importação/exportação)
- **Credentials:** `pg:credentials:list`, `pg:credentials:reset`
- **Connection pooling:** `pg:connection-pooling:*`
- **Logical replication:** `pg:logical-replication:*`
- **Diagnostics:** `pg:bloat`, `pg:blocking`, `pg:calls`, `pg:cache-hit`, `pg:long-running-queries`, `pg:locks`, `pg:seq-scans`, `pg:unused-indexes`, `pg:table-size`, `pg:total-table-size`, `pg:index-size`, `pg:index-usage`, etc.
- **Settings:** `pg:settings:*` (incl. auto-explain)
- **Upgrade:** `pg:upgrade:*`
- **Links:** `pg:links:*`
- **PSQL:** `pg:psql`

`lib/data/` contém:
- `create-pool.ts` — cria pools de conexão
- `logical-replication.ts` — operações de logical replication
- `parse-provision-opts.ts` — parse de opções de provisionamento
- `display-quota.ts` — exibe quotas
- `types.ts` — tipos de data

### 13.2 Redis (`src/commands/redis/` + `src/lib/redis/`)

- `redis:list`, `redis:info`, `redis:flush`, `redis:password`, `redis:config`
- `lib/redis/api.ts` — cliente da API Redis

## 14. Testes

### 14.1 Estrutura

| Tipo | Quantidade | Como roda | O que testam |
|---|---|---|---|
| Unit | 430 | `mocha test/**/*.unit.test.ts` | Comandos + lib em modo in-memory |
| Acceptance | 2 | `mocha test/**/*.acceptance.test.ts` | Subprocesso (executa o CLI de verdade) |
| Integration | 7 | `mocha test/**/*.integration.test.ts` | API fake (sem rede) |
| Smoke | 1 | `mocha test/**/smoke.acceptance.test.ts` | Smoke test rápido |

### 14.2 Configuração

`.mocharc.json`:
```json
{
  "require": ["test/helpers/init.mjs", "test/helpers/hooks.ts"],
  "watch-extensions": ["ts"],
  "recursive": true,
  "reporter": "spec",
  "timeout": 360000,
  "node-option": ["import=./test/register.mjs"],
  "color": true
}
```

- `test/helpers/init.mjs` — inicializa o ambiente
- `test/helpers/hooks.ts` — hook de setup por teste
- `test/register.mjs` — registro do TypeScript

### 14.3 Stubs

`test/helpers/stubs/`:
- `get.ts`, `post.ts`, `put.ts`, `patch.ts`, `delete.ts` — stubs de métodos HTTP
- `sni-endpoints.ts` — stubs de SNI endpoints

`test/helpers/`:
- `credential-manager-stub.ts` — stub do credential manager
- `hooks.ts` — hook de setup
- `init.mjs` — inicialização
- `run-cli-subprocess.ts` — executa o CLI como subprocesso
- `test-instances.ts` — instâncias de teste
- `ux-stub.ts` — stub de `ux`
- `wrappers/` — wrappers para executar comandos em modo in-memory

### 14.4 Rodando os testes

```bash
# Todos os unitários
npm run test:ci:unit

# Com cobertura
npm run test:ci:unit:coverage

# Um arquivo específico
npm run test:file

# Aceitação (subprocesso)
npm run test:ci:acceptance

# Integração (API fake)
npm run test:ci:integration

# Smoke
npm run test:ci:smoke
```

## 15. Dicas de debugging

| Situação | Como debugar |
|---|---|
| Ver logs do CLI | `DEBUG=* heroku <comando>` |
| Ver apenas git | `DEBUG=git heroku <comando>` |
| Ver apenas CI | `DEBUG=ci heroku <comando>` |
| Desabilitar telemetria | `DISABLE_TELEMETRY=true heroku <comando>` |
| Ver performance | `DEBUG=oclif:perf heroku <comando>` |
| Debugar worker de telemetria | `DEBUG=true heroku <comando>` (worker herda stderr) |
| Testar sem build | `npm run build:dev && ./bin/run.js` |
| Ver o manifest oclif | `cat oclif.manifest.json` |

## 16. Ordem sugerida para leitura

1. **Este documento** — visão geral
2. **`docs/01-cli-architecture.md`** — arquitetura interna
3. **`AGENTS.md`** — diretrizes de design
4. **`bin/run.js`** — entrypoint
5. **`src/hooks/init/setup-otel-telemetry.ts`** — como a telemetria se conecta
6. **`src/lib/analytics-telemetry/`** — telemetria completa
7. **`src/lib/git/git.ts`** — integração git
8. **`src/commands/apps/create.ts`** — exemplo de comando completo
9. **`src/lib/run/dyno.ts`** — one-off dynos
10. **`test/helpers/stubs/`** — como testar
11. **`docs/02-platform-architecture.md`** — plataforma Heroku
12. **`docs/03-key-flows.md`** — flows principais
13. **`docs/06-advanced-architecture.md`** — detalhes avançados

## 17. Contribuir

1. Fork do repositório
2. `npm install`
3. Crie uma branch: `git checkout -b feature/my-feature`
4. Desenvolva (siga `AGENTS.md`)
5. Teste: `npm run test:ci:unit`
6. Lint: `npm run lint`
7. Spelling: `npm run cspell:commit`
8. Commit e PR

## 18. Referências

- [AGENTS.md](AGENTS.md) — diretrizes de design (RFC 000282)
- [devcenter.heroku.com/platform-api](https://devcenter.heroku.com/platform-api) — Platform API
- [oclif docs](https://oclif.io/docs) — framework oclif
- [Heroku CLI docs](https://devcenter.heroku.com/articles/heroku-cli) — documentação oficial do CLI
