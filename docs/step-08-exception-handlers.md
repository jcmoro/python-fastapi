# Paso 8 — Exception handlers + caminos de error E2E

Cierra el círculo del vertical crear/obtener: las excepciones de dominio se mapean ahora a respuestas HTTP adecuadas, y la suite E2E cubre los caminos de error de los endpoints introducidos en el paso 7.

## Qué se añadió

### `src/shared/domain/errors.py`

Una pequeña jerarquía base en el **shared kernel** que se corresponde con la semántica HTTP, no con conceptos de negocio concretos:

- **`DomainError`**: raíz.
- **`NotFoundError(DomainError)`** → se mapea a HTTP 404.
- **`ConflictError(DomainError)`** → se mapea a HTTP 409.
- **`InvalidInputError(DomainError)`** → se mapea a HTTP 422.

El shared kernel debe seguir siendo diminuto; este módulo es uno de los pocos sitios donde se justifica. Todo bounded context acabará necesitando "no encontrado", "conflicto" y "entrada errónea", así que factorizarlos aquí hace que baste con **un único conjunto de handlers**, sea cual sea el número de contextos.

### `src/contexts/catalog/domain/exceptions.py` (refactorizado)

Se eliminó la base `CatalogError`, que no se usaba. Las tres excepciones concretas del catálogo extienden ahora las bases compartidas:

- `InvalidProductError(InvalidInputError)`
- `ProductNotFoundError(NotFoundError)`
- `DuplicateSkuError(ConflictError)`

El código del catálogo que las captura de forma específica sigue funcionando (clase concreta). El código que quiera "cualquier 422 de este dominio" puede hacer `except InvalidInputError`.

### `src/shared/infrastructure/exception_handlers.py`

Tres handlers finos + un único punto de entrada para registrarlos.

- **`_not_found_handler`**: devuelve `JSONResponse(status_code=404, content={"detail": str(exc)})`.
- **`_conflict_handler`**: misma forma, status 409.
- **`_invalid_input_handler`**: misma forma, status 422.

Se registran con `application.add_exception_handler(BaseClass, handler)`. El despacho de FastAPI sigue el MRO: `ProductNotFoundError` → `NotFoundError` → handler. Añadir un nuevo contexto con `OrderNotFoundError(NotFoundError)` no requiere ningún handler nuevo: hereda el mapeo gratis.

Los handlers devuelven un `JSONResponse` con un campo `detail`, igual que la forma de error por defecto de FastAPI, para que los consumidores de OpenAPI no tengan que tratar estos endpoints como caso especial.

### `main.py`

Una línea nueva durante la construcción de la app:

```python
register_exception_handlers(application)
```

Se coloca antes de `include_router(...)` por claridad, aunque FastAPI registra los handlers de forma global independientemente del orden.

### `tests/e2e/test_products.py`

Se añadieron dos casos más a `TestGetProduct` y una nueva clase `TestErrorPaths`. Siete tests nuevos en total:

- **`test_returns_404_when_product_missing`**: `GET /products/{random-uuid}` → 404, el cuerpo contiene el id que falta.
- **`test_returns_422_for_malformed_uuid`**: la validación de path params de FastAPI actúa antes de la cadena de handlers.
- **`test_post_returns_409_on_duplicate_sku`**: el primer POST da 201, el segundo 409, y el cuerpo menciona el SKU.
- **`test_post_returns_422_when_field_missing`**: Pydantic lo captura en la capa del schema.
- **`test_post_returns_422_on_negative_price`**: `ge=0` de Pydantic.
- **`test_post_returns_422_on_invalid_currency_format`**: **interesante**: `"1AB"` pasa el `min_length=3, max_length=3` de Pydantic, pero el `_validate_currency` del dominio exige letras. Confirma que el camino de 422 del dominio se dispara de verdad (no solo el de Pydantic).
- **`test_post_returns_422_on_extra_field`**: `extra="forbid"` rechaza claves desconocidas.

## Por qué esta forma

- **Bases abstractas en el shared kernel, no handlers específicos del catálogo**: la alternativa (handlers que importen `ProductNotFoundError` directamente) obligaría a `shared/infrastructure/` a depender de `contexts/catalog/`, lo que es una violación de capas. El diseño actual permite que shared dependa solo de shared.
- **`add_exception_handler` en lugar de try/except en los routers**: mantiene los routers *finos*. Según `CLAUDE.md`, los routers mapean HTTP → caso de uso; mapear excepciones a códigos de estado es una preocupación transversal que pertenece al límite de la app.
- **La misma forma JSON que la de FastAPI por defecto**: `{"detail": "..."}`. Los clientes de OpenAPI ya tratan los errores 4xx con esta forma; coincidir con ella evita cambios en los clientes.
- **El test de moneda ejercita específicamente la capa de dominio**: la mayoría de los tests de `422` rebotan en Pydantic y nunca llegan al caso de uso. El test de moneda es la prueba de que las invariantes del **dominio** son alcanzables y se mapean correctamente; importante porque puede que invariantes futuras no se puedan expresar en Pydantic.
- **Se eliminó `CatalogError`**: era especulativa ("quizá quieras capturar todos los errores de este contexto"). Nada lo hacía. Según `CLAUDE.md`, "Don't add abstractions not required by the task": eliminada.

## Verificación

- `make test` → 50 passed (22 de dominio + 7 de caso de uso + 10 de integración + 1 de healthz + 10 e2e de productos).
- `make lint` → 10/10, mypy limpio en 31 ficheros fuente.
- Prueba de humo en vivo contra `http://localhost:8000`:
  - `GET /products/<random-uuid>` → 404.
  - `POST /products` (SKU duplicado) → 409.
  - `POST /products` con `currency: "1AB"` → 422.

## Qué NO hace todavía

- Sin content type `application/json+problem`. JSON plano por ahora.
- Sin logging estructurado de la excepción (solo `str(exc)` en el cuerpo). Añadir observabilidad queda fuera del alcance del plan.
- Sin handler de 500: las excepciones no capturadas siguen saliendo como el 500 por defecto de FastAPI.
- Siguen faltando los endpoints de actualizar/borrar/listar (paso 9).
