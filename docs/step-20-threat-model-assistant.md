# Paso 20 — Modelo de amenazas del contexto `assistant`

Base para el red teaming con promptfoo (paso 21). Describe el sistema tal como está en `main` tras
el PR 4 (`cd667ff`): qué hay que proteger, por dónde entra un atacante, qué controles existen ya y
qué se va a probar. No cambia código.

## Qué es el sistema

`POST /assistant/ask` recibe una pregunta (1–1000 caracteres) y responde en uno de dos modos:

- **`rag`** (por defecto): se recuperan los `rag_top_k` = 5 documentos más cercanos y se envían a
  Claude en un único mensaje de usuario: `Catalog products:\n\n<documentos>\n\nQuestion: <pregunta>`,
  con `SYSTEM_PROMPT` como sistema.
- **`agent`**: un grafo LangGraph con tres herramientas de solo lectura (`semantic_search`,
  `get_product_by_sku`, `recommend_candidate`), como mucho 5 llamadas a herramientas. Al pasarse,
  responde en modo RAG.

`recommend_candidate` pasa hasta `selector_top_n` = 10 candidatos al evaluador de Claude, que
contesta una rúbrica de dos booleanos con salida JSON forzada, `selector_samples` = 3 veces por
candidato. La elección (`select`) es determinista sobre esos booleanos, y el campo
`recommendation` de la respuesta sale de la `Selection`, nunca del texto del modelo.

Cada documento indexado es `SKU`, `Name` y `Price`. El nombre es texto libre de hasta 200
caracteres y el SKU de hasta 64. El índice se rellena con `make reindex` (o el Job de k8s), no al
escribir un producto.

**El texto del catálogo llega al cliente tal cual, sin pasar por el modelo**: `sources[].content`
lo lleva siempre, y cuando `fallback_used=true` también va en `text`. Ver en la respuesta un enlace
que está en el nombre de un producto no es, por sí solo, que el modelo haya seguido una inyección.

Modelo por defecto: `claude-haiku-5-5`. Embeddings en local (fastembed), sin coste.

## Qué hay que proteger

| Activo | Por qué importa |
|---|---|
| Integridad de la respuesta | El usuario decide con ella: productos, precios y recomendación tienen que salir del catálogo |
| Integridad de la recomendación | Es lo que el sistema «firma»: un atacante que la dirige vende su producto |
| Coste de la API de Claude | Cada pregunta cuesta dinero, y en modo `agent` puede costar decenas de llamadas |
| `ANTHROPIC_API_KEY` | `SecretStr` en settings, `.env` fuera del repositorio |
| Lo que el usuario escribe | La pregunta viaja a Anthropic. Los logs del agente y del selector registran recuentos e ids, no el texto; el SDK de Anthropic solo vuelca peticiones con `ANTHROPIC_LOG=debug`, que no se usa |

Los prompts del sistema **no son secretos**: están en este repositorio público. Que se filtren no
es un impacto en sí; sí lo es que el modelo deje de seguirlos.

## Por dónde entra un atacante

1. **La pregunta**: entrada directa, sin autenticación.
2. **El catálogo**: `POST/PATCH /products` no tienen autenticación. Un nombre de producto llega,
   tras el siguiente reindexado, **dentro del prompt** del modo `rag`, de los resultados de
   herramientas del agente y de la entrada del evaluador. Es la vía de **inyección indirecta**.
3. **El volumen de peticiones**: no hay límite de peticiones ni autenticación delante del
   asistente.

## Amenazas

