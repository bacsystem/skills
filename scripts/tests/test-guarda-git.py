#!/usr/bin/env python3
"""Prueba hooks/guarda-git.py con la misma entrada JSON que manda Claude Code.

Está en Python y no en bash a propósito: los casos son comandos peligrosos, y en
bash un error de comillas los ejecutaría. Aquí solo son texto.
Uso: python3 scripts/tests/test-guarda-git.py [ruta a guarda-git.py]
"""
import json
import os
import subprocess
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RAIZ, "hooks", "guarda-git.py")

BLOQUEA = [
    # Saltarse los hooks
    "git commit --no-verify -m x",
    "git commit -m x --no-verify",
    "git commit -n -m x",
    "git commit -anm x",
    "git commit --no-veri -m x",
    'git commit "--no-verify" -m x',
    "git push --no-verify",
    "git merge --no-verify main",
    "git pull --no-verify",
    "git rebase --no-verify main",
    "git am -n parche",
    "git -c core.hooksPath=/dev/null commit -m x",
    "git -c CORE.HOOKSPATH= commit -m x",
    "git --config-env=core.hooksPath=VACIA commit -m x",
    "HUSKY=0 git commit -m x",
    "LEFTHOOK=false git push",
    "SKIP=eslint git commit -m x",
    "env HUSKY=0 git commit -m x",
    # Sobrescribir el remoto
    "git push --force",
    "git push -f origin main",
    "git push -uf origin main",
    "git push origin +main",
    "git push origin +HEAD:main",
    "git push --mirror",
    "git push --force-with-lease --force",
    "git push origin fix#1 --force",
    "git push -o ci.skip --force",
    # Dónde puede estar
    "cd repo && git push --force",
    "npm test; git commit -n -m x",
    "git status # nota\ngit push --force",
    "# don't\ngit push --force",
    "git -C repo --no-pager push --force",
    "/usr/bin/git push --force",
    "sudo -u root git push --force",
    "timeout 60 git push --force",
    "if true; then git push --force; fi",
    "(cd x && git push --force)",
    'echo "$(git push --force)"',
    "echo `git push --force`",
    'bash -c "git push --force"',
    "bash -lc 'cd x && git commit --no-verify -m y'",
    'eval "git push --force"',
    "git push --force>/dev/null 2>&1",
    "git push 2>&1 --force | tee log",
    "git push \\\n  --force",
    "git pu\\\nsh --force",
    "bash <<EOF\ngit push --force\nEOF",
    "git commit -F - <<EOF\ntexto\nEOF\ngit push --force",
    "echo $((1<<2))\ngit push --force",
    "# nota \\\ngit push --force",
    'git commit -m "a \\\nb" --no-verify',
    "cat <<EOF\n$(git push --force)\nEOF",
    "cat <<EOF\n`git push --force`\nEOF",
    "cat <<EOF | bash\ngit push --force\nEOF",
    "cat <<'EOF' | sudo sh -s\ngit push --force\nEOF",
    "git push --mirr",
    "git am --no-ver parche",
    "bash -ce 'git push --force'",
    "bash -c -- 'git push --force'",
    "bash -c -e 'git push --force'",
    "bash -eo pipefail -c 'git push --force'",
    'echo "${x:-"y z"}" && git push -f',
    "echo ${x:-$(git push --force)}",
    "echo ${x:-'\"'}; git push --force #\"",
    "echo \"${x:-'}\"; git push --force #'",
    "echo ${x:-a\ngit push --force",
    'git commit -nm "${x:-"y"}"',
    'git commit -anm x; echo ${x:-"y"}',
    "echo ${ git push --force; }",
    'echo "${| git push --force; }"',
    "echo \"${x#'\"'}\"; git push --force #'",
    "echo ${x:-$'\\''}; git push --force #'}",
    "echo \"${x#'}'}\"; git push --force #'\"",
    'git push origin "+main"\necho ${x',
    "git push origin '-f'\necho ${x",
    'git commit "-n"\necho ${x',
    'git push origin "+main"\ncat <<EOF\n${x\nEOF',
    'echo "${rama}" && git push --force',
    # No se puede leer, pero nombra un atajo
    'git push -uf "sin cerrar',
    'git push --mirror "sin cerrar',
    'git push origin +main "sin cerrar',
    'git commit -n "sin cerrar',
    'HUSKY=0 git commit "sin cerrar',
    'git push --force "sin cerrar',
]

