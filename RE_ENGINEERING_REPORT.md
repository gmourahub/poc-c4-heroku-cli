# Engenharia Reversa — Heroku CLI v11.15.0

> **Metodo de analise:** leitura direta do codigo-fonte (repo sem `.git`/`node_modules`, 996 arquivos `.ts`).
> Cada afirmacao abaixo cita o **caminho de arquivo** (relativo a raiz do repo) e, quando useful, um **trecho de codigo**.
> O repo nao contem `node_modules`, portanto as partes implementadas em pacotes externos (`@heroku-cli/command`, `@heroku/heroku-cli-util`, `@heroku/http-call`) sao referenciadas mas **não visíveis** aqui — veja "CONFIDENCE / OPEN QUESTIONS".

---

## 1. Estrutura e Entry Point

### 1.1 `package.json` (raiz)
Campos-chave:

| Campo | Valor |
|---|---|
| `name` | `heroku` |
| `version` | `11.15.0` |
| `bin` | `./bin/run.js` |
| `engines.node` | `>=20` |
| `build` script | `rm -rf dist && tsc && npm run manifest` |

O projeto e compilado com `tsc` para `dist/`. O `bin` aponta para o JS compilado.

### 1.2 Entry point: `bin/run.js` (73 linhas)
Este e o ponto de entrada real. Ele:

1. Importa `Errors, flush, handle, run, settings` do `@oclif/core`.
2. Habilita tracking de performance se `DEBUG` contiver `oclif:perf`.
3. Define `HEROKU_UPDATE_INSTRUCTIONS`.
4. **Importa dinamicamente** o telemetria e, se habilitado, monta handlers (`beforeExit`, `SIGINT`, `SIGTERM`).
5. Chama o runner do oclif: `await run(process.argv.slice(2), import.meta.url)`.
6. No `.catch`, trata crashes de Nodeunsupported substituindo por mensagem acionavel.

Trecho (linhas 8-10):
```js
if (process.env.DEBUG?.includes('oclif:perf') || process.env.DEBUG === 'oclif:*' || process.env.DEBUG === '*') {
  settings.performanceEnabled = true
}
```

Trecho (linhas 40-44) — ponto de entrada:
```js
await run(process.argv.slice(2), import.meta.url)
  .then(async result => {
    flush()
    return result
  })
```

### 1.3 `src/index.ts` (1 linha)
```ts
export {run} from '@oclif/core'
```
Apenas re-exporta. O ponto de entrada de *execucao* real e `bin/run.js`; `src/index.ts` e um artefato de build/exports (nada de logic).

### 1.4 Descoberta de comandos (oclif)
Em `package.json`, dentro da chave `oclif`:
```json
"commands": "./dist/commands",
"bin": "heroku",
"dirname": "heroku"
```
O oclif descobre comandos automaticamente a partir de `./dist/commands` (compilado a partir de `src/commands`). Cada arquivo `.ts` em `src/commands/**` vira um comando.

### 1.5 Layout geral do repo
```
bin/run.js                 # entry point
src/index.ts               # re-export (1 linha)
src/commands/              # 50+ grupos de comandos (apps, auth, config, ps, ...)
src/lib/                   # camada de helpers (api.ts, accounts/, config/, ...)
src/hooks/                 # hooks de lifecycle do oclif (init, prerun, postrun, ...)
src/types/                 # tipagens (apenas netrc-parser.d.ts no topo)
test/                      # testes (nock contra https://api.heroku.com:443)
```

---

## 2. Arquitetura de Comandos

### 2.1 Classe de comando
Cada comando e uma classe TypeScript que estende `Command` de `@heroku-cli/command` (que por sua vez extende o `Command` do oclif). Exemplo representativo: `src/commands/apps/info.ts`.

```ts
import {Command, flags} from '@heroku-cli/command'
...
export default class AppsInfo extends Command {
  static args = { app: Args.string({hidden: true}) }
  static description = 'show detailed app information'
  static flags = {
    app: flags.app(),
    json: flags.boolean({char: 'j', description: 'output in json format'}),
    remote: flags.remote(),
    shell: flags.boolean({char: 's', description: 'output more shell friendly key/value pairs'}),
  }
  static topic = 'apps'
  static hiddenAliases = ['info']

  async run() {
    const {args, flags} = await this.parse(AppsInfo)
    const app = args.app || flags.app
    ...
    const info = await getInfo(app, this, flags.extended)
    ...
  }
}
```

