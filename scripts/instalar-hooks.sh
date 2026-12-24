#!/usr/bin/env bash
# Instala (o quita) el hook guarda-git en Claude Code. Es opcional: instalar.sh no lo llama.
#   - copia hooks/guarda-git.py a ~/.claude/hooks/
#   - agrega su entrada PreToolUse a ~/.claude/settings.json, sin tocar lo demás y con respaldo
# Es una copia y no un enlace: si el archivo faltara (otra rama, repo movido), python3
# saldría con 2 y Claude Code bloquearía todos los comandos. Para actualizar, vuelve a correrlo.
#
# Uso: scripts/instalar-hooks.sh [--quitar]
# Respeta CLAUDE_CONFIG_DIR. Solo macOS y Linux.
set -euo pipefail

quitar=0
case "${1:-}" in
  "") ;;
  --quitar) quitar=1 ;;
  *) echo "Uso: $0 [--quitar]" >&2; exit 2 ;;
esac
case "$(uname -s)" in
  MINGW* | MSYS* | CYGWIN*) echo "El hook guarda-git todavía no se instala en Windows." >&2; exit 1 ;;
esac
command -v python3 >/dev/null || { echo "Hace falta python3." >&2; exit 1; }

origen="$(cd "$(dirname "$0")/.." && pwd -P)/hooks/guarda-git.py"
base="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"

python3 -I - "$quitar" "$origen" "$base" <<'PY'
import json, os, shlex, shutil, sys, tempfile, time

quitar, origen, base = sys.argv[1] == "1", sys.argv[2], os.path.abspath(sys.argv[3])
destino = os.path.join(base, "hooks", "guarda-git.py")
ajustes = os.path.realpath(os.path.join(base, "settings.json"))
orden = "python3 -I " + shlex.quote(destino)

texto = None
datos = {}
if os.path.exists(ajustes):
    with open(ajustes, encoding="utf-8") as f:
        texto = f.read()
    try:
        datos = json.loads(texto) if texto.strip() else {}
        grupos = datos.get("hooks", {}).get("PreToolUse", [])
        if not isinstance(grupos, list) or not all(isinstance(g.get("hooks", []), list) for g in grupos):
            raise ValueError
    except (ValueError, AttributeError):
        sys.exit("No se entiende %s: no se cambió nada." % ajustes)

antes = json.dumps(datos)
grupos = datos.get("hooks", {}).get("PreToolUse", [])
propios = [h for g in grupos for h in g.get("hooks", []) if h.get("command") == orden]
if quitar and propios:
    for g in grupos:
        g["hooks"] = [h for h in g.get("hooks", []) if h.get("command") != orden]
    datos["hooks"]["PreToolUse"] = [g for g in grupos if g["hooks"]]
    if not datos["hooks"]["PreToolUse"]:
        del datos["hooks"]["PreToolUse"]
    if not datos["hooks"]:
        del datos["hooks"]
elif not quitar and not propios:
    datos.setdefault("hooks", {}).setdefault("PreToolUse", []).append(
        {"matcher": "Bash", "hooks": [{"type": "command", "command": orden, "timeout": 10}]}
    )

# Al instalar, primero el archivo; al quitar, primero los ajustes: la entrada
# nunca apunta a un archivo que no existe.
if not quitar:
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    temporal = destino + ".nuevo"
    shutil.copyfile(origen, temporal)
    os.chmod(temporal, 0o755)
    os.replace(temporal, destino)
    print("Copiado: " + destino)

if json.dumps(datos) != antes:
    if texto is not None:
        respaldo = "%s.respaldo-%s" % (ajustes, time.strftime("%Y%m%d%H%M%S"))
        shutil.copy2(ajustes, respaldo)
        print("Respaldado: " + respaldo)
    fd, temporal = tempfile.mkstemp(dir=os.path.dirname(ajustes))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(datos, f, indent=2, ensure_ascii=False)
        f.write("\n")
    if texto is not None:
        shutil.copymode(ajustes, temporal)
    os.replace(temporal, ajustes)
    print("Actualizado: " + ajustes)
else:
    print("Sin cambios en " + ajustes)

if quitar and os.path.exists(destino):
    os.remove(destino)
    print("Quitado: " + destino)
PY
echo "Abre una sesión nueva de Claude Code y comprueba los hooks con /hooks."
