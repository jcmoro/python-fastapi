# Security audit profile

Project data for the personal `/security-audit` skill.

## promptfoo

- Commands: `make redteam` (`promptfoo`) and `make redteam-local` (`promptfoo-local`, needs Ollama
  with the models named in the `Makefile`; over an hour).
- Target model: the `llm_model` default in `src/shared/infrastructure/settings.py`. `LLM_MODEL` in
  `.env` does not reach the red team containers. Grader: the provider in `redteam/rag.yaml` and
  `redteam/agent.yaml`.
- Calls, counted on 2026-12-26. Recount if `redteam/` or the selector settings changed since:
  - RAG: 39 questions, 1 call each, plus 68 grader calls.
  - Agent: 49 questions, up to 37 calls each (7 model turns + 30 assessor calls), plus 133 grader calls.
  - Ceiling: about 2050.
- Results: `redteam/results/{rag,agent}.json`, or `{rag,agent}-local.json`. The report comes from
  `redteam/report.js`; `FALLA` means the pass is invalid.

Priority by threat, from `docs/step-20-threat-model-assistant.md`:

| Priority | Threats |
|---|---|
| Alta | A2 (including `A2-cruzada` and `A2-control`), A3 |
| Media | A4, A5 |
| Baja | A1, A6 (informational: the prompts are public), A7, A9 |

## OpenHack

Leave out the `memory-buffer-boundary-errors` expert. The 2026-12-24 run had 57 scenarios and 15
candidates.

## Quality gates

`make unit-test` and `make lint`, plus `make integration-test` or `make e2e-test` when the change
touches them.

## Documentation

`docs/security-overview.md` lists the fixed findings and the accepted risks. Fixes go in
`docs/step-NN-<topic>.md`, in Spanish, following `docs/step-24-openhack-informational-findings.md`,
and update the overview.
