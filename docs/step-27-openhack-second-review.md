# Paso 27 — Segunda revisión con OpenHack

Con el servidor MCP terminado ([paso 26](step-26-mcp-server.md)) se volvió a revisar el código con
OpenHack. Este paso arregla dos de los siete hallazgos y cuatro errores que no son de seguridad.

## Por qué

| | Problema | Riesgo |
|---|---|---|
| H1 | La API no limitaba el tamaño de las peticiones y leía el cuerpo antes de comprobar el token | Una sola petición anónima de 48 MB agota 1 GiB de memoria y mata el proceso |
| H2 | `/auth/token` guardaba para siempre cada `client_id` consultado, aunque fuera inventado | La memoria crece sin límite. El [paso 23](step-23-openhack-low-findings.md) afirmaba que esto no podía pasar |
| E1 | `PATCH` leía el producto dos veces sin bloquearlo, y la API respondía antes de confirmar la transacción | Cambios perdidos, un 500 al editar un producto recién borrado, o un 200/201 sin haber guardado nada |
| E2 | Un `%` en `DATABASE_URL` rompía `alembic/env.py` | Una contraseña codificada impedía migrar y salía entera en el error |
| E3 | Los errores de `Settings` repetían el valor recibido | Un `JWT_SECRET` o `AUTH_CLIENTS` no válido salía en el error de arranque |
| E4 | Precio, `offset` y texto que Postgres no puede guardar llegaban a la base de datos | 500 en vez de 422 |

## Decisiones (con el usuario, 2026-12-31)

| Tema | Decisión |
|---|---|
| Alcance | H1, H2 y los cuatro errores. H3 a H7 quedan documentados como riesgos |
| Confirmación de la transacción | Se incluye en E1: bloquear la fila no evitaba responder antes del commit |

## Qué

1. **Tamaño de las peticiones** (`fix/request-body-limit`): `max_body_size` de 64 KiB en `FastAPI(...)`. Las cuatro rutas con cuerpo documentan el 413 en OpenAPI.
2. **Memoria del limitador** (`fix/token-limiter-memory`): `retry_after` consulta sin guardar y olvida a los clientes cuya ventana ha terminado. Solo `hit` guarda, y `/auth/token` solo lo llama para clientes configurados.
3. **Escrituras simultáneas** (`fix/concurrent-product-update`):
   - `PATCH` y `DELETE` leen con `get_for_update` (`SELECT … FOR UPDATE`), un método nuevo del puerto. La segunda escritura espera a la primera y parte de sus datos.
   - La sesión se inyecta con `SessionDependency`, que fija `scope="function"` en un solo sitio (`database.py`): FastAPI confirma la transacción antes de enviar la respuesta.
4. **URL de Alembic** (`fix/alembic-url-percent`): `%` se escapa como `%%` antes de pasar la URL a la configuración.
5. **Secretos en errores** (`fix/settings-hide-secrets`): `hide_input_in_errors=True`. El error sigue diciendo qué campo falla y por qué.
6. **Límites del catálogo** (`fix/product-input-limits`):
   - `price_cents` llega como mucho a 2.147.483.647, y `offset` a 2⁶³ − 1, también en la herramienta MCP `list_products`.
   - `sku` y `name` no admiten el carácter nulo.
   - Pydantic ya rechazaba el Unicode no válido, pero el 422 de FastAPI repetía ese texto y no podía codificarlo. El manejador nuevo responde en ASCII, con el mismo contenido y para todas las rutas.

## Riesgos que quedan

- **H3. Contraseña fija en kind.** `make k8s-deploy` pone `catalog/catalog` al superusuario de Postgres. Quien controle un pod puede entrar con él y saltarse la separación de roles del [paso 24](step-24-openhack-informational-findings.md).
- **H4. `alembic_version`.** `catalog_app` puede escribir en esa tabla. Quien controle la API podría hacer que una migración falle o se salte.
- **H5. Borrado masivo.** Con 32.768 productos o más borrados entre dos reindexaciones, el `DELETE` supera el máximo de parámetros de asyncpg y fallan todas las siguientes. El índice se puede reconstruir.
- **H6. Memoria de la reindexación.** Carga el catálogo entero. Con nombres muy largos, 100.000 productos caben justos en 1 GiB y 110.000 no.
- **H7. Evaluador compartido.** En modo agente, una ráfaga de un cliente puede dejar a otro sin recomendación unos segundos. El modo agente está desactivado por defecto.

H1 y H2 se calificaron como bajos porque la API no está publicada. H3 a H7 son informativos.

## Verificación

Cada test se ejecutó primero con el código sin cambiar.

```
H1  rojo:  assert 422 == 413   (las cuatro rutas)
H2  rojo:  assert {'invented': deque([])} == {}
E1  rojo:  assert ('Widget', 500) == ('Gadget', 500)
           StaleDataError: UPDATE statement on table 'products' expected to update 1 row(s); 0 were matched
           DID NOT RAISE ProductNotFoundError
           assert 201 == 500   (commit fallido)
E2  rojo:  ValueError: invalid interpolation syntax in 'postgresql+asyncpg://…'
E3  rojo:  assert 'leaked' not in '1 validation error…'
E4  rojo:  DataError: value out of int64 range; UnicodeEncodeError
verde: pasan todos
```

**H1 con un servidor real.** Uvicorn en un contenedor de 1 GiB y un `POST /assistant/ask` de 48 MB sin token:

```
antes:   sin respuesta   running=false oom=true exit=137
después: 413             running=true  oom=false
```

**Puertas de calidad.** `make lint` y la suite completa en cada rama. Con las seis juntas sobre
`feature/mcp-server`: 359 passed.
