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

base="$tmp/previo"; mkdir -p "$base"
printf '%s\n' '{"model": "opus", "ñ": "á", "hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "a"}]}],' \
  '"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "otro"}]}]}}' >"$base/settings.json"
chmod 600 "$base/settings.json"; cp "$base/settings.json" "$tmp/original.json"
ok "instala sobre ajustes existentes" instalar
ok "conserva lo demás" jq -e '.model == "opus" and ."ñ" == "á" and .hooks.SessionStart[0].hooks[0].command == "a" and .hooks.PreToolUse[0].hooks[0].command == "otro"' "$base/settings.json"
ok "deja un respaldo" test "$(respaldos)" = 1
ok "conserva los permisos" test -n "$(find "$base/settings.json" -perm 600)"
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

if [ "$fallos" -gt 0 ]; then echo "$fallos prueba(s) fallaron."; exit 1; fi
echo "All tests passed."
