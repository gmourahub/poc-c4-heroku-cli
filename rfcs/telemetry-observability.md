# RFC — Telemetry & Observability

- **Status:** Reconstructed (reverse engineering)
- **Nota:** o repositório original `heroku/rfcs` foi removido. O número original desta RFC é desconhecido. O texto foi reescrito a partir do código real do Heroku CLI v11.15.0.
- **Relacionada:** RFC `command-architecture` (hooks), RFC `authentication-credentials` (token para telemetria)

---

## 1. Motivação

O CLI coleta telemetria para medir uso, detectar erros e melhorar a experiência. O design deve:

- ser **otimizable** (pode ser desligado),
- enviar dados para **dois destinos**: Honeycomb/Backboard (OTel) para métricas de uso, e Sentry para erros,
- **remover credenciais** dos payloads enviados,
- não impactar o usuário (envio em segundo plano / worker).

---

## 2. Design

### 2.1 Manager central (singleton)

Há um `TelemetryManager` (classe, singleton) que orquestra o envio de telemetria para os destinos apropriados.

**Evidência:** `src/lib/analytics-telemetry/telemetry-manager.ts`:
```ts
class TelemetryManager {
  private backboardOtelClient?: BackboardOtelClient
  private sentryClient?: SentryClient
  async sendTelemetry(currentTelemetry: TelemetryData): Promise<void> {
    if (!isTelemetryEnabled()) {
      return
    }
    ...
  }
}
```
Comentário: *"Errors go to both Honeycomb and Sentry; Regular telemetry goes to Honeycomb only."*

### 2.2 Dois sinks

- **Backboard (OTel)** — `@opentelemetry/*` (sdk-trace-node, exporter-trace-otlp-http) — métricas/trace de uso.
- **Sentry** — `@sentry/node` + `@sentry/opentelemetry` — erros e exceções.

**Evidência:** deps em `package.json`: `@opentelemetry/api`, `@opentelemetry/sdk-trace-node`, `@opentelemetry/exporter-trace-otlp-http`, `@sentry/node`, `@sentry/opentelemetry`.

### 2.3 Opt-out (flags de ambiente)

A telemetria pode ser desabilitada por variáveis de ambiente:

| Variável | Efeito |
|---|---|
| `DISABLE_TELEMETRY=true` | Desativa completamente |
| `ENABLE_WINDOWS_TELEMETRY=true` | Necessária para habilitar em Windows (desligada por padrão em Windows) |
| `IS_HEROKU_TEST_ENV=true` | Desativa em ambiente de teste |

**Evidência:** `src/lib/analytics-telemetry/telemetry-config.ts`:
```ts
export function isTelemetryEnabled(): boolean {
  if (process.env.DISABLE_TELEMETRY === 'true') return false
  if (process.platform === 'win32' && process.env.ENABLE_WINDOWS_TELEMETRY !== 'true') return false
  if (process.env.IS_HEROKU_TEST_ENV === 'true') return false
  return true
}
```

### 2.4 Setup via hooks

A telemetria é configurada no hook `init` e enviada nos hooks `postrun`/`finally`.

**Evidência:** `src/hooks/init/setup-otel-telemetry.ts`:
```ts
if (!isTelemetryEnabled()) {
  const reason = getTelemetryDisabledReason()
  telemetryDebug('Telemetry disabled (%s): skipping init hook, ...', reason)
  return
}
const {telemetryManager} = await import('../../lib/analytics-telemetry/telemetry-manager.js')
globalThis.cliTelemetry = telemetryManager.setupTelemetry(this.config, options)
```

**Evidência (hooks em package.json):**
- `init` → `setup-otel-telemetry`
- `postrun` → `send-otel-telemetry`
- `finally` → `send-otel-and-sentry-errors`
- `command_not_found` → `setup-otel-telemetry`

### 2.5 Dados coletados (shape)

O objeto `Telemetry` inclui:

```ts
{
  _type: 'otel',
  cliRunDuration: number,
  command: string,
  commandRunDuration: number,
  exitCode: number,
  exitState: string,
  isTTY: boolean | undefined,
  isVersionOrHelp: boolean,
  lifecycleHookCompletion: {
    command_not_found: boolean; init: boolean; postrun: boolean; prerun: boolean;
  },
  os: string,
  version: string,
}
```

**Evidência:** `src/lib/analytics-telemetry/telemetry-config.ts` → `export interface Telemetry`.

Há também `HerokulyticsData` (`argv`, `Command.id`), enviado pelo hook `prerun` (`collect-and-send-herokulytics`).

### 2.6 Scrubbing de credenciais

Antes de enviar, as credenciais são removidas dos payloads (`scrubCredentials`).

**Evidência:** `src/lib/analytics-telemetry/telemetry-scrubbing.ts` (`scrubCredentials`), importado em `telemetry-manager.ts`.

### 2.7 Worker em segundo plano

A telemetria é enviada por um worker em segundo plano (`telemetry-worker`), launchado via `worker-launcher.ts` (processo filho com stdio pipe/ignore), para não bloquear o command.

**Evidência:** `src/lib/analytics-telemetry/telemetry-worker.ts`, `src/lib/analytics-telemetry/worker-launcher.ts` (`stdio: ['pipe', 'ignore', ...]`), `src/lib/analytics-telemetry/worker-client.ts`.

### 2.8 Erros não encontrados (command_not_found)

Quando um command não é encontrado, um evento de telemetria é gerado (`reportCmdNotFound`) com `exitState: 'command_not_found'`.

**Evidência:** `src/lib/analytics-telemetry/telemetry-manager.ts` → `reportCmdNotFound(config)`.

### 2.9 MCP mode

Há tratamento especial para modo MCP (`mcpMode`, `mcpServerVersion`) na telemetria.

**Evidência:** `telemetry-manager.ts` e `backboard-herokulytics-client.ts` (`const mcpMode = ...`, `const mcpServerVersion = ...`).

---

## 3. Confiança

**Alta (verificado no código local):** `TelemetryManager`, dois sinks (OTel + Sentry), opt-out (`DISABLE_TELEMETRY`, `ENABLE_WINDOWS_TELEMETRY`, `IS_HEROKU_TEST_ENV`), hooks de setup/envio, shape `Telemetry`, `HerokulyticsData`, `scrubCredentials`, worker, `reportCmdNotFound`, MCP mode.

**Média:** destino exato de cada sink (Honeycomb/Backboard endpoints) e a arquitetura interna do worker (documentada, mas implementação detalhada externa/pacotes OTel).
