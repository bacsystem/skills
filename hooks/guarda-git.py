#!/usr/bin/env python3
"""Hook PreToolUse de Claude Code: bloquea dos atajos de git en la herramienta Bash.

  1. Saltarse los hooks del repo: --no-verify (y -n en commit y am),
     -c core.hooksPath=…, y HUSKY=0, LEFTHOOK=0 o SKIP=… delante de git.
  2. Sobrescribir la rama remota: git push --force, -f, --mirror o +refspec.
     --force-with-lease sí pasa.

Lee el comando como lo haría el shell (comillas, heredocs, cadenas, $(…),
`bash -c`), así que nombrar «--no-verify» en un mensaje de commit no bloquea.
Frena los casos comunes, no a quien quiera esquivarlo: no ve variables, alias,
funciones ni scripts. La garantía real es la protección de ramas del servidor.

Salida: 0 deja pasar; 2 bloquea y explica por stderr. Solo biblioteca estándar.
"""
import json
import os
import re
import sys

SHELLS = {"bash", "sh", "zsh", "dash"}
ENVOLTORIOS = {"sudo", "env", "command", "exec", "nohup", "time", "timeout", "xargs", "nice"}
CLAVES = {"if", "then", "else", "elif", "do", "while", "until", "!", "{"}
ASIGNACION = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")
GLOBALES_CON_VALOR = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--super-prefix"}
# Subcomandos con --no-verify: (letras que toman valor, letras cuyo valor va pegado)
SUBCOMANDOS = {
    "commit": ("mFCctU", "Su"),
    "push": ("o", ""),
    "merge": ("mFsX", "S"),
    "pull": ("sXj", "S"),
    "rebase": ("sXxC", "S"),
    "am": ("", "CpS"),
}
LARGAS_CON_VALOR = {
    "--message", "--file", "--author", "--date", "--reuse-message", "--reedit-message",
    "--fixup", "--squash", "--template", "--trailer", "--cleanup", "--pathspec-from-file",
    "--push-option", "--receive-pack", "--exec", "--repo", "--strategy", "--strategy-option",
    "--onto",
}


