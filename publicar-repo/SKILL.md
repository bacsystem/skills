---
name: publicar-repo
description: Use before making a private repository public, or before creating a public repo from local code — "hazlo público", "publica este repo", "open source this", "¿puedo abrir este repo?", "make it public" — and to check what a repo that is already public exposes. Looks for secrets in files and full history, files that must not ship, personal and client data, and what GitHub also exposes (issues, PRs, CI logs), and ends in APTO or NO APTO. Read-only.
---

# publicar-repo

## Resumen

Al hacer público un repo se publica **todo**: cada commit de cada rama y de cada PR (también los que un `push --force` o una rama borrada dejaron sueltos), los correos de los autores, las issues, los comentarios y los logs de CI. Un dato borrado en el último commit sigue ahí.

`scripts/revisar.py` lo recorre y termina en **APTO** o **NO APTO**. Solo lee: esta skill no borra, no reescribe el historial y no cambia la visibilidad.

## Flujo

1. **Requisitos.** `git`, `gitleaks` y, para un repo de GitHub, `gh` con sesión iniciada. Si falta uno, dilo y propón instalarlo (`brew install gitleaks`); no lo sustituyas por una búsqueda a mano.
2. **Lista de términos privados.** `~/.config/publicar-repo/terminos.txt`: un cliente, proyecto o nombre de persona por línea. «Banco Norte» encuentra también `banco-norte`, `BANCO_NORTE` y `BancoNorte`; una abreviatura o un nombre sin espacios («banconorte») va en su propia línea. Vive fuera del repo, porque dentro sería la fuga. Si no existe, pide los términos al usuario y créala; no los inventes ni sigas sin ella. No copies la lista a un issue, un PR ni un commit.
3. **Corre la revisión.**
   ```bash
   python3 <carpeta-de-este-skill>/scripts/revisar.py <owner/repo>        # lo que está en GitHub
   python3 <carpeta-de-este-skill>/scripts/revisar.py --local <carpeta>   # todavía no está en GitHub
   ```
   Con un repo que ya está en GitHub usa siempre la primera forma: la segunda no ve issues, PR ni logs.
4. **Presenta el resultado**: primero lo que bloquea, luego lo que hay que decidir. Con `--todo` salen todos los lugares de cada hallazgo, no solo tres. Exit 0 es APTO, 1 es NO APTO y **2 es que algo no se pudo revisar**: arregla la causa y repite, nunca lo cuentes como limpio.
5. **Resuelve cada hallazgo** (abajo) y vuelve a correrla hasta que dé APTO.
6. **La publicación la hace el usuario**, o tú solo si te lo pide después de ver el APTO. Si entra un commit, un comentario o una corrida de CI nueva, se revisa otra vez.

## Qué hacer con cada hallazgo

| Nivel | Qué es | Salida |
|---|---|---|
| **Bloquea** | Secreto, archivo de claves o respaldo, volcado de base de datos | Si es real: **rotarlo primero**, después sacarlo. Si no lo es: descartarlo como falso positivo |
| **Lo decides tú** | Correo, ruta personal, RUC, IP o host interno, término privado, archivo que hay que abrir (PDF, imagen, zip), adjunto o artefacto que no se leyó | El usuario decide **uno por uno**: se publica o se saca |
| **Aviso** | Licencia, README, protección de la rama, ajustes de GitHub | No bloquea |

Las decisiones van en `~/.config/publicar-repo/<owner>--<repo>.decisiones` (con `--local`, `<carpeta>.decisiones`; el reporte dice la ruta), una por línea, con el ID del reporte y la razón:

```
c6b7807e44 RUC público de SUNAT, sale como ejemplo
9f0a11b2c3 falso positivo: clave de ejemplo de la documentación
```

- La decisión sobre un archivo vale para ese contenido: si cambia, se vuelve a preguntar, y cada versión del historial se decide aparte.
- `correo o clave …@host` (o `…@…`, si hay más de una arroba) y `posible clave en una URL` o `en un campo`: podrían ser una clave (`usuario:clave@host`, `DB_PASSWORD=…`). El reporte la tapa y da la línea y la columna; abre el lugar para saberlo, y si es una clave, trátala como un secreto.
- Sin razón, no cuenta. Lo que bloquea solo se descarta con `falso positivo: <por qué>`, y antes hay que abrir el lugar y comprobarlo.
- La decisión es del usuario. No escribas una línea que no haya aprobado, ni apruebes varias juntas porque «parecen iguales».
- Al enseñar un secreto, di la regla y el lugar, nunca el valor.

## Sacar algo del historial

Borrarlo en un commit nuevo no sirve. Hay dos salidas, y las dos las decide el usuario:

- **Repo nuevo con un solo commit** (recomendada): se publica una copia del estado actual ya limpio y el repo original sigue privado. No arrastra historial, PR, issues ni logs. Revisa la copia con `--local` antes de subirla.
- **Reescribir el historial** (`git filter-repo`): conserva los commits, pero cambia todos los SHA y obliga a volver a clonar. Los commits viejos siguen en GitHub (`refs/pull/*` y los que el push forzado deja sueltos, que se abren por su SHA) y solo el soporte de GitHub los quita.

Si el repo **ya es público**, un secreto encontrado está comprometido aunque se borre: rotarlo es lo primero.

## Límites

- No lee imágenes, PDF ni documentos de Office: los lista para abrirlos a mano. `gitleaks` sí abre los `.zip` y similares.
- `gitleaks` salta archivos por su nombre o por cómo empiezan, y no lee UTF-16; el script lo compensa, pero dentro de un `.zip` no puede.
- Lee los datos con escapes (`\u00e9`, `%40`, `&eacute;`…), pero no un nombre o un correo cifrado o en base64.
- En los logs de CI no busca IP ni hosts internos: los de las máquinas de GitHub lo llenarían de ruido. Secretos, correos, rutas personales, RUC y términos sí.
- Con Ctrl-C o al cerrar la terminal, la copia temporal se borra. Con `kill -9` o si se apaga el equipo puede quedar en la carpeta temporal (`publicar-repo-*`), con los secretos en claro: bórrala.
- No ve el historial de ediciones de issues y comentarios, que también es público, ni las imágenes pegadas en ellos.
- No busca nombres de personas, teléfonos ni DNI por su cuenta: agrégalos a la lista de términos.
- Una contraseña se busca dentro de una URL y en un campo con nombre (`password`, `pwd`, `clave`, `secret`…), con el valor justo después del nombre en los formatos corrientes: `.env`, YAML, JSON, XML, SQL, Compose, Kubernetes, Terraform o código. Puede escaparse si está en una frase, si tiene menos de 5 caracteres, si es solo letras o si el campo se llama de otra forma. `gitleaks` descarta por su cuenta lo que empieza por «true» o contiene «false»; las claves dentro de una URL se buscan aparte y no les afecta. Una `variable=clave@host` se muestra como un correo, porque tiene la misma forma. APTO quiere decir «no se encontró nada pendiente», no «no hay nada».

## Errores comunes

| Error | Qué hacer |
|---|---|
| Revisar solo los archivos actuales | Se publica todo el historial: usa el script |
| Borrar el secreto y darlo por resuelto | Rotarlo primero; sigue en el historial |
| Tomar un exit 2 como «sin hallazgos» | Falta revisar algo: arregla la causa y repite |
| Guardar la lista de términos en el repo | Va en `~/.config/publicar-repo/` |
| Fiarse de `gitleaks` a secas | Devuelve «sin fugas» si la carpeta no existe, y obedece las excepciones del propio repo |
