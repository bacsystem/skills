# agent-toolkit

[![Version](https://img.shields.io/github/v/tag/bacsystem/agent-toolkit?label=version&sort=semver)](https://github.com/bacsystem/agent-toolkit/tags)
[![License](https://img.shields.io/github/license/bacsystem/agent-toolkit)](./LICENSE)
[![Last commit](https://img.shields.io/github/last-commit/bacsystem/agent-toolkit)](https://github.com/bacsystem/agent-toolkit/commits/main)
[![Conventional Commits](https://img.shields.io/badge/Conventional%20Commits-1.0.0-yellow.svg)](https://www.conventionalcommits.org/)
[![Keep a Changelog](https://img.shields.io/badge/changelog-Keep%20a%20Changelog-orange.svg)](https://keepachangelog.com/)
[![Bash](https://img.shields.io/badge/Bash-3.2%2B-4EAA25?logo=gnubash&logoColor=white)](https://www.gnu.org/software/bash/)
[![Claude Code](https://img.shields.io/badge/Claude%20Code-skills-8A2BE2.svg)](https://claude.com/claude-code)
[![Gemini](https://img.shields.io/badge/Gemini%20%2F%20Antigravity-compatible-4285F4.svg)](https://antigravity.google)

Skills, agentes y hooks reutilizables para **Claude Code** y **Gemini / Antigravity**.

## Instalación

**macOS / Linux:**
```bash
git clone https://github.com/bacsystem/agent-toolkit.git
cd agent-toolkit
./scripts/instalar.sh --all      # o --claude, o --gemini
```

**Windows** (PowerShell):
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\instalar.ps1 -Target all
```

Las skills quedan enlazadas a esta carpeta, así que se actualizan con `git pull`. Vuelve a correr el
instalador cuando haya una skill nueva, y también para actualizar los agentes de Gemini, que son copias.
Abre una sesión nueva después de instalar.

Si vienes de una versión anterior a la 0.4.0, vuelve a correr el instalador: las skills cambiaron de
carpeta y los enlaces viejos quedan rotos.

## Skills

El detalle de cada una está en su `SKILL.md`.

| Skill | Qué hace | Cómo pedirlo |
|---|---|---|
| [`docs-sync`](./skills/docs-sync/SKILL.md) | Contrasta los docs que afirman un estado con GitHub y el código, y corrige los desvíos | «¿qué falta?», «¿está cerrado X?» |
| [`git-flow`](./skills/git-flow/SKILL.md) | Lleva tus cambios hasta el PR: rama, commit, versión y descripción | «crea el PR», `/git-flow` |
| [`pr-review`](./skills/pr-review/SKILL.md) | Revisa un PR a fondo y termina en un veredicto; puede publicarlo y corregir los hallazgos | `/pr-review 42 --comment` |
| [`publicar-repo`](./skills/publicar-repo/SKILL.md) | Revisa un repo antes de hacerlo público: secretos, datos privados y todo lo que GitHub expone. Necesita `gitleaks` | «¿puedo hacer público este repo?» |
| [`retro`](./skills/retro/SKILL.md) | Mide un lote de PR ya entregado, detecta los cuellos de botella y propone mejoras | «retrospectiva», `/retro` |
| [`ui-ux-scout`](./skills/ui-ux-scout/SKILL.md) | Crea y mejora componentes de `khipu-design-system` a partir de un estilo de Refero. Solo sirve en ese repo | `/ui-ux-scout <uuid>` |

## Agentes

Un equipo genérico: `tech-lead`, `architect`, `po`, `qa`, `devops`, `java-dev`, `go-dev` y
`nextjs-dev`. Cada uno lee las reglas de tu proyecto en su `CLAUDE.md`, `AGENTS.md` o `GEMINI.md`.
Detalle en [`agents/`](./agents).

## Hooks

[`guarda-git`](./hooks) bloquea `--no-verify` y `git push --force` en Claude Code. Es opcional y se
instala aparte, con `./scripts/instalar-hooks.sh`.

## Estructura

```
agent-toolkit/
├── skills/<nombre>/SKILL.md
├── agents/<nombre>.md
├── hooks/
├── scripts/          # instaladores y pruebas
└── docs/             # diseños y planes
```

## Contribuir

Las reglas del repo (idioma, versiones, pruebas y revisión) y los pasos para agregar una skill están
en [CLAUDE.md](./CLAUDE.md). El historial está en [VERSIONES](./VERSIONES.md), y el detalle de cada
cambio en el [CHANGELOG](./CHANGELOG.md).

## Licencia

[MIT](./LICENSE) © Christian Bacilio

Avisos de licencia de terceros: [LICENCIAS-TERCEROS](./LICENCIAS-TERCEROS.md).
