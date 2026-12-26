# Security audit profile

Project data for the personal `/security-audit` skill.

## promptfoo

- Commands: `make redteam` (`promptfoo`) and `make redteam-local` (`promptfoo-local`, needs Ollama
  with the models named in the `Makefile`; over an hour).
- Filtered pass: there is no `make` target. Follow the `redteam` recipe in the `Makefile` with only the
  affected mode, add the promptfoo filter and write to another file in `results/`: the recipe
  overwrites the one that `--filter-failing` reads.
- Target model: the `llm_model` default in `src/shared/infrastructure/settings.py`. `LLM_MODEL` in
  `.env` does not reach the red team containers. Grader: the provider in `redteam/rag.yaml` and
  `redteam/agent.yaml`.
- Calls, counted on 2026-12-26. Recount if `redteam/` or the selector settings changed since:
  - RAG: 39 questions, 1 call each, plus 68 grader calls.
  - Agent: 49 questions, up to 37 calls each (7 model turns + 30 assessor calls), plus 133 grader calls.
  - Ceiling: about 2050.
- Results: `redteam/results/{rag,agent}.json`, or `{rag,agent}-local.json`. The report comes from
  `redteam/report.js`; `FALLA` means the pass is invalid.
- Priority: the Impacto column of "Diez amenazas" in `docs/security-overview.md` (Alto = alta, Medio =
  media, Bajo = baja). `A2-cruzada` and `A2-control` count as A2.

## Documentation

`docs/security-overview.md` lists the fixed findings and the accepted risks. Fixes go in
`docs/step-NN-<topic>.md`, in Spanish, following `docs/step-24-openhack-informational-findings.md`,
and update the overview.
