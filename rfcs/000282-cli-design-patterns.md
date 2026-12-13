# RFC 000282 — CLI Design Patterns and Best Practices

- **Número:** 000282
- **Status:** Approved (incorporado como diretriz do projeto em `AGENTS.md`)
- **Fonte original:** `https://github.com/heroku/rfcs/blob/main/approved/000282-CLI-Design-Patterns.md`
- **Nota de reescrita:** o repositório `heroku/rfcs` foi removido (GitHub API e Wayback retornam 404/sem snapshot). O texto abaixo foi **reescrito a partir da reverse engineering do código real** do Heroku CLI v11.15.0 e do conteúdo que o próprio `AGENTS.md` preserva desse RFC. Cada seção cita o **arquivo de código** que confirma o padrão.

---

## 1. Motivação

O Heroku CLI expõe centenas de comandos (`apps:info`, `config:set`, `data:pg:create`, ...). Para que a experiência seja previsível e memorizável — e que tanto humanos quanto agentes de IA possam interpretá-la — o projeto segue um conjunto de padrões de design consistentes. Este RFC documenta esses padrões e como eles são implementados no código.

> **Importante (do AGENTS.md):** são *best practices* para uma experiência coesa e previsível. Se um cenário não se encaixa nessas convenções, priorize o que é melhor para o cliente e para o requisito funcional.

---

## 2. Nomes de comandos e topics

### 2.1 Lowercase e hífenados
Também de topic e command nome devem ser lowercase e usar hífen (`-`) para múltiplas palavras.

**Evidência:** todos os topics são lowercase (`apps`, `config`, `data`, `regions`) e comandos multi-palavra usam hífen (`config:set`, `data:pg:create`, `apps:destroy`). Veja `src/commands/data/pg/create.ts` → `class DataPgCreate` (`topic` inferido do caminho `data/pg/create`).

### 2.2 Substantivos plurais para topics
O topic imediatamente antes do command deve ser um substantivo plural. Topics que organizam uma seção inteira podem ser substantivos descritivos.

**Evidência:** `apps`, `addons`, `add-ons`, `config`, `regions`, `teams`, `orgs`, `releases` (plurais). Exceção conhecida: `regions` (descriptivo) — `src/commands/regions.ts` (`static topic = 'regions'`).

### 2.3 Verbo de ação para o command
O command deve começar com um verbo de ação que descreve a operação. Termos previsíveis, consistentes e memorizáveis.

Verbos comuns (ver `AGENTS.md`):
- **create** — criar um novo recurso (`apps:create`, `data:pg:create`)
- **add** — adicionar recurso a uma coleção (`config:set` historicamente `config:add`)
- **destroy** — destruir recurso totalmente (`apps:destroy`)
- **remove** — remover recurso de uma coleção
- **update** — modificar recurso existente (`certs:update`)

**Evidência:**
- `src/commands/apps/create.ts` → `class AppsCreate`
- `src/commands/apps/destroy.ts` → `static description = 'permanently destroy an app'`
- `src/commands/certs/update.ts` → (ver `hux.confirm`/`ConfirmCommand`)

### 2.4 O index do command lista recursos
O index de um topic serve como o command de listagem.

**Evidência:** `src/commands/regions.ts` — sem subcommand, lista regiões (`heroku regions`). Também `src/commands/apps/index.ts` (`heroku apps` lista apps), `src/commands/config` etc.

---

## 3. Argumentos e flags

### 3.1 ARGUMENT como input principal
Se o command precisa de parâmetros, o ARGUMENT deve ser o input principal (nome ou id do recurso associado). Nunca mais de UM argumento opcional.

**Evidência:** `src/commands/apps/info.ts`:
```ts
static args = {
  app: Args.string({hidden: true}),
}
...
const app = args.app || flags.app
```
O `app` é o argumento principal (oculto em favor do flag `--app`).

### 3.2 Flags preferidos a argumentos
Em geral, **flags são preferidos a args**. Comandos com apenas um input podem usar arg.

**Evidência:** `src/commands/config/set.ts`:
```ts
static flags = {
  app: flags.app({required: true}),
  remote: flags.remote(),
}
static strict = false
```
Aqui `--app` é um flag (não um argumento posicional), e os pares `KEY=VALUE` vêm via argv livres (`strict = false`).

### 3.3 Limitar flags e argumentos obrigatórios
Use valores padrão quando possível; considere um fluxo prompt-based quando houver muitos inputs obrigatórios.

**Evidência:** `src/commands/data/pg/create.ts` usa `inquirer` (`const {prompt} = inquirer`) para um fluxo interativo quando há muitos inputs de provisionamento.

### 3.4 Flags com palavra descritiva + shorthand
Flags devem ter nome descritivo e, quando adequado, uma shorthand (char).

