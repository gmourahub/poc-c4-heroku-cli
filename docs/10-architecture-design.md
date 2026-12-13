# 10 — Arquitetura & Design (Engenharia Interessante)

Este doc cobre três áreas em que o Heroku CLI demonstra decisões de engenharia notáveis: a **arquitetura de comandos/plugins**, o **sistema de shutdown/sinais**, e o **config system**. Todas as afirmações foram verificadas contra o código real do repositório [`heroku/cli`](https://github.com/heroku/cli) **v11.15.0**.

O ponto de partida mais importante: **o Heroku CLI não é um CLI "puro"** — ele é uma *oclif CLI* que estende o framework `@oclif/core` e o pacote `@heroku-cli/command`. Gran parte da arquitetura "real" (base de Command, helper de API, config) vive em pacotes externos; o repositório local concentra os **360 comandos**, os **hooks de lifecycle** e o **glue** específico de Heroku.

---

## 1. Arquitetura de comandos e plugins

### 1.1 O skeleton

Toda a entrada do CLI é uma linha:

```ts
// src/index.ts
export {run} from '@oclif/core'
```

Isso significa que o Heroku CLI delega todo o bootstrapping (parsing do CLI, descoberta de comandos, plugins, hooks) ao `run` do `@oclif/core`. O repositório local **não** implementa o runner — ele fornece comandos, plugins e hooks que o oclif consome. O `package.json` carrega toda a configuração via a chave `oclif`:

- `"commands": "./dist/commands"` — onde o oclif descobre os comandos.
- `"plugins": [...]` — 9 plugins built-in.
- `"topics": {...}` — 37 topics declarados.
- `"hooks": {...}` — hooks de lifecycle.
- `"bin": "./bin/run.js"` + `"oclif.bin": "heroku"`.
- `"scope": "heroku-cli"` — usado por env vars scoped e por prefixos.
- `"update"` — Node `22.24.0`, S3 bucket `heroku-cli-assets` (self-update via xz).

### 1.2 Descubrimiento de comandos

O oclif usa uma **convenção por pasta**: cada arquivo `.ts` sob `src/commands/` (compilado para `dist/commands/`) vira **um comando**. O ID do comando é derivado do caminho relativo, trocando `/` por `:`.

Verificação real:

- `src/commands/apps/index.ts` → `apps`
- `src/commands/config/set.ts` → `config:set`
- `src/commands/data/pg/create.ts` → `data:pg:create`

Contagem exata (recursiva, excluindo `__tests__`/`__mocks__`):

- **360 arquivos de comando**.
- **40 diretórios de tópico** (subgroups hierárquicos, ex.: `data/pg/`, `data/pg/credentials/`).

Exemplo do tree mais profundo (`data/`):

```
data/pg/create.ts                     → data:pg:create
data/pg/attachments/create.ts         → data:pg:attachments:create
data/pg/credentials/rotate.ts         → data:pg:credentials:rotate
data/maintenances/window/index.ts     → data:maintenances:window
data/pg/logical-replication/publications/create.ts → data:pg:logical-replication:publications:create
```

### 1.3 A classe base `Command`

Todo comando local **estende** `Command` importado de `@heroku-cli/command` (externo, `^13.2.2`), que por sua vez estende o `Command` do `@oclif/core`. O padrão de um comando (ex.: `src/commands/apps/index.ts`):

```ts
export default class AppsIndex extends Command {
  static description = 'list your apps'
  static examples = [ color.command('heroku apps') ]
  static flags = {
    all:  flags.boolean({char: 'A', description: 'include apps in all teams'}),
    json: flags.boolean({char: 'j', description: 'output in json format'}),
    team: flags.team(),
  }
  static hiddenAliases = ['list', 'apps:list']   // aliases ocultos
  static topic = 'apps'                            // mapeia para um tópico

  async run() {
    const _ = await lazyModuleLoader.loadLodash()
    const {flags} = await this.parse(AppsIndex)    // parse de args/flags
    // ...
    const appsResponse = await this.heroku.get<Heroku.App>(path)  // API
    // ...
  }
}
```

Os componentes-chave:

| Componente | Onde vem | Função |
|---|---|---|
| `static description/flags/args/examples/topic/hiddenAliases/hidden` | Classe estática | Metadata declarativa do comando (usado pelo `--help`, autocomplete, discovery). |
| `this.parse(Command)` | `@oclif/core` | Parseia args + flags conforme a definição estática. |
| `this.heroku` | `@heroku-cli/command` | Helper de API/auth/app: `this.heroku.get/post`, `this.heroku.app`, `this.heroku.auth`. |
| `this.config` | `@oclif/core` | Config do oclif: `plugins`, `dataDir`, `cacheDir`, `configDir`, `version`, `scopedEnvVar`. |
| `async run()` | Método | Corpo do comando. |

**`this.heroku.get<Heroku.App>(path)`** é o ponto de entry para toda a comunicação com a API. O generics (`<Heroku.App>`) vem de `@heroku-cli/schema` — tipos TypeScript da API Heroku (tipagem de respostas). Ou seja, o CLI tem **tipagem estática sobre a API**.

> Nota: `@heroku-cli/command` e `@oclif/core` **não estão instalados** (`node_modules` não existe no clone), então a descrição da classe base se baseia nos imports e nos padrões de uso visíveis no código local + nas versões declaradas em `package.json`.

### 1.4 Plugins

O sistema de plugins tem dois níveis:

**1. Plugins built-in** — 9 plugins `@oclif/*` declarados em `oclif.plugins`:

```
@oclif/plugin-commands, @oclif/plugin-help, @oclif/plugin-not-found,
@oclif/plugin-plugins, @oclif/plugin-search, @oclif/plugin-update,
@oclif/plugin-version, @oclif/plugin-warn-if-update-available,
@oclif/plugin-which
```

Cada um adiciona comandos, hooks ou comportamento (ex.: `plugin-help` gera `--help`, `plugin-update` gera `heroku update`, `plugin-plugins` gera `heroku plugins`).

**2. Plugins de usuário** — pacotes npm instalados em `<dataDir>/plugins`. O oclif os descobre (via `@oclif/plugin-plugins`) e cada plugin contribui seus próprios comandos. Evidência no código:

- `src/hooks/update/tidy.ts:28` — limpa `path.join(this.config.dataDir, 'plugins')`.
- `src/commands/autocomplete/create.ts:54-78` — itera `this.config.plugins` e, para cada plugin, os `p.commands` (usando `Command.Loadable` para carregar lazily).
- `src/commands/autocomplete/doctor.ts:94-113` — lista todos os comandos de todos os plugins para o autocomplete.

O padrão de descoberta (de `autocomplete/create.ts`):

```ts
const {plugins} = this.config
const pluginList = Array.isArray(plugins) ? plugins : [...plugins.values()]
for (const p of pluginList) {
  for (const c of p.commands) {
    if (c.hidden) continue
    // usa c.id, genCmdPublicFlags(c), p.name, p.version
  }
}
```

`this.config.plugins` pode ser `Array` ou `Map` (o oclif core normaliza). Cada plugin tem `.commands` (lista de `Command.Loadable`), `.name` e `.version`.

**Aliases de plugins** — `oclif.aliases` (24 entradas) mapeia nomes antigos/alternativos para novos, mantendo compatibilidade:

```
"heroku-cli-deploy": "java",
"heroku-pg-extras": "@heroku-cli/heroku-pg-extras",
"heroku-repo": "@heroku-cli/plugin-heroku-repo",
"heroku-sudo": "@heroku/sudo",
```

Isso significa que um plugin renomeado continua funcionando pelo nome antigo.

**Lazy command loading** — o oclif expõe os comandos como `Command.Loadable`. Os comandos **não** são todos carregados no startup; são carregados sob demanda. Isso é crucial para um CLI com 360 comandos: o startup só carrega o comando que foi invocado.

### 1.5 Topics

O `oclif.topics` declara 37 topics com descrições usadas no `--help` (ex.: `"config": {"description": "environment variables of apps"}`, `"pg": {"description": "manage postgresql databases"}`). Alguns topics são `hidden: true` (ex.: `2fa`, `dyno`, `stack`, `which`).

Importantly: **40 diretórios de comando, mas apenas 37 topics declarados**. Os 11 diretórios que não aparecem no `oclif.topics` (`data`, `mcp`, `notifications`, `releases`, `usage`, `spaces`, `telemetry`, `webhooks`, `accounts`, `autocomplete`, `version`) têm seu tópico **inferido** pelo oclif a partir da estrutura de diretórios, ou são tratados como comandos "soltos". Ou seja, o mapeamento tópico é parcialmente explícito (config) e parcialmente implícito (estrutura de pastas).

### 1.6 Hooks de lifecycle

O oclif executa hooks em pontos específicos do ciclo de vida do comando. O Heroku CLI registra 8 tipos de hook (via `oclif.hooks`):

| Hook | Quando | Comandos locais (`src/hooks/...`) |
|---|---|---|
| `init` | Início do CLI (uma vez) | `version`, `terms-of-service`, `setup-otel-telemetry`, `configure-git-credential-manager` |
| `prerun` | Antes de cada comando | `collect-and-send-herokulytics` (telemetria) |
| `postrun` | Depois de cada comando | `send-otel-telemetry` |
| `finally` | Fim sempre (inclusive erro) | `send-otel-and-sentry-errors` |
| `update` | Durante `heroku update` | `brew`, `completions`, `tidy`, `recache`, `show-version-info` |
| `preupdate` | Antes de update | `check-npm-auth` (verifica plugins privados) |
| `recache` | Recache de completions | `recache` |
| `command_not_found` | Comando inexistente | `setup-otel-telemetry` |

O `tidy` hook (update) é um bom exemplo de manutenção: remove diretórios vazios em `dataDir/tmp`, remove `configDir` se for diferente de `dataDir` (migração), e limpa plugins não usados (`cleanupPlugins` em `tidy.ts:27-41`).

### 1.7 Lazy module loading (design notável)

O `src/lib/lazy-module-loader.ts` implementa um **singleton de lazy loading** para dependências pesadas. O problema: importar `lodash`, `inquirer`, `chrono`, `marked` e `yaml` no topo de cada comando **inflaria o startup** — todo comando carregaria esses módulos.

A solução:

```ts
class LazyModuleLoader {
  private lodashModule?: typeof lodashType
  async loadLodash(): Promise<typeof lodashType> {
    if (!this.lodashModule) {
      this.lodashModule = await import('lodash')   // dynamic import
      this.lodashModule = lodash.default
    }
    return this.lodashModule
  }
}
```

- Cada loader faz `import()` (dynamic) **sob demanda**, em vez de `import` estático no topo.
- O resultado é **cacheado** (singleton) — só importa uma vez por processo.
- `loadMarked()` carrega `marked` + `marked-terminal` **em paralelo** (`Promise.all`) e configura o renderer **uma única vez** (`markedConfigured` flag).

**Impacto:** o startup do CLI fica rápido porque os módulos pesados só são carregados quando o comando específico precisa deles. Um comando simples como `heroku version` não carrega `lodash` nem `inquirer`. Isso é uma decisão de performance que tem impacto real em um CLI com 360 comandos.

---

## 2. Shutdown & sinais

O `src/lib/process-shutdown.ts` (126 linhas) é o componente de engenharia mais interessante do repositório. Ele resolve um problema difícil: **como fazer shutdown gracioso (executar limpeza de recursos) quando o processo recebe um sinal (Ctrl-C / SIGTERM), sem bloquear e sem deixar processos órfãos?**

### 2.1 Tipos e estado global

```ts
type ShutdownSignal = 'SIGHUP' | 'SIGINT' | 'SIGTERM'
type ShutdownParticipant = (signal: ShutdownSignal) => Promise<void> | void
type Registration = {callback: ShutdownParticipant}
type Observation = {hasExternalOwner: boolean; signal: ShutdownSignal}

const signals: ShutdownSignal[] = ['SIGHUP', 'SIGINT', 'SIGTERM']
const participants = new Set<Registration>()
const coordinators = new Map<ShutdownSignal, () => void>()
const observations: Observation[] = []
let shutdown: Promise<void> | undefined
```

- **`participants`**: callbacks que devem ser executados no shutdown (ex.: o `Editor` registra aqui para matar o processo filho e limpar o temp file).
- **`coordinators`**: um listener por sinal, registrado **como `prependListener`** (executa antes de qualquer listener externo). São **armados apenas quando há participants** (ver `syncCoordinatorListeners`).
- **`observations`**: registra cada sinal observado (com se havia um "dono externo").
- **`shutdown`**: a **barreira** — uma única promise que representa "o shutdown já aconteceu".

### 2.2 A barreira única (single shutdown)

```ts
function requestShutdown(signal, hasOwner = hasExternalOwner(signal)) {
  if (!shutdown && participants.size === 0) return Promise.resolve()
  observations.push({hasExternalOwner: hasOwner, signal})
  if (shutdown) return shutdown   // ← só um shutdown por processo
  shutdown = new Promise(...)     // a barreira
  const barrier = shutdown
  ...
}
```

Se múltiplos sinais chegam (ex.: o usuário aperta Ctrl-C duas vezes), todos são **coalescidos** na mesma barreira — o segundo sinal retorna a mesma promise em vez de disparar um segundo shutdown. A barreira é devolvida e o seu `.catch(() => {})` é anexado para evitar rejeição não tratada.

### 2.3 Draining os participants (com reinserção)

```ts
async function cleanParticipants(signal) {
  const processed = new Set<Registration>()
  const failures: unknown[] = []
  while (true) {
    const batch = [...participants].filter(p => !processed.has(p))
    if (batch.length === 0) return failures
    // eslint-disable-next-line no-await-in-loop -- drain participants registered during cleanup
    const results = await Promise.allSettled(batch.map(async p => {
      processed.add(p)
      try { await p.callback(signal) }
      finally { participants.delete(p) }
    }))
    for (const result of results) if (result.status === 'rejected') failures.push(result.reason)
  }
}
```

Ponto delicado: o `while (true)` **re-avalia o batch** a cada iteração. Por que? Porque **um participant pode registrar novos participants durante o cleanup** (ex.: o `Editor` ao matar o filho pode registrar mais limpeza). O conjunto `processed` garante que cada callback seja executado exatamente uma vez, mesmo que seja re-adicionado. O `eslint-disable` no código confirma que o loop é intencional.

Cada callback é invocado em paralelo (`Promise.allSettled`) e é removido do `participants` em `finally`. As falhas são coletadas e, no fim, a barreira é rejeitada com um **`AggregateError`** contendo todas as falhas:

```ts
new AggregateError(failures, `Shutdown participants failed for ${signal}`)
```

### 2.4 Replay de sinais (o truque mais inteligente)

```ts
const signalsToReplay = [...new Set(observations
  .filter(o => !o.hasExternalOwner)
  .map(o => o.signal))]

finish()   // remove coordinators, zera observations, resetea a barreira
if (failures.length > 0) reject(new AggregateError(failures, ...))
else resolve()

if (signalsToReplay.length > 0) {
  queueMicrotask(() => {
    for (const s of signalsToReplay) {
      try { process.kill(process.pid, s) } catch {}
    }
  })
}
```

A lógica: **após limpar os recursos e a barreira se resolver, reenvia o sinal original ao processo** via `queueMicrotask`, para que o **comportamento padrão do Node** (matar o processo) aconteça. Isso garante:

- Se você apertou Ctrl-C → o processo **realmente morre** depois do cleanup (não fica parado em um shell que só limpou).
- O replay é **deferred** (`queueMicrotask`) e **best-effort** (o `try/catch` ignora falhas de redelivery), para que waiters do shutdown (notadamente a telemetria) possam terminar o trabalho pós-cleanup antes do sinal aplicar a ação padrão.
- **`hasExternalOwner`** evita o replay se outro código já tem um listener para esse sinal — evita dupla ação.

Ou seja: **interceptar o sinal → cleanup gracioso → reenviar o sinal para sair**. Um "graceful shutdown then exit" robusto.

### 2.5 `hasExternalOwner` — não pisar em listener alheio

```ts
function hasExternalOwner(signal: ShutdownSignal): boolean {
  const coordinator = coordinators.get(signal)
  return process.listeners(signal).some(listener => listener !== coordinator)
}
```

O código verifica se existe **outro** listener (além do nosso coordinator) para o sinal. Se sim, é um "dono externo" que já vai tratar — então **não** fazemos replay. Vale notar que `hasExternalOwner` é avaliado **no momento do sinal** (dentro do listener), não no momento do registro. Isso evita conflitos com outras bibliotecas que já tratam o sinal.

### 2.6 Como o `Editor` usa isso

No `config:edit`, o `Editor` registra:

```ts
registerShutdownParticipant(interrupt)   // retorna uma função de unregister
```

onde `interrupt` mata o processo filho do editor (SIGTERM → espera 1s → SIGKILL → espera 1s) e limpa o temp file. Assim, se o usuário aperta Ctrl-C durante a edição:

1. O coordinator (`prependListener`) intercepta o SIGINT.
2. O `interrupt` do Editor é chamado (mata o editor, remove o temp file).
3. O sinal é reenviado → o processo sai.

Sem esse sistema, um `config:edit` interrompido deixaria o editor rodando "solto" e o temp file (com os secrets) em disco.

### 2.7 API pública

- `registerShutdownParticipant(participant)` — registra o callback; **retorna uma função de unregister** (remove o participant e re-sincroniza os coordinators).
- `awaitProcessShutdown(signal)` — dispara/awaita o shutdown para um sinal específico.
- `syncCoordinatorListeners()` — arma/remova os coordinator listeners conforme o tamanho do `participants`.

---

## 3. Config system

O config system tem duas camadas:

1. **O `Config` do oclif** (`this.config`) — externo, fornece `dataDir`, `configDir`, `cacheDir`, `plugins`, `version`, `scopedEnvVar`.
2. **Config local** — o `HerokulyticsConfig` (`src/lib/analytics-telemetry/herokulytics-config.ts`) é o exemplo local mais rico do padrão de gestão de `config.json`.

### 3.1 Os diretórios de config (oclif)

O oclif fornece três diretórios distintos, e o código local lida com a **migração entre eles**:

- **`configDir`** — localização **legada** (`~/.heroku`).
- **`dataDir`** — localização **nova** (XDG, `~/.config/heroku` + dados).
- **`cacheDir`** — cache (completions, autocomplete).

Evidência de migração (`tidy.ts:44` e `herokulytics-config.ts:94`):

```ts
// tidy.ts
if (this.config.configDir !== this.config.dataDir) {
  await removeEmptyDirs(this.config.configDir)   // limpa o dir legado
}
```

Ou seja, quando o usuário migrou de `~/.heroku` para `~/.config/heroku`, o dir antigo é limpo (se vazio). Há um **ciclo de migração** entre a localização legacy e a nova.

### 3.2 `scopedEnvVar` — override via env var

`this.config.scopedEnvVar(name)` é um método do oclif que lê uma **variável de ambiente com o prefixo do scope** do CLI. Usado para permitir override de config via ambiente.

Exemplo (`herokulytics-config.ts:41`):

```ts
get skipAnalytics() {
  if (this.config.scopedEnvVar('SKIP_ANALYTICS') === '1') return true
  // ...
  return this.body.skipAnalytics
}
```

Ou seja: `SKIP_ANALYTICS=1` (na forma env-var scoping) override o valor persistido em `config.json`. Este é um padrão comum: **env var > arquivo de config**.

> Nota: a implementação exata de `scopedEnvVar` (prefixo do scope) está no `@oclif/core`, que não está instalado no clone.

### 3.3 `HerokulyticsConfig` — o padrão de `config.json` (design notável)

O `HerokulyticsConfig` gerencia `config.json` em `dataDir`. É um exemplo exemplar de boas práticas de config:

**a) Schema versioning**