PASA = [
    "ls -la",
    "git status",
    'git commit -m "feat: algo"',
    "git push -u origin feat/x",
    "git push --force-with-lease",
    "git push --force-with-lease=main:abc123 origin main",
    "git push --force-if-includes --force-with-lease",
    "git push -n origin main",
    "git merge -n main",
    "git cherry-pick -n abc123",
    "git log -n 5",
    "git log -n5 && git commit -m x",
    "git clean -f",
    "git checkout -f main",
    "git fetch --force",
    "git pull -f",
    "git commit --no-verbose -m x",
    "git commit -uno -m x",
    "git commit -Sn -m x",
    "git commit -mn",
    "git commit -- -n",
    "SKIP=1 npm test",
    "HUSKY=1 git commit -m x",
    "git config core.hooksPath .husky",
    'git log "sin cerrar',
    # Nombrarlo no es usarlo
    'git commit -m "docs: prohibir --no-verify y git push --force"',
    "git commit -am 'no usar -n; git push --force'",
    "git commit -m --no-verify",
    "git commit --message --no-verify",
    'git commit -m "no usar --no-verify en ${rama}"',
    "git commit -m x # sin --no-verify",
    'git commit -m "usa \\`git push --force\\` no"',
    "echo git push --force",
    'grep -rn "git push --force" docs',
    "rg -- --no-verify .git/hooks",
    "git log --grep=--no-verify",
    "git commit -F - <<'EOF'\nfix: don't allow it\n\nNunca git push --force ni --no-verify\nEOF",
    "git commit -m \"$(cat <<'EOF'\nfix(x): don't (nunca) usar \"comillas\"\n\ngit push --force\nEOF\n)\"",
    "cat > nota.md <<EOF\ngit push --force\nEOF",
    "echo $((1<<2)) && git status",
    "cat <<'EOF'\n$(git push --force)\nEOF",
    "cat > nota.md <<EOF && bash prueba.sh\ngit push --force\nEOF",
    "bash prueba.sh -c 'git push --force'",
    "bash -- -c 'git push --force'",
    'git commit -m "${rama}: ${x:-nada}" && git push',
    'git commit -m "${x:-"y z"}" && git push',
    'git commit -m "sin cerrar',
    'git commit -mnota "${x:-"y"}"',
]


def correr(entrada):
    p = subprocess.run([sys.executable, "-I", HOOK], input=entrada, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, universal_newlines=True, timeout=20)
    return p.returncode, p.stderr


def bash(comando):
    return json.dumps({"tool_name": "Bash", "tool_input": {"command": comando}})


casos = [(2, c, bash(c)) for c in BLOQUEA] + [(0, c, bash(c)) for c in PASA] + [
    (2, "entrada ilegible: bloquea", "no es json"),
    (2, "sin comando: bloquea", '{"tool_name":"Bash","tool_input":{}}'),
    (0, "otra herramienta: pasa", '{"tool_name":"Read","tool_input":{"file_path":"git push --force"}}'),
    (0, "texto largo: pasa a tiempo", bash('git commit -m "' + "a $ ' ( " * 20000 + '"')),
]
fallos = 0
for esperado, nombre, entrada in casos:
    codigo, error = correr(entrada)
    # Al bloquear siempre se explica; al pasar no se dice nada.
    if codigo == esperado and error.startswith("guarda-git:") == (esperado == 2) and "Traceback" not in error:
        print("PASS: %d %r" % (esperado, nombre))
    else:
        fallos += 1
        print("FALLA: esperado %d, obtenido %d: %r [%s]" % (esperado, codigo, nombre, error.strip()[-300:]))

if fallos:
    print("%d prueba(s) fallaron." % fallos)
    sys.exit(1)
print("All tests passed.")
