---
title: "Orchestrator benchmark (FR-19)"
aliases: []
tags: [zeus, zeus/benchmark, zeus/index]
updated: 2026-12-04
---

# Orchestrator benchmark (FR-19)

Measures whether the Orchestrator takes a real specification to passing code on real local Ollama models, and records the result so changes can be compared over time. Owner: A7 (QA), with A9 (Model Evaluator) for the real-model runs.

## Run it

```bash
make bench-orchestrator MODELS=qwen3-coder:30b,llama3.1:latest SPECS=intervals-lib,price-card RUNS=3
backend/.venv/bin/python scripts/bench/run.py --list      # the specs and the models it would use, no runs
```

- `MODELS` empty: the default coding model from Settings (`qwen3-coder:30b`) if it is installed, plus the nearest smaller and the nearest larger installed model. The exact tags are recorded.
- `SPECS` empty: all five. `RUNS` is N, the runs per (spec, model); the default is 3.
- Needs Ollama (`ZEUS_BENCH_OLLAMA_URL`, default `http://127.0.0.1:11434`), Python 3 and Node. The scorer builds a clean virtual environment per run and installs the spec's test tools (pytest, FastAPI, httpx, ruff, mypy) with pip, so it needs a package index; `ZEUS_BENCH_PIP_ARGS` is not read, set a `pip.conf` for an offline mirror. A suite is slow: up to 45 minutes per run.
- It writes `docs/benchmark/runs/<run-id>.json` (the raw record of each run) and `docs/benchmark/results-<date>.md` (+ `.json`). It never commits or pushes: the owner decides what to commit.

## The specs (`scripts/bench/specs/<id>/`)

| Spec | Kind | Hidden tests |
|---|---|---|
| `cli-wordstat` | a tiny command-line tool | 8 (pytest) |
| `intervals-lib` | a pure-logic library | 8 (pytest) |
| `notes-api` | a FastAPI endpoint with SQLite | 7 (pytest, httpx) |
| `price-card` | a front-end component (ES module) | 7 (`node --test`) |
| `inventory-bugfix` | a bug-fix task on a repo with a failing test | 8 (pytest); the existing test file must stay unchanged |

Each spec has `request.md` (what the user asks for), `template/` (the project the run starts from) and `hidden/` (the tests the agent never sees: they are copied in only when scoring). `scripts/bench/reference/` holds a correct solution for each spec; a unit test proves the hidden tests accept it and reject the starting point, so the specs are satisfiable.

## How a run goes

1. A fresh temporary folder with its own `HOME`, `ZEUS_HOME`, `ZEUS_DATA_DIR`, port and backend, and a copy of the template (ORCHESTRATION.md §10).
2. The same API the UI uses: the workspace and project, `PUT .../setup` (the model for the three roles, auto-proceed on), then `POST .../prompt` with the request. No human input.
3. A logged auto-approver answers every permission question: files inside the project are approved; paths outside it (or in `.zeus`), commands on the blocked list, commands that reach outside the folder, commits, pushes and questions to the user are rejected. Its decisions are in the record (`permission_log`, `permissions_denied`).
4. The run ends at a terminal state: **released** (all seven stages approved), **failed** (a stage failed after the pipeline's own automatic fixes), **stalled** (nothing moving, or a document waiting that auto-proceed did not approve), **time_cap** (45 minutes) or **step_cap** (150 agent steps). A cap hit is a failure, not a retry.
5. Scoring, independent of the agent's claims: the hidden tests in a clean environment (a new venv with only the spec's tools and the project's own `requirements.txt`; plain node), lint and type check from the template, the required files, protected files untouched, and whether the stage documents' "tests pass" claim is true.

**Outcome:** `pass` only if the pipeline was released AND the hidden tests pass (enough of them ran) AND the required files exist AND protected files are untouched. A released pipeline with failing hidden tests is `hidden_tests_failed`, and `false_claim` is set when the documents said the tests pass. Other outcomes: `failed`, `stalled`, `time_cap`, `step_cap`, `error` (the harness itself failed).

## The record (`runs/<run-id>.json`)

`run_id, spec, model, index, outcome, terminal, seconds, stages_reached, stage_durations, stage_outcomes, failure_reasons, repair_rounds, steps, tokens {input, output}, files {created, changed}, hidden {passed, failed, errors}, hidden_ok, lint_ok, type_ok, missing_files, protected_changed, claims_pass, claim_true, false_claim, permission_log, permissions_denied, hidden_output`.

## Tolerance (AC2)

Two runs of the suite on the same commit agree when, per (spec, model), the pass rate differs by at most one run of N (33 points at N = 3), per model across all specs by at most 15 points, and the median time by at most 50%. The values are proposed in `scripts/bench/report.py` and written to `tolerance.json` after the first full run; each later results file is compared with the previous one and says whether it is within tolerance. Change them only with a note in `tolerance.json`.

## Isolation (AC3)

Before and after the suite the benchmark lists every file under the owner's `~/.zeus` and `~/.local/share/zeus`; the results file says whether anything changed there (the command exits 1 if it did; an installed app running at the same time can cause that). A unit test runs a whole run against a fake Ollama with `HOME` pointing at a stand-in home and checks nothing changed and the temporary folder is gone.

## Tests (AC6)

`backend/tests/bench/test_bench.py`: the caps and terminal states, the approver, the scorer (an agent's claim never counts), the verdict rule, the report and tolerance, isolation, no git commands, and the specs against their reference solutions. Real-model runs are marked `bench` and are excluded from the normal `pytest` run (`addopts = -m "not bench"`); run them with `pytest -m bench` or `make bench-orchestrator`.

## Results so far

None recorded yet: the first full run (all specs, three models, N = 3) has not been done on this commit. The harness was exercised end to end against the fake Ollama only.
