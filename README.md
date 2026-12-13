# Heroku CLI — Documentação de Arquitetura (C4)

Documentação C4 (Context / Container / Component / Code) + arquitetura profunda do repositório [heroku/cli](https://github.com/heroku/cli) (**v11.15.0**), escrita a partir da leitura direta do código fonte (clone shallow, branch `main`), da documentação oficial da Heroku e dos próprios `AGENTS.md` do projeto.

Este projeto não é um resumo: é uma referência para engenheiros que precisam entender — e eventualmente contribuir com — o Heroku CLI.

## Conteúdo

```
heroku-cli-architecture/
├── README.md                        # Este arquivo (índice + visão geral)
├── C4.md                            # Visão C4 unificada (os 4 níveis)
├── c4/
│   ├── C4-01-Context.html           # Nível 1 — Context (diagrama SVG)
│   ├── C4-02-Containers.html        # Nível 2 — Containers (diagrama SVG)
│   └── C4-03-Components.html        # Nível 3 — Components (diagrama SVG)
├── docs/
│   ├── 01-cli-architecture.md       # Arquitetura interna do CLI (Nível 4)
│   ├── 02-platform-architecture.md  # Arquitetura da plataforma Heroku
│   ├── 03-key-flows.md              # Flows principais (sequências de execução)
│   ├── 04-external-dependencies.md  # As 73 dependências e por que cada uma existe
│   ├── 05-onboarding.md             # Guia de onboarding / aprendizado (ponto de entrada)
│   ├── 06-advanced-architecture.md  # Profundidade: oclif, distribuição, segurança, API
│   ├── 07-dev-environment.md        # Ambiente de desenvolvimento (como codar)
│   ├── 08-telemetry-deep-dive.md    # Telemetria / observabilidade (deep dive)
│   ├── 09-config-secrets.md         # Secrets & config management
│   ├── 10-architecture-design.md    # Arquitetura / design (engenharia interessante)
│   ├── 11-repl-mcp.md               # REPL & Servidor MCP (shell interativo + motor do MCP)
│   ├── 12-pg.md                     # Postgres — src/lib/pg/ (10) + src/commands/pg/ (36)
│   ├── 13-pipelines.md              # Pipelines — src/lib/pipelines/ (8 + setup/ 9) + src/commands/pipelines/ (14)
│   └── 14-mcp-server.md             # MCP server — bridge stdio, modo MCP do REPL, RFC e gap
├── rfcs/
│   ├── README.md                    # Índice das RFCs reescritas (proveniência + metodologia)
│   ├── 000282-cli-design-patterns.md# RFC 000282 (CLI Design Patterns) — via AGENTS.md
│   ├── platform-api-client.md       # Client HTTP / API v3 (reconstruída)
│   ├── authentication-credentials.md# Auth & storage de credenciais (reconstruída)
│   ├── command-architecture.md      # Arquitetura de comandos oclif (reconstruída)
│   ├── telemetry-observability.md   # Telemetria / observabilidade (reconstruída)
│   └── mcp-server.md                # Servidor MCP (reconstruída)
├── scripts/
│   └── gen-diagrams.py              # Gerador dos diagramas SVG/HTML (reexecutável)
└── RE_ENGINEERING_REPORT.md         # Relatório de engenharia reversa original
```

## Por onde começar

| Seu objetivo | Leia primeiro |
|---|---|
| Quero entender o projeto do zero | `docs/05-onboarding.md` |
| Quero ver a visão C4 completa | `C4.md` + diagramas em `c4/` |
| Quero entender o código | `docs/01-cli-architecture.md` |
| Quero entender a plataforma Heroku | `docs/02-platform-architecture.md` |
| Quero saber como os comandos funcionam | `docs/03-key-flows.md` |
| Quero saber por que cada dependência existe | `docs/04-external-dependencies.md` |
| Quero profundidade de engenharia | `docs/06-advanced-architecture.md` |
| Quero entender como funciona a telemetria | `docs/08-telemetry-deep-dive.md` |
| Quero entender secrets & config management | `docs/09-config-secrets.md` |
| Quero entender a arquitetura / design | `docs/10-architecture-design.md` |
| Quero contribuir / desenvolver | `docs/07-dev-environment.md` |
| Quero entender Postgres (backups, settings, push/pull, psql) | `docs/12-pg.md` |
| Quero entender pipelines (create, promote, diff, setup) | `docs/13-pipelines.md` |
| Quero entender o servidor MCP | `docs/14-mcp-server.md` |
| Quero ver as RFCs (design) | `rfcs/` (reescritas por engenharia reversa) |

## Nível 1 — Context

O Heroku CLI é um cliente de linha de comando (Node.js + TypeScript, framework **Oclif**) usado por desenvolvedores para gerenciar a **plataforma Heroku**: apps, builds, deploys, dynos, config vars, add-ons, pipelines, CI, containers, dados (PG/Redis), etc.

Sistemas externos:

| Sistema | Papel |
|---|---|
| Developer (terminal) | Usuário primário — executa comandos CLI |
| Heroku Team | Usuário secundário — equipe de plataforma/supporto |
| Heroku Platform API (`api.heroku.com`) | API REST v3 — coração da gestão da plataforma |
| Heroku Web App (`heroku.com`) | Interface web (dashboards, apps, pipelines) |
| Heroku Git (`git.heroku.com`) | Repositório Git por app — transporte de deploy |
| Build System + Buildpack Registry | Builds (buildpacks clássicos e Cloud Native/OCI) |
| Dynos (Runtime) | Contêineres virtualizados que executam os apps |
| HTTP Router | Load balancing do tráfego HTTP para dynos |
| Logplex | Logging centralizado |
| Add-ons | Serviços gerenciados (Postgres, Redis, etc.) |
| Auth/Identity | OAuth 2.0 + SAML SSO (`cli-auth.heroku.com`, `sso.heroku.com`) |
| GitHub | Repositórios de origem — deploy direto e CI |
| Honeycomb / Sentry / Herokulytics | Telemetria do CLI |

## Nível 2 — Containers

- **Máquina do desenvolvedor**: Heroku CLI (Node.js, TypeScript, Oclif), Git CLI, repositório local, credential store do SO (Keychain/Secret Service).
- **Plataforma Heroku**: Platform API, Web App, Heroku Git, Auth Service, Build System, Buildpack Registry, Dynos Runtime, HTTP Router, Logplex, Add-ons.
- **GitHub**: repositórios de origem.

## Nível 3 — Components (do CLI)

- **Command Layer** — 40 topics, 360 arquivos TS (`src/commands/`)
- **Oclif Core** — framework de execução (flags, args, help, completion, plugins, hooks)
- **API Client** — `@heroku-cli/command` (HTTPS + Bearer, API v3 JSON)
- **Auth & Credentials** — OAuth browser/interactive/SSO + storage por OS (Keychain, Credential Manager, netrc)
- **Git Integration** — credential helper (`heroku git:credentials`)
- **Telemetry** — OpenTelemetry (OTLP HTTP) em **worker process separado** + Sentry + Herokulytics
- **Local Execution** — `heroku local:run` (Node Foreman vendorizado + Procfile)
- **Config & State** — `~/.config/heroku` (XDG config dir)
- **Plugins** — `@oclif/plugin-*` (9 plugins embutidos)
- **MCP Server** — `heroku mcp:start` (Model Context Protocol para LLMs)
- **REPL** — `HerokuRepl` com tab completion, `set`/`unset`, MCP mode

## Nível 4 — Code

Detalhamento em [docs/01-cli-architecture.md](docs/01-cli-architecture.md): tree de arquivos, responsabilidades por diretório, fluxo de entrada (`bin/run.js` → `src/index.ts` → oclif `run()`) e padrões de comando.

## Fatos-chave (verificados no código v11.15.0)

- **Framework**: `@oclif/core` v4.8.4; `src/index.ts` = `export {run} from '@oclif/core'`
- **Node**: `>= 20` (engines); self-update referencia Node `22.24.0`
- **Entrypoint**: `bin/run.js` → setup de telemetria → `run(process.argv)`
- **Comandos**: 40 topics em `src/commands/`, 360 arquivos TS; manifest gerado por `oclif manifest`
- **API**: header `application/vnd.heroku+json; version=3` (+ variações `.sdk`, `.filters`, `.pipelines`, `.ci`)
- **Telemetria**: worker separado (`spawn` + `detached: true` + `unref()`), JSON envelope via stdin, scrubbing de credenciais (`@heroku/js-blanket`), timeout 10s
- **Testes**: 431 unitários, 3 de aceitação (incluindo smoke), 7 de integração (468 arquivos TS em `test/` no total)
- **Distribuição**: npm, deb, tarball, Windows NSIS, brew, macOS `.pkg` (Developer ID); self-update via S3 (`heroku-cli-assets`, xz)
- **9 plugins oclif embutidos** (help, update, version, search, plugins, commands, not-found, which, warn-if-update-available)

## Como visualizar

- **Diagramas SVG**: abra os arquivos `c4/C4-0[1-3].html` em qualquer navegador (tema escuro, legendas e cartões de contexto).
- **Regenerar os diagramas**: `python3 scripts/gen-diagrams.py`

## Fontes

- Código: [heroku/cli](https://github.com/heroku/cli) v11.15.0 (clone local em `/home/hermes/heroku-cli`, branch `main`)
- Diretrizes do projeto: `AGENTS.md` (RFC 000282)
- Documentação oficial: [devcenter.heroku.com](https://devcenter.heroku.com) (Platform API, buildpacks, dynos, pipelines, add-ons)