Patrones consistentes:
- `static args` / `static flags` / `static description` / `static examples` / `static topic` — metadados declarativos.
- `static flags` usa helpers `flags.app()`, `flags.boolean()`, `flags.remote()` etc.
- `async run()` faz `this.parse(CommandClass)` para resolver args/flags, depois executa a logica.

### 2.2 Grupos de comandos (`src/commands/`)
47 topics (40 diretórios + 7 arquivos top-level — `console.ts`, `dashboard.ts`, `logs.ts`, `rake.ts`, `regions.ts`, `repl.ts`, `status.ts`): `access`, `accounts`, `addons`, `apps`, `auth`, `authorizations`, `autocomplete`, `buildpacks`, `certs`, `ci`, `clients`, `config`, `console.ts`, `container`, `dashboard.ts`, `data`, `domains`, `drains`, `features`, `git`, `keys`, `labs`, `local`, `logs.ts`, `maintenance`, `mcp`, `members`, `notifications`, `orgs`, `pg`, `pipelines`, `ps`, `rake.ts`, `redis`, `regions.ts`, `releases`, `repl.ts`, `reviewapps`, `run`, `sessions`, `spaces`, `status.ts`, `teams`, `telemetry`, `usage`, `version`, `webhooks`.

### 2.3 Plugin system
- `@oclif/plugin-plugins` (na lista de `plugins` do `oclif`) carrega plugins externos `@heroku/*`.
- `package.json` tem uma tabela `oclif.aliases` que remapeia nomes antigos de plugins para novos (ex.: `"heroku-api-plugin": "api"`, `"heroku-cli-deploy": "java"`, `"heroku-sudo": "@heroku/sudo"`).
- Os plugins oficiais (`@oclif/plugin-help`, `plugin-not-found`, `plugin-update`, `plugin-version`, etc.) estendem o comportamento base (help, update, version).

### 2.4 Ajustes de uso dos pacotes externos
Contagem de arquivos em `src/` que importam cada pacote externo:
- `@heroku-cli/command`: **388** arquivos
- `@heroku/heroku-cli-util`: **360** arquivos
- `@heroku/http-call`: **20** arquivos

Isso confirma que o repo e a camada "app" (comandos + helpers); o framework de comando e o cliente de HTTP vivem nos pacotes externos.

---

## 3. Camada de API / HTTP

### 3.1 Cliente HTTP (externo)
O cliente HTTP real e o `APIClient` de `@heroku-cli/command` — **nao presente neste repo**. Os comandos acessam-o via `this.heroku` (injetado pela base `Command`). Os helpers em `src/lib/api.ts` chamam `heroku.get/post/patch/delete/request`.

Portanto, o transporte HTTP (got/node-fetch/undici, retry, headers, etc.) e implementado nos pacotes externos. Neste repo apenas veem-se os *chamados* e os *endpoints*.

### 3.2 `src/lib/api.ts` (187 linhas) — camada de helpers de API
Define media-types e funções para operações de pipeline/CI. Trecho (linhas 6-10):
```ts
export const V3_HEADER = 'application/vnd.heroku+json; version=3'
export const SDK_HEADER = 'application/vnd.heroku+json; version=3.sdk'
export const FILTERS_HEADER = `${V3_HEADER}.filters`
export const PIPELINES_HEADER = `${V3_HEADER}.pipelines`
const CI_HEADER = `${V3_HEADER}.ci`
```

O API Heroku usa **media-type JSON version 3** (`application/vnd.heroku+json; version=3`) e variantes `.sdk`, `.filters`, `.pipelines`, `.ci`.

