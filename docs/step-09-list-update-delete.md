# Paso 9 — `ListProducts`, `UpdateProduct`, `DeleteProduct` + tests + E2E

Cierra el CRUD del catálogo. Añade los tres casos de uso que faltan, su superficie en la UI, la fixture `seeded_products` y una cobertura completa unitaria + E2E. Tras este paso, el corte vertical del catálogo tiene todas sus funcionalidades.

## Qué se ha añadido

### `src/contexts/catalog/application/dtos.py`

Dos nuevos contenedores inmutables junto a `CreateProductCommand`:

- **`ListProductsQuery`** — `limit: int = 50, offset: int = 0`. Una query (intención de lectura) en lugar de un command. El nombre distingue la intención de un vistazo y deja un punto de extensión para futuros filtros u ordenaciones sin romper la firma.
- **`UpdateProductCommand`** — `product_id` más `name`, `price_cents`, `currency` como `| None`. El SKU no está a propósito: es la clave natural y se trata como inmutable. Un futuro cambio de SKU sería una operación de «fusionar dos SKU», no una actualización de campo.

### Casos de uso

- **`use_cases/list_products.py`** — una sola llamada al puerto, mapea los resultados mediante `ProductDTO.from_entity`. Sin filtrado ni recuento: `len()` es otra cuestión; solo entregamos paginación.
- **`use_cases/update_product.py`** — primero obtiene, lanza `ProductNotFoundError` si no existe, construye una nueva entidad con `Product.with_changes(...)` (que vuelve a ejecutar las invariantes) y persiste. Devuelve el DTO actualizado para que el router pueda devolver el nuevo estado.
- **`use_cases/delete_product.py`** — primero obtiene, para distinguir «no existía» (404) de «borrado con éxito». El `delete` del repositorio no hace nada con ids inexistentes; este caso de uso añade la comprobación explícita de existencia para que la ruta de error sea observable para quien llama.

### Tests unitarios

`tests/unit/contexts/catalog/application/test_list_products.py` (3 tests):
- Paginación: la primera y la segunda página coinciden por id.
- Repositorio vacío → lista vacía.
- `ListProductsQuery()` por defecto se comporta como se espera con datos sembrados.

`tests/unit/contexts/catalog/application/test_update_product.py` (3 tests):
- Actualiza solo los campos proporcionados; deja los demás intactos.
- Id inexistente → `ProductNotFoundError`.
- Las invariantes del dominio se propagan (`price_cents` negativo → `InvalidProductError`).

`tests/unit/contexts/catalog/application/test_delete_product.py` (2 tests):
- Elimina un producto existente (verificado con un `get` posterior).
- Id inexistente → `ProductNotFoundError`.

Todos usan el `FakeProductRepository` del conftest del paso 4. Sin nueva infraestructura de tests.

### `src/contexts/catalog/ui/schemas.py`

Nuevo modelo Pydantic `ProductUpdate`:

- Los tres campos son `Optional` con valor por defecto `None` para que funcione la semántica de PATCH: se envía solo lo que cambia.
- Los mismos validadores que `ProductCreate` para los campos que comparten (`min_length`, `max_length`, `ge=0`).
- `extra="forbid"` rechaza `sku` (y cualquier clave desconocida), lo que impone la inmutabilidad del SKU en el borde además de que el caso de uso lo ignore.

### `src/contexts/catalog/ui/dependencies.py`

Tres nuevos proveedores — `get_list_products_use_case`, `get_update_product_use_case`, `get_delete_product_use_case` —, de una línea cada uno. Todos dependen de `get_product_repository`; FastAPI deduplica automáticamente el grafo de dependencias, así que una petición crea un único repo y una única sesión, independientemente de cuántos casos de uso use.

### `src/contexts/catalog/ui/routers/products.py`

Tres nuevos endpoints:

