# One entry point for developing, testing and packaging Zeus-Agent. The scripts under packaging/ and scripts/ do the work;
# this file only orders them. `make help` lists the targets.
PY      ?= backend/.venv/bin/python
TAG     ?=

.PHONY: help setup test backend-test frontend-test e2e bench-orchestrator deb release clean distclean

help:
	@echo "make setup        backend venv + frontend dependencies"
	@echo "make test         backend pytest, frontend vitest and typecheck"
	@echo "make e2e          end-to-end suite (GUI in Chromium, CLI in a pty)"
	@echo "make bench-orchestrator MODELS=a,b SPECS=x,y RUNS=3   real-model benchmark of the Orchestrator (needs Ollama; slow)"
	@echo "make deb          tests, UI build and the .deb for the stored VERSION"
	@echo "make release TAG=subrelease|mainrelease   bump VERSION, then build"
	@echo "make clean        remove build/, dist/e2e-report, frontend/dist"
	@echo "make distclean    clean + node_modules + src-tauri/target (large, slow to rebuild)"

backend/.venv/bin/python:
	$(MAKE) setup

setup:
	python3 -m venv backend/.venv
	backend/.venv/bin/pip install -q -r backend/requirements.txt -r backend/requirements-dev.txt
	cd frontend && npm ci

backend-test:
	cd backend && .venv/bin/python -m pytest -q

frontend-test:
	cd frontend && npm run typecheck && npm test

test: backend-test frontend-test

e2e:
	$(PY) scripts/e2e/run.py --out dist/e2e-report

bench-orchestrator: backend/.venv/bin/python
	$(PY) scripts/bench/run.py --models "$(MODELS)" --specs "$(SPECS)" --runs $(or $(RUNS),3)

deb: backend/.venv/bin/python
	packaging/build-deb.sh

release:
	@test -n "$(TAG)" || { echo "usage: make release TAG=subrelease|mainrelease" >&2; exit 2; }
	packaging/build-deb.sh --tag $(TAG)

clean:
	rm -rf build dist/e2e-report frontend/dist

distclean: clean
	rm -rf frontend/node_modules src-tauri/target
