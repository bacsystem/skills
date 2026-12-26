#!/usr/bin/env python3
"""Tests de skills/publicar-repo/scripts/revisar.py. Sin red: repos temporales y un `gh` falso.

Uso: python3 scripts/tests/test-publicar-repo.py [ruta de revisar.py [caso...]]
Necesita git y gitleaks de verdad. Los secretos se inventan al correr y los datos
personales se arman por partes: escritos aquí serían un hallazgo en este mismo repo.
"""
import base64
import importlib.util
import io
import itertools
import json
import os
import random
import re
import shutil
import signal
import string
import subprocess
import sys
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
SCRIPT = str(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else RAIZ / "skills/publicar-repo/scripts/revisar.py")
CORREO = "ana" + "@" + "ventas-peru.pe"
RUC = "2010007" + "0970"
RUTA = "/Use" + "rs/ana"
IP = "192." + "168.7.20"

GH_FALSO = """#!%s
import json, os, sys
args = sys.argv[1:]
if args[:2] == ["auth", "git-credential"]:
    sys.exit(0)
ruta = args[1].split("?")[0]
if ruta == "graphql" and "pullRequests" in " ".join(args):
    ruta = "forzados"
elif ruta == "graphql" and "pullRequest(number:5)" in " ".join(args):
    ruta = "forzados_de_un_pr"
if ruta.endswith("/activity"):
    ruta += "/" + args[1].split("activity_type=")[1].split("&")[0]
r = json.load(open(os.environ["GH_DATOS"])).get(ruta)
if r is None:
    sys.stderr.write("gh: Not Found (HTTP 404)\\n"); sys.exit(1)
if isinstance(r, dict) and "error" in r:
    sys.stderr.write("gh: fallo (HTTP %%s)\\n" %% r["error"]); sys.exit(1)
if isinstance(r, dict) and "archivo" in r:
    sys.stdout.buffer.write(open(r["archivo"], "rb").read()); sys.exit(0)
print(json.dumps([r] if "--slurp" in args else r))
""" % sys.executable


def token():
    while True:
        t = "gh" + "p_" + "".join(random.SystemRandom().choice(string.ascii_letters + string.digits) for _ in range(36))
        if not re.search("false|null$", t, re.I):  # gitleaks los descarta: 1 de cada 100 000
            return t


