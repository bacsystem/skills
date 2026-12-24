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
    # Desactivar los hooks de forma permanente
    "git config core.hooksPath /dev/null && git commit -m x",
    "git config --global core.hookspath ''",
    "git config set core.hooksPath /dev/null",
    # Palabras clave y envoltorios
    "for r in a b; do git push -f $r; done",
    "while true; do git push -f; done",
    "while git push -f; do :; done",
    "until git push -f; do :; done",
    "if false; then :; else git push -f; fi",
    "if false; then :; elif git push -f; then :; fi",
    "{ git push -f; }",
    "! git push -f",
    "nohup git push -f",
    "time git push -f",
    "exec git push -f",
    "command git push -f",
    "nice -n 5 git push -f",
    "timeout -s KILL 60 git push -f",
    "sudo env HUSKY=0 git commit -m x",
    "echo main | xargs -n 1 git push -f origin",
    "git push &>/dev/null --force",
    "bash <<-EOF\n\tgit push --force\n\tEOF",
    "cat <<-EOF\n\ttexto\n\tEOF\ngit push --force",
    "bash -s arg <<EOF\ngit push --force\nEOF",
    "HUSKY_SKIP_HOOKS=1 git commit -m x",
    "HUSKY=0 git cherry-pick abc",
    "HUSKY=0 git revert HEAD",
    "if git push -f; then :; fi",
    "zsh -c 'git push -f'",
    "dash -c 'git push -f'",
    # Opciones del envoltorio: su valor no es el programa
    "xargs -0I {} git -C {} push -f",
    "xargs -0n 1 git push -f",
    "xargs --max-args 1 git push -f",
    "xargs -n1 git push -f",
    "sudo -nu root git push -f",
    "sudo --chdir /x git push -f",
    "sudo -u git git push -f",
    "env -iu X git push -f",
    "timeout -vk 5 60 git push -f",
    "timeout --signal=KILL 60 git push -f",
    "nice --adjustment 5 git push -f",
    "time -o salida git push -f",
    "exec -a nombre git push -f",
    "sudo nice git push -f",
    # Shell con opciones que lee la entrada
    "bash -euo pipefail <<'EOF'\ngit push --force\nEOF",
    "bash -e -o pipefail <<EOF\ngit push --force\nEOF",
    "bash --rcfile x <<EOF\ngit push --force\nEOF",
    "bash -es a <<EOF\ngit push --force\nEOF",
    "bash /dev/stdin <<EOF\ngit push --force\nEOF",
    "bash - <<EOF\ngit push --force\nEOF",
    "cat <<EOF | bash -euo pipefail\ngit push --force\nEOF",
    # No se puede leer: separadores entre comillas y redirecciones no cortan
    'git push origin "${B:-"x;y"}" --force',
    'git commit -m "a; b ${M:-"x"}" -n',
    'git commit -m "a\nb ${M:-"x"}" -n',
    'git commit -m "$(echo a; echo "b)") ${M:-"x"}" -n',
    'git commit -m "`echo a; echo b` ${M:-"x"}" -n',
    'git commit -m "${M:-it\'s; "x"}" -n',
    'git commit -m \'a; b\' -m "${M:-"x"}" -n',
    'git commit -m a\\;b -m "${M:-"x"}" -n',
    'git push origin "${B:-"x"}" 2>&1 --force',
    'git push origin "${B:-"x"}" &>log --force',
    'git push origin "${B:-"x"}" --force>log',
    'git push origin +"${B:-"x"}"',
    'git push "${F:+"-f"}"',
    "HUSKY='0' git commit -m \"${M:-\"x\"}\"",
    '\\git push -f origin "${B:-"x"}"',
    'git config core.hooksPath /dev/null; git commit -m "${M:-"x"}"',
    "git config core.hooksPath ''; git commit -m \"${M:-\"x\"}\"",
    'git commit -m `echo a; echo b` -m "${M:-"x"}" -n',
    'git commit -m $( (echo a); echo b) -m "${M:-"x"}" -n',
    'git push --force origin "${B:-"x"}" \'sin cerrar',
    'git config core.hooksPath \\\n/dev/null; git commit -m "${M:-"x"}"',
    'git commit -m $\'it\\\'s; b\' -n -m "${M:-"x"}"',
    # No se puede leer, pero nombra un atajo
    'git commit --no-verify -m "${M:-"x"}"',
    'git -c core.hooksPath=/x commit -m "${M:-"x"}"',
    'git am -n "${P:-"x"}"',
    'git push \\\n --force origin "${B:-"x"}"',
    "echo ${A:-'}'}; git push -f; echo it\\'s",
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
    # ${…} con otra variable dentro, junto a opciones de otros comandos
    'git push origin "${B:-$X}" && rm -rf tmp',
    'git commit -m "${M:-$X}"; tail -n 5 f',
    "T=${TMPDIR:-$HOME/tmp}; git commit -m x; sed -n 1,5p f",
    "d=${D:-$(pwd)}; cd $d && git commit -m x && git log -n 3",
    "docker rm --force ${C:-${D}}; git status",
    'docker rm --force "${C:-"d"}"; git status',
    'git push origin "${B:-"x"}" && rm -rf tmp',
    'git commit -m "${M:-"x"}"\ntail -n 5 f',
    'SKIP=1 npm test "${M:-"x"}"; git commit -m x',
    'HUSKY=1 git commit -m "${M:-"x"}"',
    'git commit --no-verbose -m "${M:-"x"}"',
    'HUSKY=0 git status "${M:-"x"}"',
    'git push --force-with-lease origin "${B:-"x"}"',
    'git log --merges push "${B:-"x"}"',
    'git config core.hooksPath .husky; git commit -m "${M:-"x"}"',
    'git commit -m "a; b ${M:-"x"}"; tail -n 5 f',
    'git commit -m "$( (echo a) ) ${M:-"x"}"; tail -n 5 f',
    'git commit -m \'a " b\' -m "${M:-"x"}"; tail -n 5 f',
    'git commit -m "it\'s ${M:-"x"}"; tail -n 5 f',
    "SKIP= git commit -m x",
    "SKIP=0 git commit -m x",
    # El envoltorio ejecuta otro programa
    "sudo -n grep -rn x && git status",
    "time rg git push -f",
    "sudo grep -rn git commit -n",
    "xargs -n1 echo git push -f",
    "bash prueba.sh <<'EOF'\ngit push --force\nEOF",
    "git config --unset core.hooksPath",
    "git config core.hooksPath",
    "HUSKY=0 git status",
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

