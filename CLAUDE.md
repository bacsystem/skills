# agent-toolkit

Skills, agentes y hooks genéricos para Claude Code y Gemini / Antigravity. El repo es **público**.

## Estructura

- `skills/<nombre>/`: `SKILL.md`, y si hace falta `references/` (se lee solo cuando toca) y `scripts/`.
  Un README propio solo si aporta algo que el `SKILL.md` no dice.
- `agents/<nombre>.md`: agentes. `agents/README.md` explica el equipo y su contrato con cada proyecto.
- `hooks/`: hooks opcionales de Claude Code. `scripts/instalar.sh` no los instala.
- `scripts/`: instaladores. Los de skills y agentes tienen versión bash y PowerShell; el de hooks,
  solo bash (macOS y Linux). Las pruebas van en `scripts/tests/`, salvo las de
  `git-flow` y `ui-ux-scout`, que están junto a su script.
- `docs/superpowers/`: diseños y planes antiguos. Son históricos: no se actualizan.

Las skills instaladas son enlaces a la copia de trabajo: cambiar de rama en ella cambia lo que usa el
asistente. Para cambios que mueven o borran skills, trabaja en un worktree aparte.

## Reglas

- **Idioma:** commits y PR en inglés; README, CHANGELOG y VERSIONES en español. Cada skill sigue en
  el idioma en que está escrita.
- **Genérico:** nada de un proyecto o cliente concreto en skills y agentes. `ui-ux-scout` es la única
  excepción.
- **Público:** sin secretos, datos de clientes, correos ni rutas personales en archivos, commits, PR
  o issues.
- **Agentes:** las partes comunes son idénticas en todos; `test-agentes.sh` lo comprueba.
- **Instaladores de skills y agentes:** un cambio en el de bash se hace también en el de PowerShell.
- **Texto adaptado de otro proyecto:** se declara en `LICENCIAS-TERCEROS.md`, con su licencia.

## Versiones

- Cada PR sube la versión: patch, o minor si es incompatible (el repo está en `0.x`).
- La versión nueva va arriba en `CHANGELOG.md` y con una fila en `VERSIONES.md`, con la misma fecha.
- `auto-tag.yml` crea el tag al mergear en `main`, con la primera versión del CHANGELOG. No lo crees
  a mano, salvo que el workflow no haya corrido o haya fallado: entonces el dueño del repo lo crea
  sobre el commit del merge, con `git tag -a vX.Y.Z -m "vX.Y.Z" <commit>` y `git push origin vX.Y.Z`.

## Pruebas

Ninguna usa la red ni toca `~/.claude` o `~/.gemini`. Corre las que cubran tu cambio; la señal de
éxito es el código de salida 0.

```bash
bash scripts/tests/test-instalar-skills.sh
bash scripts/tests/test-instalar-hooks.sh
bash scripts/tests/test-agentes.sh
bash scripts/tests/test-versiones.sh
bash scripts/tests/test-docs-sync-check.sh
bash scripts/tests/test-retro-collect.sh
bash skills/git-flow/scripts/test-next-version.sh
python3 scripts/tests/test-guarda-git.py
python3 scripts/tests/test-publicar-repo.py          # la más lenta; necesita gitleaks
node --test skills/ui-ux-scout/scripts/test-*.mjs
```

`scripts/tests/test-instalar-skills.ps1` corre en Windows, en la CI. Una prueba nueva se agrega
también a su workflow en `.github/workflows/`, en los pasos y en los filtros `paths`.

## Ramas, PR y revisión

- La rama base es `main`, y nadie sube cambios directo a ella.
- Todo PR pasa por `/pr-review`, con el informe publicado como comentario. Esto no es un permiso
  permanente: pide confirmación al dueño antes de publicar cada informe. CodeRabbit ayuda cuando tiene
  cupo; no es un requisito.
- Después de una revisión se agregan commits; no se hace rebase ni force push.
- El merge lo hace siempre el dueño del repo.
- Cada retrospectiva (`retro`) abre un solo PR con todas sus mejoras genéricas.

## Agregar una skill

1. Crea `skills/<nombre>/SKILL.md`, en `kebab-case`, con `name` y `description` en el frontmatter. La
   `description` dice cuándo usarla: es lo que lee el asistente para elegirla.
2. Agrega su fila en la tabla del README.
3. Si trae scripts, agrega sus pruebas y súmalas a la CI.
4. Sube la versión, como dice *Versiones*.
