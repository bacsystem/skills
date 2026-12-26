#!/usr/bin/env python3
"""Revisa un repositorio antes de hacerlo público. Solo lee.

Uso:
  revisar.py <owner/repo>        lo que hay en GitHub: es lo que se publicaría
  revisar.py --local <carpeta>   un repo que todavía no está en GitHub
Opciones:
  --terminos ARCHIVO     términos privados, uno por línea (# comenta)
  --decisiones ARCHIVO   hallazgos ya decididos: «<ID> <razón>» por línea
  --max-corridas N       corridas de CI cuyos logs se leen (200)
  --todo                 muestra todos los lugares de cada hallazgo, no solo tres

Exit: 0 APTO · 1 NO APTO · 2 NO APTO porque algo no se pudo revisar.
Nunca imprime el valor de un secreto: solo la regla y el lugar.
Necesita git, gitleaks y, para GitHub, gh con sesión iniciada.
"""
import argparse
import bisect
import codecs
import hashlib
import html
import io
import json
import os
import re
import secrets
import shutil
import signal
import string
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BLOQUEA, DECIDE = "BLOQUEA", "DECIDE"
CONFIG = Path.home() / ".config" / "publicar-repo"
SALIDA_FUGAS = 10  # gitleaks usa 1 tanto para «hay fugas» como para «fallé»

# Reglas de serie de gitleaks más una que no trae: la clave dentro de una URL. Aquí solo sirve para lo
# que gitleaks abre o descodifica (zip, base64); en el texto la busca claves_de_url, porque gitleaks
# descarta por su cuenta lo que empieza por «true» o contiene «false».
GITLEAKS_TOML = r"""
[extend]
useDefault = true
[[rules]]
id = "clave-en-url"
description = "Clave dentro de una URL de conexion"
regex = '''[a-zA-Z][a-zA-Z0-9+.-]*:(?:\\?/){2}[^\s:/@"'<>]*:([^\s@"'<>]{3,})@[\w.\[-]'''
secretGroup = 1
[[rules.allowlists]]
# Solo referencias puras: ${CLAVE:-valor} lleva dentro una clave de verdad.
# gitleaks une estas expresiones en una: un (?i) suelto alcanzaría a las siguientes.
regexTarget = "secret"
regexes = [
  '''^(?i:\*+|x+|\.+|pass|password|passwd|pwd|secret|clave|contrase.a|changeme|token)$''',
  '''^(\$\{[A-Za-z_][\w.]*\}|\$[A-Z_][A-Z0-9_]*|\{[A-Za-z_][\w.]*\}|\{\{[A-Za-z_][\w.]*\}\}|%[sdv]|%\(\w+\)s|%[A-Z_]+%)$''',
]
"""

ARCHIVOS_PELIGROSOS = re.compile(
    r"""^(\.env(\..+)?|.+\.env|\.envrc|.*\.(pem|key|p12|pfx|jks|keystore|ppk|kdbx|ovpn|dump|bak|backup|sqlite3?|db|mdb|tfstate)
    |.*\.sql\.(gz|zip|bz2|xz)|id_(rsa|dsa|ecdsa|ed25519)|.*credentials.*\.json|service[-_]?account.*\.json
    |\.pgpass|\.netrc|\.htpasswd|\.git-credentials|kubeconfig|settings\.local\.json|terraform\.tfstate.*)$""",
    re.I | re.X,
)
ARCHIVOS_DE_EJEMPLO = re.compile(r"^(\.env\.(.+\.)?(example|sample|template|dist|ejemplo)|(.+\.)?(example|sample|template|ejemplo)\.env)$", re.I)
VOLCADO = re.compile(r"^-- (PostgreSQL database dump|MySQL dump|MariaDB dump)", re.M)

CORREO = re.compile(r"(?<![\w.+%-])[\w.+%-]+@(?:[\w-]+\.)+[A-Za-z]{2,}(?![A-Za-z0-9])")
CORREO_NEUTRO = re.compile(
    r"^(.*no-?reply.*@.*|git@.*|.*@(.*\.)?(example\.(com|org|net)|users\.noreply\.github\.com)"
    r"|.*\.(test|invalid|example|localhost|png|jpe?g|svg|gif|webp|js|ts|css))$",
    re.I,
)
# Partes de una URL con clave: «esquema://usuario:clave@host».
SEPARADOR = re.compile(r":(?:\\*/){2}")
VARIABLE = r"(?:\$\{[A-Za-z_][\w.]*\}|\$[A-Z_][A-Z0-9_]*|\{[A-Za-z_][\w.]*\}|\{\{[A-Za-z_][\w.]*\}\}|%[sdv]|%\(\w+\)s|%[A-Z_]+%)"
SOLO_VARIABLE = re.compile(VARIABLE)  # ${CLAVE:-valor} no: lleva dentro una clave de verdad
CLAVE_NEUTRA = re.compile(r"\*+|x+|\.+|pass|password|passwd|pwd|secret|clave|contrase.a|changeme|token", re.I)
HOST_CLARO = re.compile(r"localhost|[\w-]+(?:\.[\w-]+)+")
HOST_VARIABLE = re.compile(VARIABLE + r"|\$\w+")
PUERTO_Y_RUTA = re.compile(r"(?:\d{1,5}|\$?\{[\w.]+\}|\$\w+|%[sd])\\*/")
PUERTO_CERRADO = re.compile(r"""\d{1,5}(?:/\d*)?(?:\\*["'][,}\]);]|</)""")  # «redis://c:6379","otra":…»
# Justo antes de un correo, una URL con usuario y algo que no es un puerto.
URL_CON_CLAVE = re.compile(r"""([A-Za-z0-9+.-]):(?:\\*/){2}[^\s:/@"'<>]*:(?!\d{1,5}(?:["'][,}\]);]|</))(\S*)\Z""")
# Una contraseña en un campo con nombre. La regla genérica de gitleaks no acepta casi ningún signo.
CAMPO = (
    r"(?P<campo>[\w.-]{0,40}?(?P<palabra>(?i:password|passwd|passphrase|pwd|contrase[ñn]a|clave|secret|identified[ ]by)|(?<![A-Za-z])(?i:pass)|(?<=[a-z])Pass)"
    r"(?![_-]?(?i:url|uri|file|path|hash|field|name|id|min|max|len|policy|reset|ref|type)(?![a-z]))(?:[_-][\w-]{1,20})?)"
)


def entre_comillas(n):
    return r"""[A-Za-z]{0,2}(?P<c%d>\\*["'`])(?P<v%d>(?:(?!(?P=c%d))\S){5,200})(?P=c%d)""" % (n, n, n, n)


def sin_comillas(n):
    return r"""(?P<s%d>[^\s"'`]\S{4,200})""" % n


