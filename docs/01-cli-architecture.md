# 01 — Arquitetura Interna do Heroku CLI (Nível 4 em profundidade)

## 1. Visão geral

O Heroku CLI é um **cliente de linha de comando em TypeScript** que usa o framework **Oclif** (v4) como framework de execução. Ele é distribuído no npm como `heroku` e requer **Node.js ≥ 20**.

- **Entrada principal**: `bin/run.js` → `dist/index.js` → `export {run} from '@oclif/core'`
- **Estrutura**: `src/commands/` (comandos), `src/lib/` (lógica de negócio), `src/hooks/` (lifecycle), `src/types/` (tipos extras)

## 2. Tree de diretórios

```
heroku-cli/
├── bin/
│   └── run.js                 # Entry point (chama dist/index.js)
├── src/
│   ├── index.ts               # export {run} from '@oclif/core'
│   ├── global.d.ts            # Declarações globais (globalThis.cliTelemetry, etc.)
│   ├── nls.ts / nls-data.ts   # Internationalization (i18n)
│   ├── commands/              # 40 dirs de comando (37 topics no package.json), 360 arquivos .ts
│   │   ├── apps/              # apps:create, apps:list, apps:destroy, etc.
│   │   ├── auth/              # login, logout, whoami, token
│   │   ├── addons/            # add-ons: list, configure, destroy, configure
│   │   ├── buildpacks/        # buildpacks:list, buildpacks:set, etc.
│   │   ├── ci/                # CI: test-runs, test-nodes
│   │   ├── config/            # config:vars, config:update, config:list
│   │   ├── container/         # containers (builds)
│   │   ├── data/              # data:explore
│   │   ├── domains/           # domínios e custom domains
│   │   ├── git/               # git:credentials, git:push, git:pull
│   │   ├── keys/              # SSH keys
│   │   ├── local/             # local:run (execução local)
│   │   ├── logs/              # logs:tail, logs:tail
│   │   ├── mcp/               # MCP server (experimental)
│   │   ├── orgs/              # orgs:list, orgs:create, orgs:destroy
│   │   ├── pipelines/         # pipelines:create, pipelines:list, etc.
│   │   ├── pg/                # Postgres helpers
│   │   ├── redis/             # Redis helpers
│   │   ├── releases/          # releases:stage, releases:info, releases:roll-back
│   │   ├── run/               # heroku run (executar comando em dyno)
│   │   ├── sessions/          # sessões de execução
│   │   ├── spaces/            # spaces (apps em cluster)
│   │   ├── teams/             # teams:list, teams:add, etc.
│   │   ├── usage/             # usage:logs, usage:report
│   │   └── webhooks/          # webhooks:create, webhooks:list, etc.
│   ├── hooks/                 # Oclif hooks (lifecycle)
│   │   ├── init/              # Executados antes de qualquer comando
│   │   │   ├── setup-otel-telemetry.ts   # Inicializa OTel + Sentry
│   │   │   ├── terms-of-service.ts       # Verifica terms of service
│   │   │   ├── configure-git-credential-manager.ts  # Configura git credential helper
│   │   │   └── version.ts                # Verifica versão
│   │   ├── prerun/            # Executados antes de cada comando
│   │   │   └── collect-and-send-herokulytics.ts  # Coleta métricas → Herokulytics
│   │   ├── postrun/           # Executados depois de cada comando
│   │   │   └── send-otel-telemetry.ts  # Envia traces OTel
│   │   ├── finally/           # Executados no fim (sempre)
│   │   │   └── send-otel-and-sentry-errors.ts  # Envia erros ao Sentry
│   │   ├── update/            # Comandos de atualização do CLI
│   │   │   ├── tidy.ts
│   │   │   ├── brew.ts
│   │   │   ├── completions.ts
│   │   │   └── show-version-info.ts
│   │   ├── preupdate/         # Antes de atualizar
│   │   │   └── check-npm-auth.ts
│   │   ├── command_not_found/ # Trata comandos não encontrados
│   │   │   └── setup-otel-telemetry.ts
│   │   └── recache.ts         # Cache de dados (inicializado no login)
│   ├── lib/                   # Lógica de negócio (por domínio)
│   │   ├── api.ts             # Funções de API (pipelines, apps, etc.)
│   │   ├── git/               # Git utilities (git.ts)
│   │   │   └── git.ts         # Configura credential helper, executa git
│   │   ├── analytics-telemetry/  # Configuração de telemetria
│   │   │   ├── telemetry-config.ts
│   │   │   ├── telemetry-manager.ts
│   │   │   ├── telemetry-scrubbing.ts
│   │   │   └── sentry-client.ts
│   │   ├── config/            # Configuração do CLI
│   │   ├── pg/                # Postgres helpers
│   │   ├── redis/             # Redis helpers
│   │   ├── pipelines/         # Pipeline logic
│   │   ├── apps/              # App logic
│   │   ├── releases/          # Release logic
│   │   ├── ci/                # CI (test runs)
│   │   ├── run/               # heroku run (one-off dyno)
│   │   ├── local/             # Execução local (Foreman)
│   │   ├── repl/              # REPL interativo
│   │   ├── spaces/            # Spaces (apps em cluster)
│   │   ├── webhooks/          # Webhooks
│   │   ├── telemetry/         # Telemetria (worker process)
│   │   ├── lazy-module-loader.ts  # Lazy loading de módulos
│   │   ├── process-shutdown.ts    # Shutdown limpo de worker
│   │   ├── confirm-command.ts     # Confirmação de destruição
│   │   └── utils/             # Utilitários genéricos
│   ├── types/                 # Tipos TypeScript
│   │   └── netrc-parser.d.ts
├── test/
│   ├── unit/                  # Testes unitários (mocha)
│   ├── acceptance/            # Testes de aceitação
│   └── integration/           # Testes de integração
├── docs/                      # 52 arquivos markdown (documentação dos comandos)
├── package.json               # v11.15.0, ~73 deps
└── AGENTS.md                  # Diretrizes de design (RFC 000282)
```

