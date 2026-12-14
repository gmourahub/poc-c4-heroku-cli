# 18. Container Build (`heroku container`) e Docker — `src/lib/container/` + `src/commands/container/`

Documentação de engenharia reversa do grupo de comandos **container** do Heroku CLI (v11.15.0): como o CLI descobre Dockerfiles, agrupa jobs por process type, faz build local, empurra imagens para o Heroku Container Registry e executa o release via Platform API.

Leitura direta do código fonte (`/home/hermes/heroku-cli`, branch `main`, tag `v11.15.0`).

> **Nota de escopo:** este doc cobre apenas o que ainda não está em outros docs. A visão geral de `DockerHelper.buildImage`/`chooseJobs` e a lista de comandos já aparecem em `docs/05-onboarding.md` (seção 9, "Containers (Docker)"). O papel da plataforma (gerações Cedar/Fir, CNB, Build System) está em `docs/02-platform-architecture.md`. O padrão geral de comandos oclif está em `docs/01-cli-architecture.md`.
>
> **Confiência:** as afirmações citando `src/lib/container/` e `src/commands/container/` são **Verificado no código local**. Comportamentos que dependem de pacotes externos (`@heroku-cli/command`, `@heroku-cli/schema`, `@heroku/heroku-cli-util`, `@heroku/http-call`, `@oclif/core`) são **Médio (pacote externo não no checkout)**.

---

## 1. Visão C4

### 1.1 Context

O grupo `container` permite a um app ser um **app de container**: as imagens Docker são construídas localmente, empurradas para o registro do Heroku e liberadas via API. O CLI orquestra quatro superfícies:

| Contexto | Papel |
|---|---|
| **Docker (local)** | Binário `docker` no sistema do desenvolvedor — build, push, pull, run, login. O CLI só faz `child_process.spawn` dele; não há driver Docker embutido. |
| **Heroku Container Registry** (`registry.${vars.host}`, tipicamente `registry.heroku.com`) | Registro de imagens OCI; auth via Basic com o token Heroku do usuário (`this.heroku.auth`). |
| **Platform API** (`api.heroku.com`) | `PATCH /apps/{app}/formation` (release e remoção de process types) e `GET /apps/{app}/releases` (status + stream de saída). |
| **Inquirer / Oclif** | Prompt interativo quando há múltiplos Dockerfiles para o mesmo process type; parsing de flags/args. |

### 1.2 Containers

```
heroku CLI (este repositório)
  ├── docker (binário local, opcional no host)
  ├── registry.heroku.com   (container registry)
  └── api.heroku.com        (Platform API — formation/releases)
```

### 1.3 Components

```
src/commands/container/    (7 comandos)
  ├── login.ts             — login no Heroku Container Registry
  ├── logout.ts            — logout do Heroku Container Registry
  ├── pull.ts              — puxa imagem de um process type do registry
  ├── push.ts              — build local + push do(s) Dockerfile(s)
  ├── release.ts           — release das imagens pushadas (formation PATCH + stream)
  ├── rm.ts                — remove process type do app (formation PATCH)
  └── run.ts               — roda a imagem localmente (docker run)

src/lib/container/         (4 arquivos de suporte)
  ├── docker-helper.ts     — classe DockerHelper (build/push/pull/run/login via docker)
  ├── helpers.ts           — ensureContainerStack (gate de stack)
  ├── streamer.ts          — stream HTTP com retry em 404 (logs de release)
  └── debug.ts             — namespace debug 'heroku-container-registry'
```

### 1.4 Code (arquivos)

| Camada | Arquivo | Linhas |
|---|---|---|
| `src/lib/container/` | `docker-helper.ts` | 246 |
| `src/lib/container/` | `helpers.ts` | 29 |
| `src/lib/container/` | `streamer.ts` | 29 |
| `src/lib/container/` | `debug.ts` | 3 |
| `src/commands/container/` | `login.ts` | 63 |
| `src/commands/container/` | `logout.ts` | 40 |
| `src/commands/container/` | `pull.ts` | 49 |
| `src/commands/container/` | `push.ts` | 126 |
| `src/commands/container/` | `release.ts` | 113 |
| `src/commands/container/` | `rm.ts` | 44 |
| `src/commands/container/` | `run.ts` | 77 |