# Opciones que toman la palabra siguiente: ni la esconden ni la confunden
BLOQUEA += ["git %s x push -f" % o for o in (
    "-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--super-prefix")]
PASA += ["git %s --no-verify x" % o for o in (
    "commit --message", "commit --file", "commit --author", "commit --date", "commit --reuse-message",
    "commit --reedit-message", "commit --fixup", "commit --squash", "commit --template",
    "commit --trailer", "commit --cleanup", "commit --pathspec-from-file", "push --push-option",
    "push --receive-pack", "push --exec", "push --repo", "merge --strategy", "merge --strategy-option",
    "rebase --onto", "commit -m", "commit -F", "commit -C", "commit -c", "commit -t", "push -o",
    "merge -m", "merge -F", "merge -s", "merge -X", "pull -s", "pull -X", "rebase -s", "rebase -X",
    "rebase -x")]


def correr(entrada):
    p = subprocess.run([sys.executable, "-I", HOOK], input=entrada, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, universal_newlines=True, timeout=5)
    return p.returncode, p.stderr


def bash(comando):
    return json.dumps({"tool_name": "Bash", "tool_input": {"command": comando}})


casos = [(2, c, bash(c)) for c in BLOQUEA] + [(0, c, bash(c)) for c in PASA] + [
    (2, "entrada ilegible: bloquea", "no es json"),
    (2, "sin comando: bloquea", '{"tool_name":"Bash","tool_input":{}}'),
    (0, "otra herramienta: pasa", '{"tool_name":"Read","tool_input":{"file_path":"git push --force"}}'),
    (2, "JSON demasiado anidado: bloquea", "[" * 200000),
    (0, "ilegible y largo: pasa a tiempo", bash("git status; '" + "push " * 20000)),
    (0, "ilegible, largo y con git: pasa a tiempo", bash("git '" + "push commit " * 20000)),
    (0, "palabra de 1 MB: pasa a tiempo", bash("git log " + "a" * 1000000)),
    (0, "un millón de asteriscos: pasa a tiempo", bash("git log " + "*" * 1000000)),
    (2, "demasiado anidado: bloquea si nombra un atajo", bash("$(" * 5000 + "git push --force" + ")" * 5000)),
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
