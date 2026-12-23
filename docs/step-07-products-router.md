# Paso 7 — UI: schemas + router de crear/obtener + DI + E2E del camino feliz

El primer corte vertical HTTP. Conecta el adaptador del catálogo con FastAPI a través de las capas DTO/caso de uso/repositorio, expone `POST /products` y `GET /products/{id}`, y entrega tests E2E de los caminos felices. Los caminos de error (404/409/422) se cubren en el paso 8.

## Qué se añadió

### `src/contexts/catalog/application/use_cases/get_product.py`

Hermano de `CreateProduct`. Tres líneas de lógica con sentido:

- Busca el producto a través del repositorio.
- Si es `None`, lanza `ProductNotFoundError` (decide el caso de uso; el puerto se mantiene neutral).
- Si no, devuelve `ProductDTO.from_entity(...)`.

### `tests/unit/contexts/catalog/application/test_get_product.py`

Dos tests unitarios con el `FakeProductRepository` existente:

- `test_returns_dto_when_product_exists`: camino feliz.
- `test_raises_when_product_does_not_exist`: contrato de error documentado en la capa del caso de uso (el router depende de esta excepción → el paso 8 la mapea a 404).

### `src/contexts/catalog/ui/schemas.py`

Dos modelos de Pydantic v2 que forman el límite HTTP.

- **`ProductCreate`**: cuerpo de la petición de `POST /products`. Cada campo declara `description` y `examples` (según `CLAUDE.md`). Los validadores replican las invariantes del dominio (`min_length`, `max_length`, `ge=0`) para que Pydantic capture la entrada mal formada como 422 antes de que se ejecute el caso de uso. `extra="forbid"` rechaza claves desconocidas en lugar de descartarlas en silencio: las erratas en el cuerpo fallan de forma visible.
- **`ProductResponse`**: forma de la respuesta. Un modelo de lectura casi inmutable. El classmethod `from_dto(dto)` es el único punto de traducción del DTO interno a la respuesta HTTP.

Los validadores del schema **duplican** a propósito algunas invariantes del dominio: Pydantic captura la entrada errónea en el borde con un 422 claro; los validadores del dominio son la última línea de defensa y también salen como 422 (gracias al paso 8). Sin coste de doble validación en el camino feliz.

### `src/contexts/catalog/ui/dependencies.py`

Proveedores de dependencias de FastAPI: el cableado hexagonal vive aquí, no en `main.py`.

- **`get_product_repository(session)`**: depende de `get_session` y devuelve el `SqlAlchemyProductRepository` tipado como el abstracto `ProductRepository`. Los tests sobrescriben `get_session` para meter una sesión transaccional.
- **`get_create_product_use_case(repository)`** y **`get_get_product_use_case(repository)`**: instancian los casos de uso con el repositorio inyectado. Una factoría por caso de uso mantiene legible el grafo de DI.

Los casos de uso nunca importan FastAPI; la conexión se hace aquí, en el borde de UI.

### `src/contexts/catalog/ui/routers/products.py`

El router. Dos endpoints, ambos finos:

- **`POST /products`**: traduce `ProductCreate` → `CreateProductCommand`, llama al caso de uso y devuelve `ProductResponse.from_dto(...)`. Status 201.
- **`GET /products/{product_id}`**: llama a `GetProduct.execute(product_id)` y devuelve `ProductResponse.from_dto(...)`. Status 200. Lanza `ProductNotFoundError` si no existe; el handler del paso 8 lo mapea a 404.

Cada endpoint declara `summary`, `description`, `response_model`, `status_code`, `tags` y un mapa `responses` con los errores documentados (según `CLAUDE.md`). Nada de lógica de dominio en este fichero: es puramente un traductor entre HTTP y la capa de aplicación.

### `src/shared/infrastructure/database.py`

Se actualizó `get_session`:

```python
async def get_session() -> AsyncIterator[AsyncSession]:
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
```

Cada petición HTTP es una transacción. El repositorio solo hace `flush()`; el `commit()` real ocurre en el límite de la petición si todo va bien, o `rollback()` ante cualquier excepción (incluidas las de dominio, hasta que el paso 8 capture las esperadas). Así los casos de uso de varios pasos son atómicos.

### `main.py`

