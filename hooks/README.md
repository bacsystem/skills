# hooks

Hooks opcionales para **Claude Code**. Una skill pide; un hook impide.

## guarda-git

Se ejecuta antes de cada comando de la herramienta Bash y bloquea dos atajos:

| Atajo | Qué bloquea | Qué deja pasar |
|---|---|---|
| Saltarse los hooks del repo | `--no-verify` en `commit`, `push`, `merge`, `pull`, `rebase` y `am`; `-n` en `commit` y `am`; `-c core.hooksPath=…`; `HUSKY=0`, `LEFTHOOK=0` o `SKIP=…` delante de `git` | `git push -n` (simulacro), `git merge -n` |
| Sobrescribir la rama remota | `git push --force`, `-f`, `--mirror` y `+refspec` | `--force-with-lease` |

Lee el comando como lo haría el shell: lo encuentra dentro de cadenas (`cd x && …`),
`$(…)`, `bash -c "…"` o un heredoc hacia `bash`, y no se confunde cuando un mensaje de
commit solo lo nombra. Al bloquear, le dice a Claude que corrija la causa o te pida
ejecutarlo.

### Límites

Frena los casos comunes, no a quien quiera esquivarlo. No ve lo que se arma en una
variable, un alias, una función, un script o una tubería hacia `sh`, ni un
`export HUSKY=0` anterior. Tampoco mira `git reset --hard` ni `git clean`. La garantía
real contra un force push es la protección de ramas de GitHub.

### Instalar

No lo instala `scripts/instalar.sh`; se elige aparte. Necesita `python3` (3.6 o
posterior), en macOS o Linux:

```bash
./scripts/instalar-hooks.sh            # instalar o actualizar
./scripts/instalar-hooks.sh --quitar   # quitar
```

Copia el hook a `~/.claude/hooks/` y agrega su entrada a `~/.claude/settings.json`,
con respaldo y sin tocar lo demás. Es una copia, así que hay que volver a correrlo
para actualizarlo. Vale para todos tus proyectos, desde la siguiente sesión.

Para ejecutar tú un comando bloqueado, escríbelo en el prompt con `!` delante
(`! git push --force`) o en otra terminal.

Todavía no hay versión para Windows ni para Gemini / Antigravity.

### Pruebas

```bash
python3 scripts/tests/test-guarda-git.py
bash scripts/tests/test-instalar-hooks.sh
```