class Lector:
    """Separa un texto de shell en comandos (listas de palabras)."""

    def __init__(self, texto):
        self.t = texto.replace("\\\n", "")
        self.i = 0
        self.comandos = []

    def leer(self, fin=None):
        """Lee hasta `fin` (')' en una sustitución o subshell) o el final."""
        t = self.t
        comando, palabra, descartar, heredocs = [], None, False, []

        def cerrar_palabra():
            nonlocal palabra, descartar
            if palabra is not None:
                if not descartar:
                    comando.append(palabra)
                descartar = False
            palabra = None

        def cerrar_comando():
            nonlocal comando, descartar
            cerrar_palabra()
            descartar = False
            if comando:
                self.comandos.append(comando)
            comando = []

        while self.i < len(t):
            c = t[self.i]
            if c == fin:
                self.i += 1
                cerrar_comando()
                return
            if c in " \t\r":
                cerrar_palabra()
                self.i += 1
            elif c == "\n":
                actual = comando
                cerrar_comando()
                self.i += 1
                for delimitador, tabs, dueno in heredocs:
                    cuerpo = self.saltar_heredoc(delimitador, tabs)
                    if programa(dueno if dueno else actual)[0] in SHELLS:
                        self.comandos += leer_comandos(cuerpo)
                heredocs = []
            elif c == "#" and palabra is None:
                while self.i < len(t) and t[self.i] != "\n":
                    self.i += 1
            elif t.startswith("&>", self.i):
                self.i += 1
            elif c in ";&|":
                cerrar_comando()
                self.i += 1
            elif c == "(":
                cerrar_comando()
                self.i += 1
                self.leer(")")
            elif c == ")":
                cerrar_comando()
                self.i += 1
            elif c in "<>":
                if palabra is not None and palabra.isdigit():
                    palabra = None
                cerrar_palabra()
                if t.startswith("<<", self.i) and not t.startswith("<<<", self.i):
                    m = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]*)'|\"([^\"\n]*)\"|\\?([^\s;&|<>()'\"]+))").match(t, self.i)
                    if m:
                        heredocs.append((m.group(2) or m.group(3) or m.group(4) or "", bool(m.group(1)), comando))
                        self.i = m.end()
                        continue
                while self.i < len(t) and t[self.i] in "<>&|":
                    self.i += 1
                descartar = True
            else:
                palabra = (palabra or "") + self.trozo(c)
        cerrar_comando()

    def trozo(self, c):
        """Consume un trozo de palabra que empieza en c y devuelve su valor."""
        t = self.t
        if c == "'":
            j = t.index("'", self.i + 1)
            valor, self.i = t[self.i + 1:j], j + 1
            return valor
        if c == '"':
            return self.comillas_dobles()
        if c == "\\":
            valor, self.i = t[self.i + 1:self.i + 2], self.i + 2
            return valor
        if t.startswith("$'", self.i):
            m = re.compile(r"\$'((?:[^'\\]|\\.)*)'", re.S).match(t, self.i)
            if not m:
                raise ValueError("comilla sin cerrar")
            self.i = m.end()
            return re.sub(r"\\(.)", r"\1", m.group(1), flags=re.S)
        if c == "$" or c == "`":
            return self.sustitucion()
        self.i += 1
        return c

    def comillas_dobles(self):
        t, valor = self.t, ""
        self.i += 1
        while self.i < len(t):
            c = t[self.i]
            if c == '"':
                self.i += 1
                return valor
            if c == "\\":
                siguiente = t[self.i + 1:self.i + 2]
                valor += siguiente if siguiente in '"\\$`' else "\\" + siguiente
                self.i += 2
            elif c in "$`":
                valor += self.sustitucion()
            else:
                valor += c
                self.i += 1
        raise ValueError("comilla sin cerrar")

    def sustitucion(self):
        """$(…) y `…` ejecutan comandos: se leen aparte. Lo demás es texto."""
        t = self.t
        if t.startswith("$(", self.i):
            self.i += 2
            self.leer(")")
            return "$()"
        if t[self.i] == "`":
            m = re.compile(r"`((?:[^`\\]|\\.)*)`", re.S).match(t, self.i)
            if not m:
                raise ValueError("comilla invertida sin cerrar")
            self.i = m.end()
            self.comandos += leer_comandos(re.sub(r"\\([`\\$])", r"\1", m.group(1)))
            return "``"
        self.i += 1
        return "$"

    def saltar_heredoc(self, delimitador, tabs):
        lineas = []
        while self.i < len(self.t):
            j = self.t.find("\n", self.i)
            j = len(self.t) if j == -1 else j
            linea = self.t[self.i:j]
            self.i = min(j + 1, len(self.t))
            if (linea.lstrip("\t") if tabs else linea) == delimitador:
                break
            lineas.append(linea)
        return "\n".join(lineas)


def leer_comandos(texto):
    lector = Lector(texto)
    lector.leer()
    return lector.comandos


def programa(palabras):
    """(nombre, argumentos, asignaciones) sin palabras clave ni envoltorios."""
    entorno, i = [], 0
    while i < len(palabras):
        p = palabras[i]
        nombre = os.path.basename(p)
        if ASIGNACION.match(p):
            entorno.append(p)
        elif nombre in ENVOLTORIOS:
            for j in range(i + 1, len(palabras)):
                if ASIGNACION.match(palabras[j]):
                    entorno.append(palabras[j])
                elif os.path.basename(palabras[j]) in SHELLS | {"git", "eval"}:
                    return os.path.basename(palabras[j]), palabras[j + 1:], entorno
            return nombre, palabras[i + 1:], entorno
        elif p not in CLAVES:
            return nombre, palabras[i + 1:], entorno
        i += 1
    return "", [], entorno


def salta_hooks_por_entorno(asignacion):
    nombre, _, valor = asignacion.partition("=")
    return (
        (nombre in ("HUSKY", "LEFTHOOK") and valor.lower() in ("0", "false"))
        or (nombre in ("HUSKY_SKIP_HOOKS", "SKIP") and valor not in ("", "0"))
    )