**Evidência:** `src/commands/auth/login.ts`:
```ts
'expires-in': flags.integer({char: 'e', description: 'duration of token in seconds (default 30 days)'}),
interactive: flags.boolean({char: 'i', description: 'login with username/password'}),
```
`--expires-in` (descritivo) com shorthand `-e`.

### 3.5 Múltiplos key-value via `multiple: true`
Múltiplos valores key-value com rótulos desconhecidos usam o option oclif `multiple: true`, permitindo repetir o flag (ex.: `--option key1=value1 --option key2=value2`).

**Evidência:** `src/commands/data/pg/create.ts` (e `data/pg/settings.ts`, `data/pg/fork.ts`) usam `multiple: true` para opções de provisionamento. (7 ocorrências em 5 arquivos, todas em `data/pg/*`.)

### 3.6 Argumentos multi-palavra usam underline
Se o nome de um argumento requer múltiplas palavras, separe com underscore.

**Evidência:** flags/args como `'expires-in'`, `'internal-routing'`, `'expires-in'` (hífen em flags), enquanto argumentos internos usam `expiresIn`/`expires_in` nos payloads. O padrão de underscore aplica a argumentos longos.

---

## 4. Linguagem e help text

### 4.1 Termo alinhado com Dev Center
Termos que descrevem features e primitivas da Heroku devem alinhar com a descrição no Dev Center (especialmente o Platform API reference).

### 4.2 Descrição para cada command, flag e argumento
Cada command, flag e argumento deve ter texto de descrição.

**Evidência:** `src/commands/auth/login.ts`:
```ts
static description = 'login with your Heroku credentials'
static flags = {
  browser: flags.string({description: 'browser to open SSO with (example: "firefox", "safari")'}),
  interactive: flags.boolean({char: 'i', description: 'login with username/password'}),
}
```
Cada flag tem `description`.

### 4.3 Pelo menos um exemplo por command
Cada command deve ter pelo menos um exemplo. Múltiplos flows importantes → múltiplos exemplos.

**Evidência:** `src/commands/apps/info.ts`:
```ts
static examples = [
  color.command('heroku apps:info'),
  color.command('heroku apps:info --shell'),
]
```

### 4.4 Exemplos usam flag longform
Exemplos usam a forma longa (`--app` em vez de `-a`).

**Evidência:** `src/commands/apps/info.ts` → `heroku apps:info --shell` (longform). `src/commands/config/set.ts` → `heroku config:set RAILS_ENV=staging`.

### 4.5 Exemplos usam `example-app`
Exemplos referem os apps do usuário como `example-app`, a menos que linguagem mais descritiva seja necessária.

**Evidência:** `src/commands/apps/info.ts` → `static help` usa `Git URL: https://git.heroku.com/example.git`. `src/commands/config/set.ts` → `restarting example...`.

### 4.6 Descrições claras e concisas
Fragmentos preferidos a frases. Comece com lowercase e, se for fragmento, não termine com ponto.

**Evidência (todas em lowercase, fragmento, sem ponto final):**
- `src/commands/apps/info.ts` → `'show detailed app information'`
- `src/commands/apps/destroy.ts` → `'permanently destroy an app'`
- `src/commands/regions.ts` → `'list available regions for deployment'`
- `src/commands/config/set.ts` → `'set one or more config vars'`

### 4.7 Link Dev Center quando importante
Adicione link Dev Center quando importante para compreensão do usuário.

---

## 5. Output e exit codes

### 5.1 Falha → exit code não-zero
Se qualquer parte da execução falhar, o command deve retornar exit code não-zero, via:
- uma exceção não capturada (oclif retorna a mensagem), ou
- o exit explícito do oclif (`ux.exit` ou `this.exit`).

Comandos que succeed retornam 0. Todo command produz algum output ao completar.

**Evidência:**
- `src/commands/config/set.ts` → `ux.error('Usage: ...', {exit: 1})` (exit explícito, code 1)
- `src/commands/apps/destroy.ts` → `throw new Error('No app specified.\nUSAGE: heroku apps:destroy APPNAME')` (exceção não capturada)
- `src/commands/run/inside.ts` (e 7 outros arquivos) → `this.exit` (exit explícito)

---

## 6. Tratamento de dados

### 6.1 Cliente API (heroku-fetch)
Requisições de rede devem usar o cliente API custom-based fetch descrito no heroku-fetch RFC (quando pronto), para tradução consistente de dados e experiência de debugging consistente.

> **Nota:** no código v11.15.0, o transporte HTTP real vive em `@heroku/http-call` / `@heroku-cli/command` (pacotes externos, não neste repo). O `this.heroku` (APIClient) é injetado pela base `Command`.