### 3.3 Endpoints visíveis no repo
- `/apps/${app}` e `/apps/${app}/addons`, `/apps/${app}/dynos`, `/apps/${app}/collaborators`, `/apps/${app}/pipeline-couplings`, `/apps/${app}/releases` (via `src/commands/apps/info.ts` e `src/lib/api.ts`).
- `/pipelines`, `/pipelines/${id}`, `/pipelines?eq[name]=${id}`, `/pipeline-couplings`, `/pipeline-transfers`, `/app-setups`, `/app-setups/${buildId}`.
- `/teams/${teamId}`, `/filters/apps`, `/users/${id}`.
- `/pipelines/${pipelineID}/stage/test/config-vars`, `/test-runs`, `/test-runs/${id}/test-nodes`.
- `/oauth/authorizations` (via `src/commands/auth/token.ts`).

### 3.4 Paginacao
Paginacao via header `Range` (estilo Heroku API v3), ex. (linhas 87 e 137 de `src/lib/api.ts`):
```ts
headers: {Accept: FILTERS_HEADER, Range: 'id ..; max=1000;'}
...
headers: {Accept: SDK_HEADER, Range: 'version ..; order=desc'},
partial: true,
```
`getReleases` usa `Range: 'version ..; order=desc'` com `partial: true`.

### 3.5 Autenticacao HTTP
Token enviado como `Authorization: Bearer`. Exemplo (linhas 170-177 de `src/lib/api.ts`):
```ts
return heroku.request<Heroku.TestRun>(`/test-runs/${testRunIdD}/test-nodes`, {
  headers: {
    Accept: CI_HEADER,
    Authorization: `Bearer ${heroku.auth}`,
  },
})
```
`heroku.auth` e o token atual (provindo do `APIClient`).

### 3.6 Base URL
Base URL confirmada como **`https://api.heroku.com`** em dois lugares:
- Testes: `test/helpers/stubs/get.ts` usa `nock('https://api.heroku.com:443')`.
- `src/lib/accounts/accounts.ts` referencia `netrcInstance.machines['api.heroku.com']` e `['git.heroku.com']`.

### 3.7 Bibliotecas HTTP no `package.json`
`got` ^14.0.0, `node-fetch` ^2.6.7, `undici` ^7, `ws`, `eventsource`. O cliente ativo e `@heroku/http-call` ^5.5.1 (20 arquivos o usam).

---

## 4. Autenticacao e Config

### 4.1 `src/commands/auth/login.ts`
Chama `this.heroku.login({...})` — a fluxo de login (OAuth/SSO/interactive) e **externo**. Suporta:
```ts
// flags
--browser          (SSO via browser)
--expires-in       (validade do token, segundos; default 30 dias)
--interactive      (username/senha)
--sso              (enterprise SSO, hidden)
```
Após login: `git.configureCredentialHelper()`, `git.eraseCredentials()`, e dispara o hook `recache`.

### 4.2 `src/commands/auth/token.ts`
Imprime o token atual (`this.heroku.auth`) e busca `/oauth/authorizations` para encontrar a expiracao. Tokens longos sao criados via `heroku authorizations:create`.

### 4.3 `src/lib/accounts/accounts.ts` (193 linhas) — gerenciamento de contas
Esta e a principal logica de storage de credenciais **dentro do repo**.

**Diretorio de config** (`configDir()`, linhas 138-145):
```ts
private configDir() {
  const legacyDir = path.join(os.homedir(), '.heroku')
  if (fs.existsSync(legacyDir)) {
    return legacyDir
  }
  return path.join(os.homedir(), '.config', 'heroku')
}
```
Ou seja: usa `~/.heroku` se existir (legacy), senao `~/.config/heroku` (XDG).

**Contas** (`accountsDir()` = `<configDir>/accounts`): cada conta e um arquivo YAML (`<name>`) com `username`/`password`, criado com `chmod 0600` (`writeAccountFile`, linhas 185-189):
```ts
fs.writeFileSync(filePath, stringify(content), 'utf8')
fs.chmodSync(filePath, 0o600)
```
Suporta simbolo Ruby legado (`:username`/`:password` → `username`/`password`) via `convertRubySymbols`.

**Modo netrc (default)**: usa `netrc-parser`. `set()` (linhas 116-118) grava credenciais para **ambas** as machines:
```ts
netrcInstance.machines['git.heroku.com'] = {login: current.username, password: current.password || ''}
netrcInstance.machines['api.heroku.com'] = {login: current.username, password: current.password || ''}
await netrcInstance.save()
```
`currentNetrc()` (linhas 53-61) identifica a conta atual pela login de `api.heroku.com` no netrc.

