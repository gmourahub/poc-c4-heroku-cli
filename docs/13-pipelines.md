# 13. Pipelines — Arquitetura e Detalhe de Código

Documentação C4 (Context / Container / Component / Code) do grupo de comandos **pipelines** do Heroku CLI (v11.15.0), aprofundando `src/lib/pipelines/` (8 arquivos + `setup/` com 9) e `src/commands/pipelines/` (14).

Leitura direta do código fonte (`/home/hermes/heroku-cli`, branch `main`, tag `v11.15.0`).

---

## 1. Visão C4

### 1.1 Context

O pipeline é o mecanismo de promoção de apps entre estágios (development → review → staging → production) dentro da Heroku. O CLI é a camada que orquestra três superfícies externas:

| Contexto | Papel |
|---|---|
| **Desenvolvedor** | Cria, conecta, adiciona apps, promove, difa pipelines via CLI. |
| **API Heroku** (`api.heroku.com`) | Ciclo de vida de pipelines e couplings (apps × stage), setups de apps, releases. |
| **Kolkrabbi** (`kolkrabbi.heroku.com`) | Integração GitHub: linkagem de repositórios a pipelines/apps, token GitHub do usuário. |
| **GitHub API** (`api.github.com`) | Diffs entre commits (comparação de estágios) e metadados de repositório. |
| **Dashboard** (`dashboard.heroku.com`) | Abertura em navegador (comando `pipelines:open`). |

**Modelo de dados central:**

- **Pipeline** — nome + owner (user ou team) + generation (`cedar`/`fir`).
- **Coupling** — associa um app a um pipeline com um stage (`development`, `review`, `staging`, `production`).
- **App setup** — fluxo assíncrono de criação de apps em um pipeline (`/app-setups/{buildId}`), usado por `pipelines:setup`.

### 1.2 Containers

```
heroku CLI (este repositório)
  ├── api.heroku.com        (endpoints de pipeline/coupling)
  ├── kolkrabbi.heroku.com  (GitHub integration)
  └── api.github.com        (diffs, repos)
```

### 1.3 Components

```
src/commands/pipelines/   (14 comandos)
  ├── index.ts            — lista pipelines
  ├── create.ts           — cria pipeline + primeiro coupling
  ├── add.ts              — adiciona app a pipeline
  ├── connect.ts          — conecta repo GitHub a pipeline
  ├── setup.ts            — setup completo (cria apps dos estágios)
  ├── destroy.ts          — destrói pipeline
  ├── rename.ts           — renomeia pipeline
  ├── transfer.ts         — transfere pipeline para outro owner
  ├── info.ts             — lista apps do pipeline
  ├── open.ts             — abre pipeline no dashboard
  ├── diff.ts             — compara release de um app com o estágio downstream
  ├── promote.ts          — promove apps entre estágios
  ├── update.ts           — atualiza stage de um app no pipeline
  └── remove.ts           — remove app do pipeline

src/lib/pipelines/        (8 + setup/ 9)
  ├── disambiguate.ts     — resolve nome/uuid de pipeline
  ├── github-api.ts       — cliente GitHub API
  ├── infer.ts            — infere stage pelo nome do app
  ├── key-by.ts           — helper keyBy
  ├── kolkrabbi-api.ts    — cliente Kolkrabbi API
  ├── ownership.ts        — lógica de ownership/warnings
  ├── render-pipeline.ts  — renderização do pipeline
  ├── stages.ts           — definição dos stages e regex de inferência
  └── setup/              — 9 helpers para pipelines:setup / pipelines:connect
```

### 1.4 Code (arquivos)

| Camada | Arquivos | Linhas |
|---|---|---|
| `src/lib/pipelines/` | 8 arquivos | ~350 |
| `src/lib/pipelines/setup/` | 9 arquivos | ~1.900 |
| `src/commands/pipelines/` | 14 arquivos | ~1.300 |
| `src/lib/api.ts` (funções de pipeline) | 1 arquivo (trecho) | ~145 |

---

## 2. Arquitetura: três superfícies externas e o fluxo de promoção

### 2.1 As três superfícies

