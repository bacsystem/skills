# agent-toolkit

[![Version](https://img.shields.io/github/v/tag/bacsystem/agent-toolkit?label=version&sort=semver)](https://github.com/bacsystem/agent-toolkit/tags)
[![License](https://img.shields.io/github/license/bacsystem/agent-toolkit)](./LICENSE)
[![Last commit](https://img.shields.io/github/last-commit/bacsystem/agent-toolkit)](https://github.com/bacsystem/agent-toolkit/commits/main)
[![Conventional Commits](https://img.shields.io/badge/Conventional%20Commits-1.0.0-yellow.svg)](https://www.conventionalcommits.org/)
[![Keep a Changelog](https://img.shields.io/badge/changelog-Keep%20a%20Changelog-orange.svg)](https://keepachangelog.com/)
[![Bash](https://img.shields.io/badge/Bash-3.2%2B-4EAA25?logo=gnubash&logoColor=white)](https://www.gnu.org/software/bash/)
[![Claude Code](https://img.shields.io/badge/Claude%20Code-skills-8A2BE2.svg)](https://claude.com/claude-code)
[![Gemini](https://img.shields.io/badge/Gemini%20%2F%20Antigravity-compatible-4285F4.svg)](https://antigravity.google)

Colección de skills y agentes reutilizables para **Claude Code** y **Gemini / Antigravity**.

## Descripción

Este repositorio agrupa skills y agentes reutilizables compatibles tanto con Claude Code como con Gemini (Antigravity CLI, Gemini CLI e IDE). Cada skill se
define en su propia carpeta con un archivo `SKILL.md` que incluye el frontmatter
(`name`, `description`) y las instrucciones que el asistente seguirá al invocarla.

## Instalación Rápida

Para enlazar automáticamente todas las skills y agentes en tu entorno personal:

**macOS / Linux:**
```bash
# Instala para ambos asistentes (recomendado)
./scripts/instalar.sh --all

# O por separado:
./scripts/instalar.sh --claude
./scripts/instalar.sh --gemini
```

**Windows** (PowerShell):
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\instalar.ps1 -Target all
```

Si ya lo tenías instalado de una versión anterior a la 0.4.0, vuelve a correr el instalador después de actualizar: las skills cambiaron de carpeta y los enlaces viejos quedan rotos.

Pruebas de los instaladores (carpeta temporal, no tocan `~/.claude`): `bash scripts/tests/test-instalar-skills.sh` y, en Windows, `powershell -ExecutionPolicy Bypass -File scripts\tests\test-instalar-skills.ps1`. Corren en CI (`.github/workflows/instaladores.yml`).

## Skills

| Skill | Descripción |
|---|---|
| [`docs-sync`](./skills/docs-sync) | Mantiene al día los docs que afirman un estado (roadmap, líneas «Estado:», hecho/pendiente, versiones, enlaces a issues) contra GitHub (issues, PR, tags, Project), los archivos de versión y el código: `scripts/check.sh` reporta cada desvío con `archivo:línea`, se corrige en un PR con `git-flow` y toda pregunta de estado se responde desde las fuentes en vivo |
| [`git-flow`](./skills/git-flow) | Flujo guiado de entrega: del working tree al PR (ramas, code review, Conventional Commits, SemVer y plantilla de PR) |
| [`pr-review`](./skills/pr-review) | Code review de un PR (propio o de terceros): corrección (lógica, casos borde, concurrencia, dinero y tipos), seguridad en los límites de confianza, Clean Code, SOLID, DRY y buenas prácticas, con listón estricto (corre las suites, muta el test clave, abre el radio de acción del cambio y lo deja escrito en una sección de verificación), veredicto explícito (también en la primera línea), modo corrección por ID y opción de publicarlo como comentario en GitHub (`--es`/`--en`, `--comment`) |
| [`publicar-repo`](./skills/publicar-repo) | Revisa un repo antes de hacerlo público y termina en APTO o NO APTO: secretos en los archivos y en todo el historial, archivos que no deben salir, datos personales y de clientes, y lo que GitHub también publica (issues, PR, logs de CI). Solo lee. Necesita `gitleaks` |
| [`retro`](./skills/retro) | Retrospectiva al cerrar cada lote: mide con datos de GitHub (rondas de revisión, informes de QA, hallazgos por severidad, commits de trabajo y merges, tiempo hasta el merge, y minutos y fallos de CI con el test que falló), agrupa los defectos por clase, detecta los cuellos de botella y lleva las mejoras al proyecto y a un PR a este repo |
| [`ui-ux-scout`](./skills/ui-ux-scout) | Crea y mejora componentes de khipu-design-system a partir de un estilo de Refero Styles (UUID): plan con tokens y contraste WCAG, aprobación, implementación con criterio de UI/UX, React/Next, DRY, SOLID y validación por tipo de dato, y verificación del build |

## Agentes

Equipo de agentes genéricos (tech-lead, architect, po, qa, devops y
desarrolladores por tecnología: `java-dev`, `go-dev`, `nextjs-dev`). Leen lo
propio de cada proyecto de su archivo de contexto (`GEMINI.md`, `AGENTS.md` o `CLAUDE.md`). Detalle, contrato con el proyecto e
instalación en [`agents/`](./agents).

## Hooks

[`guarda-git`](./hooks) es un hook opcional de Claude Code que bloquea `--no-verify` y
`git push --force` antes de que se ejecuten. No lo instala `instalar.sh`: se agrega con
`./scripts/instalar-hooks.sh` y se quita con `--quitar`.

## Estructura

```
agent-toolkit/
├── skills/
│   └── <nombre-skill>/
│       └── SKILL.md
├── agents/
│   ├── README.md
│   └── <nombre-agente>.md
├── hooks/
│   ├── README.md
│   └── guarda-git.py
├── scripts/          # instaladores y pruebas
├── docs/             # diseños y planes
├── README.md
├── CHANGELOG.md
├── VERSIONES.md
├── LICENSE
└── LICENCIAS-TERCEROS.md
```

## Cómo agregar una skill

1. Crea una carpeta con el nombre de la skill (en `kebab-case`) dentro de `skills/`.
2. Dentro, agrega un archivo `SKILL.md` con el frontmatter y las instrucciones.
3. Registra el cambio en el [CHANGELOG](./CHANGELOG.md) y agrega su fila en [VERSIONES](./VERSIONES.md).

## Versiones

El historial, con un resumen de cada versión, está en [VERSIONES](./VERSIONES.md). El detalle
completo está en el [CHANGELOG](./CHANGELOG.md).

## Contribuir

- Sigue [Semantic Versioning](https://semver.org/lang/es/) para las versiones.
- Documenta cada cambio relevante en el [CHANGELOG](./CHANGELOG.md), y cada versión con una fila en [VERSIONES](./VERSIONES.md). La CI falla si falta.
- La puerta de revisión de cada PR es [`/pr-review`](./skills/pr-review), con su informe publicado como comentario en el PR. CodeRabbit es una ayuda cuando hay cupo, no un requisito: llega al límite de revisiones gratis y entonces no revisa.
- Cada retrospectiva ([`retro`](./skills/retro)) abre un solo PR a este repo con todas sus mejoras genéricas para agentes y skills, en vez de uno por mejora.

## Licencia

[MIT](./LICENSE) © Christian Bacilio

Avisos de licencia de terceros: [LICENCIAS-TERCEROS](./LICENCIAS-TERCEROS.md).
