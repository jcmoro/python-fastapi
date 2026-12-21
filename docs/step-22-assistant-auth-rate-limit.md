# Paso 22 — Autenticación y límite de peticiones

Responde a A8 (coste) del modelo de amenazas (`docs/step-20-threat-model-assistant.md`), y cierra
la puerta por la que hoy cualquiera escribe el catálogo. **No convierte el texto del catálogo en
confiable**: quien tiene credencial puede seguir inyectando, así que A2 y A3 siguen en alto y su
defensa es la del paso 21. Este documento recoge el alcance;
las decisiones abiertas se resuelven con el usuario antes de escribir código.

## Objetivo

Que nadie sin credencial pueda escribir el catálogo ni gastar la API de Claude, y que quien tiene
credencial no pueda gastarla sin límite.

## Qué

1. Autenticación en las rutas que escriben el catálogo (`POST`, `PATCH`, `DELETE /products`) y en
   `POST /assistant/ask`. Las lecturas del catálogo y `/healthz` siguen abiertas.
2. Límite de peticiones por credencial en `POST /assistant/ask`, con `429` y cabecera
   `Retry-After` al pasarse.
3. Las credenciales llegan por configuración, como `SecretStr`, y nunca aparecen en logs.
4. El contrato OpenAPI documenta el esquema de seguridad, los `401` y el `429`.

## Decisiones abiertas

| Tema | Opciones |
|---|---|
| Tipo de credencial | Claves de API estáticas por cliente en configuración (simple, suficiente para un proyecto de referencia) u OAuth2/JWT |
| Permisos | Una sola clave para todo, o separar «escribe catálogo» de «pregunta al asistente» |
| Dónde vive el límite | En memoria del proceso (válido con una réplica) o en Postgres/Redis (válido con varias réplicas en k8s) |
| Cifras del límite | Peticiones por minuto y, en modo `agent`, si se cuenta por pregunta o por llamadas a Claude |

## Criterios de aceptación (borrador)

| # | Criterio |
|---|---|
| S1 | Sin credencial, las escrituras del catálogo y `/assistant/ask` responden `401`; las lecturas y `/healthz`, `200` |
| S2 | Al pasar el límite, `/assistant/ask` responde `429` con `Retry-After` y no llama a Claude |
| S3 | Ninguna credencial aparece en logs ni en respuestas |
| S4 | Los e2e existentes pasan con credencial; el contrato OpenAPI incluye el esquema de seguridad |
| S5 | `make redteam` (paso 21) sigue funcionando: usa su propia credencial y un límite que no corta la pasada |
