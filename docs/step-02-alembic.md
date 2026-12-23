# Paso 2 — Alembic (migraciones de esquema)

Configura Alembic para que cada cambio de esquema se entregue como una migración versionada y revisable. Todavía sin tablas — este paso solo tiende los raíles y registra la revisión inicial.

## Qué se añadió

### `alembic.ini`

El fichero de configuración de Alembic en la raíz del proyecto.

- **`script_location = alembic`** — las migraciones viven en `./alembic/versions/`.
- **`prepend_sys_path = .`** — añade la raíz del proyecto a `sys.path` para que `env.py` pueda hacer `import shared.infrastructure...` sin trucos de configuración.
- **Sin `sqlalchemy.url`** — ausente a propósito. Lo sobrescribimos desde `env.py` usando `Settings.database_url`, de modo que la fuente de verdad es la configuración de la app y no una configuración duplicada.
- **Logging** — loggers estándar de alembic; nivel INFO para alembic, WARNING para el resto.

### `alembic/env.py`

El punto de entrada que Alembic usa en cada comando. Configurado para **async**:

- Importa nuestra **`Base`** desde `shared.infrastructure.db_base`. A medida que los bounded contexts añadan modelos ORM, sus módulos deben importarse aquí para que `target_metadata = Base.metadata` los vea. El autogenerate compara estos metadatos con la BD real para calcular el diff.
- Lee la URL de **`get_settings().database_url`** en tiempo de ejecución. Se sobrescribe con la variable de entorno `DATABASE_URL` (p. ej. `make migrate-test` la cambia por la URL de la BD de test).
- **`run_migrations_online()`** usa `async_engine_from_config` + `pool.NullPool` (una conexión nueva por ejecución de migraciones, sin pool — más seguro para DDL).
- **`do_run_migrations(connection)`** se ejecuta mediante `connection.run_sync(...)` porque el contexto de migración de Alembic solo es síncrono; es el patrón estándar de Alembic asíncrono.
- **`run_migrations_offline()`** se conserva para `alembic upgrade head --sql` (generar SQL en crudo sin conectarse).

### `alembic/script.py.mako`

La plantilla que Alembic copia al generar una migración nueva. Cambios respecto a la plantilla de serie:

- Usa uniones de Python 3.10+ (`str | None`) en lugar de `Optional[str]`.
- Usa `from collections.abc import Sequence` (la ruta moderna de la stdlib).

Esto encaja con las convenciones del proyecto y evita ruido de lint en cada migración nueva.

### `alembic/versions/`

Donde viven los ficheros de migración individuales. Se crea con un `.gitkeep` para que el directorio vacío quede versionado.

La primera migración es **`b6d5f1088ba4_init.py`** — `upgrade()` / `downgrade()` vacíos. Su único propósito es anclar el historial de migraciones. Tanto `db` como `db-test` quedan en esta revisión tras el paso. A partir de aquí, cada cambio de esquema es un fichero de revisión nuevo.

### Targets del `Makefile`

- **`make migrate`** — `alembic upgrade head` contra la BD de desarrollo.
- **`make migrate-test`** — lo mismo, pero con `DATABASE_URL` sustituida por `TEST_DATABASE_URL` dentro del contenedor de la api. Lo usa la preparación de tests antes de las suites de integración/e2e.
- **`make migration m="..."`** — `alembic revision --autogenerate -m "..."`. Crea un fichero de revisión nuevo a partir del diff entre `Base.metadata` y la BD real.

### `pyproject.toml`

Se añadió un per-file-ignore de ruff para las migraciones autogeneradas:

```toml
"alembic/versions/**" = ["F401", "I001"]
```

Toda plantilla de migración autogenerada incluye `from alembic import op` e `import sqlalchemy as sa` tanto si la migración los usa como si no — los impone el framework y no merece la pena corregirlos fichero a fichero. `I001` (orden de imports) también se desactiva porque el layout lo controla `script.py.mako`.

### `docker-compose.yml`

Se volvieron a añadir dos montajes de volumen ahora que los ficheros existen:

```yaml
- ./alembic:/app/alembic
- ./alembic.ini:/app/alembic.ini
```

Permiten editar las migraciones en el host y que se vean dentro del contenedor al instante, y que las migraciones autogeneradas se persistan de vuelta en el host.

## Por qué esta forma

- **URL desde Settings, no desde `alembic.ini`** — una única fuente de verdad. Cambiar de BD es solo una variable de entorno; sin riesgo de lanzar migraciones contra la BD equivocada porque lo dijera el fichero ini.
- **env.py asíncrono** — mantiene Alembic sobre el mismo engine `asyncpg` que usa la app. Evita meter `psycopg2` o `psycopg` solo para las migraciones.
- **`NullPool` durante las migraciones** — las transacciones DDL no se benefician del pool, y reutilizar conexiones puede causar problemas sutiles con los locks. Una conexión por invocación de `alembic` es más simple.
- **Migración inicial vacía** — evita el antipatrón de «la primera migración es el esquema entero». Los cambios de esquema reales (la tabla `products`) llegan como su propia migración revisable en el paso 6.
- **Dos targets de migración, no uno** — explícito. Ejecutar los tests nunca debería migrar desarrollo sin avisar. Los dos comandos hacen evidente la frontera.

## Verificación

```bash
docker compose exec api alembic current     # → b6d5f1088ba4 (head)
docker compose exec db      psql -U catalog -d catalog      -c "TABLE alembic_version;"
docker compose exec db-test psql -U catalog -d catalog_test -c "TABLE alembic_version;"
```

Ambas deberían mostrar `b6d5f1088ba4`.

## Qué NO hace todavía

- No hay tabla `Product` — solo existe `alembic_version`.
- Sin salida de autogenerate — aún no hay modelos registrados contra `Base` (del paso 3 en adelante).
- Sin hook de CI — `make migrate` se invoca a mano por ahora.
