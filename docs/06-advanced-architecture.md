# 06 — Arquitetura Avançada do Heroku CLI

Documento de profundidade para engenheiros que já entenderam a visão geral (docs 01-05). Cobre os mecanismos internos mais delicados do CLI: o entrypoint, o framework oclif, distribuição, segurança, e a integração com a plataforma Heroku.

Tudo aqui foi verificado diretamente no código fonte v11.15.0.

---

## 1. Entrypoint: `bin/run.js`

O ponto de entrada real não é `src/index.ts` (que apenas faz `export {run} from '@oclif/core'`). É `bin/run.js`, que executa o que acontece antes e depois do `run()` do oclif:

```javascript
#!/usr/bin/env -S node --no-deprecation
import {Errors, flush, handle, run, settings} from '@oclif/core'

// 1. Performance tracking (DEBUG=oclif:perf / oclif:* / *)
if (process.env.DEBUG?.includes('oclif:perf') || process.env.DEBUG === 'oclif:*' || process.env.DEBUG === '*') {
  settings.performanceEnabled = true
}

// 2. Mensagem padrão usada pelo plugin-update quando o usuário tenta atualizar
process.env.HEROKU_UPDATE_INSTRUCTIONS = process.env.HEROKU_UPDATE_INSTRUCTIONS || 'update with: "npm update -g heroku"'

// 3. Marcador de tempo do início do CLI (para cliRunDuration)
const cliStartTime = new Date().getTime()

// 4. Setup dos handlers de telemetria (beforeExit, SIGINT, SIGTERM)
if (isTelemetryEnabled()) {
  const {setupTelemetryHandlers} = await import('../dist/lib/analytics-telemetry/worker-client.js')
  setupTelemetryHandlers({cliStartTime, computeDuration, enableTelemetry})
}

// 5. Execução do oclif
await run(process.argv.slice(2), import.meta.url)
  .then(async result => { flush(); return result })
  .catch(async error => {
    // Se for um crash de Node version incompatível → mensagem acionável (exit 1)
    const {isUnsupportedNodeCrash, UNSUPPORTED_NODE_ERROR_CODE, unsupportedNodeMessage} = await import('../dist/lib/check-node-version.js')
    if (isUnsupportedNodeCrash(process.versions.node, error)) {
      const enginesRange = JSON.parse(readFileSync(...package.json)).engines.node
      return handle(new Errors.CLIError(unsupportedNodeMessage(process.versions.node, enginesRange), {code: UNSUPPORTED_NODE_ERROR_CODE, exit: 1}))
    }
    return handle(error)
  })
```

### 1.1 Por que `check-node-version.ts` é especial

O `check-node-version.ts` é **deliberadamente** escrito sem syntax moderna (sem optional chaining, sem nullish coalescing, sem `Array#at`, sem regex com flag `v`). O motivo:

> O crash de Node version incompatível acontece **no load** — uma dependência usa regex com flag `v` (suportada desde Node 20), e o Node antigo (ex: v18) morre com `SyntaxError: Invalid regular expression flags` **antes de qualquer código do CLI ser executado**. Por isso o `check-node-version.ts` precisa ser carregável e executável em versões antigas de Node.

A função `isUnsupportedNodeCrash()` é intencionalmente estreita: só匹配 `SyntaxError` + mensagem `invalid regular expression flags` + major < 20. Outros SyntaxErrors (ex: JSON.parse malformado) não devem ser capturados.

### 1.2 `flush()` e `handle()`

- `flush()` — finaliza flush de qualquer buffer do oclif (ex: output pendente) antes de o processo sair.
- `handle(error)` — formata e imprime o erro (com `ux.error()`) e chama `process.exit` com o exit code apropriado.

---

## 2. O framework oclif como espinha dorsal