CONTRASENA = re.compile(
    CAMPO
    + "(?:"
    + "|".join((
        r"[ \t]*:[ \t]*[A-Za-z_.<>\[\]?]{1,30}(?:[ ]?\|[ ]?[A-Za-z_.<>\[\]?]{1,20}){0,3}[ \t]*=[ \t]*" + entre_comillas(1),  # const dbPassword: string = "…"
        r"""(?:\\*["'`])?\]?[ \t]*(?::=|=>|[:=])[ \t]*(?:""" + entre_comillas(2) + "|" + sin_comillas(2) + ")",
        r"""["'][ \t]+value=""" + entre_comillas(3),  # <add key="Password" value="…"/>
        r">(?P<v4>[^\s<]{5,200})</",
        r"""\\*["']?(?:,\s*|\s+)\\*["']?value\\*["']?[ \t]*:[ \t]*(?:""" + entre_comillas(7) + "|" + sin_comillas(7) + ")",  # Kubernetes; antes que el siguiente, que tomaría «value» por el valor
        # El valor por defecto: getenv("DB_PASSWORD", "…"), process.env.DB_PASSWORD || "…"
        r"""\\*["'`]?[\])]*[ \t]*(?:,|\|\||\?\?|\?:|\bor\b)[ \t]*""" + entre_comillas(5),
        r"(?<=[dDyY])[ \t]+(?P<c6>')(?P<v6>[^\s']{5,200})'",  # SQL: PASSWORD '…', IDENTIFIED BY '…'
        r"""["'][ \t]*\{[^{}]{0,300}?\bdefault[ \t]*=[ \t]*""" + entre_comillas(8),  # Terraform
        r"\([ \t]*" + entre_comillas(9) + r"[ \t]*\)",  # setPassword("…")
        r"[`*]*[ \t]*\|[ \t]*`?(?P<v10>[^\s|`]{5,200})`?[ \t]*\|",  # tabla de Markdown
        r"[ \t]+" + sin_comillas(11),  # ENV DB_PASSWORD …, --password …
    ))
    + ")"
)
PISTA = re.compile("[Pp](?:[Aa][Ss][Ss]|[Ww][Dd])|[Cc](?:[Oo][Nn][Tt][Rr][Aa][Ss][Ee]|[Ll][Aa][Vv][Ee])|[Ss][Ee][Cc][Rr][Ee][Tt]|[Ii][Dd][Ee][Nn][Tt][Ii][Ff][Ii][Ee][Dd] ")
SIN_CLAVE = re.compile(
    VARIABLE + r"""|\$\w+|\$\(.*|\$\{.*|<[\w .:-]+>|\{\{.*|[*x.•-]+|(?:[^\W\d]|[./: -])+|[a-z][a-z+]*://.*|[/~.][\w./-]*""", re.I | re.S
)
# Una llamada, un atributo o una variable, no un valor: «os.getenv(», «req.body.password,».
CODIGO = re.compile(
    r"(?:[A-Za-z_$][\w$]*\??(?:\.|->|::))*[A-Za-z_$][\w$]*"
    r"(?:[\[({](?:.*(?:[\[({)\]}][,;:)}\]]*|,|\)\{.*))?|(?:\.|->|::)[A-Za-z_$][\w$]*[,;)}\]]*|[,;)}\]]+)|[!\[({&]\W*", re.S
)
INDICE = re.compile(r"""[A-Za-z_$][\w$.]*(?:[\[(]\\*["'`]|\[\w*\][\w$.\[\]]*[,;)}]*\Z)""")  # «os.environ["X"]», «datos[0].clave»
RUTA_PERSONAL = re.compile(r"(?:/Users/|/home/|[A-Za-z]:\\{1,2}Users\\{1,2})([A-Za-z0-9][\w.-]*)")
USUARIOS_NEUTROS = set(
    "user users usuario username runner runneradmin you tu name nombre me shared public default "
    "ubuntu node app vscode linuxbrew circleci example ejemplo foo test".split()
)
IP_PRIVADA = re.compile(
    r"(?<![\w.])(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}(?![\w]|\.\d)"
)
HOST_INTERNO = re.compile(r"(?<![\w.-])(?:[a-z0-9-]+\.)+(?:internal|corp|lan|intranet)(?![\w-]|\.\w|\()", re.I)
RUC = re.compile(r"(?<![\w.])(?:10|15|17|20)\d{9}(?![\w]|\.\d)")

OPACOS = set(
    "pdf doc docx xls xlsx ppt pptx odt ods odp zip gz tgz tar bz2 xz 7z rar jar war "
    "png jpg jpeg gif webp heic bmp tiff mp3 mp4 mov wav psd sketch fig".split()
)


CONTROL = re.compile(rb"[\x01-\x08\x0b\x0e-\x1a\x1c-\x1f]")
CONTROL_EN_TEXTO = re.compile(CONTROL.pattern.decode("latin-1"))
VENTANA, SOLAPE = 90000, 5000  # gitleaks lee por trozos de 100 KB y pierde lo que cruza el corte

codecs.register_error("cp1252", lambda e: (e.object[e.start : e.end].decode("cp1252", "replace"), e.end))


class NoSePudo(Exception):
    """Algo no se pudo revisar: el resultado nunca puede ser APTO."""


def correr(args, entrada=None, env=None):
    entorno = dict(os.environ, GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1", LC_ALL="C")
    entorno["GIT_NO_REPLACE_OBJECTS"] = "1"  # refs/replace enseñaría otro contenido
    entorno.update(env or {})
    try:
        return subprocess.run(args, input=entrada, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=entorno)
    except OSError as e:
        raise NoSePudo("no se pudo ejecutar %s: %s" % (args[0], e.strerror))


def ultimo_error(r):
    lineas = r.stderr.decode("utf-8", "replace").strip().splitlines()
    return lineas[-1][:200] if lineas else "exit %d" % r.returncode


def exigir(args, que, entrada=None):
    r = correr(args, entrada)
    if r.returncode != 0:
        raise NoSePudo("%s: %s" % (que, ultimo_error(r)))
    return r.stdout


def huella(*partes):
    return hashlib.sha256("\0".join(partes).encode("utf-8", "replace")).hexdigest()[:10]


def plano(texto):
    """Minúsculas y sin tildes, para comparar términos."""
    return "".join(c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c)).lower()


ESCAPE = re.compile(
    r"\\+u(?:([0-9a-fA-F]{4})|\{([0-9a-fA-F]{1,6})\})|((?:%[0-9a-fA-F]{2})+|(?:\\+x[0-9a-fA-F]{2})+)|((?:\\[0-3][0-7]{2})+)|(&\#?\w{2,10};)"
)


def sin_escapes(texto):
    """El texto con \\u00e9, %C3%A9, \\xc3\\xa9, \\303\\251 y &eacute; ya deshechos. No cambia el número de líneas."""

    def deshacer(m):
        letra, letra_larga, hexa, octal, entidad = m.groups()
        if entidad:
            nuevo = html.unescape(entidad)
        elif letra or letra_larga:
            n = int(letra or letra_larga, 16)
            nuevo = chr(n) if n < 0x110000 and not 0xD800 <= n < 0xE000 else "?"
        else:
            octetos = bytes.fromhex(re.sub(r"[%\\x]", "", hexa)) if hexa else bytes(int(o, 8) for o in octal.split("\\")[1:])
            nuevo = octetos.decode("utf-8", "cp1252")
        return re.sub(r"[\r\n]", " ", nuevo)

    for _ in range(3):  # %2540 lleva dos vueltas
        antes, texto = texto, ESCAPE.sub(deshacer, texto)
        if texto == antes:
            break
    return texto


def de_utf8(datos):
    """Un byte suelto que no es UTF-8 se lee como Windows-1252."""
    return datos.decode("utf-8", "cp1252")


def a_texto(datos, tipo="archivo"):
    """El texto, o None si es un binario."""
    codigo = None
    if datos[:4] in (b"\xff\xfe\0\0", b"\0\0\xfe\xff"):
        codigo = "utf-32"
    elif datos[:2] in (b"\xff\xfe", b"\xfe\xff"):
        codigo = "utf-16"
    elif b"\0" in datos[:8192]:
        # UTF-16 sin marca: casi todos los ceros caen en posición par, o casi todos en impar.
        mitad = len(datos[:8192]) / 2
        pares, impares = datos[:8192:2].count(0) / mitad, datos[1:8192:2].count(0) / mitad
        if min(pares, impares) < 0.05 and max(pares, impares) > 0.4:
            codigo = "utf-16-le" if impares > pares else "utf-16-be"
        elif tipo != "archivo" or (pares + impares < 0.2 and not CONTROL.search(datos[:8192])):  # texto con ceros sueltos
            datos = datos.replace(b"\0", b"")
        else:
            return None
    if codigo:
        texto = datos.decode(codigo, "replace")
        muestra = texto[:4096]
        if sum(c != "\ufffd" and (c.isprintable() or c in "\r\n\t\ufeff") for c in muestra) >= 0.9 * len(muestra):
            return texto
        if tipo == "archivo":
            return None
        datos = datos.replace(b"\0", b"")  # un log o un comentario siempre es texto
    return de_utf8(datos)