## 3. Fluxo de execução

```
$ heroku apps:list
         │
         ▼
   bin/run.js
         │
         ▼
   dist/index.js
         │
         ▼
   @oclif/core run()
         │
         ├── 1. init hooks
         │     ├── setup-otel-telemetry.ts
         │     ├── terms-of-service.ts
         │     ├── configure-git-credential-manager.ts
         │     └── version.ts
         │
         ├── 2. Parse command & flags
         │     (oclif parse → Command instance)
         │
         ├── 3. prerun hooks
         │     └── collect-and-send-herokulytics.ts
         │
         ├── 4. Command.run()
         │     ├── this.heroku (APIClient)
         │     ├── this.config (Oclif config)
         │     └── this.log() / this.error()
         │
         ├── 5. postrun hooks
         │     └── send-otel-telemetry.ts
         │
         └── 6. finally hooks
               └── send-otel-and-sentry-errors.ts
```

## 4. Camada de comandos (`src/commands/`)

### Estrutura

Cada comando é uma **classe TypeScript** que estende `Command` (de `@heroku-cli/command`). O padrão é:

```typescript
import {Command, flags} from '@heroku-cli/command'
import * as Heroku from '@heroku-cli/schema'

export default class List extends Command {
  static description = 'list apps'
  static flags = {
    org: flags.string({description: 'organization to list apps for'}),
  }

  async run() {
    const {flags} = await this.parse(List)
    const {body: apps} = await this.heroku.get<Heroku.App[]>('/apps')
    // ...
  }
}
```

### Temas (topics)

| Topic | Comandos principais |
|---|---|
| `apps` | create, list, destroy, info, config, domain, scale, release, build |
| `auth` | login, logout, whoami, token, sso |
| `addons` | list, configure, destroy, configure, enable, disable |
| `buildpacks` | list, set, unset, detect, update |
| `ci` | test-runs, test-nodes, test-runs:create, test-runs:list |
| `config` | vars, update, list, clear |
| `container` | list, build, push, deploy |
| `data` | explore |
| `domains` | add, remove, list, info |
| `git` | credentials, push, pull, ls-remote |
| `keys` | add, remove, list, clear |
| `local` | run (execução local via Procfile) |
| `logs` | tail, tail |
| `mcp` | serve (MCP server experimental) |
| `orgs` | list, create, destroy, info |
| `pipelines` | create, list, destroy, add-app, remove-app, config-vars |
| `pg` | expand, compress, create, drop |
| `redis` | flush, keys, value, set |
| `releases` | stage, info, roll-back, list |
| `run` | executar comando em dyno |
| `sessions` | list, info, destroy |
| `spaces` | list, create, destroy, info |
| `teams` | list, add, remove, info |
| `usage` | logs, report |
| `webhooks` | create, list, destroy, test |

## 5. Camada de API (`src/lib/api.ts` + `@heroku-cli/command`)