O Heroku CLI não é uma aplicação Node comum — é uma **extensão do framework `@oclif/core` v4.8.4**. Isso define praticamente tudo: como comandos são descobertos, como hooks são executados, como plugins são carregados, e como a CLI é distribuída e atualizada.

### 2.1 Descoberta de comandos

```
package.json: oclif.commands = "./dist/commands"
```

- O oclif percorre a árvore `dist/commands/` (gerada por `tsc` de `src/commands/`)
- Cada diretório = **topic** (`apps`, `config`, `pipelines`, ...) — 40 diretórios de comando (37 topics declarados em `package.json`)
- Cada arquivo `.ts` = **comando** (`create.ts` → `heroku apps:create`)
- `oclif.manifest.json` é gerado em build (`npm run manifest`) — contém metadados de todos os comandos (nome, flags, args, descrição) e é usado para:
  - Autocomplete (bash/zsh/fish)
  - `heroku commands` (listar todos)
  - Busca (`@oclif/plugin-search`)
  - `heroku which` (show path of binary)

### 2.2 Plugins embutidos

```json
"oclif": {
  "plugins": [
    "@oclif/plugin-commands",
    "@oclif/plugin-help",
    "@oclif/plugin-not-found",
    "@oclif/plugin-plugins",
    "@oclif/plugin-search",
    "@oclif/plugin-update",
    "@oclif/plugin-version",
    "@oclif/plugin-warn-if-update-available",
    "@oclif/plugin-which"
  ]
}
```

O CLI não usa plugins `@heroku-cli/plugin-*` — todos os comandos são **internos**. Os aliases de plugins externos (`heroku-repo`, `heroku-sudo`, etc.) permitem que o usuário instale plugins adicionais que são descobertos via `npm`.

### 2.3 Aliases (depreciação de plugins)

```json
"aliases": {
  "heroku-cli-api": "api",
  "heroku-cli-buildpacks": "buildpack-registry",
  "heroku-repo": "@heroku-cli/plugin-heroku-repo",
  "heroku-sudo": "@heroku/sudo",
  "heroku-pg-extras": "@heroku-cli/heroku-pg-extras",
  // null = plugin descontinuado
  "@heroku-cli/config-edit": null,
  "heroku-cli-autocomplete": null
}
```

Isso é uma decisão de arquitetura importante: o CLI **deprecia e consolida** plugins em topics nativos. Ex.: `heroku-cli-api` → `api` (topic interno), `heroku-cli-buildpacks` → `buildpack-registry`.

### 2.4 Ciclo de vida de hooks (ordem exata)

```
init → prerun → [command run] → postrun → finally
                                    (finally executa sempre, mesmo em erro)
```

| Hook | Arquivos | Comportamento |
|---|---|---|
| `init` (4) | `version`, `terms-of-service`, `setup-otel-telemetry`, `configure-git-credential-manager` | Validar Node version, aceitar TOS, setup telemetria, configurar git credential helper |
| `prerun` (1) | `collect-and-send-herokulytics` | Coletar argv + command id e enviar ao Herokulytics |
| `postrun` (1) | `send-otel-telemetry` | Spawn do worker de telemetria (ver docs 06 §5) |
| `finally` (1) | `send-otel-and-sentry-errors` | Enviar erros ao Sentry (com scrubbing) |
| `command_not_found` (1) | `setup-otel-telemetry` | Telemetria mesmo para comandos inexistentes |
| `preupdate` (1) | `check-npm-auth` | Verificar auth do npm antes de atualizar |
| `update` (5) | `brew`, `completions`, `tidy`, `recache`, `show-version-info` | Atualizar brew, completions, limpar cache, mostrar versão |
| `recache` (1) | `recache` | Recarregar manifest do oclif |

**Detalhe importante:** os hooks referenciam `./dist/hooks/...` — ou seja, eles rodam do código **compilado**, não do TypeScript fonte. Isso significa que o build é obrigatório para qualquer execução.

---

## 3. Modelo de segurança

