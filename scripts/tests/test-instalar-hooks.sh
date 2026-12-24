#!/usr/bin/env bash
# Prueba scripts/instalar-hooks.sh en una carpeta temporal: nunca toca ~/.claude.
# Uso: scripts/tests/test-instalar-hooks.sh
set -u
instalador="$(cd "$(dirname "$0")/.." && pwd)/instalar-hooks.sh"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
fallos=0
ok() { # $1 = nombre, resto = comando que debe dar 0
  local n="$1"; shift
  if "$@" >/dev/null 2>&1; then echo "PASS: $n"; else echo "FALLA: $n"; fallos=$((fallos + 1)); fi
}
instalar() { CLAUDE_CONFIG_DIR="$base" bash "$instalador" "$@" >"$tmp/salida" 2>&1; }
orden() { jq -r '.hooks.PreToolUse[]?.hooks[]? | select(.command | contains("guarda-git")) | .command' "$base/settings.json"; }
respaldos() { find "$base" -name 'settings.json.respaldo-*' | wc -l | tr -d ' '; }

base="$tmp/con espacio"
ok "instala sin settings.json previo" instalar
ok "copia el hook" test -f "$base/hooks/guarda-git.py"
ok "la copia no es un enlace" test ! -L "$base/hooks/guarda-git.py"
echo '{"tool_name":"Bash","tool_input":{"command":"git push --force"}}' | bash -c "$(orden)" >/dev/null 2>&1
ok "la orden instalada bloquea, con espacios en la ruta" test $? -eq 2
echo '{"tool_name":"Bash","tool_input":{"command":"git status"}}' | bash -c "$(orden)" >/dev/null 2>&1
ok "la orden instalada deja pasar" test $? -eq 0

ok "se registra para Bash y con tiempo de sobra" jq -e '.hooks.PreToolUse == [{"matcher": "Bash", "hooks": [{"type": "command", "command": .hooks.PreToolUse[0].hooks[0].command, "timeout": 10}]}]' "$base/settings.json"

base="$tmp/previo"; mkdir -p "$base"
printf '%s\n' '{"model": "opus", "ñ": "á", "hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "a"}]}],' \
  '"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "otro"}]}]}}' >"$base/settings.json"
chmod 640 "$base/settings.json"; cp "$base/settings.json" "$tmp/original.json"
ok "instala sobre ajustes existentes" instalar
ok "conserva lo demás" jq -e '.model == "opus" and ."ñ" == "á" and .hooks.SessionStart[0].hooks[0].command == "a" and .hooks.PreToolUse[0].hooks[0].command == "otro"' "$base/settings.json"
ok "deja un respaldo" test "$(respaldos)" = 1
ok "conserva los permisos" test -n "$(find "$base/settings.json" -perm 640)"
instalar
ok "repetir no duplica la entrada" test "$(orden | wc -l | tr -d ' ')" = 1
ok "repetir no respalda de nuevo" test "$(respaldos)" = 1
ok "quita" instalar --quitar
ok "quitar deja los ajustes como estaban" test "$(jq -S . "$base/settings.json")" = "$(jq -S . "$tmp/original.json")"
ok "quitar borra el archivo" test ! -e "$base/hooks/guarda-git.py"

base="$tmp/roto"; mkdir -p "$base"; echo '{ roto' >"$base/settings.json"
instalar; codigo=$?
ok "con ajustes ilegibles falla" test "$codigo" -ne 0
ok "y no cambia los ajustes" test "$(cat "$base/settings.json")" = '{ roto'
ok "ni copia el hook" test ! -e "$base/hooks"

base="$tmp/enlace"; mkdir -p "$base" "$tmp/dotfiles"; echo '{}' >"$tmp/dotfiles/s.json"; ln -s "$tmp/dotfiles/s.json" "$base/settings.json"
instalar
ok "settings.json enlazado sigue enlazado" test -L "$base/settings.json"
ok "y recibe la entrada" test -n "$(orden)"

