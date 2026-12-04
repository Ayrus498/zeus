---
name: Python project
description: Set up or extend a Python project: layout, virtual environment, dependencies, how to run and test it
triggers: python, venv, pip, pyproject, requirements, new python project, package, virtualenv
tags: python, setup, build
applies_to: python
---
## When to Use
Starting a Python program or service, adding a module or dependency, or making a Python project runnable and testable.

## Procedure
1. Look first: list the project folder and read pyproject.toml / requirements.txt before changing anything.
2. A single script goes in the project root. A real application with several modules gets a package folder (for example `app/`), a `tests/` folder and a dependency file.
3. Keep dependencies in `requirements.txt` (or `pyproject.toml`). Use a virtual environment: `python3 -m venv .venv`, then `.venv/bin/pip install -r requirements.txt`.
4. Give the program one clear entry point (`main.py` or `python -m package`) and say how to run it.
5. Add at least one test with pytest and run it: `.venv/bin/python -m pytest -q`.

## Pitfalls
- Do not invent folder names the user did not ask for.
- Do not install packages without saying which and why.
- Run the code once before saying it works.

## Verification
The run command prints the expected result and `pytest -q` passes.