### 3.1 Armazenamento de credenciais

O CLI usa `@heroku/credential-manager-core` que seleciona o backend de acordo com o SO:

| SO | Backend |
|---|---|
| macOS | Keychain |
| Windows | Credential Manager (Windows) |
| Linux | File-based (`~/.config/heroku/`) |
| CI | `netrc` (via `credential-manager-core`) |

### 3.2 Git credential helper

```bash
git config --global credential.https://git.heroku.com.helper '!heroku git:credentials'
```

- O `!` prefixa o command com `!`, o que faz o git tratar a saída do comando como credential
- `heroku git:credentials` executa a CLI com `--no-remote` e devolve:
  ```
  protocol=https
  host=git.heroku.com
  username=heroku
  password=<token>
  ```
- O token vem do credential store do SO (Keychain, etc.)
- `git eraseCredentials()` executa `git credential reject` para limpar o cache local

### 3.3 Headers da Platform API

| Header | Valor | Uso |
|---|---|---|
| `V3_HEADER` | `application/vnd.heroku+json; version=3` | Endpoints padrão |
| `SDK_HEADER` | `application/vnd.heroku+json; version=3.sdk` | Endpoints de SDK |
| `FILTERS_HEADER` | `application/vnd.heroku+json; version=3.filters` | Filtros de apps |
| `PIPELINES_HEADER` | `application/vnd.heroku+json; version=3.pipelines` | Pipelines |
| `CI_HEADER` | `application/vnd.heroku+json; version=3.ci` | CI / Test Runs |

A autenticação via header `Authorization: Bearer <token>` é feita pelo `APIClient` de `@heroku-cli/command`.

### 3.4 Scrubbing de telemetria

Antes de qualquer dado sair do processo:

1. **`@heroku/js-blanket`** — aplica padrões de regex para credenciais:
   - Tokens de API
   - Headers `Authorization`
   - URLs com `password=...`
   - Query strings com `secret`, `token`, `key`
   - JWTs
2. **`redactHomeDir()`** — substitui o diretório home por `~` (evita vazamento de username em stack traces)
3. **`scrubErrorText()`** — limita a 64 KB, com margem de 16 KB (não corta credenciais no meio)
4. **`scrubStack()`** — o message do error é substituído pela forma scrubbed; o stack é scrubbed separadamente

**Princípio:** o usuário nunca sabe que dados estão sendo enviados. O scrubbing é defensivo — se um padrão não for capturado, o dado ainda pode vazar.

---

## 4. Telemetria: arquitetura em detalhe

A telemetria é o componente mais delicado do CLI: ela precisa ser **invisível** ao usuário — não bloquear, não quebrar, não vazar credenciais.

### 4.1 Os 3 pontos de coleta

```
┌─────────────────────────────────────────────────────────────┐
│ bin/run.js (entrypoint)                                     │
│  • setupTelemetryHandlers()                                  │
│    ├── beforeExit → fallback para --version/--help           │
│    └── SIGINT/SIGTERM → graceful shutdown + spawn worker     │
├─────────────────────────────────────────────────────────────┤
│ hooks/init/setup-otel-telemetry.ts                          │
│  • globalThis.cliTelemetry = telemetryManager.setupTelemetry()│
│    (cria o objeto Telemetry com command id, os, version,     │
│     isTTY, lifecycleHookCompletion)                          │
├─────────────────────────────────────────────────────────────┤
│ hooks/postrun/send-otel-telemetry.ts                        │
│  • spawnTelemetryWorker(globalThis.cliTelemetry)            │
│  • globalThis.telemetrySent = true (previne duplo envio)     │
├─────────────────────────────────────────────────────────────┤
│ hooks/finally/send-otel-and-sentry-errors.ts                 │
│  • Se options.error → spawnTelemetryWorker(options.error)    │
└─────────────────────────────────────────────────────────────┘
```

### 4.2 O worker process

