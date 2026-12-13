# Heroku CLI — Documentação de Arquitetura (C4)

Documentação C4 (Context / Container / Component / Code) do repositório [heroku/cli](https://github.com/heroku/cli) (v11.15.0), com profundidade sobre a arquitetura interna do CLI e da própria plataforma Heroku.

## Estrutura desta documentação

```
heroku-cli-architecture/
├── README.md                        # Este arquivo (índice)
├── C4.md                            # Visão C4 unificada (os 4 níveis)
├── c4/
│   ├── C4-01-Context.html           # Nível 1 — Context (diagrama SVG)
│   ├── C4-02-Containers.html        # Nível 2 — Containers (diagrama SVG)
│   └── C4-03-Components.html        # Nível 3 — Components (diagrama SVG)
├── docs/
│   ├── 01-cli-architecture.md       # Arquitetura interna do CLI (Nível 4 em profundidade)
│   ├── 02-platform-architecture.md  # Arquitetura da plataforma Heroku (profundização)
│   ├── 03-key-flows.md              # Flows principais (sequências)
│   └── 04-external-dependencies.md  # Dependências externas e seu papel
└── scripts/
    └── gen-diagrams.py              # Gerador dos diagramas SVG/HTML (reexecutável)
```

## Como visualizar

- **Diagramas SVG**: abra os arquivos `c4/C4-0[1-3].html` em qualquer navegador (tema escuro, legendas e cartões de contexto).
- **Regenerar os diagramas**: `python3 scripts/gen-diagrams.py`

## Nível 1 — Context

O Heroku CLI é um cliente de linha de comando (Node.js + TypeScript, framework Oclif) usado por desenvolvedores para gerenciar a **plataforma Heroku**: apps, builds, deploys, dynos, config vars, add-ons, pipelines, etc.

Sistemas externos:

| Sistema | Papel |
|---|---|
| Developer (terminal) | Usuário primário — executa comandos CLI |
| Heroku Team | Usuário secundário — equipe de plataforma/supporto |
| Heroku Platform API (`api.heroku.com`) | API REST v3 — coração da gestão da plataforma |
| Heroku Web App (`heroku.com`) | Interface web (dashboards, apps, pipelines) |
| Heroku Git (`git.heroku.com`) | Repositorio Git por app — transporte de deploy |
| Build System + Buildpack Registry | Builds (buildpacks clássicos e Cloud Native/OCI) |
| Dynos (Runtime) | Contêineres virtualizados que executam os apps |
| HTTP Router | Load balancing do tráfego HTTP para dynos |
| Logplex | Logging centralizado |
| Add-ons | Serviços gerenciados (Postgres, Redis, etc.) |
| Auth/Identity | OAuth 2.0 + SAML SSO (cli-auth.heroku.com, sso.heroku.com) |
| GitHub | Repositórios de origem — deploy direto e CI |

## Nível 2 — Containers

- **Máquina do desenvolvedor**: Heroku CLI (Node.js, TypeScript, Oclif), Git CLI, repositório local, credential store do SO (Keychain/Secret Service).
- **Plataforma Heroku**: Platform API, Web App, Heroku Git, Auth Service, Build System, Buildpack Registry, Dynos Runtime, HTTP Router, Logplex, Add-ons.
- **GitHub**: repositórios de origem.

## Nível 3 — Components (do CLI)

- **Command Layer** — 40 topics, 312 comandos (`src/commands/`)
- **Oclif Core** — framework de execução (flags, args, help, completion, plugins)
- **API Client** — `@heroku-cli/command` (HTTPS + Bearer, API v3 JSON)
- **Auth & Credentials** — OAuth browser/interactive/SSO + storage por OS (keychain, netrc)
- **Git Integration** — credential helper (`heroku git:credentials`)
- **Telemetry** — OpenTelemetry (OTLP HTTP) + Herokulytics + Sentry
- **Local Execution** — `heroku local:run` (node-foreman + Procfile)
- **Config & State** — `~/.config/heroku` (XDG config dir)
- **Plugins** — `@oclif/plugin-*`

## Nível 4 — Code

Detalhamento em [docs/01-cli-architecture.md](docs/01-cli-architecture.md): tree de arquivos, responsabilidades por diretório, fluxo de entrada (`bin/run.js` → `src/index.ts` → oclif `run()`) e padrões de comando.

## Fontes

- Código: [heroku/cli](https://github.com/heroku/cli) v11.15.0 (clonado, branch `main`)
- Documentação oficial: [devcenter.heroku.com](https://devcenter.heroku.com) (artigos de buildpacks, dynos, apps, pipelines, etc.)