1. **API Heroku** — ciclo de vida de pipelines e couplings. Todas as chamadas HTTP estão em `src/lib/api.ts` (linhas 1–145).
2. **Kolkrabbi** — API interna da Heroku para integração GitHub. Cliente em `src/lib/pipelines/kolkrabbi-api.ts`.
3. **GitHub API** — diffs de commits (`/repos/{name}/compare/{a}...{b}`) e metadados de repositório. Cliente em `src/lib/pipelines/github-api.ts`.

### 2.2 Stages e ordem de promoção

Os stages são definidos em `src/lib/pipelines/stages.ts` (23 linhas):

```ts
// src/lib/pipelines/stages.ts:2-13
export const INFERRABLE_STAGES = [
  {inferRegex: /-(dev|development|uat|tst|test|qa)$/, name: 'development'},
  {inferRegex: /-(stg|staging)$/, name: 'staging'},
  {inferRegex: /-(prd|prod|production|admin|demo)$/, name: 'production'},
]
```

```ts
// src/lib/pipelines/stages.ts:16-17
export const INFERRABLE_STAGE_NAMES = INFERRABLE_STAGES.map(stage => stage.name)
export const STAGE_NAMES = ['review'].concat(INFERRABLE_STAGE_NAMES)
```

- `'review'` é incluído no `STAGE_NAMES`, mas **não** é inferível pelo nome do app.
- A ordem de promoção é fixa em dois lugares:
  - `src/commands/pipelines/promote.ts:24`:
    ```ts
    const PROMOTION_ORDER = ['development', 'staging', 'production']
    ```
  - `src/commands/pipelines/diff.ts:25`:
    ```ts
    const PROMOTION_ORDER = ['development', 'staging', 'production']
    ```

### 2.3 Inferência de stage

`src/lib/pipelines/infer.ts` (11 linhas) inspeciona o nome do app para sugerir o stage:

```ts
// src/lib/pipelines/infer.ts:4
const inferredStage = stages.find(stage => stage.inferRegex.test(app))
```

```ts
// src/lib/pipelines/infer.ts:7
return [app.replace(inferredStage.inferRegex, ''), inferredStage.name]
```

```ts
// src/lib/pipelines/infer.ts:10
return [app, 'production']
```

Se nenhum regex casar, o fallback é `'production'` e o nome do app fica intacto.

### 2.4 Disambiguação de pipeline

`src/lib/pipelines/disambiguate.ts` (52 linhas) resolve um argumento que pode ser UUID ou nome:

```ts
// src/lib/pipelines/disambiguate.ts:30
if (uuidValidate(pipelineIDOrName)) {
```

```ts
// src/lib/pipelines/disambiguate.ts:31-32
const {body: pipeline} = await getPipeline(this.heroku, pipelineIDOrName)
return pipeline
```

```ts
// src/lib/pipelines/disambiguate.ts:34
const {body: pipelines} = await findPipelineByName(this.heroku, pipelineIDOrName)
```

```ts
// src/lib/pipelines/disambiguate.ts:22
throw new Error('Pipeline not found')
```

```ts
// src/lib/pipelines/disambiguate.ts:24
pipeline = pipelines[0]
```

```ts
// src/lib/pipelines/disambiguate.ts:36-45
type: 'list',
message: `Which ${pipelineIDOrName} pipeline?`,
choices: pipelines.map(x => ({name: new Date(x.created_at!).toString(), value: x})),
// ...
return answers.pipeline
// ...
reject(new Errors.CLIError('Must pick a pipeline'))
```

Comportamento:
- 0 pipelines → throws `'Pipeline not found'`
- 1 pipeline → retorna o único
- N > 1 → prompt interativo (inquirer) listando as datas de criação

### 2.5 Fluxo: criação → conexão → setup → promoção → diff

```
pipelines:create  ──►  POST /pipelines + POST /pipeline-couplings
      │
      ▼
pipelines:connect ──►  GET GitHub token (Kolkrabbi) + POST /pipelines/{id}/repository
      │
      ▼
pipelines:setup ──►  cria apps nos estágios (app-setups), aguarda via polling
      │
      ▼
pipelines:promote ──►  PATCH /pipeline-couplings/{id} (muda stage)
      │
      ▼
pipelines:diff ────►  GET releases + GitHub compare → tabela de commits
```

---

## 3. Detalhe por arquivo do `src/lib/pipelines/`

### 3.1 `disambiguate.ts` (52 linhas)

