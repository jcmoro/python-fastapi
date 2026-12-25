# Paso 24 — Arreglo de los hallazgos informativos de OpenHack

Este paso arregla los siete hallazgos informativos que dejó la revisión del código con OpenHack
(ver [`security-overview.md`](security-overview.md#revisión-del-código-con-openhack)). Los cuatro
bajos se arreglaron en el [paso 23](step-23-openhack-low-findings.md).

## Por qué

| Hallazgo | Riesgo |
|---|---|
| Límite de ventana fija | Un cliente que agotaba su cupo justo antes del cambio de ventana podía gastar otro cupo entero justo después: el doble del límite en un segundo |
| Carrera en el alta de productos | Dos altas simultáneas del mismo SKU pasaban la comprobación previa; la segunda chocaba con el índice único y respondía 500 en vez del 409 documentado |
| Listado de productos | `GET /products` ordenaba por `created_at` sin índice: cada petición anónima recorría y ordenaba la tabla entera |
| Superusuario de Postgres | La API, `migrate` y `reindex` usaban el mismo usuario, que es el superusuario del cluster. Quien comprometiera la API tendría la base de datos entera |
| Contenedor como root | La imagen no tenía `USER` y los manifiestos no tenían `securityContext`: root, raíz escribible y las capacidades por defecto |
| Modelo de embeddings | Se descargaba por nombre, sin fijar revisión ni comprobar hashes |
| Dependencias | Solo rangos `>=`, sin lockfile, y la imagen base por etiqueta mutable |

## Decisiones (con el usuario, 2026-12-25)

| Tema | Decisión |
|---|---|
| Dependencias | pip-tools con hashes: un `requirements-dev.lock` instalado con `--require-hashes`, y la imagen base fijada por digest |
| Listado | Solo el índice. El límite de peticiones anónimas se deja al ingress, como propuso el triage |
| Contenedor | Usuario sin privilegios y `securityContext`. Se mantiene una sola imagen para desarrollo y Kubernetes |

## Qué

1. **Catálogo** (`fix/catalog-sku-race-and-list-index`):
   - El repositorio inserta dentro de un savepoint y traduce la violación del índice único a `DuplicateSkuError`, que ya se mapea a 409. La sesión sigue usable después.
   - El índice único es ahora la única comprobación: desaparece la consulta previa `exists_sku` del caso de uso, del puerto y de sus implementaciones, y el repositorio falso de los tests unitarios lanza `DuplicateSkuError` igual que el real.
   - Índice `ix_products_created_at_id` sobre `(created_at, id)` y orden por esas dos columnas, de modo que los productos creados en el mismo instante se paginan siempre igual. Nueva migración `c1e39315e3bf`.
2. **Límite** (`fix/sliding-window-rate-limit`): `SlidingWindowRateLimiter` sustituye a `FixedWindowRateLimiter`. Guarda las marcas de tiempo recientes de cada cliente (como mucho `limit`), así que nunca pasan más de `limit` peticiones en ninguna ventana. Lo usan el asistente y `/auth/token`.
3. **Imagen** (`build/harden-image`):
   - `requirements-dev.lock` fija las 98 dependencias, incluidas `setuptools` y `wheel` para la instalación editable, con todos sus hashes. pip falla si falta alguna. `make lock` lo regenera tras editar `pyproject.toml` y es determinista.
   - `python:3.13-slim` se fija por digest. Dependabot ya vigila pip y docker cada semana.
   - `embedding-model.sha256` guarda el SHA-256 de los cinco ficheros del modelo, cuya ruta incluye el commit del repositorio de origen (`faf4aa42…`). Si cambia cualquiera, la construcción falla. `EMBEDDING_MODEL` deja de ser un argumento de construcción: cambiar de modelo obliga a editar el `Dockerfile` y ese fichero.
   - La imagen corre como el usuario `app` (uid 10001). En Kubernetes no puede tocar el código porque la raíz es de solo lectura. En compose, `/app` es suyo para que pytest, mypy y ruff guarden su caché.
   - La API, `migrate`, `reindex` y el CronJob tienen `runAsNonRoot`, `seccompProfile: RuntimeDefault`, sin escalada de privilegios, sin capacidades y con la raíz de solo lectura; `/tmp` es un `emptyDir`.
   - `make format`, `make migration` y `make lock` escriben en el host, así que corren con el uid del host (`HOST_USER` en el `Makefile`).
4. **Postgres** (`fix/k8s-db-least-privilege`):
   - Un script de initdb crea el rol `catalog_app` y le da, por defecto, `SELECT`, `INSERT`, `UPDATE` y `DELETE` sobre las tablas que creen después las migraciones.
   - La API y los reindex usan `DATABASE_URL`, con `catalog_app`. `migrate` usa `MIGRATE_DATABASE_URL`, con el propietario, porque crea tablas y la extensión `vector`.

## Riesgos que quedan

- **Ráfagas de peticiones anónimas** en `GET /products` y en las demás rutas públicas: se limitan en el ingress, que este repositorio no define.
- **NetworkPolicy.** No se ha añadido: kindnet, la red por defecto de kind, no las aplica, así que no se podría comprobar.
- **El rol se crea solo con el volumen vacío.** Un cluster que ya tenga datos necesita crear `catalog_app` a mano o recrear el volumen.
- **Compose sigue con el superusuario.** Es solo para desarrollo y, desde el paso 23, solo escucha en `127.0.0.1`.
- **Una sola imagen.** La de Kubernetes sigue llevando las herramientas de desarrollo y `build-essential`.
- **Dependabot no actualiza el lockfile.** No reconoce un lock de pip-tools generado desde `pyproject.toml` con `--extra`. Las versiones fijadas solo cambian con `make lock`.
- **Pillow 13.0.0** (dependencia de fastembed) tiene una vulnerabilidad conocida, CVE-2026-137940, todavía sin versión que la arregle. PyJWT 2.15.1 no tiene ninguna.

## Verificación

Los tres arreglos de código se probaron primero en rojo, con el código sin cambiar, y después en
verde.

**Carrera en el alta.** Test de integración contra Postgres:

```
rojo:  FAILED ...::TestAddAndGet::test_a_duplicate_sku_is_a_conflict_and_keeps_the_session_usable
       sqlalchemy.exc.IntegrityError: duplicate key value violates unique constraint "ix_products_sku"
verde: pasa
```

**Límite.** Con `limit=2`: una petición en el segundo 0, otra en el 59, otra en el 60 y otra en el 61.

```
rojo:  FAILED ...::TestRateLimit::test_no_more_than_the_limit_passes_in_any_window_not_even_at_its_edge
       assert None == 58   (la ventana fija deja pasar la tercera en dos segundos)
verde: pasa
```

**Listado.** Tests de integración:

```
rojo:  FAILED ...::TestList::test_products_created_at_the_same_instant_keep_a_stable_order
       FAILED ...::TestList::test_the_listing_order_is_indexed
verde: pasan
```

Con 200 000 productos, la consulta del listado usa el índice:

```
Limit  (cost=0.42..14.85 rows=200 width=41)
  ->  Index Scan using ix_products_created_at_id on products
```

**Imagen.** Construcción sin caché, en arm64 y en amd64 (la de CI): las 98 dependencias se instalan
con `--require-hashes`, `pip check` no encuentra nada roto y los cinco ficheros del modelo dan `OK`.
`pip-audit --strict -r requirements-dev.lock` solo encuentra la vulnerabilidad de Pillow. Con un hash alterado a propósito, la construcción falla en ese paso.
Dentro de la imagen, `id` da `uid=10001(app)`.

**Kubernetes.** En un cluster kind local con las cuatro ramas fusionadas, con `make k8s-up` y
`make k8s-smoke` (`migrate` aplica también la migración del índice):

```
api:  uid=10001(app)
      touch: cannot touch '/app/x': Read-only file system
      CapEff: 0000000000000000   NoNewPrivs: 1
migrate, reindex y el CronJob terminan; /healthz {"status":"ok"}
```

Rol de la API en Postgres:

```
antes:   ('catalog', True)       create table: allowed
después: ('catalog_app', False)  create table: denied (permission denied for schema public)
```

Con `catalog_app` la API inserta y borra un producto, y el reindex del CronJob lo indexa
(`indexed=1`) y después lo quita (`deleted=1`).

**Puertas de calidad.** `make lint` (ruff, pylint 10.00/10, mypy sin errores) y `make test` en cada
rama. Con las cuatro ramas fusionadas: 316 passed (salen los dos tests de `exists_sku`).
