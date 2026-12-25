#!/usr/bin/env python3
"""Revisa un repositorio antes de hacerlo público. Solo lee.

Uso:
  revisar.py <owner/repo>        lo que hay en GitHub: es lo que se publicaría
  revisar.py --local <carpeta>   un repo que todavía no está en GitHub
Opciones:
  --terminos ARCHIVO     términos privados, uno por línea (# comenta)
  --decisiones ARCHIVO   hallazgos ya decididos: «<ID> <razón>» por línea
  --max-corridas N       corridas de CI cuyos logs se leen (200)

Exit: 0 APTO · 1 NO APTO · 2 NO APTO porque algo no se pudo revisar.
Nunca imprime el valor de un secreto: solo la regla y el lugar.
Necesita git, gitleaks y, para GitHub, gh con sesión iniciada.
"""
import argparse
import hashlib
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

# Reglas de serie de gitleaks más una que no trae: la clave dentro de una URL.
GITLEAKS_TOML = r"""
[extend]
useDefault = true
[[rules]]
id = "clave-en-url"
description = "Clave dentro de una URL de conexion"
regex = '''[a-zA-Z][a-zA-Z0-9+.-]*://[^\s:/@"'<>]*:([^\s@/"'<>]{3,})@[\w.\[-]'''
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
    r"""^(\.env(\..+)?|.*\.(pem|key|p12|pfx|jks|keystore|ppk|kdbx|ovpn|dump|bak|backup|sqlite3?|db|mdb|tfstate)
    |.*\.sql\.(gz|zip|bz2|xz)|id_(rsa|dsa|ecdsa|ed25519)|.*credentials.*\.json|service[-_]?account.*\.json
    |\.pgpass|\.netrc|\.htpasswd|\.git-credentials|kubeconfig|settings\.local\.json|terraform\.tfstate.*)$""",
    re.I | re.X,
)
ARCHIVOS_DE_EJEMPLO = re.compile(r"^\.env\.(.+\.)?(example|sample|template|dist|ejemplo)$", re.I)
VOLCADO = re.compile(rb"^-- (PostgreSQL database dump|MySQL dump|MariaDB dump)", re.M)

CORREO = re.compile(r"(?<![\w.+%-])[\w.+%-]+@(?:[\w-]+\.)+[A-Za-z]{2,}(?![\w-])")
CORREO_NEUTRO = re.compile(
    r"^(.*no-?reply.*@.*|git@.*|.*@(.*\.)?(example\.(com|org|net)|users\.noreply\.github\.com)"
    r"|.*\.(test|invalid|example|localhost|png|jpe?g|svg|gif|webp|js|ts|css))$",
    re.I,
)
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


class NoSePudo(Exception):
    """Algo no se pudo revisar: el resultado nunca puede ser APTO."""


def correr(args, entrada=None, env=None):
    entorno = dict(os.environ, GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1", LC_ALL="C")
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


def a_texto(datos):
    if datos[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return datos.decode("utf-16", "replace")
    if b"\0" in datos[:8192]:
        return None
    return datos.decode("utf-8", "replace")


class Pieza:
    """Algo que quedaría público: una versión de un archivo, un commit, una issue, un log.

    En un archivo, `nombres` y `lugares` van en paralelo: una misma versión puede estar en varias rutas.
    """

    def __init__(self, lugares, nombres, datos, tipo):
        self.lugares, self.nombres, self.datos, self.tipo = lugares, nombres, datos, tipo


class Informe:
    def __init__(self):
        self.hallazgos = {}
        self.fallos = []
        self.avisos = []

    def agregar(self, nivel, clase, valor, lugares, clave=None):
        ident = huella(clase, clave if clave is not None else valor)
        h = self.hallazgos.setdefault(ident, dict(nivel=nivel, clase=clase, valor=valor, lugares=[]))
        for lugar in lugares:
            if lugar not in h["lugares"]:
                h["lugares"].append(lugar)


# --- Lo que hay en git -------------------------------------------------------


def traer_git(tmp, origen, refspecs, credenciales):
    """Copia los refs a un repo temporal: el original no se toca."""
    copia = os.path.join(tmp, "copia.git")
    exigir(["git", "init", "-q", "--bare", "--template=", copia], "git init")
    args = ["git", "-C", copia]
    if credenciales:
        args += ["-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential"]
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


def texto_de(fila, *campos):
    return "\n".join(str(fila.get(c) or "") for c in campos).encode()


CONSULTA_DEBATES = """query($o:String!,$r:String!,$endCursor:String){repository(owner:$o,name:$r){
discussions(first:50,after:$endCursor){pageInfo{hasNextPage endCursor} nodes{number title body
comments(first:50){totalCount nodes{body replies(first:50){totalCount nodes{body}}}}}}}}"""


def piezas_de_debates(repo):
    dueno, nombre = repo.split("/")
    crudo = exigir(
        ["gh", "api", "graphql", "--paginate", "--slurp", "-f", "query=" + CONSULTA_DEBATES, "-f", "o=" + dueno, "-f", "r=" + nombre],
        "gh api graphql (discussions)",
    )
    for pagina in json.loads(crudo):
        for d in pagina["data"]["repository"]["discussions"]["nodes"]:
            textos, listas = [d["title"], d["body"]], [d["comments"]]
            listas += [c["replies"] for c in d["comments"]["nodes"]]
            for lista in listas:
                if lista["totalCount"] > len(lista["nodes"]):
                    raise NoSePudo("la discussion #%d tiene más comentarios de los que se leyeron" % d["number"])
                textos += [c["body"] for c in lista["nodes"]]
            yield Pieza(["discussion #%d" % d["number"]], ["texto.txt"], "\n".join(textos).encode(), "github")


def piezas_de_github(repo, meta, informe, max_corridas):
    base = "repos/" + repo

    def pieza(lugar, datos, tipo="github"):
        return Pieza([lugar], ["texto.txt"], datos, tipo)

    yield pieza("descripción del repo", texto_de(meta, "description", "homepage") + "\n".join(meta.get("topics") or []).encode())
    issues = gh_json(base + "/issues?state=all&per_page=100", True)
    for i in issues:
        yield pieza("%s #%d" % ("PR" if "pull_request" in i else "issue", i["number"]), texto_de(i, "title", "body"))
    for ruta, nombre in (
        ("/issues/comments", "comentario"),
        ("/pulls/comments", "comentario de revisión"),
        ("/comments", "comentario de commit"),
    ):
        for c in gh_json(base + ruta + "?per_page=100", True):
            yield pieza("%s %s" % (nombre, c.get("html_url", "").split("/", 5)[-1]), texto_de(c, "body"))
    for ruta, nombre in (("/labels", "etiqueta"), ("/milestones?state=all", "milestone")):
        for e in gh_json(base + ruta, True):
            yield pieza(nombre, texto_de(e, "name", "title", "description"))
    prs = [i["number"] for i in issues if "pull_request" in i]
    with ThreadPoolExecutor(8) as hilos:
        for n, filas in zip(prs, hilos.map(lambda n: gh_json("%s/pulls/%d/reviews?per_page=100" % (base, n), True), prs)):
            for r in filas:
                yield pieza("revisión del PR #%d" % n, texto_de(r, "body"))
    for r in gh_json(base + "/releases?per_page=100", True):
        yield pieza("release " + r["tag_name"], texto_de(r, "name", "body"))
        for a in r.get("assets", []):
            informe.agregar(DECIDE, "archivo adjunto a un release (no se leyó)", "%s: %s" % (r["tag_name"], a["name"]), [], "%s %s" % (a["id"], a["updated_at"]))
    if meta.get("has_discussions"):
        for p in piezas_de_debates(repo):
            yield p
    for a in gh_json(base + "/actions/artifacts?per_page=100", True):
        if not a.get("expired"):
            informe.agregar(DECIDE, "artefacto de CI (no se leyó)", a["name"], ["id %s" % a["id"]], str(a["id"]))
    for p in piezas_de_logs(base, informe, max_corridas):
        yield p


def piezas_de_logs(base, informe, maximo):
    corridas = gh_json(base + "/actions/runs?per_page=100", True)
    if any(c["status"] != "completed" for c in corridas):
        informe.fallos.append("hay corridas de CI sin terminar: espera a que acaben y repite")
    corridas = [c for c in corridas if c["status"] == "completed"]
    if len(corridas) > maximo:
        informe.agregar(DECIDE, "logs de CI sin leer", "%d corridas más antiguas (sube --max-corridas)" % (len(corridas) - maximo), [])
    corridas = corridas[:maximo]

    # Cada reintento de una corrida guarda sus propios logs, y todos se publican.
    intentos = [(c["id"], n) for c in corridas for n in range(1, c["run_attempt"] + 1)]

    def bajar(intento):
        corrida = "%d, intento %d" % intento
        r = correr(["gh", "api", "%s/actions/runs/%d/attempts/%d/logs" % ((base,) + intento)])
        if r.returncode != 0:
            if b"HTTP 410" in r.stderr:  # caducado: ya no existe
                return []
            return "logs de la corrida %s: %s" % (corrida, ultimo_error(r))
        try:
            with zipfile.ZipFile(io.BytesIO(r.stdout)) as z:
                return [(n, z.read(n)) for n in z.namelist() if not n.endswith("/")]
        except (zipfile.BadZipFile, RuntimeError, OSError):
            return "logs de la corrida %s: el zip no se pudo abrir" % corrida

    with ThreadPoolExecutor(8) as hilos:
        for intento, archivos in zip(intentos, hilos.map(bajar, intentos)):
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
    for n, p in enumerate(piezas):
        # gitleaks salta por nombre (package-lock.json, *.svg, gitleaks.toml): se lee también con
        # un nombre neutro. El original hace falta para sus reglas por nombre y para abrir los zip.
        bases = {re.sub(r"[^\w.-]", "_", os.path.basename(r))[-100:] for r in p.nombres} | {"pieza.txt"}
        carpeta = os.path.join(volcado, str(n))
        os.makedirs(carpeta)
        for base in bases:
            Path(carpeta, base).write_bytes(p.datos)
    # Un secreto inventado: si gitleaks no lo ve, no está revisando nada.
    cebo = "gh" + "p_" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(36))
    os.makedirs(os.path.join(volcado, "cebo"))
    Path(volcado, "cebo", "cebo.txt").write_text("token = %s\n" % cebo)

    # Ni la configuración ni las excepciones del repo revisado cuentan: podrían callar una fuga.
    r = correr(
        ["gitleaks", "dir", volcado, "--config", config, "--ignore-gitleaks-allow", "--gitleaks-ignore-path", vacia]
        + ["--redact", "--no-banner", "--no-color", "--log-level", "error", "--max-archive-depth", "3"]
        + ["--exit-code", str(SALIDA_FUGAS), "--report-format", "json", "--report-path", reporte]
    )
    if r.returncode != SALIDA_FUGAS:
        raise NoSePudo("gitleaks no terminó bien (exit %d)" % r.returncode)
    try:
        fugas = json.loads(Path(reporte).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise NoSePudo("gitleaks no dejó un reporte legible")
    visto = False
    for f in fugas:
        partes = os.path.relpath(f["File"], volcado).split(os.sep)
        if partes[0] == "cebo":
            visto = True
            continue
        p = piezas[int(partes[0])]
        # Misma línea en varias versiones del archivo = un solo hallazgo. El hash no deja ver el valor.
        lineas = p.datos.split(b"\n")[f["StartLine"] - 1 : f["EndLine"]]
        clave = hashlib.sha256(b"\n".join(lineas).strip() or p.datos).hexdigest()
        lugares = ["%s, línea %d" % (l, f["StartLine"]) for l in p.lugares]
        informe.agregar(BLOQUEA, "secreto", f["RuleID"], lugares, f["RuleID"] + clave)
    if not visto:
        raise NoSePudo("gitleaks no detectó el secreto de prueba: no está revisando")


def ruc_valido(n):
    resto = 11 - sum(int(d) * p for d, p in zip(n, (5, 4, 3, 2, 7, 6, 5, 4, 3, 2))) % 11
    return resto % 10 == int(n[10])


def privados_en(texto, tipo):
    """(clase, valor) de cada dato personal o interno del texto."""
    for m in CORREO.finditer(texto):
        # «usuario:clave@host» de una URL no es un correo, y mostrarlo enseñaría la clave.
        inicio = texto.rfind("\n", 0, m.start()) + 1
        if not CORREO_NEUTRO.match(m.group()) and not re.search(r"://[^\s/]*$", texto[inicio : m.start()]):
            yield "correo", m.group().lower()
    for m in RUTA_PERSONAL.finditer(texto):
        if m.group(1).lower().rstrip(".") not in USUARIOS_NEUTROS:
            yield "ruta personal", m.group().rstrip(".")
    for m in RUC.finditer(texto):
        if ruc_valido(m.group()):
            yield "RUC", m.group()
    if tipo != "log":  # los logs están llenos de IP y hosts de la máquina de GitHub
        for m in IP_PRIVADA.finditer(texto):
            if all(int(o) < 256 for o in m.group().split(".")):
                yield "IP interna", m.group()
        for m in HOST_INTERNO.finditer(texto):
            yield "host interno", m.group().lower()


def patron_de_terminos(terminos):
    """Un término corto (menos de 4 letras) solo cuenta como palabra suelta."""
    return [(t, re.compile(("%s" if len(t) > 3 else r"(?<![^\W_])%s(?![^\W_])") % re.escape(plano(t)))) for t in terminos]


def revisar_archivos_y_privados(piezas, terminos, informe):
    patrones = patron_de_terminos(terminos)
    opacos = {}
    for p in piezas:
        texto = a_texto(p.datos)
        if p.tipo == "archivo":
            # Una decisión vale para esta versión: si el contenido cambia, se vuelve a decidir.
            version = hashlib.sha256(p.datos).hexdigest()
            for ruta, lugar in zip(p.nombres, p.lugares):
                base = os.path.basename(ruta)
                if ARCHIVOS_PELIGROSOS.match(base) and not ARCHIVOS_DE_EJEMPLO.match(base):
                    informe.agregar(BLOQUEA, "archivo que no debe publicarse", ruta, [lugar], ruta + version)
                if texto is None or base.rpartition(".")[2].lower() in OPACOS:
                    opacos.setdefault(base.rpartition(".")[2].lower() if "." in base else "sin extensión", {})[ruta] = p.datos
            if VOLCADO.search(p.datos[:4096]):
                informe.agregar(BLOQUEA, "volcado de base de datos", p.nombres[0], p.lugares, version)
            if p.datos.startswith(b"version https://git-lfs.github.com/spec/"):
                informe.agregar(DECIDE, "archivo en Git LFS (no se leyó)", p.nombres[0], p.lugares, version)
        nombres = "\n".join(p.nombres) if p.tipo == "archivo" else ""
        todo = nombres + "\n" + (texto or "")
        for clase, valor in privados_en(todo, p.tipo):
            informe.agregar(DECIDE, clase, valor, p.lugares)
        llano = plano(todo)
        for termino, patron in patrones:
            if patron.search(llano):
                informe.agregar(DECIDE, "término privado", termino, p.lugares, plano(termino))
    for ext, archivos in opacos.items():
        # El ID depende del contenido: un archivo nuevo o cambiado se vuelve a decidir.
        clave = ext + "".join(sorted(hashlib.sha256(d).hexdigest() for d in archivos.values()))
        informe.agregar(DECIDE, "archivos que hay que mirar a mano", "%d %s" % (len(archivos), ext), sorted(archivos), clave)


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


def limpio(texto):
    """Los nombres vienen del repo: sin caracteres de control que alteren la terminal."""
    return "".join(c if c.isprintable() else "?" for c in texto)


def imprimir(informe, decisiones, ruta_decisiones, alcance):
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
            lugares = sorted(pendientes[ident]["lugares"], key=lambda l: "(actual)" not in l)
            resto = " y %d más" % (len(lugares) - 3) if len(lugares) > 3 else ""
            donde = " — " + "; ".join(lugares[:3]) + resto if lugares else ""
            print(limpio("- %s [%s] %s%s" % (ident, clase, valor, donde)))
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
        if exigir(["git", "-C", carpeta, "status", "--porcelain"], "git status").strip():
            informe.avisos.append("hay cambios sin commit: no se revisaron")
    else:
        meta = gh_json("repos/" + args.repo)
        copia = traer_git(tmp, "https://github.com/%s.git" % args.repo, ["+refs/*:refs/*"], True)
        actual = "refs/heads/" + meta["default_branch"]
    piezas += piezas_de_git(copia, actual, informe)
    commits = sum(p.tipo == "commit" for p in piezas)
    alcance = "%d commits y %d versiones de archivos" % (commits, sum(p.tipo == "archivo" for p in piezas))
    if not args.local:
        de_github = list(piezas_de_github(args.repo, meta, informe, args.max_corridas))
        logs = sum(p.tipo == "log" for p in de_github)
        alcance += ", %d textos de GitHub y %d logs de CI" % (len(de_github) - logs, logs)
        piezas += de_github
        if meta.get("has_wiki"):
            piezas += piezas_de_wiki(tmp, args.repo, informe)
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


def main():
    ap = argparse.ArgumentParser(description="Revisa un repositorio antes de hacerlo público. Solo lee.")
    ap.add_argument("repo", nargs="?", help="owner/repo en GitHub")
    ap.add_argument("--local", metavar="CARPETA", help="un repo que todavía no está en GitHub")
    ap.add_argument("--terminos", metavar="ARCHIVO")
    ap.add_argument("--decisiones", metavar="ARCHIVO")
    ap.add_argument("--max-corridas", type=int, default=200, metavar="N")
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

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(2))  # para que el finally borre la copia
    informe, alcance, decisiones = Informe(), "nada completo", {}
    tmp = tempfile.mkdtemp(prefix="publicar-repo-")
    try:
        for programa in ["git", "gitleaks"] + ([] if args.local else ["gh"]):
            if not shutil.which(programa):
                raise NoSePudo("falta %s: instálalo y repite" % programa)
        decisiones = leer_decisiones(args.decisiones)
        alcance = revisar(args, tmp, informe)
    except NoSePudo as e:
        informe.fallos.append(str(e))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return imprimir(informe, decisiones, args.decisiones, alcance)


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
