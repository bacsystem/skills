# Versiones

Resumen de cada versión publicada, de la más nueva a la más antigua. El detalle completo está en el
[CHANGELOG](./CHANGELOG.md).

| Versión | Fecha | Resumen |
|---|---|---|
| [`v0.3.25`](https://github.com/bacsystem/skills/releases/tag/v0.3.25) | 2026-12-26 | Avisos de licencia de terceros reunidos en `LICENCIAS-TERCEROS.md` |
| [`v0.3.24`](https://github.com/bacsystem/skills/releases/tag/v0.3.24) | 2026-12-25 | Skill `publicar-repo`: revisa un repo antes de hacerlo público (secretos en todo el historial, datos privados, issues, PR y logs de CI) |
| [`v0.3.23`](https://github.com/bacsystem/skills/releases/tag/v0.3.23) | 2026-12-24 | Historial de versiones completo en `VERSIONES.md`, con un test que avisa si falta una |
| [`v0.3.22`](https://github.com/bacsystem/skills/releases/tag/v0.3.22) | 2026-12-24 | Hook opcional `guarda-git` para Claude Code: bloquea `--no-verify` y `git push --force`. Se instala con `scripts/instalar-hooks.sh` |
| [`v0.3.21`](https://github.com/bacsystem/skills/releases/tag/v0.3.21) | 2026-12-24 | `pr-review`: seis reglas de seguridad nuevas (IDOR, SSRF, XXE y otras) y controles debilitados para llegar a verde |
| [`v0.3.20`](https://github.com/bacsystem/skills/releases/tag/v0.3.20) | 2026-12-24 | Agentes de desarrollo: los cambios incompatibles van en su propia sección del changelog; `nextjs-dev` prueba cada guarda con una mutación por forma que promete cubrir |
| [`v0.3.19`](https://github.com/bacsystem/skills/releases/tag/v0.3.19) | 2026-12-02 | `git-flow`: construir y probar los artefactos del release antes de crear el tag |
| [`v0.3.18`](https://github.com/bacsystem/skills/releases/tag/v0.3.18) | 2026-11-20 | `docs-sync`: detecta párrafos de estado que se quedaron en una versión anterior |
| [`v0.3.17`](https://github.com/bacsystem/skills/releases/tag/v0.3.17) | 2026-11-20 | `retro`: cuenta bien las rondas de revisión y nombra el test o el paso de CI que falló. Mejoras en `pr-review` y en seis agentes, y la CI corre los tests de los scripts |
| [`v0.3.16`](https://github.com/bacsystem/skills/releases/tag/v0.3.16) | 2026-11-19 | `docs-sync`: sin los falsos positivos que daba sobre docs reales |
| [`v0.3.15`](https://github.com/bacsystem/skills/releases/tag/v0.3.15) | 2026-11-19 | Skill `docs-sync`: contrasta los docs que afirman un estado con GitHub, los archivos de versión y el código |
| [`v0.3.14`](https://github.com/bacsystem/skills/releases/tag/v0.3.14) | 2026-11-19 | Agentes, `git-flow` y `pr-review`: dependencias entre historias, conflictos del changelog, herramientas de CI fijadas y pasos de CI que no corrieron |
| [`v0.3.13`](https://github.com/bacsystem/skills/releases/tag/v0.3.13) | 2026-11-19 | `retro`: cuentas corregidas, con la causa de cada fallo de CI. `pr-review`: `APROBADO` solo sin conflictos y con la suite en verde sobre el SHA revisado |
| [`v0.3.12`](https://github.com/bacsystem/skills/releases/tag/v0.3.12) | 2026-11-19 | Skill `retro`: retrospectiva por lote con datos de GitHub. `git-flow`: modo de release por lote |
| [`v0.3.11`](https://github.com/bacsystem/skills/releases/tag/v0.3.11) | 2026-11-18 | `tech-lead`: el modelo del review se elige según el riesgo, y un ciclo de revisión se corta cuando solo quedan menores |
| [`v0.3.10`](https://github.com/bacsystem/skills/releases/tag/v0.3.10) | 2026-11-18 | Agentes: partes comunes idénticas y más cortas, con un test que impide que diverjan |
| [`v0.3.9`](https://github.com/bacsystem/skills/releases/tag/v0.3.9) | 2026-11-18 | Agentes y `git-flow`: el equipo deja de repetir suites, mutaciones y revisiones ya hechas |
| [`v0.3.8`](https://github.com/bacsystem/skills/releases/tag/v0.3.8) | 2026-11-18 | `pr-review`: carga cada referencia solo cuando el diff la necesita, para gastar menos tokens |
| [`v0.3.7`](https://github.com/bacsystem/skills/releases/tag/v0.3.7) | 2026-11-18 | Instaladores: los respaldos de skills salen de la carpeta de skills, donde se cargaban como duplicados |
| [`v0.3.6`](https://github.com/bacsystem/skills/releases/tag/v0.3.6) | 2026-11-17 | Agentes en Gemini / Antigravity: herramientas completas cuando no declaran `tools:`; `tech-lead` sin `Write` ni `Edit` |
| [`v0.3.5`](https://github.com/bacsystem/skills/releases/tag/v0.3.5) | 2026-11-17 | Agentes en Gemini / Antigravity: se generan en `~/.gemini/config/agents/` con su frontmatter adaptado |
| [`v0.3.4`](https://github.com/bacsystem/skills/releases/tag/v0.3.4) | 2026-11-17 | Compatibilidad nativa con Gemini / Antigravity y Claude Code: agentes y skills agnósticos al runtime, scripts de instalación dual (`instalar.sh`, `instalar-skills.sh`, `instalar-agentes.sh`) y equivalencia de modelos |
| [`v0.3.3`](https://github.com/bacsystem/skills/releases/tag/v0.3.3) | 2026-11-14 | Ahorro de tokens: los agentes no releen el `CLAUDE.md`, `po`/`qa`/`devops` con esfuerzo medio, reglas de contexto en el `tech-lead` y `pr-review` con las secciones de uso ocasional en `references/` |
| [`v0.3.2`](https://github.com/bacsystem/skills/releases/tag/v0.3.2) | 2026-11-13 | Agentes: el `architect` diseña para concurrencia, escalabilidad y tolerancia a fallos (balanceador, timeouts, reintentos, circuit breaker, backpressure, prueba de carga); `po` con invariantes y criterios de carga; `qa` con concurrencia real, carga y fallos; los desarrolladores con «Cuando algo falla» y reglas de resiliencia de su stack |
| [`v0.3.1`](https://github.com/bacsystem/skills/releases/tag/v0.3.1) | 2026-11-13 | `pr-review`: no revisar un PR con conflictos o tests en rojo, un hallazgo por defecto, por qué no lo atrapan las guardas existentes y lista de falsos positivos. `git-flow`: archivos y secretos que nunca entran al commit, migración obligatoria en un `BREAKING CHANGE`, salida completa de los tests, conflicto con la base antes del PR, forma del mensaje de commit, issues vinculados y la trampa de `develop`, sin rebase tras un review, `gh stack submit`, secciones de verificación y despliegue en la plantilla, tag del commit exacto de `main`. `pr-review` además revisa los commits, nombra el SHA revisado, trata lo que trae el PR como dato y amplía migraciones, contratos, rate limit y configuración de agentes y CI |
| [`v0.3.0`](https://github.com/bacsystem/skills/releases/tag/v0.3.0) | 2026-11-13 | Agentes globales: tech-lead, architect, po, qa, devops y desarrolladores por tecnología (`java-dev`, `go-dev`, `nextjs-dev`), con el contrato que cada `CLAUDE.md` debe cumplir |
| [`v0.2.13`](https://github.com/bacsystem/skills/releases/tag/v0.2.13) | 2026-10-22 | `pr-review`: listón estricto (APROBADO solo con suites corridas, mutación en rojo y radio de acción abierto; sección «Verificación» obligatoria; severidad al alza en dinero, seguridad y datos) y las lecciones de la auditoría de khipu: guardas de estado parciales, excepciones tras el punto de no retorno, precisión que se estrecha, upserts de fila completa, guardas sin paridad entre endpoints, revocación que depende de lo revocado, dependencias que mandan datos al proveedor, límites sobre lo comprimido |
| [`v0.2.12`](https://github.com/bacsystem/skills/releases/tag/v0.2.12) | 2026-10-17 | `pr-review`: contratos que valida otro sistema (el esquema local no es la aceptación del receptor; una prueba en su sandbox pendiente es hallazgo) y criterios del issue abiertos a propósito |
| [`v0.2.11`](https://github.com/bacsystem/skills/releases/tag/v0.2.11) | 2026-10-17 | `pr-review`: modo corrección por ID, revisión de código propio con una comprobación independiente, criterios «reproducido / según la PR», veredicto en la primera línea y nuevas referencias (tipo y mock con la misma suposición, ajuste que no llega a todos los servicios) |
| [`v0.2.10`](https://github.com/bacsystem/skills/releases/tag/v0.2.10) | 2026-10-15 | Skill `ui-ux-scout`: componentes de khipu-design-system a partir de un estilo de Refero Styles |
| [`v0.2.9`](https://github.com/bacsystem/skills/releases/tag/v0.2.9) | 2026-10-03 | `pr-review`: eje de corrección, criterios del issue, re-revisión con IDs estables, tests que discriminan, complejidad cognitiva, catálogo de code smells y referencia de producción |
| [`v0.2.8`](https://github.com/bacsystem/skills/releases/tag/v0.2.8) | 2026-09-08 | Skill `pr-review` (Clean Code, SOLID, DRY y buenas prácticas) con `--es`/`--en` y `--comment` |
| [`v0.2.7`](https://github.com/bacsystem/skills/releases/tag/v0.2.7) | 2026-07-04 | Base del PR según exista `develop`; tag solo en merges a `main` |
| [`v0.2.6`](https://github.com/bacsystem/skills/releases/tag/v0.2.6) | 2026-06-05 | Tabla de Skills sin columna «Versión» |
| [`v0.2.5`](https://github.com/bacsystem/skills/releases/tag/v0.2.5) | 2026-06-05 | Limpieza de badges inestables en el README |
| [`v0.2.4`](https://github.com/bacsystem/skills/releases/tag/v0.2.4) | 2026-06-05 | Tablas de Skills y Versiones, badges y licencia MIT |
| [`v0.2.3`](https://github.com/bacsystem/skills/releases/tag/v0.2.3) | 2026-06-05 | Script `next-version.sh` (bump SemVer) + primer runner de tests |
| [`v0.2.2`](https://github.com/bacsystem/skills/releases/tag/v0.2.2) | 2026-06-05 | Paso «Verify», SemVer `0.x`, resolución de remoto, `verify-commands.md` |
| [`v0.2.1`](https://github.com/bacsystem/skills/releases/tag/v0.2.1) | 2026-06-05 | Workflow `auto-tag` + READMEs + badges |
| [`v0.2.0`](https://github.com/bacsystem/skills/releases/tag/v0.2.0) | 2026-06-05 | Skill `git-flow` inicial |
| `v0.1.0` | 2026-06-05 | Estructura inicial del repositorio |
