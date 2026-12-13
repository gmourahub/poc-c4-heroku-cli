# 02 — Arquitetura da Plataforma Heroku (Profundização)

Este documento descreve a arquitetura da **plataforma Heroku** — o que o CLI interage por trás da API. Baseado em:
- [devcenter.heroku.com/articles/how-heroku-works](https://devcenter.heroku.com/articles/how-heroku-works)
- [devcenter.heroku.com/articles/buildpacks](https://devcenter.heroku.com/articles/buildpacks)
- [devcenter.heroku.com/articles/dynos](https://devcenter.heroku.com/articles/dynos)
- [Platform API Reference](https://devcenter.heroku.com/platform-api)
- Código do CLI (heroku/cli v11.15.0)

## 1. Modelagem dos conceitos fundamentais

### App

Um **app** é uma coleção de *código-fonte* (em Ruby, Node.js, Java, Python, Clojure, Scala, Go, PHP ou .NET) + uma *descrição de dependências* (Gemfile, requirements.txt, package.json, pom.xml, etc.) que permite ao sistema de build construir a aplicação.

### Procfile e Process Types

O **Procfile** declara quais partes do app são executáveis — cada linha é um **process type** (tipo de processo), um comando nomeado:

```
web: java -jar lib/foobar.jar $PORT
queue: java -jar lib/queue-processor.jar
```

### Gerações (Generations)

| Geração | Construção |
|---|---|
| **Cedar** | Buildpacks clássicos + Slug Compiler → slug executável |
| **Fir** | Cloud Native Buildpacks (CNB) → imagem OCI |

### Slug

Em Cedar, o **slug compiler** assemble o output dos buildpacks clássicos em um artefato executável. Também é possível criar/deploy slugs manualmente via Platform API.

## 2. Build System

### Classic Buildpacks (Cedar)

- Buildpacks abertos para Ruby, Python, Java, Clojure, Node.js, Scala, Go, PHP, .NET
- Tipicamente: inspecionam o código → instalam a linguagem → instalam dependências → compilam → criam assets
- O slug compiler monta o slug a partir dos buildpacks
- A versão da base image é definida com `heroku stacks:set` (ex: `heroku-24`)
- **Não disponíveis em Fir**

### Cloud Native Buildpacks (CNB)

- Construem uma **imagem OCI** (Open Container Initiative) a partir do código
- Experiência igual à clássica, porém em qualquer plataforma que suporte containers
- Produz imagem de produção pronta para deploy
- **Todos os apps em geração Fir usam CNB por padrão**; apps em Cedar usam buildpacks clássicos por padrão (mas podem migrar para CNB)

### Buildpack Registry

- Registro de buildpacks (oficial + third-party)
- O CLI tem `@heroku/buildpack-registry` como dependência para consultar este registro
- Comandos: `heroku buildpacks:list`, `heroku buildpacks:set`, `heroku buildpacks:unset`, `heroku buildpacks:detect`

### Auto-detecção

Na deploy, o Heroku **detecta automaticamente** o buildpack correto analisando os arquivos do repositório.

## 3. Deploy: do código ao runtime

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         FLOW: GIT PUSH → DYNOS                          │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  1. git push heroku main                                                 │
│         │                                                                │
│         ▼                                                                │
│  2. Heroku Git (git.heroku.com) — recebe o push                         │
│         │                                                                │
│         ▼                                                                │
│  3. Platform API cria um Build (POST /apps/{app}/builds)                │
│         │                                                                │
│         ▼                                                                │
│  4. Build System:                                                        │
│         ├─ Cedar: buildpack clássico → Slug Compiler → slug             │
│         └─ Fir: CNB → imagem OCI                                         │
│         │                                                                │
│         ▼                                                                │
│  5. Platform API: Build completo → Release                             │
│         │                                                                │
│         ▼                                                                │
│  6. Dynos: o runtime executa o novo slug/imagem                          │
│         │                                                                │
│         ▼                                                                │
│  7. HTTP Router: reage o tráfego para os novos dynos                    │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### Release

Cada deploy gera um **release** — um conjunto consistente de build + config vars + formação. O CLI tem `heroku releases:info`, `heroku releases:roll-back`, `heroku releases:stage`.

## 4. Dynos — Runtime

### Tipos de dyno

| Tipo | Uso |
|---|---|
| **Web dynos** | Executam o app, tratam HTTP, servem respostas |
| **Worker dynos** | Background jobs, filas, jobs agendados |
| **One-off dynos** | Temporários, para tarefas administrativas (migrações, console) |

### Arquitetura do runtime

- **Common Runtime**: um único dyno manager por região, gerenciando todos os dynos de todos os clientes na região
- **Private Spaces Runtime**: dyno manager dedicado por space (isolamento)
- Dynos são containers Linux gerenciados pelo Heroku
- Escalamento vertical (mudança de size) e horizontal (número de dynos)

### HTTP Router

- Suporta HTTP 1.1 ou HTTP/2
- Mecanismo de timeout em rolagem
- Múltiplas conexões simultâneas
- Router 2.0 (Common Runtime) com features via Heroku Labs

### Config Vars

- Variáveis de ambiente por app/release
- Endpoints: `/apps/{appId}/config-vars`, `/pipelines/{id}/stage/test/config-vars`
- CLI: `heroku config:vars`, `heroku config:update`, `heroku config:list`, `heroku config:clear`

## 5. Add-ons

Serviços gerenciados (Postgres, Redis, etc.) conectados a apps:

- CRUD via API: `/addons`, `/addons/{id}/configs`, `/addons/{id}/actions`
- CLI: `heroku addons:list`, `heroku addons:configure`, `heroku addons:destroy`
- Config vars do add-on são injetadas no app automaticamente

## 6. Pipelines

Fluxo de deploy com estágios (production, staging, etc.):

- CRUD: `/pipelines`, `/pipelines/{id}`
- Coupling: `/pipelines/{id}/pipeline-couplings` (vincula apps)
- Config vars por stage: `/pipelines/{id}/stage/test/config-vars`
- Promotions: `/pipelines/{id}/pipeline-promotions`
- Transfer: `/pipeline-transfers`
- CLI: `heroku pipelines:create`, `heroku pipelines:add-app`, `heroku pipelines:remove-app`, `heroku pipelines:config-vars`

## 7. CI (Test Runs)

- Test Runs: `/test-runs` (POST/GET/PATCH)
- Test Nodes: `/test-runs/{id}/test-nodes`
- Header CI: `application/vnd.heroku+json; version=3.ci`
- CLI: `heroku ci:test-runs:list`, `heroku ci:test-nodes`

## 8. Auth/Identity

- **OAuth 2.0** via `cli-auth.heroku.com` (tokens, authorize, callback)
- **SAML SSO** via `sso.heroku.com/saml` (empresas)
- API tokens: `Authorization: Bearer <token>`
- OAuth é recomendado para serviços de terceiros; bearer token para scripts pessoais

## 9. Platform API — Recursos completos

A referência da Platform API lista estes recursos (com endpoints REST):

```
Account, Account Delinquency, Account Feature
Add-on, Add-on Action, Add-on Attachment, Add-on Config, Add-on Plan Action,
  Add-on Region Capability, Add-on Service, Add-on Webhook, Add-on Webhook Delivery,
  Add-on Webhook Event, Allowed Add-on Service
App, App Feature, App Setup, App Transfer, App Webhook, App Webhook Delivery,
  App Webhook Event
Audit Trail Archive, Audit Trail Event
Build, Buildpack Installations
Collaborator, Config Vars, Credit, Domain, Dyno, Dyno Size
Enterprise Account, Enterprise Account Daily Usage, Enterprise Account Member,
  Enterprise Account Monthly Usage
Filters, Formation, Generation, Identity Provider, Inbound Ruleset
Invoice, Invoice Address, Key, Log Drain, Log Session
OAuth Authorization, OAuth Client, OAuth Grant, OAuth Session, OAuth Token
OCI Image, PasswordReset, Peering, Peering Info, Permission Entity
Pipeline, Pipeline Build, Pipeline Config Vars, Pipeline Coupling,
  Pipeline Deployment, Pipeline Promotion, Pipeline Promotion Target,
  Pipeline Release, Pipeline Stack, Pipeline Transfer
Plan, Rate Limit, Region, Release, Review App, Review App Configuration,
  Slug, SMS Number, SNI Endpoint, Source, Space, Space Access,
  Space Network Address Translation, Space Topology, Space Transfer,
  Stack, Team, Team Add-on, Team App, Team App Collaborator, Team App Permission,
  Team Daily Usage, Team Delinquency, Team Feature, Team Invitation, Team Invoice,
  Team Member, Team Monthly Usage, Team Preferences, Team Space,
  Telemetry Drain, Test Case, Test Node, Test Run, User Preferences
```

## 10. Relações entre o CLI e a plataforma

| Comandos do CLI | Recursos da Platform API |
|---|---|
| `heroku apps:*` | App, App Feature, App Setup, App Transfer, Domain |
| `heroku buildpacks:*` | Buildpack Installations, Build, Slug |
| `heroku config:*` | Config Vars |
| `heroku addons:*` | Add-on, Add-on Config, Add-on Action, Add-on Attachment |
| `heroku pipelines:*` | Pipeline, Pipeline Coupling, Pipeline Config Vars, Pipeline Promotion |
| `heroku releases:*` | Release, Build |
| `heroku runs` / `heroku run` | Dyno, Log Session |
| `heroku logs:tail` | Log Session (SSE via `/apps/{id}/logs`) |
| `heroku ci:*` | Test Run, Test Node, Test Case |
| `heroku domains:*` | Domain, SNI Endpoint |
| `heroku orgs:*` | Team, Account, Enterprise Account |
| `heroku keys:*` | Key |
| `heroku spaces:*` | Space, Space Access, Space Topology |
| `heroku teams:*` | Team, Team Member, Team Invitation |
| `heroku usage:*` | Team Daily/Monthly Usage, Enterprise Account Usage |
| `heroku webhooks:*` | App Webhook, Add-on Webhook |

## 11. Observações sobre a arquitetura interna

- A Platform API é o **único ponto de entrada** do CLI para gerenciar a plataforma (via `api.heroku.com`)
- O Git é separado (`git.heroku.com`) — não passa pela API
- Os builds são assíncronos — o CLI polla o status do build via API
- Os logs são streamados via **Server-Sent Events** (endpoint `/apps/{id}/logs`)
- O `eventsource` (dependência do CLI) é usado para esse streaming