Resolvo um argumento de pipeline (UUID ou nome) em um objeto `Heroku.Pipeline`. Usado por `add.ts`, `destroy.ts`, `info.ts`, `open.ts`.

- Linha 30: `uuidValidate(pipelineIDOrName)` decide o caminho.
- Linha 31-32: `getPipeline(this.heroku, pipelineIDOrName)` para UUID.
- Linha 34: `findPipelineByName(this.heroku, pipelineIDOrName)` para nome.
- Linha 22: throws `'Pipeline not found'` se nenhum resultado.
- Linha 24: retorna `pipelines[0]` se único.
- Linha 36-45: prompt inquirer `list` com `message: 'Which ${pipelineIDOrName} pipeline?'` e choices mapeados por `new Date(x.created_at!).toString()`.
- Linha 43: resolve via `answers.pipeline`.
- Linha 45: `reject(new Errors.CLIError('Must pick a pipeline'))` se o usuário não escolher.

### 3.2 `github-api.ts` (26 linhas)

Cliente simples da GitHub API usando `HTTP.get` de `@heroku/http-call`.

```ts
// src/lib/pipelines/github-api.ts:2
const GITHUB_API = 'https://api.github.com'
```

```ts
// src/lib/pipelines/github-api.ts:8-9
getRepo(name: string) {
  return this.request(`/repos/${name}`).then(res => res.body)
}
```

```ts
// src/lib/pipelines/github-api.ts:86-93
request(url: string, options: any = {}) {
  ...
  headers['Authorization'] = `Token ${this.token}`
  headers['User-Agent'] = this.version
  return HTTP.get(GITHUB_API + url, options)
}
```

### 3.3 `infer.ts` (11 linhas)

Infere o stage pelo nome do app (ver seção 2.3). Retorna `[nomeBase, stage]`.

### 3.4 `key-by.ts` (9 linhas)

Helper funcional `keyBy(list, propertyOrCb)` — usado em `promote.ts` para indexar apps por nome.

### 3.5 `kolkrabbi-api.ts` (75 linhas)

Cliente da API Kolkrabbi (integração GitHub). Endpoints:

```ts
// src/lib/pipelines/kolkrabbi-api.ts:5
const KOLKRAKKI = 'https://kolkrabbi.heroku.com'
```

| Método | Endpoint | Uso |
|---|---|---|
| `createPipelineRepository` | `POST /pipelines/{id}/repository` | `connect.ts:61` |
| `getPipelineRepository` | `GET /pipelines/{id}/repository` | — |
| `getAccount` | `GET /account` | `diff.ts:134` (token GitHub) |
| `getAppLink` | `GET /apps/{id}/github` | `diff.ts:38` |
| `getGitHubToken` | (via `setup/get-github-token.ts`) | `connect.ts:49` |

### 3.6 `ownership.ts` (37 linhas)

Lógica de ownership: verifica se os apps de um pipeline pertencem ao mesmo owner e gera warnings. Usado em `render-pipeline.ts` e `info.ts`.

### 3.7 `render-pipeline.ts` (81 linhas)

Renderiza a lista de apps de um pipeline no terminal, agrupados por stage. Recebe:

```ts
// src/lib/pipelines/render-pipeline.ts (assinatura)
export default async function renderPipeline(
  heroku: Heroku,
  pipeline: Heroku.Pipeline,
  pipelineApps: PipelineApp[],
  opts: {showOwnerWarning?: boolean; withOwners?: boolean}
)
```

Usado por `info.ts:40` e `connect.ts` (via `showOwnerWarning`/`withOwners`).

### 3.8 `stages.ts` (23 linhas)

Definição dos stages (ver seção 2.2). Exporta:

```ts
// src/lib/pipelines/stages.ts:19-22
export const inferrableStageNames = INFERRABLE_STAGES.map(stage => stage.name)
export const inferrableStages = INFERRABLE_STAGES
export const names = STAGE_NAMES
```

### 3.9 `setup/` (9 arquivos)

Helpers para `pipelines:setup` e `pipelines:connect`:

| Arquivo | Linhas | Função |
|---|---|---|
| `create-apps.ts` | 1325 | Cria apps nos estágios do pipeline |
| `get-ci-settings.ts` | 439 | Obtém configurações de CI |
| `get-github-token.ts` | 205 | Obtém token GitHub via Kolkrabbi |
| `get-name-and-repo.ts` | 1219 | Pede nome de pipeline + repo |
| `get-repo.ts` | 258 | Busca repo no GitHub API |
| `get-settings.ts` | 1158 | Obtem settings do app |
| `poll-app-setups.ts` | 870 | Pula (polling) os app-setups até concluir |
| `setup-pipeline.ts` | 450 | Orquestra o setup completo |
| `validate.ts` | 1139 | Valida nome/repo (função `nameAndRepo`) |

---

## 4. Detalhe dos 14 comandos de `src/commands/pipelines/`

### 4.1 `index.ts` (29 linhas) — `heroku pipelines`

```ts
// src/commands/pipelines/index.ts:16-18
async run() {
  const {flags} = await this.parse(Pipelines)
  const {body: pipelines} = await this.heroku.get<Heroku.Pipeline[]>('/pipelines')
```

- Sem args. Flag `--json` para saída JSON.
- GET `/pipelines` (sem header especial — endpoint genérico).
- Renderiza nomes via `hux.styledHeader('My Pipelines')` e `ux.stdout(color.pipeline(pipeline.name || ''))`.

### 4.2 `create.ts` (106 linhas) — `heroku pipelines:create`

```ts
// src/commands/pipelines/create.ts:19-47
export default class Create extends Command {
  static args = {
    name: Args.string({
      description: 'name of pipeline (defaults to basename of the app)',
      required: false,
    }),
  }
```

- Flags: `app` (required), `remote`, `stage` (`-s`), `team`.
- Linha 58: `const guesses = infer(app)` — infere nome e stage.
- Linha 61-70: se `args.name` não dado, pergunta via inquirer (input) com default `guesses[0]`.
- Linha 75-82: se `stage` não dado, pergunta via inquirer (list) com default `guesses[1]`.
- Linha 87: `teamName ? await getTeam(this.heroku, teamName) : await getAccountInfo(this.heroku)` — resolve owner.
- Linha 93-95: aplica respostas do inquirer.
- Linha 98: `const generation = await getGenerationByAppId(app, this.heroku)` — obtém geração do app.
- Linha 99: `createPipeline(this.heroku, name, owner, generation)` — POST `/pipelines`.
- Linha 103: `createCoupling(this.heroku, pipeline, app, stage)` — POST `/pipeline-couplings`.

### 4.3 `add.ts` (67 linhas) — `heroku pipelines:add`

```ts
// src/commands/pipelines/add.ts:13-34
export default class PipelinesAdd extends Command {
  static args = {
    pipeline: Args.string({
      description: 'name of pipeline',
      required: true,
    }),
  }
  static flags = {
    app: flags.app({required: true}),
    remote: flags.remote(),
    stage: flags.string({
      char: 's',
      completion: StageCompletion,
      description: 'stage of first app in pipeline',
    }),
  }
```

- Linha 46: `const pipeline: Heroku.Pipeline = await disambiguate(this.heroku, args.pipeline)`.
- Linha 43: `const guesses = infer(app)`.
- Linha 48-58: se `flags.stage` dado, usa; senão, pergunta via inquirer (list) com `choices: stageNames` e `default: guesses[1]`.
- Linha 64: `await createCoupling(this.heroku, pipeline, app, stage)`.

### 4.4 `connect.ts` (64 linhas) — `heroku pipelines:connect`

```ts
// src/commands/pipelines/connect.ts:13-31
export default class Connect extends Command {
  static args = {
    name: Args.string({
      description: 'name of pipeline',
      required: true,
    }),
  }
  static flags = {
    repo: flags.string({
      char: 'r',
      description: 'the GitHub repository to connect to',
      name: 'repo',
      required: true,
    }),
  }
```

- Linha 41: `const errors = nameAndRepo({repo: flags.repo})` — valida formato.
- Linha 43-46: se erros, `this.error(errors.join(', '))` e return.
- Linha 48: `const kolkrabbi = new KolkrabbiAPI(this.config.userAgent, () => this.heroku.auth)`.
- Linha 49: `const github = new GitHubAPI(this.config.userAgent, await getGitHubToken(kolkrabbi))`.
- Linha 54: `const {name: pipelineName, repo: repoName} = await getNameAndRepo(combinedInputs)`.
- Linha 56: `const repo = await getRepo(github, repoName)` — GET `/repos/{name}` no GitHub.
- Linha 58: `const pipeline = await getPipeline(this.heroku, pipelineName)` — resolve pipeline.
- Linha 61: `await kolkrabbi.createPipelineRepository(pipeline.body.id, repo.id)` — POST `/pipelines/{id}/repository`.