---

## 2. Modelo de build de container

### 2.1 Fluxo geral

```
Dockerfiles locais ──▶ docker build ──▶ docker push ──▶ registry.heroku.com
                                                            │
container:release  ──▶ PATCH /apps/{app}/formation ──▶ Platform API ──▶ novo release
                                                            │
                              (se pending + output_stream_url) ──▶ streamer (stream de logs)
```

O build é **sempre local**: o CLI não chama o Build System da Heroku. A imagem é construída com o binário `docker` local, empurrada para o registro, e o release é apenas um `PATCH /apps/{app}/formation` com o ID da imagem (digest). Isso é diferente de apps CNB clássicos, cujo build é feito pela plataforma (ver docs/02-platform-architecture.md, seções "Build System" e "Gerações").

Todos os comandos, exceto `login`/`logout`, fazem primeiro `GET /apps/{app}` e chamam `ensureContainerStack` — só apps cuja stack é `container` aceitam o comando (ver §2.6).

### 2.2 Descoberta de Dockerfiles e jobs (`docker-helper.ts`)

**Regex de descoberta** (L10):

```ts
// src/lib/container/docker-helper.ts:10
const DOCKERFILE_REGEX = /\bDockerfile(.+\w*)?$/
```

**`getDockerfiles(rootdir, recursive)`** (L151-161) — usa `glob.sync` com `nodir: true`:

- Recursivo: match `./**/Dockerfile?(.)*`, depois filtra por `/Dockerfile\.[\w]+$/` (só `Dockerfile.<sufixo>`, **não** `Dockerfile` puro).
- Não recursivo: match `Dockerfile*`, filtra por `/Dockerfile$/` (só `Dockerfile` puro).
- Retorna caminhos absolutos via `Path.join(rootdir, file)`.

**`getJobs(resourceRoot, dockerfiles)`** (L163-190) — converte cada Dockerfile em um `DockerJob`:

```ts
// src/lib/container/docker-helper.ts:166-175
const match = dockerfile.match(DOCKERFILE_REGEX)
if (match) {
  const proc = (match[1] || '.standard').slice(1)
  jobs.push({
    depth: Path.normalize(dockerfile).split(Path.sep).length,
    dockerfile,
    name: proc,
    postfix: Path.basename(dockerfile) === 'Dockerfile' ? 0 : 1,
    resource: `${resourceRoot}/${proc}`,
  })
}
```

- O `Dockerfile` puro vira process type **`standard`** (`match[1]` undefined → `'.standard'` → `slice(1)` → `'standard'`).
- `Dockerfile.web` vira `web`; `Dockerfile.worker` vira `worker`.
- `depth` = profundidade do caminho (número de segmentos) — usada para preferir Dockerfiles mais próximos da raiz.
- `postfix` = `0` para `Dockerfile` puro, `1` para `Dockerfile.<sufixo>` — usado para preferir `Dockerfile` sobre `Dockerfile.web` no mesmo diretório.
- `resource` = nome da imagem: `${resourceRoot}/${proc}` (em `container:push`, `resourceRoot` é `registry.${vars.host}/${app}` — `push.ts:54`).

Sort e agrupamento (L180-187):

```ts
// src/lib/container/docker-helper.ts:180-187
jobs.sort((a, b) => a.depth - b.depth || a.postfix - b.postfix)
// prefer closer Dockerfiles, then prefer Dockerfile over Dockerfile.web
const groupedJobs: GroupedDockerJobs = {}
for (const job of jobs) {
  groupedJobs[job.name] = groupedJobs[job.name] || [] as DockerJob[]
  groupedJobs[job.name].push(job)
}
```

O resultado é um `GroupedDockerJobs` — mapa `{[processType]: DockerJob[]}` (tipos em L17-23 e L25-27).

**`filterByProcessType(jobs, processTypes)`** (L142-149) — devolve somente os grupos dos process types pedidos (valores ausentes passam como `undefined` e são tratados em `chooseJobs`).

