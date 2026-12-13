# 14. MCP Server — Bridge, REPL em Modo MCP e RFC

Documentação C4 (Context / Container / Component / Code) sobre o servidor MCP do Heroku CLI (v11.15.0).

**Escopo desta documentação:** o que existe *dentro* do repositório. O servidor em si (`@heroku/mcp-server`) é um pacote externo — o único código dele que este repositório contém é o *bridge* stdio (`src/commands/mcp/start.ts`). A análise de gap está em §5.

---

## 1. Visão C4

### 1.1 Context

O servidor MCP (Model Context Protocol) expõe os comandos do Heroku CLI como *tools* para agentes de IA. O padrão de integração é:

```
Cliente MCP (ex.: LLM/IDE)
        │  stdin/stdout (JSON-RPC via stdio)
        ▼
  @heroku/mcp-server (pacote externo)
        │  executa linhas de CLI
        ▼
  heroku (CLI, REPL em modo MCP)
        │  ler linha → rodar → emitir resultado entre marcadores
        ▼
  API Heroku
```

- **`HEROKU_MCP_MODE`** — variável de ambiente que ativa o modo MCP no REPL (lido em `src/lib/repl.ts:26`).
- **`HEROKU_MCP_SERVER_VERSION`** — versão do servidor MCP, usada na telemetria (lida em `src/lib/analytics-telemetry/telemetry-manager.ts:108` e `src/lib/analytics-telemetry/backboard-herokulytics-client.ts:78`).

### 1.2 Containers

```
heroku CLI (este repositório)
  ├── @heroku/mcp-server (node_modules — NÃO presente neste clone)
  └── REPL (src/lib/repl.ts) — motor genérico de execução de comandos
```

### 1.3 Components

```
src/commands/mcp/start.ts       — bridge stdio (spawn do servidor externo)
src/lib/repl.ts                 — REPL com modo MCP (marcadores de resultado)
src/lib/repl/argv.ts            — parsing de linha
src/lib/repl/completions.ts     — tab completion (desativado em MCP mode)
src/lib/repl/storage.ts         — histórico do REPL
src/lib/analytics-telemetry/    — telemetria com mcpMode/mcpServerVersion
```

### 1.4 Code (arquivos)

| Arquivo | Linhas | Papel |
|---|---|---|
| `src/commands/mcp/start.ts` | 45 | Bridge stdio |
| `src/lib/repl.ts` | 310 | REPL + modo MCP |
| `src/lib/repl/argv.ts` | — | Parsing |
| `src/lib/repl/completions.ts` | 277 | Completions (off em MCP) |
| `src/lib/repl/storage.ts` | — | Histórico |
| `src/lib/analytics-telemetry/telemetry-manager.ts` | — | Telemetria |
| `src/lib/analytics-telemetry/backboard-herokulytics-client.ts` | — | Telemetria |

---

## 2. O que existe no repositório

### 2.1 `src/commands/mcp/start.ts` (45 linhas) — o bridge

O comando `heroku mcp:start` é um **proxy stdio**: espia o servidor MCP externo e encaminha stdin/stdout/stderr bidirecionalmente.

```ts
// src/commands/mcp/start.ts:1-4
import {Command} from '@heroku-cli/command'
import {spawn as cpSpawn} from 'node:child_process'
import {dirname, join} from 'node:path'
import {fileURLToPath} from 'node:url'
```

```ts
// src/commands/mcp/start.ts:6-10
export default class MCPStart extends Command {
  static baseFlags = Command.baseFlagsWithoutPrompt()
  static description = 'starts the Heroku platform MCP server in stdio mode'
  static promptFlagActive = false
  static spawn: typeof cpSpawn = cpSpawn
```

```ts
// src/commands/mcp/start.ts:13-18
const currentDir = dirname(fileURLToPath(import.meta.url))
const serverPath = join(currentDir, '../../../node_modules/@heroku/mcp-server/bin/heroku-mcp-server.mjs')
const server = MCPStart.spawn('node', [serverPath], {
  shell: true,
  stdio: ['pipe', 'pipe', 'pipe'],
})
```

```ts
// src/commands/mcp/start.ts:21-23
process.stdin.pipe(server.stdin)
server.stdout.pipe(process.stdout)
server.stderr.pipe(process.stderr)
```

```ts
// src/commands/mcp/start.ts:26-35
const onSigint = () => {
  server.kill('SIGINT')
}
const onSigterm = () => {
  server.kill('SIGTERM')
}
process.on('SIGINT', onSigint)
process.on('SIGTERM', onSigterm)
```

```ts
// src/commands/mcp/start.ts:37-41
server.once('exit', () => {
  process.stdin.unpipe(server.stdin)
  process.removeListener('SIGINT', onSigint)
  process.removeListener('SIGTERM', onSigterm)
})
```

**Observações:**