### 4.5 `setup.ts` (4175 bytes) — `heroku pipelines:setup`

Orquestra o setup completo de um pipeline: cria apps nos estágios, conecta repos, configura apps. Usa os helpers de `setup/` (`setup-pipeline.ts`, `create-apps.ts`, `poll-app-setups.ts`, etc.).

### 4.6 `destroy.ts` (29 linhas) — `heroku pipelines:destroy`

```ts
// src/commands/pipelines/destroy.ts:21-28
async run() {
  const {args} = await this.parse(PipelinesDestroy)
  const pipeline: Heroku.Pipeline = await disambiguate(this.heroku, args.pipeline)
  ux.action.start(`Destroying ${color.pipeline(pipeline.name!)} pipeline`)
  await destroyPipeline(this.heroku, pipeline.name, pipeline.id)
  ux.action.stop()
}
```

- DELETE `/pipelines/{pipelineId}` com body `{name}`.

### 4.7 `rename.ts` (1274 bytes) — `heroku pipelines:rename`

Renomeia um pipeline. Usa `disambiguate` + `updatePipeline` (PATCH `/pipelines/{id}`).

### 4.8 `transfer.ts` (2700 bytes) — `heroku pipelines:transfer`

Transfere a ownership de um pipeline para outro usuário/eqipe. Usa `createPipelineTransfer` (POST `/pipeline-transfers`) + `destroyPipeline` + `createPipeline`.

### 4.9 `info.ts` (46 linhas) — `heroku pipelines:info`

```ts
// src/commands/pipelines/info.ts:10-29
export default class PipelinesInfo extends Command {
  static args = {
    pipeline: Args.string({
      description: 'pipeline to show list of apps for',
      required: true,
    }),
  }
  static flags = {
    json: flags.boolean({description: 'output in json format'}),
    'with-owners': flags.boolean({
      description: 'shows owner of every app',
      hidden: true,
    }),
  }
```

- Linha 33: `const pipeline: Heroku.Pipeline = await disambiguate(this.heroku, args.pipeline)`.
- Linha 34: `const pipelineApps = await listPipelineApps(this.heroku, pipeline.id!)`.
- Linha 36-38: se `--json`, `hux.styledJSON({pipeline, apps: pipelineApps})`.
- Linha 40-43: senão, `await renderPipeline(this.heroku, pipeline, pipelineApps, {showOwnerWarning: true, withOwners: flags['with-owners']})`.

### 4.10 `open.ts` (24 linhas) — `heroku pipelines:open`

