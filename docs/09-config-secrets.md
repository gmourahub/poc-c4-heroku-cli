# 09 — Secrets & Config Management (Deep Dive)

Análise detalhada de como o Heroku CLI gerencia **segredos** e **configuração**. O termo "secret" no Heroku tem **duas camadas distintas**, que o CLI trata de forma independente:

1. **Config vars (segredos de app)** — os env vars do app. Vivem **no backend** (servidor Heroku); o CLI só fala a API.
2. **Credenciais de autenticação (segredos locais)** — tokens/credentials do usuário para o CLI se autenticar. Vivem **na máquina local** (keychain ou netrc).

Cada uma tem seu próprio fluxo, e este doc cobre as duas. Cada afirmação foi verificada contra o código real do repositório [`heroku/cli`](https://github.com/heroku/cli) **v11.15.0**.

---

## 1. Config vars (segredos de app)

### 1.1 Onde os dados ficam

Config vars **não são armazenadas localmente pelo CLI**. Elas vivem no backend Heroku. O CLI só executa:

- `GET /apps/{app}/config-vars` → lista todos os vars.
- `PATCH /apps/{app}/config-vars` com body `{KEY: value}` (ou `{KEY: null}` para unset) → altera.

Ou seja, o "storage" é 100% remoto. O CLI é apenas um cliente. Isso significa que:

- Um valor setado via `config:set` é imediatamente visível ao app (e a qualquer um com acesso à app via API).
- O CLI não tem cache local dos values (exceto o que é fetchado por request).

### 1.2 Os comandos

| Comando | Operação | Details |
|---|---|---|
| `heroku config` | `GET` config-vars | Lista todos. `--json` / `--shell` |
| `heroku config:set KEY=VALUE` | `PATCH` | Alias `config:add`. Faz restart (nov release) |
| `heroku config:get KEY` | `GET` | Um key. `--json` / `--shell` |
| `heroku config:unset KEY` | `PATCH` `{KEY: null}` | Alias `config:remove` |
| `heroku config:edit [KEY]` | `GET` + editor + `PATCH` | Edição interativa |

### 1.3 `config:set` — detalhe

- Faz parse de `KEY=VALUE` na CLI (sempre exige `=`; senão erro).
- `PATCH /apps/{app}/config-vars` com body.
- Busca o **último release** com `Range: version ..; order=desc,max=1` para reportar a nova versão.
- A mudança **dispara um restart** (novo release) do app — por isso o output mostra "done, vN".

### 1.4 `config:edit` — o fluxo completo (mais complexo)

Este comando é o mais elaborado. O fluxo:

1. **Fetch** o config atual: `GET /apps/{app}/config-vars` → `original`.
2. **Edição**:
   - Se houve `KEY` como arg: edita **só o valor** de `original[KEY]`.
   - Senão: converte todo o config para um texto (linha a linha `KEY=quote(value)`, ordenado por key), edita o texto inteiro, e re-converte com `stringToConfig()`.
3. **Diff & confirm** (`diffPrompt`):
   - Se `_.isEqual(original, newConfig)` → warning "no changes to config" e **não update**.
   - Senão: imprime o diff (`-` em vermelho para removidos, `+` em verde para adicionados) e pede confirmação via `hux.confirm(...)`.
4. **`verifyUnchanged`** — proteção contra **concurrent writes**:
   - Faz `GET` de novo.
   - Se o config **mudou no servidor** entre o fetch inicial e agora → `throw Error('Config changed on server. Refusing to update.')`.
   - Isso evita que o usuário sobrescreva alterações feitas por outra pessoa/processo enquanto ele editava.
5. **`removeDeleted`**:
   - Para keys que estavam no `original` mas não mais estão em `newConfig` (e não são string vazia), seta para `null` (a API trata `null` como "delete").
   - Nota: string vazia é um valor válido — por isso a checagem `newConfig[k] !== ''`.
6. **`updateConfig`**: `PATCH /apps/{app}/config-vars` com o `newConfig`.

### 1.5 O sistema de quoting (`lib/config/quote.ts`)

Este é um sistema de escape/unescape completo para o formato `.env`. Usado tanto pelo `config:get --shell` quanto pelo `config:edit`. Baseia-se no pacote `shell-quote`.

**`quote(s)`** — como imprimir um valor em uma linha `KEY=value`:
- Se o valor **não** contém caracteres especiais (`" \s # ! $ & ' ( ) * , : ; < = > ? @ [ \ ] ^ ` { | }`) → imprime **sem aspas** (ex.: `FOO=bar`).
- Se contém caracteres especiais:
  - Se contém `'` ou `\n` → **double-quoted**, escapando `"`, `\`, `$`, `` ` `` com backslash; newlines viram `\n` (literal, para caber em uma linha).
  - Senão → **single-quoted** (`'...'`).
- A ideia: valores comuns ficam legíveis; valores com shell syntax ficam seguros.

**`parse(s)`** — o inverso de `quote()`: lê o valor de volta.
- Em double-quoted: `\n` vira newline; `"`, `\`, `$`, `` ` `` podem ser escapados.
- Em single-quoted: literal (como em shell POSIX).
- `$` é **mantido como está** (sem expansão de variável) — "there are no variables to expand", como o comment diz. Isso é importante para segredos que contêm `$` (ex.: tokens com `$` não são interpretados como variáveis).
- Usa `shell.parse()`; se o resultado tiver mais de 1 token → erro "Invalid token".

**Por que isso importa para secrets:** o quoting garante que um valor como `MY_SECRET=$5h4x` não seja interpretado/expandido por acaso ao round-trip de `config:edit`, e que valores com aspas ou newlines sejam preservados. É um cuidado de integridade, não de segurança em si (o valor viaja no HTTPS para o backend).

### 1.6 O `Editor` (`lib/config/util.ts`)

O `Editor` é a parte mais sofisticada deste subsystem. Ele abre o arquivo em um editor de linha (vim/emacs/etc.) e trata o ciclo de vida do processo filho de forma robusta.

**O que ele faz:**

1. **Cria um arquivo temporário** (`tmp.fileSync`) e escreve o input nele.
2. **Spawna o editor**: `process.env.VISUAL || process.env.EDITOR || 'vim'`, com `{stdio: 'inherit'}` (o editor herda stdin/stdout/stderr — o usuário vê e edita diretamente).
3. **Aguarda o editor fechar**: code `0` → sucesso; signal → erro; code não-zero → erro.
4. **Lê o resultado** do arquivo temporário.
5. **Limpa o arquivo temporário**.

**Tratamento de signals & shutdown (o ponto mais delicado):**

- O `Editor` se registra como um **shutdown participant** via `registerShutdownParticipant(interrupt)` (de `process-shutdown.ts`). Assim, quando o usuário aperta **Ctrl-C** (SIGINT), o `interrupt` é chamado.
- `interrupt` → `terminateChild()`: manda **SIGTERM** ao editor, espera 1s; se ainda estiver rodando, **SIGKILL**, espera 1s. Depois limpa o temp file.
- `process.once('exit', onExit)`: no encerramento do processo, faz `child.kill('SIGKILL')` (o exit hook não pode esperar — só envia o sinal e limpa o que pode).
- **`awaitWhileActive(operation)`**: wraps cada operação async em `Promise.race([operation, interruptionPromise])`, permitindo que uma interrupção venha durante **qualquer** boundary async (mesmo entre os passos de setup). Isso evita que o processo fique pendurado em um `await` se o usuário apertar Ctrl-C.
- **Cores de estado para cleanup**: `cleanupCompleted`, `lateChildCleanupPending`, `childExitObserved`, etc. Existem vários cenários (child sai tarde após o interrupt, interrupt durante setup, etc.) e o código rastreia cada um para garantir que o temp file é removido exatamente uma vez e que não há leaks de listeners.
- **Diagnósticos de cleanup**: se o temp file não foi removido, imprime em stderr (`writeSync(2, 'Failed to clean up temporary config file\n')`) — mas o diagnóstico **nunca** altera o comportamento de encerramento.

**Por que tão complexo?** Porque o editor é um processo filho que o usuário controla. Se o usuário apertar Ctrl-C, ou o processo morrer abruptamente, não queremos deixar:
- O editor rodando "solto".
- O arquivo temporário com o conteúdo (que contém os secrets) em disco.

Isso é um cuidado de **segurança** (não deixar secrets num temp file) e de **robustez** (não deixar processos órfãos).

---

## 2. Credenciais de autenticação (segredos locais)

Aqui o segredo é o **token/credential do usuário** para o CLI se autenticar na API Heroku. Diferente dos config vars, este é **local**.

### 2.1 Dois modos de storage

O `AccountsWrapper` (`lib/accounts/accounts.ts`) suporta dois modos, escolhidos pela config `credentialStore`:

| Modo | Onde fica o credential | Onde fica o account file |
|---|---|---|
| **Keychain** (`credentialStore` set) | OS keychain (Keychain/Keyring) | `~/.config/heroku/accounts/<name>` (só username) |
| **Netrc** (default) | `~/.netrc` | `~/.config/heroku/accounts/<name>` (username + password) |

### 2.2 Onde os arquivos ficam

- `configDir()`:
  - Se `~/.heroku` existir → **usar** (legacy).
  - Senão → `~/.config/heroku` (XDG).
- `accountsDir()`: `<configDir>/accounts`.
- Cada conta é um **arquivo YAML** com `username` (e `password`, no modo netrc).
- **`fs.chmodSync(filePath, 0o600)`** — permissão `rw` só para o owner. Isso é a proteção principal para os account files.

### 2.3 `auth:token` — imprimir o token atual

- Verifica `this.heroku.auth` (o token atual).
- `GET /oauth/authorizations` e encontra o token que corresponde.
- **Warn de expiração**: tokens têm validade de **1 ano** por padrão. O comando calcula a data de expiração (`expires_in`) e mostra um warning com `formatRelative`. Para usuários internos (`@heroku.com`) e para gerar tokens long-lived, sugere `heroku authorizations:create`.
- Imprime o token em stdout: `ux.stdout(this.heroku.auth)`.

### 2.4 `add` / `set` / `remove`

- **`add(name, username, password?)`**: cria o dir e escreve o account file (YAML) com `chmod 0600`.
- **`set(account, dataDir)`** (mudar conta atual):
  - Keychain mode: só atualiza o login state (skips netrc).
  - Netrc mode: atualiza **ambos** `api.heroku.com` e `git.heroku.com` no netrc, com login/password.
- **`remove(name)`**:
  - Keychain mode: remove do keychain (`removeAuth`) + delete o account file.
  - Netrc mode: só delete o account file.
- **`current()`**: retorna o nome da conta atual, baseado no auth entry (keychain) ou no netrc entry para `api.heroku.com`.

### 2.5 `convertRubySymbols`

Os account files podem ser escritos no formato do CLI antigo (Ruby), que usa chaves `:username` / `:password` em vez de `username` / `password`. O `convertRubySymbols` faz a tradução para compatibilidade com arquivos legados.

---

## 3. Resumo de segurança

| Item | Onde fica | Proteção |
|---|---|---|
| Config vars (segredos de app) | Backend Heroku (remote) | HTTPS; acesso via API; nenhum cache local |
| Token/credential do usuário (keychain mode) | OS keychain | keychain nativo |
| Token/credential do usuário (netrc mode) | `~/.netrc` | permissão do arquivo (netrc é `600`) |
| Account file (username+password) | `~/.config/heroku/accounts/<name>` | `chmod 0o600` |
| Config vars temporárias (config:edit) | temp file | removido ao final; `SIGKILL` no exit; diagnostic de cleanup |
| Token expiração | — | warning de 1 ano; `authorizations:create` para long-lived |

**Pontos notáveis:**

- **Segredos de app nunca são armazenados localmente** — só via API. Isso é bom (não vaza em disk) mas significa que o `config:get` sempre bate na API.
- **O token local** pode estar em `~/.netrc` (texto em claro, protegido por permissão de arquivo) ou no keychain (mais seguro). O modo é configurável.
- **O `config:edit`** trata o temp file como contendo segredos: remove com força e diagnostica falha de cleanup.
- **O quoting** (`$` não expandido) evita que segredos com `$` sejam interpretados como variáveis no round-trip.

---

## 4. Estrutura dos arquivos

```
src/commands/config/
├── index.ts      # heroku config (GET, lista)
├── set.ts        # heroku config:set (PATCH, restart)
├── get.ts        # heroku config:get (GET 1 key)
├── unset.ts      # heroku config:unset (PATCH {key: null})
└── edit.ts       # heroku config:edit (GET + editor + PATCH)

src/lib/config/
├── quote.ts      # quote() / parse() — sistema de .env quoting
└── util.ts       # Editor / EditorFactory — editor + signal handling

src/commands/auth/
└── token.ts      # heroku auth:token (imprime token + warning)

src/lib/accounts/
└── accounts.ts   # AccountsWrapper — keychain vs netrc, account files
```