**`chooseJobs(jobs)`** (L65-97) — escolhe um Dockerfile por process type:

- Grupo `undefined` → `ux.warn(`Dockerfile.${processType} not found`)` e continua (L71-74).
- Mais de um Dockerfile no grupo → prompt interativo `inquirer` tipo `list` com as dockerfiles como choices (L76-85):
  ```ts
  // src/lib/container/docker-helper.ts:77-84
  const prompt = [{
    choices: group.map(j => j.dockerfile),
    message: `Found multiple Dockerfiles with process type ${processType}. Please choose one to build and push `,
    name: processType,
    type: 'list',
  }] as inquirer.QuestionCollection
  ```
- Único → selecionado diretamente (L90-92).

### 2.3 `DockerHelper.cmd` — o shell-out ao Docker (L99-140)

Todo comando Docker do CLI passa por `cmd(cmd, args, options)`:

```ts
// src/lib/container/docker-helper.ts:102-106
const stdio = [
  options.input ? 'pipe' : process.stdin,
  options.output ? 'pipe' : process.stdout,
  process.stderr,
] as Child.StdioOptions
```

- `CmdOptions` (L12-15): `input?: string` (escreve em `child.stdin` via `child.stdin.end(options.input)` — L111-113) e `output?: boolean` (captura stdout em vez de herdar o `process.stdout`).
- `Child.spawn(cmd, args, {stdio})` (L109) — o `docker` é resolvido pelo `PATH` do sistema; se não existir, `err.code === 'ENOENT'` com `err.path === 'docker'` gera:
  ```ts
  // src/lib/container/docker-helper.ts:124-126
  reject(new Error(`Cannot find docker, please ensure docker is installed.
          If you need help installing docker, visit https://docs.docker.com/install/#supported-platforms`))
  ```
- No `exit`: se houver `signal` ou `code` não-zero → `reject(new Error(signal || code?.toString()))` (L133-135); senão resolve com o stdout capturado (L135-138).
- Em `--verbose`, cada spawn é logado via `debug(cmd, args)` (L100), namespace `heroku-container-registry` (`debug.ts:2`).

**Implicação:** erros de build/push aparecem como `docker build exited with <code>` — o erro do `docker` não é parseado; só o código/sinal é propagado (`push.ts:81`, `run.ts:74`).

### 2.4 `buildImage` — build local (L39-63)

```ts
// src/lib/container/docker-helper.ts:41-44
const args = ['build', '-f', dockerfile, '-t', resource]
if (arch === 'arm64' || arch === 'aarch64') args.push('--platform', 'linux/amd64')
```

- `cwd` = `path` (flag `--context-path`) ou `Path.dirname(dockerfile)` (L40) — por padrão o build usa o diretório do Dockerfile como contexto.
- `--platform linux/amd64` quando o host é ARM (`arm64`/`aarch64`, ex.: Mac M1/M2) — para permitir empurrar builds de Mac ARM para o registry do Heroku.
- `--no-cache` se `noCache` (L46).
- Se `this.version() >= [24, 0, 0]`: `--provenance false --sbom false` (L50-52) — o comentário no código diz: *"newer docker versions support attestations and software bill of materials, so we want to disable them to save time/space. Heroku's container registry doesn't support pushing them right now"*.
- `--build-arg` por elemento de `buildArgs` (skip se vazio) (L54-58).
- O `cwd` vai como último argumento (L60) e o resultado do `docker build` é retornado via `this.cmd('docker', args)` (L62).

### 2.5 `pushImage` / `pullImage` / `runImage` / `version`

**`pushImage(resource, arch)`** (L197-206): `docker push <resource>`; `--platform linux/amd64` em ARM — com o mesmo motivo: *"Heroku's container registry doesn't support pushing multi-arch images so we need to push the expected arch"* (L202).

**`pullImage(resource)`** (L192-195): `docker pull <resource>`.

**`runImage(resource, command, port)`** (L208-220):

```ts
// src/lib/container/docker-helper.ts:209-218
const args: string[] = [
  'run',
  '--user',
  os.userInfo().uid.toString(),
  '-e',
  `PORT=${port}`,
  '-it',
  resource,
  command,
]
```

- Roda como o uid do usuário local (`--user`), injeção de `PORT` e terminal interativo (`-it`).

**`version()`** (L222-227): roda `docker version -f '{{.Client.Version}}'` com `{output: true}` e retorna `[major, minor]` (parseInt, `|| 0` para garantir 2 componentes) — usado em `buildImage` para a decisão de `--provenance/--sbom` e em `login.ts` para o modo de auth.

**Detalhe histórico:** as linhas L230-246 contêm um bloco comentado exportando instância padrão e funções standalone (`cmd`, `version`, `pullImage`, ...) — remanescente de um refator de funções de módulo para a classe `DockerHelper` (L38). Nenhum comando usa as funções comentadas.

### 2.6 `ensureContainerStack` — gate de stack (`helpers.ts`)

```ts
// src/lib/container/helpers.ts:15-28
export function ensureContainerStack(app: Heroku.App, cmd: string): void {
  const buildStack = app.build_stack?.name
  const appStack = app.stack?.name
  const allowedStack = 'container'

  if (buildStack !== allowedStack && appStack !== allowedStack) {
    let message = 'This command is for Docker apps only.'
    if (['push', 'release'].includes(cmd)) {
      message += ` Switch stacks by running ${color.code('heroku stack:set container')}. Or, to deploy ${color.app(app.name ?? '')} with ${color.name(appStack ?? '')}, run ${color.code('git push heroku main')} instead.`
    }

    ux.error(message, {exit: 1})
  }
}
```

- Aceita se **`app.build_stack.name`** ou **`app.stack.name`** for `'container'`.
- Para `push` e `release`, acrescenta a dica de como trocar de stack (`heroku stack:set container`) ou fazer deploy via `git push heroku main`.
- `ux.error(..., {exit: 1})` encerra o processo com exit 1.
- Observação: o `stackLabelMap` (L5-7, `{cnb: 'Cloud Native Buildpack'}`) é definido neste arquivo **mas nunca usado** — rastro de uma tentativa de mostrar rótulos de stack.

> **Médio (pacote externo não no checkout):** `app.build_stack`/`app.stack` vêm do tipo `Heroku.App` de `@heroku-cli/schema`; o campo `stack` no endpoint `GET /apps/{app}` é servido pela Platform API.

---

## 3. Comandos (`src/commands/container/`)

### 3.1 `container:login` (`login.ts`)

- Descrição: *log in to Heroku Container Registry*. Flag: `--verbose/-v` (ativa o debug, `debug.enabled = true`).
- `registry = \`registry.${vars.host}\`` e `password = this.heroku.auth` (token Heroku do usuário — **Médio: `this.heroku.auth` vem de `@heroku-cli/command`**).
- Sem token → `throw new Error('not logged in')` (L55).
- **Dupla estratégia de auth por versão do Docker** (`dockerLogin`, L15-23):
  - Docker ≥ 17.7 (`major > 17 || (major === 17 && minor >= 7)`) → `dockerLoginStdin` (L35-43): `docker login --username=_ --password-stdin registry` com a senha escrita em stdin (`cmd('docker', args, {input: password})`).
  - Docker < 17.7 → `dockerLoginArgv` (L25-33): `docker login --username=_ --password=${password} registry` — a senha vai no **argv** (visível no processo listável).
