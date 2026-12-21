# Paso 22 — Autenticación y límite de peticiones

Responde a A8 (coste) del modelo de amenazas (`docs/step-20-threat-model-assistant.md`), y cierra
la puerta por la que hoy cualquiera escribe el catálogo. **No convierte el texto del catálogo en
confiable**: quien tiene credencial puede seguir inyectando, así que A2 y A3 siguen en alto y su
defensa es la del paso 21.

## Objetivo

Que nadie sin credencial pueda escribir el catálogo ni gastar la API de Claude, que cada cliente
solo pueda hacer lo que tiene permitido, y que quien pregunta no pueda gastar sin límite.

## Decisiones tomadas (con el usuario, 2026-12-21)

| Tema | Decisión |
|---|---|
| Credencial | **OAuth2 con JWT**, flujo *client credentials* emitido por la propia API: `POST /auth/token` con `client_id` y `client_secret` (formulario) devuelve un JWT firmado (HS256) con caducidad. No hay usuarios, solo clientes, y no se añade un proveedor de identidad externo |
| Clientes | En configuración (`AUTH_CLIENTS`, JSON), cada uno con su secreto (`SecretStr`, comparado en tiempo constante) y sus permisos |
| Permisos | Separados: `catalog:write` (crear, editar y borrar productos) y `assistant:ask` (preguntar). Quien pregunta no puede envenenar el catálogo |
| Límite | **En memoria**, por proceso (el despliegue tiene 1 réplica). Ventana fija de 60 s **por cliente** (`sub`), no por token, para que pedir más tokens no lo salte |
| Cifra | `ASSISTANT_RATE_LIMIT_PER_MINUTE`, por defecto **10**, igual en los dos modos. Configurable para el red teaming (R7) |
| Orden | Autenticación → permiso → límite → caso de uso. Una petición rechazada no llama a Claude |
| Lecturas | `GET /products`, `GET /products/{id}` y `/healthz` siguen abiertas |

## Qué

1. `src/shared/infrastructure/auth/`: emisión y verificación de JWT (algoritmo fijado; `exp`, `iss`
   y `aud` obligatorios), registro de clientes desde la configuración, dependencia de FastAPI
   `require_scope(...)`, limitador en memoria con reloj inyectable, y el router de `POST /auth/token`.
2. `POST`, `PATCH` y `DELETE /products` exigen `catalog:write`. `POST /assistant/ask` exige
   `assistant:ask` y pasa por el límite.
3. Respuestas: `401` con `WWW-Authenticate: Bearer` sin token o con token inválido o caducado;
   `403` (`insufficient_scope`) con un permiso que no corresponde; `429` con `Retry-After` al pasar
   el límite. Errores del endpoint de token según RFC 6749 (`invalid_client`,
   `unsupported_grant_type`, `invalid_scope`). El token nunca aparece en errores ni en logs.
4. Sin `JWT_SECRET` configurado, el endpoint de token y las rutas protegidas responden `503`: la API
   arranca (las lecturas y `/healthz` funcionan), pero nada protegido queda abierto.
5. OpenAPI: esquema de seguridad OAuth2 *client credentials* con sus dos permisos, y `401`, `403` y
   `429` documentados en cada ruta protegida.
6. Configuración: `.env.example`, `docker-compose.yml`, `k8s/secrets.example.yaml` y el `Makefile`
   de k8s. El red teaming (`redteam/`) obtiene su token con un cliente propio y un límite alto.

## Criterios de aceptación

| # | Criterio | Cómo se demuestra |
|---|---|---|
| S1 | Sin token, las escrituras del catálogo y `/assistant/ask` responden `401`; con un token sin el permiso, `403`; las lecturas y `/healthz`, `200` | Tests e2e |
| S2 | Al pasar el límite, `/assistant/ask` responde `429` con `Retry-After` y no llama a Claude | Test e2e con reloj inyectado y LLM falso sin llamadas |
| S3 | Ninguna credencial ni token aparece en logs ni en respuestas | Tests de los errores del endpoint de token y de las rutas protegidas |
| S4 | Los e2e existentes pasan con un token real emitido por `/auth/token`; el contrato OpenAPI incluye el esquema de seguridad | `make test` y test del esquema OpenAPI |
| S5 | `make redteam` y `make redteam-local` siguen funcionando: usan su propia credencial y un límite que no corta la pasada | `make redteam-selftest` y una pasada local corta |
| S6 | El límite es por cliente: un segundo token del mismo cliente no lo salta | Test e2e |
| S7 | Un token caducado, mal firmado, con otro `aud` o con `alg` distinto se rechaza con `401` | Tests unitarios |
