# 04 — Dependências Externas

Análise das 73 dependências (runtime) do `package.json` (v11.15.0), além de 51 devDependencies. Agrupadas por categoria:

## Bibliotecas do Heroku (`@heroku-cli/*` e `@heroku/*`)

| Pacote | Versão | Papel |
|---|---|---|
| `@heroku-cli/command` | ^13.2.2 | **Base do framework** — classe `Command`, `flags`, `APIClient` (HTTPS + Bearer), completions |
| `@heroku-cli/schema` | ^1.0.25 | Tipos TypeScript da Platform API (App, Release, Pipeline, etc.) |
| `@heroku-cli/util` (heroku-cli-util) | ^10.10.0 | Utilitários: color, config, credential-manager-core, git helpers |
| `@heroku/http-call` | ^5.5.1 | Cliente HTTP (got/undici wrapper) para requisições |
| `@heroku/buildpack-registry` | ^1.1.1 | Consulta ao Buildpack Registry |
| `@heroku/mcp-server` | ^1.2.9 | Servidor MCP (Model Context Protocol) — comando `heroku mcp:start` (stdio) |
| `@heroku/notifications` | ^1.2.9 | Notificações (email/terminal) |
| `@heroku/js-blanket` | ^1.5.0 | Scrubbing de credenciais — `Scrubber` + `CREDENTIAL_PATTERNS` usados em `telemetry-scrubbing.ts` e `sentry-client.ts` para remover tokens/credenciais dos dados coletados |

## Framework Oclif (`@oclif/*`)

| Pacote | Versão | Papel |
|---|---|---|
| `@oclif/core` | ^4.8.4 | **Framework principal** — execução, flags, args, help, config, hooks |
| `@oclif/plugin-commands` | ^4.1.40 | Comandos de plugins |
| `@oclif/plugin-help` | ^6.2.37 | `--help` / `help` |
| `@oclif/plugin-not-found` | ^3.2.74 | Trata comandos não encontrados |
| `@oclif/plugin-plugins` | ^5.4.73 | Gerenciamento de plugins |
| `@oclif/plugin-search` | 1.2.38 | Busca de comandos |
| `@oclif/plugin-update` | ^4.7.22 | `heroku update` (atualização) |
| `@oclif/plugin-version` | ^2.2.37 | `heroku version` |
| `@oclif/plugin-warn-if-update-available` | ^3.1.55 | Aviso de atualização |
| `@oclif/plugin-which` | ^3.2.44 | Mostra caminho do binário |
| `@oclif/table` | ^0.5.2 | Output em tabela |

## Telemetria e Observabilidade

| Pacote | Versão | Papel |
|---|---|---|
| `@opentelemetry/api` | ^1.9.0 | API de OpenTelemetry |
| `@opentelemetry/exporter-trace-otlp-http` | ^0.57.2 | Exporter OTLP HTTP (traces) |
| `@opentelemetry/instrumentation` | ^0.57.2 | Instrumentação |
| `@opentelemetry/resources` | ^1.30.1 | Recursos OTel |
| `@opentelemetry/sdk-trace-base` | ^1.30.1 | SDK trace base |
| `@opentelemetry/sdk-trace-node` | ^1.30.1 | SDK trace Node.js |
| `@opentelemetry/semantic-conventions` | ^1.30.1 | Conventions semânticas |
| `@sentry/node` | ^10.27 | Error tracking (Sentry) |
| `@sentry/opentelemetry` | ^10.27.0 | Integração Sentry + OTel |

## HTTP / Rede

| Pacote | Versão | Papel |
|---|---|---|
| `got` | ^14.0.0 | Cliente HTTP (request) |
| `node-fetch` | ^2.6.7 | Cliente HTTP (fetch API) |
| `undici` | ^7.30.0 | Cliente HTTP (fetch modern) |
| `eventsource` | ^4 | Client de Server-Sent Events (logs) |
| `https-proxy-agent` | ^7.0.6 | Proxy HTTPS |
| `ws` | ^6.2.2 | WebSocket client |
| `ssh2` | ^1.16.0 | SSH client (para alguns comandos) |
| `socks` | ^2.8.8 | SOCKS proxy |