- A variável `MCPStart.spawn` (linha 10) é uma injeção de dependência — permite testar sem spawnar o processo real.
- `shell: true` (linha 16) — o comando é executado via shell. O caminho `serverPath` contém `node_modules`, então depende de `npm install` ter sido executado.
- `stdio: ['pipe', 'pipe', 'pipe']` — os três streams são encaminhados.
- Sinais `SIGINT`/`SIGTERM` são propagados para o servidor filho.
- No `exit` do servidor, o stdin é desvinculado e os listeners de sinal são removidos.

### 2.2 `src/lib/repl.ts` — REPL em modo MCP

O REPL é o motor genérico de execução de comandos. Em modo MCP, ele lê linhas de entrada, executa o comando e emite o resultado entre marcadores no stdout/stderr.

```ts
// src/lib/repl.ts:26
private readonly mcpMode = process.env.HEROKU_MCP_MODE === 'true'
```

```ts
// src/lib/repl.ts:33
private processLine = async (input: string): Promise<void> => {
```

**Marcadores de resultado:**

```ts
// src/lib/repl.ts:101
process.stdout.write('<<<BEGIN RESULTS>>>\n')
```

```ts
// src/lib/repl.ts:110
process.stderr.write(`<<<ERROR>>>\n${errorMessage}\n<<<END ERROR>>>\n`)
```

```ts
// src/lib/repl.ts:120
process.stdout.write('<<<END RESULTS>>>\n')
```

```ts
// src/lib/repl.ts:246
process.stderr.write(`<<<ERROR>>>\n${message}\n<<<END ERROR>>>\n`)
```

**Comportamento em modo MCP (comentários do código):**

```ts
// src/lib/repl.ts:24
* Whether the REPL is driven by the Heroku MCP server, which reads results between markers
```

```ts
// src/lib/repl.ts:153
// Values saved by `set` in an interactive session would otherwise be added to every MCP tool
```

```ts
// src/lib/repl.ts:199
// The MCP server sends whole lines, so there is nothing to complete.
```

```ts
// src/lib/repl.ts:237-238
* Reports a line that can't be run and shows the prompt again. In MCP mode the error goes
* between the result markers, because the MCP server waits for the end marker.
```

```ts
// src/lib/repl.ts:256
* Saves the values set by `set` for the next session, except in MCP mode, which doesn't use them.
```

**Resumo do contrato:**

- O servidor MCP envia linhas completas de comando via stdin.
- O REPL executa cada linha e emite o resultado entre `<<<BEGIN RESULTS>>>` / `<<<END RESULTS>>>` (sucesso) ou `<<<ERROR>>>` / `<<<END ERROR>>>` (erro).
- O servidor MCP lê até o marcador de fim e extrai o conteúdo.
- Tab completion está desativado em modo MCP (linha 199).
- O histórico `set` não é persistido em modo MCP (linha 256).

### 2.3 Telemetria

```ts
// src/lib/analytics-telemetry/telemetry-manager.ts:127
version: `${config.version}${mcpMode ? ` (MCP ${mcpServerVersion})` : ''}`,
```

```ts
// src/lib/analytics-telemetry/backboard-herokulytics-client.ts:104
version: `${this.config.version}${mcpMode ? ` (MCP ${mcpServerVersion})` : ''}`,
```

Quando `mcpMode` é `true`, a versão reportada na telemetria inclui ` (MCP <version>)` para distinguir o tráfego de MCP.

### 2.4 `package.json`

```json
"@heroku/mcp-server": "^1.2.9"
```

O pacote é uma **dependência** do CLI. Ele é instalado em `node_modules/@heroku/mcp-server/` e o bridge (`start.ts:14`) o referencia pelo caminho:

```ts
// src/commands/mcp/start.ts:14
const serverPath = join(currentDir, '../../../node_modules/@heroku/mcp-server/bin/heroku-mcp-server.mjs')
```

---

## 3. O que está FORA do repositório

### 3.1 Evidências

- `node_modules` **não existe** neste clone (shallow, sem `npm install`).
- O único código do servidor MCP dentro do repositório é `src/commands/mcp/start.ts` (45 linhas) — o bridge stdio.
- `HEROKU_MCP_MODE` e `HEROKU_MCP_SERVER_VERSION` são **somente lidas** no repositório; ninguém as define aqui. Elas são definidas pelo pacote externo quando ele executa o CLI.
- Não há testes, documentação ou código de implementação do servidor MCP neste repositório.

### 3.2 Implicação

O servidor MCP real (`@heroku/mcp-server`) é um pacote Node.js externo que:

1. Exposta as tools MCP via stdio (JSON-RPC).
2. Executa o CLI (provavelmente o REPL em modo MCP) para rodar cada comando.
3. Lê os marcadores `<<<BEGIN RESULTS>>>` / `<<<END RESULTS>>>` / `<<<ERROR>>>` / `<<<END ERROR>>>` e os converte em respostas MCP.
4. Define `HEROKU_MCP_MODE=true` e `HEROKU_MCP_SERVER_VERSION=<version>` no ambiente do processo filho.

