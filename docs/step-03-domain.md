# Paso 3 — Capa de dominio de Catalog

El núcleo de negocio puro del bounded context `catalog`. Cero imports de frameworks — solo stdlib. Todo lo que está fuera de esta capa depende hacia dentro; esta capa no depende de nada.

## Qué se añadió

### `src/contexts/catalog/domain/product.py`

El agregado `Product`.

- **Dataclass congelada con `slots=True`** — inmutable + eficiente en memoria. Las mutaciones devuelven instancias nuevas mediante `with_changes(...)`. Esto hace explícitos los efectos en los casos de uso (hay que reasignar) y encaja con la escuela de DDD de «las entidades de dominio no se mutan a sí mismas».
- **Seis campos**: `id: UUID`, `sku: str`, `name: str`, `price_cents: int`, `currency: str`, `created_at: datetime`. Todos obligatorios; ningún hueco `Optional`. La factoría rellena los valores por defecto.
- **Invariantes en `__post_init__`** — todo camino de construcción pasa por los validadores. Incluso un `Product(id=..., sku="", ...)` directo fallaría. No hay forma de tener en memoria un producto inválido.
- **Factoría `Product.create(...)`** — `id` generado en el servidor (UUID4), `created_at` generado en el servidor (UTC), moneda por defecto `EUR`, normaliza espacios y mayúsculas de la moneda. La llama el caso de uso; los tests la usan a través de `make_product`.
- **`Product.with_changes(...)`** — actualización parcial que devuelve un `Product` nuevo validado por el mismo camino de `__post_init__`. Los casos de uso la llaman para `UpdateProduct`.

### `src/contexts/catalog/domain/exceptions.py`

Tres excepciones de dominio. Todas terminan en `Error` (PEP 8 / ruff N818).

- **`InvalidProductError`** — violación de invariante al construir o actualizar. Se mapea a HTTP 422 en el paso 8.
- **`ProductNotFoundError`** — fallo de búsqueda en el repositorio. Se mapea a HTTP 404.
- **`DuplicateSkuError`** — violación de unicidad al crear/actualizar. Se mapea a HTTP 409.

En el paso 8 se refactorizan para heredar de `shared.domain.errors.{InvalidInputError, NotFoundError, ConflictError}`, de modo que un único conjunto de handlers HTTP cubre todos los bounded contexts.

Son responsabilidad de la capa de dominio. El mapeo a HTTP vive en `shared/infrastructure/exception_handlers.py` (paso 8); los routers no lanzan `HTTPException` para ellas.

### `src/contexts/catalog/domain/ports/product_repository.py`

Puerto abstracto que define el contrato que todo adaptador de persistencia debe implementar.

- **Abstracto puro** — `ABC` + `@abstractmethod`. Sin implementaciones por defecto; los adaptadores son dueños completos del comportamiento.
- **Todo asíncrono** — cada método devuelve una corrutina. Obliga a los adaptadores a comprometerse con una implementación no bloqueante.
- **Seis operaciones**: `add`, `get`, `list`, `update`, `delete`, `exists_sku`.
  - `get` devuelve `Product | None` (sin excepción en el puerto — el caso de uso decide si un fallo de búsqueda es `ProductNotFoundError`). Mantiene el puerto honesto respecto a la semántica de repositorio.
  - `exists_sku` es un método explícito en lugar de obligar a cada adaptador a escribir `await get_by_sku(sku) is not None`. Los adaptadores pueden implementarlo como `SELECT 1 ... LIMIT 1` por eficiencia.
  - `list` recibe `limit` y `offset` como keyword-only — la paginación es asunto del puerto; la ordenación y el filtrado se aplazan hasta que hagan falta.

## Por qué esta forma

- **Congelada + factoría**: la factoría es la única forma de acuñar productos nuevos; el constructor es para reconstituir (p. ej., desde la BD). Saca de la propia entidad la pregunta «¿es la primera vez que vemos esta entidad?».
- **Todavía sin primitive obsession**: `sku`, `currency`, etc. son `str` en lugar de value objects dedicados. El plan los promueve solo cuando se agrupe comportamiento a su alrededor. Tres líneas de validación en `_validate_*` está bien.
- **`price_cents: int`**: entero, no `Decimal` ni `float`. Evita la deriva de los flotantes. Un futuro VO `Money` puede envolver `(price_cents, currency)` si la aritmética multimoneda llega a ser necesaria.
- **El puerto devuelve `Product | None`, no un `Product` que lance `ProductNotFoundError`**: separación de responsabilidades. El puerto informa de hechos («aquí no hay nada»); el caso de uso decide si ese hecho es un error.
- **`exists_sku` separado de `get`**: los casos de uso de escritura necesitan una comprobación de existencia barata; obligarles a cargar el registro entero es un desperdicio y mezcla dos intenciones.

## Ajuste de configuración de Pylint

Añadido a `pyproject.toml`:

```toml
[tool.pylint.design]
max-args = 8
```

El `max-args = 5` por defecto de Pylint marcaba `Product.create(...)` (7 argumentos: cls + 6 campos). La dataclass refleja los campos de la entidad, y un futuro método `with_changes` con un kwarg por campo chocará con el mismo límite. Subirlo a 8 es un único cambio global con un techo claro — cualquier cosa por encima de 8 argumentos sigue avisando y sería una señal real de que conviene agruparlos en una estructura. Las alternativas consideradas (`# pylint: disable` por línea, envolver los argumentos en un portador `ProductData`) se descartaron por ruidosas o por ser pura indirección.

## Convenciones seguidas

- Los imports usan `from __future__ import annotations`, así que todas las anotaciones de tipo son cadenas — evita `NameError` en referencias adelantadas y permite escribir `Product` en `Product.create(...) -> Product`.
- `datetime.now(timezone.utc)` en lugar de `datetime.now(UTC)` — mantiene la compatibilidad con Python 3.10 (`UTC` es de 3.11+).
- Todos los valores se normalizan en la frontera (`strip`, `upper`) para que el almacenamiento y la igualdad sean predecibles.

## Tests

`tests/unit/contexts/catalog/domain/test_product.py` — 22 tests agrupados en tres suites:

- **`TestCreate`** — comportamiento de la factoría: generación de UUID, generación de timestamp, moneda por defecto, normalización (espacios, mayúsculas).
- **`TestInvariants`** — cobertura de los validadores: SKU vacío/demasiado largo, nombre vacío/demasiado largo, precio negativo, precio cero (permitido), formatos de moneda inválidos.
- **`TestWithChanges`** — comportamiento de la actualización parcial: devuelve una instancia nueva, conserva los campos no tocados, actualiza los proporcionados, vuelve a ejecutar los validadores.

Los tests son puros (sin I/O, sin BD), así que se ejecutan dentro de `make unit-test` en milisegundos.

## Verificación

- `make lint` → 10/10, 0 incidencias de mypy en 17 ficheros fuente.
- `make unit-test` → 22 passed.
- Sin imports de `fastapi`, `sqlalchemy`, `pydantic` ni de ningún módulo de infraestructura — verificado revisando los ficheros de `domain/`.

## Qué NO hace todavía

- Sin adaptador de persistencia (paso 5).
- Sin DTO ni caso de uso que lo envuelva (paso 4).
- Sin mapeo HTTP de las excepciones de dominio (paso 8).