Se añadió `application.include_router(products_router)`. La instancia a nivel de módulo `app = create_app()` expone ahora los endpoints del catálogo.

### `tests/conftest.py` (raíz)

`db_engine` y `db_session` se movieron **arriba** desde `tests/integration/conftest.py` para que las suites de integración y e2e compartan la misma configuración transaccional. Resultado: un único engine de ámbito de sesión, transacciones de ámbito de función con rollback, sin reinicio del esquema entre tests.

### `tests/integration/conftest.py`

Ahora solo contiene `product_repository`. La infraestructura de base de datos vive un nivel más arriba.

### `tests/e2e/conftest.py`

Las nuevas fixtures de nivel HTTP:

- **`app`**: `create_app()` con `dependency_overrides[get_session]` apuntando a la `db_session` del test. Cada llamada HTTP dentro del test ve la misma transacción que el test, así que el rollback del teardown borra por igual los datos sembrados por fixtures y los creados por HTTP.
- **`async_client`**: `httpx.AsyncClient(transport=ASGITransport(app))`. Usamos `AsyncClient` y **no** `TestClient`: TestClient levanta su propio event loop, que competiría con nuestro loop de ámbito de sesión y haría insegura la `AsyncSession` compartida.
- **`add_product`**: factoría async que persiste mediante el adaptador real sobre la sesión del test. Los tests que necesitan datos previos llaman a `await add_product(sku=..., name=...)` y reciben un `Product` real.

### `tests/e2e/test_products.py`

Tres tests E2E del camino feliz:

- `TestCreateProduct.test_returns_201_and_persisted_payload`: POST completo de ida y vuelta + aserciones sobre la forma del cuerpo.
- `TestCreateProduct.test_currency_defaults_to_eur`: moneda por defecto desde el schema.
- `TestGetProduct.test_returns_200_when_product_exists`: siembra con `add_product`, luego `GET /products/{id}` y comprueba que el cuerpo coincide.

Los caminos de error (404/409/422) faltan a propósito: necesitan los exception handlers del paso 8.

## Por qué esta forma

- **Un proveedor de DI por caso de uso**: `get_create_product_use_case` y `get_get_product_use_case` están separados para que el router declare solo lo que necesita. Añadir los casos de uso `Update`/`Delete` (paso 9) es una línea más cada uno.
- **Classmethod `from_dto`, no `model_validate` de Pydantic**: los DTO son dataclasses, no modelos de Pydantic. Pasar por `model_validate(asdict(dto))` sería más lento y perdería seguridad de tipos. Una factoría explícita deja el límite a la vista.
- **`extra="forbid"` de Pydantic**: las erratas en los cuerpos de petición (`"price"` en lugar de `"price_cents"`) fallan de forma visible con 422 en lugar de descartar el campo en silencio y crear un producto con el valor por defecto. Cazó un bug real en desarrollo en los primeros 60 segundos.
- **`httpx.AsyncClient` + `ASGITransport` para E2E**: mantiene un único event loop de principio a fin, así que la misma `AsyncSession` es válida tanto en el código del test como en el handler de la ruta. `TestClient` habría levantado su propio loop y roto el aislamiento transaccional.
- **commit/rollback de `get_session` en este paso, no antes**: se añadió cuando el primer endpoint consulta de verdad la base de datos. Añadirlo antes habría sido especulativo.

## Verificación

- `make test` → 43 passed (22 unitarios de dominio + 7 unitarios de aplicación + 10 de integración + 1 e2e de healthz + 3 e2e de productos).
- `make lint` → 10/10, mypy limpio en 29 ficheros fuente.
- Prueba de humo en vivo contra `http://localhost:8000`:
  - `POST /products` con `{sku, name, price_cents}` → 201 + cuerpo JSON con id y marca de tiempo generados.
  - `GET /products/{id}` para el mismo id → 200 + el mismo cuerpo.

## Qué NO hace todavía

- No hay exception handlers: `ProductNotFoundError` y `DuplicateSkuError` salen hoy como 500 (paso 8).
- No hay fixture `seeded_products`: se añade en el paso 9 junto con el caso de uso `list`, que es donde se ejercita de verdad.
- No hay endpoints de actualizar/borrar (paso 9).
- Sin logging de peticiones, sin límite de peticiones, sin autenticación: fuera del alcance del plan.
