#!/usr/bin/env python3
"""Gera os diagramas C4 (SVG/HTML) do Heroku CLI.

Executar: python3 scripts/gen-diagrams.py  (gera c4/C4-0[1-3].html)
"""
import html as htmlmod
import os

COLORS = {
    "frontend": ("rgba(8, 51, 68, 0.4)", "#22d3ee"),
    "backend": ("rgba(6, 78, 59, 0.4)", "#34d399"),
    "database": ("rgba(76, 29, 149, 0.4)", "#a78bfa"),
    "cloud": ("rgba(120, 53, 15, 0.3)", "#fbbf24"),
    "security": ("rgba(136, 19, 55, 0.4)", "#fb7185"),
    "external": ("rgba(30, 41, 59, 0.5)", "#94a3b8"),
    "message": ("rgba(251, 146, 60, 0.3)", "#fb923c"),
}

TEMPLATE = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title}</title>
  <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600;700&display=swap" rel="stylesheet">
  <style>
    * {{ margin: 0; padding: 0; box-sizing: border-box; }}
    body {{ font-family: 'JetBrains Mono', monospace; background: #020617; min-height: 100vh; padding: 2rem; color: white; }}
    .container {{ max-width: 1240px; margin: 0 auto; }}
    .header {{ margin-bottom: 2rem; }}
    .header-row {{ display: flex; align-items: center; gap: 1rem; margin-bottom: 0.5rem; }}
    .pulse-dot {{ width: 12px; height: 12px; background: #22d3ee; border-radius: 50%; animation: pulse 2s infinite; }}
    @keyframes pulse {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.5; }} }}
    h1 {{ font-size: 1.5rem; font-weight: 700; letter-spacing: -0.025em; }}
    .subtitle {{ color: #94a3b8; font-size: 0.875rem; margin-left: 1.75rem; }}
    .diagram-container {{ background: rgba(15, 23, 42, 0.5); border-radius: 1rem; border: 1px solid #1e293b; padding: 1.5rem; overflow-x: auto; }}
    svg {{ width: 100%; min-width: 900px; display: block; }}
    .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 1rem; margin-top: 2rem; }}
    .card {{ background: rgba(15, 23, 42, 0.5); border-radius: 0.75rem; border: 1px solid #1e293b; padding: 1.25rem; }}
    .card-header {{ display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.75rem; }}
    .card-dot {{ width: 8px; height: 8px; border-radius: 50%; }}
    .card-dot.cyan {{ background: #22d3ee; }}
    .card-dot.emerald {{ background: #34d399; }}
    .card-dot.violet {{ background: #a78bfa; }}
    .card-dot.amber {{ background: #fbbf24; }}
    .card-dot.rose {{ background: #fb7185; }}
    .card-dot.orange {{ background: #fb923c; }}
    .card h3 {{ font-size: 0.875rem; font-weight: 600; }}
    .card ul {{ list-style: none; color: #94a3b8; font-size: 0.75rem; }}
    .card li {{ margin-bottom: 0.375rem; }}
    .footer {{ text-align: center; margin-top: 1.5rem; color: #475569; font-size: 0.75rem; }}
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <div class="header-row">
        <div class="pulse-dot"></div>
        <h1>{title}</h1>
      </div>
      <p class="subtitle">{subtitle}</p>
    </div>
    <div class="diagram-container">
      <svg viewBox="{viewbox}">
        <defs>
          <marker id="arrowhead" markerWidth="10" markerHeight="7" refX="9" refY="3.5" orient="auto">
            <polygon points="0 0, 10 3.5, 0 7" fill="#64748b" />
          </marker>
          <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse">
            <path d="M 40 0 L 0 0 0 40" fill="none" stroke="#1e293b" stroke-width="0.5"/>
          </pattern>
        </defs>
        <rect width="100%" height="100%" fill="url(#grid)" />
{svg}
      </svg>
    </div>
    <div class="cards">
{cards}
    </div>
    <p class="footer">{footer}</p>
  </div>
</body>
</html>
"""


def box(x, y, w, h, name, sub, color, sub2=None, sub3=None):
    fill, stroke = COLORS[color]
    cx = x + w / 2
    s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>'
    s += f'<text x="{cx}" y="{y + 20}" fill="white" font-size="11" font-weight="600" text-anchor="middle">{htmlmod.escape(name)}</text>'
    s += f'<text x="{cx}" y="{y + 36}" fill="#94a3b8" font-size="9" text-anchor="middle">{htmlmod.escape(sub)}</text>'
    if sub2:
        s += f'<text x="{cx}" y="{y + 52}" fill="#94a3b8" font-size="9" text-anchor="middle">{htmlmod.escape(sub2)}</text>'
    if sub3:
        s += f'<text x="{cx}" y="{y + 68}" fill="#94a3b8" font-size="9" text-anchor="middle">{htmlmod.escape(sub3)}</text>'
    return s


def arrow(x1, y1, x2, y2, color="#64748b", label=None, dash=False, lx=None, ly=None):
    d = ' stroke-dasharray="5,5"' if dash else ""
    s = f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="1.5" marker-end="url(#arrowhead)"{d}/>'
    if label:
        lx = lx if lx is not None else (x1 + x2) / 2
        ly = ly if ly is not None else (y1 + y2) / 2 - 6
        s += f'<text x="{lx}" y="{ly}" fill="#94a3b8" font-size="9" text-anchor="middle">{htmlmod.escape(label)}</text>'
    return s


def boundary(x, y, w, h, label, color="#fbbf24", dash="8,4", rx=12):
    s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="transparent" stroke="{color}" stroke-width="1" stroke-dasharray="{dash}"/>'
    s += f'<text x="{x + 12}" y="{y + 18}" fill="{color}" font-size="10" font-weight="600">{htmlmod.escape(label)}</text>'
    return s


def legend(x, y, items):
    s = f'<text x="{x}" y="{y}" fill="white" font-size="10" font-weight="600">Legend</text>'
    yy = y + 16
    for color, label in items:
        fill, stroke = COLORS[color]
        s += f'<rect x="{x}" y="{yy}" width="16" height="10" rx="2" fill="{fill}" stroke="{stroke}" stroke-width="1"/>'
        s += f'<text x="{x + 22}" y="{yy + 8}" fill="#94a3b8" font-size="8">{label}</text>'
        yy += 16
    return s


def card(dot, title, items):
    lis = "".join(f"          <li>&bull; {it}</li>\n" for it in items)
    return f"""      <div class="card">
        <div class="card-header">
          <div class="card-dot {dot}"></div>
          <h3>{title}</h3>
        </div>
        <ul>
{lis}      </ul>
      </div>
"""


def page(title, subtitle, viewbox, svg, cards, footer, path):
    html = TEMPLATE.format(
        title=title, subtitle=subtitle, viewbox=viewbox, svg=svg,
        cards="".join(cards), footer=footer,
    )
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(html)
    print("wrote", path)


def L1():
    s = ""
    # Boundaries (drawn first, arrows over them, boxes over arrows)
    s += boundary(530, 50, 510, 590, "Heroku Platform")
    # Users
    s += box(40, 60, 150, 64, "Heroku Team", "platform / support", "external")
    s += box(40, 140, 150, 64, "Developer", "terminal / bash", "external")
    # CLI
    s += box(270, 170, 170, 110, "Heroku CLI", "Node.js + TypeScript", "frontend", "Oclif framework", "v11.15.0")
    # Platform boxes
    s += box(560, 80, 180, 64, "Platform API", "api.heroku.com", "backend")
    s += box(810, 80, 180, 64, "Web App", "heroku.com", "frontend")
    s += box(560, 180, 180, 64, "Heroku Git", "git.heroku.com", "backend")
    s += box(810, 180, 180, 64, "Auth / Identity", "cli-auth / SSO", "security")
    s += box(560, 280, 180, 64, "Build System", "builds + buildpacks", "backend")
    s += box(810, 280, 180, 64, "Buildpack Registry", "buildpack catalog", "backend")
    s += box(560, 380, 180, 64, "Dynos (Runtime)", "virtualized containers", "backend")
    s += box(810, 380, 180, 64, "HTTP Router", "load balancing", "backend")
    s += box(560, 480, 180, 64, "Logplex", "centralized logging", "backend")
    s += box(810, 480, 180, 64, "Add-ons", "Postgres, Redis, ...", "database")
    # Arrows (behind boxes)
    s += arrow(190, 92, 560, 112, "#94a3b8", "platform")
    s += arrow(190, 172, 270, 172, "#22d3ee", "CLI commands", lx=230, ly=164)
    s += arrow(440, 200, 560, 112, "#22d3ee", "HTTPS API v3", lx=495, ly=155)
    s += arrow(440, 230, 560, 212, "#22d3ee", "git push/pull", lx=500, ly=222)
    s += arrow(440, 260, 810, 212, "#fb7185", "OAuth", dash=True, lx=625, ly=237)
    s += arrow(810, 112, 740, 112, "#22d3ee", "API")
    s += arrow(650, 144, 650, 280, "#34d399", "build", lx=660, ly=212)
    s += arrow(740, 312, 810, 312, "#34d399", "buildpacks")
    s += arrow(650, 344, 650, 380, "#34d399", "release", lx=660, ly=362)
    s += arrow(740, 412, 810, 412, "#34d399", "register")
    s += arrow(650, 444, 650, 480, "#34d399", "logs", lx=660, ly=462)
    s += arrow(740, 444, 810, 512, "#34d399", "data")
    s += legend(40, 660, [
        ("frontend", "Frontend / CLI"),
        ("backend", "Backend / Service"),
        ("database", "Data / Add-on"),
        ("security", "Security / Auth"),
        ("external", "External / User"),
    ])
    cards = [
        card("cyan", "Heroku CLI", [
            "Cliente terminal (bash) para gerenciar a plataforma Heroku.",
            "Conecta-se via HTTPS (API v3) e git (git.heroku.com).",
            "Autenticação OAuth: browser, interativa ou SSO (SAML).",
        ]),
        card("amber", "Plataforma Heroku", [
            "API REST (api.heroku.com, JSON v3) e app web (heroku.com).",
            "Build system com buildpacks (slug) e Cloud Native (OCI).",
            "Dynos: containers virtualizados com filesystem efêmero.",
        ]),
        card("violet", "Dados e observabilidade", [
            "Add-ons gerenciados: Postgres, Redis, etc.",
            "Logplex: agregação centralizada de logs.",
            "HTTP Router: load balancing para dynos web.",
        ]),
    ]
    page(
        "Heroku CLI — C4 Level 1 (Context)",
        "Contexto do sistema: usuário, CLI e os sistemas externos da plataforma Heroku",
        "0 0 1100 760", s, cards,
        "Heroku CLI • C4 Context • baseado em heroku/cli v11.15.0 + devcenter.heroku.com",
        "/home/hermes/heroku-cli-architecture/c4/C4-01-Context.html",
    )


def L2():
    s = ""
    s += boundary(30, 60, 300, 700, "Developer Machine", color="#94a3b8", dash="8,4")
    s += boundary(380, 60, 460, 700, "Heroku Platform")
    # Machine
    s += box(55, 100, 250, 110, "Heroku CLI", "Node.js 18+ • TypeScript", "frontend", "@oclif/core v4", "bin/run.js")
    s += box(55, 230, 250, 60, "Git", "git CLI", "external")
    s += box(55, 310, 250, 60, "Source Repository", "local .git", "external")
    s += box(55, 390, 250, 70, "Credential Store", "Keychain / Secret Service", "security")
    # Platform
    s += box(410, 100, 180, 64, "Platform API", "api.heroku.com", "backend")
    s += box(620, 100, 180, 64, "Web App", "heroku.com", "frontend")
    s += box(410, 185, 180, 64, "Heroku Git", "git.heroku.com", "backend")
    s += box(620, 185, 180, 64, "Auth Service", "cli-auth / SSO", "security")
    s += box(410, 270, 180, 64, "Build System", "builds • buildpacks", "backend")
    s += box(620, 270, 180, 64, "Buildpack Registry", "buildpack catalog", "backend")
    s += box(410, 355, 180, 64, "Dynos Runtime", "virtualized containers", "backend")
    s += box(620, 355, 180, 64, "HTTP Router", "load balancing", "backend")
    s += box(410, 440, 180, 64, "Logplex", "centralized logging", "backend")
    s += box(620, 440, 180, 64, "Add-ons", "Postgres • Redis", "database")
    # External
    s += box(900, 100, 240, 64, "GitHub", "source repos", "external")
    # Arrows
    s += arrow(305, 155, 410, 132, "#22d3ee", "HTTPS API v3", lx=357, ly=128)
    s += arrow(305, 260, 410, 217, "#22d3ee", "push/pull")
    s += arrow(305, 200, 620, 217, "#fb7185", "OAuth", dash=True, lx=460, ly=196)
    s += arrow(230, 210, 230, 390, "#94a3b8", "token", lx=242, ly=300)
    s += arrow(620, 132, 590, 132, "#22d3ee", "API")
    s += arrow(500, 164, 500, 185, "#34d399", "repo", lx=510, ly=175)
    s += arrow(500, 164, 500, 270, "#34d399", "build", lx=510, ly=220)
    s += arrow(590, 302, 620, 302, "#34d399", "buildpacks")
    s += arrow(500, 334, 500, 355, "#34d399", "release", lx=510, ly=345)
    s += arrow(590, 387, 620, 387, "#34d399", "register")
    s += arrow(500, 419, 500, 440, "#34d399", "logs", lx=510, ly=430)
    s += arrow(590, 419, 620, 472, "#34d399", "data")
    s += arrow(900, 132, 590, 217, "#94a3b8", "push (GitHub)", lx=760, ly=150)
    s += legend(40, 780, [
        ("frontend", "Frontend / CLI"),
        ("backend", "Backend / Service"),
        ("database", "Data / Add-on"),
        ("security", "Security / Auth"),
        ("external", "External / User"),
    ])
    cards = [
        card("cyan", "Cliente (máquina do dev)", [
            "Heroku CLI em Node.js/TypeScript com framework Oclif.",
            "Git como transporte de deploy; credential store do SO.",
            "Repositório local de source code (o .git do app).",
        ]),
        card("amber", "Plataforma Heroku", [
            "API REST + web app como front-end de controle.",
            "Build system: buildpacks clássicos (slug) e CNB (OCI).",
            "Dynos executam o release; router distribui o tráfego HTTP.",
        ]),
        card("violet", "Integração", [
            "GitHub: deploy direto via repositório ou CI.",
            "Auth Service: OAuth 2.0 + SAML (SSO) para orgs.",
            "Add-ons: Postgres/Redis etc. conectados ao app.",
        ]),
    ]
    page(
        "Heroku CLI — C4 Level 2 (Containers)",
        "Conteúes do sistema: CLI na máquina do dev, plataforma Heroku e GitHub",
        "0 0 1200 890", s, cards,
        "Heroku CLI • C4 Containers • heroku/cli v11.15.0 + devcenter.heroku.com",
        "/home/hermes/heroku-cli-architecture/c4/C4-02-Containers.html",
    )


def L3():
    s = ""
    s += boundary(30, 40, 740, 820, "Heroku CLI (Node.js + TypeScript)", color="#94a3b8")
    # Internal components
    s += box(60, 80, 310, 100, "Command Layer", "47 topics • 360 commands", "frontend", "src/commands/", "apps, auth, git, local, ps, ...")
    s += box(410, 80, 310, 70, "Oclif Core (framework)", "@oclif/core v4", "external", "execução • flags • args", "help • completion")
    s += box(410, 170, 310, 90, "API Client", "@heroku-cli/command", "backend", "Platform API v3 • Bearer", "request-id tracking")
    s += box(60, 210, 310, 100, "Auth & Credentials", "browser • interactive • SSO", "security", "OS keychain • netrc", "cli-auth.heroku.com")
    s += box(410, 280, 310, 90, "Git Integration", "git:credentials helper", "backend", "git.heroku.com", "push/pull/clone")
    s += box(60, 330, 310, 100, "Telemetry", "OTel • Herokulytics • Sentry", "message", "hooks: init/prerun/postrun", "OTLP HTTP exporter")
    s += box(410, 390, 310, 100, "Local Execution", "heroku local:run", "frontend", "node-foreman • Procfile", "process types locais")
    s += box(60, 460, 310, 100, "Config & State", "~/.config/heroku (XDG)", "database", "recache • settings", "data dir")
    s += box(410, 510, 310, 100, "Plugins", "@oclif/plugin-*", "external", "help • update • search", "plugin-not-found")
    s += box(60, 590, 310, 80, "Notifications", "@heroku-cli/notifications", "external", "notificações no terminal")
    s += box(410, 630, 310, 80, "i18n / nls", "locale strings", "external", "traduções de comandos")
    s += box(60, 690, 310, 80, "Self-Update", "heroku update", "external", "brew • npm", "changelog")
    # External systems the CLI talks to
    s += box(820, 100, 300, 90, "Heroku Platform API", "api.heroku.com", "backend", "v3 JSON", "auth • apps • releases")
    s += box(820, 220, 300, 90, "Heroku Git", "git.heroku.com", "backend", "HTTPS", "repo per app")
    s += box(820, 340, 300, 90, "Auth Service", "cli-auth.heroku.com", "security", "OAuth 2.0", "SAML SSO")
    s += box(820, 460, 300, 90, "Build System", "builds + buildpacks", "backend", "buildpack registry")
    s += box(820, 580, 300, 90, "Dynos Runtime", "SSH (ps:exec)", "backend", "dyno access")
    s += box(820, 700, 300, 70, "Telemetry Endpoint", "OTLP HTTP", "message", "traces")
    # Arrows
    s += arrow(410, 115, 370, 115, "#94a3b8", "framework")
    s += arrow(370, 150, 410, 215, "#22d3ee", "HTTP")
    s += arrow(370, 170, 410, 315, "#22d3ee", "git")
    s += arrow(370, 180, 410, 440, "#22d3ee", "local")
    s += arrow(215, 180, 215, 210, "#fb7185", "login")
    s += arrow(720, 215, 820, 145, "#22d3ee", "HTTPS")
    s += arrow(720, 325, 820, 265, "#22d3ee", "HTTPS")
    s += arrow(370, 255, 820, 385, "#fb7185", "OAuth", dash=True, lx=590, ly=315)
    s += arrow(720, 250, 820, 505, "#22d3ee", "builds", lx=775, ly=380)
    s += arrow(370, 195, 820, 625, "#94a3b8", "SSH exec", dash=True, lx=600, ly=430)
    s += arrow(370, 380, 820, 735, "#fb923c", "OTLP", lx=600, ly=560)
    s += legend(40, 880, [
        ("frontend", "Frontend / CLI"),
        ("backend", "Backend / Service"),
        ("database", "State / Data"),
        ("security", "Security / Auth"),
        ("external", "External / Framework"),
        ("message", "Telemetry / Bus"),
    ])
    cards = [
        card("cyan", "Camada de comandos", [
            "360 comandos em 47 topics (src/commands/).",
            "Cada comando é uma class Oclif com flags/args.",
            "Exemplos: apps:create, git:push, local:run, ps:exec.",
        ]),
        card("emerald", "Integração com a plataforma", [
            "API Client: HTTPS + Bearer token, API v3 JSON.",
            "Git Integration: credential helper (heroku git:credentials).",
            "Auth: OAuth browser/interactive/SSO + storage por OS.",
        ]),
        card("orange", "Telemetria e estado", [
            "OTel traces via OTLP HTTP + Herokulytics + Sentry.",
            "Hooks: init, prerun, postrun, finally.",
            "Estado local em ~/.config/heroku (XDG config dir).",
        ]),
    ]
    page(
        "Heroku CLI — C4 Level 3 (Components)",
        "Componentes internos do Heroku CLI e os serviços externos com os quais ele conversa",
        "0 0 1200 1000", s, cards,
        "Heroku CLI • C4 Components • heroku/cli v11.15.0 + devcenter.heroku.com",
        "/home/hermes/heroku-cli-architecture/c4/C4-03-Components.html",
    )


if __name__ == "__main__":
    L1()
    L2()
    L3()
