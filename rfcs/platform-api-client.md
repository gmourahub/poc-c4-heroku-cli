# RFC — Platform API Client & HTTP Transport

- **Status:** Reconstructed (reverse engineering)
- **Nota:** o repositório original `heroku/rfcs` foi removido. O número original desta RFC é desconhecido. O texto foi reescrito a partir do código real do Heroku CLI v11.15.0.
- **Relacionada:** RFC 000282 (CLI Design Patterns) — item 6.1 "Cliente API (heroku-fetch)"

---

## 1. Motivação

Todos os comandos que falam com a Heroku Platform fazem isso por um único cliente HTTP (`APIClient`), que centraliza:

- autenticação (Bearer token),
- media types / `Accept` headers,
- paginação via `Range`,
- retry em autenticação,
- tipagem de respostas via `@heroku-cli/schema`.

Isso garante uma experiência consistente de erro e de dados entre centenas de comandos.

---

## 2. Design

### 2.1 Cliente único (APIClient)

O cliente é injetado na base `Command` como `this.heroku` (tipo `APIClient` de `@heroku-cli/command`). Não é criado por cada command — é compartilhado.

**Evidência:** `src/commands/apps/info.ts`:
```ts
import {APIClient} from '@heroku-cli/command'
...
async getInfo(heroku: APIClient, app: string) { ... }
```
Todos os commands chamam `this.heroku.get/post/patch/delete/request`.

### 2.2 Base URL

A base URL é `https://api.heroku.com`.

**Evidência:** `RE_ENGINEERING_REPORT.md` (§2.1) documenta que o `APIClient` usa `https://api.heroku.com` como base. Alguns comandos override o hostname (`dashboard.ts` usa `hostname: 'particleboard...'` / `'telex...'` para endpoints específicos).

### 2.3 Media types (Accept headers)

O CLI usa um conjunto de media types versionados da Heroku API v3, definidos em `src/lib/api.ts`:

| Constante | Valor |
|---|---|
| `V3_HEADER` | `application/vnd.heroku+json; version=3` |
| `SDK_HEADER` | `application/vnd.heroku+json; version=3.sdk` |
| `FILTERS_HEADER` | `${V3_HEADER}.filters` |
| `PIPELINES_HEADER` | `${V3_HEADER}.pipelines` |
| `CI_HEADER` | `${V3_HEADER}.ci` |

**Evidência:** `src/lib/api.ts`:
```ts
export const V3_HEADER = 'application/vnd.heroku+json; version=3'
export const SDK_HEADER = 'application/vnd.heroku+json; version=3.sdk'
export const FILTERS_HEADER = `${V3_HEADER}.filters`
export const PIPELINES_HEADER = `${V3_HEADER}.pipelines`
const CI_HEADER = `${V3_HEADER}.ci`
```
Usado em `createPipeline` (`headers: {Accept: PIPELINES_HEADER}`), `destroyPipeline`, etc.

### 2.4 Verbo HTTP / métodos convenciais

| Método | Uso |
|---|---|
| `heroku.get(path)` | GET (listagem, detalhe) |
| `heroku.post(path, {body})` | POST (criação) |
| `heroku.patch(path, {body})` | PATCH (atualização parcial) |
| `heroku.delete(path)` | DELETE (destruição) |
| `heroku.request(path, {method, body, headers})` | genérico (POST/DELETE com header custom) |

**Evidência:** `src/lib/api.ts`:
```ts
export function createAppSetup(heroku: APIClient, body: {body: any}) {
  return heroku.post<Heroku.AppSetup>('/app-setups', {body})
}
export function destroyPipeline(heroku: APIClient, name: any, pipelineId: any) {
  return heroku.request(`/pipelines/${pipelineId}`, {
    body: {name},
    headers: {Accept: PIPELINES_HEADER},
    method: 'DELETE',
  })
}
```

### 2.5 Autenticação (Bearer)

O cliente autentica via header `Authorization: Bearer <token>`. O token é obtido do storage de credenciais (netrc ou keychain — ver RFC `authentication-credentials`).

**Evidência:** `src/lib/accounts/accounts.ts` expõe `getStorageConfig()` e `writeLoginState()`, que alimentam o `APIClient`. O `heroku.getAuthEntry()` lê o token atual.

### 2.6 Paginação via `Range`

Para listas paginadas, o CLI usa o header `Range` com offset/límites para obter páginas.

> **Nota:** a implementação detalhada da paginação via `Range` está no cliente externo (`@heroku-cli/command` / `@heroku/http-call`). No código local, os comandos que listam chamam `this.heroku.get(...)` e o cliente cuida da paginação. A `RE_ENGINEERING_REPORT.md` confirma o uso de `Range` para paginação.

### 2.7 Tipagem via schema

Respostas são tipadas com tipos do `@heroku-cli/schema` (`Heroku.App`, `Heroku.Region`, `Heroku.Pipeline`, etc.).

**Evidência:** `src/lib/api.ts` → `heroku.post<Heroku.AppSetup>(...)`, `heroku.request<Heroku.Pipeline>(...)`. `src/commands/regions.ts` → `this.heroku.get<Heroku.Region[]>('/regions')`.

### 2.8 Retry em autenticação

O cliente faz retry quando a autenticação falha (token expirado / 401), renegociando as credenciais antes de re-tentar.

> **Nota:** implementação no pacote externo. O comportamento é documentado na `RE_ENGINEERING_REPORT.md` (retryAuth).

---

## 3. Confiança

**Alta (verificado no código local):** media types, métodos HTTP, tipagem via schema, uso do `APIClient` injetado, base URL, hostname override.

**Média:** paginação via `Range`, retry de auth, e o transporte HTTP real (`@heroku/http-call`) — comportamento descrito, implementação em pacote externo.