- **`GET /products`** — listado. Acepta `limit` (1..200, por defecto 50) y `offset` (≥ 0, por defecto 0) como parámetros de query validados por FastAPI. Devuelve `list[ProductResponse]`. Sin envoltorio (`{"items": [...]}`): los clientes pueden construirlo si lo necesitan; la lista simple mantiene limpio el OpenAPI.
- **`PATCH /products/{product_id}`** — actualización. Acepta `ProductUpdate`. 200 con el nuevo estado si va bien, 404 si no existe, 422 con entrada inválida o intentos de fijar `sku`.
- **`DELETE /products/{product_id}`** — borrado. 204 si va bien, 404 si no existe.

`@router.get("")` para el listado se registra **antes** que `@router.get("/{product_id}")` para que el emparejamiento de rutas de FastAPI no intente convertir `""` en un UUID.

### `tests/e2e/conftest.py`

Añadida la fixture `seeded_products`: persiste cinco productos mediante `add_product` en un orden determinista. Los tests de listado y paginación la usan; los tests que necesitan un único producto siguen llamando a `add_product` directamente.

### `tests/e2e/test_products.py`

Tres nuevas clases de test (12 tests en total):

- **`TestListProducts`** — resultado vacío, orden de los datos sembrados, cálculo de paginación (`limit=2&offset=2` devuelve el tramo esperado), 422 con `limit` inválido.
- **`TestUpdateProduct`** — la actualización parcial conserva los campos no tocados, 404 si no existe, 422 con precio negativo, 422 al intentar enviar `sku` (campo extra prohibido).
- **`TestDeleteProduct`** — 204 + el producto ya no se puede obtener, 404 si no existe.

## Por qué esta forma

- **Nombres Query vs. Command**: `ListProductsQuery` es una lectura; los demás son escrituras (`Create`, `Update`, `Delete`). Separar siguiendo un CQRS ligero deja claro qué lado muta el estado. Barato, útil y sin coste de infraestructura.
- **Update como `with_changes(...)` + persistir, no SQL campo a campo**: las invariantes de la entidad se ejecutan en cada actualización por el mismo camino de código que en la creación. Intentar cambiar `currency` a `"1AB"` falla igual al crear que al actualizar, con la misma excepción. Una única fuente de verdad para «qué es un producto válido».
- **`DeleteProduct` comprueba la existencia** aunque `repository.delete` no haga nada con inexistentes: el caso de uso es donde vive la semántica de negocio, y «borrar algo que no existe» se comunica a quien llama como 404. La idempotencia de la fontanería es irrelevante aquí.
- **PATCH en lugar de PUT**: la semántica de PUT exige un cuerpo de reemplazo completo. Con `sku` inmutable, el cuerpo siempre tendría que omitirlo pero seguir representando el recurso entero, lo que resulta confuso. PATCH con campos opcionales encaja con el modelo real de mutación.
- **`limit` / `offset` en la URL, no en el cuerpo de la petición**: la paginación forma parte de la dirección del recurso, no es un cambio de estado. Se puede guardar en marcadores, cachear y queda explícita en OpenAPI.
- **Sin endpoint de `count` ni envoltorio**: el total de la paginación es otra cuestión que a menudo requiere otra estrategia SQL (`SELECT COUNT(*)` sobre un conjunto filtrado grande no sale gratis). Añadirlo de forma especulativa fijaría una forma que todavía no necesitamos.

## Verificación

- `make test` → 68 passed (35 unitarios + 10 de integración + 1 e2e de healthz + 22 e2e de productos).
- `make lint` → 10/10, mypy limpio en 34 ficheros fuente.
- Smoke test en vivo contra `http://localhost:8000`:
  - `POST /products` → 201 + id.
  - `GET /products/{id}` → 200.
  - `PATCH /products/{id}` (renombrado) → 200.
  - `DELETE /products/{id}` → 204.
  - `GET /products/{id}` (tras el borrado) → 404.

## Qué no hace todavía

- Sin operaciones masivas.
- Sin filtrado ni ordenación más allá de la paginación.
- Sin recuento total.
- Sin bloqueo optimista en la actualización: PATCH concurrentes sobre el mismo id compiten; gana el último que escribe.
- Sin «soft delete»: `DELETE` elimina la fila de verdad.