`spawnTelemetryWorker()` em `worker-launcher.ts`:

```typescript
const child = spawn(process.execPath, [workerPath], {
  detached: true,
  stdio: ['pipe', 'ignore', process.env.DEBUG ? 'inherit' : 'ignore'],
  windowsHide: true,
})
child.stdin.write(serialized)
child.stdin.end()
child.unref()
```

- **`detached: true` + `unref()`** — o worker é completamente independente; o parent sai imediatamente
- **`stdio: ['pipe', 'ignore', ...]`** — stdin pipe para o envelope; stderr só se `DEBUG` estiver ativo (para não manter o parent vivo)
- **`windowsHide: true`** — evita abrir janela de console no Windows
- **Envelope** (WorkerEnvelope):
  ```json
  {
    "cliVersion": "11.15.0",
    "payload": { /* SerializedWorkerData */ }
  }
  ```
  O `cliVersion` está no envelope porque **estado de módulo não atravessa processos** — o worker precisa re-hidratar a versão antes de inicializar os clientes.

### 4.3 Decisão de destino

O `telemetryManager.sendTelemetry()` decide:

| Dado | Honeycomb (OTLP) | Sentry |
|---|---|---|
| Comando normal | ✅ | ❌ |
| Erro **esperado** (`isExpectedError`) | ✅ | ❌ |
| Erro **inesperado** | ✅ | ✅ |

Erros esperados (4xx da API, comando não encontrado, Ctrl+C, Node version incompatível, etc.) vão apenas ao Honeycomb para analytics. Erros inesperados vão também ao Sentry para error tracking.

### 4.4 Shutdown gracioso (`process-shutdown.ts`)

O CLI tem um **coordenador de shutdown** sofisticado:

```
participantes registram callbacks
        │
        ▼
coordinator (SIGHUP/SIGINT/SIGTERM)
        │
        ▼
requestShutdown(signal)
  ├── cleanParticipants(signal) → executa todos os callbacks em batch
  ├── removeCoordinatorListeners()
  ├── Replays sinais "sem owner" via queueMicrotask + process.kill(process.pid, signal)
  └── resolve/reject a barrier promise
```

**Por que tão complexo?** Porque o CLI precisa garantir que:
1. Todos os participantes (telemetria, etc.) terminem antes do processo sair
2. Sinais que **não** têm outro handler continuem com o comportamento padrão (ex: Ctrl+C mata o processo)
3. Sinais que **tem** handler do coordenador são consumidos pelo coordenador

O `handleSignal` em `worker-client.ts` faz:
```typescript
await awaitProcessShutdown(signal)  // espera os participantes terminarem
spawnTelemetryWorker(error)          // envia telemetria do sinal
setImmediate(() => process.exit(1))  // preserva o exit status do sinal
```

### 4.5 Clientes de telemetria

- **`BackboardOtelClient`** — OTLP HTTP → Honeycomb. Usa `@opentelemetry/*`
- **`SentryClient`** — `@sentry/node` v10.27.
- Ambos são **lazy-loaded** (`await import(...)`) para não carregar bibliotecas pesadas durante a inicialização do CLI.

### 4.6 Telemetria no modo MCP

Quando `HEROKU_MCP_MODE === 'true'`, a versão reportada é `vX.Y.Z (MCP vA.B.C)` — isso permite distinguir em analytics se o comando foi executado por um LLM via MCP ou por um humano.

---

## 5. Distribuição e atualização

### 5.1 Formatos de distribuição

| Formato | Comando | Detalhes |
|---|---|---|
| npm | `npm install -g heroku` | Padrão; binário `./bin/run.js` |
| deb | `sudo apt install heroku` | `oclif.package.deb` |
| tarball | `heroku-cli.tar.gz` | `oclif.package.tarball` |
| Windows | `.exe` (NSIS) | `installMode: "node"` — instala Node se não houver |
| macOS | `.pkg` | Developer ID `com.heroku.cli` |
| Brew | `brew install heroku` | Formula em `oclif.update.brew` |