# Una entrada que apunta a un archivo borrado bloquearía todos los comandos Bash.
base="$tmp/real"; mkdir -p "$base"; instalar
ln -s "$base" "$tmp/alias"; base="$tmp/alias"
ok "quita por una ruta enlazada" instalar --quitar
ok "y no deja la entrada" test -z "$(orden)"
instalar
jq '.hooks.PreToolUse[0].hooks[0].command |= sub("^python3"; "/usr/bin/python3")' "$base/settings.json" >"$tmp/editado"; cat "$tmp/editado" >"$base/settings.json"
instalar
ok "reinstalar respeta la orden editada, sin duplicarla" test "$(orden | cut -c1-16)" = /usr/bin/python3
ok "quita una orden editada" instalar --quitar
ok "y tampoco deja la entrada" test -z "$(orden)"
instalar; cp "$base/settings.json" "$base/settings.local.json"
instalar --quitar; codigo=$?
ok "si otro ajuste lo nombra, falla" test "$codigo" -ne 0
ok "y no borra el archivo" test -f "$base/hooks/guarda-git.py"

base="$tmp/movido"; mkdir -p "$base"
echo '{"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "python3.12 /no/existe/hooks/guarda-git.py"}]}]}}' >"$base/settings.json"
instalar
ok "corrige una entrada que apunta a otra carpeta" test "$(orden)" = "python3.12 $base/hooks/guarda-git.py"
ok "la copia es ejecutable" test -x "$base/hooks/guarda-git.py"

con_orden() { # $1 = carpeta, $2 = matcher, $3 = orden que ya estaba
  base="$tmp/$1"; mkdir -p "$base"
  jq -n --arg m "$2" --arg c "$3" '{hooks: {PreToolUse: [{matcher: $m, hooks: [{type: "command", command: $c}]}]}}' >"$base/settings.json"
  cp "$base/settings.json" "$tmp/$1.json"
}
igual() { test "$(jq -S . "$base/settings.json")" = "$(jq -S . "$tmp/$1.json")"; }
con_orden parecido Bash "python3 /yo/mi-guarda-git.py"
instalar
ok "un hook ajeno de nombre parecido se conserva al instalar" jq -e '[.hooks.PreToolUse[].hooks[].command] | length == 2 and .[0] == "python3 /yo/mi-guarda-git.py"' "$base/settings.json"
ok "y al quitar" instalar --quitar
ok "queda igual que antes" igual parecido
# Solo toca `python3 [opciones] …/hooks/guarda-git.py`. Lo demás es del usuario:
# no lo cambia y, si nombra el archivo, tampoco lo borra.
n=0
while IFS= read -r ajena; do
  n=$((n + 1)); con_orden "ajena$n" Bash "$(printf '%b' "$ajena")"
  instalar
  ok "ajena $n: se conserva al instalar" test "$(orden | head -n "$(printf '%b\n' "$ajena" | wc -l)")" = "$(printf '%b' "$ajena")"
  instalar --quitar; codigo=$?
  ok "ajena $n: se conserva al quitar" igual "ajena$n"
  ok "ajena $n: avisa y no borra el archivo" test "$codigo" -ne 0 -a -f "$base/hooks/guarda-git.py"
done <<'FIN'
python3 /x/hooks/guarda-git.py || true; auditar
python3 /x/hooks/guarda-git.py\nauditar
bash -c '/yo/auditar; python3 /x/hooks/guarda-git.py'
/yo/auditar.sh /x/hooks/guarda-git.py
python3 /yo/auditar.py /x/hooks/guarda-git.py
cd /x/hooks && python3 guarda-git.py
H=/x/hooks; python3 $H/guarda-git.py
FIN
mkdir -p "$tmp/con espacio"
for c in '"' "'"; do
  con_orden "con espacio/c$n" Bash "python3 -I ${c}/x/hooks/guarda-git.py${c}"; n=$((n + 1))
  instalar
  echo '{"tool_name":"Bash","tool_input":{"command":"ls"}}' | bash -c "$(orden)" >/dev/null 2>&1
  ok "corrige una ruta entre $c y la orden funciona" test $? -eq 0