def lecturas(datos, tipo="archivo"):
    """Los textos que puede haber en los datos: ninguno si es un binario, dos si la codificación es dudosa."""
    texto = a_texto(datos, tipo)
    if texto is None:
        return []
    simple = de_utf8(re.sub(rb"^(\xff\xfe|\xfe\xff)", b"", datos.replace(b"\0", b"")))
    return [texto] if simple == texto else [texto, simple]


class Pieza:
    """Algo que quedaría público: una versión de un archivo, un commit, una issue, un log.

    En un archivo, `nombres` y `lugares` van en paralelo: una misma versión puede estar en varias rutas.
    """

    def __init__(self, lugares, nombres, datos, tipo):
        self.lugares, self.nombres, self.datos, self.tipo = lugares, nombres, datos, tipo


class Informe:
    def __init__(self):
        self.hallazgos = {}
        self.secretos = set()  # solo para taparlos si salen dentro de una ruta u otro dato
        self.fallos = []
        self.avisos = []

    def agregar(self, nivel, clase, valor, lugares, clave=None):
        ident = huella(clase, clave if clave is not None else valor)
        h = self.hallazgos.setdefault(ident, dict(nivel=nivel, clase=clase, valor=valor, lugares={}))
        h["lugares"].update(dict.fromkeys(lugares))  # un dict: sin repetidos y en orden


def anotar_fallo(informe, accion):
    """Lo que falla en una parte no impide revisar el resto, pero el resultado ya no puede ser APTO."""
    try:
        return accion()
    except NoSePudo as e:
        informe.fallos.append(str(e))


# --- Lo que hay en git -------------------------------------------------------


def git_con_gh(copia):
    return ["git", "-C", copia, "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential"]


def traer_git(tmp, origen, refspecs, credenciales):
    """Copia los refs a un repo temporal: el original no se toca."""
    copia = os.path.join(tmp, "copia.git")
    exigir(["git", "init", "-q", "--bare", "--template=", copia], "git init")
    args = git_con_gh(copia) if credenciales else ["git", "-C", copia]
    exigir(args + ["fetch", "-q", "--no-tags", "--no-auto-gc", origen] + refspecs, "no se pudo traer el historial")
    if exigir(["git", "-C", copia, "rev-parse", "--is-shallow-repository"], "git").strip() != b"false":
        raise NoSePudo("el repo es un clon parcial (shallow): falta historial. Corre git fetch --unshallow")
    if not exigir(["git", "-C", copia, "for-each-ref", "--count=1"], "git").strip():
        raise NoSePudo("el repo no tiene ningún commit")
    return copia


def rutas_por_blob(copia):
    """{blob: {ruta: commit}} de todos los commits, también lo que solo aparece en un merge."""
    commits = exigir(["git", "-C", copia, "rev-list", "--all"], "git rev-list")
    crudo = exigir(
        ["git", "-C", copia, "diff-tree", "--stdin", "-r", "-m", "--root", "--raw", "-z", "--no-abbrev", "--no-renames"],
        "git diff-tree",
        commits,
    )
    rutas, submodulos, commit = {}, set(), ""
    campos = iter(crudo.split(b"\0"))
    for campo in campos:
        if not campo.startswith(b":"):
            commit = campo.decode()
            continue
        _, modo, _, blob, estado = campo.decode().split(" ")
        ruta = next(campos).decode("utf-8", "replace")
        if estado == "D":
            continue
        if modo == "160000":
            submodulos.add((ruta, blob))
        else:
            rutas.setdefault(blob, {})[ruta] = commit
    return rutas, submodulos


def leer_objetos(copia):
    lista = exigir(
        ["git", "-C", copia, "cat-file", "--batch-all-objects", "--batch-check=%(objectname) %(objecttype)"], "git cat-file"
    )
    pedidos = [l.split() for l in lista.decode().splitlines() if not l.endswith(" tree")]
    crudo = io.BytesIO(
        exigir(["git", "-C", copia, "cat-file", "--batch"], "git cat-file", "".join(p[0] + "\n" for p in pedidos).encode())
    )
    for sha, _ in pedidos:
        cabecera = crudo.readline().split()
        if len(cabecera) != 3 or cabecera[0].decode() != sha:
            raise NoSePudo("git cat-file no devolvió el objeto " + sha[:8])
        datos = crudo.read(int(cabecera[2]))
        crudo.read(1)
        yield sha, cabecera[1].decode(), datos


def piezas_de_git(copia, actual, informe, prefijo=""):
    rutas, submodulos = rutas_por_blob(copia)
    vigentes = set()
    if actual:
        arbol = exigir(["git", "-C", copia, "ls-tree", "-r", "-z", actual], "git ls-tree").split(b"\0")
        vigentes = {tuple(e.split(b"\t", 1)) for e in arbol if e}
        vigentes = {(meta.split()[2].decode(), ruta.decode("utf-8", "replace")) for meta, ruta in vigentes}
    for ruta, apunta in sorted(submodulos):
        informe.agregar(DECIDE, "submódulo (su contenido no se revisó)", prefijo + ruta, ["commit " + apunta[:8]], prefijo + ruta + apunta)
    for sha, tipo, datos in leer_objetos(copia):
        if tipo == "blob":
            donde = rutas.get(sha, {})
            lugares = [
                "%s%s (%s)" % (prefijo, r, "actual" if (sha, r) in vigentes else "historial, commit " + c[:8])
                for r, c in donde.items()
            ] or [prefijo + "objeto " + sha[:8]]
            yield Pieza(lugares, list(donde) or ["objeto"], datos, "archivo")
        else:
            yield Pieza(["%s%s %s" % (prefijo, tipo, sha[:8])], [tipo + ".txt"], datos, tipo)
    refs = exigir(["git", "-C", copia, "for-each-ref", "--format=%(refname)"], "git for-each-ref")
    yield Pieza([prefijo + "nombres de ramas y tags"], ["refs.txt"], refs, "refs")
    nombres = sorted({r for donde in rutas.values() for r in donde})
    yield Pieza([prefijo + "nombres de archivos y carpetas"], ["rutas.txt"], "\n".join(nombres).encode("utf-8", "replace"), "rutas")


# --- Lo que hay en GitHub fuera de git --------------------------------------


def gh_json(ruta, paginas=False):
    args = ["gh", "api", ruta] + (["--paginate", "--slurp"] if paginas else [])
    crudo = exigir(args, "gh api " + ruta.split("?")[0])
    try:
        datos = json.loads(crudo)
    except ValueError:
        raise NoSePudo("gh api %s no devolvió JSON" % ruta)
    if not paginas:
        return datos
    filas = []
    for pagina in datos:
        if isinstance(pagina, dict):  # las listas de Actions vienen envueltas
            pagina = next(v for v in pagina.values() if isinstance(v, list))
        filas += pagina
    return filas


CONSULTA_FORZADOS = """query($o:String!,$r:String!,$endCursor:String){repository(owner:$o,name:$r){
pullRequests(first:50,after:$endCursor){pageInfo{hasNextPage endCursor} nodes{number
timelineItems(itemTypes:[HEAD_REF_FORCE_PUSHED_EVENT],first:100){filteredCount
nodes{... on HeadRefForcePushedEvent{beforeCommit{oid}}}}}}}}"""


CONSULTA_UN_PR = """query($o:String!,$r:String!,$endCursor:String){repository(owner:$o,name:$r){pullRequest(number:%d){
timelineItems(itemTypes:[HEAD_REF_FORCE_PUSHED_EVENT],first:100,after:$endCursor){pageInfo{hasNextPage endCursor}
nodes{... on HeadRefForcePushedEvent{beforeCommit{oid}}}}}}}"""


def gh_graphql(repo, consulta, que):
    dueno, nombre = repo.split("/")
    campos = ["-f", "query=" + consulta, "-f", "o=" + dueno, "-f", "r=" + nombre]
    crudo = exigir(["gh", "api", "graphql", "--paginate", "--slurp"] + campos, "gh api graphql (%s)" % que)
    return [pagina["data"]["repository"] for pagina in json.loads(crudo)]