**Modo keychain** (`config.credentialStore` definido): usa `removeAuth` e `writeLoginState` de `@heroku-cli/command/lib/credential-manager.js` (linhas 44-47, 81-86, 97-105). Em modo keychain, o login state e gravado mas o netrc **nao** e tocado.

### 4.4 Sistema de config (externo)
O sistema de config em si (arquivo de config, keys, precedence) e implementado em `@heroku-cli/command` / `@heroku/heroku-cli-util` — **nao visível neste repo**. O `src/lib/config/util.ts` (347 linhas) e, na verdade, uma classe `Editor` (abre um arquivo temporario no `$VISUAL`/`$EDITOR` com cleanup cuidadoso do processo) — **nao** e o storage de config.

---

## 5. Detalhes Internos

### 5.1 O CLI e um servidor MCP (interessante)
`src/commands/mcp/start.ts` — o comando `heroku mcp:start` sobe o servidor MCP do Heroku e faz pipe no stdio:
```ts
const serverPath = join(currentDir, '../../../node_modules/@heroku/mcp-server/bin/heroku-mcp-server.mjs')
const server = MCPStart.spawn('node', [serverPath], { shell: true, stdio: ['pipe', 'pipe', 'pipe'] })
process.stdin.pipe(server.stdin)
server.stdout.pipe(process.stdout)
server.stderr.pipe(process.stderr)
```
Ou seja: o Heroku CLI expoe uma superficie MCP (para agentes de IA) via pacote externo `@heroku/mcp-server` ^1.2.9. O `heroku mcp:start` e um proxy stdio para esse servidor.

### 5.2 Telemetria
- `src/hooks/init/setup-otel-telemetry.ts`: se habilitada, monta `telemetryManager.setupTelemetry(this.config, options)` e guarda em `globalThis.cliTelemetry`.
- `src/lib/analytics-telemetry/telemetry-utils.ts`:
  - Desativada por `DISABLE_TELEMETRY=true` (linhas 114-115, 166).
  - Debug via `debug('heroku:analytics')`.
  - **Worker em background**: sobe `dist/lib/analytics-telemetry/telemetry-worker.js` para nao bloquear o CLI (linhas 247-268), e "silently fail" (erros de telemetria nao afetam o user).
- Hooks: `prerun/collect-and-send-herokulytics.ts`, `postrun/send-otel-telemetry.ts`.
- OpenTelemetry: pacotes `@opentelemetry/*`. Sentry: `@sentry/node` + `@sentry/opentelemetry` (hook `finally` envia erros).

### 5.3 Lazy module loader
`src/lib/lazy-module-loader.ts`: classe singleton que lazy-loads dependencias pesadas via `import()` dinamico (chrono-node, inquirer, lodash, marked, marked-terminal, yaml, date-fns). Evita custo de import inicial.

### 5.4 Hooks de lifecycle (da `oclif.hooks` no `package.json`)
```
init:           version, terms-of-service, setup-otel-telemetry, configure-git-credential-manager
prerun:         collect-and-send-herokulytics
postrun:        send-otel-telemetry
finally:        send-otel-and-sentry-errors
command_not_found: setup-otel-telemetry
preupdate:      check-npm-auth
update:         brew, completions, tidy, recache, show-version-info
recache:        ./dist/hooks/recache
```

### 5.5 Versao e update
- `engines.node`: `>=20`; `update.node.version`: `22.24.0`.
- Update via `@oclif/plugin-update`; assets em S3: bucket `heroku-cli-assets`, host `https://cli-assets.heroku.com`, `xz: true`.
- `bin/run.js` trata crash de Nodeunsupported (`check-node-version.ts`) com mensagem acionavel.

### 5.6 Git credential manager
Hook `init/configure-git-credential-manager` + `git.configureCredentialHelper()` em `auth/login.ts` — configura helper de credenciais para `git.heroku.com`.

---

## 6. Resumo de Arquitetura