done
con_orden otra-herramienta Write "python3 $tmp/otra-herramienta/hooks/guarda-git.py"
instalar
ok "si estaba para otra herramienta, agrega la de Bash" jq -e '[.hooks.PreToolUse[].matcher] == ["Write", "Bash"]' "$base/settings.json"
ln -s "$tmp/por-enlace" "$tmp/otro-nombre"
con_orden por-enlace Bash "python3 $tmp/otro-nombre/hooks/guarda-git.py"
instalar
ok "si ya lleva a la copia por un enlace, no la cambia" igual por-enlace
con_orden raro Bash "python3 $tmp/raro/hooks/guarda-git.py"
jq '.hooks.PreToolUse[0].matcher = 5' "$base/settings.json" >"$tmp/editado"; cp "$tmp/editado" "$base/settings.json"
ok "un matcher que no es texto no lo detiene" instalar
con_orden varias "Edit|Bash" "python3 $tmp/varias/hooks/guarda-git.py"
instalar
ok "si ya cubría Bash, no agrega otra" igual varias
base="$tmp/permiso"; mkdir -p "$base"
echo '{"permissions": {"allow": ["Bash(python3 /x/hooks/guarda-git.py)"]}}' >"$base/settings.json"
instalar
ok "un permiso que lo nombra no impide quitarlo" instalar --quitar
ok "y borra el archivo" test ! -e "$base/hooks/guarda-git.py"
base="$tmp/nunca"
ok "quitar sin haber instalado" instalar --quitar
ok "no crea la carpeta" test ! -e "$base"
instalar --otra; codigo=$?
ok "una opción desconocida da error de uso" test "$codigo" -eq 2

base="$tmp/seguidos"; mkdir -p "$base"; echo '{"original": true}' >"$base/settings.json"
instalar; instalar --quitar; instalar; instalar --quitar
ok "corridas seguidas no pisan respaldos" test "$(respaldos)" = 4
ok "uno es el original" grep -qx '{"original": true}' "$base"/settings.json.respaldo-*

base="$tmp/vacios"; mkdir -p "$base"
echo '{"hooks": {"PreToolUse": [{"matcher": "Write", "hooks": []}, {"matcher": "Edit"}]}}' >"$base/settings.json"; cp "$base/settings.json" "$tmp/vacios.json"
instalar; instalar --quitar
ok "quitar conserva los grupos vacíos del usuario" test "$(jq -S . "$base/settings.json")" = "$(jq -S . "$tmp/vacios.json")"

rechaza() { # $1 = nombre; $base ya preparada. Falla con un mensaje y no deja restos.
  instalar; local codigo=$?
  ok "$1: falla" test "$codigo" -ne 0
  ok "$1: sin traceback" test -z "$(grep Traceback "$tmp/salida")"
  ok "$1: no copia el hook ni deja temporales" test -z "$(find "$base" -name 'guarda-git*' -o -name 'tmp*')"
}
base="$tmp/latin1"; mkdir -p "$base"; printf '{"a": "\351"}' >"$base/settings.json"; rechaza "ajustes que no son UTF-8"
base="$tmp/forma"; mkdir -p "$base"; echo '{"hooks": {"PreToolUse": [{"hooks": ["texto"]}]}}' >"$base/settings.json"; rechaza "hooks con otra forma"
base="$tmp/suelto"; mkdir -p "$base"; printf '%s' '{"a": "\ud83d"}' >"$base/settings.json"; rechaza "carácter que no se puede escribir"
base="$tmp/colgado"; mkdir -p "$base"; ln -s "$tmp/no/existe.json" "$base/settings.json"; rechaza "enlace roto"

if [ "$fallos" -gt 0 ]; then echo "$fallos prueba(s) fallaron."; exit 1; fi
echo "All tests passed."