### 5.2 Self-update

```json
"update": {
  "node": {"version": "22.24.0"},
  "s3": {
    "bucket": "heroku-cli-assets",
    "host": "https://cli-assets.heroku.com",
    "xz": true
  }
}
```

- O `@oclif/plugin-update` baixa o tarball do S3
- O tarball é compresso com `xz` (menor tamanho, decompressão no cliente)
- O Node version `22.24.0` é o mínimo para a versão atual
- O `preupdate` hook (`check-npm-auth`) verifica se o usuário tem auth no npm antes de atualizar

### 5.3 Por que xz?

`xz` tem taxa de compressão muito superior a `gzip`, mas decompressão é mais lenta. Para um tarball de ~50-100 MB:
- Compressão: o usuário baixa menos (~30-40% menos que gzip)
- Decompressão: o usuário espera alguns segundos a mais

A Heroku optou por priorizar o tamanho de download.

---

## 6. Interação com a plataforma Heroku

### 6.1 Modelo de recursos da API

A Platform API é REST com recursos principais:

| Recurso | Endpoints principais | CLI commands |
|---|---|---|
| **App** | `/apps`, `/apps/{name}` | `apps:create`, `apps:destroy`, `apps:info` |
| **Config Var** | `/apps/{name}/config-vars` | `config:set`, `config:get`, `config:unset` |
| **Buildpack** | `/buildpacks`, `/apps/{name}/buildpacks` | `buildpacks:list`, `buildpacks:add` |
| **Dyna** | `/apps/{name}/dynos` | `ps:list`, `ps:scale`, `ps:kill`, `ps:attach` |
| **Release** | `/apps/{name}/releases` | `releases:list`, `releases:go-back` |
| **Pipeline** | `/pipelines`, `/pipelines/{id}` | `pipelines:create`, `pipelines:destroy` |
| **Add-on** | `/addons`, `/apps/{name}/addons` | `addons:list`, `addons:add`, `addons:configure` |
| **Domain** | `/apps/{name}/domains` | `domains:add`, `domains:list` |
| **Drain** | `/apps/{name}/drains` | `drains:add`, `drains:list` |
| **Team** | `/teams` | `teams:list`, `teams:add` |
| **Space** | `/spaces` | `spaces:create`, `spaces:list` |
| **Test Run** | `/test-runs`, `/pipelines/{id}/test-runs` | `ci:test`, `ci:run` |
| **Feature** | `/apps/{name}/features` | `features:list`, `features:add` |

### 6.2 Build process (fluxo de deploy)

```
git push heroku main
  │
  ├── git.heroku.com recebe o push
  ├── Heroku Git → Platform API: POST /apps/{name}/builds
  ├── Buildpack é escolhido (automático ou --buildpack)
  │   ├── Cloud-native (CNB) — buildpacks modernos (OCI)
  │   └── Classic — buildpacks legados
  │
  ├── Build é executado em um worker de build
  │   ├── Clone do código
  │   ├── Execução do buildpack (compile, install, etc.)
  │   └── Geração do build artifact
  │
  ├── Release é criado: POST /apps/{name}/releases
  │   ├── Stack (node, java, python, etc.)
  │   ├── Build ID
  │   └── Config vars
  │
  └── Dynos são redeployados
      ├── Scale: GET /apps/{name}/formation
      └── Deploy: POST /apps/{name}/dynos (ou replace)
```

### 6.3 Pipelines

Um pipeline no Heroku é um fluxo de CI/CD:

```
Source (GitHub) → [build] → [deploy: staging] → [deploy: production]
```

- `pipelines:create` cria o pipeline com `generation: "cedar"` (geração atual)
- Cada "stage" do pipeline é um app Heroku
- `pipelines:couple` vincula um app ao pipeline
- `ci:test` executa um test run no pipeline
- O test run usa WebSocket (`wss://particleboard.heroku.com/socket`) para streamar status

