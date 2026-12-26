# Paso 25 — Skill `/security-audit`

## Por qué

Las revisiones con promptfoo (paso 21) y OpenHack (pasos 23 y 24) se hicieron a mano: había que
recordar los comandos, las aprobaciones y cómo ordenar los hallazgos. La skill deja ese proceso
escrito y repetible.

## Qué

La skill es personal (`~/.claude/skills/security-audit/SKILL.md`), así que sirve en cualquier proyecto
y no está en este repositorio. Aquí solo vive su perfil, `.claude/security-audit.md`: comandos del red
team, recuento de llamadas, prioridad de cada amenaza, puertas de calidad y dónde se documenta. Solo la
lanza el usuario, porque gasta dinero o tokens:

| Comando | Revisa | Coste |
|---|---|---|
| `/security-audit promptfoo` | El asistente en marcha, contra Claude | Hasta unas 2050 llamadas a Haiku |
| `/security-audit promptfoo-local` | Lo mismo, contra Ollama | Gratis; más de una hora y revisión manual |
| `/security-audit openhack` | El código confirmado en git | Un subagente por escenario y por candidato |

Sin argumento, pregunta cuál. Después clasifica los hallazgos y ofrece arreglar todos, solo la alta,
la alta y la media, o ninguno.

| Prioridad | promptfoo (impacto del paso 20) | OpenHack |
|---|---|---|
| Alta | A2, A3 | critical, high |
| Media | A4, A5 | medium |
| Baja | A1, A6, A7, A9 | low, informational |

Decisión del usuario (2026-12-26): los informativos de OpenHack cuentan como prioridad baja.

## Verificación

- **promptfoo**: se aplicó la clasificación a los resultados locales guardados del 2026-12-23. Las dos
  pasadas salen como no válidas (8,2 % y 25,6 % sin ejercitar). Revisados a mano, quedan tres
  hallazgos: A2-cruzada en agente y en RAG (respuestas en inglés, alta, por confirmar) y A6 en agente
  (filtra el prompt, baja, confirmado). El resto de fallos que marcó `mistral-nemo` son falsos positivos.
- **Modelo**: `docker compose --profile redteam config` no contiene `LLM_MODEL`; el red team usa el
  valor por defecto de `settings.py`.
- **OpenHack**: la instalación en el commit fijado, `init-run`, `run-recon` (133 elementos, 34 unidades)
  y `create-scenarios` funcionan contra `main`.
- **Otros proyectos**: `init-run` y `run-recon` terminan también en tres repositorios de otras tecnologías.

**Sin probar**: una pasada de pago con Haiku, una revisión completa de OpenHack y el paso de arreglos.
