# hooks

Hooks opcionales para **Claude Code**. Una skill pide; un hook impide.

## guarda-git

Se ejecuta antes de cada comando de la herramienta Bash y bloquea dos atajos:

| Atajo | Qué bloquea | Qué deja pasar |
|---|---|---|
| Saltarse los hooks del repo | `--no-verify` en `commit`, `push`, `merge`, `pull`, `rebase` y `am`; `-n` en `commit` y `am`; `-c core.hooksPath=…`; `git config core.hooksPath` vacío o `/dev/null`; `HUSKY=0`, `LEFTHOOK=0` o `SKIP=…` delante de esos subcomandos, `cherry-pick` o `revert` | `git push -n` (simulacro), `git merge -n`, `git config core.hooksPath .husky` |
| Sobrescribir la rama remota | `git push --force`, `-f`, `--mirror` y `+refspec` | `--force-with-lease` |

Lee el comando como lo haría el shell: lo encuentra dentro de cadenas (`cd x && …`),
`$(…)`, `bash -c "…"` o un heredoc hacia `bash`, y no se confunde cuando un mensaje de
commit solo lo nombra. Al bloquear, le dice a Claude que corrija la causa o te pida
ejecutarlo.

### Límites

Frena los casos comunes, no a quien quiera esquivarlo:

- No ve lo que se arma en una variable, un alias, una función, un script o una tubería
  hacia `sh`, ni un `export HUSKY=0` anterior.
- No mira dentro de `find -exec`, `git submodule foreach`, `ssh`, `docker exec`, `trap` ni
  de programas poco comunes que ejecutan a otro (`caffeinate`, `stdbuf`, `ionice`).
- `core.hooksPath` puede apuntar a otra carpeta vacía con `git config`.
- No mira `git reset --hard` ni `git clean`.
- Puede bloquear de más. Si no sabe leer un comando (una comilla sin cerrar, o comillas
  dentro de `${…}`), lo bloquea cuando parece nombrar un atajo, aunque sea en un mensaje.

La garantía real contra un force push es la protección de ramas de GitHub.

### Instalar

No lo instala `scripts/instalar.sh`; se elige aparte. Necesita `python3`
(probado desde 3.9), en macOS o Linux:

```bash
./scripts/instalar-hooks.sh            # instalar o actualizar
./scripts/instalar-hooks.sh --quitar   # quitar
```

Copia el hook a `~/.claude/hooks/` y agrega su entrada a `~/.claude/settings.json`,
con respaldo y sin tocar lo demás. Es una copia, así que hay que volver a correrlo
para actualizarlo. Vale para todos tus proyectos, desde la siguiente sesión.
Si escribiste a mano otra orden que lo usa, no la toca, y `--quitar` no borra el archivo.

Para ejecutar tú un comando bloqueado, escríbelo en el prompt con `!` delante
(`! git push --force`) o en otra terminal.

Todavía no hay versión para Windows ni para Gemini / Antigravity.

### Pruebas

```bash
python3 scripts/tests/test-guarda-git.py
bash scripts/tests/test-instalar-hooks.sh
```
