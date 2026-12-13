# RFC — Authentication & Credential Storage

- **Status:** Reconstructed (reverse engineering)
- **Nota:** o repositório original `heroku/rfcs` foi removido. O número original desta RFC é desconhecido. O texto foi reescrito a partir do código real do Heroku CLI v11.15.0.
- **Relacionada:** RFC `platform-api-client` (Bearer token), RFC 000282 (UX/exit codes)

---

## 1. Motivação

O CLI precisa armazenar e gerenciar credenciais de login (token/passe) para os comandos que falam com a Heroku API. O design deve:

- suportar múltiplos accounts (usuários/contas),
- oferecer dois mecanismos de storage: **netrc** (default) e **keychain**,
- manter os arquivos de conta com permissões restritas,
- permitir login via browser (SSO), username/password, ou token direto.

---

## 2. Design

### 2.1 Diretoria de storage de config

A config do CLI é armazenada em um diretório dedicado:

- **Legacy:** `~/.heroku`
- **XDG (moderno):** `~/.config/heroku` (quando `XDG_CONFIG_HOME` está definido)

**Evidência:** `src/lib/accounts/accounts.ts` usa `getStorageConfig()` (de `@heroku-cli/command`) para determinar o diretório. A `RE_ENGINEERING_REPORT.md` documenta o fallback `~/.heroku` → `~/.config/heroku`.

### 2.2 Arquivos de conta (YAML)

Cada conta é armazenada como um arquivo YAML dentro do diretório de storage. O arquivo contém `username` (e opcionalmente `password`). As permissões são restritas (`0600`).

**Evidência:** `src/lib/accounts/accounts.ts`:
```ts
add(name: string, username: string, password?: string): void {
  fs.mkdirSync(this.accountsDir(), {recursive: true})
  const content: Record<string, string> = password === undefined
    ? {username}
    : {username, password}
  this.writeAccountFile(name, content)
}
```
Usa `yaml` (`parse`/`stringify`).

### 2.3 Netrc (default)

Por padrão, as credenciais ficam em `~/.netrc`, com uma entrada para `api.heroku.com` (e `git.heroku.com`). O current account é determinado por quem está configurado no netrc.

**Evidência:** `src/lib/accounts/accounts.ts`:
```ts
async currentNetrc(): Promise<null | string> {
  const netrcInstance = await this.initNetrc()
  if (netrcInstance.machines['api.heroku.com']) {
    const current = this.list().find(...)
    ...
  }
}
```
Há também `src/types/netrc-parser.d.ts` (wrapper para o parser de netrc).

### 2.4 Keychain (alternativa)

Quando o storage de credenciais é configurado para keychain (`config.credentialStore`), as credenciais ficam na keychain do SO (via `@heroku-cli/command/lib/credential-manager.js` — `removeAuth`/`getAuthEntry`). O current account é determinado pelo `account` do auth entry.

**Evidência:** `src/lib/accounts/accounts.ts`:
```ts
async current(heroku: APIClient): Promise<null | string> {
  const config = this.getStorageConfig()
  if (config.credentialStore) {
    const authEntry = await heroku.getAuthEntry()
    const current = this.list().find(a => a.username === authEntry?.account)
    return current && current.name ? current.name : null
  }
  return this.currentNetrc()
}
```

### 2.5 Comandos de auth

O espaço de comandos de auth inclui:
- `heroku auth:login` — login com credenciais (browser SSO, username/password, ou token)
- `heroku auth:logout` — remover credenciais
- `heroku auth:token` — obter/exibir token
- `heroku accounts:add` — adicionar uma conta
- `heroku accounts:list` / `accounts:remove` / `accounts:set` — gerenciar múltiplas contas

**Evidência:**
- `src/commands/auth/login.ts` — flags: `browser`, `interactive` (`-i`), `expires-in` (`-e`), `token`, `auth` (username), `password`
- `src/commands/accounts/add.ts` — `add(name, username, password?)`
- `src/lib/accounts/accounts.ts` — `IAccountsWrapper` (add, current, list, remove, set, writeLoginState)

### 2.6 `writeLoginState` / `removeAuth`

Após login, o estado é persistido via `writeLoginState(dataDir, name)`. O logout chama `removeAuth()` para remover as credenciais.

**Evidência:** `src/lib/accounts/accounts.ts` importa `writeLoginState` (de `@heroku-cli/command`) e `removeAuth` (de `@heroku-cli/command/lib/credential-manager.js`).

---

## 3. Confiança

**Alta (verificado no código local):** arquivos de conta YAML, `add()`, `current()` (netrc vs keychain), `currentNetrc()`, uso de `@heroku-cli/command` + `credential-manager`, flags de `auth:login`, `IAccountsWrapper`.

**Média:** diretório XDG vs legacy (documentado na RE report; implementação de `getStorageConfig` externa), detalhes de `writeLoginState`/`removeAuth` (externas).