- Falha → `ux.error('Login failed with: ...', {exit: 1})` (L57-61).

### 3.2 `container:logout` (`logout.ts`)

- `docker logout registry.${vars.host}` (L15-22).
- Erro → `ux.error('Error: docker logout exited with: ...')` (sem `exit: 1` — comportamento distinto de `login`).

### 3.3 `container:push` (`push.ts`) — build + push

Descrição: *builds, then pushes Docker images to deploy your Heroku app*. Flags:

| Flag | Tipo | Papel |
|---|---|---|
| `app` | required | nome do app |
| `arg` | string | variáveis de build (`--arg ENV=live,HTTPS=on`), split por vírgula (`push.ts:61`) |
| `context-path` | string | caminho do build context (default: diretório do Dockerfile) |
| `no-cache` | boolean | `--no-cache` no `docker build` |
| `recursive` | boolean `-R` | busca `Dockerfile.<process>` em subdiretórios |
| `remote` | — | `flags.remote()` (`@heroku-cli/command`) |
| `verbose` | boolean `-v` | debug |

Fluxo (`run()`, L33-100):

1. **Validação** (L41-47): sem process types **e** sem `--recursive` → erro; mais de 1 process type sem `--recursive` → erro. Ou seja, em modo não-recursivo há **exatamente um** process type.
2. `GET /apps/${app}` + `ensureContainerStack(appBody, 'push')` (L49-50).
3. Descoberta: `getDockerfiles(process.cwd(), recursive)` → `getJobs(\`${registry}/${app}\`, dockerfiles)` → `selectJobs(possibleJobs, processTypes, recursive)` (L53-55).
4. `jobs.length === 0` → `ux.error('No images to push', {exit: 1})` (L57-59).
5. **Build** (L63-82): por job, header `Building ${job.name} (${job.dockerfile})` e `dockerHelper.buildImage({arch: this.config.arch, buildArgs, dockerfile, noCache, path: contextPath, resource: job.resource})`. `this.config.arch` vem de `@heroku-cli/command` (**Médio**). Erro → `ux.error(`docker build exited with ${error}`, {exit: 1})`.
6. **Push** (L84-99): por job, `pushImage(job.resource, this.config.arch)`; sucesso → *"Your image(s) have been successfully pushed. You can now release them with the 'container:release' command."* (L96).

