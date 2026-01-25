.PHONY: help venv install hygiene test index

# Prefer the project venv if present; fall back to python3 otherwise.
VENV_PY := .venv/bin/python
PY ?= $(if $(wildcard $(VENV_PY)),$(VENV_PY),python3)

# Offline index settings (override on CLI: `make index STRIPPED=... INDEX_DB=...`)
INDEX_DB ?= $(HOME)/.cache/oeis_probe/oeis_index.sqlite
STRIPPED ?= ./stripped.gz

help:
	@echo "Targets:"
	@echo "  venv      - create .venv (python3) + upgrade pip"
	@echo "  install   - install editable + dev deps into .venv"
	@echo "  hygiene   - ruff check/format"
	@echo "  test      - run pytest"
	@echo "  index     - build offline SQLite index from stripped(.gz)"

venv:
	python3 -m venv .venv
	$(PY) -m pip install -U pip

install: venv
	$(PY) -m pip install -e ".[dev]"

hygiene:
	$(PY) -m ruff check . --fix
	$(PY) -m ruff format .

test:
	$(PY) -m pytest -q

index:
	$(PY) -m oeis_probe.cli index --stripped $(STRIPPED) --out $(INDEX_DB)