```ts
export interface ConfigJSON {
  install?: string;
  schema: 1;
  skipAnalytics?: boolean;
}
```

O `schema` field é **versionado**. No `init()`:

```ts
if (!this.body.schema) {
  this.body.schema = 1
  this.needsSave = true
} else if (this.body.schema !== 1) this.body = {schema: 1}
```

- Se não há `schema` (arquivo antigo) → seta para `1` e salva.
- Se `schema !== 1` (versão desconhecida) → **reseta** para `{schema: 1}`.

Isso é migração de schema: o CLI sabe como tratar arquivos de versões anteriores e desconhecidas.

**b) Lazy init (singleton com promise)**

```ts
private _init!: Promise<void>
async init() {
  await this.saving
  if (this._init) return this._init   // ← só inicializa uma vez
  this._init = (async () => {
    this.body = (await this.read()) || {schema: 1}
    // ... valida schema, install, skipAnalytics
    if (this.needsSave) await this.save()
  })()
  return this._init
}
```

- `init()` retorna a **mesma promise** em todas as chamadas (lazy + memoized).
- `await this.saving` garante que uma save em andamento é aguardada antes de reiniciar.

**c) Detecção de conflito por mtime**

```ts
private async canWrite() {
  if (!this.mtime) return true
  return (await this.getLastUpdated()) === this.mtime
}
```