## Git

| Pacote | Versão | Papel |
|---|---|---|
| `execa` | ^9.6.1 | Execução de subprocessos (git) |
| `shell-quote` | ^1.8.1 | Quote de shell |

## Prompt / UI

| Pacote | Versão | Papel |
|---|---|---|
| `@inquirer/prompts` | ^8.7 | Prompts interativos (confirm, select, input) |
| `inquirer` | ^8.2.6 | Prompts interativos (legacy) |
| `ansi-escapes` | ^7.3.0 | Escape sequences ANSI |
| `ansis` | ^4 | ANSI strings |
| `cli-progress` | ^3.12.0 | Barra de progresso |
| `marked` | ^15.0.12 | Markdown parser |
| `marked-terminal` | ^7.3.0 | Markdown para terminal |
| `term-img` | ^7.1.0 | Imagens no terminal (ASCII art) |
| `printf` | 0.6.1 | Formatação de strings |
| `word-wrap` | ^1.2.5 | Wrap de texto |

## Data / Config

| Pacote | Versão | Papel |
|---|---|---|
| `yaml` | ^2.0.1 | YAML parser |
| `netrc-parser` | 3.1.6 | Parse de ~/.netrc (credenciais) |
| `config` (via heroku-cli-util) | — | XDG config dir |

## Utilitários Diversos

| Pacote | Versão | Papel |
|---|---|---|
| `fs-extra` | ^11.3.0 | File system operations |
| `glob` | ^14.0.2 | Glob patterns |
| `tmp` | ^0.2.5 | Diretórios temporários |
| `keypair` | ^1.0.4 | Geração de chaves SSH |
| `node-forge` | ^1.3.3 | Cryptography (OpenSSL wrapper) |
| `open` | ^10.1.2 | Abrir navegador/arquivo |
| `date-fns` | ^4.4.0 | Date/time manipulation |
| `chrono-node` | ^2.7.6 | Parse de datas |
| `strftime` | ^0.10.0 | Formatação de datas |
| `lodash` | ^4.17.21 | Utilitários (map, filter, etc.) |
| `natural-orderby` | ^5.0.0 | Ordenação natural |
| `filesize` | ^10.1 | Formatação de tamanhos |
| `bytes` | ^3.1.2 | Tamanho de bytes |
| `ip-address` | ^10.7.5 | Validação de IP |
| `tldts` | ^7.0.27 | TLD (domínio) |
| `urijs` | ^1.19.11 | URL parsing |
| `redis-parser` | ^3.0.0 | Parser de Redis |
| `portfinder` | ^1.0.32 | Busca de porta livre |
| `commander` | ^2.15.1 | CLI parser (legacy) |
| `tsheredoc` | ^2.0.0 | Heredoc TypeScript |
| `tslib` | ^2.8.1 | TypeScript runtime helpers |

## Observações sobre as dependências

1. **`@heroku-cli/command`** é a dependência mais crítica — contém `Command`, `flags`, `APIClient` e completions. Tudo que o CLI faz de "framework" passa por ele.
2. **`@heroku-cli/util`** (heroku-cli-util) contém o `credential-manager-core` — a gestão de credenciais por plataforma (Keychain, Secret Service, netrc).
3. **Telemetria é opt-out**: `DISABLE_TELEMETRY=true` desabilita toda a coleta. No Windows, `ENABLE_WINDOWS_TELEMETRY=true` é necessário para habilitar.
4. **O Node Foreman é vendorado** em `src/lib/local/foreman/` — não é uma dependência npm externa.
5. **MCP Server** (`@heroku/mcp-server`) é relativamente novo — permite usar o Heroku CLI via Model Context Protocol.
