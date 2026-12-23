# CI con GitHub Actions

Añade un único workflow de CI que se ejecuta en cada push a `main` y en cada pull request. Replica exactamente los comandos locales: el lint y los tests se ejecutan dentro de la misma imagen Docker, contra los mismos servicios de postgres, con los mismos targets de `make` que se usan en local.

## Qué se ha añadido

### `.github/workflows/ci.yml`

Un workflow, dos jobs en paralelo.

**Disparadores**:

- `push` sobre `main` — protege la rama principal frente a regresiones en pushes directos (raros, pero posibles).
- `pull_request` (cualquier destino) — controla los merges.
- `concurrency: group: ci-${{ github.ref }}, cancel-in-progress: true` — los pushes a una PR cancelan la ejecución anterior de esa PR. Ahorra minutos de runner.
- `permissions: contents: read` — mínimo privilegio explícito; ningún token puede escribir en el repo desde CI.

**Job: `lint`**

1. Checkout del repo.
2. Configurar Buildx + caché de capas de GHA (`scope=fastapi-api`). Con caché, los builds bajan de ~60s a ~10s.
3. Construir la imagen de la api, etiquetada como `fastapi-api:ci` y `fastapi-api:latest`.
4. Ejecutar `make lint` — `ruff check . && pylint src main.py && mypy src main.py`.

El job de lint **no** levanta postgres. `make lint` usa `--no-deps` para que compose no siga la cadena de `depends_on` que, si no, arrancaría `db` y `db-test`.

**Job: `test`**

1. Checkout del repo.
2. Mismo Buildx + caché + build de la imagen (el scope de la caché de GHA se comparte con el job de lint, así que la primera ejecución del segundo job aprovecha la caché).
3. `make migrate-test` — aplica las migraciones de Alembic a `db-test`. Este es el paso que levanta los servicios de postgres mediante el `depends_on` de `docker compose run`, con los healthchecks bloqueando hasta que ambas BD aceptan conexiones.
4. `make test` — `pytest` sobre la suite (unit + integration + e2e).
5. `docker compose down -v` (siempre, incluso si falla) — limpia los volúmenes con nombre entre ejecuciones.

### `Makefile`

Tres targets usan ahora `docker compose run --rm --no-deps ...`:

- `make lint`
- `make format`
- `make sh`

Ninguno necesita base de datos, así que el flag `--no-deps` evita que compose espere a los healthchecks de `db` y `db-test`. En local, esto reduce el arranque en frío de `make lint` de ~10s a <2s. En CI significa que el job de lint no pierde tiempo levantando postgres.

Los targets que dependen de la BD (`make test`, `make integration-test`, `make e2e-test`, `make migrate*`) mantienen `depends_on` activo para que las BD estén sanas antes de ejecutar cualquier comando de pytest o alembic.

### `docker-compose.yml`

Se fija explícitamente la etiqueta de la imagen de la api:

```yaml
api:
  build: .
  image: fastapi-api:latest
```

Por qué: GHA construye la imagen de antemano con `docker/build-push-action` (para tener la caché de capas de GHA). Después, `docker compose run` busca una imagen con el nombre del proyecto + servicio. Fijar `image:` elimina la ambigüedad: Buildx y compose coinciden en la etiqueta, así que compose reutiliza el build cacheado en lugar de lanzar uno redundante.

En local, el cambio no tiene efecto: `docker compose build` sigue construyendo la misma imagen, solo que con una etiqueta explícita.

## Por qué esta forma

- **Los mismos comandos en local y en CI** — `make lint`, `make migrate-test`, `make test`. Si alguien ejecuta el pipeline completo en local antes de hacer push, CI dará el mismo resultado. Sin sorpresas de «en mi máquina funciona» por un test runner o una versión de Python distintos.
- **Docker para todo, también en CI** — `CLAUDE.md` es explícito: "Everything runs inside Docker." La alternativa (bloque `services:` de postgres + `pip install` en el runner) es más rápida, pero introduce un segundo entorno que mantener sincronizado. Con Buildx + caché de GHA, la diferencia de velocidad es lo bastante pequeña como para no importar.
- **Dos jobs, no uno** — lint y tests son independientes. Ejecutarlos en paralelo reduce aproximadamente a la mitad el tiempo total con la caché fría, y más con la caché caliente. Un lint fallido no bloquea el informe de tests (útil al revisar una PR).
- **Caché de capas de GHA, no caché de pip** — el paso más lento es `pip install -e ".[dev]"`, que vive en una sola capa de Docker. Cachear a nivel de capa (todo el entorno instalado) es más barato que cachear los wheels de pip y reinstalar.
- **`pull_request` sin filtro de rama** — se ejecuta en PRs contra cualquier rama, no solo `main`. Útil al trabajar con ramas que salen de otras ramas de tema o con ramas de release.
- **`down -v` al terminar** — los runners alojados son efímeros, así que técnicamente la limpieza no hace falta, pero un desmontaje explícito saca a la luz problemas (p. ej., la sesión de tests dejando bloqueos) que, si no, aparecerían en silencio en ejecuciones posteriores cuando pasemos a runners propios.

## Qué no hace (a propósito)

- **Sin job de despliegue** — fuera del alcance del plan. Cuando lleguen los despliegues, irán en un workflow aparte (`deploy.yml`) condicionado por `workflow_run` con el CI en verde.
- **Sin subida de cobertura** — `pytest-cov` está en las dependencias de desarrollo, pero aún no está conectado al CI. Se añade cuando haya dónde enviar el informe (Codecov, Coveralls, interno).
- **Sin builds en matriz** — una única versión de Python (3.12, fijada por el Dockerfile). Se añade una matriz solo cuando se requieran varios objetivos.
- **Sin workflow de release / tags** — es otra cuestión.
- **Sin configuración de Dependabot** — también es otra cuestión.

## Verificación

El workflow se ha **escrito de forma estática**, pero aún no se ha ejecutado en GitHub Actions. Los equivalentes locales pasan:

- `make lint` (con el nuevo `--no-deps`) → 10/10, 0 incidencias.
- `make test` → 68 passed.
- `docker compose build` → funciona.
- `docker compose run --rm api alembic upgrade head` (manual) → aplica las migraciones.

El primer push que toque `.github/workflows/ci.yml` ejercitará el workflow de extremo a extremo. Se espera una ejecución con la caché fría (~3-4 minutos) seguida de ejecuciones con la caché caliente de entre 1 y 2 minutos.
