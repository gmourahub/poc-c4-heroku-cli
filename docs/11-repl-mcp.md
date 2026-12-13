# 11 — REPL & Servidor MCP

Este doc cobre o **REPL** (`heroku repl`) e o **servidor MCP** (`heroku mcp:start`) do Heroku CLI. A insight central: **o REPL faz duplo dever** — é um shell interativo para rolar comandos do CLI e, ao mesmo tempo, o **motor de execução** que o servidor MCP usa para expor os 360 comandos do Heroku como ferramentas para LLMs. Um único `HerokuRepl`, dois "drivers": o terminal e o MCP server.

Todas as afirmações foram verificadas contra o código do repositório [`heroku/cli`](https://github.com/heroku/cli) **v11.15.0**. O servidor MCP em si (`@heroku/mcp-server`, `^1.2.9`) é um **pacote externo** — não está neste repositório —; o que o repo fornece é o REPL, o ponto de entrada `mcp:start` e a "moda MCP" do REPL.

---

## 1. O REPL

### 1.1 O loop central (`src/lib/repl.ts`, 310 linhas)

O REPL usa `node:readline/promises` — com um comentário explícito:

```ts
// do not use the older node:readline module
// else things will break
import * as readline from 'node:readline/promises'
```

O `HerokuRepl` é instanciado pelo comando `heroku repl` (`src/commands/repl.ts:14`): `new HerokuRepl(this.config)` + `repl.start()`.

O loop é `processLine(input)` (`repl.ts:33`):

1. Linha vazia → só reprompts (`repl.ts:34-37`).
2. `storage.appendHistory(input)` (`repl.ts:39`) — registra na history.
3. `parseLine(input)` para dividir em palavras (`repl.ts:43`) — joga se houver sintaxe de shell não-quotada.
4. `const [command = '', ...args] = words` (`repl.ts:49`).
5. Comandos internos: `exit`, `history`, `set`, `unset` (`repl.ts:51-70`).
6. Tudo o mais: `this.config.findCommand(command)` (`repl.ts:72`) → `run(argv, this.config)` (`repl.ts:106` via `runArgv`).

**O interface de readline é recriado após cada comando.** O `finally` de `processLine` (`repl.ts:114-127`) chama `this.createInterface()` + `this.start()` + `this.rl.write('', {ctrl: true, name: 'u'})` (para "forçar o readline a refrescar a linha atual"). A construção (`repl.ts:151`) confirma: "The readline interface is recreated after every command." Isso garante um estado limpo entre comandos (ex.: um comando que prompta não contamina o próximo).

### 1.2 Comandos internos

- **`exit`** (`repl.ts:51-57`): chama `saveSetValues()` + `storage.endHistory()` + `process.exit(0)`. O comentário explica o porquê do `process.exit`: "process.exit skips readline's close event, which saves the set values" — ou seja, ele fecha explicitamente para salvar.
- **`history`** (`repl.ts:59-62`): imprime a history ao contrário (`[...history].reverse()`), mais antigo primeiro, como um shell — porque o storage mantém o mais recente primeiro (como o readline).
- **`set`/`unset`** (`repl.ts:66-70` → `updateFlagsByName`, `repl.ts:273`): mantêm um `Map<string, string>` de flags persistentes para a sessão.

### 1.3 Rodando comandos do CLI (`repl.ts:72-127`)

```ts
const cmd = this.config.findCommand(command)
if (!cmd) { /* refuseLine */ }
try {
  const scanned = scanArgs(args, cmd.flags)
  const setArgs = [...this.setValues]
    .filter(([key]) => Object.hasOwn(cmd.flags, key) && !scanned.flags.includes(key))
    .flatMap(([key, value]) => [`--${key}`, value])
  const argv = [command, ...args.slice(0, scanned.end), ...setArgs, ...args.slice(scanned.end)]

  if (process.stdin.isTTY) process.stdin.setRawMode(false)
  this.rl.close()
  this.rl.off('line', this.processLine)
  if (this.mcpMode) process.stdout.write('<<<BEGIN RESULTS>>>\n')

  process.argv.length = 2
  process.argv.push(...argv)
  await this.runArgv(argv)
} catch (error) {
  // ...
} finally {
  if (process.stdin.isTTY) process.stdin.setRawMode(true)
  if (this.mcpMode) process.stdout.write('<<<END RESULTS>>>\n')
  this.createInterface(); this.start(); this.rl.write('', {ctrl: true, name: 'u'})
}
```

Três decisões notáveis aqui:

- **Mergulho de valores de `set`** (`repl.ts:84-88`): os valores de `set` são inseridos **após os flags do usuário e antes de qualquer `--`** (posicionais). E "A value is skipped when the user passed the flag, which oclif would reject as a duplicate" — ou seja, se o usuário já passou `--app x`, o valor de `set` não é injetado (evita duplicata).
- **`setRawMode(false)` antes / `true` depois** (`repl.ts:94-96`, `115-116`): quando o comando prompta o usuário (ex.: `config:edit`), o raw mode é desligado para o prompt funcionar, e reativado depois.
- **`process.argv` é reescrito** (`repl.ts:104-105`): o REPL manipula `process.argv` para passar o argv ao `run()`. O `process.argv.length = 2` limpa o argv atual antes de empurrar o novo.

### 1.4 A "moda MCP" (`repl.ts:26`)

```ts
private readonly mcpMode = process.env.HEROKU_MCP_MODE === 'true'
```

Em `mcpMode`:
- **Sem tab-completion** (`repl.ts:200`): `createInterface` só passa `completer` se `!mcpMode` — "The MCP server sends whole lines, so there is nothing to complete."
- **Sem persistência de `set`** (`repl.ts:155-157`, `260-264`): `loadState()` e `saveSetValues()` são pulados em MCP mode — "Values saved by `set` in an interactive session would otherwise be added to every MCP tool call that leaves the flag out, for example running it against an app the user set earlier." Ou seja, cada chamada de ferramenta MCP é **isolada** — não há vazamento de estado entre chamadas.
- **Markers de resultado** (ver seção 5.2).

### 1.5 `runArgv` (`repl.ts:179-181`)

```ts
protected async runArgv(argv: string[]): Promise<void> {
  await run(argv, this.config)
}
```

É um método protegido "so tests can see the argv it receives" — ou seja, é o ponto de injeção que os tests usam. O REPL roda **qualquer** comando do oclif via `run()`.

---

## 2. Parsing de linha (`src/lib/repl/argv.ts`, 171 linhas)

Este arquivo contém as duas funções mais delicadas do REPL.

### 2.1 `parseLine` (`argv.ts:17`)

Usa `shell-quote` para dividir a linha com regras de quoting de shell:

```ts
const tokens = shellQuote.parse(input, key => (key === '' ? undefined : {variable: key}))
```

O ponto crucial: **o REPL recusa sintaxe de shell não-quotada** (`argv.ts:37`):

```
The REPL does not run shell syntax: ${syntax}. Put the value in single quotes to pass it as typed.
```

Ele rejeita globs (`web.*`), operadores (`|`, `;`), comentários (`#`) e variáveis (`$X`). O comentário (`argv.ts:6-11`) explica o porquê — é uma **decisão de segurança**:

> `ps:restart web.*` would restart every dyno.

Como o REPL não roda um shell, se deixasse passar um glob, o usuário poderia acidentalmente (ou maliciosamente) afetar vários recursos. A alternativa é colocar o valor em single quotes para passá-lo literal.

### 2.2 `scanArgs` (`argv.ts:77`)

**Reimplementa o parser de argv do oclif.** Por quê? Porque o REPL precisa saber **quais flags foram passadas** (e quais ainda estão "pendentes" esperando valor) para:
1. Injetar valores de `set` sem duplicata.
2. Gerar tab completion.

O que ele resolve:
- **Aliases e chars** (`argv.ts:83-94`): `byName` / `byChar` mapeiam nomes e caracteres a flags (incluindo aliases, `charAliases`, e `--no-` para booleans com `allowNo`).
- **Flags encaixadas** (`argv.ts:146-161`): `-ta` → `-t` + `-a`, e `-avalue` / `-a=value` para flags que tomam valor.
- **`--`** (`argv.ts:131-136`): tudo depois é positional.
- **`=`** (`argv.ts:139-144`): `--flag=value`.
- **Greedy `multiple` flags** (`argv.ts:99-102`, `120-127`): "oclif gives every later non-flag word to a greedy `multiple` flag, until another option flag."
- **`pending`** (`argv.ts:167`): a flag que está "esperando seu valor" (a última, sem valor) — crucial para completion.

O retorno `ScannedArgs` (`argv.ts:53`): `args` (positionals), `end` (índice do `--`), `flags` (flags em ordem), `values` (último valor por flag), `pending` (flag esperando valor).

---

## 3. Tab Completion (`src/lib/repl/completions.ts`, 277 linhas)

O `ReplCompleter` completa: nomes de comando, nomes/valores de `set`, flags, valores de flag e args — a partir do manifest do oclif **e** da API Heroku.

### 3.1 `completionCommandByName` (`completions.ts:20-31`)

Mapeia nome de flag/arg → o comando que lista os valores:

```ts
['addon', ['addons', ['--json']]],
['app', ['apps', ['--all', '--json']]],
['domain', ['domains', ['--json'], domain => domain.hostname]],
['dyno', ['ps', ['--json']]],
['release', ['releases', ['--json'], release => `v${release.version}`]],
// ...
```

O terceiro elemento é um transformador (ex.: `release => v${release.version}`).

### 3.2 Captura de stdout via `AsyncLocalStorage` (`completions.ts:40-88`)

Para completar com valores reais (ex.: "quais dynos o app tem?"), o completer roda um comando (`apps --all --json`) e **captura o stdout sem imprimi-lo**. A técnica usa `AsyncLocalStorage`:

```ts
const captures = new AsyncLocalStorage<string[]>()
let capturing = 0
let originalWrite: typeof process.stdout.write | undefined

function captureWrite(...args) {
  const output = captures.getStore()
  if (!output) return originalWrite!.apply(process.stdout, args)
  const [chunk] = args
  output.push(typeof chunk === 'string' ? chunk : Buffer.from(chunk).toString())
  return true
}
```

`captureStdout(fn)` (`completions.ts:72`) troca `process.stdout.write` por `captureWrite` enquanto `fn` roda em seu próprio contexto assíncrono. **Chamadas podem sobrepor**: cada uma recebe só o próprio stdout, e o write original é restaurado quando a última termina (`capturing` counter + `finally`). Isso é elegante — permite rodar múltiplos comandos de completion em paralelo capturando saída independente.

### 3.3 Cache com Promise + timeout race (`completions.ts:243-276`)

```ts
let fetching = this.completionResultsByName.get(key)
if (!fetching) {
  fetching = captureStdout(() => this.config.runCommand(command, argv))
    .then(output => JSON.parse(stripVTControlCharacters(output) || '[]') as any[])
  this.completionResultsByName.set(key, fetching)
  fetching.catch(() => {
    if (this.completionResultsByName.get(key) === fetching) {
      this.completionResultsByName.delete(key)   // falha: descarta, próxima tentativa refaz
    }
  })
}
const timedOut = new Promise<undefined>(resolve => { timer = setTimeout(() => resolve(undefined), this.timeout) })
const results = await Promise.race([fetching, timedOut]).finally(() => clearTimeout(timer))
```

Três detalhes:
- **Cache por Promise**: "A fetch still running is shared, so the command runs once however many tabs wait for it" — um tab lento não dispara um segundo fetch; todos aguardam o mesmo promise.
- **Falha descartada**: "A fetch that fails is dropped, so the next tab tries again." Se o fetch falhar, ele é removido do cache.
- **Timeout race** (`FETCH_TIMEOUT_MS = 3000`, `completions.ts:37`): "The command keeps running after that, so a slow one still fills the cache for the next tab." Se o comando demorar mais de 3s, o tab desiste (mas o comando continua rodando em background e enche o cache para o próximo tab).
- **`stripVTControlCharacters`** (`completions.ts:3`): remove códigos ANSI de cor antes de `JSON.parse` (os comandos imprimem saída colorida).

### 3.4 Valores escopados por app (`completions.ts:91`)

`appScopedNames = new Set(['addon', 'domain', 'dyno', 'release'])` — esses valores dependem do app. O completer busca com `--app <app>` se o app é conhecido (do flag ou de `set`), senão o comando busca o app ele mesmo (`completions.ts:239-241`).

`createCommands` (`completions.ts:94`) — para comandos que **criam** (apps:create, spaces:create, etc.), não oferece nomes existentes (o usuário está criando algo novo).

### 3.5 `complete()` (`completions.ts:153`)

O retorno é `[matches, current]` — o readline usa o prefixo comum. O comentário (`completions.ts:145-148`) é um aviso importante:

> Readline takes the matches' common prefix and puts it in place of the returned text before the cursor. So that text is the word being typed, or '' after a space... Anything else changes the line: `--app <tab>` became `-myapp`, and `set <tab>` crashed the REPL.

Ou seja, o completer só retorna matches que `startsWith(current)` (`completions.ts:160`).

---

## 4. Storage (`src/lib/repl/storage.ts`, 162 linhas)

Gera dois arquivos em `config.dataDir`: `repl_history` (history) e `repl_state.json` (valores de `set`).

- **History** (`storage.ts:46-50`): `unshift` (mais recente primeiro), limitado a `maxHistory = 1000` (`storage.ts:6`), escrita via stream de append.
- **`endHistory()`** (`storage.ts:67-74`): flusha o stream ("so that none are lost when the process exits right after") — usado no `exit` para garantir que as últimas linhas são escritas.
- **Migração legacy** (`storage.ts:33-37`, `103-120`): os arquivos eram em `~/.heroku_repl_history` / `~/.heroku_repl_state` (home dir). Agora em `dataDir`. Se o novo não existe e o legado sim, o conteúdo é **copiado** para o novo uma vez (`loadHistory`, `storage.ts:109-110`). O `readSetValues` (`storage.ts:139-141`) lê do dataDir primeiro, fallback para legacy.
- **FS wrapper protegido** (`storage.ts:79-96`): métodos `fsCreateWriteStream`/`fsExistsSync`/`fsReadFileSync`/`fsWriteFileSync` protegidos "to enable testing" — injeção de dependência para os tests.

---

## 5. O Servidor MCP

### 5.1 `heroku mcp:start` (`src/commands/mcp/start.ts`, 45 linhas)

```ts
static description = 'starts the Heroku platform MCP server in stdio mode'
static spawn: typeof cpSpawn = cpSpawn

public async run() {
  const currentDir = dirname(fileURLToPath(import.meta.url))
  const serverPath = join(currentDir, '../../../node_modules/@heroku/mcp-server/bin/heroku-mcp-server.mjs')
  const server = MCPStart.spawn('node', [serverPath], { shell: true, stdio: ['pipe', 'pipe', 'pipe'] })

  process.stdin.pipe(server.stdin)
  server.stdout.pipe(process.stdout)
  server.stderr.pipe(process.stderr)

  const onSigint = () => server.kill('SIGINT')
  const onSigterm = () => server.kill('SIGTERM')
  process.on('SIGINT', onSigint)
  process.on('SIGTERM', onSigterm)

  server.once('exit', () => {
    process.stdin.unpipe(server.stdin)
    process.removeListener('SIGINT', onSigint)
    process.removeListener('SIGTERM', onSigterm)
  })
  return server
}
```

É um **proxy de stdio**: o comando spawn o servidor MCP externo (`@heroku/mcp-server`, `bin/heroku-mcp-server.mjs`) e encaminha stdin/stdout/stderr. Sinais (SIGINT/SIGTERM) são reenviados para o servidor filho. `static spawn` é um campo público (injeção para tests).

O servidor em si é **externo** — a lógica do protocolo MCP (definição de ferramentas, request/response, parsing dos markers) vive em `@heroku/mcp-server`, não neste repositório.

### 5.2 O REPL como motor do MCP (`repl.ts`)

O servidor MCP externo é projetado para rodar o `HerokuRepl` com `HEROKU_MCP_MODE=true` (o flag é lido em `repl.ts:26`). Como o pacote `@heroku/mcp-server` é externo e **não está neste repositório** (e `node_modules` não está instalado), o que se verifica diretamente no código é a "moda MCP" que o REPL expõe — não o driver em si. O protocolo de comunicação entre o servidor MCP e o REPL é baseado em **markers**:

- **Resultados**: stdout entre `<<<BEGIN RESULTS>>>` e `<<<END RESULTS>>>` (`repl.ts:101`, `120`).
- **Erros**: stderr entre `<<<ERROR>>>` e `<<<END ERROR>>>` (`repl.ts:110`, `246`).

Ou seja, o servidor MCP:
1. Leve o tool call do LLM → constrói uma linha de comando.
2. Escreve a linha no stdin do REPL.
3. Lê o stdout/stderr do REPL, extraindo o conteúdo entre os markers.
4. Retorna o resultado ao cliente LLM via protocolo MCP.

Como o REPL roda **qualquer** comando via `run()`, o servidor MCP expõe **os 360 comandos do Heroku** como ferramentas — sem código individual para cada um. O REPL é o "engine" genérico.

> **Limite do escopo**: a implementação do protocolo MCP em si (tool schemas, handshakes, etc.) está no pacote externo `@heroku/mcp-server`, que não está neste repositório. O que este repo fornece é o REPL (engine) + `mcp:start` (proxy) + a moda MCP do REPL.

### 5.3 Telemetria em MCP mode

`HEROKU_MCP_MODE` também afeta a telemetria. Em `telemetry-manager.ts:108-109`:

```ts
const mcpMode = process.env.HEROKU_MCP_MODE === 'true'
const mcpServerVersion = process.env.HEROKU_MCP_SERVER_VERSION || 'unknown'
```

Em `telemetry-manager.ts:111-131`, quando em MCP mode (sem `opts.Command`), o objeto de telemetria é "irregular": `command: 'unknown'`, `isVersionOrHelp: true`, `isTTY: process.stdin.isTTY`, etc. — ou seja, os comandos oriundos do MCP são tratados de forma diferente dos interativos. A `HEROKU_MCP_SERVER_VERSION` é uma variável de ambiente adicional que o servidor MCP define.

---

## 6. Mapas e arquivos

```
src/commands/repl.ts                          → heroku repl (17 linhas) — instancia HerokuRepl
src/commands/mcp/start.ts                     → heroku mcp:start (45 linhas) — proxy de stdio
src/lib/repl.ts                               → HerokuRepl (310 linhas) — o loop + moda MCP
src/lib/repl/argv.ts                          → parseLine + scanArgs (171 linhas) — parsing de linha
src/lib/repl/completions.ts                   → ReplCompleter (277 linhas) — tab completion
src/lib/repl/storage.ts                       → ReplStorage (162 linhas) — history + state
src/lib/analytics-telemetry/telemetry-manager.ts:108 → mcpMode em telemetria
src/lib/analytics-telemetry/backboard-herokulytics-client.ts:78 → mcpMode em telemetria
```

---

## 7. Resumo de decisões de engenharia

| Decisão | Por quê |
|---|---|
| `node:readline/promises` (não o antigo) | O comentário diz "else things will break" — o módulo novo tem a API assíncrona adequada. |
| Recriar o readline após cada comando | Estado limpo entre comandos; evita que um comando que prompta contamine o próximo. |
| `parseLine` recusa shell syntax não-quotada | Segurança: `ps:restart web.*` não pode afetar todos os dynos. O REPL não é um shell. |
| `scanArgs` reimplementa o parser do oclif | Para injetar valores de `set` sem duplicata e para completion. |
| Tab completion com `AsyncLocalStorage` | Captura stdout de comandos de completion em paralelo, sem imprimir e sem interferir uns nos outros. |
| Cache de completion por Promise + timeout race | Um tab lento não dispara fetch duplicado; um comando lento ainda enche o cache. |
| `set`/`unset` com merge inteligente | Valores persistentes de flags, injetados na posição certa (antes de `--`), sem duplicatas. |
| REPL com "moda MCP" (env var) | O mesmo REPL serve o terminal e o MCP server, com isolamento de estado (sem `set` persistente). |
| Markers `<<<...>>>` para o MCP | Protocolo simples de texto para o servidor MCP extrair resultados/erros do stdout/stderr. |
| `heroku mcp:start` como proxy de stdio | O servidor MCP externo faz o trabalho; o comando só espiona e encaminha sinais. |
| Storage com migração legacy | Histórico e state migram de `~/.heroku_repl_*` para `dataDir` automaticamente. |
