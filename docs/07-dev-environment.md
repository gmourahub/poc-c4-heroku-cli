# 07 — Ambiente de Desenvolvimento (Setup para Codar)

Guia completo para subir o ambiente de desenvolvimento do Heroku CLI e começar a codar com segurança: instalar, compilar, executar, testar e lintar. Cada passo abaixo foi verificado contra o código real do repositório [`heroku/cli`](https://github.com/heroku/cli) **v11.15.0** (`package.json`, `bin/`, `tsconfig.json`, `.mocharc.json`, `.c8rc.json`, `.tool-versions`, `CONTRIBUTING.md`).

---

## 1. Pré-requisitos

| Ferramenta | Versão | Origem da exigência |
|---|---|---|
| Node.js | **22.24.0** (fixo) — mínimo `>= 20` | `.tool-versions` → `nodejs 22.24.0`; `package.json` → `"engines": {"node": ">= 20"}` |
| npm | qualquer (recém) | padrão com Node 22 |
| Git | ≥ 2.0 | necessário para clone e hooks (Husky) |
| TypeScript | incluído via `devDependencies` (`tsc`) | `npm install` resolve |

**Por que 22.24.0?** O arquivo `.tool-versions` (leito de versionamento) fixa a versão que a CI usa. O `engines.node` de `>= 20` é o mínimo suportado pela distribuição — o runtime atual do CLI exige Node 20+, e a build CI roda em 22.24.0. Rodar com Node antigo pode fazer o `bin/run.js` falhar em import de ESM.

**Como instalar o Node 22.24.0:**

```bash
# Opção A: nvm (recomendado — isolado por projeto)
nvm install 22.24.0
nvm use 22.24.0

# Opção B: fnm
fnm install 22.24.0
fnm use 22.24.0

# Opção C: verificação
node -v   # deve mostrar v22.24.0
```

> ⚠️ **Verificação rápida:** `node -v` antes de tudo. Se for 18 ou 20, alguns `import` de ESM e o `ts-node/esm` podem falhar. O CI usa 22.24.0 exatamente para isso.

---

## 2. Clone e instalação

```bash
git clone https://github.com/heroku/cli.git
cd heroku-cli

# Instalar dependências (runtime + devDependencies)
npm install
```

O que `npm install` faz além do óbvio:

1. **Instala 73 dependências runtime** e **51 devDependencies** (tsc, mocha, eslint, cspell, husky, etc.).
2. **Executa o script `prepare`** → `"prepare": "husky install"` — instala os **Git hooks** (Husky) de `pre-commit`, `pre-push` e `post-checkout`. Eles rodam `lint` e `format` automaticamente antes de cada commit.
3. Cria `node_modules/` e o lockfile (`package-lock.json`).

> ⏱️ O install pode demorar ~1-2 min (muitas dependências de Oclif, TypeScript, mocha, etc.).

**Verificação pós-install:**

```bash
# Verificar se o Node correto está em uso
node -v   # v22.24.0

# Verificar se o npm resolve as dependências corretamente
npx tsc --version   # deve mostrar 5.x (tsc devDependency)
```

---

## 3. Compilação (Build)

O projeto é **TypeScript puro** com `outDir` em `dist/`. Há dois builds:

### 3.1 Build de produção (padrão)

```bash
npm run build
# = rm -rf dist && tsc && npm run manifest
```

- **`tsc`** — compila `src/**/*` (TS → JS) em `dist/`.
- **`npm run manifest`** — gera o **manifest Oclif** (`oclif.manifest.json`), que lista todos os comandos e seus flags/args. É essencial para completado de autocomplete e para `oclif` saber quais comandos existem sem carregar os módulos.

> ⚠️ **Sem `npm run build`, `bin/run.js` não funciona** — ele importa de `dist/` (ver §4.2). O `pretest` roda `tsc -p test --noEmit && npm run build` automaticamente antes dos testes, então você não precisa rodar o build manualmente antes de testar, mas precisa antes de **executar o CLI**.

### 3.2 Build de desenvolvimento (com sourcemap)

```bash
npm run build:dev
# = rm -rf dist && tsc --sourcemap && npm run manifest
```

Adiciona `--sourcemap` para que stack traces em `dist/` mapeiem de volta ao `src/` original. Útil quando você está debugando com node ou quando o runtime de produção dá erro e você quer rastrear até o TS.

### 3.3 O que o tsconfig.json faz

```jsonc
{
  "compilerOptions": {
    "module": "NodeNext",           // ESM nativo
    "moduleResolution": "NodeNext",
    "target": "ES2022",
    "strict": true,                 // TypeScript estrito
    "declaration": true,            // gera .d.ts
    "outDir": "./dist",
    "rootDirs": ["./src"],
    "allowJs": true,                // para .cjs vendored (foreman)
    "skipLibCheck": true
  },
  "include": ["./src/**/*"]
}
```

Pontos-chave:
- **`NodeNext`** — ESM nativo (o projeto é ESM puro; `import`/`export` sem extensionless).
- **`strict: true`** — TypeScript estrito: null safety, `noImplicitAny`, etc.
- **`outDir: dist`** — o runtime usa apenas `dist/`, nunca `src/` (exceto em dev mode via ts-node).
- **`allowJs: true`** — necessário para os arquivos `.cjs` vendored do Foreman em `src/lib/local/foreman/`.

---

## 4. Executando o CLI

Há **dois paths** para executar o CLI em desenvolvimento:

### 4.1 `bin/dev.js` — desenvolvimento (sem build necessário)

```bash
node bin/dev.js apps:info --help
# ou
node bin/dev.js apps:list
```

Como funciona:

```js
// bin/dev.js (resumido)
#!/usr/bin/env node --loader ts-node/esm --disable-warning=ExperimentalWarning

async function main() {
  const {settings} = await import('@oclif/core/settings')
  const {execute} = await import('@oclif/core/execute')
  settings.performanceEnabled = true
  await execute({development: true, dir: import.meta.url})
}

process.env.NODE_ENV = 'development'
await main()
```

- **Usa `ts-node/esm`** como loader — roda TypeScript diretamente de `src/` sem compilar.
- **`development: true`** — oclif ativa o modo de desenvolvimento (carrega plugins de `src/` em vez de `dist/`, e o `bin/dev.js` é o "dir" raiz).
- **`NODE_ENV=development`** — altera comportamento de alguns módulos (ex.: telemetria).
- **`performanceEnabled = true`** — ativa tracking de performance (latência por comando).
- **Vantagem:** não precisa de build. Editou `src/commands/apps/info.ts`? Rode `node bin/dev.js apps:info` e o TS é recompilado na fly (ts-node).
- **Desvantagem:** mais lento (ts-node compila on-the-fly), e stack traces podem não mapear perfeitamente sem sourcemap.

### 4.2 `bin/run.js` — produção (requer build)

```bash
npm run build
node bin/run.js apps:info --help
```

Como funciona:

```js
// bin/run.js (resumido)
import {Errors, flush, handle, run, settings} from '@oclif/core'

// Telemetria: setup apenas se habilitada
const {isTelemetryEnabled, ...} = await import('../dist/lib/analytics-telemetry/telemetry-config.js')
if (isTelemetryEnabled()) {
  const {setupTelemetryHandlers} = await import('../dist/lib/analytics-telemetry/worker-client.js')
  setupTelemetryHandlers({cliStartTime, computeDuration, enableTelemetry})
}

// Execução principal com guard de versão Node
await run(process.argv.slice(2), import.meta.url)
  .then(result => { flush(); return result })
  .catch(async error => {
    // Se for crash por Node incompatível, exibe mensagem acionável
    const {isUnsupportedNodeCrash, ...} = await import('../dist/lib/check-node-version.js')
    if (isUnsupportedNodeCrash(process.versions.node, error)) {
      return handle(unsupportedNodeError)
    }
    return handle(error)
  })
```

- **Importa de `dist/`** — o build é **obrigatório**.
- **Telemetria habilitada por padrão** — a menos que `DISABLE_TELEMETRY=true` (ver §7).
- **Guard de versão Node** — se o Node for incompatível com as dependências, mostra uma mensagem acionável em vez de um crash genérico (ver `src/lib/check-node-version.ts`).
- **Uso recomendado:** para testar o comportamento final (ex.: antes de publicar), use `bin/run.js`. Para desenvolvimento rápido e iteração, use `bin/dev.js`.

### 4.3 Resumo: qual usar?

| Cenário | Comando |
|---|---|
| Desenvolvimento rápido (editar + rodar) | `node bin/dev.js <comando>` |
| Testar o build final | `npm run build && node bin/run.js <comando>` |
| Verificar comportamento de produção (telemetria on) | `npm run build && node bin/run.js <comando>` |
| Com sourcemap para debug | `npm run build:dev && node bin/run.js <comando>` |

---

## 5. Testes

### 5.1 Estrutura de testes

```
test/
├── unit/                  # 431 arquivos .ts — testes unitários
├── acceptance/            # 3 arquivos — testes de aceitação (via subprocess)
│   ├── smoke.acceptance.test.ts   # smoke test (roda rápido)
│   ├── plugin.acceptance.test.ts
│   └── commands-output.ts         # fixtures helpers
├── integration/           # 7 arquivos — testes de integração (API fake)
├── fixtures/              # dados fixos (JSON, etc.)
└── helpers/               # stubs, wrappers, init, credential-manager-stub
    ├── init.mjs           # inicialização do mocha (via .mocharc.json)
    ├── hooks.ts           # hooks de mocha
    ├── register.mjs       # register ts-node/esm
    ├── stubs/             # stubs de API/HTTP
    ├── wrappers/          # wrappers de comandos
    ├── credential-manager-stub.ts
    ├── run-cli-subprocess.ts
    ├── ux-stub.ts
    └── test-instances.ts
```

### 5.2 Rodando os testes

```bash
# Todos os testes (unitários + build prévio)
npm test
# = npm run test:all
# = npm run pretest && c8 --no-clean -- mocha "test/**/*.unit.test.ts"
# onde pretest = tsc -p test --noEmit && npm run build

# Testar UM arquivo específico
npm run test:file test/unit/commands/apps/info.unit.test.ts
# = npm run pretest && c8 --no-clean -- mocha test/unit/commands/apps/info.unit.test.ts

# Testes de unidade (CI)
npm run test:ci:unit
# = npm run pretest && mocha --forbid-only "test/**/*.unit.test.ts"

# Testes de aceitação (CI) — inclui smoke + plugin + runner de bats
npm run test:ci:acceptance
# = npm run pretest && mocha --forbid-only "test/**/*.acceptance.test.ts" && node ./bin/bats-test-runner

# Testes de integração (CI)
npm run test:ci:integration
# = npm run pretest && mocha --forbid-only "test/**/*.integration.test.ts"

# Smoke test (mais rápido)
npm run test:ci:smoke
# = npm run pretest && mocha --forbid-only "test/**/smoke.acceptance.test.ts"
```

### 5.3 Configuração do Mocha (`.mocharc.json`)

```json
{
  "require": [
    "test/helpers/init.mjs",       # inicializa o ambiente de teste
    "test/helpers/hooks.ts"        # hooks globais de mocha
  ],
  "watch-extensions": ["ts"],
  "recursive": true,
  "reporter": "spec",
  "timeout": 360000,                // 6 MINUTOS por teste (aceitação/integração)
  "node-option": ["import=./test/register.mjs"],
  "color": true
}
```

- **`test/register.mjs`** — registra o `ts-node/esm` loader e define `TS_NODE_PROJECT=test/tsconfig.json`, então os testes TS usam uma configuração separada da principal.
- **`timeout: 360000`** — 6 minutos. Os testes de aceitação/integração podem ser lentos (spawns o CLI em subprocess).
- **`require`** — os helpers (`init.mjs`, `hooks.ts`) rodam antes de qualquer teste, configurando mocks e fixtures.

### 5.4 Cobertura (c8)

```jsonc
// .c8rc.json
{
  "src": ["src"],
  "extension": [".ts"],
  "include": ["src/**/*.ts"],
  "exclude": ["**/*.d.ts", "**/*.test.ts", "test/**/*", "dist/**/*", "coverage/**", "bin/**/*", "scripts/**/*", "tmp/**/*", "**/*.mjs"],
  "reporter": ["text-summary", "html", "lcov"],
  "statements": 80,
  "branches": 80,
  "functions": 80,
  "lines": 80
}
```

- **Limite: 80%** em statements, branches, functions, lines.
- **Inclui apenas `src/**/*.ts`** — `bin/`, `test/`, `dist/` ficam de fora.
- **A porta de cobertura é aplicada pela CI** via `npm run test:ci:unit:coverage`, que adiciona `c8 --all --check-coverage` — se a cobertura cair abaixo de 80%, esse script **falha**. O `npm test` local apenas *coleciona* cobertura (via `c8 --no-clean`) sem validar o limite.

```bash
# Rodar com verificação de cobertura (o que a CI faz)
npm run test:ci:unit:coverage
```

### 5.5 Dicas para escrever testes

1. **Testes unitários** — use `test/helpers/stubs/` e `test/helpers/wrappers/` para isolar o comando. Não faça HTTP real; mock a API.
2. **Testes de aceitação** — spawnam o CLI em subprocess (`bin/run.js`). LENTOS (timeout 6 min). Use para testar comportamento end-to-end.
3. **Testes de integração** — usam uma API fake (ver `test/integration/`). Testam integração entre CLI e API em nível mais alto.
4. **Sempre** escreva um teste para cada bug fix ou feature novo (ver `CONTRIBUTING.md`).
5. **`--forbid-only`** na CI garante que nenhum `it.only` ou `describe.only` fique acidentalmente no código.

---

## 6. Lint, Formatação e Spell-Check

```bash
# Lint (eslint)
npm run lint
# = eslint .

# Lint + fix automático
npm run lint:fix
# = eslint . --fix

# Spell-check (cspell) — lê os arquivos via stdin a partir do git
npm run cspell:ci
# = cspell --no-progress --gitignore --no-must-find-files --file-list stdin
# (a CI pipeline pipea `git diff --name-only`/`git ls-files` para o comando)
```

- **ESLint** — configura o estilo de TypeScript/JavaScript. Roda no `pre-commit` (Husky).
- **Cspell** — verifica erros de digitação. Existe um dicionário customizado (`cspell-dictionary.txt`) para termos específicos do projeto (ex: "dyno", "heroku", "oclif", etc.).
- **Husky** — os hooks (`pre-commit`, `pre-push`, `post-checkout`) automatizam lint e format. Você não precisa rodar manualmente a cada commit — mas deve garantir que passam antes de empurrar.

---

## 7. Variáveis de ambiente

| Variável | Efeito |
|---|---|
| `DISABLE_TELEMETRY=true` | Desabilita toda a telemetria (OTel, Sentry, Herokulytics) — **essencial para desenvolvimento local** |
| `ENABLE_WINDOWS_TELEMETRY=true` | Habilita telemetria no Windows (necessária no Windows) |
| `DEBUG` | Habilita logs de debug (via `debug`). Ex: `DEBUG=oclif:perf` para performance tracking |
| `HEROKU_MCP_MODE=true` | Ativa modo MCP server (o REPL lê resultados entre marcadores) |
| `HEROKU_MCP_SERVER_VERSION` | Versão do MCP server (usada em telemetria) |
| `HEROKU_CI_WEBSOCKET_URL` | Override da URL do WebSocket (default: `wss://particleboard.heroku.com/socket`) |
| `NODE_ENV=development` | Modo de desenvolvimento (já definido por `bin/dev.js`) |

**Dica:** para desenvolver localmente sem enviar telemetria:

```bash
export DISABLE_TELEMETRY=true
node bin/dev.js apps:info
```

---

## 8. CI (GitHub Actions)

O repositório usa GitHub Actions (`.github/workflows/ci.yml`). Estrutura real dos jobs:

| Job | Onde roda | O que faz |
|---|---|---|
| `lint` | ubuntu-latest, Node 22.x | `npm ci` → `npm run build` → `npm run lint` |
| `test` | matrix: Node **20.x e 22.x** × **ubuntu, macos, windows** | Unit tests (`test:ci:unit`); em ubuntu + 22.x roda `test:ci:unit:coverage` (com `--check-coverage` 80%) e envia o artefato de cobertura |
| `base-coverage` | ubuntu-latest (só PRs) | Gera cobertura do branch base para comparação |
| `coverage-check` | ubuntu-latest (só PRs) | Compara cobertura do PR vs base: **falha se a cobertura diminuir** (`scripts/ci/compare-coverage.sh --fail-on-decrease`) |
| `integration` | ubuntu-latest, Node 20.x/22.x | `test:ci:integration` — requer `HEROKU_API_KEY` (secret) e `ENABLE_NET_CONNECT: true` |
| `acceptance` | ubuntu-latest, Node 20.x/22.x | `test:ci:smoke` em todas as branches; `test:ci:acceptance` completo apenas em `main` e `release-*` |
| `spell-check` | ubuntu-latest, Node 22.x | `cspell` sobre todo o repo (`fetch-depth: 0`) |

**Implicações para o dev local:**
- O CI testa em **três SOs** e em **duas versões de Node** (20.x e 22.x). Se seu código passar localmente em Node 22/Ubuntu, pode ainda falhar no CI em macOS/Windows (ex.: diferenças de path, ESM).
- O gate de cobertura é **diferencial**: o PR não pode *diminuir* a cobertura em relação ao branch base — não precisa manter 80% de cobertura *nova*, mas não pode piorar o total.
- Os testes de integração/aceitação usam `HEROKU_API_KEY` real (secret do GitHub) e `ENABLE_NET_CONNECT=true` — **não rodam localmente sem as credenciais**. Para dev local, use unit tests e acceptance com mocks.

**Para reproduzir localmente o essencial:**

```bash
npm run lint                 # job: lint
npm run test:ci:unit         # job: test (sem cobertura)
npm run test:ci:unit:coverage  # job: test (com verificação de 80%)
npm run test:ci:smoke        # smoke tests (alguns precisam de HEROKU_API_KEY e rede)
npm run cspell:ci            # spell-check (via stdin — ver §6)
```

---

## 9. Git Hooks (Husky)

O repositório usa **Husky** para hooks de Git. Eles são instalados automaticamente pelo `npm install` (script `prepare`).

| Hook | O que faz |
|---|---|
| `pre-commit` | Roda `lint` e `format` antes de commit. Se falhar, o commit é bloqueado. |
| `pre-push` | Pode rodar testes ou verificações adicionais. |
| `post-checkout` | Pode re-aplicar formatação após checkout de outra branch. |

**Se um hook falhar localmente:**

```bash
# Ignorar um hook específico (temporário)
git add -A && git commit -m "..." --no-verify
# ⚠️ Use com cuidado: só para bypass temporário, não deve ser a norma.

# ou, rodar o hook manualmente para ver o erro
npx husky run pre-commit
```

---

## 10. Estrutura do código (para quem vai codar)

```
src/
├── commands/                # 360 arquivos TS — todos os comandos (topics)
│   ├── apps/                # apps:info, apps:list, apps:create, etc.
│   ├── auth/                # auth:login, auth:logout, auth:whoami
│   ├── config/              # config:set, config:get, config:list, config:unset
│   ├── dyno/                # dyno:scale, dyno:logs, dyno:attach, etc.
│   ├── git/                 # git:credentials, git:push, git:receive
│   ├── local/               # local:run, local:config, local:dev
│   ├── addons/              # addons:list, addons:add, addons:destroy
│   ├── pipelines/           # pipelines:list, pipelines:run, pipelines:create
│   ├── ci/                  # ci:run, ci:list, ci:config
│   ├── mcp/                 # mcp:start
│   └── ...                  # 40 topics no total
├── hooks/                   # Hooks Oclif (init, prerun, postrun, finally, etc.)
│   ├── init/                # Executa antes de qualquer comando
│   ├── prerun/              # Executa antes do comando específico
│   ├── postrun/             # Executa depois do comando
│   ├── finally/             # Executa sempre (mesmo em erro)
│   └── command_not_found/   # Handler para comandos inexistentes
├── lib/                     # 151 arquivos TS — lógica compartilhada
│   ├── api.ts               # Cliente da Platform API
│   ├── config/              # Config e state do CLI
│   ├── accounts/            # Autenticação e cuentas
│   ├── telemetry/           # Telemetria (OTel, Sentry)
│   ├── analytics-telemetry/ # Scrubbing de credenciais + Sentry client
│   ├── local/               # Local run (Foreman vendored)
│   ├── git/                 # Git integration
│   ├── ci/                  # CI logic
│   ├── pipelines/           # Pipelines logic
│   ├── repl/                # REPL
│   ├── spaces/              # Spaces (cluster)
│   ├── webhooks/            # Webhooks
│   ├── utils/               # Helpers gerais
│   └── ...
├── types/                   # Type declarations (netrc-parser.d.ts)
├── global.d.ts              # Declarações globais
├── index.ts                 # Entry point: export {run} from '@oclif/core'
├── nls.ts                   # Internationalization
└── nls-data.ts              # NLS data
```

**Onde codar:**
- **Novo comando** → `src/commands/<topic>/<command>.ts`
- **Lógica compartilhada** → `src/lib/<area>/`
- **Hook Oclif** → `src/hooks/<hook-type>/<file>.ts`
- **Testes** → `test/unit/<área>/`, `test/acceptance/`, `test/integration/`

---

## 11. Checklist para começar a codar

```bash
# 1. Clone
git clone https://github.com/heroku/cli.git
cd heroku-cli

# 2. Node 22.24.0 (via nvm)
nvm install 22.24.0 && nvm use 22.24.0

# 3. Install
npm install

# 4. Build (obrigatório para bin/run.js)
npm run build

# 5. Verificar
node bin/run.js --help   # deve mostrar todos os comandos
node bin/run.js apps:info --help   # ajuda de um comando específico

# 6. (Opcional) Build dev
npm run build:dev

# 7. Rodar em dev mode (sem build necessário)
node bin/dev.js apps:info

# 8. Rodar testes de um arquivo
npm run test:file test/unit/commands/apps/info.unit.test.ts

# 9. Rodar todos os testes
npm test

# 10. Lint
npm run lint

# 11. Criar branch e codar
git checkout -b feature/meu-novo-comando
# ...editar código...
git add -A
git commit -m "feat: novo comando apps:foo"   # hook de lint rodará automaticamente
git push origin feature/meu-novo-comando
```

---

## 12. Troubleshooting

### 12.1 `Error: Cannot find module '../dist/lib/...'`

**Causa:** O build não foi rodado (ou `dist/` foi limpo).

**Solução:**
```bash
npm run build
```

### 12.2 `npm install` falha com erros de tipo/TS

**Causa:** Versão de Node incompatível com as dependências.

**Solução:**
```bash
nvm install 22.24.0
nvm use 22.24.0
rm -rf node_modules package-lock.json
npm install
```

### 12.3 Testes falham com `timeout` (6 min excedido)

**Causa:** Teste de aceitação/integração lento (spawns o CLI em subprocess).

**Solução:**
```bash
# Rodar só um teste específico com timeout maior
npx mocha --timeout 600000 test/acceptance/smoke.acceptance.test.ts

# Ou rodar em background e monitorar
npm run test:ci:acceptance &
```

### 12.4 Cobertura abaixo de 80%

**Causa:** Seu novo código não tem testes suficientes.

**Solução:**
```bash
# Ver onde está a cobertura baixa
npm test   # mostra o relatório de cobertura (text-summary + html)
# Abra coverage/index.html no navegador para ver detalhes por arquivo
```

### 12.5 Husky hook bloqueia commit

**Causa:** Lint ou cspell falhou.

**Solução:**
```bash
npm run lint:fix      # corrige problemas de lint automaticamente
npm run cspell:ci     # ver erros de spell
git add -A
git commit -m "..."   # tentar de novo
```

### 12.6 `bin/dev.js` não reconhece novos arquivos

**Causa:** ts-node pode cachear módulos.

**Solução:**
```bash
# Limpar cache do ts-node
rm -rf /tmp/ts-node*
node bin/dev.js <comando>
```

---

## 13. Referências

- **`CONTRIBUTING.md`** — guia oficial de contribuição (checklist, PRs, CLA)
- **`AGENTS.md`** — diretrizes de design do projeto (RFC 000282)
- **`package.json`** — scripts de build/test/lint, dependências, engines
- **`tsconfig.json`** — configuração TypeScript
- **`.mocharc.json`** — configuração de testes
- **`.c8rc.json`** — configuração de cobertura
- **`.tool-versions`** — versão de Node fixada
- **`bin/run.js`** — entry point de produção
- **`bin/dev.js`** — entry point de desenvolvimento