def commits_sueltos(repo):
    """Commits que un push forzado o una rama borrada dejaron sin ref. Siguen siendo públicos por su SHA."""
    sueltos = set()
    for tipo in ("force_push", "branch_deletion"):
        sueltos |= {a["before"] for a in gh_json("repos/%s/activity?activity_type=%s&per_page=100" % (repo, tipo), True)}
    for pagina in gh_graphql(repo, CONSULTA_FORZADOS, "push forzados"):  # incluye los PR que vienen de un fork
        for pr in pagina["pullRequests"]["nodes"]:
            eventos = pr["timelineItems"]
            nodos = eventos["nodes"]
            if eventos["filteredCount"] > len(nodos):  # más de 100: se leen con su propio cursor
                paginas = gh_graphql(repo, CONSULTA_UN_PR % pr["number"], "push forzados del PR #%d" % pr["number"])
                nodos = [e for p in paginas for e in p["pullRequest"]["timelineItems"]["nodes"]]
                if len(nodos) < eventos["filteredCount"]:
                    raise NoSePudo("no se leyeron todos los push forzados del PR #%d" % pr["number"])
            sueltos |= {e["beforeCommit"]["oid"] for e in nodos if e["beforeCommit"]}
    return sorted(s for s in sueltos if s.strip("0"))


def traer_sueltos(copia, repo):
    def traer(shas):
        refs = ["%s:refs/revision/%s" % (s, s) for s in shas]
        return correr(git_con_gh(copia) + ["fetch", "-q", "--no-tags", "--no-auto-gc", "https://github.com/%s.git" % repo] + refs)

    pedidos = "".join(s + "\n" for s in commits_sueltos(repo)).encode()
    hay = exigir(["git", "-C", copia, "cat-file", "--batch-check"], "git cat-file", pedidos).decode().splitlines()
    faltan = [l.split()[0] for l in hay if l.endswith(" missing")]
    for i in range(0, len(faltan), 100):
        lote = faltan[i : i + 100]
        if traer(lote).returncode == 0:
            continue
        for sha in lote:  # basta uno que ya no exista para que falle el lote entero
            r = traer([sha])
            if r.returncode != 0:
                existe = correr(["gh", "api", "repos/%s/commits/%s" % (repo, sha)])
                if existe.returncode == 0 or not re.search(rb"HTTP (404|422)", existe.stderr):
                    raise NoSePudo("no se pudo traer el commit %s, que salió de una rama: %s" % (sha[:8], ultimo_error(r)))


def texto_de(fila, *campos):
    return "\n".join(str(fila.get(c) or "") for c in campos).encode()


CONSULTA_DEBATES = """query($o:String!,$r:String!,$endCursor:String){repository(owner:$o,name:$r){
discussions(first:50,after:$endCursor){pageInfo{hasNextPage endCursor} nodes{number title body
comments(first:50){totalCount nodes{body replies(first:50){totalCount nodes{body}}}}}}}}"""


def piezas_de_debates(repo):
    for pagina in gh_graphql(repo, CONSULTA_DEBATES, "discussions"):
        for d in pagina["discussions"]["nodes"]:
            textos, listas = [d["title"], d["body"]], [d["comments"]]
            listas += [c["replies"] for c in d["comments"]["nodes"]]
            for lista in listas:
                if lista["totalCount"] > len(lista["nodes"]):
                    raise NoSePudo("la discussion #%d tiene más comentarios de los que se leyeron" % d["number"])
                textos += [c["body"] for c in lista["nodes"]]
            yield Pieza(["discussion #%d" % d["number"]], ["texto.txt"], "\n".join(textos).encode(), "github")


def pieza_de_github(lugar, datos):
    return Pieza([lugar], ["texto.txt"], datos, "github")


def piezas_de_issues(base):
    issues = gh_json(base + "/issues?state=all&per_page=100", True)  # trae también los PR
    for i in issues:
        yield pieza_de_github("%s #%d" % ("PR" if "pull_request" in i else "issue", i["number"]), texto_de(i, "title", "body"))
    prs = [i["number"] for i in issues if "pull_request" in i]

    def de_cada_pr(ruta):
        with ThreadPoolExecutor(8) as hilos:
            return [f for filas in hilos.map(lambda n: gh_json(base + ruta % n + "?per_page=100", True), prs) for f in filas]

    try:
        comentarios = gh_json(base + "/issues/comments?per_page=100", True)
    except NoSePudo as e:
        if "HTTP 404" not in str(e):
            raise
        comentarios = de_cada_pr("/issues/%d/comments")  # con las issues desactivadas, la lista común no existe
    try:
        comentarios += gh_json(base + "/pulls/comments?per_page=100", True)
    except NoSePudo as e:
        if prs or "HTTP 404" not in str(e):  # sin PR, un 404 es que están desactivados
            raise
    for c in comentarios + de_cada_pr("/pulls/%d/reviews"):
        yield pieza_de_github("comentario " + c.get("html_url", "").split("/", 5)[-1], texto_de(c, "body"))


def piezas_de_textos(base, meta):
    datos = texto_de(meta, "description", "homepage") + "\n".join(meta.get("topics") or []).encode()
    yield pieza_de_github("descripción del repo", datos)
    for c in gh_json(base + "/comments?per_page=100", True):
        yield pieza_de_github("comentario " + c.get("html_url", "").split("/", 5)[-1], texto_de(c, "body"))
    for ruta, nombre in (("/labels?per_page=100", "etiqueta"), ("/milestones?state=all&per_page=100", "milestone")):
        for e in gh_json(base + ruta, True):
            yield pieza_de_github(nombre, texto_de(e, "name", "title", "description"))


def piezas_de_releases(base, informe):
    for r in gh_json(base + "/releases?per_page=100", True):
        yield pieza_de_github("release " + r["tag_name"], texto_de(r, "name", "body"))
        for a in r.get("assets", []):
            nombre = "%s: %s" % (r["tag_name"], a["name"])
            informe.agregar(DECIDE, "archivo adjunto a un release (no se leyó)", nombre, [], "%s %s" % (a["id"], a["updated_at"]))


def anotar_artefactos(base, informe):
    for a in gh_json(base + "/actions/artifacts?per_page=100", True):
        if not a.get("expired"):
            informe.agregar(DECIDE, "artefacto de CI (no se leyó)", a["name"], ["id %s" % a["id"]], str(a["id"]))


def piezas_de_github(repo, meta, informe, max_corridas):
    base = "repos/" + repo
    partes = [piezas_de_textos(base, meta), piezas_de_issues(base), piezas_de_releases(base, informe)]
    partes += [piezas_de_debates(repo)] if meta.get("has_discussions") else []
    piezas = []
    for parte in partes + [piezas_de_logs(base, informe, max_corridas)]:
        anotar_fallo(informe, lambda: piezas.extend(parte))
    anotar_fallo(informe, lambda: anotar_artefactos(base, informe))
    return piezas


