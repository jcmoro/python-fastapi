# Paso 5 — Infraestructura: adaptador de SQLAlchemy

Implementa el puerto `ProductRepository` contra PostgreSQL con SQLAlchemy 2.0 async. Es el único sitio del contexto de catálogo que importa SQLAlchemy.

## Qué se añadió

### `src/contexts/catalog/infrastructure/persistence/models.py`

El modelo ORM `ProductModel` mapeado a la tabla `products`.

- **Estilo tipado de SQLAlchemy 2.0** (`Mapped[T]` + `mapped_column`): permite a mypy comprobar estrictamente los tipos de columna y evita que el tipo de Python y la columna de la base de datos se desalineen.
- **`id: UUID` como PK**: SQLAlchemy 2.0 mapea automáticamente el `UUID` de Python al tipo nativo `uuid` de postgres. No hace falta un tipo propio.
- **`sku`**: `String(64)`, `unique=True`, `index=True`. Restricción de unicidad a nivel de base de datos: red de seguridad ante condiciones de carrera aunque la comprobación `exists_sku` de la aplicación pase para dos creaciones concurrentes. El índice además convierte `exists_sku` en una búsqueda O(log n).
- **`name`**: `String(200)` coincide con la longitud máxima del validador del dominio.
- **`price_cents`**: `int` simple → `INTEGER`. Sin tipo de columna `Money`.
- **`currency`**: `String(3)` coincide con ISO 4217.
- **`created_at`**: `DateTime(timezone=True)` → `TIMESTAMP WITH TIME ZONE` de postgres. Imprescindible para conservar el desfase UTC; nunca guardamos datetimes sin zona horaria.

El modelo vive en `infrastructure/persistence/`. El dominio no sabe que existe.

### `src/contexts/catalog/infrastructure/persistence/mappers.py`

Dos funciones libres:

- **`to_domain(model) -> Product`**: lee la fila ORM → construye la entidad con el constructor normal (no con la factoría `create`). Es el camino de reconstitución: los validadores se ejecutan, pero no se genera un id ni una marca de tiempo nuevos.
- **`to_model(product) -> ProductModel`**: entidad → fila ORM. Nueva, transitoria, lista para añadirla a la sesión.

Funciones libres en lugar de métodos porque el modelo ORM pertenece a infraestructura y no debe llevar comportamiento que conozca el dominio, y la entidad es inmutable (frozen).

Es la **única costura** donde se hace la traducción dominio ↔ ORM. Cualquier divergencia futura de campos (por ejemplo, una columna para borrado lógico) se absorbe aquí sin tocar el dominio.

### `src/contexts/catalog/infrastructure/persistence/sqlalchemy_product_repository.py`

El adaptador async que implementa `ProductRepository`.

- **El constructor recibe una `AsyncSession`**: la sesión la inyecta el ámbito de la petición (el paso 7 lo cablea con `Depends` de FastAPI). El repositorio nunca es dueño de la sesión ni hace commit.
- **Las escrituras llaman a `await self._session.flush()`**: envía el SQL pero no hace commit. Motivos:
  - Hace aflorar los errores de integridad (por ejemplo, la violación de unicidad de `sku` en la base de datos) **dentro** del caso de uso y no en el límite de la petición, para poder traducirlos limpiamente.
  - Hace visible el cambio para las consultas posteriores dentro de la misma sesión.
  - El `commit()` real es responsabilidad de la petición (ver paso 7).
- **`get`** usa `session.get(ProductModel, pk)`: mira primero en el identity map y luego lanza un único SELECT por PK. Es el camino más rápido para "buscar por id".
- **`list`** ordena por `created_at` para que la paginación sea estable. Ordenar y filtrar más allá de la paginación queda fuera de alcance (según `docs/plan-product-crud.md`).
- **`update`** recupera la fila y modifica los campos sobre el modelo cargado. Mantiene contento el seguimiento de cambios de SQLAlchemy y evita las sorpresas de `merge()`. Vuelve sin error si la fila ya no existe: el caso de uso es responsable de recuperarla antes; una carrera de borrar-y-luego-actualizar perdida no hace nada, no es un error.
- **`delete`** usa un `DELETE ... WHERE id = ?` masivo en lugar de cargar y luego borrar. Un único viaje de ida y vuelta.
- **`exists_sku`** usa `SELECT EXISTS(SELECT 1 FROM products WHERE sku = ?)`. Barato y claro.

## Por qué esta forma

- **Modelo + mapper, no "una única clase con doble propósito"**: mantiene el dominio libre de SQLAlchemy. El plan rechazó SQLModel justo por esto; adoptarlo por la puerta de atrás anularía el propósito.
- **El repositorio recibe una sesión, no la crea**: deja que el caso de uso (o quien lo llama) defina el límite de la unidad de trabajo. Una `AsyncSession` por petición HTTP → una transacción por petición, sin importar cuántas llamadas al repositorio haya dentro.
- **`flush()` en lugar de `commit()` en el adaptador**: las escrituras son visibles dentro de la sesión pero no duraderas hasta que el límite de la petición hace commit. Permite al caso de uso hacer rollback limpiamente ante un error de dominio tras un flush correcto.
- **Sin traducción de excepciones en el adaptador (por ahora)**: si una inserción concurrente se adelanta a la comprobación `exists_sku` y el índice único lanza `IntegrityError`, ese error hoy se propaga tal cual. Traducirlo a `DuplicateSkuError` es un cambio de una línea que haremos si la carrera llega a aparecer; no es código defensivo gratuito.
- **`DELETE` masivo frente a cargar y borrar**: la mitad de SQL, sin hidratar filas. Sirve porque no hay cascadas.

## Cobertura de tests

Este paso entrega **solo código**, sin tests unitarios propios. El adaptador se ejercita con:

- **Paso 7 — tests E2E con TestClient** contra `POST /products` y `GET /products/{id}`. Todos los métodos públicos salvo `delete` y `update` quedan cubiertos por el camino crear+obtener; el resto llega en el paso 9.
- **Paso 11 — tests de integración** contra `db-test` que ejercitan cada método del puerto directamente con fixtures compartidas.

Un test puramente unitario del adaptador tendría que mockear SQLAlchemy, lo que prueba los mocks y no el SQL: no sirve. El nivel de test adecuado para este código es el de integración.

## Verificación

- `make lint` → 10/10, 0 problemas de mypy en 24 ficheros fuente.
- Auditoría de ficheros:
  ```
  src/contexts/catalog/infrastructure/persistence/
    __init__.py
    models.py
    mappers.py
    sqlalchemy_product_repository.py
  ```

## Qué NO hace todavía

- No hay migración que cree la tabla `products` (paso 6, el siguiente).
- No hay cableado de DI de FastAPI al adaptador (paso 7).
- No hay traducción de excepciones para los errores de integridad de la base de datos.
- Sin reintentos, sin réplicas de lectura, sin instrumentación a nivel de conexión.