**`selectJobs`** (L102-125) — a lógica de escolha:

- Sem jobs → `[]`.
- **Recursivo** (`--recursive`): `filterByProcessType(jobs, processTypes)` se houve process types (senão todos os grupos) + `chooseJobs` (prompt se houver múltiplos).
- **Não recursivo**: usa **apenas** o grupo `standard` (o `Dockerfile` puro) e **renomeia** o resource: `resource.replace(/standard$/, processTypes[0])` (L117-118). Então `heroku container:push web` constrói o `Dockerfile` local como `registry.${vars.host}/${app}/web`.

### 3.4 `container:pull` (`pull.ts`)

- Exige pelo menos um process type (L30-32). `GET /apps/${app}` + `ensureContainerStack(appBody, 'pull')` (L34-35).
- Por cada process type: `tag = \`${registry}/${app}/${process}\`` e `pullImage(tag)` (L43-47).
- **Observação:** o código não faz parsing de tag — `heroku container:pull web:latest` produz o tag `registry.${vars.host}/${app}/web:latest` diretamente (o argv entra inteiro no tag). O exemplo documentado (L14) depende desse comportamento por acidente de concatenação.

### 3.5 `container:release` (`release.ts`) — release via API

Descrição: *Releases previously pushed Docker images to your Heroku app*. Exige process type(s) (L35-37). Fluxo:

1. `GET /apps/${app}` + `ensureContainerStack(appBody, 'release')` (L43-44).
2. **Resolução da imagem no registry** (L47-78): para cada process type, faz `GET /v2/${app}/${process}/manifests/latest` **no host `registry.${vars.host}`** (não na API principal) com:
   ```ts
   // src/commands/container/release.ts:50-59
   headers: {
     Accept: 'application/vnd.docker.distribution.manifest.v2+json',
     Authorization: `Basic ${Buffer.from(this.heroku.auth).toString('base64')}`,
   },
   hostname: `registry.${vars.host}`,
   ```
   (`this.heroku.auth` — **Médio**).
3. Extrai o ID da imagem pelo `schemaVersion` (L62-73):
   - `schemaVersion === 1` → `JSON.parse(imageResp.history[0].v1Compatibility).id`
   - `schemaVersion === 2` → `imageResp.config.digest`
   - (outros valores → `imageID` permanece `undefined` — ver §6).