```
bin/run.js  ──▶  run() do @oclif/core (entry point)
                    │
                    ├── hooks/init  (version, terms-of-service, otel, git-cred)
                    │
                    ├── discovery: ./dist/commands (auto-discovery oclif)
                    │        │
                    │        └── <Command extends @heroku-cli/command Command>
                    │               static args/flags/topic  +  async run()
                    │               │
                    │               ├── this.parse(CommandClass)      # args/flags
                    │               ├── this.config  (config externa)
                    │               └── this.heroku (APIClient externa)
                    │                        │
                    │                        ├── GET/POST/PATCH/DELETE /apps/... /pipelines/...
                    │                        │   headers: Accept: application/vnd.heroku+json; version=3
                    │                        │   Authorization: Bearer <token>
                    │                        │   Range: ...  (paginacao)
                    │                        └── base URL: https://api.heroku.com
                    │
                    ├── hooks/prerun  (herokulytics)
                    ├── hooks/postrun (otel telemetry)
                    └── hooks/finally (otel + sentry)
```

**Resumo em prosa:**
- O Heroku CLI e um CLI TypeScript baseado em **oclif v4**. `bin/run.js` e o entry point; `src/index.ts` e apenas um re-export.
- Os comandos vivem em `src/commands/` e sao classes `Command` (do `@heroku-cli/command`) com metadados declarativos (`args`/`flags`/`topic`) e um `async run()`.
- O cliente HTTP real, o sistema de config e a mayoria do fluxo de auth sao **externos** (`@heroku-cli/command`, `@heroku/heroku-cli-util`, `@heroku/http-call`). O repo e a camada "app": comandos + helpers (`src/lib/`).
- API: Heroku API v3 JSON (`application/vnd.heroku+json; version=3`) em `https://api.heroku.com`, com paginacao via header `Range` e token Bearer.
- Credenciais: netrc (default, para `api.heroku.com` + `git.heroku.com`) ou keychain (se `credentialStore`); contas guardadas como YAML em `~/.heroku/accounts` ou `~/.config/heroku/accounts` (chmod 0600).
- O CLI expoe tambem um servidor MCP (`heroku mcp:start`) e coleta telemetria (OpenTelemetry + Sentry) em um worker background.

---

## CONFIDENCE / OPEN QUESTIONS

**Alto confidence (verificado diretamente no codigo):**
- Entry point `bin/run.js` + `src/index.ts` (1 linha) — lido.
- Descoberta de comandos via `oclif.commands: "./dist/commands"` — lido em `package.json`.
- `src/lib/api.ts` (media-types, endpoints, `Range`, Bearer) — lido.
- `src/lib/accounts/accounts.ts` (netrc vs keychain, dirs de config, chmod 0600) — lido.
- `src/commands/mcp/start.ts` (servidor MCP) — lido.
- `src/commands/apps/info.ts` (padrao de comando, calls paralelas) — lido.
- Base URL `https://api.heroku.com` — confirmado em `test/helpers/stubs/get.ts` e `accounts.ts`.
- `DISABLE_TELEMETRY=true` — lido em `telemetry-utils.ts`.

**Medio confidence:**
- A `APIClient` e injetada como `this.heroku` e o token e `this.heroku.auth` — inferido de muitos usos; a injeccao em si e no pacote externo.

**Open questions / nao verificavel neste repo (sem `node_modules`):**
1. **Implementacao real do `APIClient`** (transporte, retry, base URL default, como o token e carregado e enviado em cada request) — vive em `@heroku-cli/command`, nao neste repo.
2. **Fluxo real de login/OAuth/SSO** (`this.heroku.login(...)`) — externo.
3. **Sistema de config** (arquivo de config, precedence de keys, onde cada key e lida/gravada) — externo (`@heroku-cli/command` / `heroku-cli-util`).
4. **Onde exatamente o token e persistido** no modo keychain (qual backend: macOS Keychain, Windows Credential Manager, gnome-keyring) — em `@heroku-cli/command/lib/credential-manager.js`, externo.
5. **Conteudo do servidor MCP** (`@heroku/mcp-server`) — externo; apenas o `start` deste repo e visivel.
6. **Versoes exatas resolvidas** das dependencias externas (package-lock.json existe, mas a resolucao efetiva e verificavel apenas com `node_modules` instalado).

> Nota: nenhum valor de credential/token foi incluido. A `LITELLM_API_KEY` e tratado apenas como presente; nao e reproduzida aqui.
