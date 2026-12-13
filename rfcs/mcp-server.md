# RFC — MCP Server Exposure

- **Status:** Reconstructed (reverse engineering)
- **Nota:** o repositório original `heroku/rfcs` foi removido. O número original desta RFC é desconhecido. O texto foi reescrito a partir do código real do Heroku CLI v11.15.0.
- **Relacionada:** RFC `command-architecture` (oclif command), RFC 000282 (naming, UX)

---

## 1. Motivação

O Heroku CLI expõe um servidor **MCP** (Model Context Protocol) que permite que agentes de IA (e outros clientes MCP) interajam com a plataforma Heroku. O design deve:

- ser invocado por um command do CLI (`heroku mcp:start`),
- rodar o servidor MCP em **stdio mode** (piped),
- propagar sinais de terminação (SIGINT/SIGTERM) ao servidor filho,
- delegar a implementação real do servidor para um pacote externo.

---

## 2. Design

### 2.1 Command `heroku mcp:start`

O command é uma classe oclif que inicia o servidor MCP.

**Evidência:** `src/commands/mcp/start.ts`:
```ts
export default class MCPStart extends Command {
  static baseFlags = Command.baseFlagsWithoutPrompt()
  static description = 'starts the Heroku platform MCP server in stdio mode'
  static promptFlagActive = false
  static spawn: typeof cpSpawn = cpSpawn
  ...
}
```
- `baseFlags = Command.baseFlagsWithoutPrompt()` — usa flags base sem prompt.
- `promptFlagActive = false` — não usa prompt.
- `static spawn` é um override injetável de `node:child_process` `spawn` (para testabilidade).

### 2.2 Servidor MCP em stdio mode

O command inicia o servidor MCP via `node` como processo filho, com stdio **pipe** para todos os streams. O caminho do servidor vem de um pacote externo (`@heroku/mcp-server`).

**Evidência:** `src/commands/mcp/start.ts`:
```ts
const currentDir = dirname(fileURLToPath(import.meta.url))
const serverPath = join(currentDir, '../../../node_modules/@heroku/mcp-server/bin/heroku-mcp-server.mjs')
const server = MCPStart.spawn('node', [serverPath], {
  shell: true,
  stdio: ['pipe', 'pipe', 'pipe'],
})
```
O servidor vive em `node_modules/@heroku/mcp-server/bin/heroku-mcp-server.mjs` (pacote externo, não neste repo).

### 2.3 Encaminhamento de stdio

Todos os streams stdio do processo filho são encaminhados para o processo do CLI (e vice-versa), permitindo comunicação via stdio:

```ts
process.stdin.pipe(server.stdin)
server.stdout.pipe(process.stdout)
server.stderr.pipe(process.stderr)
```

**Evidência:** `src/commands/mcp/start.ts` (mesma linha acima).

### 2.4 Propagação de sinais

Ao receber `SIGINT` ou `SIGTERM`, o CLI propaga o sinal ao servidor filho:

```ts
const onSigint = () => { server.kill('SIGINT') }
const onSigterm = () => { server.kill('SIGTERM') }
process.on('SIGINT', onSigint)
process.on('SIGTERM', onSigterm)
```

**Evidência:** `src/commands/mcp/start.ts`.

### 2.5 Encerramento limpo

Quando o servidor filho termina, o processo do CLI faz `unpipe` dos streams de stdin.

**Evidência:** `src/commands/mcp/start.ts` → `server.once('exit', () => { process.stdin.unpipe(server.stdin) ... })`.

### 2.6 Modo MCP na telemetria

O servidor MCP é tratado como um modo especial na telemetria (ver RFC `telemetry-observability` §2.9).

**Evidência:** `src/lib/analytics-telemetry/telemetry-manager.ts` (`const mcpMode = ...`).

---

## 3. Confiança

**Alta (verificado no código local):** command `mcp:start`, `spawn` do servidor MCP, stdio pipe, propagação de sinais, unpipe no exit, `baseFlags`/`promptFlagActive`, `@heroku/mcp-server` como pacote externo.

**Média:** implementação interna do servidor MCP (`@heroku/mcp-server`) — externa ao repo; apenas o "bridge" (início + stdio) está neste repo.