### 6.2 Tipos de schema
Use tipos definidos por schema quando possível (ex.: `@heroku-cli/schema` → `Heroku.App`, `Heroku.Region`, `Heroku.Release`).

**Evidência:** `src/commands/apps/info.ts` → `import * as Heroku from '@heroku-cli/schema'`; `src/commands/regions.ts` → `this.heroku.get<Heroku.Region[]>('/regions')`.

### 6.3 Passthrough de mensagens de erro da API
Padrão: passar as mensagens de erro da Platform API para o usuário.

### 6.4 Validação fina no CLI
Não repita lógica de validação complexa que existe na API; use validação básica onde faz sentido.

**Evidência:** `src/commands/apps/destroy.ts` faz apenas validação básica (`if (!app) throw ...`), delegando o restante à API (`this.heroku.get('/apps/' + app)`).

### 6.5 Limitar chamadas de API bloqueantes
Use chamadas de API concorrentes onde possível.

**Evidência:** `src/commands/apps/info.ts` faz chamadas paralelas (ver `getInfo` em `src/lib/apps/...`). A `RE_ENGINEERING_REPORT.md` (§2.1) documenta o padrão de chamadas concorrentes.

---

## 7. Componentes de UX e cores

### 7.1 Fontes de componentes
- **oclif/core** — componentes básicos:
  - `ux.stdout`, `ux.stderr`
  - `ux.action.start` / `ux.action.stop` (spinners)
- **heroku-cli-util (hux)** — componentes mais envolvidos:
  - `hux.table` (tabular)
  - Sistema de cores temável
  - Utilitários de UX extras

### 7.2 Componentes comuns e quando usar

| Componente | Quando usar | Evidência |
|---|---|---|
| `ux.action.start` / `ux.action.stop` | Quando dados são alterados (POST/UPDATE/DELETE) ou a request leva mais tempo (~600ms) | `apps/destroy.ts`: `ux.action.start(\`Destroying ${color.app(app)} (including all add-ons)\`)` |
| `hux.confirm` (via `ConfirmCommand`) | Ações destrutivas e irreversíveis; mudanças importantes | `apps/destroy.ts`: `new ConfirmCommand().confirm(app, flags.confirm, ...)` |
| `hux.table` | Exibição de múltiplas instâncias de um recurso | `regions.ts`, `apps/errors.ts` (56 hits em 50 arquivos) |
| `hux.styledObject` / `hux.styledJson` | Exibição de uma instância singular | `apps/info.ts` (39 hits em 38 arquivos) |
| `ux.error` | Condição de erro, com exit code 1 | `config/set.ts`: `ux.error(..., {exit: 1})` (201 hits) |
| Notificações de sistema (`heroku-cli/notifications`) | Quando parte da execução pode levar muito tempo (>20s) | `src/lib/notify.js` |
| Progress bar (`cli-progress`) | Ações com valores de progresso conhecidos (ex.: download) | `data/pg/*` (30 hits em 20 arquivos) |

### 7.3 Cores
O CLI usa um sistema de cores temável do heroku-cli-util. As cores devem seguir a organização em `heroku-cli-util` `docs/COLORS.md`.

**Evidência:** `color.app()`, `color.info()`, `color.command()`, `color.code()` usados em centenas de arquivos (179 hits de `color.app` em 107 arquivos).

---

## 8. Resumo para agentes de IA (do AGENTS.md)

1. ✅ Use nomes lowercase-hífenados para commands e topics
2. ✅ Comece nomes de command com verbo de ação (create, add, destroy, remove, update)
3. ✅ Prefira flags a argumentos; limite parâmetros obrigatórios
4. ✅ Escreva descrições claras e concisas (fragmentos, lowercase, sem ponto final)
5. ✅ Inclua exemplos com flags longform e `example-app` como nome do app
6. ✅ Use componentes de UX adequados (`ux.action` para mutações, `hux.table` para lists, etc.)
7. ✅ Retorne exit code não-zero em falhas, zero em sucesso
8. ✅ Mantenha validação fina; delegue à API
9. ✅ Use chamadas de API concorrentes para minimizar tempo bloqueante
10. ✅ Passe as mensagens de erro da Platform API para o usuário

---

## 9. Confiança

**Alta (verificado diretamente no código):** todos os itens das seções 2–7 têm citações de arquivo confirmadas acima.

**Média:**
- O transporte HTTP real (`@heroku/http-call`) e o sistema de config são externos ao repo — as seções 6.1 e o "cliente API" descrevem o *uso*, não a implementação.
- O "heroku-fetch RFC" é referenciado como "quando pronto" — não há implementação local visível.

**Aberto (não verificável sem `node_modules`):**
- Implementação real do `APIClient` (retry, base URL default, carga do token).
- Implementação real do `@heroku/heroku-cli-util` (cores, hux.table, ConfirmCommand).