### 6.4 Spaces

Spaces é o recurso de multi-app no Heroku:

- `spaces:create` — cria um espaço
- `apps:create --space my-space` — cria um app dentro de um espaço
- `spaces:info` — mostra informações do espaço
- `apps:create --internal-routing --space my-space` — internal web apps (só em Private Spaces)

---

## 7. Local run: como funciona

```
src/commands/local/run.ts
  │
  ├── 1. Lê o Procfile (load-foreman-procfile.ts)
  │     └── Formato: "web: node app.js", "worker: node worker.js"
  │
  ├── 2. Valida .env (env-file-validator.ts)
  │
  ├── 3. Fork do Foreman (fork-foreman.ts)
  │     └── Node Foreman v3.0.1 vendorizado em src/lib/local/foreman/
  │
  └── 4. Executa processos
        └── run-foreman.cjs — runner foreman
```

**Por que vendorizar o Foreman?**
- Evita dependência externa que pode mudar de versão
- Permite patches específicos
- Mantém o build autocontido

---

## 8. Decisões de arquitetura notáveis

### 8.1 Telemetria em worker separado

**Por quê?**
- Telemetria é I/O de rede — nunca deve bloquear o usuário
- Se falhar, deve ser silencioso
- O usuário nunca deve esperar por telemetria

**Como funciona?**
- `spawn(node, dist/lib/analytics-telemetry/telemetry-worker.js, {detached: true})`
- `unref()` — o parent sai imediatamente mesmo com o worker ativo
- JSON envelope via stdin (evita serialização complexa)
- Timeout de 10s no worker

### 8.2 `lazyModuleLoader`

```typescript
import {lazyModuleLoader} from '../../lib/lazy-module-loader.js'
```

- Importa módulos apenas quando são necessários
- Ex.: `apps:create` importa o buildpack logic apenas quando o flag `--buildpack` é passado
- Reduz o tempo de startup do CLI

### 8.3 `baseFlagsWithoutPrompt`

```typescript
static baseFlags = Command.baseFlagsWithoutPrompt()
```

- O oclif padrão adiciona flags de prompt (`--app` com prompt se não for fornecido)
- `baseFlagsWithoutPrompt` desativa isso
- Muitos comandos usam isso porque preferem erro explícito a prompt interativo

### 8.4 `HEROKU_MCP_MODE`

Quando o MCP server executa o CLI:

- O REPL opera em modo não-interativo
- Resultados são escritos entre marcadores específicos
- O MCP server lê esses marcadores e devolve ao cliente LLM
- Isso permite que LLMs (ChatGPT, Claude, etc.) usem o Heroku CLI via MCP

### 8.5 Node version gating

```json
"engines": {"node": ">= 20"}
```

- O `init/version.ts` hook valida a versão
- Se for incompatível, o CLI imprime uma mensagem acionável e sai com exit code não-zero
- O self-update também referencia a versão `22.24.0` como mínimo
- O `check-node-version.ts` no entrypoint captura crashes de load em Node antigo e converte em erro amigável

---

## 9. Resumo dos padrões de projeto

| Área | Padrão |
|---|---|
| Comandos | Oclif `Command` com `baseFlagsWithoutPrompt()` |
| API | `this.heroku.get/post/put/patch` (APIClient) |
| Erros | `this.error()` / `ux.error()` — nunca `throw` raw |
| Cores | `color.*` de `@heroku-cli/util` |
| Telemetria | Worker separado, scrubbing, silencioso |
| Git | Credential helper + `httpGitUrl` |
| Local | Foreman vendorizado |
| Testes | Stubs de HTTP + wrappers in-memory |
| Distribuição | Oclif packages (deb, tarball, windows, brew) |
| Update | S3 + xz + Node version gating |
