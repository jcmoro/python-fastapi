# Paso 6 (+ 10 y 11 parciales) — Migración de products, fixtures con base de datos y tests de integración del adaptador

Decisión del usuario: no entregar el adaptador de SQLAlchemy sin tests. Así que este paso agrupa tres cosas del plan en un único cambio coherente:

- **Paso 6**: la migración de Alembic que crea la tabla `products`.
- **Paso 10 (parcial)**: fixtures de test con base de datos (`db_engine`, `db_session`, `product_repository`, `make_product`). Las fixtures restantes (`app`, `add_product`, `seeded_products`) esperan al paso 7.
- **Paso 11 (parcial)**: tests de integración de `SqlAlchemyProductRepository` que ejercitan el contrato completo del puerto contra `db-test`.

## Qué se añadió

### `alembic/env.py`

Se añadió una línea:

```python
from contexts.catalog.infrastructure.persistence import models as _catalog_models  # noqa: F401
```

Es el import que permite al autogenerate ver `ProductModel`. Sin él, `Base.metadata` no sabe que existen las tablas del catálogo y el diff sale vacío.

El `# noqa: F401` es necesario porque el import se hace por su efecto secundario (registrar el mapper), no porque usemos el símbolo. Los contextos futuros añaden una línea de import parecida cuando introduzcan modelos ORM.

### `alembic/versions/85318a34438d_create_products_table.py`

Generada con `make migration m="create products table"`. Revisada antes de aplicarla:

- **Tabla `products`**: `id uuid PK`, `sku varchar(64) NOT NULL`, `name varchar(200) NOT NULL`, `price_cents int NOT NULL`, `currency varchar(3) NOT NULL`, `created_at timestamp with time zone NOT NULL`.
- **`ix_products_sku`**: índice único sobre `sku`. Combina el `unique=True` y el `index=True` del modelo. Postgres usa este índice tanto para la restricción de unicidad como para la consulta `exists_sku`.

Aplicada en las dos bases de datos (`make migrate` y `make migrate-test`); verificada con `\d products` en psql.

### `tests/conftest.py`

Se añadió la fixture `make_product`:

- **Factoría pura**: construye entidades `Product` válidas con `Product.create(...)`. Sin base de datos.
- **SKU autoincremental** con `itertools.count`, para que un test que llame a `make_product()` varias veces nunca choque con la restricción de unicidad.
- **Sobrescritura por kwargs** de cualquier campo que le importe al test; valores por defecto razonables para el resto.

Disponible en todas partes: unit, integration y e2e recurren a la misma factoría cuando necesitan una entidad válida.

### `tests/integration/conftest.py`

Tres fixtures nuevas:

- **`db_engine` (ámbito de sesión)**: `create_async_engine(test_database_url)`. Un único engine para toda la sesión de pytest; se libera al final. Rápido y evita tormentas de reconexiones.
- **`db_session` (ámbito de función)**: abre una conexión, inicia una transacción, entrega al test una `AsyncSession` ligada a esa transacción y hace **rollback** en el teardown. Es el patrón canónico de aislamiento transaccional en tests: el esquema es duradero (lo crea Alembic), los datos no. Dos tests consecutivos ven la misma tabla `products` vacía.
- **`product_repository`**: `SqlAlchemyProductRepository(db_session)`. Devuelve el tipo abstracto `ProductRepository` para que los tests no se acoplen sin querer al adaptador concreto.

### `tests/integration/contexts/catalog/infrastructure/test_sqlalchemy_product_repository.py`

10 tests de integración agrupados por comportamiento:

- **`TestAddAndGet`**: persistencia de ida y vuelta + un id inexistente devuelve `None`.
- **`TestExistsSku`**: verdadero tras añadir, falso en otro caso.
- **`TestList`**: paginado, ordenado por `created_at`; vacío si no hay filas.
- **`TestUpdate`**: persiste los cambios de campos; no hace nada, sin error, si la fila no existe.
- **`TestDelete`**: elimina la fila; no hace nada, sin error, si el id no existe.

Cada test usa `make_product` para construir la entidad y `product_repository` para persistirla. Nada de SQLAlchemy en crudo en los tests: ejercitan el **contrato del puerto**, que es justo lo que debe verificar un test de integración. La misma suite podría volver a ejecutarse contra un adaptador alternativo (por ejemplo, un futuro `MongoProductRepository`) sin cambios.

### `pyproject.toml`

Se añadieron dos ajustes de pytest-asyncio:

```toml
asyncio_default_fixture_loop_scope = "session"
asyncio_default_test_loop_scope = "session"
```

**Por qué**: por defecto pytest-asyncio crea un event loop nuevo por test. Una fixture async de ámbito de sesión (como `db_engine`) se crea en un loop y se usa en otro, lo que provoca `RuntimeError: Event loop is closed` desde asyncpg. Fijar ambos a `session` mantiene vivo un único loop durante toda la ejecución, de modo que el engine y las sesiones de cada test usan el mismo loop. Es la solución canónica para SQLAlchemy async + pytest-asyncio.

## Por qué esta forma

- **Migración escrita, revisada y aplicada, en ese orden.** Las migraciones autogeneradas nunca deben aplicarse a ciegas. Comprobamos que el SQL coincidía con la intención del modelo (tipos de columna, índice, restricción de unicidad) antes de ejecutarla contra cualquiera de las dos bases de datos.
- **Aislamiento por rollback de transacción, no truncar entre tests.** Truncar funciona pero es lento (DELETE/TRUNCATE + reinicio de las secuencias de identidad). Envolver cada test en una transacción que se deshace es la opción correcta más rápida para postgres. Coste: los tests no pueden observar comportamiento ligado al commit en la base de datos (por ejemplo, triggers autónomos), un caso límite que atenderemos solo si aparece.
- **`product_repository` tipado como `ProductRepository`**: los tests verifican el **contrato**, no la clase concreta. Si algún día cambiamos el adaptador, los tests siguen siendo válidos. Por la misma razón `db_session` es una `AsyncSession` y no un wrapper propio.
- **`make_product` en el `conftest.py` raíz**: la misma factoría en todas las suites hace que los tests se lean igual sea cual sea la capa. Las fixtures con base de datos se quedan donde vive la base de datos (`tests/integration/conftest.py`).
- **No se crearon de antemano `add_product` ni `seeded_products`**: necesitan un `product_repository` y un cliente HTTP, pero sobre todo solo se justifican cuando hay tests que piden "dame N productos persistidos". El paso 7 las añade cuando llegue el primero de esos tests.

## Verificación

- `make migrate` y `make migrate-test` → ambas bases de datos en la revisión `85318a34438d`.
- `\d products` en `db-test` muestra el esquema y el índice esperados.
- `make integration-test` → 10 passed.
- `make test` (unit + integration + e2e) → 38 passed (22 de dominio + 5 de caso de uso + 10 de integración + 1 de healthz).
- `make lint` → 10/10, 0 problemas de mypy.

## Qué NO hace todavía

- No hay fixture de test `app`, ni `add_product`, ni `seeded_products`: se añaden en el paso 7 junto con el primer router que las necesite.
- No hay exposición HTTP del catálogo: el adaptador funciona, pero nada enruta hacia él (paso 7).
- No hay traducción del `IntegrityError` de la base de datos a `DuplicateSkuError`: la comprobación `exists_sku` de la aplicación cubre el caso habitual.
