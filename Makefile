.PHONY: help venv install hygiene test oeis-data index

# Prefer the project venv if present; fall back to python3 otherwise.
VENV_PY := .venv/bin/python
PY ?= $(if $(wildcard $(VENV_PY)),$(VENV_PY),python3)

# Local artifacts directory (kept OUT of git via .gitignore)
ARTIFACTS_DIR ?= ./artifacts
OEIS_DIR ?= $(ARTIFACTS_DIR)/oeis

# OEIS datasets + offline index (override on CLI if you want)
STRIPPED ?= $(OEIS_DIR)/stripped.gz
NAMES ?= $(OEIS_DIR)/names.gz
INDEX_DB ?= $(OEIS_DIR)/oeis_index.sqlite

help:
	@echo "Targets:"
	@echo "  venv      - create .venv (python3) + upgrade pip"
	@echo "  install   - install editable + dev deps into .venv"
	@echo "  hygiene   - ruff check/format"
	@echo "  test      - run pytest"
	@echo "  oeis-data - download stripped.gz + names.gz into $(OEIS_DIR) (NOT committed)"
	@echo "  index     - build offline SQLite index from $(STRIPPED) into $(INDEX_DB)"

venv:
	python3 -m venv .venv
	$(PY) -m pip install -U pip

install: venv
	$(PY) -m pip install -e ".[dev]"

hygiene:
	$(PY) -m ruff format .
	$(PY) -m ruff check . --fix

test:
	$(PY) -m pytest -q

oeis-data:
	@mkdir -p $(OEIS_DIR)
	@echo "[oeis-data] downloading into $(OEIS_DIR) (ignored by git)"
	wget -O $(STRIPPED) https://oeis.org/stripped.gz
	wget -O $(NAMES) https://oeis.org/names.gz

index:
	@mkdir -p $(OEIS_DIR)
	$(PY) -m oeis_probe.cli index --stripped $(STRIPPED) --out $(INDEX_DB)
