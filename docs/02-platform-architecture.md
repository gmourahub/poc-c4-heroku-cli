# 02 — Arquitetura da Plataforma Heroku (Profundização)

Este documento descreve a arquitetura da **plataforma Heroku** — o que o CLI interage por trás da API. Ele serve como referência de domínio: quando um engenheiro da CLI precisa entender *por que* um comando faz o que faz, a resposta está aqui. Baseado em:

- [devcenter.heroku.com/articles/how-heroku-works](https://devcenter.heroku.com/articles/how-heroku-works)
- [devcenter.heroku.com/articles/dyno-sizes](https://devcenter.heroku.com/articles/dyno-sizes)
- [devcenter.heroku.com/articles/buildpacks](https://devcenter.heroku.com/articles/buildpacks)
- [devcenter.heroku.com/articles/dynos](https://devcenter.heroku.com/articles/dynos)
- [devcenter.heroku.com/articles/generations](https://devcenter.heroku.com/articles/generations)
- [Platform API Reference](https://devcenter.heroku.com/platform-api)
- Código do CLI (heroku/cli v11.15.0)

## 1. Modelagem dos conceitos fundamentais

### App

Um **app** é a unidade de deploy da plataforma: uma coleção de *código-fonte* (Ruby, Node.js, Java, Python, Clojure, Scala, Go, PHP ou .NET) + uma *descrição de dependências* (Gemfile, requirements.txt, package.json, pom.xml, etc.) que permite ao sistema de build construir a aplicação de forma reproduzível.

Um app possui:

- **ID** (uuid) — usado em todos os endpoints da Platform API
- **Nome** — único por organização (ex: `my-app`)
- **Owner** — o usuário ou organização que possui o app
- **Generation** (`cedar` ou `fir`) — determina o sistema de build e os recursos disponíveis
- **Stack** (apenas Cedar) — a base image (ex: `heroku-24`), controlada por `heroku stacks:set`
- **Formation** — o conjunto de process types e seus tamanhos (ex: `web=2`, `worker=1`)
- **Builds** — histórico de builds associados ao app

O app é a raiz de tudo: config vars, add-ons, builds, releases, dynos e domínios são recursos anexados a ele (ou a pipeline/space).

### Procfile e Process Types

O **Procfile** declara quais partes do app são executáveis — cada linha é um **process type**, um comando nomeado:

```
web: node -e "require('./server.js')"
worker: node worker.js
```

- O process type é o nome **antes** do `:`
- O comando é executado dentro do dyno quando ele sobe; a variável `PORT` é sempre injetada pelo runtime (a porta da porta HTTP do dyno)
- Um app pode ter vários process types, e a formação (`formation`) define quantos dynos de cada tipo existem
- Em apps CNB/Fir, o Procfile também define o comportamento dos containers (o processo principal do container)

### Gerações (Generations)

| Geração | Sistema de build | Artefato | Notas |
|---|---|---|---|
| **Cedar** | Buildpacks clássicos + Slug Compiler | Slug executável | Geração padrão para apps tradicionais; suporta buildpacks clássicos, dynos com tamanhos 1x-20x, private/shield spaces |
| **Fir** | Cloud Native Buildpacks (CNB) | Imagem OCI | Geração moderna; dinos com recursos dedicados; disponível apenas em Private Spaces |

A geração é escolhida na criação do app e influencia diretamente:

- O que o build produz (slug vs imagem OCI)
- Quais tamanhos de dyno estão disponíveis
- Quais features de space (private/shield) são permitidas
- A disponibilidade de buildpacks clássicos (Cedar apenas)

### Slug

Em Cedar, o **slug compiler** assemble o output dos buildpacks clássicos em um **slug** — um artefato executável (essencialmente um filesystem compactado com scripts de boot) que o runtime pode extrair e executar em qualquer dyno. Slugs podem ser criados/deployados manualmente via Platform API (`PUT /apps/{app}/slugs`), o que é como `heroku logs:tail` e outros comandos "ad-hoc" operam.

## 2. Build System

### Buildpack Lifecycle (Cedar)

Um buildpack clássico segue um ciclo de vida de três estágios, executado pelo sistema de build:

1. **`detect`** — inspeciona o repositório e retorna a prioridade (número) se o buildpack aplica-se. O sistema de build escolhe o buildpack com a maior prioridade entre os aplicáveis. Isso é a base da **auto-detecção**.
2. **`install`** — instala a linguagem e as dependências declaradas (ex: `npm install` para Node.js, `gem install` para Ruby).
3. **`create`** — compila e cria os assets. O resultado é montado em um "compile" que o slug compiler transforma no slug final.

O slug compiler então:

- Cria um filesystem virtual a partir de todos os builds dos buildpacks
- Gera scripts de boot (o `Procfile` é interpretado aqui)
- Compacta em um artefato `.zip`/tar que o runtime extrai ao subir o dyno

**Auto-detecção**: na deploy (git push), o Heroku inspeciona o repositório e escolhe automaticamente o buildpack. O CLI tem `heroku buildpacks:detect` para ver qual buildpack seria escolhido sem fazer um deploy.

### Cloud Native Buildpacks (CNB)

- Construem uma **imagem OCI** (Open Container Initiative) a partir do código — mesma imagem que roda em qualquer Kubernetes
- Experiência igual à clássica, porém em qualquer plataforma que suporte containers
- Produzem imagem de produção pronta para deploy
- **Todos os apps em geração Fir usam CNB por padrão**; apps em Cedar podem migrar para CNB usando `heroku buildpacks:set --buildpack https://registry.example.com/my-cnb`

### Buildpack Registry

- Registro de buildpacks (oficial + third-party) — o CLI consulta via `@heroku/buildpack-registry`
- Comandos: `heroku buildpacks:list`, `heroku buildpacks:set`, `heroku buildpacks:unset`, `heroku buildpacks:detect`
- O `buildpacks:set` envia `PUT /apps/{app}/buildpacks` (conferir `src/commands/apps/create.ts` — o buildpack é aplicado via PUT)

### Build API (como o CLI acompanha builds)

O build é assíncrono. Após um `git push`, o Platform API cria um Build e o CLI pode:

1. `GET /apps/{app}/builds` — lista builds
2. `GET /apps/{app}/builds/{id}` — status do build (`created`, `started`, `succeeded`, `failed`, `cancelled`)
3. O CLI polls o status até `succeeded`/`failed` (isso é o que `heroku apps:info` e o output de deploy fazem)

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
│         ├─ Cedar: buildpack → slug compiler → slug                      │
│         └─ Fir: CNB → imagem OCI                                         │
│         │                                                                │
│         ▼                                                                │
│  5. Build completo → Release                                             │
│         │                                                                │
│         ▼                                                                │
│  6. Runtime sobe os novos dynos (rollback automático se falhar)          │
│         │                                                                │
│         ▼                                                                │
│  7. HTTP Router: reage o tráfego para os novos dynos                    │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### Release

Cada deploy gera um **release** — um conjunto consistente de:

- **Build** — o artefato que foi construído
- **Config vars** — as variáveis de ambiente ativas naquele momento
- **Formation** — os process types e tamanhos de dyno

O release é imutável e versionado. O CLI tem:

- `heroku releases:info` — lista releases
- `heroku releases:roll-back` — roda o último release (ou um específico)
- `heroku releases:stage` — stage de release para deploy em pipeline

### Rolling Deploy

O deploy é **rolante**: os novos dynos sobem primeiro, recebem o tráfego e os antigos dinos são desligados gradualmente. Se um novo dyno falha ao iniciar (ex: erro de boot), o runtime faz **rollback automático** ao último release estável. Isso é garantido pelo runtime (Common Runtime), não pelo CLI.

## 4. Dynos — Runtime

### Tipos de dyno

| Tipo | Uso |
|---|---|
| **Web dynos** | Executam o app, tratam HTTP, servem respostas. Podem ser escalados (número) e ajustados (size) |
| **Worker dynos** | Background jobs, filas, jobs agendados. Não recebem tráfego HTTP direto |
| **One-off dynos** | Temporários, para tarefas administrativas (migrações, console). Criados via `heroku run` ou API (`POST /apps/{app}/dynos`) |

### Tamanho e recursos (tabela oficial)

**Cedar — Common Runtime** (tabela simplificada):

| Plano | RAM | CPU Share | Compute | $/mês |
|---|---|---|---|---|
| Basic | 0.5 GB | 1x | 1x-4x | $7 |
| Standard-1X | 0.5 GB | 1x | 1x-4x | $25 |
| Standard-2X | 1 GB | 2x | 2x-8x | $50 |
| Performance-M | 2.5 GB | 100% | 12x | $250 |
| Performance-L | 14 GB | 100% | 50x | $500 |
| Performance-XL | 62 GB | 100% | 50x | $750 |
| Performance-2XL | 126 GB | 100% | 100x | $1500 |

**Fir — Private Spaces** (dedicado):

| Família | Plano | RAM | vCPUs | $/mês |
|---|---|---|---|---|
| Classic | dyno-1c-0.5gb | 0.5 GB | 1 | $25 |
| Classic | dyno-2c-1gb | 1 GB | 2 | $50 |
| GP | dyno-1c-4gb | 4 GB | 1 | $80 |
| GP | dyno-2c-8gb | 8 GB | 2 | $160 |
| GP | dyno-4c-16gb | 16 GB | 4 | $320 |
| GP | dyno-8c-32gb | 32 GB | 8 | $640 |
| Compute | dyno-2c-4gb | 4 GB | 2 | $150 |

> **Nota:** os tamanhos "1x-20x" tradicionais do Cedar foram substituídos pelo modelo de planos acima (Eco, Basic, Standard, Performance, Private, Shield). O CLI aceita o tamanho via `heroku ps:scale web=2` ou `heroku dynos:scale`, mas o tamanho efetivo é determinado pelo plano.

### Arquitetura do runtime

- **Common Runtime**: um único dyno manager por região, gerenciando todos os dynos de todos os clientes na região (modelo multitenant). Dinamicamente aloca recursos baseados no "CPU Share" do plano.
- **Private Spaces Runtime**: dyno manager dedicado por space (isolamento físico de recursos). Todos os dynos em Private Spaces têm recursos dedicados.
- Dynos são containers Linux gerenciados pelo Heroku (o usuário não acessa o SO diretamente)
- Escalamento vertical (mudança de size) e horizontal (número de dynos por process type)

### HTTP Router

- Suporta HTTP/1.1 e HTTP/2
- Mecanismo de timeout em rolagem (quando um dyno é substituído, as conexões ativas são finalizadas com graceful shutdown)
- Múltiplas conexões simultâneas por dyno (a porta `PORT` aceita conexões concorrentes)
- Router 2.0 (Common Runtime) com features via Heroku Labs
- O router é o único ponto de entrada HTTP para o app — dinos não expõem portas diretamente

### Config Vars

- Variáveis de ambiente por app/release
- Escopos: app, pipeline (por stage), space
- Endpoints: `/apps/{appId}/config-vars` (GET/PUT), `/pipelines/{id}/stage/{stage}/config-vars`
- CLI: `heroku config:vars`, `heroku config:update`, `heroku config:list`, `heroku config:clear`
- Config vars são **segredas** — nunca logadas; o CLI faz scrubbing em telemetria

## 5. Add-ons

Serviços gerenciados (Postgres, Redis, etc.) conectados a apps:

- **CRUD via API**: `/addons`, `/addons/{id}/configs`, `/addons/{id}/actions`, `/addons/{id}/attachments`
- **CLI**: `heroku addons:list`, `heroku addons:configure`, `heroku addons:destroy`
- **Config vars do add-on**: injetadas automaticamente no app (ex: `DATABASE_URL` para Postgres)
- **Add-on actions**: operações específicas do serviço (ex: reset, promote para primary)
- **Add-on attachments**: vinculam um add-on a um app específico (para multi-app)

## 6. Pipelines

Fluxo de deploy com estágios (production, staging, etc.). A pipeline é um conceito de **CI/CD** que o Heroku oferece nativamente:

- **CRUD**: `/pipelines`, `/pipelines/{id}`
- **Coupling**: `/pipelines/{id}/pipeline-couplings` (vincula apps a estágios)
- **Config vars por stage**: `/pipelines/{id}/stage/{stage}/config-vars`
- **Promotions**: `/pipelines/{id}/pipeline-promotions` (mover release de um stage para outro)
- **Transfer**: `/pipeline-transfers` (transferir pipeline entre contas)
- **CLI**: `heroku pipelines:create`, `heroku pipelines:add-app`, `heroku pipelines:remove-app`, `heroku pipelines:config-vars`
- O pipeline é gerenciado pelo serviço **Kolkrabbi** (`kolkrabbi.heroku.com`) — o CLI consulta endpoints do Kolkrabbi diretamente para operações como `getPipeline` e `updatePipelineRepository`

## 7. CI (Test Runs)

O Heroku CI executa testes em uma infraestrutura de build:

- **Test Runs**: `/test-runs` (POST/GET/PATCH) — cada run tem um número sequencial, commit SHA, branch, mensagem
- **Test Nodes**: `/test-runs/{id}/test-nodes` — os nodos que executaram os testes
- **Header CI**: `application/vnd.heroku+json; version=3.ci`
- **CLI**: `heroku ci:test-runs:list`, `heroku ci:test-nodes`, `heroku ci:run`, `heroku ci:last`, `heroku ci:info`
- **Fluxo de `heroku ci:run`**:
  1. Verifica se está em um repositório git (`gitService.inGitRepo()`)
  2. Lê o commit HEAD (`gitService.readCommit('HEAD')`)
  3. Cria um source blob (`createSourceBlob(commit.ref, this)` — compõe o tarball do repositório)
  4. Pega o pipeline (`getPipeline(flags, this.heroku)`)
  5. `POST /test-runs` com o commit, source blob URL e pipeline ID
  6. **WebSocket**: conecta em `wss://particleboard.heroku.com/socket` (ou `HEROKU_CI_WEBSOCKET_URL`) para streamar o status do test run em tempo real
  7. Status states: `building`, `running`, `errored`, `failed`, `succeeded`, `cancelled`
  8. Exibe progresso e exit code

## 8. Auth/Identity

### OAuth 2.0

- **Token endpoint**: `cli-auth.heroku.com` (tokens, authorize, callback)
- **Fluxo**: o CLI abre o navegador → usuário faz login → o navegador redireciona para `cli-auth.heroku.com/callback` → o CLI captura o token
- **Token tipo**: bearer token (`Authorization: Bearer <token>`)
- **Armazenamento**: credential store do SO (macOS Keychain, Windows Credential Manager, Linux keyring ou arquivo `~/.heroku/credentials`)
- **Expiração**: tokens expiram; o CLI suporta `--expires-in` para controlar a validade

### SAML SSO

- Via `sso.heroku.com/saml` (empresas)
- O usuário faz login via provider SAML corporativo
- O CLI abre o navegador para o login SSO e captura o token resultante

### Git Credentials

- O Heroku Git (`git.heroku.com`) usa o mesmo token de auth do app
- O credential helper do CLI (`heroku git:credentials`) injeta o token como `password` com `username=heroku`
- O helper só responde para `https://git.heroku.com` — para outros hosts, retorna nada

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

### Convenções da API

- **Versionamento**: todos os endpoints aceitam um header de versionamento:
  - `V3_HEADER = 'application/vnd.heroku+json; version=3'`
  - `SDK_HEADER = 'application/vnd.heroku+json; version=3.sdk'`
  - `FILTERS_HEADER = V3 + '.filters'` (para endpoints com filtros)
  - `PIPELINES_HEADER = V3 + '.pipelines'`
  - `CI_HEADER = V3 + '.ci'`
- **Paginação**: `?page=N` e `?per_page=N` (ou `?limit`/`?offset` em alguns endpoints)
- **ETags**: endpoints de GET retornam `ETag` para cache condicional
- **Status codes**: 200 (ok), 201 (criado), 204 (sem corpo), 404 (não encontrado), 409 (conflito), 422 (validação)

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

## 11. Spaces e Networking

### Spaces

- Um **space** é um grupo de apps com isolamento de rede e recursos dedicados
- Tipos: **Private Space** (isolamento físico de recursos), **Shield Space** (segurança adicional)
- Endpoints: `/spaces`, `/spaces/{id}`, `/spaces/{id}/access`
- CLI: `heroku spaces:*`
- Em Fir, todos os dinos são dedicados e disponíveis apenas em Private Spaces

### Networking

- **NAT**: os apps dentro de um space podem se comunicar via DNS privado (ex: `app1.space1.example.com`)
- **Space Network Address Translation (SNAT)**: permite apps em um space acessarem outros apps em um space diferente
- **Peering**: conecta dois spaces para que apps se comunicuem diretamente
- **Inbound Ruleset**: controla quais apps/ports podem receber tráfego de fora

## 12. Observações sobre a arquitetura interna

- A Platform API é o **único ponto de entrada** do CLI para gerenciar a plataforma (via `api.heroku.com`)
- O Git é separado (`git.heroku.com`) — não passa pela API
- Os builds são assíncronos — o CLI polls o status do build via API
- Os logs são streamados via **Server-Sent Events** (endpoint `/apps/{id}/logs`)
- O `eventsource` (dependência do CLI) é usado para esse streaming
- O CI usa **WebSocket** (`ws` + `phoenix`) para streamar status de test runs em tempo real
- O Heroku possui um sistema de **features/flags** (`heroku features:*`, `heroku labs:*`) que controla o acesso a recursos experimentais
