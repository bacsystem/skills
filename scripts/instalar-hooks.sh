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
import json, os, re, shlex, shutil, sys, tempfile, time

ARCHIVO = "guarda-git.py"
EN_HOOKS = "/hooks/" + ARCHIVO
quitar, origen, base = sys.argv[1] == "1", sys.argv[2], os.path.abspath(sys.argv[3])
destino = os.path.join(base, "hooks", ARCHIVO)
ajustes = os.path.realpath(os.path.join(base, "settings.json"))
orden = "python3 -I " + shlex.quote(destino)


def leer_ajustes():
    """(texto original o None, datos). Falla si no tienen la forma esperada."""
    if not os.path.exists(ajustes):
        return None, {}
    try:
        with open(ajustes, encoding="utf-8") as f:
            texto = f.read()
        datos = json.loads(texto) if texto.strip() else {}
        for g in datos.get("hooks", {}).get("PreToolUse", []):
            for h in g.get("hooks", []):
                partes(h)
        if not isinstance(datos.get("hooks", {}).get("PreToolUse", []), list):
            raise ValueError
    except (ValueError, AttributeError, TypeError):
        sys.exit("No se entiende %s: no se cambió nada." % ajustes)
    return texto, datos


def partes(h):
    """Las palabras de la orden, con ; | y & aparte."""
    lector = shlex.shlex(h.get("command", ""), posix=True, punctuation_chars=True)
    lector.whitespace_split = True
    try:
        return list(lector)
    except ValueError:  # comillas sin cerrar: no la escribió este instalador
        return []


def ruta(h):
    """La ruta a …/hooks/guarda-git.py que ejecuta, o None si el hook es de otro."""
    # No por la orden exacta: la carpeta puede venir por un enlace, o el usuario
    # pudo cambiar el intérprete.
    return next((p for p in partes(h) if p.endswith(EN_HOOKS) and p[0] in "/~$."), None)


def cubre_bash(grupo):
    matcher = grupo.get("matcher") or "*"
    try:
        return matcher == "*" or re.fullmatch(matcher, "Bash") is not None
    except re.error:
        return False


def apuntar(h):
    """Cambia solo la ruta de la orden, si no lleva ya a la copia instalada."""
    actual = ruta(h)
    if os.path.realpath(os.path.expandvars(os.path.expanduser(actual))) == os.path.realpath(destino):
        return
    for forma in (shlex.quote(actual), '"%s"' % actual, actual):
        if forma in h["command"]:
            h["command"] = h["command"].replace(forma, shlex.quote(destino))
            return
    sys.exit("Edita a mano esta orden de %s; no se cambió nada: %s" % (ajustes, h["command"]))


def agregar(datos):
    grupos = datos.setdefault("hooks", {}).setdefault("PreToolUse", [])
    propios = [(g, h) for g in grupos for h in g.get("hooks", []) if ruta(h)]
    for _, h in propios:
        apuntar(h)
    if not any(cubre_bash(g) for g, _ in propios):
        grupos.append({"matcher": "Bash", "hooks": [{"type": "command", "command": orden, "timeout": 10}]})


def sacar(datos):
    grupos = datos.get("hooks", {}).get("PreToolUse", [])
    quedan = []
    for g in grupos:
        for h in g.get("hooks", []):
            if ruta(h) and any(set(p) <= set(";|&()") for p in partes(h)):
                sys.exit("Esta orden de %s hace algo más; edítala a mano. No se cambió nada: %s" % (ajustes, h["command"]))
        ajenos = [h for h in g.get("hooks", []) if not ruta(h)]
        if ajenos or len(ajenos) == len(g.get("hooks", [])):
            if "hooks" in g:
                g["hooks"] = ajenos
            quedan.append(g)
    if len(quedan) < len(grupos):
        datos["hooks"]["PreToolUse"] = quedan
        if not quedan:
            del datos["hooks"]["PreToolUse"]
        if not datos["hooks"]:
            del datos["hooks"]


def preparar(datos, texto):
    """Escribe los ajustes nuevos en un temporal: si falla, aún no cambió nada."""
    fd, temporal = tempfile.mkstemp(dir=os.path.dirname(ajustes))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(datos, f, indent=2, ensure_ascii=False)
            f.write("\n")
        if texto is not None:
            shutil.copymode(ajustes, temporal)
    except BaseException:
        os.remove(temporal)
        raise
    return temporal


def respaldar():
    base_nombre = respaldo = "%s.respaldo-%s" % (ajustes, time.strftime("%Y%m%d%H%M%S"))
    n = 1
    while os.path.exists(respaldo):
        n += 1
        respaldo = "%s-%d" % (base_nombre, n)
    shutil.copy2(ajustes, respaldo)
    print("Respaldado: " + respaldo)


def nombrado():
    """Los ajustes con un hook que aún lo ejecuta: borrarlo bloquearía todo Bash."""
    encontrados = []
    for nombre in ("settings.json", "settings.local.json"):
        archivo = os.path.join(base, nombre)
        if not os.path.exists(archivo):
            continue
        with open(archivo, encoding="utf-8", errors="replace") as f:
            texto = f.read()
        try:
            texto = json.dumps(json.loads(texto).get("hooks"))
        except (ValueError, AttributeError):
            pass  # ilegible: se busca en todo el texto
        if EN_HOOKS in texto:
            encontrados.append(archivo)
    return encontrados


def main():
    texto, datos = leer_ajustes()
    antes = json.dumps(datos)
    (sacar if quitar else agregar)(datos)
    cambia = json.dumps(datos) != antes

    if not quitar:
        os.makedirs(base, exist_ok=True)
    temporal = preparar(datos, texto) if cambia else None
    try:
        # Al instalar, primero el archivo; al quitar, primero los ajustes: la
        # entrada nunca apunta a un archivo que no existe.
        if not quitar:
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            shutil.copyfile(origen, destino + ".nuevo")
            os.chmod(destino + ".nuevo", 0o755)
            os.replace(destino + ".nuevo", destino)
            print("Copiado: " + destino)
        if cambia:
            if texto is not None:
                respaldar()
            os.replace(temporal, ajustes)
            temporal = None
            print("Actualizado: " + ajustes)
        else:
            print("Sin cambios en " + ajustes)
    finally:
        if temporal:
            os.remove(temporal)

    if quitar and os.path.exists(destino):
        if nombrado():
            sys.exit("No se borró %s: todavía lo nombra %s. Quita esa entrada y repite." % (destino, ", ".join(nombrado())))
        os.remove(destino)
        print("Quitado: " + destino)


try:
    main()
except (OSError, ValueError) as e:
    sys.exit("No se pudo completar: %s" % e)
PY
echo "Abre una sesión nueva de Claude Code y comprueba los hooks con /hooks."