### Headers de API

```typescript
export const V3_HEADER = 'application/vnd.heroku+json; version=3'
export const SDK_HEADER = 'application/vnd.heroku+json; version=3.sdk'
export const FILTERS_HEADER = `${V3_HEADER}.filters`
export const PIPELINES_HEADER = `${V3_HEADER}.pipelines`
const CI_HEADER = `${V3_HEADER}.ci`
```

### Endpoints principais

- `/apps` — CRUD de apps
- `/users/{id}` — informações do usuário
- `/account` — informações da conta
- `/pipelines/{id}` — CRUD de pipelines
- `/pipelines/{id}/pipeline-couplings` — acoplamento de pipelines
- `/pipelines/{id}/stage/test/config-vars` — config vars de pipeline
- `/test-runs` — test runs (CI)
- `/test-runs/{id}/test-nodes` — test nodes
- `/apps/{appId}/releases` — releases
- `/teams/{id}` — equipes
- `/filters/apps` — filtro de apps por ID
- `/app-setups` — setup de apps (build)

### Cliente de API

O `APIClient` vem de `@heroku-cli/command` (pacote externo). Ele:

1. Autenticado via **Bearer token** (token OAuth 2.0)
2. Faz requisições **HTTPS** ao `api.heroku.com`
3. Suporta headers de versão (`V3_HEADER`, `SDK_HEADER`, etc.)
4. Suporta `retryAuth` (re-autenticação se token expirou)
5. Suporta `partial: true` (paginação)

## 6. Autenticação e credenciais

### Métodos de login

| Método | Flag | Descrição |
|---|---|---|
| Browser (SSO) | `--browser` | Abre navegador com SSO (sso.heroku.com/saml) |
| Interactive | `--interactive` | Username/password direto |
| SSO (empresa) | `--sso` | SSO enterprise (hidden) |

### Fluxo de login

```
heroku auth:login
  │
  ├── 1. this.heroku.login({browser, expiresIn, method})
  │     ├── Se browser: abre navegador → SSO (sso.heroku.com/saml)
  │     │   → cli-auth.heroku.com (OAuth callback)
  │     │   → Token gerado e armazenado
  │     └── Se interactive: username + password → cli-auth.heroku.com
  │
  ├── 2. this.heroku.get('/account') → mostra "Logged in as <email>"
  │
  ├── 3. git.configureCredentialHelper() → heroku git:credentials
  │
  └── 4. config.runHook('recache', {type: 'login'})
        → Inicializa cache de dados
```

### Storage de credenciais

O `credential-manager-core` (interno do Heroku) seleciona o storage conforme a plataforma:

| Plataforma | Storage |
|---|---|
| macOS | Keychain |
| Windows | Credential Store (Windows) |
| Linux | Secret Service / netrc |
| Linux (fallback) | `~/.netrc` |

## 7. Integração com Git

### `heroku git:credentials`

Configura o **git credential helper** para que `git push` e `git pull` usem as credenciais do Heroku automaticamente.

### `src/lib/git/git.ts`

```typescript
class Git {
  configureCredentialHelper(): Promise<void>
  eraseCredentials(): Promise<void>
  // ...
}
```

O `configureCredentialHelper` executa (somente se o valor atual não for este):
```bash
git config --global credential.https://git.heroku.com.helper '!heroku git:credentials'
```
O prefixo `!` faz o git tratar a saída do comando como credenciais. `heroku git:credentials` lê o credential store do SO e devolve `protocol`, `host`, `username`, `password`. `eraseCredentials()` executa `git credential reject` para limpar o cache local.

## 8. Telemetria e observabilidade

### Fluxo

```
init hook: setup-otel-telemetry.ts
  → Verifica se telemetria está habilitada (telemetry-config.ts)
  → Se sim: setupTelemetry(config, options)
  → globalThis.cliTelemetry = telemetryManager

prerun hook: collect-and-send-herokulytics.ts
  → Coleta métricas do comando (nome, flags, duração)
  → Envia ao Herokulytics

postrun hook: send-otel-telemetry.ts
  → Envia traces OpenTelemetry (OTLP HTTP) via worker process separado

finally hook: send-otel-and-sentry-errors.ts
  → Envia erros ao Sentry (com scrubbing de credenciais)
```

### Worker de telemetria (arquitetura)

O transporte de telemetria roda em um **processo separado**, nunca no processo principal:

