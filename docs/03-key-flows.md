# 03 — Flows Principais

## Flow 1: `heroku auth:login` (autenticação)

```
heroku auth:login
  │
  ├── Oclif init hooks:
  │   ├── setup-otel-telemetry.ts → inicializa OTel + Sentry
  │   ├── terms-of-service.ts → verifica termos de serviço
  │   ├── configure-git-credential-manager.ts → (skipped para auth)
  │   └── version.ts → verifica versão
  │
  ├── Parse flags:
  │   ├── --browser: usa navegador SSO
  │   ├── --interactive: username/password
  │   ├── --sso: SSO enterprise
  │   └── --expires-in: duração do token
  │
  ├── prerun hook:
  │   └── collect-and-send-herokulytics.ts → coleta métricas
  │
  ├── Command.run():
  │   │
  │   ├── this.heroku.login({browser, expiresIn, method})
  │   │   ├── Se browser:
  │   │   │   ├── Abre navegador (open package)
  │   │   │   ├── Navegador → sso.heroku.com/saml (SSO)
  │   │   │   ├── SSO → cli-auth.heroku.com (OAuth callback)
  │   │   │   └── Token gerado e armazenado no credential store
  │   │   └── Se interactive:
  │   │       ├── Pede username + password
  │   │       └── cli-auth.heroku.com → token
  │   │
  │   ├── this.heroku.get('/account') → "Logged in as <email>"
  │   │
  │   ├── git.configureCredentialHelper()
  │   │   └── git config --global credential.helper <heroku git-credentials>
  │   │
  │   ├── git.eraseCredentials() → limpa credenciais antigas
  │   │
  │   └── config.runHook('recache', {type: 'login'})
  │       └── Inicializa cache de dados (apps, orgs, etc.)
  │
  ├── postrun hook:
  │   └── send-otel-telemetry.ts → envia traces OTel
  │
  └── finally hooks:
      └── send-otel-and-sentry-errors.ts → envia erros ao Sentry
```

## Flow 2: `heroku apps:create` (criar app)

```
heroku apps:create my-app
  │
  ├── Parse flags:
  │   ├── --name: nome do app
  │   ├── --org: organização
  │   ├── --buildpack: buildpack a usar
  │   └── --stack: stack (cedar/fir)
  │
  ├── Command.run():
  │   ├── Validar nome do app (formato)
  │   ├── Verificar organização (se --org)
  │   │   ├── this.heroku.get('/teams/{id}')
  │   │   └── Verificar permissão
  │   │
  │   ├── this.heroku.post('/apps', {body: {name, org, buildpack, stack}})
  │   │   ├── Platform API cria o app
  │   │   └── Retorna app com ID
  │   │
  │   └── this.log("created app: my-app")
  │
  └── Postrun/finally hooks (telemetria)
```

## Flow 3: `git push heroku main` (deploy)

```
git push heroku main
  │
  ├── Git CLI → git.heroku.com (Heroku Git)
  │   └── Credential helper: heroku git:credentials
  │       └── Busca token no credential store do SO
  │
  ├── Heroku Git:
  │   ├── Recebe o push
  │   └── Notifica Platform API
  │
  ├── Platform API:
  │   ├── Cria Build (POST /apps/{app}/builds)
  │   └── Build System inicia:
  │       ├── Cedar: buildpack → slug compiler → slug
  │       └── Fir: CNB → imagem OCI
  │
  ├── Build completo:
  │   ├── Cria Release
  │   └── Dynos executam novo build
  │
  └── CLI (se o usuário monitora):
      └── heroku apps:info / heroku logs:tail → mostra status
```

## Flow 4: `heroku logs:tail` (streaming de logs)

```
heroku logs:tail
  │
  ├── Parse: app name (posicional ou --app)
  │
  ├── Command.run():
  │   ├── this.heroku.get('/apps/{appId}/logs')
  │   │   ├── Endpoint: /apps/{appId}/logs
  │   │   ├── Protocolo: Server-Sent Events (SSE)
  │   │   └── Cliente: eventsource (dependência)
  │   │
  │   └── Stream de logs em tempo real:
  │       ├── Logs dos dynos
  │       ├── Logs de build
  │       └── Logs de add-ons
  │
  └── Ctrl+C → encerra stream
```

## Flow 5: `heroku run` (one-off dyno)

```
heroku run:bin/migrate
  │
  ├── Parse: comando a executar
  │
  ├── Command.run():
  │   ├── buildCommand: constrói o comando (prefixa 'launcher' em apps CNB)
  │   ├── Dyno class (lib/run/dyno.ts):
  │   │   ├── GET /apps/{app} → app + stack
  │   │   ├── GET /apps/{app}/formation → process types
  │   │   ├── POST /apps/{app}/dynos → cria one-off dyno (attach)
  │   │   └── Stream: logs do dyno (SSE) + notificação quando dinos sobe
  │   │
  │   └── Exibe output e exit code do comando
  │
  └── Postrun/finally hooks (telemetria)
```

## Flow 6: `heroku local:run` (execução local)

```
heroku local:run
  │
  ├── Parse flags:
  │   ├── --env: arquivo de env (default .env)
  │   └── --port: porta local
  │
  ├── Command.run():
  │   ├── load-foreman-procfile.ts → lê Procfile
  │   ├── env-file-validator.ts → valida .env
  │   │   └── Pede para criar .env se não existir
  │   │
  │   ├── fork-foreman.ts → executa Node Foreman (vendorado)
  │   │   ├── run-foreman.cjs → processa Procfile
  │   │   └── Subprocessa cada process type
  │   │
  │   └── Expõe portas localmente
  │
  └── Ctrl+C → encerra todos os processos
```

## Flow 7: Telemetria (coleta de métricas)

```
Iniciando qualquer comando:
  │
  ├── init hook: setup-otel-telemetry.ts
  │   ├── isTelemetryEnabled()? → verifica env var:
  │   │   ├── DISABLE_TELEMETRY=true → desabilita
  │   │   └── Windows: requer ENABLE_WINDOWS_TELEMETRY=true
  │   ├── Se habilitada: telemetryManager.setupTelemetry(config, options)
  │   └── globalThis.cliTelemetry = telemetryManager
  │
  ├── prerun hook: collect-and-send-herokulytics.ts
  │   ├── Coleta: comando, flags, duração, versão, OS
  │   └── Envia ao Herokulytics
  │
  ├── Durante o comando:
  │   └── OTel: captura spans/trace
  │
  ├── postrun hook: send-otel-telemetry.ts
  │   └── Envia traces via OTLP HTTP
  │
  └── finally hook: send-otel-and-sentry-errors.ts
      ├── Envia erros ao Sentry
      └── Sempre executa (mesmo em erro)
```

## Flow 8: `heroku pipelines:create`

```
heroku pipelines:create my-pipeline
  │
  ├── Parse flags: --org, --name
  │
  ├── Command.run():
  │   ├── createPipeline(name, owner, generationName='cedar')
  │   │   ├── POST /pipelines
  │   │   ├── Header: application/vnd.heroku+json; version=3.pipelines
  │   │   └── Body: {name, owner, generation: {name: 'cedar'}}
  │   │
  │   └── this.log("created pipeline: my-pipeline")
```