def piezas_de_logs(base, informe, maximo):
    corridas = gh_json(base + "/actions/runs?per_page=100", True)
    if any(c["status"] != "completed" for c in corridas):
        informe.fallos.append("hay corridas de CI sin terminar: espera a que acaben y repite")
    corridas = [c for c in corridas if c["status"] == "completed"]
    if len(corridas) > maximo:
        omitidas = " ".join(sorted("%d.%d" % (c["id"], c["run_attempt"]) for c in corridas[maximo:]))  # la decisión vale para estas
        informe.agregar(DECIDE, "logs de CI sin leer", "%d corridas más antiguas (sube --max-corridas)" % (len(corridas) - maximo), [], omitidas)
    corridas = corridas[:maximo]

    # Cada reintento de una corrida guarda sus propios logs, y todos se publican.
    intentos = [(c["id"], n) for c in corridas for n in range(1, c["run_attempt"] + 1)]
    # Estas no llegaron a arrancar, así que nunca tuvieron logs.
    sin_arrancar = {(c["id"], c["run_attempt"]) for c in corridas if c["conclusion"] in ("startup_failure", "action_required", "skipped")}

    def bajar(intento):
        corrida = "%d, intento %d" % intento
        r = correr(["gh", "api", "%s/actions/runs/%d/attempts/%d/logs" % ((base,) + intento)])
        if r.returncode != 0:
            if b"HTTP 410" in r.stderr:  # caducado: ya no existe
                return []
            if b"HTTP 404" in r.stderr:
                return [] if intento in sin_arrancar else None
            return "logs de la corrida %s: %s" % (corrida, ultimo_error(r))
        try:
            with zipfile.ZipFile(io.BytesIO(r.stdout)) as z:
                return [(n, z.read(n)) for n in z.namelist() if not n.endswith("/")]
        except (zipfile.BadZipFile, RuntimeError, OSError):
            return "logs de la corrida %s: el zip no se pudo abrir" % corrida

    with ThreadPoolExecutor(8) as hilos:
        for intento, archivos in zip(intentos, hilos.map(bajar, intentos)):
            if archivos is None:
                informe.agregar(DECIDE, "logs de CI que GitHub no devuelve", "corrida %d, intento %d" % intento, ["borrados, o todavía sin publicar"])
                continue
            if isinstance(archivos, str):
                informe.fallos.append(archivos)
                continue
            for nombre, datos in archivos:
                yield Pieza(["log de CI, corrida %d, intento %d, %s" % (intento + (nombre,))], ["log.txt"], datos, "log")


def avisos_de_github(repo, meta, informe):
    if not meta.get("license"):
        informe.avisos.append("GitHub no detecta una licencia: sin ella, nadie puede reutilizar el código")
    if correr(["gh", "api", "repos/%s/readme" % repo]).returncode != 0:
        informe.avisos.append("no se encontró un README")
    rama = meta["default_branch"]
    if correr(["gh", "api", "repos/%s/branches/%s/protection" % (repo, rama)]).returncode != 0:
        informe.avisos.append("no se pudo confirmar que la rama %s esté protegida" % rama)
    if meta.get("visibility") == "public":
        informe.avisos.append("el repo YA es público: todo lo que salga aquí ya está expuesto")
    seguridad = meta.get("security_and_analysis") or {}
    if (seguridad.get("secret_scanning_push_protection") or {}).get("status") != "enabled":
        informe.avisos.append("al publicarlo, activa secret scanning y push protection en GitHub")


# --- Revisiones ---------------------------------------------------------------