```ts
// src/commands/pipelines/open.ts:16-23
async run() {
  const {args} = await this.parse(Open)
  const pipeline: Heroku.Pipeline = await disambiguate(this.heroku, args.pipeline)
  const url = `https://dashboard.heroku.com/pipelines/${pipeline.id}`
  ux.stdout(`Opening ${color.info(url)}...`)
  await open(url)
}
```

- Abre o pipeline no dashboard Heroku.

### 4.11 `diff.ts` (198 linhas) — `heroku pipelines:diff`

O maior arquivo dos comandos de pipeline. Compara o release mais recente de um app com os apps downstream (próximo stage na ordem de promoção).

**Fluxo:**

1. Linha 78: `({body: coupling} = await getCoupling(this.heroku, targetAppName))` — obtém o coupling do app.
2. Linha 84: `const {body: pipeline} = await getPipeline(this.heroku, coupling.pipeline!.id!)`.
3. Linha 89-91: `const allApps = await listPipelineApps(this.heroku, coupling!.pipeline!.id!)`.
4. Linha 93: `const sourceStage = coupling.stage`.
5. Linha 95-97: se não tem stage, `ux.error('Unable to diff ${targetAppName}')`.
6. Linha 99: `const downstreamStage = PROMOTION_ORDER[PROMOTION_ORDER.indexOf(sourceStage) + 1]`.
7. Linha 100-102: se não tem downstream stage ou sourceStage não está em `PROMOTION_ORDER`, error.
8. Linha 104: `const downstreamApps = allApps.filter(app => app.pipelineCoupling.stage === downstreamStage)`.
9. Linha 111-116: monta lista de `AppInfo` para target + downstream.
110. Linha 119: `const appInfo = await Promise.all(appInfoPromises)`.

**`getAppInfo` (linha 36-69):**

- Linha 38-39: `const githubApp = await this.kolkrabbi.getAppLink(appId).catch(() => ({hash: null, name: appName, repo: null}))`.
- Linha 47: `const {body: releases} = await getReleases(this.heroku, appId)`.
- Linha 48: `const release = releases.find(r => r.status === 'succeeded')`.
- Linha 53-57: se generation `cedar`, busca slug: `this.heroku.get<Slug>(`/apps/${appId}/slugs/${release.slug.id}`)` → `commit = slug.commit!`.
- Linha 58-63: se generation `fir`, busca OCI image: `this.heroku.get<Array<OciImage>>(`/apps/${appId}/oci-images/${release.oci_image.id}`)` → `commit = ociImages[0]?.commit`.

**`diff` (linha 143-198):**

- Linha 148: se `downstreamApp.repo !== targetApp.repo`, skip com mensagem.
- Linha 156: se `downstreamApp.hash === targetApp.hash`, mensagem "up to date".
- Linha 162: `const path = `${targetApp.repo}/compare/${downstreamApp.hash}...${targetApp.hash}``.
- Linha 163-167: headers `{authorization: 'token ' + githubToken, 'Content-Type': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'}`.
- Linha 162-173: `const {body: githubDiff} = await HTTP.get<GitHubDiff>(`https://api.github.com/repos/${path}`, {headers})`.
- Linha 176: `hux.styledHeader(`${color.app(targetApp.name)} is ahead of ${color.app(downstreamApp.name)} by ${githubDiff.ahead_by} commit...`)`.
- Linha 178-183: mapeia commits para tabela (sha, date, author, message) e renderiza via `hux.table`.

### 4.12 `promote.ts` (260 linhas) — `heroku pipelines:promote`

Promove apps entre estágios.

```ts
// src/commands/pipelines/promote.ts:24
const PROMOTION_ORDER = ['development', 'staging', 'production']
```

- Args: `pipeline` (required), flags: `app` (required), `remote`, `to` (comma-separated stages).
- Linha 24: `PROMOTION_ORDER` — ordem fixa de promoção.
- Usam `getCoupling`, `listPipelineApps`, `keyBy`, `node-fetch`, `node:stream`, `promisify`.
- `public static sleep` — utilitário para sleep assíncrono.
- Lógica: para cada app, encontra o coupling atual, calcula o stage destino (`to` flag ou próximo na ordem), e faz `PATCH /pipeline-couplings/{id}` com `{stage}`.

### 4.13 `update.ts` (34 linhas) — `heroku pipelines:update`

```ts
// src/commands/pipelines/update.ts (assinatura)
export default class PipelinesUpdate extends Command {
  static flags = {
    app: flags.app({required: true}),
    remote: flags.remote(),
    stage: flags.string({
      char: 's',
      required: true,
    }),
  }
```

- Linha 34: `updateCoupling(this.heroku, app, stage)` — PATCH `/pipeline-couplings/{id}`.

### 4.14 `remove.ts` (674 bytes) — `heroku pipelines:remove`

Remove um app de um pipeline. Usa `removeCoupling` (getCoupling + DELETE `/pipeline-couplings/{id}`).

---

## 5. Endpoints e hosts

### 5.1 API Heroku (`api.heroku.com`)

| Função (api.ts) | Método | Endpoint | Headers |
|---|---|---|---|
| `createPipeline` (28) | POST | `/pipelines` | `PIPELINES_HEADER` |
| `createPipelineTransfer` (36) | POST | `/pipeline-transfers` | — |
| `destroyPipeline` (46) | DELETE | `/pipelines/{pipelineId}` | `PIPELINES_HEADER` |
| `findPipelineByName` (54) | GET | `/pipelines?eq[name]=${idOrName}` | `PIPELINES_HEADER` |
| `getCoupling` (61) | GET | `/apps/{app}/pipeline-couplings` | `SDK_HEADER` |
| `getPipeline` (67) | GET | `/pipelines/{id}` | `PIPELINES_HEADER` |
| `updatePipeline` (74) | PATCH | `/pipelines/{id}` | `PIPELINES_HEADER` |
| `getTeam` (80) | GET | `/teams/{teamId}` | — |
| `getAccountInfo` (92) | GET | `/users/{id}` | — |
| `getAppFilter` (84) | POST | `/filters/apps` | `FILTERS_HEADER` + `Range` |
| `getAppSetup` (96) | GET | `/app-setups/{buildId}` | — |
| `listCouplings` (100) | GET | `/pipelines/{pipelineId}/pipeline-couplings` | `SDK_HEADER` |
| `listPipelineApps` (111) | — | listCouplings + getAppFilter | — |
| `patchCoupling` (121) | PATCH | `/pipeline-couplings/{id}` | — |
| `removeCoupling` (125) | — | getCoupling + deleteCoupling | — |
| `updateCoupling` (130) | — | getCoupling + patchCoupling | — |
| `createCoupling` (24) | POST | `/pipeline-couplings` | — |
| `deleteCoupling` (42) | DELETE | `/pipeline-couplings/{id}` | — |
| `getReleases` (135) | GET | `/apps/{appId}/releases` | `SDK_HEADER` + `Range` |
| `getPipelineConfigVars` (142) | GET | `/pipelines/{pipelineID}/stage/test/config-vars` | `PIPELINES_HEADER` |

**Headers definidos em `src/lib/api.ts`:**

```ts
// src/lib/api.ts:1-6 (aproximado)
export const V3_HEADER = 'application/vnd.heroku+json; version=3'
export const SDK_HEADER = 'application/vnd.heroku+json; version=3.sdk'
export const FILTERS_HEADER = `${V3_HEADER}.filters`
export const PIPELINES_HEADER = `${V3_HEADER}.pipelines`
export const CI_HEADER = `${V3_HEADER}.ci`
```

### 5.2 Kolkrabbi (`kolkrabbi.heroku.com`)

| Método | Endpoint | Uso |
|---|---|---|
| POST | `/pipelines/{id}/repository` | `connect.ts:61` — linka repo a pipeline |
| GET | `/pipelines/{id}/repository` | — |
| GET | `/account` | `diff.ts:134` — token GitHub |
| GET | `/apps/{id}/github` | `diff.ts:38` — link de GitHub do app |
| POST | `/account/github/token` | `setup/get-github-token.ts` — obtém token |

### 5.3 GitHub API (`api.github.com`)

| Método | Endpoint | Uso |
|---|---|---|
| GET | `/repos/{name}` | `github-api.ts:8-9` — `getRepo` |
| GET | `/repos/{repo}/compare/{a}...{b}` | `diff.ts:162-173` — diff de commits |

---

## 6. Riscos e observações

1. **Duplidade de `PROMOTION_ORDER`**: definido separadamente em `promote.ts:24` e `diff.ts:25`. Se a ordem mudar, os dois lugares precisam ser atualizados. Não há fonte única.

2. **`infer.ts` fallback para `'production'`**: se o nome do app não casar com nenhum regex, o app é assumido como production. Isso pode levar a um coupling errada se o usuário esquecer de passar `-s`.

3. **`diff.ts` depende de `githubDiff.ahead_by`**: se a GitHub API mudar o formato da resposta de compare, o `diff` quebrará.

4. **`setup/` é extenso (~1.900 linhas)**: orquestra criação de apps, polling de app-setups, configurações de CI e GitHub. É a área mais complexa do grupo de pipelines, com muitos arquivos interdependentes.

5. **`transfer.ts` destrói e recria**: a transferência de pipeline faz `POST /pipeline-transfers`, `DELETE /pipelines/{id}` e `POST /pipelines` — não é uma operação atômica. Se falhar no meio, o pipeline pode ficar em estado inconsistente.

6. **`getReleases` usa `Range: 'version ..; order=desc'`**: o endpoint `/apps/{appId}/releases` com `Range` é uma API interna da Heroku, não um endpoint público documentado.

7. **`kolkrabbi-api.ts` é interno**: a API Kolkrabbi não é documentada publicamente. O cliente no CLI é a única referência.
