# Paso 1 — Infraestructura de Postgres

Deja preparado todo lo que la app necesita para hablar con PostgreSQL **antes** de que exista código de producto. Sin lógica de dominio en este paso.

## Qué se añadió

### `pyproject.toml`

- **`asyncpg>=0.30`** — driver asíncrono de PostgreSQL. Lo usa SQLAlchemy cuando la URL empieza por `postgresql+asyncpg://`. No bloquea el event loop; necesario para cualquier concurrencia de I/O en FastAPI.
- Eliminado `aiosqlite` — no usamos SQLite.
- `alembic>=1.13` ya estaba en las dependencias; se configurará en el paso 2.

### `docker-compose.yml`

Ahora hay tres servicios: `api`, `db`, `db-test`.

- **`db`** (`postgres:16-alpine`) — base de datos principal para el entorno de desarrollo. Usa un volumen con nombre `catalog-db-data` para que los datos sobrevivan a `docker compose down`. Expuesta en el puerto `5432` del host para herramientas externas (psql, clientes gráficos).
- **`db-test`** (`postgres:16-alpine`) — base de datos dedicada a tests. Monta los datos en **`tmpfs`** (RAM), así que cada reinicio del contenedor arranca limpio y los tests son rápidos. Expuesta en el puerto `5433` del host para no chocar con `db`.
- **healthcheck** en ambas — `pg_isready`. El servicio `api` usa `depends_on: condition: service_healthy` para no arrancar nunca antes de que postgres acepte conexiones.
- **Entorno de `api`**:
  - `DATABASE_URL` → apunta a `db` dentro de la red de compose.
  - `TEST_DATABASE_URL` → apunta a `db-test`. El contenedor de la api la lee; los tests la recogen a través de `Settings`.
- **Volúmenes montados en `api`** — solo el código de la aplicación (`src/`, `tests/`, `main.py`, `pyproject.toml`). Los montajes de Alembic se añaden en el paso 2, después de que `alembic init` cree los ficheros.

### `src/shared/infrastructure/settings.py`

Se añadieron dos campos:

- **`database_url`** — URL de la BD principal. Por defecto apunta al servicio de compose `db`.
- **`test_database_url`** — URL de BD usada solo en las fixtures de test. Por defecto apunta a `db-test`.

Ambos son `str` a secas. El `PostgresDsn` de Pydantic no acepta de forma nativa el sufijo de driver `+asyncpg`, así que lo dejamos como `str`. El formato lo hace cumplir SQLAlchemy al parsear la URL.

### `src/shared/infrastructure/db_base.py`

Una sola clase:

```python
class Base(DeclarativeBase):
    pass
```

Es la base declarativa de SQLAlchemy 2.0 de la que heredará cada modelo ORM. Vive en `shared/` porque es transversal a los contextos: los futuros bounded contexts registrarán sus tablas contra esta misma `Base`, y el autogenerate de Alembic la recorre para detectar cambios de esquema.

### `src/shared/infrastructure/database.py`

La fontanería de BD en tiempo de ejecución. Tres piezas:

- **`engine`** — instancia única de engine asíncrono para la app. `pool_pre_ping=True` comprueba las conexiones antes de prestarlas (importante para conexiones de postgres que pueden cortarse por timeouts de red o de inactividad en entornos cloud).
- **`session_factory`** — `async_sessionmaker` configurado con:
  - `expire_on_commit=False` — las entidades siguen siendo usables después del commit, que es lo que queremos al devolver DTOs tras una escritura.
  - `autoflush=False` — los flush se hacen de forma explícita; evita idas y vueltas inesperadas durante una unidad de trabajo.
  - `autocommit=False` — cada sesión es transaccional.
- **`get_session()`** — dependencia de FastAPI en forma de generador asíncrono. Abre una sesión por petición y la cierra tras la respuesta. Los casos de uso nunca instancian sesiones; las reciben por DI.

### `.env.example`

Documenta `DATABASE_URL` y `TEST_DATABASE_URL` para que un desarrollador pueda copiar el fichero y ejecutar en local sin leer el docker-compose.

## Por qué esta forma

- **Servicios `db` y `db-test` separados** — mantiene en `db` datos con forma de producción mientras los tests pueden vaciar `db-test` sin miramientos. Sin riesgo de que un test roto corrompa el estado de desarrollo.
- **`tmpfs` para `db-test`** — rápido y desechable. Encaja con la estrategia de testing: cada test se ejecuta en una transacción que hace rollback, pero si alguna fixture hace algo raro (DDL, etc.), el siguiente reinicio del contenedor deja todo limpio.
- **Engine + sessionmaker en `shared/`** — ambas responsabilidades son transversales a los contextos. El cableado por contexto (el uso real de `Depends(get_session)`) vive en el `ui/dependencies.py` de cada contexto (se introduce en el paso 7).
- **Async primero** — `asyncpg` + SQLAlchemy asíncrono + sesión asíncrona. Toda la pila es no bloqueante; nada de `run_in_threadpool` para llamadas a BD.

## Verificación

Después de este paso:

```bash
docker compose build      # picks up asyncpg + alembic
docker compose up -d db   # starts postgres only
docker compose ps         # both db services should be "healthy"
```

## Qué NO hace todavía

- Ni configuración de Alembic ni migraciones (paso 2).
- No hay tabla `Product` — `Base` aún no tiene modelos registrados.
- El contenedor de la api arranca pero no consulta la BD; el engine se conecta de forma perezosa en el primer uso.
