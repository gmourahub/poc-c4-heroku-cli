# RFCs do Heroku CLI — reescritas por engenharia reversa

> **Importante (origem):** o repositório original de RFCs (`https://github.com/heroku/rfcs`) foi **removido** — a API do GitHub e o Wayback Machine retornam 404 / sem snapshots. Portanto, **não é possível recuperar o texto original** das RFCs.

As RFCs neste diretório foram **reescritas a partir da engenharia reversa** do código-fonte real do Heroku CLI **v11.15.0** (`/home/hermes/heroku-cli`), e do único artefato local que preserva conteúdo de uma RFC — o `AGENTS.md` do repo do CLI (que declara ser *"derived from RFC 000282"*).

Cada RFC cita explicitamente os **arquivos de código** que confirmam o padrão, e lista sua **confiança** (Alta/Média) no final.

---

## Como ler esta collection

- **Verificado no código local** = o comportamento está diretamente confirmável nos arquivos de `src/` deste repo.
- **Médio (documento externo)** = o comportamento é descrito, mas a implementação está em pacotes externos (`@heroku-cli/command`, `@heroku/heroku-cli-util`, `@heroku/http-call`, `@oclif/core`, etc.) que não estão neste repo.
- **Confiança** = nível de certeza de que o conteúdo reflete o código real.

---

## Índice das RFCs

| RFC | Título | Status | Confiança |
|---|---|---|---|
| [000282-cli-design-patterns.md](000282-cli-design-patterns.md) | CLI Design Patterns and Best Practices | Approved (real — via `AGENTS.md`) | Alta |
| [platform-api-client.md](platform-api-client.md) | Platform API Client & HTTP Transport | Reconstructed | Alta/Média |
| [authentication-credentials.md](authentication-credentials.md) | Authentication & Credential Storage | Reconstructed | Alta/Média |
| [command-architecture.md](command-architecture.md) | Command Architecture (oclif) | Reconstructed | Alta/Média |
| [telemetry-observability.md](telemetry-observability.md) | Telemetry & Observability | Reconstructed | Alta/Média |
| [mcp-server.md](mcp-server.md) | MCP Server Exposure | Reconstructed | Alta/Média |

---

## Por que os números estão assim?

- **`000282`** é o único número **real e verificável** — ele é referenciado por `AGENTS.md` (`https://github.com/heroku/rfcs/blob/main/approved/000282-CLI-Design-Patterns.md`).
- As outras cinco RFCs **não têm número original conhecido** (o repositório foi removido antes de poder ser clonado). Elas são **reconstruções** do design que o CLI realmente implementa, nomeadas por título descritivo em vez de um número sequencial fictício.

---

## Metodologia da engenharia reversa

1. **Descobrir a origem das RFCs** — `AGENTS.md` → `RFC 000282` → `heroku/rfcs` (404, removido).
2. **Inventariar o código** — 360 arquivos de comando em `src/commands/` (40 topics), hooks, lib, `package.json` (oclif config), deps.
3. **Verificar padrões no código** — para cada padrão descrito, localizar os arquivos que o implementam (grep + leitura).
4. **Reescrever** — cada RFC documenta: motivação, design (com citações de código), e confiança.

### Cobertura de comandos

- `src/commands/` → **360 arquivos TS** em **40 topics** (apps, auth, config, data, etc.)
- Verificação de padrões (contagens de grep):
  - `ux.action.start` → 217 hits / 167 files
  - `hux.confirm` (via `ConfirmCommand`) → 44 hits / 37 files
  - `hux.table` → 56 hits / 50 files
  - `ux.error` → 201 hits / 108 files
  - `multiple: true` (oclif) → 7 hits / 5 files (todos em `data/pg/*`)
  - `hux.styledObject` → 39 hits / 38 files
  - `cli-progress` → 30 hits / 20 files
  - `color.app` → 179 hits / 107 files

---

## Limitações e open questions

- **Não há `node_modules`** neste checkout — a implementação de `APIClient`, `@heroku-cli/command`, `@heroku/heroku-cli-util` e `@oclif/core` não está local. Onde necessário, isso é marcado como "Médio".
- O **número original** das RFCs 2–6 é desconhecido (repositório removido).
- O conteúdo de **`000282`** é o que o `AGENTS.md` preserva — pode ser uma versão resumida/derivada do original completo.