1. `send-otel-telemetry.ts` executa `spawn(node, dist/lib/analytics-telemetry/telemetry-worker.js, {detached: true})` e chama `child.unref()` — o CLI sai imediatamente sem esperar o worker.
2. O worker lê um **JSON envelope** via stdin (comando, duração, exit code, stack, flags).
3. Dependendo do `_type`:
   - `herokulytics` → `BackboardHerokulyticsClient`
   - `error` → reconstrói o `Error` e envia via `BackboardOtelClient` (OTLP HTTP → Honeycomb) + `SentryClient`.
4. Timeout máximo de 10s. Falhas são silenciosas por design.

**Motivo:** telemetria é I/O de rede — não deve nunca bloquear a experiência do usuário. Se falhar, não afeta o comando.

### Scrubbing de credenciais

Antes de qualquer dado sair do processo:

- `@heroku/js-blanket` aplica padrões de regex para tokens, headers `Authorization`, URLs com `password=`, query strings com `secret`/`token`/`key`, JWTs.
- `redactHomeDir()` substitui o diretório home por `~` (evita username em stack traces).
- `scrubErrorText()` limita a 64 KB com margem de 16 KB (não corta credenciais no meio).
- `scrubStack()` scrubba o message e o stack separadamente.

### Classificação de erros

`error-classification.ts` define o que é "erro esperado" (não é bug do CLI): 4xx da API, comando não encontrado (exit 127), Ctrl+C (SIGINT), login não interativo, Node version incompatível, mensagens do git credential helper. Erros esperados vão só ao Honeycomb; erros inesperados vão ao Honeycomb + Sentry.

### Bibliotecas de telemetria

- `@opentelemetry/*` — traces, OTLP HTTP exporter
- `@sentry/node` + `@sentry/opentelemetry` — error tracking
- `particleboard.heroku.com` — hostname do serviço de telemetria/CI interno da Heroku (WebSocket em `wss://particleboard.heroku.com/socket` para test runs de CI)
- `@heroku/js-blanket` — scrubbing de credenciais

## 9. Execução local (`heroku local:run`)

O comando `heroku local:run` executa a aplicação localmente usando o **Procfile** e o **Node Foreman** (vendorado em `src/lib/local/foreman/`, baseado no Node Foreman v3.0.1 — não é mais uma dependência npm externa). Ele:

1. Lê o Procfile do repositório (`lib/local/load-foreman-procfile.ts`)
2. Valida o arquivo de ambiente `.env` (`lib/local/env-file-validator.ts`)
3. Subprocessa cada processo definido no Procfile (web, worker, etc.)
4. Expõe portas localmente (flag `--port`)
5. Força a execução via `fork-foreman.ts` → `run-foreman.cjs`

## 10. Configuração e estado

- **Config dir**: `~/.config/heroku` (XDG config dir)
- **State**: tokens, configurações de organização, cache
- **Cache**: inicializado no login (`recache` hook), contém dados de apps, orgs, etc.

## 11. Plugins Oclif

9 plugins embutidos (de `oclif.plugins` em `package.json`):

| Plugin | Funcionalidade |
|---|---|
| `@oclif/plugin-help` | Comandos de ajuda (`--help`) |
| `@oclif/plugin-update` | Comandos de atualização (`heroku update`) |
| `@oclif/plugin-which` | Mostra caminho do binário |
| `@oclif/plugin-not-found` | Trata comandos não encontrados |
| `@oclif/plugin-search` | Busca comandos |
| `@oclif/plugin-version` | Mostra versão |
| `@oclif/plugin-warn-if-update-available` | Aviso de atualização disponível |
| `@oclif/plugin-commands` | Lista todos os comandos |
| `@oclif/plugin-plugins` | Gerenciamento de plugins |

> `@oclif/table` é uma **dependência** (usado para formatação em tabela), não um plugin.
>
> Aliases de plugins externos descontinuados estão em `oclif.aliases` (ex.: `heroku-cli-api` → `api`, `heroku-repo` → `@heroku-cli/plugin-heroku-repo`).

## 12. Convenções de design (RFC 000282)

O `AGENTS.md` do repositório define as diretrizes de design:

- **Naming**: kebab-case para comandos, flags e argumentos
- **Flags**: `--flag` (ou `-f` char), descrição curta
- **Args**: posicionais, com descrições
- **Help text**: formato consistente, com exemplos
- **Exit codes**: 0 (sucesso), 1 (erro), 2 (erro de uso)
- **Telemetria**: toda coleta de dados deve ser opt-out
- **Cores**: sistema de cores consistente (ANSI)