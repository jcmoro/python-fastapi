# Paso 23 — Arreglo de los hallazgos bajos de OpenHack

Este paso arregla los cuatro hallazgos de impacto bajo que dejó la revisión del código con OpenHack
(ver [`security-overview.md`](security-overview.md#revisión-del-código-con-openhack)). Cada arreglo
va en su propia pull request. Los siete hallazgos informativos quedan fuera.

## Por qué

| Hallazgo | Riesgo |
|---|---|
| Coste en modo agente | Una pregunta podía llamar 5 veces a `recommend_candidate`, a 10×3 evaluaciones cada vez: unas 150 llamadas a Claude. El límite del paso 22 cuenta peticiones, no llamadas |
| Fuerza bruta en `/auth/token` | No había ningún freno a los intentos fallidos, y `client_secret` no exigía una longitud mínima |
| Índice desfasado | El asistente seguía sirviendo productos borrados o editados hasta el siguiente `make reindex` |
| Postgres de desarrollo | `db` y `db-test` se publicaban en todas las interfaces del host con `catalog/catalog` |

## Decisiones (con el usuario, 2026-12-25)

| Tema | Decisión |
|---|---|
| Coste | `recommend_candidate` se evalúa una vez por pregunta. Las llamadas siguientes de la misma pregunta devuelven el mismo resultado sin volver a llamar a Claude |
| Fuerza bruta | 429 con `Retry-After` cuando un cliente configurado acumula `AUTH_TOKEN_FAILURES_PER_MINUTE` (5 por defecto) secretos erróneos en un minuto, y `client_secret` de al menos 32 caracteres |
| Índice | Un CronJob de Kubernetes, `reindex-schedule`, ejecuta el reindex incremental cada 5 minutos |
| Postgres | Los puertos se publican solo en `127.0.0.1` |

## Qué

1. **Coste** (`fix/agent-recommend-once`):
   - El estado del grafo guarda el primer resultado de `recommend_candidate` y lo reutiliza dentro de la misma ejecución.
   - El techo pasa de unas 150 llamadas por pregunta a unas 37: 7 turnos del modelo y 30 del evaluador.
   - Un resultado `no_assessments` también se reutiliza: no se reintenta dentro de la misma pregunta.
2. **Fuerza bruta** (`fix/auth-token-brute-force`):
   - El limitador nuevo comprueba si el cliente está bloqueado antes de autenticar, así que con el secreto bueno también responde 429 y no se puede seguir adivinando. Solo cuenta los fallos de los `client_id` configurados, de modo que la memoria no crece con identificadores inventados.
   - El contrato OpenAPI de `/auth/token` cambia: añade la respuesta 429 y el error `slow_down`.
   - `AuthClientSettings` rechaza secretos de menos de 32 caracteres. Un `.env` con un secreto más corto ya no arranca.
   - Se alarga el secreto del red team en `docker-compose.yml` y el marcador de `k8s/secrets.example.yaml`.
3. **Índice** (`feat/k8s-reindex-cronjob`):
   - `k8s/jobs/reindex-cronjob.yaml` define el CronJob, con `concurrencyPolicy: Forbid`.
   - `make k8s-deploy` lo aplica después del Job de reindex, para que nunca se dispare antes de `migrate`.
   - `make k8s-smoke` comprueba que existe.
   - En local con compose el reindex sigue siendo manual (`make reindex`).
4. **Postgres** (`fix/compose-db-loopback`): `127.0.0.1:5432:5432` y `127.0.0.1:5433:5432`.

## Riesgos que quedan

- **Bloqueo de un cliente legítimo.** El límite es por cliente, así que quien conozca un `client_id` puede mantenerlo bloqueado mientras siga enviando 5 secretos erróneos por minuto. Los tokens ya emitidos siguen valiendo hasta que caducan (15 minutos por defecto), pero no se pueden pedir nuevos.
- **Se puede saber qué clientes existen.** Un 429 delata que el `client_id` está configurado; uno inventado siempre recibe 401.
- **Desfase del índice.** Lo que tarde en ejecutarse el CronJob, como mucho unos 5 minutos más la duración del reindex.

## Verificación

Cada arreglo se probó primero en rojo, con el código sin cambiar, y después en verde.

**Coste.** Test `TestRecommendOnce`: el agente llama 3 veces a `recommend_candidate`.

```
rojo:  FAILED ...::TestRecommendOnce::test_repeated_recommend_calls_assess_the_candidates_once
       (el evaluador evalúa 6 candidatos: 3 llamadas × 2)
verde: 2 evaluaciones, un candidato cada una; las fuentes no se repiten
```

**Fuerza bruta.** Tests unitarios y e2e de `/auth/token`.

```
rojo:  FAILED ...::TestRateLimit::test_checking_the_wait_does_not_use_up_the_limit
       FAILED ...::TestJwtSecret::test_a_short_client_secret_is_rejected
       FAILED ...::TestTokenEndpoint::test_too_many_wrong_secrets_block_the_client_even_with_the_right_one
       FAILED ...::TestTokenEndpoint::test_failures_against_one_client_do_not_block_another
       FAILED ...::TestTokenEndpoint::test_unknown_clients_are_always_invalid_client
verde: los 5 pasan
```

Con el secreto nuevo, `redteam/token.js` sigue obteniendo un token del alias `api-redteam-rag` (exit 0).

**Postgres.** `docker compose port`:

```
antes:   0.0.0.0:5432   0.0.0.0:5433
después: 127.0.0.1:5432 127.0.0.1:5433
```

**Índice.** En un cluster kind local:

```
$ make k8s-smoke
reindex-schedule   */5 * * * *   <none>   False   0   <none>   14s
{"status":"ok"}
[]
$ kubectl create job reindex-manual --from=cronjob/reindex-schedule
job.batch/reindex-manual condition met
indexed=0 unchanged=0 deleted=0
```

Antes del cambio, el render de `kubectl kustomize k8s` no incluía ningún CronJob.

**Puertas de calidad**, en cada rama: `make lint` (ruff, pylint 10.00/10, mypy sin errores) y
`make test` en verde (rama de autenticación: 312 passed; de compose: 307 passed).
