# Paso 13 — Quality gates finales

Punto de control de cierre del corte vertical del catálogo. Confirma que todos los tests pasan, que el linter está contento, que el esquema está sincronizado con el ORM y que la superficie HTTP en vivo se comporta de extremo a extremo.

## Resultados de los gates

| Gate | Resultado |
|---|---|
| `make unit-test` | **37 passed** en 0.07s |
| `make integration-test` | **10 passed** en 0.10s |
| `make e2e-test` | **21 passed** en 0.23s |
| `make test` (combinado) | **68 passed** |
| `make lint` (ruff + pylint + mypy) | **10/10**, 0 incidencias de mypy en 34 ficheros fuente |
| `alembic check` | "No new upgrade operations detected" — ORM y esquema de BD sincronizados |
| `alembic current` | `85318a34438d (head)` |

### Smoke test HTTP en vivo (contra `http://localhost:8000`)

```
GET    /healthz             → 200
POST   /products            → 201
GET    /products            → 200
GET    /products/{id}       → 200
PATCH  /products/{id}       → 200
DELETE /products/{id}       → 204
GET    /products/{deleted}  → 404
POST   duplicate sku        → 409 (after a 201)
```

Todos los códigos de estado coinciden con el contrato documentado en la especificación OpenAPI.

## Desglose de la cobertura

### 37 tests unitarios (sin I/O)

| Fichero | Tests |
|---|---|
| `tests/unit/contexts/catalog/domain/test_product.py` | 22 — invariantes de la entidad, factoría, `with_changes`. |
| `tests/unit/contexts/catalog/application/test_create_product.py` | 5 — camino feliz + unicidad + propagación de invariantes. |
| `tests/unit/contexts/catalog/application/test_get_product.py` | 2 — encontrado / no encontrado. |
| `tests/unit/contexts/catalog/application/test_list_products.py` | 3 — paginación + vacío + valores por defecto. |
| `tests/unit/contexts/catalog/application/test_update_product.py` | 3 — actualización parcial + 404 + errores de invariantes. |
| `tests/unit/contexts/catalog/application/test_delete_product.py` | 2 — camino feliz + 404. |

### 10 tests de integración (postgres real, rollback de la transacción en cada test)

`tests/integration/contexts/catalog/infrastructure/test_sqlalchemy_product_repository.py` — contrato completo del puerto:

- Ida y vuelta Add + Get; Get devuelve None si no existe.
- ExistsSku verdadero/falso.
- List con paginación ordenada por `created_at`; lista vacía.
- Update persiste los cambios; no hace nada, en silencio, si no existe.
- Delete elimina la fila; no hace nada, en silencio, si no existe.

### 21 tests E2E (TestClient mediante httpx.AsyncClient sobre ASGI)

| Fichero | Tests |
|---|---|
| `tests/e2e/test_health.py` | 1 — healthz. |
| `tests/e2e/test_products.py` | 20 — caminos felices de todo el CRUD + todas las rutas de error (404 / 409 / 422). |

## Auditoría de arquitectura (según `CLAUDE.md`)

- **El dominio no tiene ninguna dependencia de framework** — `src/contexts/catalog/domain/` solo importa `shared.domain.errors` (kernel) y la stdlib. Ni FastAPI, ni SQLAlchemy, ni Pydantic.
- **Sin dependencias entre contextos** — solo existe `catalog`; la frontera la imponen la forma de los directorios y la jerarquía de excepciones.
- **La capa de UI es fina** — cada endpoint mapea `HTTP body → Command/Query → use case → DTO → response schema`. Sin lógica de negocio en los routers.
- **A los repositorios solo se accede a través de puertos** — la capa de aplicación referencia `ProductRepository`, la ABC. El `SqlAlchemyProductRepository` concreto se conecta en `dependencies.py`.
- **DTOs en los bordes internos, Pydantic en los bordes HTTP** — `ProductDTO` es una dataclass congelada; `ProductCreate` / `ProductUpdate` / `ProductResponse` son modelos Pydantic con `Field(..., description, examples)`.
- **Los errores se clasifican como de dominio en el origen y se mapean a HTTP en el borde** — jerarquía `shared.domain.errors` + `shared.infrastructure.exception_handlers`.
- **Metadatos de OpenAPI completos** — cada endpoint declara `summary`, `description`, `response_model`, `status_code`, `tags` y un mapa `responses` para los errores documentados.

## Tamaño del código

| | Líneas |
|---|---|
| `src/` | 719 |
| `tests/` | 888 |
| `docs/` | 10 ficheros markdown (uno por paso + el plan general) |

Los tests pesan más que el código fuente, lo apropiado para un proyecto de referencia en el que lo importante es la cobertura del comportamiento.

## Pendientes conocidos (fuera del alcance del plan)

- **`update_product`** no tiene bloqueo optimista: los PATCH concurrentes compiten; gana el último que escribe. Aceptable para un proyecto de referencia; en producción se añadiría una columna `updated_at` o `version` con una cláusula `WHERE`.
- **Sin traducción a nivel de BD de `IntegrityError` → `DuplicateSkuError`** — la comprobación `exists_sku` a nivel de aplicación cubre el camino habitual. Una inserción concurrente con carrera aparecería como 500 por `IntegrityError`. Arreglo de una línea cuando haga falta.
- **Sin `count` en el listado** — hay paginación pero no total. Se añade cuando una UI lo requiera.

## Finalización del plan

| Paso | Estado |
|---|---|
| 1 — Infraestructura de Postgres | ✅ |
| 2 — Alembic | ✅ |
| 3 — Dominio (entidad, excepciones, puerto) + tests | ✅ |
| 4 — Aplicación: DTOs + CreateProduct + tests | ✅ |
| 5 — Infraestructura: modelo ORM + mapper + adaptador | ✅ |
| 6 — Migración: tabla `products` | ✅ |
| 7 — UI: schemas + router POST/GET + DI + E2E del camino feliz | ✅ |
| 8 — Exception handlers + E2E de rutas de error | ✅ |
| 9 — `List`/`Update`/`Delete` + unitarios + E2E | ✅ |
| 10 — Todas las fixtures de test (`make_product`, `db_session`, `add_product`, `seeded_products`) | ✅ (repartido entre los pasos 6 y 9) |
| 11 — Tests de integración | ✅ (paso 6) |
| 12 — (integrado en 7 / 8 / 9) | — |
| 13 — Quality gates | ✅ |