4. `updateData.push({docker_image: imageID, type: process})` (L75-77).
5. **Antes/depois dos releases** (L80-91): `GET /apps/${app}/releases` com `Range: 'version ..; max=1, order=desc'` (`partial: true`) para capturar o release atual; `ux.action.start('Releasing images ... to ...')`; `PATCH /apps/${app}/formation` com `body: {updates: updateData}` e header:
   ```ts
   // src/commands/container/release.ts:87-89
   Accept: 'application/vnd.heroku+json; version=3.docker-releases',
   ```
6. **Streaming do release** (L98-111): compara o novo release com o antigo; se o release está `pending` e tem `output_stream_url` → `ux.stdout('Running release command...')` e:
   ```ts
   // src/commands/container/release.ts:106
   await streamer(release.output_stream_url, process.stdout)
   ```
   depois `GET /apps/{app}/releases/{release.id}` e, se `status === 'failed'` → `ux.error('Error: release command failed', {exit: 1})` (L108-110).

### 3.6 `container:rm` (`rm.ts`)

- Exige process type(s) (L26-28). `GET /apps/${app}` + `ensureContainerStack(appBody, 'rm')` (L30-31).
- Por process type: `PATCH /apps/${app}/formation/{process}` com `body: {docker_image: null}` e o mesmo header `version=3.docker-releases` (L33-41) — remove o container do app (destrói o process type).

### 3.7 `container:run` (`run.ts`) — execução local

Descrição: *builds, then runs the docker image locally*. Flags: `app` (required), `port` (integer, `-p`, **default 5000**), `remote`, `verbose`.

Fluxo:

1. `GET /apps/${app}` + `ensureContainerStack(appBody, 'run')` (L40-41).
2. `processType = argv.shift()`; `command = argv.join(' ')` — os args restantes tornam o comando a ser executado dentro do container (L43-44).
3. **Descoberta não recursiva**: `getDockerfiles(process.cwd(), false)` + `getJobs(...)`; usa **apenas** `possibleJobs.standard` (o `Dockerfile` puro) com renomeação `standard` → process type (L47-57).
4. `jobs.length === 0` → `ux.error('No images to run')` (L59-61).
5. `runImage(job.resource, command, port)` (L72) — i.e. `docker run --user <uid> -e PORT=<port> -it <resource> <command>`; erro → `ux.error('docker run exited with ...')` (L73-75).

> **Observação:** o comando **não builda e não puxa** a imagem — apenas executa a imagem localmente. A descrição (`"builds, then runs"`) e os exemplos (copiados de `pull`, L13-15) são inconsistentes com o código — ver §6.

---

## 4. O `streamer` — streaming de logs com retry (`streamer.ts`)

O `streamer` é o único consumidor de `@heroku/http-call` nesta área:

```ts
// src/lib/container/streamer.ts:3-25
async function call(url: string, out: NodeJS.WriteStream, retries: number) {
  const maxRetries = 30
  try {
    const {response} = await HTTP.stream(url)
    response.on('data', (d: string) => {
      out.write(d)
    })
    return await new Promise((resolve, reject) => {
      response.on('error', reject)
      response.on('end', resolve)
    })
  } catch (error: any) {
    if (error.statusCode === 404 && retries <= maxRetries) {
      return new Promise((resolve, reject) => {
        setTimeout(() => {
          call(url, out, retries + 1).then(resolve, reject)
        }, 1000)
      })
    }

    throw error
  }
}

// src/lib/container/streamer.ts:27-29
export const streamer = function (url: string, out: NodeJS.WriteStream) {
  return call(url, out, 0)
}
```

**Lógica de retry (precisa):**

1. `HTTP.stream(url)` abre um stream HTTP (SSE/stream de bytes) e os dados são escritos em `out` (`process.stdout` na chamada do `release.ts:106`).
2. **Só** erros com `statusCode === 404` são retrados; qualquer outro erro é rethrowado imediatamente (L14-23).
3. Condição de retry: `retries <= maxRetries` com `maxRetries = 30` e `retries` iniciando em `0` (L15, L28). Isso produz **até 31 retries** e **até 32 tentativas** de stream:
   - `call(url, out, 0)` falha com 404 → 0 ≤ 30 → retry com `retries = 1`
   - ...
   - `call(url, out, 30)` falha com 404 → 30 ≤ 30 → retry com `retries = 31`
   - `call(url, out, 31)` falha com 404 → 31 ≤ 30 é falso → `throw error`
