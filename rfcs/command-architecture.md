# RFC — Command Architecture (oclif)

- **Status:** Reconstructed (reverse engineering)
- **Nota:** o repositório original `heroku/rfcs` foi removido. O número original desta RFC é desconhecido. O texto foi reescrito a partir do código real do Heroku CLI v11.15.0.
- **Relacionada:** RFC 000282 (naming, args/flags), RFC `telemetry-observability` (hooks)

---

## 1. Motivação

O Heroku CLI é construído sobre **oclif** (`@oclif/core` v4.x), um framework que transforma uma árvore de arquivos TypeScript em comandos descobertos dinamicamente. O design deve:

- descobrir comandos automaticamente a partir da estrutura de diretórios,
- suportar plugins (outros pacotes adicionam comandos),
- executar hooks de lifecycle antes/durante/depois de cada command,
- expor topics com descrições para a ajuda.

---

## 2. Design

### 2.1 Configuração oclif (package.json)

O `package.json` declara a configuração oclif:

- **`bin`:** `heroku` (nome do binário)
- **`commands`:** `./dist/commands` (diretório com os comandos compilados)
- **`dirname`:** `heroku`
- **`scope`:** `heroku-cli`
- **`additionalHelpFlags`:** `["-h"]`
- **`additionalVersionFlags`:** `["-v", "version"]`

**Evidência:** `package.json` → `oclif` (ver output completo da análise).

### 2.2 Descoberta de comandos

Cada command é uma classe TypeScript que herda de `Command` (de `@heroku-cli/command`). O path do arquivo define o `topic:command`.

**Evidência:**
- `src/commands/apps/info.ts` → `class AppsInfo extends Command` → `heroku apps:info`
- `src/commands/data/pg/create.ts` → `class DataPgCreate extends BaseCommand` → `heroku data:pg:create`
- `src/commands/regions.ts` → `static topic = 'regions'` → `heroku regions`

O `commands` aponta para `./dist/commands` (compilado), não para `src/commands`.

### 2.3 Classe base do command

Cada command declara como **props estáticos** (usados pelo oclif para gerar ajuda):

- `static description` — descrição
- `static flags` — flags (objeto)
- `static args` — argumentos (objeto)
- `static examples` — exemplos
- `static help` — ajuda adicional
- `static topic` — override opcional de topic
- `static hiddenAliases` — aliases ocultos
- `static baseFlags` — flags base (ex.: `Command.baseFlagsWithoutPrompt()`)
- `static strict` — modo estrito de argv
- `static promptFlagActive` — se prompt está ativo

**Evidência:** `src/commands/apps/info.ts`, `src/commands/apps/destroy.ts` (`static hiddenAliases = ['destroy', 'apps:delete']`), `src/commands/mcp/start.ts` (`static baseFlags = Command.baseFlagsWithoutPrompt()`, `static promptFlagActive = false`).

### 2.4 Plugins

O CLI usa o plugin system do oclif. Plugins são instalados como dependências npm e registram seus comandos. O `oclif.plugins` lista plugins embutidos:

- `@oclif/plugin-commands`
- `@oclif/plugin-help`
- `@oclif/plugin-not-found`
- `@oclif/plugin-plugins`
- `@oclif/plugin-search`
- `@oclif/plugin-update`
- `@oclif/plugin-version`
- `@oclif/plugin-warn-if-update-available`
- `@oclif/plugin-which`

**Evidência:** `package.json` → `oclif.plugins`.

### 2.5 Aliases

O `oclif.aliases` mapeia nomes de plugin para aliases curtos, e alguns são removidos (`null`).

**Evidência (exemplos):**
```json
"@heroku/plugin-sudo": "@heroku/sudo",
"heroku-cli-api": "api",
"heroku-cli-buildpacks": "buildpack-registry",
"heroku-cli-deploy": "java",
"heroku-cli-plugin-generator": null,
"heroku-pipelines": null
```

### 2.6 Hooks de lifecycle

Os hooks são executados pelo oclif em momentos específicos do lifecycle. Cada hook aponta para um módulo TypeScript:

| Hook | Módulo |
|---|---|
| `init` | `version`, `terms-of-service`, `setup-otel-telemetry`, `configure-git-credential-manager` |
| `prerun` | `collect-and-send-herokulytics` |
| `postrun` | `send-otel-telemetry` |
| `finally` | `send-otel-and-sentry-errors` |
| `command_not_found` | `setup-otel-telemetry` |
| `preupdate` | `check-npm-auth` |
| `update` | `brew`, `completions`, `tidy`, `recache`, `show-version-info` |
| `recache` | `recache` |

**Evidência:** `package.json` → `oclif.hooks`; diretório `src/hooks/` contém subpastas `command_not_found/`, `finally/`, `init/`, `postrun/`, `prerun/`, `preupdate/`, `update/` e `recache.ts`.

> Os hooks de `init`/`postrun`/`finally`/`command_not_found` estão ligados à telemetria (ver RFC `telemetry-observability`).

### 2.7 Topics

Cada topic tem uma descrição (exibida na ajuda). Alguns topics são `hidden: true`.

**Evidência (exemplos):**
```json
"apps": { "description": "manage apps on Heroku" },
"auth": { "description": "manage authentication for your Heroku account" },
"config": { "description": "environment variables of apps" },
"logs": { "description": "display recent log output" },
"2fa": { "description": "two-factor authentication", "hidden": true },
"commands": { "hidden": true }
```
~40 topics definidos em `package.json` → `oclif.topics`.

### 2.8 Atualização do CLI (update)

O update usa `@oclif/plugin-update`. A configuração:
- **node version:** `22.24.0`
- **s3 bucket:** `heroku-cli-assets`
- **host:** `https://cli-assets.heroku.com`
- **xz:** `true`

**Evidência:** `package.json` → `oclif.update`.

### 2.9 Entrada do CLI (entry point)

O binário `heroku` entra em `src/index.ts` que exporta `run` de `@oclif/core` (via `@heroku-cli/command`/`bin/run.js`).

**Evidência:** `src/index.ts` → `export {run} from '@...'`; `bin/run.js` é o entry point. (Ver `RE_ENGINEERING_REPORT.md` §1 para o fluxo do entry point.)

---

## 3. Confiança

**Alta (verificado no código local):** config oclif completa (bin, commands, plugins, aliases, hooks, topics, update), estrutura de classes de command, `static` props, diretório `src/hooks/`, deps (`@oclif/core` v4, plugins, `@heroku-cli/command`, `@oclif/table`, etc.).

**Média:** o fluxo exato do entry point `bin/run.js` (documentado na RE report; o `src/index.ts` re-exporta `run`).