Antes de salvar, compara o `mtime` do arquivo com o que viu ao ler. Se **mudou** (outro processo escreveu) → `throw new Error('file modified, cannot save')`. Isso evita **overwriting** mudanças concorrentes — o mesmo princípio do `verifyUnchanged` em `config:edit`, mas aplicado ao arquivo de config.

**d) Migração de localização**

```ts
private async migrate() {
  if (await fs.pathExists(this.file)) return   // já está no lugar novo
  const old = path.join(this.config.configDir, 'config.json')
  if (!await fs.pathExists(old)) return
  await fs.rename(old, this.file)   // move do dir legacy para o novo
}
```

Se `config.json` ainda está no `configDir` (legado) e não no `dataDir` (novo), é **renomeado** (movido) automaticamente. Essa migração acontece transparentemente na primeira leitura.

**e) `install` (ID de instalação) gerado**

```ts
get install() {
  return this.body.install || this.genInstall()
}
private genInstall() {
  this.install = randomUUID()
  return this.install
}
```

O `install` é um **UUID** gerado uma vez (identifica a instalação para telemetria). Se não existe, é gerado e persistido.

**f) Saving assíncrono com flag `needsSave`**

```ts
private async save() {
  if (!this.needsSave) return
  this.needsSave = false
  this.saving = (async () => {
    if (!await this.canWrite()) throw new Error('file modified, cannot save')
    await fs.outputJSON(this.file, this.body, {spaces: 2})
  })()
}
```

