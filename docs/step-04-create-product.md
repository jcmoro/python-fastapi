# Paso 4 — Application: DTOs + caso de uso `CreateProduct`

La capa de aplicación es donde viven los casos de uso. Depende de `domain/` (y solo de `domain/`) — ni FastAPI ni SQLAlchemy. Su trabajo es orquestar el dominio para satisfacer una única intención.

## Qué se añadió

### `src/contexts/catalog/application/dtos.py`

Dos dataclasses congeladas:

- **`ProductDTO`** — la forma de los datos que devuelven los casos de uso. Refleja los campos de la entidad pero **no** es la entidad. El DTO viaja hacia fuera (a la UI); la entidad se queda dentro.
  - `from_entity(product)` — punto único de traducción. La UI nunca lee de `Product` directamente; lee `ProductDTO`.
- **`CreateProductCommand`** — la forma de entrada del caso de uso de creación. Lleva solo lo que aporta el usuario (ni `id` ni `created_at`).

Ambas son `@dataclass(frozen=True, slots=True)`:
- **`frozen`** — una vez construidas, no se mutan. Eso las hace seguras de pasar de un lado a otro sin copias defensivas.
- **`slots`** — ahorra memoria e impide crear atributos por accidente (p. ej., `dto.created_t = ...` lanzaría un error en lugar de corromper en silencio).

### `src/contexts/catalog/application/use_cases/create_product.py`

El caso de uso `CreateProduct`. Una clase, un método:

- **El constructor recibe un `ProductRepository`** — el puerto abstracto. El caso de uso no sabe si está hablando con postgres, con algo en memoria o con un fake.
- **`execute(command)`** — orquestación en tres pasos:
  1. Comprueba la unicidad con `exists_sku` (consulta barata — los adaptadores pueden implementarla como `SELECT 1 ... LIMIT 1`). Si ya existe → `DuplicateSkuError`.
  2. Construye un `Product` con `Product.create(...)`. Aquí se ejecutan las invariantes de dominio; una entrada mala → `InvalidProductError`.
  3. Persiste con `repository.add(...)` y devuelve `ProductDTO.from_entity(...)`.

El caso de uso **no captura excepciones de dominio**. Se propagan hasta la frontera HTTP, donde `exception_handlers.py` (paso 8) las mapea a códigos de estado.

## Tests

`tests/unit/contexts/catalog/application/conftest.py` — infraestructura de test compartida:

- **`FakeProductRepository`** — implementación en memoria (`dict[UUID, Product]`) del puerto `ProductRepository`. Con comportamiento realista: los tests comprueban el estado real del repositorio, no recuentos de llamadas a mocks.
- **Fixture `repository`** — un fake nuevo por test.

`tests/unit/contexts/catalog/application/test_create_product.py` — cinco tests:

- **`test_returns_dto_with_persisted_fields`** — camino feliz: el DTO coincide con la entrada + el producto está en el repo.
- **`test_uses_provided_currency`** — una moneda distinta de la de por defecto llega hasta el final.
- **`test_raises_when_sku_already_exists`** — la comprobación de unicidad salta.
- **`test_does_not_persist_when_sku_already_exists`** — importante: confirma el orden de las operaciones (`exists_sku` antes de `add`). Sin este test, una implementación que añadiera primero y comprobara después seguiría pasando `test_raises_when_sku_already_exists`, porque el segundo `add` sobrescribiría en silencio.
- **`test_propagates_domain_invariant_errors`** — la validación de dominio sube intacta y no se persiste nada.

Los tests usan el **repositorio fake** en lugar de `AsyncMock`. Motivos:
- Mockear `exists_sku` para que devuelva `False` y `add` para que no haga nada prueba **lo que hace el caso de uso**, no si el resultado es correcto. Comportamiento > implementación.
- Reutilizable en los próximos casos de uso `Get`, `List`, `Update`, `Delete` (paso 9) — un solo fake los cubre todos.

El fake **mockea en la frontera del puerto** (según `CLAUDE.md`), nunca dentro del dominio.

## Por qué esta forma

- **El puerto como parámetro de DI, no como singleton a nivel de módulo** — cada test instancia su propio caso de uso con su propio fake. En producción se cablea en `ui/dependencies.py` (paso 7) mediante `Depends` de FastAPI.
- **El caso de uso es una clase, no una función** — da un sitio donde recibir dependencias. Con varios puertos (p. ej., un futuro `EventBus`), el constructor sigue siendo la costura.
- **DTO ≠ entidad aunque ahora mismo se parezcan** — en cuanto un campo de la UI se aparte de una invariante de dominio (p. ej., un `display_price` calculado), el DTO lo absorbe sin que la entidad se entere. Mantenerlos separados desde el primer día evita una separación dolorosa más adelante.
- **Objeto comando en lugar de argumentos del método** — `execute(command)` hace la petición explícita y serializable. Más fácil de registrar en logs, encolar o reproducir que una llamada con varios argumentos.

## Ajuste de configuración de Pylint

Se añadió `"duplicate-code"` a la lista de desactivados en `pyproject.toml`. El `R0801` de Pylint marcaba como duplicadas las declaraciones de campos de `Product` y `ProductDTO` — pero reflejar la entidad en un DTO es el patrón DDD **intencionado** en la frontera entre capas. La regla es famosa por lo ruidosa que es en codebases hexagonales; desactivarla evita pelearse con la arquitectura cada vez que se entrega un agregado nuevo.

## Verificación

- `make unit-test` → 27 passed (22 de dominio + 5 del caso de uso).
- `make lint` → 10/10, 0 incidencias de mypy en 20 ficheros fuente.

## Qué NO hace todavía

- Sin adaptador SQLAlchemy que implemente el puerto (paso 5).
- Sin endpoint HTTP que llame a este caso de uso (paso 7).
- Sin mapeo de excepción → HTTP (paso 8).
- Todavía sin otros casos de uso (`Get`, `List`, `Update`, `Delete` — paso 9).
