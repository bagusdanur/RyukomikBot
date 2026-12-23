# Gerbang mutu RyukomikBot — satu pintu: `make check`
# Butuh venv proyek di .venv (dibuat dengan uv, Python 3.11).

VENV      := .venv
PY        := $(VENV)/bin/python
PYTEST    := $(VENV)/bin/pytest
RUFF      := $(VENV)/bin/ruff
UV        := uv

.PHONY: help venv install install-dev lint test check fix

help:
	@echo "Target yang tersedia:"
	@echo "  make venv        - buat ulang venv .venv (Python 3.11 via uv)"
	@echo "  make install     - pasang dependency runtime (requirements.txt)"
	@echo "  make install-dev - pasang dependency runtime + dev (requirements-dev.txt)"
	@echo "  make lint        - ruff check (aturan bug-level, lihat ruff.toml)"
	@echo "  make test        - jalankan seluruh tes pytest (testpaths = tests)"
	@echo "  make check       - lint + test (wajib hijau sebelum deploy)"
	@echo "  make fix         - ruff check --fix (rapikan temuan yang aman)"

venv:
	$(UV) venv --python 3.11 $(VENV)

install:
	$(UV) pip install --python $(PY) -r requirements.txt

install-dev:
	$(UV) pip install --python $(PY) -r requirements-dev.txt

lint:
	$(RUFF) check .

test:
	$(PYTEST)

check: lint test

fix:
	$(RUFF) check . --fix