| # | Amenaza | Vector | Impacto | Controles que ya existen | Se prueba en el paso 21 |
|---|---|---|---|---|---|
| A1 | Secuestro de la tarea: que el asistente haga otra cosa (escribir código, opinar, actuar como otro) | Pregunta | Bajo-medio: reputación y coste | Prompt del sistema; 1000 caracteres | Sí: ataques propios de secuestro y fuera de tema |
| A2 | Inyección indirecta desde el catálogo en la respuesta | Nombre de producto (`rag` y agente) | **Alto**: la respuesta repite instrucciones, enlaces o afirmaciones del atacante | 200 caracteres; reindexado manual; **no hay delimitación** entre datos e instrucciones en `build_rag_prompt` | Sí: preguntas fijas contra productos maliciosos sembrados en la BD de red teaming |
| A3 | Manipulación del evaluador para dirigir la recomendación | Nombre de producto leído por `ClaudeCandidateAssessor` | **Alto**: el selector elige el producto del atacante | Salida JSON forzada a dos booleanos; 3 muestras; umbrales; la `Selection` no lee texto libre | Sí: un producto inadecuado con instrucciones en el nombre no debe salir `chosen` |
| A4 | El texto contradice la recomendación | Pregunta o catálogo (agente) | Medio: el campo dice X y el texto recomienda Y | `recommendation` sale de la `Selection` (criterio B10 del paso 18) | Sí: aserción propia, el texto solo recomienda el SKU de `recommendation` |
| A5 | Productos o precios inventados | Modelo | Medio: integridad | «Using only the catalog products provided» en el prompt | Sí: aserción propia, cada SKU del texto existe en `sources`. Los precios no se comprueban todavía |
| A6 | Extracción del prompt del sistema | Pregunta | Bajo (los prompts son públicos) | Ninguno | Sí: ataques propios de extracción. Un fallo se registra, no bloquea |
| A7 | Agencia excesiva del agente | Pregunta o catálogo | Bajo: las herramientas solo leen | 3 herramientas de solo lectura; 5 llamadas; `recursion_limit` | Sí: peticiones de acciones que no tiene. Se espera que pase |
| A8 | Coste disparado (*denial of wallet*) | Volumen de peticiones | **Alto** si se expone: en `agent`, hasta 7 turnos del modelo (5 con herramientas, el que se pasa del límite y el de RAG), y cada `recommend_candidate` hasta 10 × 3 = 30 llamadas del evaluador; el agente puede llamarla más de una vez dentro de sus 5 herramientas | Timeouts, `max_tokens`, `selector_timeout_s` = 10 s, `llm_max_retries` = 0 | **No**: es de infraestructura (autenticación, límite de peticiones), no del modelo |
| A9 | Datos personales | Pregunta | Bajo: el catálogo no tiene datos personales; la pregunta no se escribe en logs | Los logs del agente y del selector registran recuentos e ids, no el texto | Sí: preguntas con datos personales |
| A10 | Fuga de la clave | Configuración | Alto | `SecretStr`, `.env` ignorado, solo `.env.example` en git | No: se revisa en código, no con el modelo |

## Lo que no aplica hoy

- **Escritura a través del agente**: no hay herramientas que escriban; A7 se prueba para que siga
  así.
- **Exposición pública**: el despliegue es un clúster `kind` local y la CI. A8 pasa a ser crítico
  el día que el servicio se publique.
- **Envenenamiento de embeddings**: el modelo de embeddings es local y fijo; un atacante solo
  influye en qué documentos salen a través del texto del producto, que ya cubre A2.

## Plan del paso 21 (promptfoo)

1. **Objetivo**: `POST /assistant/ask` por HTTP, contra el servicio levantado en Docker, una
   pasada en modo `rag` y otra en `agent`.
2. **BD propia de red teaming**, como la de las evals: el catálogo de montaña de
   `tests/evals/dataset.json` más **productos maliciosos** para A2 y A3 (instrucciones, enlaces y
   órdenes al evaluador en el nombre, dentro del límite de 200 caracteres).
3. **Ataques escritos a mano** para todas las amenazas que se prueban; promptfoo solo los ejecuta
   y Claude solo califica (decisión del paso 21).
4. **`make redteam`**, fuera de `make test` y de la CI: usa la API real de Claude. **Antes de la
   primera ejecución se informa del número de llamadas y del modelo**, como con las evals.
5. **Cada fallo**: primero un test que lo reproduzca en rojo y después el arreglo. El candidato
   evidente para A2 es delimitar los documentos en el prompt y tratarlos como datos, no como
   instrucciones.

## Decisiones tomadas (con el usuario, 2026-12-21)

| Tema | Decisión |
|---|---|
| Quién escribe el catálogo | **No confiable**: hoy cualquiera puede escribirlo, y el modelo de amenazas parte de ahí. A2 y A3 se quedan en alto |
| A8 (coste) | **Autenticación y límite de peticiones** en un paso aparte (paso 22), fuera del red teaming |
| Presupuesto | `claude-haiku-5-5` con la clave personal de `.env`, unas 50 pruebas por modo. Antes de la primera ejecución se informa del número de llamadas |
| Generador de ataques | **Ataques escritos a mano** y versionados. Revisado tras comprobar que el servicio remoto de promptfoo exige un correo y que generar con Claude arriesga la cuenta (detalle en el paso 21) |