class Caso:
    def __init__(self):
        self.dir = Path(tempfile.mkdtemp(prefix="test-publicar-"))
        self.repo = self.dir / "repo"
        self.casa = self.dir / "casa"
        self.tmp = self.dir / "tmp"
        for d in (self.casa, self.tmp, self.dir / "bin"):
            d.mkdir()
        self.terminos = self.dir / "terminos.txt"
        self.terminos.write_text("# clientes\nAcmé\nXYZ\n", encoding="utf-8")
        self.decisiones = self.dir / "decisiones"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "GITLEAKS"))}
        self.env.update(HOME=str(self.casa), TMPDIR=str(self.tmp), GIT_CONFIG_NOSYSTEM="1")
        for quien in ("AUTHOR", "COMMITTER"):
            self.env["GIT_%s_NAME" % quien] = "Prueba"
            self.env["GIT_%s_EMAIL" % quien] = "prueba@example.com"
        self.git("init", "-q", "-b", "main", str(self.repo), cwd=self.dir)
        self.commit({"README.md": "# hola\n"})

    def git(self, *args, cwd=None, **env):
        return subprocess.run(
            ["git", *args], cwd=str(cwd or self.repo), env=dict(self.env, **env), check=True, stdout=subprocess.PIPE
        ).stdout.decode()

    def commit(self, archivos, mensaje="cambio", borrar=(), **env):
        for nombre, datos in archivos.items():
            p = self.repo / nombre
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(datos if isinstance(datos, bytes) else datos.encode())
        for nombre in borrar:
            (self.repo / nombre).unlink()
        self.git("add", "-A", "-f")
        self.git("commit", "-q", "--allow-empty", "-m", mensaje, **env)

    def correr(self, *args):
        base = ["--terminos", str(self.terminos), "--decisiones", str(self.decisiones)]
        r = subprocess.run(
            [sys.executable, SCRIPT, *(args or ("--local", str(self.repo))), *base],
            env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        self.salida = r.stdout.decode("utf-8", "replace")
        assert not list(self.tmp.glob("publicar-repo-*")), "quedó la copia temporal"
        ultima = self.salida.strip().splitlines()[-1]
        assert (r.returncode == 0) == (ultima == "APTO"), "exit y veredicto no coinciden:\n" + self.salida
        return r.returncode

    def espera(self, codigo, *textos, args=()):
        obtenido = self.correr(*args)
        assert obtenido == codigo, "exit %d, esperaba %d:\n%s" % (obtenido, codigo, self.salida)
        for t in textos:
            assert t in self.salida, "falta %r en:\n%s" % (t, self.salida)

    def sin(self, *textos):
        for t in textos:
            assert t.lower() not in self.salida.lower(), "sobra %r en:\n%s" % (t, self.salida)

    def decidir(self, razon):
        with open(str(self.decisiones), "a", encoding="utf-8") as f:
            f.write("".join("%s %s\n" % (i, razon) for i in self.ids()))

    def github(self, **cambios):
        """Un repo de GitHub falso, limpio salvo lo que diga `cambios` (ruta con __ por /)."""
        base = "repos/o/r"
        datos = {
            base: dict(default_branch="main", visibility="private", license={"key": "mit"}, has_wiki=False, has_discussions=False),
            base + "/readme": {}, base + "/branches/main/protection": {},
            base + "/actions/artifacts": {"total_count": 0, "artifacts": []},
            base + "/actions/runs": {"total_count": 0, "workflow_runs": []},
        }
        datos["forzados"] = {"data": {"repository": {"pullRequests": {"nodes": []}}}}
        for lista in ("activity/force_push", "activity/branch_deletion", "issues", "issues/comments", "pulls/comments", "comments", "labels", "milestones", "releases"):
            datos["%s/%s" % (base, lista)] = []
        for ruta, valor in cambios.items():
            clave = ruta if ruta in ("graphql", "forzados", "forzados_de_un_pr") else (base + "/" + ruta.replace("__", "/")).rstrip("/")
            if clave == base:
                datos[base].update(valor)
            else:
                datos[clave] = valor
        (self.dir / "gh.json").write_text(json.dumps(datos))
        gh = self.dir / "bin" / "gh"
        gh.write_text(GH_FALSO)
        gh.chmod(0o755)
        self.env.update(
            PATH="%s:%s" % (gh.parent, self.env["PATH"]), GH_DATOS=str(self.dir / "gh.json"), GIT_CONFIG_COUNT="2",
            GIT_CONFIG_KEY_0="url.%s.insteadOf" % self.repo, GIT_CONFIG_VALUE_0="https://github.com/o/r.git",
            GIT_CONFIG_KEY_1="url.%s.insteadOf" % (self.dir / "wiki"), GIT_CONFIG_VALUE_1="https://github.com/o/r.wiki.git",
        )

    def zip(self, **archivos):
        ruta = self.dir / "logs.zip"
        with zipfile.ZipFile(ruta, "w") as z:
            for nombre, texto in archivos.items():
                z.writestr(nombre + ".txt", texto)
        return {"archivo": str(ruta)}

    def ids(self):
        return re.findall(r"^- ([0-9a-f]{10}) \[", self.salida, re.M)


# --- Casos: cada función es un test ------------------------------------------


def limpio(c):
    c.commit({".env.example": "CLAVE=\n", "example.env": "CLAVE=\n", "a.txt": "10.0.0 1.10.0.0.1 git@github.com:o/r.git /home/runner/x icon@2x.png 20123456789\n"})
    c.espera(0, "2 commits")


def secreto_vigente(c):
    t = token()
    c.commit({"src/conf.py": "a = 1\nclave = '%s'\n" % t})
    c.espera(1, "Bloquea (1)", "github-pat", "src/conf.py (actual), línea 2")
    c.sin(t, t[4:])


def secreto_en_historial(c):
    c.commit({"conf.py": token()})
    c.commit({}, borrar=["conf.py"])
    c.espera(1, "Bloquea (1)", "conf.py (historial, commit ")


def secreto_en_otra_rama(c):
    c.git("switch", "-q", "-c", "vieja")
    c.commit({"conf.py": token()})
    c.git("switch", "-q", "main")
    c.espera(1, "conf.py (historial")


def secreto_solo_en_tag(c):
    c.git("switch", "-q", "--detach")
    c.commit({"conf.py": token()})
    c.git("tag", "v1")
    c.git("switch", "-q", "main")
    c.espera(1, "conf.py (historial")


def secreto_solo_en_merge(c):
    c.git("switch", "-q", "-c", "b")
    c.commit({"b": "b"})
    c.git("switch", "-q", "main")
    c.commit({"c": "c"})
    c.git("merge", "-q", "--no-ff", "--no-commit", "b")
    c.commit({"conf.py": token()}, "merge")
    c.commit({}, borrar=["conf.py"])
    c.espera(1, "conf.py (historial")


def archivo_del_primer_commit(c):
    c.git("switch", "-q", "--orphan", "otra")
    c.commit({"x/.env": "nada"})
    c.git("switch", "-q", "main")
    c.espera(1, "archivo que no debe publicarse] x/.env")


def secreto_en_mensajes(c):
    c.commit({}, "usa " + token())
    c.git("tag", "-a", "v1", "-m", "clave " + token())
    c.espera(1, "Bloquea (2)", "commit ", "tag ")


def secreto_codificado(c):
    c.commit({"a.txt": base64.b64encode(("token=" + token()).encode()).decode()})
    c.espera(1, "github-pat")


def secreto_en_zip(c):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("conf.txt", "token = " + token())
    c.commit({"a.zip": b.getvalue()})
    c.espera(1, "github-pat", "mirar a mano] a.zip", "a.zip (actual) (dentro: conf.txt)")
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("conf.txt", "postgres://app:%s@localhost/x" % ("Zk9" + "qLm2wX"))
    c.commit({"b.zip": b.getvalue()})
    c.espera(1, "clave-en-url", "b.zip (actual) (dentro: conf.txt)")


def clave_en_url(c):
    clave = "Zk9" + "qLm2wX"
    c.commit({"a.yml": "db: postgres://app:%s@db.ventas-peru.pe/x\n" % clave, "b.yml": "db: postgres://app:${CLAVE}@localhost/x\n"})
    c.espera(1, "Bloquea (1)", "clave-en-url", "a.yml")
    c.sin(clave, "[correo", "b.yml")


def claves_que_parecen_variables(c):
    for clave in ("%40Zk9qLm2", "$Zk9qLm2w", "{Zk9qLm2w", "$ABCdef9x", "${CLAVE:-Zk9qLm2w}", "${CLAVE-Zk9qLm2w}", "{{Zk9-qLm2w}}", "{Zk9qLm2w}}", "$(Zk9qLm2w)"):
        c.commit({"a.yml": "db: postgres://app:%s@localhost/x\n" % clave})
        c.espera(1, "[secreto] clave-en-url", "a.yml (actual)")
        c.sin(clave)
    c.git("checkout", "-q", "--orphan", "nueva")
    c.commit({"a.yml": "".join("db: postgres://app:%s@localhost/x\n" % v for v in ("${CLAVE}", "$CLAVE", "${app.clave}", "{clave}", "{{clave}}", "%s", "%(clave)s", "%CLAVE%", "password"))})
    c.git("branch", "-q", "-D", "main")
    c.espera(0)


def nombres_que_gitleaks_salta(c):
    for nombre in ("logo.svg", "gitleaks.toml", "package-lock.json", "go.sum", "foto.png"):
        c.commit({nombre: "token = %s\n" % token()})
        c.espera(1, "%s (actual), línea 1" % nombre)


def decision_por_contenido(c):
    """Un «falso positivo» sobre un archivo no cubre lo que venga después en la misma ruta."""
    lfs = "version https://git-lfs.github.com/spec/v1\noid sha256:%d\nsize 1\n"
    volcado = "-- MySQL dump %d\n"
    c.commit({".env": "A=1", "g.bin": lfs % 1, "d.txt": volcado % 1})
    c.espera(1, "2 bloquean, 1 por decidir")
    c.decisiones.write_text("".join("%s falso positivo: vacío\n" % i for i in c.ids()))
    c.espera(0)
    c.commit({".env": "A=2", "g.bin": lfs % 2, "d.txt": volcado % 2})
    c.espera(1, "2 bloquean, 1 por decidir")


def otras_codificaciones(c):
    clave = "Zk9" + "qLm2wX"
    for codigo in ("utf-16", "utf-16-le", "utf-16-be", "utf-32"):
        c.commit({"a.txt": ("uno\ntoken = %s\npostgres://app:%s@db/x\n" % (token(), clave)).encode(codigo)})
        c.espera(1, "github-pat", "clave-en-url", "a.txt (actual), línea 2", "a.txt (actual), línea 3")
        c.sin(clave)
        c.commit({"a.txt": ("-- MySQL dump\n%s Acmé\n" % CORREO).encode(codigo)})
        c.espera(1, "volcado de base de datos", CORREO, "Acmé")
        c.commit({"a.txt": "x"})
        c.git("checkout", "-q", "--orphan", codigo)
        c.commit({"a.txt": "x"})
        c.git("branch", "-q", "-D", "main")
        c.git("branch", "-q", "-m", "main")


def utf16_de_otro_alfabeto(c):
    c.terminos.write_text("Łódź\n", encoding="utf-8")
    c.commit({"a.txt": "klient Łódź".encode("utf-16")})
    c.espera(1, "término privado] Łódź")


def latin1(c):
    """Un solo byte suelto no puede estropear el resto del archivo, que es UTF-8."""
    c.terminos.write_text("Peñarol\n", encoding="utf-8")
    c.commit({"a.txt": "cliente Peñarol".encode("latin-1")})
    c.espera(1, "término privado] Peñarol")
    c.commit({"a.txt": "x", "b.txt": b"\xe9 " + "cliente Peñarol".encode()})
    c.espera(1, "b.txt (actual)")


def un_cero_suelto(c):
    """Un byte nulo no convierte un CSV en UTF-16 ni en binario."""
    for n, resto in enumerate(("", "x", ",dato" * 3000)):
        for base in ("a%d.csv", "a%d/package-lock.json"):
            nombre = base % n
            c.commit({nombre: ("id,\0nota\n%s\ntoken = %s%s\n" % (CORREO, token(), resto and " " + resto)).encode()})
            c.espera(1, "Bloquea (1)", nombre + " (actual), línea 3", CORREO)
            c.sin("mirar a mano")
            c.git("rm", "-q", nombre)
            c.git("commit", "-q", "--amend", "--allow-empty", "-m", "x")


def marca_falsa(c):
    """Empieza como UTF-16, pero es texto normal: se busca todo igual, también tras el corte de lectura."""
    cola = "x" * 124950 + ' "%s"\n' % token() + "y" * 40000
    c.commit({"package-lock.json": b"\xff\xfe\n-- MySQL dump\ntoken = %s\n%s de Acm\xc3\xa9\n%s" % tuple(x.encode() for x in (token(), CORREO, cola))})
    c.espera(1, "Bloquea (3)", "package-lock.json (actual), línea 3", "package-lock.json (actual), línea 5", "volcado", CORREO, "Acmé")


def clave_que_empieza_por_numeros(c):
    clave = "123/" + "Zk9" + "qLm2wX"
    for n, url in enumerate(("postgres://app:%s@localhost/x", "postgres://app:%s@10.0.0.5/x", "https://app:%s@localhost/x", "postgres://db.pe:%s@h/x")):
        c.commit({"%d.txt" % n: url % clave})
        c.espera(1, "Bloquea (%d)" % (n + 1), "%d.txt (actual)" % n)
        c.sin(clave[4:])
    c.commit({"q.txt": "https://h.pe:443/a,postgres:" + "//app:%s@localhost/x" % clave[4:]})
    c.espera(1, "Bloquea (5)", "q.txt (actual)")
    c.sin(clave[4:])
    c.commit({"p.txt": "https://h.pe:8080/npm/paquete@latest http://localhost:3000/@x/y@1 http://localhost:${PORT}/@vite/client http://127.0.0.1:$PORT/npm/react@18 http://localhost:{puerto}/@x"})
    c.espera(1, "Bloquea (5)")
    c.sin("p.txt")
    # Con una variable como host no se sabe si es un host o un usuario: no bloquea, pero se pregunta.
    c.commit({"v.txt": "http://$HOST:$PORT/pkg@1 https://${U}:$abc/%s@10.0.0.5/x https://$U:123/%s@h/x" % (clave[4:], clave[4:])})
    c.espera(1, "Bloquea (5)", "posible clave en una URL] http://… — v.txt", "posible clave en una URL] https://… — v.txt")
    c.sin(clave[4:])


def binario_no_es_texto(c):
    for n, datos in enumerate((b"\0\1\2\3" * 50, b"\xff\xfe\0\xd8" * 50, bytes(range(256)))):
        c.commit({"%d.dat" % n: datos})
        c.espera(1, "mirar a mano] %d.dat" % n)


def binario_sin_ceros(c):
    c.commit({"a.dat": b"\x01\x02\x03" * 50 + CORREO.encode(), "b.txt": "x" * 200 + "\f\x01"})
    c.espera(1, "mirar a mano] a.dat", "a.dat (actual), línea 1")
    c.sin("mirar a mano] b.txt")


def copia_que_no_se_borra(c):
    """Si la copia queda en el disco, se dice y no puede ser APTO."""
    falso = c.dir / "bin" / "gitleaks"
    falso.write_text('#!/bin/sh\n"%s" "$@"; s=$?\nchmod 500 "%s"\nexit $s\n' % (shutil.which("gitleaks"), c.tmp))
    falso.chmod(0o755)
    base = ["--local", str(c.repo), "--terminos", str(c.terminos), "--decisiones", str(c.decisiones)]
    env = dict(c.env, PATH="%s%s%s" % (c.dir / "bin", os.pathsep, os.environ["PATH"]))
    r = subprocess.run([sys.executable, SCRIPT, *base], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    c.tmp.chmod(0o700)
    salida = r.stdout.decode("utf-8", "replace")
    assert r.returncode == 2 and "no se pudo borrar" in salida and "Borra a mano" in salida, salida


def comienzos_que_gitleaks_salta(c):
    for n, comienzo in enumerate(("{\\rtf1 ", "%!TEX root\n", "%!PS\n", "MZ\n", "BZh\n")):
        c.commit({"%d.txt" % n: "%s token = %s\n" % (comienzo, token())})
        c.espera(1, "Bloquea (%d)" % (n + 1), "%d.txt (actual), línea %d" % (n, 1 + comienzo.count("\n")))


def archivo_largo(c):
    """gitleaks lee por trozos: el secreto se tiene que ver caiga donde caiga."""
    lugares = list(range(84900, 90100, 400)) + [99980, 124980, 125010, 174980, 249980]
    c.commit({"%d.js" % n: "x" * n + ' "%s" ' % token() + "y" * 40000 for n in lugares})
    c.espera(1, "Bloquea (%d)" % len(lugares))
    t = "uno\n" * 60000 + "token = %s\n" % token() + "dos\n" * 9000
    c.commit({"lineas.txt": t})
    c.espera(1, "lineas.txt (actual), línea 60001")
    # Un .svg solo se lee por los trozos propios: aquí cuentan su solape y su número de línea.
    c.commit({"corte.svg": "x" * 89980 + ' "%s" ' % token() + "y" * 40000, "lineas.svg": t.replace("uno", "dos", 1)})
    c.espera(1, "corte.svg (actual)", "lineas.svg (actual), línea 60001")


def dos_en_una_linea(c):
    c.commit({"a.json": '{"a":"%s","b":"%s"}' % (token(), token())})
    c.espera(1, "Bloquea (2)", "línea 1, columna 7", "línea 1, columna 54")
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("uno.txt", token() + "\n")
        z.writestr("dos.txt", token() + "\n")
    c.commit({"a.json": "{}", "a.zip": b.getvalue()})
    c.espera(1, "Bloquea (4)", "dentro: uno.txt", "dentro: dos.txt")


def secreto_en_el_nombre(c):
    t = token()
    c.commit({"dir-%s/foto.png" % t: b"\0"})
    c.espera(1, "github-pat", "nombres de archivos y carpetas", "dir-[secreto]/foto.png")
    c.sin(t)


def el_tapado_no_rompe_el_reporte(c):
    c.commit({"docker/postgres/foto.png": "x", "a.yml": "postgres://app:" + "postgres@localhost/x"})
    c.espera(1, "docker/postgres/foto.png (actual)")
    c.sin("[secreto]/")
    largo = "".join(random.SystemRandom().choice(string.ascii_lowercase) for _ in range(16))
    c.commit({"d-%s/x.png" % largo: "x", "b.yml": "postgres://app:%s@localhost/x" % largo})
    c.espera(1, "d-[secreto]/x.png")
    c.sin(largo)


def claves_en_minusculas(c):
    clave = "Zk9" + "qLm2wX"
    c.commit({"a.yml": "postgres://app:%s@localhost/x" % clave, "b.txt": clave + "@ventas-peru.pe"})
    c.espera(1, "[correo] [secreto]@ventas-peru.pe")  # los correos se muestran en minúsculas
    c.sin(clave)


def muchos_hallazgos(c):
    """El tiempo no puede crecer con el cuadrado de los hallazgos."""
    c.terminos.write_text("")  # «acme» puede salir por azar en un token
    c.commit({"a.txt": "".join("token = %s\n" % token() for _ in range(1500)), "b.csv": "".join("%d,ana%d@ventas-peru.pe\n" % (n, n) for n in range(40000))})
    inicio = time.time()
    c.espera(1, "Bloquea (1500)", "Lo decides tú (40000)")
    assert time.time() - inicio < 60, "tardó %d s" % (time.time() - inicio)


def linea_de_cada_dato(c):
    c.commit({"a.txt": "uno\n%s\ncontacto:%s\nde Acmé\n" % (CORREO, "beto@ventas-peru.pe")})
    c.espera(1, "%s — a.txt (actual), línea 2" % CORREO, "a.txt (actual), línea 3, columna 10", "Acmé — a.txt (actual), línea 4")


def modulo():
    spec = importlib.util.spec_from_file_location("revisar", SCRIPT)
    sys.dont_write_bytecode = True
    r = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(r)
    return r


def cada_forma_de_url(c):
    """Qué avisa cada forma, ni más ni menos."""
    r = modulo()
    a, pg = "Zk9" + "qLm2", "postgres:" + "//app:"
    url, correo, duda = "posible clave en una URL", "correo", "correo o clave"
    for texto, clases in (
        (pg + a + "@h", ["secreto"]), (pg + "P@" + a + "@db.casa.pe", ["secreto"]), (pg + a + "@h/x,foo@casa.pe", ["secreto", duda]),
        (pg + "${CLAVE}@db.casa.pe", []), (pg + "password@db.casa.pe", []), (pg + "@db", []), (pg + "ab@db", [url]),
        (pg + "pass@" + a + "@db", [url]), (pg + "$A@" + a + "@db", [url]), (pg + "1433;clave=" + a + "@db", [url, "posible clave en un campo"]),
        ("https://h.pe:443/@x/y", []), ("https://h.pe:443/a,b@c", [url]), ("http:" + "//web:3000/@x/y", ["secreto"]), ("http://{host}:{port}/pkg@1", [url]),
        ('{"url":"http://h.pe","email":"%s"}' % CORREO, [correo]), ('{"url":"http://h.pe:80/x","email":"%s"}' % CORREO, [correo]),
        ('{"r":"redis://c:6379/0","email":"%s"}' % CORREO, [duda]), ("<b>http://a.pe:80</b>@z", []), ("usuario:P@ss.word@db", [duda]),
    ):
        salida = list(r.privados_en(texto, "archivo"))
        assert [s[0] for s in salida] == clases, "%s: %s" % (texto, salida)
    for texto, valores in (
        ("password=%s@casa.pe" % a, [a + "@casa.pe"]), ("Password=%s;Encrypt=1" % a, [a]), ("password: %s" % a, [a]), ('password: %s otra="valor"' % a, [a]), ("PASSWORD=${A:-${B:-%s}}" % a, [a]),
        ('password: Mapped[str | None] = "%s"' % a, [a]), ('dbPassword: Promise<string | null> = "%s"' % a, [a]), ("password: %s.%s" % (a, a), [a + "." + a]), ('p={"password":%s"}' % a, [a]),
    ):
        assert [s[2] for s in r.privados_en(texto, "archivo")] == valores, texto
    assert [s[1] for s in salida] == ["…@…"], salida  # «ss.word» no es un host
    for texto, visto in (
        (pg + "x@y,foo@db.casa.pe", "…@…"), (pg + "1433;x-clave=" + a + "@db", "…=…"), ("DB_PASSWORD=" + a, "PASSWORD=…"), ("token: Zk9qClave=" + a, "Clave=…"), ('password: "$%s"' % a, "password=…"),
        ('{password:e,email:"%s"}' % CORREO, "…@…"), ("password=" + a + "|email=" + CORREO, "…@…"),
        ("postgres:" + "//app:" + "x" * 7000 + "1@h", "clave-en-url"),
    ):
        assert visto in [s[1] for s in r.privados_en(texto, "archivo")], texto


def ni_desaparece_ni_se_ve(c):
    """Con cualquier cosa pegada delante, un correo se avisa siempre; una clave se avisa y no se muestra."""
    r = modulo()
    trozos = """ " ' ` < > </b> , ; = ( [ { } : / ? & # | \\" \\/ x 443 $P ${P} "k": http://h.pe https://h.pe:443 @ false encrypt=false;
        postgres://app: redis://c:6379 localhost mailto: <p>""".split() + [" "]
    for largo in (1, 2, 3):
        for delante in itertools.product(trozos, repeat=largo):
            texto = "".join(delante) + CORREO
            assert list(r.privados_en(texto, "archivo")), "desaparece: " + texto
    assert list(r.privados_en(":/\\/http://h.pe" + CORREO, "archivo"))
    a, b = "zk9qlm", "wx2prt"
    signos = "@'\"<>`/\\#?&=,;:|()[]{}$%!*+~^.-_"
    urls = ("postgres://app:%s@%s/x", "postgres://:%s@%s", "postgres:\\/\\/app:%s@%s", "https://u:%s@%s", "usuario:%s@%s", "usuario/%s@%s")
    for dentro in ("%s", '"%s"', "'%s'", '{"u":"%s"}', "u=%s", "<a>%s</a>", "x %s y", "`%s`", "'http://h.pe:80','%s'"):
        for url, medio, host in itertools.product(urls, signos, ("db.ventas-peru.pe", "localhost", "10.0.0.5")):
            texto = dentro % (url % (a + medio + b, host))
            visto = " ".join(v for _, v, _, _ in r.privados_en(texto, "archivo"))
            assert a not in visto and b not in visto, "se ve: " + texto
            assert visto or url.startswith("usuario"), "no se avisa: " + texto
    visto = [v for _, v, _, _ in r.privados_en("postgres://app:%s'x@%s@db.ventas-peru.pe/x" % (a, b), "archivo")]
    assert visto and not any(a in v or b in v for v in visto), visto  # con una arroba dentro de la clave
    for resto in ("123/a\",b", "123/a'=b", "1/a',b"):
        visto = [v for _, v, _, _ in r.privados_en("postgres:" "//app:%s%s@db.ventas-peru.pe/x" % (resto, b), "archivo")]
        assert not any(b in v for v in visto), visto
    for dentro, uno, otro in itertools.product(("%s", '"%s"', '{"u":"%s"}'), signos, signos):
        texto = dentro % ("postgres://app:%s@db.ventas-peru.pe/x" % (a + uno + otro + b))
        visto = " ".join(v for _, v, _, _ in r.privados_en(texto, "archivo"))
        assert a not in visto and b not in visto, "se ve: " + texto
        assert visto, "no se avisa: " + texto


def claves_con_arroba(c):
    a, b = "Zk9" + "qLm", "wX2" + "pRt"
    for n, clave in enumerate((a[0] + "@" + a[1:] + b, "@" + a + b, a[:2] + "@" + a[2:] + b, "Trueno" + b, a + "false" + b, a + "null", "pass@" + a, "$A@" + a)):
        for k, host in enumerate(("db", "db.ventas-peru.pe", "${DB_HOST}", "' + host")):
            c.commit({"%d-%d.txt" % (n, k): "u: postgres://app:%s@%s" % (clave, host)})
            c.espera(1, "%d-%d.txt (actual), línea 1" % (n, k), args=("--local", str(c.repo), "--todo"))
            c.sin(a[2:], b)
    c.commit({"s.txt": "smtp://ana@ventas-peru.pe:%s@smtp.ventas-peru.pe:587" % (a + b)})
    c.espera(1, "smtp://… — s.txt")
    c.sin(a, b)
    c.commit({"p.json": '{"api":"http://localhost:3000/v1","password":"P@%s"}' % b, "r.json": '{"r":"redis://c:6379/0","p":"P@%s"}' % b})
    c.correr()
    c.sin(b)


def clave_en_un_campo(c):
    a, b = "Zk9" + "q", "Lm2w" + "X7"
    formas = (
        "services:\n  db:\n    environment:\n      POSTGRES_PASSWORD: %s\n", "x\n\n\nspring.datasource.password=%s", 'x\n\n\n{"user":"a","password":"%s"}',
        'x\n\n\n"Server=h;Password=%s;Encrypt=false"', "x\n\n\nconst c = { dbPass: '%s' }", 'x\n\n\n<add key="Password" value="%s"/>',
        "x\n\n\n<password>%s</password>", "x\n\n\nALTER USER a WITH PASSWORD '%s';", "x\n\n\nexport DB_PASS=%s", "x\n\n\ncontraseña: %s",
        'x\n\n\n{"u":"mongodb://localhost:27017/tienda","password":"%s"}', 'x\n\n\nos.environ["DB_PASSWORD"] = "%s"', "x\n\n\nDB_PASSWORD_PROD='%s'",
        "x\n\n\nPOSTGRES_PASSWORD: ${DB_PASSWORD:-%s}", "x\n\n\nPASSWORD: ${A:-${DB_PASSWORD:-%s}}", "x\n\n\nconst dbPassword: string | null = '%s'", 'x\n\n\nPASSWORD="${DB_PASSWORD-%s}"', 'x\n\n\np = os.getenv("DB_PASSWORD", "%s")', "x\n\n\npassword: process.env.DB_PASSWORD || '%s'",
        'x\n\n\npassword = os.environ.get("DB_PASSWORD","%s")', "x\n\n\npassword=${P};db_password=%s", "x\n\n\n" + "a_" * 25 + "password=%s", "x\n\n\n" + "a_" * 45 + "password=%s",
        "x\n\n\nspring.datasource.password=${DB_PASSWORD:%s}", "env:\n\n- name: DB_PASSWORD\n  value: %s", 'x\n\n\n{"name": "DB_PASSWORD", "value": "%s"}', 'x\n\n\n{"name":"DB_PASSWORD","value":"%s"}',
        'x\n\nvariable "db_password" {\n  default = "%s"\n}', 'x\n\n\nc.setPassword("%s");', 'x\n\n\nconst dbPassword: string = "%s";', "x\n\n\nENV DB_PASSWORD %s", "x\n\n\n  PASS: %s", "x\n\n\nPASS: %s # la de pruebas", "x\n\n\nPASS: '%s'",
        "x\n\n\nmysql --password %s -u a", "x\n\n\n| DB_PASSWORD | `%s` |", "x\n\n\nCREATE USER a IDENTIFIED BY '%s'",
    )
    for n, forma in enumerate(formas):
        for k, signo in enumerate("!@#$&*"):
            c.commit({"%d-%d.txt" % (n, k): forma % (a + signo + b)})
        c.espera(1, *["%d-%d.txt (actual), línea 4" % (n, k) for k in range(6)], args=("--local", str(c.repo), "--todo"))
        c.sin(a, b)
    c.commit({a + "!" + b + ".txt": "x\n" + CORREO})
    c.espera(1, "[secreto].txt", args=("--local", str(c.repo), "--todo"))
    c.sin(a + "!")
    c.commit({"l-1xy.txt": "clave: l-1xy"})  # un valor tan corto no se tapa en el resto del reporte
    c.espera(1, "l-1xy.txt (actual), línea 1", args=("--local", str(c.repo), "--todo"))
    valor = "Zk9" + "qLm2wX7pRt4vNb8"
    c.git("checkout", "-q", "--orphan", "nueva")
    c.git("rm", "-rqf", ".")
    c.commit({"g.txt": 'api_secret = "%s"' % valor})
    c.git("branch", "-q", "-D", "main")
    c.espera(1, "Bloquea (1)", "generic-api-key")
    c.sin("en un campo", valor)  # gitleaks ya la dio


def campos_sin_clave(c):
    c.commit({"a.txt": "\n".join((
        'password = os.environ["DB_PASSWORD"]', "password: string;", "password=req.body.password,", "password: ${{ secrets.X1 }}", "PASSWORD=${DB_PASS1:?x}",
        'password: "Enter your password"', '"password": "%s"', 'password = getenv("P1")', "password_url=https://a1.pe/x", 'type="password"', "secret: /run/secrets/db1",
        "password=<your-password>", "pwd = hashlib.sha256(b).hexdigest()", "bypass: abc123!", "pass: {{ .Values.p1 }}", "const clave = datos[0].clave1;",
        "password: Optional[str] = None", "password=self.password2,", "PASSWORD=changeme", "PASSWORD=${DB_PASSWORD:-changeme}", "PASSWORD=${DB_PASSWORD:-${OTRA_CLAVE1}}", 'p = os.getenv("DB_PASSWORD", "")', "pwd = $contrasena1",
        'password != "x1y2z3"', "password:function(e){return",
        "--- PASS: TestX12 (0.00s)", "PASS: 12/12", "PASS: TestX12", "PASS: caso-3 termina bien", "la clave: línea por línea", "password is1234x", "setPassword(user.clave1)",
    ))})
    c.espera(0)


def correos_junto_a_false(c):
    for n, forma in enumerate(("1,http://h.pe:80,false,%s", "jdbc:sqlserver://h:1433;encrypt=false;user=%s", "ssl=false,admin=%s", "%s_viejo", "%s-viejo")):
        correo = "ana%d@ventas-peru.pe" % n
        c.commit({"%d.txt" % n: forma % correo})
        c.espera(1, "[correo", "%d.txt (actual)" % n)


def datos_con_escapes(c):
    formas = (
        ("Acm\\u00e9", "ana\\u0040"), ("Acm%C3%A9", "ana%40"), ("Acm&eacute;", "ana&#64;"), ("Acm&#xe9;", "ana&#x40;"),
        ("Acm\\xc3\\xa9", "ana\\x40"), ("Acm\\303\\251", "ana\\100"), ("Acm%25C3%25A9", "ana%2540"), ("Acm\\u{e9}", "ana\\u{40}"),
    )
    for n, (termino, correo) in enumerate(formas):
        nombre = "%d.txt" % n
        c.commit({nombre: "uno%%0Ados\n%s\n%sventas-peru.pe" % (termino, correo)})
        c.espera(1, "Acmé — %s (actual), línea 2" % nombre, "%s — %s (actual), línea 3" % (CORREO, nombre))
        c.git("rm", "-q", nombre)
        c.git("commit", "-q", "--amend", "--allow-empty", "-m", "x")
    clave = "Zk9" + "%40" + "qLm2wX"
    c.commit({"u.txt": "postgres://app:%s@localhost/x" % clave})
    c.espera(1, "Bloquea (1)")  # la misma clave con y sin escapes es una sola
    c.sin("qLm2wX")


def termino_de_varias_palabras(c):
    c.terminos.write_text("Banco Norte\nCasaVerde\n", encoding="utf-8")
    for n, forma in enumerate(("banco-norte", "BancoNorte", "BANCO_NORTE", "banco.norte", "Banco%20Norte", "banco  norte")):
        c.commit({"%d.txt" % n: forma})
        c.espera(1, "Banco Norte", "%d.txt (actual)" % n, args=("--local", str(c.repo), "--todo", "--terminos", str(c.terminos)))
    c.commit({"v.txt": "casa verde"})
    c.espera(1, "CasaVerde — v.txt")


def claves_con_forma_de_correo(c):
    a, b = "Zk9" + "qLm", "wX2" + "pRt"
    host = "db.ventas-peru.pe"
    for texto in (
        "postgres:" "//app:%s/%s@%s/x" % (a, b, host), "postgres:" "\\/\\/app:%s\\/%s@%s" % (a, b, host),
        "sqlplus usuario/%s@%s" % (b, host), "usuario:%s#%s@%s" % (a, b, host), "usuario:%s=%s@%s" % (a, b, host), "usuario/%s=%s@%s" % (a, b, host), "https://%s@%s/x" % (b, host),
        "https://h.pe:443/%s@%s" % (b, host), "usuario:%s\"%s@%s" % (a, b, host), "usuario:%s'%s@%s" % (a, b, host),
        *("postgres:" "//app:%s%s%s@%s/x" % (a, q, b, h) for q in "'\"<>" for h in (host, "localhost", "10.0.0.5")),
        "u: 'postgres://app:%s'%s@db'" % (a, b), '{"u":"postgres://app:%s<%s@db"}' % (a, b),
    ):
        c.commit({"a.txt": texto})
        c.espera(1, "a.txt (actual)")
        c.sin(a, b)


def correos_pegados(c):
    for n, forma in enumerate((
        '{"url":"https://tienda.pe","email":"%s"}', '{"url":"https://tienda.pe:443","email":"%s"}',
        '{"url":"http://localhost:3000/x","email":"%s"}', "<a>http://tienda.pe:80</a><b> %s", "['redis://cache:6379','%s']",
        "mailto:%s", "<%s>", "<b>%s</b>", "a;%s", "correo=%s", "x https://tienda.pe %s", "uno\n%s"
    )):
        correo = "ana%d@ventas-peru.pe" % n
        c.commit({"%d.txt" % n: forma % correo})
        c.espera(1, "[correo] " + correo)
    c.commit({"y.txt": '{"url":"http://localhost:3000","otra":"x"} {"r":["redis://cache:6379"],"v":"@x/y"} <b>http://a.pe:80</b>@z'})
    c.correr()
    c.sin("y.txt")
    c.commit({"w.txt": "https://h.pe:$abc/def@otro.ventas-peru.pe"})
    c.espera(1, "correo o clave] …@otro.ventas-peru.pe — w.txt")
    c.commit({"z.txt": "https://tienda.pe?m=otra@ventas-peru.pe"})
    c.espera(1, "correo o clave] …@ventas-peru.pe")


def todos_los_lugares(c):
    c.commit({"%d.txt" % n: "%s %d" % (CORREO, n) for n in range(5)})
    c.espera(1, "y 2 más")
    c.espera(1, "0.txt", "1.txt", "2.txt", "3.txt", "4.txt", args=("--local", str(c.repo), "--todo"))
    c.sin(" más")


def señales(c):
    """Cerrar la terminal o parar el proceso no puede dejar la copia en disco."""
    c.commit({"d/%d.txt" % n: str(n) for n in range(4000)})
    for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        p = subprocess.Popen(
            [sys.executable, SCRIPT, "--local", str(c.repo), "--terminos", str(c.terminos), "--decisiones", str(c.decisiones)],
            env=c.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        limite = time.time() + 30
        while not list(c.tmp.glob("publicar-repo-*/piezas/3000")) and p.poll() is None and time.time() < limite:
            time.sleep(0.005)
        assert p.poll() is None, "terminó antes de la señal"
        p.send_signal(s)
        time.sleep(0.03)
        if p.poll() is None:  # al cerrar una terminal suelen llegar dos
            p.send_signal(s)
        assert p.wait() == 2, "exit %s con %s" % (p.returncode, s)
        assert not list(c.tmp.glob("publicar-repo-*")), "quedó la copia con %s" % s


def el_repo_no_puede_callar(c):
    t = token()
    c.commit({
        "a.txt": t + " # gitleaks" + ":allow\n",
        ".gitleaks.toml": "[allowlist]\npaths = ['''.*''']\n",
        ".gitleaksignore": "a.txt:github-pat:1\n",
    })
    c.env["GITLEAKS_CONFIG"] = str(c.repo / ".gitleaks.toml")
    c.espera(1, "github-pat")


def misma_fuga_un_hallazgo(c):
    t = token()
    c.commit({"a.txt": "k=%s\n" % t})
    c.commit({"a.txt": "otra\nk=%s\n" % t})
    c.espera(1, "Bloquea (1)")
    assert "(actual), línea 2, columna 3; a.txt (historial" in c.salida, c.salida


def archivos_peligrosos(c):
    nombres = [".env", ".env.production", "x/llave.pem", "id_rsa", "credentials-prod.json", "datos.sql.gz", "app.sqlite", "x.bak", "prod.env", "c/db.env", ".envrc"]
    c.commit({n: "nada" for n in nombres})
    c.commit({}, borrar=nombres)
    c.espera(1, "Bloquea (%d)" % len(nombres), *nombres)


def misma_version_dos_rutas(c):
    c.commit({"a/nota.txt": "igual", "b/.env": "igual"})
    c.espera(1, "[archivo que no debe publicarse] b/.env — b/.env (actual)")


def volcado(c):
    c.commit({"datos.txt": "--\n-- PostgreSQL database dump\n--\nCOPY x\n"})
    c.espera(1, "volcado de base de datos] datos.txt")


def datos_personales(c):
    c.commit({"a.txt": "%s\n%s/repo\nRUC %s\nhttp://%s:80\nsrv.interno.%s\n" % (CORREO, RUTA, RUC, IP, "corp")})
    c.espera(1, "Lo decides tú (5)", CORREO, RUTA, RUC, IP, "srv.interno.")


def correo_del_autor(c):
    c.commit({"a": "a"}, GIT_AUTHOR_EMAIL=CORREO)
    c.espera(1, "[correo] " + CORREO, "commit ")


def terminos(c):
    c.git("branch", "feat/ACME-x")
    c.commit({"a.txt": "proyecto para acme\n", "abcxyzdef.txt": "nada"})
    c.espera(1, "Lo decides tú (1)", "término privado] Acmé", "nombres de ramas")
    c.commit({"b.txt": "cliente xyz."})
    c.espera(1, "Lo decides tú (2)", "término privado] XYZ")


def termino_en_nombre(c):
    c.commit({"docs/Acmé.md": "nada"})
    c.espera(1, "término privado] Acmé")


def utf16(c):
    c.commit({"a.txt": ("correo " + CORREO).encode("utf-16")})
    c.espera(1, CORREO)


def binarios_y_opacos(c):
    c.commit({"foto.png": b"\x89PNG\0", "contrato.pdf": "%PDF-1.4 texto"})
    c.espera(1, "mirar a mano] foto.png", "mirar a mano] contrato.pdf")
    for n in range(6):  # cada versión se decide aparte, también las que ya no son la actual
        c.decidir("visto")
        c.espera(0, "ya decididos: %d" % (n + 2))
        c.commit({"foto.png": b"\x89PNG\0" + os.urandom(8)})
        c.espera(1, "Lo decides tú (1)", "foto.png (actual)")
    c.commit({"foto.png": b"\x89PNG\0" + os.urandom(8)})
    c.espera(1, "Lo decides tú (2)", "foto.png (historial")


def lfs_y_submodulo(c):
    c.commit({"g.bin": "version https://git-lfs.github.com/spec/v1\noid sha256:0\nsize 1\n"})
    c.git("update-index", "--add", "--cacheinfo", "160000,%s,otro" % c.git("rev-parse", "HEAD").strip())
    c.git("commit", "-q", "-m", "sub")
    c.espera(1, "Git LFS", "submódulo", "otro")


def decisiones(c):
    c.commit({"a.txt": CORREO})
    c.espera(1)
    ident, = c.ids()
    c.decisiones.write_text(ident + "\n")
    c.espera(1)  # sin razón no cuenta
    c.decisiones.write_text(ident + " es público\n")
    c.espera(0, "ya decididos: 1")


def un_secreto_no_se_acepta(c):
    c.commit({"a.txt": token()})
    c.espera(1)
    ident, = c.ids()
    for razon, codigo in (("ya lo sé", 1), ("falso positivo:", 1), ("falso positivo: ejemplo", 0)):
        c.decisiones.write_text("%s %s\n" % (ident, razon))
        c.espera(codigo)


def sin_terminos(c):
    c.commit({"a.txt": token()})
    c.terminos.unlink()
    c.espera(2, "lista de términos", "github-pat")


def terminos_vacios(c):
    c.terminos.write_text("# ninguno\n")
    c.espera(0, "está vacía")


def terminos_dentro_del_repo(c):
    c.terminos = c.repo / "terminos.txt"
    c.terminos.write_text("Acme\n")
    c.espera(2, "dentro del repo")


def gitleaks_que_no_sirve(c):
    for cuerpo, texto in (
        ("exit 1", "exit 1"),
        ("exit 0", "exit 0"),
        ("exit 10", "reporte"),
        ('while [ $# -gt 0 ]; do [ "$1" = --report-path ] && echo "[]" > "$2"; shift; done; exit 10', "no está revisando"),
    ):
        g = c.dir / "bin" / "gitleaks"
        g.write_text("#!/bin/sh\n%s\n" % cuerpo)
        g.chmod(0o755)
        c.env["PATH"] = "%s:%s" % (g.parent, os.environ["PATH"])
        c.espera(2, texto)


def sin_gitleaks(c):
    (c.dir / "solo").mkdir()
    os.symlink(shutil.which("git"), str(c.dir / "solo" / "git"))
    c.env["PATH"] = str(c.dir / "solo")
    c.espera(2, "falta gitleaks")


def clon_parcial(c):
    c.commit({"a": "a"})
    c.git("clone", "-q", "--depth", "1", "file://%s" % c.repo, str(c.dir / "corto"), cwd=c.dir)
    c.espera(2, "shallow", args=("--local", str(c.dir / "corto")))


def no_es_repo(c):
    c.espera(2, "no es un repo", args=("--local", str(c.casa)))


def no_toca_el_repo(c):
    antes = c.git("for-each-ref") + c.git("status", "--porcelain", "--ignored")
    os.utime(str(c.repo / "README.md"), (1, 1))  # un git status normal reescribiría el índice
    indice = (c.repo / ".git" / "index").read_bytes()
    c.correr()
    assert indice == (c.repo / ".git" / "index").read_bytes()
    assert antes == c.git("for-each-ref") + c.git("status", "--porcelain", "--ignored")


def cambios_sin_commit(c):
    (c.repo / "nuevo").write_text("x")
    c.espera(0, "cambios sin commit")


def github_limpio(c):
    c.github()
    c.espera(0, "1 commits", args=("o/r",))


def github_textos(c):
    """Cada lugar de GitHub donde se escribe texto, uno por uno."""
    lugares = dict(
        issues=[{"number": 3, "title": "t", "body": "@"}],
        issues__comments=[{"body": "@", "html_url": "https://github.com/o/r/issues/3#c1"}],
        pulls__comments=[{"body": "@"}], comments=[{"body": "@"}], labels=[{"name": "l", "description": "@"}],
        milestones=[{"title": "m", "description": "@"}], releases=[{"tag_name": "v1", "name": "", "body": "@"}],
        pulls__5__reviews=[{"body": "@"}],
    )
    lugares[""] = {"description": "@"}
    for ruta, valor in lugares.items():
        t = token()
        cambios = {ruta: json.loads(json.dumps(valor).replace("@", "clave " + t))}
        if "reviews" in ruta:
            cambios["issues"] = [{"number": 5, "title": "", "body": None, "pull_request": {}}]
        c.github(**cambios)
        c.espera(1, "Bloquea (1)", "github-pat", args=("o/r",))
        c.sin(t)


def github_debates(c):
    def consulta(total):
        nodo = {"number": 7, "title": "", "body": "", "comments": {"totalCount": total, "nodes": [
            {"body": "", "replies": {"totalCount": 1, "nodes": [{"body": token()}]}}]}}
        return {"data": {"repository": {"discussions": {"nodes": [nodo]}}}}
    c.github(**{"": {"has_discussions": True}, "graphql": consulta(1)})
    c.espera(1, "discussion #7", args=("o/r",))
    c.github(**{"": {"has_discussions": True}, "graphql": consulta(2)})
    c.espera(2, "más comentarios", args=("o/r",))


def github_logs(c):
    def corridas(*filas):
        return {"total_count": len(filas), "workflow_runs": [dict(id=i, status=s, run_attempt=1, conclusion="success") for i, s in filas]}
    logs = c.zip(uno="clave %s\nip %s\n" % (token(), IP))
    c.github(actions__runs=corridas((1, "completed")), actions__runs__1__attempts__1__logs=logs)
    c.espera(1, "log de CI, corrida 1, intento 1, uno.txt", "1 logs de CI", args=("o/r",))
    c.sin(IP)
    c.github(actions__runs=corridas((1, "completed")), actions__runs__1__attempts__1__logs={"error": 410})
    c.espera(0, args=("o/r",))
    c.github(actions__runs=corridas((1, "completed")), actions__runs__1__attempts__1__logs={"error": 500})
    c.espera(2, "logs de la corrida 1", args=("o/r",))
    c.github(actions__runs=corridas((1, "completed")), actions__runs__1__attempts__1__logs=[])
    c.espera(2, "zip no se pudo abrir", args=("o/r",))
    c.github(actions__runs=corridas((1, "in_progress")))
    c.espera(2, "sin terminar", args=("o/r",))
    c.github(actions__runs=corridas((2, "completed"), (1, "completed")), actions__runs__2__attempts__1__logs={"error": 410})
    c.espera(1, "logs de CI sin leer] 1 corridas", args=("o/r", "--max-corridas", "1"))
    antes = c.ids()
    c.github(actions__runs=corridas((3, "completed"), (2, "completed")), actions__runs__3__attempts__1__logs={"error": 410})
    c.espera(1, "logs de CI sin leer] 1 corridas", args=("o/r", "--max-corridas", "1"))
    assert antes != c.ids(), "la decisión sobre unas corridas valdría para otras"
    antes, datos = c.ids(), corridas((3, "completed"), (2, "completed"))
    datos["workflow_runs"][1]["run_attempt"] = 2  # relanzada: tiene logs nuevos
    c.github(actions__runs=datos, actions__runs__3__attempts__1__logs={"error": 410})
    c.espera(1, "logs de CI sin leer] 1 corridas", args=("o/r", "--max-corridas", "1"))
    assert antes != c.ids(), "la decisión valdría para los logs de un intento nuevo"


def github_reintentos(c):
    """El secreto del primer intento sigue público aunque el último esté limpio."""
    c.github(
        actions__runs={"workflow_runs": [{"id": 1, "status": "completed", "run_attempt": 2, "conclusion": "success"}]},
        actions__runs__1__attempts__1__logs=c.zip(uno=token()), actions__runs__1__attempts__2__logs={"error": 410},
    )
    c.espera(1, "corrida 1, intento 1", args=("o/r",))
    c.github(
        actions__runs={"workflow_runs": [{"id": 1, "status": "completed", "run_attempt": 2, "conclusion": "success"}]},
        actions__runs__1__attempts__1__logs={"error": 410}, actions__runs__1__attempts__2__logs=c.zip(uno=token()),
    )
    c.espera(1, "corrida 1, intento 2", args=("o/r",))


def logs_con_nul(c):
    c.github(
        actions__runs={"workflow_runs": [{"id": 1, "status": "completed", "run_attempt": 1, "conclusion": "success"}]},
        actions__runs__1__attempts__1__logs=c.zip(uno="\0\0 %s de Acmé\n" % CORREO),
    )
    c.espera(1, CORREO, "Acmé", args=("o/r",))
    c.zip(uno=b"\xff\xfe" + b"\0\xd8" * 3000 + b" " + CORREO.encode())  # parece UTF-16 y no lo es
    c.espera(1, CORREO, args=("o/r",))


def github_logs_que_no_existen(c):
    def corrida(final, intentos=1):
        return {"workflow_runs": [{"id": 1, "status": "completed", "run_attempt": intentos, "conclusion": final}]}
    no_hay = {"error": 404}
    for final in ("startup_failure", "action_required", "skipped"):
        c.github(actions__runs=corrida(final), actions__runs__1__attempts__1__logs=no_hay)
        c.espera(0, args=("o/r",))
    c.github(actions__runs=corrida("success"), actions__runs__1__attempts__1__logs=no_hay)
    c.espera(1, "logs de CI que GitHub no devuelve] corrida 1, intento 1", args=("o/r",))
    c.github(  # el final es del último intento: del primero no se sabe
        actions__runs=corrida("skipped", 2), actions__runs__1__attempts__1__logs=no_hay, actions__runs__1__attempts__2__logs=no_hay)
    c.espera(1, "Lo decides tú (1)", "intento 1", args=("o/r",))


def github_sin_issues(c):
    c.commit({"conf.py": token()})
    pr = [{"number": 5, "title": "", "body": "", "pull_request": {}}]
    c.github(issues=pr, issues__comments={"error": 404}, issues__5__comments=[{"body": CORREO}], pulls__5__reviews=[])
    c.espera(1, "github-pat", CORREO, args=("o/r",))
    c.github(issues__comments={"error": 404}, pulls__comments={"error": 404})
    c.espera(1, "github-pat", args=("o/r",))
    c.github(issues=pr, pulls__5__reviews=[], pulls__comments={"error": 404})
    c.espera(2, "pulls/comments", "github-pat", args=("o/r",))  # con PR, un 404 sí es un fallo


def github_commits_sueltos(c):
    """Lo que un push forzado o una rama borrada dejó sin ref se sigue viendo por su SHA."""
    def forzados(*shas, total=None):
        nodos = [{"beforeCommit": s and {"oid": s}} for s in shas]
        eventos = {"filteredCount": total or len(nodos), "nodes": nodos}
        return {"data": {"repository": {"pullRequests": {"nodes": [{"number": 5, "timelineItems": eventos}]}}}}
    c.git("config", "uploadpack.allowAnySHA1InWant", "true")
    c.git("switch", "-q", "-c", "x")
    c.commit({"conf.py": token()})
    sha = c.git("rev-parse", "HEAD").strip()
    c.git("switch", "-q", "main")
    c.git("branch", "-q", "-D", "x")
    c.github()
    c.espera(0, args=("o/r",))
    evento = [{"before": sha}]
    for cambios in ({"activity__force_push": evento}, {"activity__branch_deletion": evento}, {"forzados": forzados(sha, None)}):
        c.github(**cambios)
        c.espera(1, "conf.py (historial, commit %s)" % sha[:8], args=("o/r",))
    ido = "12" * 20
    c.github(activity__force_push=[{"before": ido}, {"before": sha}, {"before": "0" * 39 + "1"}, {"before": "0" * 40}])
    c.espera(1, "conf.py (historial", args=("o/r",))  # uno que ya no existe no tapa al otro
    c.github(activity__force_push=[{"before": ido}], **{"commits__" + ido: {}})
    c.espera(2, "no se pudo traer el commit 12121212", args=("o/r",))
    c.github(activity__force_push={"error": 403})
    c.espera(2, "activity", args=("o/r",))
    pagina = {"data": {"repository": {"pullRequest": {"timelineItems": {"nodes": [{"beforeCommit": {"oid": sha}}, {"beforeCommit": None}]}}}}}
    c.github(forzados=forzados(None, total=2), forzados_de_un_pr=pagina)  # más de una página de un mismo PR
    c.espera(1, "conf.py (historial", args=("o/r",))
    c.github(forzados=forzados(None, total=3), forzados_de_un_pr=pagina)
    c.espera(2, "no se leyeron todos los push forzados del PR #5", args=("o/r",))


def github_refs_de_reemplazo(c):
    c.commit({"conf.py": token()})
    malo = c.git("rev-parse", "HEAD:conf.py").strip()
    c.commit({"conf.py": "limpio"})
    c.git("replace", malo, c.git("rev-parse", "HEAD:conf.py").strip())
    c.github()
    c.espera(1, "conf.py (historial", args=("o/r",))


def github_adjuntos(c):
    c.github(
        releases=[{"tag_name": "v1", "name": "", "body": "", "assets": [{"id": 1, "updated_at": "x", "name": "app.zip"}]}],
        actions__artifacts={"artifacts": [{"id": 1, "name": "informe", "expired": False}, {"id": 2, "name": "viejo", "expired": True}]},
    )
    c.espera(1, "v1: app.zip", "artefacto de CI (no se leyó)] informe", args=("o/r",))
    c.sin("viejo")
    c.decisiones.write_text("".join("%s visto\n" % i for i in c.ids()))
    c.espera(0, args=("o/r",))
    c.github(
        releases=[{"tag_name": "v1", "name": "", "body": "", "assets": [{"id": 1, "updated_at": "y", "name": "app.zip"}]}],
        actions__artifacts={"artifacts": [{"id": 3, "name": "informe", "expired": False}]},
    )
    c.espera(1, "2 por decidir", args=("o/r",))


def github_refs_de_pr(c):
    c.git("switch", "-q", "-c", "x")
    c.commit({"conf.py": token()})
    c.git("update-ref", "refs/pull/9/head", "HEAD")
    c.git("switch", "-q", "main")
    c.git("branch", "-q", "-D", "x")
    c.github()
    c.espera(1, "conf.py (historial", args=("o/r",))


def github_wiki(c):
    c.github(**{"": {"has_wiki": True}})
    c.espera(2, "wiki", args=("o/r",))  # no se pudo leer, y no porque no exista
    c.git("clone", "-q", str(c.repo), str(c.dir / "wiki"), cwd=c.dir)
    otro, c.repo = c.repo, c.dir / "wiki"
    c.commit({"Home.md": token()})
    c.repo = otro
    c.espera(1, "wiki: Home.md", args=("o/r",))


def github_que_falla(c):
    for ruta in ("issues", "issues__comments", "releases", "actions__runs", "actions__artifacts"):
        c.github(**{ruta: {"error": 403}})
        c.espera(2, "gh api", args=("o/r",))


def github_avisos(c):
    c.github(**{"": {"license": None, "visibility": "public"}, "readme": {"error": 404}, "branches__main__protection": {"error": 404}})
    c.espera(0, "licencia", "README", "esté protegida", "YA es público", args=("o/r",))


def error_propio(c):
    c.github(releases=[{"sin": "tag"}])
    c.espera(2, "la revisión se cortó", args=("o/r",))


def nombre_con_control(c):
    c.commit({"a\x1b[2Jb.pem": "x"})
    c.espera(1, "a?[2Jb.pem")
    c.sin("\x1b")


def probar(caso):
    c = None
    try:
        c = Caso()
        caso(c)
        return None
    except Exception as e:
        return "%s: %s: %s" % (caso.__name__, type(e).__name__, e)
    finally:
        if c:
            shutil.rmtree(str(c.dir), ignore_errors=True)


NO_SON_CASOS = {"token", "probar", "modulo"}
CASOS = [f for n, f in list(globals().items()) if type(f) is type(probar) and f.__module__ == __name__ and n not in NO_SON_CASOS]

if __name__ == "__main__":
    if not shutil.which("gitleaks"):
        sys.exit("FALLA: este test necesita gitleaks")
    if len(sys.argv) > 2:
        CASOS = [f for f in CASOS if f.__name__ in sys.argv[2:]]
        assert len(CASOS) == len(sys.argv) - 2, "hay un caso que no existe"
    with ThreadPoolExecutor(min(8, os.cpu_count() or 2)) as hilos:
        fallas = [f for f in hilos.map(probar, CASOS) if f]
    for f in fallas:
        print("FALLA " + f)
    print("%d de %d casos pasan" % (len(CASOS) - len(fallas), len(CASOS)))
    sys.exit(1 if fallas else 0)
