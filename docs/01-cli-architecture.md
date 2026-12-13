# 01 — Arquitetura Interna do Heroku CLI (Nível 4 em profundidade)

## 1. Visão geral

O Heroku CLI é um **cliente de linha de comando em TypeScript** que usa o framework **Oclif** (v4) como framework de execução. Ele é distribuído no npm como `heroku` e requer **Node.js ≥ 20**.

- **Entrada principal**: `bin/run.js` → `dist/index.js` → `export {run} from '@oclif/core'`
- **Estrutura**: `src/commands/` (comandos), `src/lib/` (lógica de negócio), `src/hooks/` (lifecycle), `src/flags/` (flags comuns)

## 2. Tree de diretórios

```
heroku-cli/
├── bin/
│   └── run.js                 # Entry point (chama dist/index.js)
├── src/
│   ├── index.ts               # export {run} from '@oclif/core'
│   ├── command.ts             # Classe base Command (estende @oclif/core)
│   ├── commands/              # 40 topics, 312 arquivos .ts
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
│   │   │   └── telemetry-manager.ts
│   │   ├── config/            # Configuração do CLI
│   │   ├── pg/                # Postgres helpers
│   │   ├── redis/             # Redis helpers
│   │   ├── pipelines/         # Pipeline logic
│   │   ├── apps/              # App logic
│   │   ├── releases/          # Release logic
│   │   └── ...
│   ├── flags/                 # Flags compartilhadas
│   │   ├── app.ts
│   │   ├── org.ts
│   │   ├── team.ts
│   │   ├── pipeline.ts
│   │   ├── index.ts
│   │   └── ...
│   ├── types/                 # Tipos TypeScript
│   │   └── netrc-parser.d.ts
│   ├── autocomplete.ts        # Autocomplete (bash/zsh)
│   ├── completions.ts         # Geração de completions
│   ├── prompter.ts            # Prompts interativos
│   ├── prompt.ts              # Prompts interativos
│   ├── mutex.ts               # Mutex para concorrência
│   ├── request-id.ts          # Tracking de request ID
│   ├── particleboard-client.ts # Cliente Particleboard (telemetria)
│   └── file.ts                # Utilitários de arquivo
├── test/
│   ├── unit/                  # Testes unitários (mocha)
│   ├── acceptance/            # Testes de aceitação
│   └── integration/           # Testes de integração
├── docs/                      # 51 arquivos markdown (documentação dos comandos)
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

O `configureCredentialHelper` executa:
```bash
git config --global credential.helper /path/to/heroku/git-credentials
```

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
  → Envia traces OpenTelemetry (OTLP HTTP)

finally hook: send-otel-and-sentry-errors.ts
  → Envia erros ao Sentry
```

### Bibliotecas de telemetria

- `@opentelemetry/*` — traces, OTLP HTTP exporter
- `@sentry/node` + `@sentry/opentelemetry` — error tracking
- `src/particleboard-client.ts` — cliente Particleboard (telemetria interna)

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

| Plugin | Funcionalidade |
|---|---|
| `@oclif/plugin-help` | Comandos de ajuda (`--help`) |
| `@oclif/plugin-update` | Comandos de atualização (`heroku update`) |
| `@oclif/plugin-which` | Mostra caminho do binário |
| `@oclif/plugin-not-found` | Trata comandos não encontrados |
| `@oclif/plugin-search` | Busca comandos |
| `@oclif/plugin-version` | Mostra versão |
| `@oclif/plugin-warn-if-update-available` | Aviso de atualização disponível |
| `@oclif/plugin-commands` | Comandos de plugins |
| `@oclif/plugin-plugins` | Gerenciamento de plugins |
| `@oclif/table` | Output em tabela |

## 12. Convenções de design (RFC 000282)

O `AGENTS.md` do repositório define as diretrizes de design:

- **Naming**: kebab-case para comandos, flags e argumentos
- **Flags**: `--flag` (ou `-f` char), descrição curta
- **Args**: posicionais, com descrições
- **Help text**: formato consistente, com exemplos
- **Exit codes**: 0 (sucesso), 1 (erro), 2 (erro de uso)
- **Telemetria**: toda coleta de dados deve ser opt-out
- **Cores**: sistema de cores consistente (ANSI)