4. Cada retry é aguardado via `setTimeout(..., 1000)` — **1 segundo de delay** entre tentativas (L16-19). Tempo máximo de espera: ~31s.
5. O retry é **recursivo** (`call(url, out, retries + 1).then(resolve, reject)`) — não há limite de stack em risco real (até 31 níveis), mas o desenho é recursivo.

**Por que 404?** O stream de saída do release (`release.output_stream_url`) só existe depois que a plataforma começa a gerar a saída do release; um 404 inicial é esperado até o stream estar pronto. O streamer espera o endpoint existir antes de começar a escrever (ver §6 para o efeito de "attemptos" em 404 contínuos).

> **Médio (pacote externo não no checkout):** `HTTP.stream` vem de `@heroku/http-call`; o comportamento exato de `stream` (SSE, chunking, headers) não é verificável neste clone.

**Uso único:** `release.ts:106` — `streamer(release.output_stream_url, process.stdout)`.

---

## 5. Mapa de endpoints HTTP e comandos Docker

### 5.1 Platform API (`api.heroku.com`)

| Método | Endpoint | Comando | Linhas |
|---|---|---|---|
| GET | `/apps/{app}` | pull, push, release, rm, run | ex.: `pull.ts:34` |
| PATCH | `/apps/{app}/formation` (`body: {updates: [{docker_image, type}]}`) | `release` | `release.ts:86-90` |
| PATCH | `/apps/{app}/formation/{process}` (`body: {docker_image: null}`) | `rm` | `rm.ts:35-40` |
| GET | `/apps/{app}/releases` (`Range: version ..; max=1, order=desc`) | `release` | `release.ts:80-82`, `93-95` |
| GET | `/apps/{app}/releases/{id}` | `release` | `release.ts:107` |

Header específico para release de containers: `Accept: application/vnd.heroku+json; version=3.docker-releases` (`release.ts:88`, `rm.ts:38`).

### 5.2 Heroku Container Registry (`registry.${vars.host}`)

| Método | Endpoint | Comando | Linhas |
|---|---|---|---|
| GET | `/v2/{app}/{process}/manifests/latest` (`Accept: application/vnd.docker.distribution.manifest.v2+json`, Basic auth) | `release` | `release.ts:50-59` |
| (Docker CLI) | `docker login` / `docker logout` | `login` / `logout` | `login.ts:26-42`, `logout.ts:16-21` |
| (Docker CLI) | `docker pull {registry}/{app}/{process}` | `pull` | `pull.ts:44-46` |
| (Docker CLI) | `docker build -f ... -t {registry}/{app}/{proc} ...` | `push` | `docker-helper.ts:41-60` |
| (Docker CLI) | `docker push {registry}/{app}/{proc}` | `push` | `docker-helper.ts:197-205` |
| (Docker CLI) | `docker run --user <uid> -e PORT=<port> -it {resource} <cmd>` | `run` | `docker-helper.ts:209-218` |

### 5.3 CNB — relação com o container build

O grupo `container` **não invoca o Build System do Heroku nem CNB diretamente**: o build é `docker build` local a partir de um Dockerfile. A interação com CNB é indireta:

- O gate `ensureContainerStack` (`helpers.ts:15-28`) aceita apps com `build_stack === 'container'` ou `stack === 'container'` — o mesmo stack que os apps construídos com Dockerfiles.
- `stackLabelMap` em `helpers.ts:5-7` mapeia `cnb → 'Cloud Native Buildpack'`, mas está **sem uso** no código.
- Apps CNB na plataforma (geração Fir, imagem OCI) são documentados em docs/02-platform-architecture.md; o fluxo de deploy deles via `git push heroku main` é o caminho alternativo sugerido por `ensureContainerStack` para apps que não são de container.
- Para apps CNB, a geração do buildpack CNB pode ser set via `heroku buildpacks:set` (docs/02-platform-architecture.md, "Buildpack Registry") — fora do escopo deste doc.

---

## 6. Riscos, observações e inconsistências

