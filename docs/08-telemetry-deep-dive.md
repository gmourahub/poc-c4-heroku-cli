# 08 — Telemetria (Deep Dive: como funciona)

Análise detalhada de como o Heroku CLI coleta e envia telemetria. Cada afirmação abaixo foi verificada diretamente contra o código real do repositório [`heroku/cli`](https://github.com/heroku/cli) **v11.15.0** (`src/lib/analytics-telemetry/`, `src/hooks/`).

---

## 1. Visão geral — três destinos (sinks) e um worker de fundo

O CLI envia telemetria para **três destinos distintos**, cada um com um cliente próprio. Todo o envio acontece em um **processo filho de fundo** (`detached`) para **nunca bloquear** a execução do comando.

| Sink | Cliente | Dado | Finalidade |
|---|---|---|---|
| **Honeycomb (via Backboard/OTEL)** | `backboard-otel-client.ts` | Spans OTLP (`node_app_execution`) | Métricas/observabilidade de comandos e erros |
| **Herokulytics** (event-based) | `backboard-herokulytics-client.ts` | Evento JSON base64 via GET | Analytics de uso por comando |
| **Sentry** | `sentry-client.ts` | Exception | Rastreamento de erros |

O ponto central é o **manager** (`telemetry-manager.ts`), um singleton que decide **para onde** cada dado vai. O transporte é o **worker** (`worker-launcher.ts` + `telemetry-worker.ts`), um processo Node separado.

> **Nota de privacidade:** o sink OTEL autentica o envio com o **token do próprio usuário** do Heroku (`heroku.auth`). A telemetria de comandos vai autenticada como o usuário.

---

## 2. O ciclo de vida — os hooks oclif

A coleta é gatilhada pelos hooks do oclif. Cada hook: (a) monta/atualiza `globalThis.cliTelemetry`, e (b) **spawna o worker** com os dados. Nenhum hook é síncrono — todos apenas empurram o payload para o worker.

### `init` (`hooks/init/setup-otel-telemetry.ts`)
Se telemetria está habilitada, chama `telemetryManager.setupTelemetry(config, options)`, que cria o objeto `Telemetry` inicial (duração, comando, TTY, os, version) e armazena em `globalThis.cliTelemetry`.

### `prerun` (`hooks/prerun/collect-and-send-herokulytics.ts`)
Atualiza `cliTelemetry.command` com o ID do comando. Depois **spawna o worker com o payload Herokulytics** (`_type: 'herokulytics'`, contendo `argv` + `Command.id` + plugin). É o **único** lugar onde o Herokulytics é disparado.

### `postrun` (`hooks/postrun/send-otel-telemetry.ts`)
Calcula a duração do comando (`computeDuration`), marca `lifecycleHookCompletion.postrun = true`, **spawna o worker com o objeto OTEL** e marca `globalThis.telemetrySent = true` (para evitar envio duplicado pelo fallback `beforeExit`).

### `finally` (`hooks/finally/send-otel-and-sentry-errors.ts`)
Se houve erro (`options.error`), **spawna o worker com o erro**. O manager decide depois se vai para Sentry.

### `command_not_found` (`hooks/command_not_found/setup-otel-telemetry.ts`)
Para comandos inválidos, monta um objeto especial via `reportCmdNotFound()` (`exitState: 'command_not_found'`, comando `invalid_command`).

### Fallback `beforeExit` + sinais (`worker-client.ts` → `setupTelemetryHandlers`)
- **`beforeExit`**: dispara se `postrun` **não** rodou (ex.: `version`, `--help`) e `telemetrySent` está falso.
- **`SIGINT`/`SIGTERM`**: captura o erro (com duração e flag `isTTY`), aguarda o shutdown do processo (`awaitProcessShutdown`), spawna o worker e sai com código 1.

---

## 3. O worker de fundo — transporte

`spawnTelemetryWorker(data)` (`worker-launcher.ts`):
1. Serializa os dados em um **envelope** JSON: `{ cliVersion, payload: toSerializedPayload(data) }`.
2. `spawn(node, [dist/.../telemetry-worker.js], { detached: true, stdio: ['pipe','ignore', DEBUG?'inherit':'ignore'] })`.
3. Escreve o JSON no **stdin**, fecha o stdin.
4. `child.unref()` → o worker fica solto e o CLI sai imediatamente.

Tudo em `try/catch` vazio: **separar falhas de telemetria do UX do usuário**.

`telemetry-worker.ts` lê o stdin inteiro e:
1. `setVersion(envelope.cliVersion)` — restaura a versão no escopo do worker (módulos de cliente leem `getVersion()` lazy).
2. Se `payload._type === 'herokulytics'` → carrega `BackboardHerokulyticsClient` e envia.
3. Se `payload._type === 'error'` → reconstrói o `Error` (message/stack/props).
4. Caso contrário → `telemetryManager.sendTelemetry(data)`.
5. `exitWorker(0)`.

**Proteções:**
- `setTimeout` de **10 s** força `exitWorker` (evita hang por rede/falha).
- `uncaughtException`/`unhandledRejection` → `exitWorker(1)`.

**Por que um processo separado?** (a) não bloqueia o CLI; (b) libs pesadas (OTEL/Sentry) só carregam no worker; (c) o estado de módulo não transborda entre processos, então o envelope re-hidrata o que o worker precisa.

---

## 4. O routing — onde cada dado vai

`telemetryManager.sendTelemetry(currentTelemetry)`:

```ts
if (data instanceof Error) {
  const skipSentry = isExpectedError(telemetry)
  if (skipSentry) {
    await backboardOtelClient.send(telemetry)          // só Honeycomb
  } else {
    await Promise.all([
      backboardOtelClient.send(telemetry),             // Honeycomb
      sentryClient.send(telemetry),                    // + Sentry
    ])
  }
} else {
  await backboardOtelClient.send(telemetry)            // só Honeycomb (comando normal)
}
```

Resumindo:
- **Comando normal** → Honeycomb (via OTEL).
- **Erro "esperado"** (condição do usuário/ambiente) → Honeycomb **apenas**.
- **Erro "real" (bug)** → Honeycomb **+** Sentry.

---

## 5. Os três clientes em detalhe

### 5.1 OTEL → Backboard → Honeycomb (`backboard-otel-client.ts`)
- `ensureInitialized()` cria um `NodeTracerProvider` com `Resource` `service.name = 'heroku-cli'`.
- Autenticação: pega o **token do usuário** (`getToken()`, que monta `APIClient` e lê `heroku.auth`) e envia `Authorization: Bearer <token>`.
  - Em `IS_HEROKU_TEST_ENV === 'true'` → token vazio.
- Endpoint:
  - prod: `https://backboard.heroku.com/otel/v1/traces`
  - dev (`IS_DEV_ENVIRONMENT === 'true'`): `https://backboard.staging.herokudev.com/otel/v1/traces`
- `OTLPTraceExporter` + `BatchSpanProcessor`.
- `send(data)`:
  - Cria span `node_app_execution`.
  - **Erro**: `span.recordException({...scrubado})`, `span.setStatus(ERROR)`, attributes `heroku_client.status_code`, `heroku_client.api_error_id`, `heroku_client.is_tty`.
  - **Comando**: seta attributes `heroku_client.command`, `.os`, `.version`, `.exit_code`, `.exit_state`, `.cli_run_duration`, `.command_run_duration`, `.lifecycle_hook.*`, `.is_tty`.
  - `span.end()` + `processor.forceFlush()` (garante flush antes do worker sair).
  - Erros de envio só logam em debug.

### 5.2 Herokulytics (`backboard-herokulytics-client.ts`)
- `ensureInitialized()`: cria `APIClient`, chama `getAuth()`, instancia `HerokulyticsConfig` e inicia.
- `send(opts)`:
  - Se não tem plugin → retorna.
  - Se `userConfig.skipAnalytics` → retorna.
  - Monta `AnalyticsInterface`: `event = command id`, `properties` = `{cli, command, completion, install_id, language: 'node', os, plugin, plugin_version, shell, valid: true, version}`.
  - `completion` é um **score do autocomplete** usado (0/1/2/4/7), derivado de arquivos em `cacheDir/autocomplete/completion_analytics`.
  - Serializa em JSON → **base64** → `GET {url}?data=<base64>` com `Authorization: Bearer <token>` (se houver).

### 5.3 Sentry (`sentry-client.ts`)
- `SENTRY_DSN` hardcoded (ingest.us.sentry.io), `environment: production|development`, `release: getVersion()`.
- `maxBreadcrumbs: 0` (breadcrumbs podem carregar `KEY=value` não capturável por padrão) e `skipOpenTelemetrySetup: true` (o CLI já tem OTEL próprio).
- `beforeSend` (scrubber aplicado a **todo** evento):
  - Remove `server_name` (pode conter o nome do usuário).
  - `redactHomeDirs(event)` (home dir em message, stack frames, filenames).
  - `addErrorTags` → `status_code`, `api_error_id` nos tags.
  - `scrubber.scrub(event)` — `js-blanket` com fields (`HEROKU_FIELDS`, `GDPR_FIELDS`, `PCI_FIELDS`) + patterns (`CREDENTIAL_PATTERNS`, `PII_PATTERNS`).
- `send(data)`: `Sentry.captureException(data)` + `await Sentry.flush()` (garante envio antes de sair).

---

## 6. O que é "erro esperado" — `isExpectedError` (`error-classification.ts`)

Um erro vai para Honeycomb **sempre**; é **excluído de Sentry** quando é condição do usuário/ambiente:

- **4xx** (`statusCode` ou `http.statusCode` entre 400–499) → erro do usuário, não bug do CLI.
- **Command not found** (oclif exit 127 ou mensagem "Run … help for a list of available commands").
- **SIGINT** (`message === 'Received SIGINT'`).
- **Login interativo em ambiente sem TTY** (`NONINTERACTIVE_LOGIN_ERROR_CODE`).
- **Node versão não suportada** (`UNSUPPORTED_NODE_ERROR_CODE` / crash não suportado).
- **Mensagens de guidance do CI git helper** (detached HEAD / não é repositório git).

---

## 7. Scrubbing — proteção de credenciais e PII

`telemetry-scrubbing.ts` é a barreira antes de qualquer dado sair do processo:

- **`scrubCredentials`** — usa `js-blanket` com `CREDENTIAL_PATTERNS` (tokens, headers Authorization, senhas em URL, query params de secret, JWTs). **Sem** matching por nome de campo: valores comuns (`code`, `name`) passam intactos.
- **`redactHomeDir`** — substitui o home dir real (e padrões de home em Windows/POSIX) por `~`, para stack traces e erros de caminho não leakarem o nome do usuário.
- **`scrubErrorText`** — aplica credenciais + home dir. Texto > 64 KB é truncado:
  - Corte em `MAX_ERROR_TEXT_LENGTH` (64 KB), com margem `SCRUB_MARGIN` (16 KB) para garantir que uma credencial que cruze o corte não escape "na metade".
  - Adiciona `[truncated]`.
- **`scrubStack`** — trata o header `name: message` separadamente do resto do stack.
- **`describeError`** — só usa o texto (stack/message), nunca propriedades do Error (ex.: erro HTTP carrega headers de request).

O scrubbing é aplicado em **três pontos**: serialização do payload (`worker-payload.ts`), dentro do cliente OTEL (`backboard-otel-client.ts`) e dentro do Sentry (`beforeSend`). Isso é defensivo: o erro é limpo na origem e limpo de novo em cada sink.

---

## 8. Como desabilitar

`isTelemetryEnabled()` (`telemetry-config.ts`) retorna `false` quando:

- `DISABLE_TELEMETRY === 'true'`
- Plataforma **Windows** e `ENABLE_WINDOWS_TELEMETRY !== 'true'` (Windows está desligado por padrão).
- `IS_HEROKU_TEST_ENV === 'true'`

Além disso, o **Herokulytics** pode ser desativado separadamente via `HerokulyticsConfig.skipAnalytics`:

- `SKIP_ANALYTICS === '1'` (env)
- ou `skipAnalytics: true` no arquivo `config.json` (dataDir) — gerado/mantido pelo `HerokulyticsConfig`, que também gera um `install_id` (UUID) persistente.

---

## 9. Fluxos completos

### Comando normal sem erro (`heroku apps:list`)
1. **init** → `cliTelemetry` criada.
2. **prerun** → worker #1 (Herokulytics): `GET herokulytics?data=<base64>` com event `apps:list`, plugin, install_id.
3. Comando roda.
4. **postrun** → `commandRunDuration` calculada; worker #2 (OTEL): span `node_app_execution` com atributos do comando → flush.
5. `telemetrySent = true`; o `beforeExit` não reenvia.
6. Ambos os workers saem sozinhos (10 s de timeout como limite).

### Erro real (ex.: 500 do API)
1. init + prerun (igual).
2. Comando falha → **finally** hook → worker (erro) com message/stack scrubbed.
3. Worker: `sendTelemetry(error)`.
4. `isExpectedError`? Um 5xx **não** é esperado → `Promise.all([Honeycomb, Sentry])`.
5. Sentry: `captureException` + `flush` com scrubber.

### Erro esperado (ex.: 404 `not_found`)
- `isExpectedError` → true → **só Honeycomb**, não toca em Sentry (evita poluir o error tracking).

---

## 10. Estrutura dos arquivos

```
src/lib/analytics-telemetry/
├── telemetry-manager.ts        # Singleton: decide para onde cada dado vai
├── telemetry-config.ts         # isTelemetryEnabled, getToken, getVersion, tipos
├── backboard-otel-client.ts    # OTEL → Backboard → Honeycomb
├── backboard-herokulytics-client.ts  # Herokulytics (event-based, base64 GET)
├── sentry-client.ts            # Sentry (error tracking)
├── error-classification.ts     # isExpectedError (Sentry vs Honeycomb)
├── telemetry-scrubbing.ts      # scrubCredentials, redactHomeDir, scrubErrorText
├── worker-payload.ts           # toSerializedPayload, apiErrorId, errorStatusCode
├── worker-launcher.ts          # spawnTelemetryWorker, envelope stdin
├── telemetry-worker.ts         # Processo filho que recebe o stdin e envia
├── herokulytics-config.ts      # Config do usuário (install_id, skipAnalytics)
└── ...
src/hooks/
├── init/setup-otel-telemetry.ts
├── prerun/collect-and-send-herokulytics.ts
├── postrun/send-otel-telemetry.ts
├── finally/send-otel-and-sentry-errors.ts
└── command_not_found/setup-otel-telemetry.ts
```