def revisar_secretos(tmp, piezas, informe):
    volcado = os.path.realpath(os.path.join(tmp, "piezas"))
    vacia = os.path.join(tmp, "vacia")
    config, reporte = os.path.join(tmp, "gitleaks.toml"), os.path.join(tmp, "reporte.json")
    os.makedirs(vacia)
    Path(config).write_text(GITLEAKS_TOML, encoding="utf-8")
    inicios = {}
    for n, p in enumerate(piezas):
        # El original hace falta para las reglas por nombre y para abrir los zip.
        originales, neutros = os.path.join(volcado, str(n), "o"), os.path.join(volcado, str(n), "t")
        os.makedirs(originales)
        os.makedirs(neutros)
        for base in {re.sub(r"[^\w.-]", "_", os.path.basename(r))[-100:] for r in p.nombres}:
            Path(originales, base).write_bytes(p.datos)
        # gitleaks salta archivos por su nombre (package-lock.json, *.svg) y por sus primeros bytes
        # (.rtf, .eps), y no entiende UTF-16. Se lee también como UTF-8, con otro nombre, una línea
        # en blanco delante y en trozos que se solapan.
        for k, lectura in enumerate([t.encode("utf-8", "replace") for t in lecturas(p.datos, p.tipo)] or [p.datos]):
            linea = 1
            for i in range(0, max(1, len(lectura) - SOLAPE), VENTANA - SOLAPE):
                Path(neutros, "%d-%d.txt" % (k, i)).write_bytes(b"\n" + lectura[i : i + VENTANA])
                inicios["%d/%d-%d.txt" % (n, k, i)] = linea
                linea += lectura.count(b"\n", i, i + VENTANA - SOLAPE)
    # Un secreto inventado: si gitleaks no lo ve, no está revisando nada.
    cebo = "gh" + "p_" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(36))
    os.makedirs(os.path.join(volcado, "cebo"))
    Path(volcado, "cebo", "cebo.txt").write_text("token = %s\n" % cebo)

    # Sin --redact: el valor hace falta para distinguir dos secretos de una misma línea. Solo va al
    # reporte, que se borra con la copia; la salida de gitleaks no se muestra nunca.
    # Ni la configuración ni las excepciones del repo revisado cuentan: podrían callar una fuga.
    r = correr(
        ["gitleaks", "dir", volcado, "--config", config, "--ignore-gitleaks-allow", "--gitleaks-ignore-path", vacia]
        + ["--no-banner", "--no-color", "--log-level", "error", "--max-archive-depth", "3"]
        + ["--exit-code", str(SALIDA_FUGAS), "--report-format", "json", "--report-path", reporte]
    )
    if r.returncode != SALIDA_FUGAS:
        raise NoSePudo("gitleaks no terminó bien (exit %d)" % r.returncode)
    try:
        fugas = json.loads(Path(reporte).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise NoSePudo("gitleaks no dejó un reporte legible")
    visto, abierta = False, None
    for f in sorted(fugas, key=lambda f: f["File"]):
        partes = os.path.relpath(f["File"], volcado).split(os.sep)
        if partes[0] == "cebo":
            visto = True
            continue
        n, linea = int(partes[0]), f["StartLine"]
        if n != abierta:  # van en orden: cada pieza se parte en líneas una sola vez
            abierta, lineas = n, [t.split("\n") for t in lecturas(piezas[n].datos, piezas[n].tipo)]
        dentro = ""
        if partes[1] == "t":
            linea += inicios["%d/%s" % (n, partes[2])] - 2
        elif "!" in f["File"]:
            dentro = " (dentro: %s)" % f["File"].split("!", 1)[1]
        columna = "" if dentro else columna_de(lineas, linea, f["Secret"])
        if f["RuleID"] == "clave-en-url" and columna:
            continue  # está escrita tal cual: la busca claves_de_url
        lugares = ["%s%s, línea %d%s" % (l, dentro, linea, columna) for l in piezas[n].lugares]
        # El mismo secreto en varias versiones del archivo = un solo hallazgo.
        informe.agregar(BLOQUEA, "secreto", f["RuleID"], lugares, "\0".join((f["RuleID"], f["Match"], f["Secret"])))
        informe.secretos.add(f["Secret"])
        informe.hallazgos.pop(huella("posible clave en un campo", f["Secret"]), None)  # ya bloquea
    if not visto:
        raise NoSePudo("gitleaks no detectó el secreto de prueba: no está revisando")


def columna_de(lineas_por_lectura, linea, secreto):
    """Para distinguir dos secretos de una misma línea. Nada si el secreto venía codificado."""
    for lineas in lineas_por_lectura:
        columna = "".join(lineas[linea - 1 : linea]).find(secreto.split("\n")[0])
        if columna >= 0:
            return ", columna %d" % (columna + 1)
    return ""


def ruc_valido(n):
    resto = 11 - sum(int(d) * p for d, p in zip(n, (5, 4, 3, 2, 7, 6, 5, 4, 3, 2))) % 11
    return resto % 10 == int(n[10])


def claves_de_url(texto):
    """(nivel, valor que se muestra, valor que la identifica, posición, clave, arrobas que explica).

    Nivel None: es una variable o un ejemplo, no hay nada que avisar. Lo dudoso se decide, nunca se calla.
    """
    for m in SEPARADOR.finditer(texto):
        esquema = re.search(r"[A-Za-z][\w+.-]*\Z", texto[max(0, m.start() - 30) : m.start()])
        resto = re.compile(r"\S{0,8000}").match(texto, m.end()).group()
        usuario = re.match(r"[^\s:/]*:", resto)
        if not esquema or not usuario or "@" not in resto[usuario.end() :]:
            continue
        inicio, usuario = m.end() + usuario.end(), usuario.group()[:-1]
        if re.search(r"""["'][,;}\])]|</|["'<>]\Z""", usuario):  # la URL terminó antes: «"http://h.pe","correo":…»
            continue
        cola = resto[inicio - m.end() :]
        limpia = re.match(r"""[^"'<>]*""", cola).group()  # con comillas puede ser ya otro dato del JSON
        arrobas = [i for i, c in enumerate(limpia) if c == "@"]
        posicion = m.start() - len(esquema.group())
        web = re.search(r"https?\Z", esquema.group(), re.I) and PUERTO_Y_RUTA.match(cola)
        valor = esquema.group() + "://…"  # sin el host: puede ser el final de una clave
        host = re.match(r"@[\w.\[-]*", cola[arrobas[-1] :]).group() if arrobas else ""
        entero = texto[posicion : inicio + (arrobas[-1] + len(host) if arrobas else len(cola))]
        if not arrobas:
            if re.search(r"@[\w.\[]", cola) and not PUERTO_CERRADO.match(cola) and not (web and HOST_CLARO.fullmatch(usuario)):
                yield DECIDE, valor, entero, posicion, "", ()
            continue
        primera, clave = limpia[: arrobas[0]], limpia[: arrobas[-1]]
        if not clave:
            continue
        explica = {inicio + arrobas[0]}
        if web and HOST_CLARO.fullmatch(usuario) and not re.search("[:,;]", primera):
            continue  # «https://h.pe:443/@x/y»
        if SOLO_VARIABLE.fullmatch(clave) or CLAVE_NEUTRA.fullmatch(clave):
            yield None, valor, entero, posicion, "", explica
            continue
        if not re.search(r"[/?,;&]", limpia[arrobas[0] : arrobas[-1]]):
            explica.add(inicio + arrobas[-1])
        dudosa = (
            len(clave) < 3
            or re.search(r"""[@"'<>]""", usuario)
            or CLAVE_NEUTRA.fullmatch(primera)
            or SOLO_VARIABLE.fullmatch(primera)  # «$A@bc» puede ser una clave entera
            or re.match(r"\d{1,5}[,;&|)\]}]", clave)
            or web and (HOST_VARIABLE.fullmatch(usuario) or HOST_CLARO.fullmatch(usuario))
        )
        if dudosa:
            yield DECIDE, valor, entero, posicion, "", ()
        else:
            yield BLOQUEA, "clave-en-url", entero, posicion, clave, explica


def contrasenas(texto):
    """(palabra, inicio, valor, si iba sin comillas) de cada contraseña escrita en un campo con nombre."""
    visto = 0
    for pista in PISTA.finditer(texto):  # buscar CONTRASENA en todo el texto tarda diez veces más
        if pista.start() < visto:
            continue
        desde = max(visto, pista.start() - 40)
        m = CONTRASENA.match(texto, desde + re.search(r"[\w.-]*\Z", texto[desde : pista.start()]).start())
        if not m:
            continue
        grupo = next(g for g, v in m.groupdict().items() if v and g[0] in "vs")
        valor, posicion, suelto = m.group(grupo), m.start(grupo), grupo[0] == "s"
        visto = posicion  # si no es una clave, dentro puede haber otro campo que sí
        if suelto and m.group("campo") == "PASS" and texto[m.end("campo")] == ":":
            # «--- PASS: TestX1 (0.00s)» es un log; «PASS: …» y nada más en la línea puede ser una clave.
            frase = re.match(r"\S*[ \t]+[^\s#]", texto[posicion : posicion + 300])
            if frase or re.fullmatch(r"(?:Test|Example|Benchmark|Fuzz)[\w/]*|\d+/\d+", valor):
                continue
        if grupo == "s11" and not m.group("campo").startswith("--") and texto[max(0, m.start() - 4) : m.start()].upper() != "ENV ":
            continue
        defecto = re.match(r"(?:\$\{[\w.]+(?::(?!\?)[-=]?|[-=]))+", valor)  # «${DB_PASSWORD:-…}» lleva la clave dentro
        if defecto:
            fin = re.match(r"[^\s\"'`]*", texto[m.end() : m.end() + 200]).group() if suelto else ""
            valor = re.sub(r"\}{1,%d}[^}]*\Z" % defecto.group().count("{"), "", (valor + fin)[defecto.end() :])
            posicion += defecto.end()
            visto = posicion + len(valor)
        mezcla = re.search("[A-Z]", valor) and re.search("[a-z]", valor) and re.search("[0-9]", valor)
        if suelto and not defecto:  # hasta el campo siguiente o la comilla que cierra
            if INDICE.match(valor):
                continue
            valor = re.split(r"""[;&,](?=[\w ]+=|\Z)|\\*["'`](?=[\s,;)}\]]|\Z)""", valor)[0]
            if CODIGO.fullmatch(valor) and not (mezcla and re.fullmatch(r"[\w.]+", valor)):
                continue
        if len(valor) < 5 or CLAVE_NEUTRA.fullmatch(valor):
            continue
        if SIN_CLAVE.fullmatch(valor) and not (mezcla and re.fullmatch(r"\$\w+", valor)):
            continue
        # Dentro de una URL, lo que parece el nombre del campo puede ser parte de su clave.
        en_url = "://" in re.search(r"\S*\Z", texto[max(0, m.start() - 600) : m.start()]).group()
        visto = posicion + len(valor)
        yield "…" if en_url else m.group("palabra"), posicion, valor, suelto


def privados_en(texto, tipo, secretos=None):
    """(clase, valor que se muestra, valor que lo identifica, posición) de cada dato personal o interno."""
    explicadas = set()
    for nivel, valor, entero, posicion, clave, arrobas in claves_de_url(texto):
        explicadas.update(arrobas)
        if nivel == BLOQUEA and secretos is not None:
            secretos.add(clave)
        if nivel:
            yield "secreto" if nivel == BLOQUEA else "posible clave en una URL", valor, entero, posicion
    tapadas = set()
    for campo, posicion, valor, suelto in contrasenas(texto):
        # Sin comillas, tras un separador puede empezar otro dato: ese correo se avisa, pero tapado.
        suyo = re.match(r"""[^,;|&"'`{}]*""", valor).end() if suelto else len(valor)
        for i, c in enumerate(valor):
            if c == "@":
                (explicadas if i < suyo else tapadas).add(posicion + i)
        # Tapar «12345» o «abc-d» en todo el reporte lo haría ilegible.
        if secretos is not None and len(valor) >= 8 and re.search(r"[^\W\d_]", valor) and re.search(r"[\d\W_]", valor):
            secretos.add(valor)
        yield "posible clave en un campo", campo + "=…", valor, posicion
    for m in CORREO.finditer(texto):
        # Solo se omite si un hallazgo de verdad ya cuenta esa arroba.
        if CORREO_NEUTRO.match(m.group()) or m.start() + m.group().index("@") in explicadas:
            continue
        # Lo que va pegado delante, sin pasar de un espacio ni de una comilla que abre.
        pegado = re.search(r"\S*\Z", texto[max(0, m.start() - 600) : m.start()]).group()
        detras = re.match(r"\S*", texto[m.end() : m.end() + 600]).group()
        antes = re.search(r"[^\"'<>`]*\Z", pegado).group()
        url = URL_CON_CLAVE.search(pegado)
        if url and re.match(r"\d{1,5}\\*/", url.group(2)) and re.search(r"https?\Z", pegado[: url.end(1)]):
            url = None  # «https://h.pe:443/ruta»: con otro esquema sería una clave
        if url or re.search(r"\w[\"'`<>]\Z", pegado) and not re.search(r"</?\w+>\Z", pegado):
            antes = pegado
        raro = re.search(r"[:/\\]|[^,;=(\[{|&*]\Z", antes) and not antes.lower().endswith("mailto:")
        en_campo = m.start() + m.group().index("@") in tapadas
        if raro or en_campo or detras.startswith("@"):
            # «usuario:clave@host» también tiene forma de correo: se avisa sin enseñarlo. Con otra
            # arroba al lado, el «host» puede ser el final de la clave.
            host = "…" if en_campo or "@" in pegado + detras else m.group().rpartition("@")[2].lower()
            yield "correo o clave", "…@" + host, m.group(), m.start()
        else:
            yield "correo", m.group().lower(), m.group().lower(), m.start()
    for m in RUTA_PERSONAL.finditer(texto):
        if m.group(1).lower().rstrip(".") not in USUARIOS_NEUTROS:
            yield "ruta personal", m.group().rstrip("."), m.group().rstrip("."), m.start()
    for m in RUC.finditer(texto):
        if ruc_valido(m.group()):
            yield "RUC", m.group(), m.group(), m.start()
    if tipo != "log":  # los logs están llenos de IP y hosts de la máquina de GitHub
        for m in IP_PRIVADA.finditer(texto):
            if all(int(o) < 256 for o in m.group().split(".")):
                yield "IP interna", m.group(), m.group(), m.start()
        for m in HOST_INTERNO.finditer(texto):
            yield "host interno", m.group().lower(), m.group().lower(), m.start()


def patron_de_terminos(terminos):
    """«Banco Norte» también es banco-norte, BANCO_NORTE y BancoNorte. Un término corto (menos de 4
    letras) solo cuenta como palabra suelta."""
    patrones = []
    for t in terminos:
        palabras = [p for p in re.split(r"[\s._-]+", plano(re.sub(r"(?<=[a-zà-ÿ])(?=[A-ZÀ-Ý])", " ", t))) if p]
        patron = r"[\W_]{0,3}".join(map(re.escape, palabras)) or re.escape(plano(t))
        patrones.append((t, re.compile(("%s" if len("".join(palabras)) > 3 else r"(?<![^\W_])%s(?![^\W_])") % patron)))
    return patrones


def revisar_archivos_y_privados(piezas, terminos, informe):
    patrones = patron_de_terminos(terminos)
    for p in piezas:
        if p.tipo == "rutas":  # ya se miran con cada archivo
            continue
        textos = lecturas(p.datos, p.tipo)
        if p.tipo == "archivo":
            # Una decisión vale para esta versión: si el contenido cambia, se vuelve a decidir.
            version = hashlib.sha256(p.datos).hexdigest()
            # Sin ceros parece texto y se busca igual, pero tantos caracteres de control son de un binario.
            raro = any(len(CONTROL_EN_TEXTO.findall(t[:8192])) > 0.02 * len(t[:8192]) for t in textos)
            for ruta, lugar in zip(p.nombres, p.lugares):
                base = os.path.basename(ruta)
                if ARCHIVOS_PELIGROSOS.match(base) and not ARCHIVOS_DE_EJEMPLO.match(base):
                    informe.agregar(BLOQUEA, "archivo que no debe publicarse", ruta, [lugar], ruta + version)
                elif not textos or raro or base.rpartition(".")[2].lower() in OPACOS:
                    informe.agregar(DECIDE, "archivo que hay que mirar a mano", ruta, [lugar], version)
            if any(VOLCADO.search(t[:4096]) for t in textos):
                informe.agregar(BLOQUEA, "volcado de base de datos", p.nombres[0], p.lugares, version)
            if p.datos.startswith(b"version https://git-lfs.github.com/spec/"):
                informe.agregar(DECIDE, "archivo en Git LFS (no se leyó)", p.nombres[0], p.lugares, version)
        partes = [(t, True) for t in textos]
        if p.tipo == "archivo":
            partes.append(("\n".join(p.nombres), False))
        for original, con_linea in partes:
            vistos = set()
            limpio = sin_escapes(original)
            for texto in [original] if limpio == original else [original, limpio]:
                buscar_en(p, texto, con_linea, texto is original, vistos, patrones, informe)


def buscar_en(p, texto, con_linea, con_columna, vistos, patrones, informe):
    saltos = [m.start() for m in re.finditer("\n", texto)] if con_linea else []

    def lugares(posicion, columna=False):
        if not con_linea:
            return p.lugares
        linea = bisect.bisect_left(saltos, posicion)
        donde = ", línea %d" % (linea + 1)
        if columna and con_columna:
            donde += ", columna %d" % (posicion - (saltos[linea - 1] if linea else -1))
        return [l + donde for l in p.lugares]

    for clase, valor, clave, posicion in privados_en(texto, p.tipo, informe.secretos):
        visto = (clase, sin_escapes(clave).strip())
        if visto not in vistos:  # basta el primero de cada pieza
            vistos.add(visto)
            nivel = BLOQUEA if clase == "secreto" else DECIDE
            informe.agregar(nivel, clase, valor, lugares(posicion, clase == "secreto" or "clave" in clase), clave)
    llano = plano(texto)
    for termino, patron in patrones:
        m = patron.search(llano)
        if m:
            linea = ", línea %d" % (llano.count("\n", 0, m.start()) + 1) if con_linea else ""
            informe.agregar(DECIDE, "término privado", termino, [l + linea for l in p.lugares], plano(termino))


# --- Decisiones y salida ------------------------------------------------------


def leer_lineas(ruta):
    lineas = Path(ruta).read_text(encoding="utf-8-sig").splitlines()
    return [l.strip() for l in lineas if l.strip() and not l.lstrip().startswith("#")]


def leer_terminos(ruta):
    try:
        return leer_lineas(ruta)
    except (OSError, UnicodeDecodeError):
        raise NoSePudo(
            "no se pudo leer la lista de términos privados (%s). Créala con un nombre de cliente o proyecto "
            "por línea; si no hay ninguno, déjala vacía" % ruta
        )


def leer_decisiones(ruta):
    if not os.path.exists(ruta):
        return {}
    try:
        return {l.split(None, 1)[0]: (l.split(None, 1) + [""])[1] for l in leer_lineas(ruta)}
    except (OSError, UnicodeDecodeError):
        raise NoSePudo("no se pudo leer el archivo de decisiones (%s)" % ruta)


def decidido(ident, h, decisiones):
    razon = decisiones.get(ident, "")
    if h["nivel"] == BLOQUEA:  # un secreto real no se acepta: solo se descarta si no lo es
        return re.match(r"falso[ -]positivo:\s*\S", razon, re.I) is not None
    return bool(razon)


def imprimir(informe, decisiones, ruta_decisiones, alcance, todo):
    # Una palabra común («postgres») también sale en rutas que no enseñan nada.
    comun = re.compile(r".{1,3}|[a-z]{4,10}|[A-Z]{4,10}|[A-Z][a-z]{3,9}", re.S)
    secretos = sorted((s for s in informe.secretos if not comun.fullmatch(s)), key=len, reverse=True)
    tapar = re.compile("|".join(map(re.escape, secretos)) or r"(?!)", re.I)  # los correos salen en minúsculas

    def limpio(texto):
        """Los nombres vienen del repo: sin secretos ni caracteres de control que alteren la terminal."""
        return "".join(c if c.isprintable() else "?" for c in tapar.sub("[secreto]", texto))

    pendientes = {i: h for i, h in informe.hallazgos.items() if not decidido(i, h, decisiones)}
    if informe.fallos:
        print("## No se pudo revisar")
        for f in informe.fallos:
            print("- " + limpio(f))
        print()
    for nivel, titulo in ((BLOQUEA, "Bloquea"), (DECIDE, "Lo decides tú")):
        grupo = sorted((h["clase"], h["valor"], i) for i, h in pendientes.items() if h["nivel"] == nivel)
        if not grupo:
            continue
        print("## %s (%d)" % (titulo, len(grupo)))
        for clase, valor, ident in grupo:
            lugares = sorted(pendientes[ident]["lugares"], key=lambda l: ("(actual)" not in l, l))
            tope = len(lugares) if todo else 3
            resto = " y %d más" % (len(lugares) - tope) if len(lugares) > tope else ""
            donde = " — " + "; ".join(lugares[:tope]) + resto if lugares else ""
            print("- %s [%s] %s" % (ident, clase, limpio(valor + donde)))
        print()
    if informe.avisos:
        print("## Avisos (no bloquean)")
        for a in informe.avisos:
            print("- " + limpio(a))
        print()
    ya = len(informe.hallazgos) - len(pendientes)
    print("Revisado: %s. Hallazgos ya decididos: %d (%s)" % (alcance, ya, ruta_decisiones))
    if informe.fallos:
        print("NO APTO: la revisión quedó incompleta")
        return 2
    if pendientes:
        bloquean = sum(h["nivel"] == BLOQUEA for h in pendientes.values())
        print("NO APTO: %d bloquean, %d por decidir" % (bloquean, len(pendientes) - bloquean))
        return 1
    print("APTO")
    return 0


def revisar(args, tmp, informe):
    piezas, alcance = [], ""
    ruta_terminos = args.terminos or str(CONFIG / "terminos.txt")
    if args.local:
        carpeta = exigir(["git", "-C", args.local, "rev-parse", "--show-toplevel"], "no es un repo de git").decode().rstrip("\n")
        for ruta in (ruta_terminos, args.decisiones):
            if os.path.realpath(ruta).startswith(os.path.realpath(carpeta) + os.sep):
                raise NoSePudo("%s está dentro del repo: guardarlo ahí lo publicaría" % ruta)
        # Antes de copiar: el fetch de un clon parcial también lo sería, pero este mensaje llega primero.
        if exigir(["git", "-C", carpeta, "rev-parse", "--is-shallow-repository"], "git").strip() != b"false":
            raise NoSePudo("el repo es un clon parcial (shallow): falta historial. Corre git fetch --unshallow")
        refs = ["+HEAD:refs/revision/HEAD", "+refs/heads/*:refs/heads/*", "+refs/tags/*:refs/tags/*"]
        copia = traer_git(tmp, carpeta, refs, False)
        actual = "refs/revision/HEAD"
        if b"github.com" in correr(["git", "-C", carpeta, "remote", "-v"]).stdout:
            informe.avisos.append("este repo ya está en GitHub: revisa owner/repo para incluir issues, PR y logs de CI")
        if exigir(["git", "--no-optional-locks", "-C", carpeta, "status", "--porcelain"], "git status").strip():
            informe.avisos.append("hay cambios sin commit: no se revisaron")
    else:
        meta = gh_json("repos/" + args.repo)
        copia = traer_git(tmp, "https://github.com/%s.git" % args.repo, ["+refs/*:refs/*"], True)
        actual = "refs/heads/" + meta["default_branch"]
        anotar_fallo(informe, lambda: traer_sueltos(copia, args.repo))
    piezas += piezas_de_git(copia, actual, informe)
    commits = sum(p.tipo == "commit" for p in piezas)
    alcance = "%d commits y %d versiones de archivos" % (commits, sum(p.tipo == "archivo" for p in piezas))
    if not args.local:
        de_github = piezas_de_github(args.repo, meta, informe, args.max_corridas)
        logs = sum(p.tipo == "log" for p in de_github)
        alcance += ", %d textos de GitHub y %d logs de CI" % (len(de_github) - logs, logs)
        piezas += de_github
        if meta.get("has_wiki"):
            piezas += anotar_fallo(informe, lambda: piezas_de_wiki(tmp, args.repo, informe)) or []
        avisos_de_github(args.repo, meta, informe)
    revisar_archivos_y_privados(piezas, leer_o_anotar(ruta_terminos, informe), informe)
    revisar_secretos(tmp, piezas, informe)
    return alcance


def leer_o_anotar(ruta, informe):
    """Sin la lista de términos el resto se revisa igual, pero el resultado no puede ser APTO."""
    try:
        terminos = leer_terminos(ruta)
    except NoSePudo as e:
        informe.fallos.append(str(e))
        return []
    if not terminos:
        informe.avisos.append("la lista de términos privados está vacía: no se buscaron nombres de clientes ni proyectos")
    return terminos


def piezas_de_wiki(tmp, repo, informe):
    carpeta = os.path.join(tmp, "wiki")
    os.makedirs(carpeta)
    try:
        copia = traer_git(carpeta, "https://github.com/%s.wiki.git" % repo, ["+refs/*:refs/*"], True)
    except NoSePudo as e:
        if "not found" in str(e):  # la wiki está activada pero no tiene páginas
            return []
        raise NoSePudo("wiki: %s" % e)
    return list(piezas_de_git(copia, None, informe, "wiki: "))


def borrar(tmp, informe):
    shutil.rmtree(tmp, ignore_errors=True)
    if os.path.exists(tmp):  # git deja archivos de solo lectura, y Windows no los borra
        for carpeta, _, archivos in os.walk(tmp):
            for ruta in [carpeta] + [os.path.join(carpeta, a) for a in archivos]:
                if not os.path.islink(ruta):
                    os.chmod(ruta, 0o700)
        shutil.rmtree(tmp, ignore_errors=True)
    if os.path.exists(tmp):
        informe.fallos.append("la copia temporal no se pudo borrar")
        print("Borra a mano %s: puede tener secretos en claro" % tmp, file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description="Revisa un repositorio antes de hacerlo público. Solo lee.")
    ap.add_argument("repo", nargs="?", help="owner/repo en GitHub")
    ap.add_argument("--local", metavar="CARPETA", help="un repo que todavía no está en GitHub")
    ap.add_argument("--terminos", metavar="ARCHIVO")
    ap.add_argument("--decisiones", metavar="ARCHIVO")
    ap.add_argument("--max-corridas", type=int, default=200, metavar="N")
    ap.add_argument("--todo", action="store_true", help="muestra todos los lugares de cada hallazgo")
    args = ap.parse_args()
    if bool(args.repo) == bool(args.local):
        ap.error("indica owner/repo o --local <carpeta>, uno de los dos")
    if args.repo and not re.fullmatch(r"[\w-]+/[\w.-]+", args.repo):
        ap.error("el repo va como owner/repo")
    if args.max_corridas < 0:
        ap.error("--max-corridas no puede ser negativo")
    if not args.decisiones:
        nombre = args.repo.replace("/", "--") if args.repo else os.path.basename(os.path.realpath(args.local))
        args.decisiones = str(CONFIG / (nombre + ".decisiones"))

    señales = [getattr(signal, s) for s in ("SIGTERM", "SIGHUP", "SIGINT") if hasattr(signal, s)]

    def ignorar():
        for s in señales:
            signal.signal(s, signal.SIG_IGN)

    def cortar(*_):  # una segunda señal, normal al cerrar la terminal, cortaría el borrado de la copia
        ignorar()
        sys.exit(2)

    for s in señales:
        signal.signal(s, cortar)
    informe, alcance, decisiones = Informe(), "nada completo", {}
    tmp = tempfile.mkdtemp(prefix="publicar-repo-")  # solo puede leerla el usuario
    try:
        for programa in ["git", "gitleaks"] + ([] if args.local else ["gh"]):
            if not shutil.which(programa):
                raise NoSePudo("falta %s: instálalo y repite" % programa)
        decisiones = leer_decisiones(args.decisiones)
        alcance = revisar(args, tmp, informe)
    except NoSePudo as e:
        informe.fallos.append(str(e))
    finally:
        ignorar()
        borrar(tmp, informe)
    return imprimir(informe, decisiones, args.decisiones, alcance, args.todo)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(2)
    except Exception as e:  # un error propio nunca puede parecer un resultado
        # Sin el mensaje: podría llevar un trozo de lo que se estaba leyendo.
        linea = e.__traceback__
        while linea.tb_next:
            linea = linea.tb_next
        print("NO APTO: la revisión se cortó (%s, línea %d)" % (type(e).__name__, linea.tb_lineno))
        sys.exit(2)