- `needsSave` evita save desnecessário.
- `saving` é uma promise — múltiplos saves são serializados.
- O write é `outputJSON` com 2 espaços (legível).

**Resumo do padrão `HerokulyticsConfig`:** schema versioning + lazy init + mtime-conflict detection + migration + auto-generated IDs + async save. É o "template" de como o CLI gere arquivos de config local.

---

## 4. Mapas e arquivos

```
src/index.ts                                        → export {run} from '@oclif/core'
src/commands/                                       → 360 comandos, 40 diretórios de tópico
src/commands/apps/index.ts                          → exemplo de comando (base class + this.heroku)
src/commands/autocomplete/create.ts                 → iteração de plugins (Command.Loadable)
src/commands/autocomplete/doctor.ts                 → diagnose de autocomplete/plugins
src/hooks/init/*.ts                                 → hooks de inicialização
src/hooks/prerun/*.ts, postrun/, finally/, update/  → hooks de lifecycle
src/lib/process-shutdown.ts                         → shutdown gracioso (participants + barrier + replay)
src/lib/lazy-module-loader.ts                       → lazy loading de deps pesadas (singleton)
src/lib/analytics-telemetry/herokulytics-config.ts  → padrão de config.json (schema + migration)
package.json (key oclif)                            → commands, plugins, topics, hooks, aliases
```

---

## 5. Resumo de decisões de engenharia

| Decisão | Por quê |
|---|---|
| Oclif como runner + comandos por convenção | 360 comandos sem boilerplate de discovery; `--help`/autocomplete gerados automaticamente. |
| `@heroku-cli/command` como base | Isola o helper de API/auth (`this.heroku`) e tipagem da API. O repositório local só tem comandos. |
| Lazy command loading (`Command.Loadable`) | Startup rápido: só o comando invocado é carregado. |
| Lazy module loading (`LazyModuleLoader`) | Deps pesadas (`lodash`, `inquirer`) só carregam quando usadas. |
| Shutdown gracioso com barrier + replay | Limpeza de recursos + saída com código padrão; evita processos órfãos e temp files vazando. |
| Config com schema versioning + migration + mtime | Tratamento robusto de versões antigas, migração de localização, e proteção contra overwriting. |
| Env var override (`scopedEnvVar`) | Permite override de config via ambiente (`SKIP_ANALYTICS=1`). |
| Plugin aliases | Compatibilidade com nomes de plugins renomeados. |