1. **Off-by-one no retry do streamer**: `maxRetries = 30` e a condição `retries <= maxRetries` permitem **31 retries** (32 tentativas), não 30. Se a intenção era 30, a condição deveria ser `retries < maxRetries`. O tempo máximo de espera é ~31s.

2. **`container:run` não builda nem puxa**: a descrição diz *"builds, then runs the docker image locally"* e os exemplos são copiados de `pull` (`run.ts:11-16`), mas o código apenas roda `docker run` contra a imagem local (`run.ts:72`). Se a imagem não existe localmente, o usuário verá um erro do docker sem sugestão de `container:pull`.

3. **`push.ts` (modo não-recursivo) só usa `Dockerfile` puro**: em modo não-recursivo, apenas o grupo `standard` é considerado e renomeado para o process type pedido (`push.ts:116-121`). Para `Dockerfile.web`/`Dockerfile.worker` é obrigatório `--recursive`. Isso é consistente com os exemplos, mas pode surpreender quem tem `Dockerfile.web` e roda `heroku container:push web` sem `--recursive` — vai construir o `Dockerfile` (se existir) como `web`, ou falhar com "No images to push".

4. **`container:pull` não faz parsing de tag**: `web:latest` é concatenado diretamente no tag (`pull.ts:43-44`). Funciona por acaso de formato; `web:v1.0.0` funcionaria, mas não há validação.

5. **`release.ts`: `imageID` pode ser `undefined`**: se `schemaVersion` for diferente de 1 ou 2, `imageID` nunca é atribuído (L60-73) e o PATCH do formation seria enviado com `docker_image: undefined`. Sem validação explícita.

6. **`login.ts` em Docker < 17.7**: a senha vai no argv (`--password=${password}`), visível na lista de processos (`login.ts:25-33`). O caminho stdin (`--password-stdin`) só é usado em Docker ≥ 17.7 — hoje esse branch é praticamente morto.

7. **`stackLabelMap` definido mas não usado** (`helpers.ts:5-7`) — código morto.

8. **`logout.ts` não propaga exit code**: o catch em `logout.ts:35-38` chama `ux.error` sem `{exit: 1}`, ao contrário de `login.ts:60` — o comportamento de erro é inconsistente entre os dois.

9. **Erros do Docker não são parseados**: `cmd()` resolve/rejeita com o código de saída bruto (`docker-helper.ts:133-135`); o texto de erro do docker vai direto ao stderr e a mensagem do CLI é `docker build exited with <code>` (`push.ts:81`). Diagnostics de build falham são opacos ao usuário.

10. **`runImage` usa `-it` (terminal interativo)**: em contextos sem TTY (scripting), o `docker run -it` pode falhar. `run.ts` não oferece modo `--detach`/não-interativo.

11. **Dependências externas não verificáveis neste checkout** (**Médio**): `@heroku-cli/command` (`Command`, `flags`, `vars.host`, `this.heroku.auth`, `this.config.arch`), `@heroku-cli/schema` (`Heroku.App`, `Heroku.Release`, `Heroku.Release`), `@heroku/heroku-cli-util` (`color`, `hux`), `@heroku/http-call` (`HTTP.stream`), `@oclif/core` (`ux`). Comportamentos como o valor exato de `vars.host` (tipicamente `heroku.com`) e o mecanismo de auth `this.heroku.auth` são assumidos a partir do uso no código.

---

## 7. Referências cruzadas

- `docs/02-platform-architecture.md` — gerações Cedar/Fir, CNB, Build System, Buildpack Registry (contexto do que o container build **não** faz).
- `docs/05-onboarding.md` — seção 9 "Containers (Docker)" (visão resumida de `DockerHelper.buildImage`/`chooseJobs`).
- `docs/01-cli-architecture.md` — padrão de comandos oclif (`Command`, `flags`, `run()`, `this.parse`).
- `docs/03-key-flows.md` — fluxos principais do CLI (contexto de como `container:release` se encaixa).
- `docs/09-config-secrets.md` — gestão de tokens/credenciais (contexto de `this.heroku.auth` no login ao registry).