def revisar_git(args, entorno):
    i = 0
    while i < len(args) and args[i].startswith("-"):
        opcion, _, pegado = args[i].partition("=")
        con_valor = args[i] in GLOBALES_CON_VALOR
        valor = args[i + 1] if con_valor and i + 1 < len(args) else pegado
        if opcion in ("-c", "--config-env") and valor.lower().startswith("core.hookspath"):
            return "core.hooksPath cambiado en la línea de comandos se salta los hooks del repo"
        i += 2 if con_valor else 1
    if i >= len(args) or args[i] not in SUBCOMANDOS:
        return None
    sub, args = args[i], args[i + 1:]
    for asignacion in entorno:
        if salta_hooks_por_entorno(asignacion):
            return "%s se salta los hooks del repo" % asignacion.split("=")[0]

    letras_valor, letras_pegado = SUBCOMANDOS[sub]
    i, solo_rutas = 0, False
    while i < len(args):
        a = args[i]
        i += 1
        if solo_rutas or not a.startswith("-") or a == "-":
            if sub == "push" and a.startswith("+"):
                return "un refspec con + sobrescribe la rama remota"
        elif a == "--":
            solo_rutas = True
        elif a.startswith("--"):
            # git acepta prefijos sin ambigüedad: --no-veri, --no-verif
            if len(a) >= len("--no-veri") and "--no-verify".startswith(a):
                return "--no-verify se salta los hooks del repo"
            if sub == "push" and a in ("--force", "--mirror"):
                return "git push %s sobrescribe la rama remota" % a
            if a in LARGAS_CON_VALOR:
                i += 1
        else:
            for k, letra in enumerate(a[1:], start=2):
                if letra == "n" and sub in ("commit", "am"):
                    return "-n en git %s es --no-verify: se salta los hooks del repo" % sub
                if letra == "f" and sub == "push":
                    return "git push -f sobrescribe la rama remota"
                if letra in letras_pegado:
                    break
                if letra in letras_valor:
                    if k == len(a):
                        i += 1
                    break
    return None


def revisar(texto, nivel=0):
    """Motivo del bloqueo, o None si el comando puede correr."""
    if "git" not in texto:
        return None
    for palabras in leer_comandos(texto):
        nombre, args, entorno = programa(palabras)
        motivo = None
        if nombre == "git":
            motivo = revisar_git(args, entorno)
        elif nivel < 5 and nombre == "eval":
            motivo = revisar(" ".join(args), nivel + 1)
        elif nivel < 5 and nombre in SHELLS:
            for j, a in enumerate(args[:-1]):
                if re.fullmatch(r"-[a-z]*c", a):
                    motivo = revisar(args[j + 1], nivel + 1)
                    break
        if motivo:
            return motivo
    return None


def decidir(texto):
    try:
        return revisar(texto)
    except (ValueError, RecursionError):
        # No se pudo leer: ante la duda, bloquea solo si nombra un atajo.
        if re.search(r"\bgit\b", texto) and re.search(r"--no-veri|--force(?!-)|core\.hookspath", texto, re.I):
            return "no se pudo interpretar el comando y nombra un atajo de git"
        return None


def main():
    try:
        entrada = json.load(sys.stdin)
        if entrada.get("tool_name", "Bash") != "Bash":
            return 0
        comando = entrada["tool_input"]["command"]
        if not isinstance(comando, str):
            raise TypeError
    except (ValueError, KeyError, TypeError, AttributeError):
        print("guarda-git: no se pudo leer la entrada del hook; se bloquea por seguridad.", file=sys.stderr)
        return 2
    motivo = decidir(comando)
    if motivo is None:
        return 0
    print(
        "guarda-git: BLOQUEADO: %s.\n"
        "Corrige lo que hace fallar el hook, o usa --force-with-lease si hay que reescribir tu rama.\n"
        "No busques otra forma de lograrlo: si de verdad hace falta, pide al usuario que lo ejecute." % motivo,
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