**Este código não está disponível para análise neste repositório.** Para documentar o servidor em detalhe, seria necessário instalar `@heroku/mcp-server` (via `npm install`) ou ter acesso ao repositório do pacote.

---

## 4. O que a RFC diz (`rfcs/mcp-server.md`)

A RFC reescrita (`rfcs/mcp-server.md`, 98 linhas) descreve o design do servidor MCP. Pontos-chave:

- **Comando**: `mcp:start` — o bridge stdio.
- **Spawn**: o servidor é executado via `node node_modules/@heroku/mcp-server/bin/heroku-mcp-server.mjs`.
- **Propagação de sinais**: SIGINT/SIGTERM são encaminhados ao processo filho.
- **Unpipe no exit**: o stdin é desvinculado quando o servidor termina.
- **Modo MCP na telemetria**: `mcpMode` e `mcpServerVersion` são reportados.
- **Confiança**: "Alta" no bridge (código visível), "Média" no pacote externo (não visível neste repositório).

---

## 5. Análise de gap: "já tem RFC, falta o código"

A afirmação do usuário — "já tem RFC, falta o código" — refere-se ao **servidor MCP em si**. A verificação confirmou:

| Componente | Presente no repo? | Onde |
|---|---|---|
| Bridge stdio (`mcp:start`) | ✅ | `src/commands/mcp/start.ts` (45 linhas) |
| Modo MCP no REPL (marcadores) | ✅ | `src/lib/repl.ts` (linhas 26, 101, 110, 120, 246) |
| Telemetria com mcpMode/mcpServerVersion | ✅ | `telemetry-manager.ts:127`, `backboard-herokulytics-client.ts:104` |
| Dependência `@heroku/mcp-server` | ✅ | `package.json` |
| RFC | ✅ | `rfcs/mcp-server.md` (98 linhas) |
| **Implementação do servidor MCP** | ❌ | Pacote externo (`node_modules` — não presente neste clone) |

**O código do servidor MCP está em `@heroku/mcp-server`**, que é:
- Uma dependência declarada (`^1.2.9`), mas **não instalada** neste clone.
- Um pacote publicado no npm, cujo repositório fonte é **separado** do repositório do CLI.
- Não documentado neste repositório.

### O que o servidor deveria implementar (contrato derivado)

A partir do código visível (bridge + REPL + RFC), o contrato esperado do servidor MCP é:

1. **Listening stdio** — aceitar JSON-RPC via stdin/stdout (protocolo MCP stdio).
2. **Spawn do CLI** — executar `heroku` (ou o REPL diretamente) com `HEROKU_MCP_MODE=true` e `HEROKU_MCP_SERVER_VERSION=<version>`.
3. **Envio de linhas** — enviar comandos como linhas via stdin do processo filho.
4. **Leitura de marcadores** — ler stdout/stderr até `<<<END RESULTS>>>` ou `<<<END ERROR>>>`.
5. **Conversão para MCP** — extrair o conteúdo entre os marcadores e formatar como resposta MCP (tool result ou tool error).
6. **Gestão de flags/args** — traduzir parâmetros MCP (JSON) para args/flags do CLI.
7. **Telemetria** — reportar `mcpMode: true` e `mcpServerVersion` na telemetria.

---

## 6. Riscos e observações

1. **Servidor MCP externo**: a implementação real está fora deste repositório. Qualquer documentação detalhada do servidor requer acesso ao pacote `@heroku/mcp-server` (instalar `npm install` ou acessar o repositório do pacote).

2. **`shell: true` no spawn**: `start.ts:16` usa `shell: true`. Isso pode ser um risco de segurança se o caminho `serverPath` fosse controlado por input externo (não é o caso — é hardcoded), mas é uma prática não recomendada.

3. **Caminho relativo a `node_modules`**: `start.ts:14` referencia `node_modules/@heroku/mcp-server/bin/heroku-mcp-server.mjs`. Se o CLI for publicado como pacote e o usuário não instalar dependências, o caminho não existirá.

4. **`HEROKU_MCP_MODE === 'true'` (string)**: `repl.ts:26` compara com a string `'true'`, não com o booleano. O pacote externo deve definir a variável como `'true'` (string), não `1` ou `true` (booleano).

5. **Sem validação de saída**: o REPL emite marcadores, mas não há validação de formato no servidor (fora do repositório). Se o formato dos marcadores mudar, o servidor MCP quebrará.

6. **RFC é "reconstruída"**: `rfcs/mcp-server.md` é marcada como "Reconstructed (reverse engineering)" — o número original desconhecido. O conteúdo é uma reconstrução a partir do código, não o RFC original.